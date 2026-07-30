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
from pathlib import Path
from typing import Any, Mapping, Sequence

from .budget_schema import _validate_authority_schema, initialize_budget_authority


_AUTHORITY_SCHEMA_VERSION = 1
_ANCHOR_FORMAT_VERSION = 1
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


class BudgetAuthority:
    """Owner facade for one fixed live budget authority."""

    def __init__(self, identity: _AuthorityIdentity) -> None:
        self._identity = identity
        self._anchor_path = identity.database_path.with_name(
            "live-budget-authority.anchor.json"
        )
        self._lock_path = identity.database_path.with_name("authority-anchor.lock")

    @classmethod
    def open_verified(
        cls, manifest: Mapping[str, object], now: str
    ) -> "BudgetAuthority":
        identity = _identity_from_manifest(manifest)
        authority = cls(identity)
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
        with _AuthorityFileLock(self._lock_path):
            con = _connect(self._identity.database_path)
            try:
                con.execute("BEGIN")
                _verify_runtime_schema(con)
                _inspect_anchor(con, self._anchor_path, self._identity)
                dangling = con.execute(
                    """
                    SELECT event.event_id
                    FROM budget_authority_events AS event
                    LEFT JOIN run_activations AS activation
                      ON activation.activated_event_id=event.event_id
                    WHERE event.event_type='run_activated'
                      AND activation.activation_id IS NULL
                    LIMIT 1
                    """
                ).fetchone()
                con.rollback()
                if dangling is not None:
                    raise BudgetAuthorityIntegrityError(
                        "precommitted activation event cannot be consumed later"
                    )
            finally:
                con.close()
        raise BudgetAuthorityError(
            f"unknown study creation request: {creation_request_id}"
        )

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
