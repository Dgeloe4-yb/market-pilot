"""Side-effect-free scheduling rules for the realtime Persona funnel."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from functools import cmp_to_key
from typing import Literal

from .work_keys import validate_work_graph


@dataclass(frozen=True)
class WorkUnit:
    direction_id: str
    kind: Literal["continue_comments", "open_post"]
    post_id: str | None


@dataclass(frozen=True)
class ExecuteWork:
    work_unit_id: str


@dataclass(frozen=True)
class ReleaseFrontier:
    direction_id: str


@dataclass(frozen=True)
class ExpandDirections:
    slot_count: int
    expansion_round: int

    def __post_init__(self) -> None:
        if type(self.slot_count) is not int or self.slot_count < 1:
            raise ValueError("slot_count must be a positive integer")
        if type(self.expansion_round) is not int or self.expansion_round < 1:
            raise ValueError("expansion_round must be a positive integer")


@dataclass(frozen=True)
class RetryLater:
    available_at: str


@dataclass(frozen=True)
class TargetReached:
    stop_reason: Literal["target_reached"] = "target_reached"


@dataclass(frozen=True)
class EvidenceExhausted:
    stop_reason: Literal["evidence_exhausted"] = "evidence_exhausted"


SchedulerAction = (
    ExecuteWork
    | ReleaseFrontier
    | ExpandDirections
    | RetryLater
    | TargetReached
    | EvidenceExhausted
)


@dataclass(frozen=True)
class DirectionStats:
    direction_id: str
    usable_unique: int
    provider_calls: int
    posts: int
    initial_priority: int


@dataclass(frozen=True)
class PostState:
    post_id: str
    comment_pages: int
    usable_unique: int
    has_more: bool
    last_page_gain: int


def compare_roi(left: DirectionStats, right: DirectionStats) -> int:
    """Positive means ``left`` has the better exact rational ROI."""

    left_cost = max(left.provider_calls, 1)
    right_cost = max(right.provider_calls, 1)
    return (
        left.usable_unique * right_cost
        - right.usable_unique * left_cost
    )


def _compare_direction(left: DirectionStats, right: DirectionStats) -> int:
    roi = compare_roi(left, right)
    if roi:
        return -1 if roi > 0 else 1
    left_tie = (left.posts, left.initial_priority, left.direction_id)
    right_tie = (right.posts, right.initial_priority, right.direction_id)
    return (left_tie > right_tie) - (left_tie < right_tie)


def select_direction(
    values: tuple[DirectionStats, ...] | list[DirectionStats],
) -> DirectionStats:
    if not values or any(not isinstance(item, DirectionStats) for item in values):
        raise ValueError("at least one DirectionStats value is required")
    return sorted(values, key=cmp_to_key(_compare_direction))[0]


def post_can_continue(post: PostState, scheduler_config) -> bool:
    if not isinstance(post, PostState):
        raise TypeError("post must be PostState")
    return (
        post.has_more
        and post.comment_pages < scheduler_config.max_comment_pages_per_post
        and post.usable_unique < scheduler_config.post_probe_target
        and (post.comment_pages == 0 or post.last_page_gain > 0)
    )


def _direction_stats(
    direction_id: str, value: dict, initial_priorities: dict[str, int]
) -> DirectionStats:
    return DirectionStats(
        direction_id=direction_id,
        usable_unique=int(value["usable_unique_personas"]),
        provider_calls=int(value["provider_calls"]),
        posts=len(value["processed_post_ids"]),
        initial_priority=int(initial_priorities[direction_id]),
    )


def _eligible_continuations(state: dict, direction_id: str, scheduler_config):
    values = []
    for post_id, raw in state["post_state"].items():
        if raw["direction_id"] != direction_id:
            continue
        post = PostState(
            post_id=post_id,
            comment_pages=int(raw["comment_pages"]),
            usable_unique=int(raw["usable_unique_personas"]),
            has_more=bool(raw["has_more"]),
            last_page_gain=int(raw["last_page_gain"]),
        )
        if post_can_continue(post, scheduler_config):
            values.append(post)
    return sorted(
        values,
        key=lambda item: (
            -item.last_page_gain,
            item.comment_pages,
            item.post_id,
        ),
    )


def select_next_work(
    state: dict,
    config,
    initial_priorities: dict[str, int] | None = None,
) -> WorkUnit | None:
    """Choose the next Provider work unit without mutating ``state``."""

    scheduler = config.scheduler
    direction_ids = set(state["direction_state"])
    if initial_priorities is None:
        initial_priorities = {
            direction_id: index
            for index, direction_id in enumerate(
                sorted(direction_ids), start=1
            )
        }
    if set(initial_priorities) != direction_ids:
        raise ValueError("initial priorities must match checkpoint directions")
    if len(state["provisional_persona_ids"]) >= int(
        config.valid_persona_limit
    ):
        return None
    if int(state["processed_post_count"]) >= scheduler.max_posts_per_run:
        return None

    breadth = [
        (
            len(value["processed_post_ids"]),
            int(initial_priorities[direction_id]),
            direction_id,
        )
        for direction_id, value in state["direction_state"].items()
        if (
            not value["source_exhausted"]
            and len(value["processed_post_ids"])
            < scheduler.initial_posts_per_direction
        )
    ]
    if breadth:
        _posts, _priority, direction_id = min(breadth)
        return WorkUnit(direction_id, "open_post", None)

    eligible = []
    continuations = {}
    for direction_id, value in state["direction_state"].items():
        posts = _eligible_continuations(state, direction_id, scheduler)
        continuations[direction_id] = posts
        if posts or not value["source_exhausted"]:
            eligible.append(
                _direction_stats(direction_id, value, initial_priorities)
            )
    if not eligible:
        return None
    selected = select_direction(eligible)
    if continuations[selected.direction_id]:
        return WorkUnit(
            selected.direction_id,
            "continue_comments",
            continuations[selected.direction_id][0].post_id,
        )
    return WorkUnit(selected.direction_id, "open_post", None)


def _canonical_time(value) -> str:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        raise TypeError("now must be an aware datetime or ISO timestamp")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("now must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _work_sort_key(item):
    work_id, work = item
    kind_order = {
        "search": 0,
        "candidate_profile": 1,
        "comments": 2,
        "post": 3,
        "direction_expansion": 4,
    }
    return (kind_order.get(work.get("kind"), 99), work_id)


def select_next_action(state: dict, config, now) -> SchedulerAction:
    """Select one durable action without mutating the checkpoint state."""

    if not isinstance(state, dict):
        raise TypeError("state must be a dict")
    target = int(config.valid_persona_limit)
    if len(set(state.get("provisional_persona_ids") or ())) >= target:
        return TargetReached()

    references = validate_work_graph(state)
    canonical_now = _canonical_time(now)
    work_units = state.get("work_unit_state")
    if not isinstance(work_units, dict):
        raise TypeError("work_unit_state must be a dict")
    ready = []
    cooling = []
    soft_paused = []
    for work_id, work in work_units.items():
        if not isinstance(work_id, str) or not isinstance(work, dict):
            raise ValueError("work unit state is invalid")
        status = work.get("status")
        if status == "ready":
            ready.append((work_id, work))
        elif status == "cooling_down":
            available_at = work.get("next_retry_at")
            if not isinstance(available_at, str):
                raise ValueError("cooling work requires next_retry_at")
            available_at = _canonical_time(available_at)
            if available_at <= canonical_now:
                ready.append((work_id, work))
            else:
                cooling.append(available_at)
        elif status == "soft_paused":
            if work.get("kind") != "comments":
                raise ValueError("only comment work can be soft paused")
            reference = references[work_id]
            post = state["post_state"][reference.post_id]
            soft_paused.append(
                (
                    -int(post["last_page_gain"]),
                    int(post["comment_pages"]),
                    work_id,
                )
            )

    history = state.get("direction_history")
    if not isinstance(history, (list, tuple)):
        raise TypeError("direction_history must be a sequence")
    max_directions = int(config.query_planner.max_directions)
    active_count = sum(
        1 for item in history
        if isinstance(item, dict) and item.get("status") == "active"
    )
    active_slots = max(0, max_directions - active_count)
    ready_ids = {work_id for work_id, _work in ready}
    cooling_by_id = {
        work_id: _canonical_time(work["next_retry_at"])
        for work_id, work in work_units.items()
        if (
            work.get("status") == "cooling_down"
            and isinstance(work.get("next_retry_at"), str)
            and _canonical_time(work["next_retry_at"]) > canonical_now
        )
    }

    pending_profile_post_ids = {
        pending["post_id"]
        for profile in state.get("candidate_profile_state", {}).values()
        for pending in [profile.get("pending_profile")]
        if isinstance(pending, dict)
    }
    open_chains = []
    for post_id, post in state["post_state"].items():
        detail_status = post.get("detail_status")
        comment_pages = int(post.get("comment_pages", 0))
        settled_pages = int(post.get("settled_comment_pages", 0))
        has_first_comment_work = any(
            reference.kind == "comments"
            and reference.post_id == post_id
            and reference.page_no == 0
            and work_units[work_id].get("status")
            in {"ready", "cooling_down", "soft_paused"}
            for work_id, reference in references.items()
        )
        if detail_status == "pending" or (
            detail_status == "processed"
            and (
                comment_pages > settled_pages
                or (settled_pages == 0 and has_first_comment_work)
                or post_id in pending_profile_post_ids
            )
        ):
            open_chains.append(post_id)
    if len(open_chains) > 1:
        raise ValueError("multiple open post chains")
    if open_chains:
        post_id = open_chains[0]
        post = state["post_state"][post_id]
        if post["detail_status"] == "pending":
            chain_work_ids = [
                work_id
                for work_id, reference in references.items()
                if reference.kind == "post" and reference.post_id == post_id
            ]
        elif (
            post_id in pending_profile_post_ids
            and len(set(state.get("provisional_persona_ids") or ()))
            + sum(
                1
                for profile in state.get(
                    "candidate_profile_state", {}
                ).values()
                for pending in [profile.get("pending_profile")]
                if isinstance(pending, dict)
                and pending.get("post_id") == post_id
            )
            >= target
        ):
            chain_work_ids = [
                pending["work_unit_id"]
                for profile in state.get(
                    "candidate_profile_state", {}
                ).values()
                for pending in [profile.get("pending_profile")]
                if isinstance(pending, dict)
                and pending.get("post_id") == post_id
            ]
        elif int(post["comment_pages"]) == 0 and any(
            reference.kind == "comments"
            and reference.post_id == post_id
            and work_units[work_id].get("status")
            in {"ready", "cooling_down", "soft_paused"}
            for work_id, reference in references.items()
        ):
            chain_work_ids = [
                work_id
                for work_id, reference in references.items()
                if (
                    reference.kind == "comments"
                    and reference.post_id == post_id
                    and reference.page_no == 0
                )
            ]
        else:
            chain_work_ids = [
                pending["work_unit_id"]
                for profile in state.get(
                    "candidate_profile_state", {}
                ).values()
                for pending in [profile.get("pending_profile")]
                if isinstance(pending, dict)
                and pending.get("post_id") == post_id
            ]
        due = sorted(
            work_id for work_id in chain_work_ids if work_id in ready_ids
        )
        if due:
            return ExecuteWork(due[0])
        waiting = sorted(
            cooling_by_id[work_id]
            for work_id in chain_work_ids
            if work_id in cooling_by_id
        )
        if waiting:
            return RetryLater(waiting[0])
        raise ValueError("open post chain has no executable work")

    priorities = {
        item["direction_id"]: int(item["priority"])
        for item in history
        if isinstance(item, dict) and item.get("status") == "active"
    }
    breadth_directions = sorted(
        (
            len(state["direction_state"][direction_id]["processed_post_ids"]),
            priority,
            direction_id,
        )
        for direction_id, priority in priorities.items()
        if (
            not state["direction_state"][direction_id]["source_exhausted"]
            and len(
                state["direction_state"][direction_id][
                    "processed_post_ids"
                ]
            )
            < int(config.scheduler.initial_posts_per_direction)
        )
    )
    for _posts, _priority, direction_id in breadth_directions:
        if state["direction_state"][direction_id]["frontier_post_ids"]:
            return ReleaseFrontier(direction_id)
        search_ids = sorted(
            work_id
            for work_id, reference in references.items()
            if (
                reference.kind == "search"
                and reference.direction_id == direction_id
            )
        )
        due = [work_id for work_id in search_ids if work_id in ready_ids]
        if due:
            return ExecuteWork(due[0])

    if not breadth_directions:
        adaptive = sorted(
            (
                _direction_stats(
                    direction_id,
                    state["direction_state"][direction_id],
                    priorities,
                )
                for direction_id in priorities
                if not state["direction_state"][direction_id][
                    "source_exhausted"
                ]
            ),
            key=cmp_to_key(_compare_direction),
        )
        for selected in adaptive:
            direction_id = selected.direction_id
            continuations = _eligible_continuations(
                state, direction_id, config.scheduler
            )
            for post in continuations:
                work_id = (
                    f"comments:{direction_id}:{post.post_id}:"
                    f"{post.comment_pages}"
                )
                if work_id in ready_ids:
                    return ExecuteWork(work_id)
            if state["direction_state"][direction_id][
                "frontier_post_ids"
            ]:
                return ReleaseFrontier(direction_id)
            search_ids = sorted(
                work_id
                for work_id, reference in references.items()
                if (
                    reference.kind == "search"
                    and reference.direction_id == direction_id
                )
            )
            due = [
                work_id for work_id in search_ids if work_id in ready_ids
            ]
            if due:
                return ExecuteWork(due[0])

    if ready:
        work_id, work = sorted(ready, key=_work_sort_key)[0]
        if work["kind"] == "direction_expansion":
            if active_slots < 1:
                raise ValueError("expansion work has no available slot")
            return ExpandDirections(
                slot_count=active_slots,
                expansion_round=references[work_id].expansion_round,
            )
        return ExecuteWork(work_id)
    cooling_expansion = [
        available_at
        for work_id, work in work_units.items()
        if (
            work.get("kind") == "direction_expansion"
            and work.get("status") == "cooling_down"
            and isinstance(work.get("next_retry_at"), str)
        )
        for available_at in [_canonical_time(work["next_retry_at"])]
        if available_at > canonical_now
    ]
    if cooling_expansion:
        return RetryLater(min(cooling_expansion))

    if active_slots and not state.get("planner_exhausted", False):
        return ExpandDirections(
            slot_count=active_slots,
            expansion_round=int(state.get("expansion_round", 0)) + 1,
        )

    if cooling:
        return RetryLater(min(cooling))

    if soft_paused:
        return ExecuteWork(min(soft_paused)[2])

    if not state.get("planner_exhausted", False):
        raise ValueError("evidence cannot be exhausted while planner is not exhausted")
    return EvidenceExhausted()


def credit_usable_account(
    state: dict, source_account_id: str, direction_id: str
) -> bool:
    """Credit a unique usable account only to its first discovery direction."""

    if direction_id not in state["direction_state"]:
        raise ValueError("unknown direction")
    if not isinstance(source_account_id, str) or not source_account_id:
        raise ValueError("source_account_id must be non-empty")
    profile_state = state.setdefault("candidate_profile_state", {})
    existing = profile_state.get(source_account_id)
    if isinstance(existing, dict) and existing.get("credited_direction_id"):
        return False
    profile_state[source_account_id] = {
        **(existing if isinstance(existing, dict) else {}),
        "credited_direction_id": direction_id,
    }
    state["direction_state"][direction_id][
        "usable_unique_personas"
    ] += 1
    if source_account_id not in state["observed_account_ids"]:
        state["observed_account_ids"].append(source_account_id)
    return True
