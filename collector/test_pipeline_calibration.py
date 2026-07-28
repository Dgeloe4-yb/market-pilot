import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import calibrate_realtime_pipeline as calibration_cli


try:
    from research import calibration
except (ImportError, ModuleNotFoundError):
    class _MissingCalibration:
        def __getattr__(self, name):
            raise AssertionError("research.calibration is not implemented")

    calibration = _MissingCalibration()


ROOT = Path(__file__).parent
CANDIDATE_PATH = ROOT / "config" / "realtime_pipeline.v2.json"


def candidate_payload(*, ephemeral_byte_budget=2_147_483_648):
    payload = json.loads(CANDIDATE_PATH.read_text(encoding="utf-8"))
    payload["retention"]["ephemeral_byte_budget"] = ephemeral_byte_budget
    return payload


def labels_payload(run_id="run-real-001"):
    quality_samples = []
    for index in range(30):
        quality_samples.append(
            {
                "sample_id": f"opaque-sample-{index:02d}",
                "persona_id": f"persona-{index:02d}",
                "persona_version_id": f"version-{index:02d}",
                "stratum": "high-activity" if index < 15 else "low-activity",
                "expression_score": 0.8,
                "identity_score": 0.8,
                "attribution_score": 0.8,
                "richness_score": 1.0 if index < 20 else 0.0,
                "is_valid": index < 20,
            }
        )
    return {
        "schema_version": 1,
        "run_id": run_id,
        "quality_samples": quality_samples,
        "viewpoint_coverage": [
            {"viewpoint_id": "opaque-v1", "share": 0.60, "minimum_response_rank": 2},
            {"viewpoint_id": "opaque-v2", "share": 0.21, "minimum_response_rank": 5},
            {"viewpoint_id": "opaque-v3", "share": 0.10, "minimum_response_rank": 3},
            {"viewpoint_id": "opaque-v4", "share": 0.09, "minimum_response_rank": 12},
        ],
    }


def metrics_payload(run_id="run-real-001"):
    return {
        "schema_version": 1,
        "run_id": run_id,
        "execution_mode": "integration",
        "status": "report_ready",
        "providers": {
            "tikhub": {
                "p95_latency_seconds": 30.0,
                "attempt_count": 20,
                "transient_error_count": 1,
                "auth_payment_error_count": 3,
                "successful_call_count": 9,
                "actual_call_units": 9,
                "concurrency_buckets": [
                    {"concurrency": 2, "throughput_per_second": 1.0, "rate_limited_429_count": 0},
                    {"concurrency": 4, "throughput_per_second": 2.0, "rate_limited_429_count": 0},
                    {"concurrency": 8, "throughput_per_second": 3.0, "rate_limited_429_count": 1},
                ],
            },
            "deepseek": {
                "p95_latency_seconds": 100.0,
                "attempt_count": 20,
                "transient_error_count": 2,
                "auth_payment_error_count": 2,
                "successful_call_count": 5,
                "actual_call_units": 20,
                "concurrency_buckets": [
                    {"concurrency": 1, "throughput_per_second": 0.5, "rate_limited_429_count": 0},
                    {"concurrency": 2, "throughput_per_second": 0.8, "rate_limited_429_count": 0},
                ],
            },
        },
        "funnel": {
            "image_posts_processed": 12,
            "comment_pages_processed": 21,
            "directions_used": 5,
            "candidate_count": 37,
            "usable_profile_count": 30,
            "provisional_panel_size": 30,
            "formal_panel_size": 30,
            "source_call_count": 20,
            "model_call_count": 20,
            "per_direction_roi": [
                {
                    "direction_id": "direction-1",
                    "usable_unique_personas": 8,
                    "provider_calls": 10,
                }
            ],
            "profile_batch_sizes": [8, 8, 8, 6],
            "profile_fallback_count": 1,
            "conditional_account_call_count": 0,
            "stop_reason": "post_cap",
            "local_target": 10,
            "local_target_met": True,
            "product_target": 200,
            "product_target_met": False,
        },
        "retention": {
            "candidate_daily_bytes": 200,
            "raw_response_daily_bytes": 150,
            "temporary_file_daily_bytes": 50,
        },
        "presentation": {"projection_page_bytes_at_25": 262_144},
    }


def sidecar_payload(run_id="run-real-001", *, temporary_bytes=50, page_bytes=262_144):
    return {
        "schema_version": 1,
        "run_id": run_id,
        "temporary_file_daily_bytes": temporary_bytes,
        "projection_page_bytes_at_25": page_bytes,
    }


