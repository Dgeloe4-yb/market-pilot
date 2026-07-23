# -*- coding: utf-8 -*-
"""M1 fixture lifecycle acceptance tests. Run with: python test_research_m1_e2e.py"""

import gc
import json
import os
import sqlite3
import sys
import tempfile
from collections import Counter
from types import SimpleNamespace

from research.config import PipelineConfig
from research.pipeline import StepContext
from research.repository import StudyRepository
from research.schema import apply_research_migrations
from research.worker import (
    ResearchWorker,
    WorkerConfigurationError,
    _load_handler_registry,
    build_fixture_handlers,
)


NOW = "2026-07-22T12:00:00Z"
PLAN = {
    "question": "M1 lifecycle fixture",
    "sources": ["fixture"],
    "config_version": "realtime-pipeline-v1-candidate-1",
}
STEPS = (
    "collecting",
    "screening",
    "building_panel",
    "answering",
    "synthesizing",
)
EXPECTED_STATUSES = (
    "queued",
    "collecting",
    "screening",
    "building_panel",
    "answering",
    "synthesizing",
    "report_ready",
)
TERMINAL = {"report_ready", "cancelled", "failed"}
MAX_PROGRESS_ATTEMPTS = 7


class ProgressionError(AssertionError):
    """Raised when a fixture run cannot reach its expected persisted status."""


class FrozenClock:
    def now(self):
        return NOW


def create_database(path):
    """Start from an empty SQLite file and apply migration 001."""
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
            "VALUES(1,'m1-e2e@example.invalid','fixture',1,?)",
            (NOW,),
        )
        con.commit()
        apply_research_migrations(con)
    finally:
        con.close()


def allocate_database(temp_root, name):
    descriptor, path = tempfile.mkstemp(
        prefix=f"mp-m1-e2e-{name}-", suffix=".db", dir=temp_root
    )
    os.close(descriptor)
    create_database(path)
    return path


