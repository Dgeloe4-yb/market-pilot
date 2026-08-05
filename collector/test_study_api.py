# -*- coding: utf-8 -*-
"""Persistent Study API contract tests. Run with: python test_study_api.py"""

import hashlib
import json
import os
import sqlite3
import tempfile
import threading
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

import gate
import gov3_run
from api import app as app_mod
from api import db, product, security, studies
from research.config import ConfigNotCalibrated, PipelineConfig
from research.budget_authority import (
    ActiveRunConflict,
    ActivationExpired,
    BudgetAuthorityError,
    BudgetAuthorityIntegrityError,
)
from research.personas import PersonaService
from research.repository import StudyRepository
from research.state import InvalidTransition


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
    "config_version": "realtime-pipeline-v3-continuous-run-1",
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
                mode="fixture",
            )

        self.assertEqual(response.status_code, 201)
        load_runtime.assert_called_once_with()
        frozen = self.repo.get_run_for_user(user_id, response.json()["id"])
        self.assertEqual(
            frozen["run_target_size"],
            int(runtime.valid_persona_limit),
        )

    def test_v3_integration_confirms_without_v5_budget_authority(self):
        user_id, client = self._user_client()
        ready = self._ready_draft(user_id, "v3 local integration")
        runtime = PipelineConfig.load()

        with patch.object(
            studies.PipelineConfig, "load_runtime", return_value=runtime
        ), patch.object(
            studies,
            "_open_creation_authority",
            side_effect=BudgetAuthorityError("v5 authority is unavailable"),
        ):
            response = self._confirm(
                client,
                ready["id"],
                "client-submit-v3-integration-0001",
                mode="integration",
            )

        self.assertEqual(201, response.status_code, response.json())
        run = self.repo.get_run_for_user(user_id, response.json()["id"])
        self.assertEqual("queued", run["status"])
        self.assertEqual("integration", run["execution_mode"])

    def test_integration_confirm_uses_creation_saga_and_never_legacy_confirm(self):
        user_id, client = self._user_client()
        plan = dict(PLAN)
        plan["config_version"] = "realtime-pipeline-v5-api-saga"
        plan["output_locale"] = "en"
        draft = self._ready_draft(user_id, "api saga", plan=plan)
        live_budget = SimpleNamespace(
            hard_tikhub_cost_microusd=7_000_000,
            provider_spend_guard_mode="certified_request_maximum",
        )
        runtime = SimpleNamespace(
            schema_version=5,
            config_version=plan["config_version"],
            panel=SimpleNamespace(target_size=200),
            valid_persona_limit=200,
            live_budget=live_budget,
            assert_mode_allowed=lambda _mode: None,
        )
        fake_run = {
            "id": "saga-run-1",
            "draft_id": draft["id"],
            "plan_json": json.dumps(plan),
            "status": "queued",
            "report_id": None,
            "error_code": None,
            "created_at": security.now_iso(),
            "updated_at": security.now_iso(),
            "completed_at": None,
            "_created": True,
        }

        class Authority:
            def resolve_preflight_registration(self, *_args):
                return "registration-api-saga"

            def activate_run(self, intent_id, _now):
                return {
                    "creation_request_id": intent_id,
                    "activation_id": "activation-api-saga",
                    "activation_receipt_id": "receipt-api-saga",
                }

        with patch.object(
            studies.PipelineConfig, "load_runtime", return_value=runtime
        ), patch.object(
            studies, "_open_creation_authority", return_value=Authority()
        ), patch.object(
            StudyRepository,
            "confirm_draft",
            side_effect=AssertionError("integration must not call legacy confirm"),
        ), patch.object(
            StudyRepository,
            "prepare_study_creation_intent",
            return_value="intent-api-saga",
        ), patch.object(
            StudyRepository,
            "get_study_creation_intent_outcome",
            return_value=None,
        ), patch.object(
            StudyRepository,
            "promote_activated_study",
            return_value=fake_run,
        ) as promote:
            response = self._confirm(
                client,
                draft["id"],
                "client-submit-api-saga-0001",
                mode="integration",
            )

        self.assertEqual(201, response.status_code)
        promote.assert_called_once()

    def test_integration_confirm_reconciles_terminal_active_run_and_retries_once(self):
        user_id, client = self._user_client()
        plan = dict(PLAN)
        plan["config_version"] = "realtime-pipeline-v5-api-terminal-recovery"
        plan["output_locale"] = "en"
        draft = self._ready_draft(user_id, "api terminal recovery", plan=plan)
        runtime = SimpleNamespace(
            schema_version=5,
            config_version=plan["config_version"],
            panel=SimpleNamespace(target_size=200),
            valid_persona_limit=200,
            live_budget=SimpleNamespace(
                hard_tikhub_cost_microusd=7_000_000,
                provider_spend_guard_mode="certified_request_maximum",
            ),
            assert_mode_allowed=lambda _mode: None,
        )
        fake_run = {
            "id": "saga-run-terminal-recovery",
            "draft_id": draft["id"],
            "plan_json": json.dumps(plan),
            "status": "queued",
            "report_id": None,
            "error_code": None,
            "created_at": security.now_iso(),
            "updated_at": security.now_iso(),
            "completed_at": None,
            "_created": True,
        }

        class Authority:
            activate_calls = 0
            reconcile_calls = 0

            def resolve_preflight_registration(self, *_args):
                return "registration-api-terminal-recovery"

            def activate_run(self, intent_id, _now):
                self.activate_calls += 1
                if self.activate_calls == 1:
                    raise ActiveRunConflict("terminal Run still owns the slot")
                return {
                    "creation_request_id": intent_id,
                    "activation_id": "activation-api-terminal-recovery",
                    "activation_receipt_id": "receipt-api-terminal-recovery",
                }

            def reconcile_terminal_active_run(self, _now):
                self.reconcile_calls += 1
                return {"activation_id": "prior-terminal-activation"}

        authority = Authority()
        with patch.object(
            studies.PipelineConfig, "load_runtime", return_value=runtime
        ), patch.object(
            studies, "_open_creation_authority", return_value=authority
        ), patch.object(
            StudyRepository,
            "prepare_study_creation_intent",
            return_value="intent-api-terminal-recovery",
        ), patch.object(
            StudyRepository,
            "get_study_creation_intent_outcome",
            return_value=None,
        ), patch.object(
            StudyRepository,
            "promote_activated_study",
            return_value=fake_run,
        ) as promote, patch.object(
            StudyRepository,
            "finalize_study_creation_intent",
            side_effect=AssertionError(
                "a recovered terminal slot must not reject the new intent"
            ),
        ):
            response = self._confirm(
                client,
                draft["id"],
                "client-submit-api-terminal-recovery-0001",
                mode="integration",
            )

        self.assertEqual(201, response.status_code, response.json())
        self.assertEqual(2, authority.activate_calls)
        self.assertEqual(1, authority.reconcile_calls)
        promote.assert_called_once()

    def test_integration_confirm_retries_terminal_recovery_only_once(self):
        user_id, client = self._user_client()
        plan = dict(PLAN)
        plan["config_version"] = "realtime-pipeline-v5-api-terminal-retry-limit"
        plan["output_locale"] = "en"
        draft = self._ready_draft(user_id, "api terminal retry limit", plan=plan)
        runtime = SimpleNamespace(
            schema_version=5,
            config_version=plan["config_version"],
            panel=SimpleNamespace(target_size=200),
            valid_persona_limit=200,
            live_budget=SimpleNamespace(
                hard_tikhub_cost_microusd=7_000_000,
                provider_spend_guard_mode="certified_request_maximum",
            ),
            assert_mode_allowed=lambda _mode: None,
        )

        class Authority:
            activate_calls = 0
            reconcile_calls = 0

            def resolve_preflight_registration(self, *_args):
                return "registration-api-terminal-retry-limit"

            def activate_run(self, _intent_id, _now):
                self.activate_calls += 1
                raise ActiveRunConflict("active slot remains occupied")

            def reconcile_terminal_active_run(self, _now):
                self.reconcile_calls += 1
                return {"activation_id": "prior-terminal-activation"}

        authority = Authority()
        with patch.object(
            studies.PipelineConfig, "load_runtime", return_value=runtime
        ), patch.object(
            studies, "_open_creation_authority", return_value=authority
        ), patch.object(
            StudyRepository,
            "prepare_study_creation_intent",
            return_value="intent-api-terminal-retry-limit",
        ), patch.object(
            StudyRepository,
            "get_study_creation_intent_outcome",
            return_value=None,
        ), patch.object(
            StudyRepository, "finalize_study_creation_intent"
        ) as finalize:
            response = self._confirm(
                client,
                draft["id"],
                "client-submit-api-terminal-retry-limit-0001",
                mode="integration",
            )

        self.assertEqual(409, response.status_code, response.json())
        self.assertEqual("study_in_progress", response.json()["detail"])
        self.assertEqual(2, authority.activate_calls)
        self.assertEqual(1, authority.reconcile_calls)
        finalize.assert_called_once()

    def test_creation_refreshes_clock_and_rejects_proof_crossing_promotion_horizon(self):
        user_id, client = self._user_client()
        plan = dict(PLAN)
        plan["config_version"] = "realtime-pipeline-v5-api-fresh-clock"
        plan["output_locale"] = "en"
        draft = self._ready_draft(user_id, "api fresh clock", plan=plan)
        runtime = SimpleNamespace(
            schema_version=5,
            config_version=plan["config_version"],
            panel=SimpleNamespace(target_size=200),
            valid_persona_limit=200,
            live_budget=SimpleNamespace(
                hard_tikhub_cost_microusd=7_000_000,
                provider_spend_guard_mode="certified_request_maximum",
            ),
            assert_mode_allowed=lambda _mode: None,
        )
        base = datetime(2026, 7, 30, tzinfo=timezone.utc)
        moments = [
            base,
            base,
            base + timedelta(milliseconds=100),
            base + timedelta(milliseconds=500),
            base + timedelta(seconds=2),
            base + timedelta(seconds=3),
            base + timedelta(seconds=4),
        ]
        proof_valid_until = base + timedelta(seconds=601)
        observed = {}

        def parse_utc(value):
            return datetime.fromisoformat(value.replace("Z", "+00:00"))

        class Authority:
            def resolve_preflight_registration(self, _path, _config_digest, now):
                observed["resolve"] = parse_utc(now)
                if proof_valid_until <= observed["resolve"] + timedelta(seconds=600):
                    raise ActivationExpired("proof expired before intent")
                return "registration-api-fresh-clock"

            def activate_run(self, intent_id, now):
                observed["activate"] = parse_utc(now)
                if proof_valid_until <= observed["activate"] + timedelta(seconds=600):
                    raise ActivationExpired("proof expired before activation")
                return {
                    "creation_request_id": intent_id,
                    "activation_id": "activation-api-fresh-clock",
                    "activation_receipt_id": "receipt-api-fresh-clock",
                }

            def abort_expired_activation(self, intent_id, now):
                observed["abort"] = parse_utc(now)
                return {
                    "creation_request_id": intent_id,
                    "abort_id": "abort-api-fresh-clock",
                }

        authority = Authority()

        def open_authority(now):
            observed["open"] = parse_utc(now)
            return authority

        def promote(_repo_self, _intent_id, _receipt_id, now):
            observed["promote"] = now
            if proof_valid_until <= now + timedelta(seconds=600):
                raise ActivationExpired("proof expired before promotion")
            raise AssertionError("promotion must fail at the fresh clock boundary")

        before = self.repo.count_runs(user_id)
        with patch.object(
            studies.PipelineConfig, "load_runtime", return_value=runtime
        ), patch.object(
            studies, "_now", side_effect=moments
        ) as clock, patch.object(
            studies, "_open_creation_authority", side_effect=open_authority
        ), patch.object(
            StudyRepository,
            "prepare_study_creation_intent",
            return_value="intent-api-fresh-clock",
        ) as prepare, patch.object(
            StudyRepository,
            "get_study_creation_intent_outcome",
            return_value=None,
        ), patch.object(
            StudyRepository,
            "promote_activated_study",
            autospec=True,
            side_effect=promote,
        ), patch.object(
            StudyRepository, "finalize_study_creation_intent"
        ) as finalize:
            response = self._confirm(
                client,
                draft["id"],
                "client-submit-api-fresh-clock-0001",
                mode="integration",
            )

        self.assertEqual(409, response.status_code)
        self.assertEqual(
            {"detail": "study_configuration_expired"}, response.json()
        )
        self.assertEqual(7, clock.call_count)
        self.assertEqual(moments[0], observed["open"])
        self.assertEqual(moments[1], observed["resolve"])
        self.assertEqual(moments[3], observed["activate"])
        self.assertEqual(moments[4], observed["promote"])
        self.assertEqual(moments[5], observed["abort"])
        self.assertEqual(moments[2], prepare.call_args.kwargs["now"])
        finalize.assert_called_once_with(
            "intent-api-fresh-clock",
            "configuration_expired",
            "activation_preflight_expired",
            moments[6],
        )
        self.assertEqual(before, self.repo.count_runs(user_id))

    def test_integration_missing_registration_safe_stops_with_zero_visible_run(self):
        user_id, client = self._user_client()
        plan = dict(PLAN)
        plan["config_version"] = "realtime-pipeline-v5-api-safe-stop"
        plan["output_locale"] = "en"
        draft = self._ready_draft(user_id, "api safe stop", plan=plan)
        runtime = SimpleNamespace(
            schema_version=5,
            config_version=plan["config_version"],
            panel=SimpleNamespace(target_size=200),
            valid_persona_limit=200,
            live_budget=SimpleNamespace(
                hard_tikhub_cost_microusd=7_000_000,
                provider_spend_guard_mode="certified_request_maximum",
            ),
            assert_mode_allowed=lambda _mode: None,
        )

        class MissingRegistration:
            def resolve_preflight_registration(self, *_args):
                raise studies.BudgetAuthorityError("no valid registration")

            def activate_run(self, *_args):
                raise AssertionError(
                    "missing preflight registration must stop before activation"
                )

        before = self.repo.count_runs(user_id)
        with patch.object(
            studies.PipelineConfig, "load_runtime", return_value=runtime
        ), patch.object(
            studies,
            "_open_creation_authority",
            return_value=MissingRegistration(),
        ), patch.object(
            StudyRepository,
            "confirm_draft",
            side_effect=AssertionError("integration must not call legacy confirm"),
        ), patch.object(
            StudyRepository,
            "prepare_study_creation_intent",
            side_effect=AssertionError(
                "missing preflight registration must stop before intent creation"
            ),
        ):
            response = self._confirm(
                client,
                draft["id"],
                "client-submit-api-safe-stop-0001",
                mode="integration",
            )

        self.assertEqual(409, response.status_code)
        self.assertEqual({"detail": "study_preflight_unavailable"}, response.json())
        self.assertEqual(before, self.repo.count_runs(user_id))

    def test_retry_after_activation_expiry_reuses_intent_before_registration_lookup(self):
        user_id, client = self._user_client()
        plan = dict(PLAN)
        plan["config_version"] = "realtime-pipeline-v5-api-expired-retry"
        plan["output_locale"] = "en"
        draft = self._ready_draft(user_id, "expired activation retry", plan=plan)
        key = "client-submit-api-expired-retry-0001"
        frozen_plan = dict(plan)
        frozen_plan["required_persona_ids"] = []
        intent = {
            "creation_request_id": "intent-api-expired-retry",
            "user_id": user_id,
            "draft_id": draft["id"],
            "idempotency_key": key,
            "execution_mode": "integration",
            "plan_json": json.dumps(
                frozen_plan,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
        }
        runtime = SimpleNamespace(
            schema_version=5,
            config_version=plan["config_version"],
            panel=SimpleNamespace(target_size=200),
            valid_persona_limit=200,
            live_budget=SimpleNamespace(
                hard_tikhub_cost_microusd=7_000_000,
                provider_spend_guard_mode="certified_request_maximum",
            ),
            assert_mode_allowed=lambda _mode: None,
        )

        class ExpiredActivationAuthority:
            resolve_calls = 0
            abort_calls = 0

            def resolve_preflight_registration(self, *_args):
                self.resolve_calls += 1
                raise BudgetAuthorityError("current registration is unavailable")

            def activate_run(self, creation_request_id, _now):
                self.asserted_creation_request_id = creation_request_id
                raise ActivationExpired("original activation expired")

            def abort_expired_activation(self, creation_request_id, _now):
                self.abort_calls += 1
                self.asserted_abort_request_id = creation_request_id
                return {"abort_id": "abort-api-expired-retry"}

        authority = ExpiredActivationAuthority()
        with patch.object(
            studies.PipelineConfig, "load_runtime", return_value=runtime
        ), patch.object(
            studies, "_open_creation_authority", return_value=authority
        ), patch.object(
            StudyRepository,
            "get_study_creation_intent_for_submission",
            return_value=intent,
            create=True,
        ), patch.object(
            StudyRepository,
            "get_study_creation_intent_outcome",
            return_value=None,
        ), patch.object(
            StudyRepository, "finalize_study_creation_intent"
        ) as finalize:
            response = self._confirm(client, draft["id"], key, mode="integration")

        self.assertEqual(409, response.status_code)
        self.assertEqual(
            {"detail": "study_configuration_expired"}, response.json()
        )
        self.assertEqual(0, authority.resolve_calls)
        self.assertEqual(1, authority.abort_calls)
        self.assertEqual(
            intent["creation_request_id"], authority.asserted_creation_request_id
        )
        finalize.assert_called_once_with(
            intent["creation_request_id"],
            "configuration_expired",
            "preflight_registration_expired",
            unittest.mock.ANY,
        )

    def test_creation_integrity_error_is_not_downgraded_or_leaked(self):
        user_id, client = self._user_client()
        plan = dict(PLAN)
        plan["config_version"] = "realtime-pipeline-v5-api-integrity"
        plan["output_locale"] = "en"
        draft = self._ready_draft(user_id, "integrity failure", plan=plan)
        runtime = SimpleNamespace(
            schema_version=5,
            config_version=plan["config_version"],
            panel=SimpleNamespace(target_size=200),
            valid_persona_limit=200,
            live_budget=SimpleNamespace(
                hard_tikhub_cost_microusd=7_000_000,
                provider_spend_guard_mode="certified_request_maximum",
            ),
            assert_mode_allowed=lambda _mode: None,
        )

        class CorruptAuthority:
            def resolve_preflight_registration(self, *_args):
                return "registration-api-integrity"

            def activate_run(self, *_args):
                raise BudgetAuthorityIntegrityError(
                    "secret authority path and tamper diagnostics"
                )

        with patch.object(
            studies.PipelineConfig, "load_runtime", return_value=runtime
        ), patch.object(
            studies, "_open_creation_authority", return_value=CorruptAuthority()
        ), patch.object(
            StudyRepository,
            "get_study_creation_intent_for_submission",
            return_value=None,
            create=True,
        ), patch.object(
            StudyRepository,
            "prepare_study_creation_intent",
            return_value="intent-api-integrity",
        ), patch.object(
            StudyRepository,
            "get_study_creation_intent_outcome",
            return_value=None,
        ), patch.object(
            StudyRepository,
            "finalize_study_creation_intent",
            side_effect=AssertionError("integrity failure must not be finalized"),
        ), patch.object(
            StudyRepository,
            "promote_activated_study",
            side_effect=AssertionError("integrity failure must not be promoted"),
        ):
            response = self._confirm(
                client,
                draft["id"],
                "client-submit-api-integrity-0001",
                mode="integration",
            )

        self.assertEqual(503, response.status_code)
        self.assertEqual(
            {"detail": "study_creation_integrity_failure"}, response.json()
        )
        self.assertNotIn("secret", response.text)
        self.assertNotIn("tamper", response.text)

    def test_resolve_then_missing_metadata_prepare_safe_stops_with_zero_work(self):
        handle = tempfile.NamedTemporaryFile(
            prefix="mp-study-api-prepare-integrity-",
            suffix=".db",
            delete=False,
        )
        handle.close()
        isolated_path = handle.name
        original_path = db.DB_PATH
        try:
            db.DB_PATH = isolated_path
            db.init_db()
            repository = StudyRepository(db.DB_PATH)
            unique = uuid.uuid4().hex
            user_id = db.create_user(
                f"study-integrity-{unique}@example.test",
                "fixture",
                security.now_iso(),
            )
            token = f"session-integrity-{unique}"
            db.create_session(
                token,
                user_id,
                security.now_iso(),
                security.future_iso(1),
            )
            client = TestClient(app_mod.app, raise_server_exceptions=False)
            client.cookies.set("mp_session", token)
            plan = dict(PLAN)
            plan["config_version"] = "realtime-pipeline-v5-api-prepare-integrity"
            plan["output_locale"] = "en"
            draft = repository.create_draft(
                user_id,
                "prepare integrity failure",
                _aware_now(),
            )
            plan_json = json.dumps(
                plan,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            con = db.connect()
            try:
                con.execute(
                    "UPDATE study_drafts SET status='plan_ready',plan_json=? "
                    "WHERE id=?",
                    (plan_json, draft["id"]),
                )
                canonical_path = os.path.normcase(str(Path(db.DB_PATH).resolve()))
                con.execute(
                    "INSERT INTO run_database_metadata("
                    "singleton,database_instance_id,canonical_path_digest,"
                    "schema_contract_version,created_at) VALUES(1,?,?,5,?)",
                    (
                        f"api-prepare-integrity-{uuid.uuid4().hex}",
                        hashlib.sha256(canonical_path.encode("utf-8")).hexdigest(),
                        security.now_iso(),
                    ),
                )
                con.commit()
                before = {
                    table: int(
                        con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    )
                    for table in (
                        "study_runs",
                        "study_steps",
                        "provider_call_intents",
                        "provider_calls",
                    )
                }
            finally:
                con.close()
            runtime = SimpleNamespace(
                schema_version=5,
                config_version=plan["config_version"],
                panel=SimpleNamespace(target_size=200),
                valid_persona_limit=200,
                live_budget=SimpleNamespace(
                    hard_tikhub_cost_microusd=7_000_000,
                    provider_spend_guard_mode="certified_request_maximum",
                ),
                assert_mode_allowed=lambda _mode: None,
            )

            class CorruptAfterResolve:
                def resolve_preflight_registration(self, *_args):
                    corrupt = sqlite3.connect(db.DB_PATH)
                    try:
                        corrupt.execute("DROP TABLE run_database_metadata")
                        corrupt.commit()
                    finally:
                        corrupt.close()
                    return "registration-api-prepare-integrity"

                def activate_run(self, *_args):
                    raise AssertionError(
                        "corrupt Run metadata must stop before activation"
                    )

            with patch.object(
                studies.PipelineConfig, "load_runtime", return_value=runtime
            ), patch.object(
                studies,
                "_open_creation_authority",
                return_value=CorruptAfterResolve(),
            ):
                response = self._confirm(
                    client,
                    draft["id"],
                    "client-submit-api-prepare-integrity-0001",
                    mode="integration",
                )

            self.assertEqual(503, response.status_code, response.text)
            self.assertEqual(
                {"detail": "study_creation_integrity_failure"}, response.json()
            )
            con = db.connect()
            try:
                after = {
                    table: int(
                        con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    )
                    for table in before
                }
            finally:
                con.close()
            self.assertEqual(before, after)
        finally:
            db.DB_PATH = original_path
            for suffix in ("", "-wal", "-shm"):
                path = isolated_path + suffix
                if os.path.exists(path):
                    os.remove(path)

    def test_nonfixture_replay_rejects_legacy_run_without_v5_promotion(self):
        user_id, client = self._user_client()
        plan = dict(PLAN)
        plan["config_version"] = "realtime-pipeline-v5-legacy-replay"
        plan["output_locale"] = "en"
        draft = self._ready_draft(user_id, "legacy replay", plan=plan)
        key = "client-submit-legacy-replay-0001"
        run_id = f"legacy-{uuid.uuid4().hex}"
        legacy_plan = dict(plan)
        legacy_plan["required_persona_ids"] = []
        legacy_plan_json = json.dumps(
            legacy_plan,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        con = db.connect()
        try:
            con.execute(
                "INSERT INTO study_runs("
                "id,user_id,draft_id,idempotency_key,status,current_step,plan_json,"
                "config_version,execution_mode,created_at,updated_at,run_target_size) "
                "VALUES(?,?,?,?,'queued',NULL,?,?,?,?,?,?)",
                (
                    run_id,
                    user_id,
                    draft["id"],
                    key,
                    legacy_plan_json,
                    plan["config_version"],
                    "integration",
                    security.now_iso(),
                    security.now_iso(),
                    200,
                ),
            )
            con.commit()
        finally:
            con.close()

        response = self._confirm(client, draft["id"], key, mode="integration")

        self.assertEqual(409, response.status_code)
        self.assertEqual({"detail": "idempotency_key_conflict"}, response.json())
        con = db.connect()
        try:
            self.assertIsNone(
                con.execute(
                    "SELECT 1 FROM study_run_v5_controls WHERE study_run_id=?",
                    (run_id,),
                ).fetchone()
            )
            self.assertEqual(
                0,
                con.execute(
                    "SELECT COUNT(*) FROM study_creation_intent_outcomes"
                ).fetchone()[0],
            )
        finally:
            con.close()

    def test_legacy_confirm_draft_rejects_nonfixture_creation(self):
        user_id, _client = self._user_client()
        plan = dict(PLAN)
        plan["output_locale"] = "en"
        for mode in ("integration", "production"):
            with self.subTest(mode=mode):
                draft = self._ready_draft(
                    user_id, f"legacy boundary {mode}", plan=plan
                )
                with self.assertRaisesRegex(
                    InvalidTransition, "creation saga"
                ):
                    self.repo.confirm_draft(
                        user_id,
                        draft["id"],
                        plan,
                        f"client-submit-legacy-boundary-{mode}",
                        mode,
                        _aware_now(),
                        [],
                        200,
                        200,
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

    def test_resume_route_is_not_available_to_ordinary_users(self):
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
            con.execute(
                "DELETE FROM study_progress_snapshots WHERE study_run_id=?",
                (run_id,),
            )
            con.commit()
        finally:
            con.close()

        self.assertEqual(
            other.post(f"/api/studies/{run_id}/resume").status_code,
            404,
        )
        self.assertEqual(
            client.post(f"/api/studies/{run_id}/resume").status_code,
            404,
        )
        progress = client.get(f"/api/studies/{run_id}/progress").json()
        self.assertEqual(progress["operational_state"], "action_required")

    def test_resume_route_is_absent_for_normal_and_terminal_runs(self):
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
            404,
        )
        self._set_run_state(terminal.json()["id"], "failed", "unknown")
        self.assertEqual(
            client.post(
                f"/api/studies/{terminal.json()['id']}/resume"
            ).status_code,
            404,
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
