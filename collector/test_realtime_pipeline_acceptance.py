# -*- coding: utf-8 -*-
"""No-network acceptance for the complete realtime Persona pipeline.

Run with: python test_realtime_pipeline_acceptance.py
"""

from __future__ import annotations

import gc
import json
import os
import sqlite3
import tempfile
import unittest

import httpx
from starlette.requests import Request

from api import db as api_db
from api import studies as studies_api
from research.collector_service import RealtimeCollector
from research.config import PipelineConfig
from research.errors import ProviderError
from research.evidence import EvidenceService
from research.handlers import HandlerDependencies, build_handlers
from research.model_client import ModelResult
from research.personas import PersonaService
from research.preflight import PreflightService
from research.query_planner import (
    DirectionExpansion,
    PersonaDimension,
    QueryPlan,
    RequestedSource,
    SearchDirection,
)
from research.rednote_client import REDnoteClient
from research.repository import StudyRepository
from research.schema import apply_research_migrations
from research.worker import ResearchWorker


NOW = "2026-07-24T08:00:00Z"
AFTER_COLLECTION_RESTART = "2026-07-24T08:02:00Z"
AFTER_ANSWER_RESTART = "2026-07-24T08:04:00Z"
QUESTION = (
    "Use TikTok comments as evidence to evaluate Northstar Coffee "
    "subscriptions priced at 2691 yuan annually."
)
DIRECT_QUESTION = "How do buyers evaluate Northstar Coffee subscriptions?"


class FixedClock:
    def __init__(self, value: str):
        self.value = value

    def now(self):
        return self.value


class FixturePlanner:
    def __init__(self, calls: list[str]):
        self.calls = calls

    def plan(self, query, output_locale):
        self.calls.append(f"plan:{query}:{output_locale}")
        return QueryPlan(
            research_question=query,
            requested_sources=(RequestedSource("rednote", True),),
            target_constraints=(),
            persona_dimension_schema=(
                PersonaDimension(
                    key="trust_signal",
                    label="信任信号",
                    description="本人明确表达的订阅信任判断依据",
                    value_type="multi_label",
                    evidence_rule="只依据本人公开表达，缺失时为 NA",
                    allow_na=True,
                ),
            ),
            search_directions=(
                SearchDirection(
                    direction_id="northstar-pricing",
                    keyword="咖啡 订阅 信任",
                    intent_internal="Collect public first-person pricing evidence.",
                    expected_signal_internal="Transparent terms and checkable proof.",
                    initial_priority=1,
                ),
            ),
        )

    def expand(self, *_args, **_kwargs):
        return DirectionExpansion((), True)


class FixtureModelState:
    def __init__(self):
        self.calls: list[tuple[str, str, str]] = []
        self.answer_keys: list[str] = []
        self.interrupt_answer_once = True


