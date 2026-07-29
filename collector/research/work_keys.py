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
