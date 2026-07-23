"""Stable identities and append-only versions for evidence-backed personas."""

from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from .dto import AccountDTO
from .evidence import snapshot_record


class InsufficientEvidence(ValueError):
    """Raised when a real account has no attributable public expression."""


class PersonaValidationError(ValueError):
    """Raised when a persona profile or quality payload is unsafe."""


_SAFE_KEY = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}\Z")
_FORBIDDEN_PROFILE_TERMS = frozenset(
    {
        "answer",
        "audio",
        "current_opinion",
        "emotion",
        "image",
        "ip_location",
        "link",
        "media",
        "model_answer",
        "nickname",
        "ocr",
        "opinion",
        "response",
        "response_label",
        "sentiment",
        "simulated_answer",
        "source_account_id",
        "subtitle",
        "transcript",
        "url",
        "video",
    }
)


def _unsafe_field_name(key: str) -> bool:
    folded = key.casefold()
    return any(term in folded for term in _FORBIDDEN_PROFILE_TERMS)


def _canonical_time(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PersonaValidationError("now must be an ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise PersonaValidationError("now must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise PersonaValidationError("now must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )


def _validate_safe_json(value: Any, path: str = "payload") -> None:
    if value is None or isinstance(value, str):
        return
    if isinstance(value, bool):
        raise PersonaValidationError(f"{path} cannot contain boolean numeric values")
    if isinstance(value, int):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise PersonaValidationError(f"{path} must contain only finite numbers")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_safe_json(item, f"{path}[{index}]")
        return
    if type(value) is dict:
        for key, item in value.items():
            if not isinstance(key, str) or _SAFE_KEY.fullmatch(key) is None:
                raise PersonaValidationError(f"{path} contains an unsafe field name")
            if _unsafe_field_name(key):
                raise PersonaValidationError(f"{path} contains forbidden field {key!r}")
            _validate_safe_json(item, f"{path}.{key}")
        return
    raise PersonaValidationError(f"{path} must contain JSON-compatible values")


def _canonical_json(value: dict[str, Any], path: str) -> str:
    if type(value) is not dict:
        raise PersonaValidationError(f"{path} must be an object")
    _validate_safe_json(value, path)
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise PersonaValidationError(f"{path} must be canonical JSON") from exc


def _digest(value: Any) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class PersonaService:
    """Create stable real personas only from immutable attributable evidence."""

    def __init__(self, db_path: str):
        self.db_path = db_path

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=5000")
        con.execute("PRAGMA foreign_keys=ON")
        return con

    @staticmethod
    def _persona_id() -> str:
        return f"per_{uuid.uuid4().hex}"

    @staticmethod
    def _version_id() -> str:
        return f"perv_{uuid.uuid4().hex}"

    def upsert_real(
        self,
        account: AccountDTO,
        evidence_ids: list[str] | tuple[str, ...],
        quality: dict[str, Any],
        now: str,
    ) -> tuple[str, str]:
        if not isinstance(account, AccountDTO):
            raise PersonaValidationError("account must be an AccountDTO")
        if not isinstance(evidence_ids, (list, tuple)) or not evidence_ids:
            raise InsufficientEvidence("at least one evidence item is required")
        if any(not isinstance(item, str) or not item for item in evidence_ids):
            raise PersonaValidationError("evidence ids must be non-empty strings")
        canonical_evidence_ids = sorted(set(evidence_ids))
        quality_json = _canonical_json(quality, "quality")
        now = _canonical_time(now)
        account_record = snapshot_record(account)

        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            account_snapshot = con.execute(
                "SELECT id FROM source_snapshots WHERE source_platform=? "
                "AND source_type='account' AND source_object_id=? AND content_hash=?",
                (
                    account.source_platform,
                    account.source_account_id,
                    account_record.content_hash,
                ),
            ).fetchone()
            if account_snapshot is None:
                raise InsufficientEvidence("the real account snapshot is not persisted")

            placeholders = ",".join("?" for _ in canonical_evidence_ids)
            evidence_rows = con.execute(
                "SELECT e.*,s.source_platform,s.source_type,s.source_object_id,"
                "s.author_source_account_id,s.content_text AS source_content_text "
                "FROM evidence_items e JOIN source_snapshots s ON s.id=e.source_snapshot_id "
                f"WHERE e.id IN ({placeholders})",
                canonical_evidence_ids,
            ).fetchall()
            if len(evidence_rows) != len(canonical_evidence_ids):
                raise InsufficientEvidence("one or more evidence items do not exist")

            expression_count = 0
            has_current_identity = False
            evidence_hashes = []
            evidence_roles = []
            for row in evidence_rows:
                if (
                    row["attributed_source_account_id"] != account.source_account_id
                    or row["source_platform"] != account.source_platform
                ):
                    raise InsufficientEvidence("evidence belongs to another source account")
                if row["evidence_type"] == "person_expression":
                    if (
                        row["source_type"] not in ("post", "comment", "reply")
                        or row["author_source_account_id"] != account.source_account_id
                        or row["text"] != row["source_content_text"]
                        or not row["text"].strip()
                    ):
                        raise InsufficientEvidence("person expression is not authentic source text")
                    expression_count += 1
                    evidence_roles.append((row["id"], "expression"))
                elif row["evidence_type"] == "account_metadata":
                    if (
                        row["source_type"] != "account"
                        or row["source_object_id"] != account.source_account_id
                        or row["text"] != row["source_content_text"]
                    ):
                        raise InsufficientEvidence("account metadata is not attributable")
                    if row["source_snapshot_id"] == account_snapshot["id"]:
                        has_current_identity = True
                    evidence_roles.append((row["id"], "identity"))
                else:
                    raise InsufficientEvidence("unsupported evidence cannot create a persona")
                evidence_hashes.append((row["id"], row["content_hash"]))

            if expression_count == 0:
                raise InsufficientEvidence(
                    "a real persona requires at least one attributable public expression"
                )
            if not has_current_identity:
                raise InsufficientEvidence(
                    "a real persona requires metadata for the current account snapshot"
                )

            evidence_digest = _digest(sorted(evidence_hashes))
            profile = {
                "evidence_refs": canonical_evidence_ids,
                "experience_signals": [],
                "expression_style": [],
                "interest_signals": [],
                "stable_fields": {
                    "bio_text": account.bio_text,
                    "follower_count": account.follower_count,
                    "following_count": account.following_count,
                    "likes_count": account.likes_count,
                    "source_platform": account.source_platform,
                },
            }
            profile_json = _canonical_json(profile, "profile")

            persona = con.execute(
                "SELECT * FROM personas WHERE source_platform=? AND source_account_id=?",
                (account.source_platform, account.source_account_id),
            ).fetchone()
            if persona is None:
                persona_id = self._persona_id()
                con.execute(
                    "INSERT INTO personas("
                    "id,persona_type,owner_user_id,source_platform,source_account_id,"
                    "source_origin,availability_status,created_at,updated_at) "
                    "VALUES(?,'real',NULL,?,?,'realtime','active',?,?)",
                    (
                        persona_id,
                        account.source_platform,
                        account.source_account_id,
                        now,
                        now,
                    ),
                )
            else:
                if persona["persona_type"] != "real" or persona["owner_user_id"] is not None:
                    raise PersonaValidationError("source identity conflicts with a non-real persona")
                persona_id = persona["id"]

            existing_version = con.execute(
                "SELECT id FROM persona_versions WHERE persona_id=? AND evidence_digest=?",
                (persona_id, evidence_digest),
            ).fetchone()
            if existing_version is not None:
                con.commit()
                return persona_id, existing_version["id"]

            version_no = con.execute(
                "SELECT COALESCE(MAX(version_no),0)+1 FROM persona_versions WHERE persona_id=?",
                (persona_id,),
            ).fetchone()[0]
            version_id = self._version_id()
            con.execute(
                "INSERT INTO persona_versions("
                "id,persona_id,version_no,profile_json,evidence_digest,quality_json,"
                "created_reason,created_at) VALUES(?,?,?,?,?,?,'real_evidence',?)",
                (
                    version_id,
                    persona_id,
                    version_no,
                    profile_json,
                    evidence_digest,
                    quality_json,
                    now,
                ),
            )
            con.executemany(
                "INSERT INTO persona_version_evidence("
                "persona_version_id,evidence_id,evidence_role) VALUES(?,?,?)",
                [(version_id, evidence_id, role) for evidence_id, role in evidence_roles],
            )
            con.execute(
                "UPDATE personas SET updated_at=? WHERE id=?", (now, persona_id)
            )
            con.commit()
            return persona_id, version_id
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
