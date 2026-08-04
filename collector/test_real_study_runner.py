# -*- coding: utf-8 -*-
"""No-network contracts for the approval-gated target-200 study runner."""

from __future__ import annotations

import os
import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from integration.run_real_study import (
    AuthorizationError,
    CONTROLLED_RESTART_EXIT,
    ChildResult,
    RunnerContractError,
    RunProgress,
    audit_real_study,
    authorize_request,
    orchestrate_run,
)


def _target_200_environment(
    query: str,
    *,
    approval_id: str = "approved-once",
    expires_at: str = "2030-01-01T00:00:00Z",
    run_nonce: str = "0123456789abcdef0123456789abcdef",
):
    config_path = Path(__file__).resolve().parent / "config" / "realtime_pipeline.v3.json"
    manifest = {
        "schema_version": 1,
        "purpose": "market-pilot-target-200-real-study",
        "query_sha256": hashlib.sha256(query.encode("utf-8")).hexdigest(),
        "target": 200,
        "limits": {
            "tikhub_calls": 600,
            "deepseek_calls": 260,
            "deepseek_input_tokens": 3_000_000,
            "deepseek_output_tokens": 1_500_000,
            "global_run_deadline": False,
        },
        "runtime_config_sha256": hashlib.sha256(config_path.read_bytes()).hexdigest(),
        "pricing_snapshot": {
            "captured_at": "2026-07-29T00:00:00Z",
            "tikhub": "approved account pricing",
            "deepseek": "approved account pricing",
        },
        "expires_at": expires_at,
        "run_nonce": run_nonce,
    }
    return {
        "MP_RUN_TARGET_200_REAL_STUDY": "1",
        "MP_TARGET_200_REAL_STUDY_APPROVAL_ID": approval_id,
        "MP_TARGET_200_REAL_STUDY_APPROVAL_MANIFEST": json.dumps(
            manifest, ensure_ascii=False, sort_keys=True
        ),
    }


