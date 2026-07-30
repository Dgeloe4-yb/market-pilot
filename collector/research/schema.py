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


_MIGRATION_002 = (
    """
    CREATE TABLE provider_cache(
      cache_key TEXT PRIMARY KEY,
      provider TEXT NOT NULL CHECK(length(provider) > 0),
      operation TEXT NOT NULL CHECK(length(operation) > 0),
      request_json TEXT NOT NULL CHECK(
        json_valid(request_json) AND json_type(request_json)='object'
      ),
      response_json TEXT NOT NULL CHECK(json_valid(response_json)),
      fetched_at TEXT NOT NULL,
      expires_at TEXT NOT NULL,
      byte_count INTEGER NOT NULL CHECK(
        byte_count >= 0
        AND byte_count = length(CAST(response_json AS BLOB))
      ),
      CHECK(julianday(fetched_at) IS NOT NULL),
      CHECK(julianday(expires_at) IS NOT NULL),
      CHECK(julianday(expires_at) > julianday(fetched_at))
    )
    """,
    """
    CREATE TABLE source_snapshots(
      id TEXT PRIMARY KEY,
      source_platform TEXT NOT NULL CHECK(source_platform='rednote'),
      source_type TEXT NOT NULL CHECK(source_type IN ('account','post','comment','reply')),
      source_object_id TEXT NOT NULL,
      parent_source_object_id TEXT,
      author_source_account_id TEXT,
      content_text TEXT,
      structured_json TEXT NOT NULL CHECK(json_valid(structured_json)),
      content_hash TEXT NOT NULL CHECK(length(content_hash) = 64),
      fetched_at TEXT NOT NULL,
      provider_call_id TEXT NOT NULL,
      internal_url TEXT,
      UNIQUE(source_platform,source_type,source_object_id,content_hash),
      FOREIGN KEY(provider_call_id) REFERENCES provider_calls(id)
    )
    """,
    """
    CREATE TABLE study_source_observations(
      id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      source_snapshot_id TEXT NOT NULL,
      direction_id TEXT NOT NULL,
      fetched_at TEXT NOT NULL,
      provider_call_id TEXT NOT NULL,
      UNIQUE(study_run_id,source_snapshot_id,direction_id),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(source_snapshot_id) REFERENCES source_snapshots(id),
      FOREIGN KEY(provider_call_id) REFERENCES provider_calls(id)
    )
    """,
    """
    CREATE TABLE evidence_items(
      id TEXT PRIMARY KEY,
      evidence_type TEXT NOT NULL CHECK(evidence_type IN ('person_expression','account_metadata')),
      source_snapshot_id TEXT NOT NULL,
      context_snapshot_id TEXT,
      attributed_source_account_id TEXT NOT NULL,
      text TEXT NOT NULL,
      content_hash TEXT NOT NULL CHECK(length(content_hash) = 64),
      created_at TEXT NOT NULL,
      UNIQUE(evidence_type,source_snapshot_id,content_hash),
      FOREIGN KEY(source_snapshot_id) REFERENCES source_snapshots(id),
      FOREIGN KEY(context_snapshot_id) REFERENCES source_snapshots(id)
    )
    """,
    """
    CREATE TABLE personas(
      id TEXT PRIMARY KEY,
      persona_type TEXT NOT NULL CHECK(persona_type IN ('real','custom')),
      owner_user_id INTEGER,
      source_platform TEXT,
      source_account_id TEXT,
      source_origin TEXT NOT NULL CHECK(source_origin IN ('realtime','historical_import','custom')),
      availability_status TEXT NOT NULL DEFAULT 'active' CHECK(availability_status IN ('active','source_unavailable','withdrawn')),
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      UNIQUE(source_platform,source_account_id),
      CHECK((persona_type='real' AND owner_user_id IS NULL
             AND source_platform='rednote' AND source_account_id IS NOT NULL
             AND source_origin IN ('realtime','historical_import'))
         OR (persona_type='custom' AND owner_user_id IS NOT NULL
             AND source_platform IS NULL AND source_account_id IS NULL
             AND source_origin='custom')),
      FOREIGN KEY(owner_user_id) REFERENCES app_users(id)
    )
    """,
    """
    CREATE TABLE persona_versions(
      id TEXT PRIMARY KEY,
      persona_id TEXT NOT NULL,
      version_no INTEGER NOT NULL CHECK(version_no > 0),
      profile_json TEXT NOT NULL CHECK(json_valid(profile_json)),
      evidence_digest TEXT NOT NULL CHECK(length(evidence_digest) = 64),
      quality_json TEXT NOT NULL CHECK(json_valid(quality_json)),
      created_reason TEXT NOT NULL,
      created_at TEXT NOT NULL,
      UNIQUE(persona_id,version_no),
      UNIQUE(persona_id,evidence_digest),
      FOREIGN KEY(persona_id) REFERENCES personas(id)
    )
    """,
    """
    CREATE TABLE persona_version_evidence(
      persona_version_id TEXT NOT NULL,
      evidence_id TEXT NOT NULL,
      evidence_role TEXT NOT NULL CHECK(evidence_role IN ('identity','expression','experience','interest')),
      PRIMARY KEY(persona_version_id,evidence_id,evidence_role),
      FOREIGN KEY(persona_version_id) REFERENCES persona_versions(id),
      FOREIGN KEY(evidence_id) REFERENCES evidence_items(id)
    )
    """,
    """
    CREATE TABLE study_candidates(
      id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      source_platform TEXT NOT NULL,
      source_account_id TEXT NOT NULL,
      account_snapshot_id TEXT,
      filter_status TEXT NOT NULL CHECK(filter_status IN ('pending','accepted','rejected','ambiguous')),
      filter_reason_code TEXT,
      audit_json TEXT NOT NULL CHECK(json_valid(audit_json)),
      ephemeral_body_json TEXT CHECK(ephemeral_body_json IS NULL OR json_valid(ephemeral_body_json)),
      accepted_persona_id TEXT,
      expires_at TEXT NOT NULL,
      UNIQUE(study_run_id,source_platform,source_account_id),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(account_snapshot_id) REFERENCES source_snapshots(id),
      FOREIGN KEY(accepted_persona_id) REFERENCES personas(id)
    )
    """,
    """
    CREATE VIRTUAL TABLE persona_search USING fts5(
      persona_version_id UNINDEXED,
      body,
      tokenize='trigram'
    )
    """,
    "CREATE INDEX idx_provider_cache_expires_at ON provider_cache(expires_at)",
    "CREATE INDEX idx_source_snapshots_identity ON source_snapshots(source_platform,source_type,source_object_id)",
    "CREATE INDEX idx_source_snapshots_author ON source_snapshots(source_platform,author_source_account_id)",
    "CREATE INDEX idx_study_source_observations_run ON study_source_observations(study_run_id,fetched_at)",
    "CREATE INDEX idx_evidence_items_account_type ON evidence_items(attributed_source_account_id,evidence_type)",
    "CREATE INDEX idx_study_candidates_run_status ON study_candidates(study_run_id,filter_status)",
    "CREATE INDEX idx_personas_availability ON personas(availability_status,source_platform)",
    "CREATE INDEX idx_persona_versions_persona ON persona_versions(persona_id,version_no)",
    "CREATE INDEX idx_persona_version_evidence_evidence ON persona_version_evidence(evidence_id)",
    """
    CREATE TRIGGER provider_cache_rejects_secret_keys
    BEFORE INSERT ON provider_cache
    WHEN CASE WHEN json_valid(new.request_json) THEN
      EXISTS(
        SELECT 1
        FROM json_tree(new.request_json) request_field
        WHERE request_field.key IS NOT NULL
          AND lower(CAST(request_field.key AS TEXT)) IN (
            'access_token','api_key','authorization','bearer','client_secret',
            'cookie','cookies','credential','credentials','deepseek_key','header',
            'headers','id_token','password','passwd','private_key',
            'proxy_authorization','refresh_token','secret','set_cookie',
            'tikhub_key','token','x_api_key'
          )
        )
      ELSE 0 END
    BEGIN
      SELECT RAISE(ABORT,'provider request contains a forbidden credential field');
    END
    """,
    """
    CREATE TRIGGER provider_cache_no_update
    BEFORE UPDATE ON provider_cache
    BEGIN
      SELECT RAISE(ABORT,'provider cache entries are immutable');
    END
    """,
    """
    CREATE TRIGGER source_snapshots_require_trusted_call
    BEFORE INSERT ON source_snapshots
    WHEN NOT EXISTS(
      SELECT 1
      FROM provider_calls pc
      JOIN study_runs sr ON sr.id=pc.study_run_id
      JOIN provider_cache cache ON cache.cache_key=pc.response_ref_id
      WHERE pc.id=new.provider_call_id
        AND sr.execution_mode IN ('production','integration')
        AND pc.provider='tikhub'
        AND pc.status='succeeded'
        AND pc.operation IN ('search_posts','fetch_post','fetch_comments','fetch_account')
        AND pc.response_ref_type='provider_cache'
        AND cache.provider=pc.provider
        AND cache.operation=pc.operation
        AND julianday(pc.started_at) IS NOT NULL
        AND julianday(pc.completed_at) IS NOT NULL
        AND julianday(new.fetched_at) IS NOT NULL
        AND julianday(pc.started_at)<=julianday(new.fetched_at)
        AND julianday(new.fetched_at)<=julianday(pc.completed_at)
    )
    BEGIN
      SELECT RAISE(ABORT,'formal source requires a trusted live call');
    END
    """,
    """
    CREATE TRIGGER study_source_observations_require_fresh_call
    BEFORE INSERT ON study_source_observations
    WHEN NOT EXISTS(
      SELECT 1
      FROM provider_calls pc
      JOIN study_runs sr ON sr.id=pc.study_run_id
      JOIN provider_cache cache ON cache.cache_key=pc.response_ref_id
      WHERE pc.id=new.provider_call_id
        AND pc.study_run_id=new.study_run_id
        AND sr.execution_mode IN ('production','integration')
        AND pc.provider='tikhub'
        AND pc.status='succeeded'
        AND pc.operation IN ('search_posts','fetch_post','fetch_comments','fetch_account')
        AND pc.response_ref_type='provider_cache'
        AND cache.provider=pc.provider
        AND cache.operation=pc.operation
        AND julianday(pc.started_at) IS NOT NULL
        AND julianday(pc.completed_at) IS NOT NULL
        AND julianday(new.fetched_at) IS NOT NULL
        AND julianday(pc.started_at)<=julianday(new.fetched_at)
        AND julianday(new.fetched_at)<=julianday(pc.completed_at)
    )
    BEGIN
      SELECT RAISE(ABORT,'observation requires a fresh trusted call');
    END
    """,
    """
    CREATE TRIGGER study_source_observations_no_update
    BEFORE UPDATE ON study_source_observations
    BEGIN
      SELECT RAISE(ABORT,'study source observations are immutable');
    END
    """,
    """
    CREATE TRIGGER source_snapshots_no_update
    BEFORE UPDATE ON source_snapshots
    BEGIN
      SELECT RAISE(ABORT,'source snapshots are immutable');
    END
    """,
    """
    CREATE TRIGGER evidence_items_require_valid_attribution
    BEFORE INSERT ON evidence_items
    WHEN NOT (
      (
        new.evidence_type='account_metadata'
        AND new.context_snapshot_id IS NULL
        AND EXISTS(
          SELECT 1 FROM source_snapshots source
          WHERE source.id=new.source_snapshot_id
            AND source.source_type='account'
            AND source.source_object_id=new.attributed_source_account_id
            AND source.content_text=new.text
        )
      )
      OR
      (
        new.evidence_type='person_expression'
        AND length(trim(new.text))>0
        AND EXISTS(
          SELECT 1 FROM source_snapshots source
          WHERE source.id=new.source_snapshot_id
            AND source.source_type IN ('post','comment','reply')
            AND source.author_source_account_id=new.attributed_source_account_id
            AND source.content_text=new.text
            AND (
              (source.source_type='post' AND new.context_snapshot_id IS NULL)
              OR
              (source.source_type='comment' AND EXISTS(
                SELECT 1 FROM source_snapshots context
                WHERE context.id=new.context_snapshot_id
                  AND context.source_platform=source.source_platform
                  AND context.source_type='post'
                  AND context.source_object_id=source.parent_source_object_id
              ))
              OR
              (source.source_type='reply' AND EXISTS(
                SELECT 1 FROM source_snapshots context
                WHERE context.id=new.context_snapshot_id
                  AND context.source_platform=source.source_platform
                  AND context.source_type='comment'
                  AND context.source_object_id=source.parent_source_object_id
              ))
            )
        )
      )
    )
    BEGIN
      SELECT RAISE(ABORT,'evidence attribution is invalid');
    END
    """,
    """
    CREATE TRIGGER evidence_items_no_update
    BEFORE UPDATE ON evidence_items
    BEGIN
      SELECT RAISE(ABORT,'evidence items are immutable');
    END
    """,
    """
    CREATE TRIGGER evidence_items_no_delete
    BEFORE DELETE ON evidence_items
    BEGIN
      SELECT RAISE(ABORT,'evidence items are immutable');
    END
    """,
    """
    CREATE TRIGGER persona_versions_no_update
    BEFORE UPDATE ON persona_versions
    BEGIN
      SELECT RAISE(ABORT,'persona versions are immutable');
    END
    """,
    """
    CREATE TRIGGER persona_versions_no_delete
    BEFORE DELETE ON persona_versions
    BEGIN
      SELECT RAISE(ABORT,'persona versions are immutable');
    END
    """,
    """
    CREATE TRIGGER persona_version_evidence_no_update
    BEFORE UPDATE ON persona_version_evidence
    BEGIN
      SELECT RAISE(ABORT,'persona evidence links are immutable');
    END
    """,
    """
    CREATE TRIGGER persona_version_evidence_no_delete
    BEFORE DELETE ON persona_version_evidence
    BEGIN
      SELECT RAISE(ABORT,'persona evidence links are immutable');
    END
    """,
    """
    CREATE TRIGGER personas_identity_no_update
    BEFORE UPDATE ON personas
    WHEN old.id IS NOT new.id
      OR old.persona_type IS NOT new.persona_type
      OR old.owner_user_id IS NOT new.owner_user_id
      OR old.source_platform IS NOT new.source_platform
      OR old.source_account_id IS NOT new.source_account_id
      OR old.source_origin IS NOT new.source_origin
      OR old.created_at IS NOT new.created_at
    BEGIN
      SELECT RAISE(ABORT,'persona identity is immutable');
    END
    """,
    """
    CREATE TRIGGER persona_versions_fts_insert
    AFTER INSERT ON persona_versions
    BEGIN
      INSERT INTO persona_search(persona_version_id,body)
      VALUES(new.id,new.profile_json);
    END
    """,
)


