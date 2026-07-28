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


class PersonaNotFound(LookupError):
    """Raised for assets unavailable to the current owner."""


class PersonaConflict(RuntimeError):
    """Raised when an append-only edit is based on a stale version."""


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

_CUSTOM_PROFILE_FIELDS = frozenset({"name", "description", "facts", "traits"})


def projection_context_from_snapshot(
    *,
    structured_json: Any,
    source_platform: str,
    source_type: str,
    source_account_id: str,
    internal_url: str | None = None,
) -> dict[str, Any]:
    """Build masking context from one snapshot attributed to the same account."""

    if (
        type(source_platform) is not str
        or not source_platform
        or source_type not in {"account", "post", "comment", "reply"}
        or type(source_account_id) is not str
        or not source_account_id
    ):
        return {}
    if isinstance(structured_json, str):
        try:
            structured = json.loads(structured_json)
        except (TypeError, ValueError, json.JSONDecodeError):
            return {}
    else:
        structured = structured_json
    if type(structured) is not dict:
        return {}

    attributed_account_id = (
        structured.get("source_account_id")
        if source_type == "account"
        else structured.get("author_source_account_id")
        or structured.get("source_account_id")
    )
    if (
        type(attributed_account_id) is str
        and attributed_account_id
        and attributed_account_id != source_account_id
    ):
        return {}

    account = {
        "id": source_account_id,
        "source_platform": source_platform,
    }
    for target, sources in (
        ("nickname", ("author_nickname", "nickname")),
        (
            "ip",
            (
                "author_ip_location",
                "ip_location",
                "ip_region",
                "ip",
                "location",
            ),
        ),
    ):
        for source in sources:
            value = structured.get(source)
            if type(value) is str and value.strip():
                account[target] = value.strip()
                break
    if (
        source_type == "account"
        and type(internal_url) is str
        and internal_url.strip()
    ):
        account["internal_url"] = internal_url.strip()
    return {"accounts": [account]}


def load_identity_projection_context(
    con: sqlite3.Connection,
    *,
    persona_version_id: str,
    persona_type: str,
    source_platform: str | None,
    source_account_id: str | None,
) -> dict[str, Any]:
    """Load masking-only identity data from one frozen real Persona version."""

    if persona_type != "real":
        return {}
    if (
        type(persona_version_id) is not str
        or not persona_version_id
        or type(source_platform) is not str
        or not source_platform
        or type(source_account_id) is not str
        or not source_account_id
    ):
        return {}
    identity_rows = con.execute(
        "SELECT snapshot.source_type,snapshot.structured_json,"
        "snapshot.internal_url "
        "FROM persona_version_evidence link "
        "JOIN evidence_items evidence ON evidence.id=link.evidence_id "
        "JOIN source_snapshots snapshot ON snapshot.id=evidence.source_snapshot_id "
        "WHERE link.persona_version_id=? AND snapshot.source_platform=? "
        "AND evidence.attributed_source_account_id=? "
        "AND snapshot.author_source_account_id=? AND ("
        "(link.evidence_role='identity' "
        "AND evidence.evidence_type='account_metadata' "
        "AND snapshot.source_type='account' "
        "AND snapshot.source_object_id=?) OR "
        "(link.evidence_role='expression' "
        "AND evidence.evidence_type='person_expression' "
        "AND snapshot.source_type IN ('post','comment','reply'))"
        ") ORDER BY evidence.id",
        (
            persona_version_id,
            source_platform,
            source_account_id,
            source_account_id,
            source_account_id,
        ),
    ).fetchall()
    accounts = []
    for identity_row in identity_rows:
        context = projection_context_from_snapshot(
            structured_json=identity_row["structured_json"],
            source_platform=source_platform,
            source_type=identity_row["source_type"],
            source_account_id=source_account_id,
            internal_url=identity_row["internal_url"],
        )
        for account in context.get("accounts", []):
            if account not in accounts:
                accounts.append(account)
    return {"accounts": accounts} if accounts else {}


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


def _bounded_text(value: Any, field: str, *, maximum: int) -> str:
    if not isinstance(value, str):
        raise PersonaValidationError(f"{field} must be a string")
    stripped = value.strip()
    if not stripped or len(stripped) > maximum:
        raise PersonaValidationError(f"{field} has an invalid length")
    return stripped


