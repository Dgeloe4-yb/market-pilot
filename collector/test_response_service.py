# -*- coding: utf-8 -*-
"""M3 durable per-Persona response service tests."""

import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from types import MappingProxyType
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from research.errors import ProviderError
from research.config import ConfigSection, PipelineConfig
from research.model_client import ModelClient, ModelRequest, ModelResult
from research.repository import StudyRepository
from research import responses as responses_module
from research.responses import ResponseService
from research.schema import apply_research_migrations


NOW = "2026-07-23T00:00:00Z"
LATER = "2026-07-23T00:01:00Z"


class FakeModelClient:
    def __init__(
        self,
        run_id,
        payloads,
        failures=(),
        failure_code="authentication_failed",
    ):
        self.study_run_id = run_id
        self.stage = "answering"
        self.payloads = payloads
        self.failures = set(failures)
        self.failure_code = failure_code
        self.requests = []
        self._lock = threading.Lock()
        self._active = 0
        self.max_active = 0
        self.batch_calls = 0

    def generate_json(self, request):
        member_id = request.call_key.split(":")[2]
        with self._lock:
            self.requests.append(request)
            self._active += 1
            self.max_active = max(self.max_active, self._active)
        time.sleep(0.015)
        try:
            if member_id in self.failures:
                raise ProviderError(
                    self.failure_code, False, self.failure_code
                )
            return ModelResult(
                self.payloads[member_id], 10, 5, f"call-{member_id}"
            )
        finally:
            with self._lock:
                self._active -= 1

    def generate_json_many(self, keyed_requests):
        self.batch_calls += 1
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = {
                executor.submit(self.generate_json, request): key
                for key, request in keyed_requests
            }
            for future in as_completed(futures):
                key = futures[future]
                try:
                    yield key, future.result()
                except Exception as error:
                    yield key, error


def success_payload(persona_type, evidence_refs=(), uncertainty=None):
    return {
        "response_status": "success",
        "response_text": (
            "I do not know enough to judge."
            if uncertainty
            else "I would compare the evidence before deciding."
        ),
        "confidence": "low",
        "evidence_refs": list(evidence_refs),
        "uncertainty": uncertainty,
        "dynamic_viewpoint_tags": ["needs evidence"],
        "persona_type": persona_type,
    }