_MIGRATION_003 = (
    "CREATE UNIQUE INDEX idx_personas_panel_identity ON personas(id,persona_type,source_origin)",
    "CREATE UNIQUE INDEX idx_persona_versions_identity ON persona_versions(id,persona_id)",
    """
    CREATE TABLE persona_library_memberships(
      owner_user_id INTEGER NOT NULL,
      persona_id TEXT NOT NULL,
      private_tags_json TEXT NOT NULL DEFAULT '[]' CHECK(
        json_valid(private_tags_json) AND json_type(private_tags_json)='array'
      ),
      private_note TEXT NOT NULL DEFAULT '',
      private_group TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      PRIMARY KEY(owner_user_id,persona_id),
      FOREIGN KEY(owner_user_id) REFERENCES app_users(id),
      FOREIGN KEY(persona_id) REFERENCES personas(id)
    )
    """,
    """
    CREATE TABLE custom_persona_drafts(
      id TEXT PRIMARY KEY,
      owner_user_id INTEGER NOT NULL,
      source_prompt TEXT NOT NULL,
      provided_facts_json TEXT NOT NULL CHECK(
        json_valid(provided_facts_json) AND json_type(provided_facts_json)='array'
      ),
      structured_profile_json TEXT NOT NULL CHECK(
        json_valid(structured_profile_json) AND json_type(structured_profile_json)='object'
      ),
      status TEXT NOT NULL CHECK(status IN ('draft','confirmed','discarded')),
      confirmed_persona_id TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      FOREIGN KEY(owner_user_id) REFERENCES app_users(id),
      FOREIGN KEY(confirmed_persona_id) REFERENCES personas(id)
    )
    """,
    """
    CREATE TABLE study_panel_snapshots(
      id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL UNIQUE,
      target_size INTEGER NOT NULL CHECK(target_size=200),
      actual_size INTEGER NOT NULL CHECK(actual_size BETWEEN 0 AND 200),
      config_version TEXT NOT NULL,
      frozen_at TEXT NOT NULL,
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id)
    )
    """,
    "CREATE UNIQUE INDEX idx_study_panel_snapshots_identity ON study_panel_snapshots(id,study_run_id)",
    """
    CREATE TABLE study_panel_members(
      id TEXT PRIMARY KEY,
      panel_snapshot_id TEXT NOT NULL,
      panel_member_id TEXT NOT NULL,
      persona_id TEXT NOT NULL,
      persona_version_id TEXT NOT NULL,
      persona_type TEXT NOT NULL CHECK(persona_type IN ('real','custom')),
      source_origin TEXT NOT NULL,
      selection_reason TEXT NOT NULL,
      rank_json TEXT NOT NULL CHECK(
        json_valid(rank_json) AND json_type(rank_json)='object'
      ),
      UNIQUE(panel_snapshot_id,panel_member_id),
      UNIQUE(panel_snapshot_id,persona_id),
      FOREIGN KEY(panel_snapshot_id) REFERENCES study_panel_snapshots(id),
      FOREIGN KEY(persona_id) REFERENCES personas(id),
      FOREIGN KEY(persona_version_id) REFERENCES persona_versions(id),
      FOREIGN KEY(persona_version_id,persona_id)
        REFERENCES persona_versions(id,persona_id),
      FOREIGN KEY(persona_id,persona_type,source_origin)
        REFERENCES personas(id,persona_type,source_origin)
    )
    """,
    """
    CREATE UNIQUE INDEX idx_study_panel_members_identity
    ON study_panel_members(
      panel_snapshot_id,panel_member_id,persona_id,persona_version_id,persona_type
    )
    """,
    """
    CREATE TABLE persona_responses(
      id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      panel_snapshot_id TEXT NOT NULL,
      panel_member_id TEXT NOT NULL,
      persona_id TEXT NOT NULL,
      persona_version_id TEXT NOT NULL,
      persona_type TEXT NOT NULL CHECK(persona_type IN ('real','custom')),
      response_status TEXT NOT NULL CHECK(response_status IN ('pending','retry_wait','success','technical_failure')),
      response_text TEXT,
      confidence TEXT CHECK(
        (
          response_status='success'
          AND confidence IS NOT NULL
          AND confidence IN ('low','medium','high')
        )
        OR (
          response_status IN ('pending','retry_wait','technical_failure')
          AND confidence IS NULL
        )
      ),
      evidence_refs_json TEXT NOT NULL DEFAULT '[]' CHECK(
        json_valid(evidence_refs_json) AND json_type(evidence_refs_json)='array'
      ),
      uncertainty TEXT,
      dynamic_viewpoint_tags_json TEXT NOT NULL DEFAULT '[]' CHECK(
        json_valid(dynamic_viewpoint_tags_json)
        AND json_type(dynamic_viewpoint_tags_json)='array'
      ),
      attempt_count INTEGER NOT NULL DEFAULT 0,
      error_code TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      UNIQUE(study_run_id,panel_member_id),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(panel_snapshot_id,study_run_id)
        REFERENCES study_panel_snapshots(id,study_run_id),
      FOREIGN KEY(
        panel_snapshot_id,panel_member_id,persona_id,persona_version_id,persona_type
      ) REFERENCES study_panel_members(
        panel_snapshot_id,panel_member_id,persona_id,persona_version_id,persona_type
      ),
      FOREIGN KEY(persona_id) REFERENCES personas(id),
      FOREIGN KEY(persona_version_id) REFERENCES persona_versions(id)
    )
    """,
    """
    CREATE TABLE findings(
      id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      statement TEXT NOT NULL,
      business_implication TEXT NOT NULL,
      evidence_status TEXT NOT NULL CHECK(
        evidence_status IN ('supported','contested','limited')
      ),
      scope_text TEXT NOT NULL,
      persona_type_breakdown_json TEXT NOT NULL CHECK(
        json_valid(persona_type_breakdown_json)
        AND json_type(persona_type_breakdown_json)='object'
      ),
      created_at TEXT NOT NULL,
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id)
    )
    """,
    """
    CREATE TABLE finding_links(
      id TEXT PRIMARY KEY,
      finding_id TEXT NOT NULL,
      link_type TEXT NOT NULL CHECK(link_type IN ('supports','contradicts','qualifies')),
      response_id TEXT,
      evidence_id TEXT,
      CHECK(response_id IS NOT NULL OR evidence_id IS NOT NULL),
      FOREIGN KEY(finding_id) REFERENCES findings(id),
      FOREIGN KEY(response_id) REFERENCES persona_responses(id),
      FOREIGN KEY(evidence_id) REFERENCES evidence_items(id)
    )
    """,
    """
    CREATE UNIQUE INDEX finding_links_identity
    ON finding_links(
      finding_id,
      link_type,
      COALESCE(response_id,''),
      COALESCE(evidence_id,'')
    )
    """,
    """
    CREATE TABLE report_versions(
      id TEXT PRIMARY KEY,
      report_id INTEGER NOT NULL,
      version_no INTEGER NOT NULL,
      study_run_id TEXT NOT NULL,
      panel_snapshot_id TEXT NOT NULL,
      source_locale TEXT NOT NULL,
      content_json TEXT NOT NULL CHECK(
        json_valid(content_json) AND json_type(content_json)='object'
      ),
      source_hash TEXT NOT NULL,
      created_at TEXT NOT NULL,
      UNIQUE(report_id,version_no),
      UNIQUE(study_run_id),
      FOREIGN KEY(report_id) REFERENCES user_reports(id),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(panel_snapshot_id) REFERENCES study_panel_snapshots(id),
      FOREIGN KEY(panel_snapshot_id,study_run_id)
        REFERENCES study_panel_snapshots(id,study_run_id)
    )
    """,
)


_MIGRATION_004 = (
    """
    CREATE TABLE report_localization_jobs(
      localization_id INTEGER PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      report_version_id TEXT NOT NULL,
      version_source_hash TEXT NOT NULL CHECK(length(version_source_hash)=64),
      job_key TEXT NOT NULL UNIQUE CHECK(length(job_key)>0),
      lease_owner TEXT,
      lease_expires_at TEXT,
      heartbeat_at TEXT,
      FOREIGN KEY(localization_id) REFERENCES report_localizations(id),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(report_version_id) REFERENCES report_versions(id)
    )
    """,
    """
    CREATE INDEX idx_report_localization_jobs_claim
    ON report_localization_jobs(lease_expires_at,localization_id)
    """,
)


_MIGRATION_005 = (
    "ALTER TABLE persona_library_memberships ADD COLUMN archived_at TEXT",
    "DROP TRIGGER IF EXISTS personas_identity_no_update",
    """
    CREATE TRIGGER personas_identity_no_update
    BEFORE UPDATE ON personas
    WHEN old.id IS NOT new.id
      OR old.persona_type IS NOT new.persona_type
      OR old.owner_user_id IS NOT new.owner_user_id
      OR old.source_platform IS NOT new.source_platform
      OR old.source_account_id IS NOT new.source_account_id
      OR (
        old.source_origin IS NOT new.source_origin
        AND NOT (
          old.persona_type='real'
          AND new.persona_type='real'
          AND old.source_origin='historical_import'
          AND new.source_origin='realtime'
        )
      )
      OR old.created_at IS NOT new.created_at
    BEGIN
      SELECT RAISE(ABORT,'persona identity is immutable');
    END
    """,
    """
    CREATE TABLE legacy_import_batches(
      id TEXT PRIMARY KEY,
      source_path_hash TEXT NOT NULL CHECK(length(source_path_hash)=64),
      source_db_hash TEXT NOT NULL CHECK(length(source_db_hash)=64),
      status TEXT NOT NULL CHECK(status IN ('draft','validated','approved','imported','withdrawn')),
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      imported_at TEXT,
      withdrawn_at TEXT,
      UNIQUE(source_db_hash)
    )
    """,
    """
    CREATE TABLE legacy_import_items(
      id TEXT PRIMARY KEY,
      batch_id TEXT NOT NULL,
      source_ref_hash TEXT NOT NULL CHECK(length(source_ref_hash)=64),
      revalidation_status TEXT NOT NULL CHECK(revalidation_status IN ('pending','valid','rejected')),
      rejection_reason_code TEXT,
      proposed_profile_json TEXT NOT NULL CHECK(json_valid(proposed_profile_json)),
      proposed_evidence_json TEXT NOT NULL CHECK(json_valid(proposed_evidence_json)),
      revalidated_source_account_id TEXT,
      revalidated_account_snapshot_id TEXT,
      revalidated_evidence_ids_json TEXT NOT NULL DEFAULT '[]'
        CHECK(json_valid(revalidated_evidence_ids_json)
              AND json_type(revalidated_evidence_ids_json)='array'),
      imported_persona_id TEXT,
      imported_persona_version_id TEXT,
      UNIQUE(batch_id,source_ref_hash),
      CHECK(
        (revalidation_status='pending'
          AND rejection_reason_code IS NULL
          AND revalidated_source_account_id IS NULL
          AND revalidated_account_snapshot_id IS NULL
          AND json_array_length(revalidated_evidence_ids_json)=0)
        OR (revalidation_status='rejected'
          AND rejection_reason_code IS NOT NULL
          AND revalidated_source_account_id IS NULL
          AND revalidated_account_snapshot_id IS NULL
          AND json_array_length(revalidated_evidence_ids_json)=0)
        OR (revalidation_status='valid'
          AND rejection_reason_code IS NULL
          AND revalidated_source_account_id IS NOT NULL
          AND revalidated_account_snapshot_id IS NOT NULL
          AND json_array_length(revalidated_evidence_ids_json)>=2)
      ),
      FOREIGN KEY(batch_id) REFERENCES legacy_import_batches(id),
      FOREIGN KEY(revalidated_account_snapshot_id) REFERENCES source_snapshots(id),
      FOREIGN KEY(imported_persona_id) REFERENCES personas(id),
      FOREIGN KEY(imported_persona_version_id) REFERENCES persona_versions(id)
    )
    """,
    """
    CREATE TABLE legacy_import_reviews(
      id TEXT PRIMARY KEY,
      batch_id TEXT NOT NULL,
      reviewer_user_id INTEGER NOT NULL,
      decision TEXT NOT NULL CHECK(decision IN ('approve','withdraw')),
      reason TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL,
      FOREIGN KEY(batch_id) REFERENCES legacy_import_batches(id),
      FOREIGN KEY(reviewer_user_id) REFERENCES app_users(id)
    )
    """,
    """
    CREATE TABLE legacy_persona_provenance(
      batch_id TEXT NOT NULL,
      item_id TEXT NOT NULL,
      persona_id TEXT NOT NULL,
      persona_version_id TEXT NOT NULL,
      active INTEGER NOT NULL CHECK(active IN (0,1)),
      PRIMARY KEY(batch_id,item_id),
      FOREIGN KEY(batch_id) REFERENCES legacy_import_batches(id),
      FOREIGN KEY(item_id) REFERENCES legacy_import_items(id),
      FOREIGN KEY(persona_id) REFERENCES personas(id),
      FOREIGN KEY(persona_version_id) REFERENCES persona_versions(id)
    )
    """,
    """
    CREATE TRIGGER legacy_import_reviews_no_update
    BEFORE UPDATE ON legacy_import_reviews
    BEGIN
      SELECT RAISE(ABORT,'legacy import reviews are immutable');
    END
    """,
    """
    CREATE TRIGGER legacy_import_reviews_no_delete
    BEFORE DELETE ON legacy_import_reviews
    BEGIN
      SELECT RAISE(ABORT,'legacy import reviews are immutable');
    END
    """,
    """
    CREATE TRIGGER legacy_provenance_requires_approved_batch
    BEFORE INSERT ON legacy_persona_provenance
    WHEN NOT EXISTS(
      SELECT 1
      FROM legacy_import_batches batch
      JOIN legacy_import_items item ON item.batch_id=batch.id
      WHERE batch.id=new.batch_id
        AND item.id=new.item_id
        AND item.revalidation_status='valid'
        AND item.imported_persona_id=new.persona_id
        AND item.imported_persona_version_id=new.persona_version_id
        AND batch.status IN ('approved','imported')
        AND EXISTS(
          SELECT 1 FROM personas persona
          WHERE persona.id=new.persona_id
            AND persona.source_platform='rednote'
            AND persona.source_account_id=item.revalidated_source_account_id
        )
        AND EXISTS(
          SELECT 1 FROM persona_versions version
          WHERE version.id=new.persona_version_id
            AND version.persona_id=new.persona_id
        )
        AND NOT EXISTS(
          SELECT 1 FROM json_each(item.revalidated_evidence_ids_json) selected
          WHERE NOT EXISTS(
            SELECT 1 FROM persona_version_evidence link
            WHERE link.persona_version_id=new.persona_version_id
              AND link.evidence_id=selected.value
          )
        )
        AND NOT EXISTS(
          SELECT 1 FROM persona_version_evidence link
          WHERE link.persona_version_id=new.persona_version_id
            AND NOT EXISTS(
              SELECT 1 FROM json_each(item.revalidated_evidence_ids_json) selected
              WHERE selected.value=link.evidence_id
            )
        )
        AND (
          SELECT COUNT(*) FROM persona_version_evidence link
          WHERE link.persona_version_id=new.persona_version_id
        )=json_array_length(item.revalidated_evidence_ids_json)
        AND EXISTS(
          SELECT 1 FROM legacy_import_reviews review
          WHERE review.batch_id=batch.id AND review.decision='approve'
        )
    )
    BEGIN
      SELECT RAISE(ABORT,'legacy provenance requires an approved valid item');
    END
    """,
    """
    CREATE TRIGGER legacy_import_item_revalidation_immutable
    BEFORE UPDATE OF revalidated_source_account_id,
      revalidated_account_snapshot_id,revalidated_evidence_ids_json
    ON legacy_import_items
    WHEN old.revalidation_status!='pending'
      AND (
        new.revalidated_source_account_id IS NOT old.revalidated_source_account_id
        OR new.revalidated_account_snapshot_id IS NOT old.revalidated_account_snapshot_id
        OR new.revalidated_evidence_ids_json IS NOT old.revalidated_evidence_ids_json
      )
    BEGIN
      SELECT RAISE(ABORT,'legacy revalidation evidence is immutable');
    END
    """,
    """
    CREATE TRIGGER legacy_import_item_binding_valid
    BEFORE UPDATE OF imported_persona_id,imported_persona_version_id
    ON legacy_import_items
    WHEN (new.imported_persona_id IS NULL) !=
        (new.imported_persona_version_id IS NULL)
      OR (
        new.imported_persona_id IS NOT NULL
        AND (
          new.imported_persona_version_id IS NULL
          OR NOT EXISTS(
            SELECT 1 FROM persona_versions version
            WHERE version.id=new.imported_persona_version_id
              AND version.persona_id=new.imported_persona_id
          )
        )
      )
    BEGIN
      SELECT RAISE(ABORT,'legacy import item binding is invalid');
    END
    """,
    """
    CREATE TRIGGER legacy_import_item_valid_evidence
    BEFORE UPDATE OF revalidation_status,revalidated_source_account_id,
      revalidated_account_snapshot_id,revalidated_evidence_ids_json
    ON legacy_import_items
    WHEN new.revalidation_status='valid'
      AND (
        NOT EXISTS(
          SELECT 1 FROM source_snapshots snapshot
          WHERE snapshot.id=new.revalidated_account_snapshot_id
            AND snapshot.source_platform='rednote'
            AND snapshot.source_type='account'
            AND snapshot.source_object_id=new.revalidated_source_account_id
        )
        OR NOT EXISTS(
          SELECT 1 FROM json_each(new.revalidated_evidence_ids_json) selected
          JOIN evidence_items evidence ON evidence.id=selected.value
          WHERE evidence.evidence_type='account_metadata'
            AND evidence.source_snapshot_id=new.revalidated_account_snapshot_id
            AND evidence.attributed_source_account_id=new.revalidated_source_account_id
        )
        OR NOT EXISTS(
          SELECT 1 FROM json_each(new.revalidated_evidence_ids_json) selected
          JOIN evidence_items evidence ON evidence.id=selected.value
          JOIN source_snapshots snapshot ON snapshot.id=evidence.source_snapshot_id
          WHERE evidence.evidence_type='person_expression'
            AND evidence.attributed_source_account_id=new.revalidated_source_account_id
            AND snapshot.source_type IN ('post','comment','reply')
            AND snapshot.author_source_account_id=new.revalidated_source_account_id
            AND evidence.text=snapshot.content_text
            AND length(trim(evidence.text))>0
        )
        OR EXISTS(
          SELECT 1 FROM json_each(new.revalidated_evidence_ids_json) selected
          LEFT JOIN evidence_items evidence ON evidence.id=selected.value
          WHERE selected.type!='text'
            OR evidence.id IS NULL
            OR evidence.attributed_source_account_id!=new.revalidated_source_account_id
            OR evidence.evidence_type NOT IN ('account_metadata','person_expression')
        )
      )
    BEGIN
      SELECT RAISE(ABORT,'valid legacy item requires current attributable evidence');
    END
    """,
    """
    CREATE TRIGGER legacy_import_item_binding_immutable
    BEFORE UPDATE OF imported_persona_id,imported_persona_version_id
    ON legacy_import_items
    WHEN old.imported_persona_id IS NOT NULL
      AND (
        new.imported_persona_id IS NOT old.imported_persona_id
        OR new.imported_persona_version_id IS NOT old.imported_persona_version_id
      )
    BEGIN
      SELECT RAISE(ABORT,'legacy import item binding is immutable');
    END
    """,
    """
    CREATE TRIGGER legacy_provenance_identity_immutable
    BEFORE UPDATE ON legacy_persona_provenance
    WHEN new.batch_id IS NOT old.batch_id
      OR new.item_id IS NOT old.item_id
      OR new.persona_id IS NOT old.persona_id
      OR new.persona_version_id IS NOT old.persona_version_id
      OR NOT (old.active=1 AND new.active=0)
    BEGIN
      SELECT RAISE(ABORT,'legacy provenance identity is immutable');
    END
    """,
    """
    CREATE TRIGGER legacy_provenance_no_delete
    BEFORE DELETE ON legacy_persona_provenance
    BEGIN
      SELECT RAISE(ABORT,'legacy provenance is immutable');
    END
    """,
)


