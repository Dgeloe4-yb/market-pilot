# -*- coding: utf-8 -*-
"""Approval-gated real smoke plus repeatable no-network contract tests."""

from __future__ import annotations

import hashlib
import json
import os
import unittest


GATE_CLOSED = "NOT RUN: real API approval gate is closed"
SMOKE_QUERY = "消费者选择可重复使用水杯时，最关注哪些产品因素？"
IMPLEMENTATION_VERSION = "real-worker-smoke-v16"
SCOPE_LIMITS = {
    "query_planner": 1,
    "direction_expansion": 1,
    "search": 1,
    "post_detail": 2,
    "comments_page": 1,
    "account": 5,
    "candidate_profile": 3,
    "persona_response": 3,
    "report": 1,
}
MODEL_CATEGORIES = frozenset(
    {
        "query_planner",
        "direction_expansion",
        "candidate_profile",
        "persona_response",
        "report",
    }
)
REQUIRED_CATEGORIES = frozenset(set(SCOPE_LIMITS) - {"account"})
REDNOTE_OPERATION_SCOPES = {
    "search_posts": ("search", "search_notes"),
    "fetch_post": (
        "post_detail",
        ("get_image_note_detail", "get_video_note_detail"),
    ),
    "fetch_comments": ("comments_page", "get_note_comments"),
    "fetch_account": ("account", "get_user_info"),
}
MODEL_OPERATION_SCOPES = {
    "query_plan": ("query_planner", 900),
    "query_plan_expand": ("direction_expansion", 900),
    "candidate_profile_batch": ("candidate_profile", 2400),
    "persona_response": ("persona_response", 500),
    "report_compose": ("report", 1200),
}


def require_real_approval() -> str:
    approval_id = os.environ.get("MP_REAL_TEST_APPROVAL_ID", "").strip()
    if os.environ.get("MP_RUN_REAL_INTEGRATION") != "1" or not approval_id:
        raise unittest.SkipTest(GATE_CLOSED)
    return approval_id


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_text(value: str) -> str:
    return _sha256_bytes(value.encode("utf-8"))


def _approval_hash(approval_id: str) -> str:
    return _sha256_text(approval_id)


def _approval_slug(approval_id: str) -> str:
    return _approval_hash(approval_id)[:24]


def _canonical_json(value) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _metadata(approval_id: str) -> dict:
    from pathlib import Path

    collector_root = Path(__file__).resolve().parents[1]
    return {
        "approval_hash": _approval_hash(approval_id),
        "query_hash": _sha256_text(SMOKE_QUERY),
        "candidate_config_digest": _sha256_bytes(
            (collector_root / "config" / "realtime_pipeline.v3.json").read_bytes()
        ),
        "schema_digest": _sha256_bytes(
            (collector_root / "research" / "schema.py").read_bytes()
        ),
        "implementation_digest": _sha256_bytes(Path(__file__).read_bytes()),
        "implementation_version": IMPLEMENTATION_VERSION,
    }


def _config_overlay():
    from dataclasses import replace
    from types import MappingProxyType

    from research.config import ConfigSection, PipelineConfig

    candidate = PipelineConfig.load()

    def section(current, changes):
        values = dict(current.values)
        values.update(changes)
        return ConfigSection(MappingProxyType(values))

    overlay = replace(
        candidate,
        query_planner=section(
            candidate.query_planner,
            {
                "max_directions": SCOPE_LIMITS["search"],
                "max_expansion_rounds": 1,
                "low_yield_rounds": 1,
                "max_tokens": 900,
            },
        ),
        rednote=section(
            candidate.rednote,
            {"max_concurrency": 1, "max_retries": 0, "max_pages_per_direction": 1},
        ),
        retrieval=section(
            candidate.retrieval,
            {"ambiguous_llm_limit": 0},
        ),
        model=section(
            candidate.model,
            {
                "max_concurrency": 1,
                "max_retries": 0,
                "response_max_tokens": 500,
                "report_max_tokens": 1200,
            },
        ),
        budget=section(
            candidate.budget,
            {
                "soft_provider_calls": 9,
                "hard_provider_calls": 9,
                "soft_model_calls": sum(
                    SCOPE_LIMITS[name] for name in MODEL_CATEGORIES
                ),
                "hard_model_calls": sum(
                    SCOPE_LIMITS[name] for name in MODEL_CATEGORIES
                ),
            },
        ),
    )
    overlay.assert_mode_allowed("integration")
    return overlay


def _initialize_database(db_path) -> None:
    import sqlite3
    from datetime import datetime, timezone

    from research.schema import apply_research_migrations

    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    con = sqlite3.connect(db_path)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        con.execute(
            "CREATE TABLE IF NOT EXISTS app_users("
            "id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,"
            "is_verified INTEGER NOT NULL DEFAULT 0,preferred_locale TEXT,created_at TEXT NOT NULL)"
        )
        con.execute(
            "CREATE TABLE IF NOT EXISTS user_reports("
            "id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,query TEXT NOT NULL,"
            "report_json TEXT NOT NULL,source_locale TEXT NOT NULL DEFAULT 'en',source_hash TEXT,"
            "localization_schema TEXT,created_at TEXT NOT NULL)"
        )
        con.execute(
            "INSERT OR IGNORE INTO app_users(id,email,password_hash,is_verified,preferred_locale,created_at) "
            "VALUES(1,'real-smoke@example.invalid','not-a-credential',1,'zh-CN',?)",
            (now,),
        )
        con.commit()
        apply_research_migrations(con)
        versions = [row[0] for row in con.execute("SELECT version FROM schema_migrations ORDER BY version")]
        if versions != [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]:
            raise AssertionError("real smoke database must apply migrations 001-010")
        con.execute(
            "CREATE TABLE IF NOT EXISTS integration_attempts("
            "category TEXT PRIMARY KEY,attempt_count INTEGER NOT NULL CHECK(attempt_count>=0))"
        )
        con.execute(
            "CREATE TABLE IF NOT EXISTS integration_request_attempts("
            "request_hash TEXT PRIMARY KEY,category TEXT NOT NULL,provider TEXT NOT NULL,"
            "operation TEXT NOT NULL,call_key TEXT NOT NULL,request_units INTEGER NOT NULL DEFAULT 0,"
            "input_tokens INTEGER NOT NULL DEFAULT 0,output_tokens INTEGER NOT NULL DEFAULT 0,"
            "response_shape_json TEXT,"
            "UNIQUE(provider,operation,call_key))"
        )
        con.commit()
    finally:
        con.close()


def _request_fingerprint(url, payload, *, provider, operation, call_key) -> str:
    return _sha256_text(
        _canonical_json(
            {
                "provider": provider,
                "operation": operation,
                "call_key": call_key,
                "url": str(url),
                "payload": payload,
            }
        )
    )


