# -*- coding: utf-8 -*-
"""M3 worker-chain acceptance tests with only deterministic local fixtures.

Run with: python test_research_m3_e2e.py
"""

from __future__ import annotations

import gc
import hashlib
import json
import os
import sqlite3
import tempfile
import unittest

from research.collector_service import CollectionCheckpoint
from research.config import PipelineConfig
from research.errors import ProviderError
from research.handlers import HandlerDependencies, build_handlers
from research.model_client import ModelResult
from research.repository import StudyRepository
from research.schema import apply_research_migrations
from research.worker import ResearchWorker


NOW = "2026-07-23T12:00:00Z"
QUESTION = "What makes a coffee subscription trustworthy?"


class FixedClock:
    def now(self):
        return NOW


class FixtureModelClient:
    """Exercise the real M3 services without making an external request."""

    def __init__(
        self,
        run_id,
        stage,
        technical_member_ids,
        stage_calls,
        technical_error_code="authentication_failed",
    ):
        self.study_run_id = run_id
        self.stage = stage
        self.technical_member_ids = frozenset(technical_member_ids)
        self.stage_calls = stage_calls
        self.technical_error_code = technical_error_code

    def generate_json_many(self, keyed_requests):
        self.stage_calls.append("answering")
        for member_id, request in keyed_requests:
            if member_id in self.technical_member_ids:
                yield member_id, ProviderError(
                    self.technical_error_code,
                    False,
                    self.technical_error_code,
                )
                continue
            persona_type = "custom"
            yield member_id, ModelResult(
                {
                    "response_status": "success",
                    "response_text": "I need transparent terms and checkable proof.",
                    "confidence": "medium",
                    "evidence_refs": [],
                    "uncertainty": None,
                    "dynamic_viewpoint_tags": ["transparent proof"],
                    "persona_type": persona_type,
                },
                10,
                5,
                f"fixture-{request.call_key}",
            )

    def generate_json(self, request):
        self.stage_calls.append(self.stage)
        if self.stage == "building_panel":
            return ModelResult(
                {"relevant": True, "score": 0.9}, 2, 1, "fixture-panel"
            )
        if self.stage != "synthesizing":
            raise AssertionError(f"unexpected single model call in {self.stage}")
        payload = json.loads(request.messages[1]["content"])
        response_ids = [
            item["response_id"]
            for item in payload["successful_simulated_responses"]
        ]
        count = len(response_ids)
        return ModelResult(
            {
                "core_judgment": "Trust depends on transparent terms and proof.",
                "findings": [
                    {
                        "finding_id": "transparent-proof",
                        "finding_kind": "user_defined_persona_signal",
                        "statement": "Successful responses ask for transparent proof.",
                        "business_implication": (
                            "The report should put checkable terms beside each claim."
                        ),
                        "evidence_status": "limited",
                        "response_links": [
                            {"response_id": response_id, "link_type": "supports"}
                            for response_id in response_ids[:8]
                        ],
                        "evidence_links": [],
                        "persona_type_breakdown": {"real": 0, "custom": count},
                        "scope_text": (
                            f"Applies only to the {count} successful simulated responses."
                        ),
                    }
                ],
                "viewpoint_groups": [
                    {
                        "label": "transparent proof",
                        "response_ids": response_ids[:1],
                    }
                ],
                "recommended_actions": [
                    "The product should show checkable terms beside each claim."
                ],
                "research_boundaries": [
                    "Technical failures are excluded from the denominator."
                ],
            },
            20,
            10,
            "fixture-report",
        )