_MIGRATION_006 = (
    """
    ALTER TABLE study_runs ADD COLUMN run_target_size INTEGER
      CHECK(run_target_size IS NULL OR run_target_size > 0)
    """,
    """
    CREATE TABLE study_progress_snapshots(
      study_run_id TEXT PRIMARY KEY,
      revision INTEGER NOT NULL CHECK(revision >= 1),
      snapshot_json TEXT NOT NULL CHECK(
        json_valid(snapshot_json) AND json_type(snapshot_json)='object'
      ),
      updated_at TEXT NOT NULL,
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id)
    )
    """,
)


_MIGRATION_007 = (
    """
    CREATE TABLE study_persona_dimension_schemas(
      study_run_id TEXT PRIMARY KEY,
      schema_version INTEGER NOT NULL CHECK(schema_version=1),
      dimensions_json TEXT NOT NULL CHECK(
        json_valid(dimensions_json) AND json_type(dimensions_json)='array'
      ),
      schema_hash TEXT NOT NULL CHECK(length(schema_hash)=64),
      created_at TEXT NOT NULL,
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id)
    )
    """,
    """
    CREATE TABLE study_persona_profiles(
      id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      source_account_id TEXT NOT NULL,
      persona_id TEXT NOT NULL,
      persona_version_id TEXT NOT NULL,
      discovered_sequence INTEGER NOT NULL CHECK(discovered_sequence > 0),
      evidence_depth TEXT NOT NULL CHECK(evidence_depth IN ('thin','moderate','rich')),
      cohort_eligibility TEXT NOT NULL CHECK(
        cohort_eligibility IN ('evidenced','unknown','contradicted')
      ),
      dimension_values_json TEXT NOT NULL CHECK(
        json_valid(dimension_values_json) AND json_type(dimension_values_json)='array'
      ),
      allowed_evidence_refs_json TEXT NOT NULL CHECK(
        json_valid(allowed_evidence_refs_json)
        AND json_type(allowed_evidence_refs_json)='array'
      ),
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      UNIQUE(study_run_id,source_account_id),
      UNIQUE(study_run_id,discovered_sequence),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(persona_id) REFERENCES personas(id),
      FOREIGN KEY(persona_version_id) REFERENCES persona_versions(id)
    )
    """,
    """
    CREATE INDEX idx_study_persona_profiles_run_sequence
    ON study_persona_profiles(study_run_id,discovered_sequence)
    """,
)

_MIGRATION_008 = (
    "ALTER TABLE study_runs ADD COLUMN action_required_code TEXT",
    "ALTER TABLE study_runs ADD COLUMN action_required_at TEXT",
    "ALTER TABLE usage_ledger ADD COLUMN failure_scope TEXT",
    "ALTER TABLE usage_ledger ADD COLUMN safe_failure_subtype TEXT",
    "ALTER TABLE usage_ledger ADD COLUMN http_status_code INTEGER",
    "ALTER TABLE usage_ledger ADD COLUMN retry_cycle INTEGER",
    "ALTER TABLE usage_ledger ADD COLUMN work_unit_hash TEXT",
)


