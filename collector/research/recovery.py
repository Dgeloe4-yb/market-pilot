"""Internal-only recovery for durable action-required collection state."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from .collector_service import (
    COLLECTING_ENVELOPE_SCHEMA_VERSION,
    CollectionCheckpoint,
)


_ENVELOPE_FIELDS = frozenset(
    {"schema_version", "query_plan", "collection_checkpoint"}
)


def prepare_action_required_resume(envelope: dict[str, Any]) -> dict[str, Any]:
    """Return a validated new-cycle envelope without mutating the input."""

    if not isinstance(envelope, dict) or frozenset(envelope) != _ENVELOPE_FIELDS:
        raise ValueError("action-required envelope fields are invalid")
    if (
        type(envelope["schema_version"]) is not int
        or envelope["schema_version"] != COLLECTING_ENVELOPE_SCHEMA_VERSION
    ):
        raise ValueError("action-required envelope must use schema v3")
    checkpoint = CollectionCheckpoint.from_dict(
        envelope["collection_checkpoint"]
    )
    if checkpoint.schema_version != 4:
        raise ValueError("action-required checkpoint must use schema v4")
    checkpoint_payload = checkpoint.to_dict()
    blocked = [
        (work_id, work)
        for work_id, work in checkpoint_payload["work_unit_state"].items()
        if work["last_safe_failure_class"] == "global_external_failure"
    ]
    if len(blocked) != 1:
        raise ValueError(
            "action-required checkpoint needs one blocked work unit"
        )
    _blocked_work_id, work = blocked[0]
    work["retry_cycle"] += 1
    work["status"] = "ready"
    work["next_retry_at"] = None
    work["last_safe_failure_class"] = None
    checkpoint_payload = CollectionCheckpoint.from_dict(
        checkpoint_payload
    ).to_dict()
    return {
        "schema_version": COLLECTING_ENVELOPE_SCHEMA_VERSION,
        "query_plan": deepcopy(envelope["query_plan"]),
        "collection_checkpoint": checkpoint_payload,
    }


class InternalStudyRecovery:
    """Coordinate one compare-and-swap recovery from internal infrastructure."""

    def __init__(self, repository):
        self.repository = repository

    def resume(self, run_id: str, now) -> dict[str, Any] | None:
        snapshot = self.repository.action_required_recovery_snapshot(run_id)
        if snapshot is None:
            return None
        resumed = prepare_action_required_resume(snapshot["checkpoint"])
        return self.repository.commit_action_required_recovery(
            run_id,
            snapshot["action_required_code"],
            snapshot["step_error_code"],
            snapshot["checkpoint_json"],
            resumed,
            now,
        )
