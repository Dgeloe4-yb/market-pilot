# -*- coding: utf-8 -*-
"""Unified provider client tests. Run with: python test_provider_clients.py"""

from __future__ import annotations

import asyncio
import json
import gc
import os
import sqlite3
import tempfile
import threading
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import MappingProxyType
from unittest.mock import patch

import httpx

from research.config import ConfigSection, PipelineConfig
from research.dto import AccountDTO, CommentPageDTO, SearchPageDTO
from research.errors import ProviderError
from research.evidence import (
    EvidenceService,
    canonical_request_json,
    provider_request_hash,
)
from research.model_client import ModelClient, ModelRequest, ModelResult, _response_error
from research.query_planner import (
    PlannerOutputInvalid,
    QueryPlan,
    QueryPlanner,
    RequestedSource,
    SearchDirection,
)
from research.rednote_client import REDnoteClient, _ENDPOINTS
from research.repository import (
    LeaseOwnershipError,
    ProviderBudgetExceeded,
    StudyRepository,
)
from research.schema import apply_research_migrations


NOW = "2026-07-23T08:00:00Z"
FIXTURE_DIR = Path(__file__).parent / "tests" / "fixtures" / "rednote"
PLAN = {
    "question": "fixture provider clients",
    "sources": ["rednote"],
    "config_version": "realtime-pipeline-v1-candidate-1",
}


def later(value: str, seconds: int) -> str:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    result = parsed + timedelta(seconds=seconds)
    return result.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def load_fixture(name: str):
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def create_database(path: str) -> None:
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
            "VALUES(1,'provider@example.invalid','fixture',1,?)",
            (NOW,),
        )
        con.commit()
        apply_research_migrations(con)
    finally:
        con.close()


