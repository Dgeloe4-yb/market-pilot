# -*- coding: utf-8 -*-
"""Independent worker lifecycle tests. Run with: python test_research_worker.py"""

import gc
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import threading
from unittest import mock
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from research.collector_service import CollectionCheckpoint
from research.config import PipelineConfig
from research.errors import ProviderError
from research.pipeline import (
    StepActionRequired,
    StepFailure,
    StepResult,
    StepRetry,
)
from research.repository import LeaseOwnershipError, StudyRepository
from research.schema import apply_research_migrations
from research.worker import (
    ResearchWorker,
    _load_handler_registry,
    main as worker_main,
    parse_worker_args,
)


NOW = "2026-07-22T12:00:00Z"
PLAN = {
    "question": "worker fixture",
    "sources": ["fixture"],
    "config_version": "realtime-pipeline-v1-candidate-1",
}


def later(value, seconds):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return (parsed + timedelta(seconds=seconds)).astimezone(timezone.utc).isoformat().replace(
        "+00:00", "Z"
    )


class FrozenClock:
    def __init__(self, value):
        self.value = value

    def now(self):
        return self.value


class ObservingRepository(StudyRepository):
    def __init__(self, db_path, heartbeat_succeeds=True):
        super().__init__(db_path)
        self.heartbeat_succeeds = heartbeat_succeeds
        self.heartbeat_called = threading.Event()

    def heartbeat(self, run_id, worker_id, now, lease_seconds):
        if self.heartbeat_succeeds:
            result = super().heartbeat(run_id, worker_id, now, lease_seconds)
        else:
            result = False
        self.heartbeat_called.set()
        return result


class CancellingOnCompleteRepository(StudyRepository):
    """Inject a real cancel request at the handler/commit boundary."""

    def complete_step(self, run_id, step_name, checkpoint, next_status, now):
        StudyRepository(self.db_path).request_cancel(1, run_id, now)
        return super().complete_step(run_id, step_name, checkpoint, next_status, now)


class CancelBeforeGateRepository(StudyRepository):
    def __init__(self, db_path):
        super().__init__(db_path)
        self.hook_called = threading.Event()

    def authorize_step_start(self, run_id, step_name, worker_id, now):
        StudyRepository(self.db_path).request_cancel(1, run_id, now)
        self.hook_called.set()
        return super().authorize_step_start(run_id, step_name, worker_id, now)


class CancelBeforeStepReadRepository(StudyRepository):
    def __init__(self, db_path):
        super().__init__(db_path)
        self.hook_called = threading.Event()

    def next_incomplete_step(self, run_id, worker_id, now):
        StudyRepository(self.db_path).request_cancel(1, run_id, now)
        self.hook_called.set()
        return super().next_incomplete_step(run_id, worker_id, now)


class CancelAfterGateRepository(StudyRepository):
    def __init__(self, db_path):
        super().__init__(db_path)
        self.hook_called = threading.Event()

    def authorize_step_start(self, run_id, step_name, worker_id, now):
        authorized = super().authorize_step_start(run_id, step_name, worker_id, now)
        StudyRepository(self.db_path).request_cancel(1, run_id, now)
        self.hook_called.set()
        return authorized


class CancelBeforeRetryRepository(StudyRepository):
    def mark_step_retry(self, run_id, step_name, checkpoint, available_at, error_code, now):
        StudyRepository(self.db_path).request_cancel(1, run_id, now)
        return super().mark_step_retry(
            run_id, step_name, checkpoint, available_at, error_code, now
        )


class CancelBeforeFailedRepository(StudyRepository):
    def mark_step_failed(self, run_id, step_name, checkpoint, error_code, now):
        StudyRepository(self.db_path).request_cancel(1, run_id, now)
        return super().mark_step_failed(run_id, step_name, checkpoint, error_code, now)


class RunForeverCancelRepository(CancelBeforeGateRepository):
    def __init__(self, db_path, stop_event):
        super().__init__(db_path)
        self.stop_event = stop_event

    def mark_cancelled(self, run_id, worker_id, now):
        result = super().mark_cancelled(run_id, worker_id, now)
        self.stop_event.set()
        return result


class AdvancingClock:
    def __init__(self, value, advance_seconds=5):
        self.value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        self.advance_seconds = advance_seconds
        self.lock = threading.Lock()

    def now(self):
        with self.lock:
            value = self.value
            self.value += timedelta(seconds=self.advance_seconds)
            return value


class ControllableClaimLock:
    """Expose two heartbeat critical sections without timing-based sleeps."""

    def __init__(self):
        self._lock = threading.RLock()
        self._state_lock = threading.Lock()
        self._thread_state = threading.local()
        self._heartbeat_index = 0
        self._active_heartbeat = None
        self.heartbeat_acquired = [threading.Event(), threading.Event()]
        self.heartbeat_release = [threading.Event(), threading.Event()]
        self.contender_attempted = [threading.Event(), threading.Event()]

    def __enter__(self):
        is_heartbeat = threading.current_thread().name.startswith("research-heartbeat-")
        if is_heartbeat:
            self._lock.acquire()
            with self._state_lock:
                index = self._heartbeat_index
                self._heartbeat_index += 1
                self._active_heartbeat = index
            self._thread_state.heartbeat_index = index
            if index < len(self.heartbeat_acquired):
                self.heartbeat_acquired[index].set()
                if not self.heartbeat_release[index].wait(timeout=5):
                    raise AssertionError("heartbeat claim lock was not released")
            return self

        with self._state_lock:
            active_heartbeat = self._active_heartbeat
        if active_heartbeat is not None and active_heartbeat < len(self.contender_attempted):
            self.contender_attempted[active_heartbeat].set()
        self._thread_state.heartbeat_index = None
        self._lock.acquire()
        return self

    def __exit__(self, _exc_type, _exc_value, _traceback):
        heartbeat_index = getattr(self._thread_state, "heartbeat_index", None)
        if heartbeat_index is not None:
            with self._state_lock:
                if self._active_heartbeat == heartbeat_index:
                    self._active_heartbeat = None
        self._lock.release()


def config(heartbeat_seconds=15, poll_seconds=2):
    return SimpleNamespace(
        worker=SimpleNamespace(
            lease_seconds=10,
            heartbeat_seconds=heartbeat_seconds,
            poll_seconds=poll_seconds,
        )
    )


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
        con.execute(
            "INSERT INTO app_users(id,email,password_hash,is_verified,created_at) "
            "VALUES(1,'worker@example.invalid','fixture',1,?)",
            (NOW,),
        )
        con.commit()
        apply_research_migrations(con)
    finally:
        con.close()


def allocate_database(temp_root):
    descriptor, path = tempfile.mkstemp(
        prefix="mp-research-worker-", suffix=".db", dir=temp_root
    )
    os.close(descriptor)
    create_database(path)
    return path


def create_run(repo, key, now=NOW):
    draft = repo.create_draft(1, f"query {key}", now)
    con = sqlite3.connect(repo.db_path)
    try:
        con.execute(
            "UPDATE study_drafts SET status='plan_ready',plan_json=? WHERE id=?",
            (
                json.dumps(
                    PLAN,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ),
                draft["id"],
            ),
        )
        con.commit()
    finally:
        con.close()
    return repo.confirm_draft(1, draft["id"], PLAN, key, "fixture", now)


