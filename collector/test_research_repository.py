# -*- coding: utf-8 -*-
"""Repository state and atomicity tests. Run with: python test_research_repository.py"""

import gc
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import threading
from datetime import datetime, timedelta, timezone

from research.config import PipelineConfig
from research.repository import (
    DraftDecisionConflict,
    LeaseOwnershipError,
    StudyRepository,
)
from research.schema import apply_research_migrations
from research.state import ALLOWED, InvalidTransition


NOW = "2026-07-22T12:00:00Z"
PLAN = {
    "question": "fixture research question",
    "sources": ["fixture"],
    "config_version": "realtime-pipeline-v1-candidate-1",
}
EXPECTED_ALLOWED = {
    "queued": {"collecting", "cancel_requested", "failed"},
    "collecting": {"screening", "cancel_requested", "failed"},
    "screening": {"building_panel", "cancel_requested", "failed"},
    "building_panel": {"answering", "cancel_requested", "failed"},
    "answering": {"synthesizing", "cancel_requested", "failed"},
    "synthesizing": {"report_ready", "cancel_requested", "failed"},
    "cancel_requested": {"cancelled", "failed"},
    "report_ready": set(),
    "cancelled": set(),
    "failed": set(),
}


def later(value, seconds):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    result = parsed + timedelta(seconds=seconds)
    return result.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def create_database(path):
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        con.execute(
            "CREATE TABLE app_users("
            "id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,"
            "password_hash TEXT NOT NULL,is_verified INTEGER NOT NULL DEFAULT 0,"
            "created_at TEXT NOT NULL)"
        )
        con.executemany(
            "INSERT INTO app_users(id,email,password_hash,is_verified,created_at) "
            "VALUES(?,?,?,?,?)",
            [
                (1, "one@example.invalid", "fixture", 1, NOW),
                (2, "two@example.invalid", "fixture", 1, NOW),
            ],
        )
        con.commit()
        apply_research_migrations(con)
    finally:
        con.close()


def allocate_database(temp_root):
    descriptor, path = tempfile.mkstemp(
        prefix="mp-research-repository-", suffix=".db", dir=temp_root
    )
    os.close(descriptor)
    create_database(path)
    return path


def fetch_one(path, sql, parameters=()):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute(sql, parameters).fetchone()
        return dict(row) if row is not None else None
    finally:
        con.close()


def execute_sql(path, sql, parameters=()):
    con = sqlite3.connect(path)
    try:
        con.execute(sql, parameters)
        con.commit()
    finally:
        con.close()


def mark_draft_ready(repo, draft, plan=PLAN):
    con = sqlite3.connect(repo.db_path)
    try:
        con.execute(
            "UPDATE study_drafts SET status='plan_ready',plan_json=?,updated_at=? "
            "WHERE id=?",
            (
                json.dumps(plan, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                draft["updated_at"],
                draft["id"],
            ),
        )
        con.commit()
    finally:
        con.close()
    ready = dict(draft)
    ready["status"] = "plan_ready"
    ready["plan_json"] = json.dumps(
        plan, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return ready


def create_ready_draft(repo, user_id, query, now, plan=PLAN):
    return mark_draft_ready(repo, repo.create_draft(user_id, query, now), plan)


def set_raw_ready_plan(repo, draft_id, raw_plan_json):
    con = sqlite3.connect(repo.db_path)
    try:
        con.execute(
            "UPDATE study_drafts SET status='plan_ready',plan_json=? WHERE id=?",
            (raw_plan_json, draft_id),
        )
        con.commit()
    finally:
        con.close()


def insert_valid_collection_assets(path, run_id):
    """Arrange one minimal realtime persona backed by this run's observation."""
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        con.execute(
            "INSERT INTO provider_cache("
            "cache_key,provider,operation,request_json,response_json,fetched_at,"
            "expires_at,byte_count) VALUES(?,?,?,?,?,?,?,?)",
            (
                "asset-cache",
                "tikhub",
                "fetch_post",
                "{}",
                "{}",
                NOW,
                later(NOW, 60),
                2,
            ),
        )
        con.execute(
            "INSERT INTO provider_calls("
            "id,study_run_id,idempotency_key,stage,provider,operation,"
            "request_hash,status,attempt_count,response_ref_type,response_ref_id,"
            "started_at,completed_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "asset-call",
                run_id,
                f"{run_id}:asset-call",
                "collecting",
                "tikhub",
                "fetch_post",
                "a" * 64,
                "succeeded",
                1,
                "provider_cache",
                "asset-cache",
                NOW,
                later(NOW, 5),
            ),
        )
        con.execute(
            "INSERT INTO source_snapshots("
            "id,source_platform,source_type,source_object_id,"
            "author_source_account_id,content_text,structured_json,content_hash,"
            "fetched_at,provider_call_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                "asset-snapshot",
                "rednote",
                "post",
                "asset-post",
                "asset-account",
                "first-hand product experience",
                "{}",
                "b" * 64,
                later(NOW, 2),
                "asset-call",
            ),
        )
        con.execute(
            "INSERT INTO study_source_observations("
            "id,study_run_id,source_snapshot_id,direction_id,fetched_at,"
            "provider_call_id) VALUES(?,?,?,?,?,?)",
            (
                "asset-observation",
                run_id,
                "asset-snapshot",
                "direction-1",
                later(NOW, 2),
                "asset-call",
            ),
        )
        con.execute(
            "INSERT INTO evidence_items("
            "id,evidence_type,source_snapshot_id,context_snapshot_id,"
            "attributed_source_account_id,text,content_hash,created_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                "asset-evidence",
                "person_expression",
                "asset-snapshot",
                None,
                "asset-account",
                "first-hand product experience",
                "c" * 64,
                later(NOW, 3),
            ),
        )
        con.execute(
            "INSERT INTO personas("
            "id,persona_type,owner_user_id,source_platform,source_account_id,"
            "source_origin,availability_status,created_at,updated_at) "
            "VALUES(?,'real',NULL,'rednote',?,'realtime','active',?,?)",
            (
                "asset-persona",
                "asset-account",
                later(NOW, 3),
                later(NOW, 3),
            ),
        )
        con.execute(
            "INSERT INTO persona_versions("
            "id,persona_id,version_no,profile_json,evidence_digest,quality_json,"
            "created_reason,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (
                "asset-version",
                "asset-persona",
                1,
                "{}",
                "d" * 64,
                "{}",
                "realtime_collection",
                later(NOW, 3),
            ),
        )
        con.execute(
            "INSERT INTO persona_version_evidence("
            "persona_version_id,evidence_id,evidence_role) VALUES(?,?,?)",
            ("asset-version", "asset-evidence", "expression"),
        )
        con.execute(
            "INSERT INTO study_candidates("
            "id,study_run_id,source_platform,source_account_id,"
            "account_snapshot_id,filter_status,filter_reason_code,audit_json,"
            "ephemeral_body_json,accepted_persona_id,expires_at) "
            "VALUES(?,?,'rednote',?,?, 'accepted',?,?,NULL,?,?)",
            (
                "asset-candidate",
                run_id,
                "asset-account",
                None,
                "relevant_literal",
                "{}",
                "asset-persona",
                later(NOW, 3600),
            ),
        )
        con.commit()
    finally:
        con.close()


def insert_newer_external_persona_version(path, run_id):
    """Arrange a newer global persona version attributable only to another run."""
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        con.execute(
            "INSERT INTO provider_cache("
            "cache_key,provider,operation,request_json,response_json,fetched_at,"
            "expires_at,byte_count) VALUES(?,?,?,?,?,?,?,?)",
            (
                "external-cache",
                "tikhub",
                "fetch_account",
                "{}",
                "{}",
                NOW,
                later(NOW, 60),
                2,
            ),
        )
        con.execute(
            "INSERT INTO provider_calls("
            "id,study_run_id,idempotency_key,stage,provider,operation,"
            "request_hash,status,attempt_count,response_ref_type,response_ref_id,"
            "started_at,completed_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "external-call",
                run_id,
                f"{run_id}:external-call",
                "collecting",
                "tikhub",
                "fetch_account",
                "e" * 64,
                "succeeded",
                1,
                "provider_cache",
                "external-cache",
                NOW,
                later(NOW, 5),
            ),
        )
        con.execute(
            "INSERT INTO source_snapshots("
            "id,source_platform,source_type,source_object_id,"
            "author_source_account_id,content_text,structured_json,content_hash,"
            "fetched_at,provider_call_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                "external-snapshot",
                "rednote",
                "account",
                "asset-account",
                "asset-account",
                "newer external profile",
                "{}",
                "f" * 64,
                later(NOW, 2),
                "external-call",
            ),
        )
        con.execute(
            "INSERT INTO study_source_observations("
            "id,study_run_id,source_snapshot_id,direction_id,fetched_at,"
            "provider_call_id) VALUES(?,?,?,?,?,?)",
            (
                "external-observation",
                run_id,
                "external-snapshot",
                "external-direction",
                later(NOW, 2),
                "external-call",
            ),
        )
        con.execute(
            "INSERT INTO evidence_items("
            "id,evidence_type,source_snapshot_id,context_snapshot_id,"
            "attributed_source_account_id,text,content_hash,created_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                "external-evidence",
                "account_metadata",
                "external-snapshot",
                None,
                "asset-account",
                "newer external profile",
                "1" * 64,
                later(NOW, 3),
            ),
        )
        con.execute(
            "INSERT INTO persona_versions("
            "id,persona_id,version_no,profile_json,evidence_digest,quality_json,"
            "created_reason,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (
                "external-version",
                "asset-persona",
                2,
                "{}",
                "2" * 64,
                "{}",
                "other_realtime_collection",
                later(NOW, 3),
            ),
        )
        con.execute(
            "INSERT INTO persona_version_evidence("
            "persona_version_id,evidence_id,evidence_role) VALUES(?,?,?)",
            ("external-version", "external-evidence", "identity"),
        )
        con.commit()
    finally:
        con.close()