_MIGRATION_009 = (
    """
    CREATE TABLE run_database_metadata(
      singleton INTEGER PRIMARY KEY CHECK(singleton=1),
      database_instance_id TEXT NOT NULL UNIQUE CHECK(length(database_instance_id)>0),
      canonical_path_digest TEXT NOT NULL CHECK(length(canonical_path_digest)=64),
      schema_contract_version INTEGER NOT NULL CHECK(schema_contract_version=5),
      created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE study_run_v5_controls(
      study_run_id TEXT PRIMARY KEY,
      scope_id TEXT NOT NULL CHECK(length(scope_id)>0),
      activation_id TEXT NOT NULL UNIQUE CHECK(length(activation_id)>0),
      run_database_instance_id TEXT NOT NULL,
      authority_database_instance_id TEXT NOT NULL CHECK(length(authority_database_instance_id)>0),
      authority_path_digest TEXT NOT NULL CHECK(length(authority_path_digest)=64),
      config_version_digest TEXT NOT NULL CHECK(length(config_version_digest)=64),
      checkpoint_version INTEGER NOT NULL CHECK(checkpoint_version=5),
      checkpoint_digest TEXT NOT NULL CHECK(length(checkpoint_digest)=64),
      checkpoint_revision INTEGER NOT NULL DEFAULT 0 CHECK(checkpoint_revision>=0),
      completion_source_admission TEXT NOT NULL DEFAULT 'open'
        CHECK(completion_source_admission IN ('open','sealed')),
      source_admission_seal_digest TEXT CHECK(
        source_admission_seal_digest IS NULL OR length(source_admission_seal_digest)=64
      ),
      abort_epoch INTEGER NOT NULL DEFAULT 0 CHECK(abort_epoch>=0),
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      CHECK(
        (completion_source_admission='open' AND source_admission_seal_digest IS NULL)
        OR
        (completion_source_admission='sealed' AND source_admission_seal_digest IS NOT NULL)
      ),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(run_database_instance_id)
        REFERENCES run_database_metadata(database_instance_id)
    )
    """,
    """
    CREATE TABLE run_authority_source_registry(
      source_kind TEXT PRIMARY KEY,
      business_table TEXT NOT NULL CHECK(length(business_table)>0),
      source_id_column TEXT NOT NULL CHECK(length(source_id_column)>0),
      core_builder_version TEXT NOT NULL CHECK(length(core_builder_version)>0),
      owner_class TEXT NOT NULL CHECK(owner_class='run_canonical_import'),
      pre_seal INTEGER NOT NULL CHECK(pre_seal IN (0,1)),
      ack_contract_version TEXT NOT NULL CHECK(length(ack_contract_version)>0)
    )
    """,
    """
    CREATE TABLE run_authority_source_contracts(
      source_kind TEXT PRIMARY KEY,
      allowed_predecessor_contract_json TEXT NOT NULL CHECK(
        json_valid(allowed_predecessor_contract_json)
        AND json_type(allowed_predecessor_contract_json)='array'
        AND json_array_length(allowed_predecessor_contract_json)>0
      ),
      allowed_authority_transition_contract_json TEXT NOT NULL CHECK(
        json_valid(allowed_authority_transition_contract_json)
        AND json_type(allowed_authority_transition_contract_json)='array'
        AND json_array_length(allowed_authority_transition_contract_json)>0
      ),
      spoof_crash_contract_version TEXT NOT NULL
        CHECK(length(spoof_crash_contract_version)>0),
      FOREIGN KEY(source_kind)
        REFERENCES run_authority_source_registry(source_kind)
    )
    """,
    """
    CREATE TABLE run_authority_source_rows(
      source_kind TEXT NOT NULL,
      source_id TEXT NOT NULL CHECK(length(source_id)>0),
      run_fact_commit_id TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL,
      PRIMARY KEY(source_kind,source_id),
      UNIQUE(source_kind,source_id,run_fact_commit_id),
      FOREIGN KEY(source_kind)
        REFERENCES run_authority_source_registry(source_kind),
      FOREIGN KEY(run_fact_commit_id)
        REFERENCES run_authority_import_facts(run_fact_commit_id)
        DEFERRABLE INITIALLY DEFERRED
    )
    """,
    """
    CREATE TABLE run_authority_import_facts(
      run_fact_commit_id TEXT PRIMARY KEY,
      source_kind TEXT NOT NULL,
      source_id TEXT NOT NULL CHECK(length(source_id)>0),
      source_core_digest TEXT NOT NULL CHECK(length(source_core_digest)=64),
      run_database_instance_id TEXT NOT NULL,
      run_schema_version INTEGER NOT NULL CHECK(run_schema_version=9),
      activation_or_registration_id TEXT NOT NULL CHECK(length(activation_or_registration_id)>0),
      checkpoint_or_generation_digest TEXT NOT NULL
        CHECK(length(checkpoint_or_generation_digest)=64),
      created_at TEXT NOT NULL,
      UNIQUE(source_kind,source_id),
      FOREIGN KEY(source_kind) REFERENCES run_authority_source_registry(source_kind),
      FOREIGN KEY(run_database_instance_id)
        REFERENCES run_database_metadata(database_instance_id),
      FOREIGN KEY(source_kind,source_id,run_fact_commit_id)
        REFERENCES run_authority_source_rows(
          source_kind,source_id,run_fact_commit_id
        ) DEFERRABLE INITIALLY DEFERRED
    )
    """,
    """
    CREATE TABLE budget_obligation_transition_receipts(
      transition_receipt_id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL,
      authority_recovery_intent_id TEXT,
      checkpoint_or_generation_digest TEXT NOT NULL
        CHECK(length(checkpoint_or_generation_digest)=64),
      source_core_digest TEXT NOT NULL CHECK(length(source_core_digest)=64),
      run_fact_commit_id TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL,
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id),
      FOREIGN KEY(authority_recovery_intent_id)
        REFERENCES authority_recovery_intents(authority_recovery_intent_id),
      FOREIGN KEY(run_fact_commit_id)
        REFERENCES run_authority_import_facts(run_fact_commit_id)
        DEFERRABLE INITIALLY DEFERRED
    )
    """,
    """
    CREATE TABLE reconciliation_disposition_intents(
      disposition_intent_id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL,
      checkpoint_or_generation_digest TEXT NOT NULL
        CHECK(length(checkpoint_or_generation_digest)=64),
      source_core_digest TEXT NOT NULL CHECK(length(source_core_digest)=64),
      run_fact_commit_id TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL,
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id),
      FOREIGN KEY(run_fact_commit_id)
        REFERENCES run_authority_import_facts(run_fact_commit_id)
        DEFERRABLE INITIALLY DEFERRED
    )
    """,
    """
    CREATE TABLE authority_recovery_intents(
      authority_recovery_intent_id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL,
      checkpoint_or_generation_digest TEXT NOT NULL
        CHECK(length(checkpoint_or_generation_digest)=64),
      source_core_digest TEXT NOT NULL CHECK(length(source_core_digest)=64),
      run_fact_commit_id TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL,
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id),
      FOREIGN KEY(run_fact_commit_id)
        REFERENCES run_authority_import_facts(run_fact_commit_id)
        DEFERRABLE INITIALLY DEFERRED
    )
    """,
    """
    CREATE TABLE provider_recovery_import_receipts(
      recovery_receipt_id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL,
      checkpoint_or_generation_digest TEXT NOT NULL
        CHECK(length(checkpoint_or_generation_digest)=64),
      source_core_digest TEXT NOT NULL CHECK(length(source_core_digest)=64),
      run_fact_commit_id TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL,
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id),
      FOREIGN KEY(run_fact_commit_id)
        REFERENCES run_authority_import_facts(run_fact_commit_id)
        DEFERRABLE INITIALLY DEFERRED
    )
    """,
    """
    CREATE TABLE model_pause_intents(
      pause_id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL,
      checkpoint_or_generation_digest TEXT NOT NULL
        CHECK(length(checkpoint_or_generation_digest)=64),
      source_core_digest TEXT NOT NULL CHECK(length(source_core_digest)=64),
      run_fact_commit_id TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL,
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id),
      FOREIGN KEY(run_fact_commit_id)
        REFERENCES run_authority_import_facts(run_fact_commit_id)
        DEFERRABLE INITIALLY DEFERRED
    )
    """,
    """
    CREATE TABLE model_recovery_receipts(
      recovery_id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL,
      checkpoint_or_generation_digest TEXT NOT NULL
        CHECK(length(checkpoint_or_generation_digest)=64),
      source_core_digest TEXT NOT NULL CHECK(length(source_core_digest)=64),
      run_fact_commit_id TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL,
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id),
      FOREIGN KEY(run_fact_commit_id)
        REFERENCES run_authority_import_facts(run_fact_commit_id)
        DEFERRABLE INITIALLY DEFERRED
    )
    """,
    """
    CREATE TABLE budget_authority_ack_import_receipts(
      ack_import_receipt_id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL,
      authority_recovery_intent_id TEXT,
      checkpoint_or_generation_digest TEXT NOT NULL
        CHECK(length(checkpoint_or_generation_digest)=64),
      source_core_digest TEXT NOT NULL CHECK(length(source_core_digest)=64),
      run_fact_commit_id TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL,
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id),
      FOREIGN KEY(authority_recovery_intent_id)
        REFERENCES authority_recovery_intents(authority_recovery_intent_id),
      FOREIGN KEY(run_fact_commit_id)
        REFERENCES run_authority_import_facts(run_fact_commit_id)
        DEFERRABLE INITIALLY DEFERRED
    )
    """,
    """
    CREATE TABLE study_creation_intents(
      creation_request_id TEXT PRIMARY KEY,
      user_id INTEGER NOT NULL,
      draft_id TEXT NOT NULL,
      idempotency_key TEXT NOT NULL CHECK(length(idempotency_key)>0),
      execution_mode TEXT NOT NULL CHECK(
        execution_mode IN ('fixture','integration','production')
      ),
      preallocated_run_id TEXT NOT NULL UNIQUE CHECK(length(preallocated_run_id)>0),
      query_text TEXT NOT NULL CHECK(length(trim(query_text))>0),
      query_digest TEXT NOT NULL CHECK(length(query_digest)=64),
      plan_json TEXT NOT NULL CHECK(json_valid(plan_json) AND json_type(plan_json)='object'),
      plan_digest TEXT NOT NULL CHECK(length(plan_digest)=64),
      config_json TEXT NOT NULL CHECK(json_valid(config_json) AND json_type(config_json)='object'),
      config_digest TEXT NOT NULL CHECK(length(config_digest)=64),
      locale TEXT NOT NULL CHECK(length(locale)>0),
      target_size INTEGER NOT NULL CHECK(target_size>0),
      preflight_registration_id TEXT NOT NULL CHECK(length(preflight_registration_id)>0),
      run_database_instance_id TEXT NOT NULL,
      run_database_path TEXT NOT NULL CHECK(length(run_database_path)>0),
      run_database_path_digest TEXT NOT NULL CHECK(length(run_database_path_digest)=64),
      intent_core_digest TEXT NOT NULL CHECK(length(intent_core_digest)=64),
      run_fact_commit_id TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL,
      UNIQUE(user_id,idempotency_key),
      FOREIGN KEY(user_id) REFERENCES app_users(id),
      FOREIGN KEY(draft_id) REFERENCES study_drafts(id),
      FOREIGN KEY(run_database_instance_id)
        REFERENCES run_database_metadata(database_instance_id),
      FOREIGN KEY(run_fact_commit_id)
        REFERENCES run_authority_import_facts(run_fact_commit_id)
        DEFERRABLE INITIALLY DEFERRED
    )
    """,
    """
    CREATE TABLE study_creation_intent_outcomes(
      outcome_id TEXT PRIMARY KEY,
      creation_request_id TEXT NOT NULL UNIQUE,
      outcome TEXT NOT NULL CHECK(
        outcome IN ('promoted','configuration_expired','rejected_active_run')
      ),
      activation_id TEXT,
      promotion_id TEXT,
      reason_code TEXT,
      created_at TEXT NOT NULL,
      CHECK(
        (outcome='promoted' AND activation_id IS NOT NULL AND promotion_id IS NOT NULL)
        OR
        (outcome!='promoted' AND activation_id IS NULL AND promotion_id IS NULL)
      ),
      FOREIGN KEY(creation_request_id)
        REFERENCES study_creation_intents(creation_request_id)
    )
    """,
    """
    CREATE TABLE study_activation_receipt_imports(
      activation_receipt_id TEXT PRIMARY KEY,
      creation_request_id TEXT NOT NULL UNIQUE,
      activation_id TEXT NOT NULL UNIQUE,
      preallocated_run_id TEXT NOT NULL UNIQUE,
      scope_id TEXT NOT NULL CHECK(length(scope_id)>0),
      registration_id TEXT NOT NULL CHECK(length(registration_id)>0),
      authority_database_instance_id TEXT NOT NULL
        CHECK(length(authority_database_instance_id)>0),
      authority_database_path TEXT NOT NULL CHECK(length(authority_database_path)>0),
      authority_path_digest TEXT NOT NULL CHECK(length(authority_path_digest)=64),
      authority_event_id TEXT NOT NULL UNIQUE,
      authority_event_sequence INTEGER NOT NULL CHECK(authority_event_sequence>0),
      authority_event_digest TEXT NOT NULL CHECK(length(authority_event_digest)=64),
      authority_batch_id TEXT NOT NULL CHECK(length(authority_batch_id)=64),
      authority_batch_digest TEXT NOT NULL CHECK(length(authority_batch_digest)=64),
      config_digest TEXT NOT NULL CHECK(length(config_digest)=64),
      valid_until TEXT NOT NULL CHECK(julianday(valid_until) IS NOT NULL),
      receipt_core_digest TEXT NOT NULL UNIQUE CHECK(length(receipt_core_digest)=64),
      created_at TEXT NOT NULL,
      FOREIGN KEY(creation_request_id)
        REFERENCES study_creation_intents(creation_request_id)
    )
    """,
    """
    CREATE TABLE provider_call_intents(
      provider_call_intent_id TEXT PRIMARY KEY,
      provider_call_id TEXT NOT NULL UNIQUE,
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL,
      canonical_work_key TEXT NOT NULL CHECK(length(canonical_work_key)>0),
      recovery_generation INTEGER NOT NULL CHECK(recovery_generation>=0),
      retry_cycle INTEGER NOT NULL CHECK(retry_cycle>=0),
      input_digest TEXT NOT NULL CHECK(length(input_digest)=64),
      canonical_request_digest TEXT NOT NULL CHECK(length(canonical_request_digest)=64),
      expected_authority_claim_epoch INTEGER NOT NULL
        CHECK(expected_authority_claim_epoch>=0),
      created_at TEXT NOT NULL,
      UNIQUE(activation_id,canonical_work_key,recovery_generation,retry_cycle),
      FOREIGN KEY(provider_call_id) REFERENCES provider_calls(id),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id)
        REFERENCES study_run_v5_controls(activation_id)
    )
    """,
    """
    CREATE TABLE verified_user_action_receipts(
      receipt_id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL,
      action_kind TEXT NOT NULL CHECK(action_kind='user_cancel'),
      action_digest TEXT NOT NULL CHECK(length(action_digest)=64),
      budget_proof_id TEXT,
      proof_import_digest TEXT,
      created_at TEXT NOT NULL,
      CHECK(
        (budget_proof_id IS NULL AND proof_import_digest IS NULL)
        OR
        (budget_proof_id IS NOT NULL AND proof_import_digest IS NOT NULL
          AND length(proof_import_digest)=64)
      ),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id),
      FOREIGN KEY(budget_proof_id) REFERENCES budget_completion_proofs(proof_id)
    )
    """,
    """
    CREATE TABLE local_failure_facts(
      failure_fact_id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL,
      safe_failure_class TEXT NOT NULL CHECK(length(safe_failure_class)>0),
      failure_digest TEXT NOT NULL CHECK(length(failure_digest)=64),
      created_at TEXT NOT NULL,
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id)
    )
    """,
    """
    CREATE TABLE run_close_intents(
      close_intent_id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL,
      scope_id TEXT NOT NULL,
      run_database_instance_id TEXT NOT NULL,
      close_episode_key TEXT NOT NULL CHECK(close_episode_key='collection'),
      close_kind TEXT NOT NULL CHECK(close_kind IN (
        'target_reached','evidence_exhausted','source_technical_limit',
        'tikhub_unavailable_drained_with_eligible'
      )),
      checkpoint_version INTEGER NOT NULL CHECK(checkpoint_version=5),
      checkpoint_digest TEXT NOT NULL CHECK(length(checkpoint_digest)=64),
      trigger_fact_id TEXT NOT NULL CHECK(length(trigger_fact_id)>0),
      trigger_fact_digest TEXT NOT NULL CHECK(length(trigger_fact_digest)=64),
      frontier_digest TEXT NOT NULL CHECK(length(frontier_digest)=64),
      workset_digest TEXT NOT NULL CHECK(length(workset_digest)=64),
      eligible_set_digest TEXT NOT NULL CHECK(length(eligible_set_digest)=64),
      blocking_obligation_set_digest TEXT NOT NULL
        CHECK(length(blocking_obligation_set_digest)=64),
      authority_ancestor_sequence INTEGER NOT NULL CHECK(authority_ancestor_sequence>=0),
      authority_ancestor_digest TEXT NOT NULL CHECK(length(authority_ancestor_digest)=64),
      recovery_generation INTEGER NOT NULL CHECK(recovery_generation>=0),
      close_source_core_digest TEXT NOT NULL CHECK(length(close_source_core_digest)=64),
      run_fact_commit_id TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL,
      UNIQUE(activation_id,close_episode_key),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id),
      FOREIGN KEY(run_database_instance_id)
        REFERENCES run_database_metadata(database_instance_id),
      FOREIGN KEY(run_fact_commit_id)
        REFERENCES run_authority_import_facts(run_fact_commit_id)
        DEFERRABLE INITIALLY DEFERRED
    )
    """,
    """
    CREATE TABLE run_abort_intents(
      abort_intent_id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL,
      scope_id TEXT NOT NULL,
      run_database_instance_id TEXT NOT NULL,
      abort_episode_key TEXT NOT NULL CHECK(abort_episode_key='run_terminal_abort'),
      abort_kind TEXT NOT NULL CHECK(abort_kind IN ('user_cancel','local_fatal')),
      requested_terminal_class TEXT NOT NULL
        CHECK(requested_terminal_class IN ('cancelled','fatal_internal')),
      checkpoint_version INTEGER NOT NULL CHECK(checkpoint_version=5),
      checkpoint_digest TEXT NOT NULL CHECK(length(checkpoint_digest)=64),
      blocking_obligation_set_digest TEXT NOT NULL
        CHECK(length(blocking_obligation_set_digest)=64),
      authority_ancestor_sequence INTEGER NOT NULL CHECK(authority_ancestor_sequence>=0),
      authority_ancestor_digest TEXT NOT NULL CHECK(length(authority_ancestor_digest)=64),
      recovery_generation INTEGER NOT NULL CHECK(recovery_generation>=0),
      verified_user_action_receipt_id TEXT,
      local_failure_fact_id TEXT,
      abort_source_core_digest TEXT NOT NULL CHECK(length(abort_source_core_digest)=64),
      run_fact_commit_id TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL,
      UNIQUE(activation_id,abort_episode_key),
      CHECK(
        (abort_kind='user_cancel' AND requested_terminal_class='cancelled'
          AND verified_user_action_receipt_id IS NOT NULL
          AND local_failure_fact_id IS NULL)
        OR
        (abort_kind='local_fatal' AND requested_terminal_class='fatal_internal'
          AND verified_user_action_receipt_id IS NULL
          AND local_failure_fact_id IS NOT NULL)
      ),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id),
      FOREIGN KEY(run_database_instance_id)
        REFERENCES run_database_metadata(database_instance_id),
      FOREIGN KEY(verified_user_action_receipt_id)
        REFERENCES verified_user_action_receipts(receipt_id),
      FOREIGN KEY(local_failure_fact_id)
        REFERENCES local_failure_facts(failure_fact_id),
      FOREIGN KEY(run_fact_commit_id)
        REFERENCES run_authority_import_facts(run_fact_commit_id)
        DEFERRABLE INITIALLY DEFERRED
    )
    """,
    """
    CREATE TABLE run_completion_barrier_receipts(
      barrier_receipt_id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      scope_id TEXT NOT NULL,
      activation_id TEXT NOT NULL UNIQUE,
      run_database_instance_id TEXT NOT NULL,
      checkpoint_version INTEGER NOT NULL CHECK(checkpoint_version=5),
      checkpoint_digest TEXT NOT NULL CHECK(length(checkpoint_digest)=64),
      proof_source_set_digest TEXT NOT NULL CHECK(length(proof_source_set_digest)=64),
      authority_ack_set_digest TEXT NOT NULL CHECK(length(authority_ack_set_digest)=64),
      budget_final_confirmation_digest TEXT NOT NULL
        CHECK(length(budget_final_confirmation_digest)=64),
      fence_digest TEXT NOT NULL CHECK(length(fence_digest)=64),
      watermark_digest TEXT NOT NULL CHECK(length(watermark_digest)=64),
      attempt_set_digest TEXT NOT NULL CHECK(length(attempt_set_digest)=64),
      obligation_set_digest TEXT NOT NULL CHECK(length(obligation_set_digest)=64),
      authority_ancestor_sequence INTEGER NOT NULL CHECK(authority_ancestor_sequence>=0),
      authority_ancestor_digest TEXT NOT NULL CHECK(length(authority_ancestor_digest)=64),
      barrier_core_digest TEXT NOT NULL CHECK(length(barrier_core_digest)=64),
      run_fact_commit_id TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL,
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id),
      FOREIGN KEY(run_database_instance_id)
        REFERENCES run_database_metadata(database_instance_id),
      FOREIGN KEY(run_fact_commit_id)
        REFERENCES run_authority_import_facts(run_fact_commit_id)
        DEFERRABLE INITIALLY DEFERRED
    )
    """,
    """
    CREATE TABLE blocking_obligations(
      obligation_id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL,
      stage TEXT NOT NULL CHECK(length(stage)>0),
      obligation_kind TEXT NOT NULL CHECK(obligation_kind IN (
        'budget_reconciliation','budget_authority_recovery',
        'provider_availability','model_stage','cancellation','local_fatal',
        'target_close','evidence_exhausted','source_technical_limit'
      )),
      safe_action_code TEXT NOT NULL CHECK(length(safe_action_code)>0),
      source_id TEXT NOT NULL CHECK(length(source_id)>0),
      source_digest TEXT NOT NULL CHECK(length(source_digest)=64),
      recovery_generation INTEGER NOT NULL CHECK(recovery_generation>=0),
      input_state_digest TEXT NOT NULL CHECK(length(input_state_digest)=64),
      priority INTEGER NOT NULL CHECK(priority>=0),
      created_sequence INTEGER NOT NULL CHECK(created_sequence>0),
      created_at TEXT NOT NULL,
      UNIQUE(activation_id,obligation_kind,source_id),
      UNIQUE(activation_id,created_sequence),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id)
    )
    """,
    """
    CREATE TABLE blocking_obligation_transitions(
      obligation_id TEXT NOT NULL,
      transition_sequence INTEGER NOT NULL CHECK(transition_sequence>0),
      from_state TEXT NOT NULL CHECK(
        from_state IN ('absent','open','resolved','superseded','failed')
      ),
      to_state TEXT NOT NULL CHECK(
        to_state IN ('open','resolved','superseded','failed')
      ),
      from_phase TEXT NOT NULL CHECK(length(from_phase)>0),
      to_phase TEXT NOT NULL CHECK(length(to_phase)>0),
      transition_source_id TEXT NOT NULL CHECK(length(transition_source_id)>0),
      transition_source_digest TEXT NOT NULL CHECK(length(transition_source_digest)=64),
      created_at TEXT NOT NULL,
      PRIMARY KEY(obligation_id,transition_sequence),
      UNIQUE(transition_source_id,transition_source_digest),
      FOREIGN KEY(obligation_id) REFERENCES blocking_obligations(obligation_id)
    )
    """,
    """
    CREATE TABLE budget_completion_proofs(
      proof_id TEXT PRIMARY KEY,
      scope_id TEXT NOT NULL,
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL UNIQUE,
      fence_epoch INTEGER NOT NULL CHECK(fence_epoch>=0),
      fence_event_sequence INTEGER NOT NULL CHECK(fence_event_sequence>=0),
      base_watermark INTEGER NOT NULL CHECK(base_watermark>=0),
      probe_watermark INTEGER NOT NULL CHECK(probe_watermark>=0),
      effective_watermark INTEGER NOT NULL CHECK(effective_watermark>=0),
      attempt_set_digest TEXT NOT NULL CHECK(length(attempt_set_digest)=64),
      historical_guard_digest TEXT NOT NULL CHECK(length(historical_guard_digest)=64),
      coverage_digest TEXT NOT NULL CHECK(length(coverage_digest)=64),
      barrier_digest TEXT NOT NULL CHECK(length(barrier_digest)=64),
      terminal_control_digest TEXT NOT NULL CHECK(length(terminal_control_digest)=64),
      predecessor_digest TEXT NOT NULL CHECK(length(predecessor_digest)=64),
      final_budget_ack_digest TEXT NOT NULL CHECK(length(final_budget_ack_digest)=64),
      run_committed_microusd INTEGER NOT NULL CHECK(
        run_committed_microusd>=0 AND run_committed_microusd<=7000000
      ),
      billed_coverage_microusd INTEGER NOT NULL CHECK(
        billed_coverage_microusd>=0
        AND billed_coverage_microusd<=run_committed_microusd
      ),
      authority_event_sequence INTEGER NOT NULL CHECK(authority_event_sequence>=0),
      authority_event_digest TEXT NOT NULL CHECK(length(authority_event_digest)=64),
      import_digest TEXT NOT NULL CHECK(length(import_digest)=64),
      created_at TEXT NOT NULL,
      UNIQUE(scope_id,study_run_id,fence_epoch,fence_event_sequence,effective_watermark),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id)
    )
    """,
    """
    CREATE TABLE budget_integrity_failure_imports(
      failure_import_id TEXT PRIMARY KEY,
      scope_id TEXT NOT NULL CHECK(length(scope_id)>0),
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL UNIQUE,
      authority_database_instance_id TEXT NOT NULL
        CHECK(length(authority_database_instance_id)>0),
      authority_path_digest TEXT NOT NULL CHECK(length(authority_path_digest)=64),
      authority_event_kind TEXT NOT NULL CHECK(
        authority_event_kind='budget_integrity_failed'
      ),
      authority_event_sequence INTEGER NOT NULL
        CHECK(authority_event_sequence>=0),
      authority_event_digest TEXT NOT NULL
        CHECK(length(authority_event_digest)=64),
      authority_batch_id TEXT NOT NULL CHECK(length(authority_batch_id)>0),
      authority_batch_digest TEXT NOT NULL
        CHECK(length(authority_batch_digest)=64),
      authority_anchor_sequence INTEGER NOT NULL
        CHECK(authority_anchor_sequence>=authority_event_sequence),
      authority_anchor_digest TEXT NOT NULL
        CHECK(length(authority_anchor_digest)=64),
      import_digest TEXT NOT NULL UNIQUE CHECK(length(import_digest)=64),
      created_at TEXT NOT NULL,
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id)
    )
    """,
    """
    CREATE TABLE run_terminal_state_commits(
      terminal_commit_id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL UNIQUE,
      terminal_status TEXT NOT NULL CHECK(terminal_status IN (
        'report_ready','cancelled','failed'
      )),
      terminal_reason TEXT NOT NULL CHECK(length(terminal_reason)>0),
      checkpoint_digest TEXT NOT NULL CHECK(length(checkpoint_digest)=64),
      budget_proof_id TEXT,
      obligation_set_digest TEXT NOT NULL CHECK(length(obligation_set_digest)=64),
      model_terminal_digest TEXT NOT NULL CHECK(length(model_terminal_digest)=64),
      terminal_state_digest TEXT NOT NULL CHECK(length(terminal_state_digest)=64),
      created_at TEXT NOT NULL,
      CHECK(terminal_status!='report_ready' OR budget_proof_id IS NOT NULL),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id),
      FOREIGN KEY(budget_proof_id) REFERENCES budget_completion_proofs(proof_id)
    )
    """,
    """
    CREATE TABLE run_terminal_receipts(
      release_id TEXT PRIMARY KEY,
      terminal_commit_id TEXT NOT NULL UNIQUE,
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL UNIQUE,
      terminal_state_digest TEXT NOT NULL CHECK(length(terminal_state_digest)=64),
      receipt_state_digest TEXT NOT NULL CHECK(length(receipt_state_digest)=64),
      proof_identity_digest TEXT NOT NULL CHECK(length(proof_identity_digest)=64),
      run_fact_commit_id TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL,
      FOREIGN KEY(terminal_commit_id)
        REFERENCES run_terminal_state_commits(terminal_commit_id),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id),
      FOREIGN KEY(run_fact_commit_id)
        REFERENCES run_authority_import_facts(run_fact_commit_id)
        DEFERRABLE INITIALLY DEFERRED
    )
    """,
    """
    CREATE TABLE post_seal_authority_retries(
      retry_id TEXT PRIMARY KEY,
      study_run_id TEXT NOT NULL,
      activation_id TEXT NOT NULL,
      retry_kind TEXT NOT NULL CHECK(retry_kind IN (
        'terminal_control_import','completion_barrier_import',
        'budget_proof_read_import','terminal_release'
      )),
      canonical_source_id TEXT NOT NULL CHECK(length(canonical_source_id)>0),
      source_admission_seal_digest TEXT NOT NULL
        CHECK(length(source_admission_seal_digest)=64),
      last_trusted_anchor_digest TEXT NOT NULL
        CHECK(length(last_trusted_anchor_digest)=64),
      retry_ordinal INTEGER NOT NULL CHECK(retry_ordinal>0),
      available_at TEXT NOT NULL,
      safe_failure_code TEXT NOT NULL CHECK(length(safe_failure_code)>0),
      created_at TEXT NOT NULL,
      UNIQUE(activation_id,retry_kind,canonical_source_id,retry_ordinal),
      FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
      FOREIGN KEY(activation_id) REFERENCES study_run_v5_controls(activation_id)
    )
    """,
    """
    CREATE INDEX idx_run_authority_import_facts_activation
    ON run_authority_import_facts(activation_or_registration_id,created_at)
    """,
    """
    CREATE INDEX idx_blocking_obligations_activation_sequence
    ON blocking_obligations(activation_id,created_sequence)
    """,
    """
    CREATE INDEX idx_post_seal_authority_retries_available
    ON post_seal_authority_retries(activation_id,available_at)
    """,
    """
    INSERT INTO run_authority_source_registry VALUES
      ('study_creation_intent','study_creation_intents','creation_request_id',
       'study_creation_intent_core:v1','run_canonical_import',0,'activation_ack:v1')
    """,
    """
    INSERT INTO run_authority_source_registry VALUES
      ('run_close_intent.v1','run_close_intents','close_intent_id',
       'run_close_intent_core:v1','run_canonical_import',1,'run_close_fence_ack:v1')
    """,
    """
    INSERT INTO run_authority_source_registry VALUES
      ('run_abort_intent.v1','run_abort_intents','abort_intent_id',
       'run_abort_intent_core:v1','run_canonical_import',0,'run_abort_fence_ack:v1')
    """,
    """
    INSERT INTO run_authority_source_registry VALUES
      ('run_completion_barrier_receipt.v1','run_completion_barrier_receipts',
       'barrier_receipt_id','run_completion_barrier_core:v1',
       'run_canonical_import',0,'barrier_import_ack:v1')
    """,
    """
    INSERT INTO run_authority_source_registry VALUES
      ('budget_obligation_transition_receipt','budget_obligation_transition_receipts',
       'transition_receipt_id','budget_obligation_transition_core:v1',
       'run_canonical_import',1,'budget_transition_ack:v1')
    """,
    """
    INSERT INTO run_authority_source_registry VALUES
      ('reconciliation_disposition_intent','reconciliation_disposition_intents',
       'disposition_intent_id','reconciliation_disposition_core:v1',
       'run_canonical_import',1,'reconciliation_disposition_ack:v1')
    """,
    """
    INSERT INTO run_authority_source_registry VALUES
      ('authority_recovery_intent','authority_recovery_intents',
       'authority_recovery_intent_id','budget_authority_recovery_intent:v1',
       'run_canonical_import',1,'authority_recovery_ack:v1')
    """,
    """
    INSERT INTO run_authority_source_registry VALUES
      ('provider_recovery_import_receipt','provider_recovery_import_receipts',
       'recovery_receipt_id','provider_recovery_import_core:v1',
       'run_canonical_import',1,'provider_recovery_ack:v1')
    """,
    """
    INSERT INTO run_authority_source_registry VALUES
      ('model_pause_intent','model_pause_intents','pause_id',
       'model_pause_core:v1','run_canonical_import',1,'model_pause_ack:v1')
    """,
    """
    INSERT INTO run_authority_source_registry VALUES
      ('model_recovery_succeeded','model_recovery_receipts','recovery_id',
       'model_recovery_core:v1','run_canonical_import',1,'model_recovery_ack:v1')
    """,
    """
    INSERT INTO run_authority_source_registry VALUES
      ('budget_authority_ack_import_receipt','budget_authority_ack_import_receipts',
       'ack_import_receipt_id','budget_authority_ack_import_core:v1',
       'run_canonical_import',1,'budget_ack_final_confirmation:v1')
    """,
    """
    INSERT INTO run_authority_source_registry VALUES
      ('run_terminal_receipt','run_terminal_receipts','release_id',
       'run_terminal_receipt_core:v1','run_canonical_import',0,'run_release_ack:v1')
    """,
    """
    INSERT INTO run_authority_source_contracts(
      source_kind,allowed_predecessor_contract_json,
      allowed_authority_transition_contract_json,spoof_crash_contract_version
    )
    SELECT source_kind,
           '["source_business_row_committed","authority_event_anchored"]',
           json_array(ack_contract_version,'run_ack_imported'),
           'run_authority_source_spoof_crash:v1'
    FROM run_authority_source_registry
    """,
    """
    CREATE TRIGGER study_run_v5_controls_legal_update
    BEFORE UPDATE ON study_run_v5_controls
    WHEN NEW.study_run_id<>OLD.study_run_id
      OR NEW.scope_id<>OLD.scope_id
      OR NEW.activation_id<>OLD.activation_id
      OR NEW.run_database_instance_id<>OLD.run_database_instance_id
      OR NEW.authority_database_instance_id<>OLD.authority_database_instance_id
      OR NEW.authority_path_digest<>OLD.authority_path_digest
      OR NEW.config_version_digest<>OLD.config_version_digest
      OR NEW.created_at<>OLD.created_at
      OR NEW.checkpoint_version<>5
      OR NEW.abort_epoch<OLD.abort_epoch
      OR (
        NEW.checkpoint_digest<>OLD.checkpoint_digest
        AND (
          OLD.completion_source_admission<>'open'
          OR NEW.completion_source_admission<>'open'
          OR NEW.checkpoint_revision<>OLD.checkpoint_revision+1
          OR NEW.updated_at=OLD.updated_at
        )
      )
      OR (
        NEW.checkpoint_digest=OLD.checkpoint_digest
        AND NEW.checkpoint_revision<>OLD.checkpoint_revision
      )
      OR (
        OLD.completion_source_admission='open'
        AND NEW.completion_source_admission='sealed'
        AND (
          EXISTS(
            SELECT 1 FROM blocking_obligations o
            WHERE o.activation_id=OLD.activation_id
              AND o.obligation_kind='budget_authority_recovery'
              AND COALESCE((
                SELECT transition.to_state
                FROM blocking_obligation_transitions transition
                WHERE transition.obligation_id=o.obligation_id
                ORDER BY transition.transition_sequence DESC
                LIMIT 1
              ),'open') IN ('open','failed')
          )
          OR EXISTS(
            SELECT 1 FROM blocking_obligations o
            WHERE o.activation_id=OLD.activation_id
              AND o.obligation_kind='budget_authority_recovery'
              AND NOT EXISTS(
                SELECT 1
                FROM authority_recovery_intents intent
                JOIN budget_obligation_transition_receipts transition_receipt
                  ON transition_receipt.authority_recovery_intent_id=
                     intent.authority_recovery_intent_id
                 AND transition_receipt.study_run_id=intent.study_run_id
                 AND transition_receipt.activation_id=intent.activation_id
                 AND transition_receipt.checkpoint_or_generation_digest=
                     intent.checkpoint_or_generation_digest
                JOIN budget_authority_ack_import_receipts final_receipt
                  ON final_receipt.authority_recovery_intent_id=
                     intent.authority_recovery_intent_id
                 AND final_receipt.study_run_id=intent.study_run_id
                 AND final_receipt.activation_id=intent.activation_id
                 AND final_receipt.checkpoint_or_generation_digest=
                     intent.checkpoint_or_generation_digest
                WHERE intent.authority_recovery_intent_id=o.source_id
                  AND intent.study_run_id=o.study_run_id
                  AND intent.activation_id=o.activation_id
                  AND intent.checkpoint_or_generation_digest=OLD.checkpoint_digest
              )
          )
          OR EXISTS(
            SELECT 1 FROM authority_recovery_intents intent
            WHERE intent.study_run_id=OLD.study_run_id
              AND intent.activation_id=OLD.activation_id
              AND NOT EXISTS(
                SELECT 1 FROM blocking_obligations o
                WHERE o.study_run_id=intent.study_run_id
                  AND o.activation_id=intent.activation_id
                  AND o.obligation_kind='budget_authority_recovery'
                  AND o.source_id=intent.authority_recovery_intent_id
              )
          )
        )
      )
      OR (OLD.completion_source_admission='sealed' AND (
        NEW.completion_source_admission<>'sealed'
        OR NEW.source_admission_seal_digest<>OLD.source_admission_seal_digest
        OR NEW.checkpoint_digest<>OLD.checkpoint_digest
        OR NEW.checkpoint_revision<>OLD.checkpoint_revision
      ))
    BEGIN
      SELECT RAISE(ABORT,'illegal v5 run control transition');
    END
    """,
    """
    CREATE TRIGGER run_authority_import_facts_reject_after_seal
    BEFORE INSERT ON run_authority_import_facts
    WHEN EXISTS(
      SELECT 1
      FROM study_run_v5_controls c
      JOIN run_authority_source_registry r ON r.source_kind=NEW.source_kind
      WHERE c.activation_id=NEW.activation_or_registration_id
        AND c.completion_source_admission='sealed'
        AND r.pre_seal=1
    )
    BEGIN
      SELECT RAISE(ABORT,'completion source admission is sealed');
    END
    """,
    """
    CREATE TRIGGER run_authority_import_facts_reject_abort_after_proof
    BEFORE INSERT ON run_authority_import_facts
    WHEN NEW.source_kind='run_abort_intent.v1' AND EXISTS(
      SELECT 1 FROM budget_completion_proofs proof
      WHERE proof.activation_id=NEW.activation_or_registration_id
    )
    BEGIN
      SELECT RAISE(ABORT,'authority abort is frozen by completion proof');
    END
    """,
    """
    CREATE TRIGGER run_authority_import_facts_reject_after_terminal
    BEFORE INSERT ON run_authority_import_facts
    WHEN EXISTS(
      SELECT 1 FROM run_terminal_state_commits terminal
      WHERE terminal.activation_id=NEW.activation_or_registration_id
    ) AND (
      NEW.source_kind<>'run_terminal_receipt'
      OR EXISTS(
        SELECT 1 FROM run_terminal_receipts receipt
        WHERE receipt.activation_id=NEW.activation_or_registration_id
      )
    )
    BEGIN
      SELECT RAISE(ABORT,'terminal state rejects new completion source');
    END
    """,
    """
    CREATE TRIGGER study_creation_intents_require_provenance
    BEFORE INSERT ON study_creation_intents
    WHEN NOT EXISTS(
      SELECT 1 FROM run_authority_import_facts f
      WHERE f.run_fact_commit_id=NEW.run_fact_commit_id
        AND f.source_kind='study_creation_intent'
        AND f.source_id=NEW.creation_request_id
        AND f.source_core_digest=NEW.intent_core_digest
        AND f.run_database_instance_id=NEW.run_database_instance_id
        AND f.activation_or_registration_id=NEW.preflight_registration_id
        AND f.checkpoint_or_generation_digest=NEW.config_digest
    )
    BEGIN
      SELECT RAISE(ABORT,'creation intent provenance mismatch');
    END
    """,
    """
    CREATE TRIGGER study_creation_intent_outcomes_require_promoted_activation
    BEFORE INSERT ON study_creation_intent_outcomes
    WHEN NEW.outcome='promoted' AND NOT EXISTS(
      SELECT 1
      FROM study_creation_intents intent
      JOIN study_run_v5_controls control
        ON control.study_run_id=intent.preallocated_run_id
       AND control.activation_id=NEW.activation_id
      WHERE intent.creation_request_id=NEW.creation_request_id
    )
    BEGIN
      SELECT RAISE(ABORT,'promoted creation activation mismatch');
    END
    """,
    """
    CREATE TRIGGER study_activation_receipt_imports_require_intent
    BEFORE INSERT ON study_activation_receipt_imports
    WHEN NOT EXISTS(
      SELECT 1
      FROM study_creation_intents intent
      WHERE intent.creation_request_id=NEW.creation_request_id
        AND intent.preallocated_run_id=NEW.preallocated_run_id
        AND intent.preflight_registration_id=NEW.registration_id
        AND intent.config_digest=NEW.config_digest
    )
    BEGIN
      SELECT RAISE(ABORT,'activation receipt intent identity mismatch');
    END
    """,
    """
    CREATE TRIGGER run_close_intents_require_provenance
    BEFORE INSERT ON run_close_intents
    WHEN NOT EXISTS(
      SELECT 1 FROM run_authority_import_facts f
      WHERE f.run_fact_commit_id=NEW.run_fact_commit_id
        AND f.source_kind='run_close_intent.v1'
        AND f.source_id=NEW.close_intent_id
        AND f.source_core_digest=NEW.close_source_core_digest
        AND f.run_database_instance_id=NEW.run_database_instance_id
        AND f.activation_or_registration_id=NEW.activation_id
        AND f.checkpoint_or_generation_digest=NEW.checkpoint_digest
    )
    BEGIN
      SELECT RAISE(ABORT,'close intent provenance mismatch');
    END
    """,
    """
    CREATE TRIGGER run_abort_intents_require_provenance
    BEFORE INSERT ON run_abort_intents
    WHEN NOT EXISTS(
      SELECT 1 FROM run_authority_import_facts f
      WHERE f.run_fact_commit_id=NEW.run_fact_commit_id
        AND f.source_kind='run_abort_intent.v1'
        AND f.source_id=NEW.abort_intent_id
        AND f.source_core_digest=NEW.abort_source_core_digest
        AND f.run_database_instance_id=NEW.run_database_instance_id
        AND f.activation_or_registration_id=NEW.activation_id
        AND f.checkpoint_or_generation_digest=NEW.checkpoint_digest
    )
    BEGIN
      SELECT RAISE(ABORT,'abort intent provenance mismatch');
    END
    """,
    """
    CREATE TRIGGER run_completion_barrier_receipts_require_provenance
    BEFORE INSERT ON run_completion_barrier_receipts
    WHEN NOT EXISTS(
      SELECT 1 FROM run_authority_import_facts f
      WHERE f.run_fact_commit_id=NEW.run_fact_commit_id
        AND f.source_kind='run_completion_barrier_receipt.v1'
        AND f.source_id=NEW.barrier_receipt_id
        AND f.source_core_digest=NEW.barrier_core_digest
        AND f.run_database_instance_id=NEW.run_database_instance_id
        AND f.activation_or_registration_id=NEW.activation_id
        AND f.checkpoint_or_generation_digest=NEW.checkpoint_digest
    )
    BEGIN
      SELECT RAISE(ABORT,'completion barrier provenance mismatch');
    END
    """,
    """
    CREATE TRIGGER run_terminal_receipts_require_provenance
    BEFORE INSERT ON run_terminal_receipts
    WHEN NOT EXISTS(
      SELECT 1 FROM run_authority_import_facts f
      WHERE f.run_fact_commit_id=NEW.run_fact_commit_id
        AND f.source_kind='run_terminal_receipt'
        AND f.source_id=NEW.release_id
        AND f.source_core_digest=NEW.receipt_state_digest
        AND f.activation_or_registration_id=NEW.activation_id
    )
    BEGIN
      SELECT RAISE(ABORT,'terminal receipt provenance mismatch');
    END
    """,
    """
    CREATE TRIGGER blocking_obligation_transitions_legal_insert
    BEFORE INSERT ON blocking_obligation_transitions
    WHEN (
      NEW.transition_sequence=1
      AND (NEW.from_state<>'absent' OR NEW.to_state<>'open')
    ) OR (
      NEW.transition_sequence>1
      AND NOT EXISTS(
        SELECT 1 FROM blocking_obligation_transitions previous
        WHERE previous.obligation_id=NEW.obligation_id
          AND previous.transition_sequence=NEW.transition_sequence-1
          AND previous.to_state='open'
          AND previous.to_state=NEW.from_state
          AND previous.to_phase=NEW.from_phase
      )
    ) OR (
      NEW.transition_sequence>1 AND NEW.to_state='open'
    )
    BEGIN
      SELECT RAISE(ABORT,'illegal blocking obligation transition');
    END
    """,
    """
    CREATE TRIGGER blocking_obligations_reject_recovery_after_seal
    BEFORE INSERT ON blocking_obligations
    WHEN NEW.obligation_kind='budget_authority_recovery'
      AND EXISTS(
        SELECT 1 FROM study_run_v5_controls c
        WHERE c.activation_id=NEW.activation_id
          AND c.completion_source_admission='sealed'
      )
    BEGIN
      SELECT RAISE(ABORT,'authority recovery cannot start after seal');
    END
    """,
    """
    CREATE TRIGGER post_seal_authority_retries_require_seal
    BEFORE INSERT ON post_seal_authority_retries
    WHEN NOT EXISTS(
      SELECT 1 FROM study_run_v5_controls c
      WHERE c.activation_id=NEW.activation_id
        AND c.completion_source_admission='sealed'
        AND c.source_admission_seal_digest=NEW.source_admission_seal_digest
    )
    BEGIN
      SELECT RAISE(ABORT,'post-seal retry requires matching seal');
    END
    """,
)


