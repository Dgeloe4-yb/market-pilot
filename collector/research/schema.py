"""SQLite migrations for the realtime research pipeline."""

import sqlite3


_MIGRATION_001 = (
    """
    CREATE TABLE study_drafts(
      id TEXT PRIMARY KEY,
      user_id INTEGER NOT NULL,
      status TEXT NOT NULL CHECK(status IN ('planning','source_confirmation_required','plan_ready','confirmed','declined')),
      query TEXT NOT NULL,
      plan_json TEXT,
      source_confirmation_json TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      FOREIGN KEY(user_id) REFERENCES app_users(id)
    )
    """,
    """
    CREATE TABLE study_runs(
      id TEXT PRIMARY KEY,
      user_id INTEGER NOT NULL,
      draft_id TEXT NOT NULL,
      idempotency_key TEXT NOT NULL,
      status TEXT NOT NULL CHECK(status IN ('queued','collecting','screening','building_panel','answering','synthesizing','report_ready','cancel_requested','cancelled','failed')),
      current_step TEXT,
      plan_json TEXT NOT NULL,
      config_version TEXT NOT NULL,
      execution_mode TEXT NOT NULL CHECK(execution_mode IN ('fixture','integration','production')),
      lease_owner TEXT,
      lease_expires_at TEXT,
      heartbeat_at TEXT,
      cancel_requested_at TEXT,
      report_id INTEGER,
      error_code TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      completed_at TEXT,
      UNIQUE(user_id,idempotency_key),
      FOREIGN KEY(user_id) REFERENCES app_users(id),
      FOREIGN KEY(draft_id) REFERENCES study_drafts(id)
    )
    """,
    """
    CREATE TABLE study_steps(
      id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      step_name TEXT NOT NULL,
      status TEXT NOT NULL CHECK(status IN ('pending','running','completed','retry_wait','failed','cancelled')),
      idempotency_key TEXT NOT NULL UNIQUE,
      checkpoint_json TEXT,
      attempt_count INTEGER NOT NULL DEFAULT 0,
      available_at TEXT,
      error_code TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      UNIQUE(study_run_id,step_name),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id)
    )
    """,
    """
    CREATE TABLE provider_calls(
      id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      idempotency_key TEXT NOT NULL UNIQUE,
      stage TEXT NOT NULL,
      provider TEXT NOT NULL,
      operation TEXT NOT NULL,
      request_hash TEXT NOT NULL,
      status TEXT NOT NULL,
      attempt_count INTEGER NOT NULL DEFAULT 0,
      response_ref_type TEXT,
      response_ref_id TEXT,
      started_at TEXT,
      completed_at TEXT,
      error_code TEXT,
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id)
    )
    """,
    """
    CREATE TABLE usage_ledger(
      id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      provider_call_id TEXT NOT NULL,
      attempt_no INTEGER NOT NULL,
      stage TEXT NOT NULL,
      provider TEXT NOT NULL,
      operation TEXT NOT NULL,
      final_status TEXT NOT NULL,
      request_units INTEGER NOT NULL DEFAULT 0,
      input_tokens INTEGER NOT NULL DEFAULT 0,
      output_tokens INTEGER NOT NULL DEFAULT 0,
      estimated_cost_microusd INTEGER NOT NULL DEFAULT 0,
      started_at TEXT NOT NULL,
      completed_at TEXT,
      error_code TEXT,
      UNIQUE(provider_call_id,attempt_no),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(provider_call_id) REFERENCES provider_calls(id)
    )
    """,
    "CREATE INDEX idx_study_runs_status_created_at ON study_runs(status,created_at)",
    "CREATE INDEX idx_study_runs_user_created_at ON study_runs(user_id,created_at)",
    "CREATE INDEX idx_study_steps_run_status ON study_steps(study_run_id,status)",
    "CREATE INDEX idx_provider_calls_run_stage ON provider_calls(study_run_id,stage)",
    "CREATE INDEX idx_usage_ledger_run_stage ON usage_ledger(study_run_id,stage)",
)


def apply_research_migrations(con: sqlite3.Connection) -> None:
    """Apply pending research schema migrations in a short transaction."""
    con.execute("BEGIN IMMEDIATE")
    try:
        registry_exists = con.execute(
            "SELECT 1 FROM sqlite_master "
            "WHERE type='table' AND name='schema_migrations'"
        ).fetchone()
        if registry_exists is None:
            con.execute(
                """
                CREATE TABLE schema_migrations(
                  version INTEGER PRIMARY KEY,
                  name TEXT NOT NULL,
                  applied_at TEXT NOT NULL
                )
                """
            )
        applied = con.execute(
            "SELECT 1 FROM schema_migrations WHERE version=1"
        ).fetchone()
        if applied is None:
            for statement in _MIGRATION_001:
                con.execute(statement)
            con.execute(
                "INSERT INTO schema_migrations(version,name,applied_at) "
                "VALUES(1,'research_persistence_core',"
                "strftime('%Y-%m-%dT%H:%M:%fZ','now'))"
            )
    except Exception:
        con.rollback()
        raise
    else:
        con.commit()
