"""Explicit legacy compatibility wrapper around the unified REDnote client.

The application must inject a run-bound ``REDnoteClient``.  This module never
opens a provider connection itself and never writes the platform Persona store.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any


class LegacyPathDisabled(RuntimeError):
    """Raised when the legacy crawler is used without an explicit safe mode."""


class LegacyClientNotConfigured(RuntimeError):
    """Raised when a host has not injected its run-bound REDnote client."""


@dataclass(frozen=True)
class _ClientBinding:
    client: Any
    study_run_id: str
    provider_io_capable: bool
    allow_provider_io: bool


_BINDING: _ClientBinding | None = None
_USER_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def configure_legacy_client(
    client,
    *,
    provider_io_capable: bool | None = None,
    allow_provider_io: bool = False,
) -> None:
    """Bind a unified client supplied by the owning run, or clear the binding."""

    global _BINDING
    if client is None:
        if provider_io_capable is not None or allow_provider_io:
            raise ValueError("clearing the client cannot grant provider I/O")
        _BINDING = None
        _USER_CACHE.clear()
        return
    if type(provider_io_capable) is not bool:
        raise TypeError("provider_io_capable must be explicitly true or false")
    if type(allow_provider_io) is not bool:
        raise TypeError("allow_provider_io must be a boolean")
    if allow_provider_io and not provider_io_capable:
        raise ValueError("a non-provider client cannot opt in to provider I/O")
    required = (
        "search_posts",
        "fetch_post",
        "fetch_comments",
        "fetch_account",
    )
    if any(not callable(getattr(client, name, None)) for name in required):
        raise TypeError("client must implement the REDnoteClient interface")
    study_run_id = getattr(client, "study_run_id", None)
    if not isinstance(study_run_id, str) or not study_run_id.strip():
        raise ValueError("client must be bound to a non-empty study_run_id")
    if getattr(client, "stage", None) != "collecting":
        raise ValueError("legacy adapter requires a collecting client")
    _BINDING = _ClientBinding(
        client=client,
        study_run_id=study_run_id.strip(),
        provider_io_capable=provider_io_capable,
        allow_provider_io=allow_provider_io,
    )
    _USER_CACHE.clear()


def _client():
    if _BINDING is None:
        raise LegacyClientNotConfigured(
            "configure a run-bound REDnoteClient before using the legacy adapter"
        )
    if _BINDING.provider_io_capable and not _BINDING.allow_provider_io:
        raise LegacyPathDisabled(
            "provider-capable legacy client requires allow_provider_io=True"
        )
    return _BINDING.client


def _call_key(operation: str, payload: dict[str, Any]) -> str:
    if _BINDING is None:
        raise LegacyClientNotConfigured(
            "configure a run-bound REDnoteClient before using the legacy adapter"
        )
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return (
        f"legacy:{_BINDING.study_run_id}:{operation}:"
        f"{hashlib.sha256(encoded).hexdigest()}"
    )


def _post_to_legacy(post) -> dict[str, Any]:
    note = {
        "id": post.source_post_id,
        "note_id": post.source_post_id,
        "title": post.title,
        "desc": post.body_text,
        "type": "normal",
        "topics": [{"name": tag} for tag in post.tags],
        "time": post.published_at,
        "last_update_time": None,
        "images_list": [],
        "liked_count": None,
        "collected_count": None,
        "comments_count": None,
        "ip_location": None,
        "provider_media_meta": post.provider_media_meta,
        "user": {
            "userid": post.author_account_id,
            "id": post.author_account_id,
        },
    }
    return note


def _comment_to_legacy(comment) -> dict[str, Any]:
    return {
        "id": comment.source_comment_id,
        "content": comment.text,
        "like_count": 0,
        "time": comment.published_at,
        "user": {
            "userid": comment.source_account_id,
            "id": comment.source_account_id,
            "nickname": "",
        },
        "sub_comments": [
            {
                "id": reply.source_reply_id,
                "content": reply.text,
                "time": reply.published_at,
                "user": {
                    "userid": reply.source_account_id,
                    "id": reply.source_account_id,
                    "nickname": "",
                },
            }
            for reply in comment.replies
        ],
    }


def _account_to_legacy(account) -> dict[str, Any]:
    return {
        "userid": account.source_account_id,
        "id": account.source_account_id,
        "red_id": None,
        "nickname": account.nickname,
        "fans": account.follower_count,
        "follows": account.following_count,
        "gender": None,
        "desc": account.bio_text,
        "ip_location": account.ip_location,
        "note_num_stat": {"liked": account.likes_count},
    }


def search_notes(
    keyword,
    page=1,
    sort="comment_descending",
    time_filter="半年内",
    search_id="",
    search_session_id="",
):
    """Return the historical ``(items, search_id, session_id)`` container."""

    if type(page) is not int or page < 1:
        raise ValueError("page must be a positive integer")
    if page == 1 and (search_id or search_session_id):
        raise ValueError("first page cannot include search cursor tokens")
    if page > 1 and (not search_id or not search_session_id):
        raise ValueError("later pages require both search cursor tokens")
    sort_aliases = {
        "comment_descending": "general",
        "general": "general",
    }
    time_filter_aliases = {
        "半年内": "不限",
        "不限": "不限",
    }
    if sort not in sort_aliases:
        raise ValueError("sort cannot be represented by the unified client")
    if time_filter not in time_filter_aliases:
        raise ValueError("time_filter cannot be represented by the unified client")
    cursor = None
    if search_id:
        cursor = json.dumps(
            {
                "search_id": search_id,
                "search_session_id": search_session_id,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    payload = {
        "query": keyword,
        "cursor": cursor,
        "sort": sort_aliases[sort],
        "time_filter": time_filter_aliases[time_filter],
    }
    page_dto = _client().search_posts(
        keyword,
        cursor,
        _call_key("search", payload),
    )
    next_search_id = ""
    next_session_id = ""
    if page_dto.cursor:
        try:
            decoded = json.loads(page_dto.cursor)
            next_search_id = decoded.get("search_id", "")
            next_session_id = decoded.get("search_session_id", "")
        except (AttributeError, json.JSONDecodeError, TypeError):
            next_search_id = ""
            next_session_id = ""
    items = [{"note": _post_to_legacy(post)} for post in page_dto.posts]
    return items, next_search_id, next_session_id


def get_note_detail(note_id):
    """Return the historical ``(note, author)`` tuple from one stable DTO."""

    result = _client().fetch_post(
        note_id,
        _call_key("post", {"post_id": note_id}),
    )
    if not isinstance(result, tuple) or len(result) != 2:
        raise TypeError("fetch_post must return (PostDTO, AccountDTO)")
    post, author = result
    note = _post_to_legacy(post)
    return note, _account_to_legacy(author)


def get_comments(note_id, max_pages=3):
    """Return historical comment dictionaries while paging through the client."""

    if type(max_pages) is not int or max_pages < 0:
        raise ValueError("max_pages must be a non-negative integer")
    comments = []
    cursor = None
    for _page_number in range(max_pages):
        result = _client().fetch_comments(
            note_id,
            cursor,
            _call_key(
                "comments",
                {"post_id": note_id, "cursor": cursor},
            ),
        )
        comments.extend(_comment_to_legacy(comment) for comment in result.comments)
        if not result.has_more or not result.cursor:
            break
        cursor = result.cursor
    return comments


def cached_user(user_id, ttl=30 * 86400):
    """Keep the old local read-through behavior without storing account data."""

    if type(ttl) not in {int, float} or ttl < 0:
        raise ValueError("ttl must be a non-negative number")
    now = time.monotonic()
    cached = _USER_CACHE.get(user_id)
    if cached is not None and now - cached[0] < ttl:
        return dict(cached[1])
    result = _client().fetch_account(
        user_id,
        _call_key("account", {"account_id": user_id}),
    )
    profile = _account_to_legacy(result)
    _USER_CACHE[user_id] = (now, profile)
    return dict(profile)


def assemble(note_id, note, author, commenter_top=10):
    """Build the historical document shape without media downloads or storage."""

    if type(commenter_top) is not int or commenter_top < 0:
        raise ValueError("commenter_top must be a non-negative integer")
    author_id = author.get("userid") or author.get("id")
    author_profile = cached_user(author_id) if author_id else {}
    pages = min(6, commenter_top // 10 + 2)
    comments = get_comments(note_id, max_pages=pages)
    commenter_profiles = {}
    kept_comments = []
    for comment in comments:
        account_id = (comment.get("user") or {}).get("userid")
        if not account_id:
            continue
        if account_id not in commenter_profiles:
            if len(commenter_profiles) >= commenter_top:
                break
            commenter_profiles[account_id] = cached_user(account_id)
        kept_comments.append(comment)
    return {
        "note_id": note_id,
        "fetched_at": int(time.time()),
        "content": {
            "title": note.get("title", ""),
            "desc": note.get("desc", ""),
            "type": note.get("type"),
            "images": [],
            "topics": [topic.get("name") for topic in note.get("topics", [])],
            "ip_location": note.get("ip_location"),
            "post_time": note.get("time") or note.get("last_update_time"),
            "stats": {
                "liked": note.get("liked_count"),
                "collected": note.get("collected_count"),
                "comments": note.get("comments_count"),
            },
            "provider_media_meta": note.get("provider_media_meta"),
        },
        "author": {
            "user_id": author_id,
            "red_id": author_profile.get("red_id"),
            "nickname": author_profile.get("nickname"),
            "fans": author_profile.get("fans"),
            "follows": author_profile.get("follows"),
            "gender": author_profile.get("gender"),
            "desc": author_profile.get("desc"),
            "note_stat": author_profile.get("note_num_stat"),
        },
        "comments": [
            {
                "comment_id": comment.get("id"),
                "text": comment.get("content"),
                "like": comment.get("like_count"),
                "commenter_id": (comment.get("user") or {}).get("userid"),
                "commenter_nick": (comment.get("user") or {}).get("nickname"),
            }
            for comment in kept_comments
        ],
        "comments_total": note.get("comments_count"),
        "commenter_profiles": commenter_profiles,
        "_provenance": {
            "content": "REDnoteClient.fetch_post",
            "comments": "REDnoteClient.fetch_comments",
            "author": "REDnoteClient.fetch_account",
        },
    }


def build_pipeline(note_id, commenter_top=10):
    note, author = get_note_detail(note_id)
    return assemble(note_id, note, author, commenter_top)


def crawl(
    keywords,
    topic="legacy",
    n_notes=30,
    commenter_top=10,
    max_candidates=80,
    *,
    mode=None,
):
    """Collect legacy documents only in an explicit, non-production mode.

    The return value is an in-memory list.  Persistence, evidence creation and
    Persona writes belong exclusively to the realtime research pipeline.
    """

    if mode not in {"demo", "legacy_import"}:
        raise LegacyPathDisabled(
            "legacy crawl requires mode='demo' or mode='legacy_import'"
        )
    if _BINDING is not None and _BINDING.provider_io_capable:
        if mode == "demo":
            raise LegacyPathDisabled(
                "demo mode accepts only fixture or non-network clients"
            )
        if not _BINDING.allow_provider_io:
            raise LegacyPathDisabled(
                "legacy_import provider I/O requires explicit opt-in"
            )
    del topic
    if any(type(value) is not int or value < 0 for value in (n_notes, commenter_top, max_candidates)):
        raise ValueError("legacy crawl limits must be non-negative integers")
    documents = []
    seen_posts = set()
    examined = 0
    for keyword in keywords:
        search_id = ""
        session_id = ""
        previous_cursor = None
        page = 1
        while len(documents) < n_notes and examined < max_candidates:
            items, next_search_id, next_session_id = search_notes(
                keyword,
                page,
                search_id=search_id,
                search_session_id=session_id,
            )
            if not items:
                break
            for item in items:
                post_id = (item.get("note") or {}).get("id")
                if not post_id or post_id in seen_posts:
                    continue
                seen_posts.add(post_id)
                examined += 1
                documents.append(build_pipeline(post_id, commenter_top))
                if len(documents) >= n_notes or examined >= max_candidates:
                    break
            next_cursor = (next_search_id, next_session_id)
            if not all(next_cursor) or next_cursor == previous_cursor:
                break
            previous_cursor = next_cursor
            search_id, session_id = next_cursor
            page += 1
    return documents


def main(
    argv=None,
    *,
    client=None,
    provider_io_capable: bool | None = None,
    allow_provider_io: bool = False,
):
    """Safe CLI boundary; a host must inject the already-bound client."""

    parser = argparse.ArgumentParser(description="Explicit legacy REDnote adapter")
    parser.add_argument("--mode", required=True, choices=("demo", "legacy_import"))
    parser.add_argument("--n-notes", type=int, default=30)
    parser.add_argument("--commenter-top", type=int, default=10)
    parser.add_argument("--max-candidates", type=int, default=80)
    parser.add_argument("keywords", nargs="+")
    args = parser.parse_args(argv)
    if client is not None:
        configure_legacy_client(
            client,
            provider_io_capable=provider_io_capable,
            allow_provider_io=allow_provider_io,
        )
    _client()
    return crawl(
        args.keywords,
        n_notes=args.n_notes,
        commenter_top=args.commenter_top,
        max_candidates=args.max_candidates,
        mode=args.mode,
    )


if __name__ == "__main__":
    main()
