"""Deterministic calibration of versioned realtime pipeline settings."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from .config import PipelineConfig, PipelineConfigError


class CalibrationError(ValueError):
    """Raised when real-run metrics or human review labels cannot calibrate safely."""


_PROVIDERS = ("tikhub", "deepseek")
_TRANSIENT_ERRORS = frozenset({"timeout", "rate_limited", "provider_unavailable"})
_AUTH_PAYMENT_ERRORS = frozenset({"authentication_failed", "payment_or_quota_exhausted"})
_KNOWN_PROVIDER_ERRORS = frozenset(
    {
        "timeout",
        "rate_limited",
        "authentication_failed",
        "payment_or_quota_exhausted",
        "provider_unavailable",
        "invalid_response",
        "content_unavailable",
        "cancelled",
        "unknown",
    }
)
_RICHNESS_GRID = (0.0, 0.05, 0.10, 0.15, 0.20)
_METRICS_KEYS = frozenset(
    {
        "schema_version",
        "run_id",
        "execution_mode",
        "status",
        "providers",
        "retention",
        "presentation",
        "funnel",
    }
)
_PROVIDER_KEYS = frozenset(
    {
        "p95_latency_seconds",
        "attempt_count",
        "transient_error_count",
        "auth_payment_error_count",
        "successful_call_count",
        "actual_call_units",
        "concurrency_buckets",
    }
)
_BUCKET_KEYS = frozenset(
    {"concurrency", "throughput_per_second", "rate_limited_429_count"}
)
_RETENTION_KEYS = frozenset(
    {"candidate_daily_bytes", "raw_response_daily_bytes", "temporary_file_daily_bytes"}
)
_LABEL_KEYS = frozenset({"schema_version", "run_id", "quality_samples", "viewpoint_coverage"})
_QUALITY_SAMPLE_KEYS = frozenset(
    {
        "sample_id",
        "persona_id",
        "persona_version_id",
        "stratum",
        "expression_score",
        "identity_score",
        "attribution_score",
        "richness_score",
        "is_valid",
    }
)
_VIEWPOINT_KEYS = frozenset({"viewpoint_id", "share", "minimum_response_rank"})
_FUNNEL_KEYS = frozenset(
    {
        "image_posts_processed",
        "comment_pages_processed",
        "directions_used",
        "candidate_count",
        "usable_profile_count",
        "provisional_panel_size",
        "formal_panel_size",
        "source_call_count",
        "model_call_count",
        "per_direction_roi",
        "profile_batch_sizes",
        "profile_fallback_count",
        "conditional_account_call_count",
        "stop_reason",
        "local_target",
        "local_target_met",
        "product_target",
        "product_target_met",
    }
)


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _finite_number(value: Any, field: str, *, minimum: float = 0.0) -> float:
    if type(value) not in {int, float} or not math.isfinite(value) or value < minimum:
        raise CalibrationError(f"{field} must be a finite number >= {minimum}")
    return float(value)


def _nonnegative_int(value: Any, field: str) -> int:
    if type(value) is not int or value < 0:
        raise CalibrationError(f"{field} must be a non-negative integer")
    return value


def _positive_int(value: Any, field: str) -> int:
    value = _nonnegative_int(value, field)
    if value == 0:
        raise CalibrationError(f"{field} must be positive")
    return value


def _validate_metrics(metrics: Any) -> dict[str, Any]:
    if not isinstance(metrics, dict) or set(metrics) != _METRICS_KEYS:
        raise CalibrationError("metrics must contain exactly the calibration fields")
    if metrics["schema_version"] != 1 or type(metrics["schema_version"]) is not int:
        raise CalibrationError("metrics schema_version must be 1")
    run_id = metrics["run_id"]
    if not isinstance(run_id, str) or not run_id.strip():
        raise CalibrationError("metrics run_id must be non-empty")
    if metrics["execution_mode"] not in {"integration", "production"}:
        raise CalibrationError("metrics must come from an integration or production real run")
    if metrics["status"] != "report_ready":
        raise CalibrationError("metrics must come from a terminal report_ready run")
    providers = metrics["providers"]
    if not isinstance(providers, dict) or set(providers) != set(_PROVIDERS):
        raise CalibrationError("metrics providers must contain exactly tikhub and deepseek")
    for provider in _PROVIDERS:
        observed = providers[provider]
        if not isinstance(observed, dict) or set(observed) != _PROVIDER_KEYS:
            raise CalibrationError(f"metrics provider {provider} has invalid fields")
        _finite_number(observed["p95_latency_seconds"], f"{provider} p95 latency")
        attempts = _positive_int(observed["attempt_count"], f"{provider} attempt_count")
        transient = _nonnegative_int(observed["transient_error_count"], f"{provider} transient errors")
        auth_payment = _nonnegative_int(observed["auth_payment_error_count"], f"{provider} auth/payment errors")
        succeeded = _positive_int(observed["successful_call_count"], f"{provider} successful calls")
        _positive_int(observed["actual_call_units"], f"{provider} actual call units")
        if succeeded + transient + auth_payment > attempts:
            raise CalibrationError(f"{provider} observed counts exceed attempts")
        buckets = observed["concurrency_buckets"]
        if not isinstance(buckets, list) or not buckets:
            raise CalibrationError(f"{provider} concurrency observations are required")
        seen = set()
        for bucket in buckets:
            if not isinstance(bucket, dict) or set(bucket) != _BUCKET_KEYS:
                raise CalibrationError(f"{provider} concurrency bucket has invalid fields")
            concurrency = _positive_int(bucket["concurrency"], f"{provider} concurrency")
            if concurrency in seen:
                raise CalibrationError(f"{provider} concurrency buckets must be unique")
            seen.add(concurrency)
            _finite_number(bucket["throughput_per_second"], f"{provider} throughput")
            _nonnegative_int(bucket["rate_limited_429_count"], f"{provider} 429 count")
    retention = metrics["retention"]
    if not isinstance(retention, dict) or set(retention) != _RETENTION_KEYS:
        raise CalibrationError("metrics retention fields are invalid")
    for field in _RETENTION_KEYS:
        _nonnegative_int(retention[field], f"retention {field}")
    presentation = metrics["presentation"]
    if not isinstance(presentation, dict) or set(presentation) != {"projection_page_bytes_at_25"}:
        raise CalibrationError("metrics presentation fields are invalid")
    _nonnegative_int(presentation["projection_page_bytes_at_25"], "projection page bytes")
    funnel = metrics["funnel"]
    if not isinstance(funnel, dict) or set(funnel) != _FUNNEL_KEYS:
        raise CalibrationError("metrics funnel fields are invalid")
    for field in (
        "image_posts_processed",
        "comment_pages_processed",
        "directions_used",
        "candidate_count",
        "usable_profile_count",
        "provisional_panel_size",
        "formal_panel_size",
        "source_call_count",
        "model_call_count",
        "profile_fallback_count",
        "conditional_account_call_count",
        "local_target",
        "product_target",
    ):
        _nonnegative_int(funnel[field], f"funnel {field}")
    if not isinstance(funnel["profile_batch_sizes"], list):
        raise CalibrationError("funnel profile_batch_sizes must be an array")
    for size in funnel["profile_batch_sizes"]:
        _positive_int(size, "funnel profile batch size")
    if not isinstance(funnel["per_direction_roi"], list):
        raise CalibrationError("funnel per_direction_roi must be an array")
    for item in funnel["per_direction_roi"]:
        if (
            not isinstance(item, dict)
            or set(item)
            != {"direction_id", "usable_unique_personas", "provider_calls"}
            or not isinstance(item["direction_id"], str)
            or not item["direction_id"]
        ):
            raise CalibrationError("funnel direction ROI row is invalid")
        _nonnegative_int(
            item["usable_unique_personas"],
            "funnel direction usable unique Personas",
        )
        _nonnegative_int(item["provider_calls"], "funnel direction provider calls")
    if funnel["stop_reason"] is not None and not isinstance(
        funnel["stop_reason"], str
    ):
        raise CalibrationError("funnel stop_reason must be a string or null")
    for field in ("local_target_met", "product_target_met"):
        if not isinstance(funnel[field], bool):
            raise CalibrationError(f"funnel {field} must be boolean")
    return metrics


def _validate_labels(labels: Any, run_id: str) -> dict[str, Any]:
    if not isinstance(labels, dict) or set(labels) != _LABEL_KEYS:
        raise CalibrationError("labels must contain exactly the review fields")
    if type(labels["schema_version"]) is not int or labels["schema_version"] != 1:
        raise CalibrationError("labels schema_version must be 1")
    if labels["run_id"] != run_id:
        raise CalibrationError("labels run_id must match metrics run_id")
    samples = labels["quality_samples"]
    if not isinstance(samples, list) or len(samples) != 30:
        raise CalibrationError("labels quality_samples must contain exactly 30 reviews")
    sample_ids = set()
    persona_version_ids = set()
    strata = set()
    positive_count = 0
    negative_count = 0
    for sample in samples:
        if not isinstance(sample, dict) or set(sample) != _QUALITY_SAMPLE_KEYS:
            raise CalibrationError("labels quality sample has invalid fields")
        sample_id = sample["sample_id"]
        if not isinstance(sample_id, str) or not sample_id or sample_id in sample_ids:
            raise CalibrationError("labels sample_id must be non-empty and unique")
        sample_ids.add(sample_id)
        persona_id = sample["persona_id"]
        persona_version_id = sample["persona_version_id"]
        stratum = sample["stratum"]
        if not isinstance(persona_id, str) or not persona_id.strip():
            raise CalibrationError("labels persona_id must be non-empty")
        if (
            not isinstance(persona_version_id, str)
            or not persona_version_id.strip()
            or persona_version_id in persona_version_ids
        ):
            raise CalibrationError("labels persona_version_id must be non-empty and unique")
        if not isinstance(stratum, str) or not stratum.strip():
            raise CalibrationError("labels stratum must be non-empty")
        persona_version_ids.add(persona_version_id)
        strata.add(stratum)
        for field in ("expression_score", "identity_score", "attribution_score", "richness_score"):
            score = _finite_number(sample[field], f"labels {field}")
            if score > 1:
                raise CalibrationError(f"labels {field} must be <= 1")
        if type(sample["is_valid"]) is not bool:
            raise CalibrationError("labels is_valid must be boolean")
        positive_count += int(sample["is_valid"])
        negative_count += int(not sample["is_valid"])
    if not positive_count or not negative_count:
        raise CalibrationError("labels quality_samples require positive and negative examples")
    if len(strata) < 2:
        raise CalibrationError("labels quality review must cover at least two strata")
    viewpoints = labels["viewpoint_coverage"]
    if not isinstance(viewpoints, list) or not viewpoints:
        raise CalibrationError("labels viewpoint_coverage must be non-empty")
    viewpoint_ids = set()
    viewpoint_share_total = 0.0
    for viewpoint in viewpoints:
        if not isinstance(viewpoint, dict) or set(viewpoint) != _VIEWPOINT_KEYS:
            raise CalibrationError("labels viewpoint coverage has invalid fields")
        viewpoint_id = viewpoint["viewpoint_id"]
        if not isinstance(viewpoint_id, str) or not viewpoint_id or viewpoint_id in viewpoint_ids:
            raise CalibrationError("labels viewpoint_id must be non-empty and unique")
        viewpoint_ids.add(viewpoint_id)
        share = _finite_number(viewpoint["share"], "labels viewpoint share")
        if share > 1:
            raise CalibrationError("labels viewpoint share must be <= 1")
        viewpoint_share_total += share
        _positive_int(viewpoint["minimum_response_rank"], "labels minimum_response_rank")
    if not math.isclose(viewpoint_share_total, 1.0, rel_tol=0.0, abs_tol=1e-6):
        raise CalibrationError("labels viewpoint shares must sum to 1")
    return labels


def _provider_settings(observed: Mapping[str, Any]) -> tuple[int, int, int]:
    timeout = math.ceil(min(max(2 * float(observed["p95_latency_seconds"]), 30), 180))
    transient_rate = observed["transient_error_count"] / observed["attempt_count"]
    retries = 2 if transient_rate <= 0.05 else 3
    eligible = [
        bucket for bucket in observed["concurrency_buckets"] if bucket["rate_limited_429_count"] == 0
    ]
    if not eligible:
        raise CalibrationError("no concurrency bucket is eligible without 429 responses")
    selected = max(eligible, key=lambda item: (item["throughput_per_second"], -item["concurrency"]))
    return timeout, retries, selected["concurrency"]


def _quality_settings(labels: Mapping[str, Any], quality: Mapping[str, Any]) -> tuple[float, float]:
    best_by_weight = []
    positives = sum(1 for sample in labels["quality_samples"] if sample["is_valid"])
    for richness_weight in _RICHNESS_GRID:
        scored = []
        for sample in labels["quality_samples"]:
            score = (
                sample["expression_score"] * quality["expression_weight"]
                + sample["identity_score"] * quality["identity_weight"]
                + sample["attribution_score"] * quality["attribution_weight"]
                + sample["richness_score"] * richness_weight
            )
            scored.append((round(score, 12), sample["is_valid"]))
        candidates = []
        for threshold in sorted({score for score, _label in scored}):
            predicted = [label for score, label in scored if score >= threshold]
            true_positive = sum(predicted)
            precision = true_positive / len(predicted)
            recall = true_positive / positives
            if precision >= 0.95:
                f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
                candidates.append((recall, -threshold, f1, threshold))
        if candidates:
            recall, _negative_threshold, f1, threshold = max(candidates)
            best_by_weight.append((f1, -richness_weight, recall, -threshold, richness_weight, threshold))
    if not best_by_weight:
        raise CalibrationError("no quality threshold reaches precision >= 0.95")
    _f1, _negative_weight, _recall, _negative_threshold, weight, threshold = max(best_by_weight)
    return round(weight, 2), round(threshold, 12)


def _budget(actual: int) -> tuple[int, int]:
    soft = math.ceil(actual * 1.10)
    hard = math.ceil(max(soft * 1.20, actual + 5))
    return soft, hard


def calibrate(
    metrics: Mapping[str, Any],
    labels: Mapping[str, Any],
    candidate: Mapping[str, Any],
    *,
    generated_at: str,
    labels_sha256: str | None = None,
) -> dict[str, Any]:
    """Convert one completed real run and strict human labels into calibrated JSON."""

    metrics = _validate_metrics(metrics)
    labels = _validate_labels(labels, metrics["run_id"])
    try:
        candidate_config = PipelineConfig._from_payload(copy.deepcopy(candidate))
    except PipelineConfigError as exc:
        raise CalibrationError("candidate config is invalid") from exc
    if candidate_config.calibration_status != "candidate":
        raise CalibrationError("calibration requires a candidate config")

    result = copy.deepcopy(candidate)
    metrics_sha = _digest(metrics)
    labels_sha = _digest(labels) if labels_sha256 is None else labels_sha256
    if (
        not isinstance(labels_sha, str)
        or len(labels_sha) != 64
        or any(character not in "0123456789abcdef" for character in labels_sha)
    ):
        raise CalibrationError("labels SHA-256 must be lowercase hexadecimal")
    result.update(
        config_version=(
            f"realtime-pipeline-v{candidate_config.schema_version}-calibrated-"
            f"{metrics_sha[:12]}-{labels_sha[:12]}"
        ),
        calibration_status="calibrated",
        calibrated_from_run_id=metrics["run_id"],
        metrics_sha256=metrics_sha,
        labels_sha256=labels_sha,
        generated_at=generated_at,
    )
    for provider, section in (("tikhub", "rednote"), ("deepseek", "model")):
        timeout, retries, concurrency = _provider_settings(metrics["providers"][provider])
        result[section]["timeout_seconds"] = timeout
        result[section]["max_retries"] = retries
        result[section]["max_concurrency"] = concurrency

    actual_provider_calls = metrics["providers"]["tikhub"]["actual_call_units"]
    provider_soft, provider_hard = _budget(actual_provider_calls)
    model_soft, model_hard = _budget(metrics["providers"]["deepseek"]["actual_call_units"])
    result["budget"].update(
        soft_provider_calls=provider_soft,
        hard_provider_calls=provider_hard,
        soft_model_calls=model_soft,
        hard_model_calls=model_hard,
    )

    richness_weight, threshold = _quality_settings(labels, result["quality"])
    result["quality"]["richness_weight"] = richness_weight
    result["quality"]["minimum_score"] = threshold

    candidate_bytes = metrics["retention"]["candidate_daily_bytes"]
    raw_bytes = metrics["retention"]["raw_response_daily_bytes"]
    temporary_bytes = metrics["retention"]["temporary_file_daily_bytes"]
    ephemeral_budget = result["retention"]["ephemeral_byte_budget"]
    minimum_footprint = candidate_bytes + raw_bytes + temporary_bytes
    if minimum_footprint > ephemeral_budget:
        raise CalibrationError("minimum retention footprint exceeds ephemeral byte budget")
    affordable_days = (
        7
        if candidate_bytes == 0
        else (ephemeral_budget - raw_bytes - temporary_bytes) // candidate_bytes
    )
    result["retention"].update(
        candidate_days=max(1, min(7, affordable_days)),
        raw_response_days=1,
        temporary_file_days=1,
    )

    significant_ranks = [
        viewpoint["minimum_response_rank"]
        for viewpoint in labels["viewpoint_coverage"]
        if viewpoint["share"] >= 0.10
    ]
    representative_count = max(significant_ranks, default=1)
    if representative_count > 12:
        raise CalibrationError("representative coverage requires more than 12 responses")
    result["presentation"]["representative_response_count"] = representative_count
    result["presentation"]["response_page_size"] = (
        20 if metrics["presentation"]["projection_page_bytes_at_25"] > 256 * 1024 else 25
    )

    try:
        PipelineConfig._from_payload(copy.deepcopy(result))
    except PipelineConfigError as exc:
        raise CalibrationError("calibrated output does not satisfy the config schema") from exc
    return result


def _parse_time(value: str) -> datetime:
    try:
        source = value[:-1] + "+00:00" if value.endswith("Z") else value
        parsed = datetime.fromisoformat(source)
    except (AttributeError, TypeError, ValueError) as exc:
        raise CalibrationError("database timestamp is invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise CalibrationError("database timestamps must include timezone")
    return parsed


def _nearest_rank_p95(values: list[float]) -> float:
    if not values:
        raise CalibrationError("real run has no completed provider latency metrics")
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


def _validate_sidecar(sidecar: Any, run_id: str) -> dict[str, Any]:
    expected = {
        "schema_version",
        "run_id",
        "temporary_file_daily_bytes",
        "projection_page_bytes_at_25",
    }
    if not isinstance(sidecar, dict) or set(sidecar) != expected:
        raise CalibrationError("machine calibration metrics sidecar has invalid fields")
    if type(sidecar["schema_version"]) is not int or sidecar["schema_version"] != 1:
        raise CalibrationError("machine calibration metrics schema_version must be 1")
    if sidecar["run_id"] != run_id:
        raise CalibrationError("machine calibration metrics run_id must match the real run")
    for field in ("temporary_file_daily_bytes", "projection_page_bytes_at_25"):
        _nonnegative_int(sidecar[field], f"machine calibration metrics {field}")
    return sidecar


def _union_active_seconds(rows: list[dict[str, Any]]) -> float:
    intervals = sorted((row["started"], row["completed"]) for row in rows)
    if not intervals:
        return 0.0
    total = 0.0
    current_start, current_end = intervals[0]
    for started, completed in intervals[1:]:
        if started <= current_end:
            current_end = max(current_end, completed)
        else:
            total += (current_end - current_start).total_seconds()
            current_start, current_end = started, completed
    total += (current_end - current_start).total_seconds()
    return total


def _peak_overlap(row: dict[str, Any], rows: list[dict[str, Any]]) -> int:
    def concurrency_at(point: datetime) -> int:
        active_intervals = sum(
            other["started"] < other["completed"]
            and other["started"] <= point < other["completed"]
            for other in rows
        )
        point_events = sum(
            other["started"] == other["completed"] == point for other in rows
        )
        return active_intervals + point_events

    if row["started"] == row["completed"]:
        return concurrency_at(row["started"])
    points = {row["started"]}
    points.update(
        other["started"]
        for other in rows
        if row["started"] <= other["started"] < row["completed"]
    )
    return max(concurrency_at(point) for point in points)


def _provider_metrics(provider: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    provider_rows = [row for row in rows if row["provider"] == provider]
    if not provider_rows:
        raise CalibrationError(f"real run has no terminal {provider} attempts")
    buckets: dict[int, list[dict[str, Any]]] = {}
    for row in provider_rows:
        buckets.setdefault(_peak_overlap(row, provider_rows), []).append(row)
    concurrency_buckets = []
    for concurrency, bucket_rows in sorted(buckets.items()):
        active_seconds = _union_active_seconds(bucket_rows)
        succeeded = sum(row["final_status"] == "succeeded" for row in bucket_rows)
        concurrency_buckets.append(
            {
                "concurrency": concurrency,
                "throughput_per_second": succeeded / active_seconds if active_seconds > 0 else 0.0,
                "rate_limited_429_count": sum(
                    row["error_code"] == "rate_limited" for row in bucket_rows
                ),
            }
        )
    return {
        "p95_latency_seconds": _nearest_rank_p95(
            [(row["completed"] - row["started"]).total_seconds() for row in provider_rows]
        ),
        "attempt_count": len(provider_rows),
        "transient_error_count": sum(row["error_code"] in _TRANSIENT_ERRORS for row in provider_rows),
        "auth_payment_error_count": sum(row["error_code"] in _AUTH_PAYMENT_ERRORS for row in provider_rows),
        "successful_call_count": sum(row["final_status"] == "succeeded" for row in provider_rows),
        "actual_call_units": (
            sum(row["request_units"] for row in provider_rows)
            if provider == "tikhub"
            else len(provider_rows)
        ),
        "concurrency_buckets": concurrency_buckets,
    }


def _validated_ledger_rows(rows) -> list[dict[str, Any]]:
    validated = []
    identities = set()
    for row in rows:
        provider_call_id = row["provider_call_id"]
        attempt_no = row["attempt_no"]
        if not isinstance(provider_call_id, str) or not provider_call_id:
            raise CalibrationError("provider ledger provider_call_id must be non-empty")
        if type(attempt_no) is not int or attempt_no <= 0:
            raise CalibrationError("provider ledger attempt_no must be positive")
        identity = (provider_call_id, attempt_no)
        if identity in identities:
            raise CalibrationError("provider ledger call attempt identity must be unique")
        identities.add(identity)
        provider = row["provider"]
        if provider not in _PROVIDERS:
            raise CalibrationError("provider ledger contains an unsupported provider")
        final_status = row["final_status"]
        if final_status not in {"succeeded", "technical_failure"}:
            raise CalibrationError("provider ledger contains a non-terminal status")
        for field in ("request_units", "input_tokens", "output_tokens"):
            if type(row[field]) is not int or row[field] < 0:
                raise CalibrationError(f"provider ledger {field} must be non-negative")
        error_code = row["error_code"]
        if final_status == "succeeded" and error_code is not None:
            raise CalibrationError("succeeded provider ledger row must not have error_code")
        if final_status == "technical_failure" and error_code not in _KNOWN_PROVIDER_ERRORS:
            raise CalibrationError("technical provider ledger row has unknown error_code")
        if row["completed_at"] is None:
            raise CalibrationError("terminal provider ledger row requires completed_at")
        started = _parse_time(row["started_at"])
        completed = _parse_time(row["completed_at"])
        if completed < started:
            raise CalibrationError("provider ledger latency must be non-negative")
        validated.append(
            {
                "provider_call_id": provider_call_id,
                "attempt_no": attempt_no,
                "provider": provider,
                "final_status": final_status,
                "request_units": row["request_units"],
                "input_tokens": row["input_tokens"],
                "output_tokens": row["output_tokens"],
                "started": started,
                "completed": completed,
                "error_code": error_code,
            }
        )
    calls: dict[str, list[dict[str, Any]]] = {}
    for row in validated:
        calls.setdefault(row["provider_call_id"], []).append(row)
    for provider_call_id, attempts in calls.items():
        attempts.sort(key=lambda row: row["attempt_no"])
        if len({row["provider"] for row in attempts}) != 1:
            raise CalibrationError(
                f"provider ledger call {provider_call_id} switches provider"
            )
        attempt_numbers = [row["attempt_no"] for row in attempts]
        if attempt_numbers != list(range(1, len(attempts) + 1)):
            raise CalibrationError(
                f"provider ledger call {provider_call_id} attempt sequence must be continuous"
            )
        for index, attempt in enumerate(attempts[:-1]):
            next_attempt = attempts[index + 1]
            if attempt["final_status"] == "succeeded":
                raise CalibrationError(
                    f"provider ledger call {provider_call_id} has an attempt after succeeded"
                )
            if (
                attempt["final_status"] == "technical_failure"
                and attempt["error_code"] not in _TRANSIENT_ERRORS
            ):
                raise CalibrationError(
                    f"provider ledger call {provider_call_id} retries a non-retryable error"
                )
            if next_attempt["started"] < attempt["completed"]:
                raise CalibrationError(
                    f"provider ledger call {provider_call_id} retry starts before the previous attempt completed"
                )
    return validated


def _table_columns(con: sqlite3.Connection, table: str) -> set[str]:
    return {
        str(row["name"])
        for row in con.execute(f"PRAGMA table_info({table})").fetchall()
    }


def _load_funnel_metrics(
    con: sqlite3.Connection,
    run_id: str,
    candidate: Mapping[str, Any],
    providers: Mapping[str, Any],
) -> dict[str, Any]:
    tables = {
        str(row[0])
        for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    checkpoint: dict[str, Any] = {}
    if "study_steps" in tables:
        row = con.execute(
            "SELECT checkpoint_json FROM study_steps "
            "WHERE study_run_id=? AND step_name='collecting' "
            "ORDER BY updated_at DESC LIMIT 1",
            (run_id,),
        ).fetchone()
        if row is not None and row["checkpoint_json"]:
            try:
                decoded = json.loads(row["checkpoint_json"])
            except (TypeError, json.JSONDecodeError):
                decoded = {}
            if isinstance(decoded, dict):
                nested = decoded.get("collection_checkpoint")
                checkpoint = nested if isinstance(nested, dict) else decoded

    direction_state = checkpoint.get("direction_state")
    per_direction_roi = []
    if isinstance(direction_state, dict):
        for direction_id, state in direction_state.items():
            if not isinstance(direction_id, str) or not isinstance(state, dict):
                continue
            per_direction_roi.append(
                {
                    "direction_id": direction_id,
                    "usable_unique_personas": int(
                        state.get("usable_unique_personas") or 0
                    ),
                    "provider_calls": int(state.get("provider_calls") or 0),
                }
            )
    directions_used = sum(
        row["provider_calls"] > 0 for row in per_direction_roi
    )

    candidate_count = 0
    if "study_candidates" in tables:
        columns = _table_columns(con, "study_candidates")
        if "study_run_id" in columns:
            candidate_count = int(
                con.execute(
                    "SELECT COUNT(*) FROM study_candidates WHERE study_run_id=?",
                    (run_id,),
                ).fetchone()[0]
            )
    usable_profile_count = 0
    if "study_persona_profiles" in tables:
        usable_profile_count = int(
            con.execute(
                "SELECT COUNT(*) FROM study_persona_profiles WHERE study_run_id=?",
                (run_id,),
            ).fetchone()[0]
        )
    provisional_ids = checkpoint.get("provisional_persona_ids")
    provisional_panel_size = (
        len(provisional_ids) if isinstance(provisional_ids, list) else 0
    )
    if not provisional_panel_size:
        provisional_panel_size = usable_profile_count

    formal_panel_size = 0
    product_target = int(
        candidate.get("panel", {}).get("target_size", 200)
    )
    if "study_panel_snapshots" in tables:
        columns = _table_columns(con, "study_panel_snapshots")
        if "actual_size" in columns:
            panel = con.execute(
                "SELECT target_size,actual_size FROM study_panel_snapshots "
                "WHERE study_run_id=? LIMIT 1",
                (run_id,),
            ).fetchone()
            if panel is not None:
                product_target = int(panel["target_size"])
                formal_panel_size = int(panel["actual_size"])
        elif "study_panel_members" in tables:
            formal_panel_size = int(
                con.execute(
                    "SELECT COUNT(*) FROM study_panel_members member "
                    "JOIN study_panel_snapshots snapshot "
                    "ON snapshot.id=member.panel_snapshot_id "
                    "WHERE snapshot.study_run_id=?",
                    (run_id,),
                ).fetchone()[0]
            )

    source_call_count = int(providers["tikhub"]["attempt_count"])
    model_call_count = int(providers["deepseek"]["attempt_count"])
    conditional_account_call_count = 0
    profile_fallback_count = 0
    profile_batch_sizes: list[int] = []
    if "provider_calls" in tables:
        columns = _table_columns(con, "provider_calls")
        if {"study_run_id", "operation"} <= columns:
            conditional_account_call_count = int(
                con.execute(
                    "SELECT COUNT(*) FROM provider_calls "
                    "WHERE study_run_id=? AND operation='fetch_account'",
                    (run_id,),
                ).fetchone()[0]
            )
            if "status" in columns:
                profile_fallback_count = int(
                    con.execute(
                        "SELECT COUNT(*) FROM provider_calls "
                        "WHERE study_run_id=? "
                        "AND operation='candidate_profile_batch' "
                        "AND status='technical_failure'",
                        (run_id,),
                    ).fetchone()[0]
                )

    local_target = int(
        candidate.get("collection", {}).get("valid_persona_limit", product_target)
    )
    return {
        "image_posts_processed": int(
            checkpoint.get("processed_post_count") or 0
        ),
        "comment_pages_processed": int(
            checkpoint.get("comment_page_count") or 0
        ),
        "directions_used": int(directions_used),
        "candidate_count": candidate_count,
        "usable_profile_count": usable_profile_count,
        "provisional_panel_size": provisional_panel_size,
        "formal_panel_size": formal_panel_size,
        "source_call_count": source_call_count,
        "model_call_count": model_call_count,
        "per_direction_roi": per_direction_roi,
        "profile_batch_sizes": profile_batch_sizes,
        "profile_fallback_count": profile_fallback_count,
        "conditional_account_call_count": conditional_account_call_count,
        "stop_reason": checkpoint.get("stop_reason"),
        "local_target": local_target,
        "local_target_met": formal_panel_size >= local_target,
        "product_target": product_target,
        "product_target_met": formal_panel_size >= product_target,
    }


def load_run_metrics(
    db_path: str | Path,
    run_id: str,
    candidate: Mapping[str, Any],
    machine_metrics: Mapping[str, Any],
) -> dict[str, Any]:
    """Read only auditable values from a completed integration/production run."""

    path = Path(db_path).resolve()
    if not path.is_file():
        raise CalibrationError("real run database is missing")
    con = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA query_only=ON")
        run = con.execute(
            "SELECT id,status,execution_mode,config_version,created_at,completed_at,report_id "
            "FROM study_runs WHERE id=?",
            (run_id,),
        ).fetchone()
        if run is None:
            raise CalibrationError("real run is missing")
        if run["status"] != "report_ready" or not run["completed_at"]:
            raise CalibrationError("real run must be terminal report_ready")
        if run["execution_mode"] not in {"integration", "production"}:
            raise CalibrationError("real run must use integration or production mode")
        if run["config_version"] != candidate.get("config_version"):
            raise CalibrationError("real run config_version does not match the candidate config")
        if (_parse_time(run["completed_at"]) - _parse_time(run["created_at"])).total_seconds() <= 0:
            raise CalibrationError("real run duration must be positive")

        attempts = con.execute(
            "SELECT provider_call_id,attempt_no,provider,final_status,request_units,"
            "input_tokens,output_tokens,started_at,completed_at,error_code "
            "FROM usage_ledger WHERE study_run_id=? ORDER BY started_at,rowid",
            (run_id,),
        ).fetchall()
        terminal_rows = _validated_ledger_rows(attempts)
        providers = {provider: _provider_metrics(provider, terminal_rows) for provider in _PROVIDERS}
        funnel = _load_funnel_metrics(con, run_id, candidate, providers)

        raw_bytes = con.execute(
            "SELECT COALESCE(SUM(cache.byte_count),0) FROM provider_cache cache "
            "WHERE EXISTS(SELECT 1 FROM provider_calls call WHERE call.study_run_id=? "
            "AND call.response_ref_type='provider_cache' AND call.response_ref_id=cache.cache_key)",
            (run_id,),
        ).fetchone()[0]
        candidate_bytes = con.execute(
            "SELECT COALESCE(SUM(length(CAST(ephemeral_body_json AS BLOB))),0) "
            "FROM study_candidates WHERE study_run_id=? AND ephemeral_body_json IS NOT NULL",
            (run_id,),
        ).fetchone()[0]
        sidecar = _validate_sidecar(machine_metrics, run_id)
        return {
            "schema_version": 1,
            "run_id": run_id,
            "execution_mode": run["execution_mode"],
            "status": run["status"],
            "providers": providers,
            "funnel": funnel,
            "retention": {
                "candidate_daily_bytes": int(candidate_bytes),
                "raw_response_daily_bytes": int(raw_bytes),
                "temporary_file_daily_bytes": sidecar["temporary_file_daily_bytes"],
            },
            "presentation": {
                "projection_page_bytes_at_25": sidecar["projection_page_bytes_at_25"]
            },
        }
    except sqlite3.Error as exc:
        raise CalibrationError("real run database does not satisfy the calibration schema") from exc
    finally:
        con.close()


def validate_review_labels(
    db_path: str | Path, run_id: str, labels: Mapping[str, Any]
) -> None:
    """Verify every reviewed identity is a real successful member of the run snapshot."""

    _validate_labels(labels, run_id)
    path = Path(db_path).resolve()
    if not path.is_file():
        raise CalibrationError("real run database is missing")
    con = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA query_only=ON")
        rows = con.execute(
            "SELECT member.persona_id,member.persona_version_id,member.persona_type,"
            "response.response_status FROM study_panel_snapshots snapshot "
            "JOIN study_panel_members member ON member.panel_snapshot_id=snapshot.id "
            "LEFT JOIN persona_responses response ON response.study_run_id=snapshot.study_run_id "
            "AND response.panel_snapshot_id=snapshot.id "
            "AND response.panel_member_id=member.panel_member_id "
            "AND response.persona_id=member.persona_id "
            "AND response.persona_version_id=member.persona_version_id "
            "AND response.persona_type=member.persona_type "
            "WHERE snapshot.study_run_id=?",
            (run_id,),
        ).fetchall()
        frozen = {
            (row["persona_id"], row["persona_version_id"]): (
                row["persona_type"],
                row["response_status"],
            )
            for row in rows
        }
        for sample in labels["quality_samples"]:
            identity = (sample["persona_id"], sample["persona_version_id"])
            if frozen.get(identity) != ("real", "success"):
                raise CalibrationError(
                    "labels must reference real successful frozen panel members"
                )
    except sqlite3.Error as exc:
        raise CalibrationError("real run database does not satisfy label validation") from exc
    finally:
        con.close()