def database_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def create_metrics_db(
    path,
    *,
    run_id="run-real-001",
    status="report_ready",
    mode="integration",
    config_version="realtime-pipeline-v2-candidate-2",
):
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE study_runs(
          id TEXT PRIMARY KEY,status TEXT NOT NULL,execution_mode TEXT NOT NULL,
          config_version TEXT NOT NULL,created_at TEXT NOT NULL,completed_at TEXT,report_id INTEGER
        );
        CREATE TABLE usage_ledger(
          study_run_id TEXT NOT NULL,provider_call_id TEXT NOT NULL,attempt_no INTEGER NOT NULL,
          provider TEXT NOT NULL,final_status TEXT NOT NULL,request_units INTEGER NOT NULL,
          input_tokens INTEGER NOT NULL,output_tokens INTEGER NOT NULL,
          started_at TEXT NOT NULL,completed_at TEXT,error_code TEXT
        );
        CREATE TABLE provider_calls(
          id TEXT PRIMARY KEY,study_run_id TEXT NOT NULL,response_ref_type TEXT,response_ref_id TEXT
        );
        CREATE TABLE provider_cache(cache_key TEXT PRIMARY KEY,byte_count INTEGER NOT NULL);
        CREATE TABLE study_candidates(study_run_id TEXT NOT NULL,ephemeral_body_json TEXT);
        CREATE TABLE user_reports(id INTEGER PRIMARY KEY,report_json TEXT NOT NULL);
        CREATE TABLE study_panel_snapshots(id TEXT PRIMARY KEY,study_run_id TEXT NOT NULL);
        CREATE TABLE study_panel_members(
          panel_snapshot_id TEXT NOT NULL,panel_member_id TEXT NOT NULL,
          persona_id TEXT NOT NULL,persona_version_id TEXT NOT NULL,persona_type TEXT NOT NULL
        );
        CREATE TABLE persona_responses(
          study_run_id TEXT NOT NULL,panel_snapshot_id TEXT NOT NULL,panel_member_id TEXT NOT NULL,
          persona_id TEXT NOT NULL,persona_version_id TEXT NOT NULL,persona_type TEXT NOT NULL,
          response_status TEXT NOT NULL
        );
        """
    )
    con.execute(
        "INSERT INTO study_runs VALUES(?,?,?,?,?,?,?)",
        (run_id, status, mode, config_version, "2026-07-24T00:00:00Z", "2026-07-24T00:01:40Z", 1),
    )
    rows = [
        (run_id, "pc-tikhub-1", 1, "tikhub", "succeeded", 2, 0, 0, "2026-07-24T00:00:00Z", "2026-07-24T00:00:30Z", None),
        (run_id, "pc-tikhub-2", 1, "tikhub", "succeeded", 3, 0, 0, "2026-07-24T00:00:31Z", "2026-07-24T00:01:01Z", None),
        (run_id, "pc-deepseek-1", 1, "deepseek", "succeeded", 0, 100, 50, "2026-07-24T00:01:02Z", "2026-07-24T00:01:22Z", None),
        (run_id, "pc-deepseek-2", 1, "deepseek", "technical_failure", 0, 0, 0, "2026-07-24T00:01:23Z", "2026-07-24T00:01:33Z", "timeout"),
    ]
    con.executemany("INSERT INTO usage_ledger VALUES(?,?,?,?,?,?,?,?,?,?,?)", rows)
    con.execute("INSERT INTO provider_calls VALUES(?,?,?,?)", ("call-1", run_id, "provider_cache", "cache-1"))
    con.execute("INSERT INTO provider_cache VALUES(?,?)", ("cache-1", 100))
    con.execute("INSERT INTO study_candidates VALUES(?,?)", (run_id, '{"opaque":true}'))
    con.execute("INSERT INTO user_reports VALUES(?,?)", (1, '{"report":"sanitized"}'))
    con.execute("INSERT INTO study_panel_snapshots VALUES(?,?)", ("panel-1", run_id))
    for index in range(30):
        member_id = f"member-{index:02d}"
        persona_id = f"persona-{index:02d}"
        version_id = f"version-{index:02d}"
        con.execute(
            "INSERT INTO study_panel_members VALUES(?,?,?,?,?)",
            ("panel-1", member_id, persona_id, version_id, "real"),
        )
        con.execute(
            "INSERT INTO persona_responses VALUES(?,?,?,?,?,?,?)",
            (run_id, "panel-1", member_id, persona_id, version_id, "real", "success"),
        )
    con.commit()
    con.close()


class CalibrationAlgorithmTests(unittest.TestCase):
    def test_deterministic_rules_cover_all_calibration_fields(self):
        result = calibration.calibrate(
            metrics_payload(),
            labels_payload(),
            candidate_payload(ephemeral_byte_budget=2_000),
            generated_at="2026-07-24T02:03:04Z",
        )
        self.assertEqual(result["calibration_status"], "calibrated")
        self.assertEqual(result["calibrated_from_run_id"], "run-real-001")
        self.assertEqual(result["rednote"]["timeout_seconds"], 60)
        self.assertEqual(result["model"]["timeout_seconds"], 180)
        self.assertEqual(result["rednote"]["max_retries"], 2)
        self.assertEqual(result["model"]["max_retries"], 3)
        self.assertEqual(result["rednote"]["max_concurrency"], 4)
        self.assertEqual(result["model"]["max_concurrency"], 2)
        self.assertEqual(result["budget"]["soft_provider_calls"], 10)
        self.assertEqual(result["budget"]["hard_provider_calls"], 14)
        self.assertEqual(result["budget"]["soft_model_calls"], 22)
        self.assertEqual(result["budget"]["hard_model_calls"], 27)
        self.assertEqual(result["quality"]["richness_weight"], 0.05)
        self.assertAlmostEqual(result["quality"]["minimum_score"], 0.73)
        self.assertEqual(result["retention"]["candidate_days"], 7)
        self.assertEqual(result["retention"]["raw_response_days"], 1)
        self.assertEqual(result["retention"]["temporary_file_days"], 1)
        self.assertEqual(result["presentation"]["representative_response_count"], 5)
        self.assertEqual(result["presentation"]["response_page_size"], 25)
        self.assertRegex(result["metrics_sha256"], r"^[0-9a-f]{64}$")
        self.assertRegex(result["labels_sha256"], r"^[0-9a-f]{64}$")

    def test_timeout_retry_retention_and_page_boundaries(self):
        metrics = metrics_payload()
        metrics["providers"]["tikhub"].update(p95_latency_seconds=14.9, transient_error_count=1, attempt_count=20)
        metrics["providers"]["deepseek"].update(p95_latency_seconds=200, transient_error_count=1, attempt_count=19)
        metrics["retention"] = {
            "candidate_daily_bytes": 200,
            "raw_response_daily_bytes": 200,
            "temporary_file_daily_bytes": 100,
        }
        metrics["presentation"]["projection_page_bytes_at_25"] = 262_145
        result = calibration.calibrate(
            metrics,
            labels_payload(),
            candidate_payload(ephemeral_byte_budget=500),
            generated_at="2026-07-24T02:03:04.123456Z",
        )
        self.assertEqual(result["rednote"]["timeout_seconds"], 30)
        self.assertEqual(result["model"]["timeout_seconds"], 180)
        self.assertEqual(result["rednote"]["max_retries"], 2)
        self.assertEqual(result["model"]["max_retries"], 3)
        self.assertEqual(result["retention"]["candidate_days"], 1)
        self.assertEqual(result["presentation"]["response_page_size"], 20)

    def test_retention_uses_minimum_footprint_then_maximum_candidate_days(self):
        metrics = metrics_payload()
        metrics["retention"] = {
            "candidate_daily_bytes": 100,
            "raw_response_daily_bytes": 100,
            "temporary_file_daily_bytes": 100,
        }
        result = calibration.calibrate(
            metrics,
            labels_payload(),
            candidate_payload(ephemeral_byte_budget=900),
            generated_at="2026-07-24T02:03:04Z",
        )
        self.assertEqual(result["retention"]["candidate_days"], 7)
        self.assertEqual(result["retention"]["raw_response_days"], 1)
        self.assertEqual(result["retention"]["temporary_file_days"], 1)
        self.assertEqual(100 * 7 + 100 + 100, 900)

        with self.assertRaisesRegex(calibration.CalibrationError, "footprint"):
            calibration.calibrate(
                {**metrics, "retention": {
                    "candidate_daily_bytes": 200,
                    "raw_response_daily_bytes": 200,
                    "temporary_file_daily_bytes": 200,
                }},
                labels_payload(),
                candidate_payload(ephemeral_byte_budget=100),
                generated_at="2026-07-24T02:03:04Z",
            )

    def test_repeat_input_and_injected_time_produce_identical_output(self):
        args = (metrics_payload(), labels_payload(), candidate_payload())
        first = calibration.calibrate(*args, generated_at="2026-07-24T02:03:04Z")
        second = calibration.calibrate(*args, generated_at="2026-07-24T02:03:04Z")
        self.assertEqual(first, second)

    def test_no_eligible_concurrency_bucket_fails(self):
        metrics = metrics_payload()
        for bucket in metrics["providers"]["tikhub"]["concurrency_buckets"]:
            bucket["rate_limited_429_count"] = 1
        with self.assertRaisesRegex(calibration.CalibrationError, "concurrency"):
            calibration.calibrate(metrics, labels_payload(), candidate_payload(), generated_at="2026-07-24T02:03:04Z")

    def test_quality_without_95_percent_precision_fails(self):
        labels = labels_payload()
        for index in (28, 29):
            labels["quality_samples"][index].update(
                expression_score=1.0,
                identity_score=1.0,
                attribution_score=1.0,
                richness_score=1.0,
            )
        with self.assertRaisesRegex(calibration.CalibrationError, "precision"):
            calibration.calibrate(metrics_payload(), labels, candidate_payload(), generated_at="2026-07-24T02:03:04Z")

    def test_labels_are_strict_and_never_copied_to_output(self):
        labels = labels_payload()
        labels["quality_samples"][0]["real_content"] = "must-not-pass-schema"
        with self.assertRaisesRegex(calibration.CalibrationError, "labels"):
            calibration.calibrate(metrics_payload(), labels, candidate_payload(), generated_at="2026-07-24T02:03:04Z")
        clean = labels_payload()
        output = calibration.calibrate(metrics_payload(), clean, candidate_payload(), generated_at="2026-07-24T02:03:04Z")
        serialized = json.dumps(output, ensure_ascii=False)
        self.assertNotIn("opaque-sample-00", serialized)
        self.assertNotIn("opaque-v1", serialized)

    def test_quality_review_requires_exactly_thirty_unique_stratified_personas(self):
        labels = labels_payload()
        labels["quality_samples"] = labels["quality_samples"][:3]
        with self.assertRaisesRegex(calibration.CalibrationError, "30"):
            calibration.calibrate(metrics_payload(), labels, candidate_payload(), generated_at="2026-07-24T02:03:04Z")

        labels = labels_payload()
        for sample in labels["quality_samples"]:
            sample["stratum"] = "one-layer"
        with self.assertRaisesRegex(calibration.CalibrationError, "strata"):
            calibration.calibrate(metrics_payload(), labels, candidate_payload(), generated_at="2026-07-24T02:03:04Z")

        labels = labels_payload()
        labels["quality_samples"][1]["persona_version_id"] = labels["quality_samples"][0]["persona_version_id"]
        with self.assertRaisesRegex(calibration.CalibrationError, "persona_version"):
            calibration.calibrate(metrics_payload(), labels, candidate_payload(), generated_at="2026-07-24T02:03:04Z")

    def test_metric_counts_and_viewpoint_shares_must_be_consistent(self):
        metrics = metrics_payload()
        metrics["providers"]["tikhub"].update(
            attempt_count=20,
            successful_call_count=20,
            transient_error_count=1,
            auth_payment_error_count=0,
        )
        with self.assertRaisesRegex(calibration.CalibrationError, "counts"):
            calibration.calibrate(metrics, labels_payload(), candidate_payload(), generated_at="2026-07-24T02:03:04Z")

        labels = labels_payload()
        labels["viewpoint_coverage"][0]["share"] = 0.50
        with self.assertRaisesRegex(calibration.CalibrationError, "shares"):
            calibration.calibrate(metrics_payload(), labels, candidate_payload(), generated_at="2026-07-24T02:03:04Z")

    def test_representative_coverage_beyond_twelve_fails(self):
        labels = labels_payload()
        labels["viewpoint_coverage"][0]["minimum_response_rank"] = 13
        with self.assertRaisesRegex(calibration.CalibrationError, "representative"):
            calibration.calibrate(metrics_payload(), labels, candidate_payload(), generated_at="2026-07-24T02:03:04Z")


class CalibrationCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db_path = self.root / "metrics.db"
        self.labels_path = self.root / "labels.json"
        self.sidecar_path = self.root / "calibration-metrics.json"
        self.out_path = self.root / "calibrated.json"
        create_metrics_db(self.db_path)
        self.labels_path.write_text(json.dumps(labels_payload()), encoding="utf-8")
        self.sidecar_path.write_text(json.dumps(sidecar_payload()), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *, db_path=None, labels_path=None, out_path=None):
        env = os.environ.copy()
        env["APP_DB"] = str(db_path or self.db_path)
        return subprocess.run(
            [
                sys.executable,
                "calibrate_realtime_pipeline.py",
                "--run-id",
                "run-real-001",
                "--labels",
                str(labels_path or self.labels_path),
                "--out",
                str(out_path or self.out_path),
            ],
            cwd=ROOT,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )

    def load_metrics(self, db_path=None, sidecar=None):
        return calibration.load_run_metrics(
            db_path or self.db_path,
            "run-real-001",
            candidate_payload(),
            sidecar or sidecar_payload(),
        )

    def test_observed_concurrency_buckets_come_from_terminal_attempt_intervals(self):
        sequential = self.load_metrics()
        self.assertEqual(
            [bucket["concurrency"] for bucket in sequential["providers"]["tikhub"]["concurrency_buckets"]],
            [1],
        )

    def test_named_run_metrics_include_read_only_funnel_limits(self):
        before = database_hash(self.db_path)

        metrics = self.load_metrics()

        self.assertEqual(database_hash(self.db_path), before)
        self.assertEqual(
            metrics["funnel"],
            {
                "image_posts_processed": 0,
                "comment_pages_processed": 0,
                "directions_used": 0,
                "candidate_count": 1,
                "usable_profile_count": 0,
                "provisional_panel_size": 0,
                "formal_panel_size": 30,
                "source_call_count": 2,
                "model_call_count": 2,
                "per_direction_roi": [],
                "profile_batch_sizes": [],
                "profile_fallback_count": 0,
                "conditional_account_call_count": 0,
                "stop_reason": None,
                "local_target": 200,
                "local_target_met": False,
                "product_target": 200,
                "product_target_met": False,
            },
        )

        con = sqlite3.connect(self.db_path)
        con.execute(
            "UPDATE usage_ledger SET started_at='2026-07-24T00:00:10Z',completed_at='2026-07-24T00:00:40Z' "
            "WHERE provider_call_id='pc-tikhub-2'"
        )
        con.commit()
        con.close()
        overlapping = self.load_metrics()
        self.assertEqual(
            [bucket["concurrency"] for bucket in overlapping["providers"]["tikhub"]["concurrency_buckets"]],
            [2],
        )
        self.assertAlmostEqual(
            overlapping["providers"]["tikhub"]["concurrency_buckets"][0]["throughput_per_second"],
            2 / 40,
        )

    def test_zero_latency_terminal_rows_are_classified_without_being_dropped(self):
        con = sqlite3.connect(self.db_path)
        con.execute("UPDATE usage_ledger SET completed_at=started_at")
        con.commit()
        con.close()
        metrics = self.load_metrics()
        self.assertEqual(metrics["providers"]["tikhub"]["p95_latency_seconds"], 0)
        self.assertEqual(metrics["providers"]["deepseek"]["p95_latency_seconds"], 0)
        result = calibration.calibrate(
            metrics, labels_payload(), candidate_payload(), generated_at="2026-07-24T02:03:04Z"
        )
        self.assertEqual(result["rednote"]["timeout_seconds"], 30)
        self.assertEqual(result["model"]["timeout_seconds"], 30)

    def test_ledger_attempt_sequences_and_nonretryable_closure_are_fail_closed(self):
        invalid_cases = (
            ("auth-retried", "authentication_failed", "tikhub", 2),
            ("payment-retried", "payment_or_quota_exhausted", "tikhub", 2),
            ("provider-switch", "timeout", "deepseek", 2),
            ("attempt-gap", "timeout", "tikhub", 3),
        )
        for name, first_error, next_provider, next_attempt in invalid_cases:
            db_path = self.root / f"ledger-sequence-{name}.db"
            create_metrics_db(db_path)
            con = sqlite3.connect(db_path)
            con.execute(
                "UPDATE usage_ledger SET final_status='technical_failure',error_code=? "
                "WHERE provider_call_id='pc-tikhub-1' AND attempt_no=1",
                (first_error,),
            )
            con.execute(
                "INSERT INTO usage_ledger VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                ("run-real-001", "pc-tikhub-1", next_attempt, next_provider, "succeeded", 1, 0, 0,
                 "2026-07-24T00:01:34Z", "2026-07-24T00:01:35Z", None),
            )
            con.commit()
            con.close()
            with self.assertRaisesRegex(calibration.CalibrationError, "provider|attempt|non-retryable"):
                self.load_metrics(db_path=db_path)

        allowed_path = self.root / "ledger-sequence-transient.db"
        create_metrics_db(allowed_path)
        con = sqlite3.connect(allowed_path)
        con.execute(
            "UPDATE usage_ledger SET final_status='technical_failure',error_code='timeout' "
            "WHERE provider_call_id='pc-tikhub-1' AND attempt_no=1"
        )
        con.execute(
            "INSERT INTO usage_ledger VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("run-real-001", "pc-tikhub-1", 2, "tikhub", "succeeded", 1, 0, 0,
             "2026-07-24T00:01:34Z", "2026-07-24T00:01:35Z", None),
        )
        con.commit()
        con.close()
        metrics = self.load_metrics(db_path=allowed_path)
        self.assertEqual(metrics["providers"]["tikhub"]["attempt_count"], 3)

    def test_ledger_rejects_attempt_after_success(self):
        db_path = self.root / "ledger-attempt-after-success.db"
        create_metrics_db(db_path)
        con = sqlite3.connect(db_path)
        con.execute(
            "INSERT INTO usage_ledger VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("run-real-001", "pc-tikhub-1", 2, "tikhub", "succeeded", 1, 0, 0,
             "2026-07-24T00:00:30Z", "2026-07-24T00:00:40Z", None),
        )
        con.commit()
        con.close()

        with self.assertRaisesRegex(calibration.CalibrationError, "succeeded|success"):
            self.load_metrics(db_path=db_path)

    def test_ledger_rejects_overlapping_transient_retry(self):
        db_path = self.root / "ledger-overlapping-retry.db"
        create_metrics_db(db_path)
        con = sqlite3.connect(db_path)
        con.execute(
            "UPDATE usage_ledger SET final_status='technical_failure',error_code='timeout' "
            "WHERE provider_call_id='pc-tikhub-1' AND attempt_no=1"
        )
        con.execute(
            "INSERT INTO usage_ledger VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("run-real-001", "pc-tikhub-1", 2, "tikhub", "succeeded", 1, 0, 0,
             "2026-07-24T00:00:10Z", "2026-07-24T00:00:20Z", None),
        )
        con.commit()
        con.close()

        with self.assertRaisesRegex(calibration.CalibrationError, "overlap|completed|start"):
            self.load_metrics(db_path=db_path)

    def test_ledger_allows_transient_retry_at_previous_completion(self):
        db_path = self.root / "ledger-adjacent-retry.db"
        create_metrics_db(db_path)
        con = sqlite3.connect(db_path)
        con.execute(
            "UPDATE usage_ledger SET final_status='technical_failure',error_code='timeout' "
            "WHERE provider_call_id='pc-tikhub-1' AND attempt_no=1"
        )
        con.execute(
            "INSERT INTO usage_ledger VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("run-real-001", "pc-tikhub-1", 2, "tikhub", "succeeded", 1, 0, 0,
             "2026-07-24T00:00:30Z", "2026-07-24T00:00:40Z", None),
        )
        con.commit()
        con.close()

        metrics = self.load_metrics(db_path=db_path)
        self.assertEqual(metrics["providers"]["tikhub"]["attempt_count"], 3)

    def test_zero_duration_points_participate_in_half_open_concurrency(self):
        db_path = self.root / "zero-point-overlap.db"
        create_metrics_db(db_path)
        con = sqlite3.connect(db_path)
        con.execute(
            "UPDATE usage_ledger SET started_at='2026-07-24T00:00:00Z',completed_at='2026-07-24T00:00:30Z' "
            "WHERE provider_call_id='pc-tikhub-1'"
        )
        con.execute(
            "UPDATE usage_ledger SET final_status='technical_failure',error_code='rate_limited',"
            "started_at='2026-07-24T00:00:10Z',completed_at='2026-07-24T00:00:10Z' "
            "WHERE provider_call_id='pc-tikhub-2'"
        )
        con.commit()
        con.close()
        buckets = self.load_metrics(db_path=db_path)["providers"]["tikhub"]["concurrency_buckets"]
        self.assertEqual(
            [(item["concurrency"], item["rate_limited_429_count"]) for item in buckets],
            [(2, 1)],
        )

        endpoint_path = self.root / "zero-point-endpoint.db"
        create_metrics_db(endpoint_path)
        con = sqlite3.connect(endpoint_path)
        con.execute(
            "UPDATE usage_ledger SET started_at='2026-07-24T00:00:00Z',completed_at='2026-07-24T00:00:30Z' "
            "WHERE provider_call_id='pc-tikhub-1'"
        )
        con.execute(
            "UPDATE usage_ledger SET final_status='technical_failure',error_code='rate_limited',"
            "started_at='2026-07-24T00:00:30Z',completed_at='2026-07-24T00:00:30Z' "
            "WHERE provider_call_id='pc-tikhub-2'"
        )
        con.commit()
        con.close()
        endpoint_buckets = self.load_metrics(db_path=endpoint_path)["providers"]["tikhub"]["concurrency_buckets"]
        self.assertEqual(
            [(item["concurrency"], item["rate_limited_429_count"]) for item in endpoint_buckets],
            [(1, 1)],
        )

        simultaneous_path = self.root / "zero-point-simultaneous.db"
        create_metrics_db(simultaneous_path)
        con = sqlite3.connect(simultaneous_path)
        con.execute(
            "UPDATE usage_ledger SET started_at='2026-07-24T00:00:00Z',completed_at='2026-07-24T00:00:30Z' "
            "WHERE provider_call_id='pc-tikhub-1'"
        )
        con.execute(
            "UPDATE usage_ledger SET final_status='technical_failure',error_code='rate_limited',"
            "started_at='2026-07-24T00:00:10Z',completed_at='2026-07-24T00:00:10Z' "
            "WHERE provider_call_id='pc-tikhub-2'"
        )
        con.execute(
            "INSERT INTO usage_ledger VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("run-real-001", "pc-tikhub-3", 1, "tikhub", "technical_failure", 1, 0, 0,
             "2026-07-24T00:00:10Z", "2026-07-24T00:00:10Z", "timeout"),
        )
        con.commit()
        con.close()
        simultaneous_buckets = self.load_metrics(db_path=simultaneous_path)["providers"]["tikhub"]["concurrency_buckets"]
        self.assertEqual(
            [(item["concurrency"], item["rate_limited_429_count"]) for item in simultaneous_buckets],
            [(3, 1)],
        )

    def test_429_is_assigned_to_actual_bucket_and_excluded(self):
        con = sqlite3.connect(self.db_path)
        con.execute(
            "UPDATE usage_ledger SET started_at='2026-07-24T00:00:00Z',completed_at='2026-07-24T00:00:10Z' "
            "WHERE provider_call_id='pc-tikhub-1'"
        )
        con.execute(
            "UPDATE usage_ledger SET started_at='2026-07-24T00:00:20Z',completed_at='2026-07-24T00:00:40Z' "
            "WHERE provider_call_id='pc-tikhub-2'"
        )
        con.execute(
            "INSERT INTO usage_ledger VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("run-real-001", "pc-tikhub-3", 1, "tikhub", "technical_failure", 1, 0, 0,
             "2026-07-24T00:00:20Z", "2026-07-24T00:00:40Z", "rate_limited"),
        )
        con.commit()
        con.close()
        metrics = self.load_metrics()
        buckets = metrics["providers"]["tikhub"]["concurrency_buckets"]
        self.assertEqual([(item["concurrency"], item["rate_limited_429_count"]) for item in buckets], [(1, 0), (2, 1)])
        result = calibration.calibrate(
            metrics,
            labels_payload(),
            candidate_payload(),
            generated_at="2026-07-24T02:03:04Z",
        )
        self.assertEqual(result["rednote"]["max_concurrency"], 1)

        con = sqlite3.connect(self.db_path)
        con.execute(
            "UPDATE usage_ledger SET final_status='technical_failure',error_code='rate_limited' "
            "WHERE provider_call_id='pc-tikhub-1'"
        )
        con.commit()
        con.close()
        with self.assertRaisesRegex(calibration.CalibrationError, "concurrency"):
            calibration.calibrate(
                self.load_metrics(), labels_payload(), candidate_payload(), generated_at="2026-07-24T02:03:04Z"
            )

    def test_budget_actuals_match_repository_ledger_accounting(self):
        con = sqlite3.connect(self.db_path)
        con.execute(
            "UPDATE usage_ledger SET final_status='technical_failure',error_code='timeout' "
            "WHERE provider_call_id='pc-tikhub-1' AND attempt_no=1"
        )
        con.execute(
            "INSERT INTO usage_ledger VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("run-real-001", "pc-tikhub-1", 2, "tikhub", "succeeded", 4, 0, 0,
             "2026-07-24T00:01:34Z", "2026-07-24T00:01:35Z", None),
        )
        con.commit()
        con.close()
        metrics = self.load_metrics()
        self.assertEqual(metrics["providers"]["tikhub"]["actual_call_units"], 9)
        self.assertEqual(metrics["providers"]["deepseek"]["actual_call_units"], 2)
        result = calibration.calibrate(
            metrics, labels_payload(), candidate_payload(), generated_at="2026-07-24T02:03:04Z"
        )
        self.assertEqual(result["budget"]["soft_provider_calls"], 10)
        self.assertEqual(result["budget"]["hard_provider_calls"], 14)
        self.assertEqual(result["budget"]["soft_model_calls"], 3)
        self.assertEqual(result["budget"]["hard_model_calls"], 7)
        self.assertGreaterEqual(result["budget"]["hard_provider_calls"], 9)
        self.assertGreaterEqual(result["budget"]["hard_model_calls"], 2)

    def test_cli_reads_database_without_mutation_and_atomically_writes_loadable_config(self):
        before = database_hash(self.db_path)
        completed = self.run_cli()
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(database_hash(self.db_path), before)
        from research.config import PipelineConfig

        loaded = PipelineConfig.load(str(self.out_path))
        self.assertEqual(loaded.calibration_status, "calibrated")
        self.assertEqual(loaded.calibrated_from_run_id, "run-real-001")
        self.assertEqual(
            loaded.labels_sha256,
            hashlib.sha256(self.labels_path.read_bytes()).hexdigest(),
        )
        self.assertNotIn("opaque-sample-00", self.out_path.read_text(encoding="utf-8"))

    def test_missing_labels_fails_without_output(self):
        completed = self.run_cli(labels_path=self.root / "missing-labels.json")
        self.assertNotEqual(completed.returncode, 0)
        self.assertFalse(self.out_path.exists())

    def test_machine_metrics_sidecar_is_strict_required_and_run_bound(self):
        self.sidecar_path.unlink()
        completed = self.run_cli()
        self.assertNotEqual(completed.returncode, 0)
        self.assertFalse(self.out_path.exists())

        for name, payload in (
            ("wrong-run", sidecar_payload("other-run")),
            ("extra-key", {**sidecar_payload(), "content": "forbidden"}),
        ):
            self.sidecar_path.write_text(json.dumps(payload), encoding="utf-8")
            out_path = self.root / f"{name}.json"
            completed = self.run_cli(out_path=out_path)
            self.assertNotEqual(completed.returncode, 0)
            self.assertFalse(out_path.exists())

    def test_sidecar_not_report_size_controls_page_size(self):
        con = sqlite3.connect(self.db_path)
        con.execute("UPDATE user_reports SET report_json=?", (json.dumps({"large": "x" * 400_000}),))
        con.commit()
        con.close()
        self.sidecar_path.write_text(json.dumps(sidecar_payload(page_bytes=100)), encoding="utf-8")
        completed = self.run_cli()
        self.assertEqual(completed.returncode, 0, completed.stderr)
        payload = json.loads(self.out_path.read_text(encoding="utf-8"))
        self.assertEqual(payload["presentation"]["response_page_size"], 25)

        self.sidecar_path.write_text(json.dumps(sidecar_payload(page_bytes=262_145)), encoding="utf-8")
        completed = self.run_cli()
        self.assertEqual(completed.returncode, 0, completed.stderr)
        payload = json.loads(self.out_path.read_text(encoding="utf-8"))
        self.assertEqual(payload["presentation"]["response_page_size"], 20)

    def test_nonterminal_and_fixture_runs_are_rejected(self):
        for name, status, mode in (
            ("nonterminal", "answering", "integration"),
            ("fixture", "report_ready", "fixture"),
        ):
            db_path = self.root / f"{name}.db"
            out_path = self.root / f"{name}.json"
            create_metrics_db(db_path, status=status, mode=mode)
            completed = self.run_cli(db_path=db_path, out_path=out_path)
            self.assertNotEqual(completed.returncode, 0)
            self.assertFalse(out_path.exists())

    def test_run_from_a_different_candidate_config_is_rejected(self):
        db_path = self.root / "config-mismatch.db"
        out_path = self.root / "config-mismatch.json"
        create_metrics_db(db_path, config_version="realtime-pipeline-v1-candidate-older")
        completed = self.run_cli(db_path=db_path, out_path=out_path)
        self.assertNotEqual(completed.returncode, 0)
        self.assertFalse(out_path.exists())

    def test_labels_must_match_real_successful_frozen_panel_members(self):
        cases = []
        labels = labels_payload()
        labels["quality_samples"][0]["persona_version_id"] = "version-other"
        cases.append(("version", labels, None))
        labels = labels_payload()
        labels["quality_samples"][0]["persona_id"] = "persona-other-run"
        cases.append(("cross-run", labels, None))
        cases.append(("technical", labels_payload(), "technical_failure"))
        for name, labels, response_status in cases:
            labels_path = self.root / f"labels-{name}.json"
            labels_path.write_text(json.dumps(labels), encoding="utf-8")
            sidecar = labels_path.parent / "calibration-metrics.json"
            sidecar.write_text(json.dumps(sidecar_payload()), encoding="utf-8")
            if response_status:
                con = sqlite3.connect(self.db_path)
                con.execute(
                    "UPDATE persona_responses SET response_status=? WHERE persona_version_id='version-00'",
                    (response_status,),
                )
                con.commit()
                con.close()
            out_path = self.root / f"labels-{name}-out.json"
            completed = self.run_cli(labels_path=labels_path, out_path=out_path)
            self.assertNotEqual(completed.returncode, 0)
            self.assertFalse(out_path.exists())
            if response_status:
                con = sqlite3.connect(self.db_path)
                con.execute("UPDATE persona_responses SET response_status='success'")
                con.commit()
                con.close()

    def test_malformed_terminal_ledger_rows_fail_closed_without_traceback(self):
        cases = (
            ("provider", "UPDATE usage_ledger SET provider='other' WHERE rowid=1"),
            ("attempt", "UPDATE usage_ledger SET attempt_no=0 WHERE rowid=1"),
            ("reserved", "UPDATE usage_ledger SET final_status='reserved' WHERE rowid=1"),
            ("unknown-error", "UPDATE usage_ledger SET final_status='technical_failure',error_code='secret-provider-error' WHERE rowid=1"),
            ("success-error", "UPDATE usage_ledger SET error_code='timeout' WHERE rowid=1"),
            ("missing-completed", "UPDATE usage_ledger SET completed_at=NULL WHERE rowid=1"),
            ("negative-latency", "UPDATE usage_ledger SET completed_at='2026-07-23T23:59:59Z' WHERE rowid=1"),
            ("negative-units", "UPDATE usage_ledger SET request_units=-1 WHERE rowid=1"),
            ("duplicate", "INSERT INTO usage_ledger SELECT * FROM usage_ledger WHERE rowid=1"),
        )
        for name, mutation in cases:
            db_path = self.root / f"ledger-{name}.db"
            out_path = self.root / f"ledger-{name}.json"
            create_metrics_db(db_path)
            con = sqlite3.connect(db_path)
            con.execute(mutation)
            con.commit()
            con.close()
            completed = self.run_cli(db_path=db_path, out_path=out_path)
            self.assertNotEqual(completed.returncode, 0, name)
            self.assertNotIn("Traceback", completed.stderr, name)
            self.assertFalse(out_path.exists(), name)

    def test_invalid_utf8_is_a_safe_calibration_failure(self):
        self.labels_path.write_bytes(b"\xff\xfe\x00")
        completed = self.run_cli()
        self.assertNotEqual(completed.returncode, 0)
        self.assertNotIn("Traceback", completed.stderr)
        self.assertFalse(self.out_path.exists())

    def test_failure_does_not_replace_existing_output(self):
        self.labels_path.write_text('{"invalid":true}', encoding="utf-8")
        self.out_path.write_text("sentinel", encoding="utf-8")
        completed = self.run_cli()
        self.assertNotEqual(completed.returncode, 0)
        self.assertEqual(self.out_path.read_text(encoding="utf-8"), "sentinel")

    def test_output_path_collisions_and_aliases_fail_before_touching_inputs(self):
        aliases = ("db", "candidate", "labels", "pathalias", "casealias", "hardlink", "symlink")
        for alias in aliases:
            case_root = self.root / f"collision-{alias}"
            case_root.mkdir()
            db_path = case_root / "metrics.db"
            candidate_path = case_root / "candidate.json"
            labels_path = case_root / "labels.json"
            sidecar_path = case_root / "calibration-metrics.json"
            create_metrics_db(db_path)
            candidate_path.write_bytes(CANDIDATE_PATH.read_bytes())
            labels_path.write_text(json.dumps(labels_payload()), encoding="utf-8")
            sidecar_path.write_text(json.dumps(sidecar_payload()), encoding="utf-8")
            if alias == "db":
                out_path = db_path
            elif alias == "candidate":
                out_path = candidate_path
            elif alias == "labels":
                out_path = labels_path
            elif alias == "pathalias":
                (case_root / "nested").mkdir()
                out_path = case_root / "nested" / ".." / labels_path.name
            elif alias == "casealias":
                out_path = Path(str(labels_path).upper())
            elif alias == "hardlink":
                out_path = case_root / "hardlink.json"
                os.link(labels_path, out_path)
            else:
                out_path = case_root / "symlink.json"
                try:
                    out_path.symlink_to(labels_path)
                except OSError:
                    junction = self.root / "junction-collision-symlink"
                    created = subprocess.run(
                        ["cmd", "/c", "mklink", "/J", str(junction), str(case_root)],
                        text=True,
                        capture_output=True,
                        check=False,
                    )
                    self.assertEqual(created.returncode, 0, created.stderr)
                    out_path = junction / labels_path.name
            before = {
                "db": database_hash(db_path),
                "candidate": database_hash(candidate_path),
                "labels": database_hash(labels_path),
            }
            existing_out = out_path.read_bytes()
            with self.assertRaisesRegex(calibration.CalibrationError, "output path"):
                calibration_cli.write_calibrated_config(
                    db_path=db_path,
                    run_id="run-real-001",
                    labels_path=labels_path,
                    out_path=out_path,
                    candidate_path=candidate_path,
                    clock=lambda: datetime(2026, 7, 24, tzinfo=timezone.utc),
                )
            self.assertEqual(database_hash(db_path), before["db"])
            self.assertEqual(database_hash(candidate_path), before["candidate"])
            self.assertEqual(database_hash(labels_path), before["labels"])
            self.assertEqual(out_path.read_bytes(), existing_out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
