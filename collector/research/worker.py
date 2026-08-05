"""Independent, lease-backed worker for persistent research steps."""

from __future__ import annotations

import argparse
import logging
import os
import threading
import traceback
import uuid
from datetime import datetime, timedelta, timezone
from typing import Callable, Literal, Sequence

from .config import PipelineConfig
from .errors import ProviderError
from .pipeline import (
    StepActionRequired,
    StepContext,
    StepFailure,
    StepHandler,
    StepRetry,
    StepResult,
    validate_step_result,
)
from .repository import (
    LeaseOwnershipError,
    LocalizationSourceIntegrityError,
    StudyRepository,
)
from .state import InvalidTransition


WorkerResult = Literal[
    "idle",
    "completed",
    "cancelled",
    "retry_wait",
    "action_required",
    "failed",
]
_LOGGER = logging.getLogger(__name__)
_PRODUCTION_STEP_NAMES = frozenset(
    {"collecting", "screening", "building_panel", "answering", "synthesizing"}
)
_REPORT_RECOVERY_PROVIDER_CODES = frozenset(
    {
        "timeout",
        "rate_limited",
        "payment_or_quota_exhausted",
        "hard_budget_exhausted",
        "provider_unavailable",
        "invalid_response",
        "content_unavailable",
    }
)


class WorkerConfigurationError(RuntimeError):
    """Raised before claiming work when no handler registry is configured."""


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)


class _HeartbeatLoop:
    def __init__(self, repo, run_id, worker_id, clock, interval, lease_seconds):
        self.repo = repo
        self.run_id = run_id
        self.worker_id = worker_id
        self.clock = clock
        self.interval = interval
        self.lease_seconds = lease_seconds
        self.stop_event = threading.Event()
        self.lost_event = threading.Event()
        self.thread = threading.Thread(
            target=self._run,
            name=f"research-heartbeat-{worker_id}-{run_id}",
            daemon=True,
        )

    def start(self) -> None:
        self.thread.start()

    def _run(self) -> None:
        while not self.stop_event.wait(self.interval):
            try:
                renewed = self.repo.heartbeat(
                    self.run_id,
                    self.worker_id,
                    self.clock.now(),
                    self.lease_seconds,
                )
            except Exception:
                renewed = False
            if not renewed:
                self.lost_event.set()
                return

    def stop_and_join(self) -> bool:
        self.stop_event.set()
        self.thread.join()
        return not self.lost_event.is_set()


class _LocalizationHeartbeatLoop(_HeartbeatLoop):
    def _run(self) -> None:
        while not self.stop_event.wait(self.interval):
            try:
                renewed = self.repo.heartbeat_localization(
                    self.run_id,
                    self.worker_id,
                    self.clock.now(),
                    self.lease_seconds,
                )
            except Exception:
                renewed = False
            if not renewed:
                self.lost_event.set()
                return