class FixtureModelClient:
    """Run the real services while replacing only the external model boundary."""

    def __init__(self, run_id, stage, config, state: FixtureModelState):
        self.study_run_id = run_id
        self.stage = stage
        self.config = config
        self.state = state

    def assert_frozen_plan(self, query, output_locale):
        if query != QUESTION or output_locale != "en":
            raise ValueError("fixture model received an unfrozen plan")

    def generate_json_many(self, keyed_requests):
        yielded = 0
        for panel_member_id, request in keyed_requests:
            if self.state.interrupt_answer_once and yielded == 10:
                self.state.interrupt_answer_once = False
                raise KeyboardInterrupt("fixture restart during durable Persona answers")
            self.state.calls.append((self.stage, request.operation, request.call_key))
            self.state.answer_keys.append(panel_member_id)
            yielded += 1
            if panel_member_id in {"P028", "P029", "P030"}:
                yield panel_member_id, ProviderError(
                    "provider_unavailable", False, "provider_unavailable"
                )
                continue
            response_text = (
                "PublicAlias001 says the 2691 yuan annual price matters because "
                "I need checkable proof. I live in Shanghai."
                if panel_member_id == "P001"
                else "I need transparent annual pricing and checkable evidence for 2691 yuan."
            )
            system_prompt = request.messages[0]["content"]
            evidence_payload = system_prompt.split(
                "EVIDENCE_JSON_BEGIN\n", 1
            )[1].split("\nEVIDENCE_JSON_END", 1)[0]
            evidence_rows = json.loads(evidence_payload)
            expression_evidence = next(
                item for item in evidence_rows if "I am " in item.get("text", "")
            )
            evidence_refs = [expression_evidence["evidence_id"]]
            source_alias = (
                expression_evidence["text"].split("I am ", 1)[1].split(".", 1)[0]
            )
            if panel_member_id == "P001":
                response_text = (
                    f"{source_alias} says the 2691 yuan annual price matters because "
                    "I need checkable proof. I live in Shanghai."
                )
            yield panel_member_id, ModelResult(
                {
                    "response_status": "success",
                    "response_text": response_text,
                    "confidence": "medium",
                    "evidence_refs": evidence_refs,
                    "uncertainty": None,
                    "dynamic_viewpoint_tags": ["transparent annual pricing"],
                    "persona_type": "real",
                },
                10,
                5,
                f"fixture-{request.call_key}",
            )

    def generate_json(self, request):
        self.state.calls.append((self.stage, request.operation, request.call_key))
        if self.stage == "collecting" and request.operation == "candidate_profile_batch":
            payload = json.loads(request.messages[1]["content"])
            profiles = []
            for candidate in payload["candidates"]:
                expression_ref = candidate["expressions"][0]["evidence_ref"]
                profiles.append(
                    {
                        "candidate_id": candidate["candidate_id"],
                        "validity": "usable",
                        "reason_code": "meaningful_expression",
                        "evidence_depth": "thin",
                        "cohort_eligibility": "evidenced",
                        "dimension_values": [
                            {
                                "dimension_key": "trust_signal",
                                "value": ["transparent annual pricing"],
                                "status": "evidenced",
                                "confidence": "high",
                                "evidence_refs": [expression_ref],
                            }
                        ],
                    }
                )
            return ModelResult(
                {"profiles": profiles},
                2,
                1,
                f"fixture-{request.call_key}",
            )
        if self.stage in {"collecting", "building_panel"}:
            return ModelResult(
                {
                    "relevant": True,
                    "constraints_supported": True,
                    "reason_code": "relevant",
                },
                2,
                1,
                f"fixture-{request.call_key}",
            )
        if self.stage != "synthesizing":
            raise AssertionError(f"unexpected model stage: {self.stage}")
        payload = json.loads(request.messages[1]["content"])
        responses = payload["successful_simulated_responses"]
        response_ids = [item["response_id"] for item in responses]
        evidence_ids = [
            evidence_id
            for item in responses
            for evidence_id in item["evidence_ids"]
        ]
        return ModelResult(
            {
                "core_judgment": (
                    "Northstar Coffee trust depends on transparent annual pricing "
                    "and checkable evidence for 2691 yuan."
                ),
                "findings": [
                    {
                        "finding_id": "transparent-annual-pricing",
                        "finding_kind": "real_user_finding",
                        "statement": (
                            "Successful responses ask for transparent annual pricing "
                            "and checkable evidence for 2691 yuan."
                        ),
                        "business_implication": (
                            "Show the complete 2691 yuan annual price beside proof."
                        ),
                        "evidence_status": "supported" if evidence_ids else "limited",
                        "response_links": [
                            {"response_id": response_id, "link_type": "supports"}
                            for response_id in response_ids
                        ],
                        "evidence_links": (
                            [{"evidence_id": evidence_ids[0], "link_type": "supports"}]
                            if evidence_ids
                            else []
                        ),
                        "persona_type_breakdown": {
                            "real": len(response_ids),
                            "custom": 0,
                        },
                        "scope_text": (
                            f"Applies to the {len(response_ids)} successful "
                            "simulated Persona responses."
                        ),
                    }
                ],
                "viewpoint_groups": [
                    {
                        "label": "transparent annual pricing",
                        "response_ids": response_ids,
                    }
                ],
                "recommended_actions": [
                    "Show the complete 2691 yuan annual price beside checkable proof."
                ],
                "research_boundaries": [
                    "Three technical failures are excluded from the denominator."
                ],
            },
            20,
            10,
            f"fixture-{request.call_key}",
        )