_RUN_V5_TERMINAL_BLOCKED_WORK_TABLES = (
    "provider_call_intents",
    "verified_user_action_receipts",
    "local_failure_facts",
    "budget_integrity_failure_imports",
)

_MIGRATION_009 += tuple(
    f"""
    CREATE TRIGGER {table}_reject_after_terminal
    BEFORE INSERT ON {table}
    WHEN EXISTS(
      SELECT 1 FROM run_terminal_state_commits terminal
      WHERE terminal.study_run_id=NEW.study_run_id
        AND terminal.activation_id=NEW.activation_id
    )
    BEGIN
      SELECT RAISE(ABORT,'terminal state rejects new completion work');
    END
    """
    for table in _RUN_V5_TERMINAL_BLOCKED_WORK_TABLES
)


_RUN_V5_IMMUTABLE_TABLES = (
    "run_database_metadata",
    "run_authority_source_registry",
    "run_authority_source_contracts",
    "run_authority_source_rows",
    "run_authority_import_facts",
    "budget_obligation_transition_receipts",
    "reconciliation_disposition_intents",
    "authority_recovery_intents",
    "provider_recovery_import_receipts",
    "model_pause_intents",
    "model_recovery_receipts",
    "budget_authority_ack_import_receipts",
    "study_creation_intents",
    "study_creation_intent_outcomes",
    "study_activation_receipt_imports",
    "provider_call_intents",
    "verified_user_action_receipts",
    "local_failure_facts",
    "run_close_intents",
    "run_abort_intents",
    "run_completion_barrier_receipts",
    "blocking_obligations",
    "blocking_obligation_transitions",
    "budget_completion_proofs",
    "budget_integrity_failure_imports",
    "run_terminal_state_commits",
    "run_terminal_receipts",
    "post_seal_authority_retries",
)