def _consume_attempt(
    db_path,
    category: str,
    request_hash: str,
    *,
    provider: str,
    operation: str,
    call_key: str,
) -> None:
    import sqlite3

    if category not in SCOPE_LIMITS:
        raise AssertionError("unclassified real HTTP attempt")
    if _operation_category(provider, operation) != category:
        raise AssertionError("HTTP category differs from the approved provider operation")
    if not isinstance(call_key, str) or not call_key.strip():
        raise AssertionError("guarded HTTP call key is invalid")
    if not isinstance(request_hash, str) or len(request_hash) != 64:
        raise AssertionError("real smoke request fingerprint is invalid")
    con = sqlite3.connect(db_path, timeout=30)
    try:
        con.execute("BEGIN IMMEDIATE")
        if con.execute(
            "SELECT 1 FROM integration_request_attempts WHERE request_hash=? "
            "OR (provider=? AND operation=? AND call_key=?)",
            (request_hash, provider, operation, call_key),
        ).fetchone():
            raise AssertionError("real smoke duplicate request blocked before HTTP")
        rows = dict(con.execute("SELECT category,attempt_count FROM integration_attempts"))
        if int(rows.get(category, 0)) >= SCOPE_LIMITS[category]:
            raise AssertionError(f"real smoke scope exhausted before HTTP: {category}")
        domain = (
            MODEL_CATEGORIES
            if category in MODEL_CATEGORIES
            else set(SCOPE_LIMITS) - MODEL_CATEGORIES
        )
        domain_limit = sum(SCOPE_LIMITS[name] for name in domain)
        if sum(int(rows.get(name, 0)) for name in domain) >= domain_limit:
            raise AssertionError("real smoke suite cap exhausted before HTTP")
        con.execute(
            "INSERT INTO integration_attempts(category,attempt_count) VALUES(?,1) "
            "ON CONFLICT(category) DO UPDATE SET attempt_count=attempt_count+1",
            (category,),
        )
        con.execute(
            "INSERT INTO integration_request_attempts("
            "request_hash,category,provider,operation,call_key) VALUES(?,?,?,?,?)",
            (request_hash, category, provider, operation, call_key),
        )
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _finalize_guarded_attempt(
    db_path,
    request_hash,
    *,
    request_units,
    input_tokens,
    output_tokens,
    response_shape=None,
):
    import sqlite3

    values = (request_units, input_tokens, output_tokens)
    if any(type(value) is not int or value < 0 for value in values):
        raise AssertionError("guarded HTTP usage must contain non-negative integers")
    con = sqlite3.connect(db_path, timeout=30)
    try:
        con.execute("BEGIN IMMEDIATE")
        response_shape_json = (
            None
            if response_shape is None
            else json.dumps(response_shape, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        )
        cursor = con.execute(
            "UPDATE integration_request_attempts SET request_units=?,input_tokens=?,output_tokens=?,"
            "response_shape_json=? WHERE request_hash=?",
            (*values, response_shape_json, request_hash),
        )
        if cursor.rowcount != 1:
            raise AssertionError("guarded HTTP attempt is missing during usage finalization")
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


_RESPONSE_SHAPE_KEYS = frozenset(
    {
        "author",
        "body",
        "body_text",
        "cache_message",
        "cache_message_zh",
        "cache_url",
        "choices",
        "code",
        "comment_id",
        "comments",
        "completion_tokens",
        "content",
        "create_time",
        "created",
        "cursor",
        "data",
        "desc",
        "docs",
        "direction_id",
        "field",
        "finish_reason",
        "has_more",
        "id",
        "image_list",
        "images",
        "images_list",
        "ip_location",
        "items",
        "last_update_time",
        "message",
        "message_zh",
        "model_type",
        "model",
        "msg",
        "name",
        "nickname",
        "note",
        "note_card",
        "note_id",
        "notes",
        "object",
        "operator",
        "params",
        "platform",
        "prompt_tokens",
        "published_at",
        "request_id",
        "requested_sources",
        "research_question",
        "rationale_internal",
        "role",
        "router",
        "search_id",
        "search_directions",
        "search_session_id",
        "sub_comments",
        "support",
        "tags",
        "time",
        "time_stamp",
        "time_zone",
        "title",
        "total_tokens",
        "target_constraints",
        "topics",
        "type",
        "url",
        "user",
        "user_id",
        "userid",
        "usage",
        "value",
        "video",
        "query_zh",
    }
)


def _redacted_json_shape(value, *, depth=0):
    if depth >= 8:
        return {"type": "truncated"}
    if isinstance(value, dict):
        keys = {}
        redacted_key_count = 0
        for key, item in value.items():
            if isinstance(key, str) and key in _RESPONSE_SHAPE_KEYS:
                keys[key] = _redacted_json_shape(item, depth=depth + 1)
            else:
                redacted_key_count += 1
        result = {"type": "object", "keys": keys}
        if redacted_key_count:
            result["redacted_key_count"] = redacted_key_count
        return result
    if isinstance(value, list):
        item_shapes = []
        for item in value[:3]:
            shape = _redacted_json_shape(item, depth=depth + 1)
            if shape not in item_shapes:
                item_shapes.append(shape)
        return {"type": "array", "length": len(value), "item_shapes": item_shapes}
    if isinstance(value, str):
        return {"type": "string", "length": len(value)}
    if value is None:
        return {"type": "null"}
    if isinstance(value, bool):
        return {"type": "boolean"}
    if isinstance(value, (int, float)):
        return {"type": "number"}
    return {"type": "unsupported"}


def _response_shape(response):
    try:
        payload = response.json()
    except Exception:
        return {"type": "invalid_json"}
    return _redacted_json_shape(payload)


def _search_item_validation(payload):
    from research.dto import _parse_post

    layer = payload
    items = None
    for _depth in range(5):
        if not isinstance(layer, dict):
            break
        candidate = layer.get("items")
        if isinstance(candidate, list):
            items = candidate
            break
        layer = layer.get("data")
    if items is None:
        return None

    invalid_indices = []
    for index, item in enumerate(items):
        try:
            if not isinstance(item, dict) or not isinstance(item.get("note"), dict):
                raise TypeError("search item is not a note object")
            _parse_post(item["note"], "2026-07-24T00:00:00Z")
        except Exception:
            invalid_indices.append(index)
    return {"item_count": len(items), "invalid_indices": invalid_indices}


def _tikhub_response_shape(response, operation):
    shape = _response_shape(response)
    if operation != "search_posts" or not isinstance(shape, dict):
        return shape
    try:
        validation = _search_item_validation(response.json())
    except Exception:
        validation = None
    if validation is not None:
        shape["search_item_validation"] = validation
    return shape


def _deepseek_response_shape(response):
    result = {"http_json": _response_shape(response)}
    try:
        payload = response.json()
        content = payload["choices"][0]["message"]["content"]
    except Exception:
        result["content_json_status"] = "missing"
        return result
    if not isinstance(content, str):
        result["content_json_status"] = "not_string"
        return result
    if not content.strip():
        result["content_json_status"] = "empty"
        return result
    try:
        parsed = json.loads(content)
    except Exception:
        result["content_json_status"] = "invalid_json"
        return result
    result["content_json_status"] = "parsed"
    result["content_json"] = _redacted_json_shape(parsed)
    return result


class _GuardedHTTPClient:
    def __init__(self, delegate, db_path):
        import threading

        self.delegate = delegate
        self.db_path = db_path
        self._active = threading.local()

    def operation_context(self, provider, operation, call_key):
        guard = self

        class ActiveOperation:
            def __enter__(self):
                if getattr(guard._active, "value", None) is not None:
                    raise AssertionError("nested guarded HTTP operation is forbidden")
                guard._active.value = (provider, operation, call_key)
                return self

            def __exit__(self, _error_type, _error, _traceback):
                del guard._active.value
                return False

        return ActiveOperation()

    def _context(self, expected_provider):
        context = getattr(self._active, "value", None)
        if context is None or context[0] != expected_provider:
            raise AssertionError("HTTP blocked without an approved operation context")
        return context

    def get(self, url, **kwargs):
        provider, operation, call_key = self._context("tikhub")
        scope = REDNOTE_OPERATION_SCOPES.get(operation)
        allowed_endpoints = () if scope is None else scope[1]
        if isinstance(allowed_endpoints, str):
            allowed_endpoints = (allowed_endpoints,)
        if not allowed_endpoints or not any(
            endpoint in str(url) for endpoint in allowed_endpoints
        ):
            raise AssertionError("unclassified TikHub endpoint blocked before HTTP")
        category = scope[0]
        request_hash = _request_fingerprint(
            url,
            kwargs.get("params"),
            provider=provider,
            operation=operation,
            call_key=call_key,
        )
        _consume_attempt(
            self.db_path,
            category,
            request_hash,
            provider=provider,
            operation=operation,
            call_key=call_key,
        )
        response = self.delegate.get(url, **kwargs)
        _finalize_guarded_attempt(
            self.db_path,
            request_hash,
            request_units=1,
            input_tokens=0,
            output_tokens=0,
            response_shape=_tikhub_response_shape(response, operation),
        )
        return response

    def post(self, url, **kwargs):
        provider, operation, call_key = self._context("deepseek")
        scope = MODEL_OPERATION_SCOPES.get(operation)
        if scope is None:
            raise AssertionError("unapproved DeepSeek operation blocked before HTTP")
        body = kwargs.get("json")
        if not isinstance(body, dict) or body.get("max_tokens") != scope[1]:
            raise AssertionError("DeepSeek operation token limit differs from approved scope")
        request_hash = _request_fingerprint(
            url,
            body,
            provider=provider,
            operation=operation,
            call_key=call_key,
        )
        _consume_attempt(
            self.db_path,
            scope[0],
            request_hash,
            provider=provider,
            operation=operation,
            call_key=call_key,
        )
        response = self.delegate.post(url, **kwargs)
        try:
            raw_usage = response.json().get("usage", {})
            input_tokens = raw_usage.get("prompt_tokens", 0)
            output_tokens = raw_usage.get("completion_tokens", 0)
        except Exception:
            input_tokens = 0
            output_tokens = 0
        _finalize_guarded_attempt(
            self.db_path,
            request_hash,
            request_units=0,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            response_shape=_deepseek_response_shape(response),
        )
        return response

    def close(self):
        self.delegate.close()


class _ScopedREDnoteClient:
    """Project the real provider DTOs to one post and at most two commenter accounts."""

    def __init__(self, client, http_guard):
        self.client = client
        self.http_guard = http_guard
        self.study_run_id = client.study_run_id
        self.stage = client.stage

    def search_posts(self, direction, cursor, call_key):
        from dataclasses import replace

        with self.http_guard.operation_context("tikhub", "search_posts", call_key):
            page = self.client.search_posts(direction, cursor, call_key)
        return replace(page, posts=page.posts[:1], cursor=None, has_more=False)

    def fetch_post(self, post_id, call_key):
        with self.http_guard.operation_context("tikhub", "fetch_post", call_key):
            return self.client.fetch_post(post_id, call_key)

    def fetch_comments(self, post_id, cursor, call_key):
        from dataclasses import replace

        with self.http_guard.operation_context("tikhub", "fetch_comments", call_key):
            page = self.client.fetch_comments(post_id, cursor, call_key)
        kept = []
        accounts = set()
        for comment in page.comments:
            if comment.source_account_id not in accounts:
                if len(accounts) >= 2:
                    continue
                accounts.add(comment.source_account_id)
            replies = []
            for reply in comment.replies:
                if reply.source_account_id not in accounts:
                    if len(accounts) >= 2:
                        continue
                    accounts.add(reply.source_account_id)
                replies.append(reply)
            kept.append(replace(comment, replies=tuple(replies)))
        return replace(page, comments=tuple(kept), cursor=None, has_more=False)

    def fetch_account(self, account_id, call_key):
        with self.http_guard.operation_context("tikhub", "fetch_account", call_key):
            return self.client.fetch_account(account_id, call_key)


class _ScopedModelClient:
    def __init__(self, client, http_guard):
        self.client = client
        self.http_guard = http_guard

    def __getattr__(self, name):
        return getattr(self.client, name)

    def generate_json(self, request):
        scope = MODEL_OPERATION_SCOPES.get(getattr(request, "operation", None))
        if scope is None:
            raise AssertionError("unapproved DeepSeek operation blocked before reservation")
        if request.max_tokens != scope[1]:
            raise AssertionError("DeepSeek operation token limit differs from approved scope")
        with self.http_guard.operation_context(
            "deepseek", request.operation, request.call_key
        ):
            return self.client.generate_json(request)

    def generate_json_many(self, keyed_requests):
        seen = set()
        for key, request in tuple(keyed_requests):
            if key in seen:
                raise ValueError("batch keys must be unique")
            seen.add(key)
            yield key, self.generate_json(request)


class _Clock:
    def __init__(self):
        from datetime import datetime, timezone

        self.value = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")

    def now(self):
        return self.value


def _prepare_formal_worker(db_path, tikhub_key, deepseek_key, rednote_delegate, model_delegate, metadata):
    from research.collector_service import RealtimeCollector
    from research.evidence import EvidenceService
    from research.handlers import HandlerDependencies, build_handlers
    from research.model_client import ModelClient
    from research.personas import PersonaService
    from research.preflight import PreflightService
    from research.query_planner import QueryPlanner
    from research.rednote_client import REDnoteClient
    from research.repository import StudyRepository
    from research.worker import ResearchWorker

    config = _config_overlay()
    _initialize_database(db_path)
    repo = StudyRepository(str(db_path))
    clock = _Clock()
    preflight = PreflightService(repo, config.config_version).create(
        1, SMOKE_QUERY, "zh-CN", clock.now()
    )
    if preflight.status != "plan_ready" or not isinstance(preflight.plan, dict):
        raise AssertionError("real smoke Preflight did not produce a confirmed plan")
    run = repo.confirm_draft(
        1,
        preflight.draft_id,
        preflight.plan,
        f"real-smoke:{metadata['approval_hash']}",
        "integration",
        clock.now(),
        allow_legacy_integration=int(config.schema_version) < 5,
    )
    expected_limits = {
        "query_plan": config.query_planner.max_tokens,
        "query_plan_expand": config.query_planner.max_tokens,
        "candidate_profile_batch": config.candidate_profile.max_output_tokens,
        "persona_response": config.model.response_max_tokens,
        "report_compose": config.model.report_max_tokens,
    }
    if any(
        expected_limits[operation] != scope[1]
        for operation, scope in MODEL_OPERATION_SCOPES.items()
    ):
        raise AssertionError("smoke model operation limits differ from approved scope")
    rednote_http = _GuardedHTTPClient(rednote_delegate, db_path)
    model_http = _GuardedHTTPClient(model_delegate, db_path)

    def model_factory(run_id, stage):
        return _ScopedModelClient(
            ModelClient(
                repository=repo,
                config=config,
                study_run_id=run_id,
                stage=stage,
                http_client=model_http,
                api_key=deepseek_key,
                now=clock.now,
            ),
            model_http,
        )

    def rednote_factory(run_id, stage):
        return _ScopedREDnoteClient(
            REDnoteClient(
                repository=repo,
                config=config,
                study_run_id=run_id,
                stage=stage,
                http_client=rednote_http,
                api_key=tikhub_key,
                now=clock.now,
            ),
            rednote_http,
        )

    deps = HandlerDependencies(
        repository=repo,
        clock=clock,
        model_client_factory=model_factory,
        rednote_client_factory=rednote_factory,
        query_planner_factory=lambda model, run_id: QueryPlanner(
            model,
            study_run_id=run_id,
            max_directions=config.query_planner.max_directions,
            max_tokens=config.query_planner.max_tokens,
        ),
        evidence_service_factory=lambda: EvidenceService(str(db_path)),
        persona_service_factory=lambda: PersonaService(str(db_path)),
        collector_factory=lambda **kwargs: RealtimeCollector(**kwargs),
        enable_m3=True,
    )
    worker = ResearchWorker(
        repo,
        config,
        build_handlers(deps),
        "real-smoke-worker",
        clock,
    )
    return repo, run, worker, rednote_http, model_http


def _operation_category(provider, operation):
    mapping = {
        ("tikhub", "search_posts"): "search",
        ("tikhub", "fetch_post"): "post_detail",
        ("tikhub", "fetch_comments"): "comments_page",
        ("tikhub", "fetch_account"): "account",
        ("deepseek", "query_plan"): "query_planner",
        ("deepseek", "query_plan_expand"): "direction_expansion",
        ("deepseek", "candidate_profile_batch"): "candidate_profile",
        ("deepseek", "persona_response"): "persona_response",
        ("deepseek", "report_compose"): "report",
    }
    category = mapping.get((provider, operation))
    if category is None:
        raise AssertionError("unapproved provider operation persisted")
    return category


def _validated_attempt_counts(rows):
    observed = dict(rows)
    if not set(observed).issubset(SCOPE_LIMITS):
        raise AssertionError("HTTP attempt category is outside the approved scope")
    attempts = {
        category: observed.get(category, 0)
        for category in SCOPE_LIMITS
    }
    if any(
        type(attempts[category]) is not int
        or attempts[category] < (1 if category in REQUIRED_CATEGORIES else 0)
        or attempts[category] > limit
        for category, limit in SCOPE_LIMITS.items()
    ):
        raise AssertionError("HTTP attempt count is outside the approved scope")
    return attempts


def _receipt_from_database(db_path, metadata, run_id=None) -> dict:
    import sqlite3

    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        if run_id is None:
            row = con.execute("SELECT id FROM study_runs ORDER BY created_at DESC,rowid DESC LIMIT 1").fetchone()
            run_id = row["id"] if row else None
        run = con.execute(
            "SELECT id,status,execution_mode,report_id FROM study_runs WHERE id=?", (run_id,)
        ).fetchone()
        if run is None or run["status"] != "report_ready" or run["execution_mode"] != "integration" or run["report_id"] is None:
            raise AssertionError("success receipt requires a terminal integration report")
        attempts = _validated_attempt_counts(
            con.execute("SELECT category,attempt_count FROM integration_attempts")
        )
        if sum(attempts[name] for name in MODEL_CATEGORIES) > sum(
            SCOPE_LIMITS[name] for name in MODEL_CATEGORIES
        ):
            raise AssertionError("model HTTP attempts exceed the approved scope")
        provider_categories = set(SCOPE_LIMITS) - MODEL_CATEGORIES
        if sum(attempts[name] for name in provider_categories) > sum(
            SCOPE_LIMITS[name] for name in provider_categories
        ):
            raise AssertionError("TikHub HTTP attempts exceed the approved scope")

        call_rows = con.execute(
            "SELECT ga.category,ga.provider AS guarded_provider,"
            "ga.operation AS guarded_operation,ga.call_key,ga.request_units AS guarded_request_units,"
            "ga.input_tokens AS guarded_input_tokens,ga.output_tokens AS guarded_output_tokens,"
            "pc.id AS provider_call_id,pc.provider AS call_provider,pc.operation AS call_operation,"
            "pc.status AS call_status,pc.attempt_count AS call_attempt_count,"
            "ul.provider AS ledger_provider,ul.operation AS ledger_operation,"
            "ul.attempt_no,ul.final_status,ul.request_units,ul.input_tokens,ul.output_tokens,"
            "ul.estimated_cost_microusd,ul.error_code "
            "FROM integration_request_attempts ga "
            "LEFT JOIN provider_calls pc ON pc.study_run_id=? AND pc.idempotency_key=ga.call_key "
            "LEFT JOIN usage_ledger ul ON ul.provider_call_id=pc.id "
            "ORDER BY ga.provider,ga.operation,ga.call_key,ul.attempt_no",
            (run_id,),
        ).fetchall()
        provider_call_count = con.execute(
            "SELECT COUNT(*) FROM provider_calls WHERE study_run_id=?", (run_id,)
        ).fetchone()[0]
        ledger_count = con.execute(
            "SELECT COUNT(*) FROM usage_ledger WHERE study_run_id=?", (run_id,)
        ).fetchone()[0]
        expected_row_count = sum(attempts.values())
        if (
            len(call_rows) != expected_row_count
            or provider_call_count != expected_row_count
            or ledger_count != expected_row_count
        ):
            raise AssertionError("usage ledger rows do not exactly cover guarded HTTP calls")
        persisted_counts = {name: 0 for name in SCOPE_LIMITS}
        for row in call_rows:
            if (
                row["call_provider"] != row["guarded_provider"]
                or row["call_operation"] != row["guarded_operation"]
                or row["ledger_provider"] != row["guarded_provider"]
                or row["ledger_operation"] != row["guarded_operation"]
                or row["call_status"] != "succeeded"
                or row["call_attempt_count"] != 1
                or row["attempt_no"] != 1
                or row["final_status"] != "succeeded"
                or row["error_code"] is not None
            ):
                raise AssertionError(
                    "usage ledger provider operation attempt or final status differs from provider call"
                )
            category = _operation_category(
                row["guarded_provider"], row["guarded_operation"]
            )
            if row["category"] != category:
                raise AssertionError("guarded HTTP category differs from explicit operation")
            if row["guarded_provider"] == "tikhub" and (
                row["guarded_request_units"] != 1
                or row["guarded_input_tokens"] != 0
                or row["guarded_output_tokens"] != 0
            ):
                raise AssertionError("guarded TikHub usage is not exactly one request unit")
            if row["guarded_provider"] == "deepseek" and row["guarded_request_units"] != 0:
                raise AssertionError("guarded DeepSeek request units must be zero")
            if (
                row["request_units"] != row["guarded_request_units"]
                or row["input_tokens"] != row["guarded_input_tokens"]
                or row["output_tokens"] != row["guarded_output_tokens"]
            ):
                raise AssertionError("usage ledger differs from guarded HTTP usage")
            persisted_counts[category] += 1
        if persisted_counts != attempts:
            raise AssertionError("provider calls differ from guarded HTTP attempts")

        usage = {
            "ledger_attempts": len(call_rows),
            "request_units": sum(row["request_units"] for row in call_rows),
            "input_tokens": sum(row["input_tokens"] for row in call_rows),
            "output_tokens": sum(row["output_tokens"] for row in call_rows),
            "estimated_cost_microusd": sum(
                row["estimated_cost_microusd"] for row in call_rows
            ),
            "error_count": 0,
        }

        panel = con.execute(
            "SELECT id,target_size,actual_size FROM study_panel_snapshots WHERE study_run_id=?",
            (run_id,),
        ).fetchone()
        if panel is None or panel["target_size"] != 200 or not 1 <= panel["actual_size"] <= 3:
            raise AssertionError("formal smoke panel must contain one to three real Personas")
        responses = con.execute(
            "SELECT COUNT(*) AS total,SUM(response_status='success') AS successes "
            "FROM persona_responses WHERE study_run_id=?",
            (run_id,),
        ).fetchone()
        report_versions = con.execute(
            "SELECT COUNT(*) FROM report_versions WHERE study_run_id=?", (run_id,)
        ).fetchone()[0]
        findings = con.execute(
            "SELECT COUNT(*) FROM findings WHERE study_run_id=?", (run_id,)
        ).fetchone()[0]
        links = con.execute(
            "SELECT COUNT(*) FROM finding_links fl JOIN findings f ON f.id=fl.finding_id "
            "WHERE f.study_run_id=?",
            (run_id,),
        ).fetchone()[0]
        if responses["total"] != panel["actual_size"] or responses["successes"] != panel["actual_size"]:
            raise AssertionError("every formal smoke panel member must have one success")
        if report_versions != 1 or findings < 1 or links < 1:
            raise AssertionError("terminal report assets are incomplete")

        identity_rows = con.execute(
            "SELECT p.source_account_id,"
            "COUNT(*) AS evidence_total,"
            "SUM(CASE WHEN e.attributed_source_account_id=p.source_account_id AND (("
            "e.evidence_type='account_metadata' AND s.source_type='account' "
            "AND s.source_object_id=p.source_account_id) OR ("
            "e.evidence_type='person_expression' AND s.source_type IN ('post','comment','reply') "
            "AND s.author_source_account_id=p.source_account_id)) THEN 1 ELSE 0 END) AS valid_evidence,"
            "SUM(CASE WHEN NOT (e.attributed_source_account_id=p.source_account_id AND (("
            "e.evidence_type='account_metadata' AND s.source_type='account' "
            "AND s.source_object_id=p.source_account_id) OR ("
            "e.evidence_type='person_expression' AND s.source_type IN ('post','comment','reply') "
            "AND s.author_source_account_id=p.source_account_id))) THEN 1 ELSE 0 END) AS invalid_evidence,"
            "SUM(CASE WHEN e.evidence_type='account_metadata' "
            "AND e.attributed_source_account_id=p.source_account_id "
            "AND s.source_type='account' AND s.source_object_id=p.source_account_id THEN 1 ELSE 0 END) AS identities,"
            "SUM(CASE WHEN e.evidence_type='person_expression' "
            "AND e.attributed_source_account_id=p.source_account_id "
            "AND s.author_source_account_id=p.source_account_id THEN 1 ELSE 0 END) AS expressions "
            "FROM study_panel_members m JOIN study_panel_snapshots ps ON ps.id=m.panel_snapshot_id "
            "JOIN personas p ON p.id=m.persona_id JOIN persona_version_evidence pve ON pve.persona_version_id=m.persona_version_id "
            "JOIN evidence_items e ON e.id=pve.evidence_id JOIN source_snapshots s ON s.id=e.source_snapshot_id "
            "WHERE ps.study_run_id=? AND p.persona_type='real' GROUP BY p.id,p.source_account_id",
            (run_id,),
        ).fetchall()
        identity_valid = (
            len(identity_rows) == panel["actual_size"]
            and all(
                row["evidence_total"] == row["valid_evidence"]
                and row["invalid_evidence"] == 0
                and row["expressions"] >= 1
                for row in identity_rows
            )
        )
        if not identity_valid:
            raise AssertionError("Persona evidence attribution is not account-local")
        screening = con.execute(
            "SELECT checkpoint_json FROM study_steps WHERE study_run_id=? AND step_name='screening'",
            (run_id,),
        ).fetchone()
        checkpoint = json.loads(screening["checkpoint_json"])
        if checkpoint.get("used_mock") is not False:
            raise AssertionError("formal integration smoke must not use Mock")
    finally:
        con.close()

    return {
        "schema_version": 2,
        "status": "report_ready",
        "metadata": metadata,
        "run": {"run_id": run_id, "status": "report_ready", "execution_mode": "integration"},
        "attempts": attempts,
        "ledger": {
            "provider_calls": len(call_rows),
            "ledger_attempts": usage["ledger_attempts"],
            "request_units": usage["request_units"],
            "input_tokens": usage["input_tokens"],
            "output_tokens": usage["output_tokens"],
            "estimated_cost_microusd": usage["estimated_cost_microusd"],
            "error_count": usage["error_count"],
        },
        "assets": {
            "panel_target": panel["target_size"],
            "panel_actual": panel["actual_size"],
            "successful_responses": responses["successes"],
            "report_versions": report_versions,
            "findings": findings,
            "finding_links": links,
            "identity_links_valid": identity_valid,
            "used_mock": False,
        },
    }


def _run_formal_pipeline(db_path, tikhub_key, deepseek_key, metadata, rednote_delegate=None, model_delegate=None):
    import httpx

    rednote_delegate = rednote_delegate or httpx.Client()
    model_delegate = model_delegate or httpx.Client()
    repo, run, worker, rednote_http, model_http = _prepare_formal_worker(
        db_path, tikhub_key, deepseek_key, rednote_delegate, model_delegate, metadata
    )
    try:
        for _ in range(7):
            outcome = worker.run_once()
            current = repo.get_run_for_user(1, run["id"])
            if current["status"] == "report_ready":
                return _receipt_from_database(db_path, metadata, run["id"])
            if current["status"] in {"failed", "cancelled"} or outcome == "retry_wait":
                raise RuntimeError(f"formal_worker_{current['status']}")
        raise RuntimeError("formal_worker_did_not_reach_report_ready")
    finally:
        rednote_http.close()
        model_http.close()


def _required_credentials():
    tikhub_key = os.environ.get("TIKHUB_KEY", "").strip()
    if not tikhub_key:
        raise RuntimeError("TIKHUB_KEY is required after real API approval")
    from ds_key import load_ds_key

    try:
        deepseek_key = load_ds_key().strip()
    except Exception:
        raise RuntimeError("DeepSeek key is required after real API approval") from None
    if not deepseek_key:
        raise RuntimeError("DeepSeek key is required after real API approval")
    return tikhub_key, deepseek_key


def _safe_failure_receipt(db_path, metadata, error):
    import sqlite3

    receipt = {
        "schema_version": 2,
        "status": "failed",
        "metadata": metadata,
        "error_code": getattr(error, "code", None) or error.__class__.__name__.casefold(),
        "run": {"run_id": None, "status": "not_created"},
        "attempts": {},
        "response_shapes": [],
        "ledger": {
            "ledger_attempts": 0,
            "request_units": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "estimated_cost_microusd": 0,
            "error_count": 0,
        },
    }
    if not db_path.exists():
        return receipt
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        run = con.execute("SELECT id,status FROM study_runs ORDER BY created_at DESC,rowid DESC LIMIT 1").fetchone()
        if run:
            receipt["run"] = {"run_id": run["id"], "status": run["status"]}
        receipt["attempts"] = dict(con.execute("SELECT category,attempt_count FROM integration_attempts"))
        receipt["response_shapes"] = [
            {
                "provider": row[0],
                "operation": row[1],
                "shape": json.loads(row[2]),
            }
            for row in con.execute(
                "SELECT provider,operation,response_shape_json FROM integration_request_attempts "
                "WHERE response_shape_json IS NOT NULL ORDER BY rowid"
            )
        ]
        usage = con.execute(
            "SELECT COUNT(*) AS ledger_attempts,COALESCE(SUM(request_units),0) AS request_units,"
            "COALESCE(SUM(input_tokens),0) AS input_tokens,COALESCE(SUM(output_tokens),0) AS output_tokens,"
            "COALESCE(SUM(estimated_cost_microusd),0) AS estimated_cost_microusd,"
            "COALESCE(SUM(CASE WHEN error_code IS NOT NULL THEN 1 ELSE 0 END),0) AS error_count FROM usage_ledger"
        ).fetchone()
        receipt["ledger"] = dict(usage)
    finally:
        con.close()
    return receipt


def _atomic_json(path, payload):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def _shared_smoke(approval_id, root, credential_loader, runner):
    metadata = _metadata(approval_id)
    output_dir = root / _approval_slug(approval_id)
    db_path = output_dir / "smoke.sqlite"
    success_path = output_dir / "smoke-receipt.json"
    failure_path = output_dir / "smoke-failure.json"
    lock_path = output_dir / "smoke.lock"
    if success_path.is_file():
        receipt = json.loads(success_path.read_text(encoding="utf-8"))
        expected = _receipt_from_database(db_path, metadata)
        if receipt != expected:
            raise RuntimeError("existing_real_smoke_receipt_is_invalid")
        return receipt
    if lock_path.exists():
        raise RuntimeError("prior_real_smoke_requires_new_approval")
    keys = credential_loader()
    output_dir.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.close(descriptor)
    try:
        receipt = runner(db_path, keys[0], keys[1], metadata)
        expected = _receipt_from_database(db_path, metadata)
        if receipt != expected:
            raise AssertionError("runner receipt differs from durable database")
        _atomic_json(success_path, receipt)
        return receipt
    except BaseException as error:
        _atomic_json(failure_path, _safe_failure_receipt(db_path, metadata, error))
        raise


def run_real_smoke(approval_id: str):
    active = require_real_approval()
    if active != approval_id:
        raise RuntimeError("approval ID changed during real smoke")
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / ".local" / "integration"
    return _shared_smoke(approval_id, root, _required_credentials, _run_formal_pipeline)


class _OfflineProvider:
    def __init__(self):
        self.requests = []

    @staticmethod
    def _post(account="account-001"):
        return {
            "id": "post-001",
            "title": "可重复使用水杯产品因素",
            "desc": "我选择可重复使用水杯时关注清洁、握持和耐用因素。",
            "topics": [],
            "create_time": 1784870401,
            "user": {"userid": account, "nickname": "合成甲"},
        }

    def rednote(self, request):
        import httpx

        self.requests.append(("rednote", request.url.path))
        path = request.url.path
        if path.endswith("search_notes"):
            return httpx.Response(200, json={"code": 200, "message": "fixture", "data": {"search_id": "s", "search_session_id": "ss", "has_more": False, "data": {"items": [{"note": self._post()}]}}})
        if path.endswith(("get_image_note_detail", "get_video_note_detail")):
            return httpx.Response(200, json={"code": 200, "message": "fixture", "data": {"data": [{"note_list": [self._post()], "user": {"userid": "account-001", "nickname": "合成甲", "desc": "可重复使用水杯消费者，关注清洁和耐用因素。", "fans": 10, "follows": 3, "liked_count": 20}}]}})
        if path.endswith("get_note_comments"):
            comments = [
                {"id": "comment-002", "content": "我选择可重复使用水杯最关注清洁方便。", "user": {"userid": "account-002", "nickname": "合成乙"}, "sub_comments": []},
                {"id": "comment-003", "content": "我选择可重复使用水杯还关注握持和耐用。", "user": {"userid": "account-003", "nickname": "合成丙"}, "sub_comments": []},
            ]
            return httpx.Response(200, json={"code": 200, "message": "fixture", "data": {"data": {"comments": comments, "cursor": None, "has_more": False}}})
        if path.endswith("get_user_info"):
            account = request.url.params["user_id"]
            return httpx.Response(200, json={"code": 200, "message": "fixture", "data": {"data": {"user_id": account, "nickname": "合成评论者", "desc": "可重复使用水杯消费者，关注清洁、握持和耐用因素。", "fans": 5, "following_count": 2, "liked_count": 8}}})
        raise AssertionError("unexpected offline REDnote endpoint")

    def model(self, request):
        import httpx

        self.requests.append(("model", request.url.path))
        body = json.loads(request.content)
        max_tokens = body["max_tokens"]
        system_prompt = body["messages"][0]["content"]
        if max_tokens == 900 and system_prompt.startswith(
            "Expand a REDnote image-post research plan"
        ):
            payload = {"directions": [], "no_new_direction": True}
        elif max_tokens == 900:
            payload = {
                "research_question": SMOKE_QUERY,
                "requested_sources": [{"platform": "rednote", "is_evidence_source": True}],
                "target_constraints": [],
                "persona_dimension_schema": [
                    {
                        "key": "purchase_priority",
                        "label": "购买优先因素",
                        "description": "用户挑选产品时最关注的因素",
                        "value_type": "multi_label",
                        "evidence_rule": "仅从本人表达及同帖上下文中提取",
                        "allow_na": True,
                    }
                ],
                "search_directions": [
                    {
                        "direction_id": "water-bottle",
                        "keyword": "水杯 选购 因素",
                        "intent_internal": "覆盖产品选择时的主要判断因素",
                        "expected_signal_internal": "寻找对清洁、握持和耐用性的真实表达",
                        "initial_priority": 1,
                    }
                ],
            }
        elif max_tokens == 2400:
            supplied = json.loads(body["messages"][1]["content"])
            profiles = []
            for candidate in supplied["candidates"]:
                expression_ref = candidate["expressions"][0]["evidence_ref"]
                values = []
                for dimension in supplied["persona_dimension_schema"]:
                    value = (
                        ["explicit product priority"]
                        if dimension["value_type"] == "multi_label"
                        else "explicit product priority"
                    )
                    values.append(
                        {
                            "dimension_key": dimension["key"],
                            "value": value,
                            "status": "evidenced",
                            "confidence": "medium",
                            "evidence_refs": [expression_ref],
                        }
                    )
                profiles.append(
                    {
                        "candidate_id": candidate["candidate_id"],
                        "relevant": True,
                        "validity": "usable",
                        "reason_code": "authentic_expression",
                        "evidence_depth": "thin",
                        "cohort_eligibility": "evidenced",
                        "dimension_values": values,
                    }
                )
            payload = {"profiles": profiles}
        elif max_tokens == 500:
            system = body["messages"][0]["content"]
            evidence = json.loads(system.split("EVIDENCE_JSON_BEGIN\n", 1)[1].split("\nEVIDENCE_JSON_END", 1)[0])
            payload = {
                "response_status": "success",
                "response_text": "我选择可重复使用水杯时，会综合考虑清洁、握持和耐用。",
                "confidence": "medium",
                "evidence_refs": [evidence[-1]["evidence_id"]],
                "uncertainty": None,
                "dynamic_viewpoint_tags": ["清洁与耐用"],
                "persona_type": "real",
            }
        elif max_tokens == 1200:
            supplied = json.loads(body["messages"][1]["content"])
            responses = supplied["successful_simulated_responses"]
            response_ids = [item["response_id"] for item in responses]
            evidence_ids = [evidence_id for item in responses for evidence_id in item["evidence_ids"]]
            payload = {
                "core_judgment": "消费者会综合考虑可重复使用水杯的清洁、握持和耐用。",
                "findings": [{"finding_id": "product-factors", "finding_kind": "real_user_finding", "statement": "成功回答共同关注清洁、握持和耐用。", "business_implication": "产品说明应清楚展示清洁便利和耐用设计。", "evidence_status": "supported", "response_links": [{"response_id": value, "link_type": "supports"} for value in response_ids], "evidence_links": ([{"evidence_id": evidence_ids[0], "link_type": "supports"}] if evidence_ids else []), "persona_type_breakdown": {"real": len(response_ids), "custom": 0}, "scope_text": f"适用于本次 {len(response_ids)} 个成功人设回答。"}],
                "viewpoint_groups": [
                    {
                        "label": "清洁与耐用",
                        "response_ids": response_ids[:1],
                    }
                ],
                "recommended_actions": ["展示清洁便利、握持体验和耐用设计。"],
                "research_boundaries": ["结果仅基于本次成功人设回答。"],
            }
        else:
            raise AssertionError("offline model received an unapproved operation")
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}})


