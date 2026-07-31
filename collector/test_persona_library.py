# -*- coding: utf-8 -*-
"""Personal Persona library contracts. Run with: python test_persona_library.py"""

from __future__ import annotations

import json
import math
import os
import sqlite3
import tempfile
import threading
import unittest
import uuid
from datetime import datetime, timezone


_HANDLE = tempfile.NamedTemporaryFile(
    prefix="mp-persona-library-", suffix=".db", delete=False
)
_HANDLE.close()
os.environ["APP_DB"] = _HANDLE.name

from fastapi.testclient import TestClient

from api import app as app_mod
from api import db, personas as personas_api, security
from research.dto import AccountDTO, PostDTO
from research.evidence import (
    EvidenceService,
    canonical_request_json,
    provider_cache_key,
    provider_request_hash,
)
from research.personas import PersonaConflict, PersonaService, PersonaValidationError


NOW = "2026-07-23T02:00:00Z"
LATER = "2026-07-23T02:05:00Z"


class FakeStructurer:
    def __init__(self, data=None):
        self.data = data or {
            "summary": "模型补造：月收入 8000 元，已婚，有三年使用史，预算 5000 元",
            "traits": ["预算谨慎", "月收入 8000 元", "三年使用史"],
            "facts": ["在校学生", "已婚", "月收入 8000 元"],
        }
        self.requests = []

    def structure(self, payload):
        self.requests.append(payload)
        return self.data


class PersonaLibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db()

    @classmethod
    def tearDownClass(cls):
        app_mod.app.dependency_overrides.clear()
        for suffix in ("", "-wal", "-shm"):
            path = _HANDLE.name + suffix
            if os.path.exists(path):
                os.remove(path)

    def setUp(self):
        self.service = PersonaService(db.DB_PATH)
        self.structurer = FakeStructurer()
        app_mod.app.dependency_overrides[personas_api.custom_persona_structurer] = (
            lambda: self.structurer
        )
        self.user_id, self.client = self._user_client()
        self.other_id, self.other = self._user_client()
        self.real_id, self.real_version_id = self._seed_persona(
            persona_type="real", owner_user_id=None, availability="active"
        )

    def tearDown(self):
        app_mod.app.dependency_overrides.clear()

    def _user_client(self):
        unique = uuid.uuid4().hex
        user_id = db.create_user(
            f"persona-{unique}@example.test", "fixture", security.now_iso()
        )
        token = f"session-{unique}"
        db.create_session(token, user_id, security.now_iso(), security.future_iso(1))
        client = TestClient(app_mod.app)
        client.cookies.set("mp_session", token)
        return user_id, client

    def _seed_persona(
        self, *, persona_type, owner_user_id, availability, source_origin=None,
        profile=None, source_account_id=None,
    ):
        persona_id = f"per_{uuid.uuid4().hex}"
        version_id = f"perv_{uuid.uuid4().hex}"
        source_account_id = (
            source_account_id or f"acct_{uuid.uuid4().hex}"
            if persona_type == "real"
            else None
        )
        source_platform = "rednote" if persona_type == "real" else None
        source_origin = source_origin or (
            "realtime" if persona_type == "real" else "custom"
        )
        con = db.connect()
        try:
            con.execute(
                "INSERT INTO personas(id,persona_type,owner_user_id,source_platform,"
                "source_account_id,source_origin,availability_status,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    persona_id,
                    persona_type,
                    owner_user_id,
                    source_platform,
                    source_account_id,
                    source_origin,
                    availability,
                    NOW,
                    NOW,
                ),
            )
            profile = profile or {
                "description": "真实公开表达" if persona_type == "real" else "用户设定",
                "facts": [],
                "traits": [],
            }
            con.execute(
                "INSERT INTO persona_versions(id,persona_id,version_no,profile_json,"
                "evidence_digest,quality_json,created_reason,created_at) "
                "VALUES(?,?,1,?,?,?,'fixture',?)",
                (
                    version_id,
                    persona_id,
                    json.dumps(profile, ensure_ascii=False),
                    uuid.uuid4().hex * 2,
                    "{}",
                    NOW,
                ),
            )
            con.commit()
        finally:
            con.close()
        return persona_id, version_id

    def _store_trusted_snapshot(self, dto, suffix):
        if isinstance(dto, AccountDTO):
            operation = "fetch_account"
            request = {"account_id": dto.source_account_id}
            response = {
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
        elif isinstance(dto, PostDTO):
            operation = "fetch_post"
            request = {
                "post_id": dto.source_post_id,
                "note_kind": "video" if "video" in dto.media_types else "image",
            }
            response = {
                "code": 200,
                "message": "synthetic success",
                "data": {
                    "data": [
                        {
                            "note_list": [
                                {
                                    "id": dto.source_post_id,
                                    "title": dto.title,
                                    "desc": dto.body_text,
                                    "topics": list(dto.tags),
                                    "published_at": dto.published_at,
                                    "user": {
                                        "user_id": dto.author_account_id,
                                        "nickname": "合成作者",
                                    },
                                }
                            ],
                            "user": {
                                "user_id": dto.author_account_id,
                                "nickname": "合成作者",
                                "desc": "合成作者简介",
                            },
                        }
                    ]
                },
            }
        else:
            raise TypeError("unsupported snapshot DTO")

        call_id = f"call-library-{suffix}-{uuid.uuid4().hex}"
        run_id = f"run-library-{suffix}-{uuid.uuid4().hex}"
        draft_id = f"draft-library-{suffix}-{uuid.uuid4().hex}"
        request_json = canonical_request_json(request)
        response_json = json.dumps(
            response, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        cache_key = provider_cache_key("tikhub", operation, request, response)
        con = db.connect()
        try:
            con.execute(
                "INSERT INTO study_drafts("
                "id,user_id,status,query,plan_json,created_at,updated_at) "
                "VALUES(?,?,'confirmed','fixture','{}',?,?)",
                (draft_id, self.user_id, NOW, NOW),
            )
            con.execute(
                "INSERT INTO study_runs("
                "id,user_id,draft_id,idempotency_key,status,current_step,plan_json,"
                "config_version,execution_mode,created_at,updated_at) "
                "VALUES(?,?,?,?,'collecting','collecting','{}','fixture-v1',"
                "'production',?,?)",
                (run_id, self.user_id, draft_id, f"run-key-{run_id}", NOW, NOW),
            )
            con.execute(
                "INSERT INTO provider_cache("
                "cache_key,provider,operation,request_json,response_json,fetched_at,"
                "expires_at,byte_count) VALUES(?,'tikhub',?,?,?,?,?,?)",
                (
                    cache_key,
                    operation,
                    request_json,
                    response_json,
                    dto.fetched_at,
                    "2026-07-23T03:00:00Z",
                    len(response_json.encode("utf-8")),
                ),
            )
            con.execute(
                "INSERT INTO provider_calls("
                "id,study_run_id,idempotency_key,stage,provider,operation,request_hash,"
                "status,attempt_count,response_ref_type,response_ref_id,started_at,"
                "completed_at) VALUES(?,?,?,'collecting','tikhub',?,?,'succeeded',1,"
                "'provider_cache',?,?,?)",
                (
                    call_id,
                    run_id,
                    f"call-key-{call_id}",
                    operation,
                    provider_request_hash(request),
                    cache_key,
                    NOW,
                    dto.fetched_at,
                ),
            )
            con.commit()
        finally:
            con.close()
        return EvidenceService(db.DB_PATH).store_snapshot(dto, call_id)

    def _draft(
        self,
        client=None,
        *,
        name="谨慎学生",
        description="预算谨慎的学生",
        facts=None,
    ):
        response = (client or self.client).post(
            "/api/personas/custom/draft",
            json={
                "name": name,
                "description": description,
                "provided_facts": facts if facts is not None else ["在校学生"],
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def _confirm(self, draft_id, client=None):
        return (client or self.client).post(
            "/api/personas/custom", json={"draft_id": draft_id}
        )

    def test_router_requires_authentication_and_real_profile_is_not_editable(self):
        fresh = TestClient(app_mod.app)
        self.assertEqual(fresh.get("/api/personas/library").status_code, 401)
        self.assertEqual(
            fresh.post(f"/api/personas/{self.real_id}/favorite").status_code, 401
        )
        response = self.client.patch(
            f"/api/personas/{self.real_id}", json={"profile": {"age": "31-40"}}
        )
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.json(), {"detail": "real_persona_not_editable"})

    def test_favorite_is_stable_idempotent_and_membership_never_changes_core_version(self):
        first = self.client.post(f"/api/personas/{self.real_id}/favorite")
        second = self.client.post(f"/api/personas/{self.real_id}/favorite")
        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(first.json()["persona_id"], self.real_id)

        edited = self.client.patch(
            f"/api/personas/{self.real_id}/membership",
            json={"tags": ["核心用户"], "note": "复访", "group": "价格敏感"},
        )
        self.assertEqual(edited.status_code, 200, edited.text)
        self.assertEqual(edited.json()["membership"]["tags"], ["核心用户"])
        self.assertEqual(edited.json()["membership"]["note"], "复访")

        con = db.connect()
        try:
            versions = con.execute(
                "SELECT id FROM persona_versions WHERE persona_id=? ORDER BY version_no",
                (self.real_id,),
            ).fetchall()
            memberships = con.execute(
                "SELECT owner_user_id,persona_id,private_note FROM persona_library_memberships "
                "WHERE persona_id=? ORDER BY owner_user_id",
                (self.real_id,),
            ).fetchall()
        finally:
            con.close()
        self.assertEqual([row["id"] for row in versions], [self.real_version_id])
        self.assertEqual(
            [(row["owner_user_id"], row["persona_id"], row["private_note"]) for row in memberships],
            [(self.user_id, self.real_id, "复访")],
        )

    def test_favorite_rejects_non_active_non_real_and_mock_like_assets(self):
        unavailable, _ = self._seed_persona(
            persona_type="real", owner_user_id=None, availability="source_unavailable"
        )
        custom, _ = self._seed_persona(
            persona_type="custom", owner_user_id=self.user_id, availability="active"
        )
        self.assertEqual(
            self.client.post(f"/api/personas/{unavailable}/favorite").status_code, 404
        )
        self.assertEqual(
            self.client.post(f"/api/personas/{custom}/favorite").status_code, 404
        )

        historical, _ = self._seed_persona(
            persona_type="real",
            owner_user_id=None,
            availability="active",
            source_origin="historical_import",
        )
        # Vetted historical imports are real assets. Unsupported mock/dev_seed origins cannot
        # satisfy the database contract and therefore cannot enter through the service.
        self.assertIn(
            self.client.post(f"/api/personas/{historical}/favorite").status_code,
            (200, 201),
        )

    def test_membership_is_private_and_removal_only_removes_current_users_reference(self):
        for client in (self.client, self.other):
            self.assertIn(
                client.post(f"/api/personas/{self.real_id}/favorite").status_code,
                (200, 201),
            )
        self.client.patch(
            f"/api/personas/{self.real_id}/membership",
            json={"tags": ["仅自己"], "note": "私密备注", "group": "私密分组"},
        )
        own = self.client.get("/api/personas/library").json()["personas"]
        other = self.other.get("/api/personas/library").json()["personas"]
        self.assertEqual(own[0]["membership"]["note"], "私密备注")
        self.assertEqual(other[0]["membership"]["note"], "")

        removed = self.client.delete(f"/api/personas/{self.real_id}/favorite")
        repeated = self.client.delete(f"/api/personas/{self.real_id}/favorite")
        self.assertEqual(removed.status_code, 204)
        self.assertEqual(repeated.status_code, 404)
        self.assertEqual(self.client.get("/api/personas/library").json()["personas"], [])
        self.assertEqual(
            self.other.get("/api/personas/library").json()["personas"][0]["persona_id"],
            self.real_id,
        )

    def test_custom_draft_filters_injected_structure_to_explicit_user_facts(self):
        draft = self._draft()
        profile = draft["profile"]
        self.assertEqual(profile["name"], "谨慎学生")
        self.assertEqual(profile["description"], "预算谨慎的学生")
        self.assertEqual(profile["facts"], ["在校学生"])
        self.assertEqual(profile["traits"], [])
        encoded = json.dumps(profile, ensure_ascii=False)
        for invented in ("月收入", "已婚", "三年使用史", "预算 5000"):
            self.assertNotIn(invented, encoded)
        self.assertEqual(
            self.structurer.requests,
            [{
                "name": "谨慎学生",
                "description": "预算谨慎的学生",
                "provided_facts": ["在校学生"],
            }],
        )

    def test_custom_draft_accepts_only_exact_explicit_entries_and_preserves_negation(self):
        structurer = FakeStructurer({
            "summary": "synthetic",
            "traits": ["学生", "价格敏感", "明确用户事实"],
            "facts": ["invented"],
        })
        app_mod.app.dependency_overrides[personas_api.custom_persona_structurer] = (
            lambda: structurer
        )
        draft = self._draft(
            description="我不是学生，也不是价格敏感用户",
            facts=["明确用户事实"],
        )
        self.assertEqual(draft["profile"]["traits"], ["明确用户事实"])
        self.assertNotIn("学生", draft["profile"]["traits"])
        self.assertNotIn("价格敏感", draft["profile"]["traits"])

    def test_real_library_profile_is_a_strict_safe_allowlist(self):
        sensitive = {
            "nickname": "SENSITIVE_NICKNAME",
            "source_account_id": "SENSITIVE_ACCOUNT_ID",
            "ip": "SENSITIVE_IP_REGION",
            "contact": "SENSITIVE_WECHAT_CONTACT",
            "url": "https://sensitive.example.invalid/profile",
            "bio_text": "SENSITIVE_RAW_BIO",
        }
        real_id, _ = self._seed_persona(
            persona_type="real",
            owner_user_id=None,
            availability="active",
            profile={
                "evidence_refs": ["ev_safe_1"],
                "experience_signals": ["通勤"],
                "expression_style": ["简洁"],
                "interest_signals": ["新能源汽车"],
                **sensitive,
                "stable_fields": {
                    **sensitive,
                    "follower_count": 12,
                    "following_count": 3,
                    "likes_count": 45,
                    "source_platform": "rednote",
                },
            },
        )
        response = self.client.post(f"/api/personas/{real_id}/favorite")
        self.assertEqual(response.status_code, 201, response.text)
        profile = response.json()["profile"]
        encoded = json.dumps(profile, ensure_ascii=False)
        for value in sensitive.values():
            self.assertNotIn(value, encoded)
        self.assertEqual(profile["evidence_refs"], ["ev_safe_1"])
        self.assertEqual(profile["interest_signals"], ["新能源汽车"])
        self.assertEqual(profile["stable_fields"], {
            "follower_count": 12,
            "following_count": 3,
            "likes_count": 45,
            "source_platform": "rednote",
        })

    def test_real_library_masks_identity_snapshot_nickname_inside_allowed_text(self):
        nickname = "特斯拉洋子（包全国）"
        source_account_id = "source-account-production-chain"
        account = AccountDTO(
            source_platform="rednote",
            source_account_id=source_account_id,
            nickname=nickname,
            bio_text="喜欢新能源汽车和周末露营",
            ip_location="测试地区",
            follower_count=17,
            following_count=5,
            likes_count=42,
            fetched_at=NOW,
        )
        post = PostDTO(
            source_platform="rednote",
            source_post_id="post-production-chain",
            author_account_id=source_account_id,
            title="合成标题",
            body_text="这是账号本人发布的合成正文",
            tags=("合成标签",),
            published_at="2026-07-22T01:00:00Z",
            fetched_at=NOW,
            media_types=(),
            media_count=0,
            provider_media_meta={"count": 0, "items": []},
            internal_url=None,
        )
        evidence = EvidenceService(db.DB_PATH)
        account_snapshot = self._store_trusted_snapshot(account, "account")
        post_snapshot = self._store_trusted_snapshot(post, "post")
        identity_id = evidence.create_account_metadata(
            source_account_id, account_snapshot, NOW
        )
        expression_id = evidence.create_person_expression(
            source_account_id, post_snapshot, post.body_text, None
        )
        real_id, version_id = self.service.upsert_real(
            account,
            [identity_id, expression_id],
            {"score": 1, "richness": 1},
            NOW,
        )

        con = db.connect()
        try:
            stored_profile = json.loads(
                con.execute(
                    "SELECT profile_json FROM persona_versions WHERE id=?", (version_id,)
                ).fetchone()["profile_json"]
            )
        finally:
            con.close()
        self.assertNotIn("nickname", stored_profile)
        favorite = self.client.post(f"/api/personas/{real_id}/favorite")
        self.assertEqual(favorite.status_code, 201, favorite.text)
        membership = self.client.patch(
            f"/api/personas/{real_id}/membership",
            json={
                "tags": [f"持续关注者 {nickname}"],
                "note": f"账号来源 {source_account_id}",
                "group": "预算透明",
            },
        )
        self.assertEqual(membership.status_code, 200, membership.text)

        response = self.client.get("/api/personas/library")

        self.assertEqual(response.status_code, 200, response.text)
        persona = response.json()["personas"][0]
        encoded = json.dumps(persona, ensure_ascii=False)
        self.assertNotIn(nickname, encoded)
        self.assertNotIn("洋子", encoded)
        self.assertNotIn(source_account_id, encoded)
        self.assertNotIn("structured_json", encoded)
        self.assertNotIn("bio_text", encoded)
        self.assertNotIn("ip_location", encoded)
        self.assertNotIn("测试地区", encoded)
        self.assertNotIn("nickname", persona["profile"])
        self.assertNotIn("source_account", persona["profile"])
        self.assertNotIn("projection_context", persona)
        self.assertNotIn("_projection_context", persona)
        self.assertEqual(persona["membership"]["group"], "预算透明")

    def test_custom_confirm_is_idempotent_append_only_and_never_creates_membership(self):
        draft = self._draft()
        first = self._confirm(draft["id"])
        second = self._confirm(draft["id"])
        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(first.json()["persona_id"], second.json()["persona_id"])
        persona_id = first.json()["persona_id"]

        con = db.connect()
        try:
            persona = con.execute("SELECT * FROM personas WHERE id=?", (persona_id,)).fetchone()
            versions = con.execute(
                "SELECT * FROM persona_versions WHERE persona_id=?", (persona_id,)
            ).fetchall()
            membership = con.execute(
                "SELECT 1 FROM persona_library_memberships WHERE persona_id=?", (persona_id,)
            ).fetchone()
        finally:
            con.close()
        self.assertEqual(persona["persona_type"], "custom")
        self.assertEqual(persona["source_origin"], "custom")
        self.assertEqual(persona["owner_user_id"], self.user_id)
        self.assertEqual(len(versions), 1)
        self.assertIsNone(membership)

    def test_custom_patch_creates_new_version_and_rejects_stale_concurrent_base(self):
        created = self._confirm(self._draft()["id"]).json()
        first_version = created["latest_version_id"]
        update = self.client.patch(
            f"/api/personas/custom/{created['persona_id']}",
            json={
                "base_version_id": first_version,
                "profile": {"traits": ["关注可维护性"]},
            },
        )
        self.assertEqual(update.status_code, 200, update.text)
        second_version = update.json()["latest_version_id"]
        self.assertNotEqual(second_version, first_version)
        self.assertEqual(update.json()["version_no"], 2)

        stale = self.client.patch(
            f"/api/personas/custom/{created['persona_id']}",
            json={
                "base_version_id": first_version,
                "profile": {"description": "并发旧编辑"},
            },
        )
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json(), {"detail": "persona_version_conflict"})

        con = db.connect()
        try:
            rows = con.execute(
                "SELECT id,version_no FROM persona_versions WHERE persona_id=? "
                "ORDER BY version_no",
                (created["persona_id"],),
            ).fetchall()
        finally:
            con.close()
        self.assertEqual([(row["id"], row["version_no"]) for row in rows], [
            (first_version, 1), (second_version, 2)
        ])

    def test_concurrent_custom_patch_appends_once_and_rejects_the_stale_writer(self):
        created = self._confirm(self._draft()["id"]).json()
        persona_id = created["persona_id"]
        base_version_id = created["latest_version_id"]
        successes = []
        conflicts = []
        unexpected = []
        start = threading.Barrier(3)

        def update(trait):
            try:
                start.wait()
                successes.append(
                    PersonaService(db.DB_PATH).update_custom(
                        self.user_id,
                        persona_id,
                        base_version_id,
                        {"traits": [trait]},
                        LATER,
                    )
                )
            except PersonaConflict as exc:
                conflicts.append(exc)
            except Exception as exc:  # surfaced below with exact type/message
                unexpected.append(exc)

        threads = [
            threading.Thread(target=update, args=("并发编辑甲",)),
            threading.Thread(target=update, args=("并发编辑乙",)),
        ]
        for thread in threads:
            thread.start()
        start.wait()
        for thread in threads:
            thread.join()

        self.assertEqual(unexpected, [])
        self.assertEqual(len(successes), 1)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(successes[0]["version_no"], 2)

    def test_second_user_gets_uniform_404_for_other_users_custom_assets(self):
        draft = self._draft()
        self.assertEqual(self._confirm(draft["id"], self.other).status_code, 404)
        created = self._confirm(draft["id"]).json()
        persona_id = created["persona_id"]
        for response in (
            self.other.patch(
                f"/api/personas/custom/{persona_id}",
                json={
                    "base_version_id": created["latest_version_id"],
                    "profile": {"traits": ["越权"]},
                },
            ),
            self.other.delete(f"/api/personas/custom/{persona_id}"),
            self.other.post(f"/api/personas/{persona_id}/favorite"),
        ):
            self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(self.other.get("/api/personas/library").json()["personas"], [])

    def test_delete_is_owner_only_hides_library_and_preserves_historical_version(self):
        created = self._confirm(self._draft()["id"]).json()
        persona_id = created["persona_id"]
        version_id = created["latest_version_id"]
        self._pin_panel_member(persona_id, version_id)

        self.assertEqual(
            self.other.delete(f"/api/personas/custom/{persona_id}").status_code, 404
        )
        deleted = self.client.delete(f"/api/personas/custom/{persona_id}")
        repeated = self.client.delete(f"/api/personas/custom/{persona_id}")
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(repeated.status_code, 404)
        self.assertEqual(self.client.get("/api/personas/library").json()["personas"], [])

        con = db.connect()
        try:
            persona = con.execute(
                "SELECT availability_status FROM personas WHERE id=?", (persona_id,)
            ).fetchone()
            version = con.execute(
                "SELECT id,profile_json FROM persona_versions WHERE id=?", (version_id,)
            ).fetchone()
            panel = con.execute(
                "SELECT persona_id,persona_version_id FROM study_panel_members "
                "WHERE persona_id=?",
                (persona_id,),
            ).fetchone()
        finally:
            con.close()
        self.assertEqual(persona["availability_status"], "withdrawn")
        self.assertEqual(version["id"], version_id)
        self.assertEqual((panel["persona_id"], panel["persona_version_id"]), (persona_id, version_id))

    def _pin_panel_member(self, persona_id, version_id):
        con = db.connect()
        try:
            draft_id = f"draft_{uuid.uuid4().hex}"
            run_id = f"run_{uuid.uuid4().hex}"
            panel_id = f"panel_{uuid.uuid4().hex}"
            con.execute(
                "INSERT INTO study_drafts(id,user_id,status,query,created_at,updated_at) "
                "VALUES(?,?,'confirmed',?,?,?)",
                (draft_id, self.user_id, "历史固定", NOW, NOW),
            )
            con.execute(
                "INSERT INTO study_runs(id,user_id,draft_id,idempotency_key,status,plan_json,"
                "config_version,execution_mode,created_at,updated_at) "
                "VALUES(?,?,?,?,'building_panel','{}','v1','fixture',?,?)",
                (run_id, self.user_id, draft_id, f"key-{uuid.uuid4().hex}", NOW, NOW),
            )
            con.execute(
                "INSERT INTO study_panel_snapshots(id,study_run_id,target_size,actual_size,"
                "config_version,frozen_at) VALUES(?,?,200,1,'v1',?)",
                (panel_id, run_id, NOW),
            )
            con.execute(
                "INSERT INTO study_panel_members(id,panel_snapshot_id,panel_member_id,persona_id,"
                "persona_version_id,persona_type,source_origin,selection_reason,rank_json) "
                "VALUES(?,?,'P001',?,?,'custom','custom','required','{}')",
                (f"pm_{uuid.uuid4().hex}", panel_id, persona_id, version_id),
            )
            con.commit()
        finally:
            con.close()

    def test_library_reads_latest_version_while_historical_panel_stays_fixed(self):
        created = self._confirm(self._draft()["id"]).json()
        persona_id = created["persona_id"]
        first_version = created["latest_version_id"]
        self._pin_panel_member(persona_id, first_version)
        update = self.client.patch(
            f"/api/personas/custom/{persona_id}",
            json={
                "base_version_id": first_version,
                "profile": {"description": "用户明确更新后的设定"},
            },
        ).json()
        library = self.client.get("/api/personas/library").json()["personas"]
        self.assertEqual(library[0]["latest_version_id"], update["latest_version_id"])
        self.assertEqual(library[0]["profile"]["description"], "用户明确更新后的设定")
        con = db.connect()
        try:
            pinned = con.execute(
                "SELECT persona_version_id FROM study_panel_members WHERE persona_id=?",
                (persona_id,),
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(pinned, first_version)

    def test_requests_forbid_extra_fields_enforce_sizes_and_safe_json(self):
        cases = (
            self.client.post(
                "/api/personas/custom/draft",
                json={
                    "name": "有效名称",
                    "description": "有效描述",
                    "provided_facts": [],
                    "extra": True,
                },
            ),
            self.client.post(
                "/api/personas/custom/draft",
                json={"source_prompt": "x" * 2001, "provided_facts": []},
            ),
            self.client.patch(
                f"/api/personas/{self.real_id}/membership",
                json={"tags": ["x" * 65], "note": "", "group": ""},
            ),
            self.client.post(
                "/api/personas/custom", json={"draft_id": "draft_valid", "extra": 1}
            ),
        )
        for response in cases:
            self.assertEqual(response.status_code, 422, response.text)

        with self.assertRaises(PersonaValidationError):
            self.service.update_custom(
                self.user_id,
                "missing",
                "perv_missing",
                {"facts": [math.nan]},
                NOW,
            )

    def test_default_draft_path_is_deterministic_and_needs_no_provider(self):
        app_mod.app.dependency_overrides.clear()
        response = self.client.post(
            "/api/personas/custom/draft",
            json={
                "name": "确定性草稿",
                "description": "明确用户设定",
                "provided_facts": ["用户明确事实"],
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(
            response.json()["profile"],
            {
                "name": "确定性草稿",
                "description": "明确用户设定",
                "facts": ["用户明确事实"],
                "traits": [],
            },
        )

    def test_concurrent_favorite_and_confirm_are_idempotent(self):
        favorite_results = []
        start = threading.Barrier(3)

        def favorite():
            start.wait()
            favorite_results.append(
                PersonaService(db.DB_PATH).favorite_real(
                    self.user_id, self.real_id, NOW
                )[0]["persona_id"]
            )

        threads = [threading.Thread(target=favorite) for _ in range(2)]
        for thread in threads:
            thread.start()
        start.wait()
        for thread in threads:
            thread.join()
        self.assertEqual(favorite_results, [self.real_id, self.real_id])

        draft = self.service.structure_custom(
            self.user_id,
            "并发草稿",
            "并发确认",
            ["用户明确事实"],
            NOW,
            structurer=self.structurer,
        )
        confirmed = []
        errors = []
        start = threading.Barrier(3)

        def confirm():
            try:
                start.wait()
                confirmed.append(
                    PersonaService(db.DB_PATH).confirm_custom(
                        self.user_id, draft["id"], LATER
                    )[0]["persona_id"]
                )
            except Exception as exc:  # surfaced below with exact type/message
                errors.append(exc)

        threads = [threading.Thread(target=confirm) for _ in range(2)]
        for thread in threads:
            thread.start()
        start.wait()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(set(confirmed)), 1)
        con = db.connect()
        try:
            count = con.execute(
                "SELECT COUNT(*) FROM personas WHERE owner_user_id=? AND persona_type='custom'",
                (self.user_id,),
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(count, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