class ResearchWorker:
    def __init__(
        self,
        repo,
        config,
        handlers,
        worker_id,
        clock=None,
        localization_model_client_factory=None,
    ):
        self.repo = repo
        self.config = config
        self.handlers: dict[str, StepHandler] = dict(handlers)
        self.worker_id = worker_id
        self.clock = clock or SystemClock()
        self.localization_model_client_factory = (
            localization_model_client_factory
            or self._default_localization_model_client
        )

    def _default_localization_model_client(self, run_id, stage):
        from .model_client import ModelClient

        return ModelClient(
            repository=self.repo,
            config=self.config,
            study_run_id=run_id,
            stage=stage,
            now=self.clock.now,
        )

    def run_once(self) -> WorkerResult:
        now = self.clock.now()
        run = self.repo.claim_next(
            self.worker_id,
            now,
            self.config.worker.lease_seconds,
            getattr(self.config, "config_version", None),
        )
        if run is None:
            return self._run_localization_once()
        if self.repo.is_cancel_requested(run["id"]):
            self.repo.mark_cancelled(run["id"], self.worker_id, self.clock.now())
            return "cancelled"

        step = self.repo.next_incomplete_step(
            run["id"], self.worker_id, self.clock.now()
        )
        if step is None:
            self.repo.mark_step_failed(
                run["id"], run["current_step"], {}, "missing_step", self.clock.now()
            )
            return "failed"
        handler = self.handlers.get(step["step_name"])
        if handler is None:
            outcome = self.repo.mark_step_failed(
                run["id"], step["step_name"],
                step["checkpoint"] or {}, "handler_unavailable", self.clock.now()
            )
            return "cancelled" if outcome["status"] == "cancelled" else "failed"

        authorized = self.repo.authorize_step_start(
            run["id"], step["step_name"], self.worker_id, self.clock.now()
        )
        if not authorized:
            self.repo.mark_cancelled(run["id"], self.worker_id, self.clock.now())
            return "cancelled"

        context_run = dict(run)
        context_run["step"] = step
        context = StepContext(
            run=context_run,
            plan=run["plan"],
            config=self.config,
            repo=self.repo,
            worker_id=self.worker_id,
        )
        heartbeat = _HeartbeatLoop(
            self.repo,
            run["id"],
            self.worker_id,
            self.clock,
            self.config.worker.heartbeat_seconds,
            self.config.worker.lease_seconds,
        )
        heartbeat.start()
        result = None
        failure = None
        try:
            result = handler(context)
            result = validate_step_result(context, result)
        except BaseException as exc:
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            if not isinstance(
                exc,
                (ProviderError, StepRetry, StepActionRequired, StepFailure),
            ):
                frames = traceback.extract_tb(exc.__traceback__)[-8:]
                safe_stack = " <- ".join(
                    f"{os.path.basename(frame.filename)}:{frame.lineno}:{frame.name}"
                    for frame in frames
                )
                _LOGGER.error(
                    "unhandled research step exception run_id=%s step=%s "
                    "type=%s stack=%s",
                    run["id"],
                    step["step_name"],
                    type(exc).__name__,
                    safe_stack,
                )
            failure = exc
        finally:
            lease_retained = heartbeat.stop_and_join()

        if (
            failure is None
            and result is not None
            and step["step_name"] == "synthesizing"
            and result.next_status == "report_ready"
            and self.repo.is_atomically_published_report(
                run["id"], run["user_id"], result.checkpoint
            )
        ):
            return "completed"
        if not lease_retained:
            return "failed"
        if failure is not None:
            if (
                isinstance(failure, ProviderError)
                and failure.code in _REPORT_RECOVERY_PROVIDER_CODES
                and step["step_name"] == "synthesizing"
            ):
                checkpoint = _latest_durable_checkpoint(
                    self.repo,
                    run["id"],
                    step["step_name"],
                    step["checkpoint"] or {},
                )
                if step.get("attempt_count", 0) == 0:
                    now = self.clock.now()
                    outcome = self.repo.mark_step_retry(
                        run["id"],
                        step["step_name"],
                        checkpoint,
                        now,
                        "source_temporarily_unavailable",
                        now,
                    )
                    if outcome["status"] == "cancelled":
                        return "cancelled"
                    return "retry_wait"
                if step.get("attempt_count") == 1:
                    outcome = self.repo.mark_step_failed(
                        run["id"],
                        step["step_name"],
                        checkpoint,
                        "report_generation_failed",
                        self.clock.now(),
                    )
                    return (
                        "cancelled"
                        if outcome["status"] == "cancelled"
                        else "failed"
                    )
            if isinstance(failure, StepRetry):
                outcome = self.repo.mark_step_retry(
                    run["id"],
                    step["step_name"],
                    failure.checkpoint,
                    failure.available_at,
                    failure.public_code,
                    self.clock.now(),
                )
                if outcome["status"] == "cancelled":
                    return "cancelled"
                return "retry_wait"
            if isinstance(failure, StepActionRequired):
                outcome = self.repo.mark_step_action_required(
                    run["id"],
                    step["step_name"],
                    failure.checkpoint,
                    failure.public_code,
                    self.clock.now(),
                )
                if outcome["status"] == "cancelled":
                    return "cancelled"
                return "action_required"
            if isinstance(failure, StepFailure):
                outcome = self.repo.mark_step_failed(
                    run["id"],
                    step["step_name"],
                    failure.checkpoint,
                    failure.public_code,
                    self.clock.now(),
                )
                return "cancelled" if outcome["status"] == "cancelled" else "failed"
            outcome = self.repo.mark_step_failed(
                run["id"],
                step["step_name"],
                _latest_durable_checkpoint(
                    self.repo,
                    run["id"],
                    step["step_name"],
                    step["checkpoint"] or {},
                ),
                "internal_failure",
                self.clock.now(),
            )
            return "cancelled" if outcome["status"] == "cancelled" else "failed"

        try:
            outcome = self.repo.complete_step(
                run["id"], step["step_name"], result.checkpoint,
                result.next_status, self.clock.now()
            )
        except (InvalidTransition, LeaseOwnershipError):
            if not self.repo.is_cancel_requested(run["id"]):
                raise
            self.repo.mark_cancelled(run["id"], self.worker_id, self.clock.now())
            return "cancelled"
        return "cancelled" if outcome["status"] == "cancelled" else "completed"

    def _run_localization_once(self) -> WorkerResult:
        job = self.repo.claim_next_localization(
            self.worker_id, self.clock.now(), self.config.worker.lease_seconds
        )
        if job is None:
            return "idle"
        if job.get("integrity_error") == "source_integrity_failed":
            return "failed"
        heartbeat = _LocalizationHeartbeatLoop(
            self.repo,
            job["localization_id"],
            self.worker_id,
            self.clock,
            self.config.worker.heartbeat_seconds,
            self.config.worker.lease_seconds,
        )
        heartbeat.start()
        localized = None
        failure = None
        try:
            from api.report_localization import localize_m3_with_model

            model_client = self.localization_model_client_factory(
                job["study_run_id"], "report_localization"
            )
            localized = localize_m3_with_model(
                job["report"],
                job["target_locale"],
                model_client,
                job["job_key"],
                self.config.model.report_max_tokens,
            )
        except BaseException as exc:
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            failure = exc
        finally:
            lease_retained = heartbeat.stop_and_join()
        if not lease_retained:
            return "failed"
        if failure is not None:
            if isinstance(failure, LocalizationSourceIntegrityError):
                return "failed"
            error_code = (
                "validation_failed"
                if isinstance(failure, (TypeError, ValueError))
                else "translator_failed"
            )
            self.repo.fail_localization(
                job["localization_id"],
                self.worker_id,
                error_code,
                self.clock.now(),
            )
            return "failed"
        published = self.repo.complete_localization(
            job["localization_id"],
            self.worker_id,
            localized,
            self.clock.now(),
        )
        return "completed" if published["status"] == "ready" else "failed"

    def run_forever(self, stop_event=None) -> None:
        stop_event = stop_event or threading.Event()
        while not stop_event.is_set():
            result = self.run_once()
            if result == "idle":
                stop_event.wait(self.config.worker.poll_seconds)


