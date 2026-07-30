# -*- coding: utf-8 -*-
"""Research schema migration tests. Run with: python test_research_schema.py"""

import gc
import json
import os
import sqlite3
import sys
import tempfile
import threading
import traceback


EXPECTED_TABLES = [
    "app_users",
    "custom_persona_drafts",
    "email_tokens",
    "evidence_items",
    "finding_links",
    "findings",
    "legacy_import_batches",
    "legacy_import_items",
    "legacy_import_reviews",
    "legacy_persona_provenance",
    "persona_library_memberships",
    "persona_responses",
    "persona_search",
    "persona_search_config",
    "persona_search_content",
    "persona_search_data",
    "persona_search_docsize",
    "persona_search_idx",
    "persona_version_evidence",
    "persona_versions",
    "personas",
    "provider_cache",
    "provider_calls",
    "report_localization_jobs",
    "report_localizations",
    "report_versions",
    "schema_migrations",
    "sessions",
    "source_snapshots",
    "study_candidates",
    "study_drafts",
    "study_panel_members",
    "study_panel_snapshots",
    "study_persona_dimension_schemas",
    "study_persona_profiles",
    "study_progress_snapshots",
    "study_runs",
    "study_source_observations",
    "study_steps",
    "usage_ledger",
    "user_reports",
]

RESEARCH_TABLES = [
    "study_drafts",
    "study_runs",
    "study_steps",
    "provider_calls",
    "usage_ledger",
    "provider_cache",
    "source_snapshots",
    "study_source_observations",
    "evidence_items",
    "study_candidates",
    "personas",
    "persona_versions",
    "persona_version_evidence",
    "persona_search",
    "persona_library_memberships",
    "custom_persona_drafts",
    "study_panel_snapshots",
    "study_panel_members",
    "study_persona_dimension_schemas",
    "study_persona_profiles",
    "study_progress_snapshots",
    "persona_responses",
    "findings",
    "finding_links",
    "report_versions",
    "report_localization_jobs",
    "legacy_import_batches",
    "legacy_import_items",
    "legacy_import_reviews",
    "legacy_persona_provenance",
]

RUN_V5_TABLES = [
    "blocking_obligation_transitions",
    "blocking_obligations",
    "budget_completion_proofs",
    "budget_integrity_failure_imports",
    "local_failure_facts",
    "post_seal_authority_retries",
    "provider_call_intents",
    "run_abort_intents",
    "run_authority_import_facts",
    "run_authority_source_rows",
    "run_authority_source_contracts",
    "run_authority_source_registry",
    "run_close_intents",
    "run_completion_barrier_receipts",
    "run_database_metadata",
    "run_terminal_receipts",
    "run_terminal_state_commits",
    "study_creation_intent_outcomes",
    "study_creation_intents",
    "study_activation_receipt_imports",
    "study_run_v5_controls",
    "verified_user_action_receipts",
    "authority_recovery_intents",
    "budget_authority_ack_import_receipts",
    "budget_obligation_transition_receipts",
    "model_pause_intents",
    "model_recovery_receipts",
    "provider_recovery_import_receipts",
    "reconciliation_disposition_intents",
]

EXPECTED_TABLES = sorted(EXPECTED_TABLES + RUN_V5_TABLES)
RESEARCH_TABLES += RUN_V5_TABLES

RUN_V5_EXPECTED_COLUMNS = {
    "run_database_metadata": [
        "singleton", "database_instance_id", "canonical_path_digest",
        "schema_contract_version", "created_at",
    ],
    "study_run_v5_controls": [
        "study_run_id", "scope_id", "activation_id",
        "run_database_instance_id", "authority_database_instance_id",
        "authority_path_digest", "config_version_digest",
        "checkpoint_version", "checkpoint_digest", "checkpoint_revision",
        "completion_source_admission", "source_admission_seal_digest",
        "abort_epoch", "created_at", "updated_at",
        "activation_receipt_id", "preflight_proof_digest",
        "pricing_version_id", "pricing_artifact_digest", "proof_valid_until",
    ],
    "run_authority_source_registry": [
        "source_kind", "business_table", "source_id_column",
        "core_builder_version", "owner_class", "pre_seal",
        "ack_contract_version",
    ],
    "run_authority_source_contracts": [
        "source_kind", "allowed_predecessor_contract_json",
        "allowed_authority_transition_contract_json",
        "spoof_crash_contract_version",
    ],
    "run_authority_import_facts": [
        "run_fact_commit_id", "source_kind", "source_id",
        "source_core_digest", "run_database_instance_id",
        "run_schema_version", "activation_or_registration_id",
        "checkpoint_or_generation_digest", "created_at",
    ],
    "run_authority_source_rows": [
        "source_kind", "source_id", "run_fact_commit_id", "created_at",
    ],
    "study_creation_intents": [
        "creation_request_id", "user_id", "draft_id", "idempotency_key",
        "execution_mode", "preallocated_run_id", "query_text",
        "query_digest", "plan_json", "plan_digest", "config_json",
        "config_digest", "locale", "target_size",
        "preflight_registration_id", "run_database_instance_id",
        "run_database_path", "run_database_path_digest", "intent_core_digest",
        "run_fact_commit_id", "created_at",
    ],
    "study_activation_receipt_imports": [
        "activation_receipt_id", "creation_request_id", "activation_id",
        "preallocated_run_id", "scope_id", "registration_id",
        "authority_database_instance_id", "authority_database_path",
        "authority_path_digest", "authority_event_id",
        "authority_event_sequence", "authority_event_digest",
        "authority_batch_id", "authority_batch_digest", "config_digest",
        "valid_until", "receipt_core_digest", "created_at",
        "preflight_proof_digest", "pricing_version_id",
        "pricing_artifact_digest", "pricing_captured_at",
        "billing_finality_coverage", "covered_operations_digest",
        "startup_horizon_policy", "startup_horizon_seconds",
    ],
    "study_creation_intent_outcomes": [
        "outcome_id", "creation_request_id", "outcome", "activation_id",
        "promotion_id", "reason_code", "created_at",
    ],
    "provider_call_intents": [
        "provider_call_intent_id", "provider_call_id", "study_run_id",
        "activation_id", "canonical_work_key", "recovery_generation",
        "retry_cycle", "input_digest", "canonical_request_digest",
        "expected_authority_claim_epoch", "created_at",
    ],
    "verified_user_action_receipts": [
        "receipt_id", "study_run_id", "activation_id", "action_kind",
        "action_digest", "budget_proof_id", "proof_import_digest", "created_at",
    ],
    "local_failure_facts": [
        "failure_fact_id", "study_run_id", "activation_id",
        "safe_failure_class", "failure_digest", "created_at",
    ],
    "run_close_intents": [
        "close_intent_id", "study_run_id", "activation_id", "scope_id",
        "run_database_instance_id", "close_episode_key", "close_kind",
        "checkpoint_version", "checkpoint_digest", "trigger_fact_id",
        "trigger_fact_digest", "frontier_digest", "workset_digest",
        "eligible_set_digest", "blocking_obligation_set_digest",
        "authority_ancestor_sequence", "authority_ancestor_digest",
        "recovery_generation", "close_source_core_digest",
        "run_fact_commit_id", "created_at",
    ],
    "run_abort_intents": [
        "abort_intent_id", "study_run_id", "activation_id", "scope_id",
        "run_database_instance_id", "abort_episode_key", "abort_kind",
        "requested_terminal_class", "checkpoint_version",
        "checkpoint_digest", "blocking_obligation_set_digest",
        "authority_ancestor_sequence", "authority_ancestor_digest",
        "recovery_generation", "verified_user_action_receipt_id",
        "local_failure_fact_id", "abort_source_core_digest",
        "run_fact_commit_id", "created_at",
    ],
    "run_completion_barrier_receipts": [
        "barrier_receipt_id", "study_run_id", "scope_id", "activation_id",
        "run_database_instance_id", "checkpoint_version",
        "checkpoint_digest", "proof_source_set_digest",
        "authority_ack_set_digest", "budget_final_confirmation_digest",
        "fence_digest", "watermark_digest", "attempt_set_digest",
        "obligation_set_digest", "authority_ancestor_sequence",
        "authority_ancestor_digest", "barrier_core_digest",
        "run_fact_commit_id", "created_at",
    ],
    "blocking_obligations": [
        "obligation_id", "study_run_id", "activation_id", "stage",
        "obligation_kind", "safe_action_code", "source_id", "source_digest",
        "recovery_generation", "input_state_digest", "priority",
        "created_sequence", "created_at",
    ],
    "blocking_obligation_transitions": [
        "obligation_id", "transition_sequence", "from_state", "to_state",
        "from_phase", "to_phase", "transition_source_id",
        "transition_source_digest", "created_at",
    ],
    "budget_completion_proofs": [
        "proof_id", "scope_id", "study_run_id", "activation_id",
        "fence_epoch", "fence_event_sequence", "base_watermark",
        "probe_watermark", "effective_watermark", "attempt_set_digest",
        "historical_guard_digest", "coverage_digest", "barrier_digest",
        "terminal_control_digest", "predecessor_digest",
        "final_budget_ack_digest", "run_committed_microusd",
        "billed_coverage_microusd", "authority_event_sequence",
        "authority_event_digest", "import_digest", "created_at",
    ],
    "budget_integrity_failure_imports": [
        "failure_import_id", "scope_id", "study_run_id", "activation_id",
        "authority_database_instance_id", "authority_path_digest",
        "authority_event_kind",
        "authority_event_sequence", "authority_event_digest",
        "authority_batch_id", "authority_batch_digest",
        "authority_anchor_sequence", "authority_anchor_digest",
        "import_digest", "created_at",
    ],
    "run_terminal_state_commits": [
        "terminal_commit_id", "study_run_id", "activation_id",
        "terminal_status", "terminal_reason", "checkpoint_digest",
        "budget_proof_id", "obligation_set_digest",
        "model_terminal_digest", "terminal_state_digest", "created_at",
    ],
    "run_terminal_receipts": [
        "release_id", "terminal_commit_id", "study_run_id", "activation_id",
        "terminal_state_digest", "receipt_state_digest", "proof_identity_digest",
        "run_fact_commit_id", "created_at",
    ],
    "post_seal_authority_retries": [
        "retry_id", "study_run_id", "activation_id", "retry_kind",
        "canonical_source_id", "source_admission_seal_digest",
        "last_trusted_anchor_digest", "retry_ordinal", "available_at",
        "safe_failure_code", "created_at",
    ],
    "budget_obligation_transition_receipts": [
        "transition_receipt_id", "study_run_id", "activation_id",
        "authority_recovery_intent_id",
        "checkpoint_or_generation_digest", "source_core_digest",
        "run_fact_commit_id", "created_at",
    ],
    "reconciliation_disposition_intents": [
        "disposition_intent_id", "study_run_id", "activation_id",
        "checkpoint_or_generation_digest", "source_core_digest",
        "run_fact_commit_id", "created_at",
    ],
    "authority_recovery_intents": [
        "authority_recovery_intent_id", "study_run_id", "activation_id",
        "checkpoint_or_generation_digest", "source_core_digest",
        "run_fact_commit_id", "created_at",
    ],
    "provider_recovery_import_receipts": [
        "recovery_receipt_id", "study_run_id", "activation_id",
        "checkpoint_or_generation_digest", "source_core_digest",
        "run_fact_commit_id", "created_at",
    ],
    "model_pause_intents": [
        "pause_id", "study_run_id", "activation_id",
        "checkpoint_or_generation_digest", "source_core_digest",
        "run_fact_commit_id", "created_at",
    ],
    "model_recovery_receipts": [
        "recovery_id", "study_run_id", "activation_id",
        "checkpoint_or_generation_digest", "source_core_digest",
        "run_fact_commit_id", "created_at",
    ],
    "budget_authority_ack_import_receipts": [
        "ack_import_receipt_id", "study_run_id", "activation_id",
        "authority_recovery_intent_id",
        "checkpoint_or_generation_digest", "source_core_digest",
        "run_fact_commit_id", "created_at",
    ],
}

RUN_AUTHORITY_SOURCE_KINDS = {
    "authority_recovery_intent",
    "budget_authority_ack_import_receipt",
    "budget_obligation_transition_receipt",
    "model_pause_intent",
    "model_recovery_succeeded",
    "provider_recovery_import_receipt",
    "reconciliation_disposition_intent",
    "run_abort_intent.v1",
    "run_close_intent.v1",
    "run_completion_barrier_receipt.v1",
    "run_terminal_receipt",
    "study_creation_intent",
}

RUN_AUTHORITY_PRE_SEAL_SOURCE_KINDS = {
    "authority_recovery_intent",
    "budget_authority_ack_import_receipt",
    "budget_obligation_transition_receipt",
    "model_pause_intent",
    "model_recovery_succeeded",
    "provider_recovery_import_receipt",
    "reconciliation_disposition_intent",
    "run_close_intent.v1",
}

