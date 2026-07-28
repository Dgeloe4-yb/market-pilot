# -*- coding: utf-8 -*-
"""Persistent Study API contract tests. Run with: python test_study_api.py"""

import json
import os
import tempfile
import threading
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

import gate
import gov3_run
from api import app as app_mod
from api import db, product, security, studies
from research.config import ConfigNotCalibrated, PipelineConfig
from research.personas import PersonaService
from research.repository import StudyRepository


PUBLIC_STAGE = {
    "queued": "queued",
    "collecting": "collecting",
    "screening": "screening",
    "building_panel": "building_panel",
    "answering": "answering",
    "synthesizing": "generating_report",
    "report_ready": "report_ready",
    "cancel_requested": "cancelling",
    "cancelled": "cancelled",
    "failed": "failed",
}
PUBLIC_KEYS = {
    "id",
    "draft_id",
    "research_question",
    "status",
    "public_stage",
    "report_id",
    "error_code",
    "created_at",
    "updated_at",
    "completed_at",
}
FORBIDDEN_KEYS = {
    "query",
    "plan",
    "plan_json",
    "current_step",
    "config_version",
    "execution_mode",
    "idempotency_key",
    "lease_owner",
    "lease_expires_at",
    "heartbeat_at",
    "cancel_requested_at",
    "provider",
    "model",
    "cost",
    "tokens",
    "prompt",
    "reasoning_content",
    "candidate_count",
    "threshold",
}
PLAN = {
    "question": "How do buyers evaluate this service?",
    "sources": ["rednote"],
    "config_version": "realtime-pipeline-v3-resilient-candidate-1",
}


def _aware_now(offset_seconds=0):
    return datetime.now(timezone.utc) + timedelta(seconds=offset_seconds)


class StudyApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handle = tempfile.NamedTemporaryFile(
            prefix="mp-study-api-", suffix=".db", delete=False
        )
        handle.close()
        cls._db_path = handle.name
        cls._original_db_path = db.DB_PATH
        db.DB_PATH = cls._db_path
        db.init_db()
        cls.repo = StudyRepository(db.DB_PATH)

    @classmethod
    def tearDownClass(cls):
        db.DB_PATH = cls._original_db_path
        for suffix in ("", "-wal", "-shm"):
            path = cls._db_path + suffix
            if os.path.exists(path):
                os.remove(path)

    def _user_client(self):
        unique = uuid.uuid4().hex
        user_id = db.create_user(
            f"study-{unique}@example.test", "fixture", security.now_iso()
        )
        token = f"session-{unique}"
        db.create_session(token, user_id, security.now_iso(), security.future_iso(1))
        client = TestClient(app_mod.app)
        client.cookies.set("mp_session", token)
        return user_id, client

    def _ready_draft(
        self, user_id, query="fixture study", offset_seconds=0, plan=None
    ):
        draft = self.repo.create_draft(user_id, query, _aware_now(offset_seconds))
        plan = PLAN if plan is None else plan
        plan_json = json.dumps(
            plan, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        con = db.connect()
        try:
            con.execute(
                "UPDATE study_drafts SET status='plan_ready',plan_json=? WHERE id=?",
                (plan_json, draft["id"]),
            )
            con.commit()
        finally:
            con.close()
        return self.repo.get_draft_for_user(user_id, draft["id"])

    def _confirm(
        self, client, draft_id, key=None, mode="fixture", required_persona_ids=None
    ):
        return client.post(
            f"/api/studies/{draft_id}/confirm",
            json={
                "idempotency_key": key or f"client-submit-{uuid.uuid4().hex}",
                "execution_mode": mode,
                "required_persona_ids": required_persona_ids or [],
            },
        )

    def _custom_persona(self, user_id, name="Required custom persona"):
        service = PersonaService(db.DB_PATH)
        now = _aware_now().isoformat()
        draft = service.structure_custom(
            user_id,
            name,
            "A user-defined respondent required for this study.",
            ["The user explicitly supplied this fact."],
            now,
        )
        return service.confirm_custom(user_id, draft["id"], now)[0]

    def _set_run_state(self, run_id, status, error_code=None, report_id=None):
        con = db.connect()
        try:
            con.execute(
                "UPDATE study_runs SET status=?,current_step=?,error_code=?,report_id=? "
                "WHERE id=?",
                (status, status, error_code, report_id, run_id),
            )
            con.commit()
        finally:
            con.close()

    def test_router_is_registered_once_and_requires_authentication(self):
        matching = [
            route
            for route in app_mod.app.routes
            if getattr(route, "original_router", None) is studies.router
        ]
        self.assertEqual(len(matching), 1)
        fresh = TestClient(app_mod.app)
        self.assertEqual(fresh.get("/api/studies").status_code, 401)
        self.assertEqual(
            fresh.post(
                "/api/studies/not-owned/confirm",
                json={"idempotency_key": "client-submit-0001"},
            ).status_code,
            401,
        )

    def test_confirm_validates_body_ownership_readiness_and_candidate_gate(self):
        owner_id, owner = self._user_client()
        _other_id, other = self._user_client()
        ready = self._ready_draft(owner_id)

        self.assertEqual(
            other.post(
                f"/api/studies/{ready['id']}/confirm",
                json={
                    "idempotency_key": "client-submit-not-owner",
                    "execution_mode": "fixture",
                },
            ).status_code,
            404,
        )

        planning = self.repo.create_draft(owner_id, "not ready", _aware_now())
        not_ready = self._confirm(owner, planning["id"])
        self.assertEqual(not_ready.status_code, 409)
        self.assertEqual(self.repo.count_runs(owner_id), 0)

        production = owner.post(
            f"/api/studies/{ready['id']}/confirm",
            json={"idempotency_key": "client-submit-production-default"},
        )
        self.assertEqual(production.status_code, 409)
        self.assertEqual(production.json(), {"detail": "pipeline_config_not_calibrated"})
        self.assertEqual(self.repo.count_runs(owner_id), 0)

        for key in ("short", "x" * 129):
            response = owner.post(
                f"/api/studies/{ready['id']}/confirm",
                json={"idempotency_key": key, "execution_mode": "fixture"},
            )
            self.assertEqual(response.status_code, 422)
        invalid_mode = owner.post(
            f"/api/studies/{ready['id']}/confirm",
            json={
                "idempotency_key": "client-submit-invalid-mode",
                "execution_mode": "demo",
            },
        )
        self.assertEqual(invalid_mode.status_code, 422)
        unknown_field = owner.post(
            f"/api/studies/{ready['id']}/confirm",
            json={
                "idempotency_key": "client-submit-unknown-field",
                "execution_mode": "fixture",
                "provider": "must-not-be-accepted",
            },
        )
        self.assertEqual(unknown_field.status_code, 422)
        self.assertEqual(self.repo.count_runs(owner_id), 0)

    def test_confirm_uses_explicit_runtime_config_loader(self):
        user_id, client = self._user_client()
        ready = self._ready_draft(user_id, "runtime config")
        runtime = PipelineConfig.load()

        with patch.object(
            studies.PipelineConfig, "load_runtime", return_value=runtime
        ) as load_runtime, patch.object(
            studies.PipelineConfig,
            "load",
            side_effect=AssertionError("confirm must not bypass runtime config"),
        ):
            response = self._confirm(
                client,
                ready["id"],
                "client-submit-runtime-config-0001",
                mode="integration",
            )

        self.assertEqual(response.status_code, 201)
        load_runtime.assert_called_once_with()
        frozen = self.repo.get_run_for_user(user_id, response.json()["id"])
        self.assertEqual(
            frozen["run_target_size"],
            int(runtime.valid_persona_limit),
        )

    def test_confirm_is_idempotent_only_for_the_same_draft_plan_and_mode(self):
        user_id, client = self._user_client()
        first_draft = self._ready_draft(user_id, "first draft")
        second_draft = self._ready_draft(user_id, "second draft", 1)
        key = "client-submit-idempotent-0001"

        first = self._confirm(client, first_draft["id"], key)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(first.json()["status"], "queued")
        self.assertEqual(set(first.json()), PUBLIC_KEYS)

        repeated = self._confirm(client, first_draft["id"], key)
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(repeated.json()["id"], first.json()["id"])
        self.assertEqual(self.repo.count_runs(user_id), 1)

        different_draft = self._confirm(client, second_draft["id"], key)
        self.assertEqual(different_draft.status_code, 409)
        self.assertEqual(
            different_draft.json(), {"detail": "idempotency_key_conflict"}
        )
        different_mode = self._confirm(
            client, first_draft["id"], key, mode="integration"
        )
        self.assertEqual(different_mode.status_code, 409)
        self.assertEqual(different_mode.json(), {"detail": "idempotency_key_conflict"})
        self.assertEqual(self.repo.count_runs(user_id), 1)

    def test_confirm_freezes_owned_required_personas_and_rejects_selection_drift(self):
        user_id, client = self._user_client()
        required = self._custom_persona(user_id)
        draft = self._ready_draft(user_id, "required persona study")
        key = "client-submit-required-persona-0001"

        first = self._confirm(
            client,
            draft["id"],
            key,
            required_persona_ids=[required["persona_id"]],
        )

        self.assertEqual(first.status_code, 201)
        run = self.repo.get_run_for_user(user_id, first.json()["id"])
        self.assertEqual(
            json.loads(run["plan_json"])["required_persona_ids"],
            [required["persona_id"]],
        )
        replay = self._confirm(
            client,
            draft["id"],
            key,
            required_persona_ids=[required["persona_id"]],
        )
        self.assertEqual(replay.status_code, 200)
        drift = self._confirm(client, draft["id"], key, required_persona_ids=[])
        self.assertEqual(drift.status_code, 409)
        self.assertEqual(drift.json(), {"detail": "idempotency_key_conflict"})

    def test_required_persona_final_validation_runs_inside_freeze_transaction(self):
        user_id, client = self._user_client()
        required = self._custom_persona(user_id, "Atomically required persona")
        draft = self._ready_draft(user_id, "atomic required selection")
        observed_transactions = []
        original = StudyRepository._validate_required_personas

        def observe(con, owner_id, persona_ids, target_size):
            observed_transactions.append(con.in_transaction)
            return original(con, owner_id, persona_ids, target_size)

        with patch.object(
            StudyRepository,
            "_validate_required_personas",
            side_effect=observe,
        ):
            response = self._confirm(
                client,
                draft["id"],
                required_persona_ids=[required["persona_id"]],
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(observed_transactions, [True])

    def test_confirm_rejects_unowned_or_duplicate_required_personas(self):
        owner_id, owner = self._user_client()
        other_id, _other = self._user_client()
        unowned = self._custom_persona(other_id, "Another user's persona")
        draft = self._ready_draft(owner_id, "ownership protected selection")

        unavailable = self._confirm(
            owner,
            draft["id"],
            required_persona_ids=[unowned["persona_id"]],
        )
        self.assertEqual(unavailable.status_code, 422)
        self.assertEqual(
            unavailable.json(), {"detail": "required_persona_unavailable"}
        )
        duplicate = self._confirm(
            owner,
            draft["id"],
            required_persona_ids=[unowned["persona_id"], unowned["persona_id"]],
        )
        self.assertEqual(duplicate.status_code, 422)
        self.assertEqual(
            duplicate.json(), {"detail": "required_persona_duplicate"}
        )
        self.assertEqual(self.repo.count_runs(owner_id), 0)

    def test_first_confirm_rejects_a_stale_frozen_config_snapshot(self):
        user_id, client = self._user_client()
        stale_plan = dict(PLAN)
        stale_plan["config_version"] = "realtime-pipeline-v0-stale"
        draft = self._ready_draft(user_id, plan=stale_plan)

        response = self._confirm(client, draft["id"])

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json(), {"detail": "pipeline_config_stale"})
        self.assertEqual(self.repo.count_runs(user_id), 0)
        persisted = self.repo.get_draft_for_user(user_id, draft["id"])
        self.assertEqual(json.loads(persisted["plan_json"]), stale_plan)

    def test_confirm_rejects_a_plan_changed_between_read_and_atomic_confirm(self):
        user_id, client = self._user_client()
        frozen_plan = dict(PLAN)
        draft = self._ready_draft(user_id, "frozen plan", plan=frozen_plan)
        submitted_plan = dict(frozen_plan)
        submitted_plan["question"] = "different plan snapshot"
        real_repo = StudyRepository(db.DB_PATH)

        class StaleDraftView:
            def get_draft_for_user(self, owner_id, draft_id):
                visible = real_repo.get_draft_for_user(owner_id, draft_id)
                visible = dict(visible)
                visible["plan_json"] = json.dumps(
                    submitted_plan,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                return visible

            def __getattr__(self, name):
                return getattr(real_repo, name)

        with patch.object(studies, "_repository", return_value=StaleDraftView()):
            response = self._confirm(client, draft["id"])

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json(), {"detail": "study_plan_mismatch"})
        self.assertEqual(self.repo.count_runs(user_id), 0)
        persisted = self.repo.get_draft_for_user(user_id, draft["id"])
        self.assertEqual(json.loads(persisted["plan_json"]), frozen_plan)

    def test_exact_replay_precedes_current_config_gate_and_validates_contract(self):
        user_id, client = self._user_client()
        first_draft = self._ready_draft(user_id, "replay source")
        second_draft = self._ready_draft(user_id, "different source", 1)
        key = "client-submit-config-drift-0001"
        first = self._confirm(client, first_draft["id"], key)
        self.assertEqual(first.status_code, 201)

        def reject_current_mode(_mode):
            raise ConfigNotCalibrated("current config is no longer allowed")

        drifted = SimpleNamespace(
            config_version="realtime-pipeline-v2-uncalibrated",
            assert_mode_allowed=reject_current_mode,
        )
        with patch.object(studies.PipelineConfig, "load_runtime", return_value=drifted):
            repeated = self._confirm(client, first_draft["id"], key)
            different_draft = self._confirm(client, second_draft["id"], key)
            different_mode = self._confirm(
                client, first_draft["id"], key, mode="integration"
            )

        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(repeated.json()["id"], first.json()["id"])
        self.assertEqual(different_draft.status_code, 409)
        self.assertEqual(
            different_draft.json(), {"detail": "idempotency_key_conflict"}
        )
        self.assertEqual(different_mode.status_code, 409)
        self.assertEqual(different_mode.json(), {"detail": "idempotency_key_conflict"})
        self.assertEqual(self.repo.count_runs(user_id), 1)

    def test_gate_failure_rechecks_a_concurrently_created_exact_submission(self):
        user_id, client = self._user_client()
        draft = self._ready_draft(user_id, "gate race")
        key = "client-submit-gate-race-0001"
        repo = StudyRepository(db.DB_PATH)

        class RacingConfig:
            config_version = PLAN["config_version"]

            def assert_mode_allowed(self, mode):
                repo.confirm_draft(
                    user_id,
                    draft["id"],
                    PLAN,
                    key,
                    mode,
                    _aware_now(),
                )
                raise ConfigNotCalibrated("lost gate race")

        with patch.object(
            studies.PipelineConfig, "load_runtime", return_value=RacingConfig()
        ):
            response = self._confirm(client, draft["id"], key)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.repo.count_runs(user_id), 1)
        self.assertEqual(
            response.json()["id"],
            self.repo.get_run_by_idempotency_for_user(user_id, key)["id"],
        )

    def test_two_connections_confirm_one_draft_as_created_then_replayed(self):
        user_id, first_client = self._user_client()
        second_client = TestClient(app_mod.app)
        second_client.cookies.set(
            "mp_session", first_client.cookies.get("mp_session")
        )
        draft = self._ready_draft(user_id, "concurrent confirmation")
        key = "client-submit-concurrent-0001"
        barrier = threading.Barrier(2)
        responses = []
        errors = []

        def submit(client):
            try:
                barrier.wait(timeout=5)
                responses.append(self._confirm(client, draft["id"], key))
            except BaseException as exc:
                errors.append(exc)

        threads = [
            threading.Thread(target=submit, args=(client,))
            for client in (first_client, second_client)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(errors, [])
        self.assertEqual(sorted(response.status_code for response in responses), [200, 201])
        self.assertEqual(len({response.json()["id"] for response in responses}), 1)
        self.assertEqual(self.repo.count_runs(user_id), 1)

    def test_confirm_does_not_start_worker_thread_or_provider(self):
        user_id, client = self._user_client()
        draft = self._ready_draft(user_id)
        with patch.object(
            gov3_run,
            "run_with_progress",
            side_effect=AssertionError("legacy research execution must not run"),
        ) as legacy_run, patch.object(
            product,
            "threading",
            SimpleNamespace(
                Thread=lambda *args, **kwargs: (_ for _ in ()).throw(
                    AssertionError("research thread must not be created")
                )
            ),
        ):
            response = self._confirm(client, draft["id"])
        self.assertEqual(response.status_code, 201)
        legacy_run.assert_not_called()
        self.assertEqual(self.repo.count_provider_calls(response.json()["id"]), 0)

    def test_detail_and_list_are_owner_scoped_newest_first_and_public_only(self):
        user_id, client = self._user_client()
        _other_id, other = self._user_client()
        first = self._confirm(client, self._ready_draft(user_id, "first")["id"])
        second = self._confirm(
            client, self._ready_draft(user_id, "second", 1)["id"]
        )
        hidden = self._confirm(
            other, self._ready_draft(_other_id, "hidden", 2)["id"]
        )
        self.assertEqual((first.status_code, second.status_code, hidden.status_code), (201, 201, 201))

        listing = client.get("/api/studies")
        self.assertEqual(listing.status_code, 200)
        studies = listing.json()["studies"]
        self.assertEqual(
            [item["id"] for item in studies],
            [second.json()["id"], first.json()["id"]],
        )
        self.assertNotIn(hidden.json()["id"], [item["id"] for item in studies])
        for item in studies:
            self.assertEqual(set(item), PUBLIC_KEYS)
            self.assertTrue(FORBIDDEN_KEYS.isdisjoint(item))

        detail = client.get(f"/api/studies/{first.json()['id']}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(set(detail.json()), PUBLIC_KEYS)
        self.assertEqual(detail.json()["research_question"], PLAN["question"])
        self.assertTrue(FORBIDDEN_KEYS.isdisjoint(detail.json()))
        self.assertEqual(
            other.get(f"/api/studies/{first.json()['id']}").status_code, 404
        )
        self.assertEqual(client.get("/api/studies/missing").status_code, 404)

    def test_public_stage_map_is_exact_and_nonterminal_error_is_suppressed(self):
        user_id, client = self._user_client()
        created = self._confirm(client, self._ready_draft(user_id)["id"])
        self.assertEqual(created.status_code, 201)
        run_id = created.json()["id"]
        for status, public_stage in PUBLIC_STAGE.items():
            error_code = "provider_unavailable" if status == "failed" else "stale_internal_error"
            self._set_run_state(run_id, status, error_code=error_code)
            response = client.get(f"/api/studies/{run_id}")
            self.assertEqual(response.status_code, 200)
            payload = response.json()
            self.assertEqual(payload["public_stage"], public_stage)
            self.assertEqual(
                payload["error_code"],
                "provider_unavailable" if status == "failed" else None,
            )
            serialized = json.dumps(payload, ensure_ascii=False)
            self.assertNotIn("stale_internal_error", serialized)

        self._set_run_state(run_id, "failed", error_code="api key leaked here")
        unsafe = client.get(f"/api/studies/{run_id}").json()
        self.assertEqual(unsafe["error_code"], "unknown")
        self.assertNotIn("api key", json.dumps(unsafe).lower())

        public_codes = {
            "timeout",
            "rate_limited",
            "authentication_failed",
            "payment_or_quota_exhausted",
            "provider_unavailable",
            "invalid_response",
            "content_unavailable",
            "no_valid_persona",
            "no_successful_response",
            "cancelled",
            "unknown",
        }
        for error_code in public_codes:
            self._set_run_state(run_id, "failed", error_code=error_code)
            payload = client.get(f"/api/studies/{run_id}").json()
            self.assertEqual(payload["error_code"], error_code)

        for internal_code in (
            "missing_step",
            "handler_unavailable",
            "orphaned_reservation",
            "budget_exceeded",
        ):
            self._set_run_state(run_id, "failed", error_code=internal_code)
            payload = client.get(f"/api/studies/{run_id}").json()
            self.assertEqual(payload["error_code"], "unknown")
            self.assertNotIn(internal_code, json.dumps(payload))

    def test_cancel_is_owner_scoped_idempotent_and_rejects_terminal_runs(self):
        user_id, client = self._user_client()
        _other_id, other = self._user_client()
        created = self._confirm(client, self._ready_draft(user_id)["id"])
        self.assertEqual(created.status_code, 201)
        run_id = created.json()["id"]

        self.assertEqual(other.post(f"/api/studies/{run_id}/cancel").status_code, 404)
        first = client.post(f"/api/studies/{run_id}/cancel")
        self.assertEqual(first.status_code, 202)
        self.assertEqual((first.json()["status"], first.json()["public_stage"]), ("cancel_requested", "cancelling"))
        repeated = client.post(f"/api/studies/{run_id}/cancel")
        self.assertEqual(repeated.status_code, 202)
        self.assertEqual(repeated.json()["id"], run_id)
        self.assertEqual(client.post("/api/studies/missing/cancel").status_code, 404)

        terminal = self._confirm(
            client, self._ready_draft(user_id, "terminal", 1)["id"]
        )
        self._set_run_state(terminal.json()["id"], "report_ready")
        self.assertEqual(
            client.post(f"/api/studies/{terminal.json()['id']}/cancel").status_code,
            409,
        )

    def test_resume_is_owner_scoped_and_only_requeues_action_required_collection(self):
        user_id, client = self._user_client()
        _other_id, other = self._user_client()
        runtime = SimpleNamespace(
            config_version=PLAN["config_version"],
            panel=SimpleNamespace(target_size=200),
            valid_persona_limit=10,
            assert_mode_allowed=lambda _mode: None,
        )
        with patch(
            "api.studies.PipelineConfig.load_runtime",
            return_value=runtime,
        ):
            created = self._confirm(client, self._ready_draft(user_id)["id"])
        self.assertEqual(created.status_code, 201)
        run_id = created.json()["id"]
        now = _aware_now().isoformat()
        con = db.connect()
        try:
            con.execute(
                "UPDATE study_runs SET status='collecting',"
                "current_step='collecting',action_required_code=?,"
                "action_required_at=?,updated_at=? WHERE id=?",
                ("provider_payment_required", now, now, run_id),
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
                    "provider_payment_required",
                    now,
                    now,
                ),
            )
            con.commit()
        finally:
            con.close()

        self.assertEqual(
            other.post(f"/api/studies/{run_id}/resume").status_code,
            404,
        )
        resumed = client.post(f"/api/studies/{run_id}/resume")
        self.assertEqual(resumed.status_code, 202)
        self.assertEqual(resumed.json()["id"], run_id)
        progress = client.get(f"/api/studies/{run_id}/progress").json()
        self.assertEqual(progress["operational_state"], "retry_wait")
        self.assertIsNotNone(progress["next_retry_at"])
        self.assertIsNone(progress["action_required_code"])
        self.assertEqual(
            client.post(f"/api/studies/{run_id}/resume").status_code,
            409,
        )

    def test_resume_rejects_normal_and_terminal_runs(self):
        user_id, client = self._user_client()
        runtime = SimpleNamespace(
            config_version=PLAN["config_version"],
            panel=SimpleNamespace(target_size=200),
            valid_persona_limit=10,
            assert_mode_allowed=lambda _mode: None,
        )
        with patch(
            "api.studies.PipelineConfig.load_runtime",
            return_value=runtime,
        ):
            normal = self._confirm(
                client,
                self._ready_draft(user_id, "normal resume rejection")["id"],
            )
            terminal = self._confirm(
                client,
                self._ready_draft(
                    user_id, "terminal resume rejection", 1
                )["id"],
            )
        self.assertEqual(normal.status_code, 201)
        self.assertEqual(terminal.status_code, 201)
        self.assertEqual(
            client.post(
                f"/api/studies/{normal.json()['id']}/resume"
            ).status_code,
            409,
        )
        self._set_run_state(terminal.json()["id"], "failed", "unknown")
        self.assertEqual(
            client.post(
                f"/api/studies/{terminal.json()['id']}/resume"
            ).status_code,
            409,
        )

    def test_legacy_run_creates_only_a_planning_draft_and_job_reads_persisted_run(self):
        user_id, client = self._user_client()
        _other_id, other = self._user_client()

        thread_calls = []

        class RecordingThread:
            def __init__(self, *args, **kwargs):
                thread_calls.append((args, kwargs))

            def start(self):
                return None

        with patch.object(gate, "route", return_value={"kind": "pass", "message": ""}) as route, patch.object(
            gov3_run,
            "run_with_progress",
            side_effect=AssertionError("legacy gov3 execution must not run"),
        ) as legacy_run, patch.object(
            product, "threading", SimpleNamespace(Thread=RecordingThread)
        ):
            response = client.get("/api/run?q=Any+brand+research&locale=fr")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "kind": "plan_required",
                "draft_id": response.json().get("draft_id"),
                "status": "planning",
            },
        )
        self.assertNotIn("job_id", response.json())
        draft = self.repo.get_draft_for_user(user_id, response.json()["draft_id"])
        self.assertEqual((draft["status"], draft["query"]), ("planning", "Any brand research"))
        self.assertEqual(thread_calls, [])
        route.assert_not_called()
        legacy_run.assert_not_called()

        ready = self._ready_draft(user_id, "persistent job")
        created = self._confirm(client, ready["id"])
        job = client.get(f"/api/job?id={created.json()['id']}")
        self.assertEqual(job.status_code, 200)
        self.assertEqual(job.json()["id"], created.json()["id"])
        self.assertEqual(set(job.json()), PUBLIC_KEYS)
        self.assertEqual(other.get(f"/api/job?id={created.json()['id']}").json(), {"status": "unknown"})
        self.assertEqual(client.get("/api/job?id=missing").json(), {"status": "unknown"})


if __name__ == "__main__":
    unittest.main()
