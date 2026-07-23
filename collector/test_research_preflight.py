# -*- coding: utf-8 -*-
"""Preflight and Query Planner contracts. Run with: python test_research_preflight.py"""

import json
import os
import sqlite3
import tempfile
import unittest
import uuid
from datetime import datetime, timezone
from unittest.mock import patch

import httpx

_HANDLE = tempfile.NamedTemporaryFile(
    prefix="mp-research-preflight-", suffix=".db", delete=False
)
_HANDLE.close()
os.environ["APP_DB"] = _HANDLE.name

from fastapi.testclient import TestClient

from api import app as app_mod
from api import db, security
from research.config import PipelineConfig
from research.errors import ProviderError
from research.model_client import ModelClient, ModelRequest, ModelResult
from research.preflight import (
    DraftDecisionConflict,
    PreflightService,
)
from research.query_planner import QueryPlanner
from research.repository import LeaseOwnershipError, StudyRepository
from research.schema import apply_research_migrations


NOW = datetime(2026, 7, 22, 12, 0, tzinfo=timezone.utc)
CONFIG_VERSION = PipelineConfig.load().config_version
MAX_TOKENS = PipelineConfig.load().query_planner.max_tokens
DEFAULT_QUERY = "How do families evaluate Tesla Model Y safety?"


def _count_rows(path, table):
    con = sqlite3.connect(path)
    try:
        return con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        con.close()


def _create_research_db():
    local_root = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".local"
    )
    os.makedirs(local_root, exist_ok=True)
    descriptor, path = tempfile.mkstemp(
        prefix="mp-query-planner-", suffix=".db", dir=local_root
    )
    os.close(descriptor)
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        con.execute(
            "CREATE TABLE app_users("
            "id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,"
            "password_hash TEXT NOT NULL,is_verified INTEGER NOT NULL DEFAULT 0,"
            "created_at TEXT NOT NULL)"
        )
        con.execute(
            "INSERT INTO app_users(id,email,password_hash,is_verified,created_at) "
            "VALUES(1,'planner@example.invalid','fixture',1,?)",
            (NOW.isoformat(),),
        )
        con.commit()
        apply_research_migrations(con)
    finally:
        con.close()
    return path


def _fetch_one(path, sql, parameters=()):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute(sql, parameters).fetchone()
        return dict(row) if row is not None else None
    finally:
        con.close()


class RecordingModelClient:
    def __init__(
        self,
        study_run_id,
        stage,
        outputs,
        *,
        frozen_query=DEFAULT_QUERY,
        output_locale="en",
    ):
        self.study_run_id = study_run_id
        self.stage = stage
        self.outputs = list(outputs)
        self.requests = []
        self.frozen_query = frozen_query
        self.output_locale = output_locale

    def assert_frozen_plan(self, query, output_locale):
        if query != self.frozen_query or output_locale != self.output_locale:
            raise ValueError("query planner input differs from frozen run plan")

    def generate_json(self, request):
        self.requests.append(request)
        output = self.outputs[min(len(self.requests) - 1, len(self.outputs) - 1)]
        if isinstance(output, BaseException):
            raise output
        return ModelResult(
            data=output,
            input_tokens=12,
            output_tokens=24,
            provider_call_id=f"call-{len(self.requests)}",
        )


def _valid_model_output(research_question=DEFAULT_QUERY):
    return {
        "research_question": research_question,
        "requested_sources": [
            {"platform": "rednote", "is_evidence_source": True}
        ],
        "target_constraints": [
            {"field": "identity", "operator": "contains", "value": "families"}
        ],
        "search_directions": [
            {
                "direction_id": "d01",
                "query_zh": "Tesla Model Y 家庭用户 安全体验",
                "rationale_internal": "寻找真实家庭用户的安全体验表达",
            },
            {
                "direction_id": "d02",
                "query_zh": "Tesla Model Y 儿童乘车 安全反馈",
                "rationale_internal": "覆盖儿童乘车场景",
            },
        ],
    }


class PreflightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db()
        cls.repo = StudyRepository(db.DB_PATH)
        cls.service = PreflightService(cls.repo, CONFIG_VERSION)

    @classmethod
    def tearDownClass(cls):
        for suffix in ("", "-wal", "-shm"):
            path = _HANDLE.name + suffix
            if os.path.exists(path):
                os.remove(path)

    def _create_user(self):
        unique = uuid.uuid4().hex
        return db.create_user(
            f"preflight-{unique}@example.test", "fixture", security.now_iso()
        )

    def _user_client(self):
        user_id = self._create_user()
        token = f"session-{uuid.uuid4().hex}"
        db.create_session(token, user_id, security.now_iso(), security.future_iso(1))
        client = TestClient(app_mod.app)
        client.cookies.set("mp_session", token)
        return user_id, client

    def test_source_intent_matrix_distinguishes_subject_from_evidence_request(self):
        cases = (
            ("REDnote 用户怎么看抖音的新功能", "zh-CN", "plan_ready"),
            (
                "请使用抖音评论研究这个功能",
                "zh-CN",
                "source_confirmation_required",
            ),
            (
                "请用微博评论研究这个功能",
                "zh-CN",
                "source_confirmation_required",
            ),
            (
                "请从微博评论中找证据",
                "zh-CN",
                "source_confirmation_required",
            ),
            (
                "基于来自微博的评论研究这个功能",
                "zh-CN",
                "source_confirmation_required",
            ),
            (
                "请跨微博和知乎找证据",
                "zh-CN",
                "source_confirmation_required",
            ),
            (
                "What do REDnote users think about TikTok's feature?",
                "en",
                "plan_ready",
            ),
            (
                "Use TikTok comments to study this feature",
                "en",
                "source_confirmation_required",
            ),
            (
                "Base the research on posts from Weibo",
                "en",
                "source_confirmation_required",
            ),
            (
                "研究抖音新功能对品牌传播的影响",
                "zh-CN",
                "plan_ready",
            ),
            (
                "看看抖音上的用户反馈",
                "zh-CN",
                "source_confirmation_required",
            ),
            ("看看小红书上的用户反馈", "zh-CN", "plan_ready"),
            ("请使用小红书评论研究", "zh-CN", "plan_ready"),
            ("请用小红书评论研究", "zh-CN", "plan_ready"),
            ("请从小红书评论中找证据", "zh-CN", "plan_ready"),
            (
                "Compare discussion across Weibo and Zhihu",
                "en",
                "source_confirmation_required",
            ),
            (
                "Use TikTok's new feature as a case study",
                "en",
                "plan_ready",
            ),
            (
                "使用抖音的新功能做产品案例研究",
                "zh-CN",
                "plan_ready",
            ),
            (
                "Use Reddit comments as evidence for this study",
                "en",
                "source_confirmation_required",
            ),
            (
                "请基于 Reddit 评论研究这个功能",
                "zh-CN",
                "source_confirmation_required",
            ),
            ("用户为什么使用抖音？", "zh-CN", "plan_ready"),
            (
                "How do people use TikTok's editor?",
                "en",
                "plan_ready",
            ),
            (
                "抖音用户怎么看这个功能？",
                "zh-CN",
                "plan_ready",
            ),
            (
                "What do TikTok users think about this feature?",
                "en",
                "plan_ready",
            ),
            (
                "请搜索知乎关于新能源的回答",
                "zh-CN",
                "source_confirmation_required",
            ),
            (
                "请查微博上大家怎么看新品",
                "zh-CN",
                "source_confirmation_required",
            ),
            (
                "comments from FooBar",
                "en",
                "source_confirmation_required",
            ),
            (
                "discussion across Foo and Bar",
                "en",
                "source_confirmation_required",
            ),
            (
                "跨甲平台和乙平台找证据",
                "zh-CN",
                "source_confirmation_required",
            ),
            (
                "小红书帖子如何讨论抖音的新功能？",
                "zh-CN",
                "plan_ready",
            ),
            (
                "How do REDnote posts discuss TikTok comments features?",
                "en",
                "plan_ready",
            ),
            ("研究抖音内容生态", "zh-CN", "plan_ready"),
            ("分析抖音评论功能", "zh-CN", "plan_ready"),
            ("微博品牌如何增长", "zh-CN", "plan_ready"),
            ("知乎产品体验研究", "zh-CN", "plan_ready"),
            ("采集用户评论来研究这个功能", "zh-CN", "plan_ready"),
            ("Collect customer comments for this study", "en", "plan_ready"),
            ("请从用户评论中了解需求", "zh-CN", "plan_ready"),
            ("基于来自顾客的评论研究功能", "zh-CN", "plan_ready"),
            ("comments from customers", "en", "plan_ready"),
            ("posts from users", "en", "plan_ready"),
            ("reviews from consumers", "en", "plan_ready"),
            ("responses from respondents", "en", "plan_ready"),
            ("comments on pricing", "en", "plan_ready"),
            ("comments from students", "en", "plan_ready"),
            ("reviews from parents", "en", "plan_ready"),
            ("comments from users in Shanghai", "en", "plan_ready"),
            ("评论来自学生", "zh-CN", "plan_ready"),
            ("从学生评论中找证据", "zh-CN", "plan_ready"),
            ("来自上海用户的评论", "zh-CN", "plan_ready"),
            ("搜索特斯拉关于安全的评论", "zh-CN", "plan_ready"),
            ("Analyze Tesla reviews", "en", "plan_ready"),
            (
                "comments from foobar platform",
                "en",
                "source_confirmation_required",
            ),
            (
                "comments on foobar site",
                "en",
                "source_confirmation_required",
            ),
            (
                "collect foobar app reviews",
                "en",
                "source_confirmation_required",
            ),
            ("comments in FooBar", "en", "plan_ready"),
            ("comments at FooBar", "en", "plan_ready"),
            ("reviews from Tesla owners", "en", "plan_ready"),
            ("comments from Shanghai residents", "en", "plan_ready"),
            ("comments from GenZ consumers", "en", "plan_ready"),
            ("posts from B2B buyers", "en", "plan_ready"),
            (
                "comments on FooBar",
                "en",
                "source_confirmation_required",
            ),
            (
                "comments from foobar.com",
                "en",
                "source_confirmation_required",
            ),
            (
                "comments from users on TikTok",
                "en",
                "source_confirmation_required",
            ),
            (
                "来自抖音用户的评论",
                "zh-CN",
                "source_confirmation_required",
            ),
        )
        before_runs = _count_rows(db.DB_PATH, "study_runs")
        before_calls = _count_rows(db.DB_PATH, "provider_calls")
        for query, locale, expected in cases:
            with self.subTest(query=query):
                result = self.service.create(
                    self._create_user(), query, locale, NOW
                )
                self.assertEqual(result.status, expected)
                persisted = self.repo.get_draft_for_user(
                    result.user_id, result.draft_id
                )
                self.assertEqual(persisted["status"], expected)
        self.assertEqual(_count_rows(db.DB_PATH, "study_runs"), before_runs)
        self.assertEqual(_count_rows(db.DB_PATH, "provider_calls"), before_calls)

    def test_ready_plan_is_minimal_frozen_and_contains_no_internal_search_terms(self):
        user_id = self._create_user()
        query = "咖啡订阅用户为什么流失？"
        result = self.service.create(user_id, query, "zh-CN", NOW)

        self.assertEqual(result.status, "plan_ready")
        self.assertIsNone(result.code)
        self.assertEqual(
            result.plan,
            {
                "config_version": CONFIG_VERSION,
                "research_question": query,
                "requested_sources": ["rednote"],
                "output_locale": "zh-CN",
                "source_boundary": {
                    "evidence_source": "rednote",
                    "confirmation": "not_required",
                },
                "target_boundary": {
                    "constraint_policy": "explicit_query_only",
                },
            },
        )
        serialized = json.dumps(result.public_dict(), ensure_ascii=False)
        for forbidden in (
            "search_directions",
            "query_zh",
            "rationale",
            "target_constraints",
            "provider",
            "model",
        ):
            self.assertNotIn(forbidden, serialized)

    def test_source_decision_is_owner_scoped_atomic_and_terminal_once(self):
        owner_id = self._create_user()
        other_id = self._create_user()
        created = self.service.create(
            owner_id, "请基于微博帖子分析这项服务", "zh-CN", NOW
        )
        self.assertEqual(created.status, "source_confirmation_required")
        self.assertEqual(created.code, "rednote_preview_confirmation")
        self.assertIsNone(created.plan)
        self.assertIsNone(
            self.service.decide(other_id, created.draft_id, "accept_rednote", NOW)
        )

        unclear = self.service.decide(
            owner_id, created.draft_id, "unclear", NOW
        )
        self.assertEqual(unclear.status, "source_confirmation_required")
        self.assertEqual(unclear.code, "source_decision_unclear")
        self.assertEqual(_count_rows(db.DB_PATH, "study_runs"), 0)

        accepted = self.service.decide(
            owner_id, created.draft_id, "accept_rednote", NOW
        )
        self.assertEqual(accepted.status, "plan_ready")
        self.assertIsNone(accepted.code)
        self.assertEqual(
            accepted.plan["source_boundary"]["confirmation"], "accepted_rednote"
        )
        self.assertEqual(accepted.plan["research_question"], created.query)
        self.assertEqual(accepted.plan["requested_sources"], ["rednote"])

        repeated = self.service.decide(
            owner_id, created.draft_id, "accept_rednote", NOW
        )
        self.assertEqual(repeated.public_dict(), accepted.public_dict())
        with self.assertRaises(DraftDecisionConflict):
            self.service.decide(owner_id, created.draft_id, "decline", NOW)
        with self.assertRaises(DraftDecisionConflict):
            self.service.decide(owner_id, created.draft_id, "unclear", NOW)
        self.assertEqual(_count_rows(db.DB_PATH, "study_runs"), 0)
        self.assertEqual(_count_rows(db.DB_PATH, "provider_calls"), 0)

    def test_decline_is_idempotent_and_never_creates_a_run(self):
        user_id = self._create_user()
        created = self.service.create(
            user_id, "Use evidence from TikTok comments", "en", NOW
        )
        declined = self.service.decide(user_id, created.draft_id, "decline", NOW)
        repeated = self.service.decide(user_id, created.draft_id, "decline", NOW)
        self.assertEqual(declined.status, "declined")
        self.assertEqual(declined.code, "contact_more_sources")
        self.assertEqual(repeated.public_dict(), declined.public_dict())
        self.assertEqual(_count_rows(db.DB_PATH, "study_runs"), 0)

    def test_source_confirmation_freezes_create_time_config_version(self):
        user_id = self._create_user()
        created = self.service.create(
            user_id, "请使用微博评论分析这项服务", "zh-CN", NOW
        )
        drifted_service = PreflightService(
            self.repo, "realtime-pipeline-v2-drifted"
        )

        accepted = drifted_service.decide(
            user_id, created.draft_id, "accept_rednote", NOW
        )

        self.assertEqual(accepted.plan["config_version"], CONFIG_VERSION)

    def test_source_decision_api_uses_only_frozen_draft_configuration(self):
        user_id, client = self._user_client()
        accepted_draft = self.service.create(
            user_id, "请使用微博评论研究服务", "zh-CN", NOW
        )
        declined_draft = self.service.create(
            user_id, "Use Reddit comments as evidence", "en", NOW
        )

        with patch(
            "api.studies.PipelineConfig.load",
            side_effect=AssertionError("decision endpoint must not load config"),
        ):
            accepted = client.post(
                f"/api/studies/preflight/{accepted_draft.draft_id}/source-decision",
                json={"decision": "accept_rednote"},
            )
            declined = client.post(
                f"/api/studies/preflight/{declined_draft.draft_id}/source-decision",
                json={"decision": "decline"},
            )

        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(accepted.json()["status"], "plan_ready")
        self.assertEqual(
            accepted.json()["plan"]["config_version"], CONFIG_VERSION
        )
        self.assertEqual(declined.status_code, 200)
        self.assertEqual(declined.json()["status"], "declined")

    def test_api_requires_auth_forbids_extra_fields_and_preserves_ownership(self):
        fresh = TestClient(app_mod.app)
        self.assertEqual(
            fresh.post(
                "/api/studies/preflight",
                json={"query": "valid question", "output_locale": "en"},
            ).status_code,
            401,
        )
        user_id, client = self._user_client()
        _other_id, other = self._user_client()
        invalid_bodies = (
            {"query": "ab", "output_locale": "en"},
            {"query": "valid question", "output_locale": "fr"},
            {
                "query": "valid question",
                "output_locale": "en",
                "provider": "deepseek",
            },
        )
        for body in invalid_bodies:
            self.assertEqual(
                client.post("/api/studies/preflight", json=body).status_code, 422
            )

        response = client.post(
            "/api/studies/preflight",
            json={
                "query": "Please use TikTok comments as evidence",
                "output_locale": "en",
            },
        )
        self.assertEqual(response.status_code, 201)
        payload = response.json()
        self.assertEqual(payload["status"], "source_confirmation_required")
        self.assertEqual(payload["code"], "rednote_preview_confirmation")
        self.assertNotIn("search_directions", json.dumps(payload))

        self.assertEqual(
            other.post(
                f"/api/studies/preflight/{payload['draft_id']}/source-decision",
                json={"decision": "accept_rednote"},
            ).status_code,
            404,
        )
        decided = client.post(
            f"/api/studies/preflight/{payload['draft_id']}/source-decision",
            json={"decision": "accept_rednote"},
        )
        self.assertEqual(decided.status_code, 200)
        self.assertEqual(decided.json()["status"], "plan_ready")
        self.assertEqual(
            client.post(
                f"/api/studies/preflight/{payload['draft_id']}/source-decision",
                json={"decision": "decline"},
            ).status_code,
            409,
        )
        self.assertEqual(
            client.post(
                f"/api/studies/preflight/{payload['draft_id']}/source-decision",
                json={"decision": "accept_rednote", "reason": "extra"},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.repo.get_draft_for_user(user_id, payload["draft_id"])["status"],
            "plan_ready",
        )


class QueryPlannerTests(unittest.TestCase):
    def test_planner_requires_a_run_bound_collecting_client(self):
        output = _valid_model_output()
        with self.assertRaises(ValueError):
            QueryPlanner(
                RecordingModelClient("run-1", "planning", [output]),
                study_run_id="run-1",
                max_directions=8,
                max_tokens=MAX_TOKENS,
            )
        with self.assertRaises(ValueError):
            QueryPlanner(
                RecordingModelClient("run-other", "collecting", [output]),
                study_run_id="run-1",
                max_directions=8,
                max_tokens=MAX_TOKENS,
            )

    def test_planner_builds_strict_request_and_projects_valid_output(self):
        output = _valid_model_output()
        client = RecordingModelClient("run-123", "collecting", [output])
        planner = QueryPlanner(
            client,
            study_run_id="run-123",
            max_directions=8,
            max_tokens=MAX_TOKENS,
        )

        first = planner.plan(
            DEFAULT_QUERY, "en"
        )
        second = planner.plan(
            DEFAULT_QUERY, "en"
        )

        self.assertEqual(first, second)
        self.assertEqual(first.research_question, output["research_question"])
        self.assertEqual(first.requested_sources[0].platform, "rednote")
        self.assertEqual(
            [direction.direction_id for direction in first.search_directions],
            ["d01", "d02"],
        )
        self.assertTrue(
            all(
                any("\u4e00" <= char <= "\u9fff" for char in direction.query_zh)
                for direction in first.search_directions
            )
        )
        self.assertTrue(
            all(
                f"［冻结原题：{DEFAULT_QUERY}］" in direction.query_zh
                for direction in first.search_directions
            )
        )
        self.assertEqual(
            client.requests[0].call_key,
            client.requests[1].call_key,
        )
        self.assertIn("run-123", client.requests[0].call_key)
        request = client.requests[0]
        self.assertIsInstance(request, ModelRequest)
        self.assertEqual(request.operation, "query_plan")
        self.assertEqual(request.max_tokens, MAX_TOKENS)
        self.assertEqual(request.temperature, 0)
        schema = request.json_schema
        self.assertEqual(schema["type"], "object")
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(
            set(schema["required"]),
            {
                "research_question",
                "requested_sources",
                "target_constraints",
                "search_directions",
            },
        )

    def test_feedback_expansion_uses_stable_collision_safe_call_keys(self):
        base_output = _valid_model_output()
        expansion_output = _valid_model_output()
        expansion_output["search_directions"] = [
            {
                "direction_id": "d03",
                "query_zh": "Tesla Model Y 家庭用户 长途安全体验",
                "rationale_internal": "补足低产出的长途场景",
            }
        ]
        client = RecordingModelClient(
            "run-expand-key",
            "collecting",
            [base_output, expansion_output, expansion_output, expansion_output],
        )
        planner = QueryPlanner(
            client,
            study_run_id="run-expand-key",
            max_directions=8,
            max_tokens=MAX_TOKENS,
        )
        existing_plan = planner.plan(DEFAULT_QUERY, "en")
        same_feedback = {
            "valid_personas_added": 1,
            "searched_directions": ["d01", "d02"],
        }

        first = planner.expand(existing_plan, "en", same_feedback, 1)
        second = planner.expand(
            existing_plan,
            "en",
            {"searched_directions": ["d01", "d02"], "valid_personas_added": 1},
            1,
        )
        planner.expand(existing_plan, "en", same_feedback, 2)

        self.assertEqual(first, second)
        self.assertEqual([direction.direction_id for direction in first], ["d03"])
        self.assertTrue(first[0].query_zh.endswith(f"［冻结原题：{DEFAULT_QUERY}］"))
        expansion_requests = client.requests[1:]
        self.assertEqual(
            expansion_requests[0].call_key,
            expansion_requests[1].call_key,
        )
        self.assertNotEqual(
            expansion_requests[0].call_key,
            expansion_requests[2].call_key,
        )
        self.assertEqual(expansion_requests[0].operation, "query_plan_expand")
        self.assertRegex(
            expansion_requests[0].call_key,
            r"^query-planner-expand:run-expand-key:r1:[0-9a-f]{64}:v1$",
        )

        changed_client = RecordingModelClient(
            "run-expand-feedback",
            "collecting",
            [base_output, expansion_output, expansion_output],
        )
        changed_planner = QueryPlanner(
            changed_client,
            study_run_id="run-expand-feedback",
            max_directions=8,
            max_tokens=MAX_TOKENS,
        )
        changed_plan = changed_planner.plan(DEFAULT_QUERY, "en")
        changed_planner.expand(changed_plan, "en", same_feedback, 1)
        changed_planner.expand(
            changed_plan,
            "en",
            {**same_feedback, "valid_personas_added": 2},
            1,
        )
        self.assertNotEqual(
            changed_client.requests[1].call_key,
            changed_client.requests[2].call_key,
        )

    def test_feedback_expansion_rejects_changes_to_frozen_boundaries(self):
        base_output = _valid_model_output()
        base_plan = QueryPlanner(
            RecordingModelClient("run-base-boundary", "collecting", [base_output]),
            study_run_id="run-base-boundary",
            max_directions=8,
            max_tokens=MAX_TOKENS,
        ).plan(DEFAULT_QUERY, "en")
        cases = []

        changed_question = _valid_model_output()
        changed_question["research_question"] = "How do families evaluate pricing?"
        cases.append(changed_question)

        changed_sources = _valid_model_output()
        changed_sources["requested_sources"].append(
            {"platform": "douyin", "is_evidence_source": False}
        )
        cases.append(changed_sources)

        changed_constraints = _valid_model_output()
        changed_constraints["target_constraints"] = []
        cases.append(changed_constraints)

        for index, output in enumerate(cases):
            with self.subTest(index=index):
                run_id = f"run-expand-boundary-{index}"
                client = RecordingModelClient(run_id, "collecting", [output])
                planner = QueryPlanner(
                    client,
                    study_run_id=run_id,
                    max_directions=8,
                    max_tokens=MAX_TOKENS,
                )
                with self.assertRaises(ProviderError) as raised:
                    planner.expand(
                        base_plan,
                        "en",
                        {"valid_personas_added": 0},
                        1,
                    )
                self.assertEqual(raised.exception.code, "invalid_response")

    def test_feedback_expansion_returns_only_new_deduplicated_directions(self):
        base_output = _valid_model_output()
        expansion_output = _valid_model_output()
        expansion_output["search_directions"] = [
            {
                "direction_id": "d03",
                "query_zh": "  Tesla Model Y 家庭用户 安全体验  ",
                "rationale_internal": "与已有方向重复",
            },
            {
                "direction_id": "d04",
                "query_zh": "Tesla Model Y 家庭用户 冬季安全体验",
                "rationale_internal": "补足冬季场景",
            },
            {
                "direction_id": "d05",
                "query_zh": "  Tesla Model Y 家庭用户 冬季安全体验 ",
                "rationale_internal": "扩展输出内重复",
            },
        ]
        client = RecordingModelClient(
            "run-expand-dedupe",
            "collecting",
            [base_output, expansion_output],
        )
        planner = QueryPlanner(
            client,
            study_run_id="run-expand-dedupe",
            max_directions=8,
            max_tokens=MAX_TOKENS,
        )
        existing_plan = planner.plan(DEFAULT_QUERY, "en")

        additions = planner.expand(
            existing_plan,
            "en",
            {"valid_personas_added": 0},
            1,
        )

        self.assertEqual([item.direction_id for item in additions], ["d04"])

        id_collision = _valid_model_output()
        id_collision["search_directions"] = [
            {
                "direction_id": "d01",
                "query_zh": "Tesla Model Y 家庭用户 雨天安全体验",
                "rationale_internal": "不得复用已有方向 ID",
            }
        ]
        collision_client = RecordingModelClient(
            "run-expand-id-collision", "collecting", [id_collision]
        )
        collision_planner = QueryPlanner(
            collision_client,
            study_run_id="run-expand-id-collision",
            max_directions=8,
            max_tokens=MAX_TOKENS,
        )
        with self.assertRaises(ProviderError):
            collision_planner.expand(
                existing_plan,
                "en",
                {"valid_personas_added": 0},
                1,
            )

    def test_feedback_expansion_enforces_budget_and_input_contract(self):
        full_output = _valid_model_output()
        full_output["search_directions"] = [
            {
                "direction_id": f"d{index:02d}",
                "query_zh": f"Tesla Model Y 家庭用户 安全场景 {index}",
                "rationale_internal": "覆盖预算内方向",
            }
            for index in range(1, 9)
        ]
        client = RecordingModelClient(
            "run-expand-budget", "collecting", [full_output]
        )
        planner = QueryPlanner(
            client,
            study_run_id="run-expand-budget",
            max_directions=8,
            max_tokens=MAX_TOKENS,
        )
        full_plan = planner.plan(DEFAULT_QUERY, "en")

        self.assertEqual(
            planner.expand(
                full_plan,
                "en",
                {"valid_personas_added": 0},
                1,
            ),
            (),
        )
        self.assertEqual(len(client.requests), 1)
        for feedback, expansion_round in (([], 1), ({}, 0), ({}, True)):
            with self.subTest(feedback=feedback, expansion_round=expansion_round):
                with self.assertRaises((TypeError, ValueError)):
                    planner.expand(
                        full_plan,
                        "en",
                        feedback,
                        expansion_round,
                    )

    def test_planner_deduplicates_trimmed_queries_but_rejects_malformed_output(self):
        duplicate = _valid_model_output()
        duplicate["target_constraints"] = []
        duplicate["research_question"] = "Tesla Model Y 家庭安全研究"
        duplicate["search_directions"].append(
            {
                "direction_id": "d03",
                "query_zh": "  Tesla Model Y 家庭用户 安全体验  ",
                "rationale_internal": "重复方向",
            }
        )
        client = RecordingModelClient(
            "run-dedupe",
            "collecting",
            [duplicate],
            frozen_query="Tesla Model Y 家庭安全研究",
            output_locale="zh-CN",
        )
        plan = QueryPlanner(
            client,
            study_run_id="run-dedupe",
            max_directions=8,
            max_tokens=MAX_TOKENS,
        ).plan("Tesla Model Y 家庭安全研究", "zh-CN")
        self.assertEqual(len(plan.search_directions), 2)

        malformed_outputs = []
        unknown_platform = _valid_model_output()
        unknown_platform["requested_sources"][0]["platform"] = "twitter"
        malformed_outputs.append(unknown_platform)
        wrong_boundary = _valid_model_output()
        wrong_boundary["requested_sources"] = [
            {"platform": "douyin", "is_evidence_source": True}
        ]
        malformed_outputs.append(wrong_boundary)
        unknown_constraint = _valid_model_output()
        unknown_constraint["target_constraints"][0]["field"] = "income"
        malformed_outputs.append(unknown_constraint)
        unknown_operator = _valid_model_output()
        unknown_operator["target_constraints"][0]["operator"] = "regex"
        malformed_outputs.append(unknown_operator)
        invented_constraint = _valid_model_output()
        invented_constraint["target_constraints"] = [
            {"field": "region", "operator": "equals", "value": "上海"}
        ]
        malformed_outputs.append(invented_constraint)
        duplicate_id = _valid_model_output()
        duplicate_id["search_directions"][1]["direction_id"] = "d01"
        malformed_outputs.append(duplicate_id)
        non_chinese = _valid_model_output()
        non_chinese["search_directions"][0]["query_zh"] = "Tesla Model Y safety"
        malformed_outputs.append(non_chinese)
        too_many = _valid_model_output()
        too_many["search_directions"] = [
            {
                "direction_id": f"d{index:02d}",
                "query_zh": f"Tesla Model Y 安全方向 {index}",
                "rationale_internal": "覆盖不同方向",
            }
            for index in range(1, 10)
        ]
        malformed_outputs.append(too_many)
        missing_proper_noun = _valid_model_output()
        missing_proper_noun["research_question"] = "家庭用户如何评估安全体验？"
        for direction in missing_proper_noun["search_directions"]:
            direction["query_zh"] = "家庭用户 汽车安全体验"
        malformed_outputs.append(missing_proper_noun)
        changed_topic = _valid_model_output()
        changed_topic["research_question"] = (
            "How do families evaluate Tesla Model Y pricing?"
        )
        malformed_outputs.append(changed_topic)

        for index, output in enumerate(malformed_outputs):
            with self.subTest(index=index):
                bad_client = RecordingModelClient(
                    f"run-bad-{index}", "collecting", [output]
                )
                planner = QueryPlanner(
                    bad_client,
                    study_run_id=f"run-bad-{index}",
                    max_directions=8,
                    max_tokens=MAX_TOKENS,
                )
                with self.assertRaises(ProviderError) as raised:
                    planner.plan(
                        DEFAULT_QUERY, "en"
                    )
                self.assertEqual(raised.exception.code, "invalid_response")

    def test_planner_anchors_lowercase_product_names_in_every_direction(self):
        query = "how do families evaluate tesla model y and iphone safety?"
        valid = _valid_model_output()
        valid["research_question"] = query
        valid["search_directions"][0]["query_zh"] = (
            "家庭用户 新能源汽车 安全体验"
        )
        valid["search_directions"][1]["query_zh"] = (
            "家庭用户 新能源汽车 儿童乘车"
        )
        valid["target_constraints"][0]["value"] = "families"
        client = RecordingModelClient(
            "run-lowercase-ok",
            "collecting",
            [valid],
            frozen_query=query,
        )
        plan = QueryPlanner(
            client,
            study_run_id="run-lowercase-ok",
            max_directions=8,
            max_tokens=MAX_TOKENS,
        ).plan(query, "en")
        self.assertEqual(len(plan.search_directions), 2)
        self.assertTrue(
            all(
                direction.query_zh.endswith(f"［冻结原题：{query}］")
                for direction in plan.search_directions
            )
        )

    def test_planner_requires_exact_question_and_explicit_target_context(self):
        cases = []

        changed_english = _valid_model_output()
        changed_english["research_question"] = (
            "How do families evaluate Tesla Model Y pricing?"
        )
        cases.append((DEFAULT_QUERY, changed_english))

        chinese_query = "用户如何评价特斯拉价格？"
        changed_chinese = _valid_model_output(chinese_query)
        changed_chinese["target_constraints"] = []
        changed_chinese["research_question"] = "用户如何评价特斯拉安全？"
        for direction in changed_chinese["search_directions"]:
            direction["query_zh"] = "新能源汽车 用户 安全体验"
        cases.append((chinese_query, changed_chinese))

        disney_query = "用户如何评价上海迪士尼服务？"
        false_region = _valid_model_output(disney_query)
        false_region["target_constraints"] = [
            {"field": "region", "operator": "equals", "value": "上海"}
        ]
        for direction in false_region["search_directions"]:
            direction["query_zh"] = "上海迪士尼 用户 服务评价"
        cases.append((disney_query, false_region))

        for index, (query, output) in enumerate(cases):
            with self.subTest(index=index):
                client = RecordingModelClient(
                    f"run-boundary-{index}",
                    "collecting",
                    [output],
                    frozen_query=query,
                    output_locale="zh-CN",
                )
                with self.assertRaises(ProviderError) as raised:
                    QueryPlanner(
                        client,
                        study_run_id=f"run-boundary-{index}",
                        max_directions=8,
                        max_tokens=MAX_TOKENS,
                    ).plan(query, "zh-CN")
                self.assertEqual(raised.exception.code, "invalid_response")

        valid_query = "上海用户如何评价迪士尼服务？"
        valid_region = _valid_model_output(valid_query)
        valid_region["target_constraints"] = [
            {"field": "region", "operator": "equals", "value": "上海"}
        ]
        for direction in valid_region["search_directions"]:
            direction["query_zh"] = "上海 用户 迪士尼 服务评价"
        plan = QueryPlanner(
            RecordingModelClient(
                "run-explicit-region",
                "collecting",
                [valid_region],
                frozen_query=valid_query,
                output_locale="zh-CN",
            ),
            study_run_id="run-explicit-region",
            max_directions=8,
            max_tokens=MAX_TOKENS,
        ).plan(valid_query, "zh-CN")
        self.assertEqual(plan.target_constraints[0].value, "上海")

    def test_planner_uses_frozen_anchor_instead_of_guessing_significant_words(self):
        common_query = "How do users choose an affordable service?"
        common_output = _valid_model_output(common_query)
        common_output["target_constraints"] = []
        common_output["search_directions"][0]["query_zh"] = "用户 服务 选择因素"
        common_output["search_directions"][1]["query_zh"] = "用户 服务 价格感受"
        plan = QueryPlanner(
            RecordingModelClient(
                "run-common-words",
                "collecting",
                [common_output],
                frozen_query=common_query,
            ),
            study_run_id="run-common-words",
            max_directions=8,
            max_tokens=MAX_TOKENS,
        ).plan(common_query, "en")
        self.assertEqual(len(plan.search_directions), 2)
        self.assertTrue(
            all(
                direction.query_zh.endswith(
                    f"［冻结原题：{common_query}］"
                )
                for direction in plan.search_directions
            )
        )

        topic_query = "how do users evaluate tesla pricing and iphone?"
        topic_output = _valid_model_output(topic_query)
        topic_output["target_constraints"] = []
        topic_output["search_directions"][0]["query_zh"] = "tesla 价格 用户评价"
        topic_output["search_directions"][1]["query_zh"] = "手机 用户购买评价"
        topic_plan = QueryPlanner(
            RecordingModelClient(
                "run-topic-anchor",
                "collecting",
                [topic_output],
                frozen_query=topic_query,
            ),
            study_run_id="run-topic-anchor",
            max_directions=8,
            max_tokens=MAX_TOKENS,
        ).plan(topic_query, "en")
        self.assertTrue(
            all(
                topic_query in direction.query_zh
                for direction in topic_plan.search_directions
            )
        )

        chinese_query = "用户如何评价特斯拉安全？"
        chinese_output = _valid_model_output(chinese_query)
        chinese_output["target_constraints"] = []
        for direction in chinese_output["search_directions"]:
            direction["query_zh"] = "新能源汽车 用户 安全体验"
        chinese_plan = QueryPlanner(
            RecordingModelClient(
                "run-chinese-anchor",
                "collecting",
                [chinese_output],
                frozen_query=chinese_query,
                output_locale="zh-CN",
            ),
            study_run_id="run-chinese-anchor",
            max_directions=8,
            max_tokens=MAX_TOKENS,
        ).plan(chinese_query, "zh-CN")
        self.assertTrue(
            all(
                chinese_query in direction.query_zh
                for direction in chinese_plan.search_directions
            )
        )

    def test_age_constraint_requires_explicit_age_language(self):
        product_query = "How do iPhone 15 users evaluate safety?"
        product_output = _valid_model_output(product_query)
        product_output["target_constraints"] = [
            {"field": "age", "operator": "equals", "value": "15"}
        ]
        for direction in product_output["search_directions"]:
            direction["query_zh"] = "iPhone 15 用户 安全评价"
        with self.assertRaises(ProviderError) as raised:
            QueryPlanner(
                RecordingModelClient(
                    "run-product-number",
                    "collecting",
                    [product_output],
                    frozen_query=product_query,
                ),
                study_run_id="run-product-number",
                max_directions=8,
                max_tokens=MAX_TOKENS,
            ).plan(product_query, "en")
        self.assertEqual(raised.exception.code, "invalid_response")

        for query in (
            "How do users aged 15 evaluate safety?",
            "How do 15-year-old users evaluate safety?",
            "15岁用户如何评价安全？",
        ):
            with self.subTest(query=query):
                output = _valid_model_output(query)
                output["target_constraints"] = [
                    {"field": "age", "operator": "equals", "value": "15"}
                ]
                for direction in output["search_directions"]:
                    direction["query_zh"] = "15岁 用户 安全评价"
                locale = "zh-CN" if "岁" in query else "en"
                run_id = f"run-age-{uuid.uuid4().hex}"
                planner = QueryPlanner(
                    RecordingModelClient(
                        run_id,
                        "collecting",
                        [output],
                        frozen_query=query,
                        output_locale=locale,
                    ),
                    study_run_id=run_id,
                    max_directions=8,
                    max_tokens=MAX_TOKENS,
                )
                projected = planner.plan(query, locale)
                self.assertEqual(projected.target_constraints[0].value, "15")

    def test_constraint_fields_have_distinct_explicit_semantics(self):
        def output_for(query, field, value):
            output = _valid_model_output(query)
            output["target_constraints"] = [
                {"field": field, "operator": "contains", "value": value}
            ]
            output["search_directions"][0]["query_zh"] = "目标用户 使用评价"
            output["search_directions"][1]["query_zh"] = "目标用户 真实反馈"
            return output

        def project(query, field, value, run_suffix):
            output = output_for(query, field, value)
            run_id = f"run-constraint-{run_suffix}"
            return QueryPlanner(
                RecordingModelClient(
                    run_id,
                    "collecting",
                    [output],
                    frozen_query=query,
                ),
                study_run_id=run_id,
                max_directions=8,
                max_tokens=MAX_TOKENS,
            ).plan(query, "en")

        tesla_query = "How do Tesla users evaluate safety?"
        with self.assertRaises(ProviderError):
            project(tesla_query, "occupation", "Tesla", "tesla-occupation")
        experience = project(
            tesla_query, "experience", "Tesla", "tesla-experience"
        )
        self.assertEqual(experience.target_constraints[0].field, "experience")

        family_query = "How do families evaluate safety?"
        identity = project(
            family_query, "identity", "families", "family-identity"
        )
        self.assertEqual(identity.target_constraints[0].field, "identity")
        with self.assertRaises(ProviderError):
            project(
                family_query, "experience", "families", "family-experience"
            )

        ambiguous_job_query = "How do teachers evaluate workplace software?"
        projected_identity = project(
            ambiguous_job_query,
            "occupation",
            "teachers",
            "teacher-projected-identity",
        )
        self.assertEqual(
            projected_identity.target_constraints[0].field, "identity"
        )
        direct_identity = project(
            ambiguous_job_query,
            "identity",
            "teachers",
            "teacher-identity",
        )
        self.assertEqual(direct_identity.target_constraints[0].field, "identity")
        with self.assertRaises(ProviderError):
            project(
                ambiguous_job_query,
                "experience",
                "teachers",
                "teacher-experience",
            )

        explicit_occupation_query = (
            "How do people working as teachers evaluate workplace software?"
        )
        occupation = project(
            explicit_occupation_query,
            "occupation",
            "teachers",
            "explicit-teacher-occupation",
        )
        self.assertEqual(occupation.target_constraints[0].field, "occupation")
        for wrong_field in ("identity", "experience"):
            with self.subTest(explicit_occupation_wrong=wrong_field):
                with self.assertRaises(ProviderError):
                    project(
                        explicit_occupation_query,
                        wrong_field,
                        "teachers",
                        f"explicit-teacher-{wrong_field}",
                    )

        for index, identity_value in enumerate(
            ("lawyers", "pharmacists", "pilots", "freelancers")
        ):
            query = f"How do {identity_value} evaluate this service?"
            identity_plan = project(
                query,
                "identity",
                identity_value,
                f"open-identity-{index}",
            )
            self.assertEqual(
                identity_plan.target_constraints[0].field, "identity"
            )

        for index, (query, value) in enumerate(
            (
                ("宝妈用户如何评价这项服务？", "宝妈用户"),
                ("素食者如何选择产品？", "素食者"),
            )
        ):
            output = output_for(query, "identity", value)
            run_id = f"run-open-zh-identity-{index}"
            plan = QueryPlanner(
                RecordingModelClient(
                    run_id,
                    "collecting",
                    [output],
                    frozen_query=query,
                    output_locale="zh-CN",
                ),
                study_run_id=run_id,
                max_directions=8,
                max_tokens=MAX_TOKENS,
            ).plan(query, "zh-CN")
            self.assertEqual(plan.target_constraints[0].field, "identity")

        open_occupation_query = (
            "How do people working as pharmacists evaluate this service?"
        )
        self.assertEqual(
            project(
                open_occupation_query,
                "occupation",
                "pharmacists",
                "open-occupation",
            ).target_constraints[0].field,
            "occupation",
        )

        chinese_occupation_query = "从事无人机飞手工作的人如何评价设备？"
        for field, should_pass in (
            ("occupation", True),
            ("identity", False),
            ("experience", False),
        ):
            output = output_for(
                chinese_occupation_query, field, "无人机飞手"
            )
            run_id = f"run-open-zh-occupation-{field}"
            planner = QueryPlanner(
                RecordingModelClient(
                    run_id,
                    "collecting",
                    [output],
                    frozen_query=chinese_occupation_query,
                    output_locale="zh-CN",
                ),
                study_run_id=run_id,
                max_directions=8,
                max_tokens=MAX_TOKENS,
            )
            if should_pass:
                self.assertEqual(
                    planner.plan(
                        chinese_occupation_query, "zh-CN"
                    ).target_constraints[0].field,
                    "occupation",
                )
            else:
                with self.assertRaises(ProviderError):
                    planner.plan(chinese_occupation_query, "zh-CN")

        experience_query = "How do owners of AcmeWidget evaluate reliability?"
        experience_plan = project(
            experience_query,
            "experience",
            "AcmeWidget",
            "open-experience",
        )
        self.assertEqual(
            experience_plan.target_constraints[0].field, "experience"
        )
        for wrong_field in ("identity", "occupation"):
            with self.subTest(experience_wrong=wrong_field):
                with self.assertRaises(ProviderError):
                    project(
                        experience_query,
                        wrong_field,
                        "AcmeWidget",
                        f"open-experience-{wrong_field}",
                    )

        full_literal_experience_query = "Tesla owners evaluate charging"
        full_literal_experience_plan = project(
            full_literal_experience_query,
            "experience",
            "Tesla owners",
            "full-literal-experience",
        )
        self.assertEqual(
            full_literal_experience_plan.target_constraints[0].field,
            "experience",
        )
        for wrong_field in ("identity", "occupation"):
            with self.subTest(full_literal_experience_wrong=wrong_field):
                with self.assertRaises(ProviderError):
                    project(
                        full_literal_experience_query,
                        wrong_field,
                        "Tesla owners",
                        f"full-literal-experience-{wrong_field}",
                    )

        chinese_experience_query = "使用过星云App的用户如何评价服务？"
        for field, should_pass in (
            ("experience", True),
            ("identity", False),
            ("occupation", False),
        ):
            output = output_for(chinese_experience_query, field, "星云App")
            run_id = f"run-open-zh-experience-{field}"
            planner = QueryPlanner(
                RecordingModelClient(
                    run_id,
                    "collecting",
                    [output],
                    frozen_query=chinese_experience_query,
                    output_locale="zh-CN",
                ),
                study_run_id=run_id,
                max_directions=8,
                max_tokens=MAX_TOKENS,
            )
            if should_pass:
                self.assertEqual(
                    planner.plan(
                        chinese_experience_query, "zh-CN"
                    ).target_constraints[0].field,
                    "experience",
                )
            else:
                with self.assertRaises(ProviderError):
                    planner.plan(chinese_experience_query, "zh-CN")

    def test_real_model_client_requires_live_collecting_run_and_records_usage(self):
        path = _create_research_db()
        client = None
        try:
            config = PipelineConfig.load()
            repo = StudyRepository(path)
            plan = {
                "config_version": config.config_version,
                "research_question": DEFAULT_QUERY,
                "output_locale": "en",
            }
            draft = repo.create_draft(1, DEFAULT_QUERY, NOW)
            repo.complete_preflight(
                1, draft["id"], "plan_ready", plan, None, NOW
            )
            run = repo.confirm_draft(
                1,
                draft["id"],
                plan,
                "planner-real-run",
                "fixture",
                NOW,
            )
            claimed = repo.claim_next(
                "planner-worker", NOW, config.worker.lease_seconds
            )
            self.assertEqual(claimed["id"], run["id"])
            self.assertEqual(claimed["status"], "collecting")

            sent = []

            def handler(request):
                sent.append(request)
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "message": {
                                    "content": json.dumps(
                                        _valid_model_output(),
                                        ensure_ascii=False,
                                    )
                                }
                            }
                        ],
                        "usage": {
                            "prompt_tokens": 17,
                            "completion_tokens": 29,
                        },
                    },
                )

            client = httpx.Client(transport=httpx.MockTransport(handler))
            model_client = ModelClient(
                repository=repo,
                config=config,
                study_run_id=run["id"],
                stage="collecting",
                http_client=client,
                api_key="fixture-key",
                now=lambda: NOW,
            )
            with self.assertRaises(ValueError):
                QueryPlanner(
                    model_client,
                    study_run_id=run["id"],
                    max_directions=config.query_planner.max_directions,
                    max_tokens=config.query_planner.max_tokens,
                ).plan("How do families evaluate Tesla Model Y pricing?", "en")
            with self.assertRaises(ValueError):
                QueryPlanner(
                    model_client,
                    study_run_id=run["id"],
                    max_directions=config.query_planner.max_directions,
                    max_tokens=config.query_planner.max_tokens,
                ).plan(DEFAULT_QUERY, "zh-CN")
            self.assertEqual(sent, [])
            self.assertEqual(repo.count_provider_calls(run["id"]), 0)
            projected = QueryPlanner(
                model_client,
                study_run_id=run["id"],
                max_directions=config.query_planner.max_directions,
                max_tokens=config.query_planner.max_tokens,
            ).plan(DEFAULT_QUERY, "en")

            self.assertEqual(projected.research_question, DEFAULT_QUERY)
            self.assertEqual(len(sent), 1)
            provider_call = _fetch_one(
                path,
                "SELECT * FROM provider_calls WHERE study_run_id=?",
                (run["id"],),
            )
            self.assertEqual(provider_call["stage"], "collecting")
            self.assertEqual(provider_call["operation"], "query_plan")
            self.assertEqual(
                provider_call["idempotency_key"],
                f"query-planner:{run['id']}:v1",
            )
            usage = _fetch_one(
                path,
                "SELECT * FROM usage_ledger WHERE provider_call_id=?",
                (provider_call["id"],),
            )
            self.assertEqual(usage["final_status"], "succeeded")
            self.assertEqual(usage["input_tokens"], 17)
            self.assertEqual(usage["output_tokens"], 29)
        finally:
            if client is not None:
                client.close()
            for suffix in ("", "-wal", "-shm"):
                candidate = path + suffix
                if os.path.exists(candidate):
                    os.remove(candidate)

    def test_real_model_client_never_sends_without_valid_run_or_stage(self):
        path = _create_research_db()
        client = None
        try:
            config = PipelineConfig.load()
            repo = StudyRepository(path)
            plan = {
                "config_version": config.config_version,
                "research_question": DEFAULT_QUERY,
                "output_locale": "en",
            }
            draft = repo.create_draft(1, DEFAULT_QUERY, NOW)
            repo.complete_preflight(
                1, draft["id"], "plan_ready", plan, None, NOW
            )
            run = repo.confirm_draft(
                1,
                draft["id"],
                plan,
                "planner-unclaimed-run",
                "fixture",
                NOW,
            )
            sent = []

            def handler(request):
                sent.append(request)
                return httpx.Response(500)

            client = httpx.Client(transport=httpx.MockTransport(handler))

            for label, run_id, stage in (
                ("missing", "run-does-not-exist", "collecting"),
                ("unclaimed", run["id"], "collecting"),
                ("wrong-stage", run["id"], "screening"),
            ):
                with self.subTest(label=label):
                    model_client = ModelClient(
                        repository=repo,
                        config=config,
                        study_run_id=run_id,
                        stage=stage,
                        http_client=client,
                        api_key="fixture-key",
                        now=lambda: NOW,
                    )
                    try:
                        planner = QueryPlanner(
                            model_client,
                            study_run_id=run_id,
                            max_directions=config.query_planner.max_directions,
                            max_tokens=config.query_planner.max_tokens,
                        )
                        planner.plan(DEFAULT_QUERY, "en")
                    except (
                        LeaseOwnershipError,
                        LookupError,
                        ProviderError,
                        ValueError,
                    ):
                        pass
                    else:
                        self.fail("invalid run binding unexpectedly planned")
            self.assertEqual(sent, [])
        finally:
            if client is not None:
                client.close()
            for suffix in ("", "-wal", "-shm"):
                candidate = path + suffix
                if os.path.exists(candidate):
                    os.remove(candidate)

    def test_real_model_client_rejects_stale_run_config_before_http(self):
        path = _create_research_db()
        client = None
        try:
            config = PipelineConfig.load()
            self.assertNotEqual(
                config.config_version,
                "realtime-pipeline-v1-candidate-1",
            )
            repo = StudyRepository(path)
            plan = {
                "config_version": "realtime-pipeline-v1-candidate-1",
                "research_question": DEFAULT_QUERY,
                "output_locale": "en",
            }
            draft = repo.create_draft(1, DEFAULT_QUERY, NOW)
            repo.complete_preflight(
                1, draft["id"], "plan_ready", plan, None, NOW
            )
            run = repo.confirm_draft(
                1,
                draft["id"],
                plan,
                "planner-stale-config",
                "fixture",
                NOW,
            )
            repo.claim_next("planner-worker", NOW, config.worker.lease_seconds)
            sent = []

            def handler(request):
                sent.append(request)
                return httpx.Response(500)

            client = httpx.Client(transport=httpx.MockTransport(handler))
            model_client = ModelClient(
                repository=repo,
                config=config,
                study_run_id=run["id"],
                stage="collecting",
                http_client=client,
                api_key="fixture-key",
                now=lambda: NOW,
            )
            with self.assertRaises(ValueError):
                QueryPlanner(
                    model_client,
                    study_run_id=run["id"],
                    max_directions=config.query_planner.max_directions,
                    max_tokens=config.query_planner.max_tokens,
                ).plan(DEFAULT_QUERY, "en")
            self.assertEqual(sent, [])
            self.assertEqual(repo.count_provider_calls(run["id"]), 0)
        finally:
            if client is not None:
                client.close()
            for suffix in ("", "-wal", "-shm"):
                candidate = path + suffix
                if os.path.exists(candidate):
                    os.remove(candidate)


if __name__ == "__main__":
    unittest.main()
