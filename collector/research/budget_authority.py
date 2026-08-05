"""Cross-process owner for the live TikHub budget authority event chain.

The SQLite database is the durable fact store while the adjacent anchor file is
the externally durable commit head.  Every public operation takes the same
process lock, reads a fresh database/anchor head, and refuses ambiguous repair.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import sqlite3
import uuid
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .budget_schema import _validate_authority_schema, initialize_budget_authority


_AUTHORITY_SCHEMA_VERSION = 1
_ANCHOR_FORMAT_VERSION = 1
PREFLIGHT_BILLING_FINALITY_COVERAGE = (
    "certified_maximum_through_billing_terminal"
)
PREFLIGHT_STARTUP_HORIZON_POLICY = "study_creation_startup:v1"
PREFLIGHT_STARTUP_HORIZON_SECONDS = 600
PREFLIGHT_REQUIRED_OPERATIONS = (
    "fetch_comments",
    "fetch_post",
    "search_posts",
)
_ANCHOR_KEYS = frozenset(
    {
        "anchor_format_version",
        "authority_schema_version",
        "database_instance_id",
        "live_budget_scope_id",
        "canonical_path_digest",
        "authority_manifest_digest",
        "event_sequence",
        "event_digest",
        "last_batch_id",
        "last_batch_digest",
    }
)
_PROJECTION_EVENT_TYPES = frozenset(
    {
        "budget_integrity_failed",
        "budget_reconciled",
        "budget_reserved",
        "dispatch_blocked",
        "dispatch_granted",
        "reconciliation_opened",
        "reconciliation_required",
        "run_activated",
        "run_activation_aborted",
        "run_budget_drained",
        "run_fenced",
        "run_released",
        "run_reopened",
        "scope_permanently_closed",
        "settlement_decided",
    }
)


class BudgetAuthorityError(RuntimeError):
    """Base class for authority operation failures."""


class BudgetAuthorityIntegrityError(BudgetAuthorityError):
    """The persisted authority identity or event history is not trustworthy."""


class BudgetAuthorityConflictError(BudgetAuthorityError):
    """A stable operation identity was replayed with different content."""


class ActiveRunConflict(BudgetAuthorityConflictError):
    """Another creation request already owns the only live Run slot."""


class ActivationExpired(BudgetAuthorityConflictError):
    """The immutable activation/preflight validity window has elapsed."""


class ActivationNotFound(BudgetAuthorityConflictError):
    """The creation request has no authority activation to abort."""


@dataclass(frozen=True)
class AuthorityOperation:
    kind: str
    identity: str


@dataclass(frozen=True)
class AuthorityEventDraft:
    event_id: str
    event_type: str
    payload: Mapping[str, object]


@dataclass(frozen=True)
class _AuthorityIdentity:
    database_path: Path
    database_instance_id: str
    scope_id: str
    canonical_path_digest: str
    manifest_digest: str
    genesis_digest: str
    manifest: dict[str, object]


@dataclass(frozen=True)
class _BatchTail:
    batch_id: str
    batch_digest: str
    pre_sequence: int
    pre_digest: str
    final_sequence: int
    final_digest: str


@dataclass(frozen=True)
class _ChainState:
    event_sequence: int
    event_digest: str
    batches: tuple[_BatchTail, ...]


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _canonical_digest(domain: str, value: Any) -> str:
    payload = domain.strip().encode("utf-8") + b"\0"
    payload += _canonical_json(value).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _canonical_path(path: Path) -> str:
    return str(path.resolve())


def _canonical_path_digest(path: Path) -> str:
    return hashlib.sha256(
        os.path.normcase(_canonical_path(path)).encode("utf-8")
    ).hexdigest()


def _require_text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise BudgetAuthorityError(f"{field} must be a non-empty string")
    return value


def _utc_datetime(value: object, field: str) -> datetime:
    text = _require_text(value, field)
    normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise BudgetAuthorityError(f"{field} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise BudgetAuthorityError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc)


def _canonical_utc_timestamp(value: object, field: str) -> str:
    return (
        _utc_datetime(value, field)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def _plain_digest(value: object) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _text_digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _identity_from_manifest(manifest: Mapping[str, object]) -> _AuthorityIdentity:
    expected_keys = {
        "database_instance_id",
        "live_budget_scope_id",
        "canonical_database_path",
        "hard_tikhub_cost_microusd",
        "currency",
        "provider_spend_guard_mode",
    }
    if set(manifest) != expected_keys:
        raise BudgetAuthorityIntegrityError("budget authority manifest keys mismatch")

    database_instance_id = _require_text(
        manifest["database_instance_id"], "database_instance_id"
    )
    scope_id = _require_text(manifest["live_budget_scope_id"], "live_budget_scope_id")
    raw_path = _require_text(
        manifest["canonical_database_path"], "canonical_database_path"
    )
    database_path = Path(raw_path).resolve()
    canonical_database_path = _canonical_path(database_path)
    normalized_manifest = {
        "database_instance_id": database_instance_id,
        "live_budget_scope_id": scope_id,
        "canonical_database_path": canonical_database_path,
        "hard_tikhub_cost_microusd": manifest["hard_tikhub_cost_microusd"],
        "currency": manifest["currency"],
        "provider_spend_guard_mode": manifest["provider_spend_guard_mode"],
    }
    manifest_core = {
        "canonical_database_path": canonical_database_path,
        "currency": normalized_manifest["currency"],
        "database_instance_id": database_instance_id,
        "hard_tikhub_cost_microusd": normalized_manifest[
            "hard_tikhub_cost_microusd"
        ],
        "live_budget_scope_id": scope_id,
        "provider_spend_guard_mode": normalized_manifest[
            "provider_spend_guard_mode"
        ],
    }
    path_digest = _canonical_path_digest(database_path)
    manifest_digest = _canonical_digest(
        "budget_authority_manifest:v1", manifest_core
    )
    genesis_digest = _canonical_digest(
        "budget_authority_event_chain_genesis:v1",
        {
            "authority_manifest_digest": manifest_digest,
            "authority_schema_version": _AUTHORITY_SCHEMA_VERSION,
            "canonical_path_digest": path_digest,
            "database_instance_id": database_instance_id,
            "scope_id": scope_id,
        },
    )
    return _AuthorityIdentity(
        database_path=database_path,
        database_instance_id=database_instance_id,
        scope_id=scope_id,
        canonical_path_digest=path_digest,
        manifest_digest=manifest_digest,
        genesis_digest=genesis_digest,
        manifest=normalized_manifest,
    )


def _genesis_anchor(identity: _AuthorityIdentity) -> dict[str, object]:
    return {
        "anchor_format_version": _ANCHOR_FORMAT_VERSION,
        "authority_schema_version": _AUTHORITY_SCHEMA_VERSION,
        "database_instance_id": identity.database_instance_id,
        "live_budget_scope_id": identity.scope_id,
        "canonical_path_digest": identity.canonical_path_digest,
        "authority_manifest_digest": identity.manifest_digest,
        "event_sequence": 0,
        "event_digest": identity.genesis_digest,
        "last_batch_id": None,
        "last_batch_digest": None,
    }


if os.name == "nt":
    from ctypes import wintypes

    class _Overlapped(ctypes.Structure):
        _fields_ = (
            ("Internal", ctypes.c_size_t),
            ("InternalHigh", ctypes.c_size_t),
            ("Offset", wintypes.DWORD),
            ("OffsetHigh", wintypes.DWORD),
            ("hEvent", wintypes.HANDLE),
        )


class _AuthorityFileLock(AbstractContextManager["_AuthorityFileLock"]):
    """Exclusive cross-process lock on the fixed authority lock file."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._file: Any | None = None
        self._overlapped: Any | None = None

    def __enter__(self) -> "_AuthorityFileLock":
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._file = self._path.open("a+b")
        try:
            if os.name == "nt":
                import msvcrt

                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.LockFileEx.argtypes = (
                    wintypes.HANDLE,
                    wintypes.DWORD,
                    wintypes.DWORD,
                    wintypes.DWORD,
                    wintypes.DWORD,
                    ctypes.POINTER(_Overlapped),
                )
                kernel32.LockFileEx.restype = wintypes.BOOL
                self._overlapped = _Overlapped()
                handle = wintypes.HANDLE(msvcrt.get_osfhandle(self._file.fileno()))
                if not kernel32.LockFileEx(
                    handle,
                    0x00000002,
                    0,
                    0xFFFFFFFF,
                    0xFFFFFFFF,
                    ctypes.byref(self._overlapped),
                ):
                    raise ctypes.WinError(ctypes.get_last_error())
            else:  # pragma: no cover - Windows is the production host
                import fcntl

                fcntl.flock(self._file.fileno(), fcntl.LOCK_EX)
        except BaseException:
            self._file.close()
            self._file = None
            raise
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        assert self._file is not None
        try:
            if os.name == "nt":
                import msvcrt

                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.UnlockFileEx.argtypes = (
                    wintypes.HANDLE,
                    wintypes.DWORD,
                    wintypes.DWORD,
                    wintypes.DWORD,
                    ctypes.POINTER(_Overlapped),
                )
                kernel32.UnlockFileEx.restype = wintypes.BOOL
                handle = wintypes.HANDLE(msvcrt.get_osfhandle(self._file.fileno()))
                if not kernel32.UnlockFileEx(
                    handle,
                    0,
                    0xFFFFFFFF,
                    0xFFFFFFFF,
                    ctypes.byref(self._overlapped),
                ):
                    raise ctypes.WinError(ctypes.get_last_error())
            else:  # pragma: no cover - Windows is the production host
                import fcntl

                fcntl.flock(self._file.fileno(), fcntl.LOCK_UN)
        finally:
            self._file.close()
            self._file = None


def creation_saga_lock(run_database_path: str | Path) -> _AuthorityFileLock:
    """Serialize promotion and pre-promotion abort across processes."""

    path = Path(run_database_path).resolve()
    return _AuthorityFileLock(path.with_name("study-creation-saga.lock"))


