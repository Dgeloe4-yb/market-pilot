"""Stable, immutable REDnote DTOs and endpoint-level provider normalizers.

The normalizers accept either a complete TikHub response envelope or the first
``data`` layer returned by the existing ``xhs_pipeline._get`` helper. Only
structured media metadata is retained; media bytes, URLs, OCR, transcripts,
captions, and subtitles are outside the first-release contract.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Callable, Literal, Mapping

from .errors import ProviderError


SourcePlatform = Literal["rednote"]


def _require_rednote(value: Any) -> None:
    if value != "rednote":
        raise ValueError("source_platform must be rednote")


def _require_id(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()


def _require_text(value: Any, field_name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string")
    return value


def _optional_text(value: Any, field_name: str) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string or None")
    return value


def _optional_count(value: Any, field_name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise TypeError(f"{field_name} must be a non-negative integer or None")
    return value


def _normalize_timestamp(value: Any, *, optional: bool) -> str | None:
    if value is None or value == "":
        if optional:
            return None
        raise ValueError("timestamp is required")

    if isinstance(value, bool):
        raise TypeError("boolean is not a timestamp")
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, (int, float)):
        if not math.isfinite(value):
            raise ValueError("timestamp must be finite")
        seconds = value / 1000 if abs(value) >= 100_000_000_000 else value
        parsed = datetime.fromtimestamp(seconds, tz=timezone.utc)
    elif isinstance(value, str):
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    else:
        raise TypeError("unsupported timestamp type")

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp must include timezone")
    return parsed.astimezone(timezone.utc).isoformat(timespec="auto").replace("+00:00", "Z")


def _validate_tuple_of_strings(value: Any, field_name: str) -> tuple[str, ...]:
    if not isinstance(value, tuple) or any(not isinstance(item, str) for item in value):
        raise TypeError(f"{field_name} must be a tuple of strings")
    return value


_MEDIA_TYPES = frozenset({"image", "video", "audio"})
_MEDIA_ITEM_KEYS = frozenset(
    {"type", "width", "height", "duration", "duration_ms", "format", "mime_type", "frame_count"}
)
_INTEGER_MEDIA_LIMITS = {
    "width": 100_000,
    "height": 100_000,
    "frame_count": 100_000_000,
}
_NUMBER_MEDIA_LIMITS = {
    "duration": 604_800,
    "duration_ms": 604_800_000,
}


_FORMAT_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,31}\Z", re.ASCII)
_MIME_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]{0,62}\Z", re.ASCII)


def _validate_media_format(value: Any) -> str:
    if not isinstance(value, str) or _FORMAT_TOKEN.fullmatch(value) is None:
        raise ValueError("format must be an ASCII format token")
    return value.lower()


def _validate_mime_type(value: Any) -> str:
    if not isinstance(value, str) or len(value) > 128 or value.count("/") != 1:
        raise ValueError("mime_type must contain one type/subtype separator")
    media_type, subtype = value.split("/", 1)
    if _MIME_TOKEN.fullmatch(media_type) is None or _MIME_TOKEN.fullmatch(subtype) is None:
        raise ValueError("mime_type segments must be ASCII tokens")
    return value.lower()


def _validate_cursor_token(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 128:
        raise TypeError(f"{field_name} must be a short string")
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise ValueError(f"{field_name} cannot contain control characters")
    return value


def _validate_media_integer(value: Any, field_name: str, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= maximum:
        raise TypeError(f"{field_name} must be a reasonable non-negative integer")
    return value


def _validate_media_number(value: Any, field_name: str, maximum: float) -> int | float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{field_name} must be a finite non-negative number")
    if not math.isfinite(value) or not 0 <= value <= maximum:
        raise ValueError(f"{field_name} must be a finite non-negative number")
    return value


def _canonical_media_meta(value: Any) -> tuple[str, dict[str, Any]]:
    if type(value) is not dict or set(value) != {"count", "items"}:
        raise TypeError("provider_media_meta must contain only count and items")
    count = _validate_media_integer(value["count"], "count", 100_000)
    raw_items = value["items"]
    if not isinstance(raw_items, (list, tuple)):
        raise TypeError("provider_media_meta items must be a list or tuple")
    if count != len(raw_items):
        raise ValueError("provider_media_meta count must match items")

    items: list[dict[str, Any]] = []
    for raw_item in raw_items:
        if type(raw_item) is not dict or not set(raw_item).issubset(_MEDIA_ITEM_KEYS):
            raise TypeError("provider media item contains unsupported fields")
        if "type" not in raw_item or raw_item["type"] not in _MEDIA_TYPES:
            raise ValueError("provider media item type is invalid")
        item: dict[str, Any] = {"type": raw_item["type"]}
        for key, raw_value in raw_item.items():
            if key == "type":
                continue
            if key in _INTEGER_MEDIA_LIMITS:
                item[key] = _validate_media_integer(raw_value, key, _INTEGER_MEDIA_LIMITS[key])
            elif key in _NUMBER_MEDIA_LIMITS:
                item[key] = _validate_media_number(raw_value, key, _NUMBER_MEDIA_LIMITS[key])
            elif key == "format":
                item[key] = _validate_media_format(raw_value)
            elif key == "mime_type":
                item[key] = _validate_mime_type(raw_value)
            else:  # Defensive: the whitelist and validation branches must stay aligned.
                raise TypeError("provider media item field is not validated")
        items.append(item)

    canonical = {"count": count, "items": items}
    encoded = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return encoded, canonical


@dataclass(frozen=True)
class AccountDTO:
    source_platform: SourcePlatform
    source_account_id: str
    nickname: str
    bio_text: str
    ip_location: str | None
    follower_count: int | None
    following_count: int | None
    likes_count: int | None
    fetched_at: str

    def __post_init__(self) -> None:
        _require_rednote(self.source_platform)
        object.__setattr__(self, "source_account_id", _require_id(self.source_account_id, "source_account_id"))
        _require_text(self.nickname, "nickname")
        _require_text(self.bio_text, "bio_text")
        object.__setattr__(self, "ip_location", _optional_text(self.ip_location, "ip_location"))
        _optional_count(self.follower_count, "follower_count")
        _optional_count(self.following_count, "following_count")
        _optional_count(self.likes_count, "likes_count")
        object.__setattr__(self, "fetched_at", _normalize_timestamp(self.fetched_at, optional=False))


@dataclass(frozen=True)
class ReplyDTO:
    source_platform: SourcePlatform
    source_reply_id: str
    source_comment_id: str
    source_post_id: str
    source_account_id: str
    author_nickname: str
    text: str
    published_at: str | None
    fetched_at: str
    author_ip_location: str | None = None

    def __post_init__(self) -> None:
        _require_rednote(self.source_platform)
        for field_name in ("source_reply_id", "source_comment_id", "source_post_id", "source_account_id"):
            object.__setattr__(self, field_name, _require_id(getattr(self, field_name), field_name))
        object.__setattr__(
            self,
            "author_nickname",
            _require_id(self.author_nickname, "author_nickname"),
        )
        _require_text(self.text, "text")
        object.__setattr__(self, "published_at", _normalize_timestamp(self.published_at, optional=True))
        object.__setattr__(self, "fetched_at", _normalize_timestamp(self.fetched_at, optional=False))
        object.__setattr__(
            self,
            "author_ip_location",
            _optional_text(self.author_ip_location, "author_ip_location"),
        )


@dataclass(frozen=True)
class CommentDTO:
    source_platform: SourcePlatform
    source_comment_id: str
    source_post_id: str
    source_account_id: str
    author_nickname: str
    text: str
    published_at: str | None
    fetched_at: str
    replies: tuple[ReplyDTO, ...]
    author_ip_location: str | None = None

    def __post_init__(self) -> None:
        _require_rednote(self.source_platform)
        for field_name in ("source_comment_id", "source_post_id", "source_account_id"):
            object.__setattr__(self, field_name, _require_id(getattr(self, field_name), field_name))
        object.__setattr__(
            self,
            "author_nickname",
            _require_id(self.author_nickname, "author_nickname"),
        )
        _require_text(self.text, "text")
        object.__setattr__(self, "published_at", _normalize_timestamp(self.published_at, optional=True))
        object.__setattr__(self, "fetched_at", _normalize_timestamp(self.fetched_at, optional=False))
        if not isinstance(self.replies, tuple) or any(not isinstance(item, ReplyDTO) for item in self.replies):
            raise TypeError("replies must be a tuple of ReplyDTO")
        object.__setattr__(
            self,
            "author_ip_location",
            _optional_text(self.author_ip_location, "author_ip_location"),
        )


@dataclass(frozen=True, init=False)
class PostDTO:
    source_platform: SourcePlatform
    source_post_id: str
    author_account_id: str
    title: str
    body_text: str
    tags: tuple[str, ...]
    published_at: str | None
    fetched_at: str
    media_types: tuple[str, ...]
    media_count: int
    _provider_media_meta_json: str = field(repr=False)
    internal_url: str | None

    def __init__(
        self,
        source_platform: SourcePlatform,
        source_post_id: str,
        author_account_id: str,
        title: str,
        body_text: str,
        tags: tuple[str, ...],
        published_at: str | None,
        fetched_at: str,
        media_types: tuple[str, ...],
        media_count: int,
        provider_media_meta: dict[str, Any],
        internal_url: str | None,
    ) -> None:
        _require_rednote(source_platform)
        source_post_id = _require_id(source_post_id, "source_post_id")
        author_account_id = _require_id(author_account_id, "author_account_id")
        _require_text(title, "title")
        _require_text(body_text, "body_text")
        _validate_tuple_of_strings(tags, "tags")
        published_at = _normalize_timestamp(published_at, optional=True)
        fetched_at = _normalize_timestamp(fetched_at, optional=False)
        _validate_tuple_of_strings(media_types, "media_types")
        media_count = _validate_media_integer(media_count, "media_count", 100_000)
        encoded_meta, canonical_meta = _canonical_media_meta(provider_media_meta)
        canonical_types = tuple(dict.fromkeys(item["type"] for item in canonical_meta["items"]))
        if media_count != canonical_meta["count"] or media_types != canonical_types:
            raise ValueError("media summary must match provider_media_meta")
        internal_url = _optional_text(internal_url, "internal_url")

        object.__setattr__(self, "source_platform", source_platform)
        object.__setattr__(self, "source_post_id", source_post_id)
        object.__setattr__(self, "author_account_id", author_account_id)
        object.__setattr__(self, "title", title)
        object.__setattr__(self, "body_text", body_text)
        object.__setattr__(self, "tags", tags)
        object.__setattr__(self, "published_at", published_at)
        object.__setattr__(self, "fetched_at", fetched_at)
        object.__setattr__(self, "media_types", media_types)
        object.__setattr__(self, "media_count", media_count)
        object.__setattr__(self, "_provider_media_meta_json", encoded_meta)
        object.__setattr__(self, "internal_url", internal_url)

    @property
    def provider_media_meta(self) -> dict[str, Any]:
        """Return a fresh JSON-compatible copy; the DTO stores no mutable dict."""

        return json.loads(self._provider_media_meta_json)


@dataclass(frozen=True)
class SearchPageDTO:
    source_platform: SourcePlatform
    posts: tuple[PostDTO, ...]
    cursor: str | None
    has_more: bool
    fetched_at: str

    def __post_init__(self) -> None:
        _require_rednote(self.source_platform)
        if not isinstance(self.posts, tuple) or any(not isinstance(item, PostDTO) for item in self.posts):
            raise TypeError("posts must be a tuple of PostDTO")
        object.__setattr__(self, "cursor", _optional_text(self.cursor, "cursor"))
        if not isinstance(self.has_more, bool):
            raise TypeError("has_more must be a boolean")
        object.__setattr__(self, "fetched_at", _normalize_timestamp(self.fetched_at, optional=False))


@dataclass(frozen=True)
class CommentPageDTO:
    source_platform: SourcePlatform
    source_post_id: str
    comments: tuple[CommentDTO, ...]
    cursor: str | None
    has_more: bool
    fetched_at: str

    def __post_init__(self) -> None:
        _require_rednote(self.source_platform)
        object.__setattr__(self, "source_post_id", _require_id(self.source_post_id, "source_post_id"))
        if not isinstance(self.comments, tuple) or any(not isinstance(item, CommentDTO) for item in self.comments):
            raise TypeError("comments must be a tuple of CommentDTO")
        object.__setattr__(self, "cursor", _optional_text(self.cursor, "cursor"))
        if not isinstance(self.has_more, bool):
            raise TypeError("has_more must be a boolean")
        object.__setattr__(self, "fetched_at", _normalize_timestamp(self.fetched_at, optional=False))


def _invalid_response() -> ProviderError:
    return ProviderError("invalid_response", False, "invalid_response")


def _mapping(value: Any) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise TypeError("mapping required")
    return value


def _sequence(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise TypeError("list required")
    return value


def _first(mapping: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return None


def _text(mapping: Mapping[str, Any], *keys: str) -> str:
    value = _first(mapping, *keys)
    if value is None:
        return ""
    return _require_text(value, keys[0])


def _select_endpoint_layer(
    payload: Any,
    is_layer: Callable[[Mapping[str, Any]], bool],
) -> Mapping[str, Any]:
    root = _mapping(payload)
    if any(marker in root for marker in ("code", "message", "msg")):
        code = root.get("code")
        if isinstance(code, bool) or not isinstance(code, int) or code != 200:
            raise ValueError("provider response code is not successful")
        first_data = root.get("data")
        if not isinstance(first_data, Mapping) or not is_layer(first_data):
            raise ValueError("full response data does not match the endpoint")
        return first_data

    if not is_layer(root):
        raise ValueError("pre-unwrapped response does not match the endpoint")
    nested = root.get("data")
    if isinstance(nested, Mapping) and is_layer(nested):
        raise ValueError("pre-unwrapped response is ambiguous")
    return root


def _is_search_layer(value: Mapping[str, Any]) -> bool:
    inner = value.get("data")
    return (
        "search_id" in value
        and "search_session_id" in value
        and isinstance(inner, Mapping)
        and "items" in inner
    )


def _is_detail_layer(value: Mapping[str, Any]) -> bool:
    return isinstance(value.get("data"), list)


def _is_comment_layer(value: Mapping[str, Any]) -> bool:
    inner = value.get("data")
    return isinstance(inner, Mapping) and "comments" in inner


def _is_account_layer(value: Mapping[str, Any]) -> bool:
    inner = value.get("data")
    return isinstance(inner, Mapping) and any(key in inner for key in ("user_id", "userid", "id"))


def _canonical_json(value: Mapping[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


_REDNOTE_SEARCH_PAGE_SIZE = 20


def _search_cursor(layer: Mapping[str, Any], next_page: int) -> str | None:
    search_id = layer.get("search_id")
    session_id = layer.get("search_session_id")
    if not isinstance(search_id, str) or not isinstance(session_id, str):
        raise TypeError("search cursor tokens must be strings")
    if not search_id and not session_id:
        return None
    if not search_id or not session_id:
        raise ValueError("search cursor tokens must be paired")
    return _canonical_json(
        {
            "page": next_page,
            "search_id": search_id,
            "search_session_id": session_id,
        }
    )


def _comment_cursor(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, Mapping):
        decoded = value
    elif isinstance(value, str):
        try:
            candidate = json.loads(value)
        except json.JSONDecodeError:
            decoded = {"cursor": value}
        else:
            decoded = candidate if isinstance(candidate, Mapping) else {"cursor": value}
    else:
        raise TypeError("comment cursor must be a string or object")

    allowed = {"cursor", "index", "pageArea"}
    if not set(decoded).issubset(allowed) or "cursor" not in decoded:
        raise ValueError("comment cursor fields are invalid")
    cursor = _require_text(decoded["cursor"], "cursor")
    canonical: dict[str, Any] = {"cursor": cursor}
    if "index" in decoded:
        canonical["index"] = _validate_media_integer(decoded["index"], "index", 100_000_000)
    if "pageArea" in decoded:
        canonical["pageArea"] = _validate_cursor_token(decoded["pageArea"], "pageArea")
    return _canonical_json(canonical)


def _required_has_more(container: Mapping[str, Any]) -> bool:
    if "has_more" not in container:
        raise ValueError("has_more is required")
    value = container["has_more"]
    if not isinstance(value, bool):
        raise TypeError("has_more must be a boolean")
    return value


def _parse_tags(note: Mapping[str, Any]) -> tuple[str, ...]:
    raw_tags = _first(note, "topics", "tags")
    if raw_tags is None:
        return ()
    tags = []
    for item in _sequence(raw_tags):
        name = item if isinstance(item, str) else _text(_mapping(item), "name")
        if name:
            tags.append(name)
    return tuple(tags)


def _parse_media(note: Mapping[str, Any]) -> tuple[tuple[str, ...], int, dict[str, Any]]:
    media_items: list[dict[str, Any]] = []
    images = _first(note, "images_list", "images")
    if images is not None:
        for raw_image in _sequence(images):
            image = _mapping(raw_image)
            safe = {key: image[key] for key in _MEDIA_ITEM_KEYS - {"type"} if key in image}
            safe["type"] = "image"
            media_items.append(safe)

    for media_type in ("video", "audio"):
        raw_media = note.get(media_type)
        if raw_media is not None:
            media = _mapping(raw_media)
            safe = {key: media[key] for key in _MEDIA_ITEM_KEYS - {"type"} if key in media}
            safe["type"] = media_type
            media_items.append(safe)

    ordered_types = tuple(dict.fromkeys(item["type"] for item in media_items))
    metadata = {"count": len(media_items), "items": media_items}
    _canonical_media_meta(metadata)
    return ordered_types, len(media_items), metadata


def _parse_account(account: Any, fetched_at: Any) -> AccountDTO:
    value = _mapping(account)
    return AccountDTO(
        source_platform="rednote",
        source_account_id=_require_id(_first(value, "user_id", "userid", "id"), "source_account_id"),
        nickname=_text(value, "nickname", "name"),
        bio_text=_text(value, "desc", "bio", "bio_text"),
        ip_location=_optional_text(_first(value, "ip_location", "location"), "ip_location"),
        follower_count=_optional_count(_first(value, "followers", "fans", "follower_count"), "follower_count"),
        following_count=_optional_count(_first(value, "follows", "following_count"), "following_count"),
        likes_count=_optional_count(_first(value, "liked_count", "likes_count"), "likes_count"),
        fetched_at=fetched_at,
    )


def _parse_post(note: Any, fetched_at: Any, author: Any = None) -> PostDTO:
    value = _mapping(note)
    author_value = _mapping(author) if author is not None else _mapping(_first(value, "user", "author"))
    media_types, media_count, media_meta = _parse_media(value)
    return PostDTO(
        source_platform="rednote",
        source_post_id=_require_id(_first(value, "id", "note_id"), "source_post_id"),
        author_account_id=_require_id(_first(author_value, "user_id", "userid", "id"), "author_account_id"),
        title=_text(value, "title"),
        body_text=_text(value, "desc", "body_text", "body"),
        tags=_parse_tags(value),
        published_at=_normalize_timestamp(
            _first(value, "published_at", "last_update_time", "create_time", "time"), optional=True
        ),
        fetched_at=fetched_at,
        media_types=media_types,
        media_count=media_count,
        provider_media_meta=media_meta,
        internal_url=_optional_text(_first(value, "url", "note_url", "share_url"), "internal_url"),
    )


def _parse_reply(reply: Any, source_post_id: str, source_comment_id: str, fetched_at: Any) -> ReplyDTO:
    value = _mapping(reply)
    account = _mapping(_first(value, "user", "author"))
    author_ip_location = _first(value, "ip_location", "ip_region", "location")
    if author_ip_location is None:
        author_ip_location = _first(
            account, "ip_location", "ip_region", "location"
        )
    return ReplyDTO(
        source_platform="rednote",
        source_reply_id=_require_id(_first(value, "id", "reply_id", "comment_id"), "source_reply_id"),
        source_comment_id=source_comment_id,
        source_post_id=source_post_id,
        source_account_id=_require_id(_first(account, "user_id", "userid", "id"), "source_account_id"),
        author_nickname=_require_id(
            _first(account, "nickname", "name"), "author_nickname"
        ),
        text=_text(value, "content", "text"),
        published_at=_normalize_timestamp(_first(value, "published_at", "create_time", "time"), optional=True),
        fetched_at=fetched_at,
        author_ip_location=_optional_text(
            author_ip_location, "author_ip_location"
        ),
    )


def _parse_comment(comment: Any, source_post_id: str, fetched_at: Any) -> CommentDTO:
    value = _mapping(comment)
    source_comment_id = _require_id(_first(value, "id", "comment_id"), "source_comment_id")
    account = _mapping(_first(value, "user", "author"))
    author_ip_location = _first(value, "ip_location", "ip_region", "location")
    if author_ip_location is None:
        author_ip_location = _first(
            account, "ip_location", "ip_region", "location"
        )
    raw_replies = _first(value, "sub_comments", "replies")
    if raw_replies is None:
        raw_replies = []
    replies = tuple(
        _parse_reply(reply, source_post_id, source_comment_id, fetched_at)
        for reply in _sequence(raw_replies)
    )
    return CommentDTO(
        source_platform="rednote",
        source_comment_id=source_comment_id,
        source_post_id=source_post_id,
        source_account_id=_require_id(_first(account, "user_id", "userid", "id"), "source_account_id"),
        author_nickname=_require_id(
            _first(account, "nickname", "name"), "author_nickname"
        ),
        text=_text(value, "content", "text"),
        published_at=_normalize_timestamp(_first(value, "published_at", "create_time", "time"), optional=True),
        fetched_at=fetched_at,
        replies=replies,
        author_ip_location=_optional_text(
            author_ip_location, "author_ip_location"
        ),
    )


def normalize_search_page(
    payload: Any, fetched_at: Any, *, current_page: int = 1
) -> SearchPageDTO:
    try:
        if type(current_page) is not int or current_page < 1:
            raise ValueError("current_page must be a positive integer")
        normalized_fetched_at = _normalize_timestamp(fetched_at, optional=False)
        layer = _select_endpoint_layer(payload, _is_search_layer)
        inner = _mapping(layer["data"])
        raw_items = _sequence(inner["items"])
        posts = tuple(
            _parse_post(_mapping(item)["note"], normalized_fetched_at)
            for item in raw_items
        )
        has_more = (
            _required_has_more(layer)
            if "has_more" in layer
            else len(raw_items) >= _REDNOTE_SEARCH_PAGE_SIZE
        )
        cursor = _search_cursor(layer, current_page + 1) if has_more else None
        if has_more and cursor is None:
            raise ValueError("search pagination tokens are required when has_more is true")
        return SearchPageDTO("rednote", posts, cursor, has_more, normalized_fetched_at)
    except ProviderError:
        raise
    except Exception:
        raise _invalid_response() from None


def normalize_post_detail(payload: Any, fetched_at: Any) -> tuple[PostDTO, AccountDTO]:
    try:
        normalized_fetched_at = _normalize_timestamp(fetched_at, optional=False)
        layer = _select_endpoint_layer(payload, _is_detail_layer)
        cards = _sequence(layer["data"])
        if not cards:
            raise ValueError("post detail is empty")
        card = _mapping(cards[0])
        note_list = _sequence(card["note_list"])
        if not note_list:
            raise ValueError("post detail note_list is empty")
        note = _mapping(note_list[0])
        account = _mapping(card["user"])
        return _parse_post(note, normalized_fetched_at, account), _parse_account(account, normalized_fetched_at)
    except ProviderError:
        raise
    except Exception:
        raise _invalid_response() from None


def normalize_comment_page(payload: Any, post_id: Any, fetched_at: Any) -> CommentPageDTO:
    try:
        source_post_id = _require_id(post_id, "source_post_id")
        normalized_fetched_at = _normalize_timestamp(fetched_at, optional=False)
        layer = _select_endpoint_layer(payload, _is_comment_layer)
        inner = _mapping(layer["data"])
        comments = tuple(
            _parse_comment(comment, source_post_id, normalized_fetched_at)
            for comment in _sequence(inner["comments"])
        )
        has_more = _required_has_more(inner)
        cursor = _comment_cursor(inner.get("cursor")) if has_more else None
        if has_more and cursor is None:
            raise ValueError("comment cursor is required when has_more is true")
        return CommentPageDTO("rednote", source_post_id, comments, cursor, has_more, normalized_fetched_at)
    except ProviderError:
        raise
    except Exception:
        raise _invalid_response() from None


def normalize_account(payload: Any, fetched_at: Any) -> AccountDTO:
    try:
        normalized_fetched_at = _normalize_timestamp(fetched_at, optional=False)
        layer = _select_endpoint_layer(payload, _is_account_layer)
        return _parse_account(layer["data"], normalized_fetched_at)
    except ProviderError:
        raise
    except Exception:
        raise _invalid_response() from None


def normalize_account_lookup(
    payload: Any, source_account_id: Any, fetched_at: Any
) -> AccountDTO:
    """Bind profile hydration to the account identity observed in authored data."""

    requested_id = _require_id(source_account_id, "source_account_id")
    return replace(
        normalize_account(payload, fetched_at),
        source_account_id=requested_id,
    )