_MIGRATION_009 += tuple(
    f"""
    CREATE TRIGGER {table}_no_update
    BEFORE UPDATE ON {table}
    BEGIN
      SELECT RAISE(ABORT,'{table} is append only');
    END
    """
    for table in _RUN_V5_IMMUTABLE_TABLES
) + tuple(
    f"""
    CREATE TRIGGER {table}_no_delete
    BEFORE DELETE ON {table}
    BEGIN
      SELECT RAISE(ABORT,'{table} is append only');
    END
    """
    for table in _RUN_V5_IMMUTABLE_TABLES
)


_RUN_V5_IDENTITY_CONFLICTS = {
    "run_database_metadata": (
        "existing.singleton=NEW.singleton "
        "OR existing.database_instance_id=NEW.database_instance_id"
    ),
    "study_run_v5_controls": (
        "existing.study_run_id=NEW.study_run_id "
        "OR existing.activation_id=NEW.activation_id"
    ),
    "run_authority_source_registry": "existing.source_kind=NEW.source_kind",
    "run_authority_source_contracts": "existing.source_kind=NEW.source_kind",
    "run_authority_source_rows": (
        "(existing.source_kind=NEW.source_kind AND existing.source_id=NEW.source_id) "
        "OR existing.run_fact_commit_id=NEW.run_fact_commit_id"
    ),
    "run_authority_import_facts": (
        "existing.run_fact_commit_id=NEW.run_fact_commit_id "
        "OR (existing.source_kind=NEW.source_kind AND existing.source_id=NEW.source_id)"
    ),
    "budget_obligation_transition_receipts": (
        "existing.transition_receipt_id=NEW.transition_receipt_id "
        "OR existing.run_fact_commit_id=NEW.run_fact_commit_id"
    ),
    "reconciliation_disposition_intents": (
        "existing.disposition_intent_id=NEW.disposition_intent_id "
        "OR existing.run_fact_commit_id=NEW.run_fact_commit_id"
    ),
    "authority_recovery_intents": (
        "existing.authority_recovery_intent_id=NEW.authority_recovery_intent_id "
        "OR existing.run_fact_commit_id=NEW.run_fact_commit_id"
    ),
    "provider_recovery_import_receipts": (
        "existing.recovery_receipt_id=NEW.recovery_receipt_id "
        "OR existing.run_fact_commit_id=NEW.run_fact_commit_id"
    ),
    "model_pause_intents": (
        "existing.pause_id=NEW.pause_id "
        "OR existing.run_fact_commit_id=NEW.run_fact_commit_id"
    ),
    "model_recovery_receipts": (
        "existing.recovery_id=NEW.recovery_id "
        "OR existing.run_fact_commit_id=NEW.run_fact_commit_id"
    ),
    "budget_authority_ack_import_receipts": (
        "existing.ack_import_receipt_id=NEW.ack_import_receipt_id "
        "OR existing.run_fact_commit_id=NEW.run_fact_commit_id"
    ),
    "study_creation_intents": (
        "existing.creation_request_id=NEW.creation_request_id "
        "OR (existing.user_id=NEW.user_id "
        "AND existing.idempotency_key=NEW.idempotency_key) "
        "OR existing.preallocated_run_id=NEW.preallocated_run_id "
        "OR existing.run_fact_commit_id=NEW.run_fact_commit_id"
    ),
    "study_creation_intent_outcomes": (
        "existing.outcome_id=NEW.outcome_id "
        "OR existing.creation_request_id=NEW.creation_request_id"
    ),
    "study_activation_receipt_imports": (
        "existing.activation_receipt_id=NEW.activation_receipt_id "
        "OR existing.creation_request_id=NEW.creation_request_id "
        "OR existing.activation_id=NEW.activation_id "
        "OR existing.preallocated_run_id=NEW.preallocated_run_id "
        "OR existing.authority_event_id=NEW.authority_event_id "
        "OR existing.receipt_core_digest=NEW.receipt_core_digest"
    ),
    "provider_call_intents": (
        "existing.provider_call_intent_id=NEW.provider_call_intent_id "
        "OR existing.provider_call_id=NEW.provider_call_id "
        "OR (existing.activation_id=NEW.activation_id "
        "AND existing.canonical_work_key=NEW.canonical_work_key "
        "AND existing.recovery_generation=NEW.recovery_generation "
        "AND existing.retry_cycle=NEW.retry_cycle)"
    ),
    "verified_user_action_receipts": "existing.receipt_id=NEW.receipt_id",
    "local_failure_facts": "existing.failure_fact_id=NEW.failure_fact_id",
    "run_close_intents": (
        "existing.close_intent_id=NEW.close_intent_id "
        "OR existing.run_fact_commit_id=NEW.run_fact_commit_id "
        "OR (existing.activation_id=NEW.activation_id "
        "AND existing.close_episode_key=NEW.close_episode_key)"
    ),
    "run_abort_intents": (
        "existing.abort_intent_id=NEW.abort_intent_id "
        "OR existing.run_fact_commit_id=NEW.run_fact_commit_id "
        "OR (existing.activation_id=NEW.activation_id "
        "AND existing.abort_episode_key=NEW.abort_episode_key)"
    ),
    "run_completion_barrier_receipts": (
        "existing.barrier_receipt_id=NEW.barrier_receipt_id "
        "OR existing.activation_id=NEW.activation_id "
        "OR existing.run_fact_commit_id=NEW.run_fact_commit_id"
    ),
    "blocking_obligations": (
        "existing.obligation_id=NEW.obligation_id "
        "OR (existing.activation_id=NEW.activation_id "
        "AND existing.obligation_kind=NEW.obligation_kind "
        "AND existing.source_id=NEW.source_id) "
        "OR (existing.activation_id=NEW.activation_id "
        "AND existing.created_sequence=NEW.created_sequence)"
    ),
    "blocking_obligation_transitions": (
        "(existing.obligation_id=NEW.obligation_id "
        "AND existing.transition_sequence=NEW.transition_sequence) "
        "OR (existing.transition_source_id=NEW.transition_source_id "
        "AND existing.transition_source_digest=NEW.transition_source_digest)"
    ),
    "budget_completion_proofs": (
        "existing.proof_id=NEW.proof_id OR existing.activation_id=NEW.activation_id "
        "OR (existing.scope_id=NEW.scope_id "
        "AND existing.study_run_id=NEW.study_run_id "
        "AND existing.fence_epoch=NEW.fence_epoch "
        "AND existing.fence_event_sequence=NEW.fence_event_sequence "
        "AND existing.effective_watermark=NEW.effective_watermark)"
    ),
    "budget_integrity_failure_imports": (
        "existing.failure_import_id=NEW.failure_import_id "
        "OR existing.activation_id=NEW.activation_id "
        "OR existing.import_digest=NEW.import_digest"
    ),
    "run_terminal_state_commits": (
        "existing.terminal_commit_id=NEW.terminal_commit_id "
        "OR existing.activation_id=NEW.activation_id"
    ),
    "run_terminal_receipts": (
        "existing.release_id=NEW.release_id "
        "OR existing.terminal_commit_id=NEW.terminal_commit_id "
        "OR existing.activation_id=NEW.activation_id "
        "OR existing.run_fact_commit_id=NEW.run_fact_commit_id"
    ),
    "post_seal_authority_retries": (
        "existing.retry_id=NEW.retry_id "
        "OR (existing.activation_id=NEW.activation_id "
        "AND existing.retry_kind=NEW.retry_kind "
        "AND existing.canonical_source_id=NEW.canonical_source_id "
        "AND existing.retry_ordinal=NEW.retry_ordinal)"
    ),
}

_MIGRATION_009 += tuple(
    f"""
    CREATE TRIGGER {table}_reject_identity_conflict
    BEFORE INSERT ON {table}
    WHEN EXISTS(
      SELECT 1 FROM {table} existing WHERE {condition}
    )
    BEGIN
      SELECT RAISE(ABORT,'{table} identity already exists');
    END
    """
    for table, condition in _RUN_V5_IDENTITY_CONFLICTS.items()
)


_RUN_V5_CANONICAL_SOURCE_TABLES = {
    "budget_obligation_transition_receipts": (
        "budget_obligation_transition_receipt", "transition_receipt_id"
    ),
    "reconciliation_disposition_intents": (
        "reconciliation_disposition_intent", "disposition_intent_id"
    ),
    "authority_recovery_intents": (
        "authority_recovery_intent", "authority_recovery_intent_id"
    ),
    "provider_recovery_import_receipts": (
        "provider_recovery_import_receipt", "recovery_receipt_id"
    ),
    "model_pause_intents": ("model_pause_intent", "pause_id"),
    "model_recovery_receipts": ("model_recovery_succeeded", "recovery_id"),
    "budget_authority_ack_import_receipts": (
        "budget_authority_ack_import_receipt", "ack_import_receipt_id"
    ),
}

_RUN_V5_SOURCE_BUSINESS_TABLES = {
    "study_creation_intents": ("study_creation_intent", "creation_request_id"),
    "run_close_intents": ("run_close_intent.v1", "close_intent_id"),
    "run_abort_intents": ("run_abort_intent.v1", "abort_intent_id"),
    "run_completion_barrier_receipts": (
        "run_completion_barrier_receipt.v1", "barrier_receipt_id"
    ),
    **{
        table: (source_kind, source_id_column)
        for table, (source_kind, source_id_column)
        in _RUN_V5_CANONICAL_SOURCE_TABLES.items()
    },
    "run_terminal_receipts": ("run_terminal_receipt", "release_id"),
}