def _durable_replace(path: Path, payload: bytes) -> None:
    temp_path = path.with_name(
        f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    )
    try:
        with temp_path.open("xb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
            if os.name == "nt":
                import msvcrt

                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.FlushFileBuffers.argtypes = (wintypes.HANDLE,)
                kernel32.FlushFileBuffers.restype = wintypes.BOOL
                handle = wintypes.HANDLE(msvcrt.get_osfhandle(stream.fileno()))
                if not kernel32.FlushFileBuffers(handle):
                    raise ctypes.WinError(ctypes.get_last_error())

        if os.name == "nt":
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.MoveFileExW.argtypes = (
                wintypes.LPCWSTR,
                wintypes.LPCWSTR,
                wintypes.DWORD,
            )
            kernel32.MoveFileExW.restype = wintypes.BOOL
            if not kernel32.MoveFileExW(str(temp_path), str(path), 0x9):
                raise ctypes.WinError(ctypes.get_last_error())
        else:  # pragma: no cover - Windows is the production host
            os.replace(temp_path, path)
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def _write_anchor(path: Path, anchor: Mapping[str, object]) -> None:
    _durable_replace(path, _canonical_json(anchor).encode("utf-8"))


def _read_anchor(path: Path, identity: _AuthorityIdentity) -> dict[str, object]:
    try:
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise BudgetAuthorityIntegrityError("budget authority anchor is invalid") from exc
    if not isinstance(value, dict) or set(value) != _ANCHOR_KEYS:
        raise BudgetAuthorityIntegrityError("budget authority anchor shape mismatch")
    if raw != _canonical_json(value).encode("utf-8"):
        raise BudgetAuthorityIntegrityError("budget authority anchor is not canonical")
    expected_identity = {
        "anchor_format_version": _ANCHOR_FORMAT_VERSION,
        "authority_schema_version": _AUTHORITY_SCHEMA_VERSION,
        "database_instance_id": identity.database_instance_id,
        "live_budget_scope_id": identity.scope_id,
        "canonical_path_digest": identity.canonical_path_digest,
        "authority_manifest_digest": identity.manifest_digest,
    }
    if any(value.get(key) != expected for key, expected in expected_identity.items()):
        raise BudgetAuthorityIntegrityError("budget authority anchor identity mismatch")
    sequence = value.get("event_sequence")
    digest = value.get("event_digest")
    if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 0:
        raise BudgetAuthorityIntegrityError("budget authority anchor sequence mismatch")
    if not isinstance(digest, str) or len(digest) != 64:
        raise BudgetAuthorityIntegrityError("budget authority anchor digest mismatch")
    if sequence == 0:
        if (
            digest != identity.genesis_digest
            or value.get("last_batch_id") is not None
            or value.get("last_batch_digest") is not None
        ):
            raise BudgetAuthorityIntegrityError("budget authority genesis anchor mismatch")
    elif not all(
        isinstance(value.get(key), str) and len(str(value[key])) == 64
        for key in ("event_digest", "last_batch_id", "last_batch_digest")
    ):
        raise BudgetAuthorityIntegrityError("budget authority batch anchor mismatch")
    return value


def _connect(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path, timeout=5)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=5000")
    con.execute("PRAGMA synchronous=FULL")
    return con


def _connect_readonly(path: Path) -> sqlite3.Connection:
    try:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error as exc:
        raise BudgetAuthorityIntegrityError(
            "registered Run database is not readable"
        ) from exc
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only=ON")
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=5000")
    return con


def _creation_intent_core(row: Mapping[str, object]) -> dict[str, object]:
    return {
        "user_id": row["user_id"],
        "draft_id": row["draft_id"],
        "idempotency_key": row["idempotency_key"],
        "execution_mode": row["execution_mode"],
        "query_text": row["query_text"],
        "query_digest": row["query_digest"],
        "plan_json": row["plan_json"],
        "plan_digest": row["plan_digest"],
        "config_json": row["config_json"],
        "config_digest": row["config_digest"],
        "locale": row["locale"],
        "target_size": row["target_size"],
        "preflight_registration_id": row["preflight_registration_id"],
        "run_database_instance_id": row["run_database_instance_id"],
        "run_database_path": row["run_database_path"],
        "run_database_path_digest": row["run_database_path_digest"],
        "creation_request_id": row["creation_request_id"],
        "preallocated_run_id": row["preallocated_run_id"],
    }


def _read_registered_creation_intent(
    registration: sqlite3.Row,
    creation_request_id: str,
) -> dict[str, object] | None:
    run_path = Path(str(registration["canonical_run_database_path"])).resolve()
    if (
        _canonical_path_digest(run_path) != registration["canonical_path_digest"]
        or not run_path.is_file()
    ):
        raise BudgetAuthorityIntegrityError(
            "registered Run database path identity mismatch"
        )
    try:
        con = _connect_readonly(run_path)
    except sqlite3.Error as exc:
        raise BudgetAuthorityIntegrityError(
            "registered Run database could not be verified"
        ) from exc
    try:
        con.execute("BEGIN")
        metadata = con.execute(
            "SELECT database_instance_id,canonical_path_digest,"
            "schema_contract_version FROM run_database_metadata"
        ).fetchall()
        if (
            len(metadata) != 1
            or metadata[0]["database_instance_id"]
            != registration["run_database_instance_id"]
            or metadata[0]["canonical_path_digest"]
            != registration["canonical_path_digest"]
            or metadata[0]["schema_contract_version"] != 5
        ):
            raise BudgetAuthorityIntegrityError(
                "registered Run database metadata mismatch"
            )
        migration = con.execute(
            "SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1"
        ).fetchone()
        if migration is None or migration["version"] != 10:
            raise BudgetAuthorityIntegrityError(
                "registered Run database schema version mismatch"
            )
        row = con.execute(
            "SELECT intent.*,fact.source_kind AS fact_source_kind,"
            "fact.source_id AS fact_source_id,"
            "fact.source_core_digest AS fact_source_core_digest,"
            "fact.run_database_instance_id AS fact_database_instance_id,"
            "fact.run_schema_version AS fact_schema_version,"
            "fact.activation_or_registration_id AS fact_registration_id,"
            "fact.checkpoint_or_generation_digest AS fact_config_digest,"
            "source.run_fact_commit_id AS source_commit_id,"
            "draft.status AS draft_status,draft.user_id AS draft_user_id,"
            "draft.plan_json AS draft_plan_json "
            "FROM study_creation_intents AS intent "
            "JOIN run_authority_import_facts AS fact "
            "ON fact.run_fact_commit_id=intent.run_fact_commit_id "
            "JOIN run_authority_source_rows AS source "
            "ON source.source_kind='study_creation_intent' "
            "AND source.source_id=intent.creation_request_id "
            "AND source.run_fact_commit_id=intent.run_fact_commit_id "
            "JOIN study_drafts AS draft ON draft.id=intent.draft_id "
            "WHERE intent.creation_request_id=? "
            "AND intent.preflight_registration_id=?",
            (creation_request_id, registration["registration_id"]),
        ).fetchone()
        if row is None:
            con.rollback()
            return None
        value = dict(row)
        try:
            plan = json.loads(str(value["plan_json"]))
            config = json.loads(str(value["config_json"]))
            draft_plan = json.loads(str(value["draft_plan_json"]))
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise BudgetAuthorityIntegrityError(
                "Study creation intent JSON is invalid"
            ) from exc
        expected_confirmed_plan = dict(draft_plan)
        expected_confirmed_plan["required_persona_ids"] = plan.get(
            "required_persona_ids"
        )
        research_question = plan.get("research_question")
        legacy_question = plan.get("question")
        plan_question = (
            research_question if research_question is not None else legacy_question
        )
        expected_core_digest = _canonical_digest(
            "study_creation_intent_core:v1", _creation_intent_core(value)
        )
        if (
            not isinstance(plan, dict)
            or not isinstance(config, dict)
            or _canonical_json(plan) != value["plan_json"]
            or _canonical_json(config) != value["config_json"]
            or _plain_digest(plan) != value["plan_digest"]
            or _plain_digest(config) != value["config_digest"]
            or _text_digest(str(value["query_text"])) != value["query_digest"]
            or plan_question != value["query_text"]
            or (
                research_question is not None
                and legacy_question is not None
                and research_question != legacy_question
            )
            or plan.get("output_locale") != value["locale"]
            or config.get("config_version") != plan.get("config_version")
            or config.get("pipeline_schema_version") != 5
            or config.get("panel_target_size") != value["target_size"]
            or config.get("provider_spend_guard_mode")
            != "certified_request_maximum"
            or config.get("tikhub_hard_cap_microusd") != 7_000_000
            or _canonical_json(expected_confirmed_plan) != value["plan_json"]
            or value["draft_status"] != "plan_ready"
            or value["draft_user_id"] != value["user_id"]
            or value["preflight_registration_id"] != registration["registration_id"]
            or value["run_database_instance_id"]
            != registration["run_database_instance_id"]
            or value["run_database_path"] != _canonical_path(run_path)
            or value["run_database_path_digest"]
            != registration["canonical_path_digest"]
            or value["config_digest"] != registration["config_digest"]
            or value["intent_core_digest"] != expected_core_digest
            or value["fact_source_kind"] != "study_creation_intent"
            or value["fact_source_id"] != creation_request_id
            or value["fact_source_core_digest"] != expected_core_digest
            or value["fact_database_instance_id"]
            != registration["run_database_instance_id"]
            or value["fact_schema_version"] != registration["run_schema_version"]
            or value["fact_registration_id"] != registration["registration_id"]
            or value["fact_config_digest"] != registration["config_digest"]
            or value["source_commit_id"] != value["run_fact_commit_id"]
        ):
            raise BudgetAuthorityIntegrityError(
                "Study creation intent provenance mismatch"
            )
        visible = con.execute(
            "SELECT 1 FROM study_runs WHERE id=? LIMIT 1",
            (value["preallocated_run_id"],),
        ).fetchone()
        if visible is not None:
            raise BudgetAuthorityConflictError(
                "Study creation intent is already visible before activation"
            )
        con.rollback()
        return value
    except sqlite3.Error as exc:
        if con.in_transaction:
            con.rollback()
        raise BudgetAuthorityIntegrityError(
            "registered Run database could not be verified"
        ) from exc
    finally:
        con.close()


def _verify_database_identity(
    con: sqlite3.Connection, identity: _AuthorityIdentity
) -> None:
    metadata = con.execute(
        """
        SELECT authority_schema_version,database_instance_id,
               canonical_database_path,canonical_path_digest
        FROM budget_authority_metadata
        """
    ).fetchall()
    expected_metadata = (
        _AUTHORITY_SCHEMA_VERSION,
        identity.database_instance_id,
        _canonical_path(identity.database_path),
        identity.canonical_path_digest,
    )
    if len(metadata) != 1 or tuple(metadata[0]) != expected_metadata:
        raise BudgetAuthorityIntegrityError("budget authority database identity mismatch")
    scopes = con.execute(
        """
        SELECT scope_id,database_instance_id,hard_tikhub_cost_microusd,
               currency,provider_spend_guard_mode
        FROM live_budget_scopes
        """
    ).fetchall()
    expected_scope = (
        identity.scope_id,
        identity.database_instance_id,
        identity.manifest["hard_tikhub_cost_microusd"],
        identity.manifest["currency"],
        identity.manifest["provider_spend_guard_mode"],
    )
    if len(scopes) != 1 or tuple(scopes[0]) != expected_scope:
        raise BudgetAuthorityIntegrityError("budget authority scope identity mismatch")


def _verify_runtime_schema(con: sqlite3.Connection) -> None:
    try:
        _validate_authority_schema(con)
    except Exception as exc:
        raise BudgetAuthorityIntegrityError(
            "budget authority canonical schema verification failed"
        ) from exc


def _verify_chain(con: sqlite3.Connection, identity: _AuthorityIdentity) -> _ChainState:
    _verify_database_identity(con, identity)
    batches = con.execute(
        "SELECT * FROM budget_authority_event_batches ORDER BY first_sequence"
    ).fetchall()
    events = con.execute(
        "SELECT * FROM budget_authority_events ORDER BY sequence"
    ).fetchall()
    events_by_batch: dict[str, list[sqlite3.Row]] = {}
    for event in events:
        events_by_batch.setdefault(str(event["batch_id"]), []).append(event)

    previous_sequence = 0
    previous_digest = identity.genesis_digest
    consumed_events = 0
    tails: list[_BatchTail] = []
    for batch in batches:
        batch_id = str(batch["batch_id"])
        members = sorted(events_by_batch.get(batch_id, ()), key=lambda row: row["batch_index"])
        batch_count = int(batch["batch_count"])
        if (
            batch["scope_id"] != identity.scope_id
            or int(batch["pre_sequence"]) != previous_sequence
            or batch["pre_digest"] != previous_digest
            or int(batch["first_sequence"]) != previous_sequence + 1
            or int(batch["last_sequence"]) != previous_sequence + batch_count
            or int(batch["final_sequence"]) != int(batch["last_sequence"])
            or len(members) != batch_count
        ):
            raise BudgetAuthorityIntegrityError("budget authority batch chain mismatch")

        event_digests: list[str] = []
        event_previous_digest = previous_digest
        for index, event in enumerate(members):
            try:
                payload = json.loads(str(event["payload_json"]))
                canonical_payload = _canonical_json(payload)
            except (TypeError, ValueError, json.JSONDecodeError) as exc:
                raise BudgetAuthorityIntegrityError(
                    "budget authority event payload mismatch"
                ) from exc
            if not isinstance(payload, dict) or canonical_payload != event["payload_json"]:
                raise BudgetAuthorityIntegrityError(
                    "budget authority event payload is not canonical"
                )
            event_core = {
                "authority_schema_version": _AUTHORITY_SCHEMA_VERSION,
                "batch_count": batch_count,
                "batch_index": index,
                "batch_operation_id": batch["batch_operation_id"],
                "created_at": event["created_at"],
                "database_instance_id": identity.database_instance_id,
                "event_id": event["event_id"],
                "event_type": event["event_type"],
                "payload": payload,
                "previous_digest": event_previous_digest,
                "scope_id": identity.scope_id,
                "sequence": previous_sequence + index + 1,
            }
            expected_event_digest = _canonical_digest(
                "budget_authority_event:v1", event_core
            )
            if (
                event["scope_id"] != identity.scope_id
                or event["batch_id"] != batch_id
                or event["batch_operation_id"] != batch["batch_operation_id"]
                or int(event["batch_index"]) != index
                or int(event["batch_count"]) != batch_count
                or int(event["sequence"]) != event_core["sequence"]
                or event["previous_digest"] != event_previous_digest
                or event["event_digest"] != expected_event_digest
            ):
                raise BudgetAuthorityIntegrityError("budget authority event chain mismatch")
            event_digests.append(expected_event_digest)
            event_previous_digest = expected_event_digest

        ordered_digest = _canonical_digest(
            "budget_authority_ordered_event_digest_set:v1",
            {"event_digests": event_digests},
        )
        batch_core = {
            "batch_count": batch_count,
            "batch_operation_id": batch["batch_operation_id"],
            "database_instance_id": identity.database_instance_id,
            "final_digest": event_digests[-1],
            "final_sequence": previous_sequence + batch_count,
            "first_sequence": previous_sequence + 1,
            "last_sequence": previous_sequence + batch_count,
            "ordered_event_digest_set_digest": ordered_digest,
            "pre_digest": previous_digest,
            "pre_sequence": previous_sequence,
            "scope_id": identity.scope_id,
        }
        expected_batch_id = _canonical_digest(
            "budget_authority_event_batch:v1", batch_core
        )
        expected_batch_digest = _canonical_digest(
            "budget_authority_event_batch_record:v1",
            {**batch_core, "batch_id": expected_batch_id, "created_at": batch["created_at"]},
        )
        if (
            batch_id != expected_batch_id
            or batch["ordered_event_digest_set_digest"] != ordered_digest
            or batch["final_digest"] != event_digests[-1]
            or batch["batch_digest"] != expected_batch_digest
        ):
            raise BudgetAuthorityIntegrityError("budget authority batch digest mismatch")
        previous_sequence += batch_count
        previous_digest = event_digests[-1]
        consumed_events += batch_count
        tails.append(
            _BatchTail(
                batch_id=expected_batch_id,
                batch_digest=expected_batch_digest,
                pre_sequence=int(batch["pre_sequence"]),
                pre_digest=str(batch["pre_digest"]),
                final_sequence=previous_sequence,
                final_digest=previous_digest,
            )
        )

    if consumed_events != len(events) or set(events_by_batch) != {
        tail.batch_id for tail in tails
    }:
        raise BudgetAuthorityIntegrityError("budget authority has orphan events")
    return _ChainState(previous_sequence, previous_digest, tuple(tails))


def _anchor_for_tail(
    identity: _AuthorityIdentity,
    chain: _ChainState,
) -> dict[str, object]:
    anchor = _genesis_anchor(identity)
    if chain.batches:
        tail = chain.batches[-1]
        anchor.update(
            {
                "event_sequence": tail.final_sequence,
                "event_digest": tail.final_digest,
                "last_batch_id": tail.batch_id,
                "last_batch_digest": tail.batch_digest,
            }
        )
    return anchor


def _inspect_anchor(
    con: sqlite3.Connection,
    anchor_path: Path,
    identity: _AuthorityIdentity,
) -> tuple[dict[str, object], _ChainState, tuple[_BatchTail, ...]]:
    chain = _verify_chain(con, identity)
    anchor = _read_anchor(anchor_path, identity)

    if int(anchor["event_sequence"]) == 0:
        anchored_batch_index = -1
    else:
        matches = [
            index
            for index, batch in enumerate(chain.batches)
            if batch.final_sequence == anchor["event_sequence"]
            and batch.final_digest == anchor["event_digest"]
            and batch.batch_id == anchor["last_batch_id"]
            and batch.batch_digest == anchor["last_batch_digest"]
        ]
        if len(matches) != 1:
            raise BudgetAuthorityIntegrityError("budget authority anchor is off chain")
        anchored_batch_index = matches[0]

    ahead = chain.batches[anchored_batch_index + 1 :]
    if not ahead:
        if (
            anchor["event_sequence"] != chain.event_sequence
            or anchor["event_digest"] != chain.event_digest
        ):
            raise BudgetAuthorityIntegrityError("budget authority anchor head mismatch")
        return anchor, chain, ()
    if (
        len(ahead) != 1
        or ahead[0].pre_sequence != anchor["event_sequence"]
        or ahead[0].pre_digest != anchor["event_digest"]
    ):
        raise BudgetAuthorityIntegrityError(
            "budget authority has more than one unanchored batch"
        )
    return anchor, chain, ahead


def _reconcile_anchor(
    con: sqlite3.Connection,
    anchor_path: Path,
    identity: _AuthorityIdentity,
) -> dict[str, object]:
    anchor, chain, ahead = _inspect_anchor(con, anchor_path, identity)
    if not ahead:
        return anchor
    repaired = _anchor_for_tail(identity, chain)
    _write_anchor(anchor_path, repaired)
    return repaired


def _operation_id(scope_id: str, operation: AuthorityOperation) -> str:
    return _canonical_digest(
        "budget_authority_batch_operation:v1",
        {
            "operation_identity": operation.identity,
            "operation_kind": operation.kind,
            "scope_id": scope_id,
        },
    )


def _normalized_drafts(
    operation: AuthorityOperation,
    events: Sequence[AuthorityEventDraft],
) -> tuple[tuple[str, str, str, dict[str, object]], ...]:
    _require_text(operation.kind, "operation.kind")
    _require_text(operation.identity, "operation.identity")
    if not events:
        raise BudgetAuthorityError("authority event batch must not be empty")
    normalized: list[tuple[str, str, str, dict[str, object]]] = []
    seen_event_ids: set[str] = set()
    for event in events:
        event_id = _require_text(event.event_id, "event.event_id")
        event_type = _require_text(event.event_type, "event.event_type")
        if event_type in _PROJECTION_EVENT_TYPES:
            raise BudgetAuthorityError(
                f"{event_type} requires a projection-owning authority operation"
            )
        if event_id in seen_event_ids:
            raise BudgetAuthorityError("authority event ids must be unique in a batch")
        if not isinstance(event.payload, Mapping):
            raise BudgetAuthorityError("event.payload must be a mapping")
        payload = dict(event.payload)
        try:
            payload_json = _canonical_json(payload)
            frozen_payload = json.loads(payload_json)
        except (TypeError, ValueError) as exc:
            raise BudgetAuthorityError("event.payload is not canonical JSON") from exc
        if not isinstance(frozen_payload, dict):
            raise BudgetAuthorityError("event.payload must encode a JSON object")
        seen_event_ids.add(event_id)
        normalized.append(
            (event_id, event_type, payload_json, frozen_payload)
        )
    return tuple(normalized)


def _build_batch(
    identity: _AuthorityIdentity,
    anchor: Mapping[str, object],
    operation_id: str,
    events: tuple[tuple[str, str, str, dict[str, object]], ...],
    now: str,
) -> tuple[dict[str, object], tuple[dict[str, object], ...]]:
    pre_sequence = int(anchor["event_sequence"])
    previous_digest = str(anchor["event_digest"])
    batch_count = len(events)
    rows: list[dict[str, object]] = []
    for index, (event_id, event_type, payload_json, payload) in enumerate(events):
        event_core = {
            "authority_schema_version": _AUTHORITY_SCHEMA_VERSION,
            "batch_count": batch_count,
            "batch_index": index,
            "batch_operation_id": operation_id,
            "created_at": now,
            "database_instance_id": identity.database_instance_id,
            "event_id": event_id,
            "event_type": event_type,
            "payload": payload,
            "previous_digest": previous_digest,
            "scope_id": identity.scope_id,
            "sequence": pre_sequence + index + 1,
        }
        event_digest = _canonical_digest("budget_authority_event:v1", event_core)
        rows.append(
            {
                **event_core,
                "payload_json": payload_json,
                "event_digest": event_digest,
            }
        )
        previous_digest = event_digest

    event_digests = [str(row["event_digest"]) for row in rows]
    ordered_digest = _canonical_digest(
        "budget_authority_ordered_event_digest_set:v1",
        {"event_digests": event_digests},
    )
    batch_core = {
        "batch_count": batch_count,
        "batch_operation_id": operation_id,
        "database_instance_id": identity.database_instance_id,
        "final_digest": event_digests[-1],
        "final_sequence": pre_sequence + batch_count,
        "first_sequence": pre_sequence + 1,
        "last_sequence": pre_sequence + batch_count,
        "ordered_event_digest_set_digest": ordered_digest,
        "pre_digest": str(anchor["event_digest"]),
        "pre_sequence": pre_sequence,
        "scope_id": identity.scope_id,
    }
    batch_id = _canonical_digest("budget_authority_event_batch:v1", batch_core)
    batch = {
        **batch_core,
        "batch_id": batch_id,
        "batch_digest": _canonical_digest(
            "budget_authority_event_batch_record:v1",
            {**batch_core, "batch_id": batch_id, "created_at": now},
        ),
        "created_at": now,
    }
    return batch, tuple({**row, "batch_id": batch_id} for row in rows)


def _pricing_operation_coverage(
    con: sqlite3.Connection, pricing_version_id: str
) -> tuple[tuple[dict[str, object], ...], str]:
    rows = con.execute(
        "SELECT operation,http_method,endpoint,billing_sku,"
        "request_shape_digest,certified_request_maximum_microusd "
        "FROM pricing_operation_registrations WHERE pricing_version_id=? "
        "ORDER BY operation",
        (pricing_version_id,),
    ).fetchall()
    operations = tuple(str(row["operation"]) for row in rows)
    if operations != PREFLIGHT_REQUIRED_OPERATIONS:
        raise BudgetAuthorityIntegrityError(
            "preflight pricing must cover the complete provider operation set"
        )
    core = tuple(
        {
            "billing_sku": row["billing_sku"],
            "certified_request_maximum_microusd": row[
                "certified_request_maximum_microusd"
            ],
            "endpoint": row["endpoint"],
            "http_method": row["http_method"],
            "operation": row["operation"],
            "request_shape_digest": row["request_shape_digest"],
        }
        for row in rows
    )
    return core, _canonical_digest(
        "pricing_operation_coverage:v1", {"operations": core}
    )


def _preflight_proof_core(
    identity: _AuthorityIdentity,
    registration: Mapping[str, object],
    pricing: Mapping[str, object],
    *,
    covered_operations_digest: str,
) -> dict[str, object]:
    return {
        "authority_database_instance_id": identity.database_instance_id,
        "billing_account_id": pricing["billing_account_id"],
        "billing_finality_coverage": PREFLIGHT_BILLING_FINALITY_COVERAGE,
        "canonical_path_digest": registration["canonical_path_digest"],
        "config_digest": registration["config_digest"],
        "credential_fingerprint": pricing["credential_fingerprint"],
        "currency": identity.manifest["currency"],
        "hard_tikhub_cost_microusd": identity.manifest[
            "hard_tikhub_cost_microusd"
        ],
        "plan_id": pricing["plan_id"],
        "pricing_artifact_digest": pricing["artifact_digest"],
        "pricing_captured_at": _canonical_utc_timestamp(
            pricing["captured_at"], "pricing captured_at"
        ),
        "pricing_version_id": pricing["pricing_version_id"],
        "provider_spend_guard_mode": pricing["provider_spend_guard_mode"],
        "run_database_instance_id": registration["run_database_instance_id"],
        "run_schema_version": registration["run_schema_version"],
        "scope_id": identity.scope_id,
        "startup_horizon_policy": PREFLIGHT_STARTUP_HORIZON_POLICY,
        "startup_horizon_seconds": PREFLIGHT_STARTUP_HORIZON_SECONDS,
        "covered_operations_digest": covered_operations_digest,
        "valid_until": _canonical_utc_timestamp(
            pricing["valid_until"], "pricing valid_until"
        ),
    }


def _preflight_registration_id(
    registration: Mapping[str, object], preflight_proof_digest: str
) -> str:
    return _canonical_digest(
        "run_database_preflight_registration:v1",
        {
            "canonical_path_digest": registration["canonical_path_digest"],
            "config_digest": registration["config_digest"],
            "preflight_proof_digest": preflight_proof_digest,
            "run_database_instance_id": registration["run_database_instance_id"],
            "run_schema_version": registration["run_schema_version"],
            "scope_id": registration["scope_id"],
            "valid_until": registration["valid_until"],
        },
    )


def _verify_preflight_registration(
    con: sqlite3.Connection,
    identity: _AuthorityIdentity,
    registration: Mapping[str, object],
    at: datetime,
) -> dict[str, object]:
    proof_row = con.execute(
        "SELECT * FROM run_database_preflight_proofs WHERE registration_id=?",
        (registration["registration_id"],),
    ).fetchone()
    if proof_row is None:
        raise BudgetAuthorityIntegrityError(
            "preflight registration has no authority-derived proof"
        )
    proof = dict(proof_row)
    pricing_row = con.execute(
        "SELECT * FROM pricing_versions WHERE pricing_version_id=?",
        (proof["pricing_version_id"],),
    ).fetchone()
    if pricing_row is None:
        raise BudgetAuthorityIntegrityError("preflight pricing version is missing")
    pricing = dict(pricing_row)
    _operations, covered_operations_digest = _pricing_operation_coverage(
        con, str(pricing["pricing_version_id"])
    )
    captured_at = _utc_datetime(pricing["captured_at"], "pricing captured_at")
    valid_until = _utc_datetime(pricing["valid_until"], "pricing valid_until")
    proof_created_at = _utc_datetime(proof["created_at"], "proof created_at")
    horizon_end = at + timedelta(seconds=PREFLIGHT_STARTUP_HORIZON_SECONDS)
    if captured_at > at or proof_created_at > at:
        raise BudgetAuthorityIntegrityError(
            "preflight proof was captured in the future"
        )
    if valid_until <= horizon_end:
        raise ActivationExpired(
            "preflight proof does not cover the complete startup horizon"
        )
    expected_core = _preflight_proof_core(
        identity,
        registration,
        pricing,
        covered_operations_digest=covered_operations_digest,
    )
    expected_digest = _canonical_digest(
        "run_database_preflight_proof:v1", expected_core
    )
    canonical_valid_until = expected_core["valid_until"]
    expected_registration_id = _preflight_registration_id(
        registration, expected_digest
    )
    if (
        registration["registration_id"] != expected_registration_id
        or registration["scope_id"] != identity.scope_id
        or registration["preflight_proof_digest"] != expected_digest
        or registration["valid_until"] != canonical_valid_until
        or proof["scope_id"] != identity.scope_id
        or proof["pricing_artifact_digest"] != pricing["artifact_digest"]
        or proof["pricing_captured_at"] != expected_core["pricing_captured_at"]
        or proof["billing_finality_coverage"]
        != PREFLIGHT_BILLING_FINALITY_COVERAGE
        or proof["covered_operations_digest"] != covered_operations_digest
        or proof["startup_horizon_policy"] != PREFLIGHT_STARTUP_HORIZON_POLICY
        or proof["startup_horizon_seconds"]
        != PREFLIGHT_STARTUP_HORIZON_SECONDS
        or proof["valid_until"] != canonical_valid_until
        or proof["preflight_proof_digest"] != expected_digest
        or pricing["scope_id"] != identity.scope_id
        or pricing["provider_spend_guard_mode"]
        != identity.manifest["provider_spend_guard_mode"]
    ):
        raise BudgetAuthorityIntegrityError(
            "preflight proof identity or pricing coverage mismatch"
        )
    return proof


def _preflight_binding(proof: Mapping[str, object]) -> dict[str, object]:
    return {
        "billing_finality_coverage": proof["billing_finality_coverage"],
        "covered_operations_digest": proof["covered_operations_digest"],
        "preflight_proof_digest": proof["preflight_proof_digest"],
        "pricing_artifact_digest": proof["pricing_artifact_digest"],
        "pricing_captured_at": proof["pricing_captured_at"],
        "pricing_version_id": proof["pricing_version_id"],
        "startup_horizon_policy": proof["startup_horizon_policy"],
        "startup_horizon_seconds": proof["startup_horizon_seconds"],
        "valid_until": proof["valid_until"],
    }


def _find_creation_intent(
    con: sqlite3.Connection,
    identity: _AuthorityIdentity,
    creation_request_id: str,
) -> tuple[sqlite3.Row, dict[str, object]] | None:
    registrations = con.execute(
        "SELECT * FROM run_database_preflight_registrations "
        "WHERE scope_id=? ORDER BY registration_id",
        (identity.scope_id,),
    ).fetchall()
    matches: list[tuple[sqlite3.Row, dict[str, object]]] = []
    for registration in registrations:
        intent = _read_registered_creation_intent(
            registration, creation_request_id
        )
        if intent is not None:
            matches.append((registration, intent))
    if len(matches) > 1:
        raise BudgetAuthorityIntegrityError(
            "Study creation request resolves to multiple Run databases"
        )
    return matches[0] if matches else None


def _read_creation_outcome(
    registration: Mapping[str, object], creation_request_id: str
) -> str | None:
    run_path = Path(str(registration["canonical_run_database_path"])).resolve()
    con = sqlite3.connect(run_path, timeout=5)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute(
            "SELECT outcome FROM study_creation_intent_outcomes "
            "WHERE creation_request_id=?",
            (creation_request_id,),
        ).fetchone()
        return None if row is None else str(row["outcome"])
    finally:
        con.close()


def _activation_receipt_core(
    identity: _AuthorityIdentity,
    registration: Mapping[str, object],
    proof: Mapping[str, object],
    intent: Mapping[str, object],
    activation_id: str,
    activation_receipt_id: str,
    event: Mapping[str, object],
    batch: Mapping[str, object],
) -> dict[str, object]:
    return {
        **_preflight_binding(proof),
        "activation_id": activation_id,
        "activation_receipt_id": activation_receipt_id,
        "authority_batch_digest": batch["batch_digest"],
        "authority_batch_id": batch["batch_id"],
        "authority_database_instance_id": identity.database_instance_id,
        "authority_database_path": _canonical_path(identity.database_path),
        "authority_event_digest": event["event_digest"],
        "authority_event_id": event["event_id"],
        "authority_event_sequence": event["sequence"],
        "authority_path_digest": identity.canonical_path_digest,
        "config_digest": intent["config_digest"],
        "creation_request_id": intent["creation_request_id"],
        "preallocated_run_id": intent["preallocated_run_id"],
        "registration_id": registration["registration_id"],
        "run_database_instance_id": registration["run_database_instance_id"],
        "scope_id": identity.scope_id,
    }


def _import_activation_receipt(
    identity: _AuthorityIdentity,
    registration: Mapping[str, object],
    proof: Mapping[str, object],
    intent: Mapping[str, object],
    activation: Mapping[str, object],
    event: Mapping[str, object],
    batch: Mapping[str, object],
    now: str,
) -> dict[str, object]:
    run_path = Path(str(registration["canonical_run_database_path"])).resolve()
    core = _activation_receipt_core(
        identity,
        registration,
        proof,
        intent,
        str(activation["activation_id"]),
        str(activation["activation_receipt_id"]),
        event,
        batch,
    )
    receipt_core_digest = _canonical_digest(
        "study_activation_receipt_import:v1", core
    )
    con = sqlite3.connect(run_path, timeout=5)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=5000")
    try:
        con.execute("BEGIN IMMEDIATE")
        existing = con.execute(
            "SELECT * FROM study_activation_receipt_imports "
            "WHERE activation_receipt_id=?",
            (activation["activation_receipt_id"],),
        ).fetchone()
        values = {
            **core,
            "receipt_core_digest": receipt_core_digest,
            "created_at": activation["created_at"],
        }
        if existing is not None:
            comparable = set(values) - {"run_database_instance_id"}
            if any(existing[key] != values[key] for key in comparable):
                raise BudgetAuthorityIntegrityError(
                    "activation receipt import identity conflict"
                )
            con.rollback()
            return dict(existing)
        con.execute(
            "INSERT INTO study_activation_receipt_imports("
            "activation_receipt_id,creation_request_id,activation_id,"
            "preallocated_run_id,scope_id,registration_id,"
            "authority_database_instance_id,authority_database_path,"
            "authority_path_digest,authority_event_id,authority_event_sequence,"
            "authority_event_digest,authority_batch_id,authority_batch_digest,"
            "config_digest,preflight_proof_digest,pricing_version_id,"
            "pricing_artifact_digest,pricing_captured_at,billing_finality_coverage,"
            "covered_operations_digest,startup_horizon_policy,"
            "startup_horizon_seconds,valid_until,receipt_core_digest,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                activation["activation_receipt_id"],
                intent["creation_request_id"],
                activation["activation_id"],
                intent["preallocated_run_id"],
                identity.scope_id,
                registration["registration_id"],
                identity.database_instance_id,
                _canonical_path(identity.database_path),
                identity.canonical_path_digest,
                event["event_id"],
                event["sequence"],
                event["event_digest"],
                batch["batch_id"],
                batch["batch_digest"],
                intent["config_digest"],
                proof["preflight_proof_digest"],
                proof["pricing_version_id"],
                proof["pricing_artifact_digest"],
                proof["pricing_captured_at"],
                proof["billing_finality_coverage"],
                proof["covered_operations_digest"],
                proof["startup_horizon_policy"],
                proof["startup_horizon_seconds"],
                proof["valid_until"],
                receipt_core_digest,
                activation["created_at"],
            ),
        )
        con.commit()
        return values
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


