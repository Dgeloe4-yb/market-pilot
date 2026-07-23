# -*- coding: utf-8 -*-
"""Migration 003 contract tests. Run with: python test_panel_report_schema.py"""

import os
import sqlite3
import sys
import tempfile

from research import schema


NOW = "2026-07-23T00:00:00Z"
NEW_TABLES = {
    "persona_library_memberships",
    "custom_persona_drafts",
    "study_panel_snapshots",
    "study_panel_members",
    "persona_responses",
    "findings",
    "finding_links",
    "report_versions",
}
EXPECTED_COLUMNS = {
    "persona_library_memberships": (
        "owner_user_id", "persona_id", "private_tags_json", "private_note",
        "private_group", "created_at", "updated_at",
    ),
    "custom_persona_drafts": (
        "id", "owner_user_id", "source_prompt", "provided_facts_json",
        "structured_profile_json", "status", "confirmed_persona_id",
        "created_at", "updated_at",
    ),
    "study_panel_snapshots": (
        "id", "study_run_id", "target_size", "actual_size", "config_version",
        "frozen_at",
    ),
    "study_panel_members": (
        "id", "panel_snapshot_id", "panel_member_id", "persona_id",
        "persona_version_id", "persona_type", "source_origin",
        "selection_reason", "rank_json",
    ),
    "persona_responses": (
        "id", "study_run_id", "panel_snapshot_id", "panel_member_id",
        "persona_id", "persona_version_id", "persona_type", "response_status",
        "response_text", "confidence", "evidence_refs_json", "uncertainty",
        "dynamic_viewpoint_tags_json", "attempt_count", "error_code",
        "created_at", "updated_at",
    ),
    "findings": (
        "id", "study_run_id", "statement", "business_implication",
        "evidence_status", "scope_text", "persona_type_breakdown_json",
        "created_at",
    ),
    "finding_links": (
        "id", "finding_id", "link_type", "response_id", "evidence_id",
    ),
    "report_versions": (
        "id", "report_id", "version_no", "study_run_id", "panel_snapshot_id",
        "source_locale", "content_json", "source_hash", "created_at",
    ),
}


def table_names(con):
    return {
        row[0]
        for row in con.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    }


def migration_versions(con):
    return [
        row[0]
        for row in con.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        )
    ]


def columns(con, table):
    return tuple(row[1] for row in con.execute(f"PRAGMA table_info({table})"))


def unique_columns(con, table):
    result = set()
    for index in con.execute(f"PRAGMA index_list({table})"):
        if not index[2]:
            continue
        names = tuple(
            row[2] for row in con.execute(f"PRAGMA index_info({index[1]})")
        )
        if names and all(name is not None for name in names):
            result.add(names)
    return result


def foreign_keys(con, table):
    grouped = {}
    for row in con.execute(f"PRAGMA foreign_key_list({table})"):
        grouped.setdefault(row[0], {"table": row[2], "columns": []})[
            "columns"
        ].append((row[1], row[3], row[4]))
    return {
        (
            tuple(item[1] for item in sorted(group["columns"])),
            group["table"],
            tuple(item[2] for item in sorted(group["columns"])),
        )
        for group in grouped.values()
    }


def create_base_schema(con):
    con.executescript(
        """
        CREATE TABLE app_users(
          id INTEGER PRIMARY KEY,
          email TEXT UNIQUE NOT NULL,
          password_hash TEXT NOT NULL,
          is_verified INTEGER NOT NULL DEFAULT 0,
          preferred_locale TEXT,
          created_at TEXT NOT NULL
        );
        CREATE TABLE user_reports(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL,
          query TEXT NOT NULL,
          report_json TEXT NOT NULL,
          source_locale TEXT NOT NULL DEFAULT 'en',
          source_hash TEXT,
          localization_schema TEXT,
          created_at TEXT NOT NULL
        );
        CREATE TABLE report_localizations(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          report_id INTEGER NOT NULL,
          target_locale TEXT NOT NULL,
          status TEXT NOT NULL,
          content_json TEXT,
          source_hash TEXT NOT NULL,
          translator_version TEXT NOT NULL,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL,
          attempt_count INTEGER NOT NULL DEFAULT 1,
          claimed_at TEXT,
          error_code TEXT,
          UNIQUE(report_id,target_locale,source_hash,translator_version)
        );
        """
    )
    con.execute(
        "INSERT INTO app_users(id,email,password_hash,is_verified,created_at) "
        "VALUES(1,'schema@example.invalid','fixture',1,?)",
        (NOW,),
    )
    con.execute(
        "INSERT INTO user_reports(id,user_id,query,report_json,source_locale,"
        "source_hash,localization_schema,created_at) "
        "VALUES(7,1,'legacy','{\"legacy\":true}','en','legacy-hash',"
        "'report-localization-v1',?)",
        (NOW,),
    )
    con.execute(
        "INSERT INTO report_localizations(id,report_id,target_locale,status,"
        "content_json,source_hash,translator_version,created_at,updated_at) "
        "VALUES(9,7,'zh-CN','ready','{\"legacy\":true}','legacy-hash','v1',?,?)",
        (NOW, NOW),
    )
    con.commit()


