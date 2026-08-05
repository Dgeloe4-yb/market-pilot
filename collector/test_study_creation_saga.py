# -*- coding: utf-8 -*-
"""RED contract for invisible Study creation and authority promotion.

Run with::

    python test_study_creation_saga.py

The suite uses only temporary SQLite databases.  It never starts the API or
Worker and never calls Planner, TikHub, DeepSeek, or a frozen Run database.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import inspect
import json
import os
import sqlite3
import tempfile
import unittest
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
from unittest import mock

from research.budget_authority import (
    ActivationExpired,
    BudgetAuthority,
    BudgetAuthorityConflictError,
    BudgetAuthorityError,
    BudgetAuthorityIntegrityError,
)
from research.repository import IdempotencyConflict, StudyRepository
from research.schema import apply_research_migrations


NOW = "2026-07-30T01:00:00.000000Z"
RETRY_AT = "2026-07-30T01:05:00.000000Z"
VALID_UNTIL = "2026-07-30T03:00:00.000000Z"
EXPIRED_AT = "2026-07-30T04:00:00.000000Z"
SECOND_REGISTRATION_AT = "2026-07-30T04:00:01.000000Z"
SECOND_VALID_UNTIL = "2026-07-30T06:00:00.000000Z"
HORIZON_BOUNDARY_AT = "2026-07-30T02:50:00.000000Z"
PROMOTION_NEAR_EXPIRY = "2026-07-30T02:55:00.000000Z"

PLAN = {
    "config_version": "realtime-pipeline-v5-saga-red",
    "directions": [
        {
            "direction_id": "direction-layout",
            "keyword": "咖啡店 装修",
            "priority": 1,
        }
    ],
    "dimension_schema": {
        "version": 1,
        "dimensions": [
            {"key": "preferred_style", "label": "偏好风格", "type": "text"}
        ],
    },
    "output_locale": "zh-CN",
    "question": "我最近想给自己的咖啡店装修，什么风格（颜色/材质/布局）比较受大众喜欢？",
    "sources": ["rednote"],
}

CONFIG_SNAPSHOT = {
    "config_version": "realtime-pipeline-v5-saga-red",
    "pipeline_schema_version": 5,
    "panel_target_size": 200,
    "provider_spend_guard_mode": "certified_request_maximum",
    "tikhub_hard_cap_microusd": 7_000_000,
}

RUN_SAGA_TABLES = (
    "study_drafts",
    "study_creation_intents",
    "study_creation_intent_outcomes",
    "run_authority_import_facts",
    "run_authority_source_rows",
    "study_runs",
    "study_run_v5_controls",
    "study_activation_receipt_imports",
    "study_progress_snapshots",
    "study_steps",
    "provider_call_intents",
    "provider_calls",
)


def _canonical_json(value: object) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _digest(value: object) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _domain_digest(domain: str, value: object) -> str:
    payload = domain.encode("utf-8") + b"\0"
    payload += _canonical_json(value).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _path_digest(path: Path) -> str:
    canonical = os.path.normcase(str(path.resolve()))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _create_run_database(path: Path) -> None:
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
            "INSERT INTO app_users VALUES(1,'saga@example.invalid','fixture',1,?)",
            (NOW,),
        )
        con.commit()
        apply_research_migrations(con)
        con.execute(
            "INSERT INTO run_database_metadata("
            "singleton,database_instance_id,canonical_path_digest,"
            "schema_contract_version,created_at) VALUES(1,?,?,5,?)",
            ("run-database-instance-1", _path_digest(path), NOW),
        )
        con.execute(
            "INSERT INTO personas("
            "id,persona_type,owner_user_id,source_platform,source_account_id,"
            "source_origin,availability_status,created_at,updated_at) "
            "VALUES('persona-required','custom',1,NULL,NULL,'custom','active',?,?)",
            (NOW, NOW),
        )
        con.commit()
    finally:
        con.close()


class StudyCreationSagaRedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        root = Path(self.temp_dir.name)
        self.run_database_path = (root / "study.db").resolve()
        self.authority_path = (root / "live-budget-authority.sqlite").resolve()
        _create_run_database(self.run_database_path)
        self.repo = StudyRepository(str(self.run_database_path))
        self.manifest = {
            "database_instance_id": "authority-instance-1",
            "live_budget_scope_id": "live-scope-1",
            "canonical_database_path": str(self.authority_path),
            "hard_tikhub_cost_microusd": 7_000_000,
            "currency": "USD",
            "provider_spend_guard_mode": "certified_request_maximum",
        }
        self.authority = BudgetAuthority.open_verified(self.manifest, NOW)
        self.pricing_version_id = "pricing-saga-1"
        self._seed_complete_pricing(self.pricing_version_id)
        self.registration_id = self.authority.register_run_database_preflight(
            self.run_database_path,
            _digest(CONFIG_SNAPSHOT),
            self.pricing_version_id,
            NOW,
        )

    def _connect_run(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.run_database_path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        return con

    def _connect_authority(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.authority_path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        return con

    def _register_run_database(
        self,
        registration_id: str,
        *,
        run_database_path: Path,
        valid_until: str,
        proof_digest: str,
    ) -> None:
        con = self._connect_authority()
        try:
            con.execute(
                "INSERT INTO run_database_preflight_registrations("
                "registration_id,scope_id,canonical_run_database_path,"
                "canonical_path_digest,run_database_instance_id,"
                "run_schema_version,config_digest,preflight_proof_digest,"
                "valid_until,created_at) VALUES(?,?,?,?,?,9,?,?,?,?)",
                (
                    registration_id,
                    "live-scope-1",
                    str(run_database_path),
                    _path_digest(run_database_path),
                    "run-database-instance-1",
                    _digest(CONFIG_SNAPSHOT),
                    proof_digest,
                    valid_until,
                    NOW,
                ),
            )
            con.commit()
        finally:
            con.close()

    def _seed_complete_pricing(
        self,
        pricing_version_id: str,
        *,
        captured_at: str = NOW,
        valid_until: str = VALID_UNTIL,
    ) -> None:
        con = self._connect_authority()
        try:
            con.execute(
                "INSERT INTO pricing_versions("
                "pricing_version_id,scope_id,artifact_digest,captured_at,valid_until,"
                "billing_account_id,plan_id,credential_fingerprint,"
                "provider_spend_guard_mode,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    pricing_version_id,
                    "live-scope-1",
                    _digest({"pricing": pricing_version_id}),
                    captured_at,
                    valid_until,
                    "billing-saga",
                    "plan-saga",
                    _digest({"credential": "saga"}),
                    "certified_request_maximum",
                    captured_at,
                ),
            )
            for operation in ("fetch_comments", "fetch_post", "search_posts"):
                con.execute(
                    "INSERT INTO pricing_operation_registrations("
                    "pricing_version_id,operation,http_method,endpoint,billing_sku,"
                    "request_shape_digest,certified_request_maximum_microusd) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (
                        pricing_version_id,
                        operation,
                        "GET",
                        f"/fixture/{operation}",
                        f"sku-{operation}",
                        _digest({"operation": operation, "shape": "v1"}),
                        1000,
                    ),
                )
            con.commit()
        finally:
            con.close()

    def _ready_draft(
        self,
        *,
        plan: Mapping[str, object] | None = None,
        repo: StudyRepository | None = None,
    ) -> dict:
        repository = repo or self.repo
        frozen_plan = deepcopy(dict(plan or PLAN))
        draft = repository.create_draft(1, frozen_plan["question"], NOW)
        ready = repository.complete_preflight(
            1,
            draft["id"],
            "plan_ready",
            frozen_plan,
            None,
            NOW,
        )
        self.assertIsNotNone(ready)
        return dict(ready)

    def _required_method(self, owner: object, name: str):
        method = getattr(owner, name, None)
        self.assertTrue(
            callable(method),
            f"RED: {type(owner).__name__}.{name} is required by the approved saga",
        )
        return method

    def _prepare(
        self,
        draft: Mapping[str, object],
        *,
        idempotency_key: str = "create-saga-1",
        execution_mode: str = "integration",
        config_snapshot: Mapping[str, object] | None = None,
        required_persona_ids: tuple[str, ...] = ("persona-required",),
        target_size: int = 200,
        registration_id: str | None = None,
        repo: StudyRepository | None = None,
    ) -> str:
        repository = repo or self.repo
        method = self._required_method(
            repository, "prepare_study_creation_intent"
        )
        intent_id = method(
            user_id=1,
            draft_id=draft["id"],
            plan=json.loads(draft["plan_json"]),
            idempotency_key=idempotency_key,
            execution_mode=execution_mode,
            config_snapshot=deepcopy(dict(config_snapshot or CONFIG_SNAPSHOT)),
            preflight_registration_id=registration_id or self.registration_id,
            now=NOW,
            required_persona_ids=list(required_persona_ids),
            required_persona_limit=200,
            run_target_size=target_size,
        )
        self.assertIsInstance(
            intent_id,
            str,
            "prepare_study_creation_intent must return only the stable intent ID",
        )
        self.assertTrue(intent_id)
        return intent_id

    def _activate(
        self,
        intent_id: str,
        *,
        now: str = NOW,
        authority: BudgetAuthority | None = None,
    ) -> Mapping[str, object]:
        owner = authority or self.authority
        self.assertEqual(
            ["self", "creation_request_id", "now"],
            list(inspect.signature(BudgetAuthority.activate_run).parameters),
        )
        try:
            receipt = owner.activate_run(intent_id, now)
        except BudgetAuthorityError as exc:
            self.fail(f"RED: ID-only activation did not resolve the intent: {exc}")
        self.assertIsInstance(receipt, Mapping)
        self.assertEqual(intent_id, receipt.get("creation_request_id"))
        self.assertIsInstance(receipt.get("activation_id"), str)
        self.assertIsInstance(receipt.get("activation_receipt_id"), str)
        return receipt

    def _promote(
        self,
        intent_id: str,
        receipt_id: str,
        *,
        now: str = RETRY_AT,
        repo: StudyRepository | None = None,
    ) -> Mapping[str, object]:
        repository = repo or self.repo
        method = self._required_method(repository, "promote_activated_study")
        result = method(intent_id, receipt_id, now)
        self.assertIsInstance(result, Mapping)
        return result

    def _assert_promotion_rejected(
        self,
        intent_id: str,
        receipt_id: str,
        *,
        now: str = RETRY_AT,
    ) -> None:
        method = self._required_method(self.repo, "promote_activated_study")
        try:
            method(intent_id, receipt_id, now)
        except (LookupError, ValueError, RuntimeError):
            return
        self.fail("promotion accepted an invalid authority receipt")

    def _table_rows(self, table: str) -> tuple[tuple[object, ...], ...]:
        con = self._connect_run()
        try:
            return tuple(
                tuple(row)
                for row in con.execute(
                    f"SELECT * FROM {table} ORDER BY rowid"
                ).fetchall()
            )
        finally:
            con.close()

    def _run_snapshot(self) -> tuple[tuple[str, tuple[tuple[object, ...], ...]], ...]:
        return tuple((table, self._table_rows(table)) for table in RUN_SAGA_TABLES)

    def _work_counts(self) -> dict[str, int]:
        con = self._connect_run()
        try:
            return {
                table: int(con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                for table in (
                    "study_steps",
                    "provider_call_intents",
                    "provider_calls",
                )
            }
        finally:
            con.close()

    def _visible_run_count(self) -> int:
        con = self._connect_run()
        try:
            return int(con.execute("SELECT COUNT(*) FROM study_runs").fetchone()[0])
        finally:
            con.close()

    def test_migration_009_can_freeze_the_complete_submission_identity(self):
        con = self._connect_run()
        try:
            columns = {
                row[1]
                for row in con.execute(
                    "PRAGMA table_info(study_creation_intents)"
                ).fetchall()
            }
        finally:
            con.close()

        required = {"user_id", "draft_id", "idempotency_key", "execution_mode"}
        missing = sorted(required - columns)
        self.assertEqual(
            [],
            missing,
            "RED: invisible intent cannot durably promote the original submission; "
            f"missing columns: {missing}",
        )

    def test_prepare_is_invisible_unclaimable_and_creates_zero_work(self):
        draft = self._ready_draft()

        intent_id = self._prepare(draft)

        con = self._connect_run()
        try:
            intent = dict(
                con.execute(
                    "SELECT * FROM study_creation_intents WHERE creation_request_id=?",
                    (intent_id,),
                ).fetchone()
            )
            draft_status = con.execute(
                "SELECT status FROM study_drafts WHERE id=?", (draft["id"],)
            ).fetchone()[0]
            outcome_count = con.execute(
                "SELECT COUNT(*) FROM study_creation_intent_outcomes"
            ).fetchone()[0]
            import_fact_row = con.execute(
                "SELECT * FROM run_authority_import_facts "
                "WHERE run_fact_commit_id=?",
                (intent["run_fact_commit_id"],),
            ).fetchone()
            source_row_value = con.execute(
                "SELECT * FROM run_authority_source_rows "
                "WHERE source_kind='study_creation_intent' AND source_id=?",
                (intent_id,),
            ).fetchone()
        finally:
            con.close()
        self.assertIsNotNone(import_fact_row)
        self.assertIsNotNone(source_row_value)
        import_fact = dict(import_fact_row)
        source_row = dict(source_row_value)
        self.assertEqual(1, intent["user_id"])
        self.assertEqual(draft["id"], intent["draft_id"])
        self.assertEqual("create-saga-1", intent["idempotency_key"])
        self.assertEqual("integration", intent["execution_mode"])
        self.assertEqual(PLAN["question"], intent["query_text"])
        self.assertEqual(
            {**PLAN, "required_persona_ids": ["persona-required"]},
            json.loads(intent["plan_json"]),
        )
        self.assertEqual(CONFIG_SNAPSHOT, json.loads(intent["config_json"]))
        self.assertEqual("zh-CN", intent["locale"])
        self.assertEqual(200, intent["target_size"])
        self.assertEqual(self.registration_id, intent["preflight_registration_id"])
        self.assertEqual(
            "run-database-instance-1", intent["run_database_instance_id"]
        )
        self.assertEqual(str(self.run_database_path), intent["run_database_path"])
        self.assertEqual(
            _path_digest(self.run_database_path),
            intent["run_database_path_digest"],
        )
        self.assertEqual("study_creation_intent", import_fact["source_kind"])
        self.assertEqual(intent_id, import_fact["source_id"])
        self.assertEqual(intent["run_fact_commit_id"], source_row["run_fact_commit_id"])
        self.assertEqual("plan_ready", draft_status)
        self.assertEqual(0, outcome_count)
        self.assertEqual([], self.repo.list_runs_for_user(1))
        self.assertIsNone(
            self.repo.get_run_for_user(1, intent["preallocated_run_id"])
        )
        self.assertIsNone(self.repo.claim_next("worker-before-promotion", NOW, 30))
        self.assertEqual(
            {
                "study_steps": 0,
                "provider_call_intents": 0,
                "provider_calls": 0,
            },
            self._work_counts(),
        )

    def test_preflight_research_question_plan_can_activate_v5_run(self):
        preflight_plan = deepcopy(PLAN)
        preflight_plan["research_question"] = preflight_plan.pop("question")
        draft = self.repo.create_draft(
            1, preflight_plan["research_question"], NOW
        )
        ready = self.repo.complete_preflight(
            1,
            draft["id"],
            "plan_ready",
            preflight_plan,
            None,
            NOW,
        )
        self.assertIsNotNone(ready)

        intent_id = self._prepare(dict(ready))
        receipt = self._activate(intent_id)

        self.assertEqual(intent_id, receipt["creation_request_id"])

    def test_arbitrary_64_char_preflight_digest_cannot_activate_and_is_zero_write(self):
        forged_path = self.run_database_path.with_name("forged-study.db")
        _create_run_database(forged_path)
        forged_repo = StudyRepository(str(forged_path))
        forged_registration_id = "forged-preflight-registration"
        self._register_run_database(
            forged_registration_id,
            run_database_path=forged_path,
            valid_until=VALID_UNTIL,
            proof_digest="a" * 64,
        )
        draft = self._ready_draft(repo=forged_repo)
        intent_id = self._prepare(
            draft,
            repo=forged_repo,
            registration_id=forged_registration_id,
        )
        authority_con = self._connect_authority()
        try:
            before = tuple(
                int(authority_con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                for table in (
                    "budget_authority_event_batches",
                    "budget_authority_events",
                    "run_activations",
                    "active_run_slots",
                    "run_admission_gates",
                )
            )
        finally:
            authority_con.close()

        with self.assertRaises(BudgetAuthorityIntegrityError):
            self.authority.activate_run(intent_id, NOW)

        authority_con = self._connect_authority()
        try:
            after = tuple(
                int(authority_con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                for table in (
                    "budget_authority_event_batches",
                    "budget_authority_events",
                    "run_activations",
                    "active_run_slots",
                    "run_admission_gates",
                )
            )
        finally:
            authority_con.close()
        self.assertEqual(before, after)
        forged_con = sqlite3.connect(forged_path)
        try:
            self.assertEqual(
                0, forged_con.execute("SELECT COUNT(*) FROM study_runs").fetchone()[0]
            )
            self.assertEqual(
                0,
                forged_con.execute(
                    "SELECT COUNT(*) FROM study_activation_receipt_imports"
                ).fetchone()[0],
            )
            self.assertEqual(
                0,
                sum(
                    forged_con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    for table in (
                        "study_steps",
                        "provider_call_intents",
                        "provider_calls",
                    )
                ),
            )
        finally:
            forged_con.close()

    def test_authority_derives_canonical_preflight_proof_and_registration_ids(self):
        con = self._connect_authority()
        try:
            registration = dict(
                con.execute(
                    "SELECT * FROM run_database_preflight_registrations "
                    "WHERE registration_id=?",
                    (self.registration_id,),
                ).fetchone()
            )
            proof = dict(
                con.execute(
                    "SELECT * FROM run_database_preflight_proofs WHERE registration_id=?",
                    (self.registration_id,),
                ).fetchone()
            )
            pricing = dict(
                con.execute(
                    "SELECT * FROM pricing_versions WHERE pricing_version_id=?",
                    (self.pricing_version_id,),
                ).fetchone()
            )
            operations = [
                dict(row)
                for row in con.execute(
                    "SELECT operation,http_method,endpoint,billing_sku,"
                    "request_shape_digest,certified_request_maximum_microusd "
                    "FROM pricing_operation_registrations "
                    "WHERE pricing_version_id=? ORDER BY operation",
                    (self.pricing_version_id,),
                ).fetchall()
            ]
        finally:
            con.close()
        coverage_digest = _domain_digest(
            "pricing_operation_coverage:v1", {"operations": operations}
        )
        proof_core = {
            "authority_database_instance_id": "authority-instance-1",
            "billing_account_id": pricing["billing_account_id"],
            "billing_finality_coverage": "certified_maximum_through_billing_terminal",
            "canonical_path_digest": registration["canonical_path_digest"],
            "config_digest": registration["config_digest"],
            "credential_fingerprint": pricing["credential_fingerprint"],
            "currency": "USD",
            "hard_tikhub_cost_microusd": 7_000_000,
            "plan_id": pricing["plan_id"],
            "pricing_artifact_digest": pricing["artifact_digest"],
            "pricing_captured_at": NOW,
            "pricing_version_id": self.pricing_version_id,
            "provider_spend_guard_mode": "certified_request_maximum",
            "run_database_instance_id": "run-database-instance-1",
            "run_schema_version": 9,
            "scope_id": "live-scope-1",
            "startup_horizon_policy": "study_creation_startup:v1",
            "startup_horizon_seconds": 600,
            "covered_operations_digest": coverage_digest,
            "valid_until": VALID_UNTIL,
        }
        expected_proof_digest = _domain_digest(
            "run_database_preflight_proof:v1", proof_core
        )
        expected_registration_id = _domain_digest(
            "run_database_preflight_registration:v1",
            {
                "canonical_path_digest": registration["canonical_path_digest"],
                "config_digest": registration["config_digest"],
                "preflight_proof_digest": expected_proof_digest,
                "run_database_instance_id": "run-database-instance-1",
                "run_schema_version": 9,
                "scope_id": "live-scope-1",
                "valid_until": VALID_UNTIL,
            },
        )
        self.assertEqual(expected_proof_digest, proof["preflight_proof_digest"])
        self.assertEqual(expected_proof_digest, registration["preflight_proof_digest"])
        self.assertEqual(expected_registration_id, self.registration_id)
        self.assertEqual(coverage_digest, proof["covered_operations_digest"])

    def test_released_first_activation_allows_same_valid_registration_for_second_run(self):
        first_draft = self._ready_draft()
        first_intent = self._prepare(first_draft, idempotency_key="serial-same-registration-first")
        first_receipt = self._activate(first_intent)
        first_run = self._promote(
            first_intent,
            str(first_receipt["activation_receipt_id"]),
        )
        self.repo.set_status(str(first_run["id"]), "failed", RETRY_AT)
        self.authority.reconcile_terminal_active_run(RETRY_AT)

        second_draft = self._ready_draft()
        second_intent = self._prepare(
            second_draft,
            idempotency_key="serial-same-registration-second",
        )
        second_receipt = self._activate(second_intent, now=RETRY_AT)

        self.assertNotEqual(
            first_receipt["activation_id"], second_receipt["activation_id"]
        )
        con = self._connect_authority()
        try:
            activation_rows = con.execute(
                "SELECT activation_id,registration_id FROM run_activations "
                "ORDER BY created_at,activation_id"
            ).fetchall()
            self.assertEqual(2, len(activation_rows))
            self.assertEqual(
                [self.registration_id, self.registration_id],
                [row["registration_id"] for row in activation_rows],
            )
            self.assertEqual(
                second_receipt["activation_id"],
                con.execute(
                    "SELECT activation_id FROM active_run_slots WHERE slot_key=1"
                ).fetchone()[0],
            )
        finally:
            con.close()

    def test_released_first_activation_allows_a_new_registration_and_second_run(self):
        first_draft = self._ready_draft()
        first_intent = self._prepare(first_draft, idempotency_key="serial-first")
        first_receipt = self._activate(first_intent)
        self.authority.abort_expired_activation(first_intent, EXPIRED_AT)
        self.repo.finalize_study_creation_intent(
            first_intent,
            "configuration_expired",
            "activation_preflight_expired",
            EXPIRED_AT,
        )

        second_pricing_version = "pricing-saga-2"
        self._seed_complete_pricing(
            second_pricing_version,
            captured_at=EXPIRED_AT,
            valid_until=SECOND_VALID_UNTIL,
        )
        second_registration = self.authority.register_run_database_preflight(
            self.run_database_path,
            _digest(CONFIG_SNAPSHOT),
            second_pricing_version,
            SECOND_REGISTRATION_AT,
        )
        self.assertNotEqual(self.registration_id, second_registration)

        second_draft = self._ready_draft()
        second_intent = self._prepare(
            second_draft,
            idempotency_key="serial-second",
            registration_id=second_registration,
        )
        second_receipt = self._activate(
            second_intent,
            now=SECOND_REGISTRATION_AT,
        )

        self.assertNotEqual(
            first_receipt["activation_id"], second_receipt["activation_id"]
        )
        con = self._connect_authority()
        try:
            self.assertEqual(
                2, con.execute("SELECT COUNT(*) FROM run_activations").fetchone()[0]
            )
            self.assertEqual(
                second_receipt["activation_id"],
                con.execute(
                    "SELECT activation_id FROM active_run_slots WHERE slot_key=1"
                ).fetchone()[0],
            )
            self.assertEqual(
                0,
                con.execute(
                    "SELECT COALESCE(SUM(reserved_cost_upper_bound_microusd),0) "
                    "FROM budget_reservations"
                ).fetchone()[0],
            )
        finally:
            con.close()
        self.assertEqual(0, self._visible_run_count())
        self.assertEqual(0, sum(self._work_counts().values()))

    def test_resolver_normalizes_corrupt_run_database_as_integrity_failure(self):
        authority_before = self._table_rows("run_authority_import_facts")
        con = self._connect_run()
        try:
            con.execute("DROP TABLE run_database_metadata")
            con.commit()
        finally:
            con.close()

        with self.assertRaises(BudgetAuthorityIntegrityError):
            self.authority.resolve_preflight_registration(
                self.run_database_path,
                _digest(CONFIG_SNAPSHOT),
                NOW,
            )

        self.assertEqual(authority_before, self._table_rows("run_authority_import_facts"))
        self.assertEqual(0, self._visible_run_count())
        self.assertEqual(0, sum(self._work_counts().values()))

    def test_persisted_intent_retry_normalizes_missing_metadata_table(self):
        draft = self._ready_draft()
        intent_id = self._prepare(
            draft,
            idempotency_key="create-corrupt-activation-retry",
        )
        authority_con = self._connect_authority()
        try:
            authority_before = {
                table: tuple(
                    tuple(row)
                    for row in authority_con.execute(
                        f"SELECT * FROM {table} ORDER BY rowid"
                    ).fetchall()
                )
                for table in (
                    "run_activations",
                    "active_run_slots",
                    "budget_authority_events",
                )
            }
        finally:
            authority_con.close()
        con = sqlite3.connect(self.run_database_path)
        try:
            con.execute("DROP TABLE run_database_metadata")
            con.commit()
        finally:
            con.close()

        restarted = BudgetAuthority.open_verified(self.manifest, RETRY_AT)
        with self.assertRaises(BudgetAuthorityIntegrityError):
            restarted.activate_run(intent_id, RETRY_AT)

        authority_con = self._connect_authority()
        try:
            authority_after = {
                table: tuple(
                    tuple(row)
                    for row in authority_con.execute(
                        f"SELECT * FROM {table} ORDER BY rowid"
                    ).fetchall()
                )
                for table in authority_before
            }
        finally:
            authority_con.close()
        self.assertEqual(authority_before, authority_after)
        self.assertEqual(0, self._visible_run_count())
        self.assertEqual(0, sum(self._work_counts().values()))

    def test_activation_event_and_run_receipt_bind_full_preflight_contract(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)
        receipt_result = self._activate(intent_id)
        authority_con = self._connect_authority()
        try:
            activation = dict(
                authority_con.execute(
                    "SELECT activation.*,event.payload_json "
                    "FROM run_activations AS activation "
                    "JOIN budget_authority_events AS event "
                    "ON event.event_id=activation.activated_event_id "
                    "WHERE activation.activation_id=?",
                    (receipt_result["activation_id"],),
                ).fetchone()
            )
            proof = dict(
                authority_con.execute(
                    "SELECT * FROM run_database_preflight_proofs WHERE registration_id=?",
                    (self.registration_id,),
                ).fetchone()
            )
        finally:
            authority_con.close()
        run_con = self._connect_run()
        try:
            imported = dict(
                run_con.execute(
                    "SELECT * FROM study_activation_receipt_imports "
                    "WHERE activation_receipt_id=?",
                    (receipt_result["activation_receipt_id"],),
                ).fetchone()
            )
        finally:
            run_con.close()
        payload = json.loads(activation["payload_json"])
        for key in (
            "preflight_proof_digest",
            "pricing_version_id",
            "pricing_artifact_digest",
            "pricing_captured_at",
            "billing_finality_coverage",
            "covered_operations_digest",
            "startup_horizon_policy",
            "startup_horizon_seconds",
            "valid_until",
        ):
            self.assertEqual(proof[key], payload[key])
            self.assertEqual(proof[key], imported[key])

    def test_activation_rejects_proof_at_exact_startup_horizon_without_writes(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)
        con = self._connect_authority()
        try:
            before = con.execute(
                "SELECT COUNT(*) FROM budget_authority_events"
            ).fetchone()[0]
        finally:
            con.close()
        with self.assertRaises(ActivationExpired):
            self.authority.activate_run(intent_id, HORIZON_BOUNDARY_AT)
        con = self._connect_authority()
        try:
            self.assertEqual(
                before,
                con.execute("SELECT COUNT(*) FROM budget_authority_events").fetchone()[0],
            )
            self.assertEqual(0, con.execute("SELECT COUNT(*) FROM run_activations").fetchone()[0])
        finally:
            con.close()

    def test_promotion_rejects_proof_without_remaining_startup_horizon(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)
        receipt = self._activate(intent_id)
        with self.assertRaises(ActivationExpired):
            self.repo.promote_activated_study(
                intent_id,
                str(receipt["activation_receipt_id"]),
                PROMOTION_NEAR_EXPIRY,
            )
        abort = self.authority.abort_expired_activation(
            intent_id, PROMOTION_NEAR_EXPIRY
        )
        self.assertEqual(receipt["activation_id"], abort["activation_id"])
        con = self._connect_authority()
        try:
            self.assertEqual(
                0, con.execute("SELECT COUNT(*) FROM active_run_slots").fetchone()[0]
            )
        finally:
            con.close()
        self.assertEqual(0, self._visible_run_count())
        self.assertEqual(0, sum(self._work_counts().values()))

    def test_prepare_exact_replay_returns_the_same_intent_without_writes(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)
        before = self._run_snapshot()

        replayed_id = self._prepare(draft)

        self.assertEqual(intent_id, replayed_id)
        self.assertEqual(before, self._run_snapshot())

    def test_prepare_submission_drift_is_an_idempotency_conflict_and_zero_write(self):
        draft = self._ready_draft()
        other_draft = self._ready_draft()
        self._prepare(draft)
        before = self._run_snapshot()
        drifted_config = deepcopy(CONFIG_SNAPSHOT)
        drifted_config["panel_target_size"] = 199
        cases = (
            {"draft": other_draft},
            {"draft": draft, "execution_mode": "production"},
            {"draft": draft, "config_snapshot": drifted_config},
            {"draft": draft, "target_size": 199},
            {"draft": draft, "required_persona_ids": ()},
        )

        for case in cases:
            with self.subTest(case=case):
                with self.assertRaises(IdempotencyConflict):
                    self._prepare(**case)
                self.assertEqual(before, self._run_snapshot())

    def test_authority_activation_is_positive_and_id_only(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)

        receipt = self._activate(intent_id)

        self.assertFalse(bool(receipt.get("replayed")))
        with self.assertRaises(TypeError):
            self.authority.activate_run(
                intent_id,
                NOW,
                path=str(self.run_database_path),
            )
        self.assertEqual(0, self._visible_run_count())
        self.assertEqual(0, sum(self._work_counts().values()))

    def test_unknown_receipt_cannot_promote_and_is_zero_write(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)
        before = self._run_snapshot()

        self._assert_promotion_rejected(intent_id, "receipt-unknown")

        self.assertEqual(before, self._run_snapshot())

    def test_receipt_for_another_intent_cannot_promote(self):
        first = self._ready_draft()
        second = self._ready_draft()
        first_intent = self._prepare(first, idempotency_key="create-first")
        first_receipt = self._activate(first_intent)
        second_intent = self._prepare(second, idempotency_key="create-second")

        self._assert_promotion_rejected(
            second_intent, str(first_receipt["activation_receipt_id"])
        )

        self.assertEqual(0, self._visible_run_count())
        self.assertEqual(0, sum(self._work_counts().values()))

    def test_expired_activation_receipt_cannot_promote(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)
        receipt = self._activate(intent_id)

        self._assert_promotion_rejected(
            intent_id,
            str(receipt["activation_receipt_id"]),
            now=EXPIRED_AT,
        )

        self.assertEqual(0, self._visible_run_count())
        self.assertEqual(0, sum(self._work_counts().values()))

    def test_unanchored_activation_receipt_cannot_promote(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)
        with mock.patch(
            "research.budget_authority._write_anchor",
            side_effect=OSError("simulated activation anchor replace crash"),
        ):
            with self.assertRaises(BudgetAuthorityError):
                self.authority.activate_run(intent_id, NOW)

        run_con = self._connect_run()
        try:
            preallocated_run_id = run_con.execute(
                "SELECT preallocated_run_id FROM study_creation_intents "
                "WHERE creation_request_id=?",
                (intent_id,),
            ).fetchone()[0]
        finally:
            run_con.close()
        con = self._connect_authority()
        try:
            row = con.execute(
                "SELECT activation.activation_id,event.payload_json "
                "FROM run_activations AS activation "
                "JOIN budget_authority_events AS event "
                "ON event.event_id=activation.activated_event_id "
                "WHERE activation.run_id=?",
                (preallocated_run_id,),
            ).fetchone()
        finally:
            con.close()
        self.assertIsNotNone(
            row,
            "crash fixture must leave the committed but unanchored activation",
        )
        payload = json.loads(row["payload_json"])
        receipt_id = str(payload.get("activation_receipt_id") or row["activation_id"])

        self._assert_promotion_rejected(intent_id, receipt_id)

        self.assertEqual(0, self._visible_run_count())
        self.assertEqual(0, sum(self._work_counts().values()))

    def test_legal_promotion_atomically_creates_the_complete_visible_run(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)
        receipt = self._activate(intent_id)

        run = self._promote(
            intent_id, str(receipt["activation_receipt_id"])
        )

        con = self._connect_run()
        try:
            persisted_run = dict(
                con.execute("SELECT * FROM study_runs WHERE id=?", (run["id"],)).fetchone()
            )
            control = dict(
                con.execute(
                    "SELECT * FROM study_run_v5_controls WHERE study_run_id=?",
                    (run["id"],),
                ).fetchone()
            )
            outcome = dict(
                con.execute(
                    "SELECT * FROM study_creation_intent_outcomes "
                    "WHERE creation_request_id=?",
                    (intent_id,),
                ).fetchone()
            )
            progress_count = con.execute(
                "SELECT COUNT(*) FROM study_progress_snapshots WHERE study_run_id=?",
                (run["id"],),
            ).fetchone()[0]
            draft_status = con.execute(
                "SELECT status FROM study_drafts WHERE id=?", (draft["id"],)
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual("queued", persisted_run["status"])
        self.assertEqual(1, persisted_run["user_id"])
        self.assertEqual(draft["id"], persisted_run["draft_id"])
        self.assertEqual("create-saga-1", persisted_run["idempotency_key"])
        self.assertEqual("integration", persisted_run["execution_mode"])
        self.assertEqual(200, persisted_run["run_target_size"])
        self.assertEqual(
            ["persona-required"],
            json.loads(persisted_run["plan_json"])["required_persona_ids"],
        )
        self.assertEqual(receipt["activation_id"], control["activation_id"])
        self.assertEqual(
            receipt["activation_receipt_id"], control["activation_receipt_id"]
        )
        receipt_import = self._table_rows("study_activation_receipt_imports")[0]
        con = self._connect_run()
        try:
            imported = dict(
                con.execute(
                    "SELECT * FROM study_activation_receipt_imports "
                    "WHERE activation_receipt_id=?",
                    (receipt["activation_receipt_id"],),
                ).fetchone()
            )
        finally:
            con.close()
        self.assertTrue(receipt_import)
        self.assertEqual(
            imported["preflight_proof_digest"], control["preflight_proof_digest"]
        )
        self.assertEqual(imported["pricing_version_id"], control["pricing_version_id"])
        self.assertEqual(
            imported["pricing_artifact_digest"], control["pricing_artifact_digest"]
        )
        self.assertEqual(imported["valid_until"], control["proof_valid_until"])
        self.assertEqual("promoted", outcome["outcome"])
        self.assertEqual(receipt["activation_id"], outcome["activation_id"])
        self.assertEqual(receipt["activation_receipt_id"], outcome["promotion_id"])
        self.assertEqual(1, progress_count)
        self.assertEqual("confirmed", draft_status)
        self.assertEqual(1, len(self.repo.list_runs_for_user(1)))
        self.assertEqual(0, sum(self._work_counts().values()))

    def test_promotion_projection_failure_rolls_back_every_visible_state(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)
        receipt = self._activate(intent_id)
        con = self._connect_run()
        try:
            con.execute(
                "CREATE TRIGGER saga_test_abort_progress "
                "BEFORE INSERT ON study_progress_snapshots BEGIN "
                "SELECT RAISE(ABORT,'simulated final projection failure'); END"
            )
            con.commit()
        finally:
            con.close()

        with self.assertRaises((sqlite3.DatabaseError, RuntimeError)):
            self._promote(intent_id, str(receipt["activation_receipt_id"]))

        con = self._connect_run()
        try:
            self.assertEqual(0, con.execute("SELECT COUNT(*) FROM study_runs").fetchone()[0])
            self.assertEqual(
                0,
                con.execute("SELECT COUNT(*) FROM study_run_v5_controls").fetchone()[0],
            )
            self.assertEqual(
                0,
                con.execute(
                    "SELECT COUNT(*) FROM study_creation_intent_outcomes"
                ).fetchone()[0],
            )
            self.assertEqual(
                "plan_ready",
                con.execute(
                    "SELECT status FROM study_drafts WHERE id=?", (draft["id"],)
                ).fetchone()[0],
            )
        finally:
            con.close()
        self.assertEqual(0, sum(self._work_counts().values()))

    def test_promotion_response_loss_replays_the_same_run_without_writes(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)
        receipt = self._activate(intent_id)
        receipt_id = str(receipt["activation_receipt_id"])
        first = self._promote(intent_id, receipt_id)
        after_commit = self._run_snapshot()

        restarted_repo = StudyRepository(str(self.run_database_path))
        replay = self._promote(
            intent_id,
            receipt_id,
            now=EXPIRED_AT,
            repo=restarted_repo,
        )

        self.assertEqual(first["id"], replay["id"])
        self.assertEqual(after_commit, self._run_snapshot())

    def test_prepare_commit_crash_gap_recovers_the_same_invisible_intent(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)
        after_commit = self._run_snapshot()

        restarted_repo = StudyRepository(str(self.run_database_path))
        replayed_id = self._prepare(draft, repo=restarted_repo)

        self.assertEqual(intent_id, replayed_id)
        self.assertEqual(after_commit, self._run_snapshot())
        self.assertEqual(0, self._visible_run_count())
        self.assertEqual(0, sum(self._work_counts().values()))

    def test_activation_commit_crash_gap_replays_then_promotes_the_same_run(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)
        first = self._activate(intent_id)

        restarted_authority = BudgetAuthority.open_verified(
            self.manifest, RETRY_AT
        )
        replay = self._activate(
            intent_id,
            now=RETRY_AT,
            authority=restarted_authority,
        )

        self.assertEqual(first["activation_id"], replay["activation_id"])
        self.assertEqual(
            first["activation_receipt_id"], replay["activation_receipt_id"]
        )
        self.assertTrue(bool(replay.get("replayed")))
        restarted_repo = StudyRepository(str(self.run_database_path))
        run = self._promote(
            intent_id,
            str(replay["activation_receipt_id"]),
            repo=restarted_repo,
        )
        self.assertEqual(1, self._visible_run_count())
        self.assertEqual("queued", run["status"])
        self.assertEqual(0, sum(self._work_counts().values()))

    def test_two_intents_compete_for_one_active_slot_and_loser_stays_invisible(self):
        first = self._ready_draft()
        second = self._ready_draft()
        intent_ids = (
            self._prepare(first, idempotency_key="slot-first"),
            self._prepare(second, idempotency_key="slot-second"),
        )

        def attempt(intent_id: str) -> tuple[str, object]:
            try:
                authority = BudgetAuthority.open_verified(self.manifest, NOW)
                return "activated", authority.activate_run(intent_id, NOW)
            except BudgetAuthorityConflictError as exc:
                return "conflict", exc
            except BudgetAuthorityError as exc:
                return "unexpected", exc

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = tuple(pool.map(attempt, intent_ids))

        self.assertEqual(
            ["activated", "conflict"], sorted(result[0] for result in results)
        )
        self.assertEqual(0, self._visible_run_count())
        self.assertEqual([], self.repo.list_runs_for_user(1))
        self.assertIsNone(self.repo.claim_next("worker-slot-race", NOW, 30))
        self.assertEqual(0, sum(self._work_counts().values()))

    def test_slot_loser_is_durably_rejected_and_can_never_promote(self):
        first = self._ready_draft()
        second = self._ready_draft()
        winner_id = self._prepare(first, idempotency_key="slot-winner")
        loser_id = self._prepare(second, idempotency_key="slot-loser")
        self._activate(winner_id)

        with self.assertRaises(BudgetAuthorityConflictError):
            self.authority.activate_run(loser_id, NOW)
        finalizer = self._required_method(
            self.repo, "finalize_study_creation_intent"
        )
        first_outcome = finalizer(
            loser_id,
            "rejected_active_run",
            "active_run_slot_occupied",
            NOW,
        )
        after_first = self._run_snapshot()
        replay = finalizer(
            loser_id,
            "rejected_active_run",
            "active_run_slot_occupied",
            RETRY_AT,
        )

        self.assertEqual(first_outcome, replay)
        self.assertEqual(after_first, self._run_snapshot())
        con = self._connect_run()
        try:
            outcome = dict(
                con.execute(
                    "SELECT * FROM study_creation_intent_outcomes "
                    "WHERE creation_request_id=?",
                    (loser_id,),
                ).fetchone()
            )
        finally:
            con.close()
        self.assertEqual("rejected_active_run", outcome["outcome"])
        self.assertEqual("active_run_slot_occupied", outcome["reason_code"])
        self.assertEqual(0, self._visible_run_count())
        self.assertEqual(0, sum(self._work_counts().values()))

    def test_expired_unpromoted_activation_is_fenced_aborted_and_released(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)
        receipt = self._activate(intent_id)

        abort = self._required_method(
            self.authority, "abort_expired_activation"
        )(intent_id, EXPIRED_AT)
        replay = self.authority.abort_expired_activation(intent_id, EXPIRED_AT)
        self.assertEqual(abort["abort_id"], replay["abort_id"])
        self.assertEqual(abort["activation_id"], replay["activation_id"])
        self.assertTrue(bool(replay.get("replayed")))

        finalizer = self._required_method(
            self.repo, "finalize_study_creation_intent"
        )
        finalizer(
            intent_id,
            "configuration_expired",
            "activation_preflight_expired",
            EXPIRED_AT,
        )
        with self.assertRaises(IdempotencyConflict):
            self._promote(
                intent_id,
                str(receipt["activation_receipt_id"]),
                now=EXPIRED_AT,
            )

        con = self._connect_authority()
        try:
            self.assertEqual(
                0,
                con.execute("SELECT COUNT(*) FROM active_run_slots").fetchone()[0],
            )
            abort_row = dict(
                con.execute(
                    "SELECT * FROM run_activation_aborts "
                    "WHERE creation_request_id=?",
                    (intent_id,),
                ).fetchone()
            )
            gate_state = con.execute(
                "SELECT state FROM run_admission_gates WHERE activation_id=?",
                (receipt["activation_id"],),
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(receipt["activation_id"], abort_row["activation_id"])
        self.assertEqual("configuration_expired", abort_row["reason_code"])
        self.assertEqual("permanently_fenced", gate_state)
        with self.assertRaises(BudgetAuthorityConflictError):
            self.authority.activate_run(intent_id, EXPIRED_AT)
        self.assertEqual(0, self._visible_run_count())
        self.assertEqual(0, sum(self._work_counts().values()))

    def test_terminal_failed_run_is_reconciled_and_releases_only_its_active_slot(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)
        receipt = self._activate(intent_id)
        run = self._promote(intent_id, str(receipt["activation_receipt_id"]))
        self.repo.set_status(str(run["id"]), "failed", EXPIRED_AT)

        release = self._required_method(
            self.authority, "reconcile_terminal_active_run"
        )(EXPIRED_AT)

        self.assertEqual(receipt["activation_id"], release["activation_id"])
        self.assertFalse(bool(release.get("replayed")))
        con = self._connect_authority()
        try:
            self.assertEqual(
                0,
                con.execute("SELECT COUNT(*) FROM active_run_slots").fetchone()[0],
            )
            proof = dict(
                con.execute(
                    "SELECT * FROM budget_completion_proofs WHERE activation_id=?",
                    (receipt["activation_id"],),
                ).fetchone()
            )
            projection = dict(
                con.execute(
                    "SELECT * FROM run_release_projections WHERE activation_id=?",
                    (receipt["activation_id"],),
                ).fetchone()
            )
            gate_state = con.execute(
                "SELECT state FROM run_admission_gates WHERE activation_id=?",
                (receipt["activation_id"],),
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual("no_valid_persona", proof["completion_outcome"])
        self.assertEqual(proof["proof_id"], projection["proof_id"])
        self.assertEqual("permanently_fenced", gate_state)

    def test_nonterminal_active_run_cannot_be_reconciled_or_release_slot(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)
        receipt = self._activate(intent_id)
        run = self._promote(intent_id, str(receipt["activation_receipt_id"]))

        self.assertEqual("queued", run["status"])
        with self.assertRaises(BudgetAuthorityConflictError):
            self._required_method(
                self.authority, "reconcile_terminal_active_run"
            )(EXPIRED_AT)

        con = self._connect_authority()
        try:
            self.assertEqual(
                1,
                con.execute("SELECT COUNT(*) FROM active_run_slots").fetchone()[0],
            )
            self.assertEqual(
                0,
                con.execute(
                    "SELECT COUNT(*) FROM budget_completion_proofs"
                ).fetchone()[0],
            )
            self.assertEqual(
                0,
                con.execute(
                    "SELECT COUNT(*) FROM run_release_projections"
                ).fetchone()[0],
            )
            gate_state = con.execute(
                "SELECT state FROM run_admission_gates WHERE activation_id=?",
                (receipt["activation_id"],),
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual("open", gate_state)

    def test_activation_commit_to_anchor_crash_repairs_then_promotes(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)
        seen = []

        def crash(point: str) -> None:
            seen.append(point)
            if point == "after_activation_commit_before_anchor":
                raise RuntimeError("simulated commit-to-anchor crash")

        crashing = BudgetAuthority.open_verified(
            self.manifest, NOW, fault_injector=crash
        )
        with self.assertRaises(BudgetAuthorityError):
            crashing.activate_run(intent_id, NOW)
        self.assertIn("after_activation_commit_before_anchor", seen)
        con = self._connect_run()
        try:
            self.assertEqual(
                0,
                con.execute(
                    "SELECT COUNT(*) FROM study_activation_receipt_imports"
                ).fetchone()[0],
            )
        finally:
            con.close()

        restarted = BudgetAuthority.open_verified(self.manifest, RETRY_AT)
        replay = restarted.activate_run(intent_id, RETRY_AT)
        run = self._promote(
            intent_id, str(replay["activation_receipt_id"]), repo=StudyRepository(
                str(self.run_database_path)
            )
        )
        self.assertTrue(bool(replay["replayed"]))
        self.assertEqual("queued", run["status"])
        self.assertEqual(1, self._visible_run_count())

    def test_anchor_to_receipt_import_crash_reimports_without_authority_write(self):
        draft = self._ready_draft()
        intent_id = self._prepare(draft)
        seen = []

        def crash(point: str) -> None:
            seen.append(point)
            if point == "after_activation_anchor_before_receipt_import":
                raise RuntimeError("simulated anchor-to-import crash")

        crashing = BudgetAuthority.open_verified(
            self.manifest, NOW, fault_injector=crash
        )
        with self.assertRaises(BudgetAuthorityError):
            crashing.activate_run(intent_id, NOW)
        self.assertIn("after_activation_anchor_before_receipt_import", seen)
        con = self._connect_authority()
        try:
            before = (
                con.execute(
                    "SELECT COUNT(*) FROM budget_authority_events"
                ).fetchone()[0],
                con.execute(
                    "SELECT COUNT(*) FROM run_activations"
                ).fetchone()[0],
            )
        finally:
            con.close()

        restarted = BudgetAuthority.open_verified(self.manifest, RETRY_AT)
        replay = restarted.activate_run(intent_id, RETRY_AT)
        con = self._connect_authority()
        try:
            after = (
                con.execute(
                    "SELECT COUNT(*) FROM budget_authority_events"
                ).fetchone()[0],
                con.execute(
                    "SELECT COUNT(*) FROM run_activations"
                ).fetchone()[0],
            )
        finally:
            con.close()
        self.assertEqual(before, after)
        run = self._promote(intent_id, str(replay["activation_receipt_id"]))
        self.assertTrue(bool(replay["replayed"]))
        self.assertEqual("queued", run["status"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