def create_run(repo, key, mode="fixture"):
    draft = repo.create_draft(1, f"query {key}", NOW)
    con = sqlite3.connect(repo.db_path)
    try:
        con.execute(
            "UPDATE study_drafts SET status='plan_ready',plan_json=?,updated_at=? "
            "WHERE id=?",
            (
                json.dumps(
                    PLAN,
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
    return repo.confirm_draft(1, draft["id"], PLAN, key, mode, NOW)


def fetch_all(path, sql, parameters=()):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in con.execute(sql, parameters).fetchall()]
    finally:
        con.close()


def observed_fixture_handlers(repo, calls, claimed_statuses):
    handlers = build_fixture_handlers(calls.append)

    def observe(handler):
        def wrapped(context):
            persisted = repo.get_run_for_user(1, context.run["id"])
            if persisted["status"] != context.run["status"]:
                raise AssertionError(
                    "handler context does not match the persisted claimed status"
                )
            claimed_statuses.append(persisted["status"])
            return handler(context)

        return wrapped

    return {step: observe(handler) for step, handler in handlers.items()}


def persisted_history(initial_status, claimed_statuses, rounds):
    history = [initial_status]
    for claimed_status, round_result in zip(claimed_statuses, rounds, strict=True):
        for status in (claimed_status, round_result["status"]):
            if history[-1] != status:
                history.append(status)
    return tuple(history)


def advance_until_status(worker, repo, run_id, target_status):
    """Advance with a fixed bound and return every persisted post-run status."""
    initial = repo.get_run_for_user(1, run_id)
    if initial is None:
        raise ProgressionError(f"run {run_id!r} is not visible to its fixture owner")
    rounds = []

    def fail(reason):
        statuses = [initial["status"], *(item["status"] for item in rounds)]
        outcomes = [item["outcome"] for item in rounds]
        raise ProgressionError(
            f"{reason}; target={target_status!r}; attempts={len(rounds)}; "
            f"recent_statuses={statuses!r}; recent_outcomes={outcomes!r}"
        )

    if initial["status"] == target_status:
        return {"initial_status": initial["status"], "rounds": rounds}
    if initial["status"] in TERMINAL:
        fail("run reached an unexpected terminal status before advancing")

    for _ in range(MAX_PROGRESS_ATTEMPTS):
        outcome = worker.run_once()
        persisted = repo.get_run_for_user(1, run_id)
        if persisted is None:
            fail("run disappeared after worker invocation")
        rounds.append({"outcome": outcome, "status": persisted["status"]})
        if persisted["status"] == target_status:
            return {"initial_status": initial["status"], "rounds": rounds}
        if persisted["status"] in TERMINAL:
            fail("run reached an unexpected terminal status")
        if outcome in {"idle", "failed", "cancelled", "retry_wait"}:
            fail("worker stopped progressing before the target status")

    fail("run exceeded the fixed fixture progression bound")


def assert_fixture_mode_guard(handler, mode):
    context = StepContext(
        run={"execution_mode": mode},
        plan=PLAN,
        config=PipelineConfig.load(),
        repo=SimpleNamespace(),
        worker_id="guard-check",
    )
    try:
        handler(context)
    except WorkerConfigurationError:
        return True
    return False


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
    local_root = os.path.join(repo_root, ".local")
    os.makedirs(local_root, exist_ok=True)
    db_paths = []
    try:
        config = PipelineConfig.load()
        guard_calls = []
        explicit_handlers = build_fixture_handlers(guard_calls.append)
        check("fixture handlers cover every M1 step", tuple(explicit_handlers), STEPS)
        check("default registry remains disabled", _load_handler_registry(config), None)
        check(
            "integration cannot execute fixture handler",
            assert_fixture_mode_guard(explicit_handlers["collecting"], "integration"),
            True,
        )
        check(
            "production cannot execute fixture handler",
            assert_fixture_mode_guard(explicit_handlers["collecting"], "production"),
            True,
        )
        check("rejected modes record no fixture call", guard_calls, [])

        class StuckWorker:
            def run_once(self):
                return "completed"

        class StuckRepository:
            def get_run_for_user(self, _user_id, _run_id):
                return {"status": "collecting"}

        try:
            advance_until_status(
                StuckWorker(), StuckRepository(), "stuck-run", "report_ready"
            )
        except ProgressionError as exc:
            stuck_diagnostic = str(exc)
        else:
            stuck_diagnostic = ""
        check("stuck worker fails at the fixed bound", "attempts=7" in stuck_diagnostic, True)
        check("stuck diagnostic names target", "target='report_ready'" in stuck_diagnostic, True)
        check("stuck diagnostic includes statuses", "collecting" in stuck_diagnostic, True)
        check("stuck diagnostic includes outcomes", "completed" in stuck_diagnostic, True)

        lifecycle_path = allocate_database(local_root, "lifecycle")
        db_paths.append(lifecycle_path)
        lifecycle_repo = StudyRepository(lifecycle_path)
        lifecycle_run = create_run(lifecycle_repo, "m1-lifecycle-0001")
        lifecycle_calls = []
        lifecycle_claimed_statuses = []
        lifecycle_worker = ResearchWorker(
            lifecycle_repo,
            config,
            observed_fixture_handlers(
                lifecycle_repo, lifecycle_calls, lifecycle_claimed_statuses
            ),
            "m1-lifecycle-worker",
            FrozenClock(),
        )
        lifecycle_trace = advance_until_status(
            lifecycle_worker, lifecycle_repo, lifecycle_run["id"], "report_ready"
        )
        lifecycle_final = lifecycle_repo.get_run_for_user(1, lifecycle_run["id"])
        lifecycle_steps = fetch_all(
            lifecycle_path,
            "SELECT step_name,status,checkpoint_json,attempt_count FROM study_steps "
            "WHERE study_run_id=? ORDER BY created_at,rowid",
            (lifecycle_run["id"],),
        )
        check(
            "lifecycle processes one step per claim",
            [round_result["outcome"] for round_result in lifecycle_trace["rounds"]],
            ["completed"] * 5,
        )
        check(
            "lifecycle status history is exact",
            persisted_history(
                lifecycle_run["status"],
                lifecycle_claimed_statuses,
                lifecycle_trace["rounds"],
            ),
            EXPECTED_STATUSES,
        )
        check("every fixture handler runs exactly once", Counter(lifecycle_calls), Counter(STEPS))
        check(
            "all durable checkpoints are complete",
            [
                (
                    row["step_name"],
                    row["status"],
                    json.loads(row["checkpoint_json"]),
                    row["attempt_count"],
                )
                for row in lifecycle_steps
            ],
            [
                (step, "completed", {"execution_mode": "fixture", "step": step}, 1)
                for step in STEPS
            ],
        )
        check("lifecycle creates no provider calls", lifecycle_repo.count_provider_calls(lifecycle_run["id"]), 0)
        check(
            "ready run releases lease and has no error",
            {
                key: lifecycle_final[key]
                for key in (
                    "status",
                    "current_step",
                    "lease_owner",
                    "lease_expires_at",
                    "heartbeat_at",
                    "error_code",
                )
            },
            {
                "status": "report_ready",
                "current_step": "report_ready",
                "lease_owner": None,
                "lease_expires_at": None,
                "heartbeat_at": None,
                "error_code": None,
            },
        )

        cancel_path = allocate_database(local_root, "cancel")
        db_paths.append(cancel_path)
        cancel_repo = StudyRepository(cancel_path)
        cancel_run = create_run(cancel_repo, "m1-cancel-0001")
        cancel_calls = []
        cancel_worker = ResearchWorker(
            cancel_repo,
            config,
            build_fixture_handlers(cancel_calls.append),
            "m1-cancel-worker",
            FrozenClock(),
        )
        cancel_pre_trace = advance_until_status(
            cancel_worker, cancel_repo, cancel_run["id"], "answering"
        )
        check(
            "pre-cancel steps complete",
            [round_result["outcome"] for round_result in cancel_pre_trace["rounds"]],
            ["completed"] * 3,
        )
        cancel_repo.request_cancel(1, cancel_run["id"], NOW)
        cancel_trace = advance_until_status(
            cancel_worker, cancel_repo, cancel_run["id"], "cancelled"
        )
        check(
            "cancel is finalized before answering handler",
            [round_result["outcome"] for round_result in cancel_trace["rounds"]],
            ["cancelled"],
        )
        cancel_final = cancel_repo.get_run_for_user(1, cancel_run["id"])
        check(
            "cancel invokes no answering or synthesis handler",
            Counter(cancel_calls),
            Counter(("collecting", "screening", "building_panel")),
        )
        check("cancel reaches terminal state", cancel_final["status"], "cancelled")
        check("cancelled run releases lease", cancel_final["lease_owner"], None)
        check("cancelled run creates no provider calls", cancel_repo.count_provider_calls(cancel_run["id"]), 0)

        recovery_path = allocate_database(local_root, "recovery")
        db_paths.append(recovery_path)
        first_repo = StudyRepository(recovery_path)
        recovery_run = create_run(first_repo, "m1-recovery-0001")
        recovery_calls = []
        first_worker = ResearchWorker(
            first_repo,
            config,
            build_fixture_handlers(recovery_calls.append),
            "m1-first-process",
            FrozenClock(),
        )
        first_trace = advance_until_status(
            first_worker, first_repo, recovery_run["id"], "building_panel"
        )
        check(
            "first process completes through screening",
            [round_result["outcome"] for round_result in first_trace["rounds"]],
            ["completed"] * 2,
        )
        check(
            "restart boundary is building_panel",
            first_repo.get_run_for_user(1, recovery_run["id"])["status"],
            "building_panel",
        )
        del first_worker
        del first_repo
        second_repo = StudyRepository(recovery_path)
        second_worker = ResearchWorker(
            second_repo,
            config,
            build_fixture_handlers(recovery_calls.append),
            "m1-second-process",
            FrozenClock(),
        )
        recovery_trace = advance_until_status(
            second_worker, second_repo, recovery_run["id"], "report_ready"
        )
        recovery_final = second_repo.get_run_for_user(1, recovery_run["id"])
        check(
            "second process resumes remaining steps",
            [round_result["outcome"] for round_result in recovery_trace["rounds"]],
            ["completed"] * 3,
        )
        check("completed pre-restart handlers are not repeated", Counter(recovery_calls), Counter(STEPS))
        check("recovered run reaches ready", recovery_final["status"], "report_ready")
        check("recovered run creates no provider calls", second_repo.count_provider_calls(recovery_run["id"]), 0)
    finally:
        gc.collect()
        for db_path in db_paths:
            for suffix in ("", "-wal", "-shm"):
                target = db_path + suffix
                if os.path.exists(target):
                    os.remove(target)

    print(f"\n{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(run_tests())