class RealStudyAuthorizationTests(unittest.TestCase):
    def test_legacy_wall_clock_manifest_cannot_authorize_continuous_run(self):
        with tempfile.TemporaryDirectory() as folder:
            collector_root = Path(folder)
            local_root = collector_root / ".local"
            local_root.mkdir()
            query = "Approved public research query"
            query_file = local_root / "approved-query.txt"
            query_file.write_text(query, encoding="utf-8")
            environment = _target_200_environment(query)
            manifest = json.loads(
                environment["MP_TARGET_200_REAL_STUDY_APPROVAL_MANIFEST"]
            )
            manifest["limits"].pop("global_run_deadline")
            manifest["limits"]["wall_clock_seconds"] = 1800
            environment["MP_TARGET_200_REAL_STUDY_APPROVAL_MANIFEST"] = json.dumps(
                manifest, ensure_ascii=False, sort_keys=True
            )

            with self.assertRaisesRegex(AuthorizationError, "limits are invalid"):
                authorize_request(
                    collector_root=collector_root,
                    query_file=query_file,
                    target=200,
                    approval_id="approved-once",
                    environ=environment,
                    ignored_path=lambda _path: True,
                )

    def test_target_200_runner_rejects_legacy_smoke_approval_namespace(self):
        with tempfile.TemporaryDirectory() as folder:
            collector_root = Path(folder)
            local_root = collector_root / ".local"
            local_root.mkdir()
            query_file = local_root / "approved-query.txt"
            query = "Approved public research query"
            query_file.write_text(query, encoding="utf-8")

            with self.assertRaisesRegex(AuthorizationError, "TARGET_200"):
                authorize_request(
                    collector_root=collector_root,
                    query_file=query_file,
                    target=200,
                    approval_id="approved-once",
                    environ={"MP_REAL_TEST_APPROVAL_ID": "approved-once"},
                    ignored_path=lambda _path: True,
                )

    def test_target_200_scope_is_bound_without_persisting_approval_derivatives(self):
        with tempfile.TemporaryDirectory() as folder:
            collector_root = Path(folder)
            local_root = collector_root / ".local"
            local_root.mkdir()
            query = "Approved public research query"
            query_file = local_root / "approved-query.txt"
            query_file.write_text(query, encoding="utf-8")

            authorized = authorize_request(
                collector_root=collector_root,
                query_file=query_file,
                target=200,
                approval_id="approved-once",
                environ=_target_200_environment(query),
                ignored_path=lambda _path: True,
            )

            persisted = json.dumps(authorized.persisted_metadata(), sort_keys=True)
            approval_hash = hashlib.sha256(b"approved-once").hexdigest()
            self.assertNotIn("approved-once", persisted)
            self.assertNotIn(approval_hash, persisted)
            self.assertNotIn(approval_hash[:16], authorized.database_path.name)
            self.assertFalse(hasattr(authorized, "approval_hash"))
            self.assertEqual(
                authorized.persisted_metadata()["runtime_config_digest"],
                authorized.runtime_config_digest,
            )
            self.assertEqual(
                authorized.database_path.name,
                ".staging-0123456789abcdef0123456789abcdef.sqlite",
            )

    def test_target_200_manifest_expiry_precedes_query_access(self):
        with tempfile.TemporaryDirectory() as folder:
            collector_root = Path(folder)
            missing_query = collector_root / ".local" / "missing.txt"
            environment = _target_200_environment(
                "will never be read", expires_at="2020-01-01T00:00:00Z"
            )

            with self.assertRaisesRegex(AuthorizationError, "expired"):
                authorize_request(
                    collector_root=collector_root,
                    query_file=missing_query,
                    target=200,
                    approval_id="approved-once",
                    environ=environment,
                    ignored_path=lambda _path: True,
                )
            self.assertFalse(missing_query.parent.exists())

    def test_frozen_cli_authorization_needs_only_matching_approval(self):
        with tempfile.TemporaryDirectory() as folder:
            collector_root = Path(folder)
            local_root = collector_root / ".local"
            local_root.mkdir()
            query_file = local_root / "approved-query.txt"
            query = "Approved public research query"
            query_file.write_text(query, encoding="utf-8")

            authorized = authorize_request(
                collector_root=collector_root,
                query_file=query_file,
                target=200,
                approval_id="approved-once",
                environ=_target_200_environment(query),
                ignored_path=lambda _path: True,
            )

            self.assertEqual(authorized.query, "Approved public research query")
            self.assertEqual(
                authorized.database_path.parent,
                (collector_root / ".local" / "real-study").resolve(),
            )
            self.assertFalse(authorized.database_path.exists())

    def test_real_script_closed_gate_fails_before_any_file_or_database_access(self):
        collector_root = Path(__file__).resolve().parent
        missing_query = collector_root / ".local" / "task8-closed-gate-missing.txt"
        before_local_exists = missing_query.parent.exists()
        environment = dict(os.environ)
        environment.pop("MP_RUN_TARGET_200_REAL_STUDY", None)
        environment.pop("MP_TARGET_200_REAL_STUDY_APPROVAL_ID", None)
        environment.pop("MP_TARGET_200_REAL_STUDY_APPROVAL_MANIFEST", None)
        environment.pop("MP_REAL_STUDY_DB", None)

        completed = subprocess.run(
            [
                sys.executable,
                "integration/run_real_study.py",
                "--query-file",
                os.fspath(missing_query),
                "--target",
                "200",
                "--approval-id",
                "approved-once",
            ],
            cwd=collector_root,
            env=environment,
            check=False,
            capture_output=True,
            text=True,
        )

        combined = completed.stdout + completed.stderr
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("MP_RUN_TARGET_200_REAL_STUDY", combined)
        self.assertNotIn("NameError", combined)
        self.assertEqual(missing_query.parent.exists(), before_local_exists)
        self.assertFalse(missing_query.exists())

    def test_closed_environment_gate_precedes_query_and_output_access(self):
        with tempfile.TemporaryDirectory() as folder:
            collector_root = Path(folder)
            missing_query = collector_root / ".local" / "missing-query.txt"

            with self.assertRaisesRegex(
                AuthorizationError, "MP_RUN_TARGET_200_REAL_STUDY"
            ):
                authorize_request(
                    collector_root=collector_root,
                    query_file=missing_query,
                    target=200,
                    approval_id="approved-once",
                    environ={},
                    ignored_path=lambda _path: True,
                )

            self.assertFalse((collector_root / ".local").exists())

    def test_authorization_requires_matching_approval_and_ignored_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            collector_root = Path(folder)
            local_root = collector_root / ".local"
            local_root.mkdir()
            query_file = local_root / "approved-query.txt"
            query = "What makes a 2691 yuan annual plan trustworthy?"
            query_file.write_text(query, encoding="utf-8")
            database = local_root / "study.sqlite"
            database.touch()
            environment = _target_200_environment(query)

            with self.assertRaisesRegex(AuthorizationError, "approval-id"):
                authorize_request(
                    collector_root=collector_root,
                    query_file=query_file,
                    target=200,
                    approval_id="different-approval",
                    environ=environment,
                    ignored_path=lambda _path: True,
                )

            with self.assertRaisesRegex(AuthorizationError, "target must be 200"):
                authorize_request(
                    collector_root=collector_root,
                    query_file=query_file,
                    target=199,
                    approval_id="approved-once",
                    environ=environment,
                    ignored_path=lambda _path: True,
                )

            with self.assertRaisesRegex(AuthorizationError, "ignored"):
                authorize_request(
                    collector_root=collector_root,
                    query_file=query_file,
                    target=200,
                    approval_id="approved-once",
                    environ=environment,
                    ignored_path=lambda path: path
                    != (collector_root / ".local" / "real-study").resolve(),
                )

    def test_authorized_request_keeps_raw_approval_out_of_persisted_metadata(self):
        with tempfile.TemporaryDirectory() as folder:
            collector_root = Path(folder)
            local_root = collector_root / ".local"
            local_root.mkdir()
            query_file = local_root / "approved-query.txt"
            query = "What makes a 2691 yuan annual plan trustworthy?"
            query_file.write_text(query, encoding="utf-8")
            database = local_root / "study.sqlite"
            database.touch()
            environment = _target_200_environment(query)

            authorized = authorize_request(
                collector_root=collector_root,
                query_file=query_file,
                target=200,
                approval_id="approved-once",
                environ=environment,
                ignored_path=lambda _path: True,
            )

            self.assertEqual(authorized.target, 200)
            self.assertEqual(authorized.query, query_file.read_text(encoding="utf-8"))
            self.assertEqual(authorized.database_path.parent, authorized.output_root)
            self.assertFalse(authorized.database_path.exists())
            self.assertNotIn("approved-once", repr(authorized.persisted_metadata()))
            self.assertFalse(hasattr(authorized, "approval_hash"))


