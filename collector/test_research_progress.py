import json
import sqlite3
import unittest

from research.progress import (
    PUBLIC_STEP_IDS,
    project_public_progress,
    public_progress_json,
    validate_public_progress,
)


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
                "stop_reason": "soft_budget",
                "observation_count": 1005,
                "persona_count": 1,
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
        "INSERT INTO source_snapshots VALUES(?,?,?,?,?,?,?)", snapshots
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

        metrics = snapshot["metrics"]
        self.assertEqual(metrics["direction_count"], 8)
        self.assertEqual(metrics["content_count"], 32)
        self.assertEqual(metrics["evidence_count"], 954)
        self.assertEqual(metrics["candidate_count"], 421)
        self.assertEqual(metrics["accepted_count"], 1)
        self.assertEqual(metrics["ambiguous_count"], 333)
        self.assertEqual(metrics["response_success_count"], 1)
        self.assertEqual(metrics["finding_count"], 2)
        self.assertEqual(metrics["finding_link_count"], 4)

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
