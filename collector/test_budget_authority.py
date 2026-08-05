# -*- coding: utf-8 -*-
"""Budget authority schema tests. Run with: python test_budget_authority.py"""

from __future__ import annotations

import json
import hashlib
import os
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from research.budget_schema import (
    _MIGRATION_001,
    _MIGRATION_TABLE_SQL,
    _path_digest,
    initialize_budget_authority,
)


NOW = "2026-07-30T01:00:00+00:00"
LATER = "2026-07-30T02:00:00+00:00"
DIGEST_A = "a" * 64
DIGEST_B = "b" * 64
DIGEST_C = "c" * 64
DIGEST_D = "d" * 64
DIGEST_E = "e" * 64
DIGEST_F = "f" * 64


EXPECTED_COLUMNS = {
    "budget_authority_metadata": {
        "authority_schema_version",
        "database_instance_id",
        "canonical_database_path",
        "canonical_path_digest",
        "created_at",
    },
    "live_budget_scopes": {
        "scope_id",
        "database_instance_id",
        "hard_tikhub_cost_microusd",
        "currency",
        "scope_lifecycle",
        "scope_integrity",
        "provider_spend_guard_mode",
        "created_at",
    },
    "pricing_versions": {
        "pricing_version_id",
        "scope_id",
        "artifact_digest",
        "captured_at",
        "valid_until",
        "billing_account_id",
        "plan_id",
        "credential_fingerprint",
        "provider_spend_guard_mode",
        "created_at",
    },
    "pricing_operation_registrations": {
        "pricing_version_id",
        "operation",
        "http_method",
        "endpoint",
        "billing_sku",
        "request_shape_digest",
        "certified_request_maximum_microusd",
    },
    "run_database_preflight_registrations": {
        "registration_id",
        "scope_id",
        "canonical_run_database_path",
        "canonical_path_digest",
        "run_database_instance_id",
        "run_schema_version",
        "config_digest",
        "preflight_proof_digest",
        "valid_until",
        "created_at",
    },
    "run_database_preflight_proofs": {
        "registration_id",
        "scope_id",
        "pricing_version_id",
        "pricing_artifact_digest",
        "pricing_captured_at",
        "billing_finality_coverage",
        "covered_operations_digest",
        "startup_horizon_policy",
        "startup_horizon_seconds",
        "valid_until",
        "preflight_proof_digest",
        "created_at",
    },
    "budget_authority_event_batches": {
        "batch_id",
        "scope_id",
        "batch_operation_id",
        "pre_sequence",
        "pre_digest",
        "first_sequence",
        "last_sequence",
        "batch_count",
        "ordered_event_digest_set_digest",
        "final_sequence",
        "final_digest",
        "batch_digest",
        "created_at",
    },
    "budget_authority_events": {
        "event_id",
        "scope_id",
        "sequence",
        "previous_digest",
        "event_type",
        "payload_json",
        "event_digest",
        "batch_id",
        "batch_operation_id",
        "batch_index",
        "batch_count",
        "created_at",
    },
    "run_activations": {
        "activation_id",
        "creation_request_id",
        "activation_receipt_id",
        "scope_id",
        "run_id",
        "registration_id",
        "run_database_instance_id",
        "canonical_run_database_path_digest",
        "config_digest",
        "valid_until",
        "activated_event_id",
        "created_at",
    },
    "active_run_slots": {
        "slot_key",
        "scope_id",
        "activation_id",
        "admission_epoch",
        "created_at",
    },
    "budget_reservations": {
        "reservation_id",
        "activation_id",
        "canonical_call_key",
        "pricing_version_id",
        "request_hash",
        "reserved_cost_upper_bound_microusd",
        "admitted_sequence",
        "reservation_event_id",
        "created_at",
    },
    "provider_attempts": {
        "attempt_id",
        "reservation_id",
        "activation_id",
        "attempt_no",
        "created_at",
    },
    "dispatch_authorizations": {
        "dispatch_authorization_id",
        "attempt_id",
        "claim_owner",
        "claim_epoch",
        "lease_not_after",
        "admission_epoch",
        "admitted_sequence",
        "state",
        "created_at",
    },
    "dispatch_decisions": {
        "dispatch_decision_id",
        "attempt_id",
        "decision",
        "decision_event_id",
        "created_at",
    },
    "settlement_decisions": {
        "settlement_decision_id",
        "attempt_id",
        "outcome",
        "actual_cost_microusd",
        "billing_finality",
        "decision_event_id",
        "created_at",
    },
    "reconciliation_episodes": {
        "episode_id",
        "scope_id",
        "status",
        "cutoff_digest",
        "opened_event_id",
        "result_event_id",
        "created_at",
    },
    "reconciliation_adjustments": {
        "adjustment_id",
        "episode_id",
        "attempt_id",
        "adjustment_delta_microusd",
        "evidence_digest",
        "created_at",
    },
    "run_admission_gates": {
        "activation_id",
        "state",
        "admission_epoch",
        "base_admitted_watermark",
        "probe_tail_watermark",
        "effective_admitted_watermark",
        "watermark_frozen",
        "dispatch_kill_epoch",
        "updated_at",
    },
    "run_admission_blockers": {
        "blocker_id",
        "activation_id",
        "kind",
        "owner",
        "fence_class",
        "status",
        "source_digest",
        "created_at",
    },
    "provider_circuits": {
        "circuit_id",
        "activation_id",
        "provider",
        "operation_or_stage",
        "config_version",
        "state",
        "recovery_generation",
        "next_probe_at",
        "updated_at",
    },
    "circuit_probe_authorizations": {
        "probe_authorization_id",
        "circuit_id",
        "recovery_generation",
        "canonical_call_key",
        "owner",
        "lease_not_after",
        "status",
        "bound_attempt_id",
        "created_at",
    },
    "budget_completion_proofs": {
        "proof_id",
        "scope_id",
        "activation_id",
        "completion_outcome",
        "effective_committed_upper_bound_microusd",
        "proof_event_id",
        "proof_digest",
        "created_at",
    },
    "run_activation_aborts": {
        "abort_id",
        "creation_request_id",
        "activation_id",
        "fence_event_id",
        "abort_event_id",
        "reason_code",
        "created_at",
    },
    "run_release_projections": {
        "release_id",
        "activation_id",
        "proof_id",
        "release_event_id",
        "created_at",
    },
}


IMMUTABLE_AUDIT_ROWS = {
    "pricing_versions": ("pricing_version_id", "price-1"),
    "pricing_operation_registrations": ("operation", "search_posts"),
    "run_database_preflight_registrations": ("registration_id", "registration-1"),
    "run_database_preflight_proofs": ("registration_id", "registration-1"),
    "budget_authority_event_batches": ("batch_id", "batch-1"),
    "budget_authority_events": ("event_id", "event-1"),
    "run_activations": ("activation_id", "activation-1"),
    "budget_reservations": ("reservation_id", "reservation-1"),
    "provider_attempts": ("attempt_id", "attempt-1"),
    "dispatch_decisions": ("dispatch_decision_id", "dispatch-decision-1"),
    "settlement_decisions": ("settlement_decision_id", "settlement-1"),
    "reconciliation_episodes": ("episode_id", "episode-1"),
    "reconciliation_adjustments": ("adjustment_id", "adjustment-1"),
    "budget_completion_proofs": ("proof_id", "proof-1"),
    "run_release_projections": ("release_id", "release-1"),
}


ALTERNATE_UNIQUE_IDENTITIES = {
    "budget_authority_metadata": {
        "database_instance_id": ("database_instance_id",),
        "canonical_database_path": ("canonical_database_path",),
    },
    "live_budget_scopes": {
        "database_instance_id": ("database_instance_id",),
    },
    "run_database_preflight_proofs": {
        "preflight_proof_digest": ("preflight_proof_digest",),
    },
    "budget_authority_event_batches": {
        "batch_operation_id": ("batch_operation_id",),
        "batch_digest": ("batch_digest",),
    },
    "budget_authority_events": {
        "sequence": ("sequence",),
        "event_digest": ("event_digest",),
        "batch_id_batch_index": ("batch_id", "batch_index"),
    },
    "run_activations": {
        "creation_request_id": ("creation_request_id",),
        "activation_receipt_id": ("activation_receipt_id",),
        "run_id": ("run_id",),
        "activated_event_id": ("activated_event_id",),
    },
    "active_run_slots": {
        "slot_key": ("slot_key",),
        "activation_id": ("activation_id",),
    },
    "budget_reservations": {
        "activation_id_canonical_call_key": (
            "activation_id",
            "canonical_call_key",
        ),
        "activation_id_admitted_sequence": (
            "activation_id",
            "admitted_sequence",
        ),
    },
    "provider_attempts": {
        "reservation_id_attempt_no": ("reservation_id", "attempt_no"),
    },
    "dispatch_authorizations": {
        "attempt_id_claim_epoch": ("attempt_id", "claim_epoch"),
    },
    "dispatch_decisions": {
        "attempt_id": ("attempt_id",),
    },
    "settlement_decisions": {
        "attempt_id": ("attempt_id",),
    },
    "reconciliation_episodes": {
        "open_scope": ("scope_id",),
    },
    "reconciliation_adjustments": {
        "episode_id_attempt_id_evidence_digest": (
            "episode_id",
            "attempt_id",
            "evidence_digest",
        ),
    },
    "run_admission_blockers": {
        "activation_id_kind_source_digest": (
            "activation_id",
            "kind",
            "source_digest",
        ),
    },
    "provider_circuits": {
        "activation_id_provider_operation_or_stage_config_version": (
            "activation_id",
            "provider",
            "operation_or_stage",
            "config_version",
        ),
    },
    "circuit_probe_authorizations": {
        "circuit_id_recovery_generation": (
            "circuit_id",
            "recovery_generation",
        ),
    },
    "budget_completion_proofs": {
        "activation_id": ("activation_id",),
        "proof_event_id": ("proof_event_id",),
        "proof_digest": ("proof_digest",),
    },
    "run_activation_aborts": {
        "creation_request_id": ("creation_request_id",),
        "activation_id": ("activation_id",),
        "fence_event_id": ("fence_event_id",),
        "abort_event_id": ("abort_event_id",),
    },
    "run_release_projections": {
        "activation_id": ("activation_id",),
        "proof_id": ("proof_id",),
        "release_event_id": ("release_event_id",),
    },
}


class BudgetAuthoritySchemaTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.authority_path = (
            Path(self.temp_dir.name) / "live-budget-authority.sqlite"
        ).resolve()
        self.manifest = {
            "database_instance_id": "authority-instance-1",
            "live_budget_scope_id": "live-scope-1",
            "canonical_database_path": str(self.authority_path),
            "hard_tikhub_cost_microusd": 7_000_000,
            "currency": "USD",
            "provider_spend_guard_mode": "certified_request_maximum",
        }

    def tearDown(self):
        self.temp_dir.cleanup()

    def _initialize(self, manifest=None):
        initialize_budget_authority(
            self.authority_path,
            self.manifest if manifest is None else manifest,
            NOW,
        )

    def _initialize_legacy_v1_authority_with_history(self):
        con = sqlite3.connect(self.authority_path)
        try:
            con.execute("PRAGMA foreign_keys=ON")
            con.execute(_MIGRATION_TABLE_SQL)
            for statement in _MIGRATION_001:
                con.execute(statement)
            con.execute(
                "INSERT INTO budget_schema_migrations VALUES(?,?,?)",
                (1, "initial_budget_authority", NOW),
            )
            con.execute(
                "INSERT INTO budget_authority_metadata VALUES(1,?,?,?,?)",
                (
                    self.manifest["database_instance_id"],
                    str(self.authority_path),
                    _path_digest(str(self.authority_path)),
                    NOW,
                ),
            )
            con.execute(
                """
                INSERT INTO live_budget_scopes VALUES(
                  ?,?,7000000,'USD','open','verified',
                  'certified_request_maximum',?
                )
                """,
                (
                    self.manifest["live_budget_scope_id"],
                    self.manifest["database_instance_id"],
                    NOW,
                ),
            )
            self._seed_valid_graph(con)
        finally:
            con.close()

    @contextmanager
    def _connect(self):
        con = sqlite3.connect(self.authority_path)
        try:
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA foreign_keys=ON")
            yield con
        finally:
            con.close()

    @staticmethod
    def _table_names(con):
        return {
            row[0]
            for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }

    @staticmethod
    def _columns(con, table):
        return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}

    @staticmethod
    def _digest(label):
        return hashlib.sha256(label.encode("utf-8")).hexdigest()

    def _fixture_activation_identity(self, suffix):
        suffix = str(suffix)
        config_digest = {
            "1": DIGEST_B,
            "2": DIGEST_E,
        }.get(suffix, self._digest(f"config:{suffix}"))
        preflight_proof_digest = {
            "1": DIGEST_C,
            "2": DIGEST_F,
        }.get(suffix, self._digest(f"preflight:{suffix}"))
        return {
            "creation_request_id": f"creation-{suffix}",
            "activation_receipt_id": f"activation-receipt-{suffix}",
            "config_digest": config_digest,
            "preflight_proof_digest": preflight_proof_digest,
            "pricing_version_id": "price-1",
            "pricing_artifact_digest": DIGEST_A,
            "pricing_captured_at": NOW,
            "billing_finality_coverage": (
                "certified_maximum_through_billing_terminal"
            ),
            "covered_operations_digest": DIGEST_F,
            "startup_horizon_policy": "study_creation_startup:v1",
            "startup_horizon_seconds": 600,
            "valid_until": LATER,
        }

    def _ensure_fixture_pricing(self, con):
        if con.execute(
            "SELECT 1 FROM pricing_versions WHERE pricing_version_id='price-1'"
        ).fetchone() is not None:
            return
        con.execute(
            "INSERT INTO pricing_versions("
            "pricing_version_id,scope_id,artifact_digest,captured_at,valid_until,"
            "billing_account_id,plan_id,credential_fingerprint,"
            "provider_spend_guard_mode,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                "price-1", "live-scope-1", DIGEST_A, NOW, LATER,
                "billing-1", "plan-1", DIGEST_B,
                "certified_request_maximum", NOW,
            ),
        )
        con.execute(
            "INSERT INTO pricing_operation_registrations("
            "pricing_version_id,operation,http_method,endpoint,billing_sku,"
            "request_shape_digest,certified_request_maximum_microusd) "
            "VALUES(?,?,?,?,?,?,?)",
            (
                "price-1", "search_posts", "GET", "/api/search/posts",
                "search-posts", DIGEST_A, 100_000,
            ),
        )

    def _insert_fixture_preflight_proof(self, con, *, suffix, registration_id):
        self._ensure_fixture_pricing(con)
        identity = self._fixture_activation_identity(suffix)
        con.execute(
            "INSERT INTO run_database_preflight_proofs("
            "registration_id,scope_id,pricing_version_id,pricing_artifact_digest,"
            "pricing_captured_at,billing_finality_coverage,covered_operations_digest,"
            "startup_horizon_policy,startup_horizon_seconds,valid_until,"
            "preflight_proof_digest,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                registration_id,
                "live-scope-1",
                identity["pricing_version_id"],
                identity["pricing_artifact_digest"],
                identity["pricing_captured_at"],
                identity["billing_finality_coverage"],
                identity["covered_operations_digest"],
                identity["startup_horizon_policy"],
                identity["startup_horizon_seconds"],
                identity["valid_until"],
                identity["preflight_proof_digest"],
                NOW,
            ),
        )

    def _insert_event_batch(
        self,
        con,
        *,
        batch_id,
        operation_id,
        events,
        pre_sequence=None,
        pre_digest=None,
    ):
        if pre_sequence is None or pre_digest is None:
            tail = con.execute(
                """
                SELECT sequence,event_digest
                FROM budget_authority_events
                ORDER BY sequence DESC
                LIMIT 1
                """
            ).fetchone()
            if tail is None:
                pre_sequence = 0
                pre_digest = DIGEST_A
            else:
                pre_sequence = tail[0]
                pre_digest = tail[1]

        normalized_events = []
        for event_id, event_type, payload in events:
            normalized_payload = dict(payload)
            if (
                event_type == "run_activated"
                and {"activation_id", "run_id", "registration_id"}
                <= normalized_payload.keys()
            ):
                suffix = str(normalized_payload["activation_id"]).removeprefix(
                    "activation-"
                )
                for key, value in self._fixture_activation_identity(suffix).items():
                    normalized_payload.setdefault(key, value)
            normalized_events.append((event_id, event_type, normalized_payload))
        events = tuple(normalized_events)

        event_digests = [
            self._digest(f"event:{batch_id}:{index}:{event_id}")
            for index, (event_id, _event_type, _payload) in enumerate(events)
        ]
        batch_count = len(events)
        first_sequence = pre_sequence + 1
        last_sequence = pre_sequence + batch_count
        con.execute(
            """
            INSERT INTO budget_authority_event_batches(
              batch_id,scope_id,batch_operation_id,pre_sequence,pre_digest,
              first_sequence,last_sequence,batch_count,
              ordered_event_digest_set_digest,final_sequence,final_digest,
              batch_digest,created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                batch_id,
                "live-scope-1",
                operation_id,
                pre_sequence,
                pre_digest,
                first_sequence,
                last_sequence,
                batch_count,
                self._digest("ordered:" + "|".join(event_digests)),
                last_sequence,
                event_digests[-1],
                self._digest(f"batch:{batch_id}:{operation_id}"),
                NOW,
            ),
        )

        previous_digest = pre_digest
        for index, ((event_id, event_type, payload), event_digest) in enumerate(
            zip(events, event_digests)
        ):
            con.execute(
                """
                INSERT INTO budget_authority_events(
                  event_id,scope_id,sequence,previous_digest,event_type,
                  payload_json,event_digest,batch_id,batch_operation_id,
                  batch_index,batch_count,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    event_id,
                    "live-scope-1",
                    first_sequence + index,
                    previous_digest,
                    event_type,
                    json.dumps(payload, sort_keys=True),
                    event_digest,
                    batch_id,
                    operation_id,
                    index,
                    batch_count,
                    NOW,
                ),
            )
            previous_digest = event_digest

        return {
            "pre_sequence": pre_sequence,
            "pre_digest": pre_digest,
            "first_sequence": first_sequence,
            "last_sequence": last_sequence,
            "event_digests": event_digests,
            "final_digest": event_digests[-1],
        }

    def _insert_registration_and_activation(
        self,
        con,
        *,
        suffix,
        activation_event_id,
    ):
        activation_id = f"activation-{suffix}"
        registration_id = f"registration-{suffix}"
        path_digest = self._digest(f"path:{suffix}")
        con.execute(
            """
            INSERT INTO run_database_preflight_registrations(
              registration_id,scope_id,canonical_run_database_path,
              canonical_path_digest,run_database_instance_id,run_schema_version,
              config_digest,preflight_proof_digest,valid_until,created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?)
            """,
            (
                registration_id,
                "live-scope-1",
                f"D:/isolated/{suffix}.sqlite",
                path_digest,
                f"run-db-instance-{suffix}",
                9,
                self._digest(f"config:{suffix}"),
                self._digest(f"preflight:{suffix}"),
                LATER,
                NOW,
            ),
        )
        self._insert_fixture_preflight_proof(
            con, suffix=suffix, registration_id=registration_id
        )
        con.execute(
            """
            INSERT INTO run_activations(
              activation_id,creation_request_id,activation_receipt_id,
              scope_id,run_id,registration_id,
              run_database_instance_id,canonical_run_database_path_digest,
              config_digest,valid_until,activated_event_id,created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                activation_id,
                self._fixture_activation_identity(suffix)["creation_request_id"],
                self._fixture_activation_identity(suffix)["activation_receipt_id"],
                "live-scope-1",
                f"run-{suffix}",
                registration_id,
                f"run-db-instance-{suffix}",
                path_digest,
                self._fixture_activation_identity(suffix)["config_digest"],
                LATER,
                activation_event_id,
                NOW,
            ),
        )
        return activation_id

    def _seed_valid_graph(self, con):
        self._ensure_fixture_pricing(con)
        con.execute(
            """
            INSERT INTO run_database_preflight_registrations(
              registration_id,scope_id,canonical_run_database_path,
              canonical_path_digest,run_database_instance_id,run_schema_version,
              config_digest,preflight_proof_digest,valid_until,created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?)
            """,
            (
                "registration-1", "live-scope-1", "D:/isolated/run.sqlite",
                DIGEST_A, "run-db-instance-1", 9, DIGEST_B, DIGEST_C, LATER, NOW,
            ),
        )
        self._insert_fixture_preflight_proof(
            con, suffix="1", registration_id="registration-1"
        )
        self._insert_event_batch(
            con,
            batch_id="batch-1",
            operation_id="operation-1",
            events=(
                (
                    "event-1",
                    "run_activated",
                    {
                        "activation_id": "activation-1",
                        "creation_request_id": "creation-1",
                        "activation_receipt_id": "activation-receipt-1",
                        "run_id": "run-1",
                        "registration_id": "registration-1",
                        "config_digest": DIGEST_B,
                        "valid_until": LATER,
                    },
                ),
                (
                    "event-reservation-1",
                    "budget_reserved",
                    {
                        "activation_id": "activation-1",
                        "reservation_id": "reservation-1",
                        "canonical_call_key": "call-1",
                        "pricing_version_id": "price-1",
                        "request_hash": DIGEST_B,
                        "reserved_cost_upper_bound_microusd": 100_000,
                        "admitted_sequence": 1,
                    },
                ),
                (
                    "event-dispatch-1",
                    "dispatch_started",
                    {
                        "activation_id": "activation-1",
                        "attempt_id": "attempt-1",
                        "dispatch_decision_id": "dispatch-decision-1",
                        "decision": "dispatch_started",
                    },
                ),
                (
                    "event-settlement-1",
                    "settlement_decided",
                    {
                        "activation_id": "activation-1",
                        "attempt_id": "attempt-1",
                        "settlement_decision_id": "settlement-1",
                        "outcome": "within_reservation",
                        "actual_cost_microusd": 100_000,
                        "billing_finality": "billing_terminal",
                    },
                ),
                (
                    "event-reconciliation-open-1",
                    "reconciliation_opened",
                    {
                        "activation_id": "activation-1",
                        "episode_id": "episode-1",
                        "scope_id": "live-scope-1",
                        "status": "open",
                    },
                ),
                (
                    "event-reconciliation-result-1",
                    "budget_reconciled",
                    {
                        "activation_id": "activation-1",
                        "episode_id": "episode-1",
                        "scope_id": "live-scope-1",
                        "status": "reconciled",
                    },
                ),
                (
                    "event-proof-1",
                    "run_budget_drained",
                    {
                        "scope_id": "live-scope-1",
                        "activation_id": "activation-1",
                        "proof_id": "proof-1",
                        "completion_outcome": "complete_limited",
                        "effective_committed_upper_bound_microusd": 100_001,
                        "proof_digest": DIGEST_C,
                    },
                ),
                (
                    "event-release-1",
                    "run_released",
                    {
                        "activation_id": "activation-1",
                        "release_id": "release-1",
                        "terminal_proof_identity": "proof-1",
                        "terminal_proof_kind": "budget_completion_proof",
                    },
                ),
            ),
            pre_sequence=0,
            pre_digest=DIGEST_A,
        )
        con.execute(
            """
            INSERT INTO run_activations(
              activation_id,creation_request_id,activation_receipt_id,
              scope_id,run_id,registration_id,
              run_database_instance_id,canonical_run_database_path_digest,
              config_digest,valid_until,activated_event_id,created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                "activation-1", "creation-1", "activation-receipt-1",
                "live-scope-1", "run-1", "registration-1",
                "run-db-instance-1", DIGEST_A, DIGEST_B, LATER,
                "event-1", NOW,
            ),
        )
        con.execute(
            """
            INSERT INTO active_run_slots(
              slot_key,scope_id,activation_id,admission_epoch,created_at
            ) VALUES(1,?,?,?,?)
            """,
            ("live-scope-1", "activation-1", 1, NOW),
        )
        con.execute(
            """
            INSERT INTO budget_reservations(
              reservation_id,activation_id,canonical_call_key,pricing_version_id,
              request_hash,reserved_cost_upper_bound_microusd,admitted_sequence,
              reservation_event_id,created_at
            ) VALUES(?,?,?,?,?,?,?,?,?)
            """,
            (
                "reservation-1", "activation-1", "call-1", "price-1",
                DIGEST_B, 100_000, 1, "event-reservation-1", NOW,
            ),
        )
        con.execute(
            """
            INSERT INTO provider_attempts(
              attempt_id,reservation_id,activation_id,attempt_no,created_at
            ) VALUES(?,?,?,?,?)
            """,
            ("attempt-1", "reservation-1", "activation-1", 1, NOW),
        )
        con.execute(
            """
            INSERT INTO dispatch_authorizations(
              dispatch_authorization_id,attempt_id,claim_owner,claim_epoch,
              lease_not_after,admission_epoch,admitted_sequence,state,created_at
            ) VALUES(?,?,?,?,?,?,?,?,?)
            """,
            (
                "dispatch-auth-1", "attempt-1", "worker-1", 1, LATER,
                1, 1, "claimed", NOW,
            ),
        )
        con.execute(
            """
            INSERT INTO dispatch_decisions(
              dispatch_decision_id,attempt_id,decision,decision_event_id,created_at
            ) VALUES(?,?,?,?,?)
            """,
            (
                "dispatch-decision-1", "attempt-1", "dispatch_started",
                "event-dispatch-1", NOW,
            ),
        )
        con.execute(
            """
            INSERT INTO settlement_decisions(
              settlement_decision_id,attempt_id,outcome,actual_cost_microusd,
              billing_finality,decision_event_id,created_at
            ) VALUES(?,?,?,?,?,?,?)
            """,
            (
                "settlement-1", "attempt-1", "within_reservation", 100_000,
                "billing_terminal", "event-settlement-1", NOW,
            ),
        )
        con.execute(
            """
            INSERT INTO reconciliation_episodes(
              episode_id,scope_id,status,cutoff_digest,opened_event_id,
              result_event_id,created_at
            ) VALUES(?,?,?,?,?,?,?)
            """,
            (
                "episode-1", "live-scope-1", "open", DIGEST_A,
                "event-reconciliation-open-1", None, NOW,
            ),
        )
        con.execute(
            """
            INSERT INTO reconciliation_adjustments(
              adjustment_id,episode_id,attempt_id,adjustment_delta_microusd,
              evidence_digest,created_at
            ) VALUES(?,?,?,?,?,?)
            """,
            ("adjustment-1", "episode-1", "attempt-1", 1, DIGEST_B, NOW),
        )
        con.execute(
            """
            UPDATE reconciliation_episodes
            SET status='reconciled',
                result_event_id='event-reconciliation-result-1'
            WHERE episode_id='episode-1'
            """
        )
        con.execute(
            """
            INSERT INTO run_admission_gates(
              activation_id,state,admission_epoch,base_admitted_watermark,
              probe_tail_watermark,effective_admitted_watermark,
              watermark_frozen,dispatch_kill_epoch,updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?)
            """,
            ("activation-1", "permanently_fenced", 2, 1, 1, 1, 1, 1, NOW),
        )
        con.execute(
            """
            INSERT INTO run_admission_blockers(
              blocker_id,activation_id,kind,owner,fence_class,status,
              source_digest,created_at
            ) VALUES(?,?,?,?,?,?,?,?)
            """,
            (
                "blocker-1", "activation-1", "completion_seal", "terminal",
                "permanent", "open", DIGEST_C, NOW,
            ),
        )
        con.execute(
            """
            INSERT INTO provider_circuits(
              circuit_id,activation_id,provider,operation_or_stage,
              config_version,state,recovery_generation,next_probe_at,updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?)
            """,
            (
                "circuit-1", "activation-1", "tikhub", "search_posts",
                "v5", "half_open", 1, None, NOW,
            ),
        )
        con.execute(
            """
            INSERT INTO circuit_probe_authorizations(
              probe_authorization_id,circuit_id,recovery_generation,
              canonical_call_key,owner,lease_not_after,status,bound_attempt_id,
              created_at
            ) VALUES(?,?,?,?,?,?,?,?,?)
            """,
            (
                "probe-1", "circuit-1", 1, "call-1", "worker-1",
                LATER, "issued", None, NOW,
            ),
        )
        con.execute(
            """
            UPDATE circuit_probe_authorizations
            SET status='bound',bound_attempt_id='attempt-1'
            WHERE probe_authorization_id='probe-1'
            """
        )
        con.execute(
            """
            UPDATE circuit_probe_authorizations SET status='send_committed'
            WHERE probe_authorization_id='probe-1'
            """
        )
        con.execute(
            """
            UPDATE provider_circuits SET state='superseded_terminal'
            WHERE circuit_id='circuit-1'
            """
        )
        con.execute(
            """
            INSERT INTO budget_completion_proofs(
              proof_id,scope_id,activation_id,completion_outcome,
              effective_committed_upper_bound_microusd,proof_event_id,
              proof_digest,created_at
            ) VALUES(?,?,?,?,?,?,?,?)
            """,
            (
                "proof-1", "live-scope-1", "activation-1",
                "complete_limited", 100_001, "event-proof-1", DIGEST_C, NOW,
            ),
        )
        con.execute(
            """
            INSERT INTO run_release_projections(
              release_id,activation_id,proof_id,release_event_id,
              terminal_proof_kind,terminal_proof_identity,created_at
            ) VALUES(?,?,?,?,?,?,?)
            """,
            (
                "release-1",
                "activation-1",
                "proof-1",
                "event-release-1",
                "budget_completion_proof",
                "proof-1",
                NOW,
            ),
        )
        con.commit()

    def _seed_second_batch(self, con):
        tail = con.execute(
            """
            SELECT sequence,event_digest
            FROM budget_authority_events
            ORDER BY sequence DESC
            LIMIT 1
            """
        ).fetchone()
        next_sequence = tail[0] + 1
        previous_digest = tail[1]
        event_digest = self._digest("event:batch-2:0:event-2")
        con.execute(
            """
            INSERT INTO budget_authority_event_batches(
              batch_id,scope_id,batch_operation_id,pre_sequence,pre_digest,
              first_sequence,last_sequence,batch_count,
              ordered_event_digest_set_digest,final_sequence,final_digest,
              batch_digest,created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                "batch-2", "live-scope-1", "operation-2",
                tail[0], previous_digest, next_sequence, next_sequence, 1,
                self._digest(f"ordered:{event_digest}"), next_sequence,
                event_digest, self._digest("batch:batch-2:operation-2"), NOW,
            ),
        )
        return next_sequence, previous_digest, event_digest

    def _seed_second_event(self, con):
        next_sequence, previous_digest, event_digest = self._seed_second_batch(con)
        con.execute(
            """
            INSERT INTO budget_authority_events(
              event_id,scope_id,sequence,previous_digest,event_type,payload_json,
              event_digest,batch_id,batch_operation_id,batch_index,batch_count,
              created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                "event-2", "live-scope-1", next_sequence, previous_digest,
                "run_activated",
                json.dumps(
                    {
                        "activation_id": "activation-2",
                        "creation_request_id": "creation-2",
                        "activation_receipt_id": "activation-receipt-2",
                        "run_id": "run-2",
                        "registration_id": "registration-2",
                        "config_digest": DIGEST_E,
                        **{
                            key: value
                            for key, value in self._fixture_activation_identity("2").items()
                            if key not in {
                                "creation_request_id",
                                "activation_receipt_id",
                                "config_digest",
                            }
                        },
                        "valid_until": LATER,
                    }
                ), event_digest,
                "batch-2", "operation-2", 0, 1, NOW,
            ),
        )

    def _seed_second_registration(self, con):
        con.execute(
            """
            INSERT INTO run_database_preflight_registrations(
              registration_id,scope_id,canonical_run_database_path,
              canonical_path_digest,run_database_instance_id,run_schema_version,
              config_digest,preflight_proof_digest,valid_until,created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?)
            """,
            (
                "registration-2", "live-scope-1", "D:/isolated/run-2.sqlite",
                DIGEST_D, "run-db-instance-2", 9, DIGEST_E, DIGEST_F, LATER, NOW,
            ),
        )
        self._insert_fixture_preflight_proof(
            con, suffix="2", registration_id="registration-2"
        )

    def _seed_second_activation(self, con):
        self._seed_second_registration(con)
        self._seed_second_event(con)
        con.execute(
            """
            INSERT INTO run_activations(
              activation_id,creation_request_id,activation_receipt_id,
              scope_id,run_id,registration_id,
              run_database_instance_id,canonical_run_database_path_digest,
              config_digest,valid_until,activated_event_id,created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                "activation-2", "creation-2", "activation-receipt-2",
                "live-scope-1", "run-2", "registration-2",
                "run-db-instance-2", DIGEST_D, DIGEST_E, LATER,
                "event-2", NOW,
            ),
        )

    def _seed_open_activation_without_release(self, con):
        self._insert_event_batch(
            con,
            batch_id="batch-open-activation",
            operation_id="operation-open-activation",
            events=(
                (
                    "event-open-activation",
                    "run_activated",
                    {
                        "activation_id": "activation-open",
                        "run_id": "run-open",
                        "registration_id": "registration-open",
                    },
                ),
            ),
        )
        self._insert_registration_and_activation(
            con,
            suffix="open",
            activation_event_id="event-open-activation",
        )
        con.execute(
            """
            INSERT INTO active_run_slots(
              slot_key,scope_id,activation_id,admission_epoch,created_at
            ) VALUES(1,?,?,?,?)
            """,
            ("live-scope-1", "activation-open", 1, NOW),
        )

    def _seed_extra_attempt(self, con, *, suffix="extra", activation_id="activation-1"):
        reservation_id = f"reservation-{suffix}"
        attempt_id = f"attempt-{suffix}"
        call_key = f"call-{suffix}"
        admitted_sequence = 2 if activation_id == "activation-1" else 1
        request_hash = self._digest(f"request:{suffix}")
        event_id = f"event-reservation-{suffix}"
        self._insert_event_batch(
            con,
            batch_id=f"batch-reservation-{suffix}",
            operation_id=f"operation-reservation-{suffix}",
            events=(
                (
                    event_id,
                    "budget_reserved",
                    {
                        "activation_id": activation_id,
                        "reservation_id": reservation_id,
                        "canonical_call_key": call_key,
                        "pricing_version_id": "price-1",
                        "request_hash": request_hash,
                        "reserved_cost_upper_bound_microusd": 1,
                        "admitted_sequence": admitted_sequence,
                    },
                ),
            ),
        )
        con.execute(
            """
            INSERT INTO budget_reservations(
              reservation_id,activation_id,canonical_call_key,pricing_version_id,
              request_hash,reserved_cost_upper_bound_microusd,admitted_sequence,
              reservation_event_id,created_at
            ) VALUES(?,?,?,?,?,?,?,?,?)
            """,
            (
                reservation_id,
                activation_id,
                call_key,
                "price-1",
                request_hash,
                1,
                admitted_sequence,
                event_id,
                NOW,
            ),
        )
        con.execute(
            """
            INSERT INTO provider_attempts(
              attempt_id,reservation_id,activation_id,attempt_no,created_at
            ) VALUES(?,?,?,?,?)
            """,
            (attempt_id, reservation_id, activation_id, 1, NOW),
        )
        return attempt_id

    def test_authority_migration_is_idempotent_and_has_required_tables(self):
        self._initialize()
        self._initialize()
        with self._connect() as con:
            self.assertLessEqual(set(EXPECTED_COLUMNS), self._table_names(con))
            self.assertEqual(
                [
                    (1, "initial_budget_authority"),
                    (2, "allow_reusable_preflight_registration"),
                ],
                [
                    tuple(row)
                    for row in con.execute(
                        """
                        SELECT version,name
                        FROM budget_schema_migrations
                        ORDER BY version
                        """
                    )
                ],
            )
            for table, expected in EXPECTED_COLUMNS.items():
                with self.subTest(table=table):
                    self.assertLessEqual(expected, self._columns(con, table))

    def test_v1_authority_with_history_migrates_to_reusable_registration(self):
        self._initialize_legacy_v1_authority_with_history()

        self._initialize()

        with self._connect() as con:
            self.assertEqual(
                [
                    (1, "initial_budget_authority"),
                    (2, "allow_reusable_preflight_registration"),
                ],
                [
                    tuple(row)
                    for row in con.execute(
                        """
                        SELECT version,name
                        FROM budget_schema_migrations
                        ORDER BY version
                        """
                    )
                ],
            )
            run_activations_sql = con.execute(
                """
                SELECT sql
                FROM sqlite_master
                WHERE type='table' AND name='run_activations'
                """
            ).fetchone()[0]
            self.assertNotIn(
                "registration_id text not null unique",
                " ".join(run_activations_sql.split()).casefold(),
            )
            self.assertIsNone(
                con.execute(
                    """
                    SELECT 1
                    FROM sqlite_master
                    WHERE type='trigger'
                      AND name='run_activations_no_registration_id_replace'
                    """
                ).fetchone()
            )
            self.assertEqual(
                1,
                con.execute("SELECT COUNT(*) FROM run_activations").fetchone()[0],
            )
            self.assertEqual(
                1,
                con.execute("SELECT COUNT(*) FROM provider_attempts").fetchone()[0],
            )
            self.assertEqual(
                1,
                con.execute(
                    "SELECT COUNT(*) FROM run_release_projections"
                ).fetchone()[0],
            )
            self.assertEqual([], list(con.execute("PRAGMA foreign_key_check")))

    def test_scope_is_exactly_the_fixed_seven_usd_manifest(self):
        self._initialize()
        with self._connect() as con:
            row = con.execute(
                """
                SELECT hard_tikhub_cost_microusd,currency,scope_lifecycle,
                       scope_integrity,provider_spend_guard_mode
                FROM live_budget_scopes
                """
            ).fetchone()
            self.assertEqual(
                (
                    7_000_000,
                    "USD",
                    "open",
                    "verified",
                    "certified_request_maximum",
                ),
                tuple(row),
            )

        for field, wrong_value in (
            ("hard_tikhub_cost_microusd", 7_000_001),
            ("currency", "CNY"),
            ("provider_spend_guard_mode", "estimated_average"),
        ):
            with self.subTest(field=field):
                drifted = dict(self.manifest)
                drifted[field] = wrong_value
                with self.assertRaises(ValueError):
                    self._initialize(drifted)

    def test_single_active_slot_and_stable_registrations_are_unique(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO pricing_operation_registrations(
                      pricing_version_id,operation,http_method,endpoint,
                      billing_sku,request_shape_digest,
                      certified_request_maximum_microusd
                    ) VALUES(?,?,?,?,?,?,?)
                    """,
                    (
                        "price-1", "search_posts", "GET", "/other",
                        "other", DIGEST_B, 1,
                    ),
                )

    def test_scope_projection_can_transition_to_failed_and_closed(self):
        self._initialize()
        with self._connect() as con:
            self._insert_event_batch(
                con,
                batch_id="batch-scope-failed",
                operation_id="operation-scope-failed",
                events=(
                    (
                        "event-scope-failed",
                        "budget_integrity_failed",
                        {
                            "scope_id": "live-scope-1",
                            "scope_integrity": "failed",
                            "scope_lifecycle": "permanently_closed",
                        },
                    ),
                ),
            )
            con.execute(
                """
                UPDATE live_budget_scopes
                SET scope_integrity='failed',scope_lifecycle='permanently_closed'
                WHERE scope_id='live-scope-1'
                """
            )
            self.assertEqual(
                ("permanently_closed", "failed"),
                tuple(
                    con.execute(
                        """
                        SELECT scope_lifecycle,scope_integrity
                        FROM live_budget_scopes
                        WHERE scope_id='live-scope-1'
                        """
                    ).fetchone()
                ),
            )

    def test_scope_transition_without_canonical_event_is_rejected(self):
        self._initialize()
        with self._connect() as con:
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    UPDATE live_budget_scopes
                    SET scope_integrity='failed',
                        scope_lifecycle='permanently_closed'
                    WHERE scope_id='live-scope-1'
                    """
                )

    def test_scope_transition_consumes_matching_canonical_event_once(self):
        self._initialize()
        with self._connect() as con:
            self._insert_event_batch(
                con,
                batch_id="batch-historical-scope-failed",
                operation_id="operation-historical-scope-failed",
                events=(
                    (
                        "event-historical-scope-failed",
                        "budget_integrity_failed",
                        {
                            "scope_id": "live-scope-1",
                            "scope_integrity": "failed",
                            "scope_lifecycle": "permanently_closed",
                        },
                    ),
                ),
            )
            con.commit()

            con.execute(
                """
                UPDATE live_budget_scopes
                SET scope_integrity='failed',
                    scope_lifecycle='permanently_closed'
                WHERE scope_id='live-scope-1'
                """
            )
            self.assertEqual(
                (
                    "event-historical-scope-failed",
                    "live_budget_scope",
                    "live-scope-1",
                ),
                tuple(
                    con.execute(
                        """
                        SELECT event_id,projection_kind,projection_identity
                        FROM budget_authority_event_consumptions
                        WHERE event_id='event-historical-scope-failed'
                        """
                    ).fetchone()
                )
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO budget_authority_event_consumptions(
                      event_id,projection_kind,projection_identity,consumed_at
                    ) VALUES(?,?,?,?)
                    """,
                    (
                        "event-historical-scope-failed",
                        "live_budget_scope",
                        "live-scope-1",
                        NOW,
                    ),
                )

    def test_scope_transition_cannot_consume_a_stale_matching_event(self):
        self._initialize()
        with self._connect() as con:
            required_payload = {
                "scope_id": "live-scope-1",
                "scope_integrity": "reconciliation_required",
                "scope_lifecycle": "open",
            }
            for suffix in ("old", "current"):
                self._insert_event_batch(
                    con,
                    batch_id=f"batch-scope-required-{suffix}",
                    operation_id=f"operation-scope-required-{suffix}",
                    events=((
                        f"event-scope-required-{suffix}",
                        "reconciliation_required",
                        required_payload,
                    ),),
                )
            con.execute(
                "UPDATE live_budget_scopes "
                "SET scope_integrity='reconciliation_required' "
                "WHERE scope_id='live-scope-1'"
            )
            self.assertEqual(
                0,
                con.execute(
                    "SELECT COUNT(*) FROM budget_authority_event_consumptions "
                    "WHERE event_id='event-scope-required-old'"
                ).fetchone()[0],
            )
            self._insert_event_batch(
                con,
                batch_id="batch-scope-reconciled-current",
                operation_id="operation-scope-reconciled-current",
                events=((
                    "event-scope-reconciled-current",
                    "budget_reconciled",
                    {
                        "scope_id": "live-scope-1",
                        "scope_integrity": "verified",
                        "scope_lifecycle": "open",
                    },
                ),),
            )
            con.execute(
                "UPDATE live_budget_scopes SET scope_integrity='verified' "
                "WHERE scope_id='live-scope-1'"
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "UPDATE live_budget_scopes "
                    "SET scope_integrity='reconciliation_required' "
                    "WHERE scope_id='live-scope-1'"
                )

    def test_scope_close_event_cannot_clear_reconciliation_requirement(self):
        self._initialize()
        with self._connect() as con:
            self._insert_event_batch(
                con,
                batch_id="batch-scope-required-before-close",
                operation_id="operation-scope-required-before-close",
                events=((
                    "event-scope-required-before-close",
                    "reconciliation_required",
                    {
                        "scope_id": "live-scope-1",
                        "scope_integrity": "reconciliation_required",
                        "scope_lifecycle": "open",
                    },
                ),),
            )
            con.execute(
                "UPDATE live_budget_scopes "
                "SET scope_integrity='reconciliation_required' "
                "WHERE scope_id='live-scope-1'"
            )
            self._insert_event_batch(
                con,
                batch_id="batch-scope-close-cross-wire",
                operation_id="operation-scope-close-cross-wire",
                events=((
                    "event-scope-close-cross-wire",
                    "scope_permanently_closed",
                    {
                        "scope_id": "live-scope-1",
                        "scope_integrity": "verified",
                        "scope_lifecycle": "permanently_closed",
                    },
                ),),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "UPDATE live_budget_scopes "
                    "SET scope_integrity='verified',"
                    "scope_lifecycle='permanently_closed' "
                    "WHERE scope_id='live-scope-1'"
                )

    def test_insert_or_replace_cannot_rewrite_authority_identity_or_state(self):
        self._initialize()
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO pricing_versions(
                  pricing_version_id,scope_id,artifact_digest,captured_at,
                  valid_until,billing_account_id,plan_id,credential_fingerprint,
                  provider_spend_guard_mode,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    "price-replace",
                    "live-scope-1",
                    DIGEST_A,
                    NOW,
                    LATER,
                    "billing-replace",
                    "plan-replace",
                    DIGEST_B,
                    "certified_request_maximum",
                    NOW,
                ),
            )
            self._insert_event_batch(
                con,
                batch_id="batch-replace-scope-failed",
                operation_id="operation-replace-scope-failed",
                events=(
                    (
                        "event-replace-scope-failed",
                        "budget_integrity_failed",
                        {
                            "scope_id": "live-scope-1",
                            "scope_integrity": "failed",
                            "scope_lifecycle": "permanently_closed",
                        },
                    ),
                ),
            )
            con.execute(
                """
                UPDATE live_budget_scopes
                SET scope_integrity='failed',
                    scope_lifecycle='permanently_closed'
                WHERE scope_id='live-scope-1'
                """
            )

            with self.subTest(table="budget_authority_metadata"):
                with self.assertRaises(sqlite3.IntegrityError):
                    con.execute(
                        """
                        INSERT OR REPLACE INTO budget_authority_metadata(
                          authority_schema_version,database_instance_id,
                          canonical_database_path,canonical_path_digest,created_at
                        ) VALUES(1,?,?,?,?)
                        """,
                        (
                            "authority-instance-1",
                            str(self.authority_path),
                            DIGEST_F,
                            NOW,
                        ),
                    )

            with self.subTest(table="pricing_versions"):
                with self.assertRaises(sqlite3.IntegrityError):
                    con.execute(
                        """
                        INSERT OR REPLACE INTO pricing_versions(
                          pricing_version_id,scope_id,artifact_digest,captured_at,
                          valid_until,billing_account_id,plan_id,
                          credential_fingerprint,provider_spend_guard_mode,
                          created_at
                        ) VALUES(?,?,?,?,?,?,?,?,?,?)
                        """,
                        (
                            "price-replace",
                            "live-scope-1",
                            DIGEST_D,
                            NOW,
                            LATER,
                            "billing-replace",
                            "plan-replace",
                            DIGEST_B,
                            "certified_request_maximum",
                            NOW,
                        ),
                    )

            with self.subTest(table="live_budget_scopes"):
                with self.assertRaises(sqlite3.IntegrityError):
                    con.execute(
                        """
                        INSERT OR REPLACE INTO live_budget_scopes(
                          scope_id,database_instance_id,
                          hard_tikhub_cost_microusd,currency,scope_lifecycle,
                          scope_integrity,provider_spend_guard_mode,created_at
                        ) VALUES(?,?,7000000,'USD','open','verified',?,?)
                        """,
                        (
                            "live-scope-1",
                            "authority-instance-1",
                            "certified_request_maximum",
                            NOW,
                        ),
                    )

    def test_every_alternate_unique_identity_has_an_explicit_insert_guard(self):
        self._initialize()
        with self._connect() as con:
            trigger_sql = {
                row[0]: " ".join(row[1].split()).casefold()
                for row in con.execute(
                    """
                    SELECT name,sql FROM sqlite_master
                    WHERE type='trigger' AND sql IS NOT NULL
                    """
                )
            }
            discovered_alternate_columns = {}
            for table in self._table_names(con) - {"budget_schema_migrations"}:
                primary_key_columns = {
                    row[1]
                    for row in con.execute(f"PRAGMA table_info({table})")
                    if row[5]
                }
                actual_alternate_columns = set()
                for index in con.execute(f"PRAGMA index_list({table})"):
                    if not index[2]:
                        continue
                    columns = tuple(
                        row[2]
                        for row in con.execute(
                            f"PRAGMA index_info({index[1]})"
                        )
                    )
                    if primary_key_columns.issubset(columns):
                        continue
                    actual_alternate_columns.add(columns)
                if actual_alternate_columns:
                    discovered_alternate_columns[table] = actual_alternate_columns

            self.assertEqual(
                {
                    table: set(identities.values())
                    for table, identities in ALTERNATE_UNIQUE_IDENTITIES.items()
                },
                discovered_alternate_columns,
            )
            for table, identities in ALTERNATE_UNIQUE_IDENTITIES.items():
                for identity_name in identities:
                    with self.subTest(table=table, identity=identity_name):
                        name = f"{table}_no_{identity_name}_replace"
                        self.assertIn(name, trigger_sql)
                        for column in identities[identity_name]:
                            self.assertIn(
                                f"existing.{column}=new.{column}",
                                trigger_sql[name],
                            )
            self.assertIn(
                "new.status='open' and existing.status='open'",
                trigger_sql["reconciliation_episodes_no_open_scope_replace"],
            )
            self.assertIn(
                "new.proof_id is not null",
                trigger_sql["run_release_projections_no_proof_id_replace"],
            )

    def test_insert_or_replace_cannot_replace_critical_logical_identities(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            con.execute("PRAGMA recursive_triggers=OFF")
            self.assertEqual(0, con.execute("PRAGMA recursive_triggers").fetchone()[0])
            con.execute(
                """
                INSERT INTO provider_circuits(
                  circuit_id,activation_id,provider,operation_or_stage,
                  config_version,state,recovery_generation,next_probe_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    "circuit-logical-old", "activation-1", "deepseek",
                    "logical-replace", "v5", "closed", 0, None, NOW,
                ),
            )
            con.execute(
                """
                INSERT INTO provider_circuits(
                  circuit_id,activation_id,provider,operation_or_stage,
                  config_version,state,recovery_generation,next_probe_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    "circuit-probe-replace", "activation-1", "tikhub",
                    "probe-replace", "v5", "half_open", 9, None, NOW,
                ),
            )
            con.execute(
                """
                INSERT INTO circuit_probe_authorizations(
                  probe_authorization_id,circuit_id,recovery_generation,
                  canonical_call_key,owner,lease_not_after,status,
                  bound_attempt_id,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    "probe-logical-old", "circuit-probe-replace", 9,
                    "call-probe-logical", "worker-1", LATER, "issued", None,
                    NOW,
                ),
            )

            cases = (
                (
                    "run_admission_blockers",
                    "blocker-1",
                    "blocker-logical-new",
                    """
                    INSERT OR REPLACE INTO run_admission_blockers(
                      blocker_id,activation_id,kind,owner,fence_class,status,
                      source_digest,created_at
                    ) VALUES(?,?,?,?,?,?,?,?)
                    """,
                    (
                        "blocker-logical-new", "activation-1",
                        "completion_seal", "terminal", "permanent", "open",
                        DIGEST_C, NOW,
                    ),
                ),
                (
                    "provider_circuits",
                    "circuit-logical-old",
                    "circuit-logical-new",
                    """
                    INSERT OR REPLACE INTO provider_circuits(
                      circuit_id,activation_id,provider,operation_or_stage,
                      config_version,state,recovery_generation,next_probe_at,
                      updated_at
                    ) VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        "circuit-logical-new", "activation-1", "deepseek",
                        "logical-replace", "v5", "closed", 0, None, NOW,
                    ),
                ),
                (
                    "circuit_probe_authorizations",
                    "probe-logical-old",
                    "probe-logical-new",
                    """
                    INSERT OR REPLACE INTO circuit_probe_authorizations(
                      probe_authorization_id,circuit_id,recovery_generation,
                      canonical_call_key,owner,lease_not_after,status,
                      bound_attempt_id,created_at
                    ) VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        "probe-logical-new", "circuit-probe-replace", 9,
                        "call-probe-logical", "worker-1", LATER, "issued",
                        None, NOW,
                    ),
                ),
            )
            primary_keys = {
                "run_admission_blockers": "blocker_id",
                "provider_circuits": "circuit_id",
                "circuit_probe_authorizations": "probe_authorization_id",
            }
            for table, old_id, new_id, statement, params in cases:
                with self.subTest(table=table):
                    with self.assertRaises(sqlite3.IntegrityError):
                        con.execute(statement, params)
                    primary_key = primary_keys[table]
                    self.assertEqual(
                        1,
                        con.execute(
                            f"SELECT COUNT(*) FROM {table} WHERE {primary_key}=?",
                            (old_id,),
                        ).fetchone()[0],
                    )
                    self.assertEqual(
                        0,
                        con.execute(
                            f"SELECT COUNT(*) FROM {table} WHERE {primary_key}=?",
                            (new_id,),
                        ).fetchone()[0],
                    )

    def test_insert_or_replace_cannot_replace_proof_activation_identity(self):
        self._initialize()
        with self._connect() as con:
            self._seed_open_activation_without_release(con)
            proofs = (
                ("proof-logical-old", "event-proof-logical-old", DIGEST_D),
                ("proof-logical-new", "event-proof-logical-new", DIGEST_E),
            )
            self._insert_event_batch(
                con,
                batch_id="batch-proof-logical-replace",
                operation_id="operation-proof-logical-replace",
                events=tuple(
                    (
                        event_id,
                        "run_budget_drained",
                        {
                            "scope_id": "live-scope-1",
                            "activation_id": "activation-open",
                            "proof_id": proof_id,
                            "completion_outcome": "complete_limited",
                            "effective_committed_upper_bound_microusd": 1,
                            "proof_digest": proof_digest,
                        },
                    )
                    for proof_id, event_id, proof_digest in proofs
                ),
            )
            con.execute(
                """
                INSERT INTO budget_completion_proofs(
                  proof_id,scope_id,activation_id,completion_outcome,
                  effective_committed_upper_bound_microusd,proof_event_id,
                  proof_digest,created_at
                ) VALUES(?,?,?,?,?,?,?,?)
                """,
                (
                    "proof-logical-old", "live-scope-1", "activation-open",
                    "complete_limited", 1, "event-proof-logical-old", DIGEST_D,
                    NOW,
                ),
            )
            con.execute("PRAGMA recursive_triggers=OFF")
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT OR REPLACE INTO budget_completion_proofs(
                      proof_id,scope_id,activation_id,completion_outcome,
                      effective_committed_upper_bound_microusd,proof_event_id,
                      proof_digest,created_at
                    ) VALUES(?,?,?,?,?,?,?,?)
                    """,
                    (
                        "proof-logical-new", "live-scope-1", "activation-open",
                        "complete_limited", 1, "event-proof-logical-new",
                        DIGEST_E, NOW,
                    ),
                )
            self.assertEqual(
                ["proof-logical-old"],
                [
                    row[0]
                    for row in con.execute(
                        """
                        SELECT proof_id FROM budget_completion_proofs
                        WHERE activation_id='activation-open'
                        """
                    )
                ],
            )

    def test_reconciliation_episode_can_transition_from_open_to_result(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            self._insert_event_batch(
                con,
                batch_id="batch-reconciliation-open-result",
                operation_id="operation-reconciliation-open-result",
                events=(
                    (
                        "event-reconciliation-open",
                        "reconciliation_opened",
                        {
                            "activation_id": "activation-1",
                            "episode_id": "episode-open",
                            "scope_id": "live-scope-1",
                            "status": "open",
                        },
                    ),
                    (
                        "event-reconciliation-result",
                        "budget_reconciled",
                        {
                            "activation_id": "activation-1",
                            "episode_id": "episode-open",
                            "scope_id": "live-scope-1",
                            "status": "reconciled",
                        },
                    ),
                ),
            )
            con.execute(
                """
                INSERT INTO reconciliation_episodes(
                  episode_id,scope_id,status,cutoff_digest,opened_event_id,
                  result_event_id,created_at
                ) VALUES(?,?,?,?,?,?,?)
                """,
                (
                    "episode-open", "live-scope-1", "open", DIGEST_D,
                    "event-reconciliation-open", None, NOW,
                ),
            )
            con.execute(
                """
                UPDATE reconciliation_episodes
                SET status='reconciled',result_event_id='event-reconciliation-result'
                WHERE episode_id='episode-open'
                """
            )
            self.assertEqual(
                ("reconciled", "event-reconciliation-result"),
                tuple(
                    con.execute(
                        """
                        SELECT status,result_event_id
                        FROM reconciliation_episodes
                        WHERE episode_id='episode-open'
                        """
                    ).fetchone()
                ),
            )

    def test_reconciliation_result_rejects_wrong_event_type(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            self._insert_event_batch(
                con,
                batch_id="batch-reconciliation-wrong-type-open",
                operation_id="operation-reconciliation-wrong-type-open",
                events=(
                    (
                        "event-reconciliation-wrong-type-open",
                        "reconciliation_opened",
                        {
                            "activation_id": "activation-1",
                            "episode_id": "episode-wrong-type",
                            "scope_id": "live-scope-1",
                            "status": "open",
                        },
                    ),
                ),
            )
            con.execute(
                """
                INSERT INTO reconciliation_episodes(
                  episode_id,scope_id,status,cutoff_digest,opened_event_id,
                  result_event_id,created_at
                ) VALUES(?,?,?,?,?,?,?)
                """,
                (
                    "episode-wrong-type",
                    "live-scope-1",
                    "open",
                    DIGEST_D,
                    "event-reconciliation-wrong-type-open",
                    None,
                    NOW,
                ),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    UPDATE reconciliation_episodes
                    SET status='reconciled',result_event_id='event-1'
                    WHERE episode_id='episode-wrong-type'
                    """
                )

    def test_reconciliation_result_rejects_wrong_episode_payload(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            self._insert_event_batch(
                con,
                batch_id="batch-reconciliation-wrong-payload",
                operation_id="operation-reconciliation-wrong-payload",
                events=(
                    (
                        "event-reconciliation-wrong-payload-open",
                        "reconciliation_opened",
                        {
                            "activation_id": "activation-1",
                            "episode_id": "episode-wrong-payload",
                            "scope_id": "live-scope-1",
                            "status": "open",
                        },
                    ),
                    (
                        "event-reconciliation-wrong-payload-result",
                        "budget_reconciled",
                        {
                            "activation_id": "activation-1",
                            "episode_id": "some-other-episode",
                            "scope_id": "live-scope-1",
                            "status": "reconciled",
                        },
                    ),
                ),
            )
            con.execute(
                """
                INSERT INTO reconciliation_episodes(
                  episode_id,scope_id,status,cutoff_digest,opened_event_id,
                  result_event_id,created_at
                ) VALUES(?,?,?,?,?,?,?)
                """,
                (
                    "episode-wrong-payload",
                    "live-scope-1",
                    "open",
                    DIGEST_E,
                    "event-reconciliation-wrong-payload-open",
                    None,
                    NOW,
                ),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    UPDATE reconciliation_episodes
                    SET status='reconciled',
                        result_event_id='event-reconciliation-wrong-payload-result'
                    WHERE episode_id='episode-wrong-payload'
                    """
                )

    def test_second_live_budget_scope_is_rejected(self):
        self._initialize()
        with self._connect() as con:
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO live_budget_scopes VALUES(
                      'live-scope-2','authority-instance-1',7000000,'USD',
                      'open','verified','certified_request_maximum',?
                    )
                    """,
                    (NOW,),
                )

    def test_active_slot_uses_the_single_global_slot_key(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            con.execute("DELETE FROM active_run_slots WHERE slot_key=1")
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO active_run_slots(
                      slot_key,scope_id,activation_id,admission_epoch,created_at
                    ) VALUES(2,?,?,?,?)
                    """,
                    ("live-scope-1", "activation-1", 2, NOW),
                )

    def test_active_slot_without_matching_release_cannot_be_deleted(self):
        self._initialize()
        with self._connect() as con:
            self._seed_open_activation_without_release(con)
            self.assertEqual(
                0,
                con.execute(
                    """
                    SELECT COUNT(*)
                    FROM run_release_projections
                    WHERE activation_id='activation-open'
                    """
                ).fetchone()[0],
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "DELETE FROM active_run_slots WHERE activation_id=?",
                    ("activation-open",),
                )

    def test_active_slot_with_matching_release_can_be_deleted(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            self.assertEqual(
                1,
                con.execute(
                    """
                    SELECT COUNT(*)
                    FROM run_release_projections
                    WHERE activation_id='activation-1'
                    """
                ).fetchone()[0],
            )
            con.execute(
                "DELETE FROM active_run_slots WHERE activation_id=?",
                ("activation-1",),
            )
            self.assertEqual(
                0,
                con.execute("SELECT COUNT(*) FROM active_run_slots").fetchone()[0],
            )

    def test_initializer_rejects_forged_migration_marker_and_partial_schema(self):
        canonical_path = str(self.authority_path)
        canonical_digest = hashlib.sha256(
            os.path.normcase(canonical_path).encode("utf-8")
        ).hexdigest()
        con = sqlite3.connect(self.authority_path)
        try:
            con.executescript(
                """
                CREATE TABLE budget_schema_migrations(
                  version INTEGER PRIMARY KEY,name TEXT,applied_at TEXT
                );
                CREATE TABLE budget_authority_metadata(
                  authority_schema_version INTEGER PRIMARY KEY,
                  database_instance_id TEXT,canonical_database_path TEXT,
                  canonical_path_digest TEXT,created_at TEXT
                );
                CREATE TABLE live_budget_scopes(
                  scope_id TEXT PRIMARY KEY,database_instance_id TEXT,
                  hard_tikhub_cost_microusd INTEGER,currency TEXT,
                  scope_lifecycle TEXT,scope_integrity TEXT,
                  provider_spend_guard_mode TEXT,created_at TEXT
                );
                """
            )
            con.execute(
                "INSERT INTO budget_schema_migrations VALUES(1,'forged','x')"
            )
            con.execute(
                "INSERT INTO budget_authority_metadata VALUES(1,?,?,?,?)",
                (
                    "authority-instance-1", canonical_path, canonical_digest, NOW,
                ),
            )
            con.execute(
                """
                INSERT INTO live_budget_scopes VALUES(
                  'live-scope-1','authority-instance-1',7000000,'USD','open',
                  'verified','certified_request_maximum',?
                )
                """,
                (NOW,),
            )
            con.commit()
        finally:
            con.close()

        with self.assertRaises((ValueError, sqlite3.DatabaseError)):
            self._initialize()

    def test_initializer_rejects_same_name_noop_trigger(self):
        self._initialize()
        con = sqlite3.connect(self.authority_path)
        try:
            con.execute("DROP TRIGGER pricing_versions_no_update")
            con.execute(
                """
                CREATE TRIGGER pricing_versions_no_update
                BEFORE UPDATE ON pricing_versions
                BEGIN
                  SELECT 1;
                END
                """
            )
            con.commit()
        finally:
            con.close()

        with self.assertRaises(ValueError):
            self._initialize()

    def test_initializer_rejects_historical_foreign_key_drift(self):
        self._initialize()
        con = sqlite3.connect(self.authority_path)
        try:
            con.execute("PRAGMA foreign_keys=OFF")
            self.assertEqual(0, con.execute("PRAGMA foreign_keys").fetchone()[0])
            con.execute(
                """
                INSERT INTO provider_attempts(
                  attempt_id,reservation_id,activation_id,attempt_no,created_at
                ) VALUES(?,?,?,?,?)
                """,
                (
                    "orphan-attempt",
                    "missing-reservation",
                    "missing-activation",
                    1,
                    NOW,
                ),
            )
            con.commit()
            self.assertTrue(list(con.execute("PRAGMA foreign_key_check")))
        finally:
            con.close()

        with self.assertRaises(ValueError):
            self._initialize()

    def test_event_cannot_cross_wire_batch_id_and_operation_identity(self):
        self._initialize()
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO budget_authority_event_batches VALUES(
                  'batch-cross-a','live-scope-1','operation-cross-a',
                  0,?,1,1,1,?,1,?,?,?
                )
                """,
                (DIGEST_A, DIGEST_B, DIGEST_D, DIGEST_E, NOW),
            )
            con.execute(
                """
                INSERT INTO budget_authority_events(
                  event_id,scope_id,sequence,previous_digest,event_type,
                  payload_json,event_digest,batch_id,batch_operation_id,
                  batch_index,batch_count,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    "event-cross-a", "live-scope-1", 1, DIGEST_A,
                    "run_activated",
                    json.dumps({"activation_id": "activation-cross-a"}),
                    DIGEST_D, "batch-cross-a", "operation-cross-a", 0, 1,
                    NOW,
                ),
            )
            con.execute(
                """
                INSERT INTO budget_authority_event_batches VALUES(
                  'batch-cross-b','live-scope-1','operation-cross-b',
                  1,?,2,2,1,?,2,?,?,?
                )
                """,
                (
                    DIGEST_D,
                    DIGEST_C,
                    DIGEST_F,
                    self._digest("batch:cross-b"),
                    NOW,
                ),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO budget_authority_events(
                      event_id,scope_id,sequence,previous_digest,event_type,
                      payload_json,event_digest,batch_id,batch_operation_id,
                      batch_index,batch_count,created_at
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        "event-cross-wired", "live-scope-1", 2, DIGEST_D,
                        "run_activated",
                        json.dumps({"activation_id": "activation-cross"}),
                        DIGEST_F, "batch-cross-b", "operation-cross-a", 0, 1,
                        NOW,
                    ),
                )

    def test_event_sequence_must_match_declared_batch_range(self):
        self._initialize()
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO budget_authority_event_batches VALUES(
                  'batch-sequence','live-scope-1','operation-sequence',
                  0,?,1,1,1,?,1,?,?,?
                )
                """,
                (DIGEST_A, DIGEST_B, DIGEST_D, DIGEST_E, NOW),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO budget_authority_events VALUES(
                      'event-sequence','live-scope-1',99,?,'run_activated',
                      ?,?,'batch-sequence','operation-sequence',0,1,?
                    )
                    """,
                    (
                        DIGEST_A,
                        json.dumps({"activation_id": "activation-sequence"}),
                        DIGEST_D,
                        NOW,
                    ),
                )

    def test_first_event_previous_digest_must_match_batch_pre_digest(self):
        self._initialize()
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO budget_authority_event_batches VALUES(
                  'batch-previous','live-scope-1','operation-previous',
                  0,?,1,1,1,?,1,?,?,?
                )
                """,
                (DIGEST_A, DIGEST_B, DIGEST_D, DIGEST_E, NOW),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO budget_authority_events VALUES(
                      'event-previous','live-scope-1',1,?,'run_activated',
                      ?,?,'batch-previous','operation-previous',0,1,?
                    )
                    """,
                    (
                        DIGEST_F,
                        json.dumps({"activation_id": "activation-previous"}),
                        DIGEST_D,
                        NOW,
                    ),
                )

    def test_last_event_digest_must_match_batch_final_digest(self):
        self._initialize()
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO budget_authority_event_batches VALUES(
                  'batch-final','live-scope-1','operation-final',
                  0,?,1,1,1,?,1,?,?,?
                )
                """,
                (DIGEST_A, DIGEST_B, DIGEST_E, DIGEST_F, NOW),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO budget_authority_events VALUES(
                      'event-final','live-scope-1',1,?,'run_activated',
                      ?,?,'batch-final','operation-final',0,1,?
                    )
                    """,
                    (
                        DIGEST_A,
                        json.dumps({"activation_id": "activation-final"}),
                        DIGEST_D,
                        NOW,
                    ),
                )

    def test_activation_identity_must_equal_preflight_registration_identity(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            self._seed_second_registration(con)
            self._seed_second_event(con)
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO run_activations(
                      activation_id,scope_id,run_id,registration_id,
                      run_database_instance_id,canonical_run_database_path_digest,
                      activated_event_id,created_at
                    ) VALUES(?,?,?,?,?,?,?,?)
                    """,
                    (
                        "activation-2", "live-scope-1", "run-2",
                        "registration-2", "wrong-run-db-instance", DIGEST_E,
                        "event-2", NOW,
                    ),
                )

    def test_reservation_event_identity_must_equal_reservation_activation(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            con.execute("DELETE FROM active_run_slots WHERE slot_key=1")
            self._seed_second_activation(con)
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO budget_reservations(
                      reservation_id,activation_id,canonical_call_key,
                      pricing_version_id,request_hash,
                      reserved_cost_upper_bound_microusd,admitted_sequence,
                      reservation_event_id,created_at
                    ) VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        "reservation-cross-wired", "activation-2", "call-2",
                        "price-1", DIGEST_E, 1, 2, "event-1", NOW,
                    ),
                )

    def test_attempt_activation_must_equal_reservation_activation(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            con.execute("DELETE FROM active_run_slots WHERE slot_key=1")
            self._seed_second_activation(con)
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO provider_attempts(
                      attempt_id,reservation_id,activation_id,attempt_no,created_at
                    ) VALUES(?,?,?,?,?)
                    """,
                    (
                        "attempt-cross-wired", "reservation-1", "activation-2",
                        2, NOW,
                    ),
                )

    def test_fatal_release_binds_distinct_fatal_and_release_events(self):
        self._initialize()
        with self._connect() as con:
            self._insert_event_batch(
                con,
                batch_id="batch-fatal-release",
                operation_id="operation-fatal-release",
                events=(
                    (
                        "event-fatal-activation",
                        "run_activated",
                        {
                            "activation_id": "activation-fatal",
                            "run_id": "run-fatal",
                            "registration_id": "registration-fatal",
                        },
                    ),
                    (
                        "event-fatal-proof",
                        "budget_integrity_failed",
                        {
                            "activation_id": "activation-fatal",
                            "scope_id": "live-scope-1",
                            "terminal_proof_identity": "event-fatal-proof",
                        },
                    ),
                    (
                        "event-fatal-release",
                        "run_released",
                        {
                            "activation_id": "activation-fatal",
                            "release_id": "release-fatal",
                            "terminal_proof_identity": "event-fatal-proof",
                            "terminal_proof_kind": "budget_integrity_failed",
                        },
                    ),
                ),
            )
            self._insert_registration_and_activation(
                con,
                suffix="fatal",
                activation_event_id="event-fatal-activation",
            )
            required = {"terminal_proof_kind", "terminal_proof_identity"}
            self.assertLessEqual(
                required,
                self._columns(con, "run_release_projections"),
            )
            try:
                con.execute(
                    """
                    INSERT INTO run_release_projections(
                      release_id,activation_id,proof_id,release_event_id,
                      terminal_proof_kind,terminal_proof_identity,created_at
                    ) VALUES(?,?,?,?,?,?,?)
                    """,
                    (
                        "release-fatal",
                        "activation-fatal",
                        None,
                        "event-fatal-release",
                        "budget_integrity_failed",
                        "event-fatal-proof",
                        NOW,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                self.fail(f"valid fatal release was rejected: {exc}")

    def test_release_cannot_use_completion_proof_from_other_activation(self):
        self._initialize()
        with self._connect() as con:
            self._insert_event_batch(
                con,
                batch_id="batch-cross-activation-release",
                operation_id="operation-cross-activation-release",
                events=(
                    (
                        "event-proof-owner-activation",
                        "run_activated",
                        {
                            "activation_id": "activation-proof-owner",
                            "run_id": "run-proof-owner",
                            "registration_id": "registration-proof-owner",
                        },
                    ),
                    (
                        "event-release-owner-activation",
                        "run_activated",
                        {
                            "activation_id": "activation-release-owner",
                            "run_id": "run-release-owner",
                            "registration_id": "registration-release-owner",
                        },
                    ),
                    (
                        "event-proof-owner-proof",
                        "run_budget_drained",
                        {
                            "scope_id": "live-scope-1",
                            "activation_id": "activation-proof-owner",
                            "proof_id": "proof-owner",
                            "completion_outcome": "complete_limited",
                            "effective_committed_upper_bound_microusd": 0,
                            "proof_digest": self._digest("proof:owner"),
                        },
                    ),
                    (
                        "event-cross-activation-release",
                        "run_released",
                        {
                            "activation_id": "activation-release-owner",
                            "release_id": "release-cross-activation",
                            "terminal_proof_identity": "proof-owner",
                            "terminal_proof_kind": "budget_completion_proof",
                        },
                    ),
                ),
            )
            self._insert_registration_and_activation(
                con,
                suffix="proof-owner",
                activation_event_id="event-proof-owner-activation",
            )
            self._insert_registration_and_activation(
                con,
                suffix="release-owner",
                activation_event_id="event-release-owner-activation",
            )
            con.execute(
                """
                INSERT INTO budget_completion_proofs(
                  proof_id,scope_id,activation_id,completion_outcome,
                  effective_committed_upper_bound_microusd,proof_event_id,
                  proof_digest,created_at
                ) VALUES(?,?,?,?,?,?,?,?)
                """,
                (
                    "proof-owner",
                    "live-scope-1",
                    "activation-proof-owner",
                    "complete_limited",
                    0,
                    "event-proof-owner-proof",
                    self._digest("proof:owner"),
                    NOW,
                ),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO run_release_projections(
                      release_id,activation_id,proof_id,release_event_id,
                      terminal_proof_kind,terminal_proof_identity,created_at
                    ) VALUES(?,?,?,?,?,?,?)
                    """,
                    (
                        "release-cross-activation",
                        "activation-release-owner",
                        "proof-owner",
                        "event-cross-activation-release",
                        "budget_completion_proof",
                        "proof-owner",
                        NOW,
                    ),
                )

    def test_release_rejects_wrong_event_type_even_with_matching_payload(self):
        self._initialize()
        with self._connect() as con:
            self._insert_event_batch(
                con,
                batch_id="batch-release-wrong-type",
                operation_id="operation-release-wrong-type",
                events=(
                    (
                        "event-release-wrong-type-activation",
                        "run_activated",
                        {
                            "activation_id": "activation-release-wrong-type",
                            "run_id": "run-release-wrong-type",
                            "registration_id": "registration-release-wrong-type",
                        },
                    ),
                    (
                        "event-release-wrong-type-proof",
                        "run_budget_drained",
                        {
                            "scope_id": "live-scope-1",
                            "activation_id": "activation-release-wrong-type",
                            "proof_id": "proof-release-wrong-type",
                            "completion_outcome": "complete_limited",
                            "effective_committed_upper_bound_microusd": 0,
                            "proof_digest": self._digest(
                                "proof:release-wrong-type"
                            ),
                        },
                    ),
                    (
                        "event-release-wrong-type",
                        "run_activated",
                        {
                            "activation_id": "activation-release-wrong-type",
                            "release_id": "release-wrong-type",
                            "terminal_proof_identity": "proof-release-wrong-type",
                            "terminal_proof_kind": "budget_completion_proof",
                        },
                    ),
                ),
            )
            self._insert_registration_and_activation(
                con,
                suffix="release-wrong-type",
                activation_event_id="event-release-wrong-type-activation",
            )
            con.execute(
                """
                INSERT INTO budget_completion_proofs VALUES(?,?,?,?,?,?,?,?)
                """,
                (
                    "proof-release-wrong-type",
                    "live-scope-1",
                    "activation-release-wrong-type",
                    "complete_limited",
                    0,
                    "event-release-wrong-type-proof",
                    self._digest("proof:release-wrong-type"),
                    NOW,
                ),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO run_release_projections VALUES(?,?,?,?,?,?,?)
                    """,
                    (
                        "release-wrong-type",
                        "activation-release-wrong-type",
                        "proof-release-wrong-type",
                        "event-release-wrong-type",
                        "budget_completion_proof",
                        "proof-release-wrong-type",
                        NOW,
                    ),
                )

    def test_release_rejects_run_released_event_with_wrong_payload_identity(self):
        self._initialize()
        with self._connect() as con:
            self._insert_event_batch(
                con,
                batch_id="batch-release-wrong-payload",
                operation_id="operation-release-wrong-payload",
                events=(
                    (
                        "event-release-wrong-payload-activation",
                        "run_activated",
                        {
                            "activation_id": "activation-release-wrong-payload",
                            "run_id": "run-release-wrong-payload",
                            "registration_id": "registration-release-wrong-payload",
                        },
                    ),
                    (
                        "event-release-wrong-payload-proof",
                        "run_budget_drained",
                        {
                            "scope_id": "live-scope-1",
                            "activation_id": "activation-release-wrong-payload",
                            "proof_id": "proof-release-wrong-payload",
                            "completion_outcome": "complete_limited",
                            "effective_committed_upper_bound_microusd": 0,
                            "proof_digest": self._digest(
                                "proof:release-wrong-payload"
                            ),
                        },
                    ),
                    (
                        "event-release-wrong-payload",
                        "run_released",
                        {
                            "activation_id": "activation-release-wrong-payload",
                            "release_id": "some-other-release",
                            "terminal_proof_identity": "proof-release-wrong-payload",
                            "terminal_proof_kind": "budget_completion_proof",
                        },
                    ),
                ),
            )
            self._insert_registration_and_activation(
                con,
                suffix="release-wrong-payload",
                activation_event_id="event-release-wrong-payload-activation",
            )
            con.execute(
                """
                INSERT INTO budget_completion_proofs VALUES(?,?,?,?,?,?,?,?)
                """,
                (
                    "proof-release-wrong-payload",
                    "live-scope-1",
                    "activation-release-wrong-payload",
                    "complete_limited",
                    0,
                    "event-release-wrong-payload-proof",
                    self._digest("proof:release-wrong-payload"),
                    NOW,
                ),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO run_release_projections VALUES(?,?,?,?,?,?,?)
                    """,
                    (
                        "release-wrong-payload",
                        "activation-release-wrong-payload",
                        "proof-release-wrong-payload",
                        "event-release-wrong-payload",
                        "budget_completion_proof",
                        "proof-release-wrong-payload",
                        NOW,
                    ),
                )

    def test_active_slot_rejects_in_place_identity_or_epoch_update(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    UPDATE active_run_slots
                    SET admission_epoch=999
                    WHERE slot_key=1
                    """
                )

    def test_mutable_authority_projections_accept_only_their_legal_forward_edges(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)

            con.execute(
                """
                INSERT INTO dispatch_authorizations(
                  dispatch_authorization_id,attempt_id,claim_owner,claim_epoch,
                  lease_not_after,admission_epoch,admitted_sequence,state,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    "dispatch-auth-forward", "attempt-1", "worker-1", 2,
                    LATER, 1, 1, "claimed", NOW,
                ),
            )
            con.execute(
                """
                UPDATE dispatch_authorizations SET state='superseded'
                WHERE dispatch_authorization_id='dispatch-auth-forward'
                """
            )

            for suffix, terminal_status in (
                ("resolved", "resolved"),
                ("superseded", "superseded"),
                ("failed", "failed"),
            ):
                con.execute(
                    """
                    INSERT INTO run_admission_blockers(
                      blocker_id,activation_id,kind,owner,fence_class,status,
                      source_digest,created_at
                    ) VALUES(?,?,?,?,?,?,?,?)
                    """,
                    (
                        f"blocker-{suffix}", "activation-1", f"kind-{suffix}",
                        "authority", "provisional", "open", DIGEST_D, NOW,
                    ),
                )
                con.execute(
                    """
                    UPDATE run_admission_blockers SET status=? WHERE blocker_id=?
                    """,
                    (terminal_status, f"blocker-{suffix}"),
                )

            con.execute(
                """
                INSERT INTO provider_circuits(
                  circuit_id,activation_id,provider,operation_or_stage,
                  config_version,state,recovery_generation,next_probe_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    "circuit-probe-forward", "activation-1", "tikhub",
                    "fetch_comments", "v5", "half_open", 2, None, NOW,
                ),
            )
            con.execute(
                """
                INSERT INTO circuit_probe_authorizations(
                  probe_authorization_id,circuit_id,recovery_generation,
                  canonical_call_key,owner,lease_not_after,status,
                  bound_attempt_id,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    "probe-forward", "circuit-probe-forward", 2, "call-1",
                    "worker-1", LATER, "issued", None, NOW,
                ),
            )
            con.execute(
                """
                UPDATE circuit_probe_authorizations
                SET status='bound',bound_attempt_id='attempt-1'
                WHERE probe_authorization_id='probe-forward'
                """
            )
            con.execute(
                """
                UPDATE circuit_probe_authorizations SET status='send_committed'
                WHERE probe_authorization_id='probe-forward'
                """
            )
            for suffix, terminal_status in (
                ("expired", "expired"),
                ("revoked", "revoked"),
            ):
                circuit_id = f"circuit-probe-{suffix}"
                con.execute(
                    """
                    INSERT INTO provider_circuits(
                      circuit_id,activation_id,provider,operation_or_stage,
                      config_version,state,recovery_generation,next_probe_at,
                      updated_at
                    ) VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        circuit_id, "activation-1", "tikhub",
                        f"probe-{suffix}", "v5", "half_open", 2, None, NOW,
                    ),
                )
                con.execute(
                    """
                    INSERT INTO circuit_probe_authorizations(
                      probe_authorization_id,circuit_id,recovery_generation,
                      canonical_call_key,owner,lease_not_after,status,
                      bound_attempt_id,created_at
                    ) VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        f"probe-{suffix}", circuit_id, 2,
                        f"call-probe-{suffix}", "worker-1", LATER,
                        "issued", None, NOW,
                    ),
                )
                con.execute(
                    """
                    UPDATE circuit_probe_authorizations SET status=?
                    WHERE probe_authorization_id=?
                    """,
                    (terminal_status, f"probe-{suffix}"),
                )

    def test_provider_circuit_accepts_every_specified_legal_edge(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            edges = (
                ("closed", "open", 0, 0),
                ("closed", "suspended_action_required", 0, 0),
                ("closed", "blocked_budget_integrity", 0, 0),
                ("closed", "superseded_terminal", 0, 0),
                ("open", "half_open", 0, 1),
                ("open", "suspended_action_required", 0, 0),
                ("open", "blocked_budget_integrity", 0, 0),
                ("open", "superseded_terminal", 0, 0),
                ("half_open", "closed", 0, 0),
                ("half_open", "open", 0, 0),
                ("half_open", "suspended_action_required", 0, 0),
                ("half_open", "blocked_budget_integrity", 0, 0),
                ("half_open", "superseded_terminal", 0, 0),
                ("suspended_action_required", "open", 0, 1),
                ("suspended_action_required", "superseded_terminal", 0, 0),
                ("blocked_budget_integrity", "open", 0, 1),
                ("blocked_budget_integrity", "superseded_terminal", 0, 0),
            )
            for index, (old_state, new_state, old_generation, new_generation) in enumerate(
                edges, start=1
            ):
                circuit_id = f"circuit-edge-{index}"
                con.execute(
                    """
                    INSERT INTO provider_circuits(
                      circuit_id,activation_id,provider,operation_or_stage,
                      config_version,state,recovery_generation,next_probe_at,updated_at
                    ) VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        circuit_id, "activation-1", "tikhub",
                        f"edge-{index}", "v5", old_state, old_generation,
                        None, NOW,
                    ),
                )
                con.execute(
                    """
                    UPDATE provider_circuits
                    SET state=?,recovery_generation=?
                    WHERE circuit_id=?
                    """,
                    (new_state, new_generation, circuit_id),
                )

    def test_provider_circuit_generation_changes_only_on_exact_recovery_step(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            cases = (
                ("closed", "open", 0, 1),
                ("suspended_action_required", "open", 3, 5),
                ("blocked_budget_integrity", "open", 3, 3),
            )
            for index, (old_state, new_state, old_generation, new_generation) in enumerate(
                cases, start=1
            ):
                circuit_id = f"circuit-generation-invalid-{index}"
                con.execute(
                    """
                    INSERT INTO provider_circuits(
                      circuit_id,activation_id,provider,operation_or_stage,
                      config_version,state,recovery_generation,next_probe_at,updated_at
                    ) VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        circuit_id, "activation-1", "tikhub",
                        f"generation-invalid-{index}", "v5", old_state,
                        old_generation, None, NOW,
                    ),
                )
                with self.assertRaises(sqlite3.IntegrityError):
                    con.execute(
                        """
                        UPDATE provider_circuits
                        SET state=?,recovery_generation=?
                        WHERE circuit_id=?
                        """,
                        (new_state, new_generation, circuit_id),
                    )

    def test_run_admission_gate_accepts_forward_fence_and_guarded_reopen_edges(self):
        self._initialize()
        with self._connect() as con:
            self._seed_open_activation_without_release(con)
            self._insert_event_batch(
                con,
                batch_id="batch-gate-reopen",
                operation_id="operation-gate-reopen",
                events=(
                    (
                        "event-gate-fence-1",
                        "run_fenced",
                        {
                            "activation_id": "activation-open",
                            "state": "provisional_fenced",
                            "admission_epoch": 1,
                            "base_admitted_watermark": 1,
                            "probe_tail_watermark": 1,
                            "effective_admitted_watermark": 1,
                            "watermark_frozen": 0,
                            "dispatch_kill_epoch": 1,
                        },
                    ),
                    (
                        "event-gate-reopen-2",
                        "run_reopened",
                        {
                            "activation_id": "activation-open",
                            "state": "open",
                            "admission_epoch": 2,
                            "base_admitted_watermark": 1,
                            "probe_tail_watermark": 1,
                            "effective_admitted_watermark": 1,
                            "watermark_frozen": 0,
                            "dispatch_kill_epoch": 1,
                        },
                    ),
                    (
                        "event-gate-fence-2",
                        "run_fenced",
                        {
                            "activation_id": "activation-open",
                            "state": "reconciliation_fenced",
                            "admission_epoch": 2,
                            "base_admitted_watermark": 1,
                            "probe_tail_watermark": 1,
                            "effective_admitted_watermark": 1,
                            "watermark_frozen": 1,
                            "dispatch_kill_epoch": 2,
                        },
                    ),
                    (
                        "event-gate-reopen-3",
                        "run_reopened",
                        {
                            "activation_id": "activation-open",
                            "state": "open",
                            "admission_epoch": 3,
                            "base_admitted_watermark": 1,
                            "probe_tail_watermark": 1,
                            "effective_admitted_watermark": 1,
                            "watermark_frozen": 0,
                            "dispatch_kill_epoch": 2,
                        },
                    ),
                    (
                        "event-gate-fence-3",
                        "run_fenced",
                        {
                            "activation_id": "activation-open",
                            "state": "permanently_fenced",
                            "admission_epoch": 4,
                            "base_admitted_watermark": 1,
                            "probe_tail_watermark": 1,
                            "effective_admitted_watermark": 1,
                            "watermark_frozen": 1,
                            "dispatch_kill_epoch": 3,
                        },
                    ),
                ),
            )
            con.execute(
                """
                INSERT INTO run_admission_gates(
                  activation_id,state,admission_epoch,base_admitted_watermark,
                  probe_tail_watermark,effective_admitted_watermark,
                  watermark_frozen,dispatch_kill_epoch,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                ("activation-open", "open", 1, 0, 0, 0, 0, 0, NOW),
            )
            con.execute(
                """
                UPDATE run_admission_gates
                SET state='provisional_fenced',base_admitted_watermark=1,
                    probe_tail_watermark=1,effective_admitted_watermark=1,
                    watermark_frozen=0,dispatch_kill_epoch=1
                WHERE activation_id='activation-open'
                """
            )
            con.execute(
                """
                UPDATE run_admission_gates
                SET state='open',admission_epoch=2,watermark_frozen=0
                WHERE activation_id='activation-open'
                """
            )
            con.execute(
                """
                UPDATE run_admission_gates
                SET state='reconciliation_fenced',watermark_frozen=1,
                    dispatch_kill_epoch=2
                WHERE activation_id='activation-open'
                """
            )
            con.execute(
                """
                UPDATE run_admission_gates
                SET state='open',admission_epoch=3,watermark_frozen=0
                WHERE activation_id='activation-open'
                """
            )
            con.execute(
                """
                UPDATE run_admission_gates
                SET state='permanently_fenced',admission_epoch=4,
                    watermark_frozen=1,
                    dispatch_kill_epoch=3
                WHERE activation_id='activation-open'
                """
            )
            self.assertEqual(
                5,
                con.execute(
                    """
                    SELECT COUNT(*)
                    FROM budget_authority_event_consumptions
                    WHERE projection_kind='run_admission_gate'
                      AND projection_identity='activation-open'
                    """
                ).fetchone()[0],
            )

    def test_run_admission_gate_cannot_reopen_without_canonical_event(self):
        self._initialize()
        with self._connect() as con:
            self._seed_open_activation_without_release(con)
            con.execute(
                """
                INSERT INTO run_admission_gates(
                  activation_id,state,admission_epoch,base_admitted_watermark,
                  probe_tail_watermark,effective_admitted_watermark,
                  watermark_frozen,dispatch_kill_epoch,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    "activation-open", "provisional_fenced", 1, 1, 1, 1,
                    0, 1, NOW,
                ),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    UPDATE run_admission_gates
                    SET state='open',admission_epoch=2,watermark_frozen=0
                    WHERE activation_id='activation-open'
                    """
                )

    def test_run_admission_gate_cannot_reopen_in_the_same_admission_epoch(self):
        self._initialize()
        with self._connect() as con:
            self._seed_open_activation_without_release(con)
            self._insert_event_batch(
                con,
                batch_id="batch-same-epoch-reopen",
                operation_id="operation-same-epoch-reopen",
                events=(
                    (
                        "event-same-epoch-fence",
                        "run_fenced",
                        {
                            "activation_id": "activation-open",
                            "state": "provisional_fenced",
                            "admission_epoch": 1,
                            "base_admitted_watermark": 1,
                            "probe_tail_watermark": 1,
                            "effective_admitted_watermark": 1,
                            "watermark_frozen": 0,
                            "dispatch_kill_epoch": 1,
                        },
                    ),
                    (
                        "event-same-epoch-reopen",
                        "run_reopened",
                        {
                            "activation_id": "activation-open",
                            "state": "open",
                            "admission_epoch": 1,
                            "base_admitted_watermark": 1,
                            "probe_tail_watermark": 1,
                            "effective_admitted_watermark": 1,
                            "watermark_frozen": 0,
                            "dispatch_kill_epoch": 1,
                        },
                    ),
                ),
            )
            con.execute(
                """
                INSERT INTO run_admission_gates(
                  activation_id,state,admission_epoch,base_admitted_watermark,
                  probe_tail_watermark,effective_admitted_watermark,
                  watermark_frozen,dispatch_kill_epoch,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                ("activation-open", "open", 1, 0, 0, 0, 0, 0, NOW),
            )
            con.execute(
                """
                UPDATE run_admission_gates
                SET state='provisional_fenced',base_admitted_watermark=1,
                    probe_tail_watermark=1,effective_admitted_watermark=1,
                    watermark_frozen=0,dispatch_kill_epoch=1
                WHERE activation_id='activation-open'
                """
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    UPDATE run_admission_gates
                    SET state='open',watermark_frozen=0
                    WHERE activation_id='activation-open'
                    """
                )

    def test_run_admission_gate_cannot_fence_without_unique_canonical_event(self):
        self._initialize()
        with self._connect() as con:
            self._seed_open_activation_without_release(con)
            con.execute(
                """
                INSERT INTO run_admission_gates(
                  activation_id,state,admission_epoch,base_admitted_watermark,
                  probe_tail_watermark,effective_admitted_watermark,
                  watermark_frozen,dispatch_kill_epoch,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                ("activation-open", "open", 1, 0, 0, 0, 0, 0, NOW),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    UPDATE run_admission_gates
                    SET state='provisional_fenced',base_admitted_watermark=1,
                        probe_tail_watermark=1,effective_admitted_watermark=1,
                        watermark_frozen=0,dispatch_kill_epoch=1
                    WHERE activation_id='activation-open'
                    """
                )

    def test_run_admission_gate_rejects_duplicate_matching_transition_events(self):
        for transition in ("fence", "reopen"):
            with self.subTest(transition=transition):
                with tempfile.TemporaryDirectory() as temp_dir:
                    path = (Path(temp_dir) / "live-budget-authority.sqlite").resolve()
                    manifest = dict(self.manifest)
                    manifest["canonical_database_path"] = str(path)
                    initialize_budget_authority(path, manifest, NOW)
                    con = sqlite3.connect(path)
                    con.execute("PRAGMA foreign_keys=ON")
                    try:
                        self._seed_open_activation_without_release(con)
                        if transition == "fence":
                            state = "open"
                            frozen = 0
                            event_type = "run_fenced"
                            new_state = "provisional_fenced"
                            new_epoch = 1
                            new_frozen = 0
                            new_kill_epoch = 2
                        else:
                            state = "provisional_fenced"
                            frozen = 0
                            event_type = "run_reopened"
                            new_state = "open"
                            new_epoch = 2
                            new_frozen = 0
                            new_kill_epoch = 1
                        con.execute(
                            """
                            INSERT INTO run_admission_gates(
                              activation_id,state,admission_epoch,
                              base_admitted_watermark,probe_tail_watermark,
                              effective_admitted_watermark,watermark_frozen,
                              dispatch_kill_epoch,updated_at
                            ) VALUES(?,?,?,?,?,?,?,?,?)
                            """,
                            (
                                "activation-open", state, 1, 1, 1, 1,
                                frozen, 1, NOW,
                            ),
                        )
                        payload = {
                            "activation_id": "activation-open",
                            "state": new_state,
                            "admission_epoch": new_epoch,
                            "base_admitted_watermark": 1,
                            "probe_tail_watermark": 1,
                            "effective_admitted_watermark": 1,
                            "watermark_frozen": new_frozen,
                            "dispatch_kill_epoch": new_kill_epoch,
                        }
                        self._insert_event_batch(
                            con,
                            batch_id=f"batch-duplicate-{transition}",
                            operation_id=f"operation-duplicate-{transition}",
                            events=(
                                (
                                    f"event-duplicate-{transition}-1",
                                    event_type,
                                    payload,
                                ),
                                (
                                    f"event-duplicate-{transition}-2",
                                    event_type,
                                    payload,
                                ),
                            ),
                        )
                        with self.assertRaises(sqlite3.IntegrityError):
                            con.execute(
                                """
                                UPDATE run_admission_gates
                                SET state=?,admission_epoch=?,watermark_frozen=?,
                                    dispatch_kill_epoch=?
                                WHERE activation_id='activation-open'
                                """,
                                (
                                    new_state, new_epoch, new_frozen,
                                    new_kill_epoch,
                                ),
                            )
                    finally:
                        con.close()

    def test_provisional_fence_rejects_frozen_watermark(self):
        self._initialize()
        with self._connect() as con:
            self._seed_open_activation_without_release(con)
            con.execute(
                """
                INSERT INTO run_admission_gates(
                  activation_id,state,admission_epoch,base_admitted_watermark,
                  probe_tail_watermark,effective_admitted_watermark,
                  watermark_frozen,dispatch_kill_epoch,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                ("activation-open", "open", 1, 0, 0, 0, 0, 0, NOW),
            )
            self._insert_event_batch(
                con,
                batch_id="batch-unfrozen-fence",
                operation_id="operation-unfrozen-fence",
                events=(
                    (
                        "event-unfrozen-fence",
                        "run_fenced",
                        {
                            "activation_id": "activation-open",
                            "state": "provisional_fenced",
                            "admission_epoch": 1,
                            "base_admitted_watermark": 1,
                            "probe_tail_watermark": 1,
                            "effective_admitted_watermark": 1,
                            "watermark_frozen": 1,
                            "dispatch_kill_epoch": 1,
                        },
                    ),
                ),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    UPDATE run_admission_gates
                    SET state='provisional_fenced',base_admitted_watermark=1,
                        probe_tail_watermark=1,effective_admitted_watermark=1,
                        watermark_frozen=1,dispatch_kill_epoch=1
                    WHERE activation_id='activation-open'
                    """
                )

    def test_open_gate_fencing_requires_strict_epoch_advances(self):
        cases = (
            (
                "provisional_fenced",
                5,
                5,
                "dispatch kill epoch must advance",
            ),
            (
                "permanently_fenced",
                5,
                6,
                "permanent fence admission epoch must advance",
            ),
        )
        for state, admission_epoch, kill_epoch, rule in cases:
            with self.subTest(rule=rule):
                with tempfile.TemporaryDirectory() as temp_dir:
                    path = (Path(temp_dir) / "live-budget-authority.sqlite").resolve()
                    manifest = dict(self.manifest)
                    manifest["canonical_database_path"] = str(path)
                    initialize_budget_authority(path, manifest, NOW)
                    con = sqlite3.connect(path)
                    con.execute("PRAGMA foreign_keys=ON")
                    try:
                        frozen = 0 if state == "provisional_fenced" else 1
                        self._insert_event_batch(
                            con,
                            batch_id="batch-open-activation",
                            operation_id="operation-open-activation",
                            events=(
                                (
                                    "event-open-activation",
                                    "run_activated",
                                    {
                                        "activation_id": "activation-open",
                                        "run_id": "run-open",
                                        "registration_id": "registration-open",
                                    },
                                ),
                            ),
                        )
                        self._insert_registration_and_activation(
                            con,
                            suffix="open",
                            activation_event_id="event-open-activation",
                        )
                        con.execute(
                            """
                            INSERT INTO run_admission_gates(
                              activation_id,state,admission_epoch,
                              base_admitted_watermark,probe_tail_watermark,
                              effective_admitted_watermark,watermark_frozen,
                              dispatch_kill_epoch,updated_at
                            ) VALUES(?,?,?,?,?,?,?,?,?)
                            """,
                            (
                                "activation-open", "open", 5, 1, 1, 1, 0, 5,
                                NOW,
                            ),
                        )
                        self._insert_event_batch(
                            con,
                            batch_id=f"batch-{state}-epoch-guard",
                            operation_id=f"operation-{state}-epoch-guard",
                            events=(
                                (
                                    f"event-{state}-epoch-guard",
                                    "run_fenced",
                                    {
                                        "activation_id": "activation-open",
                                        "state": state,
                                        "admission_epoch": admission_epoch,
                                        "base_admitted_watermark": 1,
                                        "probe_tail_watermark": 1,
                                        "effective_admitted_watermark": 1,
                                        "watermark_frozen": frozen,
                                        "dispatch_kill_epoch": kill_epoch,
                                    },
                                ),
                            ),
                        )
                        with self.assertRaises(sqlite3.IntegrityError):
                            con.execute(
                                """
                                UPDATE run_admission_gates
                                SET state=?,admission_epoch=?,watermark_frozen=?,
                                    dispatch_kill_epoch=?
                                WHERE activation_id='activation-open'
                                """,
                                (state, admission_epoch, frozen, kill_epoch),
                            )
                    finally:
                        con.close()

    def test_dispatch_authorization_terminal_state_cannot_reopen(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            con.execute(
                """
                UPDATE dispatch_authorizations
                SET state='expired'
                WHERE dispatch_authorization_id='dispatch-auth-1'
                """
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    UPDATE dispatch_authorizations
                    SET state='claimed'
                    WHERE dispatch_authorization_id='dispatch-auth-1'
                    """
                )

    def test_permanently_fenced_gate_cannot_reopen_or_roll_back_kill_epoch(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    UPDATE run_admission_gates
                    SET state='open',admission_epoch=3,
                        watermark_frozen=0,dispatch_kill_epoch=0
                    WHERE activation_id='activation-1'
                    """
                )

    def test_gate_epoch_and_watermarks_cannot_regress(self):
        self._initialize()
        with self._connect() as con:
            self._seed_open_activation_without_release(con)
            con.execute(
                """
                INSERT INTO run_admission_gates(
                  activation_id,state,admission_epoch,base_admitted_watermark,
                  probe_tail_watermark,effective_admitted_watermark,
                  watermark_frozen,dispatch_kill_epoch,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                ("activation-open", "open", 5, 3, 4, 4, 0, 0, NOW),
            )
            for assignment in (
                "admission_epoch=4",
                "base_admitted_watermark=2",
                "probe_tail_watermark=3",
                "effective_admitted_watermark=3",
            ):
                with self.subTest(assignment=assignment):
                    with self.assertRaises(sqlite3.IntegrityError):
                        con.execute(
                            f"""
                            UPDATE run_admission_gates
                            SET {assignment}
                            WHERE activation_id='activation-open'
                            """
                        )

    def test_frozen_gate_watermarks_cannot_expand(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            for assignment in (
                "base_admitted_watermark=2",
                "probe_tail_watermark=2",
                "effective_admitted_watermark=2",
            ):
                with self.subTest(assignment=assignment):
                    with self.assertRaises(sqlite3.IntegrityError):
                        con.execute(
                            f"""
                            UPDATE run_admission_gates
                            SET {assignment},updated_at='2026-07-30T02:00:00+00:00'
                            WHERE activation_id='activation-1'
                            """
                        )

    def test_terminal_blocker_cannot_reopen(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            con.execute(
                """
                UPDATE run_admission_blockers
                SET status='resolved'
                WHERE blocker_id='blocker-1'
                """
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    UPDATE run_admission_blockers
                    SET status='open'
                    WHERE blocker_id='blocker-1'
                    """
                )

    def test_terminal_circuit_cannot_reopen_or_regress_generation(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    UPDATE provider_circuits
                    SET state='closed',recovery_generation=0
                    WHERE circuit_id='circuit-1'
                    """
                )

    def test_consumed_probe_authorization_cannot_be_reissued(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    UPDATE circuit_probe_authorizations
                    SET status='issued',bound_attempt_id=NULL
                    WHERE probe_authorization_id='probe-1'
                    """
                )

    def test_probe_authorization_insert_requires_issued_current_generation(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            con.execute(
                """
                INSERT INTO provider_circuits(
                  circuit_id,activation_id,provider,operation_or_stage,
                  config_version,state,recovery_generation,next_probe_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    "circuit-probe-insert", "activation-1", "tikhub",
                    "probe-insert", "v5", "half_open", 4, None, NOW,
                ),
            )
            invalid_rows = (
                (
                    "probe-wrong-generation", 3, "call-wrong-generation",
                    "issued", None,
                ),
                ("probe-direct-bound", 4, "call-1", "bound", "attempt-1"),
            )
            for probe_id, generation, call_key, status, attempt_id in invalid_rows:
                with self.subTest(probe_id=probe_id):
                    with self.assertRaises(sqlite3.IntegrityError):
                        con.execute(
                            """
                            INSERT INTO circuit_probe_authorizations(
                              probe_authorization_id,circuit_id,
                              recovery_generation,canonical_call_key,owner,
                              lease_not_after,status,bound_attempt_id,created_at
                            ) VALUES(?,?,?,?,?,?,?,?,?)
                            """,
                            (
                                probe_id, "circuit-probe-insert", generation,
                                call_key, "worker-1", LATER, status, attempt_id,
                                NOW,
                            ),
                        )

    def test_probe_generation_has_one_token_and_requires_half_open_circuit(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            for circuit_id, operation, state in (
                ("circuit-probe-single", "probe-single", "half_open"),
                ("circuit-probe-open", "probe-open", "open"),
            ):
                con.execute(
                    """
                    INSERT INTO provider_circuits(
                      circuit_id,activation_id,provider,operation_or_stage,
                      config_version,state,recovery_generation,next_probe_at,
                      updated_at
                    ) VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        circuit_id, "activation-1", "tikhub", operation, "v5",
                        state, 7, None, NOW,
                    ),
                )

            con.execute(
                """
                INSERT INTO circuit_probe_authorizations(
                  probe_authorization_id,circuit_id,recovery_generation,
                  canonical_call_key,owner,lease_not_after,status,
                  bound_attempt_id,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    "probe-generation-first", "circuit-probe-single", 7,
                    "call-generation-first", "worker-1", LATER, "issued",
                    None, NOW,
                ),
            )
            with self.subTest(rule="one token per circuit generation"):
                with self.assertRaises(sqlite3.IntegrityError):
                    con.execute(
                        """
                        INSERT INTO circuit_probe_authorizations(
                          probe_authorization_id,circuit_id,recovery_generation,
                          canonical_call_key,owner,lease_not_after,status,
                          bound_attempt_id,created_at
                        ) VALUES(?,?,?,?,?,?,?,?,?)
                        """,
                        (
                            "probe-generation-second", "circuit-probe-single",
                            7, "call-generation-second", "worker-1", LATER,
                            "issued", None, NOW,
                        ),
                    )
            with self.subTest(rule="only half-open circuits may issue"):
                with self.assertRaises(sqlite3.IntegrityError):
                    con.execute(
                        """
                        INSERT INTO circuit_probe_authorizations(
                          probe_authorization_id,circuit_id,recovery_generation,
                          canonical_call_key,owner,lease_not_after,status,
                          bound_attempt_id,created_at
                        ) VALUES(?,?,?,?,?,?,?,?,?)
                        """,
                        (
                            "probe-open-circuit", "circuit-probe-open", 7,
                            "call-open-circuit", "worker-1", LATER, "issued",
                            None, NOW,
                        ),
                    )

    def test_probe_binding_requires_circuit_activation_and_canonical_call_key(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            self._seed_second_activation(con)
            other_attempt = self._seed_extra_attempt(
                con, suffix="cross-probe", activation_id="activation-2"
            )
            cases = (
                ("cross-activation", "call-cross-probe", other_attempt),
                ("wrong-call", "call-does-not-match", "attempt-1"),
            )
            for suffix, call_key, attempt_id in cases:
                probe_id = f"probe-binding-{suffix}"
                circuit_id = f"circuit-probe-binding-{suffix}"
                con.execute(
                    """
                    INSERT INTO provider_circuits(
                      circuit_id,activation_id,provider,operation_or_stage,
                      config_version,state,recovery_generation,next_probe_at,
                      updated_at
                    ) VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        circuit_id, "activation-1", "tikhub",
                        f"probe-binding-{suffix}", "v5", "half_open", 4,
                        None, NOW,
                    ),
                )
                con.execute(
                    """
                    INSERT INTO circuit_probe_authorizations(
                      probe_authorization_id,circuit_id,recovery_generation,
                      canonical_call_key,owner,lease_not_after,status,
                      bound_attempt_id,created_at
                    ) VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        probe_id, circuit_id, 4, call_key,
                        "worker-1", LATER, "issued", None, NOW,
                    ),
                )
                with self.subTest(suffix=suffix):
                    with self.assertRaises(sqlite3.IntegrityError):
                        con.execute(
                            """
                            UPDATE circuit_probe_authorizations
                            SET status='bound',bound_attempt_id=?
                            WHERE probe_authorization_id=?
                            """,
                            (attempt_id, probe_id),
                        )

    def test_probe_send_commit_cannot_swap_bound_attempt(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            other_attempt = self._seed_extra_attempt(con, suffix="probe-swap")
            con.execute(
                """
                INSERT INTO provider_circuits(
                  circuit_id,activation_id,provider,operation_or_stage,
                  config_version,state,recovery_generation,next_probe_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    "circuit-probe-swap", "activation-1", "tikhub",
                    "probe-swap", "v5", "half_open", 5, None, NOW,
                ),
            )
            con.execute(
                """
                INSERT INTO circuit_probe_authorizations(
                  probe_authorization_id,circuit_id,recovery_generation,
                  canonical_call_key,owner,lease_not_after,status,
                  bound_attempt_id,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    "probe-swap", "circuit-probe-swap", 5, "call-1",
                    "worker-1", LATER, "issued", None, NOW,
                ),
            )
            con.execute(
                """
                UPDATE circuit_probe_authorizations
                SET status='bound',bound_attempt_id='attempt-1'
                WHERE probe_authorization_id='probe-swap'
                """
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    UPDATE circuit_probe_authorizations
                    SET status='send_committed',bound_attempt_id=?
                    WHERE probe_authorization_id='probe-swap'
                    """,
                    (other_attempt,),
                )

    def test_activation_requires_run_activated_event_with_full_identity(self):
        self._initialize()
        with self._connect() as con:
            self._insert_event_batch(
                con,
                batch_id="batch-wrong-activation-event",
                operation_id="operation-wrong-activation-event",
                events=(
                    (
                        "event-wrong-activation",
                        "budget_reconciled",
                        {
                            "activation_id": "activation-wrong",
                            "run_id": "run-wrong",
                            "registration_id": "registration-wrong",
                        },
                    ),
                ),
            )
            con.execute(
                """
                INSERT INTO run_database_preflight_registrations(
                  registration_id,scope_id,canonical_run_database_path,
                  canonical_path_digest,run_database_instance_id,
                  run_schema_version,config_digest,preflight_proof_digest,
                  valid_until,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    "registration-wrong", "live-scope-1",
                    "D:/isolated/wrong.sqlite", DIGEST_D,
                    "run-db-instance-wrong", 9, DIGEST_E, DIGEST_F,
                    LATER, NOW,
                ),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO run_activations(
                      activation_id,scope_id,run_id,registration_id,
                      run_database_instance_id,
                      canonical_run_database_path_digest,
                      activated_event_id,created_at
                    ) VALUES(?,?,?,?,?,?,?,?)
                    """,
                    (
                        "activation-wrong", "live-scope-1", "run-wrong",
                        "registration-wrong", "run-db-instance-wrong",
                        DIGEST_D, "event-wrong-activation", NOW,
                    ),
                )

    def test_reservation_requires_budget_reserved_event_with_full_identity(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO budget_reservations(
                      reservation_id,activation_id,canonical_call_key,
                      pricing_version_id,request_hash,
                      reserved_cost_upper_bound_microusd,admitted_sequence,
                      reservation_event_id,created_at
                    ) VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        "reservation-wrong-event", "activation-1", "call-wrong",
                        "price-1", DIGEST_D, 1, 2, "event-1", NOW,
                    ),
                )

    def test_dispatch_decision_requires_matching_canonical_event(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            attempt_id = self._seed_extra_attempt(con, suffix="dispatch")
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO dispatch_decisions(
                      dispatch_decision_id,attempt_id,decision,
                      decision_event_id,created_at
                    ) VALUES(?,?,?,?,?)
                    """,
                    (
                        "dispatch-decision-wrong", attempt_id,
                        "dispatch_started", "event-1", NOW,
                    ),
                )

    def test_settlement_decision_requires_matching_canonical_event(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            attempt_id = self._seed_extra_attempt(con, suffix="settlement")
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO settlement_decisions(
                      settlement_decision_id,attempt_id,outcome,
                      actual_cost_microusd,billing_finality,
                      decision_event_id,created_at
                    ) VALUES(?,?,?,?,?,?,?)
                    """,
                    (
                        "settlement-wrong", attempt_id, "within_reservation",
                        1, "billing_terminal", "event-1", NOW,
                    ),
                )

    def test_reconciliation_episode_must_start_open_with_opened_event(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO reconciliation_episodes(
                      episode_id,scope_id,status,cutoff_digest,opened_event_id,
                      result_event_id,created_at
                    ) VALUES(?,?,?,?,?,?,?)
                    """,
                    (
                        "episode-forged", "live-scope-1", "reconciled",
                        DIGEST_D, "event-1", "event-1", NOW,
                    ),
                )

    def test_reconciliation_open_event_requires_registered_activation(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            self._insert_event_batch(
                con,
                batch_id="batch-reconciliation-orphan-activation",
                operation_id="operation-reconciliation-orphan-activation",
                events=(
                    (
                        "event-reconciliation-orphan-open",
                        "reconciliation_opened",
                        {
                            "activation_id": "activation-missing",
                            "episode_id": "episode-orphan-activation",
                            "scope_id": "live-scope-1",
                            "status": "open",
                        },
                    ),
                ),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO reconciliation_episodes(
                      episode_id,scope_id,status,cutoff_digest,opened_event_id,
                      result_event_id,created_at
                    ) VALUES(?,?,?,?,?,?,?)
                    """,
                    (
                        "episode-orphan-activation", "live-scope-1", "open",
                        DIGEST_D, "event-reconciliation-orphan-open", None, NOW,
                    ),
                )

    def test_reconciliation_result_event_matches_opened_activation(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            self._insert_event_batch(
                con,
                batch_id="batch-reconciliation-cross-activation",
                operation_id="operation-reconciliation-cross-activation",
                events=(
                    (
                        "event-reconciliation-cross-open",
                        "reconciliation_opened",
                        {
                            "activation_id": "activation-1",
                            "episode_id": "episode-cross-activation",
                            "scope_id": "live-scope-1",
                            "status": "open",
                        },
                    ),
                    (
                        "event-reconciliation-cross-result",
                        "budget_reconciled",
                        {
                            "activation_id": "activation-other",
                            "episode_id": "episode-cross-activation",
                            "scope_id": "live-scope-1",
                            "status": "reconciled",
                        },
                    ),
                ),
            )
            con.execute(
                """
                INSERT INTO reconciliation_episodes(
                  episode_id,scope_id,status,cutoff_digest,opened_event_id,
                  result_event_id,created_at
                ) VALUES(?,?,?,?,?,?,?)
                """,
                (
                    "episode-cross-activation", "live-scope-1", "open",
                    DIGEST_D, "event-reconciliation-cross-open", None, NOW,
                ),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    UPDATE reconciliation_episodes
                    SET status='reconciled',
                        result_event_id='event-reconciliation-cross-result'
                    WHERE episode_id='episode-cross-activation'
                    """
                )

    def test_reconciliation_result_event_is_consumed_once_per_projection(self):
        self._initialize()
        with self._connect() as con:
            self._seed_open_activation_without_release(con)
            self._insert_event_batch(
                con,
                batch_id="batch-reconciliation-multi-projection",
                operation_id="operation-reconciliation-multi-projection",
                events=(
                    (
                        "event-reconciliation-required-multi",
                        "reconciliation_required",
                        {
                            "scope_id": "live-scope-1",
                            "scope_integrity": "reconciliation_required",
                            "scope_lifecycle": "open",
                        },
                    ),
                    (
                        "event-reconciliation-open-multi",
                        "reconciliation_opened",
                        {
                            "activation_id": "activation-open",
                            "episode_id": "episode-multi",
                            "scope_id": "live-scope-1",
                            "status": "open",
                        },
                    ),
                    (
                        "event-reconciliation-result-multi",
                        "budget_reconciled",
                        {
                            "activation_id": "activation-open",
                            "episode_id": "episode-multi",
                            "scope_id": "live-scope-1",
                            "status": "reconciled",
                            "scope_integrity": "verified",
                            "scope_lifecycle": "open",
                        },
                    ),
                ),
            )
            con.execute(
                """
                UPDATE live_budget_scopes
                SET scope_integrity='reconciliation_required'
                WHERE scope_id='live-scope-1'
                """
            )
            con.execute(
                """
                INSERT INTO reconciliation_episodes(
                  episode_id,scope_id,status,cutoff_digest,opened_event_id,
                  result_event_id,created_at
                ) VALUES(?,?,?,?,?,?,?)
                """,
                (
                    "episode-multi", "live-scope-1", "open", DIGEST_D,
                    "event-reconciliation-open-multi", None, NOW,
                ),
            )
            con.execute(
                """
                UPDATE reconciliation_episodes
                SET status='reconciled',
                    result_event_id='event-reconciliation-result-multi'
                WHERE episode_id='episode-multi'
                """
            )
            con.execute(
                """
                UPDATE live_budget_scopes
                SET scope_integrity='verified'
                WHERE scope_id='live-scope-1'
                """
            )
            self.assertEqual(
                {
                    ("live_budget_scope", "live-scope-1"),
                    ("reconciliation_episode", "episode-multi"),
                },
                {
                    tuple(row)
                    for row in con.execute(
                        """
                        SELECT projection_kind,projection_identity
                        FROM budget_authority_event_consumptions
                        WHERE event_id='event-reconciliation-result-multi'
                        """
                    )
                },
            )

    def test_reconciliation_adjustment_attempt_matches_episode_activation(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            self._seed_second_activation(con)
            attempt_id = self._seed_extra_attempt(
                con,
                suffix="cross-adjustment",
                activation_id="activation-2",
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO reconciliation_adjustments(
                      adjustment_id,episode_id,attempt_id,
                      adjustment_delta_microusd,evidence_digest,created_at
                    ) VALUES(?,?,?,?,?,?)
                    """,
                    (
                        "adjustment-cross-activation", "episode-1", attempt_id,
                        1, DIGEST_D, NOW,
                    ),
                )

    def test_verified_scope_can_close_with_nonfatal_canonical_event(self):
        self._initialize()
        with self._connect() as con:
            self._insert_event_batch(
                con,
                batch_id="batch-normal-scope-close",
                operation_id="operation-normal-scope-close",
                events=(
                    (
                        "event-normal-scope-close",
                        "scope_permanently_closed",
                        {
                            "scope_id": "live-scope-1",
                            "scope_integrity": "verified",
                            "scope_lifecycle": "permanently_closed",
                        },
                    ),
                ),
            )
            con.execute(
                """
                UPDATE live_budget_scopes
                SET scope_lifecycle='permanently_closed'
                WHERE scope_id='live-scope-1'
                """
            )
            self.assertEqual(
                ("permanently_closed", "verified"),
                tuple(
                    con.execute(
                        """
                        SELECT scope_lifecycle,scope_integrity
                        FROM live_budget_scopes
                        WHERE scope_id='live-scope-1'
                        """
                    ).fetchone()
                ),
            )

    def test_completion_proof_requires_full_canonical_event_payload(self):
        self._initialize()
        with self._connect() as con:
            self._seed_open_activation_without_release(con)
            fields = (
                ("scope_id", "wrong-scope"),
                ("completion_outcome", "complete_target"),
                ("effective_committed_upper_bound_microusd", 999),
                ("proof_digest", DIGEST_D),
            )
            events = []
            expected_rows = []
            for index, (field, wrong_value) in enumerate(fields, start=1):
                proof_id = f"proof-payload-{index}"
                proof_digest = self._digest(f"proof-payload:{index}")
                payload = {
                    "scope_id": "live-scope-1",
                    "activation_id": "activation-open",
                    "proof_id": proof_id,
                    "completion_outcome": "complete_limited",
                    "effective_committed_upper_bound_microusd": 7,
                    "proof_digest": proof_digest,
                }
                payload[field] = wrong_value
                event_id = f"event-proof-payload-{index}"
                events.append((event_id, "run_budget_drained", payload))
                expected_rows.append((proof_id, event_id, proof_digest, field))
            self._insert_event_batch(
                con,
                batch_id="batch-proof-payload",
                operation_id="operation-proof-payload",
                events=tuple(events),
            )
            for proof_id, event_id, proof_digest, field in expected_rows:
                with self.subTest(field=field):
                    with self.assertRaises(sqlite3.IntegrityError):
                        con.execute(
                            """
                            INSERT INTO budget_completion_proofs(
                              proof_id,scope_id,activation_id,completion_outcome,
                              effective_committed_upper_bound_microusd,
                              proof_event_id,proof_digest,created_at
                            ) VALUES(?,?,?,?,?,?,?,?)
                            """,
                            (
                                proof_id, "live-scope-1", "activation-open",
                                "complete_limited", 7, event_id, proof_digest, NOW,
                            ),
                        )

    def test_initializer_rejects_unexpected_schema_objects(self):
        statements = (
            "CREATE TABLE injected_table(value TEXT)",
            "CREATE INDEX injected_index ON live_budget_scopes(scope_integrity)",
            "CREATE VIEW injected_view AS SELECT scope_id FROM live_budget_scopes",
            """
            CREATE TRIGGER injected_trigger
            AFTER INSERT ON budget_authority_events
            BEGIN
              SELECT 1;
            END
            """,
        )
        for statement in statements:
            with self.subTest(statement=" ".join(statement.split())):
                with tempfile.TemporaryDirectory() as temp_dir:
                    path = (Path(temp_dir) / "live-budget-authority.sqlite").resolve()
                    manifest = dict(self.manifest)
                    manifest["canonical_database_path"] = str(path)
                    initialize_budget_authority(path, manifest, NOW)
                    con = sqlite3.connect(path)
                    try:
                        con.execute(statement)
                        con.commit()
                    finally:
                        con.close()
                    with self.assertRaises(ValueError):
                        initialize_budget_authority(path, manifest, LATER)

    def test_invalid_timestamps_are_rejected_by_sqlite_constraints(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            invalid_statements = (
                (
                    """
                    INSERT INTO pricing_versions VALUES(
                      'price-invalid-time','live-scope-1',?,'not-a-time',
                      'also-not-a-time','billing-2','plan-2',?,
                      'certified_request_maximum','not-a-time'
                    )
                    """,
                    (DIGEST_D, DIGEST_E),
                ),
                (
                    """
                    INSERT INTO run_database_preflight_registrations VALUES(
                      'registration-invalid-time','live-scope-1',
                      'D:/isolated/invalid.sqlite',?,'run-db-invalid',9,?,?,
                      'not-a-time','also-not-a-time'
                    )
                    """,
                    (DIGEST_D, DIGEST_E, DIGEST_F),
                ),
                (
                    """
                    INSERT INTO dispatch_authorizations VALUES(
                      'dispatch-auth-invalid-time','attempt-1','worker-2',2,
                      'not-a-time',1,1,'claimed',?
                    )
                    """,
                    (NOW,),
                ),
                (
                    """
                    INSERT INTO circuit_probe_authorizations VALUES(
                      'probe-invalid-time','circuit-1',2,'call-invalid-time',
                      'worker-2','not-a-time','issued',NULL,?
                    )
                    """,
                    (NOW,),
                ),
            )
            for statement, params in invalid_statements:
                with self.subTest(statement=" ".join(statement.split())[:80]):
                    with self.assertRaises(sqlite3.IntegrityError):
                        con.execute(statement, params)
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO active_run_slots(
                      slot_key,scope_id,activation_id,admission_epoch,created_at
                    ) VALUES(2,?,?,?,?)
                    """,
                    ("live-scope-1", "activation-1", 2, NOW),
                )

    def test_illegal_state_enums_and_negative_money_are_rejected(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            invalid_statements = (
                (
                    """
                    INSERT INTO dispatch_decisions(
                      dispatch_decision_id,attempt_id,decision,
                      decision_event_id,created_at
                    ) VALUES(?,?,?,?,?)
                    """,
                    ("bad-dispatch", "attempt-1", "maybe_sent", "event-1", NOW),
                ),
                (
                    """
                    INSERT INTO settlement_decisions(
                      settlement_decision_id,attempt_id,outcome,
                      actual_cost_microusd,billing_finality,
                      decision_event_id,created_at
                    ) VALUES(?,?,?,?,?,?,?)
                    """,
                    (
                        "bad-settlement", "attempt-1", "guessed", 0,
                        "billing_terminal", "event-1", NOW,
                    ),
                ),
                (
                    """
                    INSERT INTO reconciliation_adjustments(
                      adjustment_id,episode_id,attempt_id,
                      adjustment_delta_microusd,evidence_digest,created_at
                    ) VALUES(?,?,?,?,?,?)
                    """,
                    ("bad-adjustment", "episode-1", "attempt-1", -1, DIGEST_A, NOW),
                ),
                (
                    """
                    INSERT INTO provider_circuits(
                      circuit_id,activation_id,provider,operation_or_stage,
                      config_version,state,recovery_generation,next_probe_at,
                      updated_at
                    ) VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        "bad-circuit", "activation-1", "tikhub",
                        "fetch_post", "v5", "unknown", 0, None, NOW,
                    ),
                ),
                (
                    """
                    INSERT INTO circuit_probe_authorizations(
                      probe_authorization_id,circuit_id,recovery_generation,
                      canonical_call_key,owner,lease_not_after,status,
                      bound_attempt_id,created_at
                    ) VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        "bad-probe", "circuit-1", 1, "call-bad-probe",
                        "worker-1", LATER, "reusable", None, NOW,
                    ),
                ),
            )
            for statement, params in invalid_statements:
                with self.subTest(statement=" ".join(statement.split())[:80]):
                    with self.assertRaises(sqlite3.IntegrityError):
                        con.execute(statement, params)

            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO provider_circuits(
                      circuit_id,activation_id,provider,operation_or_stage,
                      config_version,state,recovery_generation,next_probe_at,
                      updated_at
                    ) VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        "duplicate-circuit", "activation-1", "tikhub",
                        "search_posts", "v5", "closed", 0, None, NOW,
                    ),
                )

    def test_provisional_fence_stays_unfrozen_and_every_upgrade_consumes_event(self):
        self._initialize()
        with self._connect() as con:
            self._seed_open_activation_without_release(con)
            con.execute(
                """
                INSERT INTO run_admission_gates(
                  activation_id,state,admission_epoch,base_admitted_watermark,
                  probe_tail_watermark,effective_admitted_watermark,
                  watermark_frozen,dispatch_kill_epoch,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                ("activation-open", "open", 1, 0, 0, 0, 0, 0, NOW),
            )
            transitions = (
                ("provisional_fenced", 0, 1, "event-gate-provisional"),
                ("reconciliation_fenced", 1, 2, "event-gate-reconciliation"),
                ("permanently_fenced", 1, 3, "event-gate-permanent"),
            )
            self._insert_event_batch(
                con,
                batch_id="batch-gate-upgrade-chain",
                operation_id="operation-gate-upgrade-chain",
                events=tuple(
                    (
                        event_id,
                        "run_fenced",
                        {
                            "activation_id": "activation-open",
                            "state": state,
                            "admission_epoch": 1,
                            "base_admitted_watermark": 1,
                            "probe_tail_watermark": 1,
                            "effective_admitted_watermark": 1,
                            "watermark_frozen": frozen,
                            "dispatch_kill_epoch": kill_epoch,
                        },
                    )
                    for state, frozen, kill_epoch, event_id in transitions
                ),
            )
            for state, frozen, kill_epoch, _event_id in transitions:
                con.execute(
                    """
                    UPDATE run_admission_gates
                    SET state=?,base_admitted_watermark=1,
                        probe_tail_watermark=1,effective_admitted_watermark=1,
                        watermark_frozen=?,dispatch_kill_epoch=?
                    WHERE activation_id='activation-open'
                    """,
                    (state, frozen, kill_epoch),
                )
            self.assertEqual(
                3,
                con.execute(
                    """
                    SELECT COUNT(*)
                    FROM budget_authority_event_consumptions
                    WHERE projection_kind='run_admission_gate'
                      AND projection_identity='activation-open'
                    """
                ).fetchone()[0],
            )

    def test_non_open_gate_upgrade_without_canonical_event_is_rejected(self):
        for source_state, target_state, source_frozen in (
            ("provisional_fenced", "reconciliation_fenced", 0),
            ("provisional_fenced", "permanently_fenced", 0),
            ("reconciliation_fenced", "permanently_fenced", 1),
        ):
            with self.subTest(source=source_state, target=target_state):
                with tempfile.TemporaryDirectory() as temp_dir:
                    path = (Path(temp_dir) / "authority.sqlite").resolve()
                    manifest = dict(self.manifest)
                    manifest["canonical_database_path"] = str(path)
                    initialize_budget_authority(path, manifest, NOW)
                    con = sqlite3.connect(path)
                    con.execute("PRAGMA foreign_keys=ON")
                    try:
                        self._seed_open_activation_without_release(con)
                        con.execute(
                            """
                            INSERT INTO run_admission_gates(
                              activation_id,state,admission_epoch,
                              base_admitted_watermark,probe_tail_watermark,
                              effective_admitted_watermark,watermark_frozen,
                              dispatch_kill_epoch,updated_at
                            ) VALUES(?,?,?,?,?,?,?,?,?)
                            """,
                            (
                                "activation-open", source_state, 1,
                                1, 1, 1, source_frozen, 1, NOW,
                            ),
                        )
                        with self.assertRaises(sqlite3.IntegrityError):
                            con.execute(
                                """
                                UPDATE run_admission_gates
                                SET state=?,watermark_frozen=1,
                                    dispatch_kill_epoch=2
                                WHERE activation_id='activation-open'
                                """,
                                (target_state,),
                            )
                    finally:
                        con.close()

    def test_gate_transition_cannot_consume_an_event_before_current_tail_batch(self):
        self._initialize()
        with self._connect() as con:
            self._seed_open_activation_without_release(con)
            con.execute(
                """
                INSERT INTO run_admission_gates(
                  activation_id,state,admission_epoch,base_admitted_watermark,
                  probe_tail_watermark,effective_admitted_watermark,
                  watermark_frozen,dispatch_kill_epoch,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                ("activation-open", "open", 1, 0, 0, 0, 0, 0, NOW),
            )
            self._insert_event_batch(
                con,
                batch_id="batch-stale-gate-fence",
                operation_id="operation-stale-gate-fence",
                events=((
                    "event-stale-gate-fence",
                    "run_fenced",
                    {
                        "activation_id": "activation-open",
                        "state": "provisional_fenced",
                        "admission_epoch": 1,
                        "base_admitted_watermark": 0,
                        "probe_tail_watermark": 0,
                        "effective_admitted_watermark": 0,
                        "watermark_frozen": 0,
                        "dispatch_kill_epoch": 1,
                    },
                ),),
            )
            self._insert_event_batch(
                con,
                batch_id="batch-current-unrelated",
                operation_id="operation-current-unrelated",
                events=((
                    "event-current-unrelated",
                    "unrelated_audit_event",
                    {"scope_id": "live-scope-1"},
                ),),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    UPDATE run_admission_gates
                    SET state='provisional_fenced',dispatch_kill_epoch=1
                    WHERE activation_id='activation-open'
                    """
                )

    def test_every_admission_critical_projection_rejects_direct_delete(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            con.execute("PRAGMA recursive_triggers=OFF")
            expected = self._table_names(con) - {
                "active_run_slots",
                "budget_schema_migrations",
            }
            no_delete_triggers = {
                row[0][:-len("_no_delete")]
                for row in con.execute(
                    """
                    SELECT name FROM sqlite_master
                    WHERE type='trigger' AND name LIKE '%_no_delete'
                    """
                )
            }
            self.assertEqual(expected, no_delete_triggers)
            trigger_names = {
                row[0]
                for row in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='trigger'"
                )
            }
            self.assertNotIn("active_run_slots_no_delete", trigger_names)
            self.assertIn("active_run_slots_release_guard", trigger_names)

            con.execute(
                """
                INSERT INTO provider_circuits(
                  circuit_id,activation_id,provider,operation_or_stage,
                  config_version,state,recovery_generation,next_probe_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    "circuit-delete", "activation-1", "tikhub",
                    "delete-protection", "v5", "closed", 0, None, NOW,
                ),
            )
            rows = (
                ("dispatch_authorizations", "dispatch_authorization_id", "dispatch-auth-1"),
                ("run_admission_gates", "activation_id", "activation-1"),
                ("run_admission_blockers", "blocker_id", "blocker-1"),
                ("circuit_probe_authorizations", "probe_authorization_id", "probe-1"),
                ("provider_circuits", "circuit_id", "circuit-delete"),
            )
            for table, column, value in rows:
                with self.subTest(table=table):
                    with self.assertRaises(sqlite3.IntegrityError):
                        con.execute(
                            f"DELETE FROM {table} WHERE {column}=?",
                            (value,),
                        )

    def test_probe_cannot_bind_or_commit_after_circuit_leaves_half_open(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            for suffix, bind_before_open in (("bind", False), ("send", True)):
                circuit_id = f"circuit-half-open-{suffix}"
                probe_id = f"probe-half-open-{suffix}"
                con.execute(
                    """
                    INSERT INTO provider_circuits(
                      circuit_id,activation_id,provider,operation_or_stage,
                      config_version,state,recovery_generation,next_probe_at,
                      updated_at
                    ) VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        circuit_id, "activation-1", "tikhub",
                        f"half-open-{suffix}", "v5", "half_open", 20,
                        None, NOW,
                    ),
                )
                con.execute(
                    """
                    INSERT INTO circuit_probe_authorizations(
                      probe_authorization_id,circuit_id,recovery_generation,
                      canonical_call_key,owner,lease_not_after,status,
                      bound_attempt_id,created_at
                    ) VALUES(?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        probe_id, circuit_id, 20, "call-1", "worker-1",
                        LATER, "issued", None, NOW,
                    ),
                )
                if bind_before_open:
                    con.execute(
                        """
                        UPDATE circuit_probe_authorizations
                        SET status='bound',bound_attempt_id='attempt-1'
                        WHERE probe_authorization_id=?
                        """,
                        (probe_id,),
                    )
                con.execute(
                    "UPDATE provider_circuits SET state='open' WHERE circuit_id=?",
                    (circuit_id,),
                )
                with self.subTest(transition=suffix):
                    with self.assertRaises(sqlite3.IntegrityError):
                        if bind_before_open:
                            con.execute(
                                """
                                UPDATE circuit_probe_authorizations
                                SET status='send_committed'
                                WHERE probe_authorization_id=?
                                """,
                                (probe_id,),
                            )
                        else:
                            con.execute(
                                """
                                UPDATE circuit_probe_authorizations
                                SET status='bound',bound_attempt_id='attempt-1'
                                WHERE probe_authorization_id=?
                                """,
                                (probe_id,),
                            )
                terminal_status = "revoked" if bind_before_open else "expired"
                con.execute(
                    """
                    UPDATE circuit_probe_authorizations
                    SET status=?,bound_attempt_id=NULL
                    WHERE probe_authorization_id=?
                    """,
                    (terminal_status, probe_id),
                )
                self.assertEqual(
                    terminal_status,
                    con.execute(
                        """
                        SELECT status FROM circuit_probe_authorizations
                        WHERE probe_authorization_id=?
                        """,
                        (probe_id,),
                    ).fetchone()[0],
                )

    def test_old_probe_cannot_resurrect_after_half_open_reentry(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            con.execute(
                """
                INSERT INTO provider_circuits(
                  circuit_id,activation_id,provider,operation_or_stage,
                  config_version,state,recovery_generation,next_probe_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    "circuit-reentry", "activation-1", "tikhub",
                    "reentry", "v5", "half_open", 20, None, NOW,
                ),
            )
            con.execute(
                """
                INSERT INTO circuit_probe_authorizations(
                  probe_authorization_id,circuit_id,recovery_generation,
                  canonical_call_key,owner,lease_not_after,status,
                  bound_attempt_id,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    "probe-reentry-old", "circuit-reentry", 20,
                    "call-1", "worker-1", LATER, "issued", None, NOW,
                ),
            )
            con.execute(
                "UPDATE provider_circuits SET state='open' "
                "WHERE circuit_id='circuit-reentry'"
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "UPDATE provider_circuits SET state='half_open' "
                    "WHERE circuit_id='circuit-reentry'"
                )
            con.execute(
                "UPDATE provider_circuits "
                "SET state='half_open',recovery_generation=21 "
                "WHERE circuit_id='circuit-reentry'"
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    "UPDATE circuit_probe_authorizations "
                    "SET status='bound',bound_attempt_id='attempt-1' "
                    "WHERE probe_authorization_id='probe-reentry-old'"
                )
            con.execute(
                "UPDATE circuit_probe_authorizations SET status='expired' "
                "WHERE probe_authorization_id='probe-reentry-old'"
            )

    def test_incomplete_event_batch_cannot_drive_projection(self):
        self._initialize()
        with self._connect() as con:
            self._seed_open_activation_without_release(con)
            con.execute(
                """
                INSERT INTO run_admission_gates(
                  activation_id,state,admission_epoch,base_admitted_watermark,
                  probe_tail_watermark,effective_admitted_watermark,
                  watermark_frozen,dispatch_kill_epoch,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                ("activation-open", "open", 1, 0, 0, 0, 0, 0, NOW),
            )
            tail = con.execute(
                """
                SELECT sequence,event_digest FROM budget_authority_events
                ORDER BY sequence DESC LIMIT 1
                """
            ).fetchone()
            first_digest = self._digest("partial-batch-first")
            final_digest = self._digest("partial-batch-final")
            con.execute(
                """
                INSERT INTO budget_authority_event_batches(
                  batch_id,scope_id,batch_operation_id,pre_sequence,pre_digest,
                  first_sequence,last_sequence,batch_count,
                  ordered_event_digest_set_digest,final_sequence,final_digest,
                  batch_digest,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    "batch-partial", "live-scope-1", "operation-partial",
                    tail[0], tail[1], tail[0] + 1, tail[0] + 2, 2,
                    self._digest("ordered-partial"), tail[0] + 2,
                    final_digest, self._digest("batch-partial"), NOW,
                ),
            )
            con.execute(
                """
                INSERT INTO budget_authority_events(
                  event_id,scope_id,sequence,previous_digest,event_type,
                  payload_json,event_digest,batch_id,batch_operation_id,
                  batch_index,batch_count,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    "event-partial-fence", "live-scope-1", tail[0] + 1,
                    tail[1], "run_fenced",
                    json.dumps(
                        {
                            "activation_id": "activation-open",
                            "state": "reconciliation_fenced",
                            "admission_epoch": 1,
                            "base_admitted_watermark": 1,
                            "probe_tail_watermark": 1,
                            "effective_admitted_watermark": 1,
                            "watermark_frozen": 1,
                            "dispatch_kill_epoch": 1,
                        },
                        sort_keys=True,
                    ),
                    first_digest, "batch-partial", "operation-partial",
                    0, 2, NOW,
                ),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    UPDATE run_admission_gates
                    SET state='reconciliation_fenced',
                        base_admitted_watermark=1,probe_tail_watermark=1,
                        effective_admitted_watermark=1,watermark_frozen=1,
                        dispatch_kill_epoch=1
                    WHERE activation_id='activation-open'
                    """
                )
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO budget_authority_event_batches(
                      batch_id,scope_id,batch_operation_id,pre_sequence,
                      pre_digest,first_sequence,last_sequence,batch_count,
                      ordered_event_digest_set_digest,final_sequence,
                      final_digest,batch_digest,created_at
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        "batch-after-partial", "live-scope-1",
                        "operation-after-partial", tail[0] + 1,
                        first_digest, tail[0] + 2, tail[0] + 2, 1,
                        self._digest("ordered-after-partial"), tail[0] + 2,
                        final_digest, self._digest("batch-after-partial"), NOW,
                    ),
                )

    def test_event_batch_must_append_to_actual_complete_global_tail(self):
        self._initialize()
        with self._connect() as con:
            self._seed_open_activation_without_release(con)
            tail = con.execute(
                """
                SELECT sequence,event_digest FROM budget_authority_events
                ORDER BY sequence DESC LIMIT 1
                """
            ).fetchone()
            event_digest = self._digest("fork-event")
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO budget_authority_event_batches(
                      batch_id,scope_id,batch_operation_id,pre_sequence,
                      pre_digest,first_sequence,last_sequence,batch_count,
                      ordered_event_digest_set_digest,final_sequence,
                      final_digest,batch_digest,created_at
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        "batch-fork", "live-scope-1", "operation-fork",
                        tail[0] + 10, DIGEST_F, tail[0] + 11,
                        tail[0] + 11, 1, self._digest("ordered-fork"),
                        tail[0] + 11, event_digest,
                        self._digest("batch-fork"), NOW,
                    ),
                )

    def test_non_open_gate_upgrade_requires_strict_kill_epoch(self):
        for source_state, target_state, source_frozen in (
            ("provisional_fenced", "reconciliation_fenced", 0),
            ("provisional_fenced", "permanently_fenced", 0),
            ("reconciliation_fenced", "permanently_fenced", 1),
        ):
            with self.subTest(source=source_state, target=target_state):
                with tempfile.TemporaryDirectory() as temp_dir:
                    path = (Path(temp_dir) / "authority.sqlite").resolve()
                    manifest = dict(self.manifest)
                    manifest["canonical_database_path"] = str(path)
                    initialize_budget_authority(path, manifest, NOW)
                    con = sqlite3.connect(path)
                    con.execute("PRAGMA foreign_keys=ON")
                    try:
                        self._seed_open_activation_without_release(con)
                        con.execute(
                            """
                            INSERT INTO run_admission_gates(
                              activation_id,state,admission_epoch,
                              base_admitted_watermark,probe_tail_watermark,
                              effective_admitted_watermark,watermark_frozen,
                              dispatch_kill_epoch,updated_at
                            ) VALUES(?,?,?,?,?,?,?,?,?)
                            """,
                            (
                                "activation-open", source_state, 1,
                                1, 1, 1, source_frozen, 5, NOW,
                            ),
                        )
                        self._insert_event_batch(
                            con,
                            batch_id=f"batch-kill-{source_state}-{target_state}",
                            operation_id=(
                                f"operation-kill-{source_state}-{target_state}"
                            ),
                            events=(
                                (
                                    f"event-kill-{source_state}-{target_state}",
                                    "run_fenced",
                                    {
                                        "activation_id": "activation-open",
                                        "state": target_state,
                                        "admission_epoch": 1,
                                        "base_admitted_watermark": 1,
                                        "probe_tail_watermark": 1,
                                        "effective_admitted_watermark": 1,
                                        "watermark_frozen": 1,
                                        "dispatch_kill_epoch": 5,
                                    },
                                ),
                            ),
                        )
                        with self.assertRaises(sqlite3.IntegrityError):
                            con.execute(
                                """
                                UPDATE run_admission_gates
                                SET state=?,watermark_frozen=1
                                WHERE activation_id='activation-open'
                                """,
                                (target_state,),
                            )
                    finally:
                        con.close()

    def test_all_event_bound_projections_require_complete_batch_view(self):
        self._initialize()
        with self._connect() as con:
            expected = {
                "run_admission_gates_fence_event_guard",
                "run_admission_gates_consume_fence_event",
                "run_admission_gates_reopen_event_guard",
                "run_admission_gates_consume_reopen_event",
                "live_budget_scopes_canonical_event_guard",
                "live_budget_scopes_consume_canonical_event",
                "reconciliation_episodes_open_event_guard",
                "reconciliation_episodes_result_event_guard",
                "reconciliation_adjustments_activation_guard",
                "run_activations_event_identity_guard",
                "budget_reservations_event_identity_guard",
                "dispatch_decisions_event_identity_guard",
                "settlement_decisions_event_identity_guard",
                "budget_completion_proofs_event_identity_guard",
                "run_release_event_identity_guard",
            }
            sql_by_name = {
                row[0]: row[1]
                for row in con.execute(
                    """
                    SELECT name,lower(sql) FROM sqlite_master
                    WHERE type='trigger' AND name IN (
                      SELECT value FROM json_each(?)
                    )
                    """,
                    (json.dumps(sorted(expected)),),
                )
            }
            self.assertEqual(expected, set(sql_by_name))
            current_tail_bound = {
                "run_admission_gates_fence_event_guard",
                "run_admission_gates_consume_fence_event",
                "run_admission_gates_reopen_event_guard",
                "run_admission_gates_consume_reopen_event",
                "live_budget_scopes_canonical_event_guard",
                "live_budget_scopes_consume_canonical_event",
            }
            for name, sql in sql_by_name.items():
                with self.subTest(trigger=name):
                    self.assertIn("complete_budget_authority_events", sql)
                    if name in current_tail_bound:
                        self.assertIn(
                            "current_complete_budget_authority_events", sql
                        )

    def test_creation_abort_rejects_forged_creation_request_identity(self):
        self._initialize()
        with self._connect() as con:
            self._seed_open_activation_without_release(con)
            con.execute(
                """
                INSERT INTO run_admission_gates(
                  activation_id,state,admission_epoch,base_admitted_watermark,
                  probe_tail_watermark,effective_admitted_watermark,
                  watermark_frozen,dispatch_kill_epoch,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                ("activation-open", "open", 1, 0, 0, 0, 0, 0, NOW),
            )
            self._insert_event_batch(
                con,
                batch_id="batch-forged-creation-abort",
                operation_id="operation-forged-creation-abort",
                events=(
                    (
                        "event-forged-creation-fence",
                        "run_fenced",
                        {
                            "activation_id": "activation-open",
                            "state": "permanently_fenced",
                        },
                    ),
                    (
                        "event-forged-creation-abort",
                        "run_activation_aborted",
                        {
                            "abort_id": "abort-forged-creation",
                            "activation_id": "activation-open",
                            "creation_request_id": "creation-forged",
                            "reason_code": "configuration_expired",
                        },
                    ),
                ),
            )

            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO run_activation_aborts(
                      abort_id,creation_request_id,activation_id,fence_event_id,
                      abort_event_id,reason_code,created_at
                    ) VALUES(?,?,?,?,?,'configuration_expired',?)
                    """,
                    (
                        "abort-forged-creation",
                        "creation-forged",
                        "activation-open",
                        "event-forged-creation-fence",
                        "event-forged-creation-abort",
                        NOW,
                    ),
                )

    def test_creation_abort_cannot_release_slot_while_gate_is_open(self):
        self._initialize()
        with self._connect() as con:
            self._seed_open_activation_without_release(con)
            con.execute(
                """
                INSERT INTO run_admission_gates(
                  activation_id,state,admission_epoch,base_admitted_watermark,
                  probe_tail_watermark,effective_admitted_watermark,
                  watermark_frozen,dispatch_kill_epoch,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                ("activation-open", "open", 1, 0, 0, 0, 0, 0, NOW),
            )
            self._insert_event_batch(
                con,
                batch_id="batch-open-gate-abort",
                operation_id="operation-open-gate-abort",
                events=(
                    (
                        "event-open-gate-fence",
                        "run_fenced",
                        {
                            "activation_id": "activation-open",
                            "state": "permanently_fenced",
                        },
                    ),
                    (
                        "event-open-gate-abort",
                        "run_activation_aborted",
                        {
                            "abort_id": "abort-open-gate",
                            "activation_id": "activation-open",
                            "creation_request_id": "creation-open",
                            "reason_code": "configuration_expired",
                        },
                    ),
                ),
            )

            with self.assertRaises(sqlite3.IntegrityError):
                con.execute(
                    """
                    INSERT INTO run_activation_aborts(
                      abort_id,creation_request_id,activation_id,fence_event_id,
                      abort_event_id,reason_code,created_at
                    ) VALUES(?,?,?,?,?,'configuration_expired',?)
                    """,
                    (
                        "abort-open-gate",
                        "creation-open",
                        "activation-open",
                        "event-open-gate-fence",
                        "event-open-gate-abort",
                        NOW,
                    ),
                )
                con.execute(
                    "DELETE FROM active_run_slots "
                    "WHERE activation_id='activation-open'"
                )

    def test_every_audit_row_rejects_update_and_delete(self):
        self._initialize()
        with self._connect() as con:
            self._seed_valid_graph(con)
            for table, (key_column, key_value) in IMMUTABLE_AUDIT_ROWS.items():
                with self.subTest(table=table, mutation="update"):
                    with self.assertRaises(sqlite3.IntegrityError):
                        con.execute(
                            f"UPDATE {table} SET {key_column}={key_column} "
                            f"WHERE {key_column}=?",
                            (key_value,),
                        )
                with self.subTest(table=table, mutation="delete"):
                    with self.assertRaises(sqlite3.IntegrityError):
                        con.execute(
                            f"DELETE FROM {table} WHERE {key_column}=?",
                            (key_value,),
                        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