class BudgetAuthority:
    """Owner facade for one fixed live budget authority."""

    def __init__(
        self,
        identity: _AuthorityIdentity,
        fault_injector: Callable[[str], None] | None = None,
    ) -> None:
        self._identity = identity
        self._fault_injector = fault_injector
        self._anchor_path = identity.database_path.with_name(
            "live-budget-authority.anchor.json"
        )
        self._lock_path = identity.database_path.with_name("authority-anchor.lock")

    @classmethod
    def open_verified(
        cls,
        manifest: Mapping[str, object],
        now: str,
        *,
        fault_injector: Callable[[str], None] | None = None,
    ) -> "BudgetAuthority":
        identity = _identity_from_manifest(manifest)
        authority = cls(identity, fault_injector=fault_injector)
        with _AuthorityFileLock(authority._lock_path):
            if authority._anchor_path.exists():
                _read_anchor(authority._anchor_path, identity)
            try:
                initialize_budget_authority(identity.database_path, identity.manifest, now)
            except Exception as exc:
                raise BudgetAuthorityIntegrityError(
                    "budget authority schema or manifest verification failed"
                ) from exc

            con = _connect(identity.database_path)
            try:
                chain = _verify_chain(con, identity)
                if not authority._anchor_path.exists():
                    if chain.event_sequence != 0 or chain.batches:
                        raise BudgetAuthorityIntegrityError(
                            "non-empty budget authority is missing its anchor"
                        )
                    _write_anchor(
                        authority._anchor_path, _genesis_anchor(identity)
                    )
                else:
                    _reconcile_anchor(con, authority._anchor_path, identity)
            finally:
                con.close()
        return authority

    def _inject_fault(self, point: str) -> None:
        if self._fault_injector is not None:
            self._fault_injector(point)

    def verify_anchor(self) -> None:
        with _AuthorityFileLock(self._lock_path):
            con = _connect(self._identity.database_path)
            try:
                con.execute("BEGIN IMMEDIATE")
                _verify_runtime_schema(con)
                _reconcile_anchor(con, self._anchor_path, self._identity)
                con.rollback()
            finally:
                con.close()

    def register_run_database_preflight(
        self,
        run_database_path: str | Path,
        config_digest: str,
        pricing_version_id: str,
        now: str,
    ) -> str:
        """Create the canonical authority-owned preflight proof and registration."""

        run_path = Path(run_database_path).resolve()
        if (
            not isinstance(config_digest, str)
            or len(config_digest) != 64
            or any(character not in "0123456789abcdef" for character in config_digest)
        ):
            raise BudgetAuthorityError("config_digest must be a lowercase SHA-256 digest")
        _require_text(pricing_version_id, "pricing_version_id")
        registered_at = _canonical_utc_timestamp(now, "now")
        registration_time = _utc_datetime(registered_at, "now")
        run_con = _connect_readonly(run_path)
        try:
            run_con.execute("BEGIN")
            metadata_rows = run_con.execute(
                "SELECT database_instance_id,canonical_path_digest,"
                "schema_contract_version FROM run_database_metadata"
            ).fetchall()
            migration = run_con.execute(
                "SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1"
            ).fetchone()
            run_con.rollback()
        finally:
            run_con.close()
        path_digest = _canonical_path_digest(run_path)
        if (
            len(metadata_rows) != 1
            or metadata_rows[0]["schema_contract_version"] != 5
            or metadata_rows[0]["canonical_path_digest"] != path_digest
            or migration is None
            or int(migration["version"]) != 10
        ):
            raise BudgetAuthorityIntegrityError(
                "Run database is not at the canonical creation schema"
            )
        registration_base = {
            "canonical_path_digest": path_digest,
            "config_digest": config_digest,
            "run_database_instance_id": metadata_rows[0]["database_instance_id"],
            "run_schema_version": 9,
            "scope_id": self._identity.scope_id,
        }
        with _AuthorityFileLock(self._lock_path):
            con = _connect(self._identity.database_path)
            try:
                con.execute("BEGIN IMMEDIATE")
                _verify_runtime_schema(con)
                _reconcile_anchor(con, self._anchor_path, self._identity)
                pricing_row = con.execute(
                    "SELECT * FROM pricing_versions WHERE pricing_version_id=?",
                    (pricing_version_id,),
                ).fetchone()
                if pricing_row is None:
                    raise BudgetAuthorityError("pricing version is not registered")
                pricing = dict(pricing_row)
                _operations, coverage_digest = _pricing_operation_coverage(
                    con, pricing_version_id
                )
                valid_until = _canonical_utc_timestamp(
                    pricing["valid_until"], "pricing valid_until"
                )
                registration = {
                    **registration_base,
                    "valid_until": valid_until,
                }
                proof_core = _preflight_proof_core(
                    self._identity,
                    registration,
                    pricing,
                    covered_operations_digest=coverage_digest,
                )
                proof_digest = _canonical_digest(
                    "run_database_preflight_proof:v1", proof_core
                )
                registration_id = _preflight_registration_id(
                    registration, proof_digest
                )
                registration = {
                    **registration,
                    "registration_id": registration_id,
                    "preflight_proof_digest": proof_digest,
                }
                if _utc_datetime(pricing["captured_at"], "pricing captured_at") > registration_time:
                    raise BudgetAuthorityIntegrityError(
                        "pricing capture cannot be in the future"
                    )
                if _utc_datetime(valid_until, "valid_until") <= registration_time + timedelta(
                    seconds=PREFLIGHT_STARTUP_HORIZON_SECONDS
                ):
                    raise ActivationExpired(
                        "pricing validity does not cover the startup horizon"
                    )
                existing = con.execute(
                    "SELECT * FROM run_database_preflight_registrations "
                    "WHERE registration_id=?",
                    (registration_id,),
                ).fetchone()
                if existing is not None:
                    existing_proof = _verify_preflight_registration(
                        con, self._identity, existing, registration_time
                    )
                    if (
                        existing["canonical_path_digest"] != path_digest
                        or existing["run_database_instance_id"]
                        != metadata_rows[0]["database_instance_id"]
                        or existing["config_digest"] != config_digest
                        or existing_proof["pricing_version_id"] != pricing_version_id
                    ):
                        raise BudgetAuthorityConflictError(
                            "preflight registration identity conflicted"
                        )
                    con.rollback()
                    return str(existing["registration_id"])
                con.execute(
                    "INSERT INTO run_database_preflight_registrations("
                    "registration_id,scope_id,canonical_run_database_path,"
                    "canonical_path_digest,run_database_instance_id,run_schema_version,"
                    "config_digest,preflight_proof_digest,valid_until,created_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (
                        registration_id,
                        self._identity.scope_id,
                        _canonical_path(run_path),
                        path_digest,
                        metadata_rows[0]["database_instance_id"],
                        9,
                        config_digest,
                        proof_digest,
                        valid_until,
                        registered_at,
                    ),
                )
                con.execute(
                    "INSERT INTO run_database_preflight_proofs("
                    "registration_id,scope_id,pricing_version_id,"
                    "pricing_artifact_digest,pricing_captured_at,"
                    "billing_finality_coverage,covered_operations_digest,"
                    "startup_horizon_policy,startup_horizon_seconds,valid_until,"
                    "preflight_proof_digest,created_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        registration_id,
                        self._identity.scope_id,
                        pricing_version_id,
                        pricing["artifact_digest"],
                        proof_core["pricing_captured_at"],
                        PREFLIGHT_BILLING_FINALITY_COVERAGE,
                        coverage_digest,
                        PREFLIGHT_STARTUP_HORIZON_POLICY,
                        PREFLIGHT_STARTUP_HORIZON_SECONDS,
                        valid_until,
                        proof_digest,
                        registered_at,
                    ),
                )
                con.commit()
                return registration_id
            except BudgetAuthorityError:
                if con.in_transaction:
                    con.rollback()
                raise
            except sqlite3.Error as exc:
                if con.in_transaction:
                    con.rollback()
                raise BudgetAuthorityConflictError(
                    "preflight registration commit conflicted"
                ) from exc
            finally:
                con.close()

    def resolve_preflight_registration(
        self,
        run_database_path: str | Path,
        config_digest: str,
        now: str,
    ) -> str:
        """Resolve the one current server-owned registration for a Run DB."""

        run_path = Path(run_database_path).resolve()
        if not isinstance(config_digest, str) or len(config_digest) != 64:
            raise BudgetAuthorityError("config_digest must be a SHA-256 digest")
        current = _utc_datetime(now, "now")
        run_con = None
        try:
            run_con = _connect_readonly(run_path)
            metadata = run_con.execute(
                "SELECT database_instance_id,canonical_path_digest,"
                "schema_contract_version FROM run_database_metadata"
            ).fetchall()
        except sqlite3.Error as exc:
            raise BudgetAuthorityIntegrityError(
                "Run database identity cannot be verified"
            ) from exc
        finally:
            if run_con is not None:
                run_con.close()
        if len(metadata) != 1 or metadata[0]["schema_contract_version"] != 5:
            raise BudgetAuthorityIntegrityError(
                "Run database identity is not registered for creation"
            )
        path_digest = _canonical_path_digest(run_path)
        if metadata[0]["canonical_path_digest"] != path_digest:
            raise BudgetAuthorityIntegrityError("Run database path identity mismatch")
        with _AuthorityFileLock(self._lock_path):
            con = _connect(self._identity.database_path)
            try:
                con.execute("BEGIN")
                _verify_runtime_schema(con)
                _reconcile_anchor(con, self._anchor_path, self._identity)
                rows = con.execute(
                    "SELECT * FROM run_database_preflight_registrations "
                    "WHERE scope_id=? AND canonical_path_digest=? "
                    "AND run_database_instance_id=? AND config_digest=? "
                    "ORDER BY created_at DESC,registration_id DESC",
                    (
                        self._identity.scope_id,
                        path_digest,
                        metadata[0]["database_instance_id"],
                        config_digest,
                    ),
                ).fetchall()
                current_registration = None
                for row in rows:
                    if Path(str(row["canonical_run_database_path"])).resolve() != run_path:
                        raise BudgetAuthorityIntegrityError(
                            "Run database registration path mismatch"
                        )
                    try:
                        _verify_preflight_registration(
                            con, self._identity, row, current
                        )
                    except ActivationExpired:
                        continue
                    if current_registration is None:
                        current_registration = row
                con.rollback()
            finally:
                con.close()
        if current_registration is None:
            raise BudgetAuthorityError(
                "a current preflight registration is required"
            )
        return str(current_registration["registration_id"])

    def append_event_batch(
        self,
        operation: AuthorityOperation,
        events: Sequence[AuthorityEventDraft],
        now: str,
    ) -> Mapping[str, object]:
        normalized = _normalized_drafts(operation, events)
        operation_id = _operation_id(self._identity.scope_id, operation)
        with _AuthorityFileLock(self._lock_path):
            con = _connect(self._identity.database_path)
            try:
                con.execute("BEGIN IMMEDIATE")
                _verify_runtime_schema(con)
                anchor = _reconcile_anchor(con, self._anchor_path, self._identity)
                existing = con.execute(
                    """
                    SELECT * FROM budget_authority_event_batches
                    WHERE batch_operation_id=?
                    """,
                    (operation_id,),
                ).fetchone()
                if existing is not None:
                    existing_events = con.execute(
                        """
                        SELECT event_id,event_type,payload_json
                        FROM budget_authority_events
                        WHERE batch_id=? ORDER BY batch_index
                        """,
                        (existing["batch_id"],),
                    ).fetchall()
                    replay = tuple(tuple(row) for row in existing_events)
                    proposed = tuple(
                        (event_id, event_type, payload_json)
                        for event_id, event_type, payload_json, _ in normalized
                    )
                    con.rollback()
                    if replay != proposed:
                        raise BudgetAuthorityConflictError(
                            "authority operation identity has different content"
                        )
                    return {
                        "batch_id": existing["batch_id"],
                        "batch_operation_id": operation_id,
                        "event_sequence": existing["final_sequence"],
                        "event_digest": existing["final_digest"],
                        "replayed": True,
                    }

                batch, event_rows = _build_batch(
                    self._identity, anchor, operation_id, normalized, now
                )
                con.execute(
                    """
                    INSERT INTO budget_authority_event_batches(
                      batch_id,scope_id,batch_operation_id,pre_sequence,pre_digest,
                      first_sequence,last_sequence,batch_count,
                      ordered_event_digest_set_digest,final_sequence,final_digest,
                      batch_digest,created_at
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        batch["batch_id"],
                        batch["scope_id"],
                        batch["batch_operation_id"],
                        batch["pre_sequence"],
                        batch["pre_digest"],
                        batch["first_sequence"],
                        batch["last_sequence"],
                        batch["batch_count"],
                        batch["ordered_event_digest_set_digest"],
                        batch["final_sequence"],
                        batch["final_digest"],
                        batch["batch_digest"],
                        batch["created_at"],
                    ),
                )
                for row in event_rows:
                    con.execute(
                        """
                        INSERT INTO budget_authority_events(
                          event_id,scope_id,sequence,previous_digest,event_type,
                          payload_json,event_digest,batch_id,batch_operation_id,
                          batch_index,batch_count,created_at
                        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        (
                            row["event_id"],
                            row["scope_id"],
                            row["sequence"],
                            row["previous_digest"],
                            row["event_type"],
                            row["payload_json"],
                            row["event_digest"],
                            row["batch_id"],
                            row["batch_operation_id"],
                            row["batch_index"],
                            row["batch_count"],
                            row["created_at"],
                        ),
                    )
                con.commit()
            except BudgetAuthorityError:
                if con.in_transaction:
                    con.rollback()
                raise
            except (sqlite3.Error, TypeError, ValueError) as exc:
                if con.in_transaction:
                    con.rollback()
                raise BudgetAuthorityConflictError(
                    "authority batch commit conflicted"
                ) from exc
            finally:
                con.close()

            advanced_anchor = {
                **anchor,
                "event_sequence": batch["final_sequence"],
                "event_digest": batch["final_digest"],
                "last_batch_id": batch["batch_id"],
                "last_batch_digest": batch["batch_digest"],
            }
            try:
                _write_anchor(self._anchor_path, advanced_anchor)
            except Exception as exc:
                raise BudgetAuthorityError(
                    "authority batch committed but anchor replacement failed"
                ) from exc
            return {
                "batch_id": batch["batch_id"],
                "batch_operation_id": operation_id,
                "event_sequence": batch["final_sequence"],
                "event_digest": batch["final_digest"],
                "replayed": False,
            }

    def activate_run(self, creation_request_id: str, now: str) -> Mapping[str, object]:
        _require_text(creation_request_id, "creation_request_id")
        discovery = _connect(self._identity.database_path)
        try:
            _verify_runtime_schema(discovery)
            resolved = _find_creation_intent(
                discovery, self._identity, creation_request_id
            )
        finally:
            discovery.close()
        if resolved is None:
            raise BudgetAuthorityError(
                f"unknown study creation request: {creation_request_id}"
            )
        run_path = Path(str(resolved[0]["canonical_run_database_path"])).resolve()
        with creation_saga_lock(run_path):
            return self._activate_run_locked(creation_request_id, now)

    def _activate_run_locked(
        self, creation_request_id: str, now: str
    ) -> Mapping[str, object]:
        _require_text(creation_request_id, "creation_request_id")
        activation_time = _utc_datetime(now, "now")
        with _AuthorityFileLock(self._lock_path):
            con = _connect(self._identity.database_path)
            try:
                con.execute("BEGIN IMMEDIATE")
                _verify_runtime_schema(con)
                anchor, _chain, ahead = _inspect_anchor(
                    con, self._anchor_path, self._identity
                )
                if ahead:
                    raise BudgetAuthorityIntegrityError(
                        "budget authority anchor recovery is required"
                    )
                resolved = _find_creation_intent(
                    con, self._identity, creation_request_id
                )
                if resolved is None:
                    con.rollback()
                    raise BudgetAuthorityError(
                        f"unknown study creation request: {creation_request_id}"
                    )
                registration, intent = resolved
                terminal_outcome = _read_creation_outcome(
                    registration, creation_request_id
                )
                if terminal_outcome is not None:
                    con.rollback()
                    raise BudgetAuthorityConflictError(
                        "study creation request is already terminal"
                    )
                proof = _verify_preflight_registration(
                    con, self._identity, registration, activation_time
                )
                if registration["config_digest"] != intent["config_digest"]:
                    raise BudgetAuthorityIntegrityError(
                        "activation config does not match preflight registration"
                    )

                existing = con.execute(
                    "SELECT * FROM run_activations WHERE creation_request_id=?",
                    (creation_request_id,),
                ).fetchone()
                if existing is not None:
                    if (
                        existing["run_id"] != intent["preallocated_run_id"]
                        or existing["registration_id"]
                        != registration["registration_id"]
                        or existing["run_database_instance_id"]
                        != registration["run_database_instance_id"]
                        or existing["canonical_run_database_path_digest"]
                        != registration["canonical_path_digest"]
                        or existing["config_digest"] != intent["config_digest"]
                        or existing["valid_until"] != registration["valid_until"]
                    ):
                        raise BudgetAuthorityConflictError(
                            "activation identity has different content"
                        )
                    event = con.execute(
                        "SELECT * FROM budget_authority_events WHERE event_id=?",
                        (existing["activated_event_id"],),
                    ).fetchone()
                    batch = con.execute(
                        "SELECT * FROM budget_authority_event_batches "
                        "WHERE batch_id=?",
                        (event["batch_id"],),
                    ).fetchone()
                    con.rollback()
                    try:
                        _import_activation_receipt(
                            self._identity,
                            registration,
                            proof,
                            intent,
                            existing,
                            event,
                            batch,
                            str(existing["created_at"]),
                        )
                    except Exception as exc:
                        raise BudgetAuthorityError(
                            "anchored activation receipt import failed"
                        ) from exc
                    return {
                        "creation_request_id": creation_request_id,
                        "activation_id": existing["activation_id"],
                        "activation_receipt_id": existing["activation_receipt_id"],
                        "replayed": True,
                    }

                scope = con.execute(
                    "SELECT scope_lifecycle,scope_integrity FROM live_budget_scopes "
                    "WHERE scope_id=?",
                    (self._identity.scope_id,),
                ).fetchone()
                if (
                    scope is None
                    or scope["scope_lifecycle"] != "open"
                    or scope["scope_integrity"] != "verified"
                ):
                    con.rollback()
                    raise BudgetAuthorityConflictError(
                        "live budget scope is not open and verified"
                    )
                occupied = con.execute(
                    "SELECT activation_id FROM active_run_slots WHERE slot_key=1"
                ).fetchone()
                if occupied is not None:
                    con.rollback()
                    raise ActiveRunConflict(
                        "another live Study already owns the active slot"
                    )

                activation_id = _canonical_digest(
                    "run_activation:v2",
                    {
                        "creation_request_id": creation_request_id,
                        "preflight_proof_digest": proof[
                            "preflight_proof_digest"
                        ],
                        "registration_id": registration["registration_id"],
                        "run_id": intent["preallocated_run_id"],
                        "scope_id": self._identity.scope_id,
                    },
                )
                activation_receipt_id = _canonical_digest(
                    "run_activation_receipt:v2",
                    {
                        "activation_id": activation_id,
                        "creation_request_id": creation_request_id,
                        "config_digest": intent["config_digest"],
                        **_preflight_binding(proof),
                    },
                )
                event_id = _canonical_digest(
                    "budget_authority_run_activated_event:v2",
                    {
                        "activation_id": activation_id,
                        "creation_request_id": creation_request_id,
                        "preflight_proof_digest": proof[
                            "preflight_proof_digest"
                        ],
                    },
                )
                payload = {
                    **_preflight_binding(proof),
                    "activation_id": activation_id,
                    "activation_receipt_id": activation_receipt_id,
                    "config_digest": intent["config_digest"],
                    "creation_request_id": creation_request_id,
                    "registration_id": registration["registration_id"],
                    "run_id": intent["preallocated_run_id"],
                }
                operation = AuthorityOperation("activate_run", creation_request_id)
                operation_id = _operation_id(self._identity.scope_id, operation)
                payload_json = _canonical_json(payload)
                batch, event_rows = _build_batch(
                    self._identity,
                    anchor,
                    operation_id,
                    ((event_id, "run_activated", payload_json, payload),),
                    now,
                )
                event = event_rows[0]
                con.execute(
                    "INSERT INTO budget_authority_event_batches("
                    "batch_id,scope_id,batch_operation_id,pre_sequence,pre_digest,"
                    "first_sequence,last_sequence,batch_count,"
                    "ordered_event_digest_set_digest,final_sequence,final_digest,"
                    "batch_digest,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        batch["batch_id"], batch["scope_id"],
                        batch["batch_operation_id"], batch["pre_sequence"],
                        batch["pre_digest"], batch["first_sequence"],
                        batch["last_sequence"], batch["batch_count"],
                        batch["ordered_event_digest_set_digest"],
                        batch["final_sequence"], batch["final_digest"],
                        batch["batch_digest"], batch["created_at"],
                    ),
                )
                con.execute(
                    "INSERT INTO budget_authority_events("
                    "event_id,scope_id,sequence,previous_digest,event_type,"
                    "payload_json,event_digest,batch_id,batch_operation_id,"
                    "batch_index,batch_count,created_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        event["event_id"], event["scope_id"], event["sequence"],
                        event["previous_digest"], event["event_type"],
                        event["payload_json"], event["event_digest"],
                        event["batch_id"], event["batch_operation_id"],
                        event["batch_index"], event["batch_count"],
                        event["created_at"],
                    ),
                )
                con.execute(
                    "INSERT INTO run_activations("
                    "activation_id,creation_request_id,activation_receipt_id,"
                    "scope_id,run_id,registration_id,run_database_instance_id,"
                    "canonical_run_database_path_digest,config_digest,valid_until,"
                    "activated_event_id,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        activation_id,
                        creation_request_id,
                        activation_receipt_id,
                        self._identity.scope_id,
                        intent["preallocated_run_id"],
                        registration["registration_id"],
                        registration["run_database_instance_id"],
                        registration["canonical_path_digest"],
                        intent["config_digest"],
                        registration["valid_until"],
                        event_id,
                        now,
                    ),
                )
                con.execute(
                    "INSERT INTO active_run_slots("
                    "slot_key,scope_id,activation_id,admission_epoch,created_at) "
                    "VALUES(1,?,?,1,?)",
                    (self._identity.scope_id, activation_id, now),
                )
                con.execute(
                    "INSERT INTO run_admission_gates("
                    "activation_id,state,admission_epoch,base_admitted_watermark,"
                    "probe_tail_watermark,effective_admitted_watermark,"
                    "watermark_frozen,dispatch_kill_epoch,updated_at) "
                    "VALUES(?,'open',1,0,0,0,0,0,?)",
                    (activation_id, now),
                )
                con.commit()
            except BudgetAuthorityError:
                if con.in_transaction:
                    con.rollback()
                raise
            except (sqlite3.Error, TypeError, ValueError) as exc:
                if con.in_transaction:
                    con.rollback()
                raise BudgetAuthorityConflictError(
                    "run activation commit conflicted"
                ) from exc
            finally:
                con.close()

            advanced_anchor = {
                **anchor,
                "event_sequence": batch["final_sequence"],
                "event_digest": batch["final_digest"],
                "last_batch_id": batch["batch_id"],
                "last_batch_digest": batch["batch_digest"],
            }
            try:
                self._inject_fault("after_activation_commit_before_anchor")
                _write_anchor(self._anchor_path, advanced_anchor)
            except Exception as exc:
                raise BudgetAuthorityError(
                    "run activation committed but anchor replacement failed"
                ) from exc
            activation = {
                "activation_id": activation_id,
                "activation_receipt_id": activation_receipt_id,
                "created_at": now,
            }
            try:
                self._inject_fault(
                    "after_activation_anchor_before_receipt_import"
                )
                _import_activation_receipt(
                    self._identity,
                    registration,
                    proof,
                    intent,
                    activation,
                    event,
                    batch,
                    now,
                )
            except Exception as exc:
                raise BudgetAuthorityError(
                    "anchored activation receipt import failed"
                ) from exc
            return {
                "creation_request_id": creation_request_id,
                "activation_id": activation_id,
                "activation_receipt_id": activation_receipt_id,
                "replayed": False,
            }

    def abort_expired_activation(
        self, creation_request_id: str, now: str
    ) -> Mapping[str, object]:
        """Permanently fence and release one expired, unpromoted activation."""

        _require_text(creation_request_id, "creation_request_id")
        abort_time = _utc_datetime(now, "now")
        discovery = _connect(self._identity.database_path)
        try:
            resolved = _find_creation_intent(
                discovery, self._identity, creation_request_id
            )
        finally:
            discovery.close()
        if resolved is None:
            raise BudgetAuthorityError(
                f"unknown study creation request: {creation_request_id}"
            )
        run_path = Path(str(resolved[0]["canonical_run_database_path"])).resolve()

        with creation_saga_lock(run_path):
            with _AuthorityFileLock(self._lock_path):
                con = _connect(self._identity.database_path)
                try:
                    con.execute("BEGIN IMMEDIATE")
                    _verify_runtime_schema(con)
                    anchor = _reconcile_anchor(
                        con, self._anchor_path, self._identity
                    )
                    resolved = _find_creation_intent(
                        con, self._identity, creation_request_id
                    )
                    if resolved is None:
                        raise BudgetAuthorityError(
                            f"unknown study creation request: {creation_request_id}"
                        )
                    registration, intent = resolved
                    activation = con.execute(
                        "SELECT * FROM run_activations "
                        "WHERE creation_request_id=?",
                        (creation_request_id,),
                    ).fetchone()
                    if activation is None:
                        raise ActivationNotFound(
                            "creation request is not activated"
                        )
                    existing = con.execute(
                        "SELECT * FROM run_activation_aborts "
                        "WHERE creation_request_id=?",
                        (creation_request_id,),
                    ).fetchone()
                    if existing is not None:
                        con.rollback()
                        return {
                            "creation_request_id": creation_request_id,
                            "activation_id": existing["activation_id"],
                            "abort_id": existing["abort_id"],
                            "replayed": True,
                        }
                    if _utc_datetime(
                        activation["valid_until"], "valid_until"
                    ) > abort_time + timedelta(
                        seconds=PREFLIGHT_STARTUP_HORIZON_SECONDS
                    ):
                        raise BudgetAuthorityConflictError(
                            "activation registration still covers startup horizon"
                        )

                    run_con = sqlite3.connect(run_path, timeout=5)
                    run_con.row_factory = sqlite3.Row
                    try:
                        outcome = run_con.execute(
                            "SELECT outcome FROM study_creation_intent_outcomes "
                            "WHERE creation_request_id=?",
                            (creation_request_id,),
                        ).fetchone()
                        visible = run_con.execute(
                            "SELECT 1 FROM study_runs WHERE id=?",
                            (intent["preallocated_run_id"],),
                        ).fetchone()
                    finally:
                        run_con.close()
                    if visible is not None or (
                        outcome is not None
                        and outcome["outcome"] != "configuration_expired"
                    ):
                        raise BudgetAuthorityConflictError(
                            "activated Study is already promoted or terminal"
                        )
                    if con.execute(
                        "SELECT 1 FROM active_run_slots "
                        "WHERE slot_key=1 AND activation_id=?",
                        (activation["activation_id"],),
                    ).fetchone() is None:
                        raise BudgetAuthorityIntegrityError(
                            "unpromoted activation does not own the active slot"
                        )
                    if con.execute(
                        "SELECT 1 FROM budget_reservations WHERE activation_id=? "
                        "UNION ALL SELECT 1 FROM provider_attempts "
                        "WHERE activation_id=? LIMIT 1",
                        (activation["activation_id"], activation["activation_id"]),
                    ).fetchone() is not None:
                        raise BudgetAuthorityConflictError(
                            "activation with provider work cannot use creation abort"
                        )
                    gate = con.execute(
                        "SELECT * FROM run_admission_gates WHERE activation_id=?",
                        (activation["activation_id"],),
                    ).fetchone()
                    if gate is None:
                        raise BudgetAuthorityIntegrityError(
                            "activation admission gate is missing"
                        )
                    fence_payload = {
                        "activation_id": activation["activation_id"],
                        "state": "permanently_fenced",
                        "admission_epoch": int(gate["admission_epoch"]) + 1,
                        "base_admitted_watermark": gate["base_admitted_watermark"],
                        "probe_tail_watermark": gate["probe_tail_watermark"],
                        "effective_admitted_watermark": gate[
                            "effective_admitted_watermark"
                        ],
                        "watermark_frozen": 1,
                        "dispatch_kill_epoch": int(gate["dispatch_kill_epoch"]) + 1,
                    }
                    abort_id = _canonical_digest(
                        "run_activation_abort:v1",
                        {
                            "activation_id": activation["activation_id"],
                            "creation_request_id": creation_request_id,
                            "reason_code": "configuration_expired",
                        },
                    )
                    fence_event_id = _canonical_digest(
                        "budget_authority_creation_abort_fence_event:v1",
                        {"abort_id": abort_id, **fence_payload},
                    )
                    abort_payload = {
                        "abort_id": abort_id,
                        "activation_id": activation["activation_id"],
                        "creation_request_id": creation_request_id,
                        "reason_code": "configuration_expired",
                    }
                    abort_event_id = _canonical_digest(
                        "budget_authority_run_activation_aborted_event:v1",
                        abort_payload,
                    )
                    operation_id = _operation_id(
                        self._identity.scope_id,
                        AuthorityOperation(
                            "abort_expired_activation", creation_request_id
                        ),
                    )
                    drafts = (
                        (
                            fence_event_id,
                            "run_fenced",
                            _canonical_json(fence_payload),
                            fence_payload,
                        ),
                        (
                            abort_event_id,
                            "run_activation_aborted",
                            _canonical_json(abort_payload),
                            abort_payload,
                        ),
                    )
                    batch, event_rows = _build_batch(
                        self._identity, anchor, operation_id, drafts, now
                    )
                    con.execute(
                        "INSERT INTO budget_authority_event_batches("
                        "batch_id,scope_id,batch_operation_id,pre_sequence,pre_digest,"
                        "first_sequence,last_sequence,batch_count,"
                        "ordered_event_digest_set_digest,final_sequence,final_digest,"
                        "batch_digest,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        tuple(
                            batch[key]
                            for key in (
                                "batch_id", "scope_id", "batch_operation_id",
                                "pre_sequence", "pre_digest", "first_sequence",
                                "last_sequence", "batch_count",
                                "ordered_event_digest_set_digest", "final_sequence",
                                "final_digest", "batch_digest", "created_at",
                            )
                        ),
                    )
                    for event in event_rows:
                        con.execute(
                            "INSERT INTO budget_authority_events("
                            "event_id,scope_id,sequence,previous_digest,event_type,"
                            "payload_json,event_digest,batch_id,batch_operation_id,"
                            "batch_index,batch_count,created_at) "
                            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                            tuple(
                                event[key]
                                for key in (
                                    "event_id", "scope_id", "sequence",
                                    "previous_digest", "event_type", "payload_json",
                                    "event_digest", "batch_id", "batch_operation_id",
                                    "batch_index", "batch_count", "created_at",
                                )
                            ),
                        )
                    con.execute(
                        "UPDATE run_admission_gates SET state='permanently_fenced',"
                        "admission_epoch=?,watermark_frozen=1,dispatch_kill_epoch=?,"
                        "updated_at=? WHERE activation_id=?",
                        (
                            fence_payload["admission_epoch"],
                            fence_payload["dispatch_kill_epoch"],
                            now,
                            activation["activation_id"],
                        ),
                    )
                    con.execute(
                        "INSERT INTO run_activation_aborts("
                        "abort_id,creation_request_id,activation_id,fence_event_id,"
                        "abort_event_id,reason_code,created_at) "
                        "VALUES(?,?,?,?,?,'configuration_expired',?)",
                        (
                            abort_id,
                            creation_request_id,
                            activation["activation_id"],
                            fence_event_id,
                            abort_event_id,
                            now,
                        ),
                    )
                    con.execute(
                        "DELETE FROM active_run_slots WHERE slot_key=1 "
                        "AND activation_id=?",
                        (activation["activation_id"],),
                    )
                    con.commit()
                except BudgetAuthorityError:
                    if con.in_transaction:
                        con.rollback()
                    raise
                except (sqlite3.Error, TypeError, ValueError) as exc:
                    if con.in_transaction:
                        con.rollback()
                    raise BudgetAuthorityConflictError(
                        "activation abort commit conflicted"
                    ) from exc
                finally:
                    con.close()

                advanced_anchor = {
                    **anchor,
                    "event_sequence": batch["final_sequence"],
                    "event_digest": batch["final_digest"],
                    "last_batch_id": batch["batch_id"],
                    "last_batch_digest": batch["batch_digest"],
                }
                try:
                    _write_anchor(self._anchor_path, advanced_anchor)
                except Exception as exc:
                    raise BudgetAuthorityError(
                        "activation abort committed but anchor replacement failed"
                    ) from exc
                return {
                    "creation_request_id": creation_request_id,
                    "activation_id": activation["activation_id"],
                    "abort_id": abort_id,
                    "replayed": False,
                }

    def reconcile_terminal_active_run(
        self, now: str
    ) -> Mapping[str, object] | None:
        """Release the active slot only after its registered Run is terminal.

        This is the creation-path recovery seam for a prior process that reached
        a durable Run terminal state but did not finish the authority release.
        It deliberately refuses to guess through pending provider work.
        """

        released_at = _canonical_utc_timestamp(now, "now")
        discovery = _connect(self._identity.database_path)
        try:
            _verify_runtime_schema(discovery)
            discovered = discovery.execute(
                "SELECT activation.activation_id,registration.canonical_run_database_path "
                "FROM active_run_slots AS slot "
                "JOIN run_activations AS activation "
                "ON activation.activation_id=slot.activation_id "
                "JOIN run_database_preflight_registrations AS registration "
                "ON registration.registration_id=activation.registration_id "
                "WHERE slot.slot_key=1 AND slot.scope_id=?",
                (self._identity.scope_id,),
            ).fetchone()
        finally:
            discovery.close()
        if discovered is None:
            return None

        discovered_activation_id = str(discovered["activation_id"])
        run_path = Path(str(discovered["canonical_run_database_path"])).resolve()
        with creation_saga_lock(run_path):
            with _AuthorityFileLock(self._lock_path):
                con = _connect(self._identity.database_path)
                try:
                    con.execute("BEGIN IMMEDIATE")
                    _verify_runtime_schema(con)
                    anchor = _reconcile_anchor(
                        con, self._anchor_path, self._identity
                    )
                    active = con.execute(
                        "SELECT activation.*,"
                        "registration.canonical_run_database_path,"
                        "registration.canonical_path_digest AS registered_path_digest,"
                        "registration.run_database_instance_id AS registered_instance_id "
                        "FROM active_run_slots AS slot "
                        "JOIN run_activations AS activation "
                        "ON activation.activation_id=slot.activation_id "
                        "JOIN run_database_preflight_registrations AS registration "
                        "ON registration.registration_id=activation.registration_id "
                        "WHERE slot.slot_key=1 AND slot.scope_id=?",
                        (self._identity.scope_id,),
                    ).fetchone()
                    if active is None:
                        con.rollback()
                        return None
                    activation_id = str(active["activation_id"])
                    if activation_id != discovered_activation_id:
                        raise BudgetAuthorityConflictError(
                            "active Run changed during terminal reconciliation"
                        )
                    if Path(
                        str(active["canonical_run_database_path"])
                    ).resolve() != run_path or _canonical_path_digest(
                        run_path
                    ) != str(
                        active["registered_path_digest"]
                    ):
                        raise BudgetAuthorityIntegrityError(
                            "registered Run database path identity mismatch"
                        )

                    run_con = _connect_readonly(run_path)
                    try:
                        metadata_rows = run_con.execute(
                            "SELECT * FROM run_database_metadata"
                        ).fetchall()
                        if len(metadata_rows) != 1:
                            raise BudgetAuthorityIntegrityError(
                                "registered Run database metadata is missing"
                            )
                        metadata = metadata_rows[0]
                        control = run_con.execute(
                            "SELECT * FROM study_run_v5_controls "
                            "WHERE study_run_id=?",
                            (active["run_id"],),
                        ).fetchone()
                        run = run_con.execute(
                            "SELECT id,status,lease_owner,completed_at,"
                            "COALESCE(run_target_size,200) AS run_target_size "
                            "FROM study_runs WHERE id=?",
                            (active["run_id"],),
                        ).fetchone()
                        panel = run_con.execute(
                            "SELECT target_size,actual_size "
                            "FROM study_panel_snapshots WHERE study_run_id=?",
                            (active["run_id"],),
                        ).fetchone()
                    finally:
                        run_con.close()

                    if (
                        str(metadata["database_instance_id"])
                        != str(active["run_database_instance_id"])
                        or str(metadata["database_instance_id"])
                        != str(active["registered_instance_id"])
                        or str(metadata["canonical_path_digest"])
                        != str(active["canonical_run_database_path_digest"])
                        or int(metadata["schema_contract_version"]) != 5
                    ):
                        raise BudgetAuthorityIntegrityError(
                            "registered Run database identity mismatch"
                        )
                    if control is None or (
                        str(control["activation_id"]) != activation_id
                        or str(control["scope_id"]) != self._identity.scope_id
                        or str(control["run_database_instance_id"])
                        != str(active["run_database_instance_id"])
                        or str(control["authority_database_instance_id"])
                        != self._identity.database_instance_id
                        or str(control["authority_path_digest"])
                        != self._identity.canonical_path_digest
                        or str(control["config_version_digest"])
                        != str(active["config_digest"])
                    ):
                        raise BudgetAuthorityIntegrityError(
                            "Run control does not match active authority activation"
                        )
                    if (
                        run is None
                        or str(run["status"])
                        not in {"report_ready", "cancelled", "failed"}
                        or run["completed_at"] is None
                        or run["lease_owner"] is not None
                    ):
                        raise BudgetAuthorityConflictError(
                            "active Run has not reached a releasable terminal state"
                        )

                    unresolved_attempts = con.execute(
                        "SELECT COUNT(*) FROM provider_attempts AS attempt "
                        "LEFT JOIN dispatch_decisions AS dispatch "
                        "ON dispatch.attempt_id=attempt.attempt_id "
                        "LEFT JOIN settlement_decisions AS settlement "
                        "ON settlement.attempt_id=attempt.attempt_id "
                        "WHERE attempt.activation_id=? AND NOT ("
                        "dispatch.decision='no_send' OR "
                        "settlement.billing_finality='billing_terminal')",
                        (activation_id,),
                    ).fetchone()[0]
                    pending_counts = (
                        con.execute(
                            "SELECT COUNT(*) FROM dispatch_authorizations AS auth "
                            "JOIN provider_attempts AS attempt "
                            "ON attempt.attempt_id=auth.attempt_id "
                            "WHERE attempt.activation_id=? AND auth.state='claimed'",
                            (activation_id,),
                        ).fetchone()[0],
                        con.execute(
                            "SELECT COUNT(*) FROM settlement_decisions AS settlement "
                            "JOIN provider_attempts AS attempt "
                            "ON attempt.attempt_id=settlement.attempt_id "
                            "WHERE attempt.activation_id=? "
                            "AND settlement.billing_finality='billing_pending'",
                            (activation_id,),
                        ).fetchone()[0],
                        con.execute(
                            "SELECT COUNT(*) FROM reconciliation_episodes "
                            "WHERE scope_id=? AND status='open'",
                            (self._identity.scope_id,),
                        ).fetchone()[0],
                        con.execute(
                            "SELECT COUNT(*) FROM run_admission_blockers "
                            "WHERE activation_id=? AND status='open'",
                            (activation_id,),
                        ).fetchone()[0],
                        con.execute(
                            "SELECT COUNT(*) FROM circuit_probe_authorizations AS probe "
                            "JOIN provider_circuits AS circuit "
                            "ON circuit.circuit_id=probe.circuit_id "
                            "WHERE circuit.activation_id=? "
                            "AND probe.status IN ('issued','bound','send_committed')",
                            (activation_id,),
                        ).fetchone()[0],
                    )
                    if int(unresolved_attempts) or any(
                        int(value) for value in pending_counts
                    ):
                        raise BudgetAuthorityConflictError(
                            "terminal Run still has unresolved authority work"
                        )

                    gate = con.execute(
                        "SELECT * FROM run_admission_gates WHERE activation_id=?",
                        (activation_id,),
                    ).fetchone()
                    if gate is None or gate["state"] == "permanently_fenced":
                        raise BudgetAuthorityIntegrityError(
                            "active Run admission gate cannot be terminally fenced"
                        )
                    effective_bound = int(
                        con.execute(
                            "SELECT COALESCE(SUM("
                            "reserved_cost_upper_bound_microusd),0) "
                            "FROM budget_reservations WHERE activation_id=?",
                            (activation_id,),
                        ).fetchone()[0]
                    )
                    hard_cap = int(
                        self._identity.manifest["hard_tikhub_cost_microusd"]
                    )
                    if effective_bound > hard_cap:
                        raise BudgetAuthorityIntegrityError(
                            "terminal Run exceeds the immutable authority hard cap"
                        )

                    target_size = int(run["run_target_size"])
                    actual_size = int(panel["actual_size"]) if panel else 0
                    if panel is not None and int(panel["target_size"]) != target_size:
                        raise BudgetAuthorityIntegrityError(
                            "terminal Run panel target does not match Run target"
                        )
                    if target_size <= 0 or actual_size < 0 or actual_size > target_size:
                        raise BudgetAuthorityIntegrityError(
                            "terminal Run panel size is outside its contract"
                        )
                    completion_outcome = (
                        "complete_target"
                        if actual_size >= target_size
                        else "no_valid_persona"
                        if actual_size == 0
                        else "complete_limited"
                    )
                    proof_core = {
                        "scope_id": self._identity.scope_id,
                        "activation_id": activation_id,
                        "completion_outcome": completion_outcome,
                        "effective_committed_upper_bound_microusd": effective_bound,
                    }
                    proof_digest = _canonical_digest(
                        "budget_completion_proof_digest:v1", proof_core
                    )
                    proof_id = _canonical_digest(
                        "budget_completion_proof:v1",
                        {**proof_core, "proof_digest": proof_digest},
                    )
                    release_id = _canonical_digest(
                        "run_release_projection:v1",
                        {"activation_id": activation_id, "proof_id": proof_id},
                    )
                    fence_payload = {
                        "activation_id": activation_id,
                        "state": "permanently_fenced",
                        "admission_epoch": int(gate["admission_epoch"]) + 1,
                        "base_admitted_watermark": gate["base_admitted_watermark"],
                        "probe_tail_watermark": gate["probe_tail_watermark"],
                        "effective_admitted_watermark": gate[
                            "effective_admitted_watermark"
                        ],
                        "watermark_frozen": 1,
                        "dispatch_kill_epoch": int(gate["dispatch_kill_epoch"]) + 1,
                    }
                    proof_payload = {
                        **proof_core,
                        "proof_id": proof_id,
                        "proof_digest": proof_digest,
                    }
                    release_payload = {
                        "activation_id": activation_id,
                        "release_id": release_id,
                        "terminal_proof_kind": "budget_completion_proof",
                        "terminal_proof_identity": proof_id,
                    }
                    fence_event_id = _canonical_digest(
                        "budget_authority_terminal_fence_event:v1", fence_payload
                    )
                    proof_event_id = _canonical_digest(
                        "budget_authority_run_budget_drained_event:v1", proof_payload
                    )
                    release_event_id = _canonical_digest(
                        "budget_authority_run_released_event:v1", release_payload
                    )
                    operation_id = _operation_id(
                        self._identity.scope_id,
                        AuthorityOperation(
                            "reconcile_terminal_active_run", activation_id
                        ),
                    )
                    drafts = tuple(
                        (
                            event_id,
                            event_type,
                            _canonical_json(payload),
                            payload,
                        )
                        for event_id, event_type, payload in (
                            (fence_event_id, "run_fenced", fence_payload),
                            (proof_event_id, "run_budget_drained", proof_payload),
                            (release_event_id, "run_released", release_payload),
                        )
                    )
                    batch, event_rows = _build_batch(
                        self._identity,
                        anchor,
                        operation_id,
                        drafts,
                        released_at,
                    )
                    con.execute(
                        "INSERT INTO budget_authority_event_batches("
                        "batch_id,scope_id,batch_operation_id,pre_sequence,pre_digest,"
                        "first_sequence,last_sequence,batch_count,"
                        "ordered_event_digest_set_digest,final_sequence,final_digest,"
                        "batch_digest,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        tuple(
                            batch[key]
                            for key in (
                                "batch_id", "scope_id", "batch_operation_id",
                                "pre_sequence", "pre_digest", "first_sequence",
                                "last_sequence", "batch_count",
                                "ordered_event_digest_set_digest", "final_sequence",
                                "final_digest", "batch_digest", "created_at",
                            )
                        ),
                    )
                    for event in event_rows:
                        con.execute(
                            "INSERT INTO budget_authority_events("
                            "event_id,scope_id,sequence,previous_digest,event_type,"
                            "payload_json,event_digest,batch_id,batch_operation_id,"
                            "batch_index,batch_count,created_at) "
                            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                            tuple(
                                event[key]
                                for key in (
                                    "event_id", "scope_id", "sequence",
                                    "previous_digest", "event_type", "payload_json",
                                    "event_digest", "batch_id", "batch_operation_id",
                                    "batch_index", "batch_count", "created_at",
                                )
                            ),
                        )
                    changed = con.execute(
                        "UPDATE run_admission_gates "
                        "SET state='permanently_fenced',admission_epoch=?,"
                        "watermark_frozen=1,dispatch_kill_epoch=?,updated_at=? "
                        "WHERE activation_id=? AND state<>'permanently_fenced'",
                        (
                            fence_payload["admission_epoch"],
                            fence_payload["dispatch_kill_epoch"],
                            released_at,
                            activation_id,
                        ),
                    ).rowcount
                    if changed != 1:
                        raise BudgetAuthorityConflictError(
                            "terminal Run fence lost its compare-and-swap"
                        )
                    con.execute(
                        "INSERT INTO budget_completion_proofs("
                        "proof_id,scope_id,activation_id,completion_outcome,"
                        "effective_committed_upper_bound_microusd,proof_event_id,"
                        "proof_digest,created_at) VALUES(?,?,?,?,?,?,?,?)",
                        (
                            proof_id,
                            self._identity.scope_id,
                            activation_id,
                            completion_outcome,
                            effective_bound,
                            proof_event_id,
                            proof_digest,
                            released_at,
                        ),
                    )
                    con.execute(
                        "INSERT INTO run_release_projections("
                        "release_id,activation_id,proof_id,release_event_id,"
                        "terminal_proof_kind,terminal_proof_identity,created_at) "
                        "VALUES(?,?,?,?,'budget_completion_proof',?,?)",
                        (
                            release_id,
                            activation_id,
                            proof_id,
                            release_event_id,
                            proof_id,
                            released_at,
                        ),
                    )
                    deleted = con.execute(
                        "DELETE FROM active_run_slots "
                        "WHERE slot_key=1 AND scope_id=? AND activation_id=?",
                        (self._identity.scope_id, activation_id),
                    ).rowcount
                    if deleted != 1:
                        raise BudgetAuthorityConflictError(
                            "terminal Run release lost its active slot"
                        )
                    con.commit()
                except BudgetAuthorityError:
                    if con.in_transaction:
                        con.rollback()
                    raise
                except (sqlite3.Error, TypeError, ValueError) as exc:
                    if con.in_transaction:
                        con.rollback()
                    raise BudgetAuthorityConflictError(
                        "terminal Run reconciliation conflicted"
                    ) from exc
                finally:
                    con.close()

                advanced_anchor = {
                    **anchor,
                    "event_sequence": batch["final_sequence"],
                    "event_digest": batch["final_digest"],
                    "last_batch_id": batch["batch_id"],
                    "last_batch_digest": batch["batch_digest"],
                }
                try:
                    _write_anchor(self._anchor_path, advanced_anchor)
                except Exception as exc:
                    raise BudgetAuthorityError(
                        "terminal release committed but anchor replacement failed"
                    ) from exc
                return {
                    "activation_id": activation_id,
                    "proof_id": proof_id,
                    "release_id": release_id,
                    "completion_outcome": completion_outcome,
                    "replayed": False,
                }

    def release_run(self, release_id: str, now: str) -> Mapping[str, object]:
        _require_text(release_id, "release_id")
        with _AuthorityFileLock(self._lock_path):
            con = _connect(self._identity.database_path)
            try:
                con.execute("BEGIN")
                _verify_runtime_schema(con)
                _, _, ahead = _inspect_anchor(
                    con, self._anchor_path, self._identity
                )
                existing = con.execute(
                    "SELECT * FROM run_release_projections WHERE release_id=?",
                    (release_id,),
                ).fetchone()
                con.rollback()
                if existing is not None:
                    if ahead:
                        raise BudgetAuthorityIntegrityError(
                            "budget authority anchor recovery is required"
                        )
                    return dict(existing)
            finally:
                con.close()
        raise BudgetAuthorityError(f"unknown run release: {release_id}")


