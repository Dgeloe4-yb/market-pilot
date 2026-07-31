import gc
import json
import os
import sqlite3
import tempfile
import unittest

from research.progress import (
    PUBLIC_STEP_IDS,
    project_public_progress,
    public_progress_json,
    validate_public_progress,
)
from research.repository import IdempotencyConflict, StudyRepository
from research.schema import apply_research_migrations


RUN_ID = "run-progress-case"
NOW = "2026-07-27T02:21:31.792567Z"


def _build_case_connection() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(
        """
        CREATE TABLE study_runs(
          id TEXT PRIMARY KEY,
          status TEXT NOT NULL,
          current_step TEXT,
          plan_json TEXT NOT NULL,
          report_id INTEGER,
          error_code TEXT,
          updated_at TEXT NOT NULL
        );
        CREATE TABLE study_steps(
          study_run_id TEXT NOT NULL,
          step_name TEXT NOT NULL,
          status TEXT NOT NULL,
          checkpoint_json TEXT,
          error_code TEXT,
          updated_at TEXT NOT NULL
        );
        CREATE TABLE source_snapshots(
          id TEXT PRIMARY KEY,
          source_platform TEXT NOT NULL,
          source_type TEXT NOT NULL,
          source_object_id TEXT NOT NULL,
          author_source_account_id TEXT,
          content_text TEXT,
          structured_json TEXT,
          internal_url TEXT,
          fetched_at TEXT NOT NULL
        );
        CREATE TABLE study_source_observations(
          id TEXT PRIMARY KEY,
          study_run_id TEXT NOT NULL,
          source_snapshot_id TEXT NOT NULL,
          direction_id TEXT NOT NULL,
          fetched_at TEXT NOT NULL
        );
        CREATE TABLE study_candidates(
          id TEXT PRIMARY KEY,
          study_run_id TEXT NOT NULL,
          source_account_id TEXT NOT NULL,
          filter_status TEXT NOT NULL,
          filter_reason_code TEXT,
          accepted_persona_id TEXT
        );
        CREATE TABLE evidence_items(
          id TEXT PRIMARY KEY,
          source_snapshot_id TEXT NOT NULL,
          attributed_source_account_id TEXT NOT NULL,
          text TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE TABLE study_panel_snapshots(
          id TEXT PRIMARY KEY,
          study_run_id TEXT NOT NULL,
          target_size INTEGER NOT NULL,
          actual_size INTEGER NOT NULL,
          frozen_at TEXT NOT NULL
        );
        CREATE TABLE persona_responses(
          id TEXT PRIMARY KEY,
          study_run_id TEXT NOT NULL,
          response_status TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );
        CREATE TABLE findings(
          id TEXT PRIMARY KEY,
          study_run_id TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE TABLE finding_links(
          id TEXT PRIMARY KEY,
          finding_id TEXT NOT NULL,
          evidence_id TEXT
        );
        """
    )
    plan = {
        "research_question": "为敏感肠胃幼猫研究功能性零食机会",
    }
    con.execute(
        """
        INSERT INTO study_runs(
          id,status,current_step,plan_json,report_id,error_code,updated_at
        ) VALUES(?,?,?,?,?,?,?)
        """,
        (RUN_ID, "report_ready", None, json.dumps(plan), 17, None, NOW),
    )
    completed_steps = {
        "collecting": {
            "schema_version": 1,
            "query_plan": {
                "search_directions": [
                    {"id": f"direction-{index}"} for index in range(8)
                ]
            },
            "collection_checkpoint": {
                "schema_version": 2,
                "stop_reason": "soft_budget",
                "observation_count": 1005,
                "persona_count": 1,
                "provisional_persona_ids": ["persona-1"],
                "direction_state": {
                    f"direction-{index}": {
                        "search_pages": 1,
                        "processed_post_ids": [f"post-{index}"],
                    }
                    for index in range(5)
                },
                "processed_post_count": 12,
                "comment_page_count": 21,
            }
        },
        "screening": {"persona_count": 1},
        "building_panel": {"actual_size": 1, "target_size": 200},
        "answering": {"success_count": 1, "total_count": 1},
        "synthesizing": {"finding_count": 2, "finding_link_count": 4},
    }
    con.executemany(
        """
        INSERT INTO study_steps(
          study_run_id,step_name,status,checkpoint_json,error_code,updated_at
        ) VALUES(?,?,?,?,?,?)
        """,
        [
            (
                RUN_ID,
                name,
                "completed",
                json.dumps(checkpoint),
                None,
                NOW,
            )
            for name, checkpoint in completed_steps.items()
        ],
    )

    snapshots = []
    observations = []
    for index in range(954):
        source_type = "post" if index < 32 else "comment"
        account_number = 0 if index >= 949 else index % 421
        snapshot_id = f"snapshot-{index:04d}"
        snapshots.append(
            (
                snapshot_id,
                "rednote",
                source_type,
                f"source-{index:04d}",
                f"raw-account-{account_number:03d}",
                f"脱敏研究内容 {index}",
                f"2026-07-27T02:{index // 60:02d}:{index % 60:02d}Z",
            )
        )
        observations.append(
            (
                f"observation-{index:04d}",
                RUN_ID,
                snapshot_id,
                f"direction-{index % 8}",
                f"2026-07-27T02:{index // 60:02d}:{index % 60:02d}Z",
            )
        )
    con.executemany(
        "INSERT INTO source_snapshots("
        "id,source_platform,source_type,source_object_id,"
        "author_source_account_id,content_text,fetched_at"
        ") VALUES(?,?,?,?,?,?,?)",
        snapshots,
    )
    con.execute(
        "UPDATE source_snapshots SET content_text=? WHERE id='snapshot-0953'",
        (
            "\u6d0b\u5b50\u6765\u81ea\u5e7f\u4e1c\uff0c"
            "\u5fae\u4fe1 test_signal\uff0c\u7535\u8bdd 13800138000\uff0c"
            "\u90ae\u7bb1 person@example.test\uff0c"
            "\u4e3b\u9875 https://example.test/private\uff0c"
            "\u6708\u4f9b2691",
        ),
    )
    con.execute(
        "INSERT INTO source_snapshots("
        "id,source_platform,source_type,source_object_id,"
        "author_source_account_id,content_text,structured_json,internal_url,fetched_at"
        ") VALUES(?,?,?,?,?,?,?,?,?)",
        (
            "identity-snapshot",
            "rednote",
            "account",
            "raw-account-000",
            "raw-account-000",
            "\u6d0b\u5b50\u6765\u81ea\u5e7f\u4e1c",
            json.dumps(
                {
                    "source_platform": "rednote",
                    "source_type": "account",
                    "source_account_id": "raw-account-000",
                    "nickname": "\u6d0b\u5b50",
                    "ip_location": "\u5e7f\u4e1c",
                },
                ensure_ascii=False,
            ),
            "https://example.test/private-profile",
            NOW,
        ),
    )
    con.executemany(
        "INSERT INTO study_source_observations VALUES(?,?,?,?,?)", observations
    )
    con.executemany(
        "INSERT INTO evidence_items VALUES(?,?,?,?,?)",
        [
            (
                f"evidence-{index}",
                f"snapshot-{index:04d}",
                "raw-account-000",
                f"脱敏研究内容 {index}",
                NOW,
            )
            for index in range(949, 954)
        ],
    )

    candidate_rows = []
    for index in range(421):
        if index == 0:
            status = "accepted"
            reason = "qualified"
            persona_id = "persona-1"
        elif index <= 333:
            status = "ambiguous"
            reason = "insufficient_self_evidence"
            persona_id = None
        else:
            status = "rejected"
            reason = "hard_constraint_failed"
            persona_id = None
        candidate_rows.append(
            (
                f"candidate-{index:03d}",
                RUN_ID,
                f"raw-account-{index:03d}",
                status,
                reason,
                persona_id,
            )
        )
    con.executemany(
        "INSERT INTO study_candidates VALUES(?,?,?,?,?,?)", candidate_rows
    )
    con.execute(
        "INSERT INTO study_panel_snapshots VALUES(?,?,?,?,?)",
        ("panel-1", RUN_ID, 200, 1, NOW),
    )
    con.execute(
        "INSERT INTO persona_responses VALUES(?,?,?,?)",
        ("response-1", RUN_ID, "success", NOW),
    )
    con.executemany(
        "INSERT INTO findings VALUES(?,?,?)",
        [("finding-1", RUN_ID, NOW), ("finding-2", RUN_ID, NOW)],
    )
    con.executemany(
        "INSERT INTO finding_links VALUES(?,?,?)",
        [
            ("link-1", "finding-1", "evidence-1"),
            ("link-2", "finding-1", "evidence-2"),
            ("link-3", "finding-2", "evidence-3"),
            ("link-4", "finding-2", "evidence-4"),
        ],
    )
    return con