class RealStudyOrchestrationTests(unittest.TestCase):
    def test_parent_deadline_is_compatibility_metadata_and_does_not_stop_run(self):
        from datetime import datetime, timedelta, timezone

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = root / "study.sqlite"
            database.touch()
            authorized = self._authorized(root, database)
            started_at = datetime(2026, 7, 29, tzinfo=timezone.utc)
            launches = []
            statuses = iter(("answering", "report_ready", "report_ready"))

            def launch(_run_id, interrupt_after):
                launches.append("child")
                self.assertEqual(interrupt_after, 1)
                return ChildResult(123, CONTROLLED_RESTART_EXIT)

            result = orchestrate_run(
                authorized,
                submit=lambda _request: "run-deadline",
                progress=lambda _run_id: RunProgress(
                    (status := next(statuses)),
                    status,
                    1,
                    1 if status == "report_ready" else 0,
                    0,
                ),
                launch_child=launch,
                call_snapshot=lambda _run_id: {"run-deadline:response:P1": 1},
                wait_for_recovery=lambda _run_id: None,
                audit=lambda *_args: {"status": "passed"},
                deadline_at=started_at,
                now=lambda: started_at + timedelta(minutes=120),
            )

            self.assertEqual(result["status"], "report_ready")
            self.assertEqual(launches, ["child"])

    def test_legacy_run_deadline_checkpoint_can_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = root / "study.sqlite"
            database.touch()
            authorized = self._authorized(root, database)
            run_id = "run-legacy-deadline"
            run_dir = authorized.output_root / run_id
            run_dir.mkdir(parents=True)
            checkpoint = {
                **authorized.persisted_metadata(),
                "run_id": run_id,
                "status": "incomplete",
                "reason": "run_deadline_exhausted",
                "deadline_at": "2026-07-29T00:30:00Z",
                "processes": [],
                "stages": [],
                "restart": {
                    "required": True,
                    "requested": True,
                    "completed": True,
                    "before_calls": {},
                },
            }
            (run_dir / "runner-checkpoint.json").write_text(
                json.dumps(checkpoint), encoding="utf-8"
            )
            statuses = iter(("collecting", "report_ready", "report_ready"))

            result = orchestrate_run(
                authorized,
                submit=lambda _request: run_id,
                progress=lambda _run_id: RunProgress(
                    (status := next(statuses)),
                    status,
                    1,
                    1 if status == "report_ready" else 0,
                    0,
                ),
                launch_child=lambda *_args: ChildResult(123, 0),
                call_snapshot=lambda _run_id: {},
                wait_for_recovery=lambda _run_id: None,
                audit=lambda *_args: {"status": "passed"},
            )

            self.assertEqual(result["status"], "report_ready")
            self.assertNotIn("reason", result)

    def test_promoted_database_directory_can_receive_first_runner_checkpoint(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = root / "study.sqlite"
            database.touch()
            authorized = self._authorized(root, database)
            run_dir = authorized.output_root / "run-promoted"
            run_dir.mkdir(parents=True)
            (run_dir / "study.sqlite").touch()

            result = orchestrate_run(
                authorized,
                submit=lambda _request: "run-promoted",
                progress=lambda _run_id: RunProgress("failed", None, 0, 0, 0),
                launch_child=lambda *_args: self.fail("terminal run must not launch"),
                call_snapshot=lambda _run_id: {},
                wait_for_recovery=lambda _run_id: None,
                audit=lambda *_args: {
                    "status": "incomplete",
                    "reason": "zero_persona",
                    "report_absent": True,
                },
            )

            self.assertEqual(result["status"], "incomplete")
            self.assertTrue((run_dir / "runner-checkpoint.json").is_file())

    def _authorized(self, root: Path, database: Path):
        local_root = root / ".local"
        local_root.mkdir(exist_ok=True)
        query_file = local_root / "approved-query.txt"
        query = "What makes a 2691 yuan annual plan trustworthy?"
        query_file.write_text(query, encoding="utf-8")
        environment = _target_200_environment(query)
        authorized = authorize_request(
            collector_root=root,
            query_file=query_file,
            target=200,
            approval_id="approved-once",
            environ=environment,
            ignored_path=lambda _path: True,
        )
        return replace(authorized, database_path=database.resolve())

    @staticmethod
    def _initialize_runtime(database: Path):
        con = sqlite3.connect(database)
        try:
            con.executescript(
                """
                CREATE TABLE fake_run(id TEXT PRIMARY KEY,status TEXT,current_step TEXT,actual_size INTEGER);
                CREATE TABLE fake_calls(call_key TEXT PRIMARY KEY);
                CREATE TABLE fake_responses(member_id TEXT PRIMARY KEY,status TEXT NOT NULL);
                CREATE TABLE fake_report(id TEXT PRIMARY KEY);
                INSERT INTO fake_run VALUES('run-1','queued','queued',4);
                """
            )
            con.commit()
        finally:
            con.close()

    def test_persistent_checkpoint_and_real_child_restart_do_not_repeat_logical_calls(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = root / "study.sqlite"
            self._initialize_runtime(database)
            authorized = self._authorized(root, database)
            child_pids = []

            child_code = r"""
import os, sqlite3, sys
db, interrupt_raw = sys.argv[1], sys.argv[2]
interrupt_after = int(interrupt_raw)
con = sqlite3.connect(db)
status, step, actual = con.execute(
    "SELECT status,current_step,actual_size FROM fake_run WHERE id='run-1'"
).fetchone()
exit_code = 0
if status == 'queued':
    con.execute("UPDATE fake_run SET status='collecting',current_step='collecting' WHERE id='run-1'")
elif status == 'collecting':
    con.execute("INSERT OR IGNORE INTO fake_calls VALUES('tikhub:search:one')")
    con.execute("UPDATE fake_run SET status='answering',current_step='answering' WHERE id='run-1'")
elif status == 'answering':
    pending = [f'P{i}' for i in range(1, actual + 1) if con.execute(
        "SELECT 1 FROM fake_responses WHERE member_id=?", (f'P{i}',)
    ).fetchone() is None]
    for index, member in enumerate(pending, 1):
        con.execute("INSERT INTO fake_calls VALUES(?)", (f'deepseek:response:{member}',))
        con.execute("INSERT INTO fake_responses VALUES(?,'success')", (member,))
        con.commit()
        if interrupt_after and index == interrupt_after:
            exit_code = 75
            break
    if exit_code == 0:
        con.execute("UPDATE fake_run SET status='synthesizing',current_step='synthesizing' WHERE id='run-1'")
elif status == 'synthesizing':
    con.execute("INSERT INTO fake_calls VALUES('deepseek:report:one')")
    con.execute("INSERT INTO fake_report VALUES('report-1')")
    con.execute("UPDATE fake_run SET status='report_ready',current_step=NULL WHERE id='run-1'")
con.commit()
con.close()
print(os.getpid())
raise SystemExit(exit_code)
"""

            def progress(_run_id):
                con = sqlite3.connect(database)
                try:
                    status, step, actual = con.execute(
                        "SELECT status,current_step,actual_size FROM fake_run WHERE id='run-1'"
                    ).fetchone()
                    success = con.execute(
                        "SELECT COUNT(*) FROM fake_responses WHERE status='success'"
                    ).fetchone()[0]
                    return RunProgress(status, step, actual, success, 0)
                finally:
                    con.close()

            def launch(_run_id, interrupt_after):
                completed = subprocess.run(
                    [sys.executable, "-c", child_code, os.fspath(database), str(interrupt_after or 0)],
                    check=False,
                    capture_output=True,
                    text=True,
                )
                pid = int(completed.stdout.strip())
                child_pids.append(pid)
                return ChildResult(pid=pid, exit_code=completed.returncode)

            def call_snapshot(_run_id):
                con = sqlite3.connect(database)
                try:
                    return {
                        row[0]: 1
                        for row in con.execute("SELECT call_key FROM fake_calls ORDER BY call_key")
                    }
                finally:
                    con.close()

            result = orchestrate_run(
                authorized,
                submit=lambda _request: "run-1",
                progress=progress,
                launch_child=launch,
                call_snapshot=call_snapshot,
                wait_for_recovery=lambda _run_id: None,
                audit=lambda _run_id, _baseline: {"status": "passed"},
            )

            self.assertEqual(result["status"], "report_ready")
            self.assertGreaterEqual(len(set(child_pids)), 2)
            con = sqlite3.connect(database)
            try:
                calls = [row[0] for row in con.execute("SELECT call_key FROM fake_calls")]
                responses = con.execute("SELECT COUNT(*) FROM fake_responses").fetchone()[0]
                reports = con.execute("SELECT COUNT(*) FROM fake_report").fetchone()[0]
            finally:
                con.close()
            self.assertEqual(len(calls), len(set(calls)))
            self.assertEqual(responses, 4)
            self.assertEqual(reports, 1)
            run_dir = authorized.output_root / "run-1"
            checkpoint = json.loads((run_dir / "runner-checkpoint.json").read_text(encoding="utf-8"))
            self.assertTrue(checkpoint["restart"]["completed"])
            self.assertEqual(checkpoint["restart"]["before_calls"]["deepseek:response:P1"], 1)
            self.assertEqual(
                (authorized.output_root / "latest-run-id.txt").read_text(encoding="utf-8"),
                "run-1\n",
            )

            (authorized.output_root / "latest-run-id.txt").write_text(
                "stale-run\n", encoding="utf-8"
            )

            replayed = orchestrate_run(
                authorized,
                submit=lambda _request: "run-1",
                progress=progress,
                launch_child=lambda *_args: self.fail("completed replay must not launch a child"),
                call_snapshot=call_snapshot,
                wait_for_recovery=lambda _run_id: self.fail("completed replay must not wait"),
                audit=lambda _run_id, _baseline: {"status": "passed"},
            )
            self.assertEqual(replayed, result)
            self.assertEqual(
                (authorized.output_root / "latest-run-id.txt").read_text(encoding="utf-8"),
                "run-1\n",
            )

    def test_terminal_zero_persona_run_records_incomplete_acceptance_without_report(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = root / "study.sqlite"
            database.touch()
            authorized = self._authorized(root, database)
            audited = []

            result = orchestrate_run(
                authorized,
                submit=lambda _request: "run-empty",
                progress=lambda _run_id: RunProgress("failed", None, 0, 0, 0),
                launch_child=lambda *_args: self.fail("terminal run must not launch"),
                call_snapshot=lambda _run_id: {},
                wait_for_recovery=lambda _run_id: self.fail("terminal run must not wait"),
                audit=lambda run_id, _baseline: audited.append(run_id) or {
                    "status": "incomplete",
                    "reason": "zero_persona",
                    "report_absent": True,
                },
            )

            self.assertEqual(audited, ["run-empty"])
            self.assertEqual(result["status"], "incomplete")
            self.assertEqual(result["acceptance"]["reason"], "zero_persona")

    def test_provider_retry_wait_stops_without_launching_another_child(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = root / "study.sqlite"
            database.touch()
            authorized = self._authorized(root, database)
            launches = []

            def launch(_run_id, _interrupt_after):
                launches.append("child")
                return ChildResult(123, 76, "retry_wait")

            result = orchestrate_run(
                authorized,
                submit=lambda _request: "run-provider-stop",
                progress=lambda _run_id: RunProgress("collecting", "collecting", 0, 0, 0),
                launch_child=launch,
                call_snapshot=lambda _run_id: {},
                wait_for_recovery=lambda _run_id: None,
                audit=lambda *_args: self.fail("provider stop is not an acceptance pass"),
            )
            self.assertEqual(launches, ["child"])
            self.assertEqual(result["reason"], "provider_unavailable")

    def test_legacy_child_deadline_result_is_not_a_run_time_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = root / "study.sqlite"
            database.touch()
            authorized = self._authorized(root, database)
            launches = []

            def launch(_run_id, _interrupt_after):
                launches.append("child")
                return ChildResult(123, 78, "deadline")

            result = orchestrate_run(
                authorized,
                submit=lambda _request: "run-child-deadline",
                progress=lambda _run_id: RunProgress(
                    "collecting", "collecting", 0, 0, 0
                ),
                launch_child=launch,
                call_snapshot=lambda _run_id: {},
                wait_for_recovery=lambda _run_id: None,
                audit=lambda *_args: self.fail(
                    "deadline stop is not an acceptance pass"
                ),
            )

            self.assertEqual(launches, ["child"])
            self.assertEqual(result["status"], "incomplete")
            self.assertEqual(result["reason"], "worker_process_failed")

    def test_one_persona_can_restart_after_its_durable_answer_and_finish(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = root / "study.sqlite"
            database.touch()
            authorized = self._authorized(root, database)
            runtime = {"status": "answering", "calls": {}}

            def progress(_run_id):
                return RunProgress(
                    runtime["status"], runtime["status"], 1,
                    1 if runtime["status"] in {"synthesizing", "report_ready"} else 0,
                    0,
                )

            def launch(_run_id, interrupt_after):
                if runtime["status"] == "answering" and interrupt_after == 1:
                    runtime["calls"]["run-one:response:P1"] = 1
                    runtime["status"] = "synthesizing"
                    return ChildResult(1, CONTROLLED_RESTART_EXIT)
                runtime["calls"]["run-one:report"] = 1
                runtime["status"] = "report_ready"
                return ChildResult(2, 0)

            result = orchestrate_run(
                authorized,
                submit=lambda _request: "run-one",
                progress=progress,
                launch_child=launch,
                call_snapshot=lambda _run_id: dict(runtime["calls"]),
                wait_for_recovery=lambda _run_id: None,
                audit=lambda *_args: {"status": "passed"},
            )
            self.assertEqual(result["status"], "report_ready")


class RealStudyAcceptanceTests(unittest.TestCase):
    @staticmethod
    def _acceptance_schema(database: Path):
        con = sqlite3.connect(database)
        con.executescript(
            """
            CREATE TABLE study_runs(
              id TEXT PRIMARY KEY,status TEXT,report_id INTEGER,plan_json TEXT,
              created_at TEXT,config_version TEXT,execution_mode TEXT);
            CREATE TABLE provider_calls(
              id TEXT PRIMARY KEY,study_run_id TEXT,idempotency_key TEXT,
              provider TEXT,operation TEXT,status TEXT);
            CREATE TABLE usage_ledger(provider_call_id TEXT,attempt_no INTEGER);
            CREATE TABLE study_source_observations(
              id TEXT,study_run_id TEXT,fetched_at TEXT,provider_call_id TEXT);
            CREATE TABLE personas(
              id TEXT PRIMARY KEY,persona_type TEXT,source_origin TEXT,
              source_account_id TEXT);
            CREATE TABLE persona_versions(id TEXT PRIMARY KEY,persona_id TEXT,profile_json TEXT);
            CREATE TABLE study_panel_snapshots(
              id TEXT PRIMARY KEY,study_run_id TEXT,target_size INTEGER,actual_size INTEGER);
            CREATE TABLE study_panel_members(
              panel_snapshot_id TEXT,panel_member_id TEXT,persona_id TEXT,
              persona_version_id TEXT,persona_type TEXT,source_origin TEXT);
            CREATE TABLE persona_responses(
              id TEXT PRIMARY KEY,study_run_id TEXT,panel_snapshot_id TEXT,
              panel_member_id TEXT,persona_id TEXT,persona_version_id TEXT,
              response_status TEXT,response_text TEXT,evidence_refs_json TEXT);
            CREATE TABLE evidence_items(
              id TEXT PRIMARY KEY,text TEXT,attributed_source_account_id TEXT);
            CREATE TABLE user_reports(id INTEGER PRIMARY KEY,report_json TEXT);
            CREATE TABLE report_versions(
              id TEXT PRIMARY KEY,report_id INTEGER,study_run_id TEXT,panel_snapshot_id TEXT);
            CREATE TABLE findings(id TEXT PRIMARY KEY,study_run_id TEXT);
            CREATE TABLE finding_links(finding_id TEXT,response_id TEXT,evidence_id TEXT);
            """
        )
        con.commit()
        return con

    def test_automatic_acceptance_checks_real_denominator_traceability_and_projection(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "acceptance.sqlite"
            con = self._acceptance_schema(database)
            try:
                plan = {
                    "research_question": "Why does a 2691 yuan price need proof?",
                    "requested_sources": ["rednote"],
                    "output_locale": "en",
                    "config_version": "realtime-pipeline-v1-candidate-3",
                }
                report = {
                    "core_judgment": "The 2691 yuan price needs public proof.",
                    "findings": [{"finding_id": "finding-public"}],
                    "viewpoint_stats": {
                        "denominator": 1,
                        "groups": [{"tag": "proof", "count": 1, "percentage": 100}],
                    },
                    "recommended_actions": ["Show the 2691 yuan price with proof."],
                    "research_boundaries": ["One technical failure is excluded."],
                    "representative_simulated_responses": [],
                }
                con.execute(
                    "INSERT INTO study_runs VALUES(?,?,?,?,?,?,?)",
                    (
                        "run-1", "report_ready", 1, json.dumps(plan),
                        "2026-07-24T00:00:00Z", plan["config_version"], "integration",
                    ),
                )
                con.execute("INSERT INTO provider_calls VALUES('pc-search','run-1','run-1:search','tikhub','search_posts','succeeded')")
                con.execute("INSERT INTO study_source_observations VALUES('obs-1','run-1','2026-07-24T00:00:01Z','pc-search')")
                con.executemany(
                    "INSERT INTO personas VALUES(?,?,?,?)",
                    [
                        ("persona-private-1", "real", "realtime", "account-private-1"),
                        ("persona-private-2", "real", "realtime", "account-private-2"),
                    ],
                )
                con.executemany(
                    "INSERT INTO persona_versions VALUES(?,?,?)",
                    [
                        ("version-1", "persona-private-1", json.dumps({"nickname": "PrivateAliasOne"})),
                        ("version-2", "persona-private-2", json.dumps({"ip_location": "PrivateRegion"})),
                    ],
                )
                con.execute("INSERT INTO study_panel_snapshots VALUES('panel-1','run-1',200,2)")
                con.executemany(
                    "INSERT INTO study_panel_members VALUES(?,?,?,?,?,?)",
                    [
                        ("panel-1", "P1", "persona-private-1", "version-1", "real", "realtime"),
                        ("panel-1", "P2", "persona-private-2", "version-2", "real", "realtime"),
                    ],
                )
                con.executemany(
                    "INSERT INTO persona_responses VALUES(?,?,?,?,?,?,?,?,?)",
                    [
                        (
                            "response-1", "run-1", "panel-1", "P1",
                            "persona-private-1", "version-1", "success",
                            "I want price proof.", '["evidence-1"]',
                        ),
                        (
                            "response-2", "run-1", "panel-1", "P2",
                            "persona-private-2", "version-2", "technical_failure",
                            None, "[]",
                        ),
                    ],
                )
                con.execute(
                    "INSERT INTO evidence_items VALUES("
                    "'evidence-1','I compared annual prices in public.','account-private-1')"
                )
                con.execute("INSERT INTO user_reports VALUES(1,?)", (json.dumps(report),))
                con.execute("INSERT INTO report_versions VALUES('report-version-1',1,'run-1','panel-1')")
                con.execute("INSERT INTO findings VALUES('finding-1','run-1')")
                con.execute("INSERT INTO finding_links VALUES('finding-1','response-1',NULL)")
                con.execute("INSERT INTO finding_links VALUES('finding-1',NULL,'evidence-1')")
                con.commit()
            finally:
                con.close()

            receipt = audit_real_study(
                database,
                "run-1",
                target=200,
                query="Why does a 2691 yuan price need proof?",
            )

            self.assertEqual(receipt["status"], "passed")
            self.assertEqual(receipt["panel_actual"], 2)
            self.assertEqual(receipt["success_count"], 1)
            self.assertEqual(receipt["technical_failure_count"], 1)
            self.assertEqual(receipt["report_denominator"], 1)

    def test_zero_persona_or_zero_success_cannot_have_a_report(self):
        for label, actual, successes in (("zero-persona", 0, 0), ("zero-success", 2, 0)):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as folder:
                database = Path(folder) / "empty.sqlite"
                con = self._acceptance_schema(database)
                try:
                    plan = {
                        "research_question": "Approved query",
                        "requested_sources": ["rednote"],
                    }
                    con.execute(
                        "INSERT INTO study_runs VALUES(?,?,?,?,?,?,?)",
                        (
                            "run-empty", "failed", None, json.dumps(plan),
                            "2026-07-24T00:00:00Z", "candidate", "integration",
                        ),
                    )
                    con.execute(
                        "INSERT INTO study_panel_snapshots VALUES('panel-empty','run-empty',200,?)",
                        (actual,),
                    )
                    for index in range(actual):
                        con.execute(
                            "INSERT INTO persona_responses VALUES(?,?,?,?,?,?,?,?,?)",
                            (
                                f"response-{index}", "run-empty", "panel-empty", f"P{index}",
                                f"persona-{index}", f"version-{index}",
                                "technical_failure" if not successes else "success", None, "[]",
                            ),
                        )
                    con.commit()
                finally:
                    con.close()

                receipt = audit_real_study(
                    database, "run-empty", target=200, query="Approved query"
                )
                self.assertEqual(receipt["status"], "incomplete")
                self.assertEqual(receipt["reason"], label.replace("-", "_"))
                self.assertTrue(receipt["report_absent"])

                con = sqlite3.connect(database)
                try:
                    con.execute("INSERT INTO user_reports VALUES(1,'{}')")
                    con.execute(
                        "UPDATE study_runs SET report_id=1,status='report_ready' WHERE id='run-empty'"
                    )
                    con.commit()
                finally:
                    con.close()
                with self.assertRaisesRegex(RunnerContractError, "must not have a report"):
                    audit_real_study(
                        database, "run-empty", target=200, query="Approved query"
                    )

    def test_formal_schema_audit_rejects_cross_run_observation_and_finding_links(self):
        from integration.test_real_pipeline_smoke import (
            SMOKE_QUERY,
            _metadata,
            _offline_runner,
        )

        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "formal-audit.sqlite"
            receipt = _offline_runner(
                database,
                "fixture-tikhub",
                "fixture-deepseek",
                _metadata("task8-formal-audit"),
            )
            run_id = receipt["run"]["run_id"]
            valid = audit_real_study(
                database, run_id, target=200, query=SMOKE_QUERY
            )
            self.assertEqual(valid["status"], "passed")

            con = sqlite3.connect(database)
            try:
                provider_call_ids = [row[0] for row in con.execute(
                    "SELECT provider_call_id FROM study_source_observations "
                    "WHERE study_run_id=? ORDER BY id",
                    (run_id,),
                )]
                con.executemany(
                    "UPDATE provider_calls SET study_run_id='foreign-run' WHERE id=?",
                    [(provider_call_id,) for provider_call_id in provider_call_ids],
                )
                con.commit()
            finally:
                con.close()
            with self.assertRaisesRegex(RunnerContractError, "new realtime observation"):
                audit_real_study(database, run_id, target=200, query=SMOKE_QUERY)

            con = sqlite3.connect(database)
            try:
                con.executemany(
                    "UPDATE provider_calls SET study_run_id=? WHERE id=?",
                    [(run_id, provider_call_id) for provider_call_id in provider_call_ids],
                )
                response_link_id, linked_response_id = con.execute(
                    "SELECT id,response_id FROM finding_links "
                    "WHERE response_id IS NOT NULL ORDER BY id LIMIT 1"
                ).fetchone()
                source = con.execute(
                    "SELECT * FROM persona_responses WHERE id=?",
                    (linked_response_id,),
                ).fetchone()
                columns = [row[1] for row in con.execute("PRAGMA table_info(persona_responses)")]
                values = list(source)
                values[columns.index("id")] = "foreign-response"
                values[columns.index("study_run_id")] = "foreign-run"
                values[columns.index("panel_member_id")] = "FOREIGN-MEMBER"
                placeholders = ",".join("?" for _ in columns)
                con.execute(
                    f"INSERT INTO persona_responses({','.join(columns)}) VALUES({placeholders})",
                    values,
                )
                con.execute(
                    "UPDATE finding_links SET response_id='foreign-response' WHERE id=?",
                    (response_link_id,),
                )
                con.commit()
            finally:
                con.close()
            with self.assertRaisesRegex(RunnerContractError, "finding"):
                audit_real_study(database, run_id, target=200, query=SMOKE_QUERY)

            con = sqlite3.connect(database)
            try:
                con.execute("DELETE FROM finding_links WHERE id=?", (response_link_id,))
                removed_response_evidence = json.loads(
                    source[columns.index("evidence_refs_json")]
                )[0]
                evidence_link_id = con.execute(
                    "SELECT id FROM finding_links WHERE evidence_id IS NOT NULL "
                    "ORDER BY id LIMIT 1"
                ).fetchone()[0]
                con.execute(
                    "UPDATE finding_links SET evidence_id=? WHERE id=?",
                    (removed_response_evidence, evidence_link_id),
                )
                con.commit()
            finally:
                con.close()
            with self.assertRaisesRegex(RunnerContractError, "finding"):
                audit_real_study(database, run_id, target=200, query=SMOKE_QUERY)


class FormalRuntimeWiringTests(unittest.TestCase):
    @staticmethod
    def _formal_database(database: Path):
        from research.schema import apply_research_migrations

        con = sqlite3.connect(database)
        try:
            con.executescript(
                """
                CREATE TABLE app_users(
                  id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,
                  is_verified INTEGER NOT NULL DEFAULT 0,preferred_locale TEXT,created_at TEXT NOT NULL);
                CREATE TABLE user_reports(
                  id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER NOT NULL,query TEXT NOT NULL,
                  report_json TEXT NOT NULL,source_locale TEXT NOT NULL DEFAULT 'en',source_hash TEXT,
                  localization_schema TEXT,created_at TEXT NOT NULL);
                INSERT INTO app_users VALUES(
                  1,'real-runner@example.invalid','not-a-credential',1,'en','2026-07-24T00:00:00Z');
                """
            )
            con.commit()
            apply_research_migrations(con)
        finally:
            con.close()

    def test_candidate_runtime_accepts_exact_current_migration_set(self):
        from integration.run_real_study import (
            RunnerContractError,
            validate_candidate_runtime,
        )

        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "study.sqlite"
            self._formal_database(database)

            try:
                config = validate_candidate_runtime(database)
            except RunnerContractError as exc:
                self.fail(f"current migration set was rejected: {exc}")

            self.assertEqual(config.panel.target_size, 200)

    def test_candidate_runtime_rejects_runtime_config_digest_drift(self):
        from integration.run_real_study import validate_candidate_runtime

        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "study.sqlite"
            self._formal_database(database)

            with self.assertRaisesRegex(RunnerContractError, "config digest"):
                validate_candidate_runtime(
                    database,
                    expected_config_digest="0" * 64,
                )

    def test_formal_dependencies_enforce_exact_target_200_model_operations(self):
        from integration.run_real_study import (
            _build_target_200_dependencies,
            validate_candidate_runtime,
        )
        from research.repository import StudyRepository

        class Clock:
            @staticmethod
            def now():
                return "2026-07-29T00:00:00Z"

        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "study.sqlite"
            self._formal_database(database)
            config = validate_candidate_runtime(database)
            with patch(
                "research.model_client.ds_key.load_ds_key",
                return_value="fixture-deepseek-key",
            ):
                dependencies = _build_target_200_dependencies(
                    StudyRepository(database), config, Clock()
                )
                client = dependencies.model_client_factory("run-1", "collecting")
            try:
                self.assertEqual(
                    dict(client.operation_limits),
                    {
                        "query_plan": 1800,
                        "query_plan_expand": 1800,
                        "candidate_profile_batch": 2400,
                        "persona_response": 700,
                        "report_compose": 4000,
                    },
                )
            finally:
                client.http_client.close()

    def test_formal_submit_is_idempotent_and_runtime_preflight_freezes_candidate_limits(self):
        from integration.run_real_study import (
            submit_formal_run,
            validate_candidate_runtime,
        )

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = root / "study.sqlite"
            self._formal_database(database)
            authorized = RealStudyOrchestrationTests()._authorized(root, database)

            config = validate_candidate_runtime(database)
            self.assertEqual(config.schema_version, 3)
            first = submit_formal_run(
                authorized,
                config=config,
                user_id=1,
                output_locale="en",
                now="2026-07-24T00:00:00Z",
            )
            second = submit_formal_run(
                authorized,
                config=config,
                user_id=1,
                output_locale="en",
                now="2026-07-24T00:00:01Z",
            )

            self.assertEqual(first, second)
            self.assertEqual(config.panel.target_size, 200)
            self.assertEqual(config.collection.time_limit_seconds, 1800)
            self.assertEqual(config.budget.hard_provider_calls, 600)
            self.assertEqual(config.budget.hard_model_calls, 260)
            self.assertEqual(config.budget.hard_input_tokens, 3_000_000)
            self.assertEqual(config.budget.hard_output_tokens, 1_500_000)
            con = sqlite3.connect(database)
            try:
                self.assertEqual(
                    con.execute("SELECT COUNT(*) FROM study_runs").fetchone()[0], 1
                )
                self.assertEqual(
                    [row[0] for row in con.execute("SELECT version FROM schema_migrations ORDER BY version")],
                    [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
                )
            finally:
                con.close()

    def test_answering_interrupt_occurs_after_durable_yields_only_once(self):
        from integration.run_real_study import InterruptAfterDurableAnswers

        class Delegate:
            study_run_id = "run-1"
            stage = "answering"

            def generate_json_many(self, requests):
                yield from requests

        wrapped = InterruptAfterDurableAnswers(Delegate(), 2)
        generated = wrapped.generate_json_many((("P1", 1), ("P2", 2), ("P3", 3)))
        self.assertEqual(next(generated), ("P1", 1))
        self.assertEqual(next(generated), ("P2", 2))
        with self.assertRaises(KeyboardInterrupt):
            next(generated)

    def test_formal_progress_call_snapshot_and_recovery_are_database_derived(self):
        from integration.run_real_study import (
            provider_call_snapshot,
            read_formal_progress,
            submit_formal_run,
            validate_candidate_runtime,
            wait_for_lease_recovery,
        )

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            database = root / "study.sqlite"
            self._formal_database(database)
            authorized = RealStudyOrchestrationTests()._authorized(root, database)
            config = validate_candidate_runtime(database)
            run_id = submit_formal_run(
                authorized,
                config=config,
                user_id=1,
                output_locale="en",
                now="2026-07-24T00:00:00Z",
            )
            con = sqlite3.connect(database)
            try:
                con.execute(
                    "INSERT INTO provider_calls("
                    "id,study_run_id,idempotency_key,stage,provider,operation,request_hash,status) "
                    "VALUES('call-1',?,?,'answering','deepseek','persona_response',?,'succeeded')",
                    (run_id, f"{run_id}:response:P1:version-1", "0" * 64),
                )
                con.commit()
            finally:
                con.close()

            progress = read_formal_progress(database, run_id)
            self.assertEqual(progress.status, "queued")
            self.assertEqual(progress.panel_actual, 0)
            self.assertEqual(
                provider_call_snapshot(database, run_id),
                {f"{run_id}:response:P1:version-1": 1},
            )
            wait_for_lease_recovery(database, run_id, sleep=lambda _seconds: self.fail("no wait expected"))

    def test_active_lease_waits_until_expiry_without_mutating_claim(self):
        from datetime import datetime, timedelta, timezone

        from integration.run_real_study import wait_for_lease_recovery

        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "lease.sqlite"
            start = datetime(2026, 7, 24, tzinfo=timezone.utc)
            expires = start + timedelta(seconds=5)
            con = sqlite3.connect(database)
            try:
                con.execute(
                    "CREATE TABLE study_runs("
                    "id TEXT PRIMARY KEY,lease_owner TEXT,heartbeat_at TEXT,lease_expires_at TEXT)"
                )
                con.execute(
                    "INSERT INTO study_runs VALUES(?,?,?,?)",
                    (
                        "run-lease",
                        "dead-child",
                        "claim-token",
                        expires.isoformat().replace("+00:00", "Z"),
                    ),
                )
                con.commit()
            finally:
                con.close()
            current = [start]
            waits = []

            def sleep(seconds):
                waits.append(seconds)
                current[0] += timedelta(seconds=seconds)

            wait_for_lease_recovery(
                database,
                "run-lease",
                sleep=sleep,
                now=lambda: current[0],
                deadline_at=start - timedelta(seconds=1),
            )

            self.assertEqual(waits, [2.0, 2.0, 1.0])
            con = sqlite3.connect(database)
            try:
                self.assertEqual(
                    con.execute(
                        "SELECT lease_owner,heartbeat_at,lease_expires_at "
                        "FROM study_runs WHERE id='run-lease'"
                    ).fetchone(),
                    (
                        "dead-child",
                        "claim-token",
                        expires.isoformat().replace("+00:00", "Z"),
                    ),
                )
            finally:
                con.close()

    def test_cli_keeps_closed_gate_ahead_of_database_and_worker_setup(self):
        from integration.run_real_study import main

        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / ".local" / "approved-query.txt"
            with self.assertRaisesRegex(
                AuthorizationError, "MP_RUN_TARGET_200_REAL_STUDY"
            ):
                main(
                    [
                        "--query-file",
                        os.fspath(missing),
                        "--target",
                        "200",
                        "--approval-id",
                        "approved-once",
                    ],
                    environ={},
                )
            self.assertFalse(missing.parent.exists())

    def test_terminal_replay_has_no_active_run_conflict(self):
        from integration.run_real_study import _assert_isolated_active_run

        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "terminal.sqlite"
            con = sqlite3.connect(database)
            try:
                con.execute("CREATE TABLE study_runs(id TEXT PRIMARY KEY,status TEXT)")
                con.execute("INSERT INTO study_runs VALUES('run-ready','report_ready')")
                con.commit()
            finally:
                con.close()
            _assert_isolated_active_run(database, None)

    def test_managed_database_is_promoted_into_actual_run_directory(self):
        from integration.run_real_study import prepare_managed_run

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            local_root = root / ".local"
            local_root.mkdir()
            query_file = local_root / "approved-query.txt"
            query = "Approved public research query"
            query_file.write_text(query, encoding="utf-8")
            authorized = authorize_request(
                collector_root=root,
                query_file=query_file,
                target=200,
                approval_id="approved-once",
                environ=_target_200_environment(query),
                ignored_path=lambda _path: True,
            )

            managed = prepare_managed_run(
                authorized,
                user_id=1,
                output_locale="en",
                now="2026-07-24T00:00:00Z",
            )

            expected = authorized.output_root / managed.run_id / "study.sqlite"
            self.assertEqual(managed.database_path, expected)
            self.assertTrue(expected.is_file())
            self.assertFalse(authorized.database_path.exists())
            con = sqlite3.connect(expected)
            try:
                self.assertEqual(
                    [row[0] for row in con.execute("SELECT version FROM schema_migrations ORDER BY version")],
                    [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
                )
                self.assertEqual(con.execute("SELECT COUNT(*) FROM study_runs").fetchone()[0], 1)
            finally:
                con.close()
            replayed = prepare_managed_run(
                authorized,
                user_id=1,
                output_locale="en",
                now="2026-07-24T00:00:01Z",
            )
            self.assertEqual(replayed, managed)

    def test_submitted_staging_database_is_recovered_and_promoted(self):
        from integration.run_real_study import (
            initialize_managed_database,
            prepare_managed_run,
            submit_formal_run,
            validate_candidate_runtime,
        )

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            local_root = root / ".local"
            local_root.mkdir()
            query_file = local_root / "approved-query.txt"
            query = "Approved public research query"
            query_file.write_text(query, encoding="utf-8")
            authorized = authorize_request(
                collector_root=root,
                query_file=query_file,
                target=200,
                approval_id="approved-once",
                environ=_target_200_environment(query),
                ignored_path=lambda _path: True,
            )
            initialize_managed_database(
                authorized.database_path, user_id=1, now="2026-07-24T00:00:00Z"
            )
            config = validate_candidate_runtime(authorized.database_path)
            run_id = submit_formal_run(
                authorized,
                config=config,
                user_id=1,
                output_locale="en",
                now="2026-07-24T00:00:00Z",
            )
            self.assertTrue(authorized.database_path.exists())

            managed = prepare_managed_run(
                authorized,
                user_id=1,
                output_locale="en",
                now="2026-07-24T00:00:01Z",
            )

            self.assertEqual(managed.run_id, run_id)
            self.assertTrue(managed.database_path.is_file())
            self.assertFalse(authorized.database_path.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
