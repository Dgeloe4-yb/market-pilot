"""Immutable normalized source snapshots, observations, and real evidence."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .dto import (
    AccountDTO,
    CommentDTO,
    PostDTO,
    ReplyDTO,
    normalize_account_lookup,
    normalize_comment_page,
    normalize_post_detail,
    normalize_search_page,
)


class EvidenceValidationError(ValueError):
    """Raised when data cannot be represented as authentic source evidence."""


class UntrustedSourceError(EvidenceValidationError):
    """Raised when formal evidence is not backed by a trusted live call."""

    code = "untrusted_source"


class ObservationConflict(EvidenceValidationError):
    """Raised when one observation key is replayed with another live call."""

    code = "observation_conflict"


class AttributionError(EvidenceValidationError):
    """Raised when a source expression is attributed to the wrong account."""


_SECRET_REQUEST_KEYS = frozenset(
    {
        "access_token",
        "api_key",
        "authorization",
        "bearer",
        "client_secret",
        "cookie",
        "cookies",
        "credential",
        "credentials",
        "deepseek_key",
        "header",
        "headers",
        "id_token",
        "password",
        "passwd",
        "private_key",
        "proxy_authorization",
        "refresh_token",
        "secret",
        "set_cookie",
        "tikhub_key",
        "token",
        "x_api_key",
    }
)


def _reject_secret_request_keys(value: Any) -> None:
    if isinstance(value, dict):
        for key, nested in value.items():
            if not isinstance(key, str):
                raise EvidenceValidationError(
                    "provider request object keys must be strings"
                )
            if key.casefold() in _SECRET_REQUEST_KEYS:
                raise EvidenceValidationError(
                    "provider request contains a forbidden credential field"
                )
            _reject_secret_request_keys(nested)
    elif isinstance(value, (list, tuple)):
        for nested in value:
            _reject_secret_request_keys(nested)


def canonical_request_json(request: Any) -> str:
    """Canonicalize one non-secret provider request for hashing and caching."""

    if type(request) is not dict:
        raise EvidenceValidationError("provider request must be a JSON object")
    _reject_secret_request_keys(request)
    try:
        return json.dumps(
            request,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise EvidenceValidationError(
            "provider request must contain finite JSON values"
        ) from exc


def provider_request_hash(request: Any) -> str:
    """Return the unified SHA-256 request hash used by provider calls."""

    return hashlib.sha256(canonical_request_json(request).encode("utf-8")).hexdigest()


def _canonical_raw_response_json(response: Any) -> str:
    try:
        return json.dumps(
            response,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise EvidenceValidationError(
            "provider response must contain finite JSON values"
        ) from exc


def provider_cache_key(
    provider: str, operation: str, request: Any, response: Any
) -> str:
    """Content address one canonical provider request and raw response pair."""

    if not isinstance(provider, str) or not provider.strip():
        raise EvidenceValidationError("provider must be a non-empty string")
    if not isinstance(operation, str) or not operation.strip():
        raise EvidenceValidationError("operation must be a non-empty string")
    identity = json.dumps(
        {
            "operation": operation.strip(),
            "provider": provider.strip(),
            "request_json": canonical_request_json(request),
            "response_json": _canonical_raw_response_json(response),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return f"cache_{hashlib.sha256(identity.encode('utf-8')).hexdigest()}"


@dataclass(frozen=True)
class SnapshotRecord:
    source_platform: str
    source_type: str
    source_object_id: str
    parent_source_object_id: str | None
    author_source_account_id: str | None
    content_text: str | None
    structured_json: str
    content_hash: str
    fetched_at: str
    internal_url: str | None


def _canonical_time(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EvidenceValidationError("fetched_at must be an ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise EvidenceValidationError("fetched_at must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise EvidenceValidationError("fetched_at must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat(timespec="auto").replace(
        "+00:00", "Z"
    )


def _canonical_json(value: dict[str, Any]) -> str:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise EvidenceValidationError("snapshot fields must be finite JSON values") from exc


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _required_text(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EvidenceValidationError(f"{field_name} must be a non-empty string")
    return value.strip()


def account_metadata_text(account: AccountDTO) -> str:
    """Project explicit public account fields into deterministic Evidence text."""

    if not isinstance(account, AccountDTO):
        raise TypeError("account must be an AccountDTO")
    parts = []
    if account.bio_text.strip():
        parts.append(account.bio_text.strip())
    if account.ip_location and account.ip_location.strip():
        parts.append(f"I live in {account.ip_location.strip()}.")
    parts.append(f"Public nickname: {account.nickname.strip()}.")
    return "\n".join(parts)


def snapshot_record(dto: Any) -> SnapshotRecord:
    """Build the canonical snapshot representation shared by both services."""

    if isinstance(dto, AccountDTO):
        structured = {
            "bio_text": dto.bio_text,
            "follower_count": dto.follower_count,
            "following_count": dto.following_count,
            "ip_location": dto.ip_location,
            "likes_count": dto.likes_count,
            "nickname": dto.nickname,
            "source_account_id": dto.source_account_id,
            "source_platform": dto.source_platform,
            "source_type": "account",
        }
        source_type = "account"
        source_object_id = dto.source_account_id
        parent_source_object_id = None
        author_source_account_id = dto.source_account_id
        content_text = account_metadata_text(dto)
        internal_url = None
    elif isinstance(dto, PostDTO):
        structured = {
            "author_source_account_id": dto.author_account_id,
            "body_text": dto.body_text,
            "media_count": dto.media_count,
            "media_types": list(dto.media_types),
            "provider_media_meta": dto.provider_media_meta,
            "published_at": dto.published_at,
            "source_object_id": dto.source_post_id,
            "source_platform": dto.source_platform,
            "source_type": "post",
            "tags": list(dto.tags),
            "title": dto.title,
        }
        source_type = "post"
        source_object_id = dto.source_post_id
        parent_source_object_id = None
        author_source_account_id = dto.author_account_id
        content_text = dto.body_text if dto.body_text else dto.title
        internal_url = dto.internal_url
    elif isinstance(dto, CommentDTO):
        structured = {
            "author_ip_location": dto.author_ip_location,
            "author_nickname": dto.author_nickname,
            "author_source_account_id": dto.source_account_id,
            "published_at": dto.published_at,
            "source_object_id": dto.source_comment_id,
            "source_platform": dto.source_platform,
            "source_post_id": dto.source_post_id,
            "source_type": "comment",
            "text": dto.text,
        }
        source_type = "comment"
        source_object_id = dto.source_comment_id
        parent_source_object_id = dto.source_post_id
        author_source_account_id = dto.source_account_id
        content_text = dto.text
        internal_url = None
    elif isinstance(dto, ReplyDTO):
        structured = {
            "author_ip_location": dto.author_ip_location,
            "author_nickname": dto.author_nickname,
            "author_source_account_id": dto.source_account_id,
            "published_at": dto.published_at,
            "source_comment_id": dto.source_comment_id,
            "source_object_id": dto.source_reply_id,
            "source_platform": dto.source_platform,
            "source_post_id": dto.source_post_id,
            "source_type": "reply",
            "text": dto.text,
        }
        source_type = "reply"
        source_object_id = dto.source_reply_id
        parent_source_object_id = dto.source_comment_id
        author_source_account_id = dto.source_account_id
        content_text = dto.text
        internal_url = None
    else:
        raise EvidenceValidationError("snapshot DTO type is not supported")

    structured_json = _canonical_json(structured)
    return SnapshotRecord(
        source_platform=dto.source_platform,
        source_type=source_type,
        source_object_id=source_object_id,
        parent_source_object_id=parent_source_object_id,
        author_source_account_id=author_source_account_id,
        content_text=content_text,
        structured_json=structured_json,
        content_hash=_digest(structured_json),
        fetched_at=_canonical_time(dto.fetched_at),
        internal_url=internal_url,
    )


def _provider_candidates(operation: str, request: dict, response: Any, fetched_at: str):
    if operation == "search_posts":
        if set(request) != {"query", "cursor"}:
            raise EvidenceValidationError("search request fields are invalid")
        if not isinstance(request["query"], str) or not request["query"].strip():
            raise EvidenceValidationError("search query is required")
        if request["cursor"] is not None and not isinstance(request["cursor"], str):
            raise EvidenceValidationError("search cursor is invalid")
        return tuple(normalize_search_page(response, fetched_at).posts)
    if operation == "fetch_post":
        if (
            set(request) != {"post_id", "note_kind"}
            or not isinstance(request["post_id"], str)
            or request["note_kind"] not in {"image", "video"}
        ):
            raise EvidenceValidationError("post request fields are invalid")
        post, account = normalize_post_detail(response, fetched_at)
        if post.source_post_id != request["post_id"]:
            raise EvidenceValidationError("post response does not match its request")
        return post, account
    if operation == "fetch_comments":
        if set(request) != {"post_id", "cursor"}:
            raise EvidenceValidationError("comment request fields are invalid")
        if not isinstance(request["post_id"], str) or not request["post_id"]:
            raise EvidenceValidationError("comment post id is required")
        if request["cursor"] is not None and not isinstance(request["cursor"], str):
            raise EvidenceValidationError("comment cursor is invalid")
        page = normalize_comment_page(response, request["post_id"], fetched_at)
        candidates = list(page.comments)
        for comment in page.comments:
            candidates.extend(comment.replies)
        return tuple(candidates)
    if operation == "fetch_account":
        if set(request) != {"account_id"} or not isinstance(
            request["account_id"], str
        ):
            raise EvidenceValidationError("account request fields are invalid")
        account = normalize_account_lookup(
            response, request["account_id"], fetched_at
        )
        return (account,)
    raise EvidenceValidationError("provider operation is not supported")


def _trusted_provider_candidates(
    con: sqlite3.Connection,
    provider_call_id: str,
    fetched_at: str,
    *,
    run_id: str | None = None,
) -> tuple[Any, ...]:
    provider_call = con.execute(
        "SELECT pc.id,pc.provider,pc.operation,pc.request_hash,pc.response_ref_id,"
        "cache.cache_key,cache.request_json,cache.response_json "
        "FROM provider_calls pc "
        "JOIN study_runs sr ON sr.id=pc.study_run_id "
        "JOIN provider_cache cache ON cache.cache_key=pc.response_ref_id "
        "WHERE pc.id=? AND (? IS NULL OR pc.study_run_id=?) "
        "AND sr.execution_mode IN ('production','integration') "
        "AND pc.provider='tikhub' AND pc.status='succeeded' "
        "AND pc.operation IN ('search_posts','fetch_post','fetch_comments','fetch_account') "
        "AND pc.response_ref_type='provider_cache' "
        "AND cache.provider=pc.provider AND cache.operation=pc.operation "
        "AND julianday(pc.started_at) IS NOT NULL "
        "AND julianday(pc.completed_at) IS NOT NULL "
        "AND julianday(?) IS NOT NULL "
        "AND julianday(pc.started_at)<=julianday(?) "
        "AND julianday(?)<=julianday(pc.completed_at)",
        (
            provider_call_id,
            run_id,
            run_id,
            fetched_at,
            fetched_at,
            fetched_at,
        ),
    ).fetchone()
    if provider_call is None:
        raise UntrustedSourceError("formal source requires a trusted provider call")
    try:
        request = json.loads(provider_call["request_json"])
        if canonical_request_json(request) != provider_call["request_json"]:
            raise EvidenceValidationError("provider request is not canonical")
        if provider_request_hash(request) != provider_call["request_hash"]:
            raise EvidenceValidationError("provider request hash does not match")
        response = json.loads(provider_call["response_json"])
        cache_key = provider_cache_key(
            provider_call["provider"],
            provider_call["operation"],
            request,
            response,
        )
        if (
            cache_key != provider_call["cache_key"]
            or cache_key != provider_call["response_ref_id"]
        ):
            raise EvidenceValidationError("provider cache key does not match content")
        return tuple(
            _provider_candidates(
                provider_call["operation"],
                request,
                response,
                fetched_at,
            )
        )
    except Exception:
        raise UntrustedSourceError(
            "provider cache cannot prove the normalized source"
        ) from None


class EvidenceService:
    """Persist evidence in short SQLite transactions without provider I/O."""

    def __init__(self, db_path: str):
        self.db_path = db_path

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=5000")
        con.execute("PRAGMA foreign_keys=ON")
        return con

    def snapshot_for_post(
        self, run_id: str, post_id: str
    ) -> tuple[str, str]:
        """Restore same-run post context for checkpointed comment pagination."""

        run_id = _required_text(run_id, "run_id")
        post_id = _required_text(post_id, "post_id")
        con = self._connect()
        try:
            row = con.execute(
                "SELECT snapshot.id,snapshot.content_text "
                "FROM study_source_observations observation "
                "JOIN source_snapshots snapshot "
                "ON snapshot.id=observation.source_snapshot_id "
                "WHERE observation.study_run_id=? "
                "AND snapshot.source_platform='rednote' "
                "AND snapshot.source_type='post' "
                "AND snapshot.source_object_id=? "
                "ORDER BY observation.fetched_at DESC,observation.id DESC "
                "LIMIT 1",
                (run_id, post_id),
            ).fetchone()
            if row is None:
                raise EvidenceValidationError(
                    "checkpointed post context is unavailable"
                )
            return row["id"], row["content_text"]
        finally:
            con.close()

    def load_account_identity(
        self,
        account_id: str,
        account_snapshot_id: str,
        account_evidence_id: str,
    ) -> AccountDTO:
        """Restore one already-persisted account identity without provider I/O."""

        account_id = _required_text(account_id, "account_id")
        account_snapshot_id = _required_text(
            account_snapshot_id, "account_snapshot_id"
        )
        account_evidence_id = _required_text(
            account_evidence_id, "account_evidence_id"
        )
        con = self._connect()
        try:
            row = con.execute(
                "SELECT snapshot.structured_json,snapshot.fetched_at "
                "FROM evidence_items evidence "
                "JOIN source_snapshots snapshot "
                "ON snapshot.id=evidence.source_snapshot_id "
                "WHERE evidence.id=? AND snapshot.id=? "
                "AND evidence.evidence_type='account_metadata' "
                "AND evidence.attributed_source_account_id=? "
                "AND snapshot.source_platform='rednote' "
                "AND snapshot.source_type='account' "
                "AND snapshot.source_object_id=? "
                "AND snapshot.author_source_account_id=? "
                "AND evidence.text=snapshot.content_text",
                (
                    account_evidence_id,
                    account_snapshot_id,
                    account_id,
                    account_id,
                    account_id,
                ),
            ).fetchone()
            if row is None:
                raise EvidenceValidationError(
                    "checkpointed account identity is unavailable"
                )
            try:
                structured = json.loads(row["structured_json"])
            except (TypeError, ValueError, json.JSONDecodeError):
                raise EvidenceValidationError(
                    "checkpointed account identity is invalid"
                ) from None
            if (
                type(structured) is not dict
                or structured.get("source_platform") != "rednote"
                or structured.get("source_type") != "account"
                or structured.get("source_account_id") != account_id
            ):
                raise EvidenceValidationError(
                    "checkpointed account identity is invalid"
                )
            return AccountDTO(
                source_platform="rednote",
                source_account_id=account_id,
                nickname=structured.get("nickname"),
                bio_text=structured.get("bio_text"),
                ip_location=structured.get("ip_location"),
                follower_count=structured.get("follower_count"),
                following_count=structured.get("following_count"),
                likes_count=structured.get("likes_count"),
                fetched_at=row["fetched_at"],
            )
        finally:
            con.close()

    def load_candidate_evidence_texts(
        self,
        account_id: str,
        expression_context_refs: dict[str, tuple[str, ...]],
    ) -> dict[str, str]:
        """Restore attributable expressions and their exact saved contexts."""

        account_id = _required_text(account_id, "account_id")
        if (
            not isinstance(expression_context_refs, dict)
            or not expression_context_refs
        ):
            raise EvidenceValidationError(
                "expression_context_refs must be a non-empty object"
            )
        expression_refs = tuple(expression_context_refs)
        context_refs = tuple(
            dict.fromkeys(
                ref
                for refs in expression_context_refs.values()
                for ref in refs
            )
        )
        if any(
            not isinstance(ref, str) or not ref
            for ref in (*expression_refs, *context_refs)
        ):
            raise EvidenceValidationError("candidate evidence refs are invalid")
        con = self._connect()
        try:
            placeholders = ",".join("?" for _ in expression_refs)
            rows = con.execute(
                "SELECT evidence.id,evidence.text,"
                "evidence.attributed_source_account_id,"
                "snapshot.author_source_account_id "
                "FROM evidence_items evidence "
                "JOIN source_snapshots snapshot "
                "ON snapshot.id=evidence.source_snapshot_id "
                f"WHERE evidence.id IN ({placeholders}) "
                "AND evidence.evidence_type='person_expression'",
                expression_refs,
            ).fetchall()
            if len(rows) != len(expression_refs) or any(
                row["attributed_source_account_id"] != account_id
                or row["author_source_account_id"] != account_id
                for row in rows
            ):
                raise EvidenceValidationError(
                    "candidate expressions are unavailable or misattributed"
                )
            texts = {row["id"]: row["text"] for row in rows}
            if context_refs:
                placeholders = ",".join("?" for _ in context_refs)
                contexts = con.execute(
                    "SELECT id,content_text FROM source_snapshots "
                    f"WHERE id IN ({placeholders})",
                    context_refs,
                ).fetchall()
                if len(contexts) != len(context_refs):
                    raise EvidenceValidationError(
                        "candidate expression context is unavailable"
                    )
                texts.update(
                    {row["id"]: row["content_text"] for row in contexts}
                )
            return texts
        finally:
            con.close()

    @staticmethod
    def _id(prefix: str) -> str:
        return f"{prefix}_{uuid.uuid4().hex}"

    def store_snapshot(self, dto: Any, provider_call_id: str) -> str:
        provider_call_id = _required_text(provider_call_id, "provider_call_id")
        record = snapshot_record(dto)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            candidates = _trusted_provider_candidates(
                con, provider_call_id, record.fetched_at
            )
            if dto not in candidates:
                raise UntrustedSourceError(
                    "normalized source is not present in the provider response"
                )
            existing = con.execute(
                "SELECT id FROM source_snapshots WHERE source_platform=? "
                "AND source_type=? AND source_object_id=? AND content_hash=?",
                (
                    record.source_platform,
                    record.source_type,
                    record.source_object_id,
                    record.content_hash,
                ),
            ).fetchone()
            if existing is not None:
                con.commit()
                return existing["id"]

            snapshot_id = self._id("src")
            con.execute(
                "INSERT INTO source_snapshots("
                "id,source_platform,source_type,source_object_id,parent_source_object_id,"
                "author_source_account_id,content_text,structured_json,content_hash,fetched_at,"
                "provider_call_id,internal_url) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    snapshot_id,
                    record.source_platform,
                    record.source_type,
                    record.source_object_id,
                    record.parent_source_object_id,
                    record.author_source_account_id,
                    record.content_text,
                    record.structured_json,
                    record.content_hash,
                    record.fetched_at,
                    provider_call_id,
                    record.internal_url,
                ),
            )
            con.commit()
            return snapshot_id
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def record_observation(
        self,
        run_id: str,
        snapshot_id: str,
        direction_id: str,
        fetched_at: str,
        provider_call_id: str,
    ) -> str:
        run_id = _required_text(run_id, "run_id")
        snapshot_id = _required_text(snapshot_id, "snapshot_id")
        direction_id = _required_text(direction_id, "direction_id")
        fetched_at = _canonical_time(fetched_at)
        provider_call_id = _required_text(provider_call_id, "provider_call_id")
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            if con.execute("SELECT 1 FROM study_runs WHERE id=?", (run_id,)).fetchone() is None:
                raise EvidenceValidationError("study run does not exist")
            snapshot = con.execute(
                "SELECT source_platform,source_type,source_object_id,content_hash "
                "FROM source_snapshots WHERE id=?",
                (snapshot_id,),
            ).fetchone()
            if snapshot is None:
                raise EvidenceValidationError("source snapshot does not exist")
            existing = con.execute(
                "SELECT id,fetched_at,provider_call_id FROM study_source_observations "
                "WHERE study_run_id=? "
                "AND source_snapshot_id=? AND direction_id=?",
                (run_id, snapshot_id, direction_id),
            ).fetchone()
            if existing is not None:
                if (
                    existing["provider_call_id"] != provider_call_id
                    or existing["fetched_at"] != fetched_at
                ):
                    raise ObservationConflict(
                        "observation key refers to a different discovery call"
                    )
            candidates = _trusted_provider_candidates(
                con,
                provider_call_id,
                fetched_at,
                run_id=run_id,
            )
            target_identity = (
                snapshot["source_platform"],
                snapshot["source_type"],
                snapshot["source_object_id"],
                snapshot["content_hash"],
            )
            if not any(
                (
                    candidate_record.source_platform,
                    candidate_record.source_type,
                    candidate_record.source_object_id,
                    candidate_record.content_hash,
                )
                == target_identity
                for candidate_record in (snapshot_record(candidate) for candidate in candidates)
            ):
                raise UntrustedSourceError(
                    "observed snapshot is not present in the provider response"
                )
            if existing is not None:
                con.commit()
                return existing["id"]
            observation_id = self._id("obs")
            con.execute(
                "INSERT INTO study_source_observations("
                "id,study_run_id,source_snapshot_id,direction_id,fetched_at,provider_call_id) "
                "VALUES(?,?,?,?,?,?)",
                (
                    observation_id,
                    run_id,
                    snapshot_id,
                    direction_id,
                    fetched_at,
                    provider_call_id,
                ),
            )
            con.commit()
            return observation_id
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def create_person_expression(
        self,
        account_id: str,
        source_ref: str,
        text: str,
        context_ref: str | None,
    ) -> str:
        return self._create_evidence(
            "person_expression", account_id, source_ref, text, context_ref
        )

    def create_account_metadata(
        self, account_id: str, source_ref: str, now: str
    ) -> str:
        account_id = _required_text(account_id, "account_id")
        source_ref = _required_text(source_ref, "source_ref")
        created_at = _canonical_time(now)
        con = self._connect()
        try:
            source = con.execute(
                "SELECT * FROM source_snapshots WHERE id=?", (source_ref,)
            ).fetchone()
            if source is None:
                raise EvidenceValidationError("source snapshot does not exist")
            if source["source_type"] != "account":
                raise EvidenceValidationError("account metadata requires an account snapshot")
            if source["source_object_id"] != account_id:
                raise AttributionError("account metadata belongs to another account")
            text = source["content_text"] or ""
        finally:
            con.close()
        return self._create_evidence(
            "account_metadata",
            account_id,
            source_ref,
            text,
            None,
            created_at=created_at,
        )

    def _create_evidence(
        self,
        evidence_type: str,
        account_id: str,
        source_ref: str,
        text: str,
        context_ref: str | None,
        *,
        created_at: str | None = None,
    ) -> str:
        account_id = _required_text(account_id, "account_id")
        source_ref = _required_text(source_ref, "source_ref")
        if not isinstance(text, str):
            raise EvidenceValidationError("evidence text must be a string")
        if context_ref is not None:
            context_ref = _required_text(context_ref, "context_ref")

        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            source = con.execute(
                "SELECT * FROM source_snapshots WHERE id=?", (source_ref,)
            ).fetchone()
            if source is None:
                raise EvidenceValidationError("source snapshot does not exist")
            context = None
            if context_ref is not None:
                context = con.execute(
                    "SELECT * FROM source_snapshots WHERE id=?", (context_ref,)
                ).fetchone()
                if context is None:
                    raise EvidenceValidationError("context snapshot does not exist")

            if evidence_type == "person_expression":
                if source["source_type"] not in ("post", "comment", "reply"):
                    raise EvidenceValidationError(
                        "person expression requires a post, comment, or reply"
                    )
                if source["author_source_account_id"] != account_id:
                    raise AttributionError("source expression belongs to another account")
                if source["content_text"] != text or not text.strip():
                    raise EvidenceValidationError(
                        "person expression must exactly match non-empty source text"
                    )
                expected_context_type = {
                    "post": None,
                    "comment": "post",
                    "reply": "comment",
                }[source["source_type"]]
                if expected_context_type is None:
                    if context is not None:
                        raise EvidenceValidationError(
                            "a post expression cannot have a context snapshot"
                        )
                elif (
                    context is None
                    or context["source_platform"] != source["source_platform"]
                    or context["source_type"] != expected_context_type
                    or source["parent_source_object_id"]
                    != context["source_object_id"]
                ):
                    raise EvidenceValidationError(
                        "expression context does not match its source parent"
                    )
            elif evidence_type == "account_metadata":
                if (
                    source["source_type"] != "account"
                    or source["source_object_id"] != account_id
                    or source["content_text"] != text
                ):
                    raise AttributionError("account metadata attribution is invalid")
            else:
                raise EvidenceValidationError("unsupported evidence type")

            digest_payload = _canonical_json(
                {
                    "attributed_source_account_id": account_id,
                    "context_snapshot_id": context_ref,
                    "evidence_type": evidence_type,
                    "source_snapshot_id": source_ref,
                    "text": text,
                }
            )
            content_hash = _digest(digest_payload)
            existing = con.execute(
                "SELECT id FROM evidence_items WHERE evidence_type=? "
                "AND source_snapshot_id=? AND content_hash=?",
                (evidence_type, source_ref, content_hash),
            ).fetchone()
            if existing is not None:
                con.commit()
                return existing["id"]
            evidence_id = self._id("ev")
            con.execute(
                "INSERT INTO evidence_items("
                "id,evidence_type,source_snapshot_id,context_snapshot_id,"
                "attributed_source_account_id,text,content_hash,created_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (
                    evidence_id,
                    evidence_type,
                    source_ref,
                    context_ref,
                    account_id,
                    text,
                    content_hash,
                    source["fetched_at"] if created_at is None else created_at,
                ),
            )
            con.commit()
            return evidence_id
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
