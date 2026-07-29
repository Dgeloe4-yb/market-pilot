"""Canonical references for durable realtime work units."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Literal


WorkKind = Literal[
    "search",
    "post",
    "comments",
    "candidate_profile",
    "direction_expansion",
]
_PENDING_PROFILE_FIELDS = frozenset(
    {
        "work_unit_id",
        "direction_id",
        "post_id",
        "candidate_id",
        "display_name",
        "post_evidence_ref",
        "expression_context_refs",
        "allowed_evidence_refs",
        "account_snapshot_id",
        "account_evidence_id",
        "source_kind",
        "comment_page_no",
    }
)
_NONTERMINAL_WORK_STATUSES = frozenset({"ready", "cooling_down"})
_TERMINAL_WORK_STATUSES = frozenset({"completed", "exhausted"})


@dataclass(frozen=True)
class WorkReference:
    kind: WorkKind
    direction_id: str | None = None
    post_id: str | None = None
    page_no: int | None = None
    account_fragment: str | None = None
    sequence: int | None = None
    expansion_round: int | None = None


def safe_fragment(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:20]


def _canonical_integer(value: str, *, minimum: int) -> int:
    if re.fullmatch(r"0|[1-9][0-9]*", value) is None:
        raise ValueError("work key integer is not canonical")
    parsed = int(value)
    if parsed < minimum:
        raise ValueError("work key integer is below its minimum")
    return parsed


def parse_work_key(work_id: str) -> WorkReference:
    if not isinstance(work_id, str) or not work_id:
        raise ValueError("work key must be a non-empty string")
    family = work_id.split(":", 1)[0]
    if family == "search":
        parts = work_id.split(":")
        if len(parts) != 3 or not parts[1]:
            raise ValueError("search work key is invalid")
        return WorkReference(
            kind="search",
            direction_id=parts[1],
            page_no=_canonical_integer(parts[2], minimum=0),
        )
    if family == "post":
        parts = work_id.split(":", 2)
        if len(parts) != 3 or not parts[1] or not parts[2]:
            raise ValueError("post work key is invalid")
        return WorkReference(
            kind="post", direction_id=parts[1], post_id=parts[2]
        )
    if family == "comments":
        parts = work_id.split(":", 2)
        if len(parts) != 3 or not parts[1] or ":" not in parts[2]:
            raise ValueError("comments work key is invalid")
        post_id, page_text = parts[2].rsplit(":", 1)
        if not post_id:
            raise ValueError("comments post reference is empty")
        return WorkReference(
            kind="comments",
            direction_id=parts[1],
            post_id=post_id,
            page_no=_canonical_integer(page_text, minimum=0),
        )
    if family == "candidate-profile":
        parts = work_id.split(":")
        if (
            len(parts) != 3
            or re.fullmatch(r"[0-9a-f]{20}", parts[1]) is None
        ):
            raise ValueError("candidate profile work key is invalid")
        return WorkReference(
            kind="candidate_profile",
            account_fragment=parts[1],
            sequence=_canonical_integer(parts[2], minimum=1),
        )
    if family == "direction-expansion":
        parts = work_id.split(":")
        if len(parts) != 2:
            raise ValueError("direction expansion work key is invalid")
        return WorkReference(
            kind="direction_expansion",
            expansion_round=_canonical_integer(parts[1], minimum=1),
        )
    raise ValueError("work key family is unsupported")


def _require_mapping(state: dict, field: str) -> dict:
    value = state.get(field)
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be an object")
    return value


def _validate_pending_profiles(
    state: dict,
    references: dict[str, WorkReference],
) -> tuple[dict[str, tuple[str, dict]], set[str]]:
    directions = _require_mapping(state, "direction_state")
    posts = _require_mapping(state, "post_state")
    profiles = state.get("candidate_profile_state", {})
    if not isinstance(profiles, dict):
        raise ValueError("candidate_profile_state must be an object")
    work_units = _require_mapping(state, "work_unit_state")
    pending_by_work: dict[str, tuple[str, dict]] = {}
    pending_directions: set[str] = set()
    for account_id, profile_state in profiles.items():
        if not isinstance(account_id, str) or not account_id:
            raise ValueError("candidate account reference is invalid")
        if not isinstance(profile_state, dict):
            raise ValueError("candidate profile state is invalid")
        pending = profile_state.get("pending_profile")
        if pending is None:
            continue
        if (
            not isinstance(pending, dict)
            or frozenset(pending) != _PENDING_PROFILE_FIELDS
        ):
            raise ValueError("pending profile fields are invalid")
        work_id = pending["work_unit_id"]
        if not isinstance(work_id, str) or work_id not in references:
            raise ValueError("pending profile work reference is missing")
        reference = references[work_id]
        work = work_units[work_id]
        if (
            reference.kind != "candidate_profile"
            or work.get("kind") != "candidate_profile"
            or work.get("status") not in _NONTERMINAL_WORK_STATUSES
        ):
            raise ValueError("pending profile work is not executable")
        if work_id in pending_by_work:
            raise ValueError("candidate work has duplicate pending payloads")
        if reference.account_fragment != safe_fragment(account_id):
            raise ValueError("candidate work account fragment does not match")
        direction_id = pending["direction_id"]
        post_id = pending["post_id"]
        if direction_id not in directions:
            raise ValueError("pending profile direction is missing")
        post = posts.get(post_id)
        if not isinstance(post, dict):
            raise ValueError("pending profile post is missing")
        if post.get("direction_id") != direction_id:
            raise ValueError("pending profile post direction does not match")
        source_kind = pending["source_kind"]
        page_no = pending["comment_page_no"]
        if source_kind == "post_author":
            if page_no is not None:
                raise ValueError("post author source cannot have a comment page")
        elif source_kind == "comment_page":
            if (
                type(page_no) is not int
                or page_no < 0
                or type(post.get("comment_pages")) is not int
                or post["comment_pages"] < 1
                or page_no != post["comment_pages"] - 1
            ):
                raise ValueError("comment source page is invalid")
            source_work_id = (
                f"comments:{direction_id}:{post_id}:{page_no}"
            )
            source_work = work_units.get(source_work_id)
            if (
                not isinstance(source_work, dict)
                or source_work.get("kind") != "comments"
                or source_work.get("status") != "completed"
            ):
                raise ValueError(
                    "comment pending source page is not completed"
                )
            if any(
                other.kind == "comments"
                and other.direction_id == direction_id
                and other.post_id == post_id
                and other.page_no > page_no
                for other in references.values()
            ):
                raise ValueError("comment pending overlaps later page work")
        else:
            raise ValueError("pending profile source kind is invalid")
        pending_by_work[work_id] = (account_id, pending)
        pending_directions.add(direction_id)
    return pending_by_work, pending_directions


def validate_work_graph(state: dict) -> dict[str, WorkReference]:
    if not isinstance(state, dict):
        raise TypeError("work graph state must be an object")
    work_units = _require_mapping(state, "work_unit_state")
    directions = _require_mapping(state, "direction_state")
    posts = _require_mapping(state, "post_state")
    history = state.get("direction_history")
    if not isinstance(history, (list, tuple)):
        raise ValueError("direction_history must be a sequence")
    references = {
        work_id: parse_work_key(work_id) for work_id in work_units
    }
    discovered: set[str] = set()
    for direction_id, direction in directions.items():
        if not isinstance(direction_id, str) or not isinstance(direction, dict):
            raise ValueError("direction state is invalid")
        required = (
            "discovered_post_ids",
            "attempted_post_ids",
            "processed_post_ids",
            "frontier_post_ids",
        )
        if any(not isinstance(direction.get(field), list) for field in required):
            raise ValueError("bounded frontier state is missing")
        direction_discovered = set(direction["discovered_post_ids"])
        direction_attempted = set(direction["attempted_post_ids"])
        direction_processed = set(direction["processed_post_ids"])
        direction_frontier = set(direction["frontier_post_ids"])
        if len(direction_discovered) != len(direction["discovered_post_ids"]):
            raise ValueError("discovered post ids are duplicated")
        if not direction_processed <= direction_attempted <= direction_discovered:
            raise ValueError("post attempt facts are inconsistent")
        if not direction_frontier <= direction_discovered:
            raise ValueError("frontier references an undiscovered post")
        if direction_frontier & direction_attempted:
            raise ValueError("frontier overlaps attempted posts")
        if discovered & direction_discovered:
            raise ValueError("discovered post belongs to multiple directions")
        discovered |= direction_discovered
    nonterminal_expansions = [
        work_id
        for work_id, reference in references.items()
        if (
            reference.kind == "direction_expansion"
            and isinstance(work_units.get(work_id), dict)
            and work_units[work_id].get("status")
            in _NONTERMINAL_WORK_STATUSES
        )
    ]
    if len(nonterminal_expansions) > 1:
        raise ValueError("multiple nonterminal expansion work units")
    for work_id, reference in references.items():
        work = work_units[work_id]
        if not isinstance(work, dict) or work.get("kind") != reference.kind:
            raise ValueError("work key kind does not match payload")
        status = work.get("status")
        if status not in {
            *_NONTERMINAL_WORK_STATUSES,
            *_TERMINAL_WORK_STATUSES,
            "soft_paused",
        }:
            raise ValueError("work status is invalid")
        next_retry_at = work.get("next_retry_at")
        failure_class = work.get("last_safe_failure_class")
        valid_failure_state = {
            "ready": (
                next_retry_at is None
                and failure_class in {None, "global_external_failure"}
            ),
            "cooling_down": (
                isinstance(next_retry_at, str)
                and failure_class == "transient_failure"
            ),
            "soft_paused": (
                next_retry_at is None and failure_class is None
            ),
            "completed": (
                next_retry_at is None and failure_class is None
            ),
            "exhausted": (
                next_retry_at is None
                and failure_class in {None, "content_failure"}
            ),
        }[status]
        if not valid_failure_state:
            raise ValueError("work status and failure state are inconsistent")
        if reference.kind in {"search", "post", "comments"}:
            if reference.direction_id not in directions:
                raise ValueError("work direction is missing")
        if reference.kind == "search":
            search_pages = directions[reference.direction_id].get(
                "search_pages"
            )
            if type(search_pages) is not int:
                raise ValueError("search page state is invalid")
            if status in _NONTERMINAL_WORK_STATUSES:
                if reference.page_no != search_pages:
                    raise ValueError("search work page does not match cursor")
            elif status in _TERMINAL_WORK_STATUSES:
                if reference.page_no > search_pages:
                    raise ValueError("terminal search work is ahead of cursor")
            else:
                raise ValueError("search work status is invalid")
        elif reference.kind in {"post", "comments"}:
            post = posts.get(reference.post_id)
            if not isinstance(post, dict):
                raise ValueError("work post is missing")
            if post.get("direction_id") != reference.direction_id:
                raise ValueError("work post direction does not match")
            if reference.kind == "post":
                detail_status = post.get("detail_status")
                if (
                    status in _NONTERMINAL_WORK_STATUSES
                    and detail_status != "pending"
                ):
                    raise ValueError("post work does not reference a pending post")
                if (
                    status in _TERMINAL_WORK_STATUSES
                    and detail_status not in {"processed", "content_failed"}
                ):
                    raise ValueError("terminal post work is not settled")
            elif post.get("detail_status") != "processed":
                raise ValueError("comment work requires a processed post")
            if reference.kind == "comments":
                comment_pages = post.get("comment_pages")
                if type(comment_pages) is not int:
                    raise ValueError("comment page state is invalid")
                if status in {
                    *_NONTERMINAL_WORK_STATUSES,
                    "soft_paused",
                }:
                    if reference.page_no != comment_pages:
                        raise ValueError(
                            "comment work page does not match cursor"
                        )
                    if post.get("settled_comment_pages") != comment_pages:
                        raise ValueError(
                            "next comment page requires the prior page settled"
                        )
                elif reference.page_no > comment_pages:
                    raise ValueError("terminal comment work is ahead of cursor")
                if status == "soft_paused" and (
                    post.get("has_more") is not True
                    or not isinstance(post.get("comment_cursor"), str)
                    or not post["comment_cursor"]
                    or type(post.get("last_page_gain")) is not int
                    or post["last_page_gain"] <= 0
                    or work.get("next_retry_at") is not None
                    or work.get("last_safe_failure_class") is not None
                ):
                    raise ValueError(
                        "soft-paused comment work is not resumable"
                    )
        elif reference.kind == "direction_expansion":
            current_round = state.get("expansion_round", 0)
            if type(current_round) is not int or current_round < 0:
                raise ValueError("expansion round state is invalid")
            if status in _NONTERMINAL_WORK_STATUSES:
                if reference.expansion_round not in {
                    current_round,
                    current_round + 1,
                }:
                    raise ValueError("expansion work round is invalid")
            elif status in _TERMINAL_WORK_STATUSES:
                if reference.expansion_round > current_round:
                    raise ValueError("terminal expansion work round is invalid")
            else:
                raise ValueError("expansion work status is invalid")

    pending_by_work, pending_directions = _validate_pending_profiles(
        state, references
    )
    for work_id, reference in references.items():
        if (
            reference.kind == "candidate_profile"
            and work_units[work_id].get("status")
            in _NONTERMINAL_WORK_STATUSES
            and work_id not in pending_by_work
        ):
            raise ValueError("candidate work has no unique pending payload")
        if (
            reference.kind == "candidate_profile"
            and work_units[work_id].get("status")
            in _TERMINAL_WORK_STATUSES
            and work_id in pending_by_work
        ):
            raise ValueError("terminal candidate work still has pending payload")

    immediate_directions = set(pending_directions)
    immediate_directions.update(
        direction_id
        for direction_id, direction in directions.items()
        if direction.get("frontier_post_ids")
    )
    soft_directions = set()
    for work_id, reference in references.items():
        work = work_units[work_id]
        if reference.direction_id is not None and work.get(
            "status"
        ) in _NONTERMINAL_WORK_STATUSES:
            immediate_directions.add(reference.direction_id)
        if reference.kind == "comments" and work.get("status") == "soft_paused":
            soft_directions.add(reference.direction_id)
    history_by_id = {
        item.get("direction_id"): item
        for item in history
        if isinstance(item, dict)
    }
    if set(history_by_id) != set(directions):
        raise ValueError("direction history and state differ")
    for direction_id, direction in history_by_id.items():
        status = direction.get("status")
        source_exhausted = directions[direction_id].get("source_exhausted")
        if status == "active":
            if direction_id not in immediate_directions:
                raise ValueError("active direction has no immediate work")
        elif status == "soft_paused":
            if source_exhausted is not True:
                raise ValueError(
                    "soft-paused direction source is not exhausted"
                )
            if (
                direction_id not in soft_directions
                or direction_id in immediate_directions
            ):
                raise ValueError("soft-paused direction state is invalid")
        elif status == "exhausted":
            if source_exhausted is not True:
                raise ValueError(
                    "exhausted direction source is not exhausted"
                )
            if (
                direction_id in immediate_directions
                or direction_id in soft_directions
            ):
                raise ValueError("exhausted direction state is invalid")
        else:
            raise ValueError("direction history status is invalid")
    return references
