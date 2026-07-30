"""Versioned, auditable configuration for the realtime persona pipeline."""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal, Mapping


class PipelineConfigError(ValueError):
    """Raised when a pipeline configuration does not match a supported schema."""


class ConfigNotCalibrated(PipelineConfigError):
    """Raised when production is requested with a non-calibrated configuration."""


_DEFAULT_PATH = Path(__file__).resolve().parents[1] / "config" / "realtime_pipeline.v3.json"
_ALLOWED_STATUSES = (
    "queued",
    "collecting",
    "screening",
    "building_panel",
    "answering",
    "synthesizing",
    "report_ready",
    "cancel_requested",
    "cancelled",
    "failed",
)
_V1_SECTION_SCHEMAS: dict[str, dict[str, type[int] | type[float] | type[str]]] = {
    "panel": {"target_size": int},
    "worker": {"lease_seconds": int, "heartbeat_seconds": int, "poll_seconds": int},
    "query_planner": {
        "max_directions": int,
        "max_expansion_rounds": int,
        "low_yield_rounds": int,
        "max_tokens": int,
    },
    "collection": {
        "time_limit_seconds": int,
        "minimum_new_personas_per_round": int,
        "relevance_max_tokens": int,
        "valid_persona_limit": int,
    },
    "rednote": {"max_concurrency": int, "timeout_seconds": int, "max_retries": int, "max_pages_per_direction": int},
    "model": {
        "max_concurrency": int,
        "timeout_seconds": int,
        "max_retries": int,
        "response_max_tokens": int,
        "response_temperature": float,
        "report_max_tokens": int,
        "report_temperature": float,
    },
    "budget": {"soft_provider_calls": int, "hard_provider_calls": int, "soft_model_calls": int, "hard_model_calls": int, "hard_input_tokens": int, "hard_output_tokens": int},
    "retention": {"candidate_days": int, "raw_response_days": int, "temporary_file_days": int, "ephemeral_byte_budget": int},
    "quality": {"minimum_score": float, "richness_weight": float, "expression_weight": float, "identity_weight": float, "attribution_weight": float},
    "retrieval": {"fts_tokenizer": str, "candidate_limit": int, "ambiguous_llm_limit": int},
    "presentation": {"representative_response_count": int, "response_page_size": int},
}
_V2_SECTION_SCHEMAS: dict[str, dict[str, type[int] | type[float] | type[str]]] = {
    "panel": {"target_size": int},
    "worker": {"lease_seconds": int, "heartbeat_seconds": int, "poll_seconds": int},
    "query_planner": {
        "max_directions": int,
        "max_persona_dimensions": int,
        "max_tokens": int,
    },
    "candidate_profile": {
        "max_candidates_per_batch": int,
        "max_input_tokens": int,
        "max_output_tokens": int,
    },
    "scheduler": {
        "initial_posts_per_direction": int,
        "post_probe_target": int,
        "max_initial_comment_pages_per_post": int,
        "max_comment_pages_per_post": int,
        "max_posts_per_run": int,
    },
    "collection": {
        "time_limit_seconds": int,
        "valid_persona_limit": int,
    },
    "rednote": {
        "max_concurrency": int,
        "timeout_seconds": int,
        "max_retries": int,
    },
    "model": {
        "max_concurrency": int,
        "timeout_seconds": int,
        "max_retries": int,
        "response_max_tokens": int,
        "response_temperature": float,
        "report_max_tokens": int,
        "report_temperature": float,
    },
    "budget": {
        "soft_provider_calls": int,
        "hard_provider_calls": int,
        "soft_model_calls": int,
        "hard_model_calls": int,
        "hard_input_tokens": int,
        "hard_output_tokens": int,
    },
    "retention": {
        "candidate_days": int,
        "raw_response_days": int,
        "temporary_file_days": int,
        "ephemeral_byte_budget": int,
    },
    "quality": {
        "minimum_score": float,
        "richness_weight": float,
        "expression_weight": float,
        "identity_weight": float,
        "attribution_weight": float,
    },
    "retrieval": {
        "fts_tokenizer": str,
        "candidate_limit": int,
        "ambiguous_llm_limit": int,
    },
    "presentation": {
        "representative_response_count": int,
        "response_page_size": int,
    },
}
_V3_SECTION_SCHEMAS = {
    **_V2_SECTION_SCHEMAS,
    "rednote": {
        "max_concurrency": int,
        "timeout_seconds": int,
    },
    "resilience": {
        "initial_backoff_seconds": int,
        "max_backoff_seconds": int,
        "circuit_failure_threshold": int,
        "circuit_window_seconds": int,
        "max_retry_after_seconds": int,
    },
}
_V5_SECTION_SCHEMAS = {
    **{
        name: schema
        for name, schema in _V3_SECTION_SCHEMAS.items()
        if name != "budget"
    },
    "scheduler": {
        "initial_posts_per_direction": int,
        "post_probe_target": int,
        "max_initial_comment_pages_per_post": int,
        "max_comment_pages_per_post": int,
        "soft_posts_per_run": int,
    },
    "collection": {
        "soft_time_limit_seconds": int,
        "valid_persona_limit": int,
    },
    "live_budget": {
        "hard_tikhub_cost_microusd": int,
        "currency": str,
        "provider_spend_guard_mode": str,
    },
}
_SECTION_SCHEMAS_BY_VERSION = {
    1: _V1_SECTION_SCHEMAS,
    2: _V2_SECTION_SCHEMAS,
    3: _V3_SECTION_SCHEMAS,
    5: _V5_SECTION_SCHEMAS,
}
_CALIBRATION_AUDIT_KEYS = frozenset(
    {"calibrated_from_run_id", "metrics_sha256", "labels_sha256", "generated_at"}
)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_UTC_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$"
)


