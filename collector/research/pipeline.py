"""Shared contracts for deterministic research pipeline step handlers."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Literal, TypeAlias

from .config import PipelineConfig
from .repository import StudyRepository
from .state import ALLOWED, InvalidTransition, require_transition


StudyStatus = Literal[
    "queued",
    "collecting",
    "screening",
    "building_panel",
    "answering",
    "synthesizing",
    "report_ready",
    "cancel_requested",
    "cancelled",
    "failed",
]


def canonical_checkpoint(checkpoint: Any) -> dict:
    if not isinstance(checkpoint, dict):
        raise TypeError("checkpoint must be a dict")
    try:
        canonical = json.dumps(
            checkpoint,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("checkpoint must be canonical JSON") from exc
    return json.loads(canonical)


def canonical_utc_time(value: datetime | str) -> str:
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("available_at must be an ISO timestamp") from exc
    elif isinstance(value, datetime):
        parsed = value
    else:
        raise TypeError("available_at must be a datetime or ISO timestamp")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("available_at must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def validate_pause_code(public_code: Any, *, retry: bool) -> str:
    allowed = (
        {"source_temporarily_unavailable"}
        if retry
        else {
            "provider_authorization_required",
            "provider_payment_required",
            "hard_budget_required",
            "planner_output_invalid",
        }
    )
    if public_code not in allowed:
        raise ValueError("public_code is not an allowed pause reason")
    return public_code


class StepRetry(Exception):
    """A safe durable retry request with an exact resume time."""

    def __init__(
        self,
        public_code: str,
        checkpoint: dict,
        available_at: datetime | str,
    ):
        self.public_code = validate_pause_code(public_code, retry=True)
        self.checkpoint = canonical_checkpoint(checkpoint)
        self.available_at = canonical_utc_time(available_at)
        super().__init__(self.public_code)


class StepActionRequired(Exception):
    """A safe owner-resumable pause for global external blockers."""

    def __init__(self, public_code: str, checkpoint: dict):
        self.public_code = validate_pause_code(public_code, retry=False)
        self.checkpoint = canonical_checkpoint(checkpoint)
        super().__init__(self.public_code)


class StepFailure(Exception):
    """A safe, non-retryable domain failure with a durable checkpoint."""

    _CHECKPOINT_KEYS = {
        "collection_technical_failure": {
            "schema_version",
            "query_plan",
            "collection_checkpoint",
        },
        "no_valid_persona": {
            "schema_version",
            "panel_snapshot_id",
            "target_size",
            "actual_size",
            "config_version",
        },
        "panel_configuration_mismatch": {
            "schema_version",
            "source_step",
        },
        "required_persona_unavailable": {
            "schema_version",
            "source_step",
        },
        "no_successful_response": {
            "schema_version",
            "panel_snapshot_id",
            "total_count",
            "success_count",
            "technical_failure_count",
            "pending_count",
            "successful_response_ids",
            "failed_response_ids",
        },
    }

    def __init__(self, public_code: str, checkpoint: dict):
        if public_code not in self._CHECKPOINT_KEYS:
            raise ValueError("public_code is not an allowed domain failure")
        if not isinstance(checkpoint, dict):
            raise TypeError("checkpoint must be a dict")
        self._validate_checkpoint(public_code, checkpoint)
        canonical = json.dumps(
            checkpoint,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        self.public_code = public_code
        self.checkpoint = json.loads(canonical)
        super().__init__(public_code)

    @classmethod
    def _validate_checkpoint(cls, public_code: str, checkpoint: dict) -> None:
        if set(checkpoint) != cls._CHECKPOINT_KEYS[public_code]:
            raise ValueError("checkpoint fields do not match the domain failure")
        if public_code == "collection_technical_failure":
            if (
                type(checkpoint["schema_version"]) is not int
                or checkpoint["schema_version"] != 2
            ):
                raise ValueError(
                    "collection failure envelope must use schema version 2"
                )
            if not isinstance(checkpoint["query_plan"], dict):
                raise TypeError(
                    "collection failure query_plan must be an object"
                )
            collection = checkpoint["collection_checkpoint"]
            if (
                not isinstance(collection, dict)
                or type(collection.get("schema_version")) is not int
                or collection.get("schema_version") != 3
                or collection.get("stop_reason") != "technical_failure"
            ):
                raise ValueError("collection failure checkpoint is invalid")
            return
        if public_code in {
            "panel_configuration_mismatch",
            "required_persona_unavailable",
        }:
            if (
                type(checkpoint["schema_version"]) is not int
                or checkpoint["schema_version"] != 1
                or checkpoint["source_step"] != "screening"
            ):
                raise ValueError("panel boundary checkpoint is invalid")
            return
        if checkpoint["schema_version"] != 1 or type(checkpoint["schema_version"]) is not int:
            raise ValueError("checkpoint schema_version must be 1")
        cls._require_nonempty_id(checkpoint["panel_snapshot_id"], "panel_snapshot_id")

        if public_code == "no_valid_persona":
            target_size = checkpoint["target_size"]
            if type(target_size) is not int or not 1 <= target_size <= 200:
                raise ValueError("target_size must be an integer between 1 and 200")
            if type(checkpoint["actual_size"]) is not int or checkpoint["actual_size"] != 0:
                raise ValueError("actual_size must be zero")
            cls._require_nonempty_id(checkpoint["config_version"], "config_version")
            return

        for field in (
            "total_count",
            "success_count",
            "technical_failure_count",
            "pending_count",
        ):
            if type(checkpoint[field]) is not int or checkpoint[field] < 0:
                raise ValueError(f"{field} must be a non-negative integer")
        if checkpoint["success_count"] != 0 or checkpoint["pending_count"] != 0:
            raise ValueError("no_successful_response requires zero successful and pending responses")
        if type(checkpoint["successful_response_ids"]) is not list or checkpoint[
            "successful_response_ids"
        ]:
            raise ValueError("successful_response_ids must be an empty list")
        failed_ids = checkpoint["failed_response_ids"]
        if type(failed_ids) is not list or not failed_ids:
            raise ValueError("failed_response_ids must be a non-empty list")
        for response_id in failed_ids:
            cls._require_nonempty_id(response_id, "failed_response_ids")
        if len(set(failed_ids)) != len(failed_ids):
            raise ValueError("failed_response_ids must be unique")
        failure_count = len(failed_ids)
        if (
            checkpoint["total_count"] != failure_count
            or checkpoint["technical_failure_count"] != failure_count
        ):
            raise ValueError("response counts must match failed_response_ids")

    @staticmethod
    def _require_nonempty_id(value: object, field: str) -> None:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} must be a non-empty string")

    def __str__(self) -> str:
        return f"StepFailure(public_code={self.public_code})"


@dataclass(frozen=True)
class StepContext:
    run: dict
    plan: dict
    config: PipelineConfig
    repo: StudyRepository
    worker_id: str


@dataclass(frozen=True)
class StepResult:
    checkpoint: dict
    next_status: StudyStatus

    def __post_init__(self) -> None:
        if not isinstance(self.checkpoint, dict):
            raise TypeError("checkpoint must be a dict")
        if self.next_status not in ALLOWED:
            raise InvalidTransition(f"unknown research status {self.next_status!r}")


def validate_step_result(context: StepContext, result: StepResult) -> StepResult:
    """Validate a handler result against the persisted run state machine."""
    current_status = context.run.get("status")
    if not isinstance(current_status, str):
        raise InvalidTransition("step context run must contain a status")
    require_transition(current_status, result.next_status)
    return result


StepHandler: TypeAlias = Callable[[StepContext], StepResult]