def _offline_runner(db_path, _tikhub_key, _deepseek_key, metadata):
    import httpx

    provider = _OfflineProvider()
    receipt = _run_formal_pipeline(
        db_path,
        "fixture-tikhub",
        "fixture-deepseek",
        metadata,
        httpx.Client(transport=httpx.MockTransport(provider.rednote)),
        httpx.Client(transport=httpx.MockTransport(provider.model)),
    )
    return receipt


class OfflineRealGateContractTests(unittest.TestCase):
    def test_scoped_comments_keep_all_expressions_from_selected_accounts(self):
        from contextlib import nullcontext
        from types import SimpleNamespace

        from research.dto import CommentDTO, CommentPageDTO, ReplyDTO

        reply = ReplyDTO(
            source_platform="rednote",
            source_reply_id="reply-1",
            source_comment_id="comment-1",
            source_post_id="post-1",
            source_account_id="account-1",
            author_nickname="Account 1",
            text="same-author reply",
            published_at=None,
            fetched_at="2026-07-24T00:00:00Z",
        )
        comment = CommentDTO(
            source_platform="rednote",
            source_comment_id="comment-1",
            source_post_id="post-1",
            source_account_id="account-1",
            author_nickname="Account 1",
            text="comment text",
            published_at=None,
            fetched_at="2026-07-24T00:00:00Z",
            replies=(reply,),
        )
        page = CommentPageDTO(
            "rednote", "post-1", (comment,), None, False,
            "2026-07-24T00:00:00Z",
        )
        delegate = SimpleNamespace(
            study_run_id="run-1",
            stage="collecting",
            fetch_comments=lambda *_args: page,
        )
        guard = SimpleNamespace(
            operation_context=lambda *_args: nullcontext()
        )

        projected = _ScopedREDnoteClient(delegate, guard).fetch_comments(
            "post-1", None, "call:comments"
        )

        self.assertEqual(projected.comments[0].replies, (reply,))

    def test_smoke_planner_direction_limit_matches_search_scope(self):
        config = _config_overlay()

        self.assertEqual(
            config.query_planner.max_directions,
            SCOPE_LIMITS["search"],
        )
        self.assertEqual(config.retrieval.ambiguous_llm_limit, 0)
        self.assertEqual(
            MODEL_OPERATION_SCOPES["candidate_profile_batch"],
            ("candidate_profile", config.candidate_profile.max_output_tokens),
        )
        self.assertEqual(
            MODEL_OPERATION_SCOPES["query_plan_expand"],
            ("direction_expansion", config.query_planner.max_tokens),
        )
        self.assertEqual(
            config.budget.hard_model_calls,
            sum(SCOPE_LIMITS[name] for name in MODEL_CATEGORIES),
        )

    def test_smoke_metadata_hashes_runtime_candidate_config(self):
        from pathlib import Path

        collector_root = Path(__file__).resolve().parents[1]

        self.assertEqual(
            _metadata("offline-approval")["candidate_config_digest"],
            _sha256_bytes(
                (collector_root / "config" / "realtime_pipeline.v3.json").read_bytes()
            ),
        )

    def test_success_receipt_treats_account_hydration_as_optional(self):
        observed = [
            (category, 1)
            for category in SCOPE_LIMITS
            if category != "account"
        ]

        attempts = _validated_attempt_counts(observed)

        self.assertEqual(attempts["account"], 0)

    def test_tikhub_failure_receipt_records_only_redacted_response_shape(self):
        import tempfile
        from pathlib import Path

        import httpx

        private_values = {
            "account": "private-account-123",
            "body": "private post body",
            "url": "https://private.invalid/note/123",
        }

        class HTTPDelegate:
            def get(self, _url, **_kwargs):
                return httpx.Response(
                    200,
                    json={
                        "code": 200,
                        "data": {
                            "items": [
                                {
                                    "note": {
                                        "id": private_values["account"],
                                        "desc": private_values["body"],
                                        "url": private_values["url"],
                                    }
                                }
                            ],
                            "abc123privatekey": {"value": "still private"},
                            "privateusername": {"value": "also private"},
                        },
                    },
                )

            def close(self):
                return None

        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "redacted-shape.sqlite"
            _initialize_database(db_path)
            guard = _GuardedHTTPClient(HTTPDelegate(), db_path)
            with guard.operation_context("tikhub", "search_posts", "shape:search"):
                guard.get(
                    "https://api.tikhub.io/api/v1/xiaohongshu/app_v2/search_notes",
                    params={"keyword": "fixture"},
                )

            receipt = _safe_failure_receipt(
                db_path, {"fixture": True}, RuntimeError("private error detail")
            )
            canonical = _canonical_json(receipt)
            self.assertEqual(len(receipt["response_shapes"]), 1)
            self.assertEqual(receipt["response_shapes"][0]["provider"], "tikhub")
            self.assertEqual(receipt["response_shapes"][0]["operation"], "search_posts")
            self.assertEqual(
                receipt["response_shapes"][0]["shape"]["keys"]["data"]["keys"]["items"]["length"],
                1,
            )
            self.assertEqual(
                receipt["response_shapes"][0]["shape"]["search_item_validation"],
                {"item_count": 1, "invalid_indices": [0]},
            )
            self.assertNotIn("private-account-123", canonical)
            self.assertNotIn("private post body", canonical)
            self.assertNotIn("private.invalid", canonical)
            self.assertNotIn("abc123privatekey", canonical)
            self.assertNotIn("privateusername", canonical)
            self.assertNotIn("private error detail", canonical)

    def test_deepseek_failure_receipt_distinguishes_content_shape_without_content(self):
        import tempfile
        from pathlib import Path

        import httpx

        class HTTPDelegate:
            def post(self, _url, **_kwargs):
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "message": {
                                    "content": json.dumps(
                                        {
                                            "research_question": "private research question",
                                            "search_directions": [
                                                {
                                                    "direction_id": "private direction",
                                                    "query_zh": "private search text",
                                                }
                                            ],
                                        }
                                    )
                                }
                            }
                        ],
                        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
                    },
                )

            def close(self):
                return None

        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "deepseek-shape.sqlite"
            _initialize_database(db_path)
            guard = _GuardedHTTPClient(HTTPDelegate(), db_path)
            with guard.operation_context("deepseek", "query_plan", "shape:planner"):
                guard.post(
                    "https://api.deepseek.com/chat/completions",
                    json={"messages": [], "max_tokens": 900},
                )

            receipt = _safe_failure_receipt(
                db_path, {"fixture": True}, RuntimeError("private model error")
            )
            canonical = _canonical_json(receipt)
            self.assertEqual(len(receipt["response_shapes"]), 1)
            shape = receipt["response_shapes"][0]
            self.assertEqual(shape["provider"], "deepseek")
            self.assertEqual(shape["operation"], "query_plan")
            self.assertEqual(shape["shape"]["content_json_status"], "parsed")
            self.assertEqual(
                shape["shape"]["content_json"]["keys"]["search_directions"]["length"],
                1,
            )
            self.assertNotIn("private research question", canonical)
            self.assertNotIn("private direction", canonical)
            self.assertNotIn("private search text", canonical)
            self.assertNotIn("private model error", canonical)

    def test_model_operation_guard_is_explicit_and_fingerprint_uses_call_identity(self):
        import sqlite3
        import tempfile
        from pathlib import Path

        import httpx
        from research.model_client import ModelRequest

        class HTTPDelegate:
            def __init__(self):
                self.posts = 0

            def post(self, _url, **_kwargs):
                self.posts += 1
                return httpx.Response(
                    200,
                    json={
                        "choices": [{"message": {"content": "{}"}}],
                        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
                    },
                )

            def close(self):
                return None

        class CallingModelClient:
            def __init__(self, http_client):
                self.http_client = http_client
                self.calls = 0

            def generate_json(self, request):
                self.calls += 1
                return self.http_client.post(
                    "https://offline.invalid/chat/completions",
                    json={
                        "messages": [dict(message) for message in request.messages],
                        "max_tokens": request.max_tokens,
                    },
                )

        def request(call_key, operation, max_tokens=500):
            return ModelRequest(
                call_key=call_key,
                operation=operation,
                messages=({"role": "user", "content": "offline"},),
                max_tokens=max_tokens,
                temperature=0.1,
            )

        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "operation-guard.sqlite"
            _initialize_database(db_path)
            http_delegate = HTTPDelegate()
            http_guard = _GuardedHTTPClient(http_delegate, db_path)
            model_delegate = CallingModelClient(http_guard)
            model = _ScopedModelClient(model_delegate, http_guard)

            with self.assertRaisesRegex(AssertionError, "unapproved DeepSeek operation"):
                model.generate_json(request("forbidden:one", "not_approved", 500))
            self.assertEqual(model_delegate.calls, 0)
            self.assertEqual(http_delegate.posts, 0)

            model.generate_json(request("persona:one", "persona_response"))
            model.generate_json(request("persona:two", "persona_response"))
            with self.assertRaisesRegex(AssertionError, "duplicate"):
                model.generate_json(request("persona:one", "persona_response"))
            self.assertEqual(http_delegate.posts, 2)

            con = sqlite3.connect(db_path)
            try:
                rows = con.execute(
                    "SELECT operation,call_key,request_hash FROM integration_request_attempts "
                    "ORDER BY call_key"
                ).fetchall()
            finally:
                con.close()
            self.assertEqual(
                [(row[0], row[1]) for row in rows],
                [
                    ("persona_response", "persona:one"),
                    ("persona_response", "persona:two"),
                ],
            )
            self.assertNotEqual(rows[0][2], rows[1][2])

    def test_model_batch_stops_after_first_provider_error(self):
        import sqlite3
        import tempfile
        from pathlib import Path

        import httpx
        from research.errors import ProviderError
        from research.model_client import ModelRequest

        class HTTPDelegate:
            def __init__(self):
                self.posts = 0

            def post(self, _url, **_kwargs):
                self.posts += 1
                return httpx.Response(
                    200,
                    json={
                        "choices": [{"message": {"content": "{}"}}],
                        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
                    },
                )

            def close(self):
                return None

        class FirstTimeoutModelClient:
            def __init__(self, http_client):
                self.http_client = http_client
                self.calls = []

            def generate_json(self, request):
                self.calls.append(request.call_key)
                if len(self.calls) == 1:
                    raise ProviderError("timeout", True, "timeout")
                return self.http_client.post(
                    "https://offline.invalid/chat/completions",
                    json={
                        "messages": [dict(message) for message in request.messages],
                        "max_tokens": request.max_tokens,
                    },
                )

        def request(call_key):
            return ModelRequest(
                call_key=call_key,
                operation="persona_response",
                messages=({"role": "user", "content": "offline"},),
                max_tokens=500,
                temperature=0.1,
            )

        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "batch-fail-fast.sqlite"
            _initialize_database(db_path)
            http_delegate = HTTPDelegate()
            http_guard = _GuardedHTTPClient(http_delegate, db_path)
            model_delegate = FirstTimeoutModelClient(http_guard)
            model = _ScopedModelClient(model_delegate, http_guard)
            requests = (
                ("first", request("persona:first")),
                ("second", request("persona:second")),
                ("third", request("persona:third")),
            )

            with self.assertRaisesRegex(ProviderError, "timeout"):
                list(model.generate_json_many(requests))
            self.assertEqual(model_delegate.calls, ["persona:first"])
            self.assertEqual(http_delegate.posts, 0)
            con = sqlite3.connect(db_path)
            try:
                self.assertEqual(
                    con.execute("SELECT COUNT(*) FROM integration_attempts").fetchone()[0],
                    0,
                )
                self.assertEqual(
                    con.execute(
                        "SELECT COUNT(*) FROM integration_request_attempts"
                    ).fetchone()[0],
                    0,
                )
            finally:
                con.close()

    def test_formal_worker_is_db_derived_idempotent_and_rejects_corrupt_receipt(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            credentials = {"calls": 0}

            def keys():
                credentials["calls"] += 1
                return "fixture-tikhub", "fixture-deepseek"

            first = _shared_smoke("offline-approval", root, keys, _offline_runner)
            second = _shared_smoke("offline-approval", root, keys, _offline_runner)
            self.assertEqual(first, second)
            self.assertEqual(credentials["calls"], 1)
            self.assertEqual(first["status"], "report_ready")
            self.assertEqual(first["assets"]["panel_actual"], 3)
            self.assertTrue(first["assets"]["identity_links_valid"])
            self.assertFalse(first["assets"]["used_mock"])
            receipt_path = root / _approval_slug("offline-approval") / "smoke-receipt.json"
            damaged = json.loads(receipt_path.read_text(encoding="utf-8"))
            damaged["metadata"]["query_hash"] = "0" * 64
            receipt_path.write_text(json.dumps(damaged), encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "receipt_is_invalid"):
                _shared_smoke("offline-approval", root, keys, _offline_runner)
            self.assertEqual(credentials["calls"], 1)

    def test_success_receipt_rejects_one_tampered_usage_row(self):
        import sqlite3
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "tampered-usage.sqlite"
            metadata = _metadata("tampered-usage-approval")
            receipt = _offline_runner(
                db_path, "fixture-tikhub", "fixture-deepseek", metadata
            )
            con = sqlite3.connect(db_path)
            con.row_factory = sqlite3.Row
            try:
                original = con.execute(
                    "SELECT id,provider,operation,attempt_no,final_status,input_tokens "
                    "FROM usage_ledger WHERE provider='deepseek' ORDER BY id LIMIT 1"
                ).fetchone()
                mutations = (
                    ("provider", "forged-provider"),
                    ("operation", "forged-operation"),
                    ("attempt_no", original["attempt_no"] + 1),
                    ("final_status", "technical_failure"),
                    ("input_tokens", original["input_tokens"] + 1),
                )
                for column, forged in mutations:
                    with self.subTest(column=column):
                        con.execute(
                            f"UPDATE usage_ledger SET {column}=? WHERE id=?",
                            (forged, original["id"]),
                        )
                        con.commit()
                        with self.assertRaisesRegex(AssertionError, "usage ledger"):
                            _receipt_from_database(
                                db_path, metadata, receipt["run"]["run_id"]
                            )
                        con.execute(
                            f"UPDATE usage_ledger SET {column}=? WHERE id=?",
                            (original[column], original["id"]),
                        )
                        con.commit()
            finally:
                con.close()

    def test_success_receipt_rejects_cross_account_panel_evidence(self):
        import sqlite3
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "cross-account.sqlite"
            metadata = _metadata("cross-account-approval")
            receipt = _offline_runner(
                db_path, "fixture-tikhub", "fixture-deepseek", metadata
            )
            con = sqlite3.connect(db_path)
            try:
                victim = con.execute(
                    "SELECT m.persona_version_id,p.source_account_id FROM study_panel_members m "
                    "JOIN study_panel_snapshots ps ON ps.id=m.panel_snapshot_id "
                    "JOIN personas p ON p.id=m.persona_id WHERE ps.study_run_id=? "
                    "ORDER BY m.id LIMIT 1",
                    (receipt["run"]["run_id"],),
                ).fetchone()
                foreign_evidence = con.execute(
                    "SELECT id FROM evidence_items WHERE attributed_source_account_id<>? "
                    "ORDER BY id LIMIT 1",
                    (victim[1],),
                ).fetchone()
                self.assertIsNotNone(foreign_evidence)
                con.execute(
                    "INSERT INTO persona_version_evidence("
                    "persona_version_id,evidence_id,evidence_role) VALUES(?,?,'interest')",
                    (victim[0], foreign_evidence[0]),
                )
                con.commit()
            finally:
                con.close()
            with self.assertRaisesRegex(AssertionError, "account-local"):
                _receipt_from_database(db_path, metadata, receipt["run"]["run_id"])

    def test_atomic_caps_duplicate_fingerprint_and_concurrency(self):
        import tempfile
        import threading
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / "caps.sqlite"
            _initialize_database(db_path)
            first_hash = _sha256_text("same")
            _consume_attempt(
                db_path,
                "search",
                first_hash,
                provider="tikhub",
                operation="search_posts",
                call_key="search:one",
            )
            with self.assertRaisesRegex(AssertionError, "duplicate"):
                _consume_attempt(
                    db_path,
                    "search",
                    first_hash,
                    provider="tikhub",
                    operation="search_posts",
                    call_key="search:one",
                )
            outcomes = []

            def consume(index):
                try:
                    _consume_attempt(
                        db_path,
                        "account",
                        _sha256_text(f"account-{index}"),
                        provider="tikhub",
                        operation="fetch_account",
                        call_key=f"account:{index}",
                    )
                    outcomes.append("ok")
                except AssertionError:
                    outcomes.append("blocked")

            threads = [threading.Thread(target=consume, args=(index,)) for index in range(10)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(outcomes.count("ok"), 5)
            self.assertEqual(outcomes.count("blocked"), 5)

    def test_gate_precedes_shared_runner_and_failure_lock_is_safe(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        with patch.dict(os.environ, {}, clear=True):
            with patch(__name__ + "._shared_smoke", side_effect=AssertionError("must not initialize")):
                with self.assertRaisesRegex(unittest.SkipTest, GATE_CLOSED):
                    run_real_smoke("closed")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            credentials = {"calls": 0}

            def keys():
                credentials["calls"] += 1
                return "fixture-tikhub", "fixture-deepseek"

            def fail(_db, _tik, _deep, _meta):
                _initialize_database(_db)
                _consume_attempt(
                    _db,
                    "search",
                    _sha256_text("guarded-before-failure"),
                    provider="tikhub",
                    operation="search_posts",
                    call_key="guarded:before-failure",
                )
                raise RuntimeError("synthetic failure with private content omitted")

            with self.assertRaises(RuntimeError):
                _shared_smoke("failed-approval", root, keys, fail)
            output = root / _approval_slug("failed-approval")
            failure = json.loads((output / "smoke-failure.json").read_text(encoding="utf-8"))
            self.assertEqual(failure["status"], "failed")
            self.assertEqual(failure["attempts"], {"search": 1})
            self.assertEqual(failure["ledger"]["ledger_attempts"], 0)
            self.assertEqual(failure["ledger"]["estimated_cost_microusd"], 0)
            self.assertNotIn("private content", _canonical_json(failure))
            self.assertNotIn("guarded:before-failure", _canonical_json(failure))
            with self.assertRaisesRegex(RuntimeError, "requires_new_approval"):
                _shared_smoke("failed-approval", root, keys, fail)
            self.assertEqual(credentials["calls"], 1)

    def test_cancelled_integration_run_starts_no_http(self):
        import tempfile
        from pathlib import Path
        import httpx

        with tempfile.TemporaryDirectory() as folder:
            provider = _OfflineProvider()
            db_path = Path(folder) / "cancel.sqlite"
            metadata = _metadata("cancel-approval")
            repo, run, worker, rednote_http, model_http = _prepare_formal_worker(
                db_path,
                "fixture-tikhub",
                "fixture-deepseek",
                httpx.Client(transport=httpx.MockTransport(provider.rednote)),
                httpx.Client(transport=httpx.MockTransport(provider.model)),
                metadata,
            )
            try:
                repo.request_cancel(1, run["id"], _Clock().now())
                self.assertEqual(worker.run_once(), "cancelled")
                self.assertEqual(repo.get_run_for_user(1, run["id"])["status"], "cancelled")
                self.assertEqual(provider.requests, [])
            finally:
                rednote_http.close()
                model_http.close()


class RealPipelineSmokeIntegrationTest(unittest.TestCase):
    def test_real_pipeline_smoke(self):
        approval_id = require_real_approval()
        receipt = run_real_smoke(approval_id)
        self.assertEqual(receipt["status"], "report_ready")
        self.assertEqual(receipt["run"]["execution_mode"], "integration")
        self.assertTrue(receipt["assets"]["identity_links_valid"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
