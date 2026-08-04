# -*- coding: utf-8 -*-
"""Safe public study progress API contracts.

Run with: python test_research_progress_api.py
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import patch


_HANDLE = tempfile.NamedTemporaryFile(
    prefix="mp-research-progress-api-", suffix=".db", delete=False
)
_HANDLE.close()
os.environ["APP_DB"] = _HANDLE.name

from fastapi.testclient import TestClient

from api import app as app_mod
from api import db, security
from research.repository import StudyRepository


NOW = "2026-07-27T03:00:00+00:00"
CONFIG_VERSION = "realtime-pipeline-v1-candidate-3"


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class ResearchProgressApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init_db()
        cls.repo = StudyRepository(db.DB_PATH)

    @classmethod
    def tearDownClass(cls):
        for suffix in ("", "-wal", "-shm"):
            path = _HANDLE.name + suffix
            if os.path.exists(path):
                os.remove(path)

    def _user_client(self):
        unique = uuid.uuid4().hex
        user_id = db.create_user(
            f"progress-{unique}@example.test", "fixture", security.now_iso()
        )
        session = f"session-{unique}"
        db.create_session(
            session, user_id, security.now_iso(), security.future_iso(1)
        )
        client = TestClient(app_mod.app)
        client.cookies.set("mp_session", session)
        return user_id, client

    def _run(self, user_id: int, *, run_target_size=10) -> dict:
        suffix = uuid.uuid4().hex
        plan = {
            "research_question": "养猫人群如何选择功能性零食？",
            "config_version": CONFIG_VERSION,
            "search_directions": [
                {
                    "direction_id": "direction-1",
                    "query_zh": "养猫 功能性零食",
                }
            ],
        }
        draft = self.repo.create_draft(user_id, plan["research_question"], NOW)
        con = db.connect()
        try:
            con.execute(
                "UPDATE study_drafts SET status='plan_ready',plan_json=? "
                "WHERE id=?",
                (
                    json.dumps(
                        plan,
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                    draft["id"],
                ),
            )
            con.commit()
        finally:
            con.close()
        return self.repo.confirm_draft(
            user_id,
            draft["id"],
            plan,
            f"progress-submit-{suffix}",
            "integration",
            NOW,
            run_target_size=run_target_size,
            allow_legacy_integration=True,
        )

    def _set_retry_wait(self, run_id: str, available_at: str):
        con = db.connect()
        try:
            con.execute(
                "UPDATE study_runs SET status='collecting',"
                "current_step='collecting',action_required_code=NULL,"
                "action_required_at=NULL,updated_at=? WHERE id=?",
                (NOW, run_id),
            )
            con.execute(
                "INSERT INTO study_steps("
                "id,study_run_id,step_name,status,idempotency_key,"
                "checkpoint_json,error_code,available_at,created_at,updated_at"
                ") VALUES(?,?,?,'retry_wait',?,'{}','rate_limited',?,?,?)",
                (
                    f"step-{run_id}",
                    run_id,
                    "collecting",
                    f"{run_id}:collecting",
                    available_at,
                    NOW,
                    NOW,
                ),
            )
            con.commit()
        finally:
            con.close()
        self.repo.refresh_progress_snapshot(run_id, NOW)

    def _set_action_required(self, run_id: str, action_code: str):
        con = db.connect()
        try:
            con.execute(
                "UPDATE study_runs SET status='collecting',"
                "current_step='collecting',action_required_code=?,"
                "action_required_at=?,updated_at=? WHERE id=?",
                (action_code, NOW, NOW, run_id),
            )
            con.execute(
                "INSERT INTO study_steps("
                "id,study_run_id,step_name,status,idempotency_key,"
                "checkpoint_json,error_code,available_at,created_at,updated_at"
                ") VALUES(?,?,?,'retry_wait',?,'{}',?,NULL,?,?)",
                (
                    f"step-{run_id}",
                    run_id,
                    "collecting",
                    f"{run_id}:collecting",
                    action_code,
                    NOW,
                    NOW,
                ),
            )
            con.commit()
        finally:
            con.close()
        self.repo.refresh_progress_snapshot(run_id, NOW)

    def _seed_private_source(self, run_id: str):
        suffix = uuid.uuid4().hex[:12]
        account_id = f"private-account-{suffix}"
        provider_call_id = f"private-call-{suffix}"
        cache_key = f"private-cache-{suffix}"
        snapshot_id = f"private-source-{suffix}"
        evidence_id = f"private-evidence-{suffix}"
        con = db.connect()
        try:
            con.execute(
                "INSERT INTO provider_cache("
                "cache_key,provider,operation,request_json,response_json,"
                "fetched_at,expires_at,byte_count"
                ") VALUES(?,'tikhub','fetch_account','{}','{}',"
                "?,'2026-07-28T03:00:00+00:00',2)",
                (cache_key, NOW),
            )
            con.execute(
                "INSERT INTO provider_calls("
                "id,study_run_id,idempotency_key,stage,provider,operation,"
                "request_hash,status,attempt_count,response_ref_type,"
                "response_ref_id,started_at,completed_at"
                ") VALUES(?,?,?,'collecting','tikhub','fetch_account',"
                "?,'succeeded',1,'provider_cache',?,?,?)",
                (
                    provider_call_id,
                    run_id,
                    f"private-idempotency-{suffix}",
                    _digest(f"private-request-{suffix}"),
                    cache_key,
                    NOW,
                    NOW,
                ),
            )
            con.execute(
                "INSERT INTO source_snapshots("
                "id,source_platform,source_type,source_object_id,"
                "author_source_account_id,content_text,structured_json,"
                "content_hash,fetched_at,provider_call_id,internal_url"
                ") VALUES(?,'rednote','post',?,?,?,'{}',?,?,?,?)",
                (
                    snapshot_id,
                    f"private-post-{suffix}",
                    account_id,
                    "匿名用户分享了真实的产品使用体验。",
                    _digest(f"private-source-{suffix}"),
                    NOW,
                    provider_call_id,
                    f"https://private.invalid/{suffix}",
                ),
            )
            con.execute(
                "INSERT INTO study_source_observations("
                "id,study_run_id,source_snapshot_id,direction_id,"
                "fetched_at,provider_call_id"
                ") VALUES(?,?,?,?,?,?)",
                (
                    f"private-observation-{suffix}",
                    run_id,
                    snapshot_id,
                    "direction-1",
                    NOW,
                    provider_call_id,
                ),
            )
            con.execute(
                "INSERT INTO evidence_items("
                "id,evidence_type,source_snapshot_id,"
                "attributed_source_account_id,text,content_hash,created_at"
                ") VALUES(?,'person_expression',?,?,?,?,?)",
                (
                    evidence_id,
                    snapshot_id,
                    account_id,
                    "匿名用户分享了真实的产品使用体验。",
                    _digest(f"private-evidence-{suffix}"),
                    NOW,
                ),
            )
            con.commit()
        finally:
            con.close()
        self.repo.refresh_progress_snapshot(run_id, NOW)
        return account_id

    def test_progress_requires_authentication_and_owner(self):
        owner_id, owner = self._user_client()
        _other_id, other = self._user_client()
        run = self._run(owner_id)
        url = f"/api/studies/{run['id']}/progress"

        self.assertEqual(TestClient(app_mod.app).get(url).status_code, 401)
        self.assertEqual(other.get(url).status_code, 404)
        self.assertEqual(owner.get(url).status_code, 200)

    def test_progress_is_small_public_projection_without_internal_leaks(self):
        owner_id, owner = self._user_client()
        run = self._run(owner_id)
        private_account_id = self._seed_private_source(run["id"])

        response = owner.get(f"/api/studies/{run['id']}/progress")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["study_run_id"], run["id"])
        self.assertEqual(body["operational_state"], "running")
        self.assertIsNone(body["next_retry_at"])
        self.assertIsNone(body["action_required_code"])
        self.assertEqual(len(body["steps"]), 8)
        self.assertEqual(body["sample"]["product_target"], 200)
        self.assertEqual(body["sample"]["run_target"], 10)
        self.assertEqual(body["sample"]["actual"], 0)
        self.assertEqual(body["metrics"]["panel_actual"], 0)
        self.assertEqual(body["metrics"]["provisional_persona_count"], 0)
        self.assertLessEqual(len(body["recent_items"]), 5)
        self.assertLess(len(response.content), 100_000)
        serialized = json.dumps(body, ensure_ascii=False).lower()
        for forbidden in (
            "tikhub",
            "deepseek",
            "/api/v1/",
            "fetch_account",
            "relevance_filter",
            "provider_calls",
            "prompt",
            private_account_id.lower(),
            "private.invalid",
        ):
            self.assertNotIn(forbidden, serialized)

    def test_collecting_run_remains_live_after_more_than_two_hours(self):
        owner_id, owner = self._user_client()
        run = self._run(owner_id, run_target_size=200)
        old_time = "2026-07-27T00:00:00+00:00"
        con = db.connect()
        try:
            con.execute(
                "UPDATE study_runs SET status='collecting',"
                "current_step='collecting',created_at=?,updated_at=? WHERE id=?",
                (old_time, old_time, run["id"]),
            )
            con.execute(
                "DELETE FROM study_progress_snapshots WHERE study_run_id=?",
                (run["id"],),
            )
            con.commit()
        finally:
            con.close()

        payload = owner.get(
            f"/api/studies/{run['id']}/progress"
        ).json()

        self.assertEqual(payload["mode"], "live")
        self.assertEqual(payload["operational_state"], "running")
        self.assertEqual(payload["current_step_id"], "discover_content")
        self.assertIsNone(payload["next_retry_at"])
        self.assertIsNone(payload["action_required_code"])

    def test_missing_old_snapshot_is_rebuilt_once_with_exact_runtime_config(self):
        owner_id, owner = self._user_client()
        run = self._run(owner_id, run_target_size=None)
        con = db.connect()
        try:
            con.execute(
                "DELETE FROM study_progress_snapshots WHERE study_run_id=?",
                (run["id"],),
            )
            con.commit()
        finally:
            con.close()
        runtime = SimpleNamespace(
            config_version=CONFIG_VERSION,
            valid_persona_limit=10,
        )
        url = f"/api/studies/{run['id']}/progress"

        with patch(
            "api.studies.PipelineConfig.load_runtime", return_value=runtime
        ) as load_runtime:
            first = owner.get(url)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["sample"]["run_target"], 10)
        load_runtime.assert_called_once_with()
        with patch(
            "api.studies.PipelineConfig.load_runtime",
            side_effect=AssertionError("persisted snapshot must be reused"),
        ):
            second = owner.get(url)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json(), first.json())

    def test_retry_wait_is_live_and_exposes_only_safe_resume_time(self):
        owner_id, owner = self._user_client()
        run = self._run(owner_id, run_target_size=200)
        available_at = "2026-07-28T10:04:00+00:00"
        self._set_retry_wait(run["id"], available_at)

        payload = owner.get(
            f"/api/studies/{run['id']}/progress"
        ).json()

        self.assertEqual(payload["mode"], "live")
        self.assertEqual(payload["operational_state"], "retry_wait")
        self.assertEqual(payload["next_retry_at"], available_at)
        self.assertIsNone(payload["action_required_code"])
        serialized = json.dumps(payload).lower()
        for private in ("tikhub", "deepseek", "http_status", "checkpoint"):
            self.assertNotIn(private, serialized)

    def test_action_required_exposes_safe_action_without_private_diagnostics(self):
        owner_id, owner = self._user_client()
        run = self._run(owner_id, run_target_size=200)
        self._set_action_required(
            run["id"], "provider_authorization_required"
        )

        payload = owner.get(
            f"/api/studies/{run['id']}/progress"
        ).json()

        self.assertEqual(payload["mode"], "live")
        self.assertEqual(payload["operational_state"], "action_required")
        self.assertEqual(
            payload["action_required_code"],
            "service_recovery_required",
        )
        self.assertIsNone(payload["next_retry_at"])
        serialized = json.dumps(payload).lower()
        for private in ("tikhub", "deepseek", "http_status", "checkpoint"):
            self.assertNotIn(private, serialized)


if __name__ == "__main__":
    unittest.main(verbosity=2)
