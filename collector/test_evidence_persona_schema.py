# -*- coding: utf-8 -*-
"""Migration 002 contract tests. Run with: python test_evidence_persona_schema.py"""

import os
import json
import re
import sqlite3
import tempfile
import unittest

from research.dto import AccountDTO, CommentDTO, PostDTO, ReplyDTO
from research.evidence import (
    AttributionError,
    EvidenceService,
    EvidenceValidationError,
    ObservationConflict,
    UntrustedSourceError,
    canonical_request_json,
    provider_cache_key,
    provider_request_hash,
)
from research.personas import InsufficientEvidence, PersonaService, PersonaValidationError
from research import schema as research_schema
from research.schema import apply_research_migrations


NOW = "2026-07-22T12:00:00.000000Z"
LATER = "2026-07-22T12:05:00Z"


def provider_payload(dto, operation):
    """Build a synthetic TikHub-shaped envelope that normalizes to ``dto``."""

    if operation == "fetch_account" and isinstance(dto, AccountDTO):
        return {
            "code": 200,
            "message": "synthetic success",
            "data": {
                "data": {
                    "user_id": dto.source_account_id,
                    "nickname": dto.nickname,
                    "desc": dto.bio_text,
                    "ip_location": dto.ip_location,
                    "followers": dto.follower_count,
                    "following_count": dto.following_count,
                    "liked_count": dto.likes_count,
                }
            },
        }

    if operation in ("fetch_post", "search_posts") and isinstance(dto, PostDTO):
        note = {
            "id": dto.source_post_id,
            "title": dto.title,
            "desc": dto.body_text,
            "topics": list(dto.tags),
            "published_at": dto.published_at,
            "user": {"user_id": dto.author_account_id, "nickname": "合成作者"},
        }
        if dto.internal_url is not None:
            note["url"] = dto.internal_url
        images = []
        for item in dto.provider_media_meta["items"]:
            media_item = {key: value for key, value in item.items() if key != "type"}
            if item["type"] == "image":
                images.append(media_item)
            else:
                note[item["type"]] = media_item
        if images:
            note["images_list"] = images
        if operation == "search_posts":
            return {
                "code": 200,
                "message": "synthetic success",
                "data": {
                    "search_id": "search-synthetic",
                    "search_session_id": "session-synthetic",
                    "has_more": False,
                    "data": {"items": [{"note": note}]},
                },
            }
        return {
            "code": 200,
            "message": "synthetic success",
            "data": {
                "data": [
                    {
                        "note_list": [note],
                        "user": {
                            "user_id": dto.author_account_id,
                            "nickname": "合成作者",
                            "desc": "合成作者简介",
                        },
                    }
                ]
            },
        }

    if operation == "fetch_comments" and isinstance(dto, (CommentDTO, ReplyDTO)):
        if isinstance(dto, CommentDTO):
            source_post_id = dto.source_post_id
            comment = {
                "id": dto.source_comment_id,
                "content": dto.text,
                "published_at": dto.published_at,
                "user": {
                    "user_id": dto.source_account_id,
                    "nickname": dto.author_nickname,
                },
                "sub_comments": [
                    {
                        "id": reply.source_reply_id,
                        "content": reply.text,
                        "published_at": reply.published_at,
                        "user": {
                            "user_id": reply.source_account_id,
                            "nickname": reply.author_nickname,
                        },
                    }
                    for reply in dto.replies
                ],
            }
        else:
            source_post_id = dto.source_post_id
            comment = {
                "id": dto.source_comment_id,
                "content": "合成父评论",
                "user": {
                    "user_id": "account-context",
                    "nickname": "合成父评论者",
                },
                "sub_comments": [
                    {
                        "id": dto.source_reply_id,
                        "content": dto.text,
                        "published_at": dto.published_at,
                        "user": {
                            "user_id": dto.source_account_id,
                            "nickname": dto.author_nickname,
                        },
                    }
                ],
            }
        return {
            "code": 200,
            "message": "synthetic success",
            "data": {
                "data": {
                    "comments": [comment],
                    "cursor": None,
                    "has_more": False,
                }
            },
        }

    raise ValueError("operation cannot produce the supplied DTO")


def default_operation(dto):
    if isinstance(dto, AccountDTO):
        return "fetch_account"
    if isinstance(dto, PostDTO):
        return "fetch_post"
    if isinstance(dto, (CommentDTO, ReplyDTO)):
        return "fetch_comments"
    raise TypeError("unsupported DTO")


def provider_request(dto, operation):
    if operation == "search_posts":
        return {"query": "合成查询", "cursor": None}
    if operation == "fetch_post":
        return {
            "post_id": dto.source_post_id,
            "note_kind": "video" if "video" in dto.media_types else "image",
        }
    if operation == "fetch_comments":
        return {"post_id": dto.source_post_id, "cursor": None}
    if operation == "fetch_account":
        return {"account_id": dto.source_account_id}
    return {"synthetic_operation": operation}


def create_base_connection(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute(
        "CREATE TABLE app_users("
        "id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,"
        "password_hash TEXT NOT NULL,is_verified INTEGER NOT NULL DEFAULT 0,"
        "created_at TEXT NOT NULL)"
    )
    con.execute(
        "INSERT INTO app_users(id,email,password_hash,is_verified,created_at) "
        "VALUES(1,'m2-schema@example.invalid','fixture',1,?)",
        (NOW,),
    )
    con.commit()
    return con


def table_names(con: sqlite3.Connection) -> set[str]:
    return {
        row[0]
        for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table','view')"
        ).fetchall()
    }


def migration_versions(con: sqlite3.Connection) -> list[int]:
    return [
        row[0]
        for row in con.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        ).fetchall()
    ]


def apply_test_migrations(con: sqlite3.Connection, migrations) -> None:
    """Apply an explicit migration prefix so the v2 contract stays isolated."""

    con.execute("BEGIN IMMEDIATE")
    try:
        con.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations("
            "version INTEGER PRIMARY KEY,name TEXT NOT NULL,applied_at TEXT NOT NULL)"
        )
        for version, name, statements in migrations:
            if con.execute(
                "SELECT 1 FROM schema_migrations WHERE version=?", (version,)
            ).fetchone():
                continue
            for statement in statements:
                con.execute(statement)
            con.execute(
                "INSERT INTO schema_migrations(version,name,applied_at) "
                "VALUES(?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'))",
                (version, name),
            )
    except Exception:
        con.rollback()
        raise
    else:
        con.commit()


MIGRATIONS_THROUGH_V2 = (
    (1, "research_persistence_core", research_schema._MIGRATION_001),
    (2, "research_evidence_personas", research_schema._MIGRATION_002),
)