def insert_atomic_report_closure(path, run_id, owner_user_id=1):
    """Arrange one complete report terminal with distinct internal/projection JSON."""

    checkpoint = {
        "schema_version": 1,
        "panel_snapshot_id": "panel-atomic",
        "report_id": 101,
        "report_version_id": "report-version-atomic",
        "success_count": 1,
        "technical_failure_count": 2,
    }
    canonical = lambda value: json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    internal_content = {
        "run_id": run_id,
        "private_evidence": {"status": "validated"},
    }
    projected_report = {
        "core_judgment": "Sanitized projection",
        "run_id": run_id,
    }
    internal_json = canonical(internal_content)
    projection_json = canonical(projected_report)
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        con.execute(
            "CREATE TABLE IF NOT EXISTS user_reports("
            "id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,"
            "query TEXT NOT NULL,report_json TEXT NOT NULL,"
            "source_locale TEXT NOT NULL DEFAULT 'en',source_hash TEXT,"
            "localization_schema TEXT,created_at TEXT NOT NULL)"
        )
        con.execute(
            "INSERT INTO study_panel_snapshots("
            "id,study_run_id,target_size,actual_size,config_version,frozen_at) "
            "VALUES(?,?,200,1,?,?)",
            ("panel-atomic", run_id, PLAN["config_version"], NOW),
        )
        con.execute(
            "INSERT INTO user_reports("
            "id,user_id,query,report_json,source_locale,source_hash,"
            "localization_schema,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (
                checkpoint["report_id"],
                owner_user_id,
                PLAN["question"],
                projection_json,
                "en",
                hashlib.sha256(projection_json.encode("utf-8")).hexdigest(),
                "report-localization-v1",
                NOW,
            ),
        )
        con.execute(
            "INSERT INTO report_versions("
            "id,report_id,version_no,study_run_id,panel_snapshot_id,"
            "source_locale,content_json,source_hash,created_at) "
            "VALUES(?,?,1,?,?,?,?,?,?)",
            (
                checkpoint["report_version_id"],
                checkpoint["report_id"],
                run_id,
                checkpoint["panel_snapshot_id"],
                "en",
                internal_json,
                hashlib.sha256(internal_json.encode("utf-8")).hexdigest(),
                NOW,
            ),
        )
        con.execute(
            "INSERT INTO study_steps("
            "id,study_run_id,step_name,status,idempotency_key,checkpoint_json,"
            "attempt_count,error_code,created_at,updated_at) "
            "VALUES(?,?,'synthesizing','completed',?,?,1,NULL,?,?)",
            (
                "atomic-synth-step",
                run_id,
                f"{run_id}:synthesizing",
                canonical(checkpoint),
                NOW,
                NOW,
            ),
        )
        con.execute(
            "UPDATE study_runs SET status='report_ready',current_step=NULL,"
            "report_id=?,lease_owner=NULL,lease_expires_at=NULL,heartbeat_at=NULL,"
            "error_code=NULL,completed_at=?,updated_at=? WHERE id=?",
            (checkpoint["report_id"], NOW, NOW, run_id),
        )
        con.commit()
    finally:
        con.close()
    return checkpoint


def raises(error_type, operation):
    try:
        operation()
    except error_type:
        return True
    return False


def exception_type(operation):
    try:
        operation()
    except Exception as exc:
        return type(exc)
    return None


