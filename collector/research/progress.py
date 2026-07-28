"""Safe, business-facing progress projection for realtime studies."""

from __future__ import annotations

import json
import math
import sqlite3
from collections.abc import Mapping
from typing import Any

from .personas import projection_context_from_snapshot
from .projection import project_public_text


PUBLIC_STEP_IDS = (
    "understand_query",
    "plan_research",
    "discover_content",
    "organize_evidence",
    "verify_respondents",
    "build_panel",
    "collect_viewpoints",
    "generate_report",
)
PUBLIC_STEP_STATUSES = frozenset(
    {"waiting", "running", "completed", "limited", "failed", "cancelled"}
)
PUBLIC_METRIC_KEYS = frozenset(
    {
        "content_count",
        "comment_page_count",
        "provisional_persona_count",
        "panel_actual",
    }
)

_TERMINAL_RUN_STATUSES = frozenset({"report_ready", "cancelled", "failed"})
_RUN_TO_PUBLIC_STEP = {
    "queued": "discover_content",
    "collecting": "discover_content",
    "screening": "verify_respondents",
    "building_panel": "build_panel",
    "answering": "collect_viewpoints",
    "synthesizing": "generate_report",
    "report_ready": "generate_report",
}
_PRIVATE_KEYS = frozenset(
    {
        "api",
        "api_path",
        "author_source_account_id",
        "accepted_count",
        "active_direction_index",
        "ambiguous_count",
        "avatar",
        "candidate_count",
        "checkpoint",
        "checkpoint_json",
        "direction_count",
        "endpoint",
        "evidence_count",
        "finding_count",
        "finding_link_count",
        "internal_url",
        "model_call_count",
        "nickname",
        "operation",
        "prompt",
        "prompt_text",
        "probed_direction_count",
        "provider",
        "provider_name",
        "rejected_count",
        "response_count",
        "response_failure_count",
        "response_success_count",
        "source_account_id",
        "source_call_count",
        "table",
        "table_name",
        "usable_candidate_count",
    }
)
_PROVIDER_NAMES = ("tikhub", "deepseek")
_PUBLIC_STOP_REASONS = {
    "target_reached": "target_reached",
    "evidence_exhausted": "available_evidence_exhausted",
    "post_cap": "collection_limit_reached",
    "soft_budget": "collection_limit_reached",
    "hard_budget": "collection_limit_reached",
    "time_limit": "time_limit_reached",
    "two_zero_yield_rounds": "available_evidence_exhausted",
    "low_yield": "available_evidence_exhausted",
    "source_exhausted": "available_evidence_exhausted",
    "provider_unavailable": "source_temporarily_unavailable",
    "user_cancelled": "cancelled",
}
_PUBLIC_ERROR_REASONS = {
    "provider_unavailable": "some_sources_unavailable",
    "no_valid_persona": "no_verified_respondents",
    "required_persona_unavailable": "no_verified_respondents",
    "no_successful_response": "no_completed_viewpoints",
}


def _row(con: sqlite3.Connection, query: str, params: tuple[Any, ...]) -> dict:
    value = con.execute(query, params).fetchone()
    if value is None:
        return {}
    if isinstance(value, sqlite3.Row):
        return dict(value)
    columns = [description[0] for description in con.execute(query, params).description]
    return dict(zip(columns, value, strict=True))


def _counts(con: sqlite3.Connection, query: str, params: tuple[Any, ...]) -> dict:
    return _row(con, query, params)


def _load_checkpoint(
    con: sqlite3.Connection, run_id: str, step_name: str
) -> dict[str, Any]:
    row = _row(
        con,
        """
        SELECT checkpoint_json
        FROM study_steps
        WHERE study_run_id=? AND step_name=?
        ORDER BY updated_at DESC
        LIMIT 1
        """,
        (run_id, step_name),
    )
    raw = row.get("checkpoint_json")
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _collection_payload(checkpoint: Mapping[str, Any]) -> Mapping[str, Any]:
    for key in ("collection_checkpoint", "collection"):
        nested = checkpoint.get(key)
        if isinstance(nested, Mapping):
            return nested
    return checkpoint


def _step(
    step_id: str,
    status: str,
    metrics: Mapping[str, int],
    reason_code: str | None = None,
) -> dict[str, Any]:
    return {
        "id": step_id,
        "status": status,
        "metrics": dict(metrics),
        "reason_code": reason_code,
    }