class PublicProgressContractTests(unittest.TestCase):
    def test_infrastructure_action_required_codes_are_projected_as_service_recovery(self):
        for internal_code in (
            "provider_authorization_required",
            "provider_payment_required",
            "hard_budget_required",
            "planner_output_invalid",
        ):
            with self.subTest(internal_code=internal_code):
                con = _build_case_connection()
                con.execute(
                    "ALTER TABLE study_runs ADD COLUMN action_required_code TEXT"
                )
                con.execute(
                    "ALTER TABLE study_steps ADD COLUMN available_at TEXT"
                )
                con.execute(
                    "UPDATE study_runs SET status='collecting',"
                    "current_step='collecting',action_required_code=? "
                    "WHERE id=?",
                    (internal_code, RUN_ID),
                )
                con.execute(
                    "UPDATE study_steps SET status='retry_wait',"
                    "available_at=NULL WHERE study_run_id=? "
                    "AND step_name='collecting'",
                    (RUN_ID,),
                )
                snapshot = project_public_progress(
                    con,
                    RUN_ID,
                    NOW,
                    runtime_target_size=10,
                )

                self.assertEqual(
                    snapshot["operational_state"], "action_required"
                )
                self.assertEqual(
                    snapshot["action_required_code"],
                    "service_recovery_required",
                )
                self.assertIsNone(snapshot["next_retry_at"])
                con.close()

    def test_public_progress_projects_eight_business_steps(self):
        con = _build_case_connection()
        snapshot = project_public_progress(
            con,
            RUN_ID,
            NOW,
            runtime_target_size=10,
        )

        self.assertEqual(
            [step["id"] for step in snapshot["steps"]],
            list(PUBLIC_STEP_IDS),
        )
        self.assertEqual(
            snapshot["sample"],
            {
                "product_target": 200,
                "run_target": 10,
                "actual": 1,
                "target_met": False,
            },
        )
        self.assertEqual(snapshot["steps"][4]["status"], "limited")
        self.assertEqual(snapshot["steps"][5]["status"], "limited")
        self.assertEqual(snapshot["steps"][7]["status"], "limited")
        self.assertEqual(snapshot["steps"][2]["status"], "limited")
        self.assertEqual(
            snapshot["steps"][2]["reason_code"],
            "collection_limit_reached",
        )
        self.assertEqual(snapshot["operational_state"], "complete")
        self.assertIsNone(snapshot["next_retry_at"])
        self.assertIsNone(snapshot["action_required_code"])

        metrics = snapshot["metrics"]
        self.assertEqual(
            metrics,
            {
                "content_count": 12,
                "comment_page_count": 21,
                "provisional_persona_count": 1,
                "panel_actual": 1,
            },
        )
        self.assertEqual(
            snapshot["coverage"],
            {
                "image_posts_only": True,
                "comment_sort": "like_count",
                "independent_reply_pagination": False,
            },
        )

    def test_search_summaries_do_not_inflate_public_content_count(self):
        con = _build_case_connection()
        row = con.execute(
            "SELECT checkpoint_json FROM study_steps "
            "WHERE study_run_id=? AND step_name='collecting'",
            (RUN_ID,),
        ).fetchone()
        checkpoint = json.loads(row["checkpoint_json"])
        checkpoint["collection_checkpoint"].update(
            {
                "schema_version": 4,
                "processed_post_count": 1,
                "comment_page_count": 1,
            }
        )
        con.execute(
            "UPDATE study_steps SET checkpoint_json=? "
            "WHERE study_run_id=? AND step_name='collecting'",
            (json.dumps(checkpoint), RUN_ID),
        )
        con.commit()

        snapshot = project_public_progress(
            con,
            RUN_ID,
            NOW,
            runtime_target_size=200,
        )

        self.assertEqual(snapshot["metrics"]["content_count"], 1)
        self.assertEqual(
            snapshot["steps"][2]["metrics"]["content_count"], 1
        )

    def test_evidence_exhaustion_is_distinct_from_a_configured_limit(self):
        con = _build_case_connection()
        checkpoint = json.loads(
            con.execute(
                "SELECT checkpoint_json FROM study_steps "
                "WHERE study_run_id=? AND step_name='collecting'",
                (RUN_ID,),
            ).fetchone()["checkpoint_json"]
        )
        checkpoint["collection_checkpoint"]["stop_reason"] = (
            "evidence_exhausted"
        )
        con.execute(
            "UPDATE study_steps SET checkpoint_json=? "
            "WHERE study_run_id=? AND step_name='collecting'",
            (json.dumps(checkpoint), RUN_ID),
        )
        con.commit()

        snapshot = project_public_progress(
            con,
            RUN_ID,
            NOW,
            runtime_target_size=10,
        )

        self.assertEqual(
            snapshot["collection_stop_reason"],
            "available_evidence_exhausted",
        )
        self.assertEqual(
            snapshot["steps"][2]["reason_code"],
            "available_evidence_exhausted",
        )

    def test_model_budget_is_projected_as_a_collection_limit(self):
        con = _build_case_connection()
        checkpoint = json.loads(
            con.execute(
                "SELECT checkpoint_json FROM study_steps "
                "WHERE study_run_id=? AND step_name='collecting'",
                (RUN_ID,),
            ).fetchone()["checkpoint_json"]
        )
        checkpoint["collection_checkpoint"]["stop_reason"] = "model_budget"
        con.execute(
            "UPDATE study_steps SET checkpoint_json=? "
            "WHERE study_run_id=? AND step_name='collecting'",
            (json.dumps(checkpoint), RUN_ID),
        )
        con.commit()

        snapshot = project_public_progress(
            con,
            RUN_ID,
            NOW,
            runtime_target_size=10,
        )

        self.assertEqual(
            snapshot["collection_stop_reason"],
            "collection_limit_reached",
        )
        self.assertEqual(
            snapshot["steps"][2]["reason_code"],
            "collection_limit_reached",
        )

    def test_public_projection_is_canonical_and_never_exposes_internals(self):
        con = _build_case_connection()
        snapshot = project_public_progress(
            con,
            RUN_ID,
            NOW,
            runtime_target_size=10,
        )

        validated = validate_public_progress(snapshot)
        serialized = public_progress_json(validated)
        self.assertEqual(serialized, public_progress_json(snapshot))
        self.assertNotIn("raw-account-", serialized)
        self.assertNotIn("tikhub", serialized.lower())
        self.assertNotIn("deepseek", serialized.lower())
        self.assertNotIn("/api/", serialized.lower())
        self.assertNotIn("prompt", serialized.lower())
        for private_metric in (
            "direction_count",
            "candidate_count",
            "accepted_count",
            "ambiguous_count",
            "rejected_count",
            "source_call_count",
            "model_call_count",
        ):
            self.assertNotIn(private_metric, serialized)
        self.assertLessEqual(len(snapshot["recent_items"]), 5)
        self.assertTrue(
            all(
                set(item)
                == {
                    "stable_label",
                    "source_platform",
                    "source_type",
                    "excerpt",
                    "evidence_id",
                    "fetched_at",
                }
                for item in snapshot["recent_items"]
            )
        )
        self.assertEqual(snapshot["recent_items"][0]["stable_label"], "#A01")
        first_excerpt = snapshot["recent_items"][0]["excerpt"]
        self.assertNotIn("\u6d0b\u5b50", first_excerpt)
        self.assertNotIn("\u5e7f\u4e1c", first_excerpt)
        self.assertNotIn("test_signal", first_excerpt)
        self.assertNotIn("13800138000", first_excerpt)
        self.assertNotIn("person@example.test", first_excerpt)
        self.assertNotIn("https://example.test/private", first_excerpt)
        self.assertIn("2691", first_excerpt)

    def test_recent_item_uses_expression_identity_without_account_snapshot(self):
        con = _build_case_connection()
        try:
            con.execute(
                "DELETE FROM source_snapshots WHERE id='identity-snapshot'"
            )
            con.execute(
                "UPDATE source_snapshots SET structured_json=? "
                "WHERE id='snapshot-0953'",
                (
                    json.dumps(
                        {
                            "source_platform": "rednote",
                            "source_type": "comment",
                            "author_source_account_id": "raw-account-000",
                            "author_nickname": "\u6d0b\u5b50",
                            "ip_location": "\u5e7f\u4e1c",
                        },
                        ensure_ascii=False,
                    ),
                ),
            )

            snapshot = project_public_progress(
                con,
                RUN_ID,
                NOW,
                runtime_target_size=10,
            )

            first_excerpt = snapshot["recent_items"][0]["excerpt"]
            self.assertNotIn("\u6d0b\u5b50", first_excerpt)
            self.assertNotIn("\u5e7f\u4e1c", first_excerpt)
            self.assertIn("2691", first_excerpt)
        finally:
            con.close()

    def test_validation_rejects_unknown_status_and_private_fields(self):
        con = _build_case_connection()
        snapshot = project_public_progress(
            con,
            RUN_ID,
            NOW,
            runtime_target_size=10,
        )
        snapshot["steps"][0]["status"] = "almost_done"
        with self.assertRaises(ValueError):
            validate_public_progress(snapshot)

        snapshot = project_public_progress(
            con,
            RUN_ID,
            NOW,
            runtime_target_size=10,
        )
        snapshot["recent_items"][0]["source_account_id"] = "private"
        with self.assertRaises(ValueError):
            validate_public_progress(snapshot)

        snapshot = project_public_progress(
            con,
            RUN_ID,
            NOW,
            runtime_target_size=10,
        )
        snapshot["coverage"]["comment_sort"] = "secret_internal_sort"
        with self.assertRaises(ValueError):
            validate_public_progress(snapshot)

        snapshot = project_public_progress(
            con,
            RUN_ID,
            NOW,
            runtime_target_size=10,
        )
        snapshot["scheduler_audit"] = {"selected_direction": "private"}
        with self.assertRaises(ValueError):
            validate_public_progress(snapshot)

    def test_failed_run_uses_last_business_step_and_public_reason(self):
        con = _build_case_connection()
        con.execute(
            """
            UPDATE study_runs
            SET status='failed',current_step='failed',report_id=NULL,
                error_code='no_valid_persona'
            WHERE id=?
            """,
            (RUN_ID,),
        )
        con.execute(
            """
            UPDATE study_steps
            SET status='failed',error_code='no_valid_persona',
                updated_at='2026-07-27T02:22:31.792567Z'
            WHERE study_run_id=? AND step_name='screening'
            """,
            (RUN_ID,),
        )
        con.commit()

        snapshot = project_public_progress(
            con,
            RUN_ID,
            "2026-07-27T02:22:31.792567Z",
            runtime_target_size=10,
        )

        self.assertEqual(snapshot["mode"], "history")
        self.assertEqual(snapshot["current_step_id"], "verify_respondents")
        self.assertEqual(snapshot["steps"][4]["status"], "failed")
        self.assertEqual(
            snapshot["steps"][4]["reason_code"],
            "no_verified_respondents",
        )

    def test_zero_frozen_panel_does_not_fall_back_to_accepted_candidates(self):
        con = _build_case_connection()
        con.execute(
            """
            UPDATE study_runs
            SET status='failed',current_step='failed',report_id=NULL,
                error_code='no_valid_persona'
            WHERE id=?
            """,
            (RUN_ID,),
        )
        con.execute(
            """
            UPDATE study_steps
            SET checkpoint_json=?
            WHERE study_run_id=? AND step_name='screening'
            """,
            (json.dumps({"persona_count": 12}), RUN_ID),
        )
        con.execute(
            """
            UPDATE study_steps
            SET status='failed',checkpoint_json=?,error_code='no_valid_persona'
            WHERE study_run_id=? AND step_name='building_panel'
            """,
            (
                json.dumps({"actual_size": 0, "target_size": 200}),
                RUN_ID,
            ),
        )
        con.execute(
            """
            UPDATE study_panel_snapshots
            SET actual_size=0,target_size=200
            WHERE study_run_id=?
            """,
            (RUN_ID,),
        )
        con.commit()

        snapshot = project_public_progress(
            con,
            RUN_ID,
            NOW,
            runtime_target_size=200,
        )

        self.assertEqual(snapshot["metrics"]["panel_actual"], 0)
        self.assertEqual(snapshot["sample"]["actual"], 0)
        self.assertEqual(
            snapshot["steps"][5]["metrics"]["panel_actual"], 0
        )

    def test_panel_boundary_failures_are_projected_without_advancing_viewpoints(self):
        expected_reasons = {
            "required_persona_unavailable": "no_verified_respondents",
            "panel_configuration_mismatch": "research_step_failed",
        }
        for error_code, expected_reason in expected_reasons.items():
            with self.subTest(error_code=error_code):
                con = _build_case_connection()
                con.execute(
                    """
                    UPDATE study_runs
                    SET status='failed',current_step='failed',report_id=NULL,
                        error_code=?
                    WHERE id=?
                    """,
                    (error_code, RUN_ID),
                )
                con.execute(
                    """
                    UPDATE study_steps
                    SET status='failed',error_code=?,
                        updated_at='2026-07-27T02:22:31.792567Z'
                    WHERE study_run_id=? AND step_name='building_panel'
                    """,
                    (error_code, RUN_ID),
                )
                con.commit()

                snapshot = project_public_progress(
                    con,
                    RUN_ID,
                    "2026-07-27T02:22:31.792567Z",
                    runtime_target_size=10,
                )

                self.assertEqual(snapshot["current_step_id"], "build_panel")
                self.assertEqual(snapshot["steps"][5]["status"], "failed")
                self.assertEqual(
                    snapshot["steps"][5]["reason_code"],
                    expected_reason,
                )
                self.assertEqual(snapshot["steps"][6]["status"], "waiting")


