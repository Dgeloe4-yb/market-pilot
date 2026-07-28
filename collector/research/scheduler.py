"""Side-effect-free scheduling rules for the realtime Persona funnel."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cmp_to_key
from typing import Literal


@dataclass(frozen=True)
class WorkUnit:
    direction_id: str
    kind: Literal["continue_comments", "open_post"]
    post_id: str | None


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
        and post.last_page_gain > 0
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