class ResponseServiceTests(unittest.TestCase):
    def setUp(self):
        descriptor, self.db_path = tempfile.mkstemp(
            prefix="mp-response-service-", suffix=".db"
        )
        os.close(descriptor)
        con = sqlite3.connect(self.db_path)
        try:
            con.execute("PRAGMA foreign_keys=ON")
            con.execute(
                "CREATE TABLE app_users(id INTEGER PRIMARY KEY,email TEXT NOT NULL)"
            )
            con.execute(
                "CREATE TABLE user_reports("
                "id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL,query TEXT NOT NULL,"
                "report_json TEXT NOT NULL,created_at TEXT NOT NULL)"
            )
            con.execute(
                "INSERT INTO app_users(id,email) VALUES(1,'response@example.invalid')"
            )
            con.commit()
            apply_research_migrations(con)
        finally:
            con.close()
        self.repo = StudyRepository(self.db_path)

    def tearDown(self):
        for suffix in ("", "-wal", "-shm"):
            target = self.db_path + suffix
            if os.path.exists(target):
                os.remove(target)

    def connection(self):
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        return con

    def seed_panel(
        self,
        count,
        *,
        include_real=False,
        include_blank_account_metadata=False,
        config_version="cfg-v1",
        invalid_profile_indices=(),
    ):
        con = self.connection()
        try:
            con.execute(
                "INSERT INTO study_drafts("
                "id,user_id,status,query,plan_json,created_at,updated_at) "
                "VALUES('draft-1',1,'confirmed','q','{}',?,?)",
                (NOW, NOW),
            )
            con.execute(
                "INSERT INTO study_runs("
                "id,user_id,draft_id,idempotency_key,status,current_step,plan_json,"
                "config_version,execution_mode,created_at,updated_at) "
                "VALUES('run-1',1,'draft-1','key-1','answering','answering',"
                "'{}',?,'production',?,?)",
                (config_version, NOW, NOW),
            )
            con.execute(
                "INSERT INTO study_panel_snapshots("
                "id,study_run_id,target_size,actual_size,config_version,frozen_at) "
                "VALUES('panel-1','run-1',200,?,?,?)",
                (count, config_version, NOW),
            )

            if include_real:
                request_json = '{}'
                response_json = '{}'
                con.execute(
                    "INSERT INTO provider_cache("
                    "cache_key,provider,operation,request_json,response_json,fetched_at,"
                    "expires_at,byte_count) VALUES(?,?,?,?,?,?,?,?)",
                    (
                        "cache-real", "tikhub", "fetch_post", request_json,
                        response_json, NOW, "2026-07-24T00:00:00Z",
                        len(response_json.encode("utf-8")),
                    ),
                )
                con.execute(
                    "INSERT INTO provider_calls("
                    "id,study_run_id,idempotency_key,stage,provider,operation,"
                    "request_hash,status,response_ref_type,response_ref_id,"
                    "started_at,completed_at) VALUES("
                    "'provider-real','run-1','provider-real','collecting','tikhub',"
                    "'fetch_post','hash','succeeded','provider_cache','cache-real',?,?)",
                    (NOW, LATER),
                )
                con.execute(
                    "INSERT INTO source_snapshots("
                    "id,source_platform,source_type,source_object_id,"
                    "author_source_account_id,content_text,structured_json,content_hash,"
                    "fetched_at,provider_call_id) VALUES("
                    "'snapshot-real','rednote','post','post-real','account-real',"
                    "'月供2691仍需谨慎评估','{}',?,?,'provider-real')",
                    ("a" * 64, NOW),
                )
                con.execute(
                    "INSERT INTO evidence_items("
                    "id,evidence_type,source_snapshot_id,attributed_source_account_id,"
                    "text,content_hash,created_at) VALUES("
                    "'ev-real','person_expression','snapshot-real','account-real',"
                    "'月供2691仍需谨慎评估',?,?)",
                    ("b" * 64, NOW),
                )
                if include_blank_account_metadata:
                    con.execute(
                        "INSERT INTO source_snapshots("
                        "id,source_platform,source_type,source_object_id,"
                        "author_source_account_id,content_text,structured_json,"
                        "content_hash,fetched_at,provider_call_id) VALUES("
                        "'snapshot-account','rednote','account','account-real',"
                        "'account-real','','{}',?,?,'provider-real')",
                        ("c" * 64, NOW),
                    )
                    con.execute(
                        "INSERT INTO evidence_items("
                        "id,evidence_type,source_snapshot_id,"
                        "attributed_source_account_id,text,content_hash,created_at) "
                        "VALUES('ev-empty-account','account_metadata',"
                        "'snapshot-account','account-real','',?,?)",
                        ("d" * 64, NOW),
                    )

            for index in range(1, count + 1):
                member_id = f"P{index:03d}"
                persona_id = f"persona-{index}"
                version_id = f"version-{index}"
                is_real = include_real and index == 1
                persona_type = "real" if is_real else "custom"
                source_origin = "realtime" if is_real else "custom"
                owner_id = None if is_real else 1
                source_platform = "rednote" if is_real else None
                source_account = "account-real" if is_real else None
                con.execute(
                    "INSERT INTO personas("
                    "id,persona_type,owner_user_id,source_platform,source_account_id,"
                    "source_origin,availability_status,created_at,updated_at) "
                    "VALUES(?,?,?,?,?,?,'active',?,?)",
                    (
                        persona_id, persona_type, owner_id, source_platform,
                        source_account, source_origin, NOW, NOW,
                    ),
                )
                profile = (
                    []
                    if index in invalid_profile_indices
                    else {
                        "provided_facts": [f"synthetic member {member_id}"],
                        "evidence_refs": (
                            ["ev-empty-account", "ev-real"]
                            if is_real and include_blank_account_metadata
                            else ["ev-real"] if is_real else []
                        ),
                    }
                )
                con.execute(
                    "INSERT INTO persona_versions("
                    "id,persona_id,version_no,profile_json,evidence_digest,quality_json,"
                    "created_reason,created_at) VALUES(?,?,?,?,?,?,?,?)",
                    (
                        version_id, persona_id, 1,
                        json.dumps(profile, ensure_ascii=False), f"{index:064x}",
                        '{}', "real_evidence" if is_real else "user_edit", NOW,
                    ),
                )
                if is_real:
                    con.execute(
                        "INSERT INTO persona_version_evidence("
                        "persona_version_id,evidence_id,evidence_role) "
                        "VALUES(?,'ev-real','expression')",
                        (version_id,),
                    )
                    if include_blank_account_metadata:
                        con.execute(
                            "INSERT INTO persona_version_evidence("
                            "persona_version_id,evidence_id,evidence_role) "
                            "VALUES(?,'ev-empty-account','identity')",
                            (version_id,),
                        )
                con.execute(
                    "INSERT INTO study_panel_members("
                    "id,panel_snapshot_id,panel_member_id,persona_id,persona_version_id,"
                    "persona_type,source_origin,selection_reason,rank_json) "
                    "VALUES(?, 'panel-1',?,?,?,?,?, 'test_fixture','{}')",
                    (
                        f"member-{index}", member_id, persona_id, version_id,
                        persona_type, source_origin,
                    ),
                )
            con.commit()
        finally:
            con.close()

    def context(self, config=None):
        config = config or SimpleNamespace(
            config_version="cfg-v1",
            model=SimpleNamespace(
                max_concurrency=2,
                response_max_tokens=700,
                response_temperature=0.2,
            ),
            resilience=SimpleNamespace(circuit_failure_threshold=3),
        )
        return SimpleNamespace(
            run={
                "id": "run-1", "status": "answering",
                "current_step": "answering", "config_version": config.config_version,
            },
            plan={
                "research_question": "What matters in this decision?",
                "output_locale": "en", "config_version": config.config_version,
            },
            config=config,
            repo=self.repo,
            worker_id="worker-1",
        )

    def rows(self):
        con = self.connection()
        try:
            return con.execute(
                "SELECT * FROM persona_responses ORDER BY panel_member_id"
            ).fetchall()
        finally:
            con.close()

    def assert_answering_step_was_not_advanced(self):
        con = self.connection()
        try:
            run = con.execute(
                "SELECT status,current_step FROM study_runs WHERE id='run-1'"
            ).fetchone()
            completed_steps = con.execute(
                "SELECT COUNT(*) FROM study_steps WHERE study_run_id='run-1'"
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(tuple(run), ("answering", "answering"))
        self.assertEqual(completed_steps, 0)

    def test_partial_failure_persists_eight_successes_and_two_failures(self):
        self.seed_panel(10, include_real=True)
        payloads = {}
        for index in range(1, 11):
            member_id = f"P{index:03d}"
            payloads[member_id] = success_payload(
                "real" if index == 1 else "custom",
                ["ev-real"] if index == 1 else [],
                "insufficient direct experience" if index == 8 else None,
            )
        client = FakeModelClient("run-1", payloads, {"P009", "P010"})
        summary = ResponseService(client, now=lambda: NOW).answer_panel(
            self.context(), "panel-1"
        )

        self.assertEqual(summary.total_count, 10)
        self.assertEqual(summary.success_count, 8)
        self.assertEqual(summary.technical_failure_count, 2)
        self.assertEqual(summary.pending_count, 0)
        rows = self.rows()
        self.assertEqual(
            [row["response_status"] for row in rows],
            ["success"] * 8 + ["technical_failure"] * 2,
        )
        self.assertEqual(rows[7]["uncertainty"], "insufficient direct experience")
        self.assertEqual(rows[8]["error_code"], "authentication_failed")
        self.assertEqual(rows[9]["error_code"], "authentication_failed")
        self.assertEqual(len(client.requests), 10)

        self.assertEqual(client.batch_calls, 1)
        self.assertGreater(client.max_active, 1)
        self.assertLessEqual(client.max_active, 2)
        self.assertEqual(
            {request.call_key for request in client.requests},
            {
                f"run-1:response:P{index:03d}:version-{index}"
                for index in range(1, 11)
            },
        )
        self.assertTrue(all(request.operation == "persona_response" for request in client.requests))
        self.assertTrue(all(request.max_tokens == 700 for request in client.requests))
        self.assertTrue(all(request.temperature == 0.2 for request in client.requests))
        ResponseService(client, now=lambda: NOW).answer_panel(
            self.context(), "panel-1"
        )
        self.assertEqual(len(client.requests), 10)

    def test_blank_account_metadata_is_not_sent_as_response_evidence(self):
        self.seed_panel(
            1, include_real=True, include_blank_account_metadata=True
        )

        client = FakeModelClient(
            "run-1", {"P001": success_payload("real", ["ev-real"])}
        )
        summary = ResponseService(client, now=lambda: NOW).answer_panel(
            self.context(), "panel-1"
        )

        self.assertEqual(summary.success_count, 1)
        self.assertEqual(summary.technical_failure_count, 0)
        self.assertEqual(len(client.requests), 1)
        serialized_messages = json.dumps(
            [dict(message) for message in client.requests[0].messages]
        )
        self.assertIn("ev-real", serialized_messages)
        self.assertNotIn("ev-empty-account", serialized_messages)

    def test_v2_response_uses_frozen_dimensions_and_only_its_study_evidence(self):
        self.seed_panel(
            1,
            include_real=True,
            include_blank_account_metadata=True,
            config_version="realtime-pipeline-v2-candidate-1",
        )
        dimensions = [
            {
                "key": "decision_trigger",
                "label": "Decision trigger",
                "description": "What changes the decision",
                "value_type": "short_text",
                "evidence_rule": "Direct expression only",
                "allow_na": True,
            },
            {
                "key": "budget",
                "label": "Budget",
                "description": "Explicit budget evidence",
                "value_type": "short_text",
                "evidence_rule": "Do not infer",
                "allow_na": True,
            },
        ]
        values = [
            {
                "dimension_key": "decision_trigger",
                "value": "needs verifiable proof",
                "status": "evidenced",
                "confidence": "medium",
                "evidence_refs": ["ev-real"],
            },
            {
                "dimension_key": "budget",
                "value": None,
                "status": "NA",
                "confidence": "low",
                "evidence_refs": [],
            },
        ]
        con = self.connection()
        try:
            con.execute(
                "INSERT INTO study_persona_dimension_schemas("
                "study_run_id,schema_version,dimensions_json,schema_hash,created_at"
                ") VALUES('run-1',1,?,?,?)",
                (json.dumps(dimensions), "a" * 64, NOW),
            )
            con.execute(
                "INSERT INTO study_persona_profiles("
                "id,study_run_id,source_account_id,persona_id,persona_version_id,"
                "discovered_sequence,evidence_depth,cohort_eligibility,"
                "dimension_values_json,allowed_evidence_refs_json,created_at,updated_at"
                ") VALUES('study-profile-1','run-1','account-real','persona-1',"
                "'version-1',1,'thin','unknown',?,?,?,?)",
                (json.dumps(values), json.dumps(["ev-real"]), NOW, NOW),
            )
            con.commit()
        finally:
            con.close()

        client = FakeModelClient(
            "run-1", {"P001": success_payload("real", ["ev-real"])}
        )
        config = SimpleNamespace(
            config_version="realtime-pipeline-v2-candidate-1",
            model=SimpleNamespace(
                max_concurrency=2,
                response_max_tokens=700,
                response_temperature=0.2,
            ),
            resilience=SimpleNamespace(circuit_failure_threshold=3),
        )
        summary = ResponseService(client, now=lambda: NOW).answer_panel(
            self.context(config), "panel-1"
        )

        self.assertEqual(summary.success_count, 1)
        encoded = "\n".join(
            message["content"] for message in client.requests[0].messages
        )
        self.assertIn("decision_trigger", encoded)
        self.assertIn("needs verifiable proof", encoded)
        self.assertIn('"status": "NA"', encoded)
        self.assertIn("ev-real", encoded)
        self.assertNotIn("ev-empty-account", encoded)
        self.assertNotIn("candidate_profile_batch", encoded)

    def test_resource_limits_use_frozen_profile_as_resource_limited_response(self):
        self.seed_panel(
            1,
            include_real=True,
            config_version="realtime-pipeline-v2-candidate-1",
        )
        dimensions = [
            {
                "key": "decision_trigger",
                "label": "Decision trigger",
                "description": "What changes the decision",
                "value_type": "short_text",
                "evidence_rule": "Direct expression only",
                "allow_na": True,
            }
        ]
        values = [
            {
                "dimension_key": "decision_trigger",
                "value": "needs verifiable proof",
                "status": "evidenced",
                "confidence": "medium",
                "evidence_refs": ["ev-real"],
            }
        ]
        con = self.connection()
        try:
            con.execute(
                "INSERT INTO study_persona_dimension_schemas("
                "study_run_id,schema_version,dimensions_json,schema_hash,created_at"
                ") VALUES('run-1',1,?,?,?)",
                (json.dumps(dimensions), "a" * 64, NOW),
            )
            con.execute(
                "INSERT INTO study_persona_profiles("
                "id,study_run_id,source_account_id,persona_id,persona_version_id,"
                "discovered_sequence,evidence_depth,cohort_eligibility,"
                "dimension_values_json,allowed_evidence_refs_json,created_at,updated_at"
                ") VALUES('study-profile-1','run-1','account-real','persona-1',"
                "'version-1',1,'thin','unknown',?,?,?,?)",
                (json.dumps(values), json.dumps(["ev-real"]), NOW, NOW),
            )
            con.commit()
        finally:
            con.close()

        config = SimpleNamespace(
            config_version="realtime-pipeline-v2-candidate-1",
            model=SimpleNamespace(
                max_concurrency=2,
                response_max_tokens=700,
                response_temperature=0.2,
            ),
            resilience=SimpleNamespace(circuit_failure_threshold=3),
        )

        for error_code in (
            "payment_or_quota_exhausted",
            "hard_budget_exhausted",
        ):
            with self.subTest(error_code=error_code):
                con = self.connection()
                try:
                    con.execute(
                        "DELETE FROM persona_responses WHERE study_run_id='run-1'"
                    )
                    con.commit()
                finally:
                    con.close()
                client = FakeModelClient(
                    "run-1",
                    {},
                    {"P001"},
                    failure_code=error_code,
                )

                summary = ResponseService(client, now=lambda: NOW).answer_panel(
                    self.context(config), "panel-1"
                )

                self.assertEqual(summary.success_count, 1)
                self.assertEqual(summary.technical_failure_count, 0)
                row = self.rows()[0]
                self.assertEqual(row["response_status"], "success")
                self.assertEqual(row["confidence"], "low")
                self.assertEqual(row["error_code"], error_code)
                self.assertIn("resource", row["uncertainty"].lower())
                self.assertIn("needs verifiable proof", row["response_text"])
                self.assertIn(
                    "needs verifiable proof",
                    json.loads(row["dynamic_viewpoint_tags_json"]),
                )
                self.assertEqual(
                    json.loads(row["evidence_refs_json"]), ["ev-real"]
                )

    def test_each_completed_outcome_is_committed_while_slower_call_is_in_flight(self):
        self.seed_panel(2)

        class ObservingClient(FakeModelClient):
            def __init__(inner_self):
                super().__init__(
                    "run-1",
                    {
                        "P001": success_payload("custom"),
                        "P002": success_payload("custom"),
                    },
                )
                inner_self.observed_first_status = None

            def generate_json(inner_self, request):
                if ":P002:" in request.call_key:
                    deadline = time.monotonic() + 2
                    while time.monotonic() < deadline:
                        con = self.connection()
                        try:
                            row = con.execute(
                                "SELECT response_status FROM persona_responses "
                                "WHERE study_run_id='run-1' AND panel_member_id='P001'"
                            ).fetchone()
                            inner_self.observed_first_status = row[0]
                        finally:
                            con.close()
                        if inner_self.observed_first_status == "success":
                            break
                        time.sleep(0.01)
                return super().generate_json(request)

        client = ObservingClient()
        summary = ResponseService(client, now=lambda: NOW).answer_panel(
            self.context(), "panel-1"
        )

        self.assertEqual(summary.success_count, 2)
        self.assertEqual(client.observed_first_status, "success")
        self.assertEqual(client.batch_calls, 1)

    def test_prompt_error_fails_only_the_current_member(self):
        self.seed_panel(3, invalid_profile_indices={2})
        client = FakeModelClient(
            "run-1",
            {"P001": success_payload("custom"), "P003": success_payload("custom")},
        )
        summary = ResponseService(client, now=lambda: NOW).answer_panel(
            self.context(), "panel-1"
        )
        self.assertEqual(summary.success_count, 2)
        self.assertEqual(summary.technical_failure_count, 1)
        self.assertEqual(
            [row["response_status"] for row in self.rows()],
            ["success", "technical_failure", "success"],
        )

    def test_request_error_fails_only_the_current_member(self):
        self.seed_panel(3)
        original_request = ModelRequest

        def selective_request(**kwargs):
            if ":P002:" in kwargs["call_key"]:
                raise ValueError("synthetic request construction error")
            return original_request(**kwargs)

        client = FakeModelClient(
            "run-1",
            {"P001": success_payload("custom"), "P003": success_payload("custom")},
        )
        with patch.object(responses_module, "ModelRequest", side_effect=selective_request):
            summary = ResponseService(client, now=lambda: NOW).answer_panel(
                self.context(), "panel-1"
            )
        self.assertEqual(summary.success_count, 2)
        self.assertEqual(summary.technical_failure_count, 1)
        self.assertEqual(
            [row["response_status"] for row in self.rows()],
            ["success", "technical_failure", "success"],
        )

    def test_exception_after_durable_cancel_keeps_the_member_pending(self):
        self.seed_panel(1)

        class CancelThenFailClient(FakeModelClient):
            def generate_json(inner_self, request):
                con = self.connection()
                try:
                    con.execute(
                        "UPDATE study_runs SET status='cancel_requested',"
                        "cancel_requested_at=? WHERE id='run-1'",
                        (NOW,),
                    )
                    con.commit()
                finally:
                    con.close()
                raise RuntimeError("provider failed after cancellation")

        client = CancelThenFailClient("run-1", {})
        summary = ResponseService(client, now=lambda: NOW).answer_panel(
            self.context(), "panel-1"
        )

        self.assertEqual(summary.pending_count, 1)
        row = self.rows()[0]
        self.assertEqual(row["response_status"], "pending")
        self.assertIsNone(row["error_code"])

    def test_restart_calls_only_pending_and_retry_wait(self):
        self.seed_panel(4)
        con = self.connection()
        try:
            base = (
                "study_run_id,panel_snapshot_id,panel_member_id,persona_id,"
                "persona_version_id,persona_type,created_at,updated_at"
            )
            con.execute(
                f"INSERT INTO persona_responses(id,{base},response_status,response_text,"
                "confidence) VALUES('response-1','run-1','panel-1','P001',"
                "'persona-1','version-1','custom',?,?,'success','done','low')",
                (NOW, NOW),
            )
            con.execute(
                f"INSERT INTO persona_responses(id,{base},response_status,error_code) "
                "VALUES('response-2','run-1','panel-1','P002','persona-2',"
                "'version-2','custom',?,?,'technical_failure','invalid_response')",
                (NOW, NOW),
            )
            con.execute(
                f"INSERT INTO persona_responses(id,{base},response_status) "
                "VALUES('response-3','run-1','panel-1','P003','persona-3',"
                "'version-3','custom',?,?,'pending')",
                (NOW, NOW),
            )
            con.execute(
                f"INSERT INTO persona_responses(id,{base},response_status) "
                "VALUES('response-4','run-1','panel-1','P004','persona-4',"
                "'version-4','custom',?,?,'retry_wait')",
                (NOW, NOW),
            )
            con.commit()
        finally:
            con.close()
        client = FakeModelClient(
            "run-1",
            {"P003": success_payload("custom"), "P004": success_payload("custom")},
        )
        summary = ResponseService(client, now=lambda: NOW).answer_panel(
            self.context(), "panel-1"
        )
        self.assertEqual(
            {request.call_key.split(":")[2] for request in client.requests},
            {"P003", "P004"},
        )
        self.assertEqual(summary.success_count, 3)
        self.assertEqual(summary.technical_failure_count, 1)
        self.assertEqual([row["attempt_count"] for row in self.rows()], [0, 0, 1, 1])

    def test_restart_requeues_transient_failures_with_new_cycle_call_keys(self):
        self.seed_panel(3)
        con = self.connection()
        try:
            base = (
                "study_run_id,panel_snapshot_id,panel_member_id,persona_id,"
                "persona_version_id,persona_type,created_at,updated_at"
            )
            for index, error_code in enumerate(
                ("timeout", "provider_unavailable", "invalid_response"), start=1
            ):
                con.execute(
                    f"INSERT INTO persona_responses(id,{base},response_status,"
                    "attempt_count,error_code) VALUES(?,?,?,?,?,?,?,?,?,"
                    "'technical_failure',1,?)",
                    (
                        f"response-{index}",
                        "run-1",
                        "panel-1",
                        f"P{index:03d}",
                        f"persona-{index}",
                        f"version-{index}",
                        "custom",
                        NOW,
                        NOW,
                        error_code,
                    ),
                )
            con.commit()
        finally:
            con.close()

        client = FakeModelClient(
            "run-1",
            {
                "P001": success_payload("custom"),
                "P002": success_payload("custom"),
            },
        )
        summary = ResponseService(client, now=lambda: NOW).answer_panel(
            self.context(), "panel-1"
        )

        self.assertEqual(summary.success_count, 2)
        self.assertEqual(summary.technical_failure_count, 1)
        self.assertEqual(summary.pending_count, 0)
        self.assertEqual(
            {request.call_key for request in client.requests},
            {
                "run-1:response:P001:version-1:cycle:1:v3",
                "run-1:response:P002:version-2:cycle:1:v3",
            },
        )
        self.assertEqual(
            [row["attempt_count"] for row in self.rows()], [2, 2, 1]
        )

    def test_transient_failure_streak_pauses_before_exhausting_the_panel(self):
        self.seed_panel(10)

        class TransientOutageClient:
            study_run_id = "run-1"
            stage = "answering"

            def __init__(inner_self):
                inner_self.requested_keys = []

            def generate_json_many(inner_self, keyed_requests):
                for key, _request in keyed_requests:
                    inner_self.requested_keys.append(key)
                    yield key, ProviderError("timeout", True, "timeout")

        client = TransientOutageClient()
        summary = ResponseService(client, now=lambda: NOW).answer_panel(
            self.context(), "panel-1"
        )

        self.assertEqual(client.requested_keys, ["P001", "P002", "P003"])
        self.assertEqual(summary.success_count, 0)
        self.assertEqual(summary.technical_failure_count, 0)
        self.assertEqual(summary.pending_count, 10)
        rows = self.rows()
        self.assertEqual(
            [row["response_status"] for row in rows],
            ["retry_wait"] * 3 + ["pending"] * 7,
        )
        self.assertEqual(
            [row["attempt_count"] for row in rows], [1] * 3 + [0] * 7
        )

    def test_cancelled_run_starts_no_new_model_calls_and_keeps_pending(self):
        self.seed_panel(3)
        con = self.connection()
        try:
            con.execute(
                "UPDATE study_runs SET status='cancel_requested',"
                "cancel_requested_at=? WHERE id='run-1'",
                (NOW,),
            )
            con.commit()
        finally:
            con.close()
        client = FakeModelClient("run-1", {})
        summary = ResponseService(client, now=lambda: NOW).answer_panel(
            self.context(), "panel-1"
        )
        self.assertEqual(client.requests, [])
        self.assertEqual(summary.pending_count, 3)
        self.assertEqual(
            [row["response_status"] for row in self.rows()],
            ["pending", "pending", "pending"],
        )

    def test_unknown_evidence_ref_becomes_technical_failure(self):
        self.seed_panel(1, include_real=True)
        payload = success_payload("real", ["ev-unknown"])
        client = FakeModelClient("run-1", {"P001": payload})
        summary = ResponseService(client, now=lambda: NOW).answer_panel(
            self.context(), "panel-1"
        )
        self.assertEqual(summary.success_count, 0)
        self.assertEqual(summary.technical_failure_count, 1)
        row = self.rows()[0]
        self.assertEqual(row["error_code"], "invalid_response")
        self.assertIsNone(row["response_text"])

    def test_unknown_confidence_levels_fail_validation_before_persistence(self):
        self.seed_panel(2)
        payloads = {
            "P001": {**success_payload("custom"), "confidence": "mid"},
            "P002": {**success_payload("custom"), "confidence": "other"},
        }

        summary = ResponseService(
            FakeModelClient("run-1", payloads), now=lambda: NOW
        ).answer_panel(self.context(), "panel-1")

        self.assertEqual(summary.success_count, 0)
        self.assertEqual(summary.technical_failure_count, 2)
        for row in self.rows():
            self.assertEqual(row["response_status"], "technical_failure")
            self.assertEqual(row["error_code"], "invalid_response")
            self.assertIsNone(row["response_text"])
            self.assertIsNone(row["confidence"])

    def test_rejects_unknown_batch_result_key(self):
        self.seed_panel(2)

        class UnknownKeyClient(FakeModelClient):
            def generate_json_many(inner_self, keyed_requests):
                yield "P001", ModelResult(
                    success_payload("custom"), 1, 1, "call-P001"
                )
                yield "P999", ModelResult(
                    success_payload("custom"), 1, 1, "call-P999"
                )

        client = UnknownKeyClient("run-1", {})
        with self.assertRaisesRegex(ValueError, "unknown member key"):
            ResponseService(client, now=lambda: NOW).answer_panel(
                self.context(), "panel-1"
            )
        rows = self.rows()
        self.assertEqual([row["panel_member_id"] for row in rows], ["P001", "P002"])
        self.assertEqual([row["response_status"] for row in rows], ["success", "pending"])
        self.assertEqual([row["attempt_count"] for row in rows], [1, 0])
        self.assertNotIn("P999", [row["panel_member_id"] for row in rows])
        self.assert_answering_step_was_not_advanced()

    def test_rejects_duplicate_batch_result_key(self):
        self.seed_panel(2)

        class DuplicateKeyClient(FakeModelClient):
            def generate_json_many(inner_self, keyed_requests):
                result = ModelResult(
                    success_payload("custom"), 1, 1, "call-P001"
                )
                yield "P001", result
                yield "P001", result

        client = DuplicateKeyClient("run-1", {})
        with self.assertRaisesRegex(ValueError, "duplicate member key"):
            ResponseService(client, now=lambda: NOW).answer_panel(
                self.context(), "panel-1"
            )
        rows = self.rows()
        self.assertEqual([row["response_status"] for row in rows], ["success", "pending"])
        self.assertEqual([row["attempt_count"] for row in rows], [1, 0])
        self.assert_answering_step_was_not_advanced()

    def test_rejects_missing_batch_result_key(self):
        self.seed_panel(2)

        class MissingKeyClient(FakeModelClient):
            def generate_json_many(inner_self, keyed_requests):
                yield "P001", ModelResult(
                    success_payload("custom"), 1, 1, "call-P001"
                )

        client = MissingKeyClient("run-1", {})
        with self.assertRaisesRegex(ValueError, "missing member keys"):
            ResponseService(client, now=lambda: NOW).answer_panel(
                self.context(), "panel-1"
            )
        rows = self.rows()
        self.assertEqual([row["response_status"] for row in rows], ["success", "pending"])
        self.assertEqual([row["attempt_count"] for row in rows], [1, 0])
        self.assert_answering_step_was_not_advanced()

    def test_rejects_wrong_run_client_or_changed_frozen_inputs_before_calls(self):
        self.seed_panel(1)
        client = FakeModelClient("another-run", {"P001": success_payload("custom")})
        with self.assertRaises(ValueError):
            ResponseService(client, now=lambda: NOW).answer_panel(
                self.context(), "panel-1"
            )
        self.assertEqual(client.requests, [])

        client = FakeModelClient("run-1", {"P001": success_payload("custom")})
        context = self.context()
        context.plan["config_version"] = "different"
        with self.assertRaises(ValueError):
            ResponseService(client, now=lambda: NOW).answer_panel(context, "panel-1")
        self.assertEqual(client.requests, [])

    def test_real_model_client_persists_usage_replays_cache_and_hard_gates(self):
        base_config = PipelineConfig.load()
        budget_values = dict(base_config.budget.values)
        budget_values["hard_model_calls"] = 1
        panel_values = dict(base_config.panel.values)
        # This test isolates the base hard-call gate. Production answering adds a
        # separate target-sized downstream allowance, which is covered elsewhere.
        panel_values["target_size"] = 0
        config = replace(
            base_config,
            budget=ConfigSection(MappingProxyType(budget_values)),
            panel=ConfigSection(MappingProxyType(panel_values)),
        )
        self.seed_panel(2, config_version=config.config_version)
        claimed = self.repo.claim_next(
            "worker-integration", NOW, config.worker.lease_seconds
        )
        self.assertIsNotNone(claimed)
        secret = "synthetic-deepseek-key-never-persist"
        observed = {"http_calls": 0, "authorized": False, "body": ""}

        def handler(request):
            observed["http_calls"] += 1
            observed["authorized"] = request.headers.get("Authorization") == f"Bearer {secret}"
            observed["body"] = request.content.decode("utf-8")
            payload = success_payload("custom")
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": json.dumps(payload)}}],
                    "usage": {"prompt_tokens": 17, "completion_tokens": 9},
                },
            )

        http_client = httpx.Client(transport=httpx.MockTransport(handler))
        try:
            model = ModelClient(
                repository=self.repo,
                config=config,
                study_run_id="run-1",
                stage="answering",
                http_client=http_client,
                api_key=secret,
                now=lambda: NOW,
            )
            summary = ResponseService(model, now=lambda: NOW).answer_panel(
                self.context(config), "panel-1"
            )
        finally:
            http_client.close()

        self.assertEqual(observed["http_calls"], 1)
        self.assertTrue(observed["authorized"])
        self.assertNotIn(secret, observed["body"])
        self.assertEqual(summary.success_count, 2)
        self.assertEqual(summary.technical_failure_count, 0)
        business_rows = self.rows()
        self.assertEqual(
            sorted(row["response_status"] for row in business_rows),
            ["success", "success"],
        )
        limited_row = next(
            row for row in business_rows
            if row["error_code"] == "hard_budget_exhausted"
        )
        successful_row = next(
            row for row in business_rows if row["error_code"] is None
        )
        self.assertIn(
            f"synthetic member {limited_row['panel_member_id']}",
            limited_row["response_text"],
        )

        con = self.connection()
        try:
            provider_rows = con.execute(
                "SELECT status,request_hash FROM provider_calls "
                "WHERE study_run_id='run-1' AND provider='deepseek'"
            ).fetchall()
            usage = con.execute(
                "SELECT final_status,input_tokens,output_tokens FROM usage_ledger "
                "WHERE study_run_id='run-1' AND provider='deepseek'"
            ).fetchall()
            cache = con.execute(
                "SELECT request_json,response_json FROM provider_cache "
                "WHERE provider='deepseek'"
            ).fetchall()
            persisted = json.dumps(
                [tuple(row) for row in (*provider_rows, *usage, *cache)],
                ensure_ascii=False,
            )
            con.execute(
                "DELETE FROM persona_responses WHERE panel_member_id=?",
                (successful_row["panel_member_id"],),
            )
            con.commit()
        finally:
            con.close()
        self.assertEqual(len(provider_rows), 1)
        self.assertEqual(provider_rows[0]["status"], "succeeded")
        self.assertEqual([tuple(row) for row in usage], [("succeeded", 17, 9)])
        self.assertEqual(len(cache), 1)
        self.assertNotIn(secret, persisted)
        for suffix in ("", "-wal", "-shm"):
            path = self.db_path + suffix
            if os.path.exists(path):
                with open(path, "rb") as database_file:
                    self.assertNotIn(secret.encode("utf-8"), database_file.read())

        replay_calls = []

        def no_network(request):
            replay_calls.append(request)
            raise AssertionError("cache replay attempted HTTP")

        replay_http = httpx.Client(transport=httpx.MockTransport(no_network))
        try:
            replay_model = ModelClient(
                repository=self.repo,
                config=config,
                study_run_id="run-1",
                stage="answering",
                http_client=replay_http,
                api_key=secret,
                now=lambda: NOW,
            )
            replay_summary = ResponseService(
                replay_model, now=lambda: NOW
            ).answer_panel(self.context(config), "panel-1")
        finally:
            replay_http.close()
        self.assertEqual(replay_calls, [])
        self.assertEqual(replay_summary.success_count, 2)
        self.assertEqual(replay_summary.technical_failure_count, 0)
        con = self.connection()
        try:
            self.assertEqual(
                con.execute(
                    "SELECT COUNT(*) FROM usage_ledger "
                    "WHERE study_run_id='run-1' AND provider='deepseek'"
                ).fetchone()[0],
                1,
            )
        finally:
            con.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
