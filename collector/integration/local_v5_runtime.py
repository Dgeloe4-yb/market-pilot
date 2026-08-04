"""Provision an ignored, restart-safe local v5 runtime without provider calls."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping

from api.db import _apply_auth_schema
from research.budget_authority import BudgetAuthority
from research.config import PipelineConfig
from research.schema import apply_research_migrations


_OPERATIONS = frozenset({"search_posts", "fetch_post", "fetch_comments"})


def _canonical_json(value: object) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _digest(value: object) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _path_digest(path: Path) -> str:
    return hashlib.sha256(
        os.path.normcase(str(path.resolve())).encode("utf-8")
    ).hexdigest()


def _canonical_utc_timestamp(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a UTC timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be a UTC timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _require_local_path(collector_root: Path, path: Path, field: str) -> Path:
    resolved = path.resolve()
    local_root = (collector_root.resolve() / ".local").resolve()
    try:
        resolved.relative_to(local_root)
    except ValueError as exc:
        raise ValueError(f"{field} must stay inside collector/.local") from exc
    return resolved


def _creation_config_digest(config: PipelineConfig) -> str:
    if config.schema_version != 5 or config.live_budget is None:
        raise ValueError("local runtime requires a v5 live budget config")
    snapshot = {
        "config_version": config.config_version,
        "pipeline_schema_version": config.schema_version,
        "panel_target_size": int(config.valid_persona_limit),
        "provider_spend_guard_mode": (
            config.live_budget.provider_spend_guard_mode
        ),
        "tikhub_hard_cap_microusd": int(
            config.live_budget.hard_tikhub_cost_microusd
        ),
    }
    return _digest(snapshot)


def _initialize_run_database(database_path: Path, now: str) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(database_path)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        _apply_auth_schema(con)
        con.commit()
        apply_research_migrations(con)
        expected = (
            "local-run-db-" + _path_digest(database_path)[:32],
            _path_digest(database_path),
            5,
        )
        rows = con.execute(
            "SELECT database_instance_id,canonical_path_digest,"
            "schema_contract_version FROM run_database_metadata"
        ).fetchall()
        if not rows:
            con.execute(
                "INSERT INTO run_database_metadata("
                "singleton,database_instance_id,canonical_path_digest,"
                "schema_contract_version,created_at) VALUES(1,?,?,5,?)",
                (expected[0], expected[1], now),
            )
            con.commit()
        elif len(rows) != 1 or tuple(rows[0]) != expected:
            raise ValueError("local Run database identity drift")
    finally:
        con.close()


def _write_or_verify_manifest(manifest_path: Path, manifest: Mapping[str, object]) -> None:
    payload = json.dumps(
        manifest, ensure_ascii=False, sort_keys=True, indent=2
    ) + "\n"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    if manifest_path.exists():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        if existing != dict(manifest):
            raise ValueError("local budget authority manifest identity drift")
        return
    temporary = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
    temporary.write_text(payload, encoding="utf-8")
    temporary.replace(manifest_path)


def _register_pricing(
    authority_path: Path,
    scope_id: str,
    artifact: Mapping[str, object],
    now: str,
) -> str:
    expected_fields = {
        "schema_version",
        "source",
        "captured_at",
        "valid_until",
        "billing_account_id",
        "plan_id",
        "credential_fingerprint",
        "currency",
        "provider_spend_guard_mode",
        "operations",
    }
    if set(artifact) != expected_fields or artifact.get("schema_version") != 1:
        raise ValueError("pricing artifact shape is invalid")
    if artifact.get("currency") != "USD":
        raise ValueError("pricing artifact currency must be USD")
    if artifact.get("provider_spend_guard_mode") != "certified_request_maximum":
        raise ValueError("pricing artifact guard mode is invalid")
    credential_fingerprint = artifact.get("credential_fingerprint")
    if (
        not isinstance(credential_fingerprint, str)
        or len(credential_fingerprint) != 64
        or any(character not in "0123456789abcdef" for character in credential_fingerprint)
    ):
        raise ValueError("pricing credential fingerprint is invalid")
    operations = artifact.get("operations")
    if not isinstance(operations, dict) or set(operations) != _OPERATIONS:
        raise ValueError("pricing artifact must cover the three REDnote operations")

    captured_at = _canonical_utc_timestamp(
        artifact.get("captured_at"), "pricing captured_at"
    )
    valid_until = _canonical_utc_timestamp(
        artifact.get("valid_until"), "pricing valid_until"
    )
    created_at = _canonical_utc_timestamp(now, "now")

    artifact_digest = _digest(artifact)
    pricing_version_id = "local-pricing-" + artifact_digest[:32]
    con = sqlite3.connect(authority_path)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("BEGIN IMMEDIATE")
        pricing_identity = (
            pricing_version_id,
            scope_id,
            artifact_digest,
            captured_at,
            valid_until,
            artifact["billing_account_id"],
            artifact["plan_id"],
            credential_fingerprint,
            "certified_request_maximum",
        )
        existing_pricing = con.execute(
            "SELECT pricing_version_id,scope_id,artifact_digest,captured_at,"
            "valid_until,billing_account_id,plan_id,credential_fingerprint,"
            "provider_spend_guard_mode FROM pricing_versions "
            "WHERE pricing_version_id=?",
            (pricing_version_id,),
        ).fetchone()
        if existing_pricing is None:
            con.execute(
                "INSERT INTO pricing_versions("
                "pricing_version_id,scope_id,artifact_digest,captured_at,valid_until,"
                "billing_account_id,plan_id,credential_fingerprint,"
                "provider_spend_guard_mode,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (*pricing_identity, created_at),
            )
        elif tuple(existing_pricing) != pricing_identity:
            raise ValueError("local pricing version identity drift")
        for operation in sorted(_OPERATIONS):
            item = operations[operation]
            if not isinstance(item, dict):
                raise ValueError(f"pricing operation {operation} is invalid")
            operation_values = (
                pricing_version_id,
                operation,
                item["http_method"],
                item["endpoint"],
                item["billing_sku"],
                item["request_shape_digest"],
                item["certified_request_maximum_microusd"],
            )
            existing_operation = con.execute(
                "SELECT pricing_version_id,operation,http_method,endpoint,"
                "billing_sku,request_shape_digest,"
                "certified_request_maximum_microusd "
                "FROM pricing_operation_registrations "
                "WHERE pricing_version_id=? AND operation=?",
                (pricing_version_id, operation),
            ).fetchone()
            if existing_operation is None:
                con.execute(
                    "INSERT INTO pricing_operation_registrations("
                    "pricing_version_id,operation,http_method,endpoint,billing_sku,"
                    "request_shape_digest,certified_request_maximum_microusd) "
                    "VALUES(?,?,?,?,?,?,?)",
                    operation_values,
                )
            elif tuple(existing_operation) != operation_values:
                raise ValueError(f"pricing operation {operation} identity drift")
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return pricing_version_id


def provision_local_v5_runtime(
    *,
    collector_root: str | Path,
    database_path: str | Path,
    authority_path: str | Path,
    manifest_path: str | Path,
    config_path: str | Path,
    pricing_artifact: Mapping[str, object],
    now: str,
) -> dict[str, str]:
    """Provision one ignored v5 runtime and return its process environment."""

    root = Path(collector_root).resolve()
    run_database = _require_local_path(root, Path(database_path), "database_path")
    authority_database = _require_local_path(
        root, Path(authority_path), "authority_path"
    )
    authority_manifest = _require_local_path(
        root, Path(manifest_path), "manifest_path"
    )
    runtime_config = Path(config_path).resolve()
    config = PipelineConfig.load(str(runtime_config))
    config_digest = _creation_config_digest(config)

    _initialize_run_database(run_database, now)
    authority_identity_digest = _path_digest(authority_database)
    manifest = {
        "database_instance_id": (
            "local-budget-authority-" + authority_identity_digest[:24]
        ),
        "live_budget_scope_id": "local-v5-scope-" + authority_identity_digest[:24],
        "canonical_database_path": str(authority_database),
        "hard_tikhub_cost_microusd": 7_000_000,
        "currency": "USD",
        "provider_spend_guard_mode": "certified_request_maximum",
    }
    _write_or_verify_manifest(authority_manifest, manifest)
    authority = BudgetAuthority.open_verified(manifest, now)
    pricing_version_id = _register_pricing(
        authority_database,
        str(manifest["live_budget_scope_id"]),
        pricing_artifact,
        now,
    )
    authority.register_run_database_preflight(
        run_database, config_digest, pricing_version_id, now
    )
    return {
        "APP_DB": str(run_database),
        "MP_RESEARCH_CONFIG_PATH": str(runtime_config),
        "MP_BUDGET_AUTHORITY_MANIFEST_PATH": str(authority_manifest),
    }