def _time_after(value, seconds):
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        parsed = datetime.fromisoformat(
            value[:-1] + "+00:00" if value.endswith("Z") else value
        )
    else:
        raise ValueError("clock.now() must return an aware datetime or ISO-8601 string")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("clock.now() must include a timezone offset")
    return parsed.astimezone(timezone.utc) + timedelta(seconds=seconds)


def _latest_durable_checkpoint(
    repo,
    run_id,
    step_name,
    fallback,
) -> dict:
    latest_step = repo.get_step(run_id, step_name)
    if (
        latest_step is not None
        and isinstance(latest_step.get("checkpoint"), dict)
    ):
        return latest_step["checkpoint"]
    return fallback if isinstance(fallback, dict) else {}


def parse_worker_args(argv: Sequence[str] | None = None):
    parser = argparse.ArgumentParser(description="Run the Market Pilot research worker")
    parser.add_argument(
        "--once", action="store_true", help="claim and process at most one study step"
    )
    return parser.parse_args(argv)


_FIXTURE_TRANSITIONS = (
    ("collecting", "screening"),
    ("screening", "building_panel"),
    ("building_panel", "answering"),
    ("answering", "synthesizing"),
    ("synthesizing", "report_ready"),
)


def build_fixture_handlers(
    on_step: Callable[[str], None] | None = None,
) -> dict[str, StepHandler]:
    """Build deterministic M1 handlers only when a caller explicitly requests them."""

    def build(step_name: str, next_status: str) -> StepHandler:
        def handle(context: StepContext) -> StepResult:
            if context.run.get("execution_mode") != "fixture":
                raise WorkerConfigurationError(
                    "fixture handlers require execution_mode='fixture'"
                )
            if on_step is not None:
                on_step(step_name)
            return StepResult(
                {"execution_mode": "fixture", "step": step_name},
                next_status,
            )

        return handle

    return {
        step_name: build(step_name, next_status)
        for step_name, next_status in _FIXTURE_TRANSITIONS
    }


def _load_handler_registry(config, *, repo=None, clock=None):
    """Load production handlers only after durable dependencies exist."""
    if repo is None:
        return None
    from .handlers import build_default_dependencies, build_handlers

    resolved_clock = clock or SystemClock()
    return build_handlers(
        build_default_dependencies(repo, config, resolved_clock)
    )


def _build_worker(handler_registry=None) -> ResearchWorker:
    pipeline_config = PipelineConfig.load_runtime()
    from api import db

    db.init_db()
    repo = StudyRepository(db.DB_PATH)
    clock = SystemClock()
    handlers = (
        handler_registry
        if handler_registry is not None
        else _load_handler_registry(
            pipeline_config, repo=repo, clock=clock
        )
    )
    if handler_registry is None and set(handlers or {}) != _PRODUCTION_STEP_NAMES:
        raise WorkerConfigurationError(
            "default production handler registry is incomplete"
        )
    if not handlers:
        raise WorkerConfigurationError("research handler registry is not configured")

    return ResearchWorker(
        repo,
        pipeline_config,
        handlers,
        f"worker-{os.getpid()}-{uuid.uuid4().hex[:8]}",
        clock,
    )


def main(argv: Sequence[str] | None = None, handler_registry=None) -> int:
    args = parse_worker_args(argv)
    try:
        worker = _build_worker(handler_registry)
    except WorkerConfigurationError:
        return 2
    if args.once:
        worker.run_once()
        return 0
    try:
        worker.run_forever()
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