def _base_step_statuses(run: Mapping[str, Any]) -> list[str]:
    statuses = ["completed", "completed"] + ["waiting"] * 6
    run_status = str(run.get("status") or "")
    current_id = _RUN_TO_PUBLIC_STEP.get(run_status)
    if run_status == "cancel_requested":
        current_id = _RUN_TO_PUBLIC_STEP.get(str(run.get("current_step") or ""))
    if run_status in {"failed", "cancelled"}:
        current_id = _RUN_TO_PUBLIC_STEP.get(str(run.get("current_step") or ""))

    if current_id in PUBLIC_STEP_IDS:
        current_index = PUBLIC_STEP_IDS.index(current_id)
        for index in range(2, current_index):
            statuses[index] = "completed"
        if run_status == "queued":
            statuses[current_index] = "waiting"
        elif run_status == "failed":
            statuses[current_index] = "failed"
        elif run_status == "cancelled":
            statuses[current_index] = "cancelled"
        else:
            statuses[current_index] = "running"
    return statuses


def _recent_items(con: sqlite3.Connection, run_id: str) -> list[dict[str, Any]]:
    rows = con.execute(
        """
        WITH observed AS (
          SELECT
            observation.id AS observation_id,
            observation.fetched_at AS observed_at,
            snapshot.id AS snapshot_id,
            snapshot.source_platform,
            snapshot.source_type,
            snapshot.author_source_account_id AS account_id,
            snapshot.content_text,
            snapshot.structured_json,
            snapshot.fetched_at
          FROM study_source_observations AS observation
          JOIN source_snapshots AS snapshot
            ON snapshot.id=observation.source_snapshot_id
          WHERE observation.study_run_id=?
            AND snapshot.author_source_account_id IS NOT NULL
        ),
        account_observations AS (
          SELECT
            account_id,
            observed_at,
            observation_id,
            ROW_NUMBER() OVER (
              PARTITION BY account_id
              ORDER BY observed_at,observation_id
            ) AS account_row
          FROM observed
        ),
        public_labels AS (
          SELECT
            account_id,
            ROW_NUMBER() OVER (
              ORDER BY observed_at,observation_id
            ) AS public_sequence
          FROM account_observations
          WHERE account_row=1
        ),
        recent_sources AS (
          SELECT
            observed.snapshot_id,
            observed.source_platform,
            observed.source_type,
            observed.account_id,
            observed.content_text,
            observed.structured_json,
            observed.fetched_at,
            MAX(observed.observed_at) AS last_observed_at,
            public_labels.public_sequence,
            (
              SELECT evidence.id
              FROM evidence_items AS evidence
              WHERE evidence.source_snapshot_id=observed.snapshot_id
                AND evidence.attributed_source_account_id=observed.account_id
              ORDER BY evidence.created_at,evidence.id
              LIMIT 1
            ) AS evidence_id
          FROM observed
          JOIN public_labels ON public_labels.account_id=observed.account_id
          WHERE observed.source_type IN ('post','comment','reply')
            AND TRIM(COALESCE(observed.content_text,'')) <> ''
          GROUP BY
            observed.snapshot_id,
            observed.source_platform,
            observed.source_type,
            observed.account_id,
            observed.content_text,
            observed.structured_json,
            observed.fetched_at,
            public_labels.public_sequence
        )
        SELECT *
        FROM recent_sources
        WHERE evidence_id IS NOT NULL
        ORDER BY last_observed_at DESC,snapshot_id DESC
        LIMIT 5
        """,
        (run_id,),
    ).fetchall()
    items = []
    for raw in rows:
        row = dict(raw) if isinstance(raw, sqlite3.Row) else dict(raw)
        identity_rows = con.execute(
            "SELECT structured_json,internal_url FROM source_snapshots "
            "WHERE source_platform='rednote' AND source_type='account' "
            "AND source_object_id=? ORDER BY fetched_at DESC,id DESC",
            (row["account_id"],),
        ).fetchall()
        accounts = []
        for identity_row in identity_rows:
            try:
                account = json.loads(identity_row["structured_json"] or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if not isinstance(account, dict):
                continue
            internal_url = identity_row["internal_url"]
            if isinstance(internal_url, str) and internal_url.strip():
                account["internal_url"] = internal_url.strip()
            accounts.append(account)
        expression_context = projection_context_from_snapshot(
            structured_json=row["structured_json"],
            source_platform=row["source_platform"],
            source_type=row["source_type"],
            source_account_id=row["account_id"],
        )
        projection_accounts = [
            *expression_context.get("accounts", []),
            *accounts,
        ]
        projection_context = (
            {"accounts": projection_accounts} if projection_accounts else {}
        )
        excerpt = " ".join(
            project_public_text(
                str(row["content_text"]), projection_context
            ).split()
        )[:160]
        items.append(
            {
                "stable_label": f"#A{int(row['public_sequence']):02d}",
                "source_platform": "rednote",
                "source_type": str(row["source_type"]),
                "excerpt": excerpt,
                "evidence_id": str(row["evidence_id"]),
                "fetched_at": str(row["fetched_at"]),
            }
        )
    return items


def project_public_progress(
    con: sqlite3.Connection,
    run_id: str,
    now: str,
    *,
    runtime_target_size: int | None = None,
) -> dict[str, Any]:
    """Rebuild a public progress snapshot from durable study facts."""
    run_columns = {
        row[1] for row in con.execute("PRAGMA table_info(study_runs)")
    }
    action_projection = (
        "action_required_code"
        if "action_required_code" in run_columns
        else "NULL AS action_required_code"
    )
    run = _row(
        con,
        f"""
        SELECT id,status,current_step,plan_json,report_id,error_code,
               {action_projection},updated_at
        FROM study_runs
        WHERE id=?
        """,
        (run_id,),
    )
    if not run:
        raise KeyError(f"unknown study run: {run_id}")

    collecting_checkpoint = _load_checkpoint(con, run_id, "collecting")
    collecting = _collection_payload(collecting_checkpoint)
    step_columns = {
        row[1] for row in con.execute("PRAGMA table_info(study_steps)")
    }
    available_projection = (
        "available_at"
        if "available_at" in step_columns
        else "NULL AS available_at"
    )
    current_step = _row(
        con,
        f"SELECT status,{available_projection} FROM study_steps "
        "WHERE study_run_id=? AND step_name=?",
        (run_id, run.get("current_step")),
    )

    source_counts = _counts(
        con,
        """
        SELECT
          COUNT(DISTINCT CASE
            WHEN snapshot.source_type='post' THEN snapshot.source_object_id
          END) AS content_count,
          COUNT(DISTINCT observation.source_snapshot_id) AS evidence_count
        FROM study_source_observations AS observation
        JOIN source_snapshots AS snapshot
          ON snapshot.id=observation.source_snapshot_id
        WHERE observation.study_run_id=?
        """,
        (run_id,),
    )
    candidate_counts = _counts(
        con,
        """
        SELECT
          COUNT(*) AS candidate_count,
          SUM(CASE WHEN filter_status='accepted' THEN 1 ELSE 0 END)
            AS accepted_count,
          SUM(CASE WHEN filter_status='ambiguous' THEN 1 ELSE 0 END)
            AS ambiguous_count,
          SUM(CASE WHEN filter_status='rejected' THEN 1 ELSE 0 END)
            AS rejected_count
        FROM study_candidates
        WHERE study_run_id=?
        """,
        (run_id,),
    )
    panel = _row(
        con,
        """
        SELECT target_size,actual_size
        FROM study_panel_snapshots
        WHERE study_run_id=?
        LIMIT 1
        """,
        (run_id,),
    )
    response_counts = _counts(
        con,
        """
        SELECT
          COUNT(*) AS response_count,
          SUM(CASE WHEN response_status='success' THEN 1 ELSE 0 END)
            AS response_success_count,
          SUM(CASE WHEN response_status='technical_failure' THEN 1 ELSE 0 END)
            AS response_failure_count
        FROM persona_responses
        WHERE study_run_id=?
        """,
        (run_id,),
    )
    finding_counts = _counts(
        con,
        """
        SELECT
          COUNT(DISTINCT finding.id) AS finding_count,
          COUNT(link.id) AS finding_link_count
        FROM findings AS finding
        LEFT JOIN finding_links AS link ON link.finding_id=finding.id
        WHERE finding.study_run_id=?
        """,
        (run_id,),
    )
    evidence_count = int(source_counts.get("evidence_count") or 0)
    response_count = int(response_counts.get("response_count") or 0)
    response_success_count = int(
        response_counts.get("response_success_count") or 0
    )
    finding_count = int(finding_counts.get("finding_count") or 0)
    metrics = {
        "content_count": int(source_counts.get("content_count") or 0),
        "comment_page_count": int(collecting.get("comment_page_count") or 0),
        "provisional_persona_count": len(
            collecting.get("provisional_persona_ids") or ()
        ),
    }

    product_target = int(panel.get("target_size") or 200)
    run_target = (
        int(runtime_target_size)
        if runtime_target_size is not None
        else product_target
    )
    actual_size = int(panel.get("actual_size") or 0)
    metrics["panel_actual"] = actual_size
    target_met = bool(panel) and actual_size >= run_target
    report_available = run.get("report_id") is not None
    panel_available = bool(panel)

    internal_stop_reason = collecting.get("stop_reason")
    public_stop_reason = _PUBLIC_STOP_REASONS.get(str(internal_stop_reason))

    run_status = str(run["status"])
    effective_run = dict(run)
    terminal_step = {}
    if run_status in {"failed", "cancelled"}:
        terminal_step = _row(
            con,
            """
            SELECT step_name,status,error_code
            FROM study_steps
            WHERE study_run_id=? AND status IN ('failed','cancelled')
            ORDER BY updated_at DESC,rowid DESC
            LIMIT 1
            """,
            (run_id,),
        )
        if terminal_step:
            effective_run["current_step"] = terminal_step["step_name"]
    statuses = _base_step_statuses(effective_run)
    if run_status == "report_ready":
        statuses = ["completed"] * 8
        if public_stop_reason not in {None, "target_reached"} and not target_met:
            statuses[2] = "limited"
        if evidence_count == 0:
            statuses[3] = "limited"
        if not target_met:
            statuses[4] = "limited"
            statuses[5] = "limited"
            statuses[7] = "limited"
        if (
            response_count == 0
            or response_success_count < response_count
        ):
            statuses[6] = "limited"
        if finding_count == 0 or not report_available:
            statuses[7] = "limited"

    reason_codes: list[str | None] = [None] * 8
    if statuses[2] == "limited":
        reason_codes[2] = public_stop_reason or "coverage_limited"
    if statuses[3] == "limited":
        reason_codes[3] = "evidence_limited"
    if statuses[4] == "limited":
        reason_codes[4] = "qualified_sample_below_run_target"
    if statuses[5] == "limited":
        reason_codes[5] = "panel_below_run_target"
    if statuses[6] == "limited":
        reason_codes[6] = "responses_incomplete"
    if statuses[7] == "limited":
        reason_codes[7] = "report_ready_sample_below_target"
    if run_status == "failed":
        failed_step_id = _RUN_TO_PUBLIC_STEP.get(
            str(effective_run.get("current_step") or "")
        )
        if failed_step_id in PUBLIC_STEP_IDS:
            failed_index = PUBLIC_STEP_IDS.index(failed_step_id)
            reason_codes[failed_index] = _PUBLIC_ERROR_REASONS.get(
                str(terminal_step.get("error_code") or run.get("error_code") or ""),
                "research_step_failed",
            )
    elif run_status == "cancelled":
        cancelled_step_id = _RUN_TO_PUBLIC_STEP.get(
            str(effective_run.get("current_step") or "")
        )
        if cancelled_step_id in PUBLIC_STEP_IDS:
            reason_codes[PUBLIC_STEP_IDS.index(cancelled_step_id)] = "cancelled"

    steps = [
        _step(
            "understand_query",
            statuses[0],
            {},
            reason_codes[0],
        ),
        _step(
            "plan_research",
            statuses[1],
            {},
            reason_codes[1],
        ),
        _step(
            "discover_content",
            statuses[2],
            {
                "content_count": metrics["content_count"],
                "comment_page_count": metrics["comment_page_count"],
            },
            reason_codes[2],
        ),
        _step(
            "organize_evidence",
            statuses[3],
            {},
            reason_codes[3],
        ),
        _step(
            "verify_respondents",
            statuses[4],
            {},
            reason_codes[4],
        ),
        _step(
            "build_panel",
            statuses[5],
            {"panel_actual": actual_size},
            reason_codes[5],
        ),
        _step(
            "collect_viewpoints",
            statuses[6],
            {},
            reason_codes[6],
        ),
        _step(
            "generate_report",
            statuses[7],
            {},
            reason_codes[7],
        ),
    ]

    current_step_id = _RUN_TO_PUBLIC_STEP.get(run_status)
    if run_status in {"cancel_requested", "cancelled", "failed"}:
        current_step_id = _RUN_TO_PUBLIC_STEP.get(
            str(effective_run.get("current_step") or "")
        )
    if run_status == "report_ready":
        operational_state = "complete"
    elif run_status == "cancelled":
        operational_state = "cancelled"
    elif run_status == "failed":
        operational_state = "failed"
    elif run.get("action_required_code") is not None:
        operational_state = "action_required"
    elif current_step.get("status") == "retry_wait":
        operational_state = "retry_wait"
    else:
        operational_state = "running"
    snapshot = {
        "study_run_id": run_id,
        "revision": 0,
        "mode": "history" if run_status in _TERMINAL_RUN_STATUSES else "live",
        "current_step_id": current_step_id,
        "updated_at": str(now),
        "operational_state": operational_state,
        "next_retry_at": (
            current_step.get("available_at")
            if operational_state == "retry_wait"
            else None
        ),
        "action_required_code": (
            run.get("action_required_code")
            if operational_state == "action_required"
            else None
        ),
        "steps": steps,
        "tabs": {
            "progress": True,
            "panel": panel_available,
            "report": report_available,
        },
        "sample": {
            "product_target": product_target,
            "run_target": run_target,
            "actual": actual_size,
            "target_met": target_met,
        },
        "metrics": metrics,
        "coverage": {
            "image_posts_only": collecting.get("schema_version") in {2, 4},
            "comment_sort": (
                "like_count"
                if collecting.get("schema_version") in {2, 4}
                else "unknown"
            ),
            "independent_reply_pagination": False,
        },
        "collection_stop_reason": public_stop_reason,
        "recent_items": _recent_items(con, run_id),
    }
    return validate_public_progress(snapshot)


def _validate_no_private_values(value: Any) -> None:
    if isinstance(value, Mapping):
        for key, nested in value.items():
            normalized_key = str(key).lower()
            if normalized_key in _PRIVATE_KEYS:
                raise ValueError(f"private progress field: {key}")
            _validate_no_private_values(nested)
        return
    if isinstance(value, list):
        for nested in value:
            _validate_no_private_values(nested)
        return
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("public progress cannot contain non-finite values")
    if isinstance(value, str):
        normalized_value = value.lower()
        if any(name in normalized_value for name in _PROVIDER_NAMES):
            raise ValueError("public progress cannot contain provider names")
        if "/api/" in normalized_value:
            raise ValueError("public progress cannot contain API paths")


def _validate_metrics(metrics: Any, label: str) -> None:
    if not isinstance(metrics, Mapping):
        raise ValueError(f"{label} must be an object")
    for key, value in metrics.items():
        if not isinstance(key, str) or not key:
            raise ValueError(f"{label} metric names must be non-empty strings")
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{label}.{key} must be a non-negative integer")


def validate_public_progress(snapshot: Any) -> dict[str, Any]:
    """Validate and copy the public progress contract."""
    if not isinstance(snapshot, Mapping):
        raise ValueError("public progress must be an object")
    value = dict(snapshot)
    _validate_no_private_values(value)
    if set(value) != {
        "study_run_id",
        "revision",
        "mode",
        "current_step_id",
        "updated_at",
        "operational_state",
        "next_retry_at",
        "action_required_code",
        "steps",
        "tabs",
        "sample",
        "metrics",
        "coverage",
        "collection_stop_reason",
        "recent_items",
    }:
        raise ValueError("public progress contains unknown fields")

    revision = value.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
        raise ValueError("revision must be a non-negative integer")
    if value.get("mode") not in {"live", "history"}:
        raise ValueError("mode must be live or history")
    if value.get("operational_state") not in {
        "running",
        "retry_wait",
        "action_required",
        "complete",
        "cancelled",
        "failed",
    }:
        raise ValueError("invalid operational_state")
    next_retry_at = value.get("next_retry_at")
    if next_retry_at is not None and not isinstance(next_retry_at, str):
        raise ValueError("next_retry_at must be a string or null")
    action_code = value.get("action_required_code")
    if action_code not in {
        None,
        "provider_authorization_required",
        "provider_payment_required",
        "hard_budget_required",
    }:
        raise ValueError("invalid action_required_code")
    if value["operational_state"] == "retry_wait":
        if next_retry_at is None or action_code is not None:
            raise ValueError("retry_wait fields are inconsistent")
    elif value["operational_state"] == "action_required":
        if action_code is None or next_retry_at is not None:
            raise ValueError("action_required fields are inconsistent")
    elif next_retry_at is not None or action_code is not None:
        raise ValueError("operational pause fields are inconsistent")
    current_step_id = value.get("current_step_id")
    if current_step_id is not None and current_step_id not in PUBLIC_STEP_IDS:
        raise ValueError("unknown current step")

    steps = value.get("steps")
    if not isinstance(steps, list) or len(steps) != len(PUBLIC_STEP_IDS):
        raise ValueError("public progress must contain all eight steps")
    step_ids = [step.get("id") if isinstance(step, Mapping) else None for step in steps]
    if step_ids != list(PUBLIC_STEP_IDS) or len(set(step_ids)) != len(step_ids):
        raise ValueError("public progress steps are missing, duplicated, or unordered")
    for step in steps:
        if set(step) != {"id", "status", "metrics", "reason_code"}:
            raise ValueError("public progress step contains unknown fields")
        if step["status"] not in PUBLIC_STEP_STATUSES:
            raise ValueError("unknown public progress status")
        if step["reason_code"] is not None and not isinstance(
            step["reason_code"], str
        ):
            raise ValueError("step reason_code must be a string or null")
        _validate_metrics(step["metrics"], f"step {step['id']}")

    _validate_metrics(value.get("metrics"), "metrics")
    if set(value["metrics"]) != PUBLIC_METRIC_KEYS:
        raise ValueError("public progress metrics do not match the contract")
    coverage = value.get("coverage")
    if not isinstance(coverage, Mapping) or set(coverage) != {
        "image_posts_only",
        "comment_sort",
        "independent_reply_pagination",
    }:
        raise ValueError("invalid collection coverage")
    if not isinstance(coverage["image_posts_only"], bool):
        raise ValueError("coverage.image_posts_only must be boolean")
    if coverage["comment_sort"] not in {"like_count", "unknown"}:
        raise ValueError("coverage.comment_sort is invalid")
    if not isinstance(coverage["independent_reply_pagination"], bool):
        raise ValueError(
            "coverage.independent_reply_pagination must be boolean"
        )
    sample = value.get("sample")
    if not isinstance(sample, Mapping) or set(sample) != {
        "product_target",
        "run_target",
        "actual",
        "target_met",
    }:
        raise ValueError("invalid sample summary")
    for key in ("product_target", "run_target", "actual"):
        metric = sample[key]
        if isinstance(metric, bool) or not isinstance(metric, int) or metric < 0:
            raise ValueError(f"sample.{key} must be a non-negative integer")
    if not isinstance(sample["target_met"], bool):
        raise ValueError("sample.target_met must be boolean")

    tabs = value.get("tabs")
    if not isinstance(tabs, Mapping) or set(tabs) != {
        "progress",
        "panel",
        "report",
    }:
        raise ValueError("invalid progress tabs")
    if any(not isinstance(enabled, bool) for enabled in tabs.values()):
        raise ValueError("progress tab values must be boolean")

    recent_items = value.get("recent_items")
    if not isinstance(recent_items, list) or len(recent_items) > 5:
        raise ValueError("recent_items must contain at most five items")
    recent_keys = {
        "stable_label",
        "source_platform",
        "source_type",
        "excerpt",
        "evidence_id",
        "fetched_at",
    }
    for item in recent_items:
        if not isinstance(item, Mapping) or set(item) != recent_keys:
            raise ValueError("recent item contains unknown fields")
        if item["source_platform"] != "rednote":
            raise ValueError("unknown public source platform")
        if item["source_type"] not in {"post", "comment", "reply"}:
            raise ValueError("unknown public source type")
        if (
            not isinstance(item["excerpt"], str)
            or len(item["excerpt"]) > 160
            or not item["excerpt"]
        ):
            raise ValueError("invalid recent item excerpt")
        if not str(item["stable_label"]).startswith("#A"):
            raise ValueError("invalid stable public label")

    try:
        canonical = json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("public progress is not canonical JSON") from exc
    return json.loads(canonical)


def public_progress_json(snapshot: Any) -> str:
    validated = validate_public_progress(snapshot)
    return json.dumps(
        validated,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
