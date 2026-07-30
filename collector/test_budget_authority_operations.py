# -*- coding: utf-8 -*-
"""Budget authority owner/anchor contract tests.

Run with::

    python test_budget_authority_operations.py

This suite deliberately owns no provider doubles and never opens a real Run DB.
It specifies the cross-process authority owner before the implementation exists.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import multiprocessing
import os
import queue
import shutil
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any, Mapping, Sequence
from unittest import mock

import research.budget_authority as budget_authority_module
from research.budget_authority import (
    AuthorityEventDraft,
    AuthorityOperation,
    BudgetAuthority,
    BudgetAuthorityConflictError,
    BudgetAuthorityError,
    BudgetAuthorityIntegrityError,
)


NOW = "2026-07-30T01:00:00.000000Z"
LATER = "2026-07-30T02:00:00.000000Z"

ANCHOR_KEYS = {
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

SNAPSHOT_TABLES = (
    "budget_authority_event_batches",
    "budget_authority_events",
    "budget_authority_event_consumptions",
    "run_activations",
    "active_run_slots",
    "run_admission_gates",
    "run_release_projections",
)

PROJECTION_EVENT_TYPES = (
    (
        "run_activated",
        {
            "activation_id": "activation-precommitted",
            "run_id": "run-precommitted",
            "registration_id": "registration-precommitted",
        },
    ),
    (
        "run_released",
        {
            "activation_id": "activation-precommitted",
            "release_id": "release-precommitted",
            "terminal_proof_kind": "budget_completion_proof",
            "terminal_proof_identity": "proof-precommitted",
        },
    ),
    (
        "reconciliation_required",
        {
            "scope_id": "live-scope-1",
            "scope_integrity": "reconciliation_required",
            "scope_lifecycle": "open",
        },
    ),
)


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


def _manifest_core(manifest: Mapping[str, object]) -> dict[str, object]:
    return {
        "canonical_database_path": _canonical_path(
            Path(str(manifest["canonical_database_path"]))
        ),
        "currency": manifest["currency"],
        "database_instance_id": manifest["database_instance_id"],
        "hard_tikhub_cost_microusd": manifest["hard_tikhub_cost_microusd"],
        "live_budget_scope_id": manifest["live_budget_scope_id"],
        "provider_spend_guard_mode": manifest["provider_spend_guard_mode"],
    }


def _operation_id(scope_id: str, operation: AuthorityOperation) -> str:
    return _canonical_digest(
        "budget_authority_batch_operation:v1",
        {
            "operation_identity": operation.identity,
            "operation_kind": operation.kind,
            "scope_id": scope_id,
        },
    )


def _build_batch(
    *,
    manifest: Mapping[str, object],
    anchor: Mapping[str, object],
    operation: AuthorityOperation,
    events: Sequence[AuthorityEventDraft],
    now: str,
) -> dict[str, object]:
    """Independently derive the literal rows expected from the public contract."""

    scope_id = str(manifest["live_budget_scope_id"])
    database_instance_id = str(manifest["database_instance_id"])
    operation_id = _operation_id(scope_id, operation)
    pre_sequence = int(anchor["event_sequence"])
    previous_digest = str(anchor["event_digest"])
    batch_count = len(events)
    event_rows: list[dict[str, object]] = []

    for index, draft in enumerate(events):
        event_core = {
            "authority_schema_version": 1,
            "batch_count": batch_count,
            "batch_index": index,
            "batch_operation_id": operation_id,
            "created_at": now,
            "database_instance_id": database_instance_id,
            "event_id": draft.event_id,
            "event_type": draft.event_type,
            "payload": draft.payload,
            "previous_digest": previous_digest,
            "scope_id": scope_id,
            "sequence": pre_sequence + index + 1,
        }
        event_digest = _canonical_digest(
            "budget_authority_event:v1", event_core
        )
        event_rows.append(
            {
                **event_core,
                "event_digest": event_digest,
                "payload_json": _canonical_json(draft.payload),
            }
        )
        previous_digest = event_digest

    event_digests = [str(row["event_digest"]) for row in event_rows]
    ordered_digest = _canonical_digest(
        "budget_authority_ordered_event_digest_set:v1",
        {"event_digests": event_digests},
    )
    batch_core = {
        "batch_count": batch_count,
        "batch_operation_id": operation_id,
        "database_instance_id": database_instance_id,
        "final_digest": event_digests[-1],
        "final_sequence": pre_sequence + batch_count,
        "first_sequence": pre_sequence + 1,
        "last_sequence": pre_sequence + batch_count,
        "ordered_event_digest_set_digest": ordered_digest,
        "pre_digest": str(anchor["event_digest"]),
        "pre_sequence": pre_sequence,
        "scope_id": scope_id,
    }
    batch_id = _canonical_digest(
        "budget_authority_event_batch:v1", batch_core
    )
    batch_digest = _canonical_digest(
        "budget_authority_event_batch_record:v1",
        {**batch_core, "batch_id": batch_id, "created_at": now},
    )
    for row in event_rows:
        row["batch_id"] = batch_id

    return {
        "batch": {
            **batch_core,
            "batch_id": batch_id,
            "batch_digest": batch_digest,
            "created_at": now,
        },
        "events": tuple(event_rows),
    }


def _anchor_after_batch(
    anchor: Mapping[str, object], built: Mapping[str, object]
) -> dict[str, object]:
    batch = dict(built["batch"])
    return {
        **anchor,
        "event_sequence": batch["final_sequence"],
        "event_digest": batch["final_digest"],
        "last_batch_id": batch["batch_id"],
        "last_batch_digest": batch["batch_digest"],
    }


def _raw_insert_batch(
    path: Path,
    built: Mapping[str, object],
    *,
    event_limit: int | None = None,
) -> None:
    """Simulate a committed SQLite batch without touching the anchor file."""

    batch = dict(built["batch"])
    event_rows = tuple(built["events"])
    if event_limit is not None:
        event_rows = event_rows[:event_limit]

    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("BEGIN IMMEDIATE")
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
    finally:
        con.close()


def _spawn_append(
    manifest: Mapping[str, object],
    operation_identity: str,
    event_id: str,
    start: multiprocessing.synchronize.Event,
    results: multiprocessing.queues.Queue,
) -> None:
    """Top-level target required by Windows' spawn start method."""

    try:
        authority = BudgetAuthority.open_verified(manifest, NOW)
        if not start.wait(10):
            results.put(("error", operation_identity, "start timeout"))
            return
        authority.append_event_batch(
            AuthorityOperation("audit_marker", operation_identity),
            (
                AuthorityEventDraft(
                    event_id,
                    "audit_marker",
                    {"operation_identity": operation_identity},
                ),
            ),
            LATER,
        )
        results.put(("ok", operation_identity, ""))
    except BaseException as exc:  # pragma: no cover - reported to parent
        results.put(("error", operation_identity, repr(exc)))


class BudgetAuthorityOperationsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.authority_path = (
            Path(self.temp_dir.name) / "live-budget-authority.sqlite"
        ).resolve()
        self.anchor_path = self.authority_path.with_name(
            "live-budget-authority.anchor.json"
        )
        self.lock_path = self.authority_path.with_name("authority-anchor.lock")
        self.manifest = {
            "database_instance_id": "authority-instance-1",
            "live_budget_scope_id": "live-scope-1",
            "canonical_database_path": str(self.authority_path),
            "hard_tikhub_cost_microusd": 7_000_000,
            "currency": "USD",
            "provider_spend_guard_mode": "certified_request_maximum",
        }

    def _open(self, *, manifest: Mapping[str, object] | None = None):
        return BudgetAuthority.open_verified(manifest or self.manifest, NOW)

    def _read_anchor(self, path: Path | None = None) -> dict[str, object]:
        anchor_path = path or self.anchor_path
        return json.loads(anchor_path.read_text(encoding="utf-8"))

    def _write_anchor(self, anchor: Mapping[str, object]) -> None:
        self.anchor_path.write_bytes(_canonical_json(anchor).encode("utf-8"))

    def _snapshot(self) -> tuple[object, ...]:
        con = sqlite3.connect(self.authority_path)
        try:
            rows = []
            for table in SNAPSHOT_TABLES:
                rows.append(
                    (
                        table,
                        tuple(
                            con.execute(
                                f"SELECT * FROM {table} ORDER BY rowid"
                            ).fetchall()
                        ),
                    )
                )
        finally:
            con.close()
        anchor_bytes = (
            self.anchor_path.read_bytes() if self.anchor_path.exists() else None
        )
        anchor_mtime = (
            self.anchor_path.stat().st_mtime_ns
            if self.anchor_path.exists()
            else None
        )
        return tuple(rows), anchor_bytes, anchor_mtime

    def _append_marker(
        self,
        authority: BudgetAuthority,
        identity: str,
        *,
        event_id: str | None = None,
        payload: Mapping[str, object] | None = None,
        now: str = NOW,
    ):
        return authority.append_event_batch(
            AuthorityOperation("audit_marker", identity),
            (
                AuthorityEventDraft(
                    event_id or f"event-{identity}",
                    "audit_marker",
                    payload or {"identity": identity},
                ),
            ),
            now,
        )

    def _drop_required_trigger(self) -> None:
        con = sqlite3.connect(self.authority_path)
        try:
            con.execute("DROP TRIGGER budget_authority_events_no_update")
            con.commit()
        finally:
            con.close()

    def _insert_unanchored_marker(self, identity: str) -> None:
        pre_anchor = self._read_anchor()
        built = _build_batch(
            manifest=self.manifest,
            anchor=pre_anchor,
            operation=AuthorityOperation("audit_marker", identity),
            events=(
                AuthorityEventDraft(
                    f"event-{identity}", "audit_marker", {"identity": identity}
                ),
            ),
            now=NOW,
        )
        _raw_insert_batch(self.authority_path, built)

    def test_open_creates_strict_genesis_anchor_and_reopen_is_idempotent(self):
        self._open()

        anchor = self._read_anchor()
        path_digest = _canonical_path_digest(self.authority_path)
        manifest_digest = _canonical_digest(
            "budget_authority_manifest:v1", _manifest_core(self.manifest)
        )
        genesis = _canonical_digest(
            "budget_authority_event_chain_genesis:v1",
            {
                "authority_manifest_digest": manifest_digest,
                "authority_schema_version": 1,
                "canonical_path_digest": path_digest,
                "database_instance_id": "authority-instance-1",
                "scope_id": "live-scope-1",
            },
        )
        self.assertEqual(ANCHOR_KEYS, set(anchor))
        self.assertEqual(1, anchor["anchor_format_version"])
        self.assertEqual(1, anchor["authority_schema_version"])
        self.assertEqual(path_digest, anchor["canonical_path_digest"])
        self.assertEqual(manifest_digest, anchor["authority_manifest_digest"])
        self.assertEqual(0, anchor["event_sequence"])
        self.assertEqual(genesis, anchor["event_digest"])
        self.assertIsNone(anchor["last_batch_id"])
        self.assertIsNone(anchor["last_batch_digest"])
        self.assertEqual(
            _canonical_json(anchor).encode("utf-8"), self.anchor_path.read_bytes()
        )
        self.assertTrue(self.lock_path.exists())

        before = self._snapshot()
        BudgetAuthority.open_verified(self.manifest, LATER)
        self.assertEqual(before, self._snapshot())

    def test_open_rejects_manifest_identity_or_budget_drift_without_writing(self):
        self._open()
        replacements = {
            "database_instance_id": "authority-instance-other",
            "live_budget_scope_id": "live-scope-other",
            "hard_tikhub_cost_microusd": 6_999_999,
            "currency": "EUR",
            "provider_spend_guard_mode": "estimated_cost",
        }
        for key, wrong_value in replacements.items():
            with self.subTest(key=key):
                manifest = dict(self.manifest)
                manifest[key] = wrong_value
                before = self._snapshot()
                with self.assertRaises(BudgetAuthorityIntegrityError):
                    BudgetAuthority.open_verified(manifest, LATER)
                self.assertEqual(before, self._snapshot())

    def test_copied_authority_database_is_rejected_at_a_new_path(self):
        self._open()
        copy_dir = Path(self.temp_dir.name) / "copied"
        copy_dir.mkdir()
        copied_db = (copy_dir / self.authority_path.name).resolve()
        copied_anchor = copy_dir / self.anchor_path.name
        source = sqlite3.connect(self.authority_path)
        target = sqlite3.connect(copied_db)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
        shutil.copy2(self.anchor_path, copied_anchor)
        copied_manifest = dict(self.manifest)
        copied_manifest["canonical_database_path"] = str(copied_db)
        before_db = copied_db.read_bytes()
        before_anchor = copied_anchor.read_bytes()

        with self.assertRaises(BudgetAuthorityIntegrityError):
            BudgetAuthority.open_verified(copied_manifest, LATER)

        self.assertEqual(before_db, copied_db.read_bytes())
        self.assertEqual(before_anchor, copied_anchor.read_bytes())

    def test_missing_anchor_is_recreated_only_when_the_event_chain_is_empty(self):
        authority = self._open()
        original_genesis = self._read_anchor()
        self.anchor_path.unlink()

        BudgetAuthority.open_verified(self.manifest, LATER)
        self.assertEqual(original_genesis, self._read_anchor())

        self._append_marker(authority, "nonempty-chain")
        self.anchor_path.unlink()
        before = self._snapshot()
        with self.assertRaises(BudgetAuthorityIntegrityError):
            BudgetAuthority.open_verified(self.manifest, LATER)
        self.assertEqual(before, self._snapshot())

    def test_single_event_uses_the_canonical_event_and_batch_formulas(self):
        authority = self._open()
        pre_anchor = self._read_anchor()
        operation = AuthorityOperation("audit_marker", "single")
        event = AuthorityEventDraft(
            "event-single",
            "audit_marker",
            {"中文": "值", "count": 1},
        )
        expected = _build_batch(
            manifest=self.manifest,
            anchor=pre_anchor,
            operation=operation,
            events=(event,),
            now=NOW,
        )

        authority.append_event_batch(operation, (event,), NOW)

        con = sqlite3.connect(self.authority_path)
        con.row_factory = sqlite3.Row
        try:
            event_row = dict(
                con.execute(
                    "SELECT * FROM budget_authority_events WHERE event_id=?",
                    (event.event_id,),
                ).fetchone()
            )
            batch_row = dict(
                con.execute(
                    "SELECT * FROM budget_authority_event_batches"
                ).fetchone()
            )
        finally:
            con.close()
        expected_event = dict(expected["events"][0])
        expected_event.pop("authority_schema_version")
        expected_event.pop("database_instance_id")
        expected_event.pop("payload")
        self.assertEqual(expected_event, event_row)
        expected_batch = dict(expected["batch"])
        expected_batch.pop("database_instance_id")
        self.assertEqual(expected_batch, batch_row)
        self.assertEqual(
            _anchor_after_batch(pre_anchor, expected), self._read_anchor()
        )

    def test_mapping_key_order_replays_the_same_batch_without_writes(self):
        authority = self._open()
        operation = AuthorityOperation("audit_marker", "mapping-order")
        authority.append_event_batch(
            operation,
            (
                AuthorityEventDraft(
                    "event-mapping-order",
                    "audit_marker",
                    {"b": 2, "a": 1},
                ),
            ),
            NOW,
        )
        before = self._snapshot()

        authority.append_event_batch(
            operation,
            (
                AuthorityEventDraft(
                    "event-mapping-order",
                    "audit_marker",
                    {"a": 1, "b": 2},
                ),
            ),
            LATER,
        )

        self.assertEqual(before, self._snapshot())

    def test_same_operation_with_different_payload_is_a_zero_write_conflict(self):
        authority = self._open()
        self._append_marker(authority, "payload-conflict", payload={"value": 1})
        before = self._snapshot()

        with self.assertRaises(BudgetAuthorityConflictError):
            self._append_marker(
                authority,
                "payload-conflict",
                payload={"value": 2},
                now=LATER,
            )

        self.assertEqual(before, self._snapshot())

    def test_multi_event_batch_is_ordered_contiguous_and_has_one_batch(self):
        authority = self._open()
        operation = AuthorityOperation("audit_marker", "multi")
        events = (
            AuthorityEventDraft("event-multi-1", "audit_marker", {"ordinal": 1}),
            AuthorityEventDraft("event-multi-2", "audit_marker", {"ordinal": 2}),
            AuthorityEventDraft("event-multi-3", "audit_marker", {"ordinal": 3}),
        )

        authority.append_event_batch(operation, events, NOW)

        con = sqlite3.connect(self.authority_path)
        try:
            rows = con.execute(
                """
                SELECT sequence,previous_digest,event_digest,batch_index,batch_count
                FROM budget_authority_events ORDER BY sequence
                """
            ).fetchall()
            batch_count = con.execute(
                "SELECT COUNT(*) FROM budget_authority_event_batches"
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(1, batch_count)
        self.assertEqual([1, 2, 3], [row[0] for row in rows])
        self.assertEqual([0, 1, 2], [row[3] for row in rows])
        self.assertEqual([3, 3, 3], [row[4] for row in rows])
        self.assertEqual(rows[0][2], rows[1][1])
        self.assertEqual(rows[1][2], rows[2][1])
        self.assertEqual(3, self._read_anchor()["event_sequence"])

    def test_invalid_second_event_leaves_no_partial_batch_or_anchor_advance(self):
        authority = self._open()
        before = self._snapshot()
        events = (
            AuthorityEventDraft("event-valid", "audit_marker", {"value": 1}),
            AuthorityEventDraft("event-invalid", "audit_marker", {"value": object()}),
        )

        with self.assertRaises(BudgetAuthorityError):
            authority.append_event_batch(
                AuthorityOperation("audit_marker", "invalid-second"),
                events,
                NOW,
            )

        self.assertEqual(before, self._snapshot())

    def test_nested_mutable_payload_is_deep_frozen_before_waiting_for_lock(self):
        authority = self._open()
        nested = {"state": "before", "items": [{"value": 1}]}
        payload = {"nested": nested}
        errors: list[BaseException] = []
        serialized = threading.Event()
        canonical_json = budget_authority_module._canonical_json

        def canonical_json_with_signal(value: Any) -> str:
            result = canonical_json(value)
            if isinstance(value, dict) and "nested" in value:
                serialized.set()
            return result

        def append_while_blocked() -> None:
            try:
                authority.append_event_batch(
                    AuthorityOperation("audit_marker", "deep-freeze"),
                    (
                        AuthorityEventDraft(
                            "event-deep-freeze", "audit_marker", payload
                        ),
                    ),
                    NOW,
                )
            except BaseException as exc:  # pragma: no cover - asserted below
                errors.append(exc)

        with budget_authority_module._AuthorityFileLock(self.lock_path):
            with mock.patch.object(
                budget_authority_module,
                "_canonical_json",
                side_effect=canonical_json_with_signal,
            ):
                writer = threading.Thread(target=append_while_blocked)
                writer.start()
                self.assertTrue(serialized.wait(2))
                nested["state"] = "after"
                nested["items"][0]["value"] = 2
        writer.join(timeout=5)

        self.assertFalse(writer.is_alive())
        self.assertEqual([], errors)
        con = sqlite3.connect(self.authority_path)
        try:
            payload_json = con.execute(
                """
                SELECT payload_json FROM budget_authority_events
                WHERE event_id='event-deep-freeze'
                """
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(
            '{"nested":{"items":[{"value":1}],"state":"before"}}',
            payload_json,
        )
        authority.verify_anchor()

    def test_append_revalidates_canonical_schema_before_any_write(self):
        authority = self._open()
        self._drop_required_trigger()
        before = self._snapshot()

        with self.assertRaises(BudgetAuthorityIntegrityError):
            self._append_marker(authority, "schema-drift-append")

        self.assertEqual(before, self._snapshot())

    def test_verify_revalidates_canonical_schema_before_anchor_repair(self):
        authority = self._open()
        self._insert_unanchored_marker("schema-drift-verify")
        self._drop_required_trigger()
        before = self._snapshot()

        with self.assertRaises(BudgetAuthorityIntegrityError):
            authority.verify_anchor()

        self.assertEqual(before, self._snapshot())

    def test_activate_revalidates_canonical_schema_before_id_lookup(self):
        authority = self._open()
        self._drop_required_trigger()
        before = self._snapshot()

        with self.assertRaises(BudgetAuthorityIntegrityError):
            authority.activate_run("creation-unknown", LATER)

        self.assertEqual(before, self._snapshot())

    def test_release_revalidates_canonical_schema_before_id_lookup(self):
        authority = self._open()
        self._drop_required_trigger()
        before = self._snapshot()

        with self.assertRaises(BudgetAuthorityIntegrityError):
            authority.release_run("release-unknown", LATER)

        self.assertEqual(before, self._snapshot())

    def test_generic_append_rejects_projection_bearing_event_types_atomically(self):
        authority = self._open()
        for index, (event_type, payload) in enumerate(PROJECTION_EVENT_TYPES):
            with self.subTest(event_type=event_type):
                before = self._snapshot()
                with self.assertRaises(BudgetAuthorityError):
                    authority.append_event_batch(
                        AuthorityOperation(event_type, f"projection-{index}"),
                        (
                            AuthorityEventDraft(
                                f"event-projection-{index}", event_type, payload
                            ),
                        ),
                        NOW,
                    )
                self.assertEqual(before, self._snapshot())

    def test_precommitted_activation_event_cannot_be_consumed_later(self):
        authority = self._open()
        pre_anchor = self._read_anchor()
        operation = AuthorityOperation("raw_test", "precommitted-activation")
        event = AuthorityEventDraft(
            "event-precommitted-activation",
            "run_activated",
            {
                "activation_id": "activation-precommitted",
                "run_id": "run-precommitted",
                "registration_id": "registration-precommitted",
            },
        )
        built = _build_batch(
            manifest=self.manifest,
            anchor=pre_anchor,
            operation=operation,
            events=(event,),
            now=NOW,
        )
        _raw_insert_batch(self.authority_path, built)
        self._write_anchor(_anchor_after_batch(pre_anchor, built))
        before = self._snapshot()

        with self.assertRaises(BudgetAuthorityIntegrityError):
            authority.activate_run("creation-precommitted", LATER)

        self.assertEqual(before, self._snapshot())
        con = sqlite3.connect(self.authority_path)
        try:
            self.assertEqual(
                0, con.execute("SELECT COUNT(*) FROM run_activations").fetchone()[0]
            )
        finally:
            con.close()

    def test_one_complete_unanchored_batch_is_repaired_once_without_db_writes(self):
        self._open()
        pre_anchor = self._read_anchor()
        operation = AuthorityOperation("audit_marker", "crash-after-commit")
        event = AuthorityEventDraft(
            "event-crash-after-commit", "audit_marker", {"gap": "after_commit"}
        )
        built = _build_batch(
            manifest=self.manifest,
            anchor=pre_anchor,
            operation=operation,
            events=(event,),
            now=NOW,
        )
        _raw_insert_batch(self.authority_path, built)
        orphan = self.authority_path.with_name(
            ".live-budget-authority.anchor.999.orphan.tmp"
        )
        orphan.write_bytes(b'{"anchor_format_version":1')
        db_rows_before = self._snapshot()[0]

        reopened = BudgetAuthority.open_verified(self.manifest, LATER)

        self.assertEqual(db_rows_before, self._snapshot()[0])
        self.assertEqual(
            _anchor_after_batch(pre_anchor, built), self._read_anchor()
        )
        after_first_repair = self._snapshot()
        reopened.verify_anchor()
        self.assertEqual(after_first_repair, self._snapshot())

    def test_two_complete_unanchored_batches_fail_closed_without_repair(self):
        self._open()
        genesis = self._read_anchor()
        first = _build_batch(
            manifest=self.manifest,
            anchor=genesis,
            operation=AuthorityOperation("audit_marker", "ahead-1"),
            events=(AuthorityEventDraft("event-ahead-1", "audit_marker", {"n": 1}),),
            now=NOW,
        )
        _raw_insert_batch(self.authority_path, first)
        second = _build_batch(
            manifest=self.manifest,
            anchor=_anchor_after_batch(genesis, first),
            operation=AuthorityOperation("audit_marker", "ahead-2"),
            events=(AuthorityEventDraft("event-ahead-2", "audit_marker", {"n": 2}),),
            now=LATER,
        )
        _raw_insert_batch(self.authority_path, second)
        before = self._snapshot()

        with self.assertRaises(BudgetAuthorityIntegrityError):
            BudgetAuthority.open_verified(self.manifest, LATER)

        self.assertEqual(before, self._snapshot())
        self.assertEqual(genesis, self._read_anchor())

    def test_partial_unanchored_batch_fails_closed_without_repair(self):
        self._open()
        genesis = self._read_anchor()
        built = _build_batch(
            manifest=self.manifest,
            anchor=genesis,
            operation=AuthorityOperation("audit_marker", "partial"),
            events=(
                AuthorityEventDraft("event-partial-1", "audit_marker", {"n": 1}),
                AuthorityEventDraft("event-partial-2", "audit_marker", {"n": 2}),
            ),
            now=NOW,
        )
        _raw_insert_batch(self.authority_path, built, event_limit=1)
        before = self._snapshot()

        with self.assertRaises(BudgetAuthorityIntegrityError):
            BudgetAuthority.open_verified(self.manifest, LATER)

        self.assertEqual(before, self._snapshot())
        self.assertEqual(genesis, self._read_anchor())

    def test_reopen_after_anchor_replace_replays_without_duplicate_rows(self):
        authority = self._open()
        self._append_marker(authority, "after-replace")
        before = self._snapshot()

        reopened = BudgetAuthority.open_verified(self.manifest, LATER)
        self._append_marker(reopened, "after-replace", now=LATER)

        self.assertEqual(before, self._snapshot())

    def test_old_instance_reads_fresh_head_after_another_instance_commits(self):
        old_instance = self._open()
        new_instance = BudgetAuthority.open_verified(self.manifest, NOW)
        self._append_marker(new_instance, "writer-b", event_id="event-writer-b")

        self._append_marker(old_instance, "writer-a", event_id="event-writer-a")

        con = sqlite3.connect(self.authority_path)
        try:
            rows = con.execute(
                """
                SELECT event_id,sequence,previous_digest,event_digest
                FROM budget_authority_events ORDER BY sequence
                """
            ).fetchall()
        finally:
            con.close()
        self.assertEqual(
            [("event-writer-b", 1), ("event-writer-a", 2)],
            [(row[0], row[1]) for row in rows],
        )
        self.assertEqual(rows[0][3], rows[1][2])
        self.assertEqual(2, self._read_anchor()["event_sequence"])

    @unittest.skipUnless(os.name == "nt", "requires Windows LockFileEx + spawn")
    def test_windows_spawn_writers_are_serialized_without_sequence_reuse(self):
        self._open()
        context = multiprocessing.get_context("spawn")
        start = context.Event()
        results = context.Queue()
        processes = [
            context.Process(
                target=_spawn_append,
                args=(
                    self.manifest,
                    f"spawn-{index}",
                    f"event-spawn-{index}",
                    start,
                    results,
                ),
            )
            for index in (1, 2)
        ]
        for process in processes:
            process.start()
        start.set()
        observed = []
        try:
            for _ in processes:
                observed.append(results.get(timeout=20))
        except queue.Empty as exc:
            self.fail(f"spawn writer result timed out: {exc}")
        finally:
            for process in processes:
                process.join(timeout=20)
                if process.is_alive():
                    process.terminate()
                    process.join(timeout=5)

        self.assertEqual(
            [("ok", "spawn-1", ""), ("ok", "spawn-2", "")],
            sorted(observed),
        )
        self.assertTrue(all(process.exitcode == 0 for process in processes))
        con = sqlite3.connect(self.authority_path)
        try:
            rows = con.execute(
                """
                SELECT sequence,previous_digest,event_digest
                FROM budget_authority_events ORDER BY sequence
                """
            ).fetchall()
        finally:
            con.close()
        self.assertEqual([1, 2], [row[0] for row in rows])
        self.assertEqual(rows[0][2], rows[1][1])
        self.assertEqual(2, self._read_anchor()["event_sequence"])

    def test_activation_and_release_are_id_only_public_operations(self):
        activate_parameters = list(
            inspect.signature(BudgetAuthority.activate_run).parameters
        )
        release_parameters = list(
            inspect.signature(BudgetAuthority.release_run).parameters
        )
        self.assertEqual(
            ["self", "creation_request_id", "now"], activate_parameters
        )
        self.assertEqual(["self", "release_id", "now"], release_parameters)

        authority = self._open()
        with self.assertRaises(TypeError):
            authority.activate_run("creation-1", NOW, path="D:/forged.db")
        with self.assertRaises(TypeError):
            authority.release_run("release-1", NOW, receipt={"forged": True})

    def test_unknown_activation_and_release_ids_are_zero_write_failures(self):
        authority = self._open()
        before = self._snapshot()

        with self.assertRaises(BudgetAuthorityError):
            authority.activate_run("creation-unknown", LATER)
        self.assertEqual(before, self._snapshot())

        with self.assertRaises(BudgetAuthorityError):
            authority.release_run("release-unknown", LATER)
        self.assertEqual(before, self._snapshot())

    def test_unknown_activation_does_not_repair_one_unanchored_batch(self):
        authority = self._open()
        self._insert_unanchored_marker("unknown-activation-gap")
        before = self._snapshot()

        with self.assertRaises(BudgetAuthorityError):
            authority.activate_run("creation-unknown", LATER)

        self.assertEqual(before, self._snapshot())

    def test_unknown_release_does_not_repair_one_unanchored_batch(self):
        authority = self._open()
        self._insert_unanchored_marker("unknown-release-gap")
        before = self._snapshot()

        with self.assertRaises(BudgetAuthorityError):
            authority.release_run("release-unknown", LATER)

        self.assertEqual(before, self._snapshot())


if __name__ == "__main__":
    multiprocessing.freeze_support()
    unittest.main(verbosity=2)
