"""Pure contracts for closing a realtime collection safely."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal


CollectionOutcomeKind = Literal[
    "continue_work",
    "retry_later",
    "action_required",
    "budget_integrity_action_required",
    "complete_target",
    "complete_exhausted",
    "complete_limited",
    "no_valid_persona",
    "fatal_source_technical",
    "cancelled",
    "fatal_internal",
    "fatal_budget_integrity",
]

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SUCCESSFUL_COMPLETIONS = frozenset(
    {"complete_target", "complete_exhausted", "complete_limited"}
)
_ZERO_SAMPLE_TERMINALS = frozenset(
    {"no_valid_persona", "fatal_source_technical"}
)
_OTHER_TERMINALS = frozenset(
    {"cancelled", "fatal_internal", "fatal_budget_integrity"}
)


def canonical_digest(domain: str, payload: Any) -> str:
    """Return a domain-separated digest for one JSON-safe immutable fact."""

    if not isinstance(domain, str) or not domain.strip():
        raise ValueError("digest domain must be a non-empty string")
    try:
        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("digest payload must be canonical JSON") from exc
    return hashlib.sha256(
        domain.strip().encode("utf-8") + b"\x00" + canonical.encode("utf-8")
    ).hexdigest()


def _require_timestamp(value: str) -> None:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError("available_at must be a UTC timestamp")
    try:
        datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise ValueError("available_at must be a UTC timestamp") from exc


@dataclass(frozen=True)
class CollectionOutcome:
    """The only business result a v5 Collector may hand to its Worker."""

    kind: CollectionOutcomeKind
    checkpoint_digest: str
    close_reason: str | None = None
    eligible_total: int | None = None
    sample_target_met: bool | None = None
    available_at: str | None = None
    public_code: str | None = None

    def __post_init__(self) -> None:
        if not _SHA256_RE.fullmatch(self.checkpoint_digest):
            raise ValueError("checkpoint_digest must be a lowercase SHA-256")
        if self.kind == "continue_work":
            self._require_open_fields()
            return
        if self.kind == "retry_later":
            if (
                self.close_reason is not None
                or self.eligible_total is not None
                or self.sample_target_met is not None
                or self.public_code != "source_temporarily_unavailable"
                or self.available_at is None
            ):
                raise ValueError("retry_later has an invalid contract")
            _require_timestamp(self.available_at)
            return
        if self.kind in {"action_required", "budget_integrity_action_required"}:
            expected_code = (
                "service_recovery_required"
                if self.kind == "action_required"
                else "budget_integrity_recovery_required"
            )
            if (
                self.close_reason is not None
                or self.eligible_total is not None
                or self.sample_target_met is not None
                or self.available_at is not None
                or self.public_code != expected_code
            ):
                raise ValueError(f"{self.kind} has an invalid public contract")
            return
        if self.available_at is not None or self.public_code is not None:
            raise ValueError("terminal collection outcome cannot contain pause fields")
        if not isinstance(self.close_reason, str) or not self.close_reason.strip():
            raise ValueError("terminal collection outcome requires a close reason")
        if self.kind == "complete_target":
            if self.eligible_total is None or self.eligible_total < 200:
                raise ValueError("complete_target requires at least 200 personas")
            if self.sample_target_met is not True:
                raise ValueError("complete_target requires sample_target_met")
            return
        if self.kind in {"complete_exhausted", "complete_limited"}:
            if (
                self.eligible_total is None
                or not 1 <= self.eligible_total < 200
                or self.sample_target_met is not False
            ):
                raise ValueError("limited completion requires 1..199 personas")
            return
        if self.kind in _ZERO_SAMPLE_TERMINALS:
            if self.eligible_total != 0 or self.sample_target_met is not False:
                raise ValueError("zero-sample terminal requires an empty sample")
            return
        if self.kind in _OTHER_TERMINALS:
            if self.sample_target_met is not False:
                raise ValueError("failed terminal cannot meet the sample target")
            if self.eligible_total is not None and self.eligible_total < 0:
                raise ValueError("eligible_total cannot be negative")
            return
        raise ValueError("unsupported collection outcome")

    def _require_open_fields(self) -> None:
        if any(
            value is not None
            for value in (
                self.close_reason,
                self.eligible_total,
                self.sample_target_met,
                self.available_at,
                self.public_code,
            )
        ):
            raise ValueError("continue_work cannot contain terminal or pause fields")

    @property
    def successful_completion(self) -> bool:
        return self.kind in _SUCCESSFUL_COMPLETIONS