EXPECTED_COLUMNS = {
    "schema_migrations": ["version", "name", "applied_at"],
    "study_drafts": [
        "id", "user_id", "status", "query", "plan_json",
        "source_confirmation_json", "created_at", "updated_at",
    ],
    "study_runs": [
        "id", "user_id", "draft_id", "idempotency_key", "status",
        "current_step", "plan_json", "config_version", "execution_mode",
        "lease_owner", "lease_expires_at", "heartbeat_at",
        "cancel_requested_at", "report_id", "error_code", "created_at",
        "updated_at", "completed_at", "run_target_size",
        "action_required_code", "action_required_at",
    ],
    "study_steps": [
        "id", "study_run_id", "step_name", "status", "idempotency_key",
        "checkpoint_json", "attempt_count", "available_at", "error_code",
        "created_at", "updated_at",
    ],
    "provider_calls": [
        "id", "study_run_id", "idempotency_key", "stage", "provider",
        "operation", "request_hash", "status", "attempt_count",
        "response_ref_type", "response_ref_id", "started_at", "completed_at",
        "error_code",
    ],
    "usage_ledger": [
        "id", "study_run_id", "provider_call_id", "attempt_no", "stage",
        "provider", "operation", "final_status", "request_units",
        "input_tokens", "output_tokens", "estimated_cost_microusd",
        "started_at", "completed_at", "error_code", "failure_scope",
        "safe_failure_subtype", "http_status_code", "retry_cycle",
        "work_unit_hash",
    ],
    "provider_cache": [
        "cache_key", "provider", "operation", "request_json", "response_json",
        "fetched_at", "expires_at", "byte_count",
    ],
    "source_snapshots": [
        "id", "source_platform", "source_type", "source_object_id",
        "parent_source_object_id", "author_source_account_id", "content_text",
        "structured_json", "content_hash", "fetched_at", "provider_call_id",
        "internal_url",
    ],
    "study_source_observations": [
        "id", "study_run_id", "source_snapshot_id", "direction_id", "fetched_at",
        "provider_call_id",
    ],
    "evidence_items": [
        "id", "evidence_type", "source_snapshot_id", "context_snapshot_id",
        "attributed_source_account_id", "text", "content_hash", "created_at",
    ],
    "study_candidates": [
        "id", "study_run_id", "source_platform", "source_account_id",
        "account_snapshot_id", "filter_status", "filter_reason_code", "audit_json",
        "ephemeral_body_json", "accepted_persona_id", "expires_at",
    ],
    "personas": [
        "id", "persona_type", "owner_user_id", "source_platform",
        "source_account_id", "source_origin", "availability_status", "created_at",
        "updated_at",
    ],
    "persona_versions": [
        "id", "persona_id", "version_no", "profile_json", "evidence_digest",
        "quality_json", "created_reason", "created_at",
    ],
    "persona_version_evidence": [
        "persona_version_id", "evidence_id", "evidence_role",
    ],
    "persona_search": ["persona_version_id", "body"],
    "persona_library_memberships": [
        "owner_user_id", "persona_id", "private_tags_json", "private_note",
        "private_group", "created_at", "updated_at", "archived_at",
    ],
    "custom_persona_drafts": [
        "id", "owner_user_id", "source_prompt", "provided_facts_json",
        "structured_profile_json", "status", "confirmed_persona_id",
        "created_at", "updated_at",
    ],
    "study_panel_snapshots": [
        "id", "study_run_id", "target_size", "actual_size", "config_version",
        "frozen_at",
    ],
    "study_panel_members": [
        "id", "panel_snapshot_id", "panel_member_id", "persona_id",
        "persona_version_id", "persona_type", "source_origin",
        "selection_reason", "rank_json",
    ],
    "study_persona_dimension_schemas": [
        "study_run_id", "schema_version", "dimensions_json", "schema_hash",
        "created_at",
    ],
    "study_persona_profiles": [
        "id", "study_run_id", "source_account_id", "persona_id",
        "persona_version_id", "discovered_sequence", "evidence_depth",
        "cohort_eligibility", "dimension_values_json",
        "allowed_evidence_refs_json", "created_at", "updated_at",
    ],
    "study_progress_snapshots": [
        "study_run_id", "revision", "snapshot_json", "updated_at",
    ],
    "persona_responses": [
        "id", "study_run_id", "panel_snapshot_id", "panel_member_id",
        "persona_id", "persona_version_id", "persona_type", "response_status",
        "response_text", "confidence", "evidence_refs_json", "uncertainty",
        "dynamic_viewpoint_tags_json", "attempt_count", "error_code",
        "created_at", "updated_at",
    ],
    "findings": [
        "id", "study_run_id", "statement", "business_implication",
        "evidence_status", "scope_text", "persona_type_breakdown_json",
        "created_at",
    ],
    "finding_links": [
        "id", "finding_id", "link_type", "response_id", "evidence_id",
    ],
    "report_versions": [
        "id", "report_id", "version_no", "study_run_id", "panel_snapshot_id",
        "source_locale", "content_json", "source_hash", "created_at",
    ],
    "report_localization_jobs": [
        "localization_id", "study_run_id", "report_version_id",
        "version_source_hash", "job_key", "lease_owner",
        "lease_expires_at", "heartbeat_at",
    ],
    "legacy_import_batches": [
        "id", "source_path_hash", "source_db_hash", "status", "created_at",
        "updated_at", "imported_at", "withdrawn_at",
    ],
    "legacy_import_items": [
        "id", "batch_id", "source_ref_hash", "revalidation_status",
        "rejection_reason_code", "proposed_profile_json",
        "proposed_evidence_json", "revalidated_source_account_id",
        "revalidated_account_snapshot_id", "revalidated_evidence_ids_json",
        "imported_persona_id",
        "imported_persona_version_id",
    ],
    "legacy_import_reviews": [
        "id", "batch_id", "reviewer_user_id", "decision", "reason",
        "created_at",
    ],
    "legacy_persona_provenance": [
        "batch_id", "item_id", "persona_id", "persona_version_id", "active",
    ],
}

EXPECTED_INDEXES = {
    ("report_localization_jobs", ("lease_expires_at", "localization_id")),
    ("study_runs", ("status", "created_at")),
    ("study_runs", ("user_id", "created_at")),
    ("study_steps", ("study_run_id", "status")),
    ("provider_calls", ("study_run_id", "stage")),
    ("usage_ledger", ("study_run_id", "stage")),
    ("provider_cache", ("expires_at",)),
    ("source_snapshots", ("source_platform", "source_type", "source_object_id")),
    ("source_snapshots", ("source_platform", "author_source_account_id")),
    ("study_source_observations", ("study_run_id", "fetched_at")),
    ("evidence_items", ("attributed_source_account_id", "evidence_type")),
    ("study_candidates", ("study_run_id", "filter_status")),
    ("personas", ("availability_status", "source_platform")),
    ("persona_versions", ("persona_id", "version_no")),
    ("persona_version_evidence", ("evidence_id",)),
    ("finding_links", ("finding_id", "link_type", None, None)),
    ("persona_versions", ("id", "persona_id")),
    ("personas", ("id", "persona_type", "source_origin")),
    ("study_panel_snapshots", ("id", "study_run_id")),
    (
        "study_panel_members",
        (
            "panel_snapshot_id", "panel_member_id", "persona_id",
            "persona_version_id", "persona_type",
        ),
    ),
    ("study_persona_profiles", ("study_run_id", "discovered_sequence")),
    (
        "run_authority_import_facts",
        ("activation_or_registration_id", "created_at"),
    ),
    ("blocking_obligations", ("activation_id", "created_sequence")),
    ("post_seal_authority_retries", ("activation_id", "available_at")),
}

EXPECTED_FOREIGN_KEYS = {
    "study_drafts": {("user_id", "app_users", "id")},
    "study_runs": {
        ("user_id", "app_users", "id"),
        ("draft_id", "study_drafts", "id"),
    },
    "study_steps": {("study_run_id", "study_runs", "id")},
    "provider_calls": {("study_run_id", "study_runs", "id")},
    "usage_ledger": {
        ("study_run_id", "study_runs", "id"),
        ("provider_call_id", "provider_calls", "id"),
    },
    "source_snapshots": {("provider_call_id", "provider_calls", "id")},
    "study_source_observations": {
        ("study_run_id", "study_runs", "id"),
        ("source_snapshot_id", "source_snapshots", "id"),
        ("provider_call_id", "provider_calls", "id"),
    },
    "evidence_items": {
        ("source_snapshot_id", "source_snapshots", "id"),
        ("context_snapshot_id", "source_snapshots", "id"),
    },
    "study_candidates": {
        ("study_run_id", "study_runs", "id"),
        ("account_snapshot_id", "source_snapshots", "id"),
        ("accepted_persona_id", "personas", "id"),
    },
    "personas": {("owner_user_id", "app_users", "id")},
    "persona_versions": {("persona_id", "personas", "id")},
    "persona_version_evidence": {
        ("persona_version_id", "persona_versions", "id"),
        ("evidence_id", "evidence_items", "id"),
    },
    "persona_library_memberships": {
        ("owner_user_id", "app_users", "id"),
        ("persona_id", "personas", "id"),
    },
    "custom_persona_drafts": {
        ("owner_user_id", "app_users", "id"),
        ("confirmed_persona_id", "personas", "id"),
    },
    "study_panel_snapshots": {("study_run_id", "study_runs", "id")},
    "study_persona_dimension_schemas": {("study_run_id", "study_runs", "id")},
    "study_persona_profiles": {
        ("study_run_id", "study_runs", "id"),
        ("persona_id", "personas", "id"),
        ("persona_version_id", "persona_versions", "id"),
    },
    "study_progress_snapshots": {("study_run_id", "study_runs", "id")},
    "study_panel_members": {
        ("panel_snapshot_id", "study_panel_snapshots", "id"),
        ("persona_id", "personas", "id"),
        ("persona_type", "personas", "persona_type"),
        ("source_origin", "personas", "source_origin"),
        ("persona_id", "persona_versions", "persona_id"),
        ("persona_version_id", "persona_versions", "id"),
    },
    "persona_responses": {
        ("study_run_id", "study_runs", "id"),
        ("study_run_id", "study_panel_snapshots", "study_run_id"),
        ("panel_snapshot_id", "study_panel_snapshots", "id"),
        ("panel_snapshot_id", "study_panel_members", "panel_snapshot_id"),
        ("panel_member_id", "study_panel_members", "panel_member_id"),
        ("persona_id", "study_panel_members", "persona_id"),
        ("persona_version_id", "study_panel_members", "persona_version_id"),
        ("persona_type", "study_panel_members", "persona_type"),
        ("persona_id", "personas", "id"),
        ("persona_version_id", "persona_versions", "id"),
    },
    "findings": {("study_run_id", "study_runs", "id")},
    "finding_links": {
        ("finding_id", "findings", "id"),
        ("response_id", "persona_responses", "id"),
        ("evidence_id", "evidence_items", "id"),
    },
    "report_versions": {
        ("report_id", "user_reports", "id"),
        ("study_run_id", "study_runs", "id"),
        ("study_run_id", "study_panel_snapshots", "study_run_id"),
        ("panel_snapshot_id", "study_panel_snapshots", "id"),
    },
    "report_localization_jobs": {
        ("localization_id", "report_localizations", "id"),
        ("study_run_id", "study_runs", "id"),
        ("report_version_id", "report_versions", "id"),
    },
    "legacy_import_items": {
        ("batch_id", "legacy_import_batches", "id"),
        ("revalidated_account_snapshot_id", "source_snapshots", "id"),
        ("imported_persona_id", "personas", "id"),
        ("imported_persona_version_id", "persona_versions", "id"),
    },
    "legacy_import_reviews": {
        ("batch_id", "legacy_import_batches", "id"),
        ("reviewer_user_id", "app_users", "id"),
    },
    "legacy_persona_provenance": {
        ("batch_id", "legacy_import_batches", "id"),
        ("item_id", "legacy_import_items", "id"),
        ("persona_id", "personas", "id"),
        ("persona_version_id", "persona_versions", "id"),
    },
}

EXPECTED_UNIQUE_CONSTRAINTS = {
    "study_runs": {("user_id", "idempotency_key")},
    "study_steps": {("idempotency_key",), ("study_run_id", "step_name")},
    "provider_calls": {("idempotency_key",)},
    "usage_ledger": {("provider_call_id", "attempt_no")},
    "source_snapshots": {
        ("source_platform", "source_type", "source_object_id", "content_hash")
    },
    "study_source_observations": {
        ("study_run_id", "source_snapshot_id", "direction_id")
    },
    "evidence_items": {("evidence_type", "source_snapshot_id", "content_hash")},
    "study_candidates": {("study_run_id", "source_platform", "source_account_id")},
    "personas": {("source_platform", "source_account_id")},
    "persona_versions": {
        ("persona_id", "version_no"),
        ("persona_id", "evidence_digest"),
    },
    "study_panel_snapshots": {("study_run_id",)},
    "study_panel_members": {
        ("panel_snapshot_id", "panel_member_id"),
        ("panel_snapshot_id", "persona_id"),
    },
    "study_persona_profiles": {
        ("study_run_id", "source_account_id"),
        ("study_run_id", "discovered_sequence"),
    },
    "persona_responses": {("study_run_id", "panel_member_id")},
    "report_versions": {
        ("report_id", "version_no"),
        ("study_run_id",),
    },
    "legacy_import_batches": {("source_db_hash",)},
    "legacy_import_items": {("batch_id", "source_ref_hash")},
}