class Migration002Tests(unittest.TestCase):
    def setUp(self) -> None:
        descriptor, self.db_path = tempfile.mkstemp(prefix="mp-m2-schema-", suffix=".db")
        os.close(descriptor)
        self.con = create_base_connection(self.db_path)

    def tearDown(self) -> None:
        self.con.close()
        for suffix in ("", "-wal", "-shm"):
            target = self.db_path + suffix
            if os.path.exists(target):
                os.remove(target)

    def test_migration_002_creates_complete_contract_without_personal_library(self):
        apply_test_migrations(self.con, MIGRATIONS_THROUGH_V2)

        expected = {
            "provider_cache",
            "source_snapshots",
            "study_source_observations",
            "evidence_items",
            "study_candidates",
            "personas",
            "persona_versions",
            "persona_version_evidence",
            "persona_search",
        }
        self.assertEqual(migration_versions(self.con), [1, 2])
        self.assertTrue(expected.issubset(table_names(self.con)))
        self.assertFalse(
            {
                "user_persona_library",
                "custom_personas",
                "persona_collections",
            }
            & table_names(self.con)
        )

        indexes = {
            row[0]
            for row in self.con.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL"
            ).fetchall()
        }
        self.assertTrue(
            {
                "idx_provider_cache_expires_at",
                "idx_source_snapshots_identity",
                "idx_source_snapshots_author",
                "idx_study_source_observations_run",
                "idx_evidence_items_account_type",
                "idx_study_candidates_run_status",
                "idx_personas_availability",
                "idx_persona_versions_persona",
                "idx_persona_version_evidence_evidence",
            }.issubset(indexes)
        )

        fts_sql = self.con.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='persona_search'"
        ).fetchone()[0]
        self.assertIn("tokenize='trigram'", fts_sql)

        triggers = {
            row[0]
            for row in self.con.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger'"
            ).fetchall()
        }
        self.assertEqual(
            triggers,
            {
                "source_snapshots_no_update",
                "provider_cache_no_update",
                "provider_cache_rejects_secret_keys",
                "evidence_items_no_update",
                "evidence_items_no_delete",
                "evidence_items_require_valid_attribution",
                "persona_versions_no_update",
                "persona_versions_no_delete",
                "persona_version_evidence_no_update",
                "persona_version_evidence_no_delete",
                "personas_identity_no_update",
                "persona_versions_fts_insert",
                "source_snapshots_require_trusted_call",
                "study_source_observations_require_fresh_call",
                "study_source_observations_no_update",
            },
        )

    def test_migration_is_reentrant_and_upgrades_a_version_1_database(self):
        apply_test_migrations(self.con, MIGRATIONS_THROUGH_V2[:1])
        apply_test_migrations(self.con, MIGRATIONS_THROUGH_V2)
        apply_test_migrations(self.con, MIGRATIONS_THROUGH_V2)
        self.assertEqual(migration_versions(self.con), [1, 2])
        self.assertIn("source_snapshots", table_names(self.con))

    def test_migration_002_failure_rolls_back_every_version_2_object(self):
        apply_test_migrations(self.con, MIGRATIONS_THROUGH_V2[:1])
        version_1_tables = table_names(self.con)
        failing_migrations = (
            MIGRATIONS_THROUGH_V2[0],
            (
                2,
                "research_evidence_personas",
                (
                "CREATE TABLE partial_v2(id TEXT PRIMARY KEY)",
                "CREATE TABL invalid_sql",
                ),
            ),
        )
        with self.assertRaises(sqlite3.OperationalError):
            apply_test_migrations(self.con, failing_migrations)
        self.assertEqual(migration_versions(self.con), [1])
        self.assertEqual(table_names(self.con), version_1_tables)

    def test_provider_cache_enforces_json_ttl_and_exact_utf8_byte_count(self):
        apply_research_migrations(self.con)
        request_json = '{"cursor":null,"query":"synthetic"}'
        response_json = '{"text":"\u4e2d"}'
        valid = (
            "cache-1",
            "tikhub",
            "search_posts",
            request_json,
            response_json,
            NOW,
            "2026-07-22T12:05:00.000000Z",
            len(response_json.encode("utf-8")),
        )
        self.con.execute(
            "INSERT INTO provider_cache("
            "cache_key,provider,operation,request_json,response_json,fetched_at,"
            "expires_at,byte_count) VALUES(?,?,?,?,?,?,?,?)",
            valid,
        )

        invalid_rows = [
            (*valid[:4], "not-json", *valid[5:7], len("not-json")),
            (*valid[:6], NOW, valid[7]),
            (*valid[:7], valid[7] - 1),
        ]
        for index, row in enumerate(invalid_rows, start=2):
            row = (f"cache-{index}", *row[1:])
            with self.assertRaises(sqlite3.IntegrityError):
                self.con.execute(
                    "INSERT INTO provider_cache("
                    "cache_key,provider,operation,request_json,response_json,fetched_at,"
                    "expires_at,byte_count) VALUES(?,?,?,?,?,?,?,?)",
                    row,
                )

        for invalid_request in ("not-json", "[]", "null"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.con.execute(
                    "INSERT INTO provider_cache("
                    "cache_key,provider,operation,request_json,response_json,fetched_at,"
                    "expires_at,byte_count) VALUES(?,?,?,?,?,?,?,2)",
                    (
                        f"cache-request-{invalid_request}",
                        "tikhub",
                        "search_posts",
                        invalid_request,
                        "{}",
                        NOW,
                        "2026-07-22T13:00:00Z",
                    ),
                )
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute(
                "INSERT INTO provider_cache("
                "cache_key,provider,operation,response_json,fetched_at,expires_at,byte_count) "
                "VALUES('cache-missing-request','tikhub','search_posts','{}',?,?,2)",
                (NOW, "2026-07-22T13:00:00Z"),
            )

        offset_json = '{"offset":true}'
        self.con.execute(
            "INSERT INTO provider_cache("
            "cache_key,provider,operation,request_json,response_json,fetched_at,"
            "expires_at,byte_count) "
            "VALUES('cache-offset','tikhub','search_posts',?,?,?, ?,?)",
            (
                request_json,
                offset_json,
                "2026-07-22T12:00:00+08:00",
                "2026-07-22T05:00:00Z",
                len(offset_json.encode("utf-8")),
            ),
        )

        bad_time_rows = [
            ("cache-bad-fetched", "not-time", "2026-07-22T13:00:00Z"),
            ("cache-bad-expires", NOW, "not-time"),
            (
                "cache-offset-reversed",
                "2026-07-22T12:00:00Z",
                "2026-07-22T13:00:00+08:00",
            ),
        ]
        for cache_key, fetched_at, expires_at in bad_time_rows:
            with self.assertRaises(sqlite3.IntegrityError):
                self.con.execute(
                    "INSERT INTO provider_cache("
                    "cache_key,provider,operation,request_json,response_json,fetched_at,"
                    "expires_at,byte_count) "
                    "VALUES(?, 'tikhub','search_posts',?,'{}',?,?,2)",
                    (cache_key, request_json, fetched_at, expires_at),
                )

        nan_json = '{"value":NaN}'
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute(
                "INSERT INTO provider_cache("
                "cache_key,provider,operation,request_json,response_json,fetched_at,"
                "expires_at,byte_count) "
                "VALUES('cache-nan','tikhub','search_posts',?,?,?, ?,?)",
                (
                    request_json,
                    nan_json,
                    NOW,
                    "2026-07-22T13:00:00Z",
                    len(nan_json.encode("utf-8")),
                ),
            )

    def test_provider_cache_rejects_nested_secret_keys_without_overmatching(self):
        apply_research_migrations(self.con)
        response_json = "{}"
        expires_at = "2026-07-22T13:00:00Z"
        allowed_request = canonical_request_json(
            {"query": "synthetic", "options": {"max_tokens": 256}}
        )
        self.con.execute(
            "INSERT INTO provider_cache("
            "cache_key,provider,operation,request_json,response_json,fetched_at,"
            "expires_at,byte_count) VALUES('cache-allowed-request','tikhub',"
            "'search_posts',?,?,?,?,2)",
            (allowed_request, response_json, NOW, expires_at),
        )

        sentinel = "database-secret-value-must-not-be-echoed"
        denied_keys = (
            "authorization",
            "api_key",
            "access_token",
            "refresh_token",
            "cookie",
            "cookies",
            "headers",
            "password",
            "secret",
            "bearer",
            "tikhub_key",
            "deepseek_key",
        )
        for index, key in enumerate(denied_keys):
            request_json = json.dumps(
                {"query": "synthetic", "nested": [{key.upper(): sentinel}]},
                sort_keys=True,
                separators=(",", ":"),
            )
            with self.subTest(key=key):
                with self.assertRaises(sqlite3.IntegrityError) as caught:
                    self.con.execute(
                        "INSERT INTO provider_cache("
                        "cache_key,provider,operation,request_json,response_json,"
                        "fetched_at,expires_at,byte_count) VALUES(?, 'tikhub',"
                        "'search_posts',?,?,?,?,2)",
                        (
                            f"cache-secret-{index}",
                            request_json,
                            response_json,
                            NOW,
                            expires_at,
                        ),
                    )
                self.assertNotIn(sentinel, str(caught.exception))


class EvidencePersonaServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        descriptor, self.db_path = tempfile.mkstemp(prefix="mp-m2-evidence-", suffix=".db")
        os.close(descriptor)
        con = create_base_connection(self.db_path)
        try:
            apply_research_migrations(con)
            for suffix in ("1", "2"):
                fetched_at = NOW if suffix == "1" else LATER
                source_dto = self.account(fetched_at=fetched_at)
                started_at = (
                    "2026-07-22T11:59:00.000000Z"
                    if suffix == "1"
                    else "2026-07-22T12:04:00.000000Z"
                )
                response = provider_payload(source_dto, "fetch_account")
                response_json = json.dumps(
                    response,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                request = provider_request(source_dto, "fetch_account")
                request_json = canonical_request_json(request)
                cache_key = provider_cache_key(
                    "tikhub", "fetch_account", request, response
                )
                con.execute(
                    "INSERT INTO study_drafts("
                    "id,user_id,status,query,plan_json,created_at,updated_at) "
                    "VALUES(?,1,'confirmed','fixture','{}',?,?)",
                    (f"draft-{suffix}", NOW, NOW),
                )
                con.execute(
                    "INSERT INTO study_runs("
                    "id,user_id,draft_id,idempotency_key,status,current_step,plan_json,"
                    "config_version,execution_mode,created_at,updated_at) "
                    "VALUES(?,1,?,?,'collecting','collecting','{}','fixture-v1','production',?,?)",
                    (f"run-{suffix}", f"draft-{suffix}", f"run-key-{suffix}", NOW, NOW),
                )
                con.execute(
                    "INSERT OR IGNORE INTO provider_cache("
                    "cache_key,provider,operation,request_json,response_json,fetched_at,"
                    "expires_at,byte_count) "
                    "VALUES(?, 'tikhub','fetch_account',?,?,?,?,?)",
                    (
                        cache_key,
                        request_json,
                        response_json,
                        fetched_at,
                        "2026-07-22T13:00:00.000000Z",
                        len(response_json.encode("utf-8")),
                    ),
                )
                con.execute(
                    "INSERT INTO provider_calls("
                    "id,study_run_id,idempotency_key,stage,provider,operation,request_hash,status,"
                    "attempt_count,response_ref_type,response_ref_id,started_at,completed_at) "
                    "VALUES(?,?,?,'collecting','tikhub','fetch_account',?,'succeeded',1,"
                    "'provider_cache',?,?,?)",
                    (
                        f"call-{suffix}",
                        f"run-{suffix}",
                        f"call-key-{suffix}",
                        provider_request_hash(request),
                        cache_key,
                        started_at,
                        fetched_at,
                    ),
                )
            con.commit()
        finally:
            con.close()
        self.evidence = EvidenceService(self.db_path)
        self.personas = PersonaService(self.db_path)

    def tearDown(self) -> None:
        for suffix in ("", "-wal", "-shm"):
            target = self.db_path + suffix
            if os.path.exists(target):
                os.remove(target)

    @staticmethod
    def account(account_id="account-a", fetched_at=NOW, **changes):
        values = {
            "source_platform": "rednote",
            "source_account_id": account_id,
            "nickname": f"fixture-{account_id}",
            "bio_text": "喜欢新能源汽车和周末露营",
            "ip_location": "测试地区",
            "follower_count": 17,
            "following_count": 5,
            "likes_count": 42,
            "fetched_at": fetched_at,
        }
        values.update(changes)
        return AccountDTO(**values)

    @staticmethod
    def post(account_id="account-a", post_id="post-a", fetched_at=NOW, **changes):
        values = {
            "source_platform": "rednote",
            "source_post_id": post_id,
            "author_account_id": account_id,
            "title": "合成标题",
            "body_text": "这是账号本人发布的合成正文",
            "tags": ("合成标签",),
            "published_at": "2026-07-20T08:00:00Z",
            "fetched_at": fetched_at,
            "media_types": ("image",),
            "media_count": 1,
            "provider_media_meta": {
                "count": 1,
                "items": [{"type": "image", "width": 800, "height": 600}],
            },
            "internal_url": "https://internal.invalid/post-a",
        }
        values.update(changes)
        return PostDTO(**values)

    @staticmethod
    def comment(account_id="account-a", comment_id="comment-a", post_id="post-context", **changes):
        values = {
            "source_platform": "rednote",
            "source_comment_id": comment_id,
            "source_post_id": post_id,
            "source_account_id": account_id,
            "author_nickname": "合成评论者",
            "text": "这是账号本人发表的合成评论",
            "published_at": "2026-07-20T09:00:00Z",
            "fetched_at": NOW,
            "replies": (),
        }
        values.update(changes)
        return CommentDTO(**values)

    @staticmethod
    def reply(account_id="account-a", reply_id="reply-a", **changes):
        values = {
            "source_platform": "rednote",
            "source_reply_id": reply_id,
            "source_comment_id": "comment-context",
            "source_post_id": "post-context",
            "source_account_id": account_id,
            "author_nickname": "合成回复者",
            "text": "这是账号本人发表的另一条合成回复",
            "published_at": "2026-07-20T10:00:00Z",
            "fetched_at": NOW,
        }
        values.update(changes)
        return ReplyDTO(**values)

    def rows(self, sql, parameters=()):
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        try:
            return [dict(row) for row in con.execute(sql, parameters).fetchall()]
        finally:
            con.close()

    def seed_call(
        self,
        suffix,
        *,
        mode="production",
        provider="tikhub",
        status="succeeded",
        operation="fetch_account",
    ):
        con = sqlite3.connect(self.db_path)
        try:
            con.execute("PRAGMA foreign_keys=ON")
            con.execute(
                "INSERT INTO study_drafts("
                "id,user_id,status,query,plan_json,created_at,updated_at) "
                "VALUES(?,1,'confirmed','fixture','{}',?,?)",
                (f"draft-{suffix}", NOW, NOW),
            )
            con.execute(
                "INSERT INTO study_runs("
                "id,user_id,draft_id,idempotency_key,status,current_step,plan_json,"
                "config_version,execution_mode,created_at,updated_at) "
                "VALUES(?,1,?,?,'collecting','collecting','{}','fixture-v1',?,?,?)",
                (
                    f"run-{suffix}",
                    f"draft-{suffix}",
                    f"run-key-{suffix}",
                    mode,
                    NOW,
                    NOW,
                ),
            )
            source_dto = self.account(f"account-{suffix}")
            response = provider_payload(source_dto, "fetch_account")
            response_json = json.dumps(
                response,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            request = provider_request(source_dto, operation)
            request_json = canonical_request_json(request)
            cache_key = provider_cache_key(provider, operation, request, response)
            con.execute(
                "INSERT OR IGNORE INTO provider_cache("
                "cache_key,provider,operation,request_json,response_json,fetched_at,"
                "expires_at,byte_count) VALUES(?,?,?,?,?,?,?,?)",
                (
                    cache_key,
                    provider,
                    operation,
                    request_json,
                    response_json,
                    NOW,
                    "2026-07-22T13:00:00.000000Z",
                    len(response_json.encode("utf-8")),
                ),
            )
            con.execute(
                "INSERT INTO provider_calls("
                "id,study_run_id,idempotency_key,stage,provider,operation,request_hash,status,"
                "attempt_count,response_ref_type,response_ref_id,started_at,completed_at) "
                "VALUES(?,?,?,'collecting',?,?, ?,?,1,'provider_cache',?,?,?)",
                (
                    f"call-{suffix}",
                    f"run-{suffix}",
                    f"call-key-{suffix}",
                    provider,
                    operation,
                    provider_request_hash(request),
                    status,
                    cache_key,
                    "2026-07-22T11:59:00.000000Z",
                    NOW,
                ),
            )
            con.commit()
        finally:
            con.close()
        return f"call-{suffix}"

    def seed_dto_call(self, suffix, dto, *, run_id="run-1", operation=None):
        operation = default_operation(dto) if operation is None else operation
        payload = provider_payload(dto, operation)
        response_json = json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        request = provider_request(dto, operation)
        request_json = canonical_request_json(request)
        cache_key = provider_cache_key("tikhub", operation, request, payload)
        call_id = f"call-dto-{suffix}"
        con = sqlite3.connect(self.db_path)
        try:
            con.execute("PRAGMA foreign_keys=ON")
            con.execute(
                "INSERT OR IGNORE INTO provider_cache("
                "cache_key,provider,operation,request_json,response_json,fetched_at,"
                "expires_at,byte_count) VALUES(?,'tikhub',?,?,?,?,?,?)",
                (
                    cache_key,
                    operation,
                    request_json,
                    response_json,
                    dto.fetched_at,
                    "2026-07-22T13:00:00Z",
                    len(response_json.encode("utf-8")),
                ),
            )
            con.execute(
                "INSERT INTO provider_calls("
                "id,study_run_id,idempotency_key,stage,provider,operation,request_hash,status,"
                "attempt_count,response_ref_type,response_ref_id,started_at,completed_at) "
                "VALUES(?,?,?,'collecting','tikhub',?,?,'succeeded',1,"
                "'provider_cache',?,'2026-07-22T00:00:00Z',?)",
                (
                    call_id,
                    run_id,
                    f"call-key-dto-{suffix}",
                    operation,
                    provider_request_hash(request),
                    cache_key,
                    dto.fetched_at,
                ),
            )
            con.commit()
        finally:
            con.close()
        return call_id

    def store(self, dto, suffix, *, run_id="run-1", operation=None):
        call_id = self.seed_dto_call(
            suffix, dto, run_id=run_id, operation=operation
        )
        return self.evidence.store_snapshot(dto, call_id)

    def test_candidate_evidence_loader_restores_exact_attributable_context(self):
        post = self.post(
            account_id="account-context",
            post_id="post-packet-context",
            body_text="对应帖子原文",
        )
        comment = self.comment(
            account_id="account-a",
            comment_id="comment-packet-expression",
            post_id=post.source_post_id,
            text="本人评论表达",
        )
        post_snapshot = self.store(post, "packet-context")
        comment_snapshot = self.store(comment, "packet-expression")
        expression_id = self.evidence.create_person_expression(
            "account-a",
            comment_snapshot,
            comment.text,
            post_snapshot,
        )

        restored = self.evidence.load_candidate_evidence_texts(
            "account-a",
            {expression_id: (post_snapshot,)},
        )

        self.assertEqual(
            restored,
            {
                expression_id: "本人评论表达",
                post_snapshot: "对应帖子原文",
            },
        )

    def test_fetch_post_request_binds_the_app_v2_note_kind(self):
        post = self.post(post_id="post-app-v2-kind")
        call_id = self.seed_dto_call("app-v2-kind", post)

        snapshot_id = self.evidence.store_snapshot(post, call_id)

        self.assertTrue(snapshot_id.startswith("src_"))
        request = self.rows(
            "SELECT cache.request_json FROM provider_calls pc "
            "JOIN provider_cache cache ON cache.cache_key=pc.response_ref_id "
            "WHERE pc.id=?",
            (call_id,),
        )[0]["request_json"]
        self.assertEqual(json.loads(request)["note_kind"], "image")

    def test_fast_provider_call_preserves_fractional_fetched_at(self):
        fetched_at = "2026-07-22T12:00:00.996777Z"
        comment = self.comment(
            comment_id="comment-fast-call",
            fetched_at=fetched_at,
        )
        call_id = self.seed_dto_call("fast-call", comment)
        con = sqlite3.connect(self.db_path)
        try:
            con.execute(
                "UPDATE provider_calls SET started_at=?,completed_at=? WHERE id=?",
                ("2026-07-22T12:00:00.018333Z", fetched_at, call_id),
            )
            con.commit()
        finally:
            con.close()

        snapshot_id = self.evidence.store_snapshot(comment, call_id)

        self.assertTrue(snapshot_id.startswith("src_"))
        self.assertEqual(comment.fetched_at, fetched_at)
        self.assertEqual(
            self.rows(
                "SELECT fetched_at FROM source_snapshots WHERE id=?",
                (snapshot_id,),
            )[0]["fetched_at"],
            fetched_at,
        )

    def test_formal_sources_require_a_successful_trusted_tikhub_call(self):
        cases = [
            ("fixture-mode", {"mode": "fixture"}),
            ("wrong-provider", {"provider": "other"}),
            ("failed-call", {"status": "technical_failure"}),
            ("wrong-operation", {"operation": "unrelated"}),
        ]
        for suffix, overrides in cases:
            call_id = self.seed_call(suffix, **overrides)
            with self.assertRaises(UntrustedSourceError) as caught:
                self.evidence.store_snapshot(
                    self.account(f"account-{suffix}"), call_id
                )
            self.assertEqual(caught.exception.code, "untrusted_source")

            con = sqlite3.connect(self.db_path)
            try:
                con.execute("PRAGMA foreign_keys=ON")
                with self.assertRaises(sqlite3.IntegrityError):
                    con.execute(
                        "INSERT INTO source_snapshots("
                        "id,source_platform,source_type,source_object_id,"
                        "author_source_account_id,structured_json,content_hash,fetched_at,"
                        "provider_call_id) VALUES(?, 'rednote','account',?,?, '{}',?,?,?)",
                        (
                            f"src-{suffix}",
                            f"account-{suffix}",
                            f"account-{suffix}",
                            "0" * 64,
                            NOW,
                            call_id,
                        ),
                    )
            finally:
                con.close()

        con = sqlite3.connect(self.db_path)
        try:
            con.execute("PRAGMA foreign_keys=ON")
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "INSERT INTO source_snapshots("
                    "id,source_platform,source_type,source_object_id,"
                    "author_source_account_id,structured_json,content_hash,fetched_at,"
                    "provider_call_id) VALUES("
                    "'src-wrong-platform','other','account','a','a','{}',? ,?,'call-1')",
                    ("0" * 64, NOW),
                )
            for origin in ("mock", "dev_seed", "custom"):
                with self.assertRaises(sqlite3.IntegrityError):
                    con.execute(
                        "INSERT INTO personas("
                        "id,persona_type,source_platform,source_account_id,source_origin,"
                        "availability_status,created_at,updated_at) "
                        "VALUES(?, 'real','rednote',?,?, 'active',?,?)",
                        (f"per-{origin}", f"account-{origin}", origin, NOW, NOW),
                    )
        finally:
            con.close()

        integration_call = self.seed_call(
            "integration-live-contract", mode="integration"
        )
        integration_account = self.account("account-integration-live-contract")
        integration_snapshot = self.evidence.store_snapshot(
            integration_account, integration_call
        )
        integration_observation = self.evidence.record_observation(
            "run-integration-live-contract",
            integration_snapshot,
            "d-integration",
            NOW,
            integration_call,
        )
        self.assertTrue(integration_snapshot.startswith("src_"))
        self.assertTrue(integration_observation.startswith("obs_"))

    def test_cache_response_and_request_hash_bind_the_exact_normalized_dto(self):
        account = self.account("account-bound")
        account_call = self.seed_dto_call("bound-account", account)
        account_snapshot = self.evidence.store_snapshot(account, account_call)
        self.assertTrue(account_snapshot.startswith("src_"))

        mismatched_account = self.account(
            "account-other", nickname="另一个合成账号"
        )
        with self.assertRaises(UntrustedSourceError):
            self.evidence.store_snapshot(mismatched_account, account_call)

        search_post = self.post(post_id="post-search-bound")
        search_call = self.seed_dto_call(
            "bound-search", search_post, operation="search_posts"
        )
        search_snapshot = self.evidence.store_snapshot(search_post, search_call)
        self.assertTrue(search_snapshot.startswith("src_"))
        with self.assertRaises(UntrustedSourceError):
            self.evidence.store_snapshot(account, search_call)

        original_comment = self.comment(
            comment_id="comment-parent-bound", post_id="post-context"
        )
        comment_call = self.seed_dto_call("bound-comment", original_comment)
        tampered_parent = self.comment(
            comment_id=original_comment.source_comment_id,
            post_id="post-tampered",
            text=original_comment.text,
        )
        with self.assertRaises(UntrustedSourceError):
            self.evidence.store_snapshot(tampered_parent, comment_call)

        hash_account = self.account("account-hash")
        hash_call = self.seed_dto_call("bound-hash", hash_account)
        con = sqlite3.connect(self.db_path)
        try:
            con.execute(
                "UPDATE provider_calls SET request_hash=? WHERE id=?",
                ("f" * 64, hash_call),
            )
            con.commit()
        finally:
            con.close()
        with self.assertRaises(UntrustedSourceError):
            self.evidence.store_snapshot(hash_account, hash_call)

    def test_canonical_request_rejects_nested_secret_keys_without_overmatching(self):
        allowed = canonical_request_json(
            {
                "query": "synthetic",
                "options": {"max_tokens": 256, "secretary_mode": False},
            }
        )
        self.assertIn('"max_tokens":256', allowed)
        sentinel = "credential-value-must-not-be-echoed"
        denied_keys = (
            "authorization",
            "api_key",
            "access_token",
            "refresh_token",
            "cookie",
            "cookies",
            "headers",
            "password",
            "secret",
            "bearer",
            "tikhub_key",
            "deepseek_key",
        )
        for key in denied_keys:
            with self.subTest(key=key):
                with self.assertRaises(EvidenceValidationError) as caught:
                    canonical_request_json(
                        {"query": "synthetic", "nested": [{key.upper(): sentinel}]}
                    )
                self.assertNotIn(sentinel, str(caught.exception))

    def test_provider_cache_is_immutable_but_deletable_for_retention(self):
        account = self.account("account-cache-immutable")
        call_id = self.seed_dto_call("cache-immutable", account)
        cache_key = self.rows(
            "SELECT response_ref_id FROM provider_calls WHERE id=?",
            (call_id,),
        )[0]["response_ref_id"]

        con = sqlite3.connect(self.db_path)
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "UPDATE provider_cache SET expires_at=? WHERE cache_key=?",
                    ("2026-07-22T14:00:00Z", cache_key),
                )
            con.rollback()
            con.execute("DELETE FROM provider_cache WHERE cache_key=?", (cache_key,))
            con.commit()
        finally:
            con.close()

        self.assertEqual(
            self.rows("SELECT cache_key FROM provider_cache WHERE cache_key=?", (cache_key,)),
            [],
        )

    def test_deleted_cache_key_rejects_different_response_but_accepts_same_content(self):
        account = self.account("account-cache-rebuild")
        call_id = self.seed_dto_call("cache-rebuild", account)
        cache = self.rows(
            "SELECT cache.* FROM provider_calls pc JOIN provider_cache cache "
            "ON cache.cache_key=pc.response_ref_id WHERE pc.id=?",
            (call_id,),
        )[0]
        changed_response = json.loads(cache["response_json"])
        changed_response["replacement_marker"] = "different-raw-response"
        changed_json = json.dumps(
            changed_response,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )

        def rebuild(response_json):
            con = sqlite3.connect(self.db_path)
            try:
                con.execute("DELETE FROM provider_cache WHERE cache_key=?", (cache["cache_key"],))
                con.execute(
                    "INSERT INTO provider_cache("
                    "cache_key,provider,operation,request_json,response_json,fetched_at,"
                    "expires_at,byte_count) VALUES(?,?,?,?,?,?,?,?)",
                    (
                        cache["cache_key"],
                        cache["provider"],
                        cache["operation"],
                        cache["request_json"],
                        response_json,
                        cache["fetched_at"],
                        cache["expires_at"],
                        len(response_json.encode("utf-8")),
                    ),
                )
                con.commit()
            finally:
                con.close()

        rebuild(changed_json)
        with self.assertRaises(UntrustedSourceError):
            self.evidence.store_snapshot(account, call_id)

        rebuild(cache["response_json"])
        snapshot_id = self.evidence.store_snapshot(account, call_id)
        self.assertTrue(snapshot_id.startswith("src_"))

    def test_snapshot_versioning_is_canonical_idempotent_and_immutable(self):
        account_v1 = self.account()
        first_id = self.store(account_v1, "snapshot-account-v1")
        retry_id = self.store(
            self.account(fetched_at=LATER),
            "snapshot-account-retry",
            run_id="run-2",
        )
        changed_id = self.store(
            self.account(fetched_at=LATER, bio_text="新的真实公开简介"),
            "snapshot-account-v2",
            run_id="run-2",
        )
        self.assertEqual(retry_id, first_id)
        self.assertNotEqual(changed_id, first_id)

        rows = self.rows(
            "SELECT id,structured_json,content_hash,fetched_at FROM source_snapshots "
            "WHERE source_type='account' ORDER BY rowid"
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(json.loads(rows[0]["structured_json"])["bio_text"], account_v1.bio_text)
        self.assertNotIn("fetched_at", json.loads(rows[0]["structured_json"]))
        self.assertEqual(len(rows[0]["content_hash"]), 64)
        self.assertEqual(rows[0]["fetched_at"], "2026-07-22T12:00:00Z")

        con = sqlite3.connect(self.db_path)
        try:
            con.execute("PRAGMA foreign_keys=ON")
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "UPDATE source_snapshots SET content_text='tampered' WHERE id=?",
                    (first_id,),
                )
        finally:
            con.close()

    def test_snapshot_keeps_only_safe_structured_media_and_internal_direct_url(self):
        snapshot_id = self.store(self.post(), "safe-post")
        row = self.rows(
            "SELECT structured_json,internal_url FROM source_snapshots WHERE id=?",
            (snapshot_id,),
        )[0]
        structured = json.loads(row["structured_json"])
        self.assertEqual(row["internal_url"], "https://internal.invalid/post-a")
        self.assertNotIn("internal_url", structured)
        self.assertEqual(structured["provider_media_meta"]["items"][0]["width"], 800)
        encoded = row["structured_json"].lower()
        for forbidden in ("http://", "https://", "ocr", "transcript", "subtitle", "bytes"):
            self.assertNotIn(forbidden, encoded)

    def test_unadopted_snapshot_can_be_deleted_only_after_short_lived_references(self):
        disposable_account = self.account("account-disposable")
        disposable_call = self.seed_dto_call(
            "disposable-account", disposable_account
        )
        disposable_snapshot = self.evidence.store_snapshot(
            disposable_account, disposable_call
        )
        self.evidence.record_observation(
            "run-1", disposable_snapshot, "d-disposable", NOW, disposable_call
        )
        con = sqlite3.connect(self.db_path)
        try:
            con.execute("PRAGMA foreign_keys=ON")
            con.execute(
                "INSERT INTO study_candidates("
                "id,study_run_id,source_platform,source_account_id,account_snapshot_id,"
                "filter_status,audit_json,expires_at) "
                "VALUES('candidate-disposable','run-1','rednote','account-disposable',?,"
                "'rejected','{}','2026-07-23T12:00:00Z')",
                (disposable_snapshot,),
            )
            con.commit()
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "DELETE FROM source_snapshots WHERE id=?", (disposable_snapshot,)
                )
            con.rollback()

            con.execute(
                "DELETE FROM study_source_observations WHERE source_snapshot_id=?",
                (disposable_snapshot,),
            )
            con.commit()
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "DELETE FROM source_snapshots WHERE id=?", (disposable_snapshot,)
                )
            con.rollback()
            con.execute(
                "DELETE FROM study_candidates WHERE account_snapshot_id=?",
                (disposable_snapshot,),
            )
            con.execute(
                "DELETE FROM source_snapshots WHERE id=?", (disposable_snapshot,)
            )
            con.commit()
            self.assertEqual(
                self.rows("SELECT id FROM source_snapshots WHERE id=?", (disposable_snapshot,)),
                [],
            )
        finally:
            con.close()

        permanent_post = self.post(
            account_id="account-a", post_id="post-permanent", media_types=(),
            media_count=0, provider_media_meta={"count": 0, "items": []},
            internal_url=None,
        )
        permanent_snapshot = self.store(permanent_post, "permanent-post")
        self.evidence.create_person_expression(
            "account-a", permanent_snapshot, permanent_post.body_text, None
        )
        con = sqlite3.connect(self.db_path)
        try:
            con.execute("PRAGMA foreign_keys=ON")
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "DELETE FROM source_snapshots WHERE id=?", (permanent_snapshot,)
                )
        finally:
            con.close()

    def test_observation_is_fresh_per_run_snapshot_direction(self):
        snapshot_id = self.evidence.store_snapshot(self.account(), "call-1")
        shared_cache_refs = self.rows(
            "SELECT response_ref_id FROM provider_calls WHERE id IN ('call-1','call-2') "
            "ORDER BY id"
        )
        self.assertEqual(
            shared_cache_refs[0]["response_ref_id"],
            shared_cache_refs[1]["response_ref_id"],
        )
        first = self.evidence.record_observation(
            "run-1", snapshot_id, "d01", NOW, "call-1"
        )
        retry = self.evidence.record_observation(
            "run-1", snapshot_id, "d01", NOW, "call-1"
        )
        other_direction = self.evidence.record_observation(
            "run-1", snapshot_id, "d02", NOW, "call-1"
        )
        other_run = self.evidence.record_observation(
            "run-2", snapshot_id, "d01", LATER, "call-2"
        )
        self.assertEqual(retry, first)
        self.assertNotEqual(other_direction, first)
        self.assertNotEqual(other_run, first)
        with self.assertRaises(ObservationConflict):
            self.evidence.record_observation(
                "run-1", snapshot_id, "d01", LATER, "call-2"
            )
        with self.assertRaises(UntrustedSourceError):
            self.evidence.record_observation(
                "run-2", snapshot_id, "d03", NOW, "call-1"
            )

        unrelated_account_call = self.seed_dto_call(
            "observation-unrelated-account",
            self.account("account-unrelated", fetched_at=LATER),
            run_id="run-2",
        )
        with self.assertRaises(UntrustedSourceError):
            self.evidence.record_observation(
                "run-2",
                snapshot_id,
                "d-unrelated-account",
                LATER,
                unrelated_account_call,
            )

        unrelated_post_call = self.seed_dto_call(
            "observation-unrelated-post",
            self.post(post_id="post-unrelated", fetched_at=LATER),
            run_id="run-2",
        )
        with self.assertRaises(UntrustedSourceError):
            self.evidence.record_observation(
                "run-2",
                snapshot_id,
                "d-unrelated-post",
                LATER,
                unrelated_post_call,
            )
        observations = self.rows(
            "SELECT study_run_id,direction_id,fetched_at,provider_call_id "
            "FROM study_source_observations "
            "ORDER BY rowid"
        )
        self.assertEqual(len(observations), 3)
        self.assertEqual(observations[0]["fetched_at"], "2026-07-22T12:00:00Z")
        self.assertEqual(observations[2]["fetched_at"], "2026-07-22T12:05:00Z")
        self.assertEqual(observations[0]["provider_call_id"], "call-1")
        self.assertEqual(observations[2]["provider_call_id"], "call-2")

        for suffix, overrides in (
            ("obs-fixture", {"mode": "fixture"}),
            ("obs-provider", {"provider": "other"}),
            ("obs-failed", {"status": "technical_failure"}),
            ("obs-operation", {"operation": "unrelated"}),
        ):
            call_id = self.seed_call(suffix, **overrides)
            with self.assertRaises(UntrustedSourceError):
                self.evidence.record_observation(
                    f"run-{suffix}", snapshot_id, "d01", NOW, call_id
                )

        con = sqlite3.connect(self.db_path)
        try:
            con.execute("PRAGMA foreign_keys=ON")
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "INSERT INTO study_source_observations("
                    "id,study_run_id,source_snapshot_id,direction_id,fetched_at,provider_call_id) "
                    "VALUES('obs-bypass','run-1',?,'d03',?,'call-2')",
                    (snapshot_id, LATER),
                )

            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "UPDATE study_source_observations SET direction_id='tampered' "
                    "WHERE id=?",
                    (first,),
                )
            con.rollback()
            con.execute(
                "DELETE FROM study_source_observations WHERE id=?",
                (first,),
            )
            con.commit()
        finally:
            con.close()

        self.assertEqual(
            self.rows(
                "SELECT id FROM study_source_observations WHERE id=?",
                (first,),
            ),
            [],
        )

    def test_expression_attribution_comes_only_from_the_authored_source(self):
        context_id = self.store(
            self.post(account_id="account-context", post_id="post-context"),
            "attribution-context",
        )
        comment = self.comment(account_id="account-a")
        comment_id = self.store(comment, "attribution-comment")
        evidence_id = self.evidence.create_person_expression(
            "account-a", comment_id, comment.text, context_id
        )
        row = self.rows("SELECT * FROM evidence_items WHERE id=?", (evidence_id,))[0]
        self.assertEqual(row["attributed_source_account_id"], "account-a")
        self.assertEqual(row["source_snapshot_id"], comment_id)
        self.assertEqual(row["context_snapshot_id"], context_id)

        with self.assertRaises(AttributionError):
            self.evidence.create_person_expression(
                "account-context", comment_id, comment.text, context_id
            )
        with self.assertRaises(EvidenceValidationError):
            self.evidence.create_person_expression(
                "account-a", comment_id, "模型模拟的新回答", context_id
            )
        account_snapshot_id = self.store(self.account(), "attribution-account")
        with self.assertRaises(EvidenceValidationError):
            self.evidence.create_person_expression(
                "account-a", account_snapshot_id, self.account().bio_text, None
            )

        metadata_id = self.evidence.create_account_metadata(
            "account-a", account_snapshot_id, NOW
        )
        self.assertEqual(
            self.rows("SELECT evidence_type FROM evidence_items WHERE id=?", (metadata_id,))[0]["evidence_type"],
            "account_metadata",
        )

        con = sqlite3.connect(self.db_path)
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute("UPDATE evidence_items SET text='tampered' WHERE id=?", (evidence_id,))
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute("DELETE FROM evidence_items WHERE id=?", (evidence_id,))
        finally:
            con.close()

    def test_expression_context_must_match_the_source_parent(self):
        post = self.post(account_id="account-context", post_id="post-context")
        post_snapshot = self.store(post, "parent-post")
        unrelated_post = self.post(
            account_id="account-context",
            post_id="post-unrelated",
            body_text="另一篇合成上下文",
            internal_url="https://internal.invalid/post-unrelated",
        )
        unrelated_post_snapshot = self.store(unrelated_post, "unrelated-post")

        authored_post = self.post(account_id="account-a", post_id="post-authored")
        authored_post_snapshot = self.store(authored_post, "authored-post")
        post_evidence = self.evidence.create_person_expression(
            "account-a", authored_post_snapshot, authored_post.body_text, None
        )
        self.assertTrue(post_evidence.startswith("ev_"))
        with self.assertRaises(EvidenceValidationError):
            self.evidence.create_person_expression(
                "account-a", authored_post_snapshot, authored_post.body_text, post_snapshot
            )

        comment = self.comment(account_id="account-a", comment_id="comment-context")
        comment_snapshot = self.store(comment, "parent-comment")
        with self.assertRaises(EvidenceValidationError):
            self.evidence.create_person_expression(
                "account-a", comment_snapshot, comment.text, None
            )
        with self.assertRaises(EvidenceValidationError):
            self.evidence.create_person_expression(
                "account-a",
                comment_snapshot,
                comment.text,
                unrelated_post_snapshot,
            )
        comment_evidence = self.evidence.create_person_expression(
            "account-a", comment_snapshot, comment.text, post_snapshot
        )
        self.assertTrue(comment_evidence.startswith("ev_"))

        reply = self.reply(account_id="account-a")
        reply_snapshot = self.store(reply, "parent-reply")
        with self.assertRaises(EvidenceValidationError):
            self.evidence.create_person_expression(
                "account-a", reply_snapshot, reply.text, None
            )
        with self.assertRaises(EvidenceValidationError):
            self.evidence.create_person_expression(
                "account-a", reply_snapshot, reply.text, post_snapshot
            )
        reply_evidence = self.evidence.create_person_expression(
            "account-a", reply_snapshot, reply.text, comment_snapshot
        )
        self.assertTrue(reply_evidence.startswith("ev_"))

        con = sqlite3.connect(self.db_path)
        try:
            con.execute("PRAGMA foreign_keys=ON")
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "INSERT INTO evidence_items("
                    "id,evidence_type,source_snapshot_id,context_snapshot_id,"
                    "attributed_source_account_id,text,content_hash,created_at) "
                    "VALUES('ev-bad-context','person_expression',?,?,?, ?,?,?)",
                    (
                        comment_snapshot,
                        unrelated_post_snapshot,
                        "account-a",
                        comment.text,
                        "0" * 64,
                        NOW,
                    ),
                )
        finally:
            con.close()

    def test_sparse_or_cross_account_evidence_never_creates_a_persona(self):
        account = self.account()
        account_snapshot_id = self.store(account, "sparse-account")
        metadata_id = self.evidence.create_account_metadata(
            account.source_account_id, account_snapshot_id, NOW
        )
        with self.assertRaises(InsufficientEvidence):
            self.personas.upsert_real(account, [metadata_id], {"score": 1}, NOW)
        self.assertEqual(self.rows("SELECT * FROM personas"), [])

        foreign_comment = self.comment(account_id="account-b")
        foreign_snapshot = self.store(foreign_comment, "foreign-comment")
        context_snapshot = self.store(
            self.post(account_id="account-context", post_id="post-context"),
            "foreign-context",
        )
        foreign_evidence = self.evidence.create_person_expression(
            "account-b", foreign_snapshot, foreign_comment.text, context_snapshot
        )
        with self.assertRaises(InsufficientEvidence):
            self.personas.upsert_real(account, [foreign_evidence], {"score": 1}, NOW)
        self.assertEqual(self.rows("SELECT * FROM personas"), [])

    def test_expression_only_evidence_can_create_a_realtime_persona(self):
        post = self.post(
            account_id="account-expression-only",
            post_id="post-expression-only",
        )
        post_snapshot = self.store(post, "expression-only-post")
        expression_id = self.evidence.create_person_expression(
            "account-expression-only",
            post_snapshot,
            post.body_text,
            None,
        )

        persona_id, version_id = self.personas.upsert_real_from_evidence(
            source_account_id="account-expression-only",
            display_name="公开作者昵称",
            evidence_ids=[expression_id],
            quality={"evidence_depth": "thin"},
            now=NOW,
        )

        version = self.rows(
            "SELECT profile_json FROM persona_versions WHERE id=?",
            (version_id,),
        )[0]
        profile = json.loads(version["profile_json"])
        self.assertEqual(
            set(profile["stable_fields"]),
            {"source_platform", "display_identity"},
        )
        self.assertNotIn("公开作者昵称", version["profile_json"])
        self.assertNotIn("dimension_values", profile)
        self.assertEqual(
            self.rows(
                "SELECT source_account_id FROM personas WHERE id=?",
                (persona_id,),
            )[0]["source_account_id"],
            "account-expression-only",
        )

    def test_real_persona_has_stable_random_identity_and_append_only_versions(self):
        account = self.account()
        account_snapshot = self.store(account, "persona-account-v1")
        identity_1 = self.evidence.create_account_metadata(
            account.source_account_id, account_snapshot, NOW
        )
        comment = self.comment()
        comment_snapshot = self.store(comment, "persona-comment-v1")
        context_snapshot = self.store(
            self.post(account_id="account-context", post_id="post-context"),
            "persona-context-v1",
        )
        evidence_1 = self.evidence.create_person_expression(
            account.source_account_id,
            comment_snapshot,
            comment.text,
            context_snapshot,
        )

        with self.assertRaises(InsufficientEvidence):
            self.personas.upsert_real(
                account, [evidence_1], {"score": 0.75, "richness": 3}, NOW
            )
        self.assertEqual(self.rows("SELECT * FROM personas"), [])

        persona_1, version_1 = self.personas.upsert_real(
            account,
            [identity_1, evidence_1],
            {"score": 0.75, "richness": 3},
            NOW,
        )
        persona_retry, version_retry = self.personas.upsert_real(
            account,
            [evidence_1, identity_1],
            {"richness": 3, "score": 0.75},
            LATER,
        )
        self.assertEqual((persona_retry, version_retry), (persona_1, version_1))

        reply = self.reply(fetched_at=LATER)
        reply_snapshot = self.store(
            reply, "persona-reply-v2", run_id="run-2"
        )
        reply_context = self.comment(
            account_id="account-context",
            comment_id="comment-context",
            fetched_at=LATER,
        )
        reply_context_snapshot = self.store(
            reply_context, "persona-reply-context-v2", run_id="run-2"
        )
        evidence_2 = self.evidence.create_person_expression(
            account.source_account_id,
            reply_snapshot,
            reply.text,
            reply_context_snapshot,
        )
        persona_2, version_2 = self.personas.upsert_real(
            account,
            [evidence_2, identity_1, evidence_1],
            {"score": 0.8, "richness": 4},
            LATER,
        )
        self.assertEqual(persona_2, persona_1)
        self.assertNotEqual(version_2, version_1)
        self.assertRegex(persona_1, r"^per_[0-9a-f]{32}$")
        self.assertNotIn(account.source_account_id, persona_1)

        changed_account = self.account(
            fetched_at=LATER, bio_text="新能源汽车体验和周末露营"
        )
        changed_account_snapshot = self.store(
            changed_account, "persona-account-v2", run_id="run-2"
        )
        identity_2 = self.evidence.create_account_metadata(
            changed_account.source_account_id, changed_account_snapshot, LATER
        )
        persona_3, version_3 = self.personas.upsert_real(
            changed_account,
            [identity_2, evidence_1, evidence_2],
            {"score": 0.8, "richness": 4},
            LATER,
        )
        self.assertEqual(persona_3, persona_1)
        self.assertNotIn(version_3, (version_1, version_2))

        other_account = self.account(
            "account-b", fetched_at=LATER, bio_text="喜欢徒步和咖啡"
        )
        other_account_snapshot = self.store(
            other_account, "other-account", run_id="run-2"
        )
        other_identity = self.evidence.create_account_metadata(
            other_account.source_account_id, other_account_snapshot, LATER
        )
        other_comment = self.comment(
            account_id="account-b", comment_id="comment-b", fetched_at=LATER
        )
        other_snapshot = self.store(
            other_comment, "other-comment", run_id="run-2"
        )
        other_evidence = self.evidence.create_person_expression(
            "account-b", other_snapshot, other_comment.text, context_snapshot
        )
        other_persona, _ = self.personas.upsert_real(
            other_account, [other_identity, other_evidence], {"score": 0.7}, LATER
        )
        self.assertNotEqual(other_persona, persona_1)

        persona_row = self.rows("SELECT * FROM personas WHERE id=?", (persona_1,))[0]
        self.assertEqual(persona_row["availability_status"], "active")
        versions = self.rows(
            "SELECT id,version_no,profile_json,evidence_digest,created_reason "
            "FROM persona_versions WHERE persona_id=? ORDER BY version_no",
            (persona_1,),
        )
        self.assertEqual([row["version_no"] for row in versions], [1, 2, 3])
        self.assertEqual(
            [row["created_reason"] for row in versions],
            ["real_evidence", "real_evidence", "real_evidence"],
        )
        profile = json.loads(versions[-1]["profile_json"])
        self.assertEqual(
            profile["evidence_refs"], sorted([identity_2, evidence_1, evidence_2])
        )
        self.assertNotIn("sentiment", profile)
        self.assertNotIn("current_opinion", profile)
        self.assertNotIn("answer", profile)

        fts_matches = self.rows(
            "SELECT persona_version_id FROM persona_search WHERE persona_search MATCH ?",
            ("新能源汽车",),
        )
        self.assertEqual(
            {row["persona_version_id"] for row in fts_matches},
            {version_1, version_2, version_3},
        )

        con = sqlite3.connect(self.db_path)
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "UPDATE persona_versions SET profile_json='{}' WHERE id=?",
                    (version_1,),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "DELETE FROM persona_version_evidence WHERE persona_version_id=?",
                    (version_1,),
                )

            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "UPDATE personas SET persona_type='custom',owner_user_id=1,"
                    "source_platform=NULL,source_account_id=NULL,source_origin='custom',"
                    "created_at=? WHERE id=?",
                    (LATER, persona_1),
                )
            con.execute(
                "UPDATE personas SET availability_status='source_unavailable',"
                "updated_at=? WHERE id=?",
                (LATER, persona_1),
            )
            con.commit()
        finally:
            con.close()

        mutable_state = self.rows(
            "SELECT availability_status,updated_at,source_account_id "
            "FROM personas WHERE id=?",
            (persona_1,),
        )[0]
        self.assertEqual(mutable_state["availability_status"], "source_unavailable")
        self.assertEqual(mutable_state["updated_at"], LATER)
        self.assertEqual(mutable_state["source_account_id"], account.source_account_id)

    def test_model_answers_and_unsafe_quality_cannot_become_real_persona_evidence(self):
        account = self.account()
        account_snapshot = self.store(account, "unsafe-account")
        comment = self.comment()
        comment_snapshot = self.store(comment, "unsafe-comment")
        context_snapshot = self.store(
            self.post(account_id="account-context", post_id="post-context"),
            "unsafe-context",
        )
        evidence_id = self.evidence.create_person_expression(
            account.source_account_id,
            comment_snapshot,
            comment.text,
            context_snapshot,
        )

        con = sqlite3.connect(self.db_path)
        try:
            con.execute("PRAGMA foreign_keys=ON")
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "INSERT INTO evidence_items("
                    "id,evidence_type,source_snapshot_id,attributed_source_account_id,text,"
                    "content_hash,created_at) VALUES("
                    "'ev_model','model_answer',?,?,?,'0000000000000000000000000000000000000000000000000000000000000000',?)",
                    (account_snapshot, account.source_account_id, "模型回答", NOW),
                )
        finally:
            con.close()

        unsafe_quality = [
            {"score": True},
            {"score": float("nan")},
            {"sentiment": "positive"},
            {"answer": "模型回答"},
            {"media_url": "https://internal.invalid/image"},
            {"ocr_text": "不存在的图片文字"},
            {"simulated_response": "模型回答"},
        ]
        for quality in unsafe_quality:
            with self.assertRaises(PersonaValidationError):
                self.personas.upsert_real(account, [evidence_id], quality, NOW)
        self.assertEqual(self.rows("SELECT * FROM personas"), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