def verify_activation_receipt(
    run_database_path: str | Path,
    creation_request_id: str,
    activation_receipt_id: str,
    now: str,
) -> Mapping[str, object]:
    """Verify a Run-local receipt against the immutable anchored authority chain.

    The check is read-only on both databases and never repairs an authority
    anchor.  A committed-but-unanchored activation therefore cannot be
    promoted merely by calling this verifier.
    """

    _require_text(creation_request_id, "creation_request_id")
    _require_text(activation_receipt_id, "activation_receipt_id")
    verification_time = _utc_datetime(now, "now")
    run_path = Path(run_database_path).resolve()
    run_con = _connect_readonly(run_path)
    try:
        run_con.execute("BEGIN")
        row = run_con.execute(
            "SELECT receipt.*,intent.run_database_instance_id,"
            "intent.run_database_path,intent.run_database_path_digest,"
            "intent.preflight_registration_id,intent.config_digest AS intent_config_digest,"
            "intent.preallocated_run_id AS intent_run_id "
            "FROM study_activation_receipt_imports AS receipt "
            "JOIN study_creation_intents AS intent "
            "ON intent.creation_request_id=receipt.creation_request_id "
            "WHERE receipt.activation_receipt_id=?",
            (activation_receipt_id,),
        ).fetchone()
        if row is None:
            raise LookupError("activation receipt not found")
        receipt = dict(row)
        if receipt["creation_request_id"] != creation_request_id:
            raise ValueError("activation receipt belongs to another intent")
        if (
            receipt["intent_run_id"] != receipt["preallocated_run_id"]
            or receipt["preflight_registration_id"] != receipt["registration_id"]
            or receipt["intent_config_digest"] != receipt["config_digest"]
            or receipt["run_database_path"] != _canonical_path(run_path)
            or receipt["run_database_path_digest"] != _canonical_path_digest(run_path)
        ):
            raise BudgetAuthorityIntegrityError(
                "activation receipt Run identity mismatch"
            )
        run_con.rollback()
    finally:
        run_con.close()

    manifest = {
        "database_instance_id": receipt["authority_database_instance_id"],
        "live_budget_scope_id": receipt["scope_id"],
        "canonical_database_path": receipt["authority_database_path"],
        "hard_tikhub_cost_microusd": 7_000_000,
        "currency": "USD",
        "provider_spend_guard_mode": "certified_request_maximum",
    }
    identity = _identity_from_manifest(manifest)
    if identity.canonical_path_digest != receipt["authority_path_digest"]:
        raise BudgetAuthorityIntegrityError(
            "activation receipt authority path mismatch"
        )
    anchor_path = identity.database_path.with_name(
        "live-budget-authority.anchor.json"
    )
    lock_path = identity.database_path.with_name("authority-anchor.lock")
    with _AuthorityFileLock(lock_path):
        con = _connect(identity.database_path)
        try:
            con.execute("BEGIN")
            _verify_runtime_schema(con)
            anchor, _chain, ahead = _inspect_anchor(con, anchor_path, identity)
            if ahead:
                raise BudgetAuthorityIntegrityError(
                    "activation receipt authority event is not anchored"
                )
            activation = con.execute(
                "SELECT activation.*,event.sequence,event.event_digest,"
                "event.payload_json,event.batch_id,batch.batch_digest "
                "FROM run_activations AS activation "
                "JOIN budget_authority_events AS event "
                "ON event.event_id=activation.activated_event_id "
                "JOIN budget_authority_event_batches AS batch "
                "ON batch.batch_id=event.batch_id "
                "JOIN active_run_slots AS slot "
                "ON slot.activation_id=activation.activation_id "
                "AND slot.scope_id=activation.scope_id "
                "JOIN run_admission_gates AS gate "
                "ON gate.activation_id=activation.activation_id "
                "WHERE activation.activation_receipt_id=?",
                (activation_receipt_id,),
            ).fetchone()
            registration = con.execute(
                "SELECT * FROM run_database_preflight_registrations "
                "WHERE registration_id=?",
                (receipt["registration_id"],),
            ).fetchone()
            if activation is None or registration is None:
                raise BudgetAuthorityIntegrityError(
                    "activation receipt authority projection is missing"
                )
            proof = _verify_preflight_registration(
                con, identity, registration, verification_time
            )
            try:
                payload = json.loads(str(activation["payload_json"]))
            except (TypeError, ValueError, json.JSONDecodeError) as exc:
                raise BudgetAuthorityIntegrityError(
                    "activation event payload is invalid"
                ) from exc
            expected = {
                **_preflight_binding(proof),
                "activation_id": receipt["activation_id"],
                "activation_receipt_id": activation_receipt_id,
                "config_digest": receipt["config_digest"],
                "creation_request_id": creation_request_id,
                "registration_id": receipt["registration_id"],
                "run_id": receipt["preallocated_run_id"],
            }
            if (
                payload != expected
                or activation["creation_request_id"] != creation_request_id
                or activation["activation_id"] != receipt["activation_id"]
                or activation["run_id"] != receipt["preallocated_run_id"]
                or activation["registration_id"] != receipt["registration_id"]
                or activation["run_database_instance_id"]
                != receipt["run_database_instance_id"]
                or activation["canonical_run_database_path_digest"]
                != receipt["run_database_path_digest"]
                or activation["config_digest"] != receipt["config_digest"]
                or activation["valid_until"] != receipt["valid_until"]
                or activation["activated_event_id"] != receipt["authority_event_id"]
                or activation["sequence"] != receipt["authority_event_sequence"]
                or activation["event_digest"] != receipt["authority_event_digest"]
                or activation["batch_id"] != receipt["authority_batch_id"]
                or activation["batch_digest"] != receipt["authority_batch_digest"]
                or int(anchor["event_sequence"])
                < int(receipt["authority_event_sequence"])
                or registration["scope_id"] != receipt["scope_id"]
                or registration["run_database_instance_id"]
                != receipt["run_database_instance_id"]
                or registration["canonical_path_digest"]
                != receipt["run_database_path_digest"]
                or registration["config_digest"] != receipt["config_digest"]
                or registration["valid_until"] != receipt["valid_until"]
                or any(
                    receipt[key] != value
                    for key, value in _preflight_binding(proof).items()
                )
            ):
                raise BudgetAuthorityIntegrityError(
                    "activation receipt authority identity mismatch"
                )
            batch = {
                "batch_id": activation["batch_id"],
                "batch_digest": activation["batch_digest"],
            }
            event = {
                "event_id": activation["activated_event_id"],
                "sequence": activation["sequence"],
                "event_digest": activation["event_digest"],
            }
            core = _activation_receipt_core(
                identity,
                registration,
                proof,
                receipt,
                str(receipt["activation_id"]),
                activation_receipt_id,
                event,
                batch,
            )
            if (
                _canonical_digest(
                    "study_activation_receipt_import:v1", core
                )
                != receipt["receipt_core_digest"]
            ):
                raise BudgetAuthorityIntegrityError(
                    "activation receipt digest mismatch"
                )
            con.rollback()
        finally:
            con.close()
    return {
        **_preflight_binding(proof),
        "activation_id": receipt["activation_id"],
        "activation_receipt_id": activation_receipt_id,
        "authority_database_instance_id": receipt[
            "authority_database_instance_id"
        ],
        "authority_path_digest": receipt["authority_path_digest"],
        "config_digest": receipt["config_digest"],
        "creation_request_id": creation_request_id,
        "registration_id": receipt["registration_id"],
        "run_database_instance_id": receipt["run_database_instance_id"],
        "run_id": receipt["preallocated_run_id"],
        "scope_id": receipt["scope_id"],
    }