LEGACY_SCHEMA = """
CREATE TABLE app_users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  is_verified INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE email_tokens (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  token TEXT NOT NULL,
  purpose TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  used_at TEXT
);
CREATE TABLE sessions (
  token TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
CREATE TABLE user_reports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  query TEXT NOT NULL,
  report_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);
"""


def table_names(con):
    return [
        row[0]
        for row in con.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]


def migration_versions(con):
    if "schema_migrations" not in table_names(con):
        return []
    return [row[0] for row in con.execute(
        "SELECT version FROM schema_migrations ORDER BY version"
    )]


def table_columns(con, table):
    return [row[1] for row in con.execute(f"PRAGMA table_info({table})")]


def explicit_indexes(con):
    result = set()
    rows = con.execute(
        "SELECT tbl_name,name FROM sqlite_master "
        "WHERE type='index' AND sql IS NOT NULL"
    )
    for table, name in rows:
        columns = tuple(row[2] for row in con.execute(f"PRAGMA index_info({name})"))
        result.add((table, columns))
    return result


def foreign_keys(con, table):
    return {
        (row[3], row[2], row[4])
        for row in con.execute(f"PRAGMA foreign_key_list({table})")
    }


def unique_constraints(con, table):
    result = set()
    for row in con.execute(f"PRAGMA index_list({table})"):
        if row[2] and row[3] == "u":
            result.add(tuple(
                item[2] for item in con.execute(f"PRAGMA index_info({row[1]})")
            ))
    return result


def create_legacy_fixture(path):
    con = sqlite3.connect(path)
    try:
        con.executescript(LEGACY_SCHEMA)
        con.execute(
            "INSERT INTO app_users(id,email,password_hash,is_verified,created_at) "
            "VALUES(1,'fixture@example.invalid','fixture-hash',1,'2026-01-01T00:00:00Z')"
        )
        con.execute(
            "INSERT INTO user_reports(id,user_id,query,report_json,created_at) "
            "VALUES(7,1,'anonymous fixture','{\"fixture\":true}',"
            "'2026-01-01T00:00:00Z')"
        )
        con.commit()
    finally:
        con.close()


