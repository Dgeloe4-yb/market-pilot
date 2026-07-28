"""Safe, business-facing progress projection for realtime studies."""

from __future__ import annotations

import json
import math
import sqlite3
from collections.abc import Mapping
from typing import Any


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
        "direction_count",
        "probed_direction_count",
        "active_direction_index",
        "content_count",
        "comment_page_count",
        "evidence_count",
        "candidate_count",
        "usable_candidate_count",
        "accepted_count",
        "ambiguous_count",
        "rejected_count",
        "panel_actual",
        "response_count",
        "response_success_count",
        "response_failure_count",
        "finding_count",
        "finding_link_count",
        "source_call_count",
        "model_call_count",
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
        "avatar",
        "checkpoint",
        "checkpoint_json",
        "endpoint",
        "internal_url",
        "nickname",
        "operation",
        "prompt",
        "prompt_text",
        "provider",
        "provider_name",
        "source_account_id",
        "table",
        "table_name",
    }
)
_PROVIDER_NAMES = ("tikhub", "deepseek")
_PUBLIC_STOP_REASONS = {
    "target_reached": "target_reached",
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
            observed.content_text,
            observed.fetched_at,
            MAX(observed.observed_at) AS last_observed_at,
            public_labels.public_sequence,
            (
              SELECT evidence.id
              FROM evidence_items AS evidence
              WHERE evidence.source_snapshot_id=observed.snapshot_id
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
            observed.content_text,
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
        excerpt = " ".join(str(row["content_text"]).split())[:160]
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
    run = _row(
        con,
        """
        SELECT id,status,current_step,plan_json,report_id,error_code,updated_at
        FROM study_runs
        WHERE id=?
        """,
        (run_id,),
    )
    if not run:
        raise KeyError(f"unknown study run: {run_id}")

    try:
        plan = json.loads(run.get("plan_json") or "{}")
    except (TypeError, ValueError):
        plan = {}
    collecting_checkpoint = _load_checkpoint(con, run_id, "collecting")
    query_plan = collecting_checkpoint.get("query_plan")
    directions = plan.get("search_directions")
    if not isinstance(directions, list) and isinstance(query_plan, Mapping):
        directions = query_plan.get("search_directions")
    direction_count = len(directions) if isinstance(directions, list) else 0
    collecting = _collection_payload(collecting_checkpoint)
    direction_state = collecting.get("direction_state")
    if isinstance(direction_state, Mapping):
        probed_direction_count = sum(
            isinstance(state, Mapping)
            and (
                int(state.get("search_pages") or 0) > 0
                or bool(state.get("processed_post_ids"))
            )
            for state in direction_state.values()
        )
    else:
        observed_direction_count = _counts(
            con,
            "SELECT COUNT(DISTINCT direction_id) AS value "
            "FROM study_source_observations WHERE study_run_id=?",
            (run_id,),
        )
        probed_direction_count = int(observed_direction_count.get("value") or 0)
    active_direction_index = int(probed_direction_count)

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
    table_names = {
        row[0]
        for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    usable_candidate_count = int(candidate_counts.get("accepted_count") or 0)
    if "study_persona_profiles" in table_names:
        usable_candidate_count = int(
            _counts(
                con,
                "SELECT COUNT(*) AS value FROM study_persona_profiles "
                "WHERE study_run_id=?",
                (run_id,),
            ).get("value")
            or 0
        )
    source_call_count = 0
    model_call_count = 0
    if "provider_calls" in table_names:
        call_counts = _counts(
            con,
            """
            SELECT
              SUM(CASE WHEN operation IN (
                'search_posts','fetch_post','fetch_comments','fetch_account'
              ) THEN 1 ELSE 0 END) AS source_call_count,
              SUM(CASE WHEN operation IN (
                'query_plan','candidate_profile_batch',
                'persona_response','report_compose'
              ) THEN 1 ELSE 0 END) AS model_call_count
            FROM provider_calls
            WHERE study_run_id=?
            """,
            (run_id,),
        )
        source_call_count = int(call_counts.get("source_call_count") or 0)
        model_call_count = int(call_counts.get("model_call_count") or 0)

    metrics = {
        "direction_count": int(direction_count),
        "probed_direction_count": int(probed_direction_count),
        "active_direction_index": active_direction_index,
        "content_count": int(source_counts.get("content_count") or 0),
        "comment_page_count": int(collecting.get("comment_page_count") or 0),
        "evidence_count": int(source_counts.get("evidence_count") or 0),
        "candidate_count": int(candidate_counts.get("candidate_count") or 0),
        "usable_candidate_count": usable_candidate_count,
        "accepted_count": int(candidate_counts.get("accepted_count") or 0),
        "ambiguous_count": int(candidate_counts.get("ambiguous_count") or 0),
        "rejected_count": int(candidate_counts.get("rejected_count") or 0),
        "response_count": int(response_counts.get("response_count") or 0),
        "response_success_count": int(
            response_counts.get("response_success_count") or 0
        ),
        "response_failure_count": int(
            response_counts.get("response_failure_count") or 0
        ),
        "finding_count": int(finding_counts.get("finding_count") or 0),
        "finding_link_count": int(finding_counts.get("finding_link_count") or 0),
        "source_call_count": source_call_count,
        "model_call_count": model_call_count,
    }

    product_target = int(panel.get("target_size") or 200)
    run_target = (
        int(runtime_target_size)
        if runtime_target_size is not None
        else product_target
    )
    actual_size = int(panel.get("actual_size") or metrics["accepted_count"])
    metrics["panel_actual"] = actual_size
    target_met = actual_size >= run_target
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
        if metrics["evidence_count"] == 0:
            statuses[3] = "limited"
        if not target_met:
            statuses[4] = "limited"
            statuses[5] = "limited"
            statuses[7] = "limited"
        if (
            metrics["response_count"] == 0
            or metrics["response_success_count"] < metrics["response_count"]
        ):
            statuses[6] = "limited"
        if metrics["finding_count"] == 0 or not report_available:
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
            {"query_count": 1},
            reason_codes[0],
        ),
        _step(
            "plan_research",
            statuses[1],
            {"direction_count": metrics["direction_count"]},
            reason_codes[1],
        ),
        _step(
            "discover_content",
            statuses[2],
            {"content_count": metrics["content_count"]},
            reason_codes[2],
        ),
        _step(
            "organize_evidence",
            statuses[3],
            {"evidence_count": metrics["evidence_count"]},
            reason_codes[3],
        ),
        _step(
            "verify_respondents",
            statuses[4],
            {
                "candidate_count": metrics["candidate_count"],
                "accepted_count": metrics["accepted_count"],
                "ambiguous_count": metrics["ambiguous_count"],
                "rejected_count": metrics["rejected_count"],
            },
            reason_codes[4],
        ),
        _step(
            "build_panel",
            statuses[5],
            {
                "product_target": product_target,
                "run_target": run_target,
                "actual": actual_size,
            },
            reason_codes[5],
        ),
        _step(
            "collect_viewpoints",
            statuses[6],
            {
                "response_count": metrics["response_count"],
                "response_success_count": metrics["response_success_count"],
                "response_failure_count": metrics["response_failure_count"],
            },
            reason_codes[6],
        ),
        _step(
            "generate_report",
            statuses[7],
            {
                "finding_count": metrics["finding_count"],
                "finding_link_count": metrics["finding_link_count"],
            },
            reason_codes[7],
        ),
    ]

    current_step_id = _RUN_TO_PUBLIC_STEP.get(run_status)
    if run_status in {"cancel_requested", "cancelled", "failed"}:
        current_step_id = _RUN_TO_PUBLIC_STEP.get(
            str(effective_run.get("current_step") or "")
        )
    snapshot = {
        "study_run_id": run_id,
        "revision": 0,
        "mode": "history" if run_status in _TERMINAL_RUN_STATUSES else "live",
        "current_step_id": current_step_id,
        "updated_at": str(now),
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
            "image_posts_only": collecting.get("schema_version") == 2,
            "comment_sort": (
                "like_count"
                if collecting.get("schema_version") == 2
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