def mark_ready(repo: StudyRepository, draft: dict) -> None:
    plan_json = json.dumps(PLAN, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    con = sqlite3.connect(repo.db_path)
    try:
        con.execute(
            "UPDATE study_drafts SET status='plan_ready',plan_json=? WHERE id=?",
            (plan_json, draft["id"]),
        )
        con.commit()
    finally:
        con.close()


def create_claimed_run(path: str, *, execution_mode: str = "fixture"):
    create_database(path)
    repo = StudyRepository(path)
    draft = repo.create_draft(1, "provider fixture", NOW)
    mark_ready(repo, draft)
    run = repo.confirm_draft(
        1, draft["id"], PLAN, f"submission:{Path(path).name}", execution_mode, NOW
    )
    repo.claim_next("provider-worker", NOW, 600)
    return repo, run


def config_with(*, rednote=None, model=None, budget=None, collection=None) -> PipelineConfig:
    config = PipelineConfig.load(
        Path(__file__).parent / "config" / "realtime_pipeline.v2.json"
    )

    def section(current, changes):
        values = dict(current.values)
        values.update(changes or {})
        return ConfigSection(MappingProxyType(values))

    return replace(
        config,
        rednote=section(config.rednote, rednote),
        model=section(config.model, model),
        budget=section(config.budget, budget),
        collection=section(config.collection, collection),
    )


class SequenceHandler:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if not self.outcomes:
            raise AssertionError("unexpected HTTP request")
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            if isinstance(outcome, httpx.RequestError):
                outcome._request = request
            raise outcome
        if callable(outcome):
            outcome = outcome(request)
        if isinstance(outcome, httpx.Response):
            return outcome
        return httpx.Response(200, json=outcome, request=request)


def http_client(handler: SequenceHandler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def rows(path: str, sql: str, parameters=()):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in con.execute(sql, parameters).fetchall()]
    finally:
        con.close()


class ProviderClientTests(unittest.TestCase):
    def setUp(self):
        descriptor, self.db_path = tempfile.mkstemp(
            prefix="mp-provider-clients-", suffix=".db", dir=Path(__file__).parent
        )
        os.close(descriptor)
        self.repo, self.run = create_claimed_run(self.db_path)
        self.config = config_with(rednote={"max_retries": 1}, model={"max_retries": 1})

    def tearDown(self):
        gc.collect()
        for suffix in ("", "-wal", "-shm"):
            path = self.db_path + suffix
            if os.path.exists(path):
                os.remove(path)

    def rednote(self, outcomes, *, repo=None, config=None, api_key="fixture-tikhub-key"):
        handler = SequenceHandler(outcomes)
        client = REDnoteClient(
            repository=repo or self.repo,
            config=config or self.config,
            study_run_id=self.run["id"],
            stage="collecting",
            http_client=http_client(handler),
            api_key=api_key,
            now=lambda: NOW,
        )
        return client, handler

    def model(self, outcomes, *, repo=None, config=None, api_key="fixture-deepseek-key"):
        handler = SequenceHandler(outcomes)
        client = ModelClient(
            repository=repo or self.repo,
            config=config or self.config,
            study_run_id=self.run["id"],
            stage="collecting",
            http_client=http_client(handler),
            api_key=api_key,
            now=lambda: NOW,
        )
        return client, handler

    def test_http_failures_have_explicit_scope_and_safe_subtype(self):
        cases = (
            (400, "content_failure", "http_4xx_content"),
            (422, "content_failure", "http_4xx_content"),
            (429, "transient_failure", "rate_limited"),
            (503, "transient_failure", "http_5xx"),
            (401, "global_external_failure", "authentication_failed"),
            (402, "global_external_failure", "payment_or_quota_exhausted"),
        )
        for status, scope, subtype in cases:
            with self.subTest(status=status):
                response = httpx.Response(
                    status,
                    headers={"Retry-After": "45"},
                    request=httpx.Request("GET", "https://provider.invalid"),
                )
                error = _response_error(response)
                self.assertEqual(getattr(error, "scope", None), scope)
                self.assertEqual(getattr(error, "safe_subtype", None), subtype)
                self.assertNotIn("body", str(error))

    def test_unexpected_internal_exception_is_not_wrapped_as_provider_unknown(self):
        config = PipelineConfig.load(
            Path(__file__).parent / "config" / "realtime_pipeline.v3.json"
        )
        client, _handler = self.rednote(
            [RuntimeError("internal invariant")],
            config=config,
        )

        caught = None
        try:
            client.search_posts("猫咪零食", None, "call:v3:internal")
        except BaseException as error:
            caught = error

        self.assertIsInstance(caught, RuntimeError)
        self.assertEqual(str(caught), "internal invariant")

    def test_v3_collecting_call_executes_at_most_one_http_attempt(self):
        config = PipelineConfig.load(
            Path(__file__).parent / "config" / "realtime_pipeline.v3.json"
        )
        client, handler = self.rednote(
            [httpx.Response(503), load_fixture("search_page.json")],
            config=config,
        )

        with self.assertRaises(ProviderError) as caught:
            client.search_posts("猫咪零食", None, "call:v3:single-attempt")

        self.assertEqual(caught.exception.scope, "transient_failure")
        self.assertEqual(caught.exception.safe_subtype, "http_5xx")
        self.assertEqual(len(handler.requests), 1)

    def test_v3_collecting_failure_is_not_reserved_again_after_restart(self):
        config = PipelineConfig.load(
            Path(__file__).parent / "config" / "realtime_pipeline.v3.json"
        )
        safe_request = {"query": "restart single attempt", "cursor": None}
        request_hash = provider_request_hash(safe_request)
        call_key = "collect:run:search-unit:cycle:1:v3"
        reservation = self.repo.reserve_provider_attempt(
            self.run["id"],
            call_key,
            "collecting",
            "tikhub",
            "search_posts",
            request_hash,
            1,
            NOW,
            budget_config=config,
        )
        self.repo.record_provider_attempt(
            self.run["id"],
            call_key,
            "collecting",
            "tikhub",
            "search_posts",
            request_hash,
            reservation["attempt_no"],
            "technical_failure",
            NOW,
            later(NOW, 1),
            now=later(NOW, 1),
            request_units=1,
            error_code="timeout",
        )

        restarted = StudyRepository(self.db_path)
        restarted.claim_next("provider-worker-restarted", later(NOW, 601), 600)
        replay = restarted.reserve_provider_attempt(
            self.run["id"],
            call_key,
            "collecting",
            "tikhub",
            "search_posts",
            request_hash,
            1,
            later(NOW, 601),
            budget_config=config,
        )

        self.assertFalse(replay["should_execute"])
        self.assertEqual(replay["reconciliation_status"], "retry_exhausted")
        self.assertEqual(rows(
            self.db_path,
            "SELECT COUNT(*) AS count FROM usage_ledger "
            "WHERE provider_call_id=?",
            (reservation["id"],),
        )[0]["count"], 1)

    def test_v3_failure_ledger_contains_only_safe_resilience_diagnostics(self):
        config = PipelineConfig.load(
            Path(__file__).parent / "config" / "realtime_pipeline.v3.json"
        )
        call_key = "collect:run:comment-unit:cycle:2:v3"
        client, handler = self.rednote(
            [httpx.Response(429, headers={"Retry-After": "45"})],
            config=config,
        )

        with self.assertRaises(ProviderError):
            client.search_posts("safe diagnostics", None, call_key)

        self.assertEqual(len(handler.requests), 1)
        ledger = rows(
            self.db_path,
            "SELECT failure_scope,safe_failure_subtype,http_status_code,"
            "retry_cycle,work_unit_hash FROM usage_ledger u "
            "JOIN provider_calls pc ON pc.id=u.provider_call_id "
            "WHERE pc.idempotency_key=?",
            (call_key,),
        )[0]
        self.assertEqual(
            {
                "failure_scope": ledger["failure_scope"],
                "safe_failure_subtype": ledger["safe_failure_subtype"],
                "http_status_code": ledger["http_status_code"],
                "retry_cycle": ledger["retry_cycle"],
            },
            {
                "failure_scope": "transient_failure",
                "safe_failure_subtype": "rate_limited",
                "http_status_code": 429,
                "retry_cycle": 2,
            },
        )
        self.assertRegex(ledger["work_unit_hash"], r"^[0-9a-f]{64}$")

    def test_search_uses_image_notes_only(self):
        client, handler = self.rednote([load_fixture("search_page.json")])

        client.search_posts("猫咪 软便", None, "search:image-only")

        request = handler.requests[0]
        self.assertEqual(request.url.params["keyword"], "猫咪 软便")
        self.assertEqual(request.url.params["note_type"], "普通笔记")

    def test_rednote_four_endpoints_use_stable_dtos_exact_safe_requests_and_attempt_ledgers(self):
        client, handler = self.rednote(
            [
                load_fixture("search_page.json"),
                load_fixture("post_detail.json"),
                load_fixture("comment_page.json"),
                load_fixture("account.json"),
            ]
        )

        page = client.search_posts("电动车体验", None, "call:search")
        post, author = client.fetch_post("note-fixture-001", "call:post")
        comments = client.fetch_comments("note-fixture-001", None, "call:comments")
        account = client.fetch_account("account-fixture-001", "call:account")

        self.assertIsInstance(page, SearchPageDTO)
        self.assertEqual(post.source_post_id, "note-fixture-001")
        self.assertIsInstance(author, AccountDTO)
        self.assertIsInstance(comments, CommentPageDTO)
        self.assertIsInstance(account, AccountDTO)
        self.assertEqual(len(handler.requests), 4)
        self.assertEqual(
            handler.requests[1].url.path,
            "/api/v1/xiaohongshu/app_v2/get_image_note_detail",
        )
        persisted = rows(
            self.db_path,
            "SELECT pc.operation,cache.request_json,pc.request_hash,pc.response_ref_type,"
            "u.attempt_no,u.final_status,u.request_units "
            "FROM provider_calls pc JOIN provider_cache cache ON cache.cache_key=pc.response_ref_id "
            "JOIN usage_ledger u ON u.provider_call_id=pc.id ORDER BY pc.operation",
        )
        expected = {
            "fetch_account": {"account_id": "account-fixture-001"},
            "fetch_comments": {"post_id": "note-fixture-001", "cursor": None},
            "fetch_post": {
                "post_id": "note-fixture-001",
                "note_kind": "image",
            },
            "search_posts": {"query": "电动车体验", "cursor": None},
        }
        self.assertEqual(len(persisted), 4)
        for row in persisted:
            request = expected[row["operation"]]
            self.assertEqual(row["request_json"], canonical_request_json(request))
            self.assertEqual(row["request_hash"], provider_request_hash(request))
            self.assertEqual(row["response_ref_type"], "provider_cache")
            self.assertEqual(row["attempt_no"], 1)
            self.assertEqual(row["final_status"], "succeeded")
            self.assertEqual(row["request_units"], 1)
            self.assertNotIn("key", row["request_json"].casefold())
            self.assertNotIn("authorization", row["request_json"].casefold())

    def test_account_hydration_preserves_the_observed_comment_account_identity(self):
        con = sqlite3.connect(self.db_path)
        try:
            con.execute(
                "UPDATE study_runs SET execution_mode='integration' WHERE id=?",
                (self.run["id"],),
            )
            con.commit()
        finally:
            con.close()
        payload = load_fixture("account.json")
        payload["data"]["data"]["user_id"] = "canonical-account-from-profile"
        observed_account_id = "comment-account-lookup-alias"
        client, _handler = self.rednote([payload])

        account = client.fetch_account(observed_account_id, "call:account-alias")

        self.assertEqual(account.source_account_id, observed_account_id)
        provider_call = rows(
            self.db_path,
            "SELECT id FROM provider_calls WHERE operation='fetch_account'",
        )[0]
        snapshot_id = EvidenceService(self.db_path).store_snapshot(
            account, provider_call["id"]
        )
        snapshot = rows(
            self.db_path,
            "SELECT source_object_id FROM source_snapshots WHERE id=?",
            (snapshot_id,),
        )[0]
        self.assertEqual(snapshot["source_object_id"], observed_account_id)

    def test_video_summary_never_calls_video_detail(self):
        client, handler = self.rednote([load_fixture("search_page.json")])
        page = client.search_posts("视频体验", None, "call:video-search")
        video_post = next(
            post for post in page.posts if "video" in post.media_types
        )

        with self.assertRaises(ProviderError) as raised:
            client.fetch_post(video_post.source_post_id, "call:video-detail")

        self.assertEqual(raised.exception.code, "invalid_response")
        self.assertEqual(len(handler.requests), 1)

    def test_client_surface_has_no_sub_comment_operation(self):
        self.assertNotIn("fetch_sub_comments", _ENDPOINTS)
        self.assertNotIn("fetch_video_post", _ENDPOINTS)
        self.assertFalse(hasattr(REDnoteClient, "fetch_sub_comments"))

    def test_comment_request_uses_like_count_and_embedded_replies(self):
        client, handler = self.rednote([load_fixture("comment_page.json")])

        page = client.fetch_comments(
            "note-fixture-001", None, "comments:like-count"
        )

        self.assertEqual(
            handler.requests[0].url.params["sort_strategy"],
            "like_count",
        )
        self.assertEqual(len(page.comments[0].replies), 1)

    def test_rednote_search_cursor_advances_the_app_v2_page(self):
        first_payload = load_fixture("search_page.json")
        second_payload = load_fixture("search_page.json")
        second_payload["data"]["has_more"] = False
        client, handler = self.rednote([first_payload, second_payload])

        first = client.search_posts("分页验证", None, "call:search-page-1")
        second = client.search_posts(
            "分页验证", first.cursor, "call:search-page-2"
        )

        self.assertTrue(first.has_more)
        self.assertFalse(second.has_more)
        self.assertEqual(handler.requests[0].url.params["page"], "1")
        self.assertEqual(handler.requests[1].url.params["page"], "2")
        self.assertEqual(
            handler.requests[1].url.params["search_id"], "search-fixture-001"
        )
        self.assertEqual(
            handler.requests[1].url.params["search_session_id"],
            "session-fixture-001",
        )

    def test_retryable_http_statuses_create_one_logical_call_and_one_ledger_per_attempt(self):
        for status, expected_code in ((408, "timeout"), (429, "rate_limited"), (500, "provider_unavailable")):
            with self.subTest(status=status):
                call_key = f"retry:{status}"
                client, handler = self.rednote(
                    [httpx.Response(status), load_fixture("search_page.json")]
                )
                result = client.search_posts("重试", None, call_key)
                self.assertIsInstance(result, SearchPageDTO)
                self.assertEqual(len(handler.requests), 2)
                calls = rows(
                    self.db_path,
                    "SELECT id,status,attempt_count FROM provider_calls WHERE idempotency_key=?",
                    (call_key,),
                )
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0]["status"], "succeeded")
                self.assertEqual(calls[0]["attempt_count"], 2)
                usage = rows(
                    self.db_path,
                    "SELECT attempt_no,final_status,error_code,request_units FROM usage_ledger "
                    "WHERE provider_call_id=? ORDER BY attempt_no",
                    (calls[0]["id"],),
                )
                self.assertEqual(
                    usage,
                    [
                        {
                            "attempt_no": 1,
                            "final_status": "technical_failure",
                            "error_code": expected_code,
                            "request_units": 1,
                        },
                        {
                            "attempt_no": 2,
                            "final_status": "succeeded",
                            "error_code": None,
                            "request_units": 1,
                        },
                    ],
                )

    def test_timeout_and_connect_error_retry_but_auth_quota_and_bad_json_do_not(self):
        retryable = (
            (httpx.ReadTimeout("slow"), "timeout"),
            (httpx.ConnectError("offline"), "provider_unavailable"),
            (httpx.RemoteProtocolError("truncated response"), "provider_unavailable"),
        )
        for index, (failure, _code) in enumerate(retryable):
            with self.subTest(retry=type(failure).__name__):
                client, handler = self.rednote([failure, load_fixture("search_page.json")])
                client.search_posts("网络", None, f"network:{index}")
                self.assertEqual(len(handler.requests), 2)

        non_retryable = (
            (httpx.Response(401), "authentication_failed"),
            (httpx.Response(403), "authentication_failed"),
            (httpx.Response(402), "payment_or_quota_exhausted"),
            (httpx.Response(400), "invalid_response"),
            (httpx.Response(422), "invalid_response"),
            (httpx.Response(200, content=b"not-json"), "invalid_response"),
        )
        for index, (failure, code) in enumerate(non_retryable):
            with self.subTest(code=code):
                client, handler = self.rednote([failure, load_fixture("search_page.json")])
                with self.assertRaises(ProviderError) as caught:
                    client.search_posts("不重试", None, f"no-retry:{index}")
                self.assertEqual(caught.exception.code, code)
                self.assertFalse(caught.exception.retryable)
                self.assertEqual(len(handler.requests), 1)
                self.assertNotIn("fixture-tikhub-key", str(caught.exception))
                self.assertEqual(rows(
                    self.db_path,
                    "SELECT u.final_status,u.error_code FROM usage_ledger u "
                    "JOIN provider_calls pc ON pc.id=u.provider_call_id "
                    "WHERE pc.idempotency_key=?",
                    (f"no-retry:{index}",),
                ), [{
                    "final_status": "technical_failure",
                    "error_code": code,
                }])

        request = httpx.Request("GET", "https://provider.invalid/test")
        response = httpx.Response(403, request=request)
        mapped = ProviderError.from_exception(
            httpx.HTTPStatusError("forbidden", request=request, response=response)
        )
        self.assertEqual(mapped.code, "authentication_failed")

    def test_legal_json_with_invalid_rednote_shape_is_a_billed_invalid_response(self):
        client, handler = self.rednote([{}])
        with self.assertRaises(ProviderError) as caught:
            client.search_posts("结构错误", None, "invalid:shape")
        self.assertEqual(caught.exception.code, "invalid_response")
        self.assertEqual(len(handler.requests), 1)
        self.assertEqual(rows(
            self.db_path,
            "SELECT u.final_status,u.error_code,u.request_units FROM usage_ledger u "
            "JOIN provider_calls pc ON pc.id=u.provider_call_id "
            "WHERE pc.idempotency_key='invalid:shape'",
        ), [{
            "final_status": "technical_failure",
            "error_code": "invalid_response",
            "request_units": 1,
        }])

    def test_nonfinite_provider_json_is_finalized_as_invalid_response_without_cache(self):
        for index, nonfinite in enumerate((float("nan"), float("inf"))):
            with self.subTest(nonfinite=repr(nonfinite)):
                payload = load_fixture("search_page.json")
                payload["diagnostic"] = nonfinite
                call_key = f"invalid:nonfinite:{index}"
                raw_payload = json.dumps(payload, ensure_ascii=False, allow_nan=True).encode()
                client, handler = self.rednote([
                    httpx.Response(200, content=raw_payload)
                ])
                with self.assertRaises(ProviderError) as caught:
                    client.search_posts("非有限", None, call_key)
                self.assertEqual(caught.exception.code, "invalid_response")
                self.assertEqual(len(handler.requests), 1)
                self.assertEqual(rows(
                    self.db_path,
                    "SELECT u.final_status,u.error_code,u.request_units "
                    "FROM usage_ledger u JOIN provider_calls pc "
                    "ON pc.id=u.provider_call_id WHERE pc.idempotency_key=?",
                    (call_key,),
                ), [{
                    "final_status": "technical_failure",
                    "error_code": "invalid_response",
                    "request_units": 1,
                }])
                self.assertEqual(rows(
                    self.db_path,
                    "SELECT COUNT(*) AS count FROM provider_cache cache "
                    "JOIN provider_calls pc ON pc.response_ref_id=cache.cache_key "
                    "WHERE pc.idempotency_key=?",
                    (call_key,),
                )[0]["count"], 0)

    def test_max_retries_means_initial_attempt_plus_configured_retries(self):
        config = config_with(rednote={"max_retries": 2})
        client, handler = self.rednote(
            [httpx.Response(503), httpx.Response(503), httpx.Response(503)],
            config=config,
        )
        with self.assertRaises(ProviderError) as caught:
            client.search_posts("耗尽", None, "retry:exhausted")
        self.assertEqual(caught.exception.code, "provider_unavailable")
        self.assertEqual(len(handler.requests), 3)
        call_id = rows(
            self.db_path,
            "SELECT id FROM provider_calls WHERE idempotency_key='retry:exhausted'",
        )[0]["id"]
        self.assertEqual(len(rows(
            self.db_path,
            "SELECT id FROM usage_ledger WHERE provider_call_id=?",
            (call_id,),
        )), 3)

    def test_retryable_failure_continues_from_durable_attempt_number_after_new_claim(self):
        config = config_with(rednote={"max_retries": 2})
        safe_request = {"query": "跨进程重试", "cursor": None}
        request_hash = provider_request_hash(safe_request)
        reservation = self.repo.reserve_provider_attempt(
            self.run["id"], "restart:retryable", "collecting", "tikhub",
            "search_posts", request_hash, 1, NOW, budget_config=config,
        )
        self.repo.record_provider_attempt(
            self.run["id"], "restart:retryable", "collecting", "tikhub",
            "search_posts", request_hash, reservation["attempt_no"],
            "technical_failure", NOW, later(NOW, 1), now=later(NOW, 1),
            request_units=1, error_code="timeout",
        )

        restarted_repo = StudyRepository(self.db_path)
        restarted_repo.claim_next("provider-worker-restarted", later(NOW, 601), 600)
        handler = SequenceHandler([httpx.Response(503), load_fixture("search_page.json")])
        client = REDnoteClient(
            repository=restarted_repo, config=config,
            study_run_id=self.run["id"], stage="collecting",
            http_client=http_client(handler), api_key="fixture",
            now=lambda: later(NOW, 601),
        )
        result = client.search_posts("跨进程重试", None, "restart:retryable")

        self.assertIsInstance(result, SearchPageDTO)
        self.assertEqual(len(handler.requests), 2)
        self.assertEqual(rows(
            self.db_path,
            "SELECT attempt_no,final_status,error_code FROM usage_ledger "
            "WHERE provider_call_id=? ORDER BY attempt_no",
            (reservation["id"],),
        ), [
            {"attempt_no": 1, "final_status": "technical_failure", "error_code": "timeout"},
            {"attempt_no": 2, "final_status": "technical_failure", "error_code": "provider_unavailable"},
            {"attempt_no": 3, "final_status": "succeeded", "error_code": None},
        ])

    def test_nonretryable_and_exhausted_failures_never_issue_another_http_request(self):
        config = config_with(rednote={"max_retries": 2})

        def persist_failure(call_key, query, error_code, attempts):
            safe_request = {"query": query, "cursor": None}
            request_hash = provider_request_hash(safe_request)
            call_id = None
            for attempt_no in range(1, attempts + 1):
                reservation = self.repo.reserve_provider_attempt(
                    self.run["id"], call_key, "collecting", "tikhub",
                    "search_posts", request_hash, attempt_no,
                    later(NOW, attempt_no), budget_config=config,
                )
                call_id = reservation["id"]
                self.repo.record_provider_attempt(
                    self.run["id"], call_key, "collecting", "tikhub",
                    "search_posts", request_hash, reservation["attempt_no"],
                    "technical_failure", later(NOW, attempt_no),
                    later(NOW, attempt_no + 1), now=later(NOW, attempt_no + 1),
                    request_units=1, error_code=error_code,
                )
            return call_id

        nonretryable_codes = (
            "authentication_failed",
            "payment_or_quota_exhausted",
            "invalid_response",
            "content_unavailable",
        )
        for index, error_code in enumerate(nonretryable_codes):
            with self.subTest(error_code=error_code):
                call_key = f"restart:nonretryable:{index}"
                query = f"非重试失败{index}"
                persist_failure(call_key, query, error_code, 1)
                blocked_client, blocked_handler = self.rednote(
                    [AssertionError("nonretryable failure must not call HTTP")],
                    config=config,
                )
                with self.assertRaises(ProviderError) as blocked_error:
                    blocked_client.search_posts(query, None, call_key)
                self.assertEqual(blocked_error.exception.code, error_code)
                self.assertEqual(len(blocked_handler.requests), 0)

        exhausted_call_id = persist_failure(
            "restart:exhausted", "重试耗尽", "provider_unavailable", 3
        )
        exhausted_client, exhausted_handler = self.rednote(
            [AssertionError("exhausted failure must not call HTTP")], config=config
        )
        with self.assertRaises(ProviderError) as exhausted_error:
            exhausted_client.search_posts("重试耗尽", None, "restart:exhausted")
        self.assertEqual(exhausted_error.exception.code, "provider_unavailable")
        self.assertEqual(len(exhausted_handler.requests), 0)
        self.assertEqual(len(rows(
            self.db_path,
            "SELECT id FROM usage_ledger WHERE provider_call_id=?",
            (exhausted_call_id,),
        )), 3)

    def test_saturated_budget_restores_persisted_nonretryable_error_before_budget_gate(self):
        config = config_with(
            rednote={"max_retries": 0},
            budget={"hard_provider_calls": 1, "soft_provider_calls": 1},
        )
        safe_request = {"query": "预算认证失败", "cursor": None}
        request_hash = provider_request_hash(safe_request)
        reservation = self.repo.reserve_provider_attempt(
            self.run["id"], "budget-history:auth", "collecting", "tikhub",
            "search_posts", request_hash, 1, NOW, budget_config=config,
        )
        self.repo.record_provider_attempt(
            self.run["id"], "budget-history:auth", "collecting", "tikhub",
            "search_posts", request_hash, reservation["attempt_no"],
            "technical_failure", NOW, later(NOW, 1), now=later(NOW, 1),
            request_units=1, error_code="authentication_failed",
        )

        client, handler = self.rednote(
            [AssertionError("persisted nonretryable call must not call HTTP")],
            config=config,
        )
        with self.assertRaises(ProviderError) as caught:
            client.search_posts("预算认证失败", None, "budget-history:auth")
        self.assertEqual(caught.exception.code, "authentication_failed")
        self.assertEqual(len(handler.requests), 0)
        self.assertEqual(len(rows(
            self.db_path,
            "SELECT id FROM usage_ledger WHERE provider_call_id=?",
            (reservation["id"],),
        )), 1)

    def test_saturated_budget_restores_last_retry_error_when_attempts_are_exhausted(self):
        config = config_with(
            rednote={"max_retries": 0},
            budget={"hard_provider_calls": 1, "soft_provider_calls": 1},
        )
        safe_request = {"query": "预算重试耗尽", "cursor": None}
        request_hash = provider_request_hash(safe_request)
        reservation = self.repo.reserve_provider_attempt(
            self.run["id"], "budget-history:exhausted", "collecting", "tikhub",
            "search_posts", request_hash, 1, NOW, budget_config=config,
        )
        self.repo.record_provider_attempt(
            self.run["id"], "budget-history:exhausted", "collecting", "tikhub",
            "search_posts", request_hash, reservation["attempt_no"],
            "technical_failure", NOW, later(NOW, 1), now=later(NOW, 1),
            request_units=1, error_code="provider_unavailable",
        )

        client, handler = self.rednote(
            [AssertionError("exhausted logical call must not call HTTP")],
            config=config,
        )
        with self.assertRaises(ProviderError) as caught:
            client.search_posts(
                "预算重试耗尽", None, "budget-history:exhausted"
            )
        self.assertEqual(caught.exception.code, "provider_unavailable")
        self.assertEqual(len(handler.requests), 0)
        self.assertEqual(len(rows(
            self.db_path,
            "SELECT id FROM usage_ledger WHERE provider_call_id=?",
            (reservation["id"],),
        )), 1)

    def test_saturated_budget_reconciles_orphan_before_budget_gate_without_new_attempt(self):
        config = config_with(
            rednote={"max_retries": 0},
            budget={"hard_provider_calls": 1, "soft_provider_calls": 1},
        )
        safe_request = {"query": "预算孤儿", "cursor": None}
        request_hash = provider_request_hash(safe_request)
        reservation = self.repo.reserve_provider_attempt(
            self.run["id"], "budget-history:orphan", "collecting", "tikhub",
            "search_posts", request_hash, 1, NOW, budget_config=config,
        )

        restarted_repo = StudyRepository(self.db_path)
        restarted_repo.claim_next("budget-orphan-restart", later(NOW, 601), 600)
        handler = SequenceHandler([
            AssertionError("orphan reconciliation must not call HTTP")
        ])
        client = REDnoteClient(
            repository=restarted_repo, config=config,
            study_run_id=self.run["id"], stage="collecting",
            http_client=http_client(handler), api_key="fixture",
            now=lambda: later(NOW, 601),
        )
        with self.assertRaises(ProviderError) as caught:
            client.search_posts("预算孤儿", None, "budget-history:orphan")
        self.assertEqual(caught.exception.code, "provider_unavailable")
        self.assertEqual(caught.exception.scope, "transient_failure")
        self.assertEqual(caught.exception.safe_subtype, "legacy_unknown")
        self.assertEqual(len(handler.requests), 0)
        self.assertEqual(rows(
            self.db_path,
            "SELECT final_status,error_code,request_units FROM usage_ledger "
            "WHERE provider_call_id=?",
            (reservation["id"],),
        ), [{
            "final_status": "technical_failure",
            "error_code": "orphaned_reservation",
            "request_units": 0,
        }])

    def test_orphaned_model_attempt_preserves_reserved_token_budget(self):
        config = PipelineConfig.load(
            Path(__file__).parent / "config" / "realtime_pipeline.v3.json"
        )
        safe_request = {"messages": [{"role": "user", "content": "fixture"}]}
        request_hash = provider_request_hash(safe_request)
        reservation = self.repo.reserve_provider_attempt(
            self.run["id"], "model:orphaned-budget", "collecting", "deepseek",
            "candidate_profile_batch", request_hash, 1, NOW,
            budget_config=config,
            reserved_input_tokens=123,
            reserved_output_tokens=456,
        )

        restarted_repo = StudyRepository(self.db_path)
        restarted_repo.claim_next("model-orphan-restart", later(NOW, 601), 600)
        reconciled = restarted_repo.reserve_provider_attempt(
            self.run["id"], "model:orphaned-budget", "collecting", "deepseek",
            "candidate_profile_batch", request_hash, 1, later(NOW, 601),
            budget_config=config,
            reserved_input_tokens=123,
            reserved_output_tokens=456,
        )

        self.assertFalse(reconciled["should_execute"])
        self.assertEqual(reconciled["reconciliation_status"], "orphaned_reservation")
        self.assertEqual(rows(
            self.db_path,
            "SELECT final_status,error_code,input_tokens,output_tokens "
            "FROM usage_ledger WHERE provider_call_id=?",
            (reservation["id"],),
        ), [{
            "final_status": "technical_failure",
            "error_code": "orphaned_reservation",
            "input_tokens": 123,
            "output_tokens": 456,
        }])

    def test_report_localization_is_not_blocked_by_collection_deadline(self):
        config = PipelineConfig.load(
            Path(__file__).parent / "config" / "realtime_pipeline.v3.json"
        )
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        try:
            StudyRepository._assert_provider_budget_in_connection(
                con,
                self.run["id"],
                "deepseek",
                "localize_report",
                config,
                stage="report_localization",
                attempt_started_at=later(
                    NOW, config.collection.time_limit_seconds + 1
                ),
                reserved_input_tokens=1,
                reserved_output_tokens=1,
            )
        finally:
            con.close()

    def test_cancel_budget_and_missing_live_claim_block_http_before_reservation(self):
        self.repo.request_cancel(1, self.run["id"], NOW)
        cancelled, cancelled_handler = self.rednote([load_fixture("search_page.json")])
        with self.assertRaises(ProviderError) as caught:
            cancelled.search_posts("取消", None, "blocked:cancel")
        self.assertEqual(caught.exception.code, "cancelled")
        self.assertEqual(len(cancelled_handler.requests), 0)
        self.assertEqual(rows(
            self.db_path,
            "SELECT COUNT(*) AS count FROM provider_calls WHERE idempotency_key='blocked:cancel'",
        )[0]["count"], 0)

        descriptor, other_path = tempfile.mkstemp(
            prefix="mp-provider-budget-", suffix=".db", dir=Path(__file__).parent
        )
        os.close(descriptor)
        try:
            repo, run = create_claimed_run(other_path)
            limited = config_with(budget={"hard_provider_calls": 1, "soft_provider_calls": 1})
            first_handler = SequenceHandler([load_fixture("search_page.json")])
            first = REDnoteClient(
                repository=repo, config=limited, study_run_id=run["id"], stage="collecting",
                http_client=http_client(first_handler), api_key="fixture", now=lambda: NOW,
            )
            first.search_posts("预算", None, "budget:first")
            second_handler = SequenceHandler([load_fixture("search_page.json")])
            second = REDnoteClient(
                repository=repo, config=limited, study_run_id=run["id"], stage="collecting",
                http_client=http_client(second_handler), api_key="fixture", now=lambda: NOW,
            )
            with self.assertRaises(ProviderError) as caught:
                second.search_posts("预算二", None, "budget:second")
            self.assertEqual(caught.exception.code, "hard_budget_exhausted")
            self.assertFalse(caught.exception.retryable)
            self.assertEqual(len(second_handler.requests), 0)

            unclaimed_repo = StudyRepository(other_path)
            unclaimed_handler = SequenceHandler([load_fixture("search_page.json")])
            unclaimed = REDnoteClient(
                repository=unclaimed_repo,
                config=config_with(budget={"hard_provider_calls": 3}),
                study_run_id=run["id"], stage="collecting",
                http_client=http_client(unclaimed_handler), api_key="fixture", now=lambda: NOW,
            )
            with self.assertRaises(LeaseOwnershipError):
                unclaimed.search_posts("无租约", None, "blocked:claim")
            self.assertEqual(len(unclaimed_handler.requests), 0)
        finally:
            gc.collect()
            for suffix in ("", "-wal", "-shm"):
                path = other_path + suffix
                if os.path.exists(path):
                    os.remove(path)

    def test_soft_budget_does_not_block_an_authorized_atomic_call(self):
        config = config_with(
            budget={"soft_provider_calls": 1, "hard_provider_calls": 3}
        )
        client, handler = self.rednote(
            [load_fixture("search_page.json"), load_fixture("search_page.json")],
            config=config,
        )
        client.search_posts("软一", None, "soft:first")
        client.search_posts("软二", None, "soft:second")
        self.assertEqual(len(handler.requests), 2)

    def test_configured_timeouts_are_passed_to_rednote_and_model_http_requests(self):
        rednote_config = config_with(rednote={"timeout_seconds": 7})
        rednote, rednote_handler = self.rednote(
            [load_fixture("search_page.json")], config=rednote_config
        )
        rednote.search_posts("超时参数", None, "timeout:rednote")
        self.assertEqual(
            set(rednote_handler.requests[0].extensions["timeout"].values()), {7.0}
        )

        model_config = config_with(model={"timeout_seconds": 11})
        model, model_handler = self.model([{
            "choices": [{"message": {"content": "{}"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        }], config=model_config)
        model.generate_json(ModelRequest(
            call_key="timeout:model", operation="timeout_spy",
            messages=({"role": "user", "content": "fixture"},),
            max_tokens=8, temperature=0.0,
        ))
        self.assertEqual(
            set(model_handler.requests[0].extensions["timeout"].values()), {11.0}
        )

    def test_rednote_semaphore_enforces_configured_concurrency_limit(self):
        first_entered = threading.Event()
        second_entered = threading.Event()
        release = threading.Event()
        lock = threading.Lock()
        observed = {"active": 0, "maximum": 0, "calls": 0}
        failures = []

        def handler(request):
            with lock:
                observed["calls"] += 1
                observed["active"] += 1
                observed["maximum"] = max(observed["maximum"], observed["active"])
                if observed["calls"] == 1:
                    first_entered.set()
                else:
                    second_entered.set()
            try:
                if not release.wait(2):
                    raise AssertionError("fixture semaphore release timed out")
                return httpx.Response(
                    200, json=load_fixture("search_page.json"), request=request
                )
            finally:
                with lock:
                    observed["active"] -= 1

        config = config_with(rednote={"max_concurrency": 1})
        client = REDnoteClient(
            repository=self.repo, config=config,
            study_run_id=self.run["id"], stage="collecting",
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
            api_key="fixture", now=lambda: NOW,
        )

        def invoke(query, call_key):
            try:
                client.search_posts(query, None, call_key)
            except Exception as error:
                failures.append(error)

        first = threading.Thread(target=invoke, args=("并发一", "semaphore:first"))
        second = threading.Thread(target=invoke, args=("并发二", "semaphore:second"))
        first.start()
        try:
            self.assertTrue(first_entered.wait(1))
            second.start()
            self.assertFalse(second_entered.wait(0.1))
        finally:
            release.set()
        first.join(2)
        second.join(2)

        self.assertFalse(first.is_alive())
        self.assertFalse(second.is_alive())
        self.assertEqual(failures, [])
        self.assertEqual(observed, {"active": 0, "maximum": 1, "calls": 2})

    def test_system_interrupts_propagate_without_fake_provider_failure_ledgers(self):
        self.assertTrue(issubclass(asyncio.CancelledError, BaseException))
        self.assertFalse(issubclass(asyncio.CancelledError, Exception))

        for index, interrupt in enumerate((KeyboardInterrupt(), SystemExit(17))):
            with self.subTest(interrupt=type(interrupt).__name__):
                call_key = f"interrupt:{index}"
                client, handler = self.rednote([interrupt])
                with self.assertRaises(type(interrupt)):
                    client.search_posts("系统中断", None, call_key)
                self.assertEqual(len(handler.requests), 1)
                self.assertEqual(rows(
                    self.db_path,
                    "SELECT u.final_status,u.error_code,u.request_units "
                    "FROM usage_ledger u JOIN provider_calls pc "
                    "ON pc.id=u.provider_call_id WHERE pc.idempotency_key=?",
                    (call_key,),
                ), [{
                    "final_status": "reserved",
                    "error_code": None,
                    "request_units": 0,
                }])

    def test_reservation_rechecks_hard_budget_inside_its_write_transaction(self):
        limited = config_with(
            budget={"soft_provider_calls": 1, "hard_provider_calls": 1}
        )
        first_request = {"query": "原子预算一", "cursor": None}
        self.repo.reserve_provider_attempt(
            self.run["id"], "atomic-budget:first", "collecting", "tikhub",
            "search_posts", provider_request_hash(first_request), 1, NOW,
            budget_config=limited,
        )
        second_request = {"query": "原子预算二", "cursor": None}
        with self.assertRaises(ProviderBudgetExceeded):
            self.repo.reserve_provider_attempt(
                self.run["id"], "atomic-budget:second", "collecting", "tikhub",
                "search_posts", provider_request_hash(second_request), 1, NOW,
                budget_config=limited,
            )
        self.assertEqual(rows(
            self.db_path,
            "SELECT COUNT(*) AS count FROM provider_calls",
        )[0]["count"], 1)

    def test_v5_deepseek_reservation_does_not_require_removed_legacy_budget(self):
        config = PipelineConfig.load(
            Path(__file__).parent / "config" / "realtime_pipeline.v5.json"
        )
        reservation = self.repo.reserve_provider_attempt(
            self.run["id"],
            "v5-budget-contract:deepseek",
            "collecting",
            "deepseek",
            "query_plan",
            provider_request_hash({"messages": [{"role": "user", "content": "fixture"}]}),
            1,
            NOW,
            budget_config=config,
            reserved_input_tokens=1,
            reserved_output_tokens=config.query_planner.max_tokens,
        )

        self.assertTrue(reservation["should_execute"])
        self.assertEqual(rows(
            self.db_path,
            "SELECT final_status FROM usage_ledger WHERE provider_call_id=?",
            (reservation["id"],),
        ), [{"final_status": "reserved"}])

    def test_v5_tikhub_reservation_does_not_require_removed_legacy_budget(self):
        config = PipelineConfig.load(
            Path(__file__).parent / "config" / "realtime_pipeline.v5.json"
        )
        reservation = self.repo.reserve_provider_attempt(
            self.run["id"],
            "v5-budget-contract:tikhub",
            "collecting",
            "tikhub",
            "search_posts",
            provider_request_hash({"query": "fixture", "cursor": None}),
            1,
            NOW,
            budget_config=config,
        )

        self.assertTrue(reservation["should_execute"])
        self.assertEqual(rows(
            self.db_path,
            "SELECT final_status FROM usage_ledger WHERE provider_call_id=?",
            (reservation["id"],),
        ), [{"final_status": "reserved"}])

    def test_cancel_and_hard_budget_are_rechecked_between_retry_attempts(self):
        def cancel_during_first_attempt(request):
            self.repo.request_cancel(1, self.run["id"], NOW)
            return httpx.Response(500, request=request)

        cancelled, cancelled_handler = self.rednote(
            [cancel_during_first_attempt, load_fixture("search_page.json")]
        )
        with self.assertRaises(ProviderError) as caught:
            cancelled.search_posts("重试取消", None, "retry:cancel-between")
        self.assertEqual(caught.exception.code, "cancelled")
        self.assertEqual(len(cancelled_handler.requests), 1)

        descriptor, budget_path = tempfile.mkstemp(
            prefix="mp-provider-retry-budget-", suffix=".db", dir=Path(__file__).parent
        )
        os.close(descriptor)
        try:
            budget_repo, budget_run = create_claimed_run(budget_path)
            limited = config_with(
                rednote={"max_retries": 1},
                budget={"soft_provider_calls": 1, "hard_provider_calls": 1},
            )
            budget_handler = SequenceHandler(
                [httpx.Response(500), load_fixture("search_page.json")]
            )
            budget_client = REDnoteClient(
                repository=budget_repo, config=limited,
                study_run_id=budget_run["id"], stage="collecting",
                http_client=http_client(budget_handler), api_key="fixture",
                now=lambda: NOW,
            )
            with self.assertRaises(ProviderError) as caught:
                budget_client.search_posts(
                    "重试预算", None, "retry:budget-between"
                )
            self.assertEqual(caught.exception.code, "hard_budget_exhausted")
            self.assertFalse(caught.exception.retryable)
            self.assertEqual(len(budget_handler.requests), 1)
        finally:
            gc.collect()
            for suffix in ("", "-wal", "-shm"):
                path = budget_path + suffix
                if os.path.exists(path):
                    os.remove(path)

    def test_success_cache_and_ledger_roll_back_together_on_late_sql_failure(self):
        request = {"query": "原子成功", "cursor": None}
        request_hash = provider_request_hash(request)
        reservation = self.repo.reserve_provider_attempt(
            self.run["id"], "atomic-success", "collecting", "tikhub",
            "search_posts", request_hash, 1, NOW,
        )
        con = sqlite3.connect(self.db_path)
        try:
            con.execute(
                "CREATE TRIGGER fail_success_ledger BEFORE UPDATE ON usage_ledger "
                "WHEN new.final_status='succeeded' BEGIN "
                "SELECT RAISE(ABORT,'fixture late ledger failure'); END"
            )
            con.commit()
        finally:
            con.close()
        with self.assertRaises(sqlite3.DatabaseError):
            self.repo.record_provider_success_with_cache(
                self.run["id"], "atomic-success", "collecting", "tikhub",
                "search_posts", request, request_hash,
                load_fixture("search_page.json"), 1, NOW, NOW, later(NOW, 86400),
                now=NOW, request_units=1,
            )
        self.assertEqual(rows(
            self.db_path, "SELECT COUNT(*) AS count FROM provider_cache"
        )[0]["count"], 0)
        self.assertEqual(rows(
            self.db_path,
            "SELECT status,response_ref_type FROM provider_calls WHERE id=?",
            (reservation["id"],),
        )[0], {
            "status": "reserved", "response_ref_type": "reservation_claim_epoch"
        })
        self.assertEqual(rows(
            self.db_path,
            "SELECT final_status,request_units FROM usage_ledger WHERE provider_call_id=?",
            (reservation["id"],),
        )[0], {"final_status": "reserved", "request_units": 0})

    def test_same_content_new_logical_calls_share_cache_but_each_attempt_is_billed(self):
        payload = load_fixture("search_page.json")
        client, handler = self.rednote([payload, payload])
        client.search_posts("共享", None, "shared:first")
        client.search_posts("共享", None, "shared:second")
        self.assertEqual(len(handler.requests), 2)
        self.assertEqual(rows(
            self.db_path, "SELECT COUNT(*) AS count FROM provider_calls"
        )[0]["count"], 2)
        self.assertEqual(rows(
            self.db_path, "SELECT COUNT(*) AS count FROM provider_cache"
        )[0]["count"], 1)
        self.assertEqual(rows(
            self.db_path, "SELECT SUM(request_units) AS units FROM usage_ledger"
        )[0]["units"], 2)

    def test_original_and_replayed_dto_use_the_same_durable_fetched_at(self):
        clock_values = iter(
            [
                "2026-07-23T08:00:00.800000Z",
                "2026-07-23T08:00:00.900000Z",
                "2026-07-23T08:00:01.100000Z",
            ]
        )
        handler = SequenceHandler([load_fixture("search_page.json")])
        client = REDnoteClient(
            repository=self.repo, config=self.config,
            study_run_id=self.run["id"], stage="collecting",
            http_client=http_client(handler), api_key="fixture",
            now=lambda: next(clock_values),
        )
        original = client.search_posts("稳定时间", None, "replay:fetched-at")
        replay, replay_handler = self.rednote(
            [AssertionError("durable replay must not call HTTP")],
            repo=StudyRepository(self.db_path),
        )
        restored = replay.search_posts("稳定时间", None, "replay:fetched-at")
        self.assertEqual(restored, original)
        self.assertEqual(len(replay_handler.requests), 0)

    def test_model_hard_token_budget_blocks_the_next_attempt_without_http(self):
        limited = config_with(
            budget={"hard_input_tokens": 10_000, "hard_output_tokens": 2}
        )
        response = {
            "choices": [{"message": {"content": "{}"}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 1},
        }
        first, first_handler = self.model([response], config=limited)
        first.generate_json(ModelRequest(
            call_key="token:first", operation="token_budget",
            messages=({"role": "user", "content": "fixture"},),
            max_tokens=1, temperature=0.0,
        ))
        self.assertEqual(len(first_handler.requests), 1)
        second, second_handler = self.model(
            [response], config=limited
        )
        with self.assertRaises(ProviderError) as caught:
            second.generate_json(ModelRequest(
                call_key="token:second", operation="token_budget",
                messages=({"role": "user", "content": "fixture"},),
                max_tokens=2, temperature=0.0,
            ))
        self.assertEqual(caught.exception.code, "hard_budget_exhausted")
        self.assertFalse(caught.exception.retryable)
        self.assertEqual(len(second_handler.requests), 0)

    def test_model_token_reservation_blocks_the_last_request_before_http(self):
        limited = config_with(
            budget={"hard_input_tokens": 10_000, "hard_output_tokens": 8}
        )
        response = {
            "choices": [{"message": {"content": "{}"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        }
        first, _first_handler = self.model([response], config=limited)
        first.generate_json(ModelRequest(
            call_key="token-reservation:first",
            operation="token_budget",
            messages=({"role": "user", "content": "fixture"},),
            max_tokens=1,
            temperature=0.0,
        ))

        second, second_handler = self.model([response], config=limited)
        with self.assertRaises(ProviderError) as caught:
            second.generate_json(ModelRequest(
                call_key="token-reservation:second",
                operation="token_budget",
                messages=({"role": "user", "content": "fixture"},),
                max_tokens=8,
                temperature=0.0,
            ))
        self.assertEqual(caught.exception.code, "hard_budget_exhausted")
        self.assertFalse(caught.exception.retryable)
        self.assertEqual(len(second_handler.requests), 0)

    def test_model_operation_scope_blocks_unknown_or_mismatched_work_before_http(self):
        handler = SequenceHandler([AssertionError("scope guard must precede HTTP")])
        client = ModelClient(
            repository=self.repo,
            config=self.config,
            study_run_id=self.run["id"],
            stage="collecting",
            http_client=http_client(handler),
            api_key="fixture-deepseek-key",
            now=lambda: NOW,
            operation_limits={"query_plan": 1800},
        )
        with self.assertRaisesRegex(ValueError, "operation"):
            client.generate_json(ModelRequest(
                call_key="scope:unknown",
                operation="candidate_profile_batch",
                messages=({"role": "user", "content": "fixture"},),
                max_tokens=1800,
                temperature=0.0,
            ))
        with self.assertRaisesRegex(ValueError, "max_tokens"):
            client.generate_json(ModelRequest(
                call_key="scope:mismatch",
                operation="query_plan",
                messages=({"role": "user", "content": "fixture"},),
                max_tokens=1799,
                temperature=0.0,
            ))
        self.assertEqual(len(handler.requests), 0)

    def test_collecting_provider_reservation_ignores_total_run_age(self):
        limited = PipelineConfig.load(
            Path(__file__).parent / "config" / "realtime_pipeline.v3.json"
        )
        limited = replace(
            limited,
            collection=ConfigSection(MappingProxyType({
                **dict(limited.collection.values),
                "time_limit_seconds": 1,
            })),
        )
        model_response = {
            "choices": [{"message": {"content": "{}"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        }

        for elapsed_minutes in (31, 60, 120):
            with self.subTest(elapsed_minutes=elapsed_minutes):
                attempt_time = later(NOW, elapsed_minutes * 60)
                con = sqlite3.connect(self.db_path)
                try:
                    con.execute(
                        "UPDATE study_runs SET lease_expires_at=? WHERE id=?",
                        (later(attempt_time, 600), self.run["id"]),
                    )
                    con.commit()
                finally:
                    con.close()

                rednote_handler = SequenceHandler(
                    [load_fixture("search_page.json")]
                )
                rednote = REDnoteClient(
                    repository=self.repo,
                    config=limited,
                    study_run_id=self.run["id"],
                    stage="collecting",
                    http_client=http_client(rednote_handler),
                    api_key="fixture-tikhub-key",
                    now=lambda value=attempt_time: value,
                )
                rednote.search_posts(
                    "long runtime",
                    None,
                    f"long-runtime:tikhub:{elapsed_minutes}",
                )

                model_handler = SequenceHandler([model_response])
                model = ModelClient(
                    repository=self.repo,
                    config=limited,
                    study_run_id=self.run["id"],
                    stage="collecting",
                    http_client=http_client(model_handler),
                    api_key="fixture-deepseek-key",
                    now=lambda value=attempt_time: value,
                )
                model.generate_json(
                    ModelRequest(
                        call_key=f"long-runtime:deepseek:{elapsed_minutes}",
                        operation="long_runtime",
                        messages=({"role": "user", "content": "fixture"},),
                        max_tokens=1,
                        temperature=0.0,
                    )
                )

                self.assertEqual(len(rednote_handler.requests), 1)
                self.assertEqual(len(model_handler.requests), 1)

        completed = rows(
            self.db_path,
            "SELECT provider,final_status FROM usage_ledger "
            "WHERE operation IN ('search_posts','long_runtime') "
            "ORDER BY provider,started_at",
        )
        self.assertEqual(len(completed), 6)
        self.assertTrue(
            all(row["final_status"] == "succeeded" for row in completed)
        )

    def test_collection_deadline_does_not_block_downstream_model_stages(self):
        limited = PipelineConfig.load(
            Path(__file__).parent / "config" / "realtime_pipeline.v3.json"
        )
        limited = replace(
            limited,
            collection=ConfigSection(
                MappingProxyType(
                    {
                        **dict(limited.collection.values),
                        "time_limit_seconds": 1,
                    }
                )
            ),
        )
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        try:
            for stage in ("answering", "synthesizing"):
                with self.subTest(stage=stage):
                    StudyRepository._assert_provider_budget_in_connection(
                        con,
                        self.run["id"],
                        "deepseek",
                        "persona_response" if stage == "answering" else "report_compose",
                        limited,
                        stage=stage,
                        attempt_started_at=later(NOW, 2),
                        reserved_input_tokens=1,
                        reserved_output_tokens=1,
                    )
        finally:
            con.close()

    def test_deepseek_call_budget_reserves_panel_and_report_capacity(self):
        limited = config_with(
            model={"max_retries": 0},
            budget={"hard_model_calls": 1},
        )
        response = {
            "choices": [{"message": {"content": "{}"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        }
        first, first_handler = self.model([response], config=limited)
        first.generate_json(
            ModelRequest(
                call_key="downstream-reserve:collection",
                operation="candidate_profile_batch",
                messages=({"role": "user", "content": "fixture"},),
                max_tokens=limited.candidate_profile.max_output_tokens,
                temperature=0.0,
            )
        )
        self.assertEqual(len(first_handler.requests), 1)

        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        try:
            with self.assertRaises(ProviderBudgetExceeded):
                StudyRepository._assert_provider_budget_in_connection(
                    con,
                    self.run["id"],
                    "deepseek",
                    "candidate_profile_batch",
                    limited,
                    stage="collecting",
                    reserved_input_tokens=1,
                    reserved_output_tokens=1,
                )
            for index in range(limited.panel.target_size):
                call_id = f"call-answer-capacity-{index}"
                con.execute(
                    "INSERT INTO provider_calls("
                    "id,study_run_id,idempotency_key,stage,provider,operation,"
                    "request_hash,status,attempt_count,started_at,completed_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        call_id,
                        self.run["id"],
                        f"answer-capacity:{index}",
                        "answering",
                        "deepseek",
                        "persona_response",
                        "b" * 64,
                        "succeeded",
                        1,
                        NOW,
                        NOW,
                    ),
                )
                con.execute(
                    "INSERT INTO usage_ledger("
                    "id,study_run_id,provider_call_id,attempt_no,stage,provider,"
                    "operation,final_status,started_at,completed_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (
                        f"usage-answer-capacity-{index}",
                        self.run["id"],
                        call_id,
                        1,
                        "answering",
                        "deepseek",
                        "persona_response",
                        "succeeded",
                        NOW,
                        NOW,
                    ),
                )
            con.commit()

            with self.assertRaises(ProviderBudgetExceeded):
                StudyRepository._assert_provider_budget_in_connection(
                    con,
                    self.run["id"],
                    "deepseek",
                    "persona_response",
                    limited,
                    stage="answering",
                )
            StudyRepository._assert_provider_budget_in_connection(
                con,
                self.run["id"],
                "deepseek",
                "report_compose",
                limited,
                stage="synthesizing",
            )
            con.execute(
                "INSERT INTO provider_calls("
                "id,study_run_id,idempotency_key,stage,provider,operation,"
                "request_hash,status,attempt_count,started_at,completed_at) "
                "VALUES('call-report-capacity',?,?,?,?,?,?,?,?,?,?)",
                (
                    self.run["id"],
                    "report-capacity:0",
                    "synthesizing",
                    "deepseek",
                    "report_compose",
                    "c" * 64,
                    "succeeded",
                    1,
                    NOW,
                    NOW,
                ),
            )
            con.execute(
                "INSERT INTO usage_ledger("
                "id,study_run_id,provider_call_id,attempt_no,stage,provider,"
                "operation,final_status,started_at,completed_at) "
                "VALUES('usage-report-capacity',?,'call-report-capacity',1,"
                "'synthesizing','deepseek','report_compose','succeeded',?,?)",
                (self.run["id"], NOW, NOW),
            )
            con.commit()
            StudyRepository._assert_provider_budget_in_connection(
                con,
                self.run["id"],
                "deepseek",
                "report_compose",
                limited,
                stage="synthesizing",
            )
            con.execute(
                "INSERT INTO provider_calls("
                "id,study_run_id,idempotency_key,stage,provider,operation,"
                "request_hash,status,attempt_count,started_at,completed_at) "
                "VALUES('call-report-recovery-capacity',?,?,?,?,?,?,?,?,?,?)",
                (
                    self.run["id"],
                    "report-capacity:recovery:1",
                    "synthesizing",
                    "deepseek",
                    "report_compose",
                    "d" * 64,
                    "succeeded",
                    1,
                    NOW,
                    NOW,
                ),
            )
            con.execute(
                "INSERT INTO usage_ledger("
                "id,study_run_id,provider_call_id,attempt_no,stage,provider,"
                "operation,final_status,started_at,completed_at) "
                "VALUES('usage-report-recovery-capacity',?,"
                "'call-report-recovery-capacity',1,'synthesizing','deepseek',"
                "'report_compose','succeeded',?,?)",
                (self.run["id"], NOW, NOW),
            )
            con.commit()
            with self.assertRaises(ProviderBudgetExceeded):
                StudyRepository._assert_provider_budget_in_connection(
                    con,
                    self.run["id"],
                    "deepseek",
                    "report_compose",
                    limited,
                    stage="synthesizing",
                )
        finally:
            con.close()

    def test_deepseek_token_budget_reserves_answering_and_report_capacity(self):
        limited = config_with(
            model={"max_retries": 0},
            budget={
                "hard_input_tokens": 10,
                "hard_output_tokens": 10,
            },
        )
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        try:
            call_id = "call-token-budget-consumed"
            con.execute(
                "INSERT INTO provider_calls("
                "id,study_run_id,idempotency_key,stage,provider,operation,"
                "request_hash,status,attempt_count,started_at,completed_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    call_id,
                    self.run["id"],
                    "token-budget:consumed",
                    "collecting",
                    "deepseek",
                    "candidate_profile_batch",
                    "a" * 64,
                    "succeeded",
                    1,
                    NOW,
                    NOW,
                ),
            )
            con.execute(
                "INSERT INTO usage_ledger("
                "id,study_run_id,provider_call_id,attempt_no,stage,provider,operation,"
                "request_units,input_tokens,output_tokens,"
                "estimated_cost_microusd,final_status,started_at,completed_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "usage-token-budget-consumed",
                    self.run["id"],
                    call_id,
                    1,
                    "collecting",
                    "deepseek",
                    "candidate_profile_batch",
                    0,
                    10,
                    10,
                    0,
                    "succeeded",
                    NOW,
                    NOW,
                ),
            )
            con.commit()

            with self.assertRaises(ProviderBudgetExceeded):
                StudyRepository._assert_provider_budget_in_connection(
                    con,
                    self.run["id"],
                    "deepseek",
                    "candidate_profile_batch",
                    limited,
                    stage="collecting",
                    reserved_input_tokens=1,
                    reserved_output_tokens=1,
                )
            answer_output_capacity = (
                limited.panel.target_size
                * limited.model.response_max_tokens
            )
            StudyRepository._assert_provider_budget_in_connection(
                con,
                self.run["id"],
                "deepseek",
                "persona_response",
                limited,
                stage="answering",
                reserved_input_tokens=10,
                reserved_output_tokens=answer_output_capacity,
            )
            con.execute(
                "INSERT INTO provider_calls("
                "id,study_run_id,idempotency_key,stage,provider,operation,"
                "request_hash,status,attempt_count,started_at,completed_at) "
                "VALUES('call-token-answering',?,?,?,?,?,?,?,?,?,?)",
                (
                    self.run["id"],
                    "token-budget:answering",
                    "answering",
                    "deepseek",
                    "persona_response",
                    "b" * 64,
                    "succeeded",
                    1,
                    NOW,
                    NOW,
                ),
            )
            con.execute(
                "INSERT INTO usage_ledger("
                "id,study_run_id,provider_call_id,attempt_no,stage,provider,operation,"
                "request_units,input_tokens,output_tokens,estimated_cost_microusd,"
                "final_status,started_at,completed_at) VALUES("
                "'usage-token-answering',?,'call-token-answering',1,'answering',"
                "'deepseek','persona_response',0,10,?,0,'succeeded',?,?)",
                (self.run["id"], answer_output_capacity, NOW, NOW),
            )
            con.commit()

            with self.assertRaises(ProviderBudgetExceeded):
                StudyRepository._assert_provider_budget_in_connection(
                    con,
                    self.run["id"],
                    "deepseek",
                    "persona_response",
                    limited,
                    stage="answering",
                    reserved_input_tokens=1,
                )
            initial_report_output_capacity = limited.model.report_max_tokens
            StudyRepository._assert_provider_budget_in_connection(
                con,
                self.run["id"],
                "deepseek",
                "report_compose",
                limited,
                stage="synthesizing",
                reserved_input_tokens=10,
                reserved_output_tokens=initial_report_output_capacity,
            )
            con.execute(
                "INSERT INTO provider_calls("
                "id,study_run_id,idempotency_key,stage,provider,operation,"
                "request_hash,status,attempt_count,started_at,completed_at) "
                "VALUES('call-token-report',?,?,?,?,?,?,?,?,?,?)",
                (
                    self.run["id"],
                    "token-budget:report",
                    "synthesizing",
                    "deepseek",
                    "report_compose",
                    "c" * 64,
                    "succeeded",
                    1,
                    NOW,
                    NOW,
                ),
            )
            con.execute(
                "INSERT INTO usage_ledger("
                "id,study_run_id,provider_call_id,attempt_no,stage,provider,operation,"
                "request_units,input_tokens,output_tokens,estimated_cost_microusd,"
                "final_status,started_at,completed_at) VALUES("
                "'usage-token-report',?,'call-token-report',1,'synthesizing',"
                "'deepseek','report_compose',0,10,?,0,'succeeded',?,?)",
                (self.run["id"], initial_report_output_capacity, NOW, NOW),
            )
            con.commit()

            recovery_report_output_capacity = limited.model.report_max_tokens * 2
            StudyRepository._assert_provider_budget_in_connection(
                con,
                self.run["id"],
                "deepseek",
                "report_compose",
                limited,
                stage="synthesizing",
                reserved_input_tokens=10,
                reserved_output_tokens=recovery_report_output_capacity,
            )
            con.execute(
                "INSERT INTO provider_calls("
                "id,study_run_id,idempotency_key,stage,provider,operation,"
                "request_hash,status,attempt_count,started_at,completed_at) "
                "VALUES('call-token-report-recovery',?,?,?,?,?,?,?,?,?,?)",
                (
                    self.run["id"],
                    "token-budget:report:recovery:1",
                    "synthesizing",
                    "deepseek",
                    "report_compose",
                    "d" * 64,
                    "succeeded",
                    1,
                    NOW,
                    NOW,
                ),
            )
            con.execute(
                "INSERT INTO usage_ledger("
                "id,study_run_id,provider_call_id,attempt_no,stage,provider,operation,"
                "request_units,input_tokens,output_tokens,estimated_cost_microusd,"
                "final_status,started_at,completed_at) VALUES("
                "'usage-token-report-recovery',?,'call-token-report-recovery',1,"
                "'synthesizing','deepseek','report_compose',0,10,?,0,'succeeded',?,?)",
                (self.run["id"], recovery_report_output_capacity, NOW, NOW),
            )
            con.commit()
            with self.assertRaises(ProviderBudgetExceeded):
                StudyRepository._assert_provider_budget_in_connection(
                    con,
                    self.run["id"],
                    "deepseek",
                    "report_compose",
                    limited,
                    stage="synthesizing",
                    reserved_input_tokens=1,
                )
            with self.assertRaises(ProviderBudgetExceeded):
                StudyRepository._assert_provider_budget_in_connection(
                    con,
                    self.run["id"],
                    "deepseek",
                    "report_compose",
                    limited,
                    stage="synthesizing",
                    reserved_output_tokens=1,
                )
        finally:
            con.close()

    def test_completed_call_replays_across_repository_instances_without_http_or_billing(self):
        first, first_handler = self.rednote([load_fixture("search_page.json")])
        expected = first.search_posts("跨进程", None, "replay:search")
        self.assertEqual(len(first_handler.requests), 1)
        before_usage = rows(
            self.db_path,
            "SELECT COUNT(*) AS count FROM usage_ledger",
        )[0]["count"]

        replay_repo = StudyRepository(self.db_path)
        replay, replay_handler = self.rednote(
            [AssertionError("replay must not call HTTP")], repo=replay_repo
        )
        actual = replay.search_posts("跨进程", None, "replay:search")
        self.assertEqual(actual, expected)
        self.assertEqual(len(replay_handler.requests), 0)
        self.assertEqual(rows(
            self.db_path,
            "SELECT COUNT(*) AS count FROM usage_ledger",
        )[0]["count"], before_usage)

        mismatch, mismatch_handler = self.rednote(
            [AssertionError("mismatch must fail before HTTP")], repo=replay_repo
        )
        with self.assertRaises(sqlite3.IntegrityError):
            mismatch.search_posts("不同请求", None, "replay:search")
        self.assertEqual(len(mismatch_handler.requests), 0)

    def test_deleted_or_tampered_completed_cache_is_content_unavailable_and_never_repaid(self):
        first, _handler = self.rednote([load_fixture("search_page.json")])
        first.search_posts("保留", None, "retention:search")
        call = rows(
            self.db_path,
            "SELECT response_ref_id FROM provider_calls WHERE idempotency_key='retention:search'",
        )[0]
        con = sqlite3.connect(self.db_path)
        try:
            con.execute("DELETE FROM provider_cache WHERE cache_key=?", (call["response_ref_id"],))
            con.commit()
        finally:
            con.close()

        replay, replay_handler = self.rednote(
            [AssertionError("deleted cache must never trigger repayment")],
            repo=StudyRepository(self.db_path),
        )
        with self.assertRaises(ProviderError) as caught:
            replay.search_posts("保留", None, "retention:search")
        self.assertEqual(caught.exception.code, "content_unavailable")
        self.assertEqual(len(replay_handler.requests), 0)
        self.assertEqual(rows(
            self.db_path,
            "SELECT COUNT(*) AS count FROM usage_ledger",
        )[0]["count"], 1)

    def test_expired_completed_cache_is_content_unavailable_without_http_or_rebilling(self):
        first, _handler = self.rednote([load_fixture("search_page.json")])
        first.search_posts("过期回放", None, "retention:expired-replay")
        usage_before = rows(
            self.db_path, "SELECT COUNT(*) AS count FROM usage_ledger"
        )[0]["count"]

        expired_handler = SequenceHandler(
            [AssertionError("expired logical call must never call HTTP")]
        )
        expired = REDnoteClient(
            repository=StudyRepository(self.db_path), config=self.config,
            study_run_id=self.run["id"], stage="collecting",
            http_client=http_client(expired_handler), api_key="fixture",
            now=lambda: later(NOW, 2 * 86400),
        )
        with self.assertRaises(ProviderError) as caught:
            expired.search_posts("过期回放", None, "retention:expired-replay")
        self.assertEqual(caught.exception.code, "content_unavailable")
        self.assertEqual(len(expired_handler.requests), 0)
        self.assertEqual(rows(
            self.db_path, "SELECT COUNT(*) AS count FROM usage_ledger"
        )[0]["count"], usage_before)

    def test_new_logical_success_replaces_expired_shared_cache_and_refreshes_retention(self):
        payload = load_fixture("search_page.json")
        first, _handler = self.rednote([payload])
        first.search_posts("共享过期", None, "retention:old-call")
        old_cache = rows(
            self.db_path, "SELECT cache_key,fetched_at,expires_at FROM provider_cache"
        )[0]

        refreshed_at = later(NOW, 2 * 86400)
        restarted_repo = StudyRepository(self.db_path)
        restarted_repo.claim_next("provider-cache-refresh", refreshed_at, 600)
        refresh_handler = SequenceHandler([payload])
        refresh = REDnoteClient(
            repository=restarted_repo, config=self.config,
            study_run_id=self.run["id"], stage="collecting",
            http_client=http_client(refresh_handler), api_key="fixture",
            now=lambda: refreshed_at,
        )
        refresh.search_posts("共享过期", None, "retention:new-call")

        refreshed_cache = rows(
            self.db_path, "SELECT cache_key,fetched_at,expires_at FROM provider_cache"
        )[0]
        self.assertEqual(len(refresh_handler.requests), 1)
        self.assertEqual(rows(
            self.db_path, "SELECT COUNT(*) AS count FROM provider_cache"
        )[0]["count"], 1)
        self.assertEqual(refreshed_cache["cache_key"], old_cache["cache_key"])
        self.assertNotEqual(refreshed_cache["fetched_at"], old_cache["fetched_at"])
        self.assertEqual(
            refreshed_cache["fetched_at"], refreshed_at.replace("Z", ".000000Z")
        )
        self.assertGreater(refreshed_cache["expires_at"], refreshed_cache["fetched_at"])

    def test_model_json_usage_safe_request_and_cross_repository_replay(self):
        response = {
            "choices": [{"message": {"content": '{"decision":"keep"}'}}],
            "usage": {"prompt_tokens": 17, "completion_tokens": 5},
        }
        client, handler = self.model([response])
        request = ModelRequest(
            call_key="model:one",
            operation="candidate_relevance",
            messages=(
                {"role": "system", "content": "Return JSON."},
                {"role": "user", "content": "Evaluate this fixture."},
            ),
            max_tokens=64,
            temperature=0.0,
            json_schema={"type": "object", "required": ["decision"]},
        )
        result = client.generate_json(request)
        self.assertEqual(result.data, {"decision": "keep"})
        self.assertEqual(result.input_tokens, 17)
        self.assertEqual(result.output_tokens, 5)
        self.assertEqual(len(handler.requests), 1)
        persisted = rows(
            self.db_path,
            "SELECT cache.request_json,u.input_tokens,u.output_tokens,u.final_status "
            "FROM provider_calls pc JOIN provider_cache cache ON cache.cache_key=pc.response_ref_id "
            "JOIN usage_ledger u ON u.provider_call_id=pc.id "
            "WHERE pc.idempotency_key='model:one'",
        )[0]
        safe_request = json.loads(persisted["request_json"])
        self.assertEqual(set(safe_request), {
            "json_schema", "max_tokens", "messages", "model", "temperature", "thinking"
        })
        self.assertNotIn("fixture-deepseek-key", persisted["request_json"])
        self.assertEqual((persisted["input_tokens"], persisted["output_tokens"]), (17, 5))
        self.assertEqual(persisted["final_status"], "succeeded")

        replay, replay_handler = self.model(
            [AssertionError("model replay must not call HTTP")],
            repo=StudyRepository(self.db_path),
        )
        self.assertEqual(replay.generate_json(request), result)
        self.assertEqual(len(replay_handler.requests), 0)

    def test_model_json_schema_is_sent_as_prompt_guidance_not_api_parameter(self):
        response = {
            "choices": [{"message": {"content": '{"decision":"keep"}'}}],
            "usage": {"prompt_tokens": 17, "completion_tokens": 5},
        }
        client, handler = self.model([response])
        schema = {
            "type": "object",
            "required": ["decision"],
            "properties": {"decision": {"type": "string"}},
            "additionalProperties": False,
        }

        client.generate_json(ModelRequest(
            call_key="model:schema-guidance",
            operation="candidate_relevance",
            messages=(
                {"role": "system", "content": "Return JSON."},
                {"role": "user", "content": "Evaluate this fixture."},
            ),
            max_tokens=64,
            temperature=0.0,
            json_schema=schema,
        ))

        sent = json.loads(handler.requests[0].content)
        self.assertNotIn("json_schema", sent)
        self.assertEqual(sent["thinking"], {"type": "disabled"})
        self.assertEqual(len(sent["messages"]), 2)
        self.assertEqual(sent["messages"][0]["role"], "system")
        self.assertTrue(sent["messages"][0]["content"].startswith("Return JSON."))
        self.assertIn(
            json.dumps(
                schema,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
            sent["messages"][0]["content"],
        )

    def test_model_batch_uses_configured_concurrency_and_yields_all_results(self):
        lock = threading.Lock()
        release = threading.Event()
        observed = {"active": 0, "maximum": 0, "calls": 0}

        def handler(request):
            body = json.loads(request.content)
            marker = body["messages"][0]["content"]
            with lock:
                observed["active"] += 1
                observed["calls"] += 1
                observed["maximum"] = max(observed["maximum"], observed["active"])
                if observed["active"] == 2:
                    release.set()
            try:
                if not release.wait(1):
                    raise AssertionError("model batch did not reach configured concurrency")
                return httpx.Response(
                    200,
                    json={
                        "choices": [{"message": {"content": json.dumps({"marker": marker})}}],
                        "usage": {"prompt_tokens": 2, "completion_tokens": 1},
                    },
                    request=request,
                )
            finally:
                with lock:
                    observed["active"] -= 1

        config = config_with(model={"max_concurrency": 2, "max_retries": 0})
        client = ModelClient(
            repository=self.repo,
            config=config,
            study_run_id=self.run["id"],
            stage="collecting",
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
            api_key="fixture",
            now=lambda: NOW,
        )
        keyed = tuple(
            (
                marker,
                ModelRequest(
                    call_key=f"model:batch:{marker}",
                    operation="batch_concurrency",
                    messages=({"role": "user", "content": marker},),
                    max_tokens=16,
                    temperature=0.0,
                ),
            )
            for marker in ("a", "b", "c")
        )

        results = dict(client.generate_json_many(keyed))

        self.assertEqual(observed, {"active": 0, "maximum": 2, "calls": 3})
        self.assertEqual(set(results), {"a", "b", "c"})
        self.assertTrue(all(isinstance(result, ModelResult) for result in results.values()))
        self.assertEqual({result.data["marker"] for result in results.values()}, {"a", "b", "c"})

    def test_model_batch_returns_one_exception_without_aborting_other_keys(self):
        def handler(request):
            marker = json.loads(request.content)["messages"][0]["content"]
            content = "not-json" if marker == "bad" else json.dumps({"marker": marker})
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": content}}],
                    "usage": {"prompt_tokens": 2, "completion_tokens": 1},
                },
                request=request,
            )

        config = config_with(model={"max_concurrency": 2, "max_retries": 0})
        client = ModelClient(
            repository=self.repo,
            config=config,
            study_run_id=self.run["id"],
            stage="collecting",
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
            api_key="fixture",
            now=lambda: NOW,
        )
        keyed = tuple(
            (
                marker,
                ModelRequest(
                    call_key=f"model:isolated:{marker}",
                    operation="batch_isolation",
                    messages=({"role": "user", "content": marker},),
                    max_tokens=16,
                    temperature=0.0,
                ),
            )
            for marker in ("bad", "good")
        )

        results = dict(client.generate_json_many(keyed))

        self.assertIsInstance(results["good"], ModelResult)
        self.assertIsInstance(results["bad"], ProviderError)
        self.assertEqual(results["bad"].code, "invalid_response")
        self.assertEqual(
            sorted(
                row["final_status"]
                for row in rows(
                    self.db_path,
                    "SELECT final_status FROM usage_ledger WHERE provider='deepseek'",
                )
            ),
            ["succeeded", "technical_failure"],
        )

    def test_model_batch_cancel_blocks_queued_http_calls(self):
        observed = {"http_calls": 0}

        def handler(request):
            observed["http_calls"] += 1
            self.repo.request_cancel(1, self.run["id"], NOW)
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "{}"}}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                },
                request=request,
            )

        config = config_with(model={"max_concurrency": 1, "max_retries": 0})
        client = ModelClient(
            repository=self.repo,
            config=config,
            study_run_id=self.run["id"],
            stage="collecting",
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
            api_key="fixture",
            now=lambda: NOW,
        )
        keyed = tuple(
            (
                marker,
                ModelRequest(
                    call_key=f"model:cancel-batch:{marker}",
                    operation="batch_cancel",
                    messages=({"role": "user", "content": marker},),
                    max_tokens=16,
                    temperature=0.0,
                ),
            )
            for marker in ("first", "second", "third")
        )

        results = dict(client.generate_json_many(keyed))

        self.assertEqual(observed["http_calls"], 1)
        self.assertEqual(
            sum(isinstance(result, ModelResult) for result in results.values()), 1
        )
        cancelled = [
            result for result in results.values() if isinstance(result, ProviderError)
        ]
        self.assertEqual([error.code for error in cancelled], ["cancelled", "cancelled"])

    def test_model_batch_interrupt_cancels_queued_calls_and_reraises(self):
        valid = {
            "choices": [{"message": {"content": "{}"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        }
        config = config_with(model={"max_concurrency": 1, "max_retries": 0})
        client, handler = self.model(
            [KeyboardInterrupt(), valid, valid],
            config=config,
        )
        keyed = tuple(
            (
                marker,
                ModelRequest(
                    call_key=f"model:interrupt-batch:{marker}",
                    operation="batch_interrupt",
                    messages=({"role": "user", "content": marker},),
                    max_tokens=16,
                    temperature=0.0,
                ),
            )
            for marker in ("first", "second", "third")
        )

        with self.assertRaises(KeyboardInterrupt):
            list(client.generate_json_many(keyed))

        self.assertEqual(len(handler.requests), 1)

    def test_model_retries_retryable_failures_and_rejects_invalid_json_without_retry(self):
        request = ModelRequest(
            call_key="model:retry",
            operation="query_plan",
            messages=({"role": "user", "content": "fixture"},),
            max_tokens=32,
            temperature=0.1,
        )
        valid = {
            "choices": [{"message": {"content": "{}"}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 1},
        }
        retry, retry_handler = self.model([httpx.Response(429), valid])
        self.assertEqual(retry.generate_json(request).data, {})
        self.assertEqual(len(retry_handler.requests), 2)

        invalid_request = replace(request, call_key="model:invalid")
        invalid = {
            "choices": [{"message": {"content": "not-json"}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 1},
        }
        bad, bad_handler = self.model([invalid, valid])
        with self.assertRaises(ProviderError) as caught:
            bad.generate_json(invalid_request)
        self.assertEqual(caught.exception.code, "invalid_response")
        self.assertEqual(len(bad_handler.requests), 1)

    def test_planner_contract_failures_reach_three_cycle_repair_with_usage(self):
        responses = [
            {
                "choices": [{"message": {"content": "truncated"}}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 1},
            },
            {
                "choices": [{"message": {"content": '{"directions":[]}'}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 1},
            },
            {
                "choices": [{"message": {"content": (
                    '{"directions":"bad","no_new_direction":false}'
                )}}],
                "usage": {"prompt_tokens": 4, "completion_tokens": 2},
            },
        ]
        model, handler = self.model(responses)
        planner = QueryPlanner(
            model,
            study_run_id=self.run["id"],
            max_directions=5,
            max_persona_dimensions=8,
            max_tokens=128,
        )
        plan = QueryPlan(
            research_question="fixture research question",
            requested_sources=(RequestedSource("rednote", True),),
            target_constraints=(),
            search_directions=(
                SearchDirection(
                    "d01",
                    "\u732b\u54aa \u80a0\u80c3",
                    "existing direction",
                    "existing signal",
                    1,
                ),
            ),
        )

        with self.assertRaises(PlannerOutputInvalid) as caught:
            planner.expand(
                plan,
                "zh-CN",
                {"remaining_target": 200},
                expansion_round=1,
                slot_count=1,
            )

        self.assertEqual(
            caught.exception.validation_codes,
            (
                "response_not_object",
                "missing_required_field",
                "invalid_field_type",
            ),
        )
        self.assertEqual(len(handler.requests), 3)
        ledger = rows(
            self.db_path,
            "SELECT pc.idempotency_key,u.final_status,u.input_tokens,"
            "u.output_tokens FROM provider_calls pc JOIN usage_ledger u "
            "ON u.provider_call_id=pc.id WHERE pc.operation='query_plan_expand' "
            "ORDER BY pc.idempotency_key",
        )
        self.assertEqual(
            ledger,
            [
                {
                    "idempotency_key": (
                        f"query-planner:{self.run['id']}:expand:1:cycle:0:v3"
                    ),
                    "final_status": "succeeded",
                    "input_tokens": 2,
                    "output_tokens": 1,
                },
                {
                    "idempotency_key": (
                        f"query-planner:{self.run['id']}:expand:1:cycle:1:v3"
                    ),
                    "final_status": "succeeded",
                    "input_tokens": 3,
                    "output_tokens": 1,
                },
                {
                    "idempotency_key": (
                        f"query-planner:{self.run['id']}:expand:1:cycle:2:v3"
                    ),
                    "final_status": "succeeded",
                    "input_tokens": 4,
                    "output_tokens": 2,
                },
            ],
        )

    def test_model_request_accepts_only_the_documented_local_schema_subset(self):
        valid = ModelRequest(
            call_key="schema:valid", operation="schema_validation",
            messages=({"role": "user", "content": "fixture"},),
            max_tokens=32, temperature=0.0,
            json_schema={
                "type": "object",
                "required": ["items", "choice"],
                "properties": {
                    "items": {"type": "array", "items": {"type": "integer"}},
                    "choice": {"type": "string", "enum": ["keep", "drop"]},
                    "optional": {"type": "null"},
                },
                "additionalProperties": False,
            },
        )
        self.assertEqual(valid.json_schema["type"], "object")

        invalid_schemas = (
            {"type": "object", "minimum": 0},
            {"type": "wat"},
            {"type": "object", "required": "choice"},
            {"type": "object", "properties": {"choice": "string"}},
            {"type": "object", "additionalProperties": "false"},
            {"type": "array", "items": {"type": "number", "format": "finite"}},
            {"type": "string", "enum": []},
            {"type": "number", "enum": [float("nan")]},
        )
        for schema in invalid_schemas:
            with self.subTest(schema=schema):
                with self.assertRaises((TypeError, ValueError)):
                    replace(valid, call_key="schema:invalid", json_schema=schema)

    def test_model_schema_mismatch_and_nonfinite_constants_finalize_invalid_response(self):
        cases = (
            (
                "required", {"type": "object", "required": ["decision"]}, {},
            ),
            (
                "type",
                {
                    "type": "object", "required": ["count"],
                    "properties": {"count": {"type": "integer"}},
                },
                {"count": "1"},
            ),
            (
                "additional",
                {
                    "type": "object",
                    "properties": {"ok": {"type": "boolean"}},
                    "additionalProperties": False,
                },
                {"ok": True, "extra": 1},
            ),
            (
                "enum",
                {
                    "type": "object",
                    "properties": {
                        "decision": {"type": "string", "enum": ["keep", "drop"]}
                    },
                },
                {"decision": "other"},
            ),
            (
                "pattern",
                {
                    "type": "object",
                    "properties": {
                        "key": {
                            "type": "string",
                            "pattern": r"^[a-z][a-z0-9_]{0,63}$",
                        }
                    },
                },
                {"key": "装修风格偏好"},
            ),
            (
                "items",
                {
                    "type": "object",
                    "properties": {
                        "items": {"type": "array", "items": {"type": "integer"}}
                    },
                },
                {"items": [1, "2"]},
            ),
            (
                "nan",
                {
                    "type": "object",
                    "properties": {"value": {"type": "number"}},
                },
                {"value": float("nan")},
            ),
            (
                "infinity",
                {
                    "type": "object",
                    "properties": {"value": {"type": "number"}},
                },
                {"value": float("inf")},
            ),
        )
        for name, schema, data in cases:
            with self.subTest(name=name):
                call_key = f"model:schema:{name}"
                response = {
                    "choices": [{"message": {
                        "content": json.dumps(data, allow_nan=True)
                    }}],
                    "usage": {"prompt_tokens": 2, "completion_tokens": 1},
                }
                client, handler = self.model([response])
                with self.assertRaises(ProviderError) as caught:
                    client.generate_json(ModelRequest(
                        call_key=call_key, operation="schema_validation",
                        messages=({"role": "user", "content": "fixture"},),
                        max_tokens=32, temperature=0.0, json_schema=schema,
                    ))
                self.assertEqual(caught.exception.code, "invalid_response")
                self.assertEqual(len(handler.requests), 1)
                self.assertEqual(rows(
                    self.db_path,
                    "SELECT u.final_status,u.error_code,u.input_tokens,u.output_tokens "
                    "FROM usage_ledger u "
                    "JOIN provider_calls pc ON pc.id=u.provider_call_id "
                    "WHERE pc.idempotency_key=?",
                    (call_key,),
                ), [{
                    "final_status": "technical_failure",
                    "error_code": "invalid_response",
                    "input_tokens": 2,
                    "output_tokens": 1,
                }])
                self.assertEqual(rows(
                    self.db_path,
                    "SELECT COUNT(*) AS count FROM provider_cache cache "
                    "JOIN provider_calls pc ON pc.response_ref_id=cache.cache_key "
                    "WHERE pc.idempotency_key=?",
                    (call_key,),
                )[0]["count"], 0)

    def test_model_replay_revalidates_the_persisted_result_against_request_schema(self):
        request = ModelRequest(
            call_key="model:schema:replay", operation="schema_replay",
            messages=({"role": "user", "content": "fixture"},),
            max_tokens=32, temperature=0.0,
            json_schema={"type": "object", "required": ["decision"]},
        )
        safe_request = {
            "json_schema": {"type": "object", "required": ["decision"]},
            "max_tokens": 32,
            "messages": [{"role": "user", "content": "fixture"}],
            "model": "deepseek-v4-flash",
            "temperature": 0.0,
            "thinking": {"type": "disabled"},
        }
        request_hash = provider_request_hash(safe_request)
        reservation = self.repo.reserve_provider_attempt(
            self.run["id"], request.call_key, "collecting", "deepseek",
            request.operation, request_hash, 1, NOW, budget_config=self.config,
        )
        self.repo.record_provider_success_with_cache(
            self.run["id"], request.call_key, "collecting", "deepseek",
            request.operation, safe_request, request_hash,
            {
                "choices": [{"message": {"content": "{}"}}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 1},
            },
            reservation["attempt_no"], NOW, NOW, later(NOW, 86400),
            now=NOW, input_tokens=2, output_tokens=1,
        )

        replay, handler = self.model([
            AssertionError("schema-invalid replay must not call HTTP")
        ], repo=StudyRepository(self.db_path))
        with self.assertRaises(ProviderError) as caught:
            replay.generate_json(request)
        self.assertEqual(caught.exception.code, "invalid_response")
        self.assertEqual(len(handler.requests), 0)

    def test_explicit_keys_never_read_local_key_sources_and_default_boundaries_are_exact(self):
        response = {
            "choices": [{"message": {"content": "{}"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        }
        with patch("research.model_client.ds_key.load_ds_key", side_effect=AssertionError("local key read")):
            client, _handler = self.model([response], api_key="explicit-model-key")
            client.generate_json(ModelRequest(
                call_key="key:model", operation="key_test",
                messages=({"role": "user", "content": "fixture"},),
                max_tokens=8, temperature=0.0,
            ))

        with patch.dict(os.environ, {}, clear=True):
            handler = SequenceHandler([load_fixture("search_page.json")])
            with self.assertRaises(ValueError):
                REDnoteClient(
                    repository=self.repo, config=self.config,
                    study_run_id=self.run["id"], stage="collecting",
                    http_client=http_client(handler), now=lambda: NOW,
                )
            self.assertEqual(len(handler.requests), 0)

        with patch.dict(os.environ, {"TIKHUB_KEY": "environment-tikhub-key"}, clear=True):
            client, handler = self.rednote(
                [load_fixture("search_page.json")], api_key=None
            )
            client.search_posts("环境", None, "key:tikhub")
            self.assertEqual(
                handler.requests[0].headers["authorization"],
                "Bearer environment-tikhub-key",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