def apply_through_v2(con):
    con.execute(
        "CREATE TABLE schema_migrations("
        "version INTEGER PRIMARY KEY,name TEXT NOT NULL,applied_at TEXT NOT NULL)"
    )
    for version, name, statements in (
        (1, "research_persistence_core", schema._MIGRATION_001),
        (2, "research_evidence_personas", schema._MIGRATION_002),
    ):
        for statement in statements:
            con.execute(statement)
        con.execute(
            "INSERT INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
            (version, name, NOW),
        )
    con.commit()


def run_tests():
    results = []

    def check(name, got, want):
        ok = got == want
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
        if not ok:
            print(f"      got : {got!r}")
            print(f"      want: {want!r}")
        results.append(ok)

    def rejects(name, operation):
        con.execute("SAVEPOINT rejected_value")
        try:
            operation()
        except sqlite3.IntegrityError:
            check(name, True, True)
        else:
            check(name, False, True)
        finally:
            con.execute("ROLLBACK TO rejected_value")
            con.execute("RELEASE rejected_value")

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    temp_root = os.path.join(repo_root, ".local")
    os.makedirs(temp_root, exist_ok=True)
    handle, db_path = tempfile.mkstemp(prefix="m3-schema-", suffix=".db", dir=temp_root)
    os.close(handle)
    try:
        con = sqlite3.connect(db_path)
        con.execute("PRAGMA foreign_keys=ON")
        try:
            create_base_schema(con)
            schema.apply_research_migrations(con)
            schema.apply_research_migrations(con)

            check("migration versions", migration_versions(con), [1, 2, 3, 4])
            check("all migration 003 tables", table_names(con) & NEW_TABLES, NEW_TABLES)
            check(
                "migration 003 columns",
                {table: columns(con, table) for table in EXPECTED_COLUMNS},
                EXPECTED_COLUMNS,
            )
            check(
                "library identity",
                unique_columns(con, "persona_library_memberships"),
                {("owner_user_id", "persona_id")},
            )
            check(
                "panel identity",
                unique_columns(con, "study_panel_members"),
                {
                    ("id",),
                    ("panel_snapshot_id", "persona_id"),
                    ("panel_snapshot_id", "panel_member_id"),
                    (
                        "panel_snapshot_id", "panel_member_id", "persona_id",
                        "persona_version_id", "persona_type",
                    ),
                },
            )
            check(
                "response identity",
                unique_columns(con, "persona_responses"),
                {("id",), ("study_run_id", "panel_member_id")},
            )
            check(
                "report version identity",
                unique_columns(con, "report_versions"),
                {("id",), ("study_run_id",), ("report_id", "version_no")},
            )
            check(
                "response composite member foreign key",
                foreign_keys(con, "persona_responses"),
                {
                    (("study_run_id",), "study_runs", ("id",)),
                    (
                        ("panel_snapshot_id", "study_run_id"),
                        "study_panel_snapshots",
                        ("id", "study_run_id"),
                    ),
                    (
                        (
                            "panel_snapshot_id", "panel_member_id", "persona_id",
                            "persona_version_id", "persona_type",
                        ),
                        "study_panel_members",
                        (
                            "panel_snapshot_id", "panel_member_id", "persona_id",
                            "persona_version_id", "persona_type",
                        ),
                    ),
                    (("persona_id",), "personas", ("id",)),
                    (("persona_version_id",), "persona_versions", ("id",)),
                },
            )
            check(
                "panel member freezes persona type and source origin",
                foreign_keys(con, "study_panel_members"),
                {
                    (("panel_snapshot_id",), "study_panel_snapshots", ("id",)),
                    (("persona_id",), "personas", ("id",)),
                    (("persona_version_id",), "persona_versions", ("id",)),
                    (
                        ("persona_version_id", "persona_id"),
                        "persona_versions",
                        ("id", "persona_id"),
                    ),
                    (
                        ("persona_id", "persona_type", "source_origin"),
                        "personas",
                        ("id", "persona_type", "source_origin"),
                    ),
                },
            )
            legacy_report = con.execute(
                "SELECT query,report_json FROM user_reports WHERE id=7"
            ).fetchone()
            legacy_localization = con.execute(
                "SELECT status,content_json FROM report_localizations WHERE id=9"
            ).fetchone()
            check("legacy report readable", tuple(legacy_report), ("legacy", '{"legacy":true}'))
            check(
                "legacy localization readable",
                tuple(legacy_localization),
                ("ready", '{"legacy":true}'),
            )
            check(
                "localization job migration keeps legacy rows detached",
                con.execute(
                    "SELECT count(*) FROM report_localization_jobs"
                ).fetchone()[0],
                0,
            )

            con.execute(
                "INSERT INTO study_drafts(id,user_id,status,query,plan_json,"
                "created_at,updated_at) VALUES('d1',1,'confirmed','q','{}',?,?)",
                (NOW, NOW),
            )
            con.execute(
                "INSERT INTO study_runs(id,user_id,draft_id,idempotency_key,status,"
                "plan_json,config_version,execution_mode,created_at,updated_at) "
                "VALUES('r1',1,'d1','m3-schema-key','building_panel','{}','v1',"
                "'production',?,?)",
                (NOW, NOW),
            )
            con.execute(
                "INSERT INTO personas(id,persona_type,owner_user_id,source_platform,"
                "source_account_id,source_origin,availability_status,created_at,updated_at) "
                "VALUES('p1','real',NULL,'rednote','a1','realtime','active',?,?)",
                (NOW, NOW),
            )
            con.execute(
                "INSERT INTO persona_versions(id,persona_id,version_no,profile_json,"
                "evidence_digest,quality_json,created_reason,created_at) "
                "VALUES('pv1','p1',1,'{}',?,'{}','fixture',?)",
                ("a" * 64, NOW),
            )
            con.execute(
                "INSERT INTO personas(id,persona_type,owner_user_id,source_platform,"
                "source_account_id,source_origin,availability_status,created_at,updated_at) "
                "VALUES('p2','real',NULL,'rednote','a2','realtime','active',?,?)",
                (NOW, NOW),
            )
            con.execute(
                "INSERT INTO persona_versions(id,persona_id,version_no,profile_json,"
                "evidence_digest,quality_json,created_reason,created_at) "
                "VALUES('pv2','p2',1,'{}',?,'{}','fixture',?)",
                ("b" * 64, NOW),
            )
            con.execute(
                "INSERT INTO personas(id,persona_type,owner_user_id,source_platform,"
                "source_account_id,source_origin,availability_status,created_at,updated_at) "
                "VALUES('p3','custom',1,NULL,NULL,'custom','active',?,?)",
                (NOW, NOW),
            )
            con.execute(
                "INSERT INTO persona_versions(id,persona_id,version_no,profile_json,"
                "evidence_digest,quality_json,created_reason,created_at) "
                "VALUES('pv3','p3',1,'{}',?,'{}','user_edit',?)",
                ("c" * 64, NOW),
            )
            con.execute(
                "INSERT INTO study_runs(id,user_id,draft_id,idempotency_key,status,"
                "plan_json,config_version,execution_mode,created_at,updated_at) "
                "VALUES('r2',1,'d1','m3-schema-key-2','building_panel','{}','v1',"
                "'production',?,?)",
                (NOW, NOW),
            )
            rejects(
                "library tags require a JSON array",
                lambda: con.execute(
                    "INSERT INTO persona_library_memberships(owner_user_id,persona_id,"
                    "private_tags_json,created_at,updated_at) VALUES(1,'p1','{}',?,?)",
                    (NOW, NOW),
                ),
            )
            rejects(
                "custom provided facts require a JSON array",
                lambda: con.execute(
                    "INSERT INTO custom_persona_drafts(id,owner_user_id,source_prompt,"
                    "provided_facts_json,structured_profile_json,status,created_at,updated_at) "
                    "VALUES('cd1',1,'prompt','{}','{}','draft',?,?)",
                    (NOW, NOW),
                ),
            )
            rejects(
                "custom structured profile requires a JSON object",
                lambda: con.execute(
                    "INSERT INTO custom_persona_drafts(id,owner_user_id,source_prompt,"
                    "provided_facts_json,structured_profile_json,status,created_at,updated_at) "
                    "VALUES('cd2',1,'prompt','[]','[]','draft',?,?)",
                    (NOW, NOW),
                ),
            )
            rejects(
                "target size constrained",
                lambda: con.execute(
                    "INSERT INTO study_panel_snapshots(id,study_run_id,target_size,"
                    "actual_size,config_version,frozen_at) VALUES('bad','r1',199,0,'v1',?)",
                    (NOW,),
                ),
            )
            con.execute(
                "INSERT INTO study_panel_snapshots(id,study_run_id,target_size,"
                "actual_size,config_version,frozen_at) VALUES('panel1','r1',200,1,'v1',?)",
                (NOW,),
            )
            rejects(
                "panel member version belongs to persona",
                lambda: con.execute(
                    "INSERT INTO study_panel_members(id,panel_snapshot_id,panel_member_id,"
                    "persona_id,persona_version_id,persona_type,source_origin,"
                    "selection_reason,rank_json) VALUES('bad-pm','panel1','P099','p1',"
                    "'pv2','real','realtime','invalid','{}')"
                ),
            )
            rejects(
                "panel member persona type matches persona",
                lambda: con.execute(
                    "INSERT INTO study_panel_members(id,panel_snapshot_id,panel_member_id,"
                    "persona_id,persona_version_id,persona_type,source_origin,"
                    "selection_reason,rank_json) VALUES('bad-member-type','panel1','P097',"
                    "'p1','pv1','custom','realtime','invalid','{}')"
                ),
            )
            rejects(
                "panel member source origin matches persona",
                lambda: con.execute(
                    "INSERT INTO study_panel_members(id,panel_snapshot_id,panel_member_id,"
                    "persona_id,persona_version_id,persona_type,source_origin,"
                    "selection_reason,rank_json) VALUES('bad-member-origin','panel1','P096',"
                    "'p1','pv1','real','historical_import','invalid','{}')"
                ),
            )
            rejects(
                "panel rank requires a JSON object",
                lambda: con.execute(
                    "INSERT INTO study_panel_members(id,panel_snapshot_id,panel_member_id,"
                    "persona_id,persona_version_id,persona_type,source_origin,"
                    "selection_reason,rank_json) VALUES('bad-rank','panel1','P098','p2',"
                    "'pv2','real','realtime','invalid','[]')"
                ),
            )
            con.execute(
                "INSERT INTO study_panel_members(id,panel_snapshot_id,panel_member_id,"
                "persona_id,persona_version_id,persona_type,source_origin,"
                "selection_reason,rank_json) VALUES('pm1','panel1','P001','p1','pv1',"
                "'real','realtime','required','{}')"
            )
            con.execute(
                "INSERT INTO study_panel_snapshots(id,study_run_id,target_size,"
                "actual_size,config_version,frozen_at) VALUES('panel2','r2',200,1,'v1',?)",
                (NOW,),
            )
            con.execute(
                "INSERT INTO study_panel_members(id,panel_snapshot_id,panel_member_id,"
                "persona_id,persona_version_id,persona_type,source_origin,"
                "selection_reason,rank_json) VALUES('pm2','panel2','P001','p3','pv3',"
                "'custom','custom','required','{}')"
            )
            check(
                "real and custom member identities insert",
                con.execute("SELECT COUNT(*) FROM study_panel_members").fetchone()[0],
                2,
            )
            rejects(
                "response member binding enforced",
                lambda: con.execute(
                    "INSERT INTO persona_responses(id,study_run_id,panel_snapshot_id,"
                    "panel_member_id,persona_id,persona_version_id,persona_type,"
                    "response_status,created_at,updated_at) VALUES('bad-response','r1',"
                    "'panel1','P999','p1','pv1','real','pending',?,?)",
                    (NOW, NOW),
                ),
            )
            rejects(
                "response run matches the frozen panel",
                lambda: con.execute(
                    "INSERT INTO persona_responses(id,study_run_id,panel_snapshot_id,"
                    "panel_member_id,persona_id,persona_version_id,persona_type,"
                    "response_status,created_at,updated_at) VALUES('bad-run-response','r2',"
                    "'panel1','P001','p1','pv1','real','pending',?,?)",
                    (NOW, NOW),
                ),
            )
            rejects(
                "response identity matches the frozen member",
                lambda: con.execute(
                    "INSERT INTO persona_responses(id,study_run_id,panel_snapshot_id,"
                    "panel_member_id,persona_id,persona_version_id,persona_type,"
                    "response_status,created_at,updated_at) VALUES('bad-identity','r1',"
                    "'panel1','P001','p2','pv2','real','pending',?,?)",
                    (NOW, NOW),
                ),
            )
            rejects(
                "response persona type constrained",
                lambda: con.execute(
                    "INSERT INTO persona_responses(id,study_run_id,panel_snapshot_id,"
                    "panel_member_id,persona_id,persona_version_id,persona_type,"
                    "response_status,created_at,updated_at) VALUES('bad-type','r1',"
                    "'panel1','P001','p1','pv1','bogus','pending',?,?)",
                    (NOW, NOW),
                ),
            )
            rejects(
                "response status constrained",
                lambda: con.execute(
                    "INSERT INTO persona_responses(id,study_run_id,panel_snapshot_id,"
                    "panel_member_id,persona_id,persona_version_id,persona_type,"
                    "response_status,created_at,updated_at) VALUES('bad-status','r1',"
                    "'panel1','P001','p1','pv1','real','invented',?,?)",
                    (NOW, NOW),
                ),
            )
            rejects(
                "successful response confidence uses the frozen enum",
                lambda: con.execute(
                    "INSERT INTO persona_responses(id,study_run_id,panel_snapshot_id,"
                    "panel_member_id,persona_id,persona_version_id,persona_type,"
                    "response_status,response_text,confidence,created_at,updated_at) "
                    "VALUES('bad-confidence','r1','panel1','P001','p1','pv1','real',"
                    "'success','answer','mid',?,?)",
                    (NOW, NOW),
                ),
            )
            rejects(
                "successful response confidence is required",
                lambda: con.execute(
                    "INSERT INTO persona_responses(id,study_run_id,panel_snapshot_id,"
                    "panel_member_id,persona_id,persona_version_id,persona_type,"
                    "response_status,response_text,created_at,updated_at) "
                    "VALUES('missing-confidence','r1','panel1','P001','p1','pv1',"
                    "'real','success','answer',?,?)",
                    (NOW, NOW),
                ),
            )
            rejects(
                "response evidence refs require a JSON array",
                lambda: con.execute(
                    "INSERT INTO persona_responses(id,study_run_id,panel_snapshot_id,"
                    "panel_member_id,persona_id,persona_version_id,persona_type,"
                    "response_status,evidence_refs_json,created_at,updated_at) "
                    "VALUES('bad-evidence-json','r1','panel1','P001','p1','pv1',"
                    "'real','pending','{}',?,?)",
                    (NOW, NOW),
                ),
            )
            rejects(
                "response viewpoint tags require a JSON array",
                lambda: con.execute(
                    "INSERT INTO persona_responses(id,study_run_id,panel_snapshot_id,"
                    "panel_member_id,persona_id,persona_version_id,persona_type,"
                    "response_status,dynamic_viewpoint_tags_json,created_at,updated_at) "
                    "VALUES('bad-tags-json','r1','panel1','P001','p1','pv1',"
                    "'real','pending','{}',?,?)",
                    (NOW, NOW),
                ),
            )
            con.execute(
                "INSERT INTO persona_responses(id,study_run_id,panel_snapshot_id,"
                "panel_member_id,persona_id,persona_version_id,persona_type,"
                "response_status,response_text,confidence,created_at,updated_at) "
                "VALUES('resp1','r1','panel1','P001','p1','pv1','real','success',"
                "'answer','low',?,?)",
                (NOW, NOW),
            )
            con.execute(
                "INSERT INTO findings(id,study_run_id,statement,business_implication,"
                "evidence_status,scope_text,persona_type_breakdown_json,created_at) "
                "VALUES('f1','r1','statement','implication','supported','scope','{}',?)",
                (NOW,),
            )
            rejects(
                "finding evidence status constrained",
                lambda: con.execute(
                    "INSERT INTO findings(id,study_run_id,statement,business_implication,"
                    "evidence_status,scope_text,persona_type_breakdown_json,created_at) "
                    "VALUES('bad-finding-status','r1','s','b','made_up','scope','{}',?)",
                    (NOW,),
                ),
            )
            rejects(
                "finding breakdown requires a JSON object",
                lambda: con.execute(
                    "INSERT INTO findings(id,study_run_id,statement,business_implication,"
                    "evidence_status,scope_text,persona_type_breakdown_json,created_at) "
                    "VALUES('bad-finding-json','r1','s','b','supported','scope','[]',?)",
                    (NOW,),
                ),
            )
            rejects(
                "finding link requires a target",
                lambda: con.execute(
                    "INSERT INTO finding_links(id,finding_id,link_type) "
                    "VALUES('bad-link','f1','supports')"
                ),
            )
            con.execute(
                "INSERT INTO finding_links(id,finding_id,link_type,response_id) "
                "VALUES('link1','f1','supports','resp1')"
            )
            rejects(
                "report run matches the frozen panel",
                lambda: con.execute(
                    "INSERT INTO report_versions(id,report_id,version_no,study_run_id,"
                    "panel_snapshot_id,source_locale,content_json,source_hash,created_at) "
                    "VALUES('bad-report-run',7,2,'r2','panel1','en','{}','hash-2',?)",
                    (NOW,),
                ),
            )
            rejects(
                "report content requires a JSON object",
                lambda: con.execute(
                    "INSERT INTO report_versions(id,report_id,version_no,study_run_id,"
                    "panel_snapshot_id,source_locale,content_json,source_hash,created_at) "
                    "VALUES('bad-report-json',7,2,'r1','panel1','en','[]','hash-2',?)",
                    (NOW,),
                ),
            )
            con.execute(
                "INSERT INTO report_versions(id,report_id,version_no,study_run_id,"
                "panel_snapshot_id,source_locale,content_json,source_hash,created_at) "
                "VALUES('rv1',7,1,'r1','panel1','en','{}','hash',?)",
                (NOW,),
            )
            check("valid panel/report graph inserts", con.execute(
                "SELECT COUNT(*) FROM report_versions"
            ).fetchone()[0], 1)
            con.rollback()
        finally:
            con.close()

        rollback_path = db_path + ".rollback"
        rollback_con = sqlite3.connect(rollback_path)
        rollback_con.execute("PRAGMA foreign_keys=ON")
        try:
            create_base_schema(rollback_con)
            apply_through_v2(rollback_con)
            original = schema._MIGRATION_003
            schema._MIGRATION_003 = (
                original[0],
                "CREATE TABLE persona_library_memberships(id TEXT)",
                *original[1:],
            )
            failed = False
            try:
                schema.apply_research_migrations(rollback_con)
            except sqlite3.OperationalError:
                failed = True
            check("migration 003 failure surfaced", failed, True)
            check("migration 003 failure records no version", migration_versions(rollback_con), [1, 2])
            check("migration 003 failure rolls back tables", table_names(rollback_con) & NEW_TABLES, set())
        finally:
            if hasattr(schema, "_MIGRATION_003") and "original" in locals():
                schema._MIGRATION_003 = original
            rollback_con.close()
            if os.path.exists(rollback_path):
                os.remove(rollback_path)
    finally:
        if os.path.exists(db_path):
            os.remove(db_path)

    print(f"\n{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(run_tests())
