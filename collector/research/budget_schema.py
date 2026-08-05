"""Schema and identity bootstrap for the fixed live TikHub budget authority."""

from __future__ import annotations

import hashlib
import os
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Mapping


_AUTHORITY_SCHEMA_VERSION = 1
_LATEST_MIGRATION_VERSION = 2
_MIGRATION_NAMES = {
    1: "initial_budget_authority",
    2: "allow_reusable_preflight_registration",
}
_HARD_CAP_MICROUSD = 7_000_000
_CURRENCY = "USD"
_SPEND_GUARD_MODE = "certified_request_maximum"


_MIGRATION_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS budget_schema_migrations(
  version INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  applied_at TEXT NOT NULL CHECK(julianday(applied_at) IS NOT NULL)
)
"""

_RUN_ACTIVATIONS_V2_SQL = """
CREATE TABLE run_activations_v2(
  activation_id TEXT PRIMARY KEY,
  creation_request_id TEXT NOT NULL UNIQUE CHECK(length(creation_request_id)>0),
  activation_receipt_id TEXT NOT NULL UNIQUE
    CHECK(length(activation_receipt_id)>0),
  scope_id TEXT NOT NULL,
  run_id TEXT NOT NULL UNIQUE,
  registration_id TEXT NOT NULL,
  run_database_instance_id TEXT NOT NULL,
  canonical_run_database_path_digest TEXT NOT NULL
    CHECK(length(canonical_run_database_path_digest)=64),
  config_digest TEXT NOT NULL CHECK(length(config_digest)=64),
  valid_until TEXT NOT NULL CHECK(julianday(valid_until) IS NOT NULL),
  activated_event_id TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
  UNIQUE(activation_id,scope_id),
  FOREIGN KEY(scope_id) REFERENCES live_budget_scopes(scope_id),
  FOREIGN KEY(registration_id)
    REFERENCES run_database_preflight_registrations(registration_id),
  FOREIGN KEY(
    registration_id,scope_id,run_database_instance_id,
    canonical_run_database_path_digest
  ) REFERENCES run_database_preflight_registrations(
    registration_id,scope_id,run_database_instance_id,canonical_path_digest
  ),
  FOREIGN KEY(activated_event_id) REFERENCES budget_authority_events(event_id)
)
"""


_MIGRATION_001 = (
    """
    CREATE TABLE budget_authority_metadata(
      authority_schema_version INTEGER PRIMARY KEY CHECK(authority_schema_version=1),
      database_instance_id TEXT NOT NULL UNIQUE CHECK(length(database_instance_id)>0),
      canonical_database_path TEXT NOT NULL UNIQUE CHECK(length(canonical_database_path)>0),
      canonical_path_digest TEXT NOT NULL CHECK(length(canonical_path_digest)=64),
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL)
    )
    """,
    """
    CREATE TABLE live_budget_scopes(
      scope_id TEXT PRIMARY KEY,
      database_instance_id TEXT NOT NULL,
      hard_tikhub_cost_microusd INTEGER NOT NULL
        CHECK(hard_tikhub_cost_microusd=7000000),
      currency TEXT NOT NULL CHECK(currency='USD'),
      scope_lifecycle TEXT NOT NULL CHECK(scope_lifecycle IN ('open','permanently_closed')),
      scope_integrity TEXT NOT NULL CHECK(
        scope_integrity IN ('verified','reconciliation_required','failed')
      ),
      provider_spend_guard_mode TEXT NOT NULL
        CHECK(provider_spend_guard_mode='certified_request_maximum'),
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      UNIQUE(database_instance_id),
      FOREIGN KEY(database_instance_id)
        REFERENCES budget_authority_metadata(database_instance_id)
    )
    """,
    """
    CREATE TABLE pricing_versions(
      pricing_version_id TEXT PRIMARY KEY,
      scope_id TEXT NOT NULL,
      artifact_digest TEXT NOT NULL CHECK(length(artifact_digest)=64),
      captured_at TEXT NOT NULL CHECK(julianday(captured_at) IS NOT NULL),
      valid_until TEXT NOT NULL CHECK(julianday(valid_until) IS NOT NULL),
      billing_account_id TEXT NOT NULL CHECK(length(billing_account_id)>0),
      plan_id TEXT NOT NULL CHECK(length(plan_id)>0),
      credential_fingerprint TEXT NOT NULL CHECK(length(credential_fingerprint)=64),
      provider_spend_guard_mode TEXT NOT NULL
        CHECK(provider_spend_guard_mode='certified_request_maximum'),
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      CHECK(julianday(valid_until)>julianday(captured_at)),
      FOREIGN KEY(scope_id) REFERENCES live_budget_scopes(scope_id)
    )
    """,
    """
    CREATE TABLE pricing_operation_registrations(
      pricing_version_id TEXT NOT NULL,
      operation TEXT NOT NULL CHECK(operation IN (
        'search_posts','fetch_post','fetch_comments'
      )),
      http_method TEXT NOT NULL CHECK(http_method IN ('GET','POST')),
      endpoint TEXT NOT NULL CHECK(length(endpoint)>0),
      billing_sku TEXT NOT NULL CHECK(length(billing_sku)>0),
      request_shape_digest TEXT NOT NULL CHECK(length(request_shape_digest)=64),
      certified_request_maximum_microusd INTEGER NOT NULL
        CHECK(certified_request_maximum_microusd>0),
      PRIMARY KEY(pricing_version_id,operation),
      FOREIGN KEY(pricing_version_id) REFERENCES pricing_versions(pricing_version_id)
    )
    """,
    """
    CREATE TABLE run_database_preflight_registrations(
      registration_id TEXT PRIMARY KEY,
      scope_id TEXT NOT NULL,
      canonical_run_database_path TEXT NOT NULL CHECK(length(canonical_run_database_path)>0),
      canonical_path_digest TEXT NOT NULL CHECK(length(canonical_path_digest)=64),
      run_database_instance_id TEXT NOT NULL CHECK(length(run_database_instance_id)>0),
      run_schema_version INTEGER NOT NULL CHECK(run_schema_version=9),
      config_digest TEXT NOT NULL CHECK(length(config_digest)=64),
      preflight_proof_digest TEXT NOT NULL CHECK(length(preflight_proof_digest)=64),
      valid_until TEXT NOT NULL CHECK(julianday(valid_until) IS NOT NULL),
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      UNIQUE(
        registration_id,scope_id,run_database_instance_id,canonical_path_digest
      ),
      CHECK(julianday(valid_until)>julianday(created_at)),
      FOREIGN KEY(scope_id) REFERENCES live_budget_scopes(scope_id)
    )
    """,
    """
    CREATE TABLE run_database_preflight_proofs(
      registration_id TEXT PRIMARY KEY,
      scope_id TEXT NOT NULL,
      pricing_version_id TEXT NOT NULL,
      pricing_artifact_digest TEXT NOT NULL CHECK(length(pricing_artifact_digest)=64),
      pricing_captured_at TEXT NOT NULL CHECK(julianday(pricing_captured_at) IS NOT NULL),
      billing_finality_coverage TEXT NOT NULL
        CHECK(billing_finality_coverage='certified_maximum_through_billing_terminal'),
      covered_operations_digest TEXT NOT NULL CHECK(length(covered_operations_digest)=64),
      startup_horizon_policy TEXT NOT NULL
        CHECK(startup_horizon_policy='study_creation_startup:v1'),
      startup_horizon_seconds INTEGER NOT NULL CHECK(startup_horizon_seconds=600),
      valid_until TEXT NOT NULL CHECK(julianday(valid_until) IS NOT NULL),
      preflight_proof_digest TEXT NOT NULL UNIQUE
        CHECK(length(preflight_proof_digest)=64),
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      UNIQUE(registration_id,scope_id,preflight_proof_digest),
      CHECK(julianday(valid_until)>julianday(created_at)),
      FOREIGN KEY(registration_id)
        REFERENCES run_database_preflight_registrations(registration_id),
      FOREIGN KEY(pricing_version_id) REFERENCES pricing_versions(pricing_version_id),
      FOREIGN KEY(scope_id) REFERENCES live_budget_scopes(scope_id)
    )
    """,
    """
    CREATE TABLE budget_authority_event_batches(
      batch_id TEXT PRIMARY KEY,
      scope_id TEXT NOT NULL,
      batch_operation_id TEXT NOT NULL UNIQUE,
      pre_sequence INTEGER NOT NULL CHECK(pre_sequence>=0),
      pre_digest TEXT NOT NULL CHECK(length(pre_digest)=64),
      first_sequence INTEGER NOT NULL CHECK(first_sequence>0),
      last_sequence INTEGER NOT NULL CHECK(last_sequence>=first_sequence),
      batch_count INTEGER NOT NULL CHECK(batch_count>0),
      ordered_event_digest_set_digest TEXT NOT NULL
        CHECK(length(ordered_event_digest_set_digest)=64),
      final_sequence INTEGER NOT NULL,
      final_digest TEXT NOT NULL CHECK(length(final_digest)=64),
      batch_digest TEXT NOT NULL UNIQUE CHECK(length(batch_digest)=64),
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      UNIQUE(batch_id,scope_id,batch_operation_id,batch_count),
      CHECK(first_sequence=pre_sequence+1),
      CHECK(last_sequence-first_sequence+1=batch_count),
      CHECK(final_sequence=last_sequence),
      FOREIGN KEY(scope_id) REFERENCES live_budget_scopes(scope_id)
    )
    """,
    """
    CREATE TABLE budget_authority_events(
      event_id TEXT PRIMARY KEY,
      scope_id TEXT NOT NULL,
      sequence INTEGER NOT NULL UNIQUE CHECK(sequence>0),
      previous_digest TEXT NOT NULL CHECK(length(previous_digest)=64),
      event_type TEXT NOT NULL CHECK(length(event_type)>0),
      payload_json TEXT NOT NULL CHECK(json_valid(payload_json)),
      event_digest TEXT NOT NULL UNIQUE CHECK(length(event_digest)=64),
      batch_id TEXT NOT NULL,
      batch_operation_id TEXT NOT NULL,
      batch_index INTEGER NOT NULL CHECK(batch_index>=0),
      batch_count INTEGER NOT NULL CHECK(batch_count>0),
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      UNIQUE(batch_id,batch_index),
      UNIQUE(event_id,scope_id),
      CHECK(batch_index<batch_count),
      FOREIGN KEY(scope_id) REFERENCES live_budget_scopes(scope_id),
      FOREIGN KEY(batch_id) REFERENCES budget_authority_event_batches(batch_id),
      FOREIGN KEY(batch_operation_id)
        REFERENCES budget_authority_event_batches(batch_operation_id),
      FOREIGN KEY(batch_id,scope_id,batch_operation_id,batch_count)
        REFERENCES budget_authority_event_batches(
          batch_id,scope_id,batch_operation_id,batch_count
        )
    )
    """,
    """
    CREATE TABLE budget_authority_event_consumptions(
      event_id TEXT NOT NULL,
      projection_kind TEXT NOT NULL CHECK(projection_kind IN (
        'live_budget_scope','reconciliation_episode','run_admission_gate'
      )),
      projection_identity TEXT NOT NULL CHECK(length(projection_identity)>0),
      consumed_at TEXT NOT NULL CHECK(julianday(consumed_at) IS NOT NULL),
      PRIMARY KEY(event_id,projection_kind,projection_identity),
      FOREIGN KEY(event_id) REFERENCES budget_authority_events(event_id)
    )
    """,
    """
    CREATE TABLE run_activations(
      activation_id TEXT PRIMARY KEY,
      creation_request_id TEXT NOT NULL UNIQUE CHECK(length(creation_request_id)>0),
      activation_receipt_id TEXT NOT NULL UNIQUE
        CHECK(length(activation_receipt_id)>0),
      scope_id TEXT NOT NULL,
      run_id TEXT NOT NULL UNIQUE,
      registration_id TEXT NOT NULL UNIQUE,
      run_database_instance_id TEXT NOT NULL,
      canonical_run_database_path_digest TEXT NOT NULL
        CHECK(length(canonical_run_database_path_digest)=64),
      config_digest TEXT NOT NULL CHECK(length(config_digest)=64),
      valid_until TEXT NOT NULL CHECK(julianday(valid_until) IS NOT NULL),
      activated_event_id TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      UNIQUE(activation_id,scope_id),
      FOREIGN KEY(scope_id) REFERENCES live_budget_scopes(scope_id),
      FOREIGN KEY(registration_id)
        REFERENCES run_database_preflight_registrations(registration_id),
      FOREIGN KEY(
        registration_id,scope_id,run_database_instance_id,
        canonical_run_database_path_digest
      ) REFERENCES run_database_preflight_registrations(
        registration_id,scope_id,run_database_instance_id,canonical_path_digest
      ),
      FOREIGN KEY(activated_event_id) REFERENCES budget_authority_events(event_id)
    )
    """,
    """
    CREATE TABLE active_run_slots(
      slot_key INTEGER NOT NULL UNIQUE CHECK(slot_key=1),
      scope_id TEXT PRIMARY KEY,
      activation_id TEXT NOT NULL UNIQUE,
      admission_epoch INTEGER NOT NULL CHECK(admission_epoch>0),
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      FOREIGN KEY(scope_id) REFERENCES live_budget_scopes(scope_id),
      FOREIGN KEY(activation_id) REFERENCES run_activations(activation_id),
      FOREIGN KEY(activation_id,scope_id)
        REFERENCES run_activations(activation_id,scope_id)
    )
    """,
    """
    CREATE TABLE budget_reservations(
      reservation_id TEXT PRIMARY KEY,
      activation_id TEXT NOT NULL,
      canonical_call_key TEXT NOT NULL,
      pricing_version_id TEXT NOT NULL,
      request_hash TEXT NOT NULL CHECK(length(request_hash)=64),
      reserved_cost_upper_bound_microusd INTEGER NOT NULL
        CHECK(reserved_cost_upper_bound_microusd>0),
      admitted_sequence INTEGER NOT NULL CHECK(admitted_sequence>0),
      reservation_event_id TEXT NOT NULL,
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      UNIQUE(reservation_id,activation_id),
      UNIQUE(activation_id,canonical_call_key),
      UNIQUE(activation_id,admitted_sequence),
      FOREIGN KEY(activation_id) REFERENCES run_activations(activation_id),
      FOREIGN KEY(pricing_version_id) REFERENCES pricing_versions(pricing_version_id),
      FOREIGN KEY(reservation_event_id) REFERENCES budget_authority_events(event_id)
    )
    """,
    """
    CREATE TABLE provider_attempts(
      attempt_id TEXT PRIMARY KEY,
      reservation_id TEXT NOT NULL,
      activation_id TEXT NOT NULL,
      attempt_no INTEGER NOT NULL CHECK(attempt_no>0),
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      UNIQUE(reservation_id,attempt_no),
      FOREIGN KEY(reservation_id) REFERENCES budget_reservations(reservation_id),
      FOREIGN KEY(reservation_id,activation_id)
        REFERENCES budget_reservations(reservation_id,activation_id),
      FOREIGN KEY(activation_id) REFERENCES run_activations(activation_id)
    )
    """,
    """
    CREATE TABLE dispatch_authorizations(
      dispatch_authorization_id TEXT PRIMARY KEY,
      attempt_id TEXT NOT NULL,
      claim_owner TEXT NOT NULL CHECK(length(claim_owner)>0),
      claim_epoch INTEGER NOT NULL CHECK(claim_epoch>0),
      lease_not_after TEXT NOT NULL CHECK(julianday(lease_not_after) IS NOT NULL),
      admission_epoch INTEGER NOT NULL CHECK(admission_epoch>0),
      admitted_sequence INTEGER NOT NULL CHECK(admitted_sequence>0),
      state TEXT NOT NULL CHECK(state IN ('claimed','expired','superseded')),
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      UNIQUE(attempt_id,claim_epoch),
      CHECK(julianday(lease_not_after)>julianday(created_at)),
      FOREIGN KEY(attempt_id) REFERENCES provider_attempts(attempt_id)
    )
    """,
    """
    CREATE TABLE dispatch_decisions(
      dispatch_decision_id TEXT PRIMARY KEY,
      attempt_id TEXT NOT NULL UNIQUE,
      decision TEXT NOT NULL CHECK(decision IN ('dispatch_started','no_send')),
      decision_event_id TEXT NOT NULL,
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      FOREIGN KEY(attempt_id) REFERENCES provider_attempts(attempt_id),
      FOREIGN KEY(decision_event_id) REFERENCES budget_authority_events(event_id)
    )
    """,
    """
    CREATE TABLE settlement_decisions(
      settlement_decision_id TEXT PRIMARY KEY,
      attempt_id TEXT NOT NULL UNIQUE,
      outcome TEXT NOT NULL CHECK(outcome IN (
        'within_reservation','shortfall','no_charge','provider_contract_breach'
      )),
      actual_cost_microusd INTEGER NOT NULL CHECK(actual_cost_microusd>=0),
      billing_finality TEXT NOT NULL CHECK(
        billing_finality IN ('billing_terminal','billing_pending')
      ),
      decision_event_id TEXT NOT NULL,
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      FOREIGN KEY(attempt_id) REFERENCES provider_attempts(attempt_id),
      FOREIGN KEY(decision_event_id) REFERENCES budget_authority_events(event_id)
    )
    """,
    """
    CREATE TABLE reconciliation_episodes(
      episode_id TEXT PRIMARY KEY,
      scope_id TEXT NOT NULL,
      status TEXT NOT NULL CHECK(status IN (
        'open','reconciled','budget_integrity_failed'
      )),
      cutoff_digest TEXT NOT NULL CHECK(length(cutoff_digest)=64),
      opened_event_id TEXT NOT NULL,
      result_event_id TEXT,
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      CHECK(
        (status='open' AND result_event_id IS NULL)
        OR (status!='open' AND result_event_id IS NOT NULL)
      ),
      FOREIGN KEY(scope_id) REFERENCES live_budget_scopes(scope_id),
      FOREIGN KEY(opened_event_id) REFERENCES budget_authority_events(event_id),
      FOREIGN KEY(result_event_id) REFERENCES budget_authority_events(event_id)
    )
    """,
    """
    CREATE UNIQUE INDEX idx_reconciliation_one_open_per_scope
    ON reconciliation_episodes(scope_id) WHERE status='open'
    """,
    """
    CREATE TABLE reconciliation_adjustments(
      adjustment_id TEXT PRIMARY KEY,
      episode_id TEXT NOT NULL,
      attempt_id TEXT NOT NULL,
      adjustment_delta_microusd INTEGER NOT NULL
        CHECK(adjustment_delta_microusd>=0),
      evidence_digest TEXT NOT NULL CHECK(length(evidence_digest)=64),
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      UNIQUE(episode_id,attempt_id,evidence_digest),
      FOREIGN KEY(episode_id) REFERENCES reconciliation_episodes(episode_id),
      FOREIGN KEY(attempt_id) REFERENCES provider_attempts(attempt_id)
    )
    """,
    """
    CREATE TABLE run_admission_gates(
      activation_id TEXT PRIMARY KEY,
      state TEXT NOT NULL CHECK(state IN (
        'open','provisional_fenced','reconciliation_fenced','permanently_fenced'
      )),
      admission_epoch INTEGER NOT NULL CHECK(admission_epoch>=0),
      base_admitted_watermark INTEGER NOT NULL CHECK(base_admitted_watermark>=0),
      probe_tail_watermark INTEGER NOT NULL CHECK(probe_tail_watermark>=0),
      effective_admitted_watermark INTEGER NOT NULL
        CHECK(effective_admitted_watermark>=0),
      watermark_frozen INTEGER NOT NULL CHECK(watermark_frozen IN (0,1)),
      dispatch_kill_epoch INTEGER NOT NULL CHECK(dispatch_kill_epoch>=0),
      updated_at TEXT NOT NULL CHECK(julianday(updated_at) IS NOT NULL),
      CHECK(probe_tail_watermark>=base_admitted_watermark),
      CHECK(effective_admitted_watermark>=probe_tail_watermark),
      CHECK(
        (state IN ('open','provisional_fenced') AND watermark_frozen=0)
        OR
        (state IN ('reconciliation_fenced','permanently_fenced')
          AND watermark_frozen=1)
      ),
      FOREIGN KEY(activation_id) REFERENCES run_activations(activation_id)
    )
    """,
    """
    CREATE TABLE run_admission_blockers(
      blocker_id TEXT PRIMARY KEY,
      activation_id TEXT NOT NULL,
      kind TEXT NOT NULL CHECK(length(kind)>0),
      owner TEXT NOT NULL CHECK(owner IN ('authority','run','model','terminal')),
      fence_class TEXT NOT NULL CHECK(
        fence_class IN ('provisional','reconciliation','permanent')
      ),
      status TEXT NOT NULL CHECK(status IN ('open','resolved','superseded','failed')),
      source_digest TEXT NOT NULL CHECK(length(source_digest)=64),
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      UNIQUE(activation_id,kind,source_digest),
      FOREIGN KEY(activation_id) REFERENCES run_activations(activation_id)
    )
    """,
    """
    CREATE TABLE provider_circuits(
      circuit_id TEXT PRIMARY KEY,
      activation_id TEXT NOT NULL,
      provider TEXT NOT NULL CHECK(provider IN ('tikhub','deepseek')),
      operation_or_stage TEXT NOT NULL CHECK(length(operation_or_stage)>0),
      config_version TEXT NOT NULL CHECK(length(config_version)>0),
      state TEXT NOT NULL CHECK(state IN (
        'closed','open','half_open','suspended_action_required',
        'blocked_budget_integrity','superseded_terminal'
      )),
      recovery_generation INTEGER NOT NULL CHECK(recovery_generation>=0),
      next_probe_at TEXT CHECK(
        next_probe_at IS NULL OR julianday(next_probe_at) IS NOT NULL
      ),
      updated_at TEXT NOT NULL CHECK(julianday(updated_at) IS NOT NULL),
      UNIQUE(activation_id,provider,operation_or_stage,config_version),
      FOREIGN KEY(activation_id) REFERENCES run_activations(activation_id)
    )
    """,
    """
    CREATE TABLE circuit_probe_authorizations(
      probe_authorization_id TEXT PRIMARY KEY,
      circuit_id TEXT NOT NULL,
      recovery_generation INTEGER NOT NULL CHECK(recovery_generation>=0),
      canonical_call_key TEXT NOT NULL CHECK(length(canonical_call_key)>0),
      owner TEXT NOT NULL CHECK(length(owner)>0),
      lease_not_after TEXT NOT NULL CHECK(julianday(lease_not_after) IS NOT NULL),
      status TEXT NOT NULL CHECK(status IN (
        'issued','bound','send_committed','expired','revoked'
      )),
      bound_attempt_id TEXT,
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      UNIQUE(circuit_id,recovery_generation),
      CHECK(julianday(lease_not_after)>julianday(created_at)),
      CHECK(
        (status IN ('issued','expired','revoked') AND bound_attempt_id IS NULL)
        OR (status IN ('bound','send_committed') AND bound_attempt_id IS NOT NULL)
      ),
      FOREIGN KEY(circuit_id) REFERENCES provider_circuits(circuit_id),
      FOREIGN KEY(bound_attempt_id) REFERENCES provider_attempts(attempt_id)
    )
    """,
    """
    CREATE TABLE budget_completion_proofs(
      proof_id TEXT PRIMARY KEY,
      scope_id TEXT NOT NULL,
      activation_id TEXT NOT NULL UNIQUE,
      completion_outcome TEXT NOT NULL CHECK(completion_outcome IN (
        'complete_target','complete_exhausted','complete_limited','no_valid_persona'
      )),
      effective_committed_upper_bound_microusd INTEGER NOT NULL CHECK(
        effective_committed_upper_bound_microusd>=0
        AND effective_committed_upper_bound_microusd<=7000000
      ),
      proof_event_id TEXT NOT NULL UNIQUE,
      proof_digest TEXT NOT NULL UNIQUE CHECK(length(proof_digest)=64),
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      UNIQUE(proof_id,activation_id),
      FOREIGN KEY(scope_id) REFERENCES live_budget_scopes(scope_id),
      FOREIGN KEY(activation_id) REFERENCES run_activations(activation_id),
      FOREIGN KEY(proof_event_id) REFERENCES budget_authority_events(event_id)
    )
    """,
    """
    CREATE TABLE run_activation_aborts(
      abort_id TEXT PRIMARY KEY,
      creation_request_id TEXT NOT NULL UNIQUE CHECK(length(creation_request_id)>0),
      activation_id TEXT NOT NULL UNIQUE,
      fence_event_id TEXT NOT NULL UNIQUE,
      abort_event_id TEXT NOT NULL UNIQUE,
      reason_code TEXT NOT NULL CHECK(reason_code='configuration_expired'),
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      FOREIGN KEY(activation_id) REFERENCES run_activations(activation_id),
      FOREIGN KEY(fence_event_id) REFERENCES budget_authority_events(event_id),
      FOREIGN KEY(abort_event_id) REFERENCES budget_authority_events(event_id)
    )
    """,
    """
    CREATE TABLE run_release_projections(
      release_id TEXT PRIMARY KEY,
      activation_id TEXT NOT NULL UNIQUE,
      proof_id TEXT UNIQUE,
      release_event_id TEXT NOT NULL UNIQUE,
      terminal_proof_kind TEXT NOT NULL DEFAULT 'budget_completion_proof'
        CHECK(terminal_proof_kind IN (
          'budget_completion_proof','budget_integrity_failed'
        )),
      terminal_proof_identity TEXT,
      created_at TEXT NOT NULL CHECK(julianday(created_at) IS NOT NULL),
      CHECK(
        (terminal_proof_kind='budget_completion_proof'
          AND proof_id IS NOT NULL
          AND terminal_proof_identity=proof_id)
        OR
        (terminal_proof_kind='budget_integrity_failed'
          AND proof_id IS NULL
          AND terminal_proof_identity IS NOT NULL)
      ),
      FOREIGN KEY(activation_id) REFERENCES run_activations(activation_id),
      FOREIGN KEY(proof_id) REFERENCES budget_completion_proofs(proof_id),
      FOREIGN KEY(proof_id,activation_id)
        REFERENCES budget_completion_proofs(proof_id,activation_id),
      FOREIGN KEY(release_event_id) REFERENCES budget_authority_events(event_id)
    )
    """,
)


_IMMUTABLE_AUTHORITY_TABLES = (
    "budget_authority_metadata",
    "pricing_versions",
    "pricing_operation_registrations",
    "run_database_preflight_registrations",
    "run_database_preflight_proofs",
    "budget_authority_event_batches",
    "budget_authority_events",
    "budget_authority_event_consumptions",
    "run_activations",
    "budget_reservations",
    "provider_attempts",
    "dispatch_decisions",
    "settlement_decisions",
    "reconciliation_adjustments",
    "budget_completion_proofs",
    "run_activation_aborts",
    "run_release_projections",
)

_DELETE_PROTECTED_AUTHORITY_TABLES = _IMMUTABLE_AUTHORITY_TABLES + (
    "live_budget_scopes",
    "reconciliation_episodes",
    "dispatch_authorizations",
    "run_admission_gates",
    "run_admission_blockers",
    "provider_circuits",
    "circuit_probe_authorizations",
)

_STABLE_IDENTITY_PREDICATES = {
    "budget_authority_metadata": (
        "existing.authority_schema_version=NEW.authority_schema_version"
    ),
    "live_budget_scopes": "existing.scope_id=NEW.scope_id",
    "pricing_versions": "existing.pricing_version_id=NEW.pricing_version_id",
    "pricing_operation_registrations": (
        "existing.pricing_version_id=NEW.pricing_version_id "
        "AND existing.operation=NEW.operation"
    ),
    "run_database_preflight_registrations": (
        "existing.registration_id=NEW.registration_id"
    ),
    "run_database_preflight_proofs": (
        "existing.registration_id=NEW.registration_id"
    ),
    "budget_authority_event_batches": "existing.batch_id=NEW.batch_id",
    "budget_authority_events": "existing.event_id=NEW.event_id",
    "budget_authority_event_consumptions": (
        "existing.event_id=NEW.event_id "
        "AND existing.projection_kind=NEW.projection_kind "
        "AND existing.projection_identity=NEW.projection_identity"
    ),
    "run_activations": "existing.activation_id=NEW.activation_id",
    "active_run_slots": "existing.scope_id=NEW.scope_id",
    "budget_reservations": "existing.reservation_id=NEW.reservation_id",
    "provider_attempts": "existing.attempt_id=NEW.attempt_id",
    "dispatch_authorizations": (
        "existing.dispatch_authorization_id=NEW.dispatch_authorization_id"
    ),
    "dispatch_decisions": (
        "existing.dispatch_decision_id=NEW.dispatch_decision_id"
    ),
    "settlement_decisions": (
        "existing.settlement_decision_id=NEW.settlement_decision_id"
    ),
    "reconciliation_episodes": "existing.episode_id=NEW.episode_id",
    "reconciliation_adjustments": "existing.adjustment_id=NEW.adjustment_id",
    "run_admission_gates": "existing.activation_id=NEW.activation_id",
    "run_admission_blockers": "existing.blocker_id=NEW.blocker_id",
    "provider_circuits": "existing.circuit_id=NEW.circuit_id",
    "circuit_probe_authorizations": (
        "existing.probe_authorization_id=NEW.probe_authorization_id"
    ),
    "budget_completion_proofs": "existing.proof_id=NEW.proof_id",
    "run_activation_aborts": "existing.abort_id=NEW.abort_id",
    "run_release_projections": "existing.release_id=NEW.release_id",
}

_ALTERNATE_IDENTITY_PREDICATES = {
    "budget_authority_metadata": {
        "database_instance_id": (
            "existing.database_instance_id=NEW.database_instance_id"
        ),
        "canonical_database_path": (
            "existing.canonical_database_path=NEW.canonical_database_path"
        ),
    },
    "live_budget_scopes": {
        "database_instance_id": (
            "existing.database_instance_id=NEW.database_instance_id"
        ),
    },
    "run_database_preflight_proofs": {
        "preflight_proof_digest": (
            "existing.preflight_proof_digest=NEW.preflight_proof_digest"
        ),
    },
    "budget_authority_event_batches": {
        "batch_operation_id": (
            "existing.batch_operation_id=NEW.batch_operation_id"
        ),
        "batch_digest": "existing.batch_digest=NEW.batch_digest",
    },
    "budget_authority_events": {
        "sequence": "existing.sequence=NEW.sequence",
        "event_digest": "existing.event_digest=NEW.event_digest",
        "batch_id_batch_index": (
            "existing.batch_id=NEW.batch_id "
            "AND existing.batch_index=NEW.batch_index"
        ),
    },
    "run_activations": {
        "creation_request_id": (
            "existing.creation_request_id=NEW.creation_request_id"
        ),
        "activation_receipt_id": (
            "existing.activation_receipt_id=NEW.activation_receipt_id"
        ),
        "run_id": "existing.run_id=NEW.run_id",
        "registration_id": "existing.registration_id=NEW.registration_id",
        "activated_event_id": (
            "existing.activated_event_id=NEW.activated_event_id"
        ),
    },
    "active_run_slots": {
        "slot_key": "existing.slot_key=NEW.slot_key",
        "activation_id": "existing.activation_id=NEW.activation_id",
    },
    "budget_reservations": {
        "activation_id_canonical_call_key": (
            "existing.activation_id=NEW.activation_id "
            "AND existing.canonical_call_key=NEW.canonical_call_key"
        ),
        "activation_id_admitted_sequence": (
            "existing.activation_id=NEW.activation_id "
            "AND existing.admitted_sequence=NEW.admitted_sequence"
        ),
    },
    "provider_attempts": {
        "reservation_id_attempt_no": (
            "existing.reservation_id=NEW.reservation_id "
            "AND existing.attempt_no=NEW.attempt_no"
        ),
    },
    "dispatch_authorizations": {
        "attempt_id_claim_epoch": (
            "existing.attempt_id=NEW.attempt_id "
            "AND existing.claim_epoch=NEW.claim_epoch"
        ),
    },
    "dispatch_decisions": {
        "attempt_id": "existing.attempt_id=NEW.attempt_id",
    },
    "settlement_decisions": {
        "attempt_id": "existing.attempt_id=NEW.attempt_id",
    },
    "reconciliation_episodes": {
        "open_scope": (
            "NEW.status='open' AND existing.status='open' "
            "AND existing.scope_id=NEW.scope_id"
        ),
    },
    "reconciliation_adjustments": {
        "episode_id_attempt_id_evidence_digest": (
            "existing.episode_id=NEW.episode_id "
            "AND existing.attempt_id=NEW.attempt_id "
            "AND existing.evidence_digest=NEW.evidence_digest"
        ),
    },
    "run_admission_blockers": {
        "activation_id_kind_source_digest": (
            "existing.activation_id=NEW.activation_id "
            "AND existing.kind=NEW.kind "
            "AND existing.source_digest=NEW.source_digest"
        ),
    },
    "provider_circuits": {
        "activation_id_provider_operation_or_stage_config_version": (
            "existing.activation_id=NEW.activation_id "
            "AND existing.provider=NEW.provider "
            "AND existing.operation_or_stage=NEW.operation_or_stage "
            "AND existing.config_version=NEW.config_version"
        ),
    },
    "circuit_probe_authorizations": {
        "circuit_id_recovery_generation": (
            "existing.circuit_id=NEW.circuit_id "
            "AND existing.recovery_generation=NEW.recovery_generation"
        ),
    },
    "budget_completion_proofs": {
        "activation_id": "existing.activation_id=NEW.activation_id",
        "proof_event_id": "existing.proof_event_id=NEW.proof_event_id",
        "proof_digest": "existing.proof_digest=NEW.proof_digest",
    },
    "run_activation_aborts": {
        "creation_request_id": (
            "existing.creation_request_id=NEW.creation_request_id"
        ),
        "activation_id": "existing.activation_id=NEW.activation_id",
        "fence_event_id": "existing.fence_event_id=NEW.fence_event_id",
        "abort_event_id": "existing.abort_event_id=NEW.abort_event_id",
    },
    "run_release_projections": {
        "activation_id": "existing.activation_id=NEW.activation_id",
        "proof_id": (
            "NEW.proof_id IS NOT NULL AND existing.proof_id=NEW.proof_id"
        ),
        "release_event_id": (
            "existing.release_event_id=NEW.release_event_id"
        ),
    },
}

_MIGRATION_001 += tuple(
    f"""
    CREATE TRIGGER {table}_no_update
    BEFORE UPDATE ON {table}
    BEGIN
      SELECT RAISE(ABORT,'{table} is append only');
    END
    """
    for table in _IMMUTABLE_AUTHORITY_TABLES
) + tuple(
    f"""
    CREATE TRIGGER {table}_no_delete
    BEFORE DELETE ON {table}
    BEGIN
      SELECT RAISE(ABORT,'{table} is append only');
    END
    """
    for table in _DELETE_PROTECTED_AUTHORITY_TABLES
) + tuple(
    f"""
    CREATE TRIGGER {table}_no_identity_reinsert
    BEFORE INSERT ON {table}
    WHEN EXISTS (
      SELECT 1 FROM {table} AS existing WHERE {predicate}
    )
    BEGIN
      SELECT RAISE(ABORT,'{table} identity already exists');
    END
    """
    for table, predicate in _STABLE_IDENTITY_PREDICATES.items()
) + tuple(
    f"""
    CREATE TRIGGER {table}_no_{identity_name}_replace
    BEFORE INSERT ON {table}
    WHEN EXISTS (
      SELECT 1 FROM {table} AS existing WHERE {predicate}
    )
    BEGIN
      SELECT RAISE(ABORT,'{table} logical identity already exists');
    END
    """
    for table, identities in _ALTERNATE_IDENTITY_PREDICATES.items()
    for identity_name, predicate in identities.items()
) + (
    """
    CREATE VIEW complete_budget_authority_events AS
    SELECT event.*
    FROM budget_authority_events AS event
    JOIN budget_authority_event_batches AS batch
      ON batch.batch_id=event.batch_id
     AND batch.scope_id=event.scope_id
     AND batch.batch_operation_id=event.batch_operation_id
     AND batch.batch_count=event.batch_count
    WHERE (
      SELECT COUNT(*)
      FROM budget_authority_events AS member
      WHERE member.batch_id=batch.batch_id
    )=batch.batch_count
      AND NOT EXISTS (
        SELECT 1
        FROM budget_authority_events AS member
        LEFT JOIN budget_authority_events AS predecessor
          ON predecessor.batch_id=member.batch_id
         AND predecessor.batch_index=member.batch_index-1
        WHERE member.batch_id=batch.batch_id
          AND (
            member.scope_id<>batch.scope_id
            OR member.batch_operation_id<>batch.batch_operation_id
            OR member.batch_count<>batch.batch_count
            OR member.sequence<>batch.first_sequence+member.batch_index
            OR (
              member.batch_index=0
              AND member.previous_digest<>batch.pre_digest
            )
            OR (
              member.batch_index>0
              AND (
                predecessor.event_id IS NULL
                OR predecessor.sequence<>member.sequence-1
                OR predecessor.event_digest<>member.previous_digest
              )
            )
          )
      )
      AND EXISTS (
        SELECT 1
        FROM budget_authority_events AS first_event
        WHERE first_event.batch_id=batch.batch_id
          AND first_event.batch_index=0
          AND first_event.sequence=batch.first_sequence
          AND first_event.previous_digest=batch.pre_digest
      )
      AND EXISTS (
        SELECT 1
        FROM budget_authority_events AS final_event
        WHERE final_event.batch_id=batch.batch_id
          AND final_event.batch_index=batch.batch_count-1
          AND final_event.sequence=batch.final_sequence
          AND final_event.sequence=batch.last_sequence
          AND final_event.event_digest=batch.final_digest
      )
    """,
    """
    CREATE VIEW current_complete_budget_authority_events AS
    SELECT event.*
    FROM complete_budget_authority_events AS event
    JOIN budget_authority_event_batches AS batch
      ON batch.batch_id=event.batch_id
    WHERE batch.final_sequence=(
      SELECT MAX(candidate.final_sequence)
      FROM budget_authority_event_batches AS candidate
    )
    """,
    """
    CREATE TRIGGER budget_authority_event_batches_append_guard
    BEFORE INSERT ON budget_authority_event_batches
    WHEN NOT (
      (
        NOT EXISTS (SELECT 1 FROM budget_authority_event_batches)
        AND NOT EXISTS (SELECT 1 FROM budget_authority_events)
        AND NEW.pre_sequence=0
      )
      OR
      (
        EXISTS (SELECT 1 FROM budget_authority_event_batches)
        AND NOT EXISTS (
          SELECT 1
          FROM budget_authority_event_batches AS existing_batch
          WHERE (
            SELECT COUNT(*)
            FROM complete_budget_authority_events AS complete_event
            WHERE complete_event.batch_id=existing_batch.batch_id
          )<>existing_batch.batch_count
        )
        AND NEW.pre_sequence=(
          SELECT sequence
          FROM budget_authority_events
          ORDER BY sequence DESC
          LIMIT 1
        )
        AND NEW.pre_digest=(
          SELECT event_digest
          FROM budget_authority_events
          ORDER BY sequence DESC
          LIMIT 1
        )
      )
    )
    BEGIN
      SELECT RAISE(ABORT,'event batch does not append to complete global tail');
    END
    """,
    """
    CREATE TRIGGER budget_authority_events_batch_chain_guard
    BEFORE INSERT ON budget_authority_events
    WHEN NOT EXISTS (
      SELECT 1
      FROM budget_authority_event_batches AS batch
      WHERE batch.batch_id=NEW.batch_id
        AND batch.scope_id=NEW.scope_id
        AND batch.batch_operation_id=NEW.batch_operation_id
        AND batch.batch_count=NEW.batch_count
        AND NEW.sequence=batch.first_sequence+NEW.batch_index
        AND (
          (NEW.batch_index=0 AND NEW.previous_digest=batch.pre_digest)
          OR
          (NEW.batch_index>0 AND EXISTS (
            SELECT 1
            FROM budget_authority_events AS previous_event
            WHERE previous_event.batch_id=NEW.batch_id
              AND previous_event.batch_index=NEW.batch_index-1
              AND previous_event.sequence=NEW.sequence-1
              AND previous_event.event_digest=NEW.previous_digest
          ))
        )
        AND (
          NEW.batch_index<NEW.batch_count-1
          OR NEW.event_digest=batch.final_digest
        )
    )
    BEGIN
      SELECT RAISE(ABORT,'event does not match declared batch chain');
    END
    """,
    """
    CREATE TRIGGER active_run_slots_release_guard
    BEFORE DELETE ON active_run_slots
    WHEN NOT EXISTS (
      SELECT 1 FROM run_release_projections AS release
      WHERE release.activation_id=OLD.activation_id
    ) AND NOT EXISTS (
      SELECT 1
      FROM run_activation_aborts AS abort
      JOIN run_activations AS activation
        ON activation.activation_id=abort.activation_id
       AND activation.creation_request_id=abort.creation_request_id
      JOIN run_admission_gates AS gate
        ON gate.activation_id=abort.activation_id
      JOIN complete_budget_authority_events AS fence_event
        ON fence_event.event_id=abort.fence_event_id
       AND fence_event.scope_id=activation.scope_id
      JOIN budget_authority_event_consumptions AS consumption
        ON consumption.event_id=fence_event.event_id
       AND consumption.projection_kind='run_admission_gate'
       AND consumption.projection_identity=abort.activation_id
      WHERE abort.activation_id=OLD.activation_id
        AND gate.state='permanently_fenced'
        AND gate.watermark_frozen=1
        AND json_extract(fence_event.payload_json,'$.state')=gate.state
        AND json_extract(fence_event.payload_json,'$.admission_epoch')=
            gate.admission_epoch
        AND json_extract(fence_event.payload_json,'$.base_admitted_watermark')=
            gate.base_admitted_watermark
        AND json_extract(fence_event.payload_json,'$.probe_tail_watermark')=
            gate.probe_tail_watermark
        AND json_extract(fence_event.payload_json,'$.effective_admitted_watermark')=
            gate.effective_admitted_watermark
        AND json_extract(fence_event.payload_json,'$.watermark_frozen')=1
        AND json_extract(fence_event.payload_json,'$.dispatch_kill_epoch')=
            gate.dispatch_kill_epoch
    )
    BEGIN
      SELECT RAISE(ABORT,'active run slot has no matching release');
    END
    """,
    """
    CREATE TRIGGER active_run_slots_no_update
    BEFORE UPDATE ON active_run_slots
    BEGIN
      SELECT RAISE(ABORT,'active run slot is immutable until release');
    END
    """,
    """
    CREATE TRIGGER dispatch_authorizations_legal_state_update
    BEFORE UPDATE ON dispatch_authorizations
    WHEN NOT (
      NEW.dispatch_authorization_id=OLD.dispatch_authorization_id
      AND NEW.attempt_id=OLD.attempt_id
      AND NEW.claim_owner=OLD.claim_owner
      AND NEW.claim_epoch=OLD.claim_epoch
      AND NEW.lease_not_after=OLD.lease_not_after
      AND NEW.admission_epoch=OLD.admission_epoch
      AND NEW.admitted_sequence=OLD.admitted_sequence
      AND NEW.created_at=OLD.created_at
      AND OLD.state='claimed'
      AND NEW.state IN ('expired','superseded')
    )
    BEGIN
      SELECT RAISE(ABORT,'illegal dispatch authorization transition');
    END
    """,
    """
    CREATE TRIGGER run_admission_gates_legal_state_update
    BEFORE UPDATE ON run_admission_gates
    WHEN NOT (
      NEW.activation_id=OLD.activation_id
      AND NEW.admission_epoch>=OLD.admission_epoch
      AND NEW.base_admitted_watermark>=OLD.base_admitted_watermark
      AND NEW.probe_tail_watermark>=OLD.probe_tail_watermark
      AND NEW.effective_admitted_watermark>=OLD.effective_admitted_watermark
      AND NEW.dispatch_kill_epoch>=OLD.dispatch_kill_epoch
      AND julianday(NEW.updated_at)>=julianday(OLD.updated_at)
      AND (
        OLD.watermark_frozen=0
        OR (
          NEW.base_admitted_watermark=OLD.base_admitted_watermark
          AND NEW.probe_tail_watermark=OLD.probe_tail_watermark
          AND NEW.effective_admitted_watermark=OLD.effective_admitted_watermark
        )
      )
      AND (
        NEW.state=OLD.state
        OR (OLD.state='open' AND NEW.state IN (
          'provisional_fenced','reconciliation_fenced','permanently_fenced'
        ))
        OR (OLD.state='provisional_fenced' AND NEW.state IN (
          'open','reconciliation_fenced','permanently_fenced'
        ))
        OR (OLD.state='reconciliation_fenced' AND NEW.state IN (
          'open','permanently_fenced'
        ))
      )
      AND (
        NOT (OLD.watermark_frozen=1 AND NEW.watermark_frozen=0)
        OR (NEW.state='open' AND NEW.admission_epoch>OLD.admission_epoch)
      )
      AND (
        NOT (NEW.state<>OLD.state AND NEW.state<>'open')
        OR NEW.dispatch_kill_epoch>OLD.dispatch_kill_epoch
      )
      AND (
        NOT (OLD.state='open' AND NEW.state='permanently_fenced')
        OR NEW.admission_epoch>OLD.admission_epoch
      )
      AND (
        NOT (OLD.state<>'open' AND NEW.state='open')
        OR NEW.admission_epoch>OLD.admission_epoch
      )
      AND (
        NEW.state<>OLD.state
        OR NEW.admission_epoch<>OLD.admission_epoch
        OR NEW.base_admitted_watermark<>OLD.base_admitted_watermark
        OR NEW.probe_tail_watermark<>OLD.probe_tail_watermark
        OR NEW.effective_admitted_watermark<>OLD.effective_admitted_watermark
        OR NEW.watermark_frozen<>OLD.watermark_frozen
        OR NEW.dispatch_kill_epoch<>OLD.dispatch_kill_epoch
        OR NEW.updated_at<>OLD.updated_at
      )
    )
    BEGIN
      SELECT RAISE(ABORT,'illegal run admission gate transition');
    END
    """,
    """
    CREATE TRIGGER run_admission_gates_fence_event_guard
    BEFORE UPDATE ON run_admission_gates
    WHEN NEW.state<>OLD.state AND NEW.state<>'open' AND (
      SELECT COUNT(*)
      FROM current_complete_budget_authority_events AS event
      JOIN run_activations AS activation
        ON activation.activation_id=NEW.activation_id
      WHERE event.scope_id=activation.scope_id
        AND event.event_type='run_fenced'
        AND json_extract(event.payload_json,'$.activation_id')=NEW.activation_id
        AND json_extract(event.payload_json,'$.state')=NEW.state
        AND json_extract(event.payload_json,'$.admission_epoch')=
            NEW.admission_epoch
        AND json_extract(event.payload_json,'$.base_admitted_watermark')=
            NEW.base_admitted_watermark
        AND json_extract(event.payload_json,'$.probe_tail_watermark')=
            NEW.probe_tail_watermark
        AND json_extract(event.payload_json,'$.effective_admitted_watermark')=
            NEW.effective_admitted_watermark
        AND json_extract(event.payload_json,'$.watermark_frozen')=
            NEW.watermark_frozen
        AND json_extract(event.payload_json,'$.dispatch_kill_epoch')=
            NEW.dispatch_kill_epoch
        AND NOT EXISTS (
          SELECT 1
          FROM budget_authority_event_consumptions AS consumption
          WHERE consumption.event_id=event.event_id
            AND consumption.projection_kind='run_admission_gate'
            AND consumption.projection_identity=NEW.activation_id
        )
    )<>1
    BEGIN
      SELECT RAISE(ABORT,'run admission gate fence lacks unique canonical event');
    END
    """,
    """
    CREATE TRIGGER run_admission_gates_consume_fence_event
    AFTER UPDATE ON run_admission_gates
    WHEN NEW.state<>OLD.state AND NEW.state<>'open'
    BEGIN
      INSERT INTO budget_authority_event_consumptions(
        event_id,projection_kind,projection_identity,consumed_at
      )
      SELECT event.event_id,'run_admission_gate',NEW.activation_id,
             strftime('%Y-%m-%dT%H:%M:%fZ','now')
      FROM current_complete_budget_authority_events AS event
      JOIN run_activations AS activation
        ON activation.activation_id=NEW.activation_id
      WHERE event.scope_id=activation.scope_id
        AND event.event_type='run_fenced'
        AND json_extract(event.payload_json,'$.activation_id')=NEW.activation_id
        AND json_extract(event.payload_json,'$.state')=NEW.state
        AND json_extract(event.payload_json,'$.admission_epoch')=
            NEW.admission_epoch
        AND json_extract(event.payload_json,'$.base_admitted_watermark')=
            NEW.base_admitted_watermark
        AND json_extract(event.payload_json,'$.probe_tail_watermark')=
            NEW.probe_tail_watermark
        AND json_extract(event.payload_json,'$.effective_admitted_watermark')=
            NEW.effective_admitted_watermark
        AND json_extract(event.payload_json,'$.watermark_frozen')=
            NEW.watermark_frozen
        AND json_extract(event.payload_json,'$.dispatch_kill_epoch')=
            NEW.dispatch_kill_epoch
        AND NOT EXISTS (
          SELECT 1
          FROM budget_authority_event_consumptions AS consumption
          WHERE consumption.event_id=event.event_id
            AND consumption.projection_kind='run_admission_gate'
            AND consumption.projection_identity=NEW.activation_id
        );
    END
    """,
    """
    CREATE TRIGGER run_admission_gates_reopen_event_guard
    BEFORE UPDATE ON run_admission_gates
    WHEN OLD.state<>'open' AND NEW.state='open' AND (
      SELECT COUNT(*)
      FROM current_complete_budget_authority_events AS event
      JOIN run_activations AS activation
        ON activation.activation_id=NEW.activation_id
      WHERE event.scope_id=activation.scope_id
        AND event.event_type='run_reopened'
        AND json_extract(event.payload_json,'$.activation_id')=NEW.activation_id
        AND json_extract(event.payload_json,'$.state')=NEW.state
        AND json_extract(event.payload_json,'$.admission_epoch')=
            NEW.admission_epoch
        AND json_extract(event.payload_json,'$.base_admitted_watermark')=
            NEW.base_admitted_watermark
        AND json_extract(event.payload_json,'$.probe_tail_watermark')=
            NEW.probe_tail_watermark
        AND json_extract(event.payload_json,'$.effective_admitted_watermark')=
            NEW.effective_admitted_watermark
        AND json_extract(event.payload_json,'$.watermark_frozen')=
            NEW.watermark_frozen
        AND json_extract(event.payload_json,'$.dispatch_kill_epoch')=
            NEW.dispatch_kill_epoch
        AND NOT EXISTS (
          SELECT 1
          FROM budget_authority_event_consumptions AS consumption
          WHERE consumption.event_id=event.event_id
            AND consumption.projection_kind='run_admission_gate'
            AND consumption.projection_identity=NEW.activation_id
        )
    )<>1
    BEGIN
      SELECT RAISE(ABORT,'run admission gate reopen lacks canonical event');
    END
    """,
    """
    CREATE TRIGGER run_admission_gates_consume_reopen_event
    AFTER UPDATE ON run_admission_gates
    WHEN OLD.state<>'open' AND NEW.state='open'
    BEGIN
      INSERT INTO budget_authority_event_consumptions(
        event_id,projection_kind,projection_identity,consumed_at
      )
      SELECT event.event_id,'run_admission_gate',NEW.activation_id,
             strftime('%Y-%m-%dT%H:%M:%fZ','now')
      FROM current_complete_budget_authority_events AS event
      JOIN run_activations AS activation
        ON activation.activation_id=NEW.activation_id
      WHERE event.scope_id=activation.scope_id
        AND event.event_type='run_reopened'
        AND json_extract(event.payload_json,'$.activation_id')=NEW.activation_id
        AND json_extract(event.payload_json,'$.state')=NEW.state
        AND json_extract(event.payload_json,'$.admission_epoch')=
            NEW.admission_epoch
        AND json_extract(event.payload_json,'$.base_admitted_watermark')=
            NEW.base_admitted_watermark
        AND json_extract(event.payload_json,'$.probe_tail_watermark')=
            NEW.probe_tail_watermark
        AND json_extract(event.payload_json,'$.effective_admitted_watermark')=
            NEW.effective_admitted_watermark
        AND json_extract(event.payload_json,'$.watermark_frozen')=
            NEW.watermark_frozen
        AND json_extract(event.payload_json,'$.dispatch_kill_epoch')=
            NEW.dispatch_kill_epoch
        AND NOT EXISTS (
          SELECT 1
          FROM budget_authority_event_consumptions AS consumption
          WHERE consumption.event_id=event.event_id
            AND consumption.projection_kind='run_admission_gate'
            AND consumption.projection_identity=NEW.activation_id
        )
      ORDER BY event.sequence DESC
      LIMIT 1;
    END
    """,
    """
    CREATE TRIGGER run_admission_blockers_legal_state_update
    BEFORE UPDATE ON run_admission_blockers
    WHEN NOT (
      NEW.blocker_id=OLD.blocker_id
      AND NEW.activation_id=OLD.activation_id
      AND NEW.kind=OLD.kind
      AND NEW.owner=OLD.owner
      AND NEW.fence_class=OLD.fence_class
      AND NEW.source_digest=OLD.source_digest
      AND NEW.created_at=OLD.created_at
      AND OLD.status='open'
      AND NEW.status IN ('resolved','superseded','failed')
    )
    BEGIN
      SELECT RAISE(ABORT,'illegal run admission blocker transition');
    END
    """,
    """
    CREATE TRIGGER provider_circuits_legal_state_update
    BEFORE UPDATE ON provider_circuits
    WHEN NOT (
      NEW.circuit_id=OLD.circuit_id
      AND NEW.activation_id=OLD.activation_id
      AND NEW.provider=OLD.provider
      AND NEW.operation_or_stage=OLD.operation_or_stage
      AND NEW.config_version=OLD.config_version
      AND (
        (
          OLD.state='open'
          AND NEW.state='half_open'
          AND NEW.recovery_generation=OLD.recovery_generation+1
        )
        OR (
          NOT (OLD.state='open' AND NEW.state='half_open')
          AND NEW.recovery_generation=OLD.recovery_generation
        )
        OR (
          OLD.state IN ('suspended_action_required','blocked_budget_integrity')
          AND NEW.state='open'
          AND NEW.recovery_generation=OLD.recovery_generation+1
        )
      )
      AND julianday(NEW.updated_at)>=julianday(OLD.updated_at)
      AND (
        (OLD.state='closed' AND NEW.state IN (
          'closed','open','suspended_action_required',
          'blocked_budget_integrity','superseded_terminal'
        ))
        OR (OLD.state='open' AND NEW.state IN (
          'open','half_open','suspended_action_required',
          'blocked_budget_integrity','superseded_terminal'
        ))
        OR (OLD.state='half_open' AND NEW.state IN (
          'half_open','closed','open','suspended_action_required',
          'blocked_budget_integrity','superseded_terminal'
        ))
        OR (OLD.state IN ('suspended_action_required','blocked_budget_integrity')
            AND NEW.state=OLD.state)
        OR (OLD.state IN ('suspended_action_required','blocked_budget_integrity')
            AND NEW.state='open'
            AND NEW.recovery_generation>OLD.recovery_generation)
        OR (OLD.state IN ('suspended_action_required','blocked_budget_integrity')
            AND NEW.state='superseded_terminal')
      )
      AND (
        NEW.state<>OLD.state
        OR NEW.recovery_generation<>OLD.recovery_generation
        OR NEW.next_probe_at IS NOT OLD.next_probe_at
        OR NEW.updated_at<>OLD.updated_at
      )
    )
    BEGIN
      SELECT RAISE(ABORT,'illegal provider circuit transition');
    END
    """,
    """
    CREATE TRIGGER circuit_probe_authorizations_legal_state_update
    BEFORE UPDATE ON circuit_probe_authorizations
    WHEN NOT (
      NEW.probe_authorization_id=OLD.probe_authorization_id
      AND NEW.circuit_id=OLD.circuit_id
      AND NEW.recovery_generation=OLD.recovery_generation
      AND NEW.canonical_call_key=OLD.canonical_call_key
      AND NEW.owner=OLD.owner
      AND NEW.lease_not_after=OLD.lease_not_after
      AND NEW.created_at=OLD.created_at
      AND (
        (OLD.status='issued' AND NEW.status IN ('expired','revoked'))
        OR (
          OLD.status='issued' AND NEW.status='bound'
          AND EXISTS (
            SELECT 1
            FROM provider_circuits AS circuit
            JOIN provider_attempts AS attempt
              ON attempt.attempt_id=NEW.bound_attempt_id
            JOIN budget_reservations AS reservation
              ON reservation.reservation_id=attempt.reservation_id
            WHERE circuit.circuit_id=NEW.circuit_id
              AND circuit.state='half_open'
              AND circuit.recovery_generation=NEW.recovery_generation
              AND attempt.activation_id=circuit.activation_id
              AND reservation.activation_id=circuit.activation_id
              AND reservation.canonical_call_key=NEW.canonical_call_key
          )
        )
        OR (
          OLD.status='bound' AND NEW.status='send_committed'
          AND NEW.bound_attempt_id=OLD.bound_attempt_id
          AND EXISTS (
            SELECT 1
            FROM provider_circuits AS circuit
            JOIN provider_attempts AS attempt
              ON attempt.attempt_id=NEW.bound_attempt_id
            JOIN budget_reservations AS reservation
              ON reservation.reservation_id=attempt.reservation_id
            WHERE circuit.circuit_id=NEW.circuit_id
              AND circuit.state='half_open'
              AND circuit.recovery_generation=NEW.recovery_generation
              AND attempt.activation_id=circuit.activation_id
              AND reservation.activation_id=circuit.activation_id
              AND reservation.canonical_call_key=NEW.canonical_call_key
          )
        )
        OR (OLD.status='bound' AND NEW.status IN ('expired','revoked'))
      )
    )
    BEGIN
      SELECT RAISE(ABORT,'illegal circuit probe authorization transition');
    END
    """,
    """
    CREATE TRIGGER circuit_probe_authorizations_issue_guard
    BEFORE INSERT ON circuit_probe_authorizations
    WHEN NOT (
      NEW.status='issued'
      AND NEW.bound_attempt_id IS NULL
      AND EXISTS (
        SELECT 1
        FROM provider_circuits AS circuit
        WHERE circuit.circuit_id=NEW.circuit_id
          AND circuit.state='half_open'
          AND circuit.recovery_generation=NEW.recovery_generation
      )
    )
    BEGIN
      SELECT RAISE(ABORT,'probe authorization issuance mismatch');
    END
    """,
    """
    CREATE TRIGGER live_budget_scopes_legal_state_update
    BEFORE UPDATE ON live_budget_scopes
    WHEN NOT (
      NEW.scope_id=OLD.scope_id
      AND NEW.database_instance_id=OLD.database_instance_id
      AND NEW.hard_tikhub_cost_microusd=OLD.hard_tikhub_cost_microusd
      AND NEW.currency=OLD.currency
      AND NEW.provider_spend_guard_mode=OLD.provider_spend_guard_mode
      AND NEW.created_at=OLD.created_at
      AND (
        NEW.scope_lifecycle=OLD.scope_lifecycle
        OR (OLD.scope_lifecycle='open'
            AND NEW.scope_lifecycle='permanently_closed')
      )
      AND (
        NEW.scope_integrity=OLD.scope_integrity
        OR (OLD.scope_integrity='verified'
            AND NEW.scope_integrity IN ('reconciliation_required','failed'))
        OR (OLD.scope_integrity='reconciliation_required'
            AND NEW.scope_integrity IN ('verified','failed'))
      )
      AND (
        (
          NEW.scope_lifecycle=OLD.scope_lifecycle
          AND NEW.scope_integrity<>OLD.scope_integrity
        )
        OR (
          NEW.scope_integrity=OLD.scope_integrity
          AND NEW.scope_lifecycle<>OLD.scope_lifecycle
        )
        OR (
          NEW.scope_integrity='failed'
          AND NEW.scope_lifecycle='permanently_closed'
        )
      )
    )
    BEGIN
      SELECT RAISE(ABORT,'illegal live budget scope transition');
    END
    """,
    """
    CREATE TRIGGER live_budget_scopes_canonical_event_guard
    BEFORE UPDATE ON live_budget_scopes
    WHEN (
      SELECT COUNT(*)
      FROM current_complete_budget_authority_events AS event
      WHERE event.scope_id=NEW.scope_id
        AND event.event_type=CASE
          WHEN NEW.scope_integrity='failed' THEN 'budget_integrity_failed'
          WHEN NEW.scope_lifecycle='permanently_closed'
            THEN 'scope_permanently_closed'
          WHEN NEW.scope_integrity='reconciliation_required'
            THEN 'reconciliation_required'
          ELSE 'budget_reconciled'
        END
        AND json_extract(event.payload_json,'$.scope_id')=NEW.scope_id
        AND json_extract(event.payload_json,'$.scope_integrity')=NEW.scope_integrity
        AND json_extract(event.payload_json,'$.scope_lifecycle')=NEW.scope_lifecycle
        AND NOT EXISTS (
          SELECT 1
          FROM budget_authority_event_consumptions AS consumption
          WHERE consumption.event_id=event.event_id
            AND consumption.projection_kind='live_budget_scope'
            AND consumption.projection_identity=NEW.scope_id
        )
    )<>1
    BEGIN
      SELECT RAISE(ABORT,'scope transition lacks canonical event');
    END
    """,
    """
    CREATE TRIGGER live_budget_scopes_consume_canonical_event
    AFTER UPDATE ON live_budget_scopes
    BEGIN
      INSERT INTO budget_authority_event_consumptions(
        event_id,projection_kind,projection_identity,consumed_at
      )
      SELECT event.event_id,'live_budget_scope',NEW.scope_id,
             strftime('%Y-%m-%dT%H:%M:%fZ','now')
      FROM current_complete_budget_authority_events AS event
      WHERE event.scope_id=NEW.scope_id
        AND event.event_type=CASE
          WHEN NEW.scope_integrity='failed' THEN 'budget_integrity_failed'
          WHEN NEW.scope_lifecycle='permanently_closed'
            THEN 'scope_permanently_closed'
          WHEN NEW.scope_integrity='reconciliation_required'
            THEN 'reconciliation_required'
          ELSE 'budget_reconciled'
        END
        AND json_extract(event.payload_json,'$.scope_id')=NEW.scope_id
        AND json_extract(event.payload_json,'$.scope_integrity')=NEW.scope_integrity
        AND json_extract(event.payload_json,'$.scope_lifecycle')=NEW.scope_lifecycle
        AND NOT EXISTS (
          SELECT 1
          FROM budget_authority_event_consumptions AS consumption
          WHERE consumption.event_id=event.event_id
            AND consumption.projection_kind='live_budget_scope'
            AND consumption.projection_identity=NEW.scope_id
        )
      ORDER BY event.sequence DESC
      LIMIT 1;
    END
    """,
    """
    CREATE TRIGGER reconciliation_episodes_legal_result_update
    BEFORE UPDATE ON reconciliation_episodes
    WHEN NOT (
      NEW.episode_id=OLD.episode_id
      AND NEW.scope_id=OLD.scope_id
      AND NEW.cutoff_digest=OLD.cutoff_digest
      AND NEW.opened_event_id=OLD.opened_event_id
      AND NEW.created_at=OLD.created_at
      AND OLD.status='open'
      AND OLD.result_event_id IS NULL
      AND NEW.status IN ('reconciled','budget_integrity_failed')
      AND NEW.result_event_id IS NOT NULL
    )
    BEGIN
      SELECT RAISE(ABORT,'illegal reconciliation episode transition');
    END
    """,
    """
    CREATE TRIGGER reconciliation_episodes_open_event_guard
    BEFORE INSERT ON reconciliation_episodes
    WHEN NOT (
      NEW.status='open'
      AND NEW.result_event_id IS NULL
      AND EXISTS (
        SELECT 1
        FROM complete_budget_authority_events AS event
        JOIN run_activations AS activation
          ON activation.activation_id=
             json_extract(event.payload_json,'$.activation_id')
        WHERE event.event_id=NEW.opened_event_id
          AND event.scope_id=NEW.scope_id
          AND activation.scope_id=NEW.scope_id
          AND event.event_type='reconciliation_opened'
          AND json_extract(event.payload_json,'$.episode_id')=NEW.episode_id
          AND json_extract(event.payload_json,'$.scope_id')=NEW.scope_id
          AND json_extract(event.payload_json,'$.status')='open'
      )
    )
    BEGIN
      SELECT RAISE(ABORT,'reconciliation episode lacks canonical opened event');
    END
    """,
    """
    CREATE TRIGGER reconciliation_episodes_result_event_guard
    BEFORE UPDATE ON reconciliation_episodes
    WHEN NOT EXISTS (
      SELECT 1
      FROM complete_budget_authority_events AS event
      JOIN complete_budget_authority_events AS opened_event
        ON opened_event.event_id=NEW.opened_event_id
      WHERE event.event_id=NEW.result_event_id
        AND event.scope_id=NEW.scope_id
        AND event.event_type=CASE NEW.status
          WHEN 'reconciled' THEN 'budget_reconciled'
          ELSE 'budget_integrity_failed'
        END
        AND json_extract(event.payload_json,'$.episode_id')=NEW.episode_id
        AND json_extract(event.payload_json,'$.scope_id')=NEW.scope_id
        AND json_extract(event.payload_json,'$.status')=NEW.status
        AND json_extract(event.payload_json,'$.activation_id')=
            json_extract(opened_event.payload_json,'$.activation_id')
        AND NOT EXISTS (
          SELECT 1
          FROM budget_authority_event_consumptions AS consumption
          WHERE consumption.event_id=event.event_id
            AND consumption.projection_kind='reconciliation_episode'
            AND consumption.projection_identity=NEW.episode_id
        )
    )
    BEGIN
      SELECT RAISE(ABORT,'reconciliation result lacks canonical event');
    END
    """,
    """
    CREATE TRIGGER reconciliation_episodes_consume_result_event
    AFTER UPDATE ON reconciliation_episodes
    BEGIN
      INSERT INTO budget_authority_event_consumptions(
        event_id,projection_kind,projection_identity,consumed_at
      ) VALUES(
        NEW.result_event_id,'reconciliation_episode',NEW.episode_id,
        strftime('%Y-%m-%dT%H:%M:%fZ','now')
      );
    END
    """,
    """
    CREATE TRIGGER reconciliation_adjustments_activation_guard
    BEFORE INSERT ON reconciliation_adjustments
    WHEN NOT EXISTS (
      SELECT 1
      FROM reconciliation_episodes AS episode
      JOIN complete_budget_authority_events AS opened_event
        ON opened_event.event_id=episode.opened_event_id
      JOIN provider_attempts AS attempt
        ON attempt.attempt_id=NEW.attempt_id
      WHERE episode.episode_id=NEW.episode_id
        AND episode.status='open'
        AND opened_event.scope_id=episode.scope_id
        AND opened_event.event_type='reconciliation_opened'
        AND json_extract(opened_event.payload_json,'$.activation_id')=
            attempt.activation_id
    )
    BEGIN
      SELECT RAISE(ABORT,'reconciliation adjustment activation mismatch');
    END
    """,
    """
    CREATE TRIGGER run_database_preflight_proofs_registration_guard
    BEFORE INSERT ON run_database_preflight_proofs
    WHEN NOT EXISTS (
      SELECT 1
      FROM run_database_preflight_registrations AS registration
      JOIN pricing_versions AS pricing
        ON pricing.pricing_version_id=NEW.pricing_version_id
      WHERE registration.registration_id=NEW.registration_id
        AND registration.scope_id=NEW.scope_id
        AND registration.preflight_proof_digest=NEW.preflight_proof_digest
        AND registration.valid_until=NEW.valid_until
        AND pricing.scope_id=NEW.scope_id
        AND pricing.artifact_digest=NEW.pricing_artifact_digest
        AND pricing.valid_until=NEW.valid_until
    )
    BEGIN
      SELECT RAISE(ABORT,'preflight proof registration identity mismatch');
    END
    """,
    """
    CREATE TRIGGER run_activations_registration_identity_guard
    BEFORE INSERT ON run_activations
    WHEN NOT EXISTS (
      SELECT 1
      FROM run_database_preflight_registrations AS registration
      JOIN run_database_preflight_proofs AS proof
        ON proof.registration_id=registration.registration_id
       AND proof.scope_id=registration.scope_id
       AND proof.preflight_proof_digest=registration.preflight_proof_digest
      WHERE registration.registration_id=NEW.registration_id
        AND registration.scope_id=NEW.scope_id
        AND registration.run_database_instance_id=NEW.run_database_instance_id
        AND registration.canonical_path_digest=
            NEW.canonical_run_database_path_digest
        AND registration.config_digest=NEW.config_digest
        AND registration.valid_until=NEW.valid_until
        AND proof.valid_until=NEW.valid_until
    )
    BEGIN
      SELECT RAISE(ABORT,'activation registration identity mismatch');
    END
    """,
    """
    CREATE TRIGGER run_activations_event_identity_guard
    BEFORE INSERT ON run_activations
    WHEN NOT EXISTS (
      SELECT 1
      FROM complete_budget_authority_events AS event
      JOIN run_database_preflight_proofs AS proof
        ON proof.registration_id=NEW.registration_id
       AND proof.scope_id=NEW.scope_id
      WHERE event.event_id=NEW.activated_event_id
        AND event.scope_id=NEW.scope_id
        AND event.event_type='run_activated'
        AND json_extract(event.payload_json,'$.activation_id')=NEW.activation_id
        AND json_extract(event.payload_json,'$.creation_request_id')=
            NEW.creation_request_id
        AND json_extract(event.payload_json,'$.activation_receipt_id')=
            NEW.activation_receipt_id
        AND json_extract(event.payload_json,'$.run_id')=NEW.run_id
        AND json_extract(event.payload_json,'$.registration_id')=NEW.registration_id
        AND json_extract(event.payload_json,'$.config_digest')=NEW.config_digest
        AND json_extract(event.payload_json,'$.valid_until')=NEW.valid_until
        AND json_extract(event.payload_json,'$.valid_until')=proof.valid_until
        AND json_extract(event.payload_json,'$.preflight_proof_digest')=
            proof.preflight_proof_digest
        AND json_extract(event.payload_json,'$.pricing_version_id')=
            proof.pricing_version_id
        AND json_extract(event.payload_json,'$.pricing_artifact_digest')=
            proof.pricing_artifact_digest
        AND json_extract(event.payload_json,'$.pricing_captured_at')=
            proof.pricing_captured_at
        AND json_extract(event.payload_json,'$.billing_finality_coverage')=
            proof.billing_finality_coverage
        AND json_extract(event.payload_json,'$.covered_operations_digest')=
            proof.covered_operations_digest
        AND json_extract(event.payload_json,'$.startup_horizon_policy')=
            proof.startup_horizon_policy
        AND json_extract(event.payload_json,'$.startup_horizon_seconds')=
            proof.startup_horizon_seconds
    )
    BEGIN
      SELECT RAISE(ABORT,'activation event identity mismatch');
    END
    """,
    """
    CREATE TRIGGER budget_reservations_event_identity_guard
    BEFORE INSERT ON budget_reservations
    WHEN NOT EXISTS (
      SELECT 1
      FROM complete_budget_authority_events AS event
      JOIN run_activations AS activation
        ON activation.activation_id=NEW.activation_id
      WHERE event.event_id=NEW.reservation_event_id
        AND event.scope_id=activation.scope_id
        AND event.event_type='budget_reserved'
        AND json_extract(event.payload_json,'$.activation_id')=NEW.activation_id
        AND json_extract(event.payload_json,'$.reservation_id')=NEW.reservation_id
        AND json_extract(event.payload_json,'$.canonical_call_key')=
            NEW.canonical_call_key
        AND json_extract(event.payload_json,'$.pricing_version_id')=
            NEW.pricing_version_id
        AND json_extract(event.payload_json,'$.request_hash')=NEW.request_hash
        AND json_extract(
              event.payload_json,'$.reserved_cost_upper_bound_microusd'
            )=NEW.reserved_cost_upper_bound_microusd
        AND json_extract(event.payload_json,'$.admitted_sequence')=
            NEW.admitted_sequence
    )
    BEGIN
      SELECT RAISE(ABORT,'reservation event identity mismatch');
    END
    """,
    """
    CREATE TRIGGER dispatch_decisions_event_identity_guard
    BEFORE INSERT ON dispatch_decisions
    WHEN NOT EXISTS (
      SELECT 1
      FROM complete_budget_authority_events AS event
      JOIN provider_attempts AS attempt ON attempt.attempt_id=NEW.attempt_id
      JOIN run_activations AS activation
        ON activation.activation_id=attempt.activation_id
      WHERE event.event_id=NEW.decision_event_id
        AND event.scope_id=activation.scope_id
        AND event.event_type=NEW.decision
        AND json_extract(event.payload_json,'$.activation_id')=
            attempt.activation_id
        AND json_extract(event.payload_json,'$.attempt_id')=NEW.attempt_id
        AND json_extract(event.payload_json,'$.dispatch_decision_id')=
            NEW.dispatch_decision_id
        AND json_extract(event.payload_json,'$.decision')=NEW.decision
    )
    BEGIN
      SELECT RAISE(ABORT,'dispatch decision event identity mismatch');
    END
    """,
    """
    CREATE TRIGGER settlement_decisions_event_identity_guard
    BEFORE INSERT ON settlement_decisions
    WHEN NOT EXISTS (
      SELECT 1
      FROM complete_budget_authority_events AS event
      JOIN provider_attempts AS attempt ON attempt.attempt_id=NEW.attempt_id
      JOIN run_activations AS activation
        ON activation.activation_id=attempt.activation_id
      WHERE event.event_id=NEW.decision_event_id
        AND event.scope_id=activation.scope_id
        AND event.event_type='settlement_decided'
        AND json_extract(event.payload_json,'$.activation_id')=
            attempt.activation_id
        AND json_extract(event.payload_json,'$.attempt_id')=NEW.attempt_id
        AND json_extract(event.payload_json,'$.settlement_decision_id')=
            NEW.settlement_decision_id
        AND json_extract(event.payload_json,'$.outcome')=NEW.outcome
        AND json_extract(event.payload_json,'$.actual_cost_microusd')=
            NEW.actual_cost_microusd
        AND json_extract(event.payload_json,'$.billing_finality')=
            NEW.billing_finality
    )
    BEGIN
      SELECT RAISE(ABORT,'settlement decision event identity mismatch');
    END
    """,
    """
    CREATE TRIGGER budget_completion_proofs_event_identity_guard
    BEFORE INSERT ON budget_completion_proofs
    WHEN NOT EXISTS (
      SELECT 1
      FROM complete_budget_authority_events AS event
      JOIN run_activations AS activation
        ON activation.activation_id=NEW.activation_id
      WHERE event.event_id=NEW.proof_event_id
        AND event.scope_id=NEW.scope_id
        AND activation.scope_id=NEW.scope_id
        AND event.event_type='run_budget_drained'
        AND json_extract(event.payload_json,'$.scope_id')=NEW.scope_id
        AND json_extract(event.payload_json,'$.activation_id')=NEW.activation_id
        AND json_extract(event.payload_json,'$.proof_id')=NEW.proof_id
        AND json_extract(event.payload_json,'$.completion_outcome')=
            NEW.completion_outcome
        AND json_extract(
              event.payload_json,'$.effective_committed_upper_bound_microusd'
            )=NEW.effective_committed_upper_bound_microusd
        AND json_extract(event.payload_json,'$.proof_digest')=NEW.proof_digest
    )
    BEGIN
      SELECT RAISE(ABORT,'completion proof event identity mismatch');
    END
    """,
    """
    CREATE TRIGGER run_activation_aborts_event_identity_guard
    BEFORE INSERT ON run_activation_aborts
    WHEN NOT EXISTS (
      SELECT 1
      FROM complete_budget_authority_events AS abort_event
      JOIN complete_budget_authority_events AS fence_event
        ON fence_event.batch_id=abort_event.batch_id
      JOIN run_activations AS activation
        ON activation.activation_id=NEW.activation_id
       AND activation.creation_request_id=NEW.creation_request_id
      JOIN run_admission_gates AS gate
        ON gate.activation_id=NEW.activation_id
      JOIN budget_authority_event_consumptions AS consumption
        ON consumption.event_id=NEW.fence_event_id
       AND consumption.projection_kind='run_admission_gate'
       AND consumption.projection_identity=NEW.activation_id
      WHERE abort_event.event_id=NEW.abort_event_id
        AND abort_event.scope_id=activation.scope_id
        AND abort_event.event_type='run_activation_aborted'
        AND json_extract(abort_event.payload_json,'$.abort_id')=NEW.abort_id
        AND json_extract(abort_event.payload_json,'$.activation_id')=NEW.activation_id
        AND json_extract(abort_event.payload_json,'$.creation_request_id')=
            NEW.creation_request_id
        AND json_extract(abort_event.payload_json,'$.reason_code')=NEW.reason_code
        AND fence_event.event_id=NEW.fence_event_id
        AND fence_event.scope_id=activation.scope_id
        AND fence_event.event_type='run_fenced'
        AND json_extract(fence_event.payload_json,'$.activation_id')=
            NEW.activation_id
        AND json_extract(fence_event.payload_json,'$.state')='permanently_fenced'
        AND gate.state='permanently_fenced'
        AND gate.watermark_frozen=1
        AND json_extract(fence_event.payload_json,'$.admission_epoch')=
            gate.admission_epoch
        AND json_extract(fence_event.payload_json,'$.base_admitted_watermark')=
            gate.base_admitted_watermark
        AND json_extract(fence_event.payload_json,'$.probe_tail_watermark')=
            gate.probe_tail_watermark
        AND json_extract(fence_event.payload_json,'$.effective_admitted_watermark')=
            gate.effective_admitted_watermark
        AND json_extract(fence_event.payload_json,'$.watermark_frozen')=1
        AND json_extract(fence_event.payload_json,'$.dispatch_kill_epoch')=
            gate.dispatch_kill_epoch
        AND NOT EXISTS (
          SELECT 1 FROM budget_reservations AS reservation
          WHERE reservation.activation_id=NEW.activation_id
        )
        AND NOT EXISTS (
          SELECT 1 FROM provider_attempts AS attempt
          WHERE attempt.activation_id=NEW.activation_id
        )
    )
    BEGIN
      SELECT RAISE(ABORT,'activation abort lacks canonical zero-work events');
    END
    """,
    """
    CREATE TRIGGER run_release_event_identity_guard
    BEFORE INSERT ON run_release_projections
    WHEN NOT EXISTS (
      SELECT 1
      FROM complete_budget_authority_events AS release_event
      JOIN run_activations AS activation
        ON activation.activation_id=NEW.activation_id
      WHERE release_event.event_id=NEW.release_event_id
        AND release_event.scope_id=activation.scope_id
        AND release_event.event_type='run_released'
        AND json_extract(
              release_event.payload_json,'$.activation_id'
            )=NEW.activation_id
        AND json_extract(release_event.payload_json,'$.release_id')=NEW.release_id
        AND json_extract(
              release_event.payload_json,'$.terminal_proof_kind'
            )=NEW.terminal_proof_kind
        AND json_extract(
              release_event.payload_json,'$.terminal_proof_identity'
            )=NEW.terminal_proof_identity
        AND (
          (NEW.terminal_proof_kind='budget_completion_proof'
            AND EXISTS (
              SELECT 1
              FROM budget_completion_proofs AS proof
              WHERE proof.proof_id=NEW.proof_id
                AND proof.activation_id=NEW.activation_id
                AND proof.scope_id=activation.scope_id
                AND NEW.terminal_proof_identity=proof.proof_id
            ))
          OR
          (NEW.terminal_proof_kind='budget_integrity_failed'
            AND NEW.proof_id IS NULL
            AND EXISTS (
              SELECT 1
              FROM complete_budget_authority_events AS fatal_event
              WHERE fatal_event.event_id=NEW.terminal_proof_identity
                AND fatal_event.scope_id=activation.scope_id
                AND fatal_event.event_type='budget_integrity_failed'
                AND json_extract(
                      fatal_event.payload_json,'$.activation_id'
                    )=NEW.activation_id
                AND json_extract(
                      fatal_event.payload_json,'$.scope_id'
                    )=activation.scope_id
                AND json_extract(
                      fatal_event.payload_json,'$.terminal_proof_identity'
                    )=NEW.terminal_proof_identity
            ))
        )
    )
    BEGIN
      SELECT RAISE(ABORT,'release event identity mismatch');
    END
    """,
)


_REQUIRED_AUTHORITY_TABLES = {
    "budget_authority_metadata",
    "live_budget_scopes",
    "pricing_versions",
    "pricing_operation_registrations",
    "run_database_preflight_registrations",
    "run_database_preflight_proofs",
    "budget_authority_event_batches",
    "budget_authority_events",
    "budget_authority_event_consumptions",
    "run_activations",
    "active_run_slots",
    "budget_reservations",
    "provider_attempts",
    "dispatch_authorizations",
    "dispatch_decisions",
    "settlement_decisions",
    "reconciliation_episodes",
    "reconciliation_adjustments",
    "run_admission_gates",
    "run_admission_blockers",
    "provider_circuits",
    "circuit_probe_authorizations",
    "budget_completion_proofs",
    "run_activation_aborts",
    "run_release_projections",
}

_REQUIRED_STATE_AND_IDENTITY_TRIGGERS = {
    "run_database_preflight_proofs_registration_guard",
    "live_budget_scopes_legal_state_update",
    "reconciliation_episodes_legal_result_update",
    "reconciliation_episodes_open_event_guard",
    "run_activations_registration_identity_guard",
    "run_activations_event_identity_guard",
    "budget_reservations_event_identity_guard",
    "dispatch_decisions_event_identity_guard",
    "settlement_decisions_event_identity_guard",
    "reconciliation_adjustments_activation_guard",
    "budget_completion_proofs_event_identity_guard",
    "run_activation_aborts_event_identity_guard",
    "run_release_event_identity_guard",
    "budget_authority_event_batches_append_guard",
    "budget_authority_events_batch_chain_guard",
    "active_run_slots_release_guard",
    "active_run_slots_no_update",
    "dispatch_authorizations_legal_state_update",
    "run_admission_gates_legal_state_update",
    "run_admission_gates_fence_event_guard",
    "run_admission_gates_consume_fence_event",
    "run_admission_gates_reopen_event_guard",
    "run_admission_gates_consume_reopen_event",
    "run_admission_blockers_legal_state_update",
    "provider_circuits_legal_state_update",
    "circuit_probe_authorizations_legal_state_update",
    "circuit_probe_authorizations_issue_guard",
    "live_budget_scopes_canonical_event_guard",
    "live_budget_scopes_consume_canonical_event",
    "reconciliation_episodes_result_event_guard",
    "reconciliation_episodes_consume_result_event",
}


def _canonical_path(path: Path) -> str:
    return str(path.resolve())


def _path_digest(path: str) -> str:
    canonical_for_identity = os.path.normcase(path)
    return hashlib.sha256(canonical_for_identity.encode("utf-8")).hexdigest()


def _require_utc_timestamp(value: object, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be a timezone-aware UTC timestamp")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(
            f"{field} must be a timezone-aware UTC timestamp"
        ) from exc
    if parsed.utcoffset() != timedelta(0):
        raise ValueError(f"{field} must be a timezone-aware UTC timestamp")
    return value


def _normalized_schema_sql(sql: str) -> str:
    return " ".join(sql.split()).casefold().rstrip(";")


def _schema_sql_map(con: sqlite3.Connection) -> dict[tuple[str, str], str]:
    return {
        (row[0], row[1]): _normalized_schema_sql(row[2])
        for row in con.execute(
            """
            SELECT type,name,sql
            FROM sqlite_master
            WHERE type IN ('table','index','trigger','view')
              AND sql IS NOT NULL
              AND name NOT LIKE 'sqlite_%'
            """
        )
    }


def _apply_migration_002(con: sqlite3.Connection) -> None:
    triggers = [
        (row[0], row[1])
        for row in con.execute(
            """
            SELECT name,sql
            FROM sqlite_master
            WHERE type='trigger'
              AND name<>'run_activations_no_registration_id_replace'
              AND sql IS NOT NULL
            ORDER BY name
            """
        )
    ]
    all_trigger_names = [
        row[0]
        for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' ORDER BY name"
        )
    ]
    for trigger_name in all_trigger_names:
        con.execute(f'DROP TRIGGER "{trigger_name}"')
    con.execute(_RUN_ACTIVATIONS_V2_SQL)
    con.execute(
        """
        INSERT INTO run_activations_v2(
          activation_id,creation_request_id,activation_receipt_id,
          scope_id,run_id,registration_id,run_database_instance_id,
          canonical_run_database_path_digest,config_digest,valid_until,
          activated_event_id,created_at
        )
        SELECT
          activation_id,creation_request_id,activation_receipt_id,
          scope_id,run_id,registration_id,run_database_instance_id,
          canonical_run_database_path_digest,config_digest,valid_until,
          activated_event_id,created_at
        FROM run_activations
        """
    )
    con.execute("DROP TABLE run_activations")
    con.execute("ALTER TABLE run_activations_v2 RENAME TO run_activations")
    for _, statement in triggers:
        con.execute(statement)


def _canonical_schema_sql_map(
    schema_version: int = _LATEST_MIGRATION_VERSION,
) -> dict[tuple[str, str], str]:
    reference = sqlite3.connect(":memory:")
    try:
        reference.execute("PRAGMA foreign_keys=OFF")
        reference.execute(_MIGRATION_TABLE_SQL)
        for statement in _MIGRATION_001:
            reference.execute(statement)
        if schema_version == _LATEST_MIGRATION_VERSION:
            _apply_migration_002(reference)
        elif schema_version != _AUTHORITY_SCHEMA_VERSION:
            raise ValueError("unsupported budget authority schema version")
        return _schema_sql_map(reference)
    finally:
        reference.close()


def _validate_authority_schema(
    con: sqlite3.Connection,
    schema_version: int = _LATEST_MIGRATION_VERSION,
) -> None:
    migration_columns = [
        (row[1], row[2].upper(), row[3], row[5])
        for row in con.execute("PRAGMA table_info(budget_schema_migrations)")
    ]
    if migration_columns != [
        ("version", "INTEGER", 0, 1),
        ("name", "TEXT", 1, 0),
        ("applied_at", "TEXT", 1, 0),
    ]:
        raise ValueError("budget migration marker schema mismatch")

    migrations = list(
        con.execute(
            """
            SELECT version,name,applied_at,julianday(applied_at)
            FROM budget_schema_migrations
            ORDER BY version
            """
        )
    )
    expected_migrations = [
        (version, _MIGRATION_NAMES[version])
        for version in range(_AUTHORITY_SCHEMA_VERSION, schema_version + 1)
    ]
    if (
        [tuple(row[0:2]) for row in migrations] != expected_migrations
        or any(row[3] is None for row in migrations)
    ):
        raise ValueError("budget migration marker mismatch")

    tables = {
        row[0]
        for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    required_tables = _REQUIRED_AUTHORITY_TABLES | {"budget_schema_migrations"}
    if not required_tables.issubset(tables):
        raise ValueError("budget authority schema is incomplete")

    required_triggers = _REQUIRED_STATE_AND_IDENTITY_TRIGGERS | {
        f"{table}_no_update" for table in _IMMUTABLE_AUTHORITY_TABLES
    } | {
        f"{table}_no_delete" for table in _DELETE_PROTECTED_AUTHORITY_TABLES
    } | {
        f"{table}_no_{identity_name}_replace"
        for table, identities in _ALTERNATE_IDENTITY_PREDICATES.items()
        for identity_name in identities
        if not (
            schema_version >= 2
            and table == "run_activations"
            and identity_name == "registration_id"
        )
    }
    triggers = {
        row[0]
        for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
        )
    }
    if not required_triggers.issubset(triggers):
        raise ValueError("budget authority immutability schema is incomplete")

    release_columns = {
        row[1] for row in con.execute("PRAGMA table_info(run_release_projections)")
    }
    if not {
        "terminal_proof_kind",
        "terminal_proof_identity",
    }.issubset(release_columns):
        raise ValueError("budget authority terminal release schema is incomplete")

    expected_schema = _canonical_schema_sql_map(schema_version)
    actual_schema = _schema_sql_map(con)
    if set(actual_schema) != set(expected_schema):
        raise ValueError("budget authority canonical schema object set mismatch")
    for identity, expected_sql in expected_schema.items():
        if actual_schema.get(identity) != expected_sql:
            raise ValueError(
                f"budget authority canonical schema mismatch: {identity[1]}"
            )

    foreign_key_drift = list(con.execute("PRAGMA foreign_key_check"))
    if foreign_key_drift:
        raise ValueError("budget authority historical foreign key drift")


def _require_manifest(
    authority_path: Path, manifest: Mapping[str, object]
) -> tuple[str, str, str]:
    expected_keys = {
        "database_instance_id",
        "live_budget_scope_id",
        "canonical_database_path",
        "hard_tikhub_cost_microusd",
        "currency",
        "provider_spend_guard_mode",
    }
    if set(manifest) != expected_keys:
        raise ValueError("budget authority manifest keys mismatch")
    database_instance_id = manifest["database_instance_id"]
    scope_id = manifest["live_budget_scope_id"]
    if not isinstance(database_instance_id, str) or not database_instance_id.strip():
        raise ValueError("database_instance_id must be a non-empty string")
    if not isinstance(scope_id, str) or not scope_id.strip():
        raise ValueError("live_budget_scope_id must be a non-empty string")
    canonical_path = _canonical_path(authority_path)
    manifest_path = manifest["canonical_database_path"]
    if not isinstance(manifest_path, str) or os.path.normcase(
        _canonical_path(Path(manifest_path))
    ) != os.path.normcase(canonical_path):
        raise ValueError("budget authority canonical path mismatch")
    if manifest["hard_tikhub_cost_microusd"] != _HARD_CAP_MICROUSD:
        raise ValueError("hard TikHub budget must be exactly 7000000 microusd")
    if manifest["currency"] != _CURRENCY:
        raise ValueError("budget authority currency must be USD")
    if manifest["provider_spend_guard_mode"] != _SPEND_GUARD_MODE:
        raise ValueError("budget authority requires certified request maximums")
    return database_instance_id, scope_id, canonical_path


def initialize_budget_authority(
    path: str | Path,
    manifest: Mapping[str, object],
    now: str,
) -> None:
    """Create or verify the single fixed authority without rewriting identity."""

    authority_path = Path(path)
    database_instance_id, scope_id, canonical_path = _require_manifest(
        authority_path, manifest
    )
    _require_utc_timestamp(now, "now")
    authority_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(authority_path)
    try:
        con.execute("PRAGMA foreign_keys=OFF")
        con.execute("PRAGMA busy_timeout=5000")
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("BEGIN IMMEDIATE")
        con.execute(_MIGRATION_TABLE_SQL)
        applied_versions = [
            row[0]
            for row in con.execute(
                "SELECT version FROM budget_schema_migrations ORDER BY version"
            )
        ]
        if applied_versions not in ([], [1], [1, 2]):
            raise ValueError("budget migration marker mismatch")
        if not applied_versions:
            for statement in _MIGRATION_001:
                con.execute(statement)
            con.execute(
                "INSERT INTO budget_schema_migrations VALUES(?,?,?)",
                (
                    _AUTHORITY_SCHEMA_VERSION,
                    _MIGRATION_NAMES[_AUTHORITY_SCHEMA_VERSION],
                    now,
                ),
            )
            applied_versions = [_AUTHORITY_SCHEMA_VERSION]

        if applied_versions == [_AUTHORITY_SCHEMA_VERSION]:
            _validate_authority_schema(con, _AUTHORITY_SCHEMA_VERSION)
            _apply_migration_002(con)
            con.execute(
                "INSERT INTO budget_schema_migrations VALUES(?,?,?)",
                (
                    _LATEST_MIGRATION_VERSION,
                    _MIGRATION_NAMES[_LATEST_MIGRATION_VERSION],
                    now,
                ),
            )

        _validate_authority_schema(con)

        canonical_digest = _path_digest(canonical_path)
        metadata = con.execute(
            """
            SELECT authority_schema_version,database_instance_id,
                   canonical_database_path,canonical_path_digest
            FROM budget_authority_metadata
            """
        ).fetchone()
        if metadata is None:
            con.execute(
                "INSERT INTO budget_authority_metadata VALUES(1,?,?,?,?)",
                (database_instance_id, canonical_path, canonical_digest, now),
            )
            con.execute(
                """
                INSERT INTO live_budget_scopes VALUES(
                  ?,?,7000000,'USD','open','verified',
                  'certified_request_maximum',?
                )
                """,
                (scope_id, database_instance_id, now),
            )
        else:
            expected_metadata = (
                _AUTHORITY_SCHEMA_VERSION,
                database_instance_id,
                canonical_path,
                canonical_digest,
            )
            if tuple(metadata) != expected_metadata:
                raise ValueError("budget authority identity drift")
            scope = con.execute(
                """
                SELECT scope_id,database_instance_id,hard_tikhub_cost_microusd,
                       currency,provider_spend_guard_mode
                FROM live_budget_scopes
                """
            ).fetchone()
            expected_scope = (
                scope_id,
                database_instance_id,
                _HARD_CAP_MICROUSD,
                _CURRENCY,
                _SPEND_GUARD_MODE,
            )
            if scope is None or tuple(scope) != expected_scope:
                raise ValueError("budget authority scope drift")
        if list(con.execute("PRAGMA foreign_key_check")):
            raise ValueError("budget authority historical foreign key drift")
        con.commit()
        con.execute("PRAGMA foreign_keys=ON")
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
