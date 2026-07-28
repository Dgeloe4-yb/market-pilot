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