class ProgressPersistenceTests(unittest.TestCase):
    def setUp(self):
        descriptor, self.path = tempfile.mkstemp(suffix=".db")
        os.close(descriptor)
        con = sqlite3.connect(self.path)
        try:
            con.execute(
                """
                CREATE TABLE app_users(
                  id INTEGER PRIMARY KEY,
                  email TEXT UNIQUE NOT NULL,
                  password_hash TEXT NOT NULL,
                  is_verified INTEGER NOT NULL DEFAULT 0,
                  created_at TEXT NOT NULL
                )
                """
            )
            con.execute(
                "INSERT INTO app_users VALUES(1,'progress@example.invalid','x',1,?)",
                (NOW,),
            )
            con.commit()
            apply_research_migrations(con)
        finally:
            con.close()
        self.repo = StudyRepository(self.path)
        self.plan = {
            "research_question": "脱敏研究问题",
            "config_version": "progress-test-v1",
        }
        draft = self.repo.create_draft(1, "脱敏研究问题", NOW)
        con = sqlite3.connect(self.path)
        try:
            con.execute(
                """
                UPDATE study_drafts
                SET status='plan_ready',plan_json=?,updated_at=?
                WHERE id=?
                """,
                (
                    json.dumps(
                        self.plan,
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                    NOW,
                    draft["id"],
                ),
            )
            con.commit()
        finally:
            con.close()
        self.draft_id = draft["id"]
        self.run = self.repo.confirm_draft(
            1,
            self.draft_id,
            self.plan,
            "progress-confirm-key",
            "integration",
            NOW,
            (),
            200,
            10,
        )

    def tearDown(self):
        gc.collect()
        for suffix in ("", "-wal", "-shm"):
            candidate = self.path + suffix
            if os.path.exists(candidate):
                os.remove(candidate)

    def test_confirmation_freezes_run_target_and_replays_idempotently(self):
        replayed = self.repo.confirm_draft(
            1,
            self.draft_id,
            self.plan,
            "progress-confirm-key",
            "integration",
            "2026-07-27T02:22:31.792567Z",
            (),
            200,
            10,
        )

        self.assertEqual(self.run["run_target_size"], 10)
        self.assertEqual(replayed["id"], self.run["id"])
        self.assertEqual(replayed["run_target_size"], 10)
        self.assertFalse(replayed["_created"])
        with self.assertRaises(IdempotencyConflict):
            self.repo.confirm_draft(
                1,
                self.draft_id,
                self.plan,
                "progress-confirm-key",
                "integration",
                "2026-07-27T02:22:31.792567Z",
                (),
                200,
                11,
            )

    def test_progress_revision_changes_only_when_public_facts_change(self):
        first = self.repo.refresh_progress_snapshot(
            self.run["id"],
            NOW,
            runtime_target_size=10,
        )
        unchanged = self.repo.refresh_progress_snapshot(
            self.run["id"],
            "2026-07-27T02:22:31.792567Z",
            runtime_target_size=10,
        )

        con = sqlite3.connect(self.path)
        try:
            con.execute(
                """
                INSERT INTO study_candidates(
                  id,study_run_id,source_platform,source_account_id,
                  account_snapshot_id,filter_status,filter_reason_code,
                  audit_json,ephemeral_body_json,accepted_persona_id,expires_at
                ) VALUES(?,?,?,?,NULL,'ambiguous',?,'{}',NULL,NULL,?)
                """,
                (
                    "candidate-progress-1",
                    self.run["id"],
                    "rednote",
                    "private-account-1",
                    "insufficient_self_evidence",
                    "2026-07-28T02:21:31.792567Z",
                ),
            )
            con.commit()
        finally:
            con.close()

        second = self.repo.refresh_progress_snapshot(
            self.run["id"],
            "2026-07-27T02:23:31.792567Z",
            runtime_target_size=10,
        )

        self.assertEqual(first["revision"], 1)
        self.assertEqual(unchanged["revision"], 1)
        self.assertEqual(unchanged["updated_at"], first["updated_at"])
        self.assertEqual(second["revision"], 1)
        self.assertEqual(second["updated_at"], first["updated_at"])
        self.assertNotIn("candidate_count", second["metrics"])
        self.assertEqual(
            self.repo.get_progress_snapshot(self.run["id"]),
            second,
        )

    def test_run_creation_claim_and_checkpoint_publish_live_revisions(self):
        created = self.repo.get_progress_snapshot(self.run["id"])
        self.assertIsNotNone(created)
        self.assertEqual(created["revision"], 1)

        claimed = self.repo.claim_next("worker-progress", NOW, 60)
        self.assertEqual(claimed["id"], self.run["id"])
        running = self.repo.get_progress_snapshot(self.run["id"])
        self.assertEqual(running["revision"], 2)
        self.assertEqual(running["steps"][2]["status"], "running")

        con = sqlite3.connect(self.path)
        try:
            con.execute(
                """
                INSERT INTO study_candidates(
                  id,study_run_id,source_platform,source_account_id,
                  account_snapshot_id,filter_status,filter_reason_code,
                  audit_json,ephemeral_body_json,accepted_persona_id,expires_at
                ) VALUES(?,?,?,?,NULL,'ambiguous',?,'{}',NULL,NULL,?)
                """,
                (
                    "candidate-live-progress",
                    self.run["id"],
                    "rednote",
                    "private-live-account",
                    "insufficient_self_evidence",
                    "2026-07-28T02:21:31.792567Z",
                ),
            )
            con.commit()
        finally:
            con.close()

        self.repo.save_step_checkpoint(
            self.run["id"],
            "collecting",
            {},
            "2026-07-27T02:21:32.792567Z",
        )
        checkpointed = self.repo.get_progress_snapshot(self.run["id"])
        self.assertEqual(checkpointed["revision"], 2)
        self.assertNotIn("candidate_count", checkpointed["metrics"])

    def test_old_run_uses_runtime_target_only_for_exact_config_version(self):
        con = sqlite3.connect(self.path)
        try:
            con.execute(
                "UPDATE study_runs SET run_target_size=NULL WHERE id=?",
                (self.run["id"],),
            )
            con.commit()
        finally:
            con.close()

        without_matching_version = self.repo.refresh_progress_snapshot(
            self.run["id"],
            NOW,
            runtime_target_size=10,
        )
        with_matching_version = self.repo.refresh_progress_snapshot(
            self.run["id"],
            "2026-07-27T02:22:31.792567Z",
            runtime_target_size=10,
            runtime_config_version=self.plan["config_version"],
        )

        self.assertEqual(without_matching_version["sample"]["run_target"], 200)
        self.assertEqual(with_matching_version["sample"]["run_target"], 10)
        self.assertEqual(with_matching_version["revision"], 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