def run_tests():
    results = []

    def check(name, got, want):
        ok = got == want
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
        if not ok:
            print(f"      got : {got!r}")
            print(f"      want: {want!r}")
        results.append(ok)

    def check_integrity_error(name, operation):
        try:
            operation()
        except sqlite3.IntegrityError:
            check(name, True, True)
        else:
            check(name, False, True)

    def check_integrity_error_atomic(name, con, operation):
        """Assert rejection without letting a missing trigger corrupt later cases."""
        con.execute("SAVEPOINT expected_rejection")
        try:
            operation()
        except sqlite3.IntegrityError:
            check(name, True, True)
        else:
            check(name, False, True)
        finally:
            con.execute("ROLLBACK TO expected_rejection")
            con.execute("RELEASE expected_rejection")

    def check_success_atomic(name, con, operation):
        """Assert acceptance while rolling the scenario back for isolation."""
        con.execute("SAVEPOINT expected_acceptance")
        try:
            operation()
        except sqlite3.Error:
            check(name, False, True)
        else:
            check(name, True, True)
        finally:
            con.execute("ROLLBACK TO expected_acceptance")
            con.execute("RELEASE expected_acceptance")

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    temp_root = os.path.join(repo_root, ".local")
    os.makedirs(temp_root, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="mp-research-schema-", dir=temp_root
    ) as tmp_dir:
        db_path = os.path.join(tmp_dir, "app.db")
        create_legacy_fixture(db_path)
        os.environ["APP_DB"] = db_path

        from api import db

        db.init_db()
        db.init_db()
        con = db.connect()
        try:
            check(
                "row factory",
                isinstance(con.execute("SELECT 1").fetchone(), sqlite3.Row),
                True,
            )
            check("wal", con.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            check("foreign keys", con.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            check("busy timeout", con.execute("PRAGMA busy_timeout").fetchone()[0], 5000)
            check(
                "migration versions",
                migration_versions(con),
                [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
            )
            check("idempotent schema", table_names(con), EXPECTED_TABLES)

            legacy_user = con.execute(
                "SELECT id,email,password_hash,is_verified,created_at "
                "FROM app_users WHERE id=1"
            ).fetchone()
            check("legacy auth record preserved", tuple(legacy_user) if legacy_user else None, (
                1, "fixture@example.invalid", "fixture-hash", 1,
                "2026-01-01T00:00:00Z",
            ))
            legacy_report = con.execute(
                "SELECT id,user_id,query,report_json,created_at "
                "FROM user_reports WHERE id=7"
            ).fetchone()
            check("legacy report preserved", tuple(legacy_report) if legacy_report else None, (
                7, 1, "anonymous fixture", '{"fixture":true}',
                "2026-01-01T00:00:00Z",
            ))

            counts = {
                table: con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in RESEARCH_TABLES
                if table in table_names(con)
            }
            expected_initial_counts = {table: 0 for table in RESEARCH_TABLES}
            expected_initial_counts["run_authority_source_registry"] = len(
                RUN_AUTHORITY_SOURCE_KINDS
            )
            expected_initial_counts["run_authority_source_contracts"] = len(
                RUN_AUTHORITY_SOURCE_KINDS
            )
            check("research tables initially empty", counts, expected_initial_counts)
            check("migration columns", {
                table: table_columns(con, table) for table in EXPECTED_COLUMNS
            }, EXPECTED_COLUMNS)
            check(
                "v5 run protocol columns",
                {
                    table: table_columns(con, table)
                    for table in RUN_V5_EXPECTED_COLUMNS
                },
                RUN_V5_EXPECTED_COLUMNS,
            )
            if "run_authority_source_registry" in table_names(con):
                registered_source_kinds = {
                    row[0]
                    for row in con.execute(
                        "SELECT source_kind FROM run_authority_source_registry"
                    )
                }
            else:
                registered_source_kinds = set()
            check(
                "run authority source registry is exhaustive",
                registered_source_kinds,
                RUN_AUTHORITY_SOURCE_KINDS,
            )
            registered_pre_seal_kinds = {
                row[0]
                for row in con.execute(
                    "SELECT source_kind FROM run_authority_source_registry "
                    "WHERE pre_seal=1"
                )
            }
            check(
                "run authority pre-seal source set is exact",
                registered_pre_seal_kinds,
                RUN_AUTHORITY_PRE_SEAL_SOURCE_KINDS,
            )
            registry_is_executable = False
            if {
                "run_authority_source_registry",
                "run_authority_source_contracts",
            }.issubset(table_names(con)):
                registry_rows = con.execute(
                    """
                    SELECT r.source_kind,r.business_table,r.source_id_column,
                           c.allowed_predecessor_contract_json,
                           c.allowed_authority_transition_contract_json,
                           c.spoof_crash_contract_version
                    FROM run_authority_source_registry r
                    JOIN run_authority_source_contracts c
                      ON c.source_kind=r.source_kind
                    """
                ).fetchall()
                registry_is_executable = (
                    len(registry_rows) == len(RUN_AUTHORITY_SOURCE_KINDS)
                    and all(
                        row[1] in table_names(con)
                        and row[2] in table_columns(con, row[1])
                        and isinstance(json.loads(row[3]), list)
                        and len(json.loads(row[3])) > 0
                        and isinstance(json.loads(row[4]), list)
                        and len(json.loads(row[4])) > 0
                        and bool(row[5])
                        for row in registry_rows
                    )
                )
            check("run authority source registry is executable", registry_is_executable, True)
            check("research indexes", explicit_indexes(con), EXPECTED_INDEXES)
            check("research foreign keys", {
                table: foreign_keys(con, table) for table in EXPECTED_FOREIGN_KEYS
            }, EXPECTED_FOREIGN_KEYS)
            check("research unique constraints", {
                table: unique_constraints(con, table)
                for table in EXPECTED_UNIQUE_CONSTRAINTS
            }, EXPECTED_UNIQUE_CONSTRAINTS)

            if all(table in table_names(con) for table in RESEARCH_TABLES):
                check_integrity_error(
                    "foreign key enforced",
                    lambda: con.execute(
                        "INSERT INTO study_drafts "
                        "(id,user_id,status,query,created_at,updated_at) "
                        "VALUES('bad-fk',999,'planning','q','t','t')"
                    ),
                )
                check_integrity_error(
                    "draft status constrained",
                    lambda: con.execute(
                        "INSERT INTO study_drafts "
                        "(id,user_id,status,query,created_at,updated_at) "
                        "VALUES('bad-status',1,'invalid','q','t','t')"
                    ),
                )
                con.execute(
                    "INSERT INTO study_drafts "
                    "(id,user_id,status,query,created_at,updated_at) "
                    "VALUES('draft-1',1,'confirmed','q','t','t')"
                )
                check_integrity_error(
                    "run status constrained",
                    lambda: con.execute(
                        "INSERT INTO study_runs "
                        "(id,user_id,draft_id,idempotency_key,status,plan_json,"
                        "config_version,execution_mode,created_at,updated_at) "
                        "VALUES('bad-run-status',1,'draft-1','bad-run-status','invalid',"
                        "'{}','v1','fixture','t','t')"
                    ),
                )
                check_integrity_error(
                    "execution mode constrained",
                    lambda: con.execute(
                        "INSERT INTO study_runs "
                        "(id,user_id,draft_id,idempotency_key,status,plan_json,"
                        "config_version,execution_mode,created_at,updated_at) "
                        "VALUES('bad-mode',1,'draft-1','bad-mode','queued','{}','v1',"
                        "'mock','t','t')"
                    ),
                )
                con.execute(
                    "INSERT INTO study_runs "
                    "(id,user_id,draft_id,idempotency_key,status,plan_json,"
                    "config_version,execution_mode,created_at,updated_at) "
                    "VALUES('run-1',1,'draft-1','run-key','queued','{}','v1',"
                    "'fixture','t','t')"
                )
                check_integrity_error(
                    "run idempotency constrained",
                    lambda: con.execute(
                        "INSERT INTO study_runs "
                        "(id,user_id,draft_id,idempotency_key,status,plan_json,"
                        "config_version,execution_mode,created_at,updated_at) "
                        "VALUES('run-2',1,'draft-1','run-key','queued','{}','v1',"
                        "'fixture','t','t')"
                    ),
                )
                check_integrity_error(
                    "step status constrained",
                    lambda: con.execute(
                        "INSERT INTO study_steps "
                        "(id,study_run_id,step_name,status,idempotency_key,created_at,updated_at) "
                        "VALUES('bad-step','run-1','collect','invalid','bad-step','t','t')"
                    ),
                )
                con.execute(
                    "INSERT INTO study_steps "
                    "(id,study_run_id,step_name,status,idempotency_key,created_at,updated_at) "
                    "VALUES('step-1','run-1','collect','pending','step-key','t','t')"
                )
                con.execute(
                    "INSERT INTO provider_calls "
                    "(id,study_run_id,idempotency_key,stage,provider,operation,"
                    "request_hash,status) "
                    "VALUES('call-1','run-1','call-key','collection','fixture',"
                    "'fetch','hash','completed')"
                )
                con.execute(
                    "INSERT INTO usage_ledger "
                    "(id,study_run_id,provider_call_id,attempt_no,stage,provider,"
                    "operation,final_status,started_at) "
                    "VALUES('usage-1','run-1','call-1',1,'collection','fixture',"
                    "'fetch','completed','t')"
                )
                defaults = con.execute(
                    "SELECT s.attempt_count,p.attempt_count,u.request_units,"
                    "u.input_tokens,u.output_tokens,u.estimated_cost_microusd "
                    "FROM study_steps s,provider_calls p,usage_ledger u "
                    "WHERE s.id='step-1' AND p.id='call-1' AND u.id='usage-1'"
                ).fetchone()
                check("counter defaults", tuple(defaults), (0, 0, 0, 0, 0, 0))
                check_integrity_error(
                    "usage attempt constrained",
                    lambda: con.execute(
                        "INSERT INTO usage_ledger "
                        "(id,study_run_id,provider_call_id,attempt_no,stage,provider,"
                        "operation,final_status,started_at) "
                        "VALUES('usage-2','run-1','call-1',1,'collection','fixture',"
                        "'fetch','completed','t')"
                    ),
                )

                digest = "a" * 64
                other_digest = "b" * 64
                proof_1_identity_digest = "1" * 64
                proof_2_identity_digest = "2" * 64
                con.execute(
                    "INSERT INTO run_database_metadata VALUES(1,?,?,5,'t')",
                    ("run-db-1", digest),
                )
                check_integrity_error_atomic(
                    "run database identity rejects insert or replace",
                    con,
                    lambda: con.execute(
                        "INSERT OR REPLACE INTO run_database_metadata "
                        "VALUES(1,'run-db-replaced',?,5,'t2')",
                        (digest,),
                    ),
                )
                con.execute(
                    "INSERT INTO study_run_v5_controls("
                    "study_run_id,scope_id,activation_id,run_database_instance_id,"
                    "authority_database_instance_id,authority_path_digest,"
                    "config_version_digest,checkpoint_version,checkpoint_digest,"
                    "checkpoint_revision,completion_source_admission,"
                    "source_admission_seal_digest,abort_epoch,created_at,updated_at) "
                    "VALUES("
                    "'run-1','scope-1','activation-1','run-db-1',"
                    "'authority-db-1',?,?,5,?,0,'open',NULL,0,'t','t')",
                    (digest, digest, digest),
                )
                con.execute(
                    "INSERT INTO study_drafts "
                    "(id,user_id,status,query,created_at,updated_at) "
                    "VALUES('draft-2',1,'confirmed','q2','t','t')"
                )
                con.execute(
                    "INSERT INTO study_runs "
                    "(id,user_id,draft_id,idempotency_key,status,plan_json,"
                    "config_version,execution_mode,created_at,updated_at) "
                    "VALUES('run-2',1,'draft-2','run-key-2','queued','{}','v1',"
                    "'fixture','t','t')"
                )
                con.execute(
                    "INSERT INTO study_run_v5_controls("
                    "study_run_id,scope_id,activation_id,run_database_instance_id,"
                    "authority_database_instance_id,authority_path_digest,"
                    "config_version_digest,checkpoint_version,checkpoint_digest,"
                    "checkpoint_revision,completion_source_admission,"
                    "source_admission_seal_digest,abort_epoch,created_at,updated_at) "
                    "VALUES("
                    "'run-2','scope-1','activation-2','run-db-1',"
                    "'authority-db-1',?,?,5,?,0,'open',NULL,0,'t','t')",
                    (digest, digest, digest),
                )
                con.execute(
                    "INSERT INTO study_drafts "
                    "(id,user_id,status,query,created_at,updated_at) "
                    "VALUES('draft-3',1,'confirmed','q3','t','t')"
                )
                con.execute(
                    "INSERT INTO study_runs "
                    "(id,user_id,draft_id,idempotency_key,status,plan_json,"
                    "config_version,execution_mode,created_at,updated_at) "
                    "VALUES('run-3',1,'draft-3','run-key-3','queued','{}','v1',"
                    "'fixture','t','t')"
                )
                con.execute(
                    "INSERT INTO study_run_v5_controls("
                    "study_run_id,scope_id,activation_id,run_database_instance_id,"
                    "authority_database_instance_id,authority_path_digest,"
                    "config_version_digest,checkpoint_version,checkpoint_digest,"
                    "checkpoint_revision,completion_source_admission,"
                    "source_admission_seal_digest,abort_epoch,created_at,updated_at) "
                    "VALUES("
                    "'run-3','scope-1','activation-3','run-db-1',"
                    "'authority-db-1',?,?,5,?,0,'open',NULL,0,'t','t')",
                    (digest, digest, digest),
                )
                for ordinal in range(4, 10):
                    con.execute(
                        "INSERT INTO study_drafts "
                        "(id,user_id,status,query,created_at,updated_at) "
                        "VALUES(?,1,'confirmed',?,'t','t')",
                        (f"draft-{ordinal}", f"q{ordinal}"),
                    )
                    con.execute(
                        "INSERT INTO study_runs "
                        "(id,user_id,draft_id,idempotency_key,status,plan_json,"
                        "config_version,execution_mode,created_at,updated_at) "
                        "VALUES(?,1,?,?,'queued','{}','v1','fixture','t','t')",
                        (
                            f"run-{ordinal}", f"draft-{ordinal}",
                            f"run-key-{ordinal}",
                        ),
                    )
                    con.execute(
                        "INSERT INTO study_run_v5_controls("
                        "study_run_id,scope_id,activation_id,run_database_instance_id,"
                        "authority_database_instance_id,authority_path_digest,"
                        "config_version_digest,checkpoint_version,checkpoint_digest,"
                        "checkpoint_revision,completion_source_admission,"
                        "source_admission_seal_digest,abort_epoch,created_at,updated_at) "
                        "VALUES("
                        "?,'scope-1',?,'run-db-1','authority-db-1',"
                        "?,?,5,?,0,'open',NULL,0,'t','t')",
                        (
                            f"run-{ordinal}", f"activation-{ordinal}",
                            digest, digest, digest,
                        ),
                    )
                con.execute(
                    "INSERT INTO run_authority_import_facts VALUES("
                    "'fact-creation-4','study_creation_intent','creation-4',?,"
                    "'run-db-1',9,'registration-4',?,'t')",
                    (digest, digest),
                )
                con.execute(
                    "INSERT INTO study_creation_intents("
                    "creation_request_id,user_id,draft_id,idempotency_key,"
                    "execution_mode,preallocated_run_id,query_text,query_digest,"
                    "plan_json,plan_digest,config_json,config_digest,locale,"
                    "target_size,preflight_registration_id,"
                    "run_database_instance_id,run_database_path,"
                    "run_database_path_digest,intent_core_digest,"
                    "run_fact_commit_id,created_at) VALUES("
                    "'creation-4',1,'draft-4','creation-key-4','fixture',"
                    "'run-4','query',?,'{}',?,'{}',?,'zh-CN',200,"
                    "'registration-4','run-db-1','pair.db',?,?,"
                    "'fact-creation-4','t')",
                    (digest, digest, digest, digest, digest),
                )
                structured_proof_digest = "c" * 64
                pricing_artifact_digest = "d" * 64
                covered_operations_digest = "e" * 64
                proof_valid_until = "2026-08-01T00:00:00Z"
                con.execute(
                    "INSERT INTO study_drafts "
                    "(id,user_id,status,query,created_at,updated_at) "
                    "VALUES('draft-10',1,'confirmed','q10','t','t')"
                )
                con.execute(
                    "INSERT INTO study_runs "
                    "(id,user_id,draft_id,idempotency_key,status,plan_json,"
                    "config_version,execution_mode,created_at,updated_at) "
                    "VALUES('run-10',1,'draft-10','run-key-10','queued','{}','v1',"
                    "'integration','t','t')"
                )
                con.execute(
                    "INSERT INTO run_authority_import_facts VALUES("
                    "'fact-creation-10','study_creation_intent','creation-10',?,"
                    "'run-db-1',9,'registration-10',?,'t')",
                    (digest, digest),
                )
                con.execute(
                    "INSERT INTO study_creation_intents("
                    "creation_request_id,user_id,draft_id,idempotency_key,"
                    "execution_mode,preallocated_run_id,query_text,query_digest,"
                    "plan_json,plan_digest,config_json,config_digest,locale,"
                    "target_size,preflight_registration_id,"
                    "run_database_instance_id,run_database_path,"
                    "run_database_path_digest,intent_core_digest,"
                    "run_fact_commit_id,created_at) VALUES("
                    "'creation-10',1,'draft-10','creation-key-10','integration',"
                    "'run-10','query',?,'{}',?,'{}',?,'zh-CN',200,"
                    "'registration-10','run-db-1','pair.db',?,?,"
                    "'fact-creation-10','t')",
                    (digest, digest, digest, digest, digest),
                )

                def insert_structured_receipt(startup_horizon_seconds=600):
                    con.execute(
                        "INSERT INTO study_activation_receipt_imports("
                        "activation_receipt_id,creation_request_id,activation_id,"
                        "preallocated_run_id,scope_id,registration_id,"
                        "authority_database_instance_id,authority_database_path,"
                        "authority_path_digest,authority_event_id,"
                        "authority_event_sequence,authority_event_digest,"
                        "authority_batch_id,authority_batch_digest,config_digest,"
                        "valid_until,receipt_core_digest,created_at,"
                        "preflight_proof_digest,pricing_version_id,"
                        "pricing_artifact_digest,pricing_captured_at,"
                        "billing_finality_coverage,covered_operations_digest,"
                        "startup_horizon_policy,startup_horizon_seconds) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            "receipt-10", "creation-10", "activation-10", "run-10",
                            "scope-1", "registration-10", "authority-db-1",
                            "authority.db", digest, "event-10", 10, digest,
                            digest, digest, digest, proof_valid_until, digest,
                            "2026-07-30T00:00:00Z", structured_proof_digest,
                            "pricing-v1", pricing_artifact_digest,
                            "2026-07-30T00:00:00Z",
                            "certified_maximum_through_billing_terminal",
                            covered_operations_digest, "study_creation_startup:v1",
                            startup_horizon_seconds,
                        ),
                    )

                check_integrity_error_atomic(
                    "activation receipt rejects a noncanonical startup horizon",
                    con,
                    lambda: insert_structured_receipt(601),
                )
                insert_structured_receipt()

                def insert_structured_control(proof_digest=structured_proof_digest):
                    con.execute(
                        "INSERT INTO study_run_v5_controls("
                        "study_run_id,scope_id,activation_id,run_database_instance_id,"
                        "authority_database_instance_id,authority_path_digest,"
                        "config_version_digest,checkpoint_version,checkpoint_digest,"
                        "checkpoint_revision,completion_source_admission,"
                        "source_admission_seal_digest,abort_epoch,created_at,updated_at,"
                        "activation_receipt_id,preflight_proof_digest,"
                        "pricing_version_id,pricing_artifact_digest,proof_valid_until) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            "run-10", "scope-1", "activation-10", "run-db-1",
                            "authority-db-1", digest, digest, 5, digest, 0, "open",
                            None, 0, "t", "t", "receipt-10", proof_digest,
                            "pricing-v1", pricing_artifact_digest, proof_valid_until,
                        ),
                    )

                check_integrity_error_atomic(
                    "nonfixture run control rejects a mismatched preflight proof",
                    con,
                    lambda: insert_structured_control(other_digest),
                )
                insert_structured_control()
                check_integrity_error_atomic(
                    "run control preflight proof identity is immutable",
                    con,
                    lambda: con.execute(
                        "UPDATE study_run_v5_controls SET preflight_proof_digest=? "
                        "WHERE study_run_id='run-10'",
                        (other_digest,),
                    ),
                )
                check_integrity_error_atomic(
                    "promoted creation outcome rejects another run activation",
                    con,
                    lambda: con.execute(
                        "INSERT INTO study_creation_intent_outcomes VALUES("
                        "'outcome-wrong-activation','creation-4','promoted',"
                        "'activation-5','promotion-4',NULL,'t')"
                    ),
                )
                check_success_atomic(
                    "promoted creation outcome accepts its preallocated run activation",
                    con,
                    lambda: con.execute(
                        "INSERT INTO study_creation_intent_outcomes VALUES("
                        "'outcome-correct-activation','creation-4','promoted',"
                        "'activation-4','promotion-4',NULL,'t')"
                    ),
                )
                check_integrity_error_atomic(
                    "non-promoted creation outcome rejects activation identity",
                    con,
                    lambda: con.execute(
                        "INSERT INTO study_creation_intent_outcomes VALUES("
                        "'outcome-nonpromoted-activation','creation-4',"
                        "'configuration_expired','activation-4',NULL,'expired','t')"
                    ),
                )
                check_integrity_error(
                    "run database identity is immutable",
                    lambda: con.execute(
                        "UPDATE run_database_metadata "
                        "SET database_instance_id='changed' WHERE singleton=1"
                    ),
                )
                check_integrity_error(
                    "v5 run activation identity is immutable",
                    lambda: con.execute(
                        "UPDATE study_run_v5_controls SET activation_id='changed' "
                        "WHERE study_run_id='run-1'"
                    ),
                )
                check_integrity_error_atomic(
                    "v5 run controls reject insert or replace",
                    con,
                    lambda: con.execute(
                        "INSERT OR REPLACE INTO study_run_v5_controls("
                        "study_run_id,scope_id,activation_id,run_database_instance_id,"
                        "authority_database_instance_id,authority_path_digest,"
                        "config_version_digest,checkpoint_version,checkpoint_digest,"
                        "checkpoint_revision,completion_source_admission,"
                        "source_admission_seal_digest,abort_epoch,created_at,updated_at) "
                        "VALUES("
                        "'run-1','replacement-scope','replacement-activation',"
                        "'run-db-1','replacement-authority',?,?,5,?,0,'open',NULL,"
                        "0,'t2','t2')",
                        (digest, digest, digest),
                    ),
                )
                check_integrity_error(
                    "completion seal requires a digest",
                    lambda: con.execute(
                        "UPDATE study_run_v5_controls "
                        "SET completion_source_admission='sealed',updated_at='t2' "
                        "WHERE study_run_id='run-1'"
                    ),
                )
                if "checkpoint_revision" in table_columns(
                    con, "study_run_v5_controls"
                ):
                    check_integrity_error_atomic(
                        "pre-seal checkpoint update requires a monotonic CAS revision",
                        con,
                        lambda: con.execute(
                            "UPDATE study_run_v5_controls SET checkpoint_digest=?,"
                            "updated_at='t2' WHERE study_run_id='run-4'",
                            (other_digest,),
                        ),
                    )
                    check_success_atomic(
                        "pre-seal checkpoint update accepts the next CAS revision",
                        con,
                        lambda: con.execute(
                            "UPDATE study_run_v5_controls SET checkpoint_digest=?,"
                            "checkpoint_revision=1,updated_at='t2' "
                            "WHERE study_run_id='run-4'",
                            (other_digest,),
                        ),
                    )
                check_integrity_error(
                    "source registry is immutable",
                    lambda: con.execute(
                        "UPDATE run_authority_source_registry "
                        "SET business_table='changed' "
                        "WHERE source_kind='run_close_intent.v1'"
                    ),
                )
                check_integrity_error_atomic(
                    "source registry rejects insert or replace",
                    con,
                    lambda: con.execute(
                        "INSERT OR REPLACE INTO run_authority_source_registry VALUES("
                        "'run_close_intent.v1','changed','close_intent_id',"
                        "'changed:v1','run_canonical_import',1,'changed:v1')"
                    ),
                )
                check_integrity_error(
                    "provider call generation is nonnegative",
                    lambda: con.execute(
                        "INSERT INTO provider_call_intents VALUES("
                        "'provider-intent-bad','call-1','run-1','activation-1',"
                        "'work-1',-1,0,?,?,0,'t')",
                        (digest, digest),
                    ),
                )
                check_integrity_error_atomic(
                    "provider call intent rejects cross-run identity",
                    con,
                    lambda: con.execute(
                        "INSERT INTO provider_call_intents VALUES("
                        "'provider-intent-cross','call-1','run-2','activation-2',"
                        "'work-cross',0,0,?,?,0,'t')",
                        (digest, digest),
                    ),
                )
                con.execute(
                    "INSERT INTO provider_call_intents VALUES("
                    "'provider-intent-1','call-1','run-1','activation-1',"
                    "'work-1',0,0,?,?,0,'t')",
                    (digest, digest),
                )
                check_integrity_error(
                    "provider call intent is append only",
                    lambda: con.execute(
                        "DELETE FROM provider_call_intents "
                        "WHERE provider_call_intent_id='provider-intent-1'"
                    ),
                )

                con.execute(
                    "INSERT INTO blocking_obligations VALUES("
                    "'obligation-1','run-1','activation-1','collection',"
                    "'source_technical_limit','service_recovery_required',"
                    "'source-1',?,0,?,10,1,'t')",
                    (digest, digest),
                )
                check_integrity_error(
                    "first obligation transition must open",
                    lambda: con.execute(
                        "INSERT INTO blocking_obligation_transitions VALUES("
                        "'obligation-1',1,'absent','resolved','none','done',"
                        "'transition-bad',?,'t')",
                        (digest,),
                    ),
                )
                con.execute(
                    "INSERT INTO blocking_obligation_transitions VALUES("
                    "'obligation-1',1,'absent','open','none','source_limited',"
                    "'transition-1',?,'t')",
                    (digest,),
                )
                con.execute(
                    "INSERT INTO blocking_obligation_transitions VALUES("
                    "'obligation-1',2,'open','resolved','source_limited','done',"
                    "'transition-2',?,'t')",
                    (digest,),
                )
                check_integrity_error(
                    "terminal obligation cannot transition again",
                    lambda: con.execute(
                        "INSERT INTO blocking_obligation_transitions VALUES("
                        "'obligation-1',3,'resolved','open','done','reopened',"
                        "'transition-3',?,'t')",
                        (digest,),
                    ),
                )
                check_integrity_error(
                    "obligation transitions are immutable",
                    lambda: con.execute(
                        "UPDATE blocking_obligation_transitions "
                        "SET to_phase='changed' "
                        "WHERE obligation_id='obligation-1' "
                        "AND transition_sequence=1"
                    ),
                )

                con.execute(
                    "INSERT INTO blocking_obligations VALUES("
                    "'obligation-recovery','run-1','activation-1','collection',"
                    "'budget_authority_recovery','budget_authority_recovery_required',"
                    "'recovery-intent-1',?,0,?,1,2,'t')",
                    (digest, digest),
                )
                con.execute(
                    "INSERT INTO blocking_obligation_transitions VALUES("
                    "'obligation-recovery',1,'absent','open','none','recovering',"
                    "'transition-recovery-open',?,'t')",
                    (digest,),
                )
                check_integrity_error_atomic(
                    "completion seal rejects open authority recovery",
                    con,
                    lambda: con.execute(
                        "UPDATE study_run_v5_controls SET "
                        "completion_source_admission='sealed',"
                        "source_admission_seal_digest=?,updated_at='t2' "
                        "WHERE study_run_id='run-1'",
                        (digest,),
                    ),
                )
                con.execute(
                    "INSERT INTO blocking_obligation_transitions VALUES("
                    "'obligation-recovery',2,'open','resolved','recovering','done',"
                    "'transition-recovery-resolved',?,'t')",
                    (digest,),
                )
                for fact_id, source_kind, source_id, source_core_digest in (
                    (
                        "fact-recovery-intent-1",
                        "authority_recovery_intent",
                        "recovery-intent-1",
                        digest,
                    ),
                    (
                        "fact-recovery-transition-1",
                        "budget_obligation_transition_receipt",
                        "recovery-transition-1",
                        "d" * 64,
                    ),
                    (
                        "fact-recovery-final-1",
                        "budget_authority_ack_import_receipt",
                        "recovery-final-1",
                        "e" * 64,
                    ),
                ):
                    con.execute(
                        "INSERT INTO run_authority_import_facts VALUES("
                        "?,?,?,?, 'run-db-1',9,'activation-1',?,'t')",
                        (
                            fact_id, source_kind, source_id,
                            source_core_digest, digest,
                        ),
                    )
                con.execute(
                    "INSERT INTO authority_recovery_intents VALUES("
                    "'recovery-intent-1','run-1','activation-1',?,?,'fact-recovery-intent-1','t')",
                    (digest, digest),
                )
                con.execute(
                    "INSERT INTO budget_obligation_transition_receipts VALUES("
                    "'recovery-transition-1','run-1','activation-1',"
                    "'recovery-intent-1',?,?,'fact-recovery-transition-1','t')",
                    (digest, "d" * 64),
                )
                con.execute(
                    "INSERT INTO budget_authority_ack_import_receipts VALUES("
                    "'recovery-final-1','run-1','activation-1',"
                    "'recovery-intent-1',?,?,'fact-recovery-final-1','t')",
                    (digest, "e" * 64),
                )

                check_integrity_error_atomic(
                    "terminal commit requires sealed proven predecessor",
                    con,
                    lambda: con.execute(
                        "INSERT INTO run_terminal_state_commits VALUES("
                        "'terminal-open','run-1','activation-1','cancelled',"
                        "'user_cancel',?,NULL,?,?,?,'t')",
                        (digest, digest, digest, digest),
                    ),
                )

                check_integrity_error(
                    "completion proof rejects spend above seven dollars",
                    lambda: con.execute(
                        "INSERT INTO budget_completion_proofs VALUES("
                        "'proof-over','scope-1','run-1','activation-1',1,1,"
                        "0,0,7000001,?,?,?,?,?,?,?,7000001,7000001,1,?,?,'t')",
                        (digest,) * 9,
                    ),
                )

                con.execute(
                    "INSERT INTO run_authority_import_facts VALUES("
                    "'fact-close-1','run_close_intent.v1','close-1',?,"
                    "'run-db-1',9,'activation-1',?,'t')",
                    (digest, digest),
                )
                check_integrity_error(
                    "close kind is constrained",
                    lambda: con.execute(
                        "INSERT INTO run_close_intents VALUES("
                        "'close-1','run-1','activation-1','scope-1','run-db-1',"
                        "'collection','post_cap',5,?,'trigger-1',?,?,?,?,?,1,?,0,?,"
                        "'fact-close-1','t')",
                        (digest,) * 8,
                    ),
                )
                con.execute(
                    "INSERT INTO run_close_intents VALUES("
                    "'close-1','run-1','activation-1','scope-1','run-db-1',"
                    "'collection','target_reached',5,?,'trigger-1',?,?,?,?,?,1,?,0,?,"
                    "'fact-close-1','t')",
                    (digest,) * 8,
                )
                check_integrity_error(
                    "close intent is append only",
                    lambda: con.execute(
                        "UPDATE run_close_intents SET close_kind='evidence_exhausted' "
                        "WHERE close_intent_id='close-1'"
                    ),
                )

                con.execute(
                    "INSERT INTO verified_user_action_receipts VALUES("
                    "'cancel-receipt-1','run-1','activation-1','user_cancel',"
                    "?,NULL,NULL,'t')",
                    (digest,),
                )
                con.execute(
                    "INSERT INTO run_authority_import_facts VALUES("
                    "'fact-abort-cancel','run_abort_intent.v1','abort-cancel',?,"
                    "'run-db-1',9,'activation-1',?,'t')",
                    (digest, digest),
                )
                con.execute(
                    "INSERT INTO run_abort_intents("
                    "abort_intent_id,study_run_id,activation_id,scope_id,"
                    "run_database_instance_id,abort_episode_key,abort_kind,"
                    "requested_terminal_class,checkpoint_version,checkpoint_digest,"
                    "blocking_obligation_set_digest,authority_ancestor_sequence,"
                    "authority_ancestor_digest,recovery_generation,"
                    "verified_user_action_receipt_id,local_failure_fact_id,"
                    "abort_source_core_digest,run_fact_commit_id,created_at"
                    ") VALUES("
                    "'abort-cancel','run-1','activation-1','scope-1','run-db-1',"
                    "'run_terminal_abort','user_cancel','cancelled',5,?,?,1,?,0,"
                    "'cancel-receipt-1',NULL,?,'fact-abort-cancel','t')",
                    (digest, digest, digest, digest),
                )
                con.execute(
                    "INSERT INTO local_failure_facts VALUES("
                    "'local-failure-2','run-2','activation-2',"
                    "'verified_internal_invariant_failure',?,'t')",
                    (digest,),
                )
                con.execute(
                    "INSERT INTO run_authority_import_facts VALUES("
                    "'fact-abort-internal','run_abort_intent.v1','abort-internal',?,"
                    "'run-db-1',9,'activation-2',?,'t')",
                    (digest, digest),
                )
                con.execute(
                    "INSERT INTO run_abort_intents("
                    "abort_intent_id,study_run_id,activation_id,scope_id,"
                    "run_database_instance_id,abort_episode_key,abort_kind,"
                    "requested_terminal_class,checkpoint_version,checkpoint_digest,"
                    "blocking_obligation_set_digest,authority_ancestor_sequence,"
                    "authority_ancestor_digest,recovery_generation,"
                    "verified_user_action_receipt_id,local_failure_fact_id,"
                    "abort_source_core_digest,run_fact_commit_id,created_at"
                    ") VALUES("
                    "'abort-internal','run-2','activation-2','scope-1','run-db-1',"
                    "'run_terminal_abort','local_fatal','fatal_internal',5,?,?,1,?,0,"
                    "NULL,'local-failure-2',?,'fact-abort-internal','t')",
                    (digest, digest, digest, digest),
                )

                def insert_barrier_fixture(
                    run_id, activation_id, suffix,
                    proof_source_set_digest=digest,
                    attempt_set_digest=digest,
                    final_budget_ack_digest=digest,
                    obligation_set_digest=digest,
                ):
                    barrier_id = f"barrier-{suffix}"
                    fact_id = f"fact-barrier-{suffix}"
                    con.execute(
                        "INSERT INTO run_authority_import_facts VALUES("
                        "?,'run_completion_barrier_receipt.v1',?,?,"
                        "'run-db-1',9,?,?,'t')",
                        (fact_id, barrier_id, digest, activation_id, digest),
                    )
                    con.execute(
                        "INSERT INTO run_completion_barrier_receipts("
                        "barrier_receipt_id,study_run_id,scope_id,activation_id,"
                        "run_database_instance_id,checkpoint_version,checkpoint_digest,"
                        "proof_source_set_digest,authority_ack_set_digest,"
                        "budget_final_confirmation_digest,fence_digest,watermark_digest,"
                        "attempt_set_digest,obligation_set_digest,"
                        "authority_ancestor_sequence,authority_ancestor_digest,"
                        "barrier_core_digest,run_fact_commit_id,created_at"
                        ") VALUES(?,?,?,?,?,5,?,?,?,?,?,?,?,?,1,?,?,?,'t')",
                        (
                            barrier_id, run_id, "scope-1", activation_id, "run-db-1",
                            digest, proof_source_set_digest, digest,
                            final_budget_ack_digest, digest, digest,
                            attempt_set_digest, obligation_set_digest,
                            digest, digest, fact_id,
                        ),
                    )

                insert_barrier_fixture("run-1", "activation-1", "1")
                insert_barrier_fixture("run-2", "activation-2", "2")
                con.execute(
                    "INSERT INTO run_authority_import_facts VALUES("
                    "'fact-close-after-seal','run_close_intent.v1',"
                    "'close-after-seal',?,'run-db-1',9,'activation-3',?,'t')",
                    (digest, digest),
                )

                con.execute(
                    "INSERT INTO run_authority_import_facts VALUES("
                    "'fact-close-stale','run_close_intent.v1','close-stale',?,"
                    "'run-db-1',9,'activation-4',?,'t')",
                    (digest, digest),
                )
                if "checkpoint_revision" in table_columns(
                    con, "study_run_v5_controls"
                ):
                    con.execute(
                        "UPDATE study_run_v5_controls SET checkpoint_digest=?,"
                        "checkpoint_revision=1,updated_at='t2' "
                        "WHERE study_run_id='run-4'",
                        (other_digest,),
                    )
                    check_integrity_error_atomic(
                        "pre-seal checkpoint update rejects a stale CAS revision",
                        con,
                        lambda: con.execute(
                            "UPDATE study_run_v5_controls SET checkpoint_digest=?,"
                            "checkpoint_revision=1,updated_at='t3' "
                            "WHERE study_run_id='run-4'",
                            ("c" * 64,),
                        ),
                    )
                else:
                    con.execute(
                        "UPDATE study_run_v5_controls SET checkpoint_digest=?,"
                        "updated_at='t2' WHERE study_run_id='run-4'",
                        (other_digest,),
                    )
                check_integrity_error_atomic(
                    "close intent rejects stale checkpoint provenance",
                    con,
                    lambda: con.execute(
                        "INSERT INTO run_close_intents VALUES("
                        "'close-stale','run-4','activation-4','scope-1',"
                        "'run-db-1','collection','target_reached',5,?,'trigger-4',"
                        "?,?,?,?,?,1,?,0,?,'fact-close-stale','t')",
                        (digest,) * 8,
                    ),
                )

                con.execute(
                    "UPDATE study_run_v5_controls SET "
                    "completion_source_admission='sealed',"
                    "source_admission_seal_digest=?,updated_at='t2' "
                    "WHERE study_run_id='run-1'",
                    (digest,),
                )
                con.execute(
                    "UPDATE study_run_v5_controls SET "
                    "completion_source_admission='sealed',"
                    "source_admission_seal_digest=?,updated_at='t2' "
                    "WHERE study_run_id='run-5'",
                    (digest,),
                )
                for ordinal in (6, 7):
                    con.execute(
                        "UPDATE study_run_v5_controls SET "
                        "completion_source_admission='sealed',"
                        "source_admission_seal_digest=?,updated_at='t2' "
                        "WHERE study_run_id=?",
                        (digest, f"run-{ordinal}"),
                    )
                insert_barrier_fixture("run-6", "activation-6", "6")
                check_integrity_error_atomic(
                    "sealed run freezes checkpoint identity",
                    con,
                    lambda: con.execute(
                        "UPDATE study_run_v5_controls SET checkpoint_digest=?,"
                        "updated_at='t3' WHERE study_run_id='run-5'",
                        (other_digest,),
                    ),
                )
                con.execute(
                    "UPDATE study_run_v5_controls SET "
                    "completion_source_admission='sealed',"
                    "source_admission_seal_digest=?,updated_at='t2' "
                    "WHERE study_run_id='run-2'",
                    (digest,),
                )
                con.execute(
                    "UPDATE study_run_v5_controls SET "
                    "completion_source_admission='sealed',"
                    "source_admission_seal_digest=?,updated_at='t2' "
                    "WHERE study_run_id='run-3'",
                    (digest,),
                )
                check_integrity_error(
                    "completion source admission cannot reopen",
                    lambda: con.execute(
                        "UPDATE study_run_v5_controls SET "
                        "completion_source_admission='open',"
                        "source_admission_seal_digest=NULL,updated_at='t3' "
                        "WHERE study_run_id='run-1'"
                    ),
                )
                check_integrity_error(
                    "sealed run rejects a new pre-seal import fact",
                    lambda: con.execute(
                        "INSERT INTO run_authority_import_facts VALUES("
                        "'fact-close-late','run_close_intent.v1','close-late',?,"
                        "'run-db-1',9,'activation-1',?,'t')",
                        (digest, digest),
                    ),
                )

                def insert_post_seal_abort():
                    con.execute(
                        "INSERT INTO verified_user_action_receipts VALUES("
                        "'cancel-receipt-late','run-5','activation-5',"
                        "'user_cancel',?,NULL,NULL,'t')",
                        (digest,),
                    )
                    con.execute(
                        "INSERT INTO run_authority_import_facts VALUES("
                        "'fact-abort-late','run_abort_intent.v1','abort-late',?,"
                        "'run-db-1',9,'activation-5',?,'t')",
                        (digest, digest),
                    )
                    con.execute(
                        "INSERT INTO run_abort_intents VALUES("
                        "'abort-late','run-5','activation-5','scope-1','run-db-1',"
                        "'run_terminal_abort','user_cancel','cancelled',5,?,?,1,?,0,"
                        "'cancel-receipt-late',NULL,?,'fact-abort-late','t')",
                        (digest, digest, digest, digest),
                    )

                def insert_post_seal_barrier():
                    con.execute(
                        "INSERT INTO run_authority_import_facts VALUES("
                        "'fact-barrier-late','run_completion_barrier_receipt.v1',"
                        "'barrier-late',?,'run-db-1',9,'activation-5',?,'t')",
                        (digest, digest),
                    )
                    con.execute(
                        "INSERT INTO run_completion_barrier_receipts VALUES("
                        "'barrier-late','run-5','scope-1','activation-5','run-db-1',"
                        "5,?,?,?,?,?,?,?,?,1,?,?,?,'t')",
                        (digest,) * 10 + ("fact-barrier-late",),
                    )

                check_success_atomic(
                    "sealed run permits a post-seal abort source",
                    con,
                    insert_post_seal_abort,
                )
                check_success_atomic(
                    "sealed run permits a post-seal completion barrier source",
                    con,
                    insert_post_seal_barrier,
                )
                check_integrity_error_atomic(
                    "sealed run rejects a business row whose provenance predates seal",
                    con,
                    lambda: con.execute(
                        "INSERT INTO run_close_intents VALUES("
                        "'close-after-seal','run-3','activation-3','scope-1',"
                        "'run-db-1','collection','target_reached',5,?,'trigger-3',"
                        "?,?,?,?,?,1,?,0,?,'fact-close-after-seal','t')",
                        (digest,) * 8,
                    ),
                )

                con.execute(
                    "INSERT INTO blocking_obligations VALUES("
                    "'obligation-recovery-failed','run-8','activation-8',"
                    "'collection','budget_authority_recovery',"
                    "'budget_authority_recovery_required','recovery-failed',?,"
                    "0,?,1,40,'t')",
                    (digest, digest),
                )
                con.execute(
                    "INSERT INTO blocking_obligation_transitions VALUES("
                    "'obligation-recovery-failed',1,'absent','open','none',"
                    "'recovering','recovery-failed-open',?,'t')",
                    (digest,),
                )
                con.execute(
                    "INSERT INTO blocking_obligation_transitions VALUES("
                    "'obligation-recovery-failed',2,'open','failed','recovering',"
                    "'done','recovery-failed-terminal',?,'t')",
                    (digest,),
                )
                check_integrity_error_atomic(
                    "completion seal rejects failed authority recovery",
                    con,
                    lambda: con.execute(
                        "UPDATE study_run_v5_controls SET "
                        "completion_source_admission='sealed',"
                        "source_admission_seal_digest=?,updated_at='t2' "
                        "WHERE study_run_id='run-8'",
                        (digest,),
                    ),
                )

                con.execute(
                    "INSERT INTO blocking_obligations VALUES("
                    "'obligation-recovery-unconfirmed','run-9','activation-9',"
                    "'collection','budget_authority_recovery',"
                    "'budget_authority_recovery_required','recovery-intent-9',?,"
                    "0,?,1,41,'t')",
                    (digest, digest),
                )
                con.execute(
                    "INSERT INTO blocking_obligation_transitions VALUES("
                    "'obligation-recovery-unconfirmed',1,'absent','open','none',"
                    "'recovering','recovery-unconfirmed-open',?,'t')",
                    (digest,),
                )
                con.execute(
                    "INSERT INTO blocking_obligation_transitions VALUES("
                    "'obligation-recovery-unconfirmed',2,'open','resolved',"
                    "'recovering','done','recovery-unconfirmed-resolved',?,'t')",
                    (digest,),
                )
                con.execute(
                    "INSERT INTO run_authority_import_facts VALUES("
                    "'fact-recovery-intent-9','authority_recovery_intent',"
                    "'recovery-intent-9',?,'run-db-1',9,'activation-9',?,'t')",
                    (digest, digest),
                )
                con.execute(
                    "INSERT INTO authority_recovery_intents VALUES("
                    "'recovery-intent-9','run-9','activation-9',?,?,"
                    "'fact-recovery-intent-9','t')",
                    (digest, digest),
                )
                check_integrity_error_atomic(
                    "completion seal rejects recovery without final confirmation",
                    con,
                    lambda: con.execute(
                        "UPDATE study_run_v5_controls SET "
                        "completion_source_admission='sealed',"
                        "source_admission_seal_digest=?,updated_at='t2' "
                        "WHERE study_run_id='run-9'",
                        (digest,),
                    ),
                )

                def confirm_recovery_and_seal():
                    for fact_id, source_kind, source_id, source_core_digest in (
                        (
                            "fact-recovery-transition-9",
                            "budget_obligation_transition_receipt",
                            "recovery-transition-9",
                            "d" * 64,
                        ),
                        (
                            "fact-recovery-final-9",
                            "budget_authority_ack_import_receipt",
                            "recovery-final-9",
                            "e" * 64,
                        ),
                    ):
                        con.execute(
                            "INSERT INTO run_authority_import_facts VALUES("
                            "?,?,?,?, 'run-db-1',9,'activation-9',?,'t')",
                            (
                                fact_id, source_kind, source_id,
                                source_core_digest, digest,
                            ),
                        )
                    con.execute(
                        "INSERT INTO budget_obligation_transition_receipts VALUES("
                        "'recovery-transition-9','run-9','activation-9',"
                        "'recovery-intent-9',?,?,'fact-recovery-transition-9','t')",
                        (digest, "d" * 64),
                    )
                    con.execute(
                        "INSERT INTO budget_authority_ack_import_receipts VALUES("
                        "'recovery-final-9','run-9','activation-9',"
                        "'recovery-intent-9',?,?,'fact-recovery-final-9','t')",
                        (digest, "e" * 64),
                    )
                    con.execute(
                        "UPDATE study_run_v5_controls SET "
                        "completion_source_admission='sealed',"
                        "source_admission_seal_digest=?,updated_at='t2' "
                        "WHERE study_run_id='run-9'",
                        (digest,),
                    )

                check_success_atomic(
                    "completion seal accepts fully confirmed authority recovery",
                    con,
                    confirm_recovery_and_seal,
                )

                def insert_budget_completion_proof(
                    proof_id, run_id, activation_id, import_digest,
                    barrier_digest=digest, terminal_control_digest=digest,
                    attempt_set_digest=digest,
                    final_budget_ack_digest=digest,
                ):
                    con.execute(
                        "INSERT INTO budget_completion_proofs("
                        "proof_id,scope_id,study_run_id,activation_id,fence_epoch,"
                        "fence_event_sequence,base_watermark,probe_watermark,"
                        "effective_watermark,attempt_set_digest,"
                        "historical_guard_digest,coverage_digest,barrier_digest,"
                        "terminal_control_digest,predecessor_digest,"
                        "final_budget_ack_digest,run_committed_microusd,"
                        "billed_coverage_microusd,authority_event_sequence,"
                        "authority_event_digest,import_digest,created_at"
                        ") VALUES(?,?,?,?,1,1,0,0,0,?,?,?,?,?,?,?,0,0,1,?,?,'t')",
                        (
                            proof_id, "scope-1", run_id, activation_id,
                            attempt_set_digest, digest, digest, barrier_digest,
                            terminal_control_digest, digest,
                            final_budget_ack_digest, digest,
                            import_digest,
                        ),
                    )

                check_integrity_error_atomic(
                    "completion proof requires a matching barrier",
                    con,
                    lambda: insert_budget_completion_proof(
                        "proof-no-barrier", "run-7", "activation-7",
                        "7" * 64,
                    ),
                )
                insert_barrier_fixture(
                    "run-7", "activation-7", "7",
                    proof_source_set_digest=other_digest,
                )
                check_integrity_error_atomic(
                    "completion proof binds the no-abort terminal control set",
                    con,
                    lambda: insert_budget_completion_proof(
                        "proof-wrong-no-abort-control", "run-7", "activation-7",
                        "7" * 64,
                    ),
                )
                check_success_atomic(
                    "completion proof accepts the exact no-abort control set",
                    con,
                    lambda: insert_budget_completion_proof(
                        "proof-exact-no-abort-control", "run-7", "activation-7",
                        "7" * 64, terminal_control_digest=other_digest,
                    ),
                )

                def insert_preproof_cancel_without_abort_then_proof():
                    con.execute(
                        "INSERT INTO verified_user_action_receipts VALUES("
                        "'preproof-cancel-7','run-7','activation-7',"
                        "'user_cancel',?,NULL,NULL,'t')",
                        (digest,),
                    )
                    insert_budget_completion_proof(
                        "proof-after-unbound-cancel", "run-7", "activation-7",
                        "7" * 64, terminal_control_digest=other_digest,
                    )

                check_integrity_error_atomic(
                    "pre-proof cancel requires an authority abort before proof",
                    con,
                    insert_preproof_cancel_without_abort_then_proof,
                )
                check_integrity_error_atomic(
                    "completion proof rejects a mismatched barrier digest",
                    con,
                    lambda: insert_budget_completion_proof(
                        "proof-wrong-barrier", "run-6", "activation-6",
                        "6" * 64, barrier_digest=other_digest,
                    ),
                )
                check_integrity_error_atomic(
                    "completion proof rejects a mismatched attempt set",
                    con,
                    lambda: insert_budget_completion_proof(
                        "proof-wrong-attempt-set", "run-6", "activation-6",
                        "6" * 64, attempt_set_digest=other_digest,
                    ),
                )
                check_integrity_error_atomic(
                    "completion proof rejects a mismatched final budget ack",
                    con,
                    lambda: insert_budget_completion_proof(
                        "proof-wrong-final-ack", "run-6", "activation-6",
                        "6" * 64, final_budget_ack_digest=other_digest,
                    ),
                )
                insert_post_seal_abort()
                insert_barrier_fixture("run-5", "activation-5", "5")
                check_integrity_error_atomic(
                    "completion proof binds the actual abort control set",
                    con,
                    lambda: insert_budget_completion_proof(
                        "proof-wrong-abort-set", "run-5", "activation-5",
                        "5" * 64, terminal_control_digest=other_digest,
                    ),
                )

                insert_budget_completion_proof(
                    "proof-run-1", "run-1", "activation-1",
                    proof_1_identity_digest,
                )
                insert_budget_completion_proof(
                    "proof-run-2", "run-2", "activation-2",
                    proof_2_identity_digest,
                )
                proof_6_identity_digest = "6" * 64
                insert_budget_completion_proof(
                    "proof-run-6", "run-6", "activation-6",
                    proof_6_identity_digest,
                )

                check_integrity_error_atomic(
                    "post-proof local cancel binds the exact proof identity",
                    con,
                    lambda: con.execute(
                        "INSERT INTO verified_user_action_receipts VALUES("
                        "'cancel-wrong-proof-6','run-6','activation-6',"
                        "'user_cancel',?,'proof-run-6',?,'t')",
                        (digest, other_digest),
                    ),
                )

                def insert_abort_after_proof():
                    con.execute(
                        "INSERT INTO verified_user_action_receipts VALUES("
                        "'cancel-after-proof','run-6','activation-6',"
                        "'user_cancel',?,'proof-run-6',?,'t')",
                        (digest, proof_6_identity_digest),
                    )
                    con.execute(
                        "INSERT INTO run_authority_import_facts VALUES("
                        "'fact-abort-after-proof','run_abort_intent.v1',"
                        "'abort-after-proof',?,'run-db-1',9,'activation-6',?,'t')",
                        (digest, digest),
                    )
                    con.execute(
                        "INSERT INTO run_abort_intents VALUES("
                        "'abort-after-proof','run-6','activation-6','scope-1',"
                        "'run-db-1','run_terminal_abort','user_cancel','cancelled',"
                        "5,?,?,1,?,0,'cancel-after-proof',NULL,?,"
                        "'fact-abort-after-proof','t')",
                        (digest, digest, digest, digest),
                    )

                check_integrity_error_atomic(
                    "authority-bound abort is rejected after completion proof",
                    con,
                    insert_abort_after_proof,
                )

                def insert_terminal_release_chain(
                    suffix, run_id, activation_id, terminal_status,
                    terminal_reason, budget_proof_id, proof_identity_digest,
                    checkpoint_digest=digest,
                    obligation_set_digest=digest,
                ):
                    terminal_commit_id = f"terminal-{suffix}"
                    release_id = f"release-{suffix}"
                    receipt_fact_id = f"fact-release-{suffix}"
                    con.execute(
                        "INSERT INTO run_terminal_state_commits("
                        "terminal_commit_id,study_run_id,activation_id,"
                        "terminal_status,terminal_reason,checkpoint_digest,"
                        "budget_proof_id,obligation_set_digest,"
                        "model_terminal_digest,terminal_state_digest,created_at"
                        ") VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            terminal_commit_id, run_id, activation_id,
                            terminal_status, terminal_reason, checkpoint_digest,
                            budget_proof_id, obligation_set_digest,
                            digest, digest, "t",
                        ),
                    )
                    con.execute(
                        "INSERT INTO run_authority_import_facts VALUES("
                        "?,'run_terminal_receipt',?,?,"
                        "'run-db-1',9,?,?,'t')",
                        (
                            receipt_fact_id, release_id, digest,
                            activation_id, digest,
                        ),
                    )
                    con.execute(
                        "INSERT INTO run_terminal_receipts("
                        "release_id,terminal_commit_id,study_run_id,activation_id,"
                        "terminal_state_digest,receipt_state_digest,"
                        "proof_identity_digest,run_fact_commit_id,created_at"
                        ") VALUES(?,?,?,?,?,?,?,?,?)",
                        (
                            release_id, terminal_commit_id, run_id, activation_id,
                            digest, digest, proof_identity_digest,
                            receipt_fact_id, "t",
                        ),
                    )

                check_integrity_error_atomic(
                    "cancel abort cannot terminalize as report ready",
                    con,
                    lambda: insert_terminal_release_chain(
                        "cancel-as-report", "run-1", "activation-1",
                        "report_ready", "completed", "proof-run-1",
                        proof_1_identity_digest,
                    ),
                )
                check_integrity_error_atomic(
                    "terminal commit checkpoint matches control barrier and proof",
                    con,
                    lambda: insert_terminal_release_chain(
                        "terminal-stale-checkpoint", "run-6", "activation-6",
                        "report_ready", "completed", "proof-run-6",
                        proof_6_identity_digest, checkpoint_digest=other_digest,
                    ),
                )
                check_integrity_error_atomic(
                    "terminal commit binds the frozen obligation set",
                    con,
                    lambda: insert_terminal_release_chain(
                        "terminal-wrong-obligation-set", "run-6", "activation-6",
                        "report_ready", "completed", "proof-run-6",
                        proof_6_identity_digest,
                        obligation_set_digest=other_digest,
                    ),
                )
                check_integrity_error_atomic(
                    "aborted terminal commit binds the abort obligation set",
                    con,
                    lambda: insert_terminal_release_chain(
                        "cancel-wrong-abort-obligation-set",
                        "run-1", "activation-1", "cancelled", "user_cancel",
                        "proof-run-1", proof_1_identity_digest,
                        obligation_set_digest=other_digest,
                    ),
                )

                def insert_late_cancel_and_terminal(terminal_status):
                    con.execute(
                        "INSERT INTO verified_user_action_receipts VALUES("
                        "'late-cancel-6','run-6','activation-6',"
                        "'user_cancel',?,'proof-run-6',?,'t')",
                        (other_digest, proof_6_identity_digest),
                    )
                    insert_terminal_release_chain(
                        f"late-cancel-{terminal_status}",
                        "run-6", "activation-6", terminal_status,
                        "user_cancelled" if terminal_status == "cancelled"
                        else "completed",
                        "proof-run-6", proof_6_identity_digest,
                    )

                check_integrity_error_atomic(
                    "late local cancel cannot terminalize as report ready",
                    con,
                    lambda: insert_late_cancel_and_terminal("report_ready"),
                )
                check_success_atomic(
                    "late local cancel terminalizes without a new authority abort",
                    con,
                    lambda: insert_late_cancel_and_terminal("cancelled"),
                )

                def insert_blocker_after_terminal():
                    insert_terminal_release_chain(
                        "terminal-then-blocker", "run-6", "activation-6",
                        "report_ready", "completed", "proof-run-6",
                        proof_6_identity_digest,
                    )
                    con.execute(
                        "INSERT INTO blocking_obligations VALUES("
                        "'obligation-after-terminal','run-6','activation-6',"
                        "'report','model_stage','model_required','late-model',?,"
                        "0,?,1,50,'t')",
                        (digest, digest),
                    )

                def insert_source_after_terminal():
                    insert_terminal_release_chain(
                        "terminal-then-source", "run-6", "activation-6",
                        "report_ready", "completed", "proof-run-6",
                        proof_6_identity_digest,
                    )
                    con.execute(
                        "INSERT INTO run_authority_import_facts VALUES("
                        "'fact-after-terminal','run_abort_intent.v1',"
                        "'abort-after-terminal',?,'run-db-1',9,'activation-6',?,'t')",
                        (digest, digest),
                    )

                check_integrity_error_atomic(
                    "terminal receipt rejects a new blocking obligation",
                    con,
                    insert_blocker_after_terminal,
                )
                check_integrity_error_atomic(
                    "terminal receipt rejects a new completion source fact",
                    con,
                    insert_source_after_terminal,
                )

                check_integrity_error_atomic(
                    "cancelled terminal commit and receipt require run budget drained proof",
                    con,
                    lambda: insert_terminal_release_chain(
                        "cancel-no-proof", "run-1", "activation-1",
                        "cancelled", "user_cancel", None, digest,
                    ),
                )
                check_integrity_error_atomic(
                    "verified internal fatal commit and receipt require run budget drained proof",
                    con,
                    lambda: insert_terminal_release_chain(
                        "internal-no-proof", "run-2", "activation-2",
                        "failed", "fatal_internal", None, digest,
                    ),
                )
                check_integrity_error_atomic(
                    "verified internal fatal rejects another activation budget proof",
                    con,
                    lambda: insert_terminal_release_chain(
                        "internal-cross-proof", "run-2", "activation-2",
                        "failed", "fatal_internal", "proof-run-1",
                        proof_1_identity_digest,
                    ),
                )
                check_integrity_error_atomic(
                    "terminal receipt rejects a mismatched budget proof identity",
                    con,
                    lambda: insert_terminal_release_chain(
                        "cancel-wrong-proof-identity", "run-1", "activation-1",
                        "cancelled", "user_cancel", "proof-run-1", other_digest,
                    ),
                )
                check_integrity_error_atomic(
                    "fatal budget integrity cannot masquerade as completion proof",
                    con,
                    lambda: insert_terminal_release_chain(
                        "budget-fatal-fake-completion", "run-2", "activation-2",
                        "failed", "fatal_budget_integrity", "proof-run-2",
                        proof_2_identity_digest,
                    ),
                )
                check_integrity_error_atomic(
                    "fatal budget integrity requires fatal authority event identity",
                    con,
                    lambda: insert_terminal_release_chain(
                        "budget-fatal-no-event", "run-2", "activation-2",
                        "failed", "fatal_budget_integrity", None, digest,
                    ),
                )

                def insert_terminal_with_open_provider_blocker():
                    con.execute(
                        "INSERT INTO blocking_obligations VALUES("
                        "'obligation-open-provider','run-1','activation-1',"
                        "'collection','provider_availability','provider_required',"
                        "'provider-open',?,0,?,1,20,'t')",
                        (digest, digest),
                    )
                    con.execute(
                        "INSERT INTO blocking_obligation_transitions VALUES("
                        "'obligation-open-provider',1,'absent','open','none','waiting',"
                        "'provider-open-transition',?,'t')",
                        (digest,),
                    )
                    insert_terminal_release_chain(
                        "report-open-blocker", "run-1", "activation-1",
                        "report_ready", "completed", "proof-run-1",
                        proof_1_identity_digest,
                    )

                def insert_terminal_with_failed_provider_blocker():
                    con.execute(
                        "INSERT INTO blocking_obligations VALUES("
                        "'obligation-failed-provider','run-1','activation-1',"
                        "'collection','provider_availability','provider_required',"
                        "'provider-failed',?,0,?,1,21,'t')",
                        (digest, digest),
                    )
                    con.execute(
                        "INSERT INTO blocking_obligation_transitions VALUES("
                        "'obligation-failed-provider',1,'absent','open','none','waiting',"
                        "'provider-failed-open',?,'t')",
                        (digest,),
                    )
                    con.execute(
                        "INSERT INTO blocking_obligation_transitions VALUES("
                        "'obligation-failed-provider',2,'open','failed','waiting','done',"
                        "'provider-failed-transition',?,'t')",
                        (digest,),
                    )
                    insert_terminal_release_chain(
                        "report-failed-blocker", "run-1", "activation-1",
                        "report_ready", "completed", "proof-run-1",
                        proof_1_identity_digest,
                    )

                check_integrity_error_atomic(
                    "terminal commit rejects an open completion blocker",
                    con,
                    insert_terminal_with_open_provider_blocker,
                )
                check_integrity_error_atomic(
                    "terminal commit rejects a failed completion blocker",
                    con,
                    insert_terminal_with_failed_provider_blocker,
                )

                def insert_matched_internal_fatal_chain():
                    con.execute(
                        "INSERT INTO blocking_obligations VALUES("
                        "'obligation-local-fatal','run-2','activation-2','collection',"
                        "'local_fatal','fatal_internal','local-failure-2',?,0,?,"
                        "1,30,'t')",
                        (digest, digest),
                    )
                    con.execute(
                        "INSERT INTO blocking_obligation_transitions VALUES("
                        "'obligation-local-fatal',1,'absent','open','none','checking',"
                        "'local-fatal-open',?,'t')",
                        (digest,),
                    )
                    con.execute(
                        "INSERT INTO blocking_obligation_transitions VALUES("
                        "'obligation-local-fatal',2,'open','failed','checking','done',"
                        "'local-fatal-failed',?,'t')",
                        (digest,),
                    )
                    insert_terminal_release_chain(
                        "internal-matched-fatal", "run-2", "activation-2",
                        "failed", "fatal_internal", "proof-run-2",
                        proof_2_identity_digest,
                    )

                check_success_atomic(
                    "terminal commit accepts its matched internal fatal blocker",
                    con,
                    insert_matched_internal_fatal_chain,
                )

                def insert_local_fake_fatal_budget_chain():
                    con.execute(
                        "INSERT INTO blocking_obligations VALUES("
                        "'obligation-fake-budget','run-2','activation-2','collection',"
                        "'budget_reconciliation','budget_integrity_failed',"
                        "'local-fake-budget',?,0,?,1,22,'t')",
                        (other_digest, other_digest),
                    )
                    con.execute(
                        "INSERT INTO blocking_obligation_transitions VALUES("
                        "'obligation-fake-budget',1,'absent','open','none','checking',"
                        "'local-fake-budget-open',?,'t')",
                        (other_digest,),
                    )
                    con.execute(
                        "INSERT INTO blocking_obligation_transitions VALUES("
                        "'obligation-fake-budget',2,'open','failed','checking','done',"
                        "'local-fake-budget-failed',?,'t')",
                        (other_digest,),
                    )
                    insert_terminal_release_chain(
                        "budget-fatal-local-fake", "run-2", "activation-2",
                        "failed", "fatal_budget_integrity", None, other_digest,
                    )

                check_integrity_error_atomic(
                    "fatal budget integrity rejects a local forged failure transition",
                    con,
                    insert_local_fake_fatal_budget_chain,
                )

                fatal_import_digest = "f" * 64

                def insert_anchored_fatal_budget_chain():
                    con.execute(
                        "INSERT INTO budget_integrity_failure_imports VALUES("
                        "'fatal-import-3','scope-1','run-3','activation-3',"
                        "'authority-db-1',?,'budget_integrity_failed',7,?,"
                        "'authority-batch-3',?,8,?,?, 't')",
                        (
                            digest, other_digest, digest, other_digest,
                            fatal_import_digest,
                        ),
                    )
                    con.execute(
                        "INSERT INTO blocking_obligations VALUES("
                        "'obligation-anchored-budget','run-3','activation-3',"
                        "'collection','budget_reconciliation',"
                        "'budget_integrity_failed','fatal-import-3',?,0,?,1,31,'t')",
                        (fatal_import_digest, fatal_import_digest),
                    )
                    con.execute(
                        "INSERT INTO blocking_obligation_transitions VALUES("
                        "'obligation-anchored-budget',1,'absent','open','none',"
                        "'checking','anchored-budget-open',?,'t')",
                        (fatal_import_digest,),
                    )
                    con.execute(
                        "INSERT INTO blocking_obligation_transitions VALUES("
                        "'obligation-anchored-budget',2,'open','failed','checking',"
                        "'done','anchored-budget-failed',?,'t')",
                        (fatal_import_digest,),
                    )
                    insert_terminal_release_chain(
                        "budget-fatal-anchored", "run-3", "activation-3",
                        "failed", "fatal_budget_integrity", None,
                        fatal_import_digest,
                    )

                check_success_atomic(
                    "fatal budget integrity accepts an imported anchored authority failure",
                    con,
                    insert_anchored_fatal_budget_chain,
                )
                check_integrity_error(
                    "post-seal retry kind is constrained",
                    lambda: con.execute(
                        "INSERT INTO post_seal_authority_retries VALUES("
                        "'retry-bad','run-1','activation-1','new_recovery',"
                        "'source-1',?,?,1,'t','safe','t')",
                        (digest, digest),
                    ),
                )
                con.execute(
                    "INSERT INTO post_seal_authority_retries VALUES("
                    "'retry-1','run-1','activation-1','terminal_release',"
                    "'release-1',?,?,1,'t','authority_temporarily_unavailable','t')",
                    (digest, digest),
                )
                con.rollback()
            else:
                check("research constraints usable", False, True)
        finally:
            con.close()

        from research import schema as research_schema

        pairing_path = os.path.join(tmp_dir, "canonical-pairing.db")
        create_legacy_fixture(pairing_path)
        pairing_con = sqlite3.connect(pairing_path)
        pairing_con.execute("PRAGMA foreign_keys=ON")
        try:
            research_schema.apply_research_migrations(pairing_con)
            pairing_con.execute(
                "INSERT INTO study_drafts "
                "(id,user_id,status,query,created_at,updated_at) "
                "VALUES('pair-draft',1,'confirmed','q','t','t')"
            )
            pairing_con.execute(
                "INSERT INTO study_runs "
                "(id,user_id,draft_id,idempotency_key,status,plan_json,"
                "config_version,execution_mode,created_at,updated_at) "
                "VALUES('pair-run',1,'pair-draft','pair-key','queued','{}',"
                "'v1','fixture','t','t')"
            )
            pairing_con.execute(
                "INSERT INTO run_database_metadata VALUES(1,'pair-db',?,5,'t')",
                ("a" * 64,),
            )
            pairing_con.execute(
                "INSERT INTO study_run_v5_controls("
                "study_run_id,scope_id,activation_id,run_database_instance_id,"
                "authority_database_instance_id,authority_path_digest,"
                "config_version_digest,checkpoint_version,checkpoint_digest,"
                "checkpoint_revision,completion_source_admission,"
                "source_admission_seal_digest,abort_epoch,created_at,updated_at) "
                "VALUES("
                "'pair-run','pair-scope','pair-activation','pair-db',"
                "'pair-authority',?,?,5,?,0,'open',NULL,0,'t','t')",
                ("a" * 64, "a" * 64, "a" * 64),
            )
            pairing_con.commit()

            pairing_con.execute("BEGIN")
            pairing_con.execute(
                "INSERT INTO run_authority_import_facts VALUES("
                "'orphan-fact','run_close_intent.v1','orphan-close',?,"
                "'pair-db',9,'pair-activation',?,'t')",
                ("a" * 64, "a" * 64),
            )
            try:
                pairing_con.commit()
            except sqlite3.IntegrityError:
                check("canonical provenance rejects a fact-only transaction", True, True)
            else:
                check("canonical provenance rejects a fact-only transaction", False, True)
            finally:
                if pairing_con.in_transaction:
                    pairing_con.rollback()

            pairing_con.execute("BEGIN")
            try:
                pairing_con.execute(
                    "INSERT INTO run_authority_import_facts VALUES("
                    "'paired-fact','run_close_intent.v1','paired-close',?,"
                    "'pair-db',9,'pair-activation',?,'t')",
                    ("a" * 64, "a" * 64),
                )
                pairing_con.execute(
                    "INSERT INTO run_close_intents VALUES("
                    "'paired-close','pair-run','pair-activation','pair-scope',"
                    "'pair-db','collection','target_reached',5,?,'trigger-pair',"
                    "?,?,?,?,?,1,?,0,?,'paired-fact','t')",
                    ("a" * 64,) * 8,
                )
                pairing_con.commit()
            except sqlite3.Error:
                if pairing_con.in_transaction:
                    pairing_con.rollback()
                check("canonical provenance accepts a paired transaction", False, True)
            else:
                check("canonical provenance accepts a paired transaction", True, True)
        finally:
            pairing_con.close()

        # Migration 006 must preserve Runs created under the complete 005 schema.
        upgrade_path = os.path.join(tmp_dir, "upgrade-from-005.db")
        create_legacy_fixture(upgrade_path)
        upgrade_con = sqlite3.connect(upgrade_path)
        try:
            upgrade_con.execute(
                """
                CREATE TABLE schema_migrations(
                  version INTEGER PRIMARY KEY,
                  name TEXT NOT NULL,
                  applied_at TEXT NOT NULL
                )
                """
            )
            migrations_through_005 = (
                (1, "research_persistence_core", research_schema._MIGRATION_001),
                (2, "research_evidence_personas", research_schema._MIGRATION_002),
                (3, "research_panel_responses_reports", research_schema._MIGRATION_003),
                (4, "research_report_localization_jobs", research_schema._MIGRATION_004),
                (5, "research_legacy_persona_import", research_schema._MIGRATION_005),
            )
            for version, name, statements in migrations_through_005:
                for statement in statements:
                    upgrade_con.execute(statement)
                upgrade_con.execute(
                    "INSERT INTO schema_migrations VALUES(?,?,?)",
                    (version, name, "2026-07-27T00:00:00Z"),
                )
            upgrade_con.execute(
                """
                INSERT INTO study_drafts(
                  id,user_id,status,query,plan_json,created_at,updated_at
                ) VALUES('draft-before-006',1,'confirmed','fixture',
                  '{"config_version":"fixture-v1"}','t','t')
                """
            )
            upgrade_con.execute(
                """
                INSERT INTO study_runs(
                  id,user_id,draft_id,idempotency_key,status,plan_json,
                  config_version,execution_mode,created_at,updated_at
                ) VALUES('run-before-006',1,'draft-before-006','key-before-006',
                  'queued','{"config_version":"fixture-v1"}','fixture-v1',
                  'integration','t','t')
                """
            )
            upgrade_con.commit()
            research_schema.apply_research_migrations(upgrade_con)
            preserved = upgrade_con.execute(
                "SELECT id,run_target_size FROM study_runs WHERE id='run-before-006'"
            ).fetchone()
            check(
                "migration 006 preserves existing run",
                tuple(preserved) if preserved else None,
                ("run-before-006", None),
            )
            check(
                "migration 006 applies after 005",
                migration_versions(upgrade_con),
                [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
            )
        finally:
            upgrade_con.close()

        # A failure after tables and indexes have been created must roll back
        # the registry and every migration artifact, not leave a half schema.
        atomic_path = os.path.join(tmp_dir, "atomic-failure.db")
        atomic_con = sqlite3.connect(atomic_path)
        atomic_con.execute("PRAGMA busy_timeout=5000")
        atomic_con.execute("CREATE TABLE app_users(id INTEGER PRIMARY KEY)")
        atomic_con.commit()
        original_migration = research_schema._MIGRATION_001
        research_schema._MIGRATION_001 = (
            original_migration[:7]
            + ("CREATE TABLE study_runs(id TEXT)",)
            + original_migration[8:]
        )
        try:
            migration_failed = False
            try:
                research_schema.apply_research_migrations(atomic_con)
            except sqlite3.OperationalError:
                migration_failed = True
            check("injected migration failure surfaced", migration_failed, True)
            artifact_names = set(RESEARCH_TABLES) | {"schema_migrations"}
            check(
                "failed migration rolls back all tables",
                sorted(set(table_names(atomic_con)) & artifact_names),
                [],
            )
            check(
                "failed migration rolls back all indexes",
                explicit_indexes(atomic_con),
                set(),
            )
            check(
                "failed migration records no version",
                migration_versions(atomic_con),
                [],
            )
        finally:
            research_schema._MIGRATION_001 = original_migration
            atomic_con.close()

        # Two initializers start together on the same legacy database. A test
        # SQL function aligns the pre-fix version checks; after BEGIN IMMEDIATE
        # only the lock winner calls it and the waiter observes both versions.
        concurrent_path = os.path.join(tmp_dir, "concurrent-init.db")
        create_legacy_fixture(concurrent_path)
        original_db_path = db.DB_PATH
        original_connect = db.connect
        migration_pause = threading.Barrier(2)

        def concurrent_connect():
            con = original_connect()

            def pause():
                try:
                    migration_pause.wait(timeout=1)
                except threading.BrokenBarrierError:
                    pass
                return 1

            con.create_function("migration_pause", 0, pause)
            return con

        db.DB_PATH = concurrent_path
        db.connect = concurrent_connect
        research_schema._MIGRATION_001 = (
            ("SELECT migration_pause()",) + original_migration
        )
        successes = []
        errors = []
        start = threading.Barrier(2)

        def initialize():
            try:
                start.wait(timeout=5)
                db.init_db()
                successes.append(True)
            except Exception:
                errors.append(traceback.format_exc())

        workers = [threading.Thread(target=initialize) for _ in range(2)]
        try:
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(timeout=10)
            gc.collect()
            check("concurrent initializers finished", any(
                worker.is_alive() for worker in workers
            ), False)
            check("concurrent initializers both succeeded", (
                len(successes), errors
            ), (2, []))
            concurrent_con = sqlite3.connect(concurrent_path)
            try:
                check(
                    "concurrent initialization records version once",
                    migration_versions(concurrent_con),
                    [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
                )
                check(
                    "concurrent initialization schema complete",
                    table_names(concurrent_con),
                    EXPECTED_TABLES,
                )
            finally:
                concurrent_con.close()
        finally:
            db.DB_PATH = original_db_path
            db.connect = original_connect
            research_schema._MIGRATION_001 = original_migration
            for worker in workers:
                worker.join(timeout=1)
            gc.collect()

        # init_db owns its connection and must close it even when applying the
        # research migration raises after the auth transaction succeeds.
        close_path = os.path.join(tmp_dir, "close-on-error.db")
        tracked_connections = []

        class TrackingConnection(sqlite3.Connection):
            was_closed = False

            def close(self):
                self.was_closed = True
                super().close()

        def tracking_connect():
            con = sqlite3.connect(close_path, factory=TrackingConnection)
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA busy_timeout=5000")
            con.execute("PRAGMA foreign_keys=ON")
            tracked_connections.append(con)
            return con

        def fail_research_migration(_con):
            raise RuntimeError("injected migration failure")

        original_apply = db.apply_research_migrations
        db.connect = tracking_connect
        db.apply_research_migrations = fail_research_migration
        init_failed = False
        try:
            try:
                db.init_db()
            except RuntimeError:
                init_failed = True
            check("init migration failure surfaced", init_failed, True)
            check(
                "init closes connection on failure",
                tracked_connections[0].was_closed,
                True,
            )
        finally:
            db.connect = original_connect
            db.apply_research_migrations = original_apply
            for tracked in tracked_connections:
                if not tracked.was_closed:
                    tracked.close()

    print(f"\n{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(run_tests())