_MIGRATION_009 += tuple(
    f"""
    CREATE TRIGGER {table}_record_canonical_source_row
    AFTER INSERT ON {table}
    BEGIN
      INSERT INTO run_authority_source_rows(
        source_kind,source_id,run_fact_commit_id,created_at
      ) VALUES(
        '{source_kind}',NEW.{source_id_column},NEW.run_fact_commit_id,NEW.created_at
      );
    END
    """
    for table, (source_kind, source_id_column)
    in _RUN_V5_SOURCE_BUSINESS_TABLES.items()
)

_MIGRATION_009 += tuple(
    f"""
    CREATE TRIGGER run_authority_source_rows_require_{table}
    BEFORE INSERT ON run_authority_source_rows
    WHEN NEW.source_kind='{source_kind}' AND NOT EXISTS(
      SELECT 1 FROM {table} business
      WHERE business.{source_id_column}=NEW.source_id
        AND business.run_fact_commit_id=NEW.run_fact_commit_id
    )
    BEGIN
      SELECT RAISE(ABORT,'canonical source row lacks matching business row');
    END
    """
    for table, (source_kind, source_id_column)
    in _RUN_V5_SOURCE_BUSINESS_TABLES.items()
)

_MIGRATION_009 += (
    f"""
    CREATE TRIGGER run_authority_source_rows_reject_unknown_kind
    BEFORE INSERT ON run_authority_source_rows
    WHEN NEW.source_kind NOT IN ({','.join(repr(kind) for kind in (
        source_kind for source_kind, _ in _RUN_V5_SOURCE_BUSINESS_TABLES.values()
    ))})
    BEGIN
      SELECT RAISE(ABORT,'unknown canonical source kind');
    END
    """,
)

_RUN_V5_PRE_SEAL_BUSINESS_TABLES = (
    "run_close_intents",
    *_RUN_V5_CANONICAL_SOURCE_TABLES,
)

_MIGRATION_009 += tuple(
    f"""
    CREATE TRIGGER {table}_require_canonical_provenance
    BEFORE INSERT ON {table}
    WHEN NOT EXISTS(
      SELECT 1
      FROM run_authority_import_facts f
      JOIN study_run_v5_controls c
        ON c.activation_id=NEW.activation_id
       AND c.study_run_id=NEW.study_run_id
       AND c.run_database_instance_id=f.run_database_instance_id
      WHERE f.run_fact_commit_id=NEW.run_fact_commit_id
        AND f.source_kind='{source_kind}'
        AND f.source_id=NEW.{source_id_column}
        AND f.source_core_digest=NEW.source_core_digest
        AND f.activation_or_registration_id=NEW.activation_id
        AND f.checkpoint_or_generation_digest=NEW.checkpoint_or_generation_digest
    )
    BEGIN
      SELECT RAISE(ABORT,'{table} canonical provenance mismatch');
    END
    """
    for table, (source_kind, source_id_column)
    in _RUN_V5_CANONICAL_SOURCE_TABLES.items()
)

_MIGRATION_009 += tuple(
    f"""
    CREATE TRIGGER {table}_reject_after_seal
    BEFORE INSERT ON {table}
    WHEN EXISTS(
      SELECT 1 FROM study_run_v5_controls c
      WHERE c.study_run_id=NEW.study_run_id
        AND c.activation_id=NEW.activation_id
        AND c.completion_source_admission='sealed'
    )
    BEGIN
      SELECT RAISE(ABORT,'completion source admission is sealed');
    END
    """
    for table in _RUN_V5_PRE_SEAL_BUSINESS_TABLES
)

_MIGRATION_009 += (
    """
    CREATE TRIGGER provider_call_intents_require_same_run
    BEFORE INSERT ON provider_call_intents
    WHEN NOT EXISTS(
      SELECT 1
      FROM provider_calls p
      JOIN study_run_v5_controls c
        ON c.activation_id=NEW.activation_id
       AND c.study_run_id=NEW.study_run_id
      WHERE p.id=NEW.provider_call_id
        AND p.study_run_id=NEW.study_run_id
    )
    BEGIN
      SELECT RAISE(ABORT,'provider call intent identity mismatch');
    END
    """,
    """
    CREATE TRIGGER verified_user_action_receipts_require_same_run
    BEFORE INSERT ON verified_user_action_receipts
    WHEN NOT EXISTS(
      SELECT 1 FROM study_run_v5_controls c
      WHERE c.study_run_id=NEW.study_run_id
        AND c.activation_id=NEW.activation_id
    )
    BEGIN
      SELECT RAISE(ABORT,'verified action identity mismatch');
    END
    """,
    """
    CREATE TRIGGER verified_user_action_receipts_require_exact_proof
    BEFORE INSERT ON verified_user_action_receipts
    WHEN NEW.budget_proof_id IS NOT NULL AND NOT EXISTS(
      SELECT 1 FROM budget_completion_proofs proof
      WHERE proof.proof_id=NEW.budget_proof_id
        AND proof.study_run_id=NEW.study_run_id
        AND proof.activation_id=NEW.activation_id
        AND proof.import_digest=NEW.proof_import_digest
    )
    BEGIN
      SELECT RAISE(ABORT,'verified action proof identity mismatch');
    END
    """,
    """
    CREATE TRIGGER local_failure_facts_require_same_run
    BEFORE INSERT ON local_failure_facts
    WHEN NOT EXISTS(
      SELECT 1 FROM study_run_v5_controls c
      WHERE c.study_run_id=NEW.study_run_id
        AND c.activation_id=NEW.activation_id
    )
    BEGIN
      SELECT RAISE(ABORT,'local failure identity mismatch');
    END
    """,
    """
    CREATE TRIGGER run_close_intents_require_same_run
    BEFORE INSERT ON run_close_intents
    WHEN NOT EXISTS(
      SELECT 1 FROM study_run_v5_controls c
      WHERE c.study_run_id=NEW.study_run_id
        AND c.activation_id=NEW.activation_id
        AND c.scope_id=NEW.scope_id
        AND c.run_database_instance_id=NEW.run_database_instance_id
        AND c.checkpoint_version=NEW.checkpoint_version
        AND c.checkpoint_digest=NEW.checkpoint_digest
    )
    BEGIN
      SELECT RAISE(ABORT,'close intent identity mismatch');
    END
    """,
    """
    CREATE TRIGGER run_abort_intents_require_same_run
    BEFORE INSERT ON run_abort_intents
    WHEN NOT EXISTS(
      SELECT 1 FROM study_run_v5_controls c
      WHERE c.study_run_id=NEW.study_run_id
        AND c.activation_id=NEW.activation_id
        AND c.scope_id=NEW.scope_id
        AND c.run_database_instance_id=NEW.run_database_instance_id
        AND c.checkpoint_version=NEW.checkpoint_version
        AND c.checkpoint_digest=NEW.checkpoint_digest
    ) OR (
      NEW.abort_kind='user_cancel' AND NOT EXISTS(
        SELECT 1 FROM verified_user_action_receipts r
        WHERE r.receipt_id=NEW.verified_user_action_receipt_id
          AND r.study_run_id=NEW.study_run_id
          AND r.activation_id=NEW.activation_id
      )
    ) OR (
      NEW.abort_kind='local_fatal' AND NOT EXISTS(
        SELECT 1 FROM local_failure_facts f
        WHERE f.failure_fact_id=NEW.local_failure_fact_id
          AND f.study_run_id=NEW.study_run_id
          AND f.activation_id=NEW.activation_id
      )
    )
    BEGIN
      SELECT RAISE(ABORT,'abort intent identity mismatch');
    END
    """,
    """
    CREATE TRIGGER run_abort_intents_reject_after_proof
    BEFORE INSERT ON run_abort_intents
    WHEN EXISTS(
      SELECT 1 FROM budget_completion_proofs proof
      WHERE proof.study_run_id=NEW.study_run_id
        AND proof.activation_id=NEW.activation_id
    )
    BEGIN
      SELECT RAISE(ABORT,'authority abort is frozen by completion proof');
    END
    """,
    """
    CREATE TRIGGER run_completion_barrier_receipts_require_same_run
    BEFORE INSERT ON run_completion_barrier_receipts
    WHEN NOT EXISTS(
      SELECT 1 FROM study_run_v5_controls c
      WHERE c.study_run_id=NEW.study_run_id
        AND c.activation_id=NEW.activation_id
        AND c.scope_id=NEW.scope_id
        AND c.run_database_instance_id=NEW.run_database_instance_id
        AND c.checkpoint_version=NEW.checkpoint_version
        AND c.checkpoint_digest=NEW.checkpoint_digest
    )
    BEGIN
      SELECT RAISE(ABORT,'completion barrier identity mismatch');
    END
    """,
    """
    CREATE TRIGGER blocking_obligations_require_same_run
    BEFORE INSERT ON blocking_obligations
    WHEN NOT EXISTS(
      SELECT 1 FROM study_run_v5_controls c
      WHERE c.study_run_id=NEW.study_run_id
        AND c.activation_id=NEW.activation_id
    )
    BEGIN
      SELECT RAISE(ABORT,'blocking obligation identity mismatch');
    END
    """,
    """
    CREATE TRIGGER blocking_obligations_reject_after_terminal
    BEFORE INSERT ON blocking_obligations
    WHEN EXISTS(
      SELECT 1 FROM run_terminal_state_commits terminal
      WHERE terminal.study_run_id=NEW.study_run_id
        AND terminal.activation_id=NEW.activation_id
    )
    BEGIN
      SELECT RAISE(ABORT,'terminal state rejects new blocking obligation');
    END
    """,
    """
    CREATE TRIGGER blocking_obligation_transitions_reject_after_terminal
    BEFORE INSERT ON blocking_obligation_transitions
    WHEN EXISTS(
      SELECT 1
      FROM blocking_obligations obligation
      JOIN run_terminal_state_commits terminal
        ON terminal.study_run_id=obligation.study_run_id
       AND terminal.activation_id=obligation.activation_id
      WHERE obligation.obligation_id=NEW.obligation_id
    )
    BEGIN
      SELECT RAISE(ABORT,'terminal state rejects blocking transition');
    END
    """,
    """
    CREATE TRIGGER budget_completion_proofs_require_same_run
    BEFORE INSERT ON budget_completion_proofs
    WHEN NOT EXISTS(
      SELECT 1
      FROM study_run_v5_controls control
      JOIN run_completion_barrier_receipts barrier
        ON barrier.study_run_id=control.study_run_id
       AND barrier.activation_id=control.activation_id
       AND barrier.scope_id=control.scope_id
       AND barrier.run_database_instance_id=control.run_database_instance_id
       AND barrier.checkpoint_version=control.checkpoint_version
       AND barrier.checkpoint_digest=control.checkpoint_digest
      WHERE control.study_run_id=NEW.study_run_id
        AND control.activation_id=NEW.activation_id
        AND control.scope_id=NEW.scope_id
        AND control.completion_source_admission='sealed'
        AND barrier.barrier_core_digest=NEW.barrier_digest
        AND barrier.attempt_set_digest=NEW.attempt_set_digest
        AND barrier.budget_final_confirmation_digest=
            NEW.final_budget_ack_digest
        AND NEW.authority_event_sequence>=barrier.authority_ancestor_sequence
        AND NOT (
          EXISTS(
            SELECT 1 FROM verified_user_action_receipts receipt
            WHERE receipt.study_run_id=NEW.study_run_id
              AND receipt.activation_id=NEW.activation_id
              AND receipt.action_kind='user_cancel'
          )
          AND NOT EXISTS(
            SELECT 1 FROM run_abort_intents abort
            WHERE abort.study_run_id=NEW.study_run_id
              AND abort.activation_id=NEW.activation_id
              AND abort.requested_terminal_class='cancelled'
          )
        )
        AND NEW.terminal_control_digest=COALESCE((
          SELECT abort.abort_source_core_digest
          FROM run_abort_intents abort
          WHERE abort.study_run_id=NEW.study_run_id
            AND abort.activation_id=NEW.activation_id
        ),barrier.proof_source_set_digest)
    )
    BEGIN
      SELECT RAISE(ABORT,'budget proof identity mismatch');
    END
    """,
    """
    CREATE TRIGGER budget_integrity_failure_imports_require_same_run
    BEFORE INSERT ON budget_integrity_failure_imports
    WHEN NOT EXISTS(
      SELECT 1 FROM study_run_v5_controls c
      WHERE c.study_run_id=NEW.study_run_id
        AND c.activation_id=NEW.activation_id
        AND c.scope_id=NEW.scope_id
        AND c.authority_database_instance_id=NEW.authority_database_instance_id
        AND c.authority_path_digest=NEW.authority_path_digest
        AND c.completion_source_admission='sealed'
    )
    BEGIN
      SELECT RAISE(ABORT,'budget integrity failure import identity mismatch');
    END
    """,
    """
    CREATE TRIGGER run_terminal_state_commits_require_predecessor
    BEFORE INSERT ON run_terminal_state_commits
    WHEN NOT EXISTS(
      SELECT 1 FROM study_run_v5_controls c
      WHERE c.study_run_id=NEW.study_run_id
        AND c.activation_id=NEW.activation_id
        AND c.completion_source_admission='sealed'
        AND c.checkpoint_digest=NEW.checkpoint_digest
    ) OR (
      NEW.terminal_status='report_ready' AND NOT EXISTS(
        SELECT 1
        FROM budget_completion_proofs p
        JOIN run_completion_barrier_receipts b
          ON b.study_run_id=NEW.study_run_id
         AND b.activation_id=NEW.activation_id
         AND b.scope_id=p.scope_id
         AND b.barrier_core_digest=p.barrier_digest
        WHERE p.proof_id=NEW.budget_proof_id
          AND p.study_run_id=NEW.study_run_id
          AND p.activation_id=NEW.activation_id
      )
    ) OR (
      NEW.terminal_reason<>'fatal_budget_integrity' AND NOT EXISTS(
        SELECT 1 FROM budget_completion_proofs p
        WHERE p.proof_id=NEW.budget_proof_id
          AND p.study_run_id=NEW.study_run_id
          AND p.activation_id=NEW.activation_id
      )
    ) OR (
      NEW.terminal_reason<>'fatal_budget_integrity' AND NOT EXISTS(
        SELECT 1
        FROM budget_completion_proofs p
        JOIN run_completion_barrier_receipts b
          ON b.study_run_id=p.study_run_id
         AND b.activation_id=p.activation_id
         AND b.scope_id=p.scope_id
         AND b.barrier_core_digest=p.barrier_digest
        WHERE p.proof_id=NEW.budget_proof_id
          AND p.study_run_id=NEW.study_run_id
          AND p.activation_id=NEW.activation_id
          AND NEW.obligation_set_digest=COALESCE((
            SELECT abort.blocking_obligation_set_digest
            FROM run_abort_intents abort
            WHERE abort.study_run_id=NEW.study_run_id
              AND abort.activation_id=NEW.activation_id
          ),b.obligation_set_digest)
      )
    ) OR (
      NEW.terminal_reason='fatal_budget_integrity'
      AND (NEW.terminal_status<>'failed' OR NEW.budget_proof_id IS NOT NULL)
    ) OR (
      NEW.terminal_reason='fatal_budget_integrity' AND NOT EXISTS(
        SELECT 1 FROM budget_integrity_failure_imports fatal
        WHERE fatal.study_run_id=NEW.study_run_id
          AND fatal.activation_id=NEW.activation_id
      )
    ) OR (
      NEW.terminal_status='report_ready' AND EXISTS(
        SELECT 1 FROM run_abort_intents a
        WHERE a.study_run_id=NEW.study_run_id
          AND a.activation_id=NEW.activation_id
      )
    ) OR (
      NEW.terminal_status='report_ready' AND EXISTS(
        SELECT 1 FROM verified_user_action_receipts receipt
        WHERE receipt.study_run_id=NEW.study_run_id
          AND receipt.activation_id=NEW.activation_id
          AND receipt.action_kind='user_cancel'
      )
    ) OR (
      NEW.terminal_status='cancelled' AND NOT (
        EXISTS(
          SELECT 1
          FROM run_abort_intents a
          JOIN budget_completion_proofs p
            ON p.proof_id=NEW.budget_proof_id
           AND p.study_run_id=NEW.study_run_id
           AND p.activation_id=NEW.activation_id
           AND p.terminal_control_digest=a.abort_source_core_digest
          WHERE a.study_run_id=NEW.study_run_id
            AND a.activation_id=NEW.activation_id
            AND a.requested_terminal_class='cancelled'
        ) OR (
          NOT EXISTS(
            SELECT 1 FROM run_abort_intents a
            WHERE a.study_run_id=NEW.study_run_id
              AND a.activation_id=NEW.activation_id
          )
          AND EXISTS(
            SELECT 1
            FROM verified_user_action_receipts receipt
            JOIN budget_completion_proofs p
              ON p.proof_id=receipt.budget_proof_id
             AND p.study_run_id=receipt.study_run_id
             AND p.activation_id=receipt.activation_id
             AND p.import_digest=receipt.proof_import_digest
            JOIN run_completion_barrier_receipts b
              ON b.study_run_id=p.study_run_id
             AND b.activation_id=p.activation_id
             AND b.scope_id=p.scope_id
             AND b.barrier_core_digest=p.barrier_digest
            WHERE p.proof_id=NEW.budget_proof_id
              AND p.study_run_id=NEW.study_run_id
              AND p.activation_id=NEW.activation_id
              AND p.terminal_control_digest=b.proof_source_set_digest
              AND receipt.study_run_id=NEW.study_run_id
              AND receipt.activation_id=NEW.activation_id
              AND receipt.action_kind='user_cancel'
          )
        )
      )
    ) OR (
      NEW.terminal_status='failed'
      AND NEW.terminal_reason='fatal_internal'
      AND NOT EXISTS(
        SELECT 1
        FROM run_abort_intents a
        JOIN budget_completion_proofs p
          ON p.proof_id=NEW.budget_proof_id
         AND p.study_run_id=NEW.study_run_id
         AND p.activation_id=NEW.activation_id
         AND p.terminal_control_digest=a.abort_source_core_digest
        WHERE a.study_run_id=NEW.study_run_id
          AND a.activation_id=NEW.activation_id
          AND a.requested_terminal_class='fatal_internal'
      )
    ) OR (
      NEW.terminal_status='failed'
      AND NEW.terminal_reason NOT IN ('fatal_internal','fatal_budget_integrity')
    ) OR EXISTS(
      SELECT 1 FROM blocking_obligations o
      WHERE o.study_run_id=NEW.study_run_id
        AND o.activation_id=NEW.activation_id
        AND COALESCE((
          SELECT latest.to_state
          FROM blocking_obligation_transitions latest
          WHERE latest.obligation_id=o.obligation_id
          ORDER BY latest.transition_sequence DESC
          LIMIT 1
        ),'open') IN ('open','failed')
        AND NOT (
          (
            NEW.terminal_reason='fatal_budget_integrity'
            AND o.obligation_kind IN (
              'budget_reconciliation','budget_authority_recovery'
            )
            AND COALESCE((
              SELECT latest.to_state
              FROM blocking_obligation_transitions latest
              WHERE latest.obligation_id=o.obligation_id
              ORDER BY latest.transition_sequence DESC
              LIMIT 1
            ),'open')='failed'
            AND EXISTS(
              SELECT 1
              FROM budget_integrity_failure_imports fatal
              JOIN blocking_obligation_transitions failed_transition
                ON failed_transition.obligation_id=o.obligation_id
               AND failed_transition.transition_source_digest=fatal.import_digest
              WHERE fatal.study_run_id=NEW.study_run_id
                AND fatal.activation_id=NEW.activation_id
                AND failed_transition.transition_sequence=(
                  SELECT MAX(latest.transition_sequence)
                  FROM blocking_obligation_transitions latest
                  WHERE latest.obligation_id=o.obligation_id
                )
              )
          ) OR (
            NEW.terminal_reason='fatal_internal'
            AND o.obligation_kind='local_fatal'
            AND COALESCE((
              SELECT latest.to_state
              FROM blocking_obligation_transitions latest
              WHERE latest.obligation_id=o.obligation_id
              ORDER BY latest.transition_sequence DESC
              LIMIT 1
            ),'open')='failed'
            AND EXISTS(
              SELECT 1
              FROM run_abort_intents abort
              JOIN local_failure_facts failure
                ON failure.failure_fact_id=abort.local_failure_fact_id
               AND failure.study_run_id=NEW.study_run_id
               AND failure.activation_id=NEW.activation_id
              JOIN blocking_obligation_transitions failed_transition
                ON failed_transition.obligation_id=o.obligation_id
               AND failed_transition.transition_source_digest=failure.failure_digest
              WHERE abort.study_run_id=NEW.study_run_id
                AND abort.activation_id=NEW.activation_id
                AND abort.requested_terminal_class='fatal_internal'
                AND failed_transition.transition_sequence=(
                  SELECT MAX(latest.transition_sequence)
                  FROM blocking_obligation_transitions latest
                  WHERE latest.obligation_id=o.obligation_id
                )
            )
          )
        )
    )
    BEGIN
      SELECT RAISE(ABORT,'terminal commit predecessor mismatch');
    END
    """,
    """
    CREATE TRIGGER run_terminal_receipts_require_terminal_identity
    BEFORE INSERT ON run_terminal_receipts
    WHEN NOT EXISTS(
      SELECT 1
      FROM run_terminal_state_commits t
      JOIN study_run_v5_controls c
        ON c.study_run_id=NEW.study_run_id
       AND c.activation_id=NEW.activation_id
       AND c.completion_source_admission='sealed'
      JOIN run_authority_import_facts f
        ON f.run_fact_commit_id=NEW.run_fact_commit_id
       AND f.run_database_instance_id=c.run_database_instance_id
      WHERE t.terminal_commit_id=NEW.terminal_commit_id
        AND t.study_run_id=NEW.study_run_id
        AND t.activation_id=NEW.activation_id
        AND t.terminal_state_digest=NEW.terminal_state_digest
        AND (
          (
            t.terminal_reason<>'fatal_budget_integrity'
            AND EXISTS(
              SELECT 1 FROM budget_completion_proofs p
              WHERE p.proof_id=t.budget_proof_id
                AND p.study_run_id=t.study_run_id
                AND p.activation_id=t.activation_id
                AND p.import_digest=NEW.proof_identity_digest
            )
          )
          OR
          (
            t.terminal_status='failed'
            AND t.terminal_reason='fatal_budget_integrity'
            AND t.budget_proof_id IS NULL
            AND EXISTS(
              SELECT 1 FROM budget_integrity_failure_imports fatal
              WHERE fatal.study_run_id=t.study_run_id
                AND fatal.activation_id=t.activation_id
                AND fatal.import_digest=NEW.proof_identity_digest
            )
          )
        )
    )
    BEGIN
      SELECT RAISE(ABORT,'terminal receipt identity mismatch');
    END
    """,
    """
    CREATE TRIGGER post_seal_authority_retries_require_same_run
    BEFORE INSERT ON post_seal_authority_retries
    WHEN NOT EXISTS(
      SELECT 1 FROM study_run_v5_controls c
      WHERE c.study_run_id=NEW.study_run_id
        AND c.activation_id=NEW.activation_id
    )
    BEGIN
      SELECT RAISE(ABORT,'post-seal retry identity mismatch');
    END
    """,
)


