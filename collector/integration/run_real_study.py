# -*- coding: utf-8 -*-
"""Approval-gated target-200 real study runner.

The public CLI is intentionally fail closed.  Authorization and ignored-path
checks happen before configuration, database, provider clients, or output
directories are opened.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping


CONTROLLED_RESTART_EXIT = 75
_TERMINAL_STATUSES = frozenset({"report_ready", "failed", "cancelled"})
_SAFE_RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_SAFE_RUN_NONCE = re.compile(r"[0-9a-f]{32}")
_TARGET_200_PURPOSE = "market-pilot-target-200-real-study"
_TARGET_200_LIMITS = {
    "tikhub_calls": 600,
    "deepseek_calls": 260,
    "deepseek_input_tokens": 3_000_000,
    "deepseek_output_tokens": 1_500_000,
    "wall_clock_seconds": 1800,
}
_TARGET_200_MANIFEST_FIELDS = {
    "schema_version",
    "purpose",
    "query_sha256",
    "target",
    "limits",
    "runtime_config_sha256",
    "pricing_snapshot",
    "expires_at",
    "run_nonce",
}


class AuthorizationError(RuntimeError):
    """Raised before any real-study resource or credential is opened."""


class RunnerContractError(RuntimeError):
    """Raised when process recovery or acceptance violates the frozen contract."""


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _aware_utc(value: Any, field_name: str) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        source = value[:-1] + "+00:00" if value.endswith("Z") else value
        try:
            parsed = datetime.fromisoformat(source)
        except ValueError as exc:
            raise AuthorizationError(f"{field_name} must be ISO-8601") from exc
    else:
        raise AuthorizationError(f"{field_name} must be ISO-8601")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise AuthorizationError(f"{field_name} must include a timezone")
    return parsed.astimezone(timezone.utc)


def _runtime_config_path() -> Path:
    return Path(__file__).resolve().parents[1] / "config" / "realtime_pipeline.v3.json"


def _runtime_config_digest() -> str:
    return hashlib.sha256(_runtime_config_path().read_bytes()).hexdigest()


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def _git_ignored(collector_root: Path, path: Path) -> bool:
    try:
        relative = path.relative_to(collector_root.parent)
    except ValueError:
        return False
    completed = subprocess.run(
        ["git", "check-ignore", "--quiet", "--", os.fspath(relative)],
        cwd=collector_root.parent,
        check=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return completed.returncode == 0


@dataclass(frozen=True)
class AuthorizedRequest:
    collector_root: Path
    query_file: Path
    database_path: Path
    output_root: Path
    query: str
    target: int
    query_hash: str
    scope_digest: str
    runtime_config_digest: str
    run_nonce: str

    def persisted_metadata(self) -> dict:
        return {
            "schema_version": 2,
            "query_hash": self.query_hash,
            "target": self.target,
            "scope_digest": self.scope_digest,
            "runtime_config_digest": self.runtime_config_digest,
            "run_nonce": self.run_nonce,
        }


@dataclass(frozen=True)
class ChildResult:
    pid: int
    exit_code: int
    worker_result: str | None = None


@dataclass(frozen=True)
class RunProgress:
    status: str
    current_step: str | None
    panel_actual: int
    success_count: int
    technical_failure_count: int


@dataclass(frozen=True)
class ManagedRun:
    run_id: str
    database_path: Path
    config: object
    deadline_at: datetime


def _atomic_json(path: Path, value: Mapping) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _atomic_text(path: Path, value: str) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(value, encoding="utf-8")
    temporary.replace(path)


def orchestrate_run(
    authorized: AuthorizedRequest,
    *,
    submit: Callable[[AuthorizedRequest], str],
    progress: Callable[[str], RunProgress],
    launch_child: Callable[[str, int | None], ChildResult],
    call_snapshot: Callable[[str], Mapping[str, int]],
    wait_for_recovery: Callable[[str], None],
    audit: Callable[[str, Mapping[str, int]], Mapping],
    max_child_processes: int = 32,
    deadline_at: datetime | str | None = None,
    now: Callable[[], datetime] | None = None,
) -> dict:
    """Drive independent worker subprocesses and persist the restart seam."""

    clock = now or (lambda: datetime.now(timezone.utc))
    deadline = (
        None
        if deadline_at is None
        else _aware_utc(deadline_at, "run deadline")
    )
    deadline_text = (
        None if deadline is None else deadline.isoformat().replace("+00:00", "Z")
    )

    def deadline_reached() -> bool:
        return deadline is not None and _aware_utc(clock(), "current time") >= deadline

    def stop_for_deadline(state: dict, checkpoint_path: Path) -> dict:
        state["status"] = "incomplete"
        state["reason"] = "run_deadline_exhausted"
        _atomic_json(checkpoint_path, state)
        return dict(state)

    run_id = submit(authorized)
    if not isinstance(run_id, str) or _SAFE_RUN_ID.fullmatch(run_id) is None:
        raise RunnerContractError("submitted run id is unsafe")
    run_dir = authorized.output_root / run_id
    latest_path = authorized.output_root / "latest-run-id.txt"
    checkpoint_path = run_dir / "runner-checkpoint.json"
    if checkpoint_path.exists():
        try:
            state = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RunnerContractError("existing runner checkpoint is invalid") from exc
        expected = authorized.persisted_metadata()
        if any(state.get(key) != value for key, value in expected.items()):
            raise RunnerContractError("existing runner checkpoint belongs to another scope")
        if state.get("deadline_at") != deadline_text:
            raise RunnerContractError("existing runner checkpoint has another deadline")
        if state.get("run_id") != run_id:
            raise RunnerContractError("existing runner checkpoint has another run id")
        _atomic_text(latest_path, run_id + "\n")
        if state.get("status") == "report_ready":
            return dict(state)
        if state.get("status") == "incomplete":
            raise RunnerContractError("incomplete real study requires a new approval")
    else:
        run_dir.mkdir(parents=True, exist_ok=True)
        unexpected = {
            path.name for path in run_dir.iterdir() if path.name != "study.sqlite"
        }
        if unexpected:
            raise RunnerContractError(
                "promoted run directory contains unexpected files"
            )
        state = {
            **authorized.persisted_metadata(),
            "run_id": run_id,
            "status": "running",
            "deadline_at": deadline_text,
            "processes": [],
            "stages": [],
            "restart": {
                "required": True,
                "requested": False,
                "completed": False,
                "before_calls": {},
            },
        }
        _atomic_text(latest_path, run_id + "\n")
        _atomic_json(checkpoint_path, state)
    if deadline_reached():
        return stop_for_deadline(state, checkpoint_path)
    if state["restart"]["requested"] and not state["restart"]["completed"]:
        if wait_for_recovery(run_id) is False or deadline_reached():
            return stop_for_deadline(state, checkpoint_path)
        state["restart"]["completed"] = True
        _atomic_json(checkpoint_path, state)

    for _index in range(max_child_processes):
        if deadline_reached():
            return stop_for_deadline(state, checkpoint_path)
        current = progress(run_id)
        state["stages"].append(
            {
                "status": current.status,
                "current_step": current.current_step,
                "panel_actual": current.panel_actual,
                "success_count": current.success_count,
                "technical_failure_count": current.technical_failure_count,
            }
        )
        _atomic_json(checkpoint_path, state)
        if current.status in _TERMINAL_STATUSES:
            break

        interrupt_after = None
        if current.status == "answering" and not state["restart"]["requested"]:
            if current.panel_actual < 1:
                state["status"] = "incomplete"
                state["reason"] = "answering_midpoint_unavailable"
                _atomic_json(checkpoint_path, state)
                return dict(state)
            interrupt_after = max(1, current.panel_actual // 2)

        if deadline_reached():
            return stop_for_deadline(state, checkpoint_path)
        child = launch_child(run_id, interrupt_after)
        state["processes"].append(
            {"pid": child.pid, "exit_code": child.exit_code}
        )
        if child.exit_code == CONTROLLED_RESTART_EXIT:
            if current.status != "answering" or interrupt_after is None:
                raise RunnerContractError("controlled restart occurred outside answering")
            baseline = dict(call_snapshot(run_id))
            response_calls = [
                key for key in baseline if ":response:" in key or "persona_response" in key
            ]
            if not response_calls:
                raise RunnerContractError(
                    "controlled restart happened before a durable response logical call"
                )
            state["restart"]["requested"] = True
            state["restart"]["before_calls"] = baseline
            _atomic_json(checkpoint_path, state)
            if wait_for_recovery(run_id) is False or deadline_reached():
                return stop_for_deadline(state, checkpoint_path)
            state["restart"]["completed"] = True
            _atomic_json(checkpoint_path, state)
            continue
        if child.exit_code != 0:
            state["status"] = "incomplete"
            if child.worker_result == "retry_wait":
                state["reason"] = "provider_unavailable"
            elif child.worker_result == "deadline":
                state["reason"] = "run_deadline_exhausted"
            else:
                state["reason"] = "worker_process_failed"
            _atomic_json(checkpoint_path, state)
            return dict(state)
    else:
        raise RunnerContractError("worker process limit exhausted")

    final = progress(run_id)
    if final.status != "report_ready":
        state["status"] = "incomplete"
        state["reason"] = final.status
        if final.panel_actual == 0 or final.success_count == 0:
            acceptance = dict(audit(run_id, state["restart"]["before_calls"]))
            if (
                acceptance.get("status") != "incomplete"
                or acceptance.get("report_absent") is not True
            ):
                raise RunnerContractError(
                    "zero Persona/success acceptance must prove report absence"
                )
            state["acceptance"] = acceptance
            state["reason"] = acceptance.get("reason", final.status)
        _atomic_json(checkpoint_path, state)
        return dict(state)
    if not state["restart"]["completed"]:
        raise RunnerContractError("report became ready without the required process restart")
    final_calls = dict(call_snapshot(run_id))
    for call_key, count in state["restart"]["before_calls"].items():
        if final_calls.get(call_key) != count:
            raise RunnerContractError(
                "a completed pre-restart logical call was repeated after recovery"
            )
    acceptance = dict(audit(run_id, state["restart"]["before_calls"]))
    if acceptance.get("status") != "passed":
        raise RunnerContractError("automatic acceptance did not pass")
    state["status"] = "report_ready"
    state["acceptance"] = acceptance
    _atomic_json(checkpoint_path, state)
    return dict(state)


def _json_object(value: str, field_name: str) -> dict:
    try:
        parsed = json.loads(value)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RunnerContractError(f"{field_name} is not valid JSON") from exc
    if not isinstance(parsed, dict):
        raise RunnerContractError(f"{field_name} must be a JSON object")
    return parsed


def audit_real_study(
    database_path: str | os.PathLike[str],
    run_id: str,
    *,
    target: int,
    query: str,
) -> dict:
    """Derive the Task 8 acceptance receipt only from durable SQLite state."""

    if target != 200:
        raise RunnerContractError("automatic acceptance requires target 200")
    con = sqlite3.connect(database_path)
    con.row_factory = sqlite3.Row
    try:
        run = con.execute(
            "SELECT id,status,report_id,plan_json,created_at,config_version,"
            "execution_mode FROM study_runs WHERE id=?",
            (run_id,),
        ).fetchone()
        if run is None:
            raise RunnerContractError("study run is missing during acceptance")
        plan = _json_object(run["plan_json"], "frozen plan")
        if (
            plan.get("research_question") != query
            or plan.get("requested_sources") != ["rednote"]
        ):
            raise RunnerContractError(
                "frozen plan must preserve the approved query and REDnote source"
            )
        if run["execution_mode"] != "integration":
            raise RunnerContractError("real study must use integration execution mode")

        panel = con.execute(
            "SELECT id,target_size,actual_size FROM study_panel_snapshots "
            "WHERE study_run_id=?",
            (run_id,),
        ).fetchone()
        panel_actual = int(panel["actual_size"]) if panel is not None else 0
        if panel is not None and (
            int(panel["target_size"]) != target or not 0 <= panel_actual <= target
        ):
            raise RunnerContractError("panel must retain target 200 and cap actual size")
        response_counts = {
            row["response_status"]: int(row["count"])
            for row in con.execute(
                "SELECT response_status,COUNT(*) AS count FROM persona_responses "
                "WHERE study_run_id=? GROUP BY response_status",
                (run_id,),
            )
        }
        success_count = response_counts.get("success", 0)
        technical_failure_count = response_counts.get("technical_failure", 0)
        report_version_count = con.execute(
            "SELECT COUNT(*) FROM report_versions WHERE study_run_id=?",
            (run_id,),
        ).fetchone()[0]
        report_exists = run["report_id"] is not None or report_version_count != 0
        if panel_actual == 0 or success_count == 0:
            reason = "zero_persona" if panel_actual == 0 else "zero_success"
            if report_exists:
                raise RunnerContractError(f"{reason} study must not have a report")
            return {
                "schema_version": 1,
                "status": "incomplete",
                "reason": reason,
                "panel_actual": panel_actual,
                "success_count": success_count,
                "technical_failure_count": technical_failure_count,
                "report_absent": True,
            }

        if run["status"] != "report_ready" or run["report_id"] is None:
            raise RunnerContractError("successful study has no ready report")
        if sum(response_counts.values()) != panel_actual:
            raise RunnerContractError("response outcomes do not cover the frozen panel")
        if set(response_counts) - {"success", "technical_failure"}:
            raise RunnerContractError("pending responses remain at acceptance")

        observations = con.execute(
            "SELECT COUNT(*) FROM study_source_observations o "
            "JOIN provider_calls p ON p.id=o.provider_call_id "
            "WHERE o.study_run_id=? AND o.fetched_at>=? "
            "AND p.study_run_id=? AND p.provider='tikhub' AND p.status='succeeded'",
            (run_id, run["created_at"], run_id),
        ).fetchone()[0]
        if observations == 0:
            raise RunnerContractError("study has no new realtime observation")

        members = con.execute(
            "SELECT m.persona_id,m.persona_version_id,m.persona_type,m.source_origin,"
            "p.source_account_id,v.profile_json FROM study_panel_members m "
            "JOIN personas p ON p.id=m.persona_id "
            "JOIN persona_versions v ON v.id=m.persona_version_id AND v.persona_id=m.persona_id "
            "WHERE m.panel_snapshot_id=?",
            (panel["id"],),
        ).fetchall()
        if len(members) != panel_actual:
            raise RunnerContractError("panel member trace does not match actual size")
        if any(
            row["persona_type"] != "real"
            or row["source_origin"] not in {"realtime", "historical_import"}
            for row in members
        ):
            raise RunnerContractError("real study panel contains Mock or custom data")

        report_row = con.execute(
            "SELECT report_json FROM user_reports WHERE id=?", (run["report_id"],)
        ).fetchone()
        version = con.execute(
            "SELECT id,panel_snapshot_id FROM report_versions "
            "WHERE study_run_id=? AND report_id=?",
            (run_id, run["report_id"]),
        ).fetchone()
        if report_row is None or version is None or version["panel_snapshot_id"] != panel["id"]:
            raise RunnerContractError("report does not trace to its panel and version")
        report = _json_object(report_row["report_json"], "user report")
        viewpoint_stats = report.get("viewpoint_stats")
        if not isinstance(viewpoint_stats, dict):
            raise RunnerContractError("report viewpoint stats are missing")
        if viewpoint_stats.get("denominator") != success_count:
            raise RunnerContractError("report denominator must equal real successes")
        groups = viewpoint_stats.get("groups")
        if not isinstance(groups, list) or sum(
            item.get("count", -1) for item in groups if isinstance(item, dict)
        ) != success_count:
            raise RunnerContractError("viewpoint groups must use the success denominator")

        finding_count = con.execute(
            "SELECT COUNT(*) FROM findings WHERE study_run_id=?", (run_id,)
        ).fetchone()[0]
        missing_links = con.execute(
            "SELECT COUNT(*) FROM findings f WHERE f.study_run_id=? AND ("
            "NOT EXISTS(SELECT 1 FROM finding_links l WHERE l.finding_id=f.id "
            "AND l.response_id IS NOT NULL) OR "
            "NOT EXISTS(SELECT 1 FROM finding_links l WHERE l.finding_id=f.id "
            "AND l.evidence_id IS NOT NULL))",
            (run_id,),
        ).fetchone()[0]
        invalid_response_links = con.execute(
            "SELECT COUNT(*) FROM findings f JOIN finding_links l ON l.finding_id=f.id "
            "LEFT JOIN persona_responses r ON r.id=l.response_id "
            "AND r.study_run_id=? AND r.panel_snapshot_id=? "
            "AND r.response_status='success' "
            "WHERE f.study_run_id=? AND l.response_id IS NOT NULL AND r.id IS NULL",
            (run_id, panel["id"], run_id),
        ).fetchone()[0]
        invalid_evidence_links = con.execute(
            "SELECT COUNT(*) FROM findings f JOIN finding_links evidence_link "
            "ON evidence_link.finding_id=f.id "
            "WHERE f.study_run_id=? AND evidence_link.evidence_id IS NOT NULL "
            "AND NOT EXISTS("
            "SELECT 1 FROM finding_links response_link "
            "JOIN persona_responses r ON r.id=response_link.response_id "
            "AND r.study_run_id=? AND r.panel_snapshot_id=? "
            "AND r.response_status='success' "
            "JOIN personas p ON p.id=r.persona_id AND p.persona_type='real' "
            "JOIN evidence_items e ON e.id=evidence_link.evidence_id "
            "AND e.attributed_source_account_id=p.source_account_id "
            "JOIN json_each(r.evidence_refs_json) evidence_ref "
            "ON evidence_ref.value=e.id "
            "WHERE response_link.finding_id=f.id"
            ")",
            (run_id, run_id, panel["id"]),
        ).fetchone()[0]
        if (
            finding_count == 0
            or missing_links
            or invalid_response_links
            or invalid_evidence_links
        ):
            raise RunnerContractError(
                "every finding must trace to a current-panel successful real response "
                "and its attributable evidence"
            )

        leaked_simulation = con.execute(
            "SELECT COUNT(*) FROM persona_responses r CROSS JOIN evidence_items e "
            "WHERE r.study_run_id=? AND r.response_status='success' "
            "AND r.response_text IS NOT NULL AND trim(r.response_text)<>'' "
            "AND (trim(e.text)=trim(r.response_text) OR instr(e.text,r.response_text)>0)",
            (run_id,),
        ).fetchone()[0]
        if leaked_simulation:
            raise RunnerContractError("simulated response leaked into source evidence")

        serialized = json.dumps(report, ensure_ascii=False, sort_keys=True)
        sensitive_values = []
        for member in members:
            sensitive_values.extend((member["persona_id"], member["source_account_id"]))
            profile = _json_object(member["profile_json"], "persona profile")
            for key in ("nickname", "nick", "ip_location", "ip_region", "url"):
                value = profile.get(key)
                if isinstance(value, str) and value.strip():
                    sensitive_values.append(value.strip())
        if any(value and value in serialized for value in sensitive_values):
            raise RunnerContractError("user report exposes account identity data")
        if re.search(r"https?://|www\.|\b(?:\d{1,3}\.){3}\d{1,3}\b", serialized, re.I):
            raise RunnerContractError("user report exposes a URL or IP address")
        amount_tokens = re.findall(r"\d+(?:[.,]\d+)?", query)
        if any(token not in serialized for token in amount_tokens):
            raise RunnerContractError("user report failed to retain an approved amount")

        return {
            "schema_version": 1,
            "status": "passed",
            "run_status": run["status"],
            "new_observation_count": int(observations),
            "panel_target": target,
            "panel_actual": panel_actual,
            "used_mock": False,
            "success_count": success_count,
            "technical_failure_count": technical_failure_count,
            "report_denominator": success_count,
            "finding_count": int(finding_count),
            "report_version_id": version["id"],
            "projection_safe": True,
        }
    finally:
        con.close()


def validate_candidate_runtime(
    database_path: str | os.PathLike[str],
    *,
    expected_config_digest: str | None = None,
):
    """Verify the frozen candidate and migrations without opening credentials."""

    from research.config import PipelineConfig

    actual_config_digest = _runtime_config_digest()
    if (
        expected_config_digest is not None
        and actual_config_digest != expected_config_digest
    ):
        raise RunnerContractError("runtime config digest differs from approved scope")
    config = PipelineConfig.load(os.fspath(_runtime_config_path()))
    config.assert_mode_allowed("integration")
    expected = {
        "panel.target_size": (config.panel.target_size, 200),
        "collection.time_limit_seconds": (
            config.collection.time_limit_seconds,
            1800,
        ),
        "budget.hard_provider_calls": (config.budget.hard_provider_calls, 600),
        "budget.hard_model_calls": (config.budget.hard_model_calls, 260),
        "budget.hard_input_tokens": (
            config.budget.hard_input_tokens,
            3_000_000,
        ),
        "budget.hard_output_tokens": (
            config.budget.hard_output_tokens,
            1_500_000,
        ),
    }
    changed = [name for name, (actual, frozen) in expected.items() if actual != frozen]
    if changed:
        raise RunnerContractError(
            "candidate hard limits changed: " + ", ".join(changed)
        )
    con = sqlite3.connect(database_path)
    try:
        versions = [
            row[0]
            for row in con.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            )
        ]
    except sqlite3.Error as exc:
        raise RunnerContractError(
            "real study database must already contain migrations 001-008"
        ) from exc
    finally:
        con.close()
    if versions != [1, 2, 3, 4, 5, 6, 7, 8]:
        raise RunnerContractError(
            "real study database must already contain migrations 001-008"
        )
    return config


def _submission_key(authorized: AuthorizedRequest) -> str:
    return (
        "real-study-v2:"
        + authorized.run_nonce
        + ":"
        + authorized.scope_digest
        + ":"
        + authorized.query_hash
        + ":200"
    )


def submit_formal_run(
    authorized: AuthorizedRequest,
    *,
    config,
    user_id: int,
    output_locale: str,
    now,
) -> str:
    """Freeze preflight and idempotently create one integration StudyRun."""

    from research.preflight import PreflightService
    from research.repository import StudyRepository

    if type(user_id) is not int or user_id <= 0:
        raise RunnerContractError("managed study user_id must be a positive integer")
    if output_locale not in {"en", "zh-CN"}:
        raise RunnerContractError("output locale must be en or zh-CN")
    config.assert_mode_allowed("integration")
    repo = StudyRepository(os.fspath(authorized.database_path))
    idempotency_key = _submission_key(authorized)
    existing = repo.get_run_by_idempotency_for_user(user_id, idempotency_key)
    if existing is not None:
        plan = existing.get("plan") or {}
        if (
            existing.get("execution_mode") != "integration"
            or plan.get("research_question") != authorized.query
            or existing.get("config_version") != config.config_version
        ):
            raise RunnerContractError("existing submission differs from this approval")
        return existing["id"]

    preflight = PreflightService(repo, config.config_version)
    result = preflight.create(user_id, authorized.query, output_locale, now)
    if result.status != "plan_ready" or not isinstance(result.plan, dict):
        raise RunnerContractError(
            "approved query still requires an explicit REDnote source decision"
        )
    run = repo.confirm_draft(
        user_id,
        result.draft_id,
        result.plan,
        idempotency_key,
        "integration",
        now,
        required_persona_limit=authorized.target,
    )
    return run["id"]


_MANAGED_APP_SCHEMA = """
CREATE TABLE IF NOT EXISTS app_users(
  id INTEGER PRIMARY KEY,
  email TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  is_verified INTEGER NOT NULL DEFAULT 0,
  preferred_locale TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_reports(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  query TEXT NOT NULL,
  report_json TEXT NOT NULL,
  source_locale TEXT NOT NULL DEFAULT 'en',
  source_hash TEXT,
  localization_schema TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS report_localizations(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  report_id INTEGER NOT NULL,
  target_locale TEXT NOT NULL,
  status TEXT NOT NULL,
  content_json TEXT,
  source_hash TEXT NOT NULL,
  translator_version TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  attempt_count INTEGER NOT NULL DEFAULT 1,
  claimed_at TEXT,
  error_code TEXT,
  UNIQUE(report_id,target_locale,source_hash,translator_version)
);
"""


def initialize_managed_database(
    database_path: str | os.PathLike[str], *, user_id: int, now
) -> None:
    """Create/recover the ignored staging DB before any provider can run."""

    from research.schema import apply_research_migrations

    if type(user_id) is not int or user_id <= 0:
        raise RunnerContractError("managed database user id must be positive")
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        con.executescript(_MANAGED_APP_SCHEMA)
        con.execute(
            "INSERT OR IGNORE INTO app_users("
            "id,email,password_hash,is_verified,preferred_locale,created_at) "
            "VALUES(?,?,'not-a-credential',1,'zh-CN',?)",
            (user_id, f"real-study-{user_id}@example.invalid", str(now)),
        )
        con.commit()
        apply_research_migrations(con)
    finally:
        con.close()


def _managed_run_in_database(
    database_path: Path, *, user_id: int, idempotency_key: str
) -> str | None:
    try:
        con = sqlite3.connect(database_path)
        row = con.execute(
            "SELECT id FROM study_runs WHERE user_id=? AND idempotency_key=?",
            (user_id, idempotency_key),
        ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        if "con" in locals():
            con.close()
    return row[0] if row is not None else None


def _managed_run_deadline(database_path: Path, run_id: str, config) -> datetime:
    con = sqlite3.connect(database_path)
    try:
        row = con.execute(
            "SELECT created_at FROM study_runs WHERE id=?", (run_id,)
        ).fetchone()
    finally:
        con.close()
    if row is None:
        raise RunnerContractError("managed run disappeared before deadline freeze")
    try:
        created_at = _aware_utc(row[0], "run created_at")
    except AuthorizationError as exc:
        raise RunnerContractError("managed run created_at is invalid") from exc
    return created_at + timedelta(seconds=config.collection.time_limit_seconds)


def _find_promoted_run(
    authorized: AuthorizedRequest, *, user_id: int
) -> tuple[str, Path] | None:
    if not authorized.output_root.exists():
        return None
    idempotency_key = _submission_key(authorized)
    found = []
    for database_path in authorized.output_root.glob("*/study.sqlite"):
        run_id = _managed_run_in_database(
            database_path, user_id=user_id, idempotency_key=idempotency_key
        )
        if run_id is not None and database_path.parent.name == run_id:
            found.append((run_id, database_path))
    if len(found) > 1:
        raise RunnerContractError("approval maps to multiple managed databases")
    return found[0] if found else None


def prepare_managed_run(
    authorized: AuthorizedRequest,
    *,
    user_id: int,
    output_locale: str,
    now,
) -> ManagedRun:
    """Recover or atomically promote staging SQLite into its actual run dir."""

    promoted = _find_promoted_run(authorized, user_id=user_id)
    if promoted is not None:
        run_id, database_path = promoted
        config = validate_candidate_runtime(
            database_path,
            expected_config_digest=authorized.runtime_config_digest,
        )
        return ManagedRun(
            run_id,
            database_path,
            config,
            _managed_run_deadline(database_path, run_id, config),
        )

    initialize_managed_database(
        authorized.database_path, user_id=user_id, now=now
    )
    config = validate_candidate_runtime(
        authorized.database_path,
        expected_config_digest=authorized.runtime_config_digest,
    )
    staging_request = replace(authorized, database_path=authorized.database_path)
    run_id = submit_formal_run(
        staging_request,
        config=config,
        user_id=user_id,
        output_locale=output_locale,
        now=now,
    )
    run_dir = authorized.output_root / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    destination = run_dir / "study.sqlite"
    if destination.exists():
        existing_id = _managed_run_in_database(
            destination,
            user_id=user_id,
            idempotency_key=_submission_key(authorized),
        )
        if existing_id != run_id:
            raise RunnerContractError("actual run database conflicts with staging")
        if authorized.database_path.exists():
            authorized.database_path.unlink()
    else:
        for suffix in ("-journal", "-wal", "-shm"):
            if Path(os.fspath(authorized.database_path) + suffix).exists():
                raise RunnerContractError(
                    "staging database has an unclosed SQLite sidecar"
                )
        authorized.database_path.replace(destination)
    return ManagedRun(
        run_id,
        destination,
        config,
        _managed_run_deadline(destination, run_id, config),
    )


class InterruptAfterDurableAnswers:
    """Stop a worker process only after N results were yielded for persistence."""

    def __init__(self, delegate, interrupt_after: int):
        if type(interrupt_after) is not int or interrupt_after <= 0:
            raise ValueError("interrupt_after must be a positive integer")
        self._delegate = delegate
        self._interrupt_after = interrupt_after

    def __getattr__(self, name):
        return getattr(self._delegate, name)

    def generate_json_many(self, keyed_requests):
        yielded = 0
        for item in self._delegate.generate_json_many(keyed_requests):
            yield item
            yielded += 1
            if yielded == self._interrupt_after:
                raise KeyboardInterrupt(
                    "controlled real-study restart after durable Persona answers"
                )


def read_formal_progress(
    database_path: str | os.PathLike[str], run_id: str
) -> RunProgress:
    con = sqlite3.connect(database_path)
    con.row_factory = sqlite3.Row
    try:
        run = con.execute(
            "SELECT status,current_step FROM study_runs WHERE id=?", (run_id,)
        ).fetchone()
        if run is None:
            raise RunnerContractError("study run disappeared")
        panel = con.execute(
            "SELECT actual_size FROM study_panel_snapshots WHERE study_run_id=?",
            (run_id,),
        ).fetchone()
        counts = dict(
            con.execute(
                "SELECT response_status,COUNT(*) FROM persona_responses "
                "WHERE study_run_id=? GROUP BY response_status",
                (run_id,),
            ).fetchall()
        )
        return RunProgress(
            status=run["status"],
            current_step=run["current_step"],
            panel_actual=int(panel["actual_size"]) if panel is not None else 0,
            success_count=int(counts.get("success", 0)),
            technical_failure_count=int(counts.get("technical_failure", 0)),
        )
    finally:
        con.close()


def provider_call_snapshot(
    database_path: str | os.PathLike[str], run_id: str
) -> dict[str, int]:
    con = sqlite3.connect(database_path)
    try:
        return {
            row[0]: int(row[1])
            for row in con.execute(
                "SELECT idempotency_key,COUNT(*) FROM provider_calls "
                "WHERE study_run_id=? GROUP BY idempotency_key ORDER BY idempotency_key",
                (run_id,),
            )
        }
    finally:
        con.close()


def wait_for_lease_recovery(
    database_path: str | os.PathLike[str],
    run_id: str,
    *,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], datetime] | None = None,
    deadline_at: datetime | str | None = None,
) -> bool:
    """Wait for the killed child claim to become recoverable; never mutate it."""

    clock = now or (lambda: datetime.now(timezone.utc))
    deadline = (
        None
        if deadline_at is None
        else _aware_utc(deadline_at, "run deadline")
    )
    while True:
        current = _aware_utc(clock(), "current time")
        if deadline is not None and current >= deadline:
            return False
        con = sqlite3.connect(database_path)
        try:
            row = con.execute(
                "SELECT lease_expires_at FROM study_runs WHERE id=?", (run_id,)
            ).fetchone()
        finally:
            con.close()
        if row is None:
            raise RunnerContractError("study run disappeared while waiting for lease")
        if not row[0]:
            return True
        expires = datetime.fromisoformat(str(row[0]).replace("Z", "+00:00"))
        remaining = (expires - current).total_seconds()
        if remaining <= 0:
            return True
        deadline_remaining = (
            remaining if deadline is None else (deadline - current).total_seconds()
        )
        sleep(min(2.0, remaining, deadline_remaining))


def _assert_isolated_active_run(database_path: Path, run_id: str | None = None) -> None:
    con = sqlite3.connect(database_path)
    try:
        rows = [
            row[0]
            for row in con.execute(
                "SELECT id FROM study_runs WHERE status NOT IN "
                "('report_ready','failed','cancelled') ORDER BY id"
            )
        ]
    finally:
        con.close()
    allowed = [] if run_id is None else [run_id]
    if rows != allowed:
        raise RunnerContractError(
            "real study database must contain only this active integration run"
        )


def _target_200_model_operation_limits(config) -> dict[str, int]:
    return {
        "query_plan": config.query_planner.max_tokens,
        "query_plan_expand": config.query_planner.max_tokens,
        "candidate_profile_batch": config.candidate_profile.max_output_tokens,
        "persona_response": config.model.response_max_tokens,
        "report_compose": config.model.report_max_tokens,
    }


def _build_target_200_dependencies(repo, config, clock):
    from research.handlers import build_default_dependencies
    from research.model_client import ModelClient

    dependencies = build_default_dependencies(repo, config, clock)
    operation_limits = _target_200_model_operation_limits(config)

    def scoped_model_factory(bound_run_id, stage):
        return ModelClient(
            repository=repo,
            config=config,
            study_run_id=bound_run_id,
            stage=stage,
            now=clock.now,
            operation_limits=operation_limits,
        )

    return replace(
        dependencies,
        model_client_factory=scoped_model_factory,
    )


def _run_formal_worker_child(
    authorized: AuthorizedRequest,
    run_id: str,
    config,
    interrupt_after: int | None,
) -> int:
    from research.handlers import build_handlers
    from research.repository import StudyRepository
    from research.worker import ResearchWorker, SystemClock

    if _SAFE_RUN_ID.fullmatch(run_id) is None:
        raise RunnerContractError("child run id is unsafe")
    _assert_isolated_active_run(authorized.database_path, run_id)
    repo = StudyRepository(os.fspath(authorized.database_path))
    clock = SystemClock()
    dependencies = _build_target_200_dependencies(repo, config, clock)
    if interrupt_after is not None:
        original_factory = dependencies.model_client_factory

        def interrupting_factory(bound_run_id, stage):
            client = original_factory(bound_run_id, stage)
            if stage == "answering":
                return InterruptAfterDurableAnswers(client, interrupt_after)
            return client

        dependencies = replace(
            dependencies, model_client_factory=interrupting_factory
        )
    worker = ResearchWorker(
        repo,
        config,
        build_handlers(dependencies),
        "real-study-child-" + uuid.uuid4().hex,
        clock,
    )
    try:
        result = worker.run_once()
    except KeyboardInterrupt:
        if interrupt_after is None:
            raise
        return CONTROLLED_RESTART_EXIT
    if result == "retry_wait":
        return 76
    if result == "idle":
        return 77
    return 0


def _argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run one approval-gated target-200 realtime research study."
    )
    parser.add_argument("--query-file", required=True)
    parser.add_argument("--target", required=True, type=int)
    parser.add_argument("--approval-id", required=True)
    parser.add_argument("--output-locale", choices=("en", "zh-CN"), default="zh-CN")
    parser.add_argument("--_child-run-id", help=argparse.SUPPRESS)
    parser.add_argument("--_interrupt-after", type=int, help=argparse.SUPPRESS)
    return parser


def main(argv=None, *, environ: Mapping[str, str] | None = None) -> int:
    args = _argument_parser().parse_args(argv)
    environment = os.environ if environ is None else environ
    collector_root = Path(__file__).resolve().parents[1]
    authorized = authorize_request(
        collector_root=collector_root,
        query_file=args.query_file,
        target=args.target,
        approval_id=args.approval_id,
        environ=environment,
    )
    user_id = 1

    if args._child_run_id:
        database_path = (
            authorized.output_root / args._child_run_id / "study.sqlite"
        )
        if not database_path.is_file():
            raise RunnerContractError("managed child database is missing")
        authorized = replace(authorized, database_path=database_path)
        config = validate_candidate_runtime(
            database_path,
            expected_config_digest=authorized.runtime_config_digest,
        )
        return _run_formal_worker_child(
            authorized,
            args._child_run_id,
            config,
            args._interrupt_after,
        )

    from research.worker import SystemClock

    clock = SystemClock()
    managed = prepare_managed_run(
        authorized,
        user_id=user_id,
        output_locale=args.output_locale,
        now=clock.now(),
    )
    authorized = replace(authorized, database_path=managed.database_path)
    con = sqlite3.connect(managed.database_path)
    try:
        existing = con.execute(
            "SELECT id,status FROM study_runs WHERE id=?", (managed.run_id,)
        ).fetchone()
    finally:
        con.close()
    _assert_isolated_active_run(
        authorized.database_path,
        (
            existing[0]
            if existing is not None
            and existing[1] not in {"report_ready", "failed", "cancelled"}
            else None
        ),
    )
    def launch(run_id: str, interrupt_after: int | None) -> ChildResult:
        command = [
            sys.executable,
            os.fspath(Path(__file__).resolve()),
            "--query-file",
            os.fspath(authorized.query_file),
            "--target",
            str(authorized.target),
            "--approval-id",
            args.approval_id,
            "--output-locale",
            args.output_locale,
            "--_child-run-id",
            run_id,
        ]
        if interrupt_after is not None:
            command.extend(("--_interrupt-after", str(interrupt_after)))
        remaining = (
            managed.deadline_at - clock.now().astimezone(timezone.utc)
        ).total_seconds()
        if remaining <= 0:
            return ChildResult(0, 78, "deadline")
        process = subprocess.Popen(command, cwd=authorized.collector_root)
        try:
            exit_code = process.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            return ChildResult(process.pid, 78, "deadline")
        worker_result = "retry_wait" if exit_code == 76 else None
        return ChildResult(process.pid, exit_code, worker_result)

    state = orchestrate_run(
        authorized,
        submit=lambda _request: managed.run_id,
        progress=lambda run_id: read_formal_progress(
            authorized.database_path, run_id
        ),
        launch_child=launch,
        call_snapshot=lambda run_id: provider_call_snapshot(
            authorized.database_path, run_id
        ),
        wait_for_recovery=lambda run_id: wait_for_lease_recovery(
            authorized.database_path,
            run_id,
            deadline_at=managed.deadline_at,
        ),
        audit=lambda run_id, _baseline: audit_real_study(
            authorized.database_path,
            run_id,
            target=authorized.target,
            query=authorized.query,
        ),
        deadline_at=managed.deadline_at,
        now=clock.now,
    )
    print(
        json.dumps(
            {
                "run_id": state["run_id"],
                "status": state["status"],
                "acceptance": state.get("acceptance"),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0 if state["status"] == "report_ready" else 2


def authorize_request(
    *,
    collector_root: str | os.PathLike[str],
    query_file: str | os.PathLike[str],
    target: int,
    approval_id: str,
    environ: Mapping[str, str] | None = None,
    ignored_path: Callable[[Path], bool] | None = None,
    clock: Callable[[], datetime] | None = None,
) -> AuthorizedRequest:
    """Validate the real-cost gate before reading query, DB, config, or keys."""

    environment = os.environ if environ is None else environ
    if environment.get("MP_RUN_TARGET_200_REAL_STUDY") != "1":
        raise AuthorizationError("MP_RUN_TARGET_200_REAL_STUDY must be 1")
    expected_approval = environment.get(
        "MP_TARGET_200_REAL_STUDY_APPROVAL_ID", ""
    ).strip()
    submitted_approval = approval_id.strip() if isinstance(approval_id, str) else ""
    if (
        not expected_approval
        or not submitted_approval
        or not hmac.compare_digest(submitted_approval, expected_approval)
    ):
        raise AuthorizationError(
            "--approval-id must exactly match non-empty "
            "MP_TARGET_200_REAL_STUDY_APPROVAL_ID"
        )
    if type(target) is not int or target != 200:
        raise AuthorizationError("target must be 200")

    manifest_raw = environment.get(
        "MP_TARGET_200_REAL_STUDY_APPROVAL_MANIFEST", ""
    ).strip()
    try:
        manifest = json.loads(manifest_raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise AuthorizationError("target-200 approval manifest must be valid JSON") from exc
    if not isinstance(manifest, dict) or set(manifest) != _TARGET_200_MANIFEST_FIELDS:
        raise AuthorizationError("target-200 approval manifest fields are invalid")
    if manifest.get("schema_version") != 1:
        raise AuthorizationError("target-200 approval manifest version is invalid")
    if manifest.get("purpose") != _TARGET_200_PURPOSE:
        raise AuthorizationError("target-200 approval purpose is invalid")
    if manifest.get("target") != 200 or manifest.get("limits") != _TARGET_200_LIMITS:
        raise AuthorizationError("target-200 approval limits are invalid")
    run_nonce = manifest.get("run_nonce")
    if not isinstance(run_nonce, str) or _SAFE_RUN_NONCE.fullmatch(run_nonce) is None:
        raise AuthorizationError("target-200 approval run nonce is invalid")
    query_hash = manifest.get("query_sha256")
    config_digest = manifest.get("runtime_config_sha256")
    if (
        not isinstance(query_hash, str)
        or re.fullmatch(r"[0-9a-f]{64}", query_hash) is None
        or not isinstance(config_digest, str)
        or re.fullmatch(r"[0-9a-f]{64}", config_digest) is None
    ):
        raise AuthorizationError("target-200 approval digest is invalid")
    pricing = manifest.get("pricing_snapshot")
    if (
        not isinstance(pricing, dict)
        or set(pricing) != {"captured_at", "tikhub", "deepseek"}
        or any(not isinstance(value, str) or not value.strip() for value in pricing.values())
    ):
        raise AuthorizationError("target-200 pricing snapshot is invalid")
    _aware_utc(pricing["captured_at"], "pricing captured_at")
    expires_at = _aware_utc(manifest.get("expires_at"), "approval expires_at")
    current_time = (clock or (lambda: datetime.now(timezone.utc)))()
    if _aware_utc(current_time, "current time") >= expires_at:
        raise AuthorizationError("target-200 approval manifest has expired")

    root = Path(collector_root).resolve()
    local_root = (root / ".local").resolve()
    resolved_query = Path(query_file).resolve()
    if not _is_within(resolved_query, local_root):
        raise AuthorizationError("query file must stay inside collector/.local")
    if not resolved_query.is_file():
        raise AuthorizationError("approved query file is missing")

    checker = ignored_path or (lambda path: _git_ignored(root, path))
    output_root = (local_root / "real-study").resolve()
    if not checker(resolved_query) or not checker(output_root):
        raise AuthorizationError(
            "query and real-study output boundary must both be ignored by Git"
        )

    query = resolved_query.read_text(encoding="utf-8").strip()
    if not query:
        raise AuthorizationError("approved query file must contain a non-empty query")
    if not hmac.compare_digest(_sha256_text(query), query_hash):
        raise AuthorizationError("approved query differs from target-200 manifest")
    actual_config_digest = _runtime_config_digest()
    if not hmac.compare_digest(actual_config_digest, config_digest):
        raise AuthorizationError("runtime config differs from target-200 manifest")
    scope_digest = _sha256_text(_canonical_json(manifest))
    database_path = output_root / (".staging-" + run_nonce + ".sqlite")
    return AuthorizedRequest(
        collector_root=root,
        query_file=resolved_query,
        database_path=database_path,
        output_root=output_root,
        query=query,
        target=target,
        query_hash=query_hash,
        scope_digest=scope_digest,
        runtime_config_digest=config_digest,
        run_nonce=run_nonce,
    )


if __name__ == "__main__":
    raise SystemExit(main())
