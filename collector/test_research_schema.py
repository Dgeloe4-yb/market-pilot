# -*- coding: utf-8 -*-
"""Research schema migration tests. Run with: python test_research_schema.py"""

import gc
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
                [1, 2, 3, 4, 5, 6, 7, 8],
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
            check("research tables initially empty", counts, {
                table: 0 for table in RESEARCH_TABLES
            })
            check("migration columns", {
                table: table_columns(con, table) for table in EXPECTED_COLUMNS
            }, EXPECTED_COLUMNS)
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
                con.rollback()
            else:
                check("research constraints usable", False, True)
        finally:
            con.close()

        from research import schema as research_schema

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
                [1, 2, 3, 4, 5, 6, 7, 8],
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
                    [1, 2, 3, 4, 5, 6, 7, 8],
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
