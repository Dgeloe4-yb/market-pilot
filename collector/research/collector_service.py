"""Budget-driven, checkpointed realtime REDnote persona collection."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Literal

from .dto import AccountDTO, CommentDTO, PostDTO, ReplyDTO
from .errors import ProviderError
from .filters import FilterCandidate, deterministic_filter, relevance_filter
from .query_planner import QueryPlan, SearchDirection
from .repository import ProviderBudgetExceeded


StopReason = Literal[
    "target_reached",
    "soft_budget",
    "hard_budget",
    "time_limit",
    "low_yield",
    "provider_unavailable",
    "cancelled",
]
_STOP_REASONS = frozenset(
    {
        "target_reached",
        "soft_budget",
        "hard_budget",
        "time_limit",
        "low_yield",
        "provider_unavailable",
        "cancelled",
    }
)


@dataclass(frozen=True)
class CollectionCheckpoint:
    direction_cursors: dict[str, str | None]
    direction_pages: dict[str, int]
    exhausted_direction_ids: tuple[str, ...]
    expanded_directions: tuple[tuple[str, str, str], ...]
    observations: tuple[str, ...]
    valid_persona_ids: tuple[str, ...]
    accepted_account_ids: tuple[str, ...]
    rounds: int
    expansion_rounds: int
    stop_reason: StopReason | None
    used_mock: bool
    provider_calls_made: int
    model_calls_made: int
    ambiguous_model_calls: int
    consecutive_low_yield_rounds: int
    started_at: str

    def __post_init__(self) -> None:
        if self.stop_reason is not None and self.stop_reason not in _STOP_REASONS:
            raise ValueError("unsupported collection stop reason")
        if self.used_mock:
            raise ValueError("realtime collection cannot use mock personas")
        for value in (
            self.rounds,
            self.expansion_rounds,
            self.provider_calls_made,
            self.model_calls_made,
            self.ambiguous_model_calls,
            self.consecutive_low_yield_rounds,
        ):
            if type(value) is not int or value < 0:
                raise ValueError("checkpoint counters must be non-negative integers")
        if set(self.direction_cursors) != set(self.direction_pages):
            raise ValueError("checkpoint direction maps must have identical keys")
        if any(
            not isinstance(key, str)
            or not key
            or (value is not None and not isinstance(value, str))
            for key, value in self.direction_cursors.items()
        ):
            raise ValueError("checkpoint cursors must be nullable strings")
        if any(type(value) is not int or value < 0 for value in self.direction_pages.values()):
            raise ValueError("checkpoint page counters must be non-negative integers")
        if not set(self.exhausted_direction_ids).issubset(self.direction_cursors):
            raise ValueError("exhausted directions must exist in direction maps")
        if any(
            not isinstance(item, tuple)
            or len(item) != 3
            or not all(isinstance(value, str) and value for value in item)
            for item in self.expanded_directions
        ):
            raise ValueError("expanded directions must contain id/query pairs")
        string_tuples = (
            self.exhausted_direction_ids,
            self.observations,
            self.valid_persona_ids,
            self.accepted_account_ids,
        )
        if any(
            not isinstance(value, str) or not value
            for values in string_tuples
            for value in values
        ):
            raise ValueError("checkpoint identifiers must be non-empty strings")
        if type(self.used_mock) is not bool:
            raise TypeError("used_mock must be a boolean")
        _canonical_time(self.started_at)

    def to_dict(self) -> dict[str, Any]:
        return {
            "direction_cursors": dict(self.direction_cursors),
            "direction_pages": dict(self.direction_pages),
            "exhausted_direction_ids": list(self.exhausted_direction_ids),
            "expanded_directions": [
                {
                    "direction_id": direction_id,
                    "query_zh": query_zh,
                    "rationale_internal": rationale_internal,
                }
                for direction_id, query_zh, rationale_internal
                in self.expanded_directions
            ],
            "observations": list(self.observations),
            "valid_persona_ids": list(self.valid_persona_ids),
            "accepted_account_ids": list(self.accepted_account_ids),
            "rounds": self.rounds,
            "expansion_rounds": self.expansion_rounds,
            "stop_reason": self.stop_reason,
            "used_mock": False,
            "provider_calls_made": self.provider_calls_made,
            "model_calls_made": self.model_calls_made,
            "ambiguous_model_calls": self.ambiguous_model_calls,
            "consecutive_low_yield_rounds": self.consecutive_low_yield_rounds,
            "started_at": self.started_at,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> CollectionCheckpoint:
        expected = {
            "direction_cursors",
            "direction_pages",
            "exhausted_direction_ids",
            "expanded_directions",
            "observations",
            "valid_persona_ids",
            "accepted_account_ids",
            "rounds",
            "expansion_rounds",
            "stop_reason",
            "used_mock",
            "provider_calls_made",
            "model_calls_made",
            "ambiguous_model_calls",
            "consecutive_low_yield_rounds",
            "started_at",
        }
        if not isinstance(payload, dict) or set(payload) != expected:
            raise ValueError("checkpoint fields do not match the v1 contract")
        if not isinstance(payload["direction_cursors"], dict) or not isinstance(
            payload["direction_pages"], dict
        ):
            raise TypeError("checkpoint direction maps must be objects")
        expanded = payload["expanded_directions"]
        if not isinstance(expanded, list):
            raise TypeError("expanded_directions must be an array")
        expanded_pairs = []
        for item in expanded:
            if not isinstance(item, dict) or set(item) != {
                "direction_id",
                "query_zh",
                "rationale_internal",
            }:
                raise ValueError("expanded direction fields do not match")
            expanded_pairs.append(
                (
                    item["direction_id"],
                    item["query_zh"],
                    item["rationale_internal"],
                )
            )
        list_fields = (
            "exhausted_direction_ids",
            "observations",
            "valid_persona_ids",
            "accepted_account_ids",
        )
        if any(not isinstance(payload[field], list) for field in list_fields):
            raise TypeError("checkpoint identifier collections must be arrays")
        return cls(
            direction_cursors=dict(payload["direction_cursors"]),
            direction_pages=dict(payload["direction_pages"]),
            exhausted_direction_ids=tuple(payload["exhausted_direction_ids"]),
            expanded_directions=tuple(expanded_pairs),
            observations=tuple(payload["observations"]),
            valid_persona_ids=tuple(payload["valid_persona_ids"]),
            accepted_account_ids=tuple(payload["accepted_account_ids"]),
            rounds=payload["rounds"],
            expansion_rounds=payload["expansion_rounds"],
            stop_reason=payload["stop_reason"],
            used_mock=payload["used_mock"],
            provider_calls_made=payload["provider_calls_made"],
            model_calls_made=payload["model_calls_made"],
            ambiguous_model_calls=payload["ambiguous_model_calls"],
            consecutive_low_yield_rounds=payload[
                "consecutive_low_yield_rounds"
            ],
            started_at=_canonical_time(payload["started_at"]),
        )


@dataclass
class _Expression:
    dto: PostDTO | CommentDTO | ReplyDTO
    snapshot_id: str
    context_snapshot_id: str | None


@dataclass
class _CandidateBundle:
    account: AccountDTO
    account_snapshot_id: str
    expressions: list[_Expression]


class _StopCollection(Exception):
    def __init__(self, reason: StopReason):
        super().__init__(reason)
        self.reason = reason


def _value(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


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


def _seconds_between(start: str, end: str) -> float:
    return (
        datetime.fromisoformat(end.replace("Z", "+00:00"))
        - datetime.fromisoformat(start.replace("Z", "+00:00"))
    ).total_seconds()


def _safe_fragment(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:20]


class RealtimeCollector:
    """Collect unique, evidence-backed personas under one live worker claim."""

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
    ) -> None:
        self.rednote_client = rednote_client
        self.model_client = model_client
        self.evidence_service = evidence_service
        self.persona_service = persona_service
        self.query_plan = query_plan
        self.clock = clock
        self.feedback_planner = feedback_planner

    def collect(self, ctx) -> CollectionCheckpoint:
        run = ctx.run
        if run.get("status") != "collecting" or run.get("current_step") != "collecting":
            raise ValueError("realtime collector requires the collecting step")
        if run.get("execution_mode") != "production":
            raise ValueError("formal realtime personas require production mode")
        state = self._restore_state(ctx, self._directions())
        directions = state["directions"]
        accepted_accounts = set(state["accepted_account_ids"])
        stop_reason: StopReason | None = None

        try:
            self._guard_non_call(ctx, state)
            while True:
                if len(state["valid_persona_ids"]) >= ctx.config.panel.target_size:
                    stop_reason = "target_reached"
                    break
                if state["model_calls_made"] >= ctx.config.budget.soft_model_calls:
                    stop_reason = "soft_budget"
                    break
                active = [
                    direction
                    for direction in directions
                    if state["direction_pages"][direction["direction_id"]]
                    < ctx.config.rednote.max_pages_per_direction
                    and direction["direction_id"] not in state["exhausted_direction_ids"]
                ]
                if not active:
                    stop_reason = "low_yield"
                    break

                before = len(state["valid_persona_ids"])
                provider_usage_before_round = state["provider_calls_made"]
                for direction in active:
                    search_page, search_call_id, search_call_key = self._provider_call(
                        ctx,
                        state,
                        "search_posts",
                        {
                            "query": direction["query_zh"],
                            "cursor": self._cursor_value(
                                state["direction_cursors"][direction["direction_id"]]
                            ),
                        },
                        lambda call_key: self.rednote_client.search_posts(
                            direction["query_zh"],
                            self._cursor_value(
                                state["direction_cursors"][direction["direction_id"]]
                            ),
                            call_key,
                        ),
                        call_key=(
                            f"collect:{run['id']}:search:{direction['direction_id']}:"
                            f"{state['direction_pages'][direction['direction_id']]}:v1"
                        ),
                    )
                    for summary_post in search_page.posts:
                        self._persist_source(
                            ctx,
                            state,
                            summary_post,
                            search_call_id,
                            direction["direction_id"],
                            "search_posts",
                            search_call_key,
                        )
                        self._maybe_save_progress(ctx, state)
                        bundles = self._collect_post_candidates(
                            ctx, state, direction, summary_post
                        )
                        for bundle in bundles:
                            account_id = bundle.account.source_account_id
                            if account_id in accepted_accounts:
                                continue
                            decision = deterministic_filter(
                                FilterCandidate(
                                    source_account_id=account_id,
                                    nickname=bundle.account.nickname,
                                    bio_text=bundle.account.bio_text,
                                    expressions=tuple(
                                        expression.dto.body_text
                                        if isinstance(expression.dto, PostDTO)
                                        else expression.dto.text
                                        for expression in bundle.expressions
                                    ),
                                    direction_query=direction["query_zh"],
                                    duplicate=False,
                                )
                            )
                            candidate = FilterCandidate(
                                source_account_id=account_id,
                                nickname=bundle.account.nickname,
                                bio_text=bundle.account.bio_text,
                                expressions=tuple(
                                    expression.dto.body_text
                                    if isinstance(expression.dto, PostDTO)
                                    else expression.dto.text
                                    for expression in bundle.expressions
                                ),
                                direction_query=direction["query_zh"],
                            )
                            if decision.status != "rejected":
                                if not self._literal_candidate(candidate, ctx):
                                    if (
                                        state["ambiguous_model_calls"]
                                        >= ctx.config.retrieval.ambiguous_llm_limit
                                        or state["model_calls_made"]
                                        >= ctx.config.budget.soft_model_calls
                                    ):
                                        decision = type(decision)(
                                            "ambiguous",
                                            "relevance_model_limit",
                                            decision.account_category,
                                        )
                                    else:
                                        self._guard_external(
                                            ctx, state, "deepseek", "relevance_filter"
                                        )
                                        decision = relevance_filter(
                                            candidate,
                                            self._relevance_plan(ctx),
                                            self.model_client,
                                        )
                                        self._sync_usage(ctx, state)
                                        state["ambiguous_model_calls"] += 1
                                else:
                                    decision = relevance_filter(
                                        candidate,
                                        self._relevance_plan(ctx),
                                        None,
                                    )
                            if decision.status != "accepted":
                                self._record_candidate(
                                    ctx, bundle, decision, None
                                )
                                self._maybe_save_progress(ctx, state)
                                continue
                            evidence_ids = [
                                self.evidence_service.create_account_metadata(
                                    account_id,
                                    bundle.account_snapshot_id,
                                    self._now(),
                                )
                            ]
                            for expression in bundle.expressions:
                                text = (
                                    expression.dto.body_text
                                    if isinstance(expression.dto, PostDTO)
                                    else expression.dto.text
                                )
                                if text.strip():
                                    evidence_ids.append(
                                        self.evidence_service.create_person_expression(
                                            account_id,
                                            expression.snapshot_id,
                                            text,
                                            expression.context_snapshot_id,
                                        )
                                    )
                            persona_id, _version_id = self.persona_service.upsert_real(
                                bundle.account,
                                evidence_ids,
                                {
                                    "score": 1.0,
                                    "account_category": decision.account_category,
                                },
                                self._now(),
                            )
                            self._record_candidate(
                                ctx, bundle, decision, persona_id
                            )
                            accepted_accounts.add(account_id)
                            if persona_id not in state["valid_persona_ids"]:
                                state["valid_persona_ids"].append(persona_id)
                            state["accepted_account_ids"] = sorted(accepted_accounts)
                            self._maybe_save_progress(ctx, state, force=True)
                            if len(state["valid_persona_ids"]) >= ctx.config.panel.target_size:
                                break
                        if len(state["valid_persona_ids"]) >= ctx.config.panel.target_size:
                            break
                    state["direction_pages"][direction["direction_id"]] += 1
                    state["direction_cursors"][direction["direction_id"]] = (
                        search_page.cursor if search_page.has_more else None
                    )
                    if search_page.has_more:
                        state["exhausted_direction_ids"].discard(
                            direction["direction_id"]
                        )
                    else:
                        state["exhausted_direction_ids"].add(
                            direction["direction_id"]
                        )
                    if len(state["valid_persona_ids"]) >= ctx.config.panel.target_size:
                        break

                state["rounds"] += 1
                gained = len(state["valid_persona_ids"]) - before
                if gained < ctx.config.collection.minimum_new_personas_per_round:
                    state["consecutive_low_yield_rounds"] += 1
                else:
                    state["consecutive_low_yield_rounds"] = 0
                state["accepted_account_ids"] = sorted(accepted_accounts)
                self._save_checkpoint(ctx, state, None)
                if len(state["valid_persona_ids"]) >= ctx.config.panel.target_size:
                    stop_reason = "target_reached"
                    break
                if (
                    state["provider_calls_made"]
                    > provider_usage_before_round
                    and state["provider_calls_made"]
                    >= ctx.config.budget.soft_provider_calls
                ):
                    stop_reason = "soft_budget"
                    break
                if state["model_calls_made"] >= ctx.config.budget.soft_model_calls:
                    stop_reason = "soft_budget"
                    break
                if (
                    state["consecutive_low_yield_rounds"]
                    >= ctx.config.query_planner.low_yield_rounds
                ):
                    if self._expand_after_low_yield(ctx, state, gained):
                        directions = state["directions"]
                        accepted_accounts = set(state["accepted_account_ids"])
                        continue
                    stop_reason = "low_yield"
                    break
        except _StopCollection as stop:
            stop_reason = stop.reason
        except ProviderBudgetExceeded:
            stop_reason = "hard_budget"
        except ProviderError as error:
            stop_reason = "cancelled" if error.code == "cancelled" else "provider_unavailable"

        if stop_reason is None:
            stop_reason = "low_yield"
        state["accepted_account_ids"] = sorted(accepted_accounts)
        return self._maybe_save_progress(
            ctx, state, force=True, stop_reason=stop_reason
        )

    def _directions(self) -> list[dict[str, str]]:
        raw = _value(self.query_plan, "search_directions")
        if not isinstance(raw, (list, tuple)) or not raw:
            raise ValueError("query plan requires search directions")
        directions = []
        for item in raw:
            direction_id = _value(item, "direction_id")
            query_zh = _value(item, "query_zh")
            if not isinstance(direction_id, str) or not direction_id:
                raise ValueError("direction_id must be non-empty")
            if not isinstance(query_zh, str) or not query_zh:
                raise ValueError("query_zh must be non-empty")
            directions.append({"direction_id": direction_id, "query_zh": query_zh})
        if len({item["direction_id"] for item in directions}) != len(directions):
            raise ValueError("direction ids must be unique")
        return directions

    def _restore_state(self, ctx, directions):
        raw = ((ctx.run.get("step") or {}).get("checkpoint")) or {}
        now = self._now()
        checkpoint = CollectionCheckpoint.from_dict(raw) if raw else None
        expanded = (
            [
                {
                    "direction_id": direction_id,
                    "query_zh": query_zh,
                    "rationale_internal": rationale_internal,
                }
                for direction_id, query_zh, rationale_internal
                in checkpoint.expanded_directions
            ]
            if checkpoint is not None
            else []
        )
        known = {item["direction_id"] for item in directions}
        directions = list(directions)
        for item in expanded:
            if item["direction_id"] not in known:
                directions.append(item)
                known.add(item["direction_id"])
        started_at = (
            checkpoint.started_at
            if checkpoint is not None
            else ctx.run.get("created_at") or now
        )
        state = {
            "direction_cursors": {
                item["direction_id"]: (
                    checkpoint.direction_cursors.get(item["direction_id"])
                    if checkpoint is not None
                    else None
                )
                for item in directions
            },
            "direction_pages": {
                item["direction_id"]: (
                    checkpoint.direction_pages.get(item["direction_id"], 0)
                    if checkpoint is not None
                    else 0
                )
                for item in directions
            },
            "exhausted_direction_ids": set(
                checkpoint.exhausted_direction_ids if checkpoint else ()
            ),
            "expanded_directions": list(expanded),
            "observations": list(checkpoint.observations if checkpoint else ()),
            "valid_persona_ids": list(
                dict.fromkeys(checkpoint.valid_persona_ids if checkpoint else ())
            ),
            "rounds": checkpoint.rounds if checkpoint else 0,
            "expansion_rounds": checkpoint.expansion_rounds if checkpoint else 0,
            "provider_calls_made": checkpoint.provider_calls_made if checkpoint else 0,
            "model_calls_made": checkpoint.model_calls_made if checkpoint else 0,
            "ambiguous_model_calls": checkpoint.ambiguous_model_calls if checkpoint else 0,
            "consecutive_low_yield_rounds": (
                checkpoint.consecutive_low_yield_rounds if checkpoint else 0
            ),
            "started_at": _canonical_time(started_at),
            "accepted_account_ids": list(
                checkpoint.accepted_account_ids if checkpoint else ()
            ),
            "directions": directions,
        }
        self._sync_usage(ctx, state)
        return state

    def _checkpoint(self, state, stop_reason):
        return CollectionCheckpoint(
            direction_cursors={
                key: self._cursor_value(value)
                for key, value in state["direction_cursors"].items()
            },
            direction_pages=dict(state["direction_pages"]),
            exhausted_direction_ids=tuple(sorted(state["exhausted_direction_ids"])),
            expanded_directions=tuple(
                (
                    item["direction_id"],
                    item["query_zh"],
                    item["rationale_internal"],
                )
                for item in state["expanded_directions"]
            ),
            observations=tuple(state["observations"]),
            valid_persona_ids=tuple(state["valid_persona_ids"]),
            accepted_account_ids=tuple(state["accepted_account_ids"]),
            rounds=state["rounds"],
            expansion_rounds=state["expansion_rounds"],
            stop_reason=stop_reason,
            used_mock=False,
            provider_calls_made=state["provider_calls_made"],
            model_calls_made=state["model_calls_made"],
            ambiguous_model_calls=state["ambiguous_model_calls"],
            consecutive_low_yield_rounds=state["consecutive_low_yield_rounds"],
            started_at=state["started_at"],
        )

    def _save_checkpoint(self, ctx, state, stop_reason):
        checkpoint = self._checkpoint(state, stop_reason)
        payload = checkpoint.to_dict()
        ctx.repo.save_step_checkpoint(
            ctx.run["id"], "collecting", payload, self._now()
        )
        return checkpoint

    def _maybe_save_progress(
        self,
        ctx,
        state,
        *,
        force=False,
        stop_reason=None,
    ):
        now = self._now()
        previous = state.get("_public_progress_saved_at")
        if (
            not force
            and previous is not None
            and _seconds_between(previous, now) < 1
        ):
            return None
        state["_public_progress_saved_at"] = now
        return self._save_checkpoint(ctx, state, stop_reason)

    @staticmethod
    def _cursor_value(value):
        return value

    def _now(self):
        return _canonical_time(self.clock.now())

    def _guard_non_call(self, ctx, state):
        if ctx.repo.is_cancel_requested(ctx.run["id"]):
            raise _StopCollection("cancelled")
        if _seconds_between(state["started_at"], self._now()) >= ctx.config.collection.time_limit_seconds:
            raise _StopCollection("time_limit")

    def _guard_external(
        self, ctx, state, provider, operation, *, non_call_checked=False
    ):
        if not non_call_checked:
            self._guard_non_call(ctx, state)
        try:
            ctx.repo.assert_provider_budget(
                ctx.run["id"], provider, operation, ctx.config
            )
        except ProviderBudgetExceeded:
            raise _StopCollection("hard_budget") from None

    @staticmethod
    def _sync_usage(ctx, state):
        usage_reader = getattr(ctx.repo, "get_usage_totals", None)
        if not callable(usage_reader):
            raise RuntimeError(
                "realtime collection requires durable usage totals"
            )
        usage = usage_reader(ctx.run["id"])
        if not isinstance(usage, dict):
            raise RuntimeError("durable usage totals are unavailable")
        try:
            provider_calls = usage["provider_calls_made"]
            model_calls = usage["model_calls_made"]
        except KeyError as exc:
            raise RuntimeError("durable usage totals are incomplete") from exc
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

    def _feedback_query_plan(self, state):
        if not isinstance(self.query_plan, QueryPlan):
            return self.query_plan
        expanded = tuple(
            SearchDirection(
                item["direction_id"],
                item["query_zh"],
                item["rationale_internal"],
            )
            for item in state["expanded_directions"]
        )
        return replace(
            self.query_plan,
            search_directions=(*self.query_plan.search_directions, *expanded),
        )

    def _expand_after_low_yield(self, ctx, state, gained):
        if self.feedback_planner is None:
            return False
        if state["expansion_rounds"] >= ctx.config.query_planner.max_expansion_rounds:
            return False
        if state["model_calls_made"] >= ctx.config.budget.soft_model_calls:
            raise _StopCollection("soft_budget")
        self._guard_external(ctx, state, "deepseek", "query_plan_expand")
        expansion_round = state["expansion_rounds"] + 1
        new_directions = self.feedback_planner.expand(
            self._feedback_query_plan(state),
            ctx.plan["output_locale"],
            {
                "rounds_completed": state["rounds"],
                "valid_personas_added": gained,
                "valid_personas_total": len(state["valid_persona_ids"]),
                "consecutive_low_yield_rounds": state[
                    "consecutive_low_yield_rounds"
                ],
            },
            expansion_round,
        )
        self._sync_usage(ctx, state)
        state["expansion_rounds"] = expansion_round
        known_ids = {item["direction_id"] for item in state["directions"]}
        known_queries = {
            " ".join(item["query_zh"].casefold().split())
            for item in state["directions"]
        }
        added = []
        for item in new_directions:
            direction_id = _value(item, "direction_id")
            query_zh = _value(item, "query_zh")
            rationale = _value(item, "rationale_internal")
            if (
                not isinstance(direction_id, str)
                or not direction_id
                or not isinstance(query_zh, str)
                or not query_zh
                or not isinstance(rationale, str)
                or not rationale
                or not any("\u3400" <= char <= "\u9fff" for char in query_zh)
            ):
                raise ValueError("feedback direction is outside the v1 contract")
            normalized_query = " ".join(query_zh.casefold().split())
            if direction_id in known_ids or normalized_query in known_queries:
                continue
            known_ids.add(direction_id)
            known_queries.add(normalized_query)
            added.append(
                {
                    "direction_id": direction_id,
                    "query_zh": query_zh,
                    "rationale_internal": rationale,
                }
            )
        if (
            len(state["directions"]) + len(added)
            > ctx.config.query_planner.max_directions
        ):
            raise ValueError("feedback returned too many search directions")
        for item in added:
            state["directions"].append(
                {
                    "direction_id": item["direction_id"],
                    "query_zh": item["query_zh"],
                }
            )
            state["expanded_directions"].append(item)
            state["direction_cursors"][item["direction_id"]] = None
            state["direction_pages"][item["direction_id"]] = 0
        if added:
            state["consecutive_low_yield_rounds"] = 0
        self._save_checkpoint(ctx, state, None)
        return bool(added)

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
        if completed is not None:
            if not completed.get("provider_call_id"):
                raise ProviderError("invalid_response", False, "invalid_response")
            result = invoke(call_key)
            self._sync_usage(ctx, state)
            return result, completed["provider_call_id"], call_key
        if state["provider_calls_made"] >= ctx.config.budget.soft_provider_calls:
            raise _StopCollection("soft_budget")
        self._guard_external(
            ctx,
            state,
            "tikhub",
            operation,
            non_call_checked=True,
        )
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
            raise ProviderError("invalid_response", False, "invalid_response")
        self._sync_usage(ctx, state)
        return result, completed["provider_call_id"], call_key

    def _persist_source(
        self, ctx, state, dto, provider_call_id, direction_id, operation, call_key
    ):
        snapshot_id = self.evidence_service.store_snapshot(dto, provider_call_id)
        observation_id = self.evidence_service.record_observation(
            ctx.run["id"],
            snapshot_id,
            f"{direction_id}|{operation}|{_safe_fragment(call_key)}",
            dto.fetched_at,
            provider_call_id,
        )
        if observation_id not in state["observations"]:
            state["observations"].append(observation_id)
        return snapshot_id

    def _collect_post_candidates(self, ctx, state, direction, summary_post):
        run_id = ctx.run["id"]
        post_call_key = f"collect:{run_id}:post:{summary_post.source_post_id}:v1"
        (detail_post, author), post_call_id, _ = self._provider_call(
            ctx,
            state,
            "fetch_post",
            {"post_id": summary_post.source_post_id},
            lambda call_key: self.rednote_client.fetch_post(
                summary_post.source_post_id, call_key
            ),
            call_key=post_call_key,
        )
        post_snapshot = self._persist_source(
            ctx,
            state,
            detail_post,
            post_call_id,
            direction["direction_id"],
            "fetch_post",
            post_call_key,
        )
        author_snapshot = self._persist_source(
            ctx,
            state,
            author,
            post_call_id,
            direction["direction_id"],
            "fetch_post",
            post_call_key,
        )
        bundles = {
            author.source_account_id: _CandidateBundle(
                author,
                author_snapshot,
                [_Expression(detail_post, post_snapshot, None)],
            )
        }
        comment_cursor = None
        for comment_page_no in range(ctx.config.rednote.max_pages_per_direction):
            comment_call_key = (
                f"collect:{run_id}:comments:{detail_post.source_post_id}:"
                f"{comment_page_no}:v1"
            )
            comment_page, comment_call_id, _ = self._provider_call(
                ctx,
                state,
                "fetch_comments",
                {"post_id": detail_post.source_post_id, "cursor": comment_cursor},
                lambda call_key, cursor=comment_cursor: self.rednote_client.fetch_comments(
                    detail_post.source_post_id, cursor, call_key
                ),
                call_key=comment_call_key,
            )
            pending = []
            for comment in comment_page.comments:
                comment_snapshot = self._persist_source(
                    ctx,
                    state,
                    comment,
                    comment_call_id,
                    direction["direction_id"],
                    "fetch_comments",
                    comment_call_key,
                )
                pending.append(
                    (comment.source_account_id, _Expression(comment, comment_snapshot, post_snapshot))
                )
                for reply in comment.replies:
                    reply_snapshot = self._persist_source(
                        ctx,
                        state,
                        reply,
                        comment_call_id,
                        direction["direction_id"],
                        "fetch_comments",
                        comment_call_key,
                    )
                    pending.append(
                        (reply.source_account_id, _Expression(reply, reply_snapshot, comment_snapshot))
                    )
            for account_id in dict.fromkeys(item[0] for item in pending):
                expressions = [item[1] for item in pending if item[0] == account_id]
                if account_id in bundles:
                    bundles[account_id].expressions.extend(expressions)
                    continue
                account_call_key = f"collect:{run_id}:account:{account_id}:v1"
                account_dto, account_call_id, _ = self._provider_call(
                    ctx,
                    state,
                    "fetch_account",
                    {"account_id": account_id},
                    lambda call_key, target=account_id: self.rednote_client.fetch_account(
                        target, call_key
                    ),
                    call_key=account_call_key,
                )
                account_snapshot = self._persist_source(
                    ctx,
                    state,
                    account_dto,
                    account_call_id,
                    direction["direction_id"],
                    "fetch_account",
                    account_call_key,
                )
                bundles[account_id] = _CandidateBundle(
                    account_dto, account_snapshot, expressions
                )
            if not comment_page.has_more:
                break
            comment_cursor = comment_page.cursor
        return list(bundles.values())

    def _relevance_plan(self, ctx):
        return {
            "research_question": _value(
                self.query_plan, "research_question", ctx.plan["research_question"]
            ),
            "output_locale": ctx.plan["output_locale"],
            "target_constraints": _value(
                self.query_plan, "target_constraints", ()
            ),
        }

    def _literal_candidate(self, candidate, ctx):
        decision = relevance_filter(
            candidate,
            self._relevance_plan(ctx),
            None,
        )
        return decision.status == "accepted"

    def _record_candidate(self, ctx, bundle, decision, persona_id):
        recorder = getattr(ctx.repo, "record_study_candidate", None)
        if not callable(recorder):
            raise RuntimeError("candidate audit repository API is required")
        return recorder(
            ctx.run["id"],
            bundle.account.source_account_id,
            bundle.account_snapshot_id,
            decision.status,
            decision.reason_code,
            {
                "account_category": decision.account_category,
                "filter_stage": (
                    "quality"
                    if decision.reason_code
                    in {
                        "duplicate_persona",
                        "empty_expression",
                        "placeholder_expression",
                        "symbol_only_expression",
                        "official_organization",
                        "bulk_marketing",
                        "quality_passed",
                    }
                    else "relevance"
                ),
            },
            None,
            persona_id,
            ctx.config,
            self._now(),
        )