def run_tests():
    results = []

    def check(name, got, want):
        ok = got == want
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
        if not ok:
            print(f"      got : {got!r}")
            print(f"      want: {want!r}")
        results.append(ok)

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    temp_root = os.path.join(repo_root, ".local")
    os.makedirs(temp_root, exist_ok=True)
    db_paths = []
    db_path = allocate_database(temp_root)
    db_paths.append(db_path)
    try:
        repo = StudyRepository(db_path)

        check("state graph is exact", ALLOWED, EXPECTED_ALLOWED)
        check("paused state is absent", "paused" in ALLOWED, False)

        draft = repo.create_draft(1, "fixture query", NOW)
        check("draft is planning", draft["status"], "planning")
        draft = mark_draft_ready(repo, draft)
        run1 = repo.confirm_draft(1, draft["id"], PLAN, "once-123", "fixture", NOW)
        run2 = repo.confirm_draft(1, draft["id"], PLAN, "once-123", "fixture", NOW)
        check("same run", run2["id"], run1["id"])
        check("one row", repo.count_runs(1), 1)
        check(
            "illegal transition",
            raises(InvalidTransition, lambda: repo.set_status(run1["id"], "report_ready", NOW)),
            True,
        )

        atomic_path = allocate_database(temp_root)
        db_paths.append(atomic_path)
        atomic_repo = StudyRepository(atomic_path)
        atomic_draft = create_ready_draft(
            atomic_repo, 1, "atomic report closure", NOW
        )
        atomic_run = atomic_repo.confirm_draft(
            1,
            atomic_draft["id"],
            PLAN,
            "atomic-report-closure",
            "fixture",
            NOW,
        )
        atomic_checkpoint = insert_atomic_report_closure(
            atomic_path, atomic_run["id"]
        )
        atomic_api = getattr(
            atomic_repo, "is_atomically_published_report", None
        )
        check("atomic report consistency API exists", callable(atomic_api), True)
        if callable(atomic_api):
            check(
                "complete atomic report closure is accepted",
                atomic_api(atomic_run["id"], 1, atomic_checkpoint),
                True,
            )
            check(
                "wrong report owner is rejected",
                atomic_api(atomic_run["id"], 2, atomic_checkpoint),
                False,
            )
            check(
                "extra synthesis checkpoint field is rejected",
                atomic_api(
                    atomic_run["id"],
                    1,
                    {**atomic_checkpoint, "extra": True},
                ),
                False,
            )

            execute_sql(
                atomic_path,
                "UPDATE report_versions SET source_hash=? WHERE id=?",
                ("0" * 64, atomic_checkpoint["report_version_id"]),
            )
            check(
                "forged internal report hash is rejected",
                atomic_api(atomic_run["id"], 1, atomic_checkpoint),
                False,
            )
            internal_json = fetch_one(
                atomic_path,
                "SELECT content_json FROM report_versions WHERE id=?",
                (atomic_checkpoint["report_version_id"],),
            )["content_json"]
            execute_sql(
                atomic_path,
                "UPDATE report_versions SET source_hash=? WHERE id=?",
                (
                    hashlib.sha256(internal_json.encode("utf-8")).hexdigest(),
                    atomic_checkpoint["report_version_id"],
                ),
            )

            execute_sql(
                atomic_path,
                "UPDATE user_reports SET source_hash=? WHERE id=?",
                ("1" * 64, atomic_checkpoint["report_id"]),
            )
            check(
                "forged projected report hash is rejected",
                atomic_api(atomic_run["id"], 1, atomic_checkpoint),
                False,
            )
            projection_json = fetch_one(
                atomic_path,
                "SELECT report_json FROM user_reports WHERE id=?",
                (atomic_checkpoint["report_id"],),
            )["report_json"]
            execute_sql(
                atomic_path,
                "UPDATE user_reports SET source_hash=? WHERE id=?",
                (
                    hashlib.sha256(projection_json.encode("utf-8")).hexdigest(),
                    atomic_checkpoint["report_id"],
                ),
            )

            execute_sql(
                atomic_path,
                "UPDATE study_steps SET checkpoint_json=? "
                "WHERE study_run_id=? AND step_name='synthesizing'",
                (
                    json.dumps(
                        {**atomic_checkpoint, "success_count": 2},
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                    atomic_run["id"],
                ),
            )
            check(
                "forged durable synthesis checkpoint is rejected",
                atomic_api(atomic_run["id"], 1, atomic_checkpoint),
                False,
            )
            execute_sql(
                atomic_path,
                "UPDATE study_steps SET checkpoint_json=? "
                "WHERE study_run_id=? AND step_name='synthesizing'",
                (
                    json.dumps(
                        atomic_checkpoint, sort_keys=True, separators=(",", ":")
                    ),
                    atomic_run["id"],
                ),
            )

            execute_sql(
                atomic_path,
                "UPDATE study_panel_snapshots SET study_run_id=? WHERE id=?",
                ("other-run", atomic_checkpoint["panel_snapshot_id"]),
            )
            check(
                "panel linked to another run is rejected",
                atomic_api(atomic_run["id"], 1, atomic_checkpoint),
                False,
            )
            execute_sql(
                atomic_path,
                "UPDATE study_panel_snapshots SET study_run_id=? WHERE id=?",
                (atomic_run["id"], atomic_checkpoint["panel_snapshot_id"]),
            )

            execute_sql(
                atomic_path,
                "DELETE FROM report_versions WHERE id=?",
                (atomic_checkpoint["report_version_id"],),
            )
            check(
                "missing report version is rejected",
                atomic_api(atomic_run["id"], 1, atomic_checkpoint),
                False,
            )

        source_plan = {
            "config_version": "realtime-pipeline-v1-candidate-1",
            "research_question": "请使用微博评论研究这个服务",
            "requested_sources": ["rednote"],
            "output_locale": "zh-CN",
            "source_boundary": {
                "evidence_source": "rednote",
                "confirmation": "accepted_rednote",
            },
            "target_boundary": {
                "constraint_policy": "explicit_query_only",
            },
        }
        source_confirmation = {
            "required": True,
            "prompted_once": True,
            "output_locale": "zh-CN",
            "config_version": "realtime-pipeline-v1-candidate-1",
            "last_decision": None,
            "final_decision": None,
        }
        source_draft = repo.create_draft(
            1, source_plan["research_question"], NOW
        )
        check(
            "non-owner cannot complete preflight",
            repo.complete_preflight(
                2,
                source_draft["id"],
                "source_confirmation_required",
                None,
                source_confirmation,
                NOW,
            ),
            None,
        )
        pending_source = repo.complete_preflight(
            1,
            source_draft["id"],
            "source_confirmation_required",
            None,
            source_confirmation,
            NOW,
        )
        check(
            "preflight freezes one confirmation prompt",
            (
                pending_source["status"],
                json.loads(pending_source["source_confirmation_json"])[
                    "prompted_once"
                ],
            ),
            ("source_confirmation_required", True),
        )
        check(
            "non-owner cannot decide source",
            repo.decide_source(
                2, source_draft["id"], "accept_rednote", source_plan, NOW
            ),
            None,
        )
        unclear_source = repo.decide_source(
            1, source_draft["id"], "unclear", None, NOW
        )
        check(
            "unclear remains decidable",
            (
                unclear_source["status"],
                json.loads(unclear_source["source_confirmation_json"])[
                    "final_decision"
                ],
            ),
            ("source_confirmation_required", None),
        )
        accepted_source = repo.decide_source(
            1, source_draft["id"], "accept_rednote", source_plan, NOW
        )
        repeated_source = repo.decide_source(
            1, source_draft["id"], "accept_rednote", source_plan, NOW
        )
        check(
            "same terminal source decision is idempotent",
            repeated_source,
            accepted_source,
        )
        mismatched_source_plan = dict(source_plan)
        mismatched_source_plan["research_question"] = "different frozen plan"
        check(
            "replayed accept rejects a different canonical plan",
            raises(
                DraftDecisionConflict,
                lambda: repo.decide_source(
                    1,
                    source_draft["id"],
                    "accept_rednote",
                    mismatched_source_plan,
                    NOW,
                ),
            ),
            True,
        )
        check(
            "different terminal source decision conflicts",
            raises(
                DraftDecisionConflict,
                lambda: repo.decide_source(
                    1, source_draft["id"], "decline", None, NOW
                ),
            ),
            True,
        )

        race_draft = repo.create_draft(
            1, "Compare discussion across Weibo and Zhihu", NOW
        )
        repo.complete_preflight(
            1,
            race_draft["id"],
            "source_confirmation_required",
            None,
            source_confirmation,
            NOW,
        )
        decision_barrier = threading.Barrier(2)
        decision_results = []

        def decide_race(decision):
            contender = StudyRepository(db_path)
            try:
                decision_barrier.wait(timeout=5)
                row = contender.decide_source(
                    1,
                    race_draft["id"],
                    decision,
                    source_plan if decision == "accept_rednote" else None,
                    NOW,
                )
                decision_results.append(("success", row["status"]))
            except DraftDecisionConflict:
                decision_results.append(("conflict", decision))

        decision_threads = [
            threading.Thread(target=decide_race, args=(decision,))
            for decision in ("accept_rednote", "decline")
        ]
        for thread in decision_threads:
            thread.start()
        for thread in decision_threads:
            thread.join(timeout=10)
        check(
            "competing terminal decisions have one winner",
            sorted(result[0] for result in decision_results),
            ["conflict", "success"],
        )
        check(
            "source decisions never create a run",
            repo.count_runs(1),
            1,
        )

        other_draft = create_ready_draft(repo, 2, "other fixture query", NOW)
        other_run = repo.confirm_draft(
            2, other_draft["id"], PLAN, "once-123", "fixture", NOW
        )
        check("same idempotency key works for another user", other_run["user_id"], 2)
        check("non-owner cancel is hidden", repo.request_cancel(2, run1["id"], NOW), None)

        for status in (
            "collecting",
            "screening",
            "building_panel",
            "answering",
            "synthesizing",
            "report_ready",
        ):
            other_run = repo.set_status(other_run["id"], status, NOW)
        check("terminal run cannot be cancelled", repo.request_cancel(2, other_run["id"], NOW), None)

        # Confirmation is bound to the frozen, validated draft plan. The
        # caller cannot replace it while creating a run.
        frozen_path = allocate_database(temp_root)
        db_paths.append(frozen_path)
        frozen_repo = StudyRepository(frozen_path)
        frozen_plan = {
            "question": "frozen question",
            "sources": ["rednote"],
            "config_version": "frozen-config-v1",
        }
        different_plan = {
            "question": "different question",
            "sources": ["rednote"],
            "config_version": "frozen-config-v1",
        }
        frozen_draft = frozen_repo.create_draft(1, "frozen", NOW)
        frozen_raw = json.dumps(frozen_plan, ensure_ascii=False, indent=2)
        set_raw_ready_plan(frozen_repo, frozen_draft["id"], frozen_raw)
        check(
            "caller plan cannot replace frozen plan",
            raises(
                ValueError,
                lambda: frozen_repo.confirm_draft(
                    1,
                    frozen_draft["id"],
                    different_plan,
                    "frozen-mismatch",
                    "fixture",
                    NOW,
                ),
            ),
            True,
        )
        check("frozen mismatch creates no run", frozen_repo.count_runs(1), 0)
        check(
            "frozen mismatch leaves draft plan untouched",
            frozen_repo.get_draft_for_user(1, frozen_draft["id"])["plan_json"],
            frozen_raw,
        )

        missing_plan_draft = frozen_repo.create_draft(1, "missing plan", NOW)
        set_raw_ready_plan(frozen_repo, missing_plan_draft["id"], None)
        check(
            "plan_ready draft requires a plan",
            raises(
                ValueError,
                lambda: frozen_repo.confirm_draft(
                    1,
                    missing_plan_draft["id"],
                    PLAN,
                    "missing-frozen-plan",
                    "fixture",
                    NOW,
                ),
            ),
            True,
        )
        non_object_draft = frozen_repo.create_draft(1, "non-object plan", NOW)
        set_raw_ready_plan(frozen_repo, non_object_draft["id"], "[]")
        check(
            "frozen plan must be an object",
            raises(
                ValueError,
                lambda: frozen_repo.confirm_draft(
                    1,
                    non_object_draft["id"],
                    PLAN,
                    "non-object-frozen-plan",
                    "fixture",
                    NOW,
                ),
            ),
            True,
        )

        exact_draft = frozen_repo.create_draft(1, "exact frozen plan", NOW)
        set_raw_ready_plan(frozen_repo, exact_draft["id"], frozen_raw)
        exact_run = frozen_repo.confirm_draft(
            1,
            exact_draft["id"],
            frozen_plan,
            "exact-frozen-plan",
            "fixture",
            NOW,
        )
        check("run plan comes from frozen snapshot", exact_run["plan"], frozen_plan)
        check(
            "run config version comes from frozen snapshot",
            exact_run["config_version"],
            "frozen-config-v1",
        )
        check(
            "successful confirm does not rewrite frozen plan",
            frozen_repo.get_draft_for_user(1, exact_draft["id"])["plan_json"],
            frozen_raw,
        )

        # API-facing reads must encode ownership in the query and keep history
        # ordering deterministic without exposing an unrestricted connection.
        read_path = allocate_database(temp_root)
        db_paths.append(read_path)
        read_repo = StudyRepository(read_path)
        read_first_draft = create_ready_draft(
            read_repo, 1, "first owned study", NOW
        )
        read_first_run = read_repo.confirm_draft(
            1, read_first_draft["id"], PLAN, "read-first", "fixture", NOW
        )
        read_second_draft = create_ready_draft(
            read_repo, 1, "second owned study", later(NOW, 1)
        )
        read_second_run = read_repo.confirm_draft(
            1,
            read_second_draft["id"],
            PLAN,
            "read-second",
            "fixture",
            later(NOW, 1),
        )
        hidden_draft = create_ready_draft(
            read_repo, 2, "another user's study", later(NOW, 2)
        )
        hidden_run = read_repo.confirm_draft(
            2,
            hidden_draft["id"],
            PLAN,
            "read-hidden",
            "fixture",
            later(NOW, 2),
        )
        safe_reads_exist = all(
            callable(getattr(read_repo, name, None))
            for name in (
                "get_draft_for_user",
                "get_run_for_user",
                "get_run_by_idempotency_for_user",
                "list_runs_for_user",
            )
        )
        check("ownership-safe read APIs exist", safe_reads_exist, True)
        if safe_reads_exist:
            check(
                "owner reads draft",
                read_repo.get_draft_for_user(1, read_first_draft["id"])["id"],
                read_first_draft["id"],
            )
            check(
                "non-owner draft is hidden",
                read_repo.get_draft_for_user(2, read_first_draft["id"]),
                None,
            )
            check(
                "owner reads run",
                read_repo.get_run_for_user(1, read_first_run["id"])["id"],
                read_first_run["id"],
            )
            check(
                "non-owner run is hidden",
                read_repo.get_run_for_user(2, read_first_run["id"]),
                None,
            )
            check(
                "owner reads run by idempotency key",
                read_repo.get_run_by_idempotency_for_user(1, "read-first")["id"],
                read_first_run["id"],
            )
            check(
                "non-owner idempotency key is hidden",
                read_repo.get_run_by_idempotency_for_user(2, "read-first"),
                None,
            )
            check(
                "run history is newest first",
                [row["id"] for row in read_repo.list_runs_for_user(1)],
                [read_second_run["id"], read_first_run["id"]],
            )
            check(
                "run history excludes another user",
                hidden_run["id"]
                in [row["id"] for row in read_repo.list_runs_for_user(1)],
                False,
            )

        tie_path = allocate_database(temp_root)
        db_paths.append(tie_path)
        tie_repo = StudyRepository(tie_path)
        tie_ids = iter(
            ("draft-tie-first", "z-run-tie-first", "draft-tie-second", "a-run-tie-second")
        )
        tie_repo._id = lambda: next(tie_ids)
        tie_first_draft = create_ready_draft(
            tie_repo, 1, "same-time first", NOW
        )
        tie_first_run = tie_repo.confirm_draft(
            1, tie_first_draft["id"], PLAN, "same-time-first", "fixture", NOW
        )
        tie_second_draft = create_ready_draft(
            tie_repo, 1, "same-time second", NOW
        )
        tie_second_run = tie_repo.confirm_draft(
            1, tie_second_draft["id"], PLAN, "same-time-second", "fixture", NOW
        )
        check(
            "same-timestamp history uses insertion order newest first",
            [row["id"] for row in tie_repo.list_runs_for_user(1)],
            [tie_second_run["id"], tie_first_run["id"]],
        )

        # Exactly one of two connections can claim a single queued run.
        race_draft = create_ready_draft(repo, 1, "claim race", later(NOW, 1))
        race_run = repo.confirm_draft(
            1, race_draft["id"], PLAN, "claim-race", "fixture", later(NOW, 1)
        )
        # Keep the older run from participating in the race.
        repo.request_cancel(1, run1["id"], later(NOW, 1))
        repo.set_status(run1["id"], "cancelled", later(NOW, 1))
        claimers = [StudyRepository(db_path), StudyRepository(db_path)]
        barrier = threading.Barrier(2)
        claims = []
        errors = []

        def claim(index):
            try:
                barrier.wait(timeout=5)
                claims.append((index, claimers[index].claim_next(
                    f"worker-{index}", later(NOW, 2), 10
                )))
            except Exception as exc:  # surfaced in the assertion below
                errors.append(repr(exc))

        threads = [threading.Thread(target=claim, args=(index,)) for index in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        check("concurrent claim threads finish", any(t.is_alive() for t in threads), False)
        check("concurrent claim has no errors", errors, [])
        winners = [(index, row) for index, row in claims if row is not None]
        check("only one worker claims", len(winners), 1)
        if len(winners) != 1:
            print(f"      claims: {claims!r}")
            print(f"      errors: {errors!r}")
            print(f"\n{sum(results)}/{len(results)} passed before claim diagnostics stopped the run")
            return 1
        winner_index, claimed = winners[0]
        loser_index = 1 - winner_index
        winner = claimers[winner_index]
        loser = claimers[loser_index]
        winner_id = f"worker-{winner_index}"
        loser_id = f"worker-{loser_index}"
        check("claimed expected run", claimed["id"], race_run["id"])
        check("claim starts collection", claimed["status"], "collecting")
        check("non-owner heartbeat rejected", loser.heartbeat(claimed["id"], loser_id, later(NOW, 3), 10), False)
        check("owner heartbeat accepted", winner.heartbeat(claimed["id"], winner_id, later(NOW, 3), 10), True)
        checkpoint_api_supported = callable(
            getattr(winner, "save_step_checkpoint", None)
        )
        check("running checkpoint API exists", checkpoint_api_supported, True)
        if checkpoint_api_supported:
            saved = winner.save_step_checkpoint(
                claimed["id"], "collecting", {"rounds": 1}, later(NOW, 3)
            )
            check("running checkpoint stays running", saved["status"], "running")
            check("running checkpoint keeps attempt count", saved["attempt_count"], 0)
            check("running checkpoint payload persists", saved["checkpoint"], {"rounds": 1})
            check(
                "non-owner running checkpoint rejected",
                raises(
                    LeaseOwnershipError,
                    lambda: loser.save_step_checkpoint(
                        claimed["id"], "collecting", {"rounds": 2}, later(NOW, 3)
                    ),
                ),
                True,
            )
            check(
                "wrong-stage running checkpoint rejected",
                raises(
                    InvalidTransition,
                    lambda: winner.save_step_checkpoint(
                        claimed["id"], "screening", {"rounds": 2}, later(NOW, 3)
                    ),
                ),
                True,
            )
            check(
                "rejected checkpoint leaves payload unchanged",
                winner.get_step(claimed["id"], "collecting")["checkpoint"],
                {"rounds": 1},
            )
        check(
            "non-owner checkpoint rejected",
            raises(
                LeaseOwnershipError,
                lambda: loser.complete_step(
                    claimed["id"], "collecting", {"items": 1}, "screening", later(NOW, 4)
                ),
            ),
            True,
        )
        advanced = winner.complete_step(
            claimed["id"], "collecting", {"items": 1}, "screening", later(NOW, 4)
        )
        check("owner advances state", advanced["status"], "screening")
        checkpoint = repo.get_step(claimed["id"], "collecting")
        check("checkpoint persisted", checkpoint["checkpoint"], {"items": 1})

        cancel_checkpoint_path = allocate_database(temp_root)
        db_paths.append(cancel_checkpoint_path)
        cancel_checkpoint = StudyRepository(cancel_checkpoint_path)
        cancel_checkpoint_other = StudyRepository(cancel_checkpoint_path)
        cancel_checkpoint_draft = create_ready_draft(
            cancel_checkpoint, 1, "cancel checkpoint", NOW
        )
        cancel_checkpoint_run = cancel_checkpoint.confirm_draft(
            1, cancel_checkpoint_draft["id"], PLAN,
            "cancel-checkpoint", "fixture", NOW
        )
        cancel_checkpoint.claim_next("cancel-checkpoint-owner", NOW, 10)
        cancel_checkpoint_other.request_cancel(
            1, cancel_checkpoint_run["id"], later(NOW, 1)
        )
        if checkpoint_api_supported:
            check(
                "cancelled run rejects running checkpoint",
                raises(
                    InvalidTransition,
                    lambda: cancel_checkpoint.save_step_checkpoint(
                        cancel_checkpoint_run["id"], "collecting",
                        {"rounds": 1}, later(NOW, 2)
                    ),
                ),
                True,
            )
            check(
                "cancelled checkpoint creates no step row",
                cancel_checkpoint.get_step(
                    cancel_checkpoint_run["id"], "collecting"
                ),
                None,
            )

        candidate_path = allocate_database(temp_root)
        db_paths.append(candidate_path)
        candidate_repo = StudyRepository(candidate_path)
        candidate_draft = create_ready_draft(
            candidate_repo, 1, "candidate audit", NOW
        )
        candidate_run = candidate_repo.confirm_draft(
            1, candidate_draft["id"], PLAN,
            "candidate-audit", "production", NOW
        )
        candidate_repo.claim_next("candidate-owner", NOW, 20)
        candidate_config = PipelineConfig.load()
        candidate_api_supported = callable(
            getattr(candidate_repo, "record_study_candidate", None)
        )
        check("candidate audit API exists", candidate_api_supported, True)
        if candidate_api_supported:
            rejected_candidate = candidate_repo.record_study_candidate(
                candidate_run["id"],
                "account-candidate",
                None,
                "rejected",
                "empty_expression",
                {"account_category": "general", "filter_stage": "quality"},
                None,
                None,
                candidate_config,
                later(NOW, 1),
            )
            check(
                "rejected candidate audit persists",
                {
                    "filter_status": rejected_candidate["filter_status"],
                    "filter_reason_code": rejected_candidate["filter_reason_code"],
                    "audit": rejected_candidate["audit"],
                },
                {
                    "filter_status": "rejected",
                    "filter_reason_code": "empty_expression",
                    "audit": {
                        "account_category": "general",
                        "filter_stage": "quality",
                    },
                },
            )
            check(
                "candidate expiry uses versioned retention",
                rejected_candidate["expires_at"],
                later(NOW, 1 + candidate_config.retention.candidate_days * 86400),
            )
            ambiguous_candidate = candidate_repo.record_study_candidate(
                candidate_run["id"],
                "account-candidate",
                None,
                "ambiguous",
                "relevance_model_limit",
                {"account_category": "reviewer", "filter_stage": "relevance"},
                None,
                None,
                candidate_config,
                later(NOW, 2),
            )
            check(
                "candidate upsert updates current audit",
                ambiguous_candidate["filter_status"],
                "ambiguous",
            )
            check(
                "candidate upsert does not add a row",
                fetch_one(
                    candidate_path,
                    "SELECT COUNT(*) AS count FROM study_candidates "
                    "WHERE study_run_id=? AND source_account_id=?",
                    (candidate_run["id"], "account-candidate"),
                )["count"],
                1,
            )
            con = sqlite3.connect(candidate_path)
            try:
                con.execute("PRAGMA foreign_keys=ON")
                con.execute(
                    "INSERT INTO personas("
                    "id,persona_type,owner_user_id,source_platform,"
                    "source_account_id,source_origin,availability_status,"
                    "created_at,updated_at) VALUES("
                    "?,'real',NULL,'rednote',?,'realtime','active',?,?)",
                    ("persona-candidate", "account-candidate", NOW, NOW),
                )
                con.commit()
            finally:
                con.close()
            accepted_candidate = candidate_repo.record_study_candidate(
                candidate_run["id"],
                "account-candidate",
                None,
                "accepted",
                "relevant_literal",
                {"account_category": "reviewer", "filter_stage": "relevance"},
                None,
                "persona-candidate",
                candidate_config,
                later(NOW, 3),
            )
            check(
                "accepted candidate links matching persona",
                accepted_candidate["accepted_persona_id"],
                "persona-candidate",
            )
            check(
                "non-accepted candidate cannot link persona",
                raises(
                    ValueError,
                    lambda: candidate_repo.record_study_candidate(
                        candidate_run["id"], "account-candidate", None,
                        "rejected", "not_relevant",
                        {"account_category": "general"}, None,
                        "persona-candidate", candidate_config, later(NOW, 4)
                    ),
                ),
                True,
            )
            invalid_audits = (
                {"authorization": "secret-value"},
                {"nested": {"raw_response": {"private": "provider-body"}}},
                {"score": float("nan")},
                {"user_output": "private-user-text"},
            )
            for index, invalid_audit in enumerate(invalid_audits):
                check(
                    f"unsafe candidate audit {index} is rejected",
                    raises(
                        ValueError,
                        lambda value=invalid_audit, offset=index: candidate_repo.record_study_candidate(
                            candidate_run["id"], f"unsafe-{offset}", None,
                            "rejected", "not_relevant", value, None, None,
                            candidate_config, later(NOW, 5 + offset)
                        ),
                    ),
                    True,
                )

        fixture_candidate_path = allocate_database(temp_root)
        db_paths.append(fixture_candidate_path)
        fixture_candidate = StudyRepository(fixture_candidate_path)
        fixture_candidate_draft = create_ready_draft(
            fixture_candidate, 1, "fixture candidate", NOW
        )
        fixture_candidate_run = fixture_candidate.confirm_draft(
            1, fixture_candidate_draft["id"], PLAN,
            "fixture-candidate", "fixture", NOW
        )
        fixture_candidate.claim_next("fixture-candidate-owner", NOW, 10)
        if candidate_api_supported:
            check(
                "fixture run cannot persist formal candidate",
                raises(
                    InvalidTransition,
                    lambda: fixture_candidate.record_study_candidate(
                        fixture_candidate_run["id"], "fixture-account", None,
                        "rejected", "not_relevant",
                        {"account_category": "general"}, None, None,
                        candidate_config, later(NOW, 1)
                    ),
                ),
                True,
            )
            check(
                "fixture rejection leaves zero candidate rows",
                fetch_one(
                    fixture_candidate_path,
                    "SELECT COUNT(*) AS count FROM study_candidates",
                )["count"],
                0,
            )

        cancel_candidate_path = allocate_database(temp_root)
        db_paths.append(cancel_candidate_path)
        cancel_candidate = StudyRepository(cancel_candidate_path)
        cancel_candidate_other = StudyRepository(cancel_candidate_path)
        cancel_candidate_draft = create_ready_draft(
            cancel_candidate, 1, "cancel candidate", NOW
        )
        cancel_candidate_run = cancel_candidate.confirm_draft(
            1, cancel_candidate_draft["id"], PLAN,
            "cancel-candidate", "production", NOW
        )
        cancel_candidate.claim_next("cancel-candidate-owner", NOW, 10)
        cancel_candidate_other.request_cancel(
            1, cancel_candidate_run["id"], later(NOW, 1)
        )
        if candidate_api_supported:
            check(
                "cancel race blocks candidate audit",
                raises(
                    InvalidTransition,
                    lambda: cancel_candidate.record_study_candidate(
                        cancel_candidate_run["id"], "cancel-account", None,
                        "rejected", "not_relevant",
                        {"account_category": "general"}, None, None,
                        candidate_config, later(NOW, 2)
                    ),
                ),
                True,
            )

        expired_candidate_path = allocate_database(temp_root)
        db_paths.append(expired_candidate_path)
        expired_candidate = StudyRepository(expired_candidate_path)
        expired_candidate_draft = create_ready_draft(
            expired_candidate, 1, "expired candidate", NOW
        )
        expired_candidate_run = expired_candidate.confirm_draft(
            1, expired_candidate_draft["id"], PLAN,
            "expired-candidate", "production", NOW
        )
        expired_candidate.claim_next("expired-candidate-owner", NOW, 1)
        if candidate_api_supported:
            check(
                "expired claim blocks candidate audit",
                raises(
                    LeaseOwnershipError,
                    lambda: expired_candidate.record_study_candidate(
                        expired_candidate_run["id"], "expired-account", None,
                        "rejected", "not_relevant",
                        {"account_category": "general"}, None, None,
                        candidate_config, later(NOW, 2)
                    ),
                ),
                True,
            )

        expired_checkpoint_path = allocate_database(temp_root)
        db_paths.append(expired_checkpoint_path)
        expired_checkpoint = StudyRepository(expired_checkpoint_path)
        expired_checkpoint_draft = create_ready_draft(
            expired_checkpoint, 1, "expired checkpoint", NOW
        )
        expired_checkpoint_run = expired_checkpoint.confirm_draft(
            1, expired_checkpoint_draft["id"], PLAN,
            "expired-checkpoint", "fixture", NOW
        )
        expired_checkpoint.claim_next("expired-checkpoint-owner", NOW, 2)
        if checkpoint_api_supported:
            check(
                "expired lease rejects running checkpoint",
                raises(
                    LeaseOwnershipError,
                    lambda: expired_checkpoint.save_step_checkpoint(
                        expired_checkpoint_run["id"], "collecting",
                        {"rounds": 1}, later(NOW, 3)
                    ),
                ),
                True,
            )
            check(
                "expired checkpoint creates no step row",
                expired_checkpoint.get_step(
                    expired_checkpoint_run["id"], "collecting"
                ),
                None,
            )

        # A lease can be recovered only after expiry.
        recovered = loser.claim_next(loser_id, later(NOW, 5), 5)
        check("released lease allows next stage claim", recovered["id"], claimed["id"])
        check("old worker heartbeat rejected", winner.heartbeat(claimed["id"], winner_id, later(NOW, 6), 5), False)
        check("current worker heartbeat accepted", loser.heartbeat(claimed["id"], loser_id, later(NOW, 6), 5), True)
        check("unexpired lease is not stolen", winner.claim_next(winner_id, later(NOW, 7), 5), None)
        reclaimed = winner.claim_next(winner_id, later(NOW, 12), 5)
        check("expired lease is reclaimed", reclaimed["id"], claimed["id"])
        check("reclaim changes owner", reclaimed["lease_owner"], winner_id)

        reservation_supported = callable(getattr(winner, "reserve_provider_attempt", None))
        check("provider reservation API exists", reservation_supported, True)
        if reservation_supported:
            reserve_args = (
                claimed["id"], "provider-call-key", "screening", "fixture", "fetch",
                "request-hash", 1, later(NOW, 12),
            )
            check(
                "non-owner cannot reserve provider work",
                raises(LeaseOwnershipError, lambda: loser.reserve_provider_attempt(*reserve_args)),
                True,
            )
            check("non-owner reservation creates no call", repo.count_provider_calls(claimed["id"]), 0)
            reserved = winner.reserve_provider_attempt(*reserve_args)
            check("owner wins provider reservation", reserved["should_execute"], True)
            duplicate_reservation = winner.reserve_provider_attempt(*reserve_args)
            check("duplicate reservation skips external call", duplicate_reservation["should_execute"], False)
            check("reservation returns same logical call", duplicate_reservation["id"], reserved["id"])
            check("one provider call row", repo.count_provider_calls(claimed["id"]), 1)
            check("one reserved attempt row", repo.count_usage_attempts(reserved["id"]), 1)

            call_id = winner.record_provider_attempt(
                claimed["id"], "provider-call-key", "screening", "fixture", "fetch",
                "request-hash", 1, "completed", later(NOW, 12), later(NOW, 13),
                now=later(NOW, 13),
                request_units=1,
            )
            check("finalize returns reserved call", call_id, reserved["id"])
            first_usage = fetch_one(
                db_path,
                "SELECT final_status,request_units FROM usage_ledger "
                "WHERE provider_call_id=? AND attempt_no=1",
                (call_id,),
            )
            check("reserved attempt is finalized", first_usage, {
                "final_status": "completed", "request_units": 1,
            })

            second = winner.reserve_provider_attempt(
                claimed["id"], "provider-call-key", "screening", "fixture", "fetch",
                "request-hash", 2, later(NOW, 14),
            )
            check("new attempt gets a reservation", second["should_execute"], True)
            cancelled = repo.request_cancel(1, claimed["id"], later(NOW, 15))
            check("owner cancellation requested", cancelled["status"], "cancel_requested")
            finalized_after_cancel = winner.record_provider_attempt(
                claimed["id"], "provider-call-key", "screening", "fixture", "fetch",
                "request-hash", 2, "completed", later(NOW, 14), later(NOW, 16),
                now=later(NOW, 16),
                request_units=2,
            )
            check("in-flight call finalizes after cancel", finalized_after_cancel, call_id)
            check("two distinct attempts accounted", repo.count_usage_attempts(call_id), 2)
            check(
                "duplicate provider finalization violates uniqueness",
                raises(
                    sqlite3.IntegrityError,
                    lambda: winner.record_provider_attempt(
                        claimed["id"], "provider-call-key", "screening", "fixture", "fetch",
                        "request-hash", 2, "completed", later(NOW, 14), later(NOW, 16),
                        now=later(NOW, 16),
                        request_units=2,
                    ),
                ),
                True,
            )
            check("duplicate finalization is not billed", repo.count_usage_attempts(call_id), 2)
            check(
                "cancel blocks new provider reservation",
                raises(
                    InvalidTransition,
                    lambda: winner.reserve_provider_attempt(
                        claimed["id"], "after-cancel", "screening", "fixture", "fetch",
                        "new-hash", 1, later(NOW, 17),
                    ),
                ),
                True,
            )
            check("cancelled reservation creates no second call", repo.count_provider_calls(claimed["id"]), 1)
            cancelled_recovery = loser.claim_next(loser_id, later(NOW, 19), 5)
            check("expired cancelled work is claimed for finalization", cancelled_recovery["id"], claimed["id"])
            check("cancel recovery starts no business stage", cancelled_recovery["status"], "cancel_requested")
            check(
                "cancel blocks checkpoint and new stage",
                raises(
                    (InvalidTransition, LeaseOwnershipError),
                    lambda: winner.complete_step(
                        claimed["id"], "screening", {}, "building_panel", later(NOW, 19)
                    ),
                ),
                True,
            )
            check(
                "cancel recovery reaches terminal state",
                loser.mark_cancelled(claimed["id"], loser_id, later(NOW, 20))["status"],
                "cancelled",
            )

        # Generic transitions cannot bypass or clear a live worker lease.
        status_path = allocate_database(temp_root)
        db_paths.append(status_path)
        status_owner = StudyRepository(status_path)
        status_outsider = StudyRepository(status_path)
        status_draft = create_ready_draft(status_owner, 1, "status lease", NOW)
        status_run = status_owner.confirm_draft(
            1, status_draft["id"], PLAN, "status-lease", "fixture", NOW
        )
        status_claim = status_owner.claim_next("status-owner", NOW, 10)
        check(
            "set_status rejects a live lease",
            raises(
                LeaseOwnershipError,
                lambda: status_outsider.set_status(
                    status_run["id"], "screening", later(NOW, 1)
                ),
            ),
            True,
        )
        after_rejected_status = fetch_one(
            status_path,
            "SELECT status,current_step,lease_owner,heartbeat_at FROM study_runs WHERE id=?",
            (status_run["id"],),
        )
        check("rejected set_status keeps state", after_rejected_status["status"], "collecting")
        check("rejected set_status keeps current step", after_rejected_status["current_step"], "collecting")
        check("rejected set_status keeps lease", after_rejected_status["lease_owner"], "status-owner")
        check("rejected set_status keeps epoch", after_rejected_status["heartbeat_at"], status_claim["heartbeat_at"])

        # A live owner may complete only the run's current step.
        step_path = allocate_database(temp_root)
        db_paths.append(step_path)
        step_owner = StudyRepository(step_path)
        step_draft = create_ready_draft(step_owner, 1, "step match", NOW)
        step_run = step_owner.confirm_draft(
            1, step_draft["id"], PLAN, "step-match", "fixture", NOW
        )
        step_owner.claim_next("step-owner", NOW, 10)
        check(
            "wrong step cannot advance",
            raises(
                InvalidTransition,
                lambda: step_owner.complete_step(
                    step_run["id"], "screening", {"wrong": True}, "screening", later(NOW, 1)
                ),
            ),
            True,
        )
        after_wrong_step = fetch_one(
            step_path,
            "SELECT status,current_step FROM study_runs WHERE id=?",
            (step_run["id"],),
        )
        check("wrong step leaves state unchanged", after_wrong_step, {
            "status": "collecting", "current_step": "collecting",
        })
        check(
            "wrong step writes no checkpoint",
            fetch_one(
                step_path,
                "SELECT COUNT(*) AS count FROM study_steps WHERE study_run_id=?",
                (step_run["id"],),
            )["count"],
            0,
        )

        # Reusing the same worker_id cannot revive a stale claim epoch.
        epoch_path = allocate_database(temp_root)
        db_paths.append(epoch_path)
        epoch_old = StudyRepository(epoch_path)
        epoch_new = StudyRepository(epoch_path)
        epoch_draft = create_ready_draft(epoch_old, 1, "epoch", NOW)
        epoch_run = epoch_old.confirm_draft(
            1, epoch_draft["id"], PLAN, "epoch-run", "fixture", NOW
        )
        epoch_old.claim_next("same-worker", NOW, 2)
        if callable(getattr(epoch_old, "reserve_provider_attempt", None)):
            check(
                "expired owner cannot reserve provider work",
                raises(
                    LeaseOwnershipError,
                    lambda: epoch_old.reserve_provider_attempt(
                        epoch_run["id"], "expired-call", "collecting", "fixture",
                        "fetch", "hash", 1, later(NOW, 3),
                    ),
                ),
                True,
            )
            check("expired reservation creates no rows", epoch_old.count_provider_calls(epoch_run["id"]), 0)
        epoch_new_claim = epoch_new.claim_next("same-worker", later(NOW, 3), 10)
        check("same worker id can reclaim expired lease", epoch_new_claim["id"], epoch_run["id"])
        check("stale epoch heartbeat rejected", epoch_old.heartbeat(
            epoch_run["id"], "same-worker", later(NOW, 4), 10
        ), False)
        check("current epoch heartbeat accepted", epoch_new.heartbeat(
            epoch_run["id"], "same-worker", later(NOW, 4), 10
        ), True)
        if callable(getattr(epoch_old, "reserve_provider_attempt", None)):
            check(
                "stale epoch cannot reserve provider work",
                raises(
                    LeaseOwnershipError,
                    lambda: epoch_old.reserve_provider_attempt(
                        epoch_run["id"], "stale-epoch-call", "collecting", "fixture",
                        "fetch", "hash", 1, later(NOW, 4),
                    ),
                ),
                True,
            )
            check("stale reservation creates no rows", epoch_old.count_provider_calls(epoch_run["id"]), 0)

        # UTC normalization makes lexical lease comparisons chronological.
        time_path = allocate_database(temp_root)
        db_paths.append(time_path)
        time_owner = StudyRepository(time_path)
        time_other = StudyRepository(time_path)
        offset_now = "2026-07-22T20:00:00.500000+08:00"
        time_draft = create_ready_draft(time_owner, 1, "time", offset_now)
        check("offset time stored as fixed UTC", time_draft["created_at"], "2026-07-22T12:00:00.500000Z")
        time_run = time_owner.confirm_draft(
            1, time_draft["id"], PLAN, "time-run", "fixture", offset_now
        )
        time_claim = time_owner.claim_next("time-owner", offset_now, 1)
        check("fractional lease expiry normalized", time_claim["lease_expires_at"], "2026-07-22T12:00:01.500000Z")
        check("fractional lease is not reclaimed early", time_other.claim_next(
            "time-other", "2026-07-22T12:00:01.499999Z", 1
        ), None)
        check("naive time is rejected", raises(
            ValueError,
            lambda: time_owner.create_draft(1, "naive", "2026-07-22T12:00:00"),
        ), True)
        check("invalid time is rejected", raises(
            ValueError,
            lambda: time_owner.create_draft(1, "invalid", "not-a-time"),
        ), True)
        check("invalid times create no draft", fetch_one(
            time_path, "SELECT COUNT(*) AS count FROM study_drafts"
        )["count"], 1)

        # An abandoned reservation is an unknown external-call outcome. A new
        # claim epoch reconciles it once and must never replay that logical call.
        orphan_path = allocate_database(temp_root)
        db_paths.append(orphan_path)
        orphan_a = StudyRepository(orphan_path)
        orphan_b = StudyRepository(orphan_path)
        orphan_c = StudyRepository(orphan_path)
        orphan_draft = create_ready_draft(orphan_a, 1, "orphaned reservation", NOW)
        orphan_run = orphan_a.confirm_draft(
            1, orphan_draft["id"], PLAN, "orphaned-run", "fixture", NOW
        )
        orphan_claim_a = orphan_a.claim_next("orphan-a", NOW, 2)
        orphan_reservation = orphan_a.reserve_provider_attempt(
            orphan_run["id"], "orphaned-call", "collecting", "fixture", "fetch",
            "orphaned-hash", 1, NOW,
        )
        persisted_epoch = fetch_one(
            orphan_path,
            "SELECT response_ref_type,response_ref_id FROM provider_calls WHERE id=?",
            (orphan_reservation["id"],),
        )
        check(
            "reservation persists claim epoch type",
            persisted_epoch["response_ref_type"],
            "reservation_claim_epoch",
        )
        try:
            persisted_epoch_value = json.loads(persisted_epoch["response_ref_id"])
        except (TypeError, ValueError):
            persisted_epoch_value = None
        check("reservation persists claim epoch", persisted_epoch_value, {
            "worker_id": "orphan-a",
            "claim_token": orphan_claim_a["heartbeat_at"],
        })

        orphan_claim_b = orphan_b.claim_next("orphan-b", later(NOW, 3), 10)
        check("new epoch reclaims orphaned run", orphan_claim_b["id"], orphan_run["id"])
        reconciled = orphan_b.reserve_provider_attempt(
            orphan_run["id"], "orphaned-call", "collecting", "fixture", "fetch",
            "orphaned-hash", 1, later(NOW, 3),
        )
        check("orphaned call is never replayed", reconciled["should_execute"], False)
        check("orphan reconciliation keeps call id", reconciled["id"], orphan_reservation["id"])
        check("orphan reconciliation reports status", reconciled.get("reconciliation_status"), "orphaned_reservation")
        reconciled_call = fetch_one(
            orphan_path,
            "SELECT status,error_code,completed_at FROM provider_calls WHERE id=?",
            (orphan_reservation["id"],),
        )
        check("orphaned logical call is settled", reconciled_call, {
            "status": "technical_failure",
            "error_code": "orphaned_reservation",
            "completed_at": later(NOW, 3).replace("Z", ".000000Z"),
        })
        reconciled_usage = fetch_one(
            orphan_path,
            "SELECT final_status,error_code,completed_at,request_units,input_tokens,"
            "output_tokens,estimated_cost_microusd FROM usage_ledger "
            "WHERE provider_call_id=? AND attempt_no=1",
            (orphan_reservation["id"],),
        )
        check("orphaned attempt is zero-cost technical failure", reconciled_usage, {
            "final_status": "technical_failure",
            "error_code": "orphaned_reservation",
            "completed_at": later(NOW, 3).replace("Z", ".000000Z"),
            "request_units": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "estimated_cost_microusd": 0,
        })
        check(
            "stale reserver cannot finalize after new epoch",
            raises(
                LeaseOwnershipError,
                lambda: orphan_a.record_provider_attempt(
                    orphan_run["id"], "orphaned-call", "collecting", "fixture",
                    "fetch", "orphaned-hash", 1, "completed", NOW, later(NOW, 4),
                    now=later(NOW, 4),
                    request_units=9,
                ),
            ),
            True,
        )
        repeated = orphan_b.reserve_provider_attempt(
            orphan_run["id"], "orphaned-call", "collecting", "fixture", "fetch",
            "orphaned-hash", 1, later(NOW, 4),
        )
        check("same-epoch reconciliation is idempotent", repeated.get("reconciliation_status"), "orphaned_reservation")
        blocked_retry = orphan_b.reserve_provider_attempt(
            orphan_run["id"], "orphaned-call", "collecting", "fixture", "fetch",
            "orphaned-hash", 2, later(NOW, 4),
        )
        check("orphaned logical call blocks a new attempt", blocked_retry["should_execute"], False)
        check("orphaned logical call returns original attempt", blocked_retry["attempt_no"], 1)
        check("orphan reconciliation creates one attempt", orphan_b.count_usage_attempts(
            orphan_reservation["id"]
        ), 1)
        degraded = orphan_b.complete_step(
            orphan_run["id"], "collecting", {"provider": "technical_failure"},
            "screening", later(NOW, 4),
        )
        check("run can continue after technical degradation", degraded["status"], "screening")
        orphan_c.claim_next("orphan-c", later(NOW, 5), 10)
        check(
            "restart cannot reserve a previous stage",
            raises(
                InvalidTransition,
                lambda: orphan_c.reserve_provider_attempt(
                    orphan_run["id"], "orphaned-call", "collecting", "fixture", "fetch",
                    "orphaned-hash", 1, later(NOW, 5),
                ),
            ),
            True,
        )
        check("restart creates no usage row", orphan_c.count_usage_attempts(
            orphan_reservation["id"]
        ), 1)

        # Worker-facing step operations preserve claim epochs, retry timing,
        # checkpoints, and structured failure codes without long transactions.
        retry_path = allocate_database(temp_root)
        db_paths.append(retry_path)
        retry_owner = StudyRepository(retry_path)
        retry_next = StudyRepository(retry_path)
        retry_draft = create_ready_draft(retry_owner, 1, "retry lifecycle", NOW)
        retry_run = retry_owner.confirm_draft(
            1, retry_draft["id"], PLAN, "retry-lifecycle", "fixture", NOW
        )
        retry_owner.claim_next("retry-owner", NOW, 10)
        initial_step = retry_owner.next_incomplete_step(
            retry_run["id"], "retry-owner", later(NOW, 1)
        )
        check("new current step is pending", initial_step["status"], "pending")
        check("new current step has no checkpoint", initial_step["checkpoint"], None)
        check("new current step has zero attempts", initial_step["attempt_count"], 0)
        execute_sql(
            retry_path,
            "INSERT INTO study_steps("
            "id,study_run_id,step_name,status,idempotency_key,checkpoint_json,"
            "attempt_count,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                "persisted-null-step",
                retry_run["id"],
                "collecting",
                "pending",
                f"{retry_run['id']}:collecting",
                None,
                0,
                NOW,
                NOW,
            ),
        )
        check(
            "persisted pending step preserves a null checkpoint",
            retry_owner.get_step(retry_run["id"], "collecting")["checkpoint"],
            None,
        )
        execute_sql(
            retry_path,
            "DELETE FROM study_steps WHERE id='persisted-null-step'",
        )
        check(
            "non-owner cannot inspect claimed step",
            raises(
                LeaseOwnershipError,
                lambda: retry_next.next_incomplete_step(
                    retry_run["id"], "retry-next", later(NOW, 1)
                ),
            ),
            True,
        )
        retry_state = retry_owner.mark_step_retry(
            retry_run["id"],
            "collecting",
            {"cursor": "c1"},
            later(NOW, 5),
            "timeout",
            later(NOW, 1),
        )
        check("retry keeps business state", retry_state["status"], "collecting")
        persisted_retry = retry_owner.get_step(retry_run["id"], "collecting")
        check("retry checkpoint is persisted", persisted_retry["checkpoint"], {"cursor": "c1"})
        check("retry attempt increments once", persisted_retry["attempt_count"], 1)
        check("retry status is persisted", persisted_retry["status"], "retry_wait")
        check("retry error is structured", persisted_retry["error_code"], "timeout")
        check(
            "future retry is not claimable",
            retry_next.claim_next("retry-next", later(NOW, 4), 10),
            None,
        )
        retry_claim = retry_next.claim_next("retry-next", later(NOW, 5), 10)
        check("due retry is claimable", retry_claim["id"], retry_run["id"])
        resumed_step = retry_next.next_incomplete_step(
            retry_run["id"], "retry-next", later(NOW, 5)
        )
        check("retry exposes saved checkpoint", resumed_step["checkpoint"], {"cursor": "c1"})
        check("claim does not increment attempts", resumed_step["attempt_count"], 1)
        check(
            "heartbeat does not increment attempts",
            retry_next.heartbeat(retry_run["id"], "retry-next", later(NOW, 6), 10),
            True,
        )
        check(
            "attempt count unchanged after heartbeat",
            retry_next.get_step(retry_run["id"], "collecting")["attempt_count"],
            1,
        )
        check(
            "stale owner cannot schedule retry",
            raises(
                LeaseOwnershipError,
                lambda: retry_owner.mark_step_retry(
                    retry_run["id"], "collecting", {}, later(NOW, 9),
                    "timeout", later(NOW, 7)
                ),
            ),
            True,
        )
        check(
            "unstructured error code is rejected",
            raises(
                ValueError,
                lambda: retry_next.mark_step_failed(
                    retry_run["id"], "collecting", {},
                    "exception contained api-key-secret", later(NOW, 7)
                ),
            ),
            True,
        )
        failed_state = retry_next.mark_step_failed(
            retry_run["id"], "collecting", {"cursor": "c1"},
            "provider_unavailable", later(NOW, 7)
        )
        check("permanent step failure terminates run", failed_state["status"], "failed")
        persisted_failure = retry_next.get_step(retry_run["id"], "collecting")
        check("failed step records second attempt", persisted_failure["attempt_count"], 2)
        check("failed step records safe code", persisted_failure["error_code"], "provider_unavailable")
        check(
            "terminal failure releases lease",
            fetch_one(
                retry_path,
                "SELECT lease_owner,lease_expires_at,heartbeat_at FROM study_runs WHERE id=?",
                (retry_run["id"],),
            ),
            {"lease_owner": None, "lease_expires_at": None, "heartbeat_at": None},
        )

        action_path = allocate_database(temp_root)
        db_paths.append(action_path)
        action_repo = StudyRepository(action_path)
        action_draft = create_ready_draft(
            action_repo,
            1,
            "action required lifecycle",
            NOW,
        )
        action_run = action_repo.confirm_draft(
            1,
            action_draft["id"],
            PLAN,
            "action-required-lifecycle",
            "fixture",
            NOW,
        )
        action_repo.claim_next("action-owner", NOW, 10)
        has_action_contract = all(
            hasattr(action_repo, name)
            for name in (
                "mark_step_action_required",
                "action_required_recovery_snapshot",
                "commit_action_required_recovery",
            )
        )
        check(
            "repository exposes action-required contract",
            has_action_contract,
            True,
        )
        if has_action_contract:
            action_state = action_repo.mark_step_action_required(
                action_run["id"],
                "collecting",
                {"cursor": "safe"},
                "provider_authorization_required",
                later(NOW, 1),
            )
            check(
                "action required keeps business state",
                action_state["status"],
                "collecting",
            )
            persisted_action = action_repo.get_run_for_user(
                1,
                action_run["id"],
            )
            check(
                "action required stores safe code",
                persisted_action["action_required_code"],
                "provider_authorization_required",
            )
            check(
                "action required releases lease",
                {
                    key: persisted_action[key]
                    for key in (
                        "lease_owner",
                        "lease_expires_at",
                        "heartbeat_at",
                    )
                },
                {
                    "lease_owner": None,
                    "lease_expires_at": None,
                    "heartbeat_at": None,
                },
            )
            action_step = action_repo.get_step(
                action_run["id"],
                "collecting",
            )
            check("action step is retry_wait", action_step["status"], "retry_wait")
            check(
                "action step has no automatic retry time",
                action_step["available_at"],
                None,
            )
            check(
                "action required is not claimable",
                StudyRepository(action_path).claim_next(
                    "blocked-worker",
                    later(NOW, 2),
                    10,
                ),
                None,
            )
            recovery_snapshot = (
                action_repo.action_required_recovery_snapshot(
                    action_run["id"]
                )
            )
            check(
                "internal recovery snapshots the exact checkpoint",
                recovery_snapshot["checkpoint"],
                {"cursor": "safe"},
            )
            check(
                "internal recovery snapshots both action codes",
                (
                    recovery_snapshot["action_required_code"],
                    recovery_snapshot["step_error_code"],
                ),
                (
                    "provider_authorization_required",
                    "provider_authorization_required",
                ),
            )
            con = sqlite3.connect(action_path)
            try:
                con.execute(
                    "UPDATE study_runs SET action_required_code=? WHERE id=?",
                    ("planner_output_invalid", action_run["id"]),
                )
                con.commit()
            finally:
                con.close()
            check(
                "action-code drift rejects stale recovery snapshot",
                action_repo.commit_action_required_recovery(
                    action_run["id"],
                    recovery_snapshot["action_required_code"],
                    recovery_snapshot["step_error_code"],
                    recovery_snapshot["checkpoint_json"],
                    {"cursor": "stale-action-overwrite"},
                    later(NOW, 2),
                ),
                None,
            )
            con = sqlite3.connect(action_path)
            try:
                con.execute(
                    "UPDATE study_runs SET action_required_code=? WHERE id=?",
                    ("provider_authorization_required", action_run["id"]),
                )
                con.execute(
                    "UPDATE study_steps SET error_code=? WHERE study_run_id=? "
                    "AND step_name='collecting'",
                    ("provider_payment_required", action_run["id"]),
                )
                con.commit()
            finally:
                con.close()
            check(
                "step-error drift rejects stale recovery snapshot",
                action_repo.commit_action_required_recovery(
                    action_run["id"],
                    recovery_snapshot["action_required_code"],
                    recovery_snapshot["step_error_code"],
                    recovery_snapshot["checkpoint_json"],
                    {"cursor": "stale-step-overwrite"},
                    later(NOW, 2),
                ),
                None,
            )
            con = sqlite3.connect(action_path)
            try:
                con.execute(
                    "UPDATE study_steps SET error_code=? WHERE study_run_id=? "
                    "AND step_name='collecting'",
                    ("provider_authorization_required", action_run["id"]),
                )
                con.commit()
            finally:
                con.close()
            resumed_action = action_repo.commit_action_required_recovery(
                action_run["id"],
                recovery_snapshot["action_required_code"],
                recovery_snapshot["step_error_code"],
                recovery_snapshot["checkpoint_json"],
                {"cursor": "new-cycle"},
                later(NOW, 3),
            )
            check(
                "internal recovery clears safe action code",
                resumed_action["action_required_code"],
                None,
            )
            check(
                "internal recovery writes the new checkpoint",
                action_repo.get_step(
                    action_run["id"],
                    "collecting",
                )["checkpoint"],
                {"cursor": "new-cycle"},
            )
            check(
                "internal recovery makes step immediately claimable",
                action_repo.get_step(
                    action_run["id"],
                    "collecting",
                )["available_at"],
                later(NOW, 3).replace("Z", ".000000Z"),
            )
            check(
                "internal recovery is compare-and-swap idempotent",
                action_repo.commit_action_required_recovery(
                    action_run["id"],
                    recovery_snapshot["action_required_code"],
                    recovery_snapshot["step_error_code"],
                    recovery_snapshot["checkpoint_json"],
                    {"cursor": "stale-overwrite"},
                    later(NOW, 4),
                ),
                None,
            )
            resumed_claim = StudyRepository(action_path).claim_next(
                "resumed-worker",
                later(NOW, 3),
                10,
            )
            check(
                "internally recovered action is claimable",
                resumed_claim["id"],
                action_run["id"],
            )

        # A cancellation is finalized by the live owner, or by a new owner only
        # after the old lease expires. No new business step may start meanwhile.
        cancel_path = allocate_database(temp_root)
        db_paths.append(cancel_path)
        cancel_owner = StudyRepository(cancel_path)
        cancel_other = StudyRepository(cancel_path)
        cancel_draft = create_ready_draft(cancel_owner, 1, "cancel lifecycle", NOW)
        cancel_run = cancel_owner.confirm_draft(
            1, cancel_draft["id"], PLAN, "cancel-lifecycle", "fixture", NOW
        )
        cancel_owner.claim_next("cancel-owner", NOW, 2)
        cancel_owner.request_cancel(1, cancel_run["id"], later(NOW, 1))
        check("repository observes cancellation", cancel_owner.is_cancel_requested(cancel_run["id"]), True)
        check(
            "third party cannot steal live cancelled lease",
            cancel_other.claim_next("cancel-other", later(NOW, 1), 10),
            None,
        )
        check(
            "live owner can heartbeat after cancellation request",
            cancel_owner.heartbeat(cancel_run["id"], "cancel-owner", later(NOW, 1), 2),
            True,
        )
        cancelled = cancel_owner.mark_cancelled(
            cancel_run["id"], "cancel-owner", later(NOW, 2)
        )
        check("live owner finalizes cancellation", cancelled["status"], "cancelled")
        check("cancelled current step is recorded", cancel_owner.get_step(
            cancel_run["id"], "collecting"
        )["status"], "cancelled")

        expired_path = allocate_database(temp_root)
        db_paths.append(expired_path)
        expired_owner = StudyRepository(expired_path)
        expired_next = StudyRepository(expired_path)
        expired_draft = create_ready_draft(expired_owner, 1, "expired cancellation", NOW)
        expired_run = expired_owner.confirm_draft(
            1, expired_draft["id"], PLAN, "expired-cancel", "fixture", NOW
        )
        expired_owner.claim_next("expired-owner", NOW, 2)
        expired_owner.request_cancel(1, expired_run["id"], later(NOW, 1))
        check(
            "cancelled lease is not reclaimed early",
            expired_next.claim_next("expired-next", later(NOW, 1), 10),
            None,
        )
        expired_claim = expired_next.claim_next("expired-next", later(NOW, 3), 10)
        check("expired cancelled lease is reclaimed", expired_claim["id"], expired_run["id"])
        check(
            "stale owner cannot finalize cancellation",
            raises(
                LeaseOwnershipError,
                lambda: expired_owner.mark_cancelled(
                    expired_run["id"], "expired-owner", later(NOW, 4)
                ),
            ),
            True,
        )
        check(
            "new owner finalizes recovered cancellation",
            expired_next.mark_cancelled(
                expired_run["id"], "expired-next", later(NOW, 4)
            )["status"],
            "cancelled",
        )

        # Cancellation overrides a future retry delay, while still respecting
        # any live lease that protects already in-flight work.
        retry_cancel_path = allocate_database(temp_root)
        db_paths.append(retry_cancel_path)
        retry_cancel_owner = StudyRepository(retry_cancel_path)
        retry_cancel_next = StudyRepository(retry_cancel_path)
        retry_cancel_draft = create_ready_draft(
            retry_cancel_owner, 1, "cancel future retry", NOW
        )
        retry_cancel_run = retry_cancel_owner.confirm_draft(
            1, retry_cancel_draft["id"], PLAN, "cancel-future-retry", "fixture", NOW
        )
        retry_cancel_owner.claim_next("retry-cancel-owner", NOW, 10)
        retry_cancel_owner.mark_step_retry(
            retry_cancel_run["id"], "collecting", {"cursor": "wait"},
            later(NOW, 100), "timeout", later(NOW, 1)
        )
        retry_cancel_owner.request_cancel(1, retry_cancel_run["id"], later(NOW, 2))
        retry_cancel_claim = retry_cancel_next.claim_next(
            "retry-cancel-next", later(NOW, 2), 10
        )
        check("cancel bypasses future retry delay", retry_cancel_claim["id"], retry_cancel_run["id"])
        check("future retry cancel claim stays cancellation", retry_cancel_claim["status"], "cancel_requested")
        check(
            "future retry cancellation is finalized",
            retry_cancel_next.mark_cancelled(
                retry_cancel_run["id"], "retry-cancel-next", later(NOW, 3)
            )["status"],
            "cancelled",
        )

        # The dispatch gate linearizes cancellation against handler start. If
        # cancellation wins later, every outcome atomically closes the run.
        gate_path = allocate_database(temp_root)
        db_paths.append(gate_path)
        gate_owner = StudyRepository(gate_path)
        gate_other = StudyRepository(gate_path)
        gate_draft = create_ready_draft(gate_owner, 1, "dispatch gate", NOW)
        gate_run = gate_owner.confirm_draft(
            1, gate_draft["id"], PLAN, "dispatch-gate", "fixture", NOW
        )
        gate_owner.claim_next("gate-owner", NOW, 10)
        check(
            "live active step is authorized",
            gate_owner.authorize_step_start(
                gate_run["id"], "collecting", "gate-owner", later(NOW, 1)
            ),
            True,
        )
        gate_other.request_cancel(1, gate_run["id"], later(NOW, 2))
        gate_result = gate_owner.complete_step(
            gate_run["id"], "collecting", {"finished": True},
            "screening", later(NOW, 3)
        )
        check("success outcome closes concurrent cancellation", gate_result["status"], "cancelled")
        check("cancelled success does not advance stage", gate_result["current_step"], "cancelled")

        gate_before_path = allocate_database(temp_root)
        db_paths.append(gate_before_path)
        gate_before = StudyRepository(gate_before_path)
        gate_before_draft = create_ready_draft(
            gate_before, 1, "cancel before gate", NOW
        )
        gate_before_run = gate_before.confirm_draft(
            1, gate_before_draft["id"], PLAN, "cancel-before-gate", "fixture", NOW
        )
        gate_before.claim_next("before-owner", NOW, 10)
        gate_before.request_cancel(1, gate_before_run["id"], later(NOW, 1))
        check(
            "cancel before dispatch denies start",
            gate_before.authorize_step_start(
                gate_before_run["id"], "collecting", "before-owner", later(NOW, 2)
            ),
            False,
        )
        gate_before.mark_cancelled(gate_before_run["id"], "before-owner", later(NOW, 2))

        retry_outcome_path = allocate_database(temp_root)
        db_paths.append(retry_outcome_path)
        retry_outcome = StudyRepository(retry_outcome_path)
        retry_outcome_other = StudyRepository(retry_outcome_path)
        retry_outcome_draft = create_ready_draft(
            retry_outcome, 1, "cancel retry outcome", NOW
        )
        retry_outcome_run = retry_outcome.confirm_draft(
            1, retry_outcome_draft["id"], PLAN, "cancel-retry-outcome", "fixture", NOW
        )
        retry_outcome.claim_next("retry-outcome", NOW, 10)
        retry_outcome.authorize_step_start(
            retry_outcome_run["id"], "collecting", "retry-outcome", later(NOW, 1)
        )
        retry_outcome_other.request_cancel(1, retry_outcome_run["id"], later(NOW, 2))
        check(
            "retry outcome closes concurrent cancellation",
            retry_outcome.mark_step_retry(
                retry_outcome_run["id"], "collecting", {}, later(NOW, 20),
                "timeout", later(NOW, 3)
            )["status"],
            "cancelled",
        )

        failed_outcome_path = allocate_database(temp_root)
        db_paths.append(failed_outcome_path)
        failed_outcome = StudyRepository(failed_outcome_path)
        failed_outcome_other = StudyRepository(failed_outcome_path)
        failed_outcome_draft = create_ready_draft(
            failed_outcome, 1, "cancel failed outcome", NOW
        )
        failed_outcome_run = failed_outcome.confirm_draft(
            1, failed_outcome_draft["id"], PLAN, "cancel-failed-outcome", "fixture", NOW
        )
        failed_outcome.claim_next("failed-outcome", NOW, 10)
        failed_outcome.authorize_step_start(
            failed_outcome_run["id"], "collecting", "failed-outcome", later(NOW, 1)
        )
        failed_outcome_other.request_cancel(1, failed_outcome_run["id"], later(NOW, 2))
        check(
            "failed outcome closes concurrent cancellation",
            failed_outcome.mark_step_failed(
                failed_outcome_run["id"], "collecting", {},
                "provider_unavailable", later(NOW, 3)
            )["status"],
            "cancelled",
        )

        # Provider reservations are bound to the live claim epoch and current
        # stage. Unsafe error text must never reach either provider table.
        provider_stage_path = allocate_database(temp_root)
        db_paths.append(provider_stage_path)
        provider_stage = StudyRepository(provider_stage_path)
        provider_stage_draft = create_ready_draft(
            provider_stage, 1, "provider stage", NOW
        )
        provider_stage_run = provider_stage.confirm_draft(
            1, provider_stage_draft["id"], PLAN, "provider-stage", "fixture", NOW
        )
        provider_stage.claim_next("provider-stage-owner", NOW, 10)
        check(
            "provider reservation requires current stage",
            raises(
                InvalidTransition,
                lambda: provider_stage.reserve_provider_attempt(
                    provider_stage_run["id"], "wrong-stage-call", "screening",
                    "fixture", "fetch", "hash", 1, later(NOW, 1)
                ),
            ),
            True,
        )
        check("wrong stage creates no provider row", provider_stage.count_provider_calls(
            provider_stage_run["id"]
        ), 0)

        provider_error_path = allocate_database(temp_root)
        db_paths.append(provider_error_path)
        provider_error = StudyRepository(provider_error_path)
        provider_error_draft = create_ready_draft(
            provider_error, 1, "provider error", NOW
        )
        provider_error_run = provider_error.confirm_draft(
            1, provider_error_draft["id"], PLAN, "provider-error", "fixture", NOW
        )
        provider_error.claim_next("provider-error-owner", NOW, 10)
        unsafe_reservation = provider_error.reserve_provider_attempt(
            provider_error_run["id"], "unsafe-error-call", "collecting",
            "fixture", "fetch", "hash", 1, later(NOW, 1)
        )
        check(
            "unsafe provider error code is rejected",
            raises(
                ValueError,
                lambda: provider_error.record_provider_attempt(
                    provider_error_run["id"], "unsafe-error-call", "collecting",
                    "fixture", "fetch", "hash", 1, "technical_failure",
                    later(NOW, 1), later(NOW, 2),
                    now=later(NOW, 2),
                    error_code="exception api-key-secret"
                ),
            ),
            True,
        )
        check(
            "unsafe provider error does not leak",
            fetch_one(
                provider_error_path,
                "SELECT status,error_code FROM provider_calls WHERE id=?",
                (unsafe_reservation["id"],),
            ),
            {"status": "reserved", "error_code": None},
        )
        check(
            "unsafe usage error does not leak",
            fetch_one(
                provider_error_path,
                "SELECT final_status,error_code FROM usage_ledger "
                "WHERE provider_call_id=? AND attempt_no=1",
                (unsafe_reservation["id"],),
            ),
            {"final_status": "reserved", "error_code": None},
        )
        check(
            "provider finalization requires completion time",
            raises(
                ValueError,
                lambda: provider_error.record_provider_attempt(
                    provider_error_run["id"], "unsafe-error-call", "collecting",
                    "fixture", "fetch", "hash", 1, "completed",
                    later(NOW, 1), now=later(NOW, 2), request_units=1
                ),
            ),
            True,
        )

        provider_expired_path = allocate_database(temp_root)
        db_paths.append(provider_expired_path)
        provider_expired = StudyRepository(provider_expired_path)
        provider_expired_draft = create_ready_draft(
            provider_expired, 1, "provider expired", NOW
        )
        provider_expired_run = provider_expired.confirm_draft(
            1, provider_expired_draft["id"], PLAN, "provider-expired", "fixture", NOW
        )
        provider_expired.claim_next("provider-expired-owner", NOW, 2)
        expired_reservation = provider_expired.reserve_provider_attempt(
            provider_expired_run["id"], "expired-provider-call", "collecting",
            "fixture", "fetch", "hash", 1, later(NOW, 1)
        )
        check(
            "expired lease cannot finalize provider attempt",
            raises(
                LeaseOwnershipError,
                lambda: provider_expired.record_provider_attempt(
                    provider_expired_run["id"], "expired-provider-call", "collecting",
                    "fixture", "fetch", "hash", 1, "completed",
                    later(NOW, 1), later(NOW, 3), now=later(NOW, 3), request_units=1
                ),
            ),
            True,
        )
        check(
            "expired provider attempt remains reserved",
            fetch_one(
                provider_expired_path,
                "SELECT final_status,error_code FROM usage_ledger "
                "WHERE provider_call_id=? AND attempt_no=1",
                (expired_reservation["id"],),
            ),
            {"final_status": "reserved", "error_code": None},
        )

        asset_validation_path = allocate_database(temp_root)
        db_paths.append(asset_validation_path)
        asset_validation = StudyRepository(asset_validation_path)
        asset_validation_draft = create_ready_draft(
            asset_validation, 1, "validate collected assets", NOW
        )
        asset_validation_run = asset_validation.confirm_draft(
            1,
            asset_validation_draft["id"],
            PLAN,
            "validate-collected-assets",
            "production",
            NOW,
        )
        asset_validation.claim_next("asset-validation-owner", NOW, 30)
        insert_valid_collection_assets(
            asset_validation_path, asset_validation_run["id"]
        )
        asset_validation.complete_step(
            asset_validation_run["id"],
            "collecting",
            {"schema_version": 1},
            "screening",
            later(NOW, 6),
        )
        asset_validation.claim_next(
            "asset-validation-owner", later(NOW, 7), 30
        )
        asset_validation_api = getattr(
            asset_validation, "validate_collection_assets", None
        )
        check(
            "collection asset validation API exists",
            callable(asset_validation_api),
            True,
        )
        if callable(asset_validation_api):
            check(
                "screening validates exact formal collection assets",
                asset_validation_api(
                    asset_validation_run["id"],
                    ["asset-observation"],
                    ["asset-persona"],
                    later(NOW, 8),
                ),
                {
                    "observation_count": 1,
                    "observation_ids": ["asset-observation"],
                    "persona_count": 1,
                    "persona_ids": ["asset-persona"],
                },
            )
            external_draft = create_ready_draft(
                asset_validation, 1, "newer external persona version", NOW
            )
            external_run = asset_validation.confirm_draft(
                1,
                external_draft["id"],
                PLAN,
                "newer-external-version",
                "production",
                NOW,
            )
            insert_newer_external_persona_version(
                asset_validation_path, external_run["id"]
            )
            check(
                "newer version from another run does not invalidate current assets",
                asset_validation_api(
                    asset_validation_run["id"],
                    ["asset-observation"],
                    ["asset-persona"],
                    later(NOW, 8),
                ),
                {
                    "observation_count": 1,
                    "observation_ids": ["asset-observation"],
                    "persona_count": 1,
                    "persona_ids": ["asset-persona"],
                },
            )
            for label, observation_ids, persona_ids in (
                ("missing observation", [], ["asset-persona"]),
                (
                    "unexpected observation",
                    ["asset-observation", "other-observation"],
                    ["asset-persona"],
                ),
                ("missing persona", ["asset-observation"], []),
                (
                    "unexpected persona",
                    ["asset-observation"],
                    ["asset-persona", "other-persona"],
                ),
            ):
                check(
                    f"{label} fails collection asset validation",
                    raises(
                        ValueError,
                        lambda observations=observation_ids, personas=persona_ids: asset_validation_api(
                            asset_validation_run["id"],
                            observations,
                            personas,
                            later(NOW, 8),
                        ),
                    ),
                    True,
                )
            asset_validation_outsider = StudyRepository(asset_validation_path)
            check(
                "repository without screening claim cannot validate assets",
                raises(
                    LeaseOwnershipError,
                    lambda: asset_validation_outsider.validate_collection_assets(
                        asset_validation_run["id"],
                        ["asset-observation"],
                        ["asset-persona"],
                        later(NOW, 8),
                    ),
                ),
                True,
            )

        empty_asset_path = allocate_database(temp_root)
        db_paths.append(empty_asset_path)
        empty_asset = StudyRepository(empty_asset_path)
        empty_asset_draft = create_ready_draft(
            empty_asset, 1, "validate empty assets", NOW
        )
        empty_asset_run = empty_asset.confirm_draft(
            1,
            empty_asset_draft["id"],
            PLAN,
            "validate-empty-assets",
            "production",
            NOW,
        )
        empty_asset.claim_next("empty-asset-owner", NOW, 30)
        if callable(asset_validation_api):
            check(
                "collecting stage cannot validate screening assets",
                raises(
                    LeaseOwnershipError,
                    lambda: empty_asset.validate_collection_assets(
                        empty_asset_run["id"], [], [], later(NOW, 1)
                    ),
                ),
                True,
            )
        empty_asset.complete_step(
            empty_asset_run["id"],
            "collecting",
            {"schema_version": 1},
            "screening",
            later(NOW, 2),
        )
        empty_asset.claim_next("empty-asset-owner", later(NOW, 3), 30)
        if callable(asset_validation_api):
            check(
                "empty exact collection asset sets are valid",
                empty_asset.validate_collection_assets(
                    empty_asset_run["id"], [], [], later(NOW, 4)
                ),
                {
                    "observation_count": 0,
                    "observation_ids": [],
                    "persona_count": 0,
                    "persona_ids": [],
                },
            )

        # completed_at is ledger business time, not write authorization time.
        # A late writer cannot reuse an earlier completion timestamp to bypass
        # an expired claim lease.
        provider_write_time_path = allocate_database(temp_root)
        db_paths.append(provider_write_time_path)
        provider_write_time = StudyRepository(provider_write_time_path)
        provider_write_time_draft = create_ready_draft(
            provider_write_time,
            1, "provider write authorization time", NOW
        )
        provider_write_time_run = provider_write_time.confirm_draft(
            1, provider_write_time_draft["id"], PLAN,
            "provider-write-authorization-time", "fixture", NOW
        )
        provider_write_time.claim_next("provider-write-time-owner", NOW, 2)
        write_time_reservation = provider_write_time.reserve_provider_attempt(
            provider_write_time_run["id"], "write-time-provider-call", "collecting",
            "fixture", "fetch", "hash", 1, later(NOW, 1)
        )
        check(
            "late provider writer is rejected by authorization now",
            exception_type(
                lambda: provider_write_time.record_provider_attempt(
                    provider_write_time_run["id"], "write-time-provider-call",
                    "collecting", "fixture", "fetch", "hash", 1, "completed",
                    later(NOW, 1), later(NOW, 1), now=later(NOW, 3),
                    request_units=9, estimated_cost_microusd=99
                )
            ),
            LeaseOwnershipError,
        )
        check(
            "late provider writer leaves zero-cost reservation",
            fetch_one(
                provider_write_time_path,
                "SELECT final_status,request_units,input_tokens,output_tokens,"
                "estimated_cost_microusd,error_code FROM usage_ledger "
                "WHERE provider_call_id=? AND attempt_no=1",
                (write_time_reservation["id"],),
            ),
            {
                "final_status": "reserved",
                "request_units": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "estimated_cost_microusd": 0,
                "error_code": None,
            },
        )
    finally:
        gc.collect()
        for cleanup_db_path in db_paths:
            for suffix in ("", "-wal", "-shm"):
                path = cleanup_db_path + suffix
                if os.path.exists(path):
                    os.remove(path)

    gc.collect()
    print(f"\n{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(run_tests())