def _bounded_text_list(
    value: Any,
    field: str,
    *,
    maximum_items: int,
    maximum_length: int,
) -> list[str]:
    if not isinstance(value, (list, tuple)) or len(value) > maximum_items:
        raise PersonaValidationError(f"{field} must be a bounded array")
    result: list[str] = []
    seen: set[str] = set()
    for item in value:
        text = _bounded_text(item, field, maximum=maximum_length)
        if text not in seen:
            seen.add(text)
            result.append(text)
    return result


def _custom_profile(
    name: Any,
    description: Any,
    facts: Any,
    traits: Any,
) -> dict[str, Any]:
    profile = {
        "name": _bounded_text(name, "name", maximum=100),
        "description": _bounded_text(description, "description", maximum=2000),
        "facts": _bounded_text_list(
            facts, "facts", maximum_items=50, maximum_length=500
        ),
        "traits": _bounded_text_list(
            traits, "traits", maximum_items=30, maximum_length=64
        ),
    }
    _canonical_json(profile, "profile")
    return profile


def _custom_patch(value: Any) -> dict[str, Any]:
    if type(value) is not dict or not value or set(value) - _CUSTOM_PROFILE_FIELDS:
        raise PersonaValidationError("profile patch contains unsupported fields")
    validated: dict[str, Any] = {}
    if "name" in value:
        validated["name"] = _bounded_text(value["name"], "name", maximum=100)
    if "description" in value:
        validated["description"] = _bounded_text(
            value["description"], "description", maximum=2000
        )
    if "facts" in value:
        validated["facts"] = _bounded_text_list(
            value["facts"], "facts", maximum_items=50, maximum_length=500
        )
    if "traits" in value:
        validated["traits"] = _bounded_text_list(
            value["traits"], "traits", maximum_items=30, maximum_length=64
        )
    return validated


def _structured_traits(data: Any, explicit_entries: tuple[str, ...]) -> list[str]:
    """Accept only labels exactly equal to one complete user-provided entry."""

    if type(data) is not dict or set(data) != {"summary", "traits", "facts"}:
        return []
    candidates = data.get("traits")
    if not isinstance(candidates, list):
        return []
    allowed = {entry.strip() for entry in explicit_entries if entry.strip()}
    accepted: list[str] = []
    for candidate in candidates:
        if not isinstance(candidate, str):
            continue
        trait = candidate.strip()
        if (
            trait
            and len(trait) <= 64
            and trait in allowed
            and trait not in accepted
        ):
            accepted.append(trait)
        if len(accepted) == 30:
            break
    return accepted


