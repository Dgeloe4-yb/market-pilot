"""Shared contracts for deterministic research pipeline step handlers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Literal, TypeAlias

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