class M3WorkerE2ETests(unittest.TestCase):
    def setUp(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        temp_root = os.path.join(repo_root, ".local")
        os.makedirs(temp_root, exist_ok=True)
        descriptor, self.path = tempfile.mkstemp(
            prefix="mp-m3-e2e-", suffix=".db", dir=temp_root
        )
        os.close(descriptor)
        self.config = PipelineConfig.load()
        self.clock = FixedClock()
        self.repo = StudyRepository(self.path)
        self._create_database()

    def tearDown(self):
        gc.collect()
        for suffix in ("", "-wal", "-shm"):
            target = self.path + suffix
            if os.path.exists(target):
                os.remove(target)

    def connect(self):
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        return con

    def _create_database(self):
        con = self.connect()
        try:
            con.execute(
                "CREATE TABLE app_users("
                "id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,"
                "password_hash TEXT NOT NULL,is_verified INTEGER NOT NULL DEFAULT 0,"
                "preferred_locale TEXT,created_at TEXT NOT NULL)"
            )
            con.execute(
                "CREATE TABLE user_reports("
                "id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,"
                "query TEXT NOT NULL,report_json TEXT NOT NULL,"
                "source_locale TEXT NOT NULL DEFAULT 'en',source_hash TEXT,"
                "localization_schema TEXT,created_at TEXT NOT NULL)"
            )
            con.execute(
                "INSERT INTO app_users(id,email,password_hash,is_verified,created_at) "
                "VALUES(1,'m3-e2e@example.invalid','fixture',1,?)",
                (NOW,),
            )
            con.commit()
            apply_research_migrations(con)
        finally:
            con.close()

    def seed_run(self, key, persona_count):
        run_id = f"run-{key}"
        required_ids = [f"{run_id}-persona-{index:03d}" for index in range(1, persona_count + 1)]
        plan = {
            "research_question": QUESTION,
            "output_locale": "en",
            "target_constraints": [],
            "required_persona_ids": required_ids,
            "config_version": self.config.config_version,
        }
        encoded_plan = json.dumps(
            plan, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        con = self.connect()
        try:
            draft_id = f"draft-{key}"
            con.execute(
                "INSERT INTO study_drafts("
                "id,user_id,status,query,plan_json,created_at,updated_at) "
                "VALUES(?,1,'confirmed',?,?,?,?)",
                (draft_id, QUESTION, encoded_plan, NOW, NOW),
            )
            con.execute(
                "INSERT INTO study_runs("
                "id,user_id,draft_id,idempotency_key,status,current_step,plan_json,"
                "config_version,execution_mode,created_at,updated_at) "
                "VALUES(?,1,?,?,'building_panel','building_panel',?,?,'production',?,?)",
                (
                    run_id,
                    draft_id,
                    f"m3-e2e-{key}",
                    encoded_plan,
                    self.config.config_version,
                    NOW,
                    NOW,
                ),
            )
            query_plan = {
                "research_question": QUESTION,
                "requested_sources": [
                    {"platform": "rednote", "is_evidence_source": True}
                ],
                "target_constraints": [],
                "persona_dimension_schema": [
                    {
                        "key": "trust_signal",
                        "label": "信任信号",
                        "description": "本人明确表达的信任判断依据",
                        "value_type": "multi_label",
                        "evidence_rule": "只依据本人公开表达，缺失时为 NA",
                        "allow_na": True,
                    }
                ],
                "search_directions": [
                    {
                        "direction_id": "direction-1",
                        "keyword": "咖啡 订阅 信任",
                        "intent_internal": "寻找订阅服务信任判断",
                        "expected_signal_internal": "透明条款与可核验依据",
                        "initial_priority": 1,
                    }
                ],
            }
            collection_checkpoint = CollectionCheckpoint(
                schema_version=4,
                direction_state={
                    "direction-1": {
                        "search_cursor": None,
                        "search_pages": 1,
                        "discovered_post_ids": [],
                        "attempted_post_ids": [],
                        "processed_post_ids": [],
                        "frontier_post_ids": [],
                        "frontier_has_more": False,
                        "provider_calls": 0,
                        "usable_unique_personas": 0,
                        "source_exhausted": True,
                    }
                },
                post_state={},
                observed_account_ids=(),
                candidate_profile_state={},
                provisional_persona_ids=(),
                processed_post_count=0,
                comment_page_count=0,
                stop_reason="evidence_exhausted",
                provider_calls_made=0,
                model_calls_made=0,
                recoverable_content_failure_count=0,
                safe_source_observation_count=0,
                started_at=NOW,
                direction_history=(
                    {
                        "direction_id": "direction-1",
                        "keyword": query_plan["search_directions"][0][
                            "keyword"
                        ],
                        "priority": 1,
                        "status": "exhausted",
                    },
                ),
                work_unit_state={
                    "search:direction-1:0": {
                        "kind": "search",
                        "status": "exhausted",
                        "retry_cycle": 0,
                        "transient_failure_count": 0,
                        "next_retry_at": None,
                        "last_safe_failure_class": None,
                    }
                },
                provider_circuit_state={
                    provider: {
                        "state": "closed",
                        "open_round": 0,
                        "next_probe_at": None,
                        "probe_work_unit_hash": None,
                        "transient_events": [],
                    }
                    for provider in ("tikhub", "deepseek")
                },
                expansion_round=0,
                planner_exhausted=True,
            ).to_dict()
            for step_name in ("collecting", "screening"):
                checkpoint = (
                    {
                        "schema_version": 3,
                        "query_plan": query_plan,
                        "collection_checkpoint": collection_checkpoint,
                    }
                    if step_name == "collecting"
                    else {
                        "schema_version": 1,
                        "source_step": "collecting",
                        "collection_stop_reason": "evidence_exhausted",
                        "query_plan": query_plan,
                        "observation_ids": [],
                        "persona_ids": [],
                        "observation_count": 0,
                        "persona_count": 0,
                        "used_mock": False,
                    }
                )
                con.execute(
                    "INSERT INTO study_steps("
                    "id,study_run_id,step_name,status,idempotency_key,checkpoint_json,"
                    "attempt_count,created_at,updated_at) "
                    "VALUES(?,?,?,'completed',?,?,1,?,?)",
                    (
                        f"step-{run_id}-{step_name}",
                        run_id,
                        step_name,
                        f"{run_id}:{step_name}",
                        json.dumps(checkpoint, sort_keys=True),
                        NOW,
                        NOW,
                    ),
                )
            for index, persona_id in enumerate(required_ids, start=1):
                version_id = f"{persona_id}-version-1"
                profile = {
                    "name": f"Synthetic Persona {index}",
                    "description": "Cares about transparent coffee subscription proof.",
                    "provided_facts": ["Uses a user-defined research persona."],
                }
                con.execute(
                    "INSERT INTO personas("
                    "id,persona_type,owner_user_id,source_platform,source_account_id,"
                    "source_origin,availability_status,created_at,updated_at) "
                    "VALUES(?,'custom',1,NULL,NULL,'custom','active',?,?)",
                    (persona_id, NOW, NOW),
                )
                digest = hashlib.sha256(persona_id.encode("utf-8")).hexdigest()
                con.execute(
                    "INSERT INTO persona_versions("
                    "id,persona_id,version_no,profile_json,evidence_digest,quality_json,"
                    "created_reason,created_at) VALUES(?,?,1,?,?,?,'user_edit',?)",
                    (
                        version_id,
                        persona_id,
                        json.dumps(profile, ensure_ascii=False, sort_keys=True),
                        digest,
                        json.dumps({"score": 0.8}),
                        NOW,
                    ),
                )
            con.commit()
        finally:
            con.close()
        return run_id, plan

    def seed_global_real_persona(self, persona_id):
        profile = {
            "stable_fields": {"nickname": "global related"},
            "interest_signals": [QUESTION],
        }
        con = self.connect()
        try:
            con.execute(
                "INSERT INTO personas("
                "id,persona_type,source_platform,source_account_id,"
                "source_origin,availability_status,created_at,updated_at"
                ") VALUES(?,'real','rednote',?,'realtime','active',?,?)",
                (persona_id, f"acct-{persona_id}", NOW, NOW),
            )
            digest = hashlib.sha256(persona_id.encode("utf-8")).hexdigest()
            con.execute(
                "INSERT INTO persona_versions("
                "id,persona_id,version_no,profile_json,evidence_digest,"
                "quality_json,created_reason,created_at"
                ") VALUES(?,?,1,?,?,?,'real_evidence',?)",
                (
                    f"{persona_id}-version-1",
                    persona_id,
                    json.dumps(profile, ensure_ascii=False, sort_keys=True),
                    digest,
                    json.dumps({"score": 0.9}),
                    NOW,
                ),
            )
            con.commit()
        finally:
            con.close()

    def dependencies(
        self,
        technical_member_ids,
        stage_calls,
        technical_error_code="authentication_failed",
    ):
        return HandlerDependencies(
            repository=self.repo,
            clock=self.clock,
            model_client_factory=lambda run_id, stage: FixtureModelClient(
                run_id,
                stage,
                technical_member_ids,
                stage_calls,
                technical_error_code,
            ),
            rednote_client_factory=lambda _run_id, _stage: object(),
            query_planner_factory=lambda _model, _run_id: object(),
            evidence_service_factory=lambda: object(),
            persona_service_factory=lambda: object(),
            collector_factory=lambda **_kwargs: object(),
            enable_m3=True,
        )

    def worker(
        self,
        technical_member_ids=(),
        stage_calls=None,
        technical_error_code="authentication_failed",
    ):
        stage_calls = stage_calls if stage_calls is not None else []
        handlers = build_handlers(
            self.dependencies(
                technical_member_ids,
                stage_calls,
                technical_error_code,
            )
        )
        return ResearchWorker(
            self.repo,
            self.config,
            handlers,
            "m3-e2e-worker",
            self.clock,
        )

    def run_to_terminal(self, worker, run_id, maximum=3):
        outcomes = []
        for _ in range(maximum):
            outcomes.append(worker.run_once())
            run = self.repo.get_run_for_user(1, run_id)
            if run["status"] in {"report_ready", "failed", "cancelled"}:
                return outcomes, run
        self.fail(f"run did not become terminal: {run!r}")

    def test_thirty_seven_panel_with_three_technical_failures_reports_real_denominator(self):
        run_id, _plan = self.seed_run("partial", 37)
        technical = {"P035", "P036", "P037"}
        stage_calls = []

        outcomes, run = self.run_to_terminal(
            self.worker(technical, stage_calls), run_id
        )

        con = self.connect()
        try:
            snapshot = con.execute(
                "SELECT actual_size FROM study_panel_snapshots WHERE study_run_id=?",
                (run_id,),
            ).fetchone()
            response_counts = dict(
                con.execute(
                    "SELECT response_status,COUNT(*) FROM persona_responses "
                    "WHERE study_run_id=? GROUP BY response_status",
                    (run_id,),
                ).fetchall()
            )
            user_report = con.execute(
                "SELECT report_json FROM user_reports WHERE id=?", (run["report_id"],)
            ).fetchone()
            report_count = con.execute(
                "SELECT COUNT(*) FROM report_versions WHERE study_run_id=?", (run_id,)
            ).fetchone()[0]
        finally:
            con.close()

        projected = json.loads(user_report["report_json"])
        self.assertEqual(outcomes, ["completed", "completed", "completed"])
        self.assertEqual(run["status"], "report_ready")
        self.assertEqual(snapshot["actual_size"], 37)
        self.assertEqual(response_counts, {"success": 34, "technical_failure": 3})
        self.assertEqual(projected["viewpoint_stats"]["denominator"], 34)
        self.assertEqual(
            sum(group["count"] for group in projected["viewpoint_stats"]["groups"]),
            34,
        )
        self.assertEqual(report_count, 1)
        self.assertIn("answering", stage_calls)
        self.assertIn("synthesizing", stage_calls)

    def test_transient_answer_outage_pauses_without_exhausting_the_panel(self):
        run_id, _plan = self.seed_run("answer-outage", 10)
        stage_calls = []
        requested_members = []

        class TransientAnswerClient(FixtureModelClient):
            def generate_json_many(inner_self, keyed_requests):
                stage_calls.append("answering")
                for member_id, _request in keyed_requests:
                    requested_members.append(member_id)
                    yield member_id, ProviderError("timeout", True, "timeout")

        base = self.dependencies((), stage_calls)

        def model_client_factory(claimed_run_id, stage):
            if stage == "answering":
                return TransientAnswerClient(
                    claimed_run_id, stage, (), stage_calls
                )
            return FixtureModelClient(claimed_run_id, stage, (), stage_calls)

        deps = HandlerDependencies(
            repository=base.repository,
            clock=base.clock,
            model_client_factory=model_client_factory,
            rednote_client_factory=base.rednote_client_factory,
            query_planner_factory=base.query_planner_factory,
            evidence_service_factory=base.evidence_service_factory,
            persona_service_factory=base.persona_service_factory,
            collector_factory=base.collector_factory,
            enable_m3=True,
        )
        worker = ResearchWorker(
            self.repo,
            self.config,
            build_handlers(deps),
            "m3-e2e-worker",
            self.clock,
        )

        self.assertEqual(worker.run_once(), "completed")
        self.assertEqual(worker.run_once(), "retry_wait")

        run = self.repo.get_run_for_user(1, run_id)
        con = self.connect()
        try:
            response_counts = dict(
                con.execute(
                    "SELECT response_status,COUNT(*) FROM persona_responses "
                    "WHERE study_run_id=? GROUP BY response_status",
                    (run_id,),
                ).fetchall()
            )
            step = con.execute(
                "SELECT status,error_code,available_at FROM study_steps "
                "WHERE study_run_id=? AND step_name='answering'",
                (run_id,),
            ).fetchone()
        finally:
            con.close()

        self.assertEqual(requested_members, ["P001", "P002", "P003"])
        self.assertEqual(response_counts, {"pending": 7, "retry_wait": 3})
        self.assertEqual((run["status"], run["current_step"]), ("answering", "answering"))
        self.assertEqual(run["error_code"], "source_temporarily_unavailable")
        self.assertEqual(
            tuple(step),
            (
                "retry_wait",
                "source_temporarily_unavailable",
                "2026-07-23T12:00:30.000000Z",
            ),
        )

    def test_zero_persona_ignores_global_library_and_stops_before_answering(self):
        run_id, _plan = self.seed_run("empty", 0)
        self.seed_global_real_persona("global-related-persona")
        stage_calls = []

        outcomes, run = self.run_to_terminal(self.worker((), stage_calls), run_id)

        con = self.connect()
        try:
            snapshots = con.execute(
                "SELECT id,actual_size FROM study_panel_snapshots WHERE study_run_id=?",
                (run_id,),
            ).fetchall()
            report_count = con.execute(
                "SELECT COUNT(*) FROM report_versions WHERE study_run_id=?", (run_id,)
            ).fetchone()[0]
        finally:
            con.close()

        self.assertEqual(outcomes, ["failed"])
        self.assertEqual((run["status"], run["error_code"]), ("failed", "no_valid_persona"))
        self.assertEqual([(row["actual_size"]) for row in snapshots], [0])
        self.assertEqual(report_count, 0)
        self.assertEqual(stage_calls.count("building_panel"), 0)
        self.assertEqual(stage_calls.count("answering"), 0)
        self.assertNotIn("answering", stage_calls)
        self.assertNotIn("synthesizing", stage_calls)

    def test_all_technical_failures_fail_without_synthesis_or_report(self):
        run_id, _plan = self.seed_run("all-failed", 5)
        stage_calls = []
        technical = {f"P{index:03d}" for index in range(1, 6)}

        outcomes, run = self.run_to_terminal(
            self.worker(technical, stage_calls), run_id
        )

        con = self.connect()
        try:
            response_counts = dict(
                con.execute(
                    "SELECT response_status,COUNT(*) FROM persona_responses "
                    "WHERE study_run_id=? GROUP BY response_status",
                    (run_id,),
                ).fetchall()
            )
            report_count = con.execute(
                "SELECT COUNT(*) FROM report_versions WHERE study_run_id=?", (run_id,)
            ).fetchone()[0]
        finally:
            con.close()

        self.assertEqual(outcomes, ["completed", "failed"])
        self.assertEqual(
            (run["status"], run["error_code"]),
            ("failed", "no_successful_response"),
        )
        self.assertEqual(response_counts, {"technical_failure": 5})
        self.assertEqual(report_count, 0)
        self.assertIn("answering", stage_calls)
        self.assertNotIn("synthesizing", stage_calls)

    def test_all_quota_exhausted_responses_finish_with_frozen_profiles_and_report(self):
        run_id, _plan = self.seed_run("all-quota-exhausted", 5)
        stage_calls = []
        affected = {f"P{index:03d}" for index in range(1, 6)}

        outcomes, run = self.run_to_terminal(
            self.worker(
                affected,
                stage_calls,
                technical_error_code="payment_or_quota_exhausted",
            ),
            run_id,
            maximum=3,
        )

        con = self.connect()
        try:
            response_counts = dict(
                con.execute(
                    "SELECT response_status,COUNT(*) FROM persona_responses "
                    "WHERE study_run_id=? GROUP BY response_status",
                    (run_id,),
                ).fetchall()
            )
            error_codes = {
                row[0]
                for row in con.execute(
                    "SELECT DISTINCT error_code FROM persona_responses "
                    "WHERE study_run_id=?",
                    (run_id,),
                ).fetchall()
            }
            report_count = con.execute(
                "SELECT COUNT(*) FROM report_versions WHERE study_run_id=?",
                (run_id,),
            ).fetchone()[0]
        finally:
            con.close()

        self.assertEqual(
            outcomes,
            ["completed", "completed", "completed"],
        )
        self.assertEqual(run["status"], "report_ready")
        self.assertEqual(response_counts, {"success": 5})
        self.assertEqual(error_codes, {"payment_or_quota_exhausted"})
        self.assertEqual(report_count, 1)
        self.assertIn("answering", stage_calls)
        self.assertIn("synthesizing", stage_calls)


if __name__ == "__main__":
    unittest.main(verbosity=2)
