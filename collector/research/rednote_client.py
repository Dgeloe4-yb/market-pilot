"""Unified synchronous TikHub client returning stable REDnote DTOs."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

from .dto import (
    normalize_account_lookup,
    normalize_comment_page,
    normalize_post_detail,
    normalize_search_page,
)
from .errors import ProviderError
from .model_client import _ProviderClientBase, _required_text


TIKHUB_BASE_URL = "https://api.tikhub.io"
_ENDPOINTS = {
    "search_posts": "/api/v1/xiaohongshu/app_v2/search_notes",
    "fetch_image_post": "/api/v1/xiaohongshu/app_v2/get_image_note_detail",
    "fetch_comments": "/api/v1/xiaohongshu/app_v2/get_note_comments",
    "fetch_account": "/api/v1/xiaohongshu/app_v2/get_user_info",
}


def _invalid_response() -> ProviderError:
    return ProviderError("invalid_response", False, "invalid_response")


def _search_params(query: str, cursor: str | None) -> dict[str, Any]:
    params: dict[str, Any] = {
        "keyword": query,
        "page": 1,
        "sort_type": "general",
        "note_type": "普通笔记",
        "time_filter": "不限",
        "source": "explore_feed",
        "ai_mode": 0,
    }
    if cursor is not None:
        try:
            decoded = json.loads(cursor)
            if set(decoded) != {"page", "search_id", "search_session_id"}:
                raise ValueError
            page = decoded["page"]
            if type(page) is not int or page < 2:
                raise ValueError
            search_id = _required_text(decoded["search_id"], "search_id")
            session_id = _required_text(
                decoded["search_session_id"], "search_session_id"
            )
        except Exception:
            raise _invalid_response() from None
        params.update(
            {
                "page": page,
                "search_id": search_id,
                "search_session_id": session_id,
            }
        )
    return params


def _comment_params(post_id: str, cursor: str | None) -> dict[str, Any]:
    params: dict[str, Any] = {
        "note_id": post_id,
        "sort_strategy": "like_count",
        "cursor": "",
        "index": 0,
        "pageArea": "UNFOLDED",
    }
    if cursor is None:
        return params
    try:
        decoded = json.loads(cursor)
        if not isinstance(decoded, dict) or not set(decoded).issubset(
            {"cursor", "index", "pageArea"}
        ) or "cursor" not in decoded:
            raise ValueError
        params["cursor"] = _required_text(decoded["cursor"], "cursor")
        if "index" in decoded:
            if type(decoded["index"]) is not int or decoded["index"] < 0:
                raise ValueError
            params["index"] = decoded["index"]
        if "pageArea" in decoded:
            params["pageArea"] = _required_text(decoded["pageArea"], "pageArea")
    except Exception:
        raise _invalid_response() from None
    return params


class REDnoteClient(_ProviderClientBase):
    """TikHub's four REDnote endpoints behind one retry/persistence boundary."""

    def __init__(
        self,
        *,
        repository,
        config,
        study_run_id: str,
        stage: str = "collecting",
        http_client: httpx.Client | None = None,
        api_key: str | None = None,
        now: Callable[[], Any] | None = None,
    ) -> None:
        resolved_key = api_key if api_key is not None else os.environ.get("TIKHUB_KEY")
        self._post_kinds: dict[str, str] = {}
        super().__init__(
            repository=repository,
            config=config,
            study_run_id=study_run_id,
            stage=stage,
            http_client=http_client or httpx.Client(),
            api_key=resolved_key,
            provider="tikhub",
            max_concurrency=config.rednote.max_concurrency,
            timeout_seconds=config.rednote.timeout_seconds,
            max_retries=getattr(config.rednote, "max_retries", 0),
            now=now or (lambda: datetime.now(timezone.utc)),
        )

    def _get(
        self,
        operation: str,
        safe_request: dict[str, Any],
        params: dict[str, Any],
        call_key: str,
        normalizer,
        endpoint_operation: str | None = None,
    ):
        def send() -> httpx.Response:
            response = self.http_client.get(
                TIKHUB_BASE_URL + _ENDPOINTS[endpoint_operation or operation],
                headers={"Authorization": f"Bearer {self.api_key}"},
                params=params,
                timeout=self.timeout_seconds,
            )
            if response.status_code in (400, 422):
                raise _invalid_response()
            return response

        def parse(raw_response, fetched_at, _provider_call_id):
            return normalizer(raw_response, fetched_at)

        return self._execute(
            operation=operation,
            call_key=call_key,
            safe_request=safe_request,
            send=send,
            parse=parse,
            success_usage=lambda _result: (1, 0, 0),
            failure_request_units=1,
        )

    def search_posts(self, direction: str, cursor: str | None, call_key: str):
        query = _required_text(direction, "direction")
        if cursor is not None and not isinstance(cursor, str):
            raise TypeError("cursor must be a string or None")
        params = _search_params(query, cursor)
        page = self._get(
            "search_posts",
            {"query": query, "cursor": cursor},
            params,
            call_key,
            lambda payload, fetched_at: normalize_search_page(
                payload, fetched_at, current_page=params["page"]
            ),
        )
        for post in page.posts:
            self._post_kinds[post.source_post_id] = (
                "video" if "video" in post.media_types else "image"
            )
        return page

    def fetch_post(self, post_id: str, call_key: str):
        source_post_id = _required_text(post_id, "post_id")
        note_kind = self._post_kinds.get(source_post_id, "image")
        if note_kind == "video":
            raise _invalid_response()
        return self._get(
            "fetch_post",
            {"post_id": source_post_id, "note_kind": note_kind},
            {"note_id": source_post_id},
            call_key,
            normalize_post_detail,
            endpoint_operation="fetch_image_post",
        )

    def fetch_comments(
        self, post_id: str, cursor: str | None, call_key: str
    ):
        source_post_id = _required_text(post_id, "post_id")
        if cursor is not None and not isinstance(cursor, str):
            raise TypeError("cursor must be a string or None")
        return self._get(
            "fetch_comments",
            {"post_id": source_post_id, "cursor": cursor},
            _comment_params(source_post_id, cursor),
            call_key,
            lambda raw_response, fetched_at: normalize_comment_page(
                raw_response, source_post_id, fetched_at
            ),
        )

    def fetch_account(self, account_id: str, call_key: str):
        source_account_id = _required_text(account_id, "account_id")
        return self._get(
            "fetch_account",
            {"account_id": source_account_id},
            {"user_id": source_account_id},
            call_key,
            lambda raw_response, fetched_at: normalize_account_lookup(
                raw_response, source_account_id, fetched_at
            ),
        )