def build_worker_case(exception, temp_root):
    path = allocate_database(temp_root)
    repo = ObservingRepository(path)
    run = create_run(repo, f"pause-{type(exception).__name__}-{os.path.basename(path)}")

    def handler(_context):
        raise exception

    worker = ResearchWorker(
        repo,
        config(),
        {"collecting": handler},
        f"pause-worker-{os.path.basename(path)}",
        FrozenClock(NOW),
    )
    return worker, repo, run["id"], path


def fetch_one(path, sql, parameters=()):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute(sql, parameters).fetchone()
        return dict(row) if row is not None else None
    finally:
        con.close()


def run_tests():
    results = []

    def check(name, actual, expected):
        passed = actual == expected
        results.append(passed)
        print(f"{'PASS' if passed else 'FAIL'}  {name}")
        if not passed:
            print(f"      expected: {expected!r}")
            print(f"      actual:   {actual!r}")

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    temp_root = os.path.join(repo_root, ".local")
    os.makedirs(temp_root, exist_ok=True)
    db_paths = []
    try:
        empty_path = allocate_database(temp_root)
        db_paths.append(empty_path)
        idle_worker = ResearchWorker(
            StudyRepository(empty_path), config(), {}, "idle-worker", FrozenClock(NOW)
        )
        check("empty queue is idle", idle_worker.run_once(), "idle")

        version_path = allocate_database(temp_root)
        db_paths.append(version_path)
        version_repo = StudyRepository(version_path)
        legacy_run = create_run(version_repo, "legacy-read-only")
        version_calls = []
        version_config = SimpleNamespace(
            config_version="realtime-pipeline-v2-candidate-1",
            worker=config().worker,
        )

        def forbidden_legacy_handler(_context):
            version_calls.append("called")
            return StepResult({}, "screening")

        version_worker = ResearchWorker(
            version_repo,
            version_config,
            {"collecting": forbidden_legacy_handler},
            "v2-worker",
            FrozenClock(NOW),
        )
        check(
            "v2 worker ignores queued v1 run",
            version_worker.run_once(),
            "idle",
        )
        check("v1 handler is never called", version_calls, [])
        check(
            "v1 run remains queued",
            fetch_one(
                version_path,
                "SELECT status FROM study_runs WHERE id=?",
                (legacy_run["id"],),
            )["status"],
            "queued",
        )

        basic_path = allocate_database(temp_root)
        db_paths.append(basic_path)
        basic_repo = StudyRepository(basic_path)
        basic_run = create_run(basic_repo, "basic-worker")
        calls = []

        def collect(context):
            calls.append(context.run["current_step"])
            return StepResult({"cursor": "c1"}, "screening")

        basic_worker = ResearchWorker(
            basic_repo, config(), {"collecting": collect},
            "basic-worker", FrozenClock(NOW)
        )
        check("one step completes", basic_worker.run_once(), "completed")
        check("handler runs once", calls, ["collecting"])
        check(
            "checkpoint saved",
            basic_repo.get_step(basic_run["id"], "collecting")["checkpoint"],
            {"cursor": "c1"},
        )

        pause_checkpoint = {"schema_version": 4, "cursor": "safe"}
        pause_at = later(NOW, 30)
        retry_worker, retry_repo, retry_run, retry_path = build_worker_case(
            StepRetry(
                "source_temporarily_unavailable",
                pause_checkpoint,
                pause_at,
            ),
            temp_root,
        )
        db_paths.append(retry_path)
        check("step retry result", retry_worker.run_once(), "retry_wait")
        check(
            "step retry available_at",
            retry_repo.get_step(retry_run, "collecting")["available_at"],
            pause_at.replace("Z", ".000000Z"),
        )
        check(
            "step retry keeps run collecting",
            retry_repo.get_run_for_user(1, retry_run)["status"],
            "collecting",
        )

        action_worker, action_repo, action_run, action_path = build_worker_case(
            StepActionRequired(
                "provider_authorization_required",
                pause_checkpoint,
            ),
            temp_root,
        )
        db_paths.append(action_path)
        check(
            "action-required result",
            action_worker.run_once(),
            "action_required",
        )
        action_state = action_repo.get_run_for_user(1, action_run)
        check(
            "action-required keeps run collecting",
            action_state["status"],
            "collecting",
        )
        check(
            "action-required safe code",
            action_state["action_required_code"],
            "provider_authorization_required",
        )

        internal_worker, internal_repo, internal_run, internal_path = (
            build_worker_case(RuntimeError("broken invariant"), temp_root)
        )
        db_paths.append(internal_path)
        check("internal exception result", internal_worker.run_once(), "failed")
        check(
            "internal exception code",
            internal_repo.get_run_for_user(1, internal_run)["error_code"],
            "internal_failure",
        )

        corrupt_path = allocate_database(temp_root)
        db_paths.append(corrupt_path)
        corrupt_repo = StudyRepository(corrupt_path)
        corrupt_run = create_run(corrupt_repo, "corrupt-collecting-graph")
        closed_circuit = {
            "state": "closed",
            "open_round": 0,
            "next_probe_at": None,
            "probe_work_unit_hash": None,
            "transient_events": [],
        }
        corrupt_checkpoint = {
            "schema_version": 4,
            "direction_state": {
                "d1": {
                    "search_cursor": None,
                    "search_pages": 0,
                    "processed_post_ids": [],
                    "provider_calls": 0,
                    "usable_unique_personas": 0,
                    "source_exhausted": False,
                }
            },
            "post_state": {},
            "observed_account_ids": [],
            "candidate_profile_state": {},
            "provisional_persona_ids": [],
            "processed_post_count": 0,
            "comment_page_count": 0,
            "provider_calls_made": 0,
            "model_calls_made": 0,
            "recoverable_content_failure_count": 0,
            "safe_source_observation_count": 0,
            "stop_reason": None,
            "started_at": NOW,
            "direction_history": [
                {
                    "direction_id": "d1",
                    "keyword": "ghost comment",
                    "priority": 1,
                    "status": "active",
                }
            ],
            "work_unit_state": {
                "comments:d1:ghost-post:0": {
                    "kind": "comments",
                    "status": "ready",
                    "retry_cycle": 0,
                    "transient_failure_count": 0,
                    "next_retry_at": None,
                    "last_safe_failure_class": None,
                }
            },
            "provider_circuit_state": {
                "tikhub": dict(closed_circuit),
                "deepseek": dict(closed_circuit),
            },
            "expansion_round": 0,
            "planner_exhausted": False,
        }
        con = sqlite3.connect(corrupt_path)
        try:
            con.execute(
                "UPDATE study_steps SET checkpoint_json=? "
                "WHERE study_run_id=? AND step_name='collecting'",
                (
                    json.dumps(corrupt_checkpoint, sort_keys=True),
                    corrupt_run["id"],
                ),
            )
            con.commit()
        finally:
            con.close()

        def validate_collecting_graph(context):
            CollectionCheckpoint.from_dict(context.run["step"]["checkpoint"])
            raise AssertionError("corrupt graph must fail validation")

        corrupt_worker = ResearchWorker(
            corrupt_repo,
            config(),
            {"collecting": validate_collecting_graph},
            "corrupt-graph-worker",
            FrozenClock(NOW),
        )
        check(
            "corrupt collecting graph fails internally",
            corrupt_worker.run_once(),
            "failed",
        )
        check(
            "corrupt collecting graph keeps internal failure class",
            fetch_one(
                corrupt_path,
                "SELECT status,current_step,error_code FROM study_runs WHERE id=?",
                (corrupt_run["id"],),
            ),
            {
                "status": "failed",
                "current_step": "failed",
                "error_code": "internal_failure",
            },
        )
        check(
            "corrupt collecting graph publishes no report",
            fetch_one(
                corrupt_path,
                "SELECT COUNT(*) AS count FROM report_versions WHERE study_run_id=?",
                (corrupt_run["id"],),
            ),
            {"count": 0},
        )

        race_path = allocate_database(temp_root)
        db_paths.append(race_path)
        race_repo = StudyRepository(race_path)
        create_run(race_repo, "worker-race")
        race_calls = []
        race_lock = threading.Lock()
        race_handler_started = threading.Event()
        race_handler_release = threading.Event()

        def racing_handler(_context):
            with race_lock:
                race_calls.append("collecting")
            race_handler_started.set()
            if not race_handler_release.wait(timeout=5):
                raise AssertionError("race handler was not released")
            return StepResult({}, "screening")

        race_workers = [
            ResearchWorker(
                StudyRepository(race_path), config(), {"collecting": racing_handler},
                f"race-{index}", FrozenClock(NOW)
            )
            for index in range(2)
        ]
        race_results = []
        race_errors = []

        def run_first_racer():
            try:
                race_results.append(race_workers[0].run_once())
            except Exception as exc:
                race_errors.append(type(exc).__name__)

        race_thread = threading.Thread(target=run_first_racer)
        race_thread.start()
        check("first worker enters handler", race_handler_started.wait(timeout=5), True)
        race_results.append(race_workers[1].run_once())
        race_handler_release.set()
        race_thread.join(timeout=5)
        check("worker race threads finish", race_thread.is_alive(), False)
        check("worker race has no errors", race_errors, [])
        check("only one worker invokes handler", race_calls, ["collecting"])
        check("worker race returns one completion", sorted(race_results), ["completed", "idle"])

        resume_path = allocate_database(temp_root)
        db_paths.append(resume_path)
        resume_first = StudyRepository(resume_path)
        resume_run = create_run(resume_first, "completed-resume")
        resume_first.claim_next("first-process", NOW, 2)
        resume_first.complete_step(
            resume_run["id"], "collecting", {"cursor": "done"},
            "screening", later(NOW, 1)
        )
        resumed_calls = []

        def screen(_context):
            resumed_calls.append("screening")
            return StepResult({"screened": True}, "building_panel")

        resumed_worker = ResearchWorker(
            StudyRepository(resume_path), config(), {"screening": screen},
            "second-process", FrozenClock(later(NOW, 2))
        )
        check("restart after completed checkpoint", resumed_worker.run_once(), "completed")
        check("completed handler is skipped", resumed_calls, ["screening"])

        checkpoint_crash_path = allocate_database(temp_root)
        db_paths.append(checkpoint_crash_path)
        checkpoint_crash_first = StudyRepository(checkpoint_crash_path)
        checkpoint_crash_run = create_run(
            checkpoint_crash_first,
            "final-checkpoint-before-step-transition",
        )
        checkpoint_crash_first.claim_next("checkpoint-crash-first", NOW, 2)
        final_collection_checkpoint = {
            "schema_version": 4,
            "stop_reason": "evidence_exhausted",
            "planner_exhausted": True,
        }
        checkpoint_crash_first.save_step_checkpoint(
            checkpoint_crash_run["id"],
            "collecting",
            final_collection_checkpoint,
            later(NOW, 1),
        )
        checkpoint_crash_seen = []

        def finish_durable_collection(context):
            checkpoint_crash_seen.append(context.run["step"]["checkpoint"])
            return StepResult(context.run["step"]["checkpoint"], "screening")

        checkpoint_crash_worker = ResearchWorker(
            StudyRepository(checkpoint_crash_path),
            config(),
            {"collecting": finish_durable_collection},
            "checkpoint-crash-second",
            FrozenClock(later(NOW, 3)),
        )
        check(
            "restart after final checkpoint before step transition",
            checkpoint_crash_worker.run_once(),
            "completed",
        )
        check(
            "restart receives exact final collecting checkpoint",
            checkpoint_crash_seen,
            [final_collection_checkpoint],
        )
        check(
            "final checkpoint restart activates screening",
            fetch_one(
                checkpoint_crash_path,
                "SELECT status,current_step FROM study_runs WHERE id=?",
                (checkpoint_crash_run["id"],),
            ),
            {"status": "screening", "current_step": "screening"},
        )

        duplicate_path = allocate_database(temp_root)
        db_paths.append(duplicate_path)
        duplicate_repo = StudyRepository(duplicate_path)
        duplicate_run = create_run(duplicate_repo, "late-collecting-completion")
        duplicate_repo.claim_next("duplicate-worker", NOW, 10)
        stale_claim = duplicate_repo._claim_tokens[duplicate_run["id"]]
        duplicate_repo.complete_step(
            duplicate_run["id"],
            "collecting",
            {"cursor": "canonical"},
            "screening",
            later(NOW, 1),
        )
        duplicate_repo._claim_tokens[duplicate_run["id"]] = stale_claim
        duplicate_rejected = False
        try:
            duplicate_repo.complete_step(
                duplicate_run["id"],
                "collecting",
                {"cursor": "late-stale-result"},
                "screening",
                later(NOW, 2),
            )
        except LeaseOwnershipError:
            duplicate_rejected = True
        check(
            "late duplicate collecting completion is rejected",
            duplicate_rejected,
            True,
        )
        check(
            "late duplicate keeps screening active",
            fetch_one(
                duplicate_path,
                "SELECT status,current_step FROM study_runs WHERE id=?",
                (duplicate_run["id"],),
            ),
            {"status": "screening", "current_step": "screening"},
        )
        check(
            "late duplicate cannot overwrite canonical collecting checkpoint",
            duplicate_repo.get_step(duplicate_run["id"], "collecting")["checkpoint"],
            {"cursor": "canonical"},
        )

        retry_path = allocate_database(temp_root)
        db_paths.append(retry_path)
        retry_first = StudyRepository(retry_path)
        retry_run = create_run(retry_first, "checkpoint-retry")
        retry_first.claim_next("retry-first", NOW, 2)
        retry_first.mark_step_retry(
            retry_run["id"], "collecting", {"cursor": "saved"},
            later(NOW, 2), "timeout", later(NOW, 1)
        )
        seen_checkpoint = []

        def resumed_collect(context):
            seen_checkpoint.append(context.run["step"]["checkpoint"])
            return StepResult({"cursor": "finished"}, "screening")

        retry_worker = ResearchWorker(
            StudyRepository(retry_path), config(), {"collecting": resumed_collect},
            "retry-second", FrozenClock(later(NOW, 2))
        )
        check("due checkpoint resumes", retry_worker.run_once(), "completed")
        check("handler receives durable checkpoint", seen_checkpoint, [{"cursor": "saved"}])
        completed_retry_step = retry_first.get_step(retry_run["id"], "collecting")
        check("successful retry clears wait time", completed_retry_step["available_at"], None)
        check("successful retry clears old error", completed_retry_step["error_code"], None)
        check("successful retry records second attempt", completed_retry_step["attempt_count"], 2)
        check("successful retry clears run error", fetch_one(
            retry_path, "SELECT error_code FROM study_runs WHERE id=?", (retry_run["id"],)
        )["error_code"], None)

        cancel_path = allocate_database(temp_root)
        db_paths.append(cancel_path)
        cancel_repo = StudyRepository(cancel_path)
        cancel_run = create_run(cancel_repo, "cancel-before-handler")
        cancel_repo.request_cancel(1, cancel_run["id"], later(NOW, 1))
        cancel_calls = []
        cancel_worker = ResearchWorker(
            cancel_repo, config(), {"collecting": lambda _context: cancel_calls.append("called")},
            "cancel-worker", FrozenClock(later(NOW, 2))
        )
        check("queued cancellation is finalized", cancel_worker.run_once(), "cancelled")
        check("cancel starts no handler", cancel_calls, [])

        during_path = allocate_database(temp_root)
        db_paths.append(during_path)
        during_repo = StudyRepository(during_path)
        during_run = create_run(during_repo, "cancel-during-handler")
        cancel_requester = StudyRepository(during_path)

        def cancel_during(context):
            cancel_requester.request_cancel(1, context.run["id"], later(NOW, 1))
            return StepResult({"must_not_commit": True}, "screening")

        during_worker = ResearchWorker(
            during_repo, config(), {"collecting": cancel_during},
            "during-worker", FrozenClock(later(NOW, 1))
        )
        check("cancellation after atomic handler wins", during_worker.run_once(), "cancelled")
        check("cancelled result is not completed", during_repo.get_step(
            during_run["id"], "collecting"
        )["status"], "cancelled")

        boundary_path = allocate_database(temp_root)
        db_paths.append(boundary_path)
        boundary_repo = CancellingOnCompleteRepository(boundary_path)
        boundary_run = create_run(boundary_repo, "cancel-at-commit")
        boundary_worker = ResearchWorker(
            boundary_repo, config(),
            {"collecting": lambda _context: StepResult({"done": True}, "screening")},
            "boundary-worker", FrozenClock(later(NOW, 1))
        )
        check("cancel at commit boundary wins", boundary_worker.run_once(), "cancelled")
        check("boundary cancel stores no completion", boundary_repo.get_step(
            boundary_run["id"], "collecting"
        )["status"], "cancelled")

        before_gate_path = allocate_database(temp_root)
        db_paths.append(before_gate_path)
        before_gate_repo = CancelBeforeGateRepository(before_gate_path)
        before_gate_run = create_run(before_gate_repo, "cancel-before-gate-worker")
        before_gate_calls = []
        before_gate_worker = ResearchWorker(
            before_gate_repo, config(),
            {"collecting": lambda _context: before_gate_calls.append("called")},
            "before-gate-worker", FrozenClock(later(NOW, 1))
        )
        check("cancel before dispatch gate wins", before_gate_worker.run_once(), "cancelled")
        check("cancel before gate invokes hook", before_gate_repo.hook_called.is_set(), True)
        check("cancel before gate starts no handler", before_gate_calls, [])
        check("cancel before gate is terminal", fetch_one(
            before_gate_path, "SELECT status FROM study_runs WHERE id=?",
            (before_gate_run["id"],)
        )["status"], "cancelled")

        before_read_path = allocate_database(temp_root)
        db_paths.append(before_read_path)
        before_read_repo = CancelBeforeStepReadRepository(before_read_path)
        before_read_run = create_run(before_read_repo, "cancel-before-step-read")
        before_read_calls = []
        before_read_worker = ResearchWorker(
            before_read_repo, config(),
            {"collecting": lambda _context: before_read_calls.append("called")},
            "before-read-worker", FrozenClock(later(NOW, 1))
        )
        check("cancel before step read closes safely", before_read_worker.run_once(), "cancelled")
        check("cancel before step read invokes hook", before_read_repo.hook_called.is_set(), True)
        check("cancel before step read starts no handler", before_read_calls, [])
        check("cancel before step read is terminal", fetch_one(
            before_read_path, "SELECT status FROM study_runs WHERE id=?",
            (before_read_run["id"],)
        )["status"], "cancelled")

        after_gate_path = allocate_database(temp_root)
        db_paths.append(after_gate_path)
        after_gate_repo = CancelAfterGateRepository(after_gate_path)
        after_gate_run = create_run(after_gate_repo, "cancel-after-gate-worker")
        after_gate_calls = []

        def after_gate_handler(_context):
            after_gate_calls.append("called")
            return StepResult({"finished": True}, "screening")

        after_gate_worker = ResearchWorker(
            after_gate_repo, config(), {"collecting": after_gate_handler},
            "after-gate-worker", FrozenClock(later(NOW, 1))
        )
        check("cancel after dispatch gate closes safely", after_gate_worker.run_once(), "cancelled")
        check("cancel after gate invokes hook", after_gate_repo.hook_called.is_set(), True)
        check("cancel after gate allows in-flight handler", after_gate_calls, ["called"])
        check("cancel after gate does not advance", fetch_one(
            after_gate_path, "SELECT status,current_step FROM study_runs WHERE id=?",
            (after_gate_run["id"],)
        ), {"status": "cancelled", "current_step": "cancelled"})
        check(
            "cancel after gate keeps finished checkpoint",
            after_gate_repo.get_step(after_gate_run["id"], "collecting")["checkpoint"],
            {"finished": True},
        )

        temporary_path = allocate_database(temp_root)
        db_paths.append(temporary_path)
        temporary_repo = StudyRepository(temporary_path)
        temporary_run = create_run(temporary_repo, "temporary-error")

        def temporary_failure(_context):
            raise StepRetry(
                "source_temporarily_unavailable",
                {"cursor": "retry-safe"},
                later(NOW, 3),
            )

        temporary_worker = ResearchWorker(
            temporary_repo, config(poll_seconds=3), {"collecting": temporary_failure},
            "temporary-worker", FrozenClock(NOW)
        )
        check("explicit temporary pause waits for retry", temporary_worker.run_once(), "retry_wait")
        temporary_step = temporary_repo.get_step(temporary_run["id"], "collecting")
        check("retry time uses exact pause time", temporary_step["available_at"], later(NOW, 3).replace("Z", ".000000Z"))
        check("retry stores safe code only", temporary_step["error_code"], "source_temporarily_unavailable")

        retry_cancel_path = allocate_database(temp_root)
        db_paths.append(retry_cancel_path)
        retry_cancel_repo = CancelBeforeRetryRepository(retry_cancel_path)
        retry_cancel_run = create_run(retry_cancel_repo, "cancel-before-retry-commit")
        retry_cancel_worker = ResearchWorker(
            retry_cancel_repo, config(), {"collecting": temporary_failure},
            "retry-cancel-worker", FrozenClock(later(NOW, 1))
        )
        check("cancel before retry commit wins", retry_cancel_worker.run_once(), "cancelled")
        check("cancel before retry is terminal", fetch_one(
            retry_cancel_path, "SELECT status FROM study_runs WHERE id=?",
            (retry_cancel_run["id"],)
        )["status"], "cancelled")

        permanent_path = allocate_database(temp_root)
        db_paths.append(permanent_path)
        permanent_repo = StudyRepository(permanent_path)
        permanent_run = create_run(permanent_repo, "permanent-error")

        def permanent_failure(_context):
            raise ProviderError("authentication_failed", False, "authentication_failed")

        permanent_worker = ResearchWorker(
            permanent_repo, config(), {"collecting": permanent_failure},
            "permanent-worker", FrozenClock(NOW)
        )
        check("leaked provider error fails run", permanent_worker.run_once(), "failed")
        check("leaked provider error is an internal failure", fetch_one(
            permanent_path, "SELECT status,error_code FROM study_runs WHERE id=?",
            (permanent_run["id"],)
        ), {"status": "failed", "error_code": "internal_failure"})

        report_retry_path = allocate_database(temp_root)
        db_paths.append(report_retry_path)
        report_retry_repo = StudyRepository(report_retry_path)
        report_retry_run = create_run(report_retry_repo, "report-invalid-response")
        con = sqlite3.connect(report_retry_path)
        try:
            con.execute(
                "UPDATE study_runs SET status='synthesizing',"
                "current_step='synthesizing' WHERE id=?",
                (report_retry_run["id"],),
            )
            con.commit()
        finally:
            con.close()

        def invalid_report(_context):
            raise ProviderError("invalid_response", False, "invalid_response")

        report_retry_worker = ResearchWorker(
            report_retry_repo,
            config(),
            {"synthesizing": invalid_report},
            "report-retry-worker",
            FrozenClock(NOW),
        )
        check(
            "first invalid report response enters one bounded retry",
            report_retry_worker.run_once(),
            "retry_wait",
        )
        check(
            "report retry keeps the run in synthesis",
            fetch_one(
                report_retry_path,
                "SELECT status,current_step,error_code FROM study_runs WHERE id=?",
                (report_retry_run["id"],),
            ),
            {
                "status": "synthesizing",
                "current_step": "synthesizing",
                "error_code": "source_temporarily_unavailable",
            },
        )
        check(
            "report retry records exactly one completed attempt",
            fetch_one(
                report_retry_path,
                "SELECT status,attempt_count,error_code FROM study_steps "
                "WHERE study_run_id=? AND step_name='synthesizing'",
                (report_retry_run["id"],),
            ),
            {
                "status": "retry_wait",
                "attempt_count": 1,
                "error_code": "source_temporarily_unavailable",
            },
        )
        check(
            "second invalid report response stops after the bounded recovery",
            report_retry_worker.run_once(),
            "failed",
        )
        check(
            "exhausted report recovery has a stable domain error",
            fetch_one(
                report_retry_path,
                "SELECT status,current_step,error_code FROM study_runs WHERE id=?",
                (report_retry_run["id"],),
            ),
            {
                "status": "failed",
                "current_step": "failed",
                "error_code": "report_generation_failed",
            },
        )
        check(
            "failed report recovery cannot dispatch a third attempt",
            report_retry_worker.run_once(),
            "idle",
        )

        report_quota_path = allocate_database(temp_root)
        db_paths.append(report_quota_path)
        report_quota_repo = StudyRepository(report_quota_path)
        report_quota_run = create_run(report_quota_repo, "report-quota")
        con = sqlite3.connect(report_quota_path)
        try:
            con.execute(
                "UPDATE study_runs SET status='synthesizing',"
                "current_step='synthesizing' WHERE id=?",
                (report_quota_run["id"],),
            )
            con.commit()
        finally:
            con.close()

        def quota_limited_report(_context):
            raise ProviderError(
                "payment_or_quota_exhausted",
                False,
                "payment_or_quota_exhausted",
            )

        report_quota_worker = ResearchWorker(
            report_quota_repo,
            config(),
            {"synthesizing": quota_limited_report},
            "report-quota-worker",
            FrozenClock(NOW),
        )
        check(
            "report quota exhaustion enters the bounded evidence recovery",
            report_quota_worker.run_once(),
            "retry_wait",
        )
        check(
            "report quota recovery keeps frozen synthesis state",
            fetch_one(
                report_quota_path,
                "SELECT status,current_step,error_code FROM study_runs WHERE id=?",
                (report_quota_run["id"],),
            ),
            {
                "status": "synthesizing",
                "current_step": "synthesizing",
                "error_code": "source_temporarily_unavailable",
            },
        )

        domain_path = allocate_database(temp_root)
        db_paths.append(domain_path)
        domain_repo = StudyRepository(domain_path)
        domain_run = create_run(domain_repo, "domain-step-failure")
        domain_checkpoint = {
            "schema_version": 1,
            "panel_snapshot_id": "panel-empty",
            "target_size": 200,
            "actual_size": 0,
            "config_version": "realtime-pipeline-v1-candidate-1",
        }

        def domain_failure(_context):
            raise StepFailure("no_valid_persona", domain_checkpoint)

        domain_worker = ResearchWorker(
            domain_repo, config(), {"collecting": domain_failure},
            "domain-failure-worker", FrozenClock(NOW)
        )
        check("domain failure fails the run", domain_worker.run_once(), "failed")
        check("domain failure keeps its exact public code", fetch_one(
            domain_path, "SELECT status,error_code FROM study_runs WHERE id=?",
            (domain_run["id"],)
        ), {"status": "failed", "error_code": "no_valid_persona"})
        check(
            "domain failure keeps its exact checkpoint",
            domain_repo.get_step(domain_run["id"], "collecting")["checkpoint"],
            domain_checkpoint,
        )

        panel_boundary_path = allocate_database(temp_root)
        db_paths.append(panel_boundary_path)
        panel_boundary_repo = StudyRepository(panel_boundary_path)
        panel_boundary_run = create_run(
            panel_boundary_repo,
            "panel-boundary-failure",
        )
        panel_boundary_checkpoint = {
            "schema_version": 1,
            "source_step": "screening",
        }

        def panel_boundary_failure(_context):
            raise StepFailure(
                "required_persona_unavailable",
                panel_boundary_checkpoint,
            )

        panel_boundary_worker = ResearchWorker(
            panel_boundary_repo,
            config(),
            {"collecting": panel_boundary_failure},
            "panel-boundary-worker",
            FrozenClock(NOW),
        )
        check(
            "panel boundary failure fails the run",
            panel_boundary_worker.run_once(),
            "failed",
        )
        check(
            "panel boundary failure keeps its stable code",
            fetch_one(
                panel_boundary_path,
                "SELECT status,error_code FROM study_runs WHERE id=?",
                (panel_boundary_run["id"],),
            ),
            {
                "status": "failed",
                "error_code": "required_persona_unavailable",
            },
        )
        check(
            "panel boundary failure keeps its exact checkpoint",
            panel_boundary_repo.get_step(
                panel_boundary_run["id"],
                "collecting",
            )["checkpoint"],
            panel_boundary_checkpoint,
        )

        collection_failure_path = allocate_database(temp_root)
        db_paths.append(collection_failure_path)
        collection_failure_repo = StudyRepository(collection_failure_path)
        collection_failure_run = create_run(
            collection_failure_repo,
            "collection-technical-failure",
        )
        collection_failure_checkpoint = {
            "schema_version": 2,
            "query_plan": {"research_question": "fixture question"},
            "collection_checkpoint": {
                "schema_version": 3,
                "stop_reason": "technical_failure",
            },
        }

        def collection_failure(_context):
            raise StepFailure(
                "collection_technical_failure",
                collection_failure_checkpoint,
            )

        collection_failure_worker = ResearchWorker(
            collection_failure_repo,
            config(),
            {"collecting": collection_failure},
            "collection-failure-worker",
            FrozenClock(NOW),
        )
        check(
            "collection technical failure fails the run",
            collection_failure_worker.run_once(),
            "failed",
        )
        check(
            "collection technical failure keeps its stable code",
            fetch_one(
                collection_failure_path,
                "SELECT status,error_code FROM study_runs WHERE id=?",
                (collection_failure_run["id"],),
            ),
            {
                "status": "failed",
                "error_code": "collection_technical_failure",
            },
        )
        check(
            "collection technical failure keeps its exact checkpoint",
            collection_failure_repo.get_step(
                collection_failure_run["id"],
                "collecting",
            )["checkpoint"],
            collection_failure_checkpoint,
        )
        check(
            "collection technical failure never completes screening",
            collection_failure_repo.get_step(
                collection_failure_run["id"],
                "screening",
            ),
            None,
        )

        domain_cancel_path = allocate_database(temp_root)
        db_paths.append(domain_cancel_path)
        domain_cancel_repo = CancelBeforeFailedRepository(domain_cancel_path)
        domain_cancel_run = create_run(domain_cancel_repo, "domain-failure-cancel")
        domain_cancel_worker = ResearchWorker(
            domain_cancel_repo, config(), {"collecting": domain_failure},
            "domain-failure-cancel-worker", FrozenClock(later(NOW, 1))
        )
        check(
            "cancel still wins over a domain failure",
            domain_cancel_worker.run_once(),
            "cancelled",
        )
        check("domain failure cancellation is terminal", fetch_one(
            domain_cancel_path, "SELECT status FROM study_runs WHERE id=?",
            (domain_cancel_run["id"],)
        )["status"], "cancelled")

        failed_cancel_path = allocate_database(temp_root)
        db_paths.append(failed_cancel_path)
        failed_cancel_repo = CancelBeforeFailedRepository(failed_cancel_path)
        failed_cancel_run = create_run(failed_cancel_repo, "cancel-before-failed-commit")
        failed_cancel_worker = ResearchWorker(
            failed_cancel_repo, config(), {"collecting": permanent_failure},
            "failed-cancel-worker", FrozenClock(later(NOW, 1))
        )
        check("cancel before failed commit wins", failed_cancel_worker.run_once(), "cancelled")
        check("cancel before failed is terminal", fetch_one(
            failed_cancel_path, "SELECT status FROM study_runs WHERE id=?",
            (failed_cancel_run["id"],)
        )["status"], "cancelled")

        missing_cancel_path = allocate_database(temp_root)
        db_paths.append(missing_cancel_path)
        missing_cancel_repo = CancelBeforeFailedRepository(missing_cancel_path)
        missing_cancel_run = create_run(missing_cancel_repo, "cancel-before-missing-handler")
        missing_cancel_worker = ResearchWorker(
            missing_cancel_repo, config(), {},
            "missing-cancel-worker", FrozenClock(later(NOW, 1))
        )
        check("cancel before missing-handler failure wins", missing_cancel_worker.run_once(), "cancelled")
        check("missing-handler cancellation is terminal", fetch_one(
            missing_cancel_path, "SELECT status FROM study_runs WHERE id=?",
            (missing_cancel_run["id"],)
        )["status"], "cancelled")

        loop_path = allocate_database(temp_root)
        db_paths.append(loop_path)
        loop_stop = threading.Event()
        loop_repo = RunForeverCancelRepository(loop_path, loop_stop)
        create_run(loop_repo, "run-forever-cancel")
        loop_errors = []
        loop_worker = ResearchWorker(
            loop_repo, config(poll_seconds=0.05),
            {"collecting": lambda _context: StepResult({}, "screening")},
            "loop-worker", FrozenClock(later(NOW, 1))
        )

        def run_loop():
            try:
                loop_worker.run_forever(loop_stop)
            except Exception as exc:
                loop_errors.append(type(exc).__name__)

        loop_thread = threading.Thread(target=run_loop)
        loop_thread.start()
        loop_thread.join(timeout=0.5)
        loop_finished_without_rescue = not loop_thread.is_alive()
        loop_stop.set()
        loop_thread.join(timeout=2)
        check("run_forever cancellation returns", loop_finished_without_rescue, True)
        check("run_forever cancellation does not crash", loop_errors, [])

        advancing_path = allocate_database(temp_root)
        db_paths.append(advancing_path)
        advancing_repo = StudyRepository(advancing_path)
        advancing_run = create_run(advancing_repo, "single-clock-retry")

        def advancing_retry(_context):
            raise StepRetry(
                "source_temporarily_unavailable",
                {"cursor": "advancing-safe"},
                later(NOW, 60),
            )

        advancing_worker = ResearchWorker(
            advancing_repo, config(poll_seconds=2), {"collecting": advancing_retry},
            "advancing-worker", AdvancingClock(NOW, advance_seconds=2)
        )
        check("advancing clock retry waits", advancing_worker.run_once(), "retry_wait")
        advancing_step = advancing_repo.get_step(advancing_run["id"], "collecting")
        check(
            "retry availability is after persisted now",
            advancing_step["available_at"] > advancing_step["updated_at"],
            True,
        )

        heartbeat_path = allocate_database(temp_root)
        db_paths.append(heartbeat_path)
        heartbeat_repo = ObservingRepository(heartbeat_path)
        create_run(heartbeat_repo, "heartbeat-success")

        def long_handler(_context):
            if not heartbeat_repo.heartbeat_called.wait(timeout=2):
                raise AssertionError("heartbeat did not run")
            return StepResult({}, "screening")

        heartbeat_worker = ResearchWorker(
            heartbeat_repo, config(heartbeat_seconds=0.01), {"collecting": long_handler},
            "heartbeat-worker", FrozenClock(later(NOW, 1))
        )
        check("long handler completes with heartbeat", heartbeat_worker.run_once(), "completed")
        check("heartbeat executed", heartbeat_repo.heartbeat_called.is_set(), True)
        check("heartbeat thread joined", any(
            thread.is_alive() and thread.name.startswith("research-heartbeat-heartbeat-worker")
            for thread in threading.enumerate()
        ), False)

        rotation_path = allocate_database(temp_root)
        db_paths.append(rotation_path)
        rotation_repo = StudyRepository(rotation_path)
        rotation_run = create_run(rotation_repo, "heartbeat-token-rotation")
        rotation_lock = ControllableClaimLock()
        rotation_repo._claim_lock = rotation_lock
        reservation_finished = threading.Event()
        finalization_finished = threading.Event()
        rotation_results = []
        rotation_errors = []

        def provider_during_heartbeat(context):
            if not rotation_lock.heartbeat_acquired[0].wait(timeout=2):
                raise AssertionError("first heartbeat did not enter claim lock")
            reservation = context.repo.reserve_provider_attempt(
                context.run["id"], "heartbeat-race-call", "collecting",
                "fixture", "fetch", "heartbeat-race-hash", 1, later(NOW, 3)
            )
            reservation_finished.set()
            if not rotation_lock.heartbeat_acquired[1].wait(timeout=2):
                raise AssertionError("second heartbeat did not enter claim lock")
            context.repo.record_provider_attempt(
                context.run["id"], "heartbeat-race-call", "collecting",
                "fixture", "fetch", "heartbeat-race-hash", 1, "completed",
                later(NOW, 3), later(NOW, 5), now=later(NOW, 5), request_units=1
            )
            finalization_finished.set()
            return StepResult({"provider_call_id": reservation["id"]}, "screening")

        rotation_worker = ResearchWorker(
            rotation_repo,
            config(heartbeat_seconds=0.01),
            {"collecting": provider_during_heartbeat},
            "heartbeat-race-worker",
            AdvancingClock(NOW, advance_seconds=1),
        )

        def run_rotation_worker():
            try:
                rotation_results.append(rotation_worker.run_once())
            except Exception as exc:
                rotation_errors.append(type(exc).__name__)

        rotation_thread = threading.Thread(target=run_rotation_worker)
        rotation_thread.start()
        first_heartbeat_locked = rotation_lock.heartbeat_acquired[0].wait(timeout=2)
        check("heartbeat protects token rotation before reserve", first_heartbeat_locked, True)
        if first_heartbeat_locked:
            first_contender_waiting = rotation_lock.contender_attempted[0].wait(timeout=2)
            check("provider reserve reaches claim lock", first_contender_waiting, True)
            check("provider reserve blocks during heartbeat rotation", reservation_finished.is_set(), False)
        rotation_lock.heartbeat_release[0].set()
        check("provider reserve succeeds after heartbeat rotation", reservation_finished.wait(timeout=2), True)

        second_heartbeat_locked = rotation_lock.heartbeat_acquired[1].wait(timeout=2)
        check("heartbeat protects token rotation before finalize", second_heartbeat_locked, True)
        if second_heartbeat_locked:
            second_contender_waiting = rotation_lock.contender_attempted[1].wait(timeout=2)
            check("provider finalize reaches claim lock", second_contender_waiting, True)
            check("provider finalize blocks during heartbeat rotation", finalization_finished.is_set(), False)
        rotation_lock.heartbeat_release[1].set()
        rotation_thread.join(timeout=5)
        check("heartbeat/provider race thread finishes", rotation_thread.is_alive(), False)
        check("heartbeat/provider race has no errors", rotation_errors, [])
        check("heartbeat/provider race completes step", rotation_results, ["completed"])
        check("provider finalize succeeds after heartbeat rotation", finalization_finished.is_set(), True)
        check("heartbeat/provider race records one logical call", rotation_repo.count_provider_calls(
            rotation_run["id"]
        ), 1)
        rotation_usage = fetch_one(
            rotation_path,
            "SELECT COUNT(*) AS count,MIN(final_status) AS final_status,"
            "SUM(request_units) AS request_units FROM usage_ledger WHERE study_run_id=?",
            (rotation_run["id"],),
        )
        check("heartbeat/provider race records one finalized attempt", rotation_usage, {
            "count": 1, "final_status": "completed", "request_units": 1,
        })

        lost_path = allocate_database(temp_root)
        db_paths.append(lost_path)
        lost_repo = ObservingRepository(lost_path, heartbeat_succeeds=False)
        lost_run = create_run(lost_repo, "heartbeat-lost")

        def lost_handler(_context):
            if not lost_repo.heartbeat_called.wait(timeout=2):
                raise AssertionError("lost heartbeat did not run")
            return StepResult({"must_not_commit": True}, "screening")

        lost_worker = ResearchWorker(
            lost_repo, config(heartbeat_seconds=0.01), {"collecting": lost_handler},
            "lost-worker", FrozenClock(later(NOW, 1))
        )
        check("lost heartbeat reports failure", lost_worker.run_once(), "failed")
        check("lost heartbeat commits no result", lost_repo.get_step(
            lost_run["id"], "collecting"
        ), None)
        check("lost heartbeat leaves run recoverable", fetch_one(
            lost_path, "SELECT status,current_step FROM study_runs WHERE id=?",
            (lost_run["id"],)
        ), {"status": "collecting", "current_step": "collecting"})
        check("lost heartbeat thread joined", any(
            thread.is_alive() and thread.name.startswith("research-heartbeat-lost-worker")
            for thread in threading.enumerate()
        ), False)

        def make_synthesizing(path, run_id):
            con = sqlite3.connect(path)
            try:
                con.execute(
                    "UPDATE study_runs SET status='synthesizing',"
                    "current_step='synthesizing' WHERE id=?",
                    (run_id,),
                )
                con.commit()
            finally:
                con.close()

        def atomically_publish_report(context, repository, checkpoint):
            checkpoint_json = json.dumps(
                checkpoint, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            internal_json = json.dumps(
                {"internal_finding": "validated", "run_id": context.run["id"]},
                sort_keys=True,
                separators=(",", ":"),
            )
            projection_json = json.dumps(
                {"core_judgment": "Sanitized", "run_id": context.run["id"]},
                sort_keys=True,
                separators=(",", ":"),
            )
            con = sqlite3.connect(repository.db_path)
            try:
                con.execute("PRAGMA foreign_keys=ON")
                con.execute("BEGIN IMMEDIATE")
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
                    "VALUES(?,?,200,2,?,?)",
                    (
                        checkpoint["panel_snapshot_id"],
                        context.run["id"],
                        PLAN["config_version"],
                        NOW,
                    ),
                )
                con.execute(
                    "INSERT INTO user_reports("
                    "id,user_id,query,report_json,source_locale,source_hash,"
                    "localization_schema,created_at) VALUES(?,?,?,?,?,?,?,?)",
                    (
                        checkpoint["report_id"],
                        context.run["user_id"],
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
                        context.run["id"],
                        checkpoint["panel_snapshot_id"],
                        "en",
                        internal_json,
                        hashlib.sha256(internal_json.encode("utf-8")).hexdigest(),
                        NOW,
                    ),
                )
                updated = con.execute(
                    "UPDATE study_runs SET status='report_ready',current_step=NULL,"
                    "report_id=?,lease_owner=NULL,lease_expires_at=NULL,heartbeat_at=NULL "
                    "WHERE id=? AND status='synthesizing' AND current_step='synthesizing' "
                    "AND lease_owner=?",
                    (checkpoint["report_id"], context.run["id"], context.worker_id),
                )
                if updated.rowcount != 1:
                    raise AssertionError("fixture lost its claimed run")
                con.execute(
                    "INSERT INTO study_steps("
                    "id,study_run_id,step_name,status,idempotency_key,checkpoint_json,"
                    "attempt_count,created_at,updated_at) "
                    "VALUES(?,?,?,'completed',?,?,1,?,?)",
                    (
                        f"terminal-step-{context.run['id']}",
                        context.run["id"],
                        "synthesizing",
                        f"{context.run['id']}:synthesizing",
                        checkpoint_json,
                        NOW,
                        NOW,
                    ),
                )
                con.commit()
            finally:
                con.close()
            return StepResult(checkpoint, "report_ready")

        def forge_terminal_without_report_assets(context, repository, checkpoint):
            checkpoint_json = json.dumps(
                checkpoint, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            con = sqlite3.connect(repository.db_path)
            try:
                con.execute("BEGIN IMMEDIATE")
                con.execute(
                    "UPDATE study_runs SET status='report_ready',current_step=NULL,"
                    "report_id=?,lease_owner=NULL,lease_expires_at=NULL,heartbeat_at=NULL "
                    "WHERE id=?",
                    (checkpoint["report_id"], context.run["id"]),
                )
                con.execute(
                    "INSERT INTO study_steps("
                    "id,study_run_id,step_name,status,idempotency_key,checkpoint_json,"
                    "attempt_count,created_at,updated_at) "
                    "VALUES(?,?,?,'completed',?,?,1,?,?)",
                    (
                        f"forged-terminal-step-{context.run['id']}",
                        context.run["id"],
                        "synthesizing",
                        f"{context.run['id']}:synthesizing",
                        checkpoint_json,
                        NOW,
                        NOW,
                    ),
                )
                con.commit()
            finally:
                con.close()
            return StepResult(checkpoint, "report_ready")

        published_checkpoint = {
            "schema_version": 1,
            "panel_snapshot_id": "panel-1",
            "report_id": 123,
            "report_version_id": "report-version-1",
            "success_count": 2,
            "technical_failure_count": 1,
        }
        published_path = allocate_database(temp_root)
        db_paths.append(published_path)
        published_repo = StudyRepository(published_path)
        published_run = create_run(published_repo, "atomically-published")
        make_synthesizing(published_path, published_run["id"])
        published_worker = ResearchWorker(
            published_repo,
            config(),
            {"synthesizing": lambda context: atomically_publish_report(
                context, published_repo, published_checkpoint
            )},
            "published-worker",
            FrozenClock(NOW),
        )
        check(
            "worker accepts an exact atomically published terminal step",
            published_worker.run_once(),
            "completed",
        )
        check("atomically published run remains ready", fetch_one(
            published_path, "SELECT status,report_id FROM study_runs WHERE id=?",
            (published_run["id"],)
        ), {"status": "report_ready", "report_id": 123})

        published_lost_path = allocate_database(temp_root)
        db_paths.append(published_lost_path)
        published_lost_repo = ObservingRepository(
            published_lost_path, heartbeat_succeeds=False
        )
        published_lost_run = create_run(
            published_lost_repo, "atomically-published-lost-heartbeat"
        )
        make_synthesizing(published_lost_path, published_lost_run["id"])

        def publish_after_lost_heartbeat(context):
            if not published_lost_repo.heartbeat_called.wait(timeout=2):
                raise AssertionError("lost heartbeat did not run before publish")
            return atomically_publish_report(
                context, published_lost_repo, published_checkpoint
            )

        published_lost_worker = ResearchWorker(
            published_lost_repo,
            config(heartbeat_seconds=0.01),
            {"synthesizing": publish_after_lost_heartbeat},
            "published-lost-worker",
            FrozenClock(NOW),
        )
        check(
            "atomic terminal publish wins even when heartbeat reports lost",
            published_lost_worker.run_once(),
            "completed",
        )

        partial_path = allocate_database(temp_root)
        db_paths.append(partial_path)
        partial_repo = StudyRepository(partial_path)
        partial_run = create_run(partial_repo, "partial-terminal-publish")
        make_synthesizing(partial_path, partial_run["id"])

        def partial_terminal(context):
            con = sqlite3.connect(partial_path)
            try:
                con.execute(
                    "UPDATE study_runs SET status='report_ready',current_step=NULL,"
                    "report_id=123,lease_owner=NULL,lease_expires_at=NULL,heartbeat_at=NULL "
                    "WHERE id=?",
                    (context.run["id"],),
                )
                con.commit()
            finally:
                con.close()
            return StepResult(published_checkpoint, "report_ready")

        partial_worker = ResearchWorker(
            partial_repo, config(), {"synthesizing": partial_terminal},
            "partial-terminal-worker", FrozenClock(NOW)
        )
        try:
            partial_worker.run_once()
        except LeaseOwnershipError:
            partial_rejected = True
        else:
            partial_rejected = False
        check("worker rejects a partial terminal publish", partial_rejected, True)
        check(
            "partial terminal publish did not fabricate a completed step",
            partial_repo.get_step(partial_run["id"], "synthesizing"),
            None,
        )

        forged_path = allocate_database(temp_root)
        db_paths.append(forged_path)
        forged_repo = StudyRepository(forged_path)
        forged_run = create_run(forged_repo, "forged-terminal-publish")
        make_synthesizing(forged_path, forged_run["id"])
        forged_worker = ResearchWorker(
            forged_repo,
            config(),
            {
                "synthesizing": lambda context: forge_terminal_without_report_assets(
                    context, forged_repo, published_checkpoint
                )
            },
            "forged-terminal-worker",
            FrozenClock(NOW),
        )
        try:
            forged_worker.run_once()
        except LeaseOwnershipError:
            forged_rejected = True
        else:
            forged_rejected = False
        check(
            "worker rejects matching run and step without report assets",
            forged_rejected,
            True,
        )

        check("CLI once flag parses", parse_worker_args(["--once"]).once, True)
        check("CLI defaults to loop", parse_worker_args([]).once, False)
        check(
            "M1 registry probe without repository stays disabled",
            _load_handler_registry(config()),
            None,
        )

        cli_path = allocate_database(temp_root)
        db_paths.append(cli_path)
        cli_repo = StudyRepository(cli_path)
        cli_run = create_run(cli_repo, "cli-fail-closed")
        production_config = PipelineConfig.load()
        production_plan = {
            "research_question": "CLI verifies real handler preconditions",
            "output_locale": "en",
            "target_constraints": [],
            "required_persona_ids": [],
            "config_version": production_config.config_version,
        }
        con = sqlite3.connect(cli_path)
        try:
            con.execute(
                "UPDATE study_runs SET status='building_panel',"
                "current_step='building_panel',execution_mode='production',"
                "plan_json=?,config_version=? WHERE id=?",
                (
                    json.dumps(production_plan, sort_keys=True),
                    production_config.config_version,
                    cli_run["id"],
                ),
            )
            con.commit()
        finally:
            con.close()
        prior_app_db = os.environ.get("APP_DB")
        os.environ["APP_DB"] = cli_path
        try:
            with mock.patch.object(
                PipelineConfig,
                "load_runtime",
                wraps=PipelineConfig.load_runtime,
            ) as runtime_config_loader:
                cli_exit = worker_main(["--once"])
        finally:
            if prior_app_db is None:
                os.environ.pop("APP_DB", None)
            else:
                os.environ["APP_DB"] = prior_app_db
        check(
            "CLI loads the runtime-selected pipeline config",
            runtime_config_loader.call_count,
            1,
        )
        check("complete production registry runs through CLI", cli_exit, 0)
        check("real handler fails closed without completed screening assets", fetch_one(
            cli_path,
            "SELECT status,current_step,lease_owner,error_code FROM study_runs WHERE id=?",
            (cli_run["id"],),
        ), {
            "status": "failed",
            "current_step": "failed",
            "lease_owner": None,
            "error_code": "internal_failure",
        })
    finally:
        gc.collect()
        for db_path in db_paths:
            for suffix in ("", "-wal", "-shm"):
                target = db_path + suffix
                if os.path.exists(target):
                    os.remove(target)

    gc.collect()
    print(f"\n{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(run_tests())