@dataclass(frozen=True)
class ConfigSection:
    """An immutable, attribute-addressable section from the source JSON file."""

    values: Mapping[str, int | float | str]

    def __getattr__(self, name: str) -> int | float | str:
        compatibility_aliases = {
            "max_posts_per_run": "soft_posts_per_run",
            "time_limit_seconds": "soft_time_limit_seconds",
        }
        try:
            return self.values[name]
        except KeyError as exc:
            alias = compatibility_aliases.get(name)
            if alias is not None and alias in self.values:
                return self.values[alias]
            raise AttributeError(name) from exc


@dataclass(frozen=True)
class PipelineConfig:
    schema_version: int
    config_version: str
    calibration_status: Literal["candidate", "calibrated"]
    calibrated_from_run_id: str | None
    metrics_sha256: str | None
    labels_sha256: str | None
    generated_at: str | None
    allowed_statuses: tuple[str, ...]
    panel: ConfigSection
    worker: ConfigSection
    query_planner: ConfigSection
    collection: ConfigSection
    rednote: ConfigSection
    model: ConfigSection
    budget: ConfigSection | None
    live_budget: ConfigSection | None
    retention: ConfigSection
    quality: ConfigSection
    retrieval: ConfigSection
    presentation: ConfigSection
    candidate_profile: ConfigSection | None
    scheduler: ConfigSection | None
    resilience: ConfigSection | None

    @classmethod
    def load(cls, path: str | None = None) -> PipelineConfig:
        source = Path(path) if path is not None else _DEFAULT_PATH
        try:
            payload = json.loads(source.read_text(encoding="utf-8"), parse_constant=_reject_nonstandard_constant)
        except (OSError, json.JSONDecodeError) as exc:
            raise PipelineConfigError(f"unable to load pipeline config {source}") from exc
        return cls._from_payload(payload)

    @classmethod
    def load_runtime(
        cls, environ: Mapping[str, str] | None = None
    ) -> PipelineConfig:
        source = os.environ if environ is None else environ
        path = source.get("MP_RESEARCH_CONFIG_PATH")
        return cls.load(path if path else None)

    @classmethod
    def _from_payload(cls, payload: Any) -> PipelineConfig:
        if not isinstance(payload, dict):
            raise PipelineConfigError("pipeline config must be a JSON object")
        calibration_status = payload.get("calibration_status")
        if calibration_status not in {"candidate", "calibrated"}:
            raise PipelineConfigError("calibration_status must be candidate or calibrated")

        schema_version = payload.get("schema_version")
        if type(schema_version) is not int or schema_version not in _SECTION_SCHEMAS_BY_VERSION:
            raise PipelineConfigError("schema_version must be 1, 2, 3, or 5")
        section_schemas = _SECTION_SCHEMAS_BY_VERSION[schema_version]
        expected_keys = frozenset(
            {
                "schema_version",
                "config_version",
                "calibration_status",
                "allowed_statuses",
                *section_schemas,
            }
        )
        if calibration_status == "calibrated":
            expected_keys |= _CALIBRATION_AUDIT_KEYS
        if set(payload) != expected_keys:
            unexpected = sorted(set(payload) - expected_keys)
            missing = sorted(expected_keys - set(payload))
            raise PipelineConfigError(f"pipeline config keys mismatch; unexpected={unexpected}, missing={missing}")
        if not isinstance(payload["config_version"], str) or not payload["config_version"]:
            raise PipelineConfigError("config_version must be a non-empty string")

        audit = {
            "calibrated_from_run_id": None,
            "metrics_sha256": None,
            "labels_sha256": None,
            "generated_at": None,
        }
        if calibration_status == "calibrated":
            run_id = payload["calibrated_from_run_id"]
            if not isinstance(run_id, str) or not run_id.strip():
                raise PipelineConfigError("calibrated_from_run_id must be a non-empty string")
            for field in ("metrics_sha256", "labels_sha256"):
                if not isinstance(payload[field], str) or not _SHA256_RE.fullmatch(payload[field]):
                    raise PipelineConfigError(f"{field} must be a lowercase SHA-256 hex digest")
            generated_at = payload["generated_at"]
            if not isinstance(generated_at, str) or not _UTC_TIMESTAMP_RE.fullmatch(generated_at):
                raise PipelineConfigError("generated_at must be a strict UTC ISO-8601 timestamp")
            try:
                parsed_generated_at = datetime.fromisoformat(generated_at[:-1] + "+00:00")
            except ValueError as exc:
                raise PipelineConfigError("generated_at must be a strict UTC ISO-8601 timestamp") from exc
            if parsed_generated_at.tzinfo != timezone.utc:
                raise PipelineConfigError("generated_at must be UTC")
            audit = {field: payload[field] for field in _CALIBRATION_AUDIT_KEYS}

        statuses = payload["allowed_statuses"]
        if not isinstance(statuses, list) or not all(isinstance(status, str) for status in statuses):
            raise PipelineConfigError("allowed_statuses must be a list of strings")
        if len(statuses) != len(set(statuses)):
            raise PipelineConfigError("allowed_statuses must not contain duplicates")
        if "paused" in statuses or set(statuses) != set(_ALLOWED_STATUSES):
            raise PipelineConfigError("allowed_statuses must contain only the v1 pipeline states")

        sections = {
            name: _parse_section(name, payload[name], schema)
            for name, schema in section_schemas.items()
        }
        if sections["panel"].target_size != 200:
            raise PipelineConfigError("panel.target_size must be 200")
        if sections["collection"].valid_persona_limit > sections["panel"].target_size:
            raise PipelineConfigError(
                "collection.valid_persona_limit must not exceed panel.target_size"
            )
        sections.setdefault("candidate_profile", None)
        sections.setdefault("scheduler", None)
        sections.setdefault("resilience", None)
        sections.setdefault("budget", None)
        sections.setdefault("live_budget", None)
        live_budget = sections["live_budget"]
        if live_budget is not None:
            if live_budget.hard_tikhub_cost_microusd != 7_000_000:
                raise PipelineConfigError(
                    "live_budget.hard_tikhub_cost_microusd must be 7000000"
                )
            if live_budget.currency != "USD":
                raise PipelineConfigError("live_budget.currency must be USD")
            if (
                live_budget.provider_spend_guard_mode
                != "certified_request_maximum"
            ):
                raise PipelineConfigError(
                    "live_budget.provider_spend_guard_mode must be "
                    "certified_request_maximum"
                )
        return cls(
            schema_version=payload["schema_version"],
            config_version=payload["config_version"],
            calibration_status=payload["calibration_status"],
            **audit,
            allowed_statuses=tuple(statuses),
            **sections,
        )

    @property
    def valid_persona_limit(self) -> int:
        return min(
            int(self.collection.valid_persona_limit),
            int(self.panel.target_size),
        )

    def assert_mode_allowed(self, mode: Literal["fixture", "integration", "production"]) -> None:
        if mode not in {"fixture", "integration", "production"}:
            raise PipelineConfigError(f"unsupported execution mode: {mode}")
        if mode == "production" and self.calibration_status != "calibrated":
            raise ConfigNotCalibrated("production requires calibration_status=calibrated")

    def raw_magic_number_paths(self) -> list[str]:
        """All supported tunables are sourced from one versioned configuration."""
        return []


def _parse_section(name: str, value: Any, schema: dict[str, type[int] | type[float] | type[str]]) -> ConfigSection:
    if not isinstance(value, dict) or set(value) != set(schema):
        raise PipelineConfigError(f"{name} must contain exactly its versioned fields")
    parsed: dict[str, int | float | str] = {}
    for field, expected_type in schema.items():
        field_value = value[field]
        if expected_type is float:
            valid = type(field_value) in {int, float} and math.isfinite(field_value)
        else:
            valid = type(field_value) is expected_type
        if not valid:
            raise PipelineConfigError(f"{name}.{field} has the wrong type")
        zero_allowed = name == "quality" and field == "richness_weight" and field_value == 0
        if isinstance(field_value, (int, float)) and field_value <= 0 and not zero_allowed:
            raise PipelineConfigError(f"{name}.{field} must be positive")
        if isinstance(field_value, str) and not field_value:
            raise PipelineConfigError(f"{name}.{field} must be non-empty")
        parsed[field] = field_value
    return ConfigSection(MappingProxyType(parsed))


def _reject_nonstandard_constant(constant: str) -> None:
    raise PipelineConfigError(f"non-finite JSON number is not allowed: {constant}")