class InterruptAfterDurableSearch:
    def __init__(self, client, control):
        self.client = client
        self.control = control

    def __getattr__(self, name):
        return getattr(self.client, name)

    def search_posts(self, direction, cursor, call_key):
        result = self.client.search_posts(direction, cursor, call_key)
        if self.control["interrupt_search_once"]:
            self.control["interrupt_search_once"] = False
            raise KeyboardInterrupt("fixture restart after durable REDnote search")
        return result


class RealtimePipelineAcceptanceTests(unittest.TestCase):
    def setUp(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        local_root = os.path.join(repo_root, ".local")
        os.makedirs(local_root, exist_ok=True)
        descriptor, self.db_path = tempfile.mkstemp(
            prefix="mp-realtime-acceptance-", suffix=".db", dir=local_root
        )
        os.close(descriptor)
        self.config = PipelineConfig.load()
        self.repo = StudyRepository(self.db_path)
        self.model_state = FixtureModelState()
        self.planner_calls: list[str] = []
        self.rednote_http_requests: list[httpx.Request] = []
        self.control = {"interrupt_search_once": True}
        self._original_api_db_path = api_db.DB_PATH
        api_db.DB_PATH = self.db_path
        self._create_empty_database()

    def tearDown(self):
        api_db.DB_PATH = self._original_api_db_path
        gc.collect()
        for suffix in ("", "-wal", "-shm"):
            target = self.db_path + suffix
            if os.path.exists(target):
                os.remove(target)

    def connect(self):
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        return con

    def _create_empty_database(self):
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
                "INSERT INTO app_users(id,email,password_hash,is_verified,preferred_locale,created_at) "
                "VALUES(1,'acceptance@example.invalid','fixture',1,'en',?)",
                (NOW,),
            )
            con.commit()
            apply_research_migrations(con)
        finally:
            con.close()

    @staticmethod
    def _post_payload(index: int):
        account_id = f"account-{index:03d}"
        alias = f"PublicAlias{index:03d}"
        text = (
            f"I am {alias}. Northstar Coffee subscription transparent annual "
            "price is 2691 yuan. IP属地: Shanghai. "
            f"https://www.xiaohongshu.com/explore/post-{index:03d}"
        )
        return {
            "id": f"post-{index:03d}",
            "title": "Northstar Coffee transparent annual pricing",
            "desc": text,
            "topics": [],
            "create_time": 1784870400 + index,
            "share_url": f"https://www.xiaohongshu.com/explore/post-{index:03d}",
            "user": {"userid": account_id, "nickname": alias},
        }

    def _rednote_transport(self, request):
        self.rednote_http_requests.append(request)
        path = request.url.path
        if path.endswith("search_notes"):
            return httpx.Response(
                200,
                json={
                    "code": 200,
                    "message": "fixture",
                    "data": {
                        "search_id": "search-fixture",
                        "search_session_id": "session-fixture",
                        "has_more": False,
                        "data": {
                            "items": [
                                {"note": self._post_payload(index)}
                                for index in range(1, 38)
                            ]
                        },
                    },
                },
            )
        if path.endswith(("get_image_note_detail", "get_video_note_detail")):
            post_id = request.url.params["note_id"]
            index = int(post_id.rsplit("-", 1)[1])
            post = self._post_payload(index)
            return httpx.Response(
                200,
                json={
                    "code": 200,
                    "message": "fixture",
                    "data": {
                        "data": [
                            {
                                "note_list": [post],
                                "user": {
                                    "userid": f"account-{index:03d}",
                                    "nickname": f"PublicAlias{index:03d}",
                                    "desc": "Northstar Coffee subscriber with public text evidence.",
                                    "ip_location": "Shanghai",
                                    "fans": 10 + index,
                                    "follows": 3,
                                    "liked_count": 20,
                                },
                            }
                        ]
                    },
                },
            )
        if path.endswith("get_note_comments"):
            return httpx.Response(
                200,
                json={
                    "code": 200,
                    "message": "fixture",
                    "data": {
                        "data": {"comments": [], "cursor": None, "has_more": False}
                    },
                },
            )
        raise AssertionError(f"unexpected REDnote request: {path}")

    def _dependencies(self, repo, clock, *, interrupt_search):
        rednote_http = httpx.Client(
            transport=httpx.MockTransport(self._rednote_transport)
        )

        def rednote_factory(run_id, stage):
            client = REDnoteClient(
                repository=repo,
                config=self.config,
                study_run_id=run_id,
                stage=stage,
                http_client=rednote_http,
                api_key="fixture-rednote-key",
                now=clock.now,
            )
            if interrupt_search:
                return InterruptAfterDurableSearch(client, self.control)
            return client

        return HandlerDependencies(
            repository=repo,
            clock=clock,
            model_client_factory=lambda run_id, stage: FixtureModelClient(
                run_id, stage, self.config, self.model_state
            ),
            rednote_client_factory=rednote_factory,
            query_planner_factory=lambda _model, _run_id: FixturePlanner(
                self.planner_calls
            ),
            evidence_service_factory=lambda: EvidenceService(self.db_path),
            persona_service_factory=lambda: PersonaService(self.db_path),
            collector_factory=lambda **kwargs: RealtimeCollector(**kwargs),
            enable_m3=True,
        )

    def _worker(self, repo, clock, worker_id, *, interrupt_search=False):
        return ResearchWorker(
            repo,
            self.config,
            build_handlers(
                self._dependencies(repo, clock, interrupt_search=interrupt_search)
            ),
            worker_id,
            clock,
        )

    @staticmethod
    def _request():
        return Request(
            {
                "type": "http",
                "method": "GET",
                "path": "/",
                "headers": [(b"accept-language", b"en")],
            }
        )

    def test_empty_database_applies_all_research_migrations(self):
        con = self.connect()
        try:
            versions = [
                row[0]
                for row in con.execute(
                    "SELECT version FROM schema_migrations ORDER BY version"
                ).fetchall()
            ]
        finally:
            con.close()
        self.assertEqual(versions, [1, 2, 3, 4, 5, 6, 7, 8])

    def test_full_pipeline_restarts_idempotently_and_projects_traceable_safe_output(self):
        preflight = PreflightService(self.repo, self.config.config_version)
        created = preflight.create(1, QUESTION, "en", NOW)
        self.assertEqual(created.status, "source_confirmation_required")
        unclear = preflight.decide(1, created.draft_id, "unclear", NOW)
        self.assertEqual(unclear.status, "source_confirmation_required")
        accepted = preflight.decide(1, created.draft_id, "accept_rednote", NOW)
        self.assertEqual(accepted.status, "plan_ready")
        self.assertEqual(accepted.plan["requested_sources"], ["rednote"])
        self.assertEqual(accepted.plan["research_question"], QUESTION)
        con = self.connect()
        try:
            confirmation_json = con.execute(
                "SELECT source_confirmation_json FROM study_drafts WHERE id=?",
                (created.draft_id,),
            ).fetchone()[0]
        finally:
            con.close()
        confirmation = json.loads(confirmation_json)
        self.assertIs(confirmation["prompted_once"], True)
        self.assertEqual(confirmation["last_decision"], "accept_rednote")
        self.assertEqual(confirmation["final_decision"], "accept_rednote")

        run = self.repo.confirm_draft(
            1,
            created.draft_id,
            accepted.plan,
            "acceptance-submit-key",
            "production",
            NOW,
        )
        replayed = self.repo.confirm_draft(
            1,
            created.draft_id,
            accepted.plan,
            "acceptance-submit-key",
            "production",
            NOW,
        )
        self.assertEqual(replayed["id"], run["id"])
        self.assertEqual(self.repo.count_runs(1), 1)

        first_clock = FixedClock(NOW)
        first_worker = self._worker(
            self.repo,
            first_clock,
            "acceptance-collect-first",
            interrupt_search=True,
        )
        try:
            first_result = first_worker.run_once()
        except KeyboardInterrupt:
            pass
        else:
            self.fail(
                "collection restart seam was not reached: "
                f"result={first_result!r}, "
                f"run={self.repo.get_run_for_user(1, run['id'])!r}, "
                f"planner_calls={self.planner_calls!r}, "
                f"rednote_http={len(self.rednote_http_requests)}"
            )
        self.assertEqual(len(self.planner_calls), 1)
        self.assertEqual(len(self.rednote_http_requests), 1)

        recovered_repo = StudyRepository(self.db_path)
        recovered_clock = FixedClock(AFTER_COLLECTION_RESTART)
        recovered_worker = self._worker(
            recovered_repo,
            recovered_clock,
            "acceptance-after-collect-restart",
        )
        completed_stages = []
        for _ in range(8):
            try:
                completed_stages.append(recovered_worker.run_once())
            except KeyboardInterrupt:
                break
        else:
            self.fail(
                "answer restart seam was not reached within eight worker passes: "
                f"run={recovered_repo.get_run_for_user(1, run['id'])!r}, "
                f"model_calls={self.model_state.calls[-8:]!r}"
            )
        self.assertTrue(completed_stages)
        self.assertEqual(set(completed_stages), {"completed"})
        self.assertEqual(len(self.planner_calls), 1)
        con = self.connect()
        try:
            completed_before_restart = con.execute(
                "SELECT COUNT(*) FROM persona_responses WHERE study_run_id=? "
                "AND response_status='success'",
                (run["id"],),
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(completed_before_restart, 10)

        answer_repo = StudyRepository(self.db_path)
        answer_clock = FixedClock(AFTER_ANSWER_RESTART)
        answer_worker = self._worker(
            answer_repo,
            answer_clock,
            "acceptance-after-answer-restart",
        )
        answer_result = answer_worker.run_once()
        if answer_result != "completed":
            self.fail(
                "answer recovery did not complete: "
                f"result={answer_result!r}, "
                f"run={answer_repo.get_run_for_user(1, run['id'])!r}, "
                f"answer_key_count={len(self.model_state.answer_keys)}"
            )
        synthesis_result = answer_worker.run_once()
        if synthesis_result != "completed":
            self.fail(
                "synthesis did not publish: "
                f"result={synthesis_result!r}, "
                f"run={answer_repo.get_run_for_user(1, run['id'])!r}"
            )
        final_run = answer_repo.get_run_for_user(1, run["id"])
        self.assertEqual(final_run["status"], "report_ready")
        self.assertEqual(len(self.model_state.answer_keys), 37)
        self.assertEqual(len(set(self.model_state.answer_keys)), 37)

        con = self.connect()
        try:
            snapshot = con.execute(
                "SELECT * FROM study_panel_snapshots WHERE study_run_id=?",
                (run["id"],),
            ).fetchone()
            response_counts = dict(
                con.execute(
                    "SELECT response_status,COUNT(*) FROM persona_responses "
                    "WHERE study_run_id=? GROUP BY response_status",
                    (run["id"],),
                ).fetchall()
            )
            observations = con.execute(
                "SELECT COUNT(*) FROM study_source_observations WHERE study_run_id=?",
                (run["id"],),
            ).fetchone()[0]
            panel_trace_count = con.execute(
                "SELECT COUNT(*) FROM study_panel_members pm "
                "JOIN persona_versions pv ON pv.id=pm.persona_version_id "
                "AND pv.persona_id=pm.persona_id WHERE pm.panel_snapshot_id=?",
                (snapshot["id"],),
            ).fetchone()[0]
            finding_trace = con.execute(
                "SELECT COUNT(DISTINCT f.id),COUNT(DISTINCT flr.response_id),"
                "COUNT(DISTINCT fle.evidence_id) FROM findings f "
                "LEFT JOIN finding_links flr ON flr.finding_id=f.id "
                "AND flr.response_id IS NOT NULL "
                "LEFT JOIN finding_links fle ON fle.finding_id=f.id "
                "AND fle.evidence_id IS NOT NULL WHERE f.study_run_id=?",
                (run["id"],),
            ).fetchone()
            raw_report = con.execute(
                "SELECT report_json FROM user_reports WHERE id=?",
                (final_run["report_id"],),
            ).fetchone()[0]
            first_success = con.execute(
                "SELECT persona_id,evidence_refs_json FROM persona_responses "
                "WHERE study_run_id=? AND response_status='success' "
                "ORDER BY panel_member_id LIMIT 1",
                (run["id"],),
            ).fetchone()
            first_persona_id = first_success["persona_id"]
            evidence_id = json.loads(first_success["evidence_refs_json"])[0]
            all_source_ids = [
                row[0]
                for row in con.execute(
                    "SELECT source_account_id FROM personas WHERE persona_type='real'"
                ).fetchall()
            ]
        finally:
            con.close()

        report = json.loads(raw_report)
        operations = []
        for provider_request in self.rednote_http_requests:
            path = provider_request.url.path
            if path.endswith("search_notes"):
                operations.append("search_posts")
            elif path.endswith("get_image_note_detail"):
                operations.append("fetch_post")
            elif path.endswith("get_note_comments"):
                operations.append("fetch_comments")
        self.assertEqual(
            operations[:3],
            ["search_posts", "fetch_post", "fetch_comments"],
        )
        self.assertNotEqual(operations[:10], ["search_posts"] * 10)
        self.assertEqual(snapshot["actual_size"], 37)
        self.assertEqual(response_counts, {"success": 34, "technical_failure": 3})
        self.assertEqual(report["viewpoint_stats"]["denominator"], 34)
        self.assertEqual(
            sum(group["count"] for group in report["viewpoint_stats"]["groups"]),
            34,
        )
        self.assertGreater(observations, 0)
        self.assertEqual(panel_trace_count, 37)
        self.assertEqual(tuple(finding_trace), (1, 34, 1))

        request = self._request()
        user = {"id": 1, "preferred_locale": "en"}
        panel = studies_api.study_panel(run["id"], request, user)
        responses = studies_api.study_responses(
            run["id"], request, cursor=None, limit=25, user=user
        )
        evidence = studies_api.study_evidence(
            run["id"], evidence_id, request, user
        )
        public_payload = {
            "panel": panel,
            "responses": responses,
            "evidence": evidence,
            "report": report,
        }
        serialized = json.dumps(public_payload, ensure_ascii=False)
        self.assertIn("2691", serialized)
        self.assertNotIn(first_persona_id, serialized)
        for source_id in all_source_ids:
            self.assertNotIn(source_id, serialized)
        for forbidden in (
            *[f"PublicAlias{index:03d}" for index in range(1, 38)],
            "Shanghai",
            "xiaohongshu.com",
            "https://",
        ):
            self.assertNotIn(forbidden, serialized)
        self.assertEqual(panel["actual_size"], 37)
        self.assertEqual(len(panel["members"]), 37)
        self.assertTrue(all(set(item).isdisjoint({"persona_id", "persona_version_id"}) for item in panel["members"]))
        self.assertEqual(evidence["evidence_id"], evidence_id)

    def test_decline_creates_no_run_and_cancel_starts_no_provider_or_model_call(self):
        preflight = PreflightService(self.repo, self.config.config_version)
        declined_draft = preflight.create(
            1, "Use Weibo posts as evidence for Northstar Coffee", "en", NOW
        )
        declined = preflight.decide(
            1, declined_draft.draft_id, "decline", NOW
        )
        self.assertEqual(declined.status, "declined")
        self.assertEqual(self.repo.count_runs(1), 0)

        ready = preflight.create(1, DIRECT_QUESTION, "en", NOW)
        self.assertEqual(ready.status, "plan_ready")
        run = self.repo.confirm_draft(
            1,
            ready.draft_id,
            ready.plan,
            "cancel-submit-key",
            "production",
            NOW,
        )
        calls_before = (len(self.rednote_http_requests), len(self.model_state.calls))
        cancelled = self.repo.request_cancel(1, run["id"], NOW)
        self.assertEqual(cancelled["status"], "cancel_requested")
        clock = FixedClock(NOW)
        worker = self._worker(self.repo, clock, "acceptance-cancelled")
        self.assertEqual(worker.run_once(), "cancelled")
        self.assertEqual(
            (len(self.rednote_http_requests), len(self.model_state.calls)),
            calls_before,
        )
        self.assertEqual(self.repo.count_provider_calls(run["id"]), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