def _project_real_profile(value: Any) -> dict[str, Any]:
    """Expose only stable, non-identifying Task 2 fields for real Personas."""

    profile = value if type(value) is dict else {}

    def text_list(field: str, *, evidence_ids: bool = False) -> list[str]:
        raw = profile.get(field)
        if not isinstance(raw, list):
            return []
        result = []
        for item in raw:
            if not isinstance(item, str) or not item.strip():
                continue
            text = item.strip()
            if evidence_ids and not text.startswith("ev_"):
                continue
            if text not in result:
                result.append(text)
        return result

    stable_source = profile.get("stable_fields")
    stable_source = stable_source if type(stable_source) is dict else {}
    stable_fields: dict[str, Any] = {}
    for field in ("follower_count", "following_count", "likes_count"):
        number = stable_source.get(field)
        if type(number) is int and number >= 0:
            stable_fields[field] = number
    if stable_source.get("source_platform") == "rednote":
        stable_fields["source_platform"] = "rednote"
    display_identity = stable_source.get("display_identity")
    if (
        isinstance(display_identity, str)
        and re.fullmatch(r"rednote_[0-9a-f]{12}", display_identity)
    ):
        stable_fields["display_identity"] = display_identity

    return {
        "evidence_refs": text_list("evidence_refs", evidence_ids=True),
        "experience_signals": text_list("experience_signals"),
        "expression_style": text_list("expression_style"),
        "interest_signals": text_list("interest_signals"),
        "stable_fields": stable_fields,
    }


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
        return self._upsert_real(
            account,
            evidence_ids,
            quality,
            now,
            source_origin="realtime",
            con=None,
        )

    def upsert_real_from_evidence(
        self,
        *,
        source_account_id: str,
        display_name: str,
        evidence_ids,
        quality,
        now: str,
        account: AccountDTO | None = None,
    ) -> tuple[str, str]:
        """Create a realtime Persona from attributable expression Evidence.

        Account hydration is optional. When supplied, the historical strict
        account-snapshot path remains authoritative.
        """

        if account is not None:
            if (
                not isinstance(account, AccountDTO)
                or account.source_account_id != source_account_id
            ):
                raise PersonaValidationError(
                    "account does not match source_account_id"
                )
            return self.upsert_real(account, evidence_ids, quality, now)
        source_account_id = _bounded_text(
            source_account_id, "source_account_id", maximum=256
        )
        _bounded_text(display_name, "display_name", maximum=256)
        if not isinstance(evidence_ids, (list, tuple)) or not evidence_ids:
            raise InsufficientEvidence(
                "at least one person expression is required"
            )
        if any(not isinstance(item, str) or not item for item in evidence_ids):
            raise PersonaValidationError(
                "evidence ids must be non-empty strings"
            )
        canonical_evidence_ids = sorted(set(evidence_ids))
        quality_json = _canonical_json(quality, "quality")
        now = _canonical_time(now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            placeholders = ",".join("?" for _ in canonical_evidence_ids)
            evidence_rows = con.execute(
                "SELECT e.*,s.source_platform,s.source_type,"
                "s.author_source_account_id,"
                "s.content_text AS source_content_text "
                "FROM evidence_items e JOIN source_snapshots s "
                "ON s.id=e.source_snapshot_id "
                f"WHERE e.id IN ({placeholders})",
                canonical_evidence_ids,
            ).fetchall()
            if len(evidence_rows) != len(canonical_evidence_ids):
                raise InsufficientEvidence(
                    "one or more evidence items do not exist"
                )
            evidence_hashes = []
            evidence_roles = []
            for row in evidence_rows:
                if (
                    row["evidence_type"] != "person_expression"
                    or row["attributed_source_account_id"]
                    != source_account_id
                    or row["source_platform"] != "rednote"
                    or row["source_type"] not in ("post", "comment", "reply")
                    or row["author_source_account_id"]
                    != source_account_id
                    or row["text"] != row["source_content_text"]
                    or not row["text"].strip()
                ):
                    raise InsufficientEvidence(
                        "evidence is not an attributable REDnote expression"
                    )
                evidence_hashes.append((row["id"], row["content_hash"]))
                evidence_roles.append((row["id"], "expression"))

            evidence_digest = _digest(sorted(evidence_hashes))
            masked_identity = hashlib.sha256(
                f"rednote:{source_account_id}".encode("utf-8")
            ).hexdigest()[:12]
            profile = {
                "evidence_refs": canonical_evidence_ids,
                "experience_signals": [],
                "expression_style": [],
                "interest_signals": [],
                "stable_fields": {
                    "display_identity": f"rednote_{masked_identity}",
                    "source_platform": "rednote",
                },
            }
            profile_json = _canonical_json(profile, "profile")

            persona = con.execute(
                "SELECT * FROM personas WHERE source_platform='rednote' "
                "AND source_account_id=?",
                (source_account_id,),
            ).fetchone()
            if persona is None:
                persona_id = self._persona_id()
                con.execute(
                    "INSERT INTO personas("
                    "id,persona_type,owner_user_id,source_platform,"
                    "source_account_id,source_origin,availability_status,"
                    "created_at,updated_at"
                    ") VALUES(?,'real',NULL,'rednote',?,'realtime',"
                    "'active',?,?)",
                    (persona_id, source_account_id, now, now),
                )
            else:
                if (
                    persona["persona_type"] != "real"
                    or persona["owner_user_id"] is not None
                ):
                    raise PersonaValidationError(
                        "source identity conflicts with a non-real persona"
                    )
                persona_id = persona["id"]
                if (
                    persona["source_origin"] != "realtime"
                    or persona["availability_status"] != "active"
                ):
                    con.execute(
                        "UPDATE personas SET source_origin='realtime',"
                        "availability_status='active',updated_at=? WHERE id=?",
                        (now, persona_id),
                    )

            existing = con.execute(
                "SELECT id FROM persona_versions WHERE persona_id=? "
                "AND evidence_digest=?",
                (persona_id, evidence_digest),
            ).fetchone()
            if existing is not None:
                con.commit()
                return persona_id, existing["id"]
            version_no = con.execute(
                "SELECT COALESCE(MAX(version_no),0)+1 "
                "FROM persona_versions WHERE persona_id=?",
                (persona_id,),
            ).fetchone()[0]
            version_id = self._version_id()
            con.execute(
                "INSERT INTO persona_versions("
                "id,persona_id,version_no,profile_json,evidence_digest,"
                "quality_json,created_reason,created_at"
                ") VALUES(?,?,?,?,?,?,'real_evidence',?)",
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
                "persona_version_id,evidence_id,evidence_role"
                ") VALUES(?,?,?)",
                [
                    (version_id, evidence_id, role)
                    for evidence_id, role in evidence_roles
                ],
            )
            con.execute(
                "UPDATE personas SET updated_at=? WHERE id=?",
                (now, persona_id),
            )
            con.commit()
            return persona_id, version_id
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def upsert_real_in_transaction(
        self,
        con: sqlite3.Connection,
        account: AccountDTO,
        evidence_ids: list[str] | tuple[str, ...],
        quality: dict[str, Any],
        now: str,
        *,
        source_origin: str,
    ) -> tuple[str, str]:
        """Run the formal real-Persona invariant path in the caller transaction."""

        if not isinstance(con, sqlite3.Connection) or not con.in_transaction:
            raise PersonaValidationError("an active SQLite transaction is required")
        return self._upsert_real(
            account,
            evidence_ids,
            quality,
            now,
            source_origin=source_origin,
            con=con,
        )

    def _upsert_real(
        self,
        account: AccountDTO,
        evidence_ids: list[str] | tuple[str, ...],
        quality: dict[str, Any],
        now: str,
        *,
        source_origin: str,
        con: sqlite3.Connection | None,
    ) -> tuple[str, str]:
        if source_origin not in {"realtime", "historical_import"}:
            raise PersonaValidationError("real persona source origin is invalid")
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

        owns_connection = con is None
        if con is None:
            con = self._connect()
        try:
            if owns_connection:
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
                    "VALUES(?,'real',NULL,?,?,?,'active',?,?)",
                    (
                        persona_id,
                        account.source_platform,
                        account.source_account_id,
                        source_origin,
                        now,
                        now,
                    ),
                )
            else:
                if persona["persona_type"] != "real" or persona["owner_user_id"] is not None:
                    raise PersonaValidationError("source identity conflicts with a non-real persona")
                persona_id = persona["id"]
                if source_origin == "realtime" and (
                    persona["source_origin"] != "realtime"
                    or persona["availability_status"] != "active"
                ):
                    con.execute(
                        "UPDATE personas SET source_origin='realtime',"
                        "availability_status='active',updated_at=? WHERE id=?",
                        (now, persona_id),
                    )

            existing_version = con.execute(
                "SELECT id FROM persona_versions WHERE persona_id=? AND evidence_digest=?",
                (persona_id, evidence_digest),
            ).fetchone()
            if existing_version is not None:
                if owns_connection:
                    con.commit()
                return persona_id, existing_version["id"]

            version_no = con.execute(
                "SELECT COALESCE(MAX(version_no),0)+1 FROM persona_versions WHERE persona_id=?",
                (persona_id,),
            ).fetchone()[0]
            version_id = self._version_id()
            created_reason = (
                "historical_import" if source_origin == "historical_import" else "real_evidence"
            )
            con.execute(
                "INSERT INTO persona_versions("
                "id,persona_id,version_no,profile_json,evidence_digest,quality_json,"
                "created_reason,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (
                    version_id,
                    persona_id,
                    version_no,
                    profile_json,
                    evidence_digest,
                    quality_json,
                    created_reason,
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
            if owns_connection:
                con.commit()
            return persona_id, version_id
        except Exception:
            if owns_connection:
                con.rollback()
            raise
        finally:
            if owns_connection:
                con.close()

    def favorite_real(
        self, owner_user_id: int, persona_id: str, now: str
    ) -> tuple[dict[str, Any], bool]:
        now = _canonical_time(now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            persona = con.execute(
                "SELECT id FROM personas WHERE id=? AND persona_type='real' "
                "AND owner_user_id IS NULL AND source_origin IN ('realtime','historical_import') "
                "AND availability_status='active'",
                (persona_id,),
            ).fetchone()
            if persona is None:
                raise PersonaNotFound("persona not found")
            existing_membership = con.execute(
                "SELECT archived_at FROM persona_library_memberships "
                "WHERE owner_user_id=? AND persona_id=?",
                (owner_user_id, persona_id),
            ).fetchone()
            con.execute(
                "INSERT INTO persona_library_memberships(owner_user_id,persona_id,created_at,updated_at) "
                "VALUES(?,?,?,?) ON CONFLICT(owner_user_id,persona_id) DO UPDATE SET "
                "archived_at=NULL,updated_at=CASE "
                "WHEN persona_library_memberships.archived_at IS NOT NULL "
                "THEN excluded.updated_at ELSE persona_library_memberships.updated_at END",
                (owner_user_id, persona_id, now, now),
            )
            created = existing_membership is None
            row = self._library_row(con, owner_user_id, persona_id)
            con.commit()
            return row, created
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def update_membership(
        self,
        owner_user_id: int,
        persona_id: str,
        tags: list[str] | tuple[str, ...],
        note: str,
        group: str,
        now: str,
    ) -> dict[str, Any]:
        tags = _bounded_text_list(
            tags, "tags", maximum_items=20, maximum_length=64
        )
        if not isinstance(note, str) or len(note) > 1000:
            raise PersonaValidationError("note has an invalid length")
        if not isinstance(group, str) or len(group) > 128:
            raise PersonaValidationError("group has an invalid length")
        now = _canonical_time(now)
        tags_json = json.dumps(tags, ensure_ascii=False, separators=(",", ":"))
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            cursor = con.execute(
                "UPDATE persona_library_memberships SET private_tags_json=?,"
                "private_note=?,private_group=?,updated_at=? "
                "WHERE owner_user_id=? AND persona_id=? AND archived_at IS NULL AND EXISTS("
                "SELECT 1 FROM personas p WHERE p.id=persona_id AND p.persona_type='real')",
                (tags_json, note, group, now, owner_user_id, persona_id),
            )
            if cursor.rowcount != 1:
                raise PersonaNotFound("membership not found")
            row = self._library_row(con, owner_user_id, persona_id)
            con.commit()
            return row
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def remove_favorite(self, owner_user_id: int, persona_id: str) -> None:
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            cursor = con.execute(
                "DELETE FROM persona_library_memberships WHERE owner_user_id=? "
                "AND persona_id=? AND archived_at IS NULL AND EXISTS(SELECT 1 FROM personas p "
                "WHERE p.id=persona_id AND p.persona_type='real')",
                (owner_user_id, persona_id),
            )
            if cursor.rowcount != 1:
                raise PersonaNotFound("membership not found")
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def structure_custom(
        self,
        owner_user_id: int,
        name: str,
        description: str,
        provided_facts: list[str] | tuple[str, ...],
        now: str,
        *,
        structurer=None,
    ) -> dict[str, Any]:
        """Persist a safe draft; optional local output can only select explicit traits."""

        name = _bounded_text(name, "name", maximum=100)
        description = _bounded_text(description, "description", maximum=2000)
        facts = _bounded_text_list(
            provided_facts, "provided_facts", maximum_items=50, maximum_length=500
        )
        now = _canonical_time(now)
        draft_id = f"cpd_{uuid.uuid4().hex}"
        explicit_entries = (name, description, *facts)
        traits: list[str] = []
        if structurer is not None:
            try:
                structured = structurer.structure(
                    {
                        "name": name,
                        "description": description,
                        "provided_facts": list(facts),
                    }
                )
                traits = _structured_traits(structured, explicit_entries)
            except Exception:
                traits = []

        profile = _custom_profile(name, description, facts, traits)
        facts_json = json.dumps(
            facts, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        )
        profile_json = _canonical_json(profile, "profile")
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            con.execute(
                "INSERT INTO custom_persona_drafts(id,owner_user_id,source_prompt,"
                "provided_facts_json,structured_profile_json,status,created_at,updated_at) "
                "VALUES(?,?,?,?,?,'draft',?,?)",
                (
                    draft_id,
                    owner_user_id,
                    description,
                    facts_json,
                    profile_json,
                    now,
                    now,
                ),
            )
            con.commit()
            return {
                "id": draft_id,
                "status": "draft",
                "name": name,
                "description": description,
                "provided_facts": facts,
                "profile": profile,
                "created_at": now,
                "updated_at": now,
            }
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def confirm_custom(
        self, owner_user_id: int, draft_id: str, now: str
    ) -> tuple[dict[str, Any], bool]:
        now = _canonical_time(now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            draft = con.execute(
                "SELECT * FROM custom_persona_drafts WHERE id=? AND owner_user_id=?",
                (draft_id, owner_user_id),
            ).fetchone()
            if draft is None:
                raise PersonaNotFound("draft not found")
            if draft["status"] == "confirmed":
                row = self._library_row(
                    con, owner_user_id, draft["confirmed_persona_id"]
                )
                con.commit()
                return row, False
            if draft["status"] != "draft":
                raise PersonaConflict("draft cannot be confirmed")

            profile = json.loads(draft["structured_profile_json"])
            profile = _custom_profile(
                profile.get("name"),
                profile.get("description"),
                profile.get("facts"),
                profile.get("traits"),
            )
            persona_id = self._persona_id()
            version_id = self._version_id()
            profile_json = _canonical_json(profile, "profile")
            con.execute(
                "INSERT INTO personas(id,persona_type,owner_user_id,source_platform,"
                "source_account_id,source_origin,availability_status,created_at,updated_at) "
                "VALUES(?,'custom',?,NULL,NULL,'custom','active',?,?)",
                (persona_id, owner_user_id, now, now),
            )
            con.execute(
                "INSERT INTO persona_versions(id,persona_id,version_no,profile_json,"
                "evidence_digest,quality_json,created_reason,created_at) "
                "VALUES(?,?,1,?,?,'{}','user_confirmed',?)",
                (
                    version_id,
                    persona_id,
                    profile_json,
                    _digest({"custom_profile": profile, "version_no": 1}),
                    now,
                ),
            )
            con.execute(
                "UPDATE custom_persona_drafts SET status='confirmed',"
                "confirmed_persona_id=?,updated_at=? WHERE id=?",
                (persona_id, now, draft_id),
            )
            row = self._library_row(con, owner_user_id, persona_id)
            con.commit()
            return row, True
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def update_custom(
        self,
        owner_user_id: int,
        persona_id: str,
        base_version_id: str,
        profile_patch: dict[str, Any],
        now: str,
    ) -> dict[str, Any]:
        patch = _custom_patch(profile_patch)
        now = _canonical_time(now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            persona = con.execute(
                "SELECT * FROM personas WHERE id=? AND owner_user_id=? "
                "AND persona_type='custom' AND source_origin='custom' "
                "AND availability_status='active'",
                (persona_id, owner_user_id),
            ).fetchone()
            if persona is None:
                raise PersonaNotFound("persona not found")
            latest = con.execute(
                "SELECT * FROM persona_versions WHERE persona_id=? "
                "ORDER BY version_no DESC LIMIT 1",
                (persona_id,),
            ).fetchone()
            if latest is None or latest["id"] != base_version_id:
                raise PersonaConflict("persona version conflict")
            current = json.loads(latest["profile_json"])
            merged = dict(current)
            merged.update(patch)
            profile = _custom_profile(
                merged.get("name"),
                merged.get("description"),
                merged.get("facts"),
                merged.get("traits"),
            )
            version_no = latest["version_no"] + 1
            version_id = self._version_id()
            con.execute(
                "INSERT INTO persona_versions(id,persona_id,version_no,profile_json,"
                "evidence_digest,quality_json,created_reason,created_at) "
                "VALUES(?,?,?,?,?,'{}','user_edit',?)",
                (
                    version_id,
                    persona_id,
                    version_no,
                    _canonical_json(profile, "profile"),
                    _digest({"custom_profile": profile, "version_no": version_no}),
                    now,
                ),
            )
            con.execute("UPDATE personas SET updated_at=? WHERE id=?", (now, persona_id))
            row = self._library_row(con, owner_user_id, persona_id)
            con.commit()
            return row
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def delete_custom(self, owner_user_id: int, persona_id: str, now: str) -> None:
        now = _canonical_time(now)
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            cursor = con.execute(
                "UPDATE personas SET availability_status='withdrawn',updated_at=? "
                "WHERE id=? AND owner_user_id=? AND persona_type='custom' "
                "AND source_origin='custom' AND availability_status='active'",
                (now, persona_id, owner_user_id),
            )
            if cursor.rowcount != 1:
                raise PersonaNotFound("persona not found")
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def library(self, owner_user_id: int) -> list[dict[str, Any]]:
        con = self._connect()
        try:
            rows = con.execute(
                "WITH latest AS ("
                "SELECT pv.* FROM persona_versions pv WHERE pv.version_no=("
                "SELECT MAX(newer.version_no) FROM persona_versions newer "
                "WHERE newer.persona_id=pv.persona_id)) "
                "SELECT p.*,latest.id AS latest_version_id,latest.version_no,"
                "latest.profile_json,m.private_tags_json,m.private_note,m.private_group "
                "FROM personas p JOIN latest ON latest.persona_id=p.id "
                "LEFT JOIN persona_library_memberships m ON m.persona_id=p.id "
                "AND m.owner_user_id=? AND m.archived_at IS NULL WHERE "
                "(p.persona_type='real' AND p.availability_status='active' "
                "AND m.owner_user_id IS NOT NULL) OR "
                "(p.persona_type='custom' AND p.owner_user_id=? "
                "AND p.availability_status='active') "
                "ORDER BY p.updated_at DESC,p.id",
                (owner_user_id, owner_user_id),
            ).fetchall()
            return [
                self._project_library_row(
                    row,
                    self._identity_projection_context(con, row),
                )
                for row in rows
            ]
        finally:
            con.close()

    def _library_row(
        self, con: sqlite3.Connection, owner_user_id: int, persona_id: str
    ) -> dict[str, Any]:
        row = con.execute(
            "SELECT p.*,pv.id AS latest_version_id,pv.version_no,pv.profile_json,"
            "m.private_tags_json,m.private_note,m.private_group FROM personas p "
            "JOIN persona_versions pv ON pv.persona_id=p.id AND pv.version_no=("
            "SELECT MAX(newer.version_no) FROM persona_versions newer "
            "WHERE newer.persona_id=p.id) "
            "LEFT JOIN persona_library_memberships m ON m.persona_id=p.id "
            "AND m.owner_user_id=? AND m.archived_at IS NULL WHERE p.id=? AND ("
            "(p.persona_type='real' AND p.availability_status='active' "
            "AND m.owner_user_id IS NOT NULL) OR "
            "(p.persona_type='custom' AND p.owner_user_id=?))",
            (owner_user_id, persona_id, owner_user_id),
        ).fetchone()
        if row is None:
            raise PersonaNotFound("persona not found")
        return self._project_library_row(
            row,
            self._identity_projection_context(con, row),
        )

    @staticmethod
    def _identity_projection_context(
        con: sqlite3.Connection, row: sqlite3.Row
    ) -> dict[str, Any]:
        return load_identity_projection_context(
            con,
            persona_version_id=row["latest_version_id"],
            persona_type=row["persona_type"],
            source_platform=row["source_platform"],
            source_account_id=row["source_account_id"],
        )

    @staticmethod
    def _project_library_row(
        row: sqlite3.Row, projection_context: dict[str, Any]
    ) -> dict[str, Any]:
        membership = None
        if row["persona_type"] == "real":
            membership = {
                "tags": json.loads(row["private_tags_json"]),
                "note": row["private_note"],
                "group": row["private_group"],
            }
        raw_profile = json.loads(row["profile_json"])
        profile = raw_profile
        if row["persona_type"] == "real":
            profile = _project_real_profile(profile)
        projected = {
            "persona_id": row["id"],
            "persona_type": row["persona_type"],
            "source_origin": row["source_origin"],
            "availability_status": row["availability_status"],
            "latest_version_id": row["latest_version_id"],
            "version_no": row["version_no"],
            "profile": profile,
            "membership": membership,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        if projection_context:
            projected["_projection_context"] = projection_context
        return projected