_LEGACY_UNPROVEN_DIGEST = "0" * 64


_MIGRATION_010 = (
    "ALTER TABLE study_activation_receipt_imports "
    "ADD COLUMN preflight_proof_digest TEXT NOT NULL "
    f"DEFAULT '{_LEGACY_UNPROVEN_DIGEST}' CHECK(length(preflight_proof_digest)=64)",
    "ALTER TABLE study_activation_receipt_imports "
    "ADD COLUMN pricing_version_id TEXT NOT NULL DEFAULT '__legacy_unproven__' "
    "CHECK(length(pricing_version_id)>0)",
    "ALTER TABLE study_activation_receipt_imports "
    "ADD COLUMN pricing_artifact_digest TEXT NOT NULL "
    f"DEFAULT '{_LEGACY_UNPROVEN_DIGEST}' CHECK(length(pricing_artifact_digest)=64)",
    "ALTER TABLE study_activation_receipt_imports "
    "ADD COLUMN pricing_captured_at TEXT NOT NULL "
    "DEFAULT '1970-01-01T00:00:00Z' CHECK(julianday(pricing_captured_at) IS NOT NULL)",
    "ALTER TABLE study_activation_receipt_imports "
    "ADD COLUMN billing_finality_coverage TEXT NOT NULL "
    "DEFAULT '__legacy_unproven__' CHECK(length(billing_finality_coverage)>0)",
    "ALTER TABLE study_activation_receipt_imports "
    "ADD COLUMN covered_operations_digest TEXT NOT NULL "
    f"DEFAULT '{_LEGACY_UNPROVEN_DIGEST}' CHECK(length(covered_operations_digest)=64)",
    "ALTER TABLE study_activation_receipt_imports "
    "ADD COLUMN startup_horizon_policy TEXT NOT NULL "
    "DEFAULT '__legacy_unproven__' CHECK(length(startup_horizon_policy)>0)",
    "ALTER TABLE study_activation_receipt_imports "
    "ADD COLUMN startup_horizon_seconds INTEGER NOT NULL DEFAULT 0 "
    "CHECK(startup_horizon_seconds>=0)",
    "ALTER TABLE study_run_v5_controls "
    "ADD COLUMN activation_receipt_id TEXT NOT NULL DEFAULT '__legacy_unproven__' "
    "CHECK(length(activation_receipt_id)>0)",
    "ALTER TABLE study_run_v5_controls "
    "ADD COLUMN preflight_proof_digest TEXT NOT NULL "
    f"DEFAULT '{_LEGACY_UNPROVEN_DIGEST}' CHECK(length(preflight_proof_digest)=64)",
    "ALTER TABLE study_run_v5_controls "
    "ADD COLUMN pricing_version_id TEXT NOT NULL DEFAULT '__legacy_unproven__' "
    "CHECK(length(pricing_version_id)>0)",
    "ALTER TABLE study_run_v5_controls "
    "ADD COLUMN pricing_artifact_digest TEXT NOT NULL "
    f"DEFAULT '{_LEGACY_UNPROVEN_DIGEST}' CHECK(length(pricing_artifact_digest)=64)",
    "ALTER TABLE study_run_v5_controls "
    "ADD COLUMN proof_valid_until TEXT NOT NULL DEFAULT '1970-01-01T00:00:00Z' "
    "CHECK(julianday(proof_valid_until) IS NOT NULL)",
    "DROP TRIGGER study_activation_receipt_imports_require_intent",
    """
    CREATE TRIGGER study_activation_receipt_imports_require_intent
    BEFORE INSERT ON study_activation_receipt_imports
    WHEN NOT EXISTS(
      SELECT 1
      FROM study_creation_intents intent
      WHERE intent.creation_request_id=NEW.creation_request_id
        AND intent.preallocated_run_id=NEW.preallocated_run_id
        AND intent.preflight_registration_id=NEW.registration_id
        AND intent.config_digest=NEW.config_digest
    )
    BEGIN
      SELECT RAISE(ABORT,'activation receipt intent identity mismatch');
    END
    """,
    f"""
    CREATE TRIGGER study_activation_receipt_imports_require_structured_proof
    BEFORE INSERT ON study_activation_receipt_imports
    WHEN NEW.preflight_proof_digest<>lower(NEW.preflight_proof_digest)
      OR NEW.pricing_artifact_digest<>lower(NEW.pricing_artifact_digest)
      OR NEW.covered_operations_digest<>lower(NEW.covered_operations_digest)
      OR NEW.preflight_proof_digest GLOB '*[^0-9a-f]*'
      OR NEW.pricing_artifact_digest GLOB '*[^0-9a-f]*'
      OR NEW.covered_operations_digest GLOB '*[^0-9a-f]*'
      OR NEW.billing_finality_coverage<>
         'certified_maximum_through_billing_terminal'
      OR NEW.startup_horizon_policy<>'study_creation_startup:v1'
      OR NEW.startup_horizon_seconds<>600
      OR julianday(NEW.pricing_captured_at)>julianday(NEW.created_at)
      OR julianday(NEW.valid_until)<=julianday(NEW.created_at,'+600 seconds')
    BEGIN
      SELECT RAISE(ABORT,'activation receipt structured proof mismatch');
    END
    """,
    f"""
    CREATE TRIGGER study_run_v5_controls_require_activation_receipt_proof
    BEFORE INSERT ON study_run_v5_controls
    WHEN (
      EXISTS(
        SELECT 1 FROM study_runs run
        WHERE run.id=NEW.study_run_id AND run.execution_mode<>'fixture'
      )
      OR NEW.activation_receipt_id<>'__legacy_unproven__'
      OR NEW.preflight_proof_digest<>'{_LEGACY_UNPROVEN_DIGEST}'
      OR NEW.pricing_version_id<>'__legacy_unproven__'
      OR NEW.pricing_artifact_digest<>'{_LEGACY_UNPROVEN_DIGEST}'
      OR NEW.proof_valid_until<>'1970-01-01T00:00:00Z'
    ) AND NOT EXISTS(
      SELECT 1
      FROM study_activation_receipt_imports receipt
      WHERE receipt.activation_receipt_id=NEW.activation_receipt_id
        AND receipt.preallocated_run_id=NEW.study_run_id
        AND receipt.activation_id=NEW.activation_id
        AND receipt.scope_id=NEW.scope_id
        AND receipt.authority_database_instance_id=
            NEW.authority_database_instance_id
        AND receipt.authority_path_digest=NEW.authority_path_digest
        AND receipt.config_digest=NEW.config_version_digest
        AND receipt.preflight_proof_digest=NEW.preflight_proof_digest
        AND receipt.pricing_version_id=NEW.pricing_version_id
        AND receipt.pricing_artifact_digest=NEW.pricing_artifact_digest
        AND receipt.valid_until=NEW.proof_valid_until
    )
    BEGIN
      SELECT RAISE(ABORT,'run control activation receipt proof mismatch');
    END
    """,
    """
    CREATE TRIGGER study_run_v5_controls_preflight_proof_immutable
    BEFORE UPDATE ON study_run_v5_controls
    WHEN NEW.activation_receipt_id<>OLD.activation_receipt_id
      OR NEW.preflight_proof_digest<>OLD.preflight_proof_digest
      OR NEW.pricing_version_id<>OLD.pricing_version_id
      OR NEW.pricing_artifact_digest<>OLD.pricing_artifact_digest
      OR NEW.proof_valid_until<>OLD.proof_valid_until
    BEGIN
      SELECT RAISE(ABORT,'run control preflight proof identity is immutable');
    END
    """,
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
        migrations = (
            (1, "research_persistence_core", _MIGRATION_001),
            (2, "research_evidence_personas", _MIGRATION_002),
            (3, "research_panel_responses_reports", _MIGRATION_003),
            (4, "research_report_localization_jobs", _MIGRATION_004),
            (5, "research_legacy_persona_import", _MIGRATION_005),
            (6, "research_public_progress_snapshots", _MIGRATION_006),
            (7, "research_study_persona_profiles", _MIGRATION_007),
            (8, "research_resilient_collection_state", _MIGRATION_008),
            (9, "research_limit_ready_completion_protocol", _MIGRATION_009),
            (10, "research_structured_preflight_proof_binding", _MIGRATION_010),
        )
        for version, name, statements in migrations:
            applied = con.execute(
                "SELECT 1 FROM schema_migrations WHERE version=?", (version,)
            ).fetchone()
            if applied is not None:
                continue
            for statement in statements:
                con.execute(statement)
            con.execute(
                "INSERT INTO schema_migrations(version,name,applied_at) "
                "VALUES(?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'))",
                (version, name),
            )
    except Exception:
        con.rollback()
        raise
    else:
        con.commit()
