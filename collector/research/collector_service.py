"""Checkpointed v2 REDnote collection and streaming Persona admission."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Literal

from .candidate_profiles import (
    CandidateEvidencePacket,
    CandidateProfile,
    CandidateProfileBatchService,
    CandidateProfileFailure,
)
from .dto import AccountDTO, CommentDTO, PostDTO, ReplyDTO
from .errors import ProviderError
from .evidence import account_metadata_text
from .filters import should_fetch_account
from .filters import (
    FilterCandidate,
    constraint_evidence_state,
    deterministic_filter,
)
from .repository import ProviderBudgetExceeded
from .query_planner import PlannerOutputInvalid
from .resilience import (
    authorize_circuit_probe,
    close_circuit,
    next_retry_at,
    record_transient_failure,
    validate_circuit,
)
from .scheduler import (
    EvidenceExhausted,
    ExecuteWork,
    ExpandDirections,
    ReleaseFrontier,
    RetryLater,
    TargetReached,
    credit_usable_account,
    select_next_action,
    select_next_work,
)
from .work_keys import (
    parse_work_key,
    safe_fragment as _safe_fragment,
    validate_work_graph,
)


COLLECTING_ENVELOPE_SCHEMA_VERSION = 3


StopReason = Literal[
    "target_reached",
    "evidence_exhausted",
    "post_cap",
    "provider_budget",
    "model_budget",
    "sources_exhausted",
    "low_yield",
    "cancelled",
    "technical_failure",
]
LegacyStopReason = Literal["time_limit"]
_STOP_REASONS = frozenset(
    {
        "target_reached",
        "evidence_exhausted",
        "post_cap",
        "provider_budget",
        "model_budget",
        "sources_exhausted",
        "low_yield",
        "cancelled",
        "technical_failure",
    }
)
_RECOVERABLE_CONTENT_ERRORS = frozenset(
    {"invalid_response", "content_unavailable"}
)
_DIRECTION_FIELDS = {
    "search_cursor",
    "search_pages",
    "processed_post_ids",
    "provider_calls",
    "usable_unique_personas",
    "source_exhausted",
}
_V4_DIRECTION_FIELDS = _DIRECTION_FIELDS | {
    "discovered_post_ids",
    "attempted_post_ids",
    "frontier_post_ids",
    "frontier_has_more",
}
_POST_FIELDS = {
    "direction_id",
    "comment_cursor",
    "comment_pages",
    "usable_unique_personas",
    "last_page_gain",
    "has_more",
}
_V4_POST_FIELDS = _POST_FIELDS | {
    "detail_status",
    "settled_comment_pages",
}
_DIRECTION_HISTORY_FIELDS = {
    "direction_id",
    "keyword",
    "priority",
    "status",
}
_WORK_UNIT_FIELDS = {
    "kind",
    "status",
    "retry_cycle",
    "transient_failure_count",
    "next_retry_at",
    "last_safe_failure_class",
}


def _canonical_time(value: Any) -> str:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        raise ValueError("clock and run times must be aware ISO values")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("clock and run times must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _copy_json(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=False))


def _is_recoverable_content_error(error: ProviderError) -> bool:
    return error.code in _RECOVERABLE_CONTENT_ERRORS


def _nonempty_unique(values: tuple[str, ...], field: str) -> None:
    if any(not isinstance(item, str) or not item for item in values):
        raise ValueError(f"{field} must contain non-empty strings")
    if len(values) != len(set(values)):
        raise ValueError(f"{field} must contain unique strings")


def _drop_empty_optional_contexts(
    evidence,
    contexts,
    post_evidence_ref,
    allowed_evidence_refs,
):
    expression_refs = set(contexts)
    empty_optional_refs = {
        ref
        for context_refs in contexts.values()
        for ref in context_refs
        if (
            ref != post_evidence_ref
            and ref not in expression_refs
            and not evidence[ref].strip()
        )
    }
    return (
        {
            ref: text
            for ref, text in evidence.items()
            if ref not in empty_optional_refs
        },
        {
            expression_ref: tuple(
                ref
                for ref in context_refs
                if ref not in empty_optional_refs
            )
            for expression_ref, context_refs in contexts.items()
        },
        frozenset(
            ref
            for ref in allowed_evidence_refs
            if ref not in empty_optional_refs
        ),
    )


@dataclass(frozen=True)
class CollectionCheckpoint:
    schema_version: int
    direction_state: dict[str, dict[str, Any]]
    post_state: dict[str, dict[str, Any]]
    observed_account_ids: tuple[str, ...]
    candidate_profile_state: dict[str, dict[str, Any]]
    provisional_persona_ids: tuple[str, ...]
    processed_post_count: int
    comment_page_count: int
    provider_calls_made: int
    model_calls_made: int
    recoverable_content_failure_count: int
    safe_source_observation_count: int
    stop_reason: StopReason | LegacyStopReason | None
    started_at: str
    direction_history: tuple[dict[str, Any], ...] = ()
    work_unit_state: dict[str, dict[str, Any]] = field(default_factory=dict)
    provider_circuit_state: dict[str, dict[str, Any]] = field(
        default_factory=dict
    )
    expansion_round: int = 0
    planner_exhausted: bool = False

    def __post_init__(self) -> None:
        if self.schema_version not in {3, 4}:
            raise ValueError("collection checkpoint must use schema version 3 or 4")
        valid_stop_reasons = _STOP_REASONS
        if self.schema_version == 3:
            valid_stop_reasons = valid_stop_reasons | {"time_limit"}
        if (
            self.stop_reason is not None
            and self.stop_reason not in valid_stop_reasons
        ):
            raise ValueError("unsupported collection stop reason")
        if self.schema_version == 4 and self.stop_reason not in {
            None,
            "target_reached",
            "evidence_exhausted",
            "model_budget",
        }:
            raise ValueError("checkpoint v4 has an invalid terminal reason")
        for value in (
            self.processed_post_count,
            self.comment_page_count,
            self.provider_calls_made,
            self.model_calls_made,
            self.recoverable_content_failure_count,
            self.safe_source_observation_count,
        ):
            if type(value) is not int or value < 0:
                raise ValueError(
                    "checkpoint counters must be non-negative integers"
                )
        if not isinstance(self.direction_state, dict) or not self.direction_state:
            raise ValueError("checkpoint requires direction state")
        processed_post_ids: list[str] = []
        discovered_post_ids: list[str] = []
        attempted_post_ids: list[str] = []
        frontier_post_ids: list[str] = []
        direction_fields = (
            _V4_DIRECTION_FIELDS
            if self.schema_version == 4
            else _DIRECTION_FIELDS
        )
        for direction_id, state in self.direction_state.items():
            if (
                not isinstance(direction_id, str)
                or not direction_id
                or not isinstance(state, dict)
                or set(state) != direction_fields
            ):
                raise ValueError("checkpoint direction state is invalid")
            cursor = state["search_cursor"]
            if cursor is not None and not isinstance(cursor, str):
                raise TypeError("search cursor must be a nullable string")
            for field in (
                "search_pages",
                "provider_calls",
                "usable_unique_personas",
            ):
                if type(state[field]) is not int or state[field] < 0:
                    raise ValueError("direction counters must be non-negative")
            if type(state["source_exhausted"]) is not bool:
                raise TypeError("source_exhausted must be a boolean")
            ids = state["processed_post_ids"]
            if not isinstance(ids, list):
                raise TypeError("processed_post_ids must be an array")
            if any(not isinstance(item, str) or not item for item in ids):
                raise ValueError("processed post identifiers are invalid")
            if len(ids) != len(set(ids)):
                raise ValueError("processed post identifiers are duplicated")
            processed_post_ids.extend(ids)
            if self.schema_version == 4:
                discovered = state["discovered_post_ids"]
                attempted = state["attempted_post_ids"]
                frontier = state["frontier_post_ids"]
                for field_name, values in (
                    ("discovered_post_ids", discovered),
                    ("attempted_post_ids", attempted),
                    ("frontier_post_ids", frontier),
                ):
                    if not isinstance(values, list):
                        raise TypeError(f"{field_name} must be an array")
                    if any(
                        not isinstance(item, str) or not item
                        for item in values
                    ):
                        raise ValueError(f"{field_name} is invalid")
                    if len(values) != len(set(values)):
                        raise ValueError(f"{field_name} contains duplicates")
                discovered_set = set(discovered)
                attempted_set = set(attempted)
                processed_set = set(ids)
                frontier_set = set(frontier)
                if not processed_set <= attempted_set <= discovered_set:
                    raise ValueError("post attempt facts are inconsistent")
                if not frontier_set <= discovered_set:
                    raise ValueError("frontier references an undiscovered post")
                if frontier_set & attempted_set:
                    raise ValueError("frontier overlaps attempted posts")
                if type(state["frontier_has_more"]) is not bool:
                    raise TypeError("frontier_has_more must be a boolean")
                if state["source_exhausted"] and (
                    frontier or state["frontier_has_more"]
                ):
                    raise ValueError("exhausted direction still has frontier work")
                discovered_post_ids.extend(discovered)
                attempted_post_ids.extend(attempted)
                frontier_post_ids.extend(frontier)
        if len(processed_post_ids) != len(set(processed_post_ids)):
            raise ValueError("a post cannot belong to multiple directions")
        if self.schema_version == 4:
            for values, label in (
                (discovered_post_ids, "discovered"),
                (attempted_post_ids, "attempted"),
                (frontier_post_ids, "frontier"),
            ):
                if len(values) != len(set(values)):
                    raise ValueError(
                        f"a post cannot belong to multiple {label} directions"
                    )
        if self.processed_post_count != len(processed_post_ids):
            raise ValueError(
                "processed post count does not match direction state"
            )
        if not isinstance(self.post_state, dict):
            raise TypeError("post_state must be an object")
        post_fields = _V4_POST_FIELDS if self.schema_version == 4 else _POST_FIELDS
        for post_id, state in self.post_state.items():
            if (
                not isinstance(post_id, str)
                or not post_id
                or (
                    self.schema_version != 4
                    and post_id not in processed_post_ids
                )
                or not isinstance(state, dict)
                or set(state) != post_fields
            ):
                raise ValueError("checkpoint post state is invalid")
            direction_id = state["direction_id"]
            if (
                direction_id not in self.direction_state
            ):
                raise ValueError("post state direction does not match")
            if self.schema_version == 4:
                direction = self.direction_state[direction_id]
                discovered = set(direction["discovered_post_ids"])
                attempted = set(direction["attempted_post_ids"])
                processed = set(direction["processed_post_ids"])
                frontier = set(direction["frontier_post_ids"])
                status = state["detail_status"]
                if post_id not in discovered or post_id in frontier:
                    raise ValueError("post state is not released from frontier")
                if status == "pending":
                    if post_id in attempted or post_id in processed:
                        raise ValueError("pending post has settled attempt facts")
                elif status == "processed":
                    if post_id not in attempted or post_id not in processed:
                        raise ValueError("processed post facts are inconsistent")
                elif status == "content_failed":
                    if post_id not in attempted or post_id in processed:
                        raise ValueError("failed post facts are inconsistent")
                else:
                    raise ValueError("post detail status is invalid")
            elif post_id not in self.direction_state[direction_id][
                "processed_post_ids"
            ]:
                raise ValueError("post state direction does not match")
            cursor = state["comment_cursor"]
            if cursor is not None and not isinstance(cursor, str):
                raise TypeError("comment cursor must be a nullable string")
            for field in (
                "comment_pages",
                *(("settled_comment_pages",) if self.schema_version == 4 else ()),
                "usable_unique_personas",
                "last_page_gain",
            ):
                if type(state[field]) is not int or state[field] < 0:
                    raise ValueError("post counters must be non-negative")
            if (
                self.schema_version == 4
                and state["settled_comment_pages"] > state["comment_pages"]
            ):
                raise ValueError("settled comment pages exceed fetched pages")
            if type(state["has_more"]) is not bool:
                raise TypeError("has_more must be a boolean")
        if self.comment_page_count != sum(
            state["comment_pages"] for state in self.post_state.values()
        ):
            raise ValueError("comment page count does not match post state")
        if self.schema_version == 4:
            post_ids = set(self.post_state)
            if set(attempted_post_ids) - post_ids:
                raise ValueError("attempted post has no post state")
            if post_ids - set(discovered_post_ids):
                raise ValueError("post state is not discovered")
        _nonempty_unique(self.observed_account_ids, "observed_account_ids")
        _nonempty_unique(
            self.provisional_persona_ids, "provisional_persona_ids"
        )
        if not isinstance(self.candidate_profile_state, dict):
            raise TypeError("candidate_profile_state must be an object")
        sequences = []
        for account_id, state in self.candidate_profile_state.items():
            if (
                not isinstance(account_id, str)
                or not account_id
                or not isinstance(state, dict)
            ):
                raise ValueError("candidate profile state is invalid")
            sequence = state.get("discovered_sequence")
            if sequence is not None:
                if type(sequence) is not int or sequence <= 0:
                    raise ValueError("discovery sequence must be positive")
                sequences.append(sequence)
            credited = state.get("credited_direction_id")
            if credited is not None and credited not in self.direction_state:
                raise ValueError("credited direction is invalid")
        if len(sequences) != len(set(sequences)):
            raise ValueError("discovery sequence must be unique")
        if self.schema_version == 4:
            self._validate_v4_state()
        _canonical_time(self.started_at)

    def _validate_v4_state(self) -> None:
        if type(self.expansion_round) is not int or self.expansion_round < 0:
            raise ValueError("expansion_round must be a non-negative integer")
        if type(self.planner_exhausted) is not bool:
            raise TypeError("planner_exhausted must be a boolean")
        if not isinstance(self.direction_history, tuple):
            raise TypeError("direction_history must be an immutable sequence")
        history_ids = []
        for item in self.direction_history:
            if not isinstance(item, dict) or set(item) != _DIRECTION_HISTORY_FIELDS:
                raise ValueError("direction history fields are invalid")
            if (
                not isinstance(item["direction_id"], str)
                or not item["direction_id"]
                or not isinstance(item["keyword"], str)
                or not item["keyword"]
            ):
                raise ValueError("direction history identifiers are invalid")
            if type(item["priority"]) is not int or item["priority"] < 1:
                raise ValueError("direction history priority is invalid")
            if item["status"] not in {
                "active",
                "soft_paused",
                "exhausted",
            }:
                raise ValueError("direction history status is invalid")
            history_ids.append(item["direction_id"])
        if len(history_ids) != len(set(history_ids)):
            raise ValueError("direction history identifiers are duplicated")
        if set(self.direction_state) != set(history_ids):
            raise ValueError("direction history and direction state differ")
        normalized_keywords = [
            " ".join(item["keyword"].casefold().split())
            for item in self.direction_history
        ]
        if any(not keyword for keyword in normalized_keywords):
            raise ValueError("direction history keyword is blank")
        if len(normalized_keywords) != len(set(normalized_keywords)):
            raise ValueError("direction history keyword is duplicated")

        if not isinstance(self.work_unit_state, dict):
            raise TypeError("work_unit_state must be an object")
        for work_key, state in self.work_unit_state.items():
            if (
                not isinstance(work_key, str)
                or not work_key
                or not isinstance(state, dict)
                or set(state) != _WORK_UNIT_FIELDS
            ):
                raise ValueError("work unit state is invalid")
            if state["kind"] not in {
                "search",
                "post",
                "comments",
                "direction_expansion",
                "candidate_profile",
            }:
                raise ValueError("work unit kind is invalid")
            if state["status"] not in {
                "ready",
                "cooling_down",
                "soft_paused",
                "completed",
                "exhausted",
            }:
                raise ValueError("work unit status is invalid")
            if state["status"] == "soft_paused":
                if state["kind"] != "comments":
                    raise ValueError(
                        "only comment work can be soft paused"
                    )
                if (
                    state["next_retry_at"] is not None
                    or state["last_safe_failure_class"] is not None
                ):
                    raise ValueError("soft-paused comment work is invalid")
            for field_name in ("retry_cycle", "transient_failure_count"):
                if type(state[field_name]) is not int or state[field_name] < 0:
                    raise ValueError("work unit counter is invalid")
            if state["next_retry_at"] is not None:
                _canonical_time(state["next_retry_at"])
            if state["last_safe_failure_class"] not in {
                None,
                "content_failure",
                "transient_failure",
                "global_external_failure",
            }:
                raise ValueError("work unit failure class is invalid")

        for item in self.direction_history:
            direction_id = item["direction_id"]
            status = item["status"]
            if (
                status in {"soft_paused", "exhausted"}
                and not self.direction_state[direction_id]["source_exhausted"]
            ):
                raise ValueError(
                    f"{status.replace('_', '-')} direction source is not exhausted"
                )

        if not isinstance(self.provider_circuit_state, dict):
            raise TypeError("provider_circuit_state must be an object")
        for provider, circuit in self.provider_circuit_state.items():
            if not isinstance(provider, str) or not provider:
                raise ValueError("provider circuit key is invalid")
            validate_circuit(circuit)
        validate_work_graph(self.to_dict())

    def validate_active_direction_limit(self, max_directions: int) -> None:
        if type(max_directions) is not int or max_directions < 1:
            raise ValueError("max_directions must be a positive integer")
        active_count = sum(
            item["status"] == "active" for item in self.direction_history
        )
        if active_count > max_directions:
            raise ValueError("active direction count exceeds configured maximum")

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "schema_version": self.schema_version,
            "direction_state": _copy_json(self.direction_state),
            "post_state": _copy_json(self.post_state),
            "observed_account_ids": list(self.observed_account_ids),
            "candidate_profile_state": _copy_json(
                self.candidate_profile_state
            ),
            "provisional_persona_ids": list(self.provisional_persona_ids),
            "processed_post_count": self.processed_post_count,
            "comment_page_count": self.comment_page_count,
            "provider_calls_made": self.provider_calls_made,
            "model_calls_made": self.model_calls_made,
            "recoverable_content_failure_count": (
                self.recoverable_content_failure_count
            ),
            "safe_source_observation_count": (
                self.safe_source_observation_count
            ),
            "stop_reason": self.stop_reason,
            "started_at": self.started_at,
        }
        if self.schema_version == 4:
            payload.update(
                {
                    "direction_history": _copy_json(
                        list(self.direction_history)
                    ),
                    "work_unit_state": _copy_json(self.work_unit_state),
                    "provider_circuit_state": _copy_json(
                        self.provider_circuit_state
                    ),
                    "expansion_round": self.expansion_round,
                    "planner_exhausted": self.planner_exhausted,
                }
            )
        return payload

    @classmethod
    def from_dict(
        cls,
        payload: dict[str, Any],
        *,
        expected_direction_ids: tuple[str, ...] | list[str] | None = None,
    ) -> CollectionCheckpoint:
        legacy_expected = {
            "schema_version",
            "direction_state",
            "post_state",
            "observed_account_ids",
            "candidate_profile_state",
            "provisional_persona_ids",
            "processed_post_count",
            "comment_page_count",
            "provider_calls_made",
            "model_calls_made",
            "recoverable_content_failure_count",
            "safe_source_observation_count",
            "stop_reason",
            "started_at",
        }
        if not isinstance(payload, dict):
            raise ValueError("checkpoint must be an object")
        schema_version = payload.get("schema_version")
        expected = set(legacy_expected)
        if schema_version == 4:
            expected |= {
                "direction_history",
                "work_unit_state",
                "provider_circuit_state",
                "expansion_round",
                "planner_exhausted",
            }
        if set(payload) != expected:
            raise ValueError("checkpoint fields do not match its versioned contract")
        if not isinstance(payload["direction_state"], dict) or not isinstance(
            payload["post_state"], dict
        ):
            raise TypeError("checkpoint state maps must be objects")
        if not isinstance(payload["candidate_profile_state"], dict):
            raise TypeError("candidate_profile_state must be an object")
        for field in ("observed_account_ids", "provisional_persona_ids"):
            if not isinstance(payload[field], list):
                raise TypeError(
                    "checkpoint identifier collections must be arrays"
                )
        if expected_direction_ids is not None and set(
            payload["direction_state"]
        ) != set(expected_direction_ids):
            raise ValueError(
                "checkpoint directions do not match the query plan"
            )
        return cls(
            schema_version=payload["schema_version"],
            direction_state=_copy_json(payload["direction_state"]),
            post_state=_copy_json(payload["post_state"]),
            observed_account_ids=tuple(payload["observed_account_ids"]),
            candidate_profile_state=_copy_json(
                payload["candidate_profile_state"]
            ),
            provisional_persona_ids=tuple(
                payload["provisional_persona_ids"]
            ),
            processed_post_count=payload["processed_post_count"],
            comment_page_count=payload["comment_page_count"],
            provider_calls_made=payload["provider_calls_made"],
            model_calls_made=payload["model_calls_made"],
            recoverable_content_failure_count=payload[
                "recoverable_content_failure_count"
            ],
            safe_source_observation_count=payload[
                "safe_source_observation_count"
            ],
            stop_reason=payload["stop_reason"],
            started_at=_canonical_time(payload["started_at"]),
            direction_history=tuple(
                _copy_json(payload.get("direction_history", []))
            ),
            work_unit_state=_copy_json(payload.get("work_unit_state", {})),
            provider_circuit_state=_copy_json(
                payload.get("provider_circuit_state", {})
            ),
            expansion_round=payload.get("expansion_round", 0),
            planner_exhausted=payload.get("planner_exhausted", False),
        )


@dataclass(frozen=True)
class CollectionResult:
    disposition: Literal[
        "target_reached",
        "evidence_exhausted",
        "retry_later",
        "action_required",
    ]
    checkpoint: CollectionCheckpoint
    available_at: str | None = None
    public_code: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.checkpoint, CollectionCheckpoint):
            raise TypeError("checkpoint must be a CollectionCheckpoint")
        if self.checkpoint.schema_version != 4:
            raise ValueError("collection result requires checkpoint v4")
        if self.disposition in {"target_reached", "evidence_exhausted"}:
            if self.available_at is not None or self.public_code is not None:
                raise ValueError("completed collection cannot contain pause fields")
            return
        if self.disposition == "retry_later":
            if (
                self.available_at is None
                or self.public_code != "source_temporarily_unavailable"
            ):
                raise ValueError("retry_later requires its exact public contract")
            _canonical_time(self.available_at)
            return
        if self.disposition == "action_required":
            if self.available_at is not None or self.public_code not in {
                "provider_authorization_required",
                "provider_payment_required",
                "hard_budget_required",
                "planner_output_invalid",
            }:
                raise ValueError(
                    "action_required requires an allowed public code"
                )
            return
        raise ValueError("unsupported collection disposition")


@dataclass
class _Expression:
    dto: PostDTO | CommentDTO | ReplyDTO
    snapshot_id: str
    context_snapshot_id: str | None
    context_text: str | None
    evidence_id: str


@dataclass
class _Candidate:
    source_account_id: str
    display_name: str
    bio_text: str
    post_snapshot_id: str
    post_text: str
    expressions: list[_Expression]
    account: AccountDTO | None = None
    account_snapshot_id: str | None = None
    account_evidence_id: str | None = None


class _StopCollection(Exception):
    def __init__(self, reason: StopReason):
        super().__init__(reason)
        self.reason = reason


def _constraint_value(constraint, field):
    if isinstance(constraint, dict):
        return constraint.get(field)
    return getattr(constraint, field, None)


def account_can_evidence_constraints(constraints) -> bool:
    constraints = tuple(constraints)
    supported = {"region", "occupation", "identity", "experience"}
    return bool(constraints) and all(
        _constraint_value(item, "field") in supported
        for item in constraints
    )


def verified_constraint_eligibility(constraints, verified_constraints) -> str:
    if not constraints:
        return "evidenced"
    if len(verified_constraints) == len(constraints):
        return "evidenced"
    return "unknown"


def verified_constraint_audit(
    constraints,
    packet: CandidateEvidencePacket,
    *,
    account_evidence_id: str | None,
    account: AccountDTO | None,
) -> list[dict[str, Any]]:
    evidence_by_ref = {
        ref: packet.evidence_text_by_ref[ref]
        for ref in packet.expression_context_refs
    }
    if account_evidence_id is not None and account is not None:
        evidence_by_ref[account_evidence_id] = account_metadata_text(account)
    verified = []
    for constraint in constraints:
        projected = {
            "field": _constraint_value(constraint, "field"),
            "operator": _constraint_value(constraint, "operator"),
            "value": _constraint_value(constraint, "value"),
        }
        refs = sorted(
            ref
            for ref, text in evidence_by_ref.items()
            if constraint_evidence_state(projected, text) is True
        )
        if refs:
            verified.append({**projected, "evidence_refs": refs})
    return verified


class RealtimeCollector:
    """Collect image-post expressions and admit usable Personas immediately."""

    def __init__(
        self,
        *,
        rednote_client,
        model_client,
        evidence_service,
        persona_service,
        query_plan,
        clock,
        feedback_planner=None,
        candidate_profile_service=None,
    ) -> None:
        self.rednote_client = rednote_client
        self.model_client = model_client
        self.evidence_service = evidence_service
        self.persona_service = persona_service
        self.query_plan = query_plan
        self.clock = clock
        self.feedback_planner = feedback_planner
        self.candidate_profile_service = candidate_profile_service

    def collect(self, ctx) -> CollectionCheckpoint | CollectionResult:
        run = ctx.run
        if (
            run.get("status") != "collecting"
            or run.get("current_step") != "collecting"
        ):
            raise ValueError(
                "realtime collector requires the collecting step"
            )
        if run.get("execution_mode") not in {"production", "integration"}:
            raise ValueError(
                "formal realtime personas require a real collection mode"
            )
        raw_checkpoint = ((run.get("step") or {}).get("checkpoint")) or None
        if (
            isinstance(raw_checkpoint, dict)
            and raw_checkpoint.get("schema_version") == 4
        ):
            return self._collect_v4(ctx, raw_checkpoint)
        directions = self._directions()
        state = self._restore_state(ctx, directions)
        priorities = {
            item["direction_id"]: item["initial_priority"]
            for item in directions
        }
        target = min(
            int(ctx.config.valid_persona_limit),
            int(ctx.config.panel.target_size),
        )
        stop_reason: StopReason | None = None
        try:
            self._guard_non_call(ctx, state)
            while True:
                if len(state["provisional_persona_ids"]) >= target:
                    stop_reason = "target_reached"
                    break
                if (
                    state["model_calls_made"]
                    >= ctx.config.budget.soft_model_calls
                ):
                    stop_reason = "model_budget"
                    break
                work = select_next_work(
                    state, ctx.config, initial_priorities=priorities
                )
                if work is None:
                    stop_reason = self._terminal_reason(ctx, state, target)
                    break
                if work.kind == "open_post":
                    self._open_next_post(
                        ctx, state, directions, work.direction_id, target
                    )
                else:
                    self._continue_post(
                        ctx, state, work.direction_id, work.post_id, target
                    )
                self._save_checkpoint(ctx, state, None)
        except _StopCollection as stopped:
            stop_reason = stopped.reason
        except ProviderError:
            self._save_checkpoint(ctx, state, "technical_failure")
            raise
        return self._save_checkpoint(ctx, state, stop_reason)

    def _collect_v4(self, ctx, raw_checkpoint) -> CollectionResult:
        checkpoint = CollectionCheckpoint.from_dict(raw_checkpoint)
        checkpoint.validate_active_direction_limit(
            int(ctx.config.query_planner.max_directions)
        )
        state = checkpoint.to_dict()
        state["stop_reason"] = None
        self._sync_usage(ctx, state)
        target = min(
            int(ctx.config.valid_persona_limit),
            int(ctx.config.panel.target_size),
        )
        if target != int(ctx.config.valid_persona_limit):
            raise ValueError("v4 valid persona limit must equal panel target")

        while True:
            checkpoint = self._save_checkpoint(ctx, state, None)
            action = select_next_action(state, ctx.config, self._now())
            if isinstance(action, ExecuteWork):
                result = self._execute_v4_work(
                    ctx, state, action.work_unit_id, target
                )
                if result is not None:
                    return result
                continue
            if isinstance(action, ReleaseFrontier):
                self._execute_v4_release_frontier(
                    ctx, state, action.direction_id
                )
                continue
            if isinstance(action, ExpandDirections):
                result = self._execute_v4_expansion(ctx, state, action)
                if result is not None:
                    return result
                continue
            if isinstance(action, RetryLater):
                return CollectionResult(
                    "retry_later",
                    checkpoint,
                    available_at=action.available_at,
                    public_code="source_temporarily_unavailable",
                )
            if isinstance(action, TargetReached):
                if (
                    self._reconcile_v4_provisional_personas(ctx, state)
                    < target
                ):
                    continue
                return self._complete_v4(ctx, state, "target_reached")
            if isinstance(action, EvidenceExhausted):
                return self._complete_v4(ctx, state, "evidence_exhausted")
            raise RuntimeError("scheduler returned an unsupported action")

    def _reconcile_v4_provisional_personas(self, ctx, state) -> int:
        durable_persona_ids = set(
            ctx.repo.list_collection_asset_ids(ctx.run["id"])[
                "persona_ids"
            ]
        )
        state["provisional_persona_ids"] = [
            persona_id
            for persona_id in state["provisional_persona_ids"]
            if persona_id in durable_persona_ids
        ]
        return len(state["provisional_persona_ids"])

    @staticmethod
    def _ready_work(kind: str) -> dict[str, Any]:
        return {
            "kind": kind,
            "status": "ready",
            "retry_cycle": 0,
            "transient_failure_count": 0,
            "next_retry_at": None,
            "last_safe_failure_class": None,
        }

    def _complete_v4(self, ctx, state, reason) -> CollectionResult:
        if (
            reason == "evidence_exhausted"
            and state["processed_post_count"]
            >= int(ctx.config.scheduler.max_posts_per_run)
        ):
            self._seal_v4_post_cap(state)
        checkpoint = self._save_checkpoint(ctx, state, reason)
        return CollectionResult(reason, checkpoint)

    @staticmethod
    def _seal_v4_post_cap(state) -> None:
        pending_post_ids = {
            post_id
            for post_id, post_state in state["post_state"].items()
            if post_state["detail_status"] == "pending"
        }
        for post_id in pending_post_ids:
            direction_id = state["post_state"][post_id]["direction_id"]
            direction_state = state["direction_state"][direction_id]
            if post_id in direction_state["attempted_post_ids"]:
                raise RuntimeError("post cap found an attempted pending post")
        for work_id in list(state["work_unit_state"]):
            reference = parse_work_key(work_id)
            if reference.post_id in pending_post_ids:
                state["work_unit_state"].pop(work_id)
        for post_id in pending_post_ids:
            state["post_state"].pop(post_id)
        for work_id in list(state["work_unit_state"]):
            work = state["work_unit_state"][work_id]
            if (
                parse_work_key(work_id).kind == "direction_expansion"
                and work["status"] in {"ready", "cooling_down"}
            ):
                state["work_unit_state"].pop(work_id)
        pending = [
            profile_state.get("pending_profile")
            for profile_state in state["candidate_profile_state"].values()
            if isinstance(profile_state.get("pending_profile"), dict)
        ]
        if pending:
            raise RuntimeError("post cap cannot discard pending profiles")
        for direction_state in state["direction_state"].values():
            direction_state.update(
                {
                    "search_cursor": None,
                    "frontier_post_ids": [],
                    "frontier_has_more": False,
                    "source_exhausted": True,
                }
            )
        for direction in state["direction_history"]:
            direction["status"] = "exhausted"
        for work in state["work_unit_state"].values():
            if work["status"] in {
                "ready",
                "cooling_down",
                "soft_paused",
            }:
                work.update(
                    {
                        "status": "exhausted",
                        "next_retry_at": None,
                        "last_safe_failure_class": None,
                    }
                )
        state["planner_exhausted"] = True

    @classmethod
    def _seal_v4_resource_limit(cls, state) -> None:
        unsettled_post_ids = set()
        for profile_state in state["candidate_profile_state"].values():
            pending = profile_state.get("pending_profile")
            if not isinstance(pending, dict):
                continue
            work = state["work_unit_state"].get(pending["work_unit_id"])
            if (
                not isinstance(work, dict)
                or work.get("kind") != "candidate_profile"
                or work.get("status") not in {"ready", "cooling_down"}
            ):
                raise RuntimeError(
                    "resource limit cannot settle an invalid candidate work unit"
                )
            work.update(
                {
                    "status": "exhausted",
                    "next_retry_at": None,
                    "last_safe_failure_class": None,
                }
            )
            if pending["source_kind"] == "comment_page":
                unsettled_post_ids.add(pending["post_id"])
            profile_state.pop("pending_profile")
        for post_id in unsettled_post_ids:
            post_state = state["post_state"][post_id]
            post_state["settled_comment_pages"] = post_state["comment_pages"]
        cls._seal_v4_post_cap(state)

    @staticmethod
    def _can_finish_v4_after_resource_limit(state, error) -> bool:
        return (
            error.code
            in {"payment_or_quota_exhausted", "hard_budget_exhausted"}
            and bool(state["provisional_persona_ids"])
        )

    def _finish_v4_after_resource_limit(self, ctx, state, provider):
        if state["provider_circuit_state"][provider]["state"] == "half_open":
            state["provider_circuit_state"][provider] = close_circuit(
                state["provider_circuit_state"][provider]
            )
        self._seal_v4_resource_limit(state)
        stop_reason = (
            "model_budget" if provider == "deepseek" else "evidence_exhausted"
        )
        checkpoint = self._save_checkpoint(ctx, state, stop_reason)
        return CollectionResult("evidence_exhausted", checkpoint)

    @staticmethod
    def _public_action_code(error: ProviderError) -> str:
        mapping = {
            "authentication_failed": "provider_authorization_required",
            "payment_or_quota_exhausted": "provider_payment_required",
            "hard_budget_exhausted": "hard_budget_required",
        }
        try:
            return mapping[error.code]
        except KeyError as exc:
            raise RuntimeError(
                "global provider failure has no public action mapping"
            ) from exc

    def _execute_v4_work(self, ctx, state, work_id, target):
        references = validate_work_graph(state)
        reference = references.get(work_id)
        if reference is None:
            raise ValueError("scheduled work reference is missing")
        work = state["work_unit_state"].get(work_id)
        if not isinstance(work, dict):
            raise RuntimeError("scheduled work unit is missing")
        if work["status"] not in {"ready", "cooling_down"} and not (
            work["status"] == "soft_paused" and work["kind"] == "comments"
        ):
            raise RuntimeError("scheduled work unit is not executable")
        provider = (
            "deepseek"
            if reference.kind
            in {"candidate_profile", "direction_expansion"}
            else "tikhub"
        )
        authorization = authorize_circuit_probe(
            state["provider_circuit_state"][provider],
            _safe_fragment(work_id),
            self._now(),
        )
        state["provider_circuit_state"][provider] = authorization["circuit"]
        if not authorization["authorized"]:
            work["status"] = "cooling_down"
            work["next_retry_at"] = authorization["circuit"][
                "next_probe_at"
            ]
            work["last_safe_failure_class"] = "transient_failure"
            self._reactivate_v4_direction(
                state,
                self._v4_work_direction_id(state, work_id, work["kind"]),
            )
            self._save_checkpoint(ctx, state, None)
            return None
        try:
            if work["kind"] == "search":
                self._execute_v4_search(ctx, state, work_id)
            elif work["kind"] == "post":
                self._execute_v4_post(ctx, state, work_id, target)
            elif work["kind"] == "comments":
                self._execute_v4_comments(ctx, state, work_id, target)
            elif work["kind"] == "candidate_profile":
                self._execute_v4_profile(ctx, state, work_id, target)
            else:
                raise RuntimeError(
                    f"unsupported v4 work kind {work['kind']!r}"
                )
        except ProviderError as error:
            if error.scope == "content_failure":
                work.update(
                    {
                        "status": "exhausted",
                        "next_retry_at": None,
                        "last_safe_failure_class": "content_failure",
                    }
                )
                state["recoverable_content_failure_count"] += 1
                if (
                    state["provider_circuit_state"][provider]["state"]
                    == "half_open"
                ):
                    state["provider_circuit_state"][provider] = close_circuit(
                        state["provider_circuit_state"][provider]
                    )
                if work["kind"] == "candidate_profile":
                    self._record_v4_profile_content_failure(
                        ctx, state, work_id, error.code
                    )
                    self._settle_v4_profile(
                        ctx, state, work_id, gained=0, target=target
                    )
                direction_id = self._v4_work_direction_id(
                    state, work_id, work["kind"]
                )
                if direction_id is not None:
                    if work["kind"] == "search":
                        direction_state = state["direction_state"][
                            direction_id
                        ]
                        direction_state["search_cursor"] = None
                        direction_state["frontier_has_more"] = False
                        direction_state["source_exhausted"] = True
                    elif work["kind"] == "post":
                        reference = parse_work_key(work_id)
                        self._settle_v4_post_detail(
                            state,
                            direction_id,
                            reference.post_id,
                            processed=False,
                        )
                        self._release_v4_frontier_post(
                            state, direction_id
                        )
                    self._refresh_v4_direction_status(state, direction_id)
                self._save_checkpoint(ctx, state, None)
                return None
            if error.scope == "transient_failure":
                work["transient_failure_count"] += 1
                work["retry_cycle"] += 1
                work["status"] = "cooling_down"
                work["next_retry_at"] = next_retry_at(
                    self._now(),
                    work["transient_failure_count"],
                    error.retry_after_seconds,
                    ctx.config.resilience,
                )
                work["last_safe_failure_class"] = "transient_failure"
                state["provider_circuit_state"][provider] = (
                    record_transient_failure(
                        state["provider_circuit_state"][provider],
                        _safe_fragment(work_id),
                        self._now(),
                        ctx.config.resilience,
                    )
                )
                self._reactivate_v4_direction(
                    state,
                    self._v4_work_direction_id(
                        state, work_id, work["kind"]
                    ),
                )
                self._save_checkpoint(ctx, state, None)
                return None
            if error.scope == "global_external_failure":
                if self._can_finish_v4_after_resource_limit(state, error):
                    return self._finish_v4_after_resource_limit(
                        ctx,
                        state,
                        provider,
                    )
                work.update(
                    {
                        "status": "ready",
                        "next_retry_at": None,
                        "last_safe_failure_class": "global_external_failure",
                    }
                )
                self._reactivate_v4_direction(
                    state,
                    self._v4_work_direction_id(
                        state, work_id, work["kind"]
                    ),
                )
                if (
                    state["provider_circuit_state"][provider]["state"]
                    == "half_open"
                ):
                    state["provider_circuit_state"][provider] = close_circuit(
                        state["provider_circuit_state"][provider]
                    )
                checkpoint = self._save_checkpoint(ctx, state, None)
                return CollectionResult(
                    "action_required",
                    checkpoint,
                    public_code=self._public_action_code(error),
                )
            raise
        work.update(
            {
                "status": "completed",
                "next_retry_at": None,
                "last_safe_failure_class": None,
            }
        )
        state["provider_circuit_state"][provider] = close_circuit(
            state["provider_circuit_state"][provider]
        )
        direction_id = self._v4_work_direction_id(
            state, work_id, work["kind"]
        )
        if direction_id is not None:
            self._refresh_v4_direction_status(state, direction_id)
        self._save_checkpoint(ctx, state, None)
        return None

    @staticmethod
    def _reactivate_v4_direction(state, direction_id):
        if direction_id is None:
            return
        direction = next(
            item
            for item in state["direction_history"]
            if item["direction_id"] == direction_id
        )
        direction["status"] = "active"

    @classmethod
    def _v4_work_direction_id(cls, state, work_id, kind):
        if kind in {"search", "post", "comments"}:
            return parse_work_key(work_id).direction_id
        if kind != "candidate_profile":
            return None
        found = cls._find_v4_pending_profile(state, work_id)
        return found[1]["direction_id"] if found is not None else None

    @classmethod
    def _v4_work_belongs_to_direction(
        cls, state, work_id, work, direction_id
    ):
        return cls._v4_work_direction_id(
            state, work_id, work.get("kind")
        ) == direction_id

    @classmethod
    def _refresh_v4_direction_status(cls, state, direction_id):
        direction = next(
            item
            for item in state["direction_history"]
            if item["direction_id"] == direction_id
        )
        direction_state = state["direction_state"][direction_id]
        if (
            direction_state["frontier_has_more"]
            and not direction_state["frontier_post_ids"]
        ):
            direction_state["source_exhausted"] = False
            state["work_unit_state"].setdefault(
                f"search:{direction_id}:{direction_state['search_pages']}",
                cls._ready_work("search"),
            )
        statuses = {
            work["status"]
            for work_id, work in state["work_unit_state"].items()
            if cls._v4_work_belongs_to_direction(
                state, work_id, work, direction_id
            )
        }
        if statuses & {"ready", "cooling_down"}:
            direction["status"] = "active"
        elif direction_state["frontier_post_ids"]:
            direction["status"] = "active"
        elif "soft_paused" in statuses:
            direction_state["source_exhausted"] = True
            direction["status"] = "soft_paused"
        elif direction_state["source_exhausted"]:
            direction["status"] = "exhausted"
        else:
            direction["status"] = "exhausted"
            direction_state["source_exhausted"] = True

    def _execute_v4_search(self, ctx, state, work_id) -> None:
        reference = parse_work_key(work_id)
        direction_id = reference.direction_id
        page_no = reference.page_no
        direction = next(
            item
            for item in state["direction_history"]
            if item["direction_id"] == direction_id
        )
        direction_state = state["direction_state"][direction_id]
        cursor = direction_state["search_cursor"]
        cycle = state["work_unit_state"][work_id]["retry_cycle"]
        page, call_id, call_key = self._provider_direction_call(
            ctx,
            state,
            direction_id,
            "search_posts",
            {
                "query": direction["keyword"],
                "cursor": cursor,
            },
            lambda key: self.rednote_client.search_posts(
                direction["keyword"], cursor, key
            ),
            call_key=(
                f"collect:{ctx.run['id']}:search:{direction_id}:"
                f"{page_no}:cycle:{cycle}:v3"
            ),
        )
        discovered = {
            post_id
            for item in state["direction_state"].values()
            for post_id in item["discovered_post_ids"]
        }
        page_post_ids = []
        for summary in page.posts:
            self._persist_source(
                ctx,
                state,
                summary,
                call_id,
                direction_id,
                "search_posts",
                call_key,
            )
            post_id = summary.source_post_id
            if post_id in discovered or not self._image_summary(summary):
                continue
            direction_state["discovered_post_ids"].append(post_id)
            page_post_ids.append(post_id)
            discovered.add(post_id)
        direction_state["search_pages"] += 1
        direction_state["frontier_post_ids"].extend(page_post_ids)
        direction_state["search_cursor"] = page.cursor if page.has_more else None
        direction_state["frontier_has_more"] = bool(page.has_more)
        direction_state["source_exhausted"] = False
        self._release_v4_frontier_post(state, direction_id)

    @classmethod
    def _release_v4_frontier_post(cls, state, direction_id) -> bool:
        direction_state = state["direction_state"][direction_id]
        frontier = direction_state["frontier_post_ids"]
        if frontier:
            post_id = frontier.pop(0)
            state["post_state"][post_id] = {
                "direction_id": direction_id,
                "detail_status": "pending",
                "comment_cursor": None,
                "comment_pages": 0,
                "settled_comment_pages": 0,
                "usable_unique_personas": 0,
                "last_page_gain": 0,
                "has_more": True,
            }
            state["work_unit_state"][
                f"post:{direction_id}:{post_id}"
            ] = cls._ready_work("post")
            direction_state["source_exhausted"] = False
            return True
        if direction_state["frontier_has_more"]:
            state["work_unit_state"].setdefault(
                f"search:{direction_id}:{direction_state['search_pages']}",
                cls._ready_work("search"),
            )
            direction_state["source_exhausted"] = False
            return False
        direction_state["source_exhausted"] = True
        return False

    def _execute_v4_release_frontier(
        self, ctx, state, direction_id
    ) -> None:
        if not self._release_v4_frontier_post(state, direction_id):
            raise RuntimeError("frontier release found no local post")
        self._refresh_v4_direction_status(state, direction_id)
        self._save_checkpoint(ctx, state, None)

    @staticmethod
    def _settle_v4_post_detail(
        state, direction_id, post_id, *, processed
    ) -> None:
        direction_state = state["direction_state"][direction_id]
        post_state = state["post_state"][post_id]
        if post_id not in direction_state["attempted_post_ids"]:
            direction_state["attempted_post_ids"].append(post_id)
        if processed:
            if post_id not in direction_state["processed_post_ids"]:
                direction_state["processed_post_ids"].append(post_id)
                state["processed_post_count"] += 1
            post_state["detail_status"] = "processed"
            return
        post_state["detail_status"] = "content_failed"
        post_state["comment_cursor"] = None
        post_state["has_more"] = False

    def _execute_v4_post(self, ctx, state, work_id, target) -> None:
        reference = parse_work_key(work_id)
        direction_id = reference.direction_id
        post_id = reference.post_id
        cycle = state["work_unit_state"][work_id]["retry_cycle"]
        (detail, author), call_id, call_key = self._provider_direction_call(
            ctx,
            state,
            direction_id,
            "fetch_post",
            {"post_id": post_id, "note_kind": "image"},
            lambda key: self.rednote_client.fetch_post(post_id, key),
            call_key=(
                f"collect:{ctx.run['id']}:post:{post_id}:"
                f"cycle:{cycle}:v3"
            ),
        )
        if (
            detail.source_post_id != post_id
            or author.source_account_id != detail.author_account_id
        ):
            raise ProviderError(
                "invalid_response", False, "invalid_response"
            )
        if "video" in detail.media_types:
            self._settle_v4_post_detail(
                state, direction_id, post_id, processed=False
            )
            self._release_v4_frontier_post(state, direction_id)
            return
        post_snapshot = self._persist_source(
            ctx,
            state,
            detail,
            call_id,
            direction_id,
            "fetch_post",
            call_key,
        )
        author_snapshot = self._persist_source(
            ctx,
            state,
            author,
            call_id,
            direction_id,
            "fetch_post",
            call_key,
        )
        author_evidence = self.evidence_service.create_account_metadata(
            author.source_account_id,
            author_snapshot,
            self._now(),
        )
        self._settle_v4_post_detail(
            state, direction_id, post_id, processed=True
        )
        post_text = detail.body_text or detail.title
        self._queue_v4_profile_candidates(
            ctx,
            state,
            direction_id,
            post_id,
            self._candidate_from_author(
                author,
                detail,
                post_snapshot,
                post_text,
                author_snapshot,
                author_evidence,
            ),
            source_kind="post_author",
            comment_page_no=None,
            target=target,
        )
        if len(state["provisional_persona_ids"]) < target:
            state["work_unit_state"][
                f"comments:{direction_id}:{post_id}:0"
            ] = self._ready_work("comments")

    def _execute_v4_comments(self, ctx, state, work_id, target) -> None:
        reference = parse_work_key(work_id)
        direction_id = reference.direction_id
        post_id = reference.post_id
        page_no = reference.page_no
        post_state = state["post_state"][post_id]
        if page_no != post_state["comment_pages"]:
            raise RuntimeError("comment work page does not match checkpoint")
        loader = getattr(self.evidence_service, "snapshot_for_post", None)
        if not callable(loader):
            raise ValueError(
                "resuming comment pagination requires post context lookup"
            )
        post_snapshot, post_text = loader(ctx.run["id"], post_id)
        queued = self._collect_v4_comment_page(
            ctx, state, direction_id, post_id, post_snapshot, post_text
        )
        if (
            queued == 0
            and len(state["provisional_persona_ids"]) < target
            and not self._pending_v4_post_profiles(
                state, direction_id, post_id
            )
        ):
            self._finalize_v4_comment_page(
                ctx, state, direction_id, post_id
            )

    def _refresh_v4_comment_work_status(
        self,
        ctx,
        state,
        direction_id,
        post_id,
    ):
        post_state = state["post_state"][post_id]
        work_id = (
            f"comments:{direction_id}:{post_id}:"
            f"{post_state['comment_pages']}"
        )
        work = state["work_unit_state"].get(work_id)
        if not isinstance(work, dict) or work.get("kind") != "comments":
            return
        if not post_state["has_more"] or post_state["last_page_gain"] == 0:
            status = "exhausted"
        elif (
            post_state["comment_pages"]
            >= ctx.config.scheduler.max_comment_pages_per_post
            or post_state["usable_unique_personas"]
            >= ctx.config.scheduler.post_probe_target
        ):
            status = "soft_paused"
        else:
            status = "ready"
        work.update(
            {
                "status": status,
                "next_retry_at": None,
                "last_safe_failure_class": None,
            }
        )

    def _collect_v4_comment_page(
        self,
        ctx,
        state,
        direction_id,
        post_id,
        post_snapshot,
        post_text,
    ) -> int:
        post_state = state["post_state"][post_id]
        cursor = post_state["comment_cursor"]
        page_no = post_state["comment_pages"]
        work_id = f"comments:{direction_id}:{post_id}:{page_no}"
        cycle = state["work_unit_state"][work_id]["retry_cycle"]
        page, call_id, call_key = self._provider_direction_call(
            ctx,
            state,
            direction_id,
            "fetch_comments",
            {
                "post_id": post_id,
                "cursor": cursor,
            },
            lambda key: self.rednote_client.fetch_comments(
                post_id, cursor, key
            ),
            call_key=(
                f"collect:{ctx.run['id']}:comments:{post_id}:{page_no}:"
                f"cycle:{cycle}:v3"
            ),
        )
        candidates = self._candidates_from_comments(
            ctx,
            state,
            page.comments,
            call_id,
            direction_id,
            call_key,
            post_snapshot,
            post_text,
        )
        queued = self._queue_v4_profile_candidates(
            ctx,
            state,
            direction_id,
            post_id,
            candidates,
            source_kind="comment_page",
            comment_page_no=page_no,
        )
        post_state["comment_pages"] += 1
        state["comment_page_count"] += 1
        post_state["comment_cursor"] = page.cursor if page.has_more else None
        post_state["has_more"] = bool(page.has_more)
        post_state["last_page_gain"] = 0
        return queued

    def _queue_v4_profile_candidates(
        self,
        ctx,
        state,
        direction_id,
        post_id,
        candidates,
        *,
        source_kind,
        comment_page_no,
        target=None,
    ) -> int:
        if target is None:
            target = int(ctx.config.valid_persona_limit)
        pending = self._prepare_profile_candidates(
            ctx, state, direction_id, candidates
        )
        queued = 0
        for candidate, packet in pending:
            if len(state["provisional_persona_ids"]) >= target:
                break
            profile_state = state["candidate_profile_state"].setdefault(
                candidate.source_account_id, {}
            )
            if profile_state.get("pending_profile") is not None:
                continue
            prefix = (
                f"candidate-profile:"
                f"{_safe_fragment(candidate.source_account_id)}:"
            )
            sequence = 1 + sum(
                1
                for existing_id in state["work_unit_state"]
                if existing_id.startswith(prefix)
            )
            work_id = f"{prefix}{sequence}"
            profile_state["pending_profile"] = {
                "work_unit_id": work_id,
                "direction_id": direction_id,
                "post_id": post_id,
                "candidate_id": packet.candidate_id,
                "display_name": candidate.display_name,
                "post_evidence_ref": packet.post_evidence_ref,
                "expression_context_refs": {
                    ref: list(context_refs)
                    for ref, context_refs in packet.expression_context_refs.items()
                },
                "allowed_evidence_refs": sorted(
                    packet.allowed_evidence_refs
                ),
                "account_snapshot_id": candidate.account_snapshot_id,
                "account_evidence_id": candidate.account_evidence_id,
                "source_kind": source_kind,
                "comment_page_no": comment_page_no,
            }
            state["work_unit_state"][work_id] = self._ready_work(
                "candidate_profile"
            )
            queued += 1
        return queued

    def _execute_v4_profile(self, ctx, state, work_id, target) -> None:
        found = self._find_v4_pending_profile(state, work_id)
        if found is None:
            raise RuntimeError("candidate profile work has no durable payload")
        account_id, pending = found
        contexts = {
            ref: tuple(context_refs)
            for ref, context_refs in pending[
                "expression_context_refs"
            ].items()
        }
        loader_contexts = dict(contexts)
        post_evidence_ref = pending["post_evidence_ref"]
        if post_evidence_ref not in {
            ref
            for context_refs in loader_contexts.values()
            for ref in context_refs
        }:
            first_expression_ref = next(iter(loader_contexts))
            loader_contexts[first_expression_ref] = (
                *loader_contexts[first_expression_ref],
                post_evidence_ref,
            )
        evidence = self.evidence_service.load_candidate_evidence_texts(
            account_id,
            loader_contexts,
        )
        evidence, contexts, allowed_evidence_refs = (
            _drop_empty_optional_contexts(
                evidence,
                contexts,
                post_evidence_ref,
                pending["allowed_evidence_refs"],
            )
        )
        pending["expression_context_refs"] = {
            expression_ref: list(context_refs)
            for expression_ref, context_refs in contexts.items()
        }
        pending["allowed_evidence_refs"] = sorted(allowed_evidence_refs)
        packet = CandidateEvidencePacket(
            candidate_id=pending["candidate_id"],
            source_account_id=account_id,
            display_name=pending["display_name"],
            post_evidence_ref=pending["post_evidence_ref"],
            evidence_text_by_ref=evidence,
            expression_context_refs=contexts,
            allowed_evidence_refs=allowed_evidence_refs,
            direction_id=pending["direction_id"],
        )
        identity_account = None
        if (
            pending["account_snapshot_id"] is not None
            and pending["account_evidence_id"] is not None
        ):
            identity_account = self.evidence_service.load_account_identity(
                account_id,
                pending["account_snapshot_id"],
                pending["account_evidence_id"],
            )
        candidate = _Candidate(
            account_id,
            pending["display_name"],
            "",
            pending["post_evidence_ref"],
            evidence[pending["post_evidence_ref"]],
            [],
            account=identity_account,
            account_snapshot_id=pending["account_snapshot_id"],
            account_evidence_id=pending["account_evidence_id"],
        )

        def guard_request():
            self._sync_usage(ctx, state)
            self._guard_external(
                ctx, state, "deepseek", "candidate_profile_batch"
            )

        service = self._profile_service(ctx)
        if isinstance(service, CandidateProfileBatchService):
            results = service.profile(
                (packet,),
                self.query_plan.persona_dimension_schema,
                before_request=guard_request,
                retry_cycle=state["work_unit_state"][work_id][
                    "retry_cycle"
                ],
            )
        else:
            guard_request()
            results = service.profile(
                (packet,), self.query_plan.persona_dimension_schema
            )
        self._sync_usage(ctx, state)
        result = results[packet.candidate_id]
        if isinstance(result, CandidateProfileFailure):
            if not self._has_usable_profile(state, account_id):
                self._record_candidate(
                    ctx,
                    candidate,
                    "ambiguous",
                    result.error_code,
                    None,
                    {
                        "filter_stage": "candidate_profile",
                        "allowed_evidence_refs": sorted(
                            packet.allowed_evidence_refs
                        ),
                    },
                )
                self._mark_observed(
                    state, account_id, "technical_failure"
                )
            gained = 0
        else:
            before = state["direction_state"][pending["direction_id"]][
                "usable_unique_personas"
            ]
            self._persist_profile(
                ctx,
                state,
                pending["direction_id"],
                candidate,
                packet,
                result,
                target,
            )
            gained = (
                state["direction_state"][pending["direction_id"]][
                    "usable_unique_personas"
                ]
                - before
            )
        self._settle_v4_profile(
            ctx, state, work_id, gained=gained, target=target
        )

    @staticmethod
    def _find_v4_pending_profile(state, work_id):
        found = [
            (account_id, profile_state["pending_profile"])
            for account_id, profile_state in state[
                "candidate_profile_state"
            ].items()
            if isinstance(profile_state.get("pending_profile"), dict)
            and profile_state["pending_profile"].get("work_unit_id")
            == work_id
        ]
        if len(found) > 1:
            raise RuntimeError("candidate profile work has duplicate payloads")
        return found[0] if found else None

    @staticmethod
    def _pending_v4_post_profiles(state, direction_id, post_id):
        return [
            profile_state["pending_profile"]
            for profile_state in state["candidate_profile_state"].values()
            if isinstance(profile_state.get("pending_profile"), dict)
            and profile_state["pending_profile"].get("direction_id")
            == direction_id
            and profile_state["pending_profile"].get("post_id") == post_id
        ]

    def _record_v4_profile_content_failure(
        self, ctx, state, work_id, error_code
    ):
        found = self._find_v4_pending_profile(state, work_id)
        if found is None:
            raise RuntimeError("candidate profile work has no durable payload")
        account_id, pending = found
        candidate = _Candidate(
            account_id,
            pending["display_name"],
            "",
            pending["post_evidence_ref"],
            "",
            [],
            account_snapshot_id=pending["account_snapshot_id"],
            account_evidence_id=pending["account_evidence_id"],
        )
        if not self._has_usable_profile(state, account_id):
            self._record_candidate(
                ctx,
                candidate,
                "ambiguous",
                error_code,
                None,
                {
                    "filter_stage": "candidate_profile",
                    "allowed_evidence_refs": sorted(
                        pending["allowed_evidence_refs"]
                    ),
                },
            )
            self._mark_observed(
                state, account_id, "technical_failure"
            )

    def _settle_v4_profile(
        self, ctx, state, work_id, *, gained, target
    ):
        found = self._find_v4_pending_profile(state, work_id)
        if found is None:
            raise RuntimeError("candidate profile work has no durable payload")
        account_id, pending = found
        direction_id = pending["direction_id"]
        post_id = pending["post_id"]
        source_kind = pending["source_kind"]
        post_state = state["post_state"].get(post_id)
        if post_state is not None:
            post_state["usable_unique_personas"] += gained
            if source_kind == "comment_page":
                post_state["last_page_gain"] += gained
        state["candidate_profile_state"][account_id].pop(
            "pending_profile", None
        )
        if self._pending_v4_post_profiles(state, direction_id, post_id):
            self._refresh_v4_direction_status(state, direction_id)
            return
        if len(state["provisional_persona_ids"]) >= target:
            self._refresh_v4_direction_status(state, direction_id)
            return
        if (
            post_state is not None
            and post_state["comment_pages"]
            > post_state["settled_comment_pages"]
        ):
            self._finalize_v4_comment_page(
                ctx, state, direction_id, post_id
            )
        self._refresh_v4_direction_status(state, direction_id)

    def _finalize_v4_comment_page(
        self, ctx, state, direction_id, post_id
    ):
        post_state = state["post_state"][post_id]
        if (
            post_state["comment_pages"]
            != post_state["settled_comment_pages"] + 1
        ):
            raise RuntimeError("comment page settlement is not atomic")
        post_state["settled_comment_pages"] += 1
        direction_state = state["direction_state"][direction_id]
        processed_post_ids = direction_state["processed_post_ids"]
        if (
            len(processed_post_ids)
            >= int(ctx.config.scheduler.initial_posts_per_direction)
            and direction_state["usable_unique_personas"] == 0
            and all(
                state["post_state"][processed_post_id][
                    "settled_comment_pages"
                ]
                >= 1
                for processed_post_id in processed_post_ids
            )
        ):
            self._retire_v4_zero_yield_direction(
                state, direction_id
            )
            return
        next_work_id = (
            f"comments:{direction_id}:{post_id}:"
            f"{post_state['comment_pages']}"
        )
        state["work_unit_state"].setdefault(
            next_work_id, self._ready_work("comments")
        )
        self._refresh_v4_comment_work_status(
            ctx, state, direction_id, post_id
        )

    @classmethod
    def _retire_v4_zero_yield_direction(cls, state, direction_id):
        direction_state = state["direction_state"][direction_id]
        direction_state["frontier_post_ids"] = []
        direction_state["frontier_has_more"] = False
        direction_state["search_cursor"] = None
        direction_state["source_exhausted"] = True
        direction = next(
            item
            for item in state["direction_history"]
            if item["direction_id"] == direction_id
        )
        direction["status"] = "exhausted"
        for work_id, work in state["work_unit_state"].items():
            reference = parse_work_key(work_id)
            if (
                reference.direction_id == direction_id
                and reference.kind in {"search", "post", "comments"}
                and work["status"] in {"ready", "cooling_down", "soft_paused"}
            ):
                work.update(
                    {
                        "status": "exhausted",
                        "next_retry_at": None,
                        "last_safe_failure_class": None,
                    }
                )

    def _execute_v4_expansion(self, ctx, state, action):
        work_id = f"direction-expansion:{action.expansion_round}"
        state["work_unit_state"].setdefault(
            work_id, self._ready_work("direction_expansion")
        )
        planner = self.feedback_planner
        if planner is None:
            raise RuntimeError(
                "v4 direction expansion requires a query planner"
            )
        authorization = authorize_circuit_probe(
            state["provider_circuit_state"]["deepseek"],
            _safe_fragment(work_id),
            self._now(),
        )
        state["provider_circuit_state"]["deepseek"] = authorization[
            "circuit"
        ]
        if not authorization["authorized"]:
            work = state["work_unit_state"][work_id]
            work["status"] = "cooling_down"
            work["next_retry_at"] = authorization["circuit"][
                "next_probe_at"
            ]
            work["last_safe_failure_class"] = "transient_failure"
            self._save_checkpoint(ctx, state, None)
            return None
        yield_summary = {
            "remaining_target": (
                int(ctx.config.valid_persona_limit)
                - len(state["provisional_persona_ids"])
            ),
            "direction_history": _copy_json(state["direction_history"]),
            "direction_yield": _copy_json(state["direction_state"]),
        }
        try:
            expansion = planner.expand(
                self.query_plan,
                ctx.plan["output_locale"],
                yield_summary,
                action.expansion_round,
                action.slot_count,
                retry_cycle=state["work_unit_state"][work_id][
                    "retry_cycle"
                ],
                direction_history=tuple(state["direction_history"]),
            )
        except PlannerOutputInvalid as error:
            work = state["work_unit_state"][work_id]
            work.update(
                {
                    "retry_cycle": error.next_retry_cycle,
                    "status": "ready",
                    "next_retry_at": None,
                    "last_safe_failure_class": "global_external_failure",
                }
            )
            if state["provider_circuit_state"]["deepseek"]["state"] == "half_open":
                state["provider_circuit_state"]["deepseek"] = close_circuit(
                    state["provider_circuit_state"]["deepseek"]
                )
            checkpoint = self._save_checkpoint(ctx, state, None)
            return CollectionResult(
                "action_required",
                checkpoint,
                public_code="planner_output_invalid",
            )
        except ProviderError as error:
            work = state["work_unit_state"][work_id]
            state["expansion_round"] = action.expansion_round
            if error.scope == "content_failure":
                work.update(
                    {
                        "status": "exhausted",
                        "next_retry_at": None,
                        "last_safe_failure_class": "content_failure",
                    }
                )
                state["recoverable_content_failure_count"] += 1
                if (
                    state["provider_circuit_state"]["deepseek"]["state"]
                    == "half_open"
                ):
                    state["provider_circuit_state"]["deepseek"] = close_circuit(
                        state["provider_circuit_state"]["deepseek"]
                    )
                self._save_checkpoint(ctx, state, None)
                return None
            if error.scope == "transient_failure":
                work["transient_failure_count"] += 1
                work["retry_cycle"] += 1
                work["status"] = "cooling_down"
                work["next_retry_at"] = next_retry_at(
                    self._now(),
                    work["transient_failure_count"],
                    error.retry_after_seconds,
                    ctx.config.resilience,
                )
                work["last_safe_failure_class"] = "transient_failure"
                state["provider_circuit_state"]["deepseek"] = (
                    record_transient_failure(
                        state["provider_circuit_state"]["deepseek"],
                        _safe_fragment(work_id),
                        self._now(),
                        ctx.config.resilience,
                    )
                )
                self._save_checkpoint(ctx, state, None)
                return None
            if error.scope == "global_external_failure":
                if self._can_finish_v4_after_resource_limit(state, error):
                    return self._finish_v4_after_resource_limit(
                        ctx,
                        state,
                        "deepseek",
                    )
                work.update(
                    {
                        "status": "ready",
                        "next_retry_at": None,
                        "last_safe_failure_class": "global_external_failure",
                    }
                )
                if (
                    state["provider_circuit_state"]["deepseek"]["state"]
                    == "half_open"
                ):
                    state["provider_circuit_state"]["deepseek"] = close_circuit(
                        state["provider_circuit_state"]["deepseek"]
                    )
                checkpoint = self._save_checkpoint(ctx, state, None)
                return CollectionResult(
                    "action_required",
                    checkpoint,
                    public_code=self._public_action_code(error),
                )
            raise
        state["expansion_round"] = action.expansion_round
        if expansion.no_new_direction:
            state["planner_exhausted"] = True
        for direction in expansion.directions:
            state["direction_history"].append(
                {
                    "direction_id": direction.direction_id,
                    "keyword": direction.keyword,
                    "priority": direction.initial_priority,
                    "status": "active",
                }
            )
            state["direction_state"][direction.direction_id] = {
                "search_cursor": None,
                "search_pages": 0,
                "discovered_post_ids": [],
                "attempted_post_ids": [],
                "processed_post_ids": [],
                "frontier_post_ids": [],
                "frontier_has_more": False,
                "provider_calls": 0,
                "usable_unique_personas": 0,
                "source_exhausted": False,
            }
            state["work_unit_state"][
                f"search:{direction.direction_id}:0"
            ] = self._ready_work("search")
        state["work_unit_state"][work_id].update(
            {
                "status": "completed",
                "next_retry_at": None,
                "last_safe_failure_class": None,
            }
        )
        state["provider_circuit_state"]["deepseek"] = close_circuit(
            state["provider_circuit_state"]["deepseek"]
        )
        self._save_checkpoint(ctx, state, None)
        return None

    def _directions(self) -> list[dict[str, Any]]:
        raw = getattr(self.query_plan, "search_directions", None)
        if not isinstance(raw, (list, tuple)) or not raw:
            raise ValueError("query plan requires search directions")
        result = []
        for item in raw:
            direction_id = getattr(item, "direction_id", None)
            keyword = getattr(item, "keyword", None)
            priority = getattr(item, "initial_priority", None)
            if (
                not isinstance(direction_id, str)
                or not direction_id
                or not isinstance(keyword, str)
                or not keyword
                or type(priority) is not int
            ):
                raise ValueError("query plan direction is invalid")
            result.append(
                {
                    "direction_id": direction_id,
                    "keyword": keyword,
                    "initial_priority": priority,
                }
            )
        if len({item["direction_id"] for item in result}) != len(result):
            raise ValueError("direction ids must be unique")
        return result

    def _restore_state(self, ctx, directions):
        raw = ((ctx.run.get("step") or {}).get("checkpoint")) or None
        ids = tuple(item["direction_id"] for item in directions)
        if raw is None:
            state = {
                "schema_version": 3,
                "direction_state": {
                    direction_id: {
                        "search_cursor": None,
                        "search_pages": 0,
                        "processed_post_ids": [],
                        "provider_calls": 0,
                        "usable_unique_personas": 0,
                        "source_exhausted": False,
                    }
                    for direction_id in ids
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
                "started_at": _canonical_time(
                    ctx.run.get("created_at") or self._now()
                ),
            }
        else:
            checkpoint = CollectionCheckpoint.from_dict(
                raw, expected_direction_ids=ids
            )
            state = checkpoint.to_dict()
            state["stop_reason"] = None
        self._sync_usage(ctx, state)
        return state

    def _checkpoint(self, state, stop_reason):
        payload = {
                "schema_version": state["schema_version"],
                "direction_state": state["direction_state"],
                "post_state": state["post_state"],
                "observed_account_ids": state["observed_account_ids"],
                "candidate_profile_state": state[
                    "candidate_profile_state"
                ],
                "provisional_persona_ids": state[
                    "provisional_persona_ids"
                ],
                "processed_post_count": state["processed_post_count"],
                "comment_page_count": state["comment_page_count"],
                "provider_calls_made": state["provider_calls_made"],
                "model_calls_made": state["model_calls_made"],
                "recoverable_content_failure_count": state[
                    "recoverable_content_failure_count"
                ],
                "safe_source_observation_count": state[
                    "safe_source_observation_count"
                ],
                "stop_reason": stop_reason,
                "started_at": state["started_at"],
            }
        if state["schema_version"] == 4:
            payload.update(
                {
                    "direction_history": state["direction_history"],
                    "work_unit_state": state["work_unit_state"],
                    "provider_circuit_state": state[
                        "provider_circuit_state"
                    ],
                    "expansion_round": state["expansion_round"],
                    "planner_exhausted": state["planner_exhausted"],
                }
            )
        return CollectionCheckpoint.from_dict(
            payload,
            expected_direction_ids=tuple(state["direction_state"]),
        )

    def _save_checkpoint(self, ctx, state, stop_reason):
        checkpoint = self._checkpoint(state, stop_reason)
        ctx.repo.save_step_checkpoint(
            ctx.run["id"],
            "collecting",
            checkpoint.to_dict(),
            self._now(),
        )
        return checkpoint

    def _terminal_reason(self, ctx, state, target):
        if len(state["provisional_persona_ids"]) >= target:
            return "target_reached"
        if (
            state["processed_post_count"]
            >= ctx.config.scheduler.max_posts_per_run
        ):
            return "post_cap"
        if (
            state["safe_source_observation_count"] == 0
            and state["recoverable_content_failure_count"] > 0
            and all(
                item["source_exhausted"]
                for item in state["direction_state"].values()
            )
        ):
            return "technical_failure"
        if all(
            item["source_exhausted"]
            for item in state["direction_state"].values()
        ):
            return "sources_exhausted"
        return "low_yield"

    @staticmethod
    def _image_summary(summary: PostDTO) -> bool:
        return "video" not in summary.media_types

    def _open_next_post(
        self, ctx, state, directions, direction_id, target
    ) -> None:
        direction = next(
            item for item in directions if item["direction_id"] == direction_id
        )
        direction_state = state["direction_state"][direction_id]
        if direction_state["source_exhausted"]:
            return
        cursor = direction_state["search_cursor"]
        page_no = direction_state["search_pages"]
        try:
            page, call_id, call_key = self._provider_direction_call(
                ctx,
                state,
                direction_id,
                "search_posts",
                {"query": direction["keyword"], "cursor": cursor},
                lambda key: self.rednote_client.search_posts(
                    direction["keyword"], cursor, key
                ),
                call_key=(
                    f"collect:{ctx.run['id']}:search:{direction_id}:"
                    f"{page_no}:v2"
                ),
            )
        except ProviderError as error:
            if not _is_recoverable_content_error(error):
                raise
            direction_state["search_cursor"] = None
            direction_state["source_exhausted"] = True
            state["recoverable_content_failure_count"] += 1
            return
        selected = None
        processed = {
            post_id
            for item in state["direction_state"].values()
            for post_id in item["processed_post_ids"]
        }
        for summary in page.posts:
            self._persist_source(
                ctx,
                state,
                summary,
                call_id,
                direction_id,
                "search_posts",
                call_key,
            )
            if (
                selected is None
                and summary.source_post_id not in processed
                and self._image_summary(summary)
            ):
                selected = summary
        if selected is None:
            direction_state["search_pages"] += 1
            direction_state["search_cursor"] = (
                page.cursor if page.has_more else None
            )
            direction_state["source_exhausted"] = not page.has_more
            return
        if (
            state["processed_post_count"]
            >= ctx.config.scheduler.max_posts_per_run
        ):
            raise _StopCollection("post_cap")
        self._process_new_post(
            ctx, state, direction_id, selected, target
        )

    def _process_new_post(
        self, ctx, state, direction_id, summary, target
    ) -> None:
        post_id = summary.source_post_id
        if any(
            post_id in item["processed_post_ids"]
            for item in state["direction_state"].values()
        ):
            return
        try:
            (detail, author), call_id, call_key = (
                self._provider_direction_call(
                    ctx,
                    state,
                    direction_id,
                    "fetch_post",
                    {"post_id": post_id, "note_kind": "image"},
                    lambda key: self.rednote_client.fetch_post(post_id, key),
                    call_key=f"collect:{ctx.run['id']}:post:{post_id}:v2",
                )
            )
            if (
                detail.source_post_id != post_id
                or detail.author_account_id != summary.author_account_id
                or author.source_account_id != detail.author_account_id
            ):
                raise ProviderError(
                    "invalid_response",
                    False,
                    "invalid_response",
                )
        except ProviderError as error:
            if not _is_recoverable_content_error(error):
                raise
            direction_state = state["direction_state"][direction_id]
            direction_state["processed_post_ids"].append(post_id)
            state["processed_post_count"] += 1
            state["recoverable_content_failure_count"] += 1
            return
        if "video" in detail.media_types:
            direction_state = state["direction_state"][direction_id]
            direction_state["processed_post_ids"].append(post_id)
            state["processed_post_count"] += 1
            return
        post_snapshot = self._persist_source(
            ctx,
            state,
            detail,
            call_id,
            direction_id,
            "fetch_post",
            call_key,
        )
        author_snapshot = self._persist_source(
            ctx,
            state,
            author,
            call_id,
            direction_id,
            "fetch_post",
            call_key,
        )
        author_evidence = self.evidence_service.create_account_metadata(
            author.source_account_id,
            author_snapshot,
            self._now(),
        )
        direction_state = state["direction_state"][direction_id]
        direction_state["processed_post_ids"].append(post_id)
        state["processed_post_count"] += 1
        state["post_state"][post_id] = {
            "direction_id": direction_id,
            "comment_cursor": None,
            "comment_pages": 0,
            "usable_unique_personas": 0,
            "last_page_gain": 0,
            "has_more": True,
        }
        post_text = detail.body_text or detail.title
        author_candidates = self._candidate_from_author(
            author,
            detail,
            post_snapshot,
            post_text,
            author_snapshot,
            author_evidence,
        )
        self._profile_candidates(
            ctx,
            state,
            direction_id,
            post_id,
            author_candidates,
            target,
        )
        if len(state["provisional_persona_ids"]) >= target:
            return
        for _ in range(
            ctx.config.scheduler.max_initial_comment_pages_per_post
        ):
            if not state["post_state"][post_id]["has_more"]:
                break
            if (
                state["post_state"][post_id]["usable_unique_personas"]
                >= ctx.config.scheduler.post_probe_target
            ):
                break
            self._collect_comment_page(
                ctx, state, direction_id, post_id, post_snapshot, post_text, target
            )
            if state["post_state"][post_id]["last_page_gain"] == 0:
                break
            if len(state["provisional_persona_ids"]) >= target:
                break

    def _continue_post(
        self, ctx, state, direction_id, post_id, target
    ) -> None:
        post_state = state["post_state"][post_id]
        post_snapshot = post_state.get("post_snapshot_id")
        post_text = post_state.get("post_text")
        if post_snapshot is None or post_text is None:
            detail_snapshot = getattr(
                self.evidence_service, "snapshot_for_post", None
            )
            if not callable(detail_snapshot):
                raise ValueError(
                    "resuming comment pagination requires post context lookup"
                )
            post_snapshot, post_text = detail_snapshot(
                ctx.run["id"], post_id
            )
        self._collect_comment_page(
            ctx, state, direction_id, post_id, post_snapshot, post_text, target
        )

    def _collect_comment_page(
        self,
        ctx,
        state,
        direction_id,
        post_id,
        post_snapshot,
        post_text,
        target,
    ) -> None:
        post_state = state["post_state"][post_id]
        cursor = post_state["comment_cursor"]
        page_no = post_state["comment_pages"]
        try:
            page, call_id, call_key = self._provider_direction_call(
                ctx,
                state,
                direction_id,
                "fetch_comments",
                {"post_id": post_id, "cursor": cursor},
                lambda key: self.rednote_client.fetch_comments(
                    post_id, cursor, key
                ),
                call_key=(
                    f"collect:{ctx.run['id']}:comments:{post_id}:{page_no}:v2"
                ),
            )
        except ProviderError as error:
            if error.code not in {"invalid_response", "content_unavailable"}:
                raise
            post_state["comment_cursor"] = None
            post_state["has_more"] = False
            post_state["last_page_gain"] = 0
            state["recoverable_content_failure_count"] += 1
            return
        before = state["direction_state"][direction_id][
            "usable_unique_personas"
        ]
        candidates = self._candidates_from_comments(
            ctx,
            state,
            page.comments,
            call_id,
            direction_id,
            call_key,
            post_snapshot,
            post_text,
        )
        self._profile_candidates(
            ctx, state, direction_id, post_id, candidates, target
        )
        gained = (
            state["direction_state"][direction_id][
                "usable_unique_personas"
            ]
            - before
        )
        post_state["comment_pages"] += 1
        state["comment_page_count"] += 1
        post_state["comment_cursor"] = (
            page.cursor if page.has_more else None
        )
        post_state["has_more"] = bool(page.has_more)
        post_state["last_page_gain"] = gained
        post_state["usable_unique_personas"] += gained

    def _candidate_from_author(
        self,
        author,
        detail,
        post_snapshot,
        post_text,
        account_snapshot,
        account_evidence,
    ):
        if not post_text.strip():
            return []
        evidence_id = self.evidence_service.create_person_expression(
            author.source_account_id,
            post_snapshot,
            post_text,
            None,
        )
        return [
            _Candidate(
                author.source_account_id,
                author.nickname or "REDnote user",
                author.bio_text,
                post_snapshot,
                post_text,
                [_Expression(detail, post_snapshot, None, None, evidence_id)],
                author,
                account_snapshot,
                account_evidence,
            )
        ]

    def _candidates_from_comments(
        self,
        ctx,
        state,
        comments,
        call_id,
        direction_id,
        call_key,
        post_snapshot,
        post_text,
    ):
        grouped: dict[str, _Candidate] = {}
        for comment in comments:
            comment_snapshot = self._persist_source(
                ctx,
                state,
                comment,
                call_id,
                direction_id,
                "fetch_comments",
                call_key,
            )
            self._append_expression(
                grouped,
                comment,
                comment.author_nickname,
                comment_snapshot,
                post_snapshot,
                post_snapshot,
                post_text,
                post_text,
            )
            for reply in comment.replies:
                reply_snapshot = self._persist_source(
                    ctx,
                    state,
                    reply,
                    call_id,
                    direction_id,
                    "fetch_comments",
                    call_key,
                )
                self._append_expression(
                    grouped,
                    reply,
                    reply.author_nickname,
                    reply_snapshot,
                    comment_snapshot,
                    post_snapshot,
                    post_text,
                    comment.text,
                )
        return list(grouped.values())

    def _append_expression(
        self,
        grouped,
        dto,
        display_name,
        snapshot_id,
        context_snapshot_id,
        post_snapshot,
        post_text,
        context_text,
    ):
        if not dto.text.strip():
            evidence_id = ""
        else:
            evidence_id = self.evidence_service.create_person_expression(
                dto.source_account_id,
                snapshot_id,
                dto.text,
                context_snapshot_id,
            )
        candidate = grouped.setdefault(
            dto.source_account_id,
            _Candidate(
                dto.source_account_id,
                display_name or "REDnote user",
                "",
                post_snapshot,
                post_text,
                [],
            ),
        )
        if evidence_id:
            candidate.expressions.append(
                _Expression(
                    dto,
                    snapshot_id,
                    context_snapshot_id,
                    context_text,
                    evidence_id,
                )
            )

    def _profile_candidates(
        self, ctx, state, direction_id, post_id, candidates, target
    ) -> None:
        pending = self._prepare_profile_candidates(
            ctx, state, direction_id, candidates
        )

        if not pending or len(state["provisional_persona_ids"]) >= target:
            return
        service = self._profile_service(ctx)
        pending_by_id = {
            packet.candidate_id: (candidate, packet)
            for candidate, packet in pending
        }

        def guard_request():
            self._sync_usage(ctx, state)
            if (
                state["schema_version"] != 4
                and state["model_calls_made"]
                >= ctx.config.budget.soft_model_calls
            ):
                raise _StopCollection("model_budget")
            self._guard_external(
                ctx,
                state,
                "deepseek",
                "candidate_profile_batch",
            )

        batcher = getattr(service, "profile_batches", None)
        service_guards_requests = isinstance(
            service, CandidateProfileBatchService
        )
        if callable(batcher):
            kwargs = (
                {"before_request": guard_request}
                if service_guards_requests
                else {}
            )
            batches = iter(
                batcher(
                    [packet for _candidate, packet in pending],
                    self.query_plan.persona_dimension_schema,
                    **kwargs,
                )
            )
        else:
            def one_batch():
                yield service.profile(
                    [packet for _candidate, packet in pending],
                    self.query_plan.persona_dimension_schema,
                )

            batches = iter(one_batch())
        try:
            while len(state["provisional_persona_ids"]) < target:
                if not service_guards_requests:
                    guard_request()
                try:
                    results = next(batches)
                except StopIteration:
                    break
                self._sync_usage(ctx, state)
                for candidate_id in pending_by_id:
                    if candidate_id not in results:
                        continue
                    candidate, packet = pending_by_id[candidate_id]
                    result = results[candidate_id]
                    if isinstance(result, CandidateProfileFailure):
                        self._record_candidate(
                            ctx,
                            candidate,
                            "ambiguous",
                            result.error_code,
                            None,
                            {
                                "filter_stage": "candidate_profile",
                                "allowed_evidence_refs": sorted(
                                    packet.allowed_evidence_refs
                                ),
                            },
                        )
                        self._mark_observed(
                            state,
                            candidate.source_account_id,
                            "technical_failure",
                        )
                        continue
                    self._persist_profile(
                        ctx,
                        state,
                        direction_id,
                        candidate,
                        packet,
                        result,
                        target,
                    )
                self._save_checkpoint(ctx, state, None)
        finally:
            self._sync_usage(ctx, state)

    def _prepare_profile_candidates(
        self, ctx, state, direction_id, candidates
    ):
        pending: list[tuple[_Candidate, CandidateEvidencePacket]] = []
        for candidate in candidates:
            texts = tuple(
                (
                    expression.dto.body_text
                    if isinstance(expression.dto, PostDTO)
                    else expression.dto.text
                )
                for expression in candidate.expressions
            )
            decision = deterministic_filter(
                FilterCandidate(
                    source_account_id=candidate.source_account_id,
                    nickname=candidate.display_name,
                    bio_text=candidate.bio_text,
                    expressions=texts,
                    direction_query=direction_id,
                )
            )
            if decision.status != "accepted":
                if self._has_usable_profile(
                    state, candidate.source_account_id
                ):
                    continue
                self._record_candidate(
                    ctx,
                    candidate,
                    "rejected",
                    decision.reason_code,
                    None,
                    {
                        "filter_stage": "quality",
                        "allowed_evidence_refs": [
                            item.evidence_id
                            for item in candidate.expressions
                            if item.evidence_id
                        ],
                    },
                )
                self._mark_observed(
                    state, candidate.source_account_id, "invalid"
                )
                continue
            packet = self._packet(candidate, direction_id)
            packet = self._merge_prior_expressions(
                state,
                candidate,
                packet,
            )
            if packet is None:
                continue
            pending.append((candidate, packet))
        return pending

    def _packet(self, candidate, direction_id):
        evidence = {
            candidate.post_snapshot_id: candidate.post_text,
        }
        contexts = {}
        for expression in candidate.expressions:
            text = (
                expression.dto.body_text
                if isinstance(expression.dto, PostDTO)
                else expression.dto.text
            )
            evidence[expression.evidence_id] = text
            refs = ()
            if expression.context_snapshot_id is not None:
                context_ref = expression.context_snapshot_id
                context_text = expression.context_text
                if isinstance(context_text, str) and context_text.strip():
                    evidence.setdefault(context_ref, context_text)
                    refs = (context_ref,)
            if (
                candidate.post_snapshot_id != expression.snapshot_id
                and candidate.post_snapshot_id not in refs
            ):
                refs = (*refs, candidate.post_snapshot_id)
            contexts[expression.evidence_id] = refs
        allowed = frozenset(evidence)
        return CandidateEvidencePacket(
            candidate_id=(
                f"candidate:{candidate.source_account_id}:"
                f"{_safe_fragment(candidate.post_snapshot_id)}"
            ),
            source_account_id=candidate.source_account_id,
            display_name=candidate.display_name,
            post_evidence_ref=candidate.post_snapshot_id,
            evidence_text_by_ref=evidence,
            expression_context_refs=contexts,
            allowed_evidence_refs=allowed,
            direction_id=direction_id,
        )

    def _merge_prior_expressions(self, state, candidate, packet):
        profile_state = state["candidate_profile_state"].get(
            candidate.source_account_id,
            {},
        )
        raw_contexts = profile_state.get("expression_context_refs") or {}
        prior_contexts = {
            expression_ref: tuple(context_refs)
            for expression_ref, context_refs in raw_contexts.items()
        }
        if not prior_contexts:
            return packet
        current_refs = set(packet.expression_context_refs)
        if current_refs <= set(prior_contexts):
            return None
        loader = getattr(
            self.evidence_service,
            "load_candidate_evidence_texts",
            None,
        )
        if not callable(loader):
            raise ValueError(
                "resuming candidate evidence requires evidence lookup"
            )
        prior_evidence = loader(
            candidate.source_account_id,
            prior_contexts,
        )
        contexts = {
            **prior_contexts,
            **dict(packet.expression_context_refs),
        }
        evidence = {
            **prior_evidence,
            **dict(packet.evidence_text_by_ref),
        }
        evidence, contexts, allowed_evidence_refs = (
            _drop_empty_optional_contexts(
                evidence,
                contexts,
                packet.post_evidence_ref,
                evidence,
            )
        )
        return CandidateEvidencePacket(
            candidate_id=packet.candidate_id,
            source_account_id=packet.source_account_id,
            display_name=packet.display_name,
            post_evidence_ref=packet.post_evidence_ref,
            evidence_text_by_ref=evidence,
            expression_context_refs=contexts,
            allowed_evidence_refs=allowed_evidence_refs,
            direction_id=packet.direction_id,
        )

    def _persist_profile(
        self,
        ctx,
        state,
        direction_id,
        candidate,
        packet,
        profile,
        target,
    ):
        if not isinstance(profile, CandidateProfile):
            raise TypeError("candidate profiler returned an invalid result")
        if profile.validity != "usable":
            if self._has_usable_profile(
                state, candidate.source_account_id
            ):
                return
            self._record_candidate(
                ctx,
                candidate,
                "rejected",
                profile.reason_code,
                None,
                {
                    "filter_stage": "candidate_profile",
                    "allowed_evidence_refs": sorted(
                        packet.allowed_evidence_refs
                    ),
                },
            )
            self._mark_observed(
                state, candidate.source_account_id, "invalid"
            )
            return
        account_snapshot_id = candidate.account_snapshot_id
        account_evidence_id = candidate.account_evidence_id
        identity_account = (
            candidate.account if account_evidence_id is not None else None
        )
        deferred_stop = None
        profile_state = state["candidate_profile_state"].setdefault(
            candidate.source_account_id, {}
        )
        verified_constraints = verified_constraint_audit(
            self.query_plan.target_constraints,
            packet,
            account_evidence_id=account_evidence_id,
            account=identity_account,
        )
        if self.query_plan.target_constraints:
            profile = replace(
                profile,
                cohort_eligibility=verified_constraint_eligibility(
                    self.query_plan.target_constraints,
                    verified_constraints,
                ),
            )
        if should_fetch_account(
            has_explicit_hard_constraint=bool(
                self.query_plan.target_constraints
            ),
            validity=profile.validity,
            cohort_eligibility=profile.cohort_eligibility,
            account_can_evidence_constraint=(
                account_can_evidence_constraints(
                    self.query_plan.target_constraints
                )
            ),
            target_reached=(
                len(state["provisional_persona_ids"]) >= target
            ),
        ):
            try:
                account, call_id, call_key = self._provider_direction_call(
                    ctx,
                    state,
                    direction_id,
                    "fetch_account",
                    {"account_id": candidate.source_account_id},
                    lambda key: self.rednote_client.fetch_account(
                        candidate.source_account_id, key
                    ),
                    call_key=(
                        f"collect:{ctx.run['id']}:account:"
                        f"{candidate.source_account_id}:v2"
                    ),
                )
                account_snapshot_id = self._persist_source(
                    ctx,
                    state,
                    account,
                    call_id,
                    direction_id,
                    "fetch_account",
                    call_key,
                )
                account_evidence_id = (
                    self.evidence_service.create_account_metadata(
                        candidate.source_account_id,
                        account_snapshot_id,
                        self._now(),
                    )
                )
                identity_account = account
                verified_constraints = verified_constraint_audit(
                    self.query_plan.target_constraints,
                    packet,
                    account_evidence_id=account_evidence_id,
                    account=identity_account,
                )
                profile = replace(
                    profile,
                    cohort_eligibility=verified_constraint_eligibility(
                        self.query_plan.target_constraints,
                        verified_constraints,
                    ),
                )
                profile_state["account_lookup_status"] = "succeeded"
            except ProviderError:
                profile_state["account_lookup_status"] = "technical_failure"
            except _StopCollection as stopped:
                profile_state["account_lookup_status"] = "budget_blocked"
                deferred_stop = stopped
        evidence_ids = tuple(
            [
                *packet.expression_context_refs,
                *(
                    [account_evidence_id]
                    if (
                        account_evidence_id is not None
                        and identity_account is not None
                    )
                    else []
                ),
            ]
        )
        persona_id, version_id = self.persona_service.upsert_real_from_evidence(
            source_account_id=candidate.source_account_id,
            display_name=candidate.display_name,
            evidence_ids=evidence_ids,
            quality={"evidence_depth": profile.evidence_depth},
            now=self._now(),
            account=identity_account,
        )
        audit = {
            "filter_stage": "candidate_profile",
            "allowed_evidence_refs": sorted(
                {
                    *packet.allowed_evidence_refs,
                    *(
                        [account_evidence_id]
                        if account_evidence_id is not None
                        else []
                    ),
                }
            ),
            "accepted_persona_version_id": version_id,
            "account_metadata_evidence_ref": account_evidence_id,
            "verified_constraints": verified_constraints,
        }
        self._record_candidate(
            ctx,
            candidate,
            "accepted",
            profile.reason_code,
            persona_id,
            audit,
            account_snapshot_id=account_snapshot_id,
        )
        sequence = profile_state.get("discovered_sequence")
        values = [
            {
                "dimension_key": item.dimension_key,
                "value": (
                    list(item.value)
                    if isinstance(item.value, tuple)
                    else item.value
                ),
                "status": item.status,
                "confidence": item.confidence,
                "evidence_refs": list(item.evidence_refs),
            }
            for item in profile.dimension_values
        ]
        persisted = ctx.repo.upsert_study_persona_profile(
            ctx.run["id"],
            candidate.source_account_id,
            persona_id,
            version_id,
            sequence,
            profile.evidence_depth,
            profile.cohort_eligibility,
            values,
            tuple(sorted(packet.allowed_evidence_refs)),
            self._now(),
        )
        sequence = persisted.get("discovered_sequence", sequence)
        profile_state.update(
            {
                "status": "usable",
                "discovered_sequence": sequence,
                "persona_id": persona_id,
                "cohort_eligibility": profile.cohort_eligibility,
                "expression_context_refs": {
                    expression_ref: list(context_refs)
                    for expression_ref, context_refs
                    in packet.expression_context_refs.items()
                },
            }
        )
        eligible = (
            not self.query_plan.target_constraints
            or len(verified_constraints)
            == len(self.query_plan.target_constraints)
        )
        if (
            eligible
            and persona_id not in state["provisional_persona_ids"]
            and len(state["provisional_persona_ids"]) < target
        ):
            state["provisional_persona_ids"].append(persona_id)
            credit_usable_account(
                state, candidate.source_account_id, direction_id
            )
        if deferred_stop is not None:
            raise deferred_stop

    @staticmethod
    def _has_usable_profile(state, account_id) -> bool:
        return (
            state["candidate_profile_state"]
            .get(account_id, {})
            .get("status")
            == "usable"
        )

    def _mark_observed(self, state, account_id, status):
        if account_id not in state["observed_account_ids"]:
            state["observed_account_ids"].append(account_id)
        state["candidate_profile_state"].setdefault(account_id, {})[
            "status"
        ] = status

    def _record_candidate(
        self,
        ctx,
        candidate,
        status,
        reason,
        persona_id,
        audit,
        *,
        account_snapshot_id=None,
    ):
        return ctx.repo.record_study_candidate(
            ctx.run["id"],
            candidate.source_account_id,
            account_snapshot_id,
            status,
            reason,
            audit,
            None,
            persona_id,
            ctx.config,
            self._now(),
        )

    def _profile_service(self, ctx):
        if self.candidate_profile_service is None:
            self.candidate_profile_service = CandidateProfileBatchService(
                self.model_client,
                study_run_id=ctx.run["id"],
                query_plan=self.query_plan,
                max_candidates_per_batch=(
                    ctx.config.candidate_profile.max_candidates_per_batch
                ),
                max_input_tokens=(
                    ctx.config.candidate_profile.max_input_tokens
                ),
                max_output_tokens=(
                    ctx.config.candidate_profile.max_output_tokens
                ),
                estimate_tokens=lambda packet: max(
                    1,
                    len(
                        json.dumps(
                            dict(packet.evidence_text_by_ref),
                            ensure_ascii=False,
                        )
                    )
                    // 2,
                ),
            )
        return self.candidate_profile_service

    def _now(self):
        return _canonical_time(self.clock.now())

    def _guard_non_call(self, ctx, state):
        if ctx.repo.is_cancel_requested(ctx.run["id"]):
            raise _StopCollection("cancelled")

    def _guard_external(self, ctx, state, provider, operation):
        self._guard_non_call(ctx, state)
        try:
            ctx.repo.assert_provider_budget(
                ctx.run["id"], provider, operation, ctx.config
            )
        except ProviderBudgetExceeded:
            if state.get("schema_version") == 4:
                raise ProviderError(
                    "hard_budget_exhausted",
                    False,
                    "hard_budget_exhausted",
                ) from None
            reason = (
                "provider_budget" if provider == "tikhub" else "model_budget"
            )
            raise _StopCollection(reason) from None

    @staticmethod
    def _sync_usage(ctx, state):
        reader = getattr(ctx.repo, "get_usage_totals", None)
        if not callable(reader):
            raise RuntimeError(
                "realtime collection requires durable usage totals"
            )
        usage = reader(ctx.run["id"])
        provider_calls = usage.get("provider_calls_made")
        model_calls = usage.get("model_calls_made")
        if (
            type(provider_calls) is not int
            or provider_calls < 0
            or type(model_calls) is not int
            or model_calls < 0
        ):
            raise RuntimeError("durable usage totals are invalid")
        state["provider_calls_made"] = max(
            state["provider_calls_made"], provider_calls
        )
        state["model_calls_made"] = max(
            state["model_calls_made"], model_calls
        )

    def _provider_direction_call(
        self,
        ctx,
        state,
        direction_id,
        operation,
        request,
        invoke,
        *,
        call_key,
    ):
        before = state["provider_calls_made"]
        try:
            return self._provider_call(
                ctx,
                state,
                operation,
                request,
                invoke,
                call_key=call_key,
            )
        finally:
            self._sync_usage(ctx, state)
            state["direction_state"][direction_id]["provider_calls"] += (
                state["provider_calls_made"] - before
            )

    def _provider_call(
        self, ctx, state, operation, request, invoke, *, call_key
    ):
        self._guard_non_call(ctx, state)
        self._sync_usage(ctx, state)
        completed = ctx.repo.get_completed_provider_result(
            ctx.run["id"],
            call_key,
            "collecting",
            "tikhub",
            operation,
            request,
            now=self._now(),
        )
        if completed is None:
            if (
                state.get("schema_version") != 4
                and
                state["provider_calls_made"]
                >= ctx.config.budget.soft_provider_calls
            ):
                raise _StopCollection("provider_budget")
            self._guard_external(ctx, state, "tikhub", operation)
        result = invoke(call_key)
        completed = ctx.repo.get_completed_provider_result(
            ctx.run["id"],
            call_key,
            "collecting",
            "tikhub",
            operation,
            request,
            now=self._now(),
        )
        if completed is None or not completed.get("provider_call_id"):
            raise ProviderError(
                "invalid_response", False, "invalid_response"
            )
        self._sync_usage(ctx, state)
        return result, completed["provider_call_id"], call_key

    def _persist_source(
        self,
        ctx,
        state,
        dto,
        provider_call_id,
        direction_id,
        operation,
        call_key,
    ):
        snapshot_id = self.evidence_service.store_snapshot(
            dto, provider_call_id
        )
        self.evidence_service.record_observation(
            ctx.run["id"],
            snapshot_id,
            f"{direction_id}|{operation}|{_safe_fragment(call_key)}",
            dto.fetched_at,
            provider_call_id,
        )
        state["safe_source_observation_count"] += 1
        return snapshot_id
