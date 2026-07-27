"""Versioned, auditable configuration for the realtime persona pipeline."""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal, Mapping


class PipelineConfigError(ValueError):
    """Raised when a pipeline configuration does not match the v1 schema."""


class ConfigNotCalibrated(PipelineConfigError):
    """Raised when production is requested with a non-calibrated configuration."""


_DEFAULT_PATH = Path(__file__).resolve().parents[1] / "config" / "realtime_pipeline.v1.json"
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
_SECTION_SCHEMAS: dict[str, dict[str, type[int] | type[float] | type[str]]] = {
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
_TOP_LEVEL_KEYS = frozenset({"schema_version", "config_version", "calibration_status", "allowed_statuses", *_SECTION_SCHEMAS})


@dataclass(frozen=True)
class ConfigSection:
    """An immutable, attribute-addressable section from the source JSON file."""

    values: Mapping[str, int | float | str]

    def __getattr__(self, name: str) -> int | float | str:
        try:
            return self.values[name]
        except KeyError as exc:
            raise AttributeError(name) from exc


@dataclass(frozen=True)
class PipelineConfig:
    schema_version: int
    config_version: str
    calibration_status: Literal["candidate", "calibrated"]
    allowed_statuses: tuple[str, ...]
    panel: ConfigSection
    worker: ConfigSection
    query_planner: ConfigSection
    collection: ConfigSection
    rednote: ConfigSection
    model: ConfigSection
    budget: ConfigSection
    retention: ConfigSection
    quality: ConfigSection
    retrieval: ConfigSection
    presentation: ConfigSection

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
        if set(payload) != _TOP_LEVEL_KEYS:
            unexpected = sorted(set(payload) - _TOP_LEVEL_KEYS)
            missing = sorted(_TOP_LEVEL_KEYS - set(payload))
            raise PipelineConfigError(f"pipeline config keys mismatch; unexpected={unexpected}, missing={missing}")
        if type(payload["schema_version"]) is not int or payload["schema_version"] != 1:
            raise PipelineConfigError("schema_version must be 1")
        if not isinstance(payload["config_version"], str) or not payload["config_version"]:
            raise PipelineConfigError("config_version must be a non-empty string")
        if payload["calibration_status"] not in {"candidate", "calibrated"}:
            raise PipelineConfigError("calibration_status must be candidate or calibrated")

        statuses = payload["allowed_statuses"]
        if not isinstance(statuses, list) or not all(isinstance(status, str) for status in statuses):
            raise PipelineConfigError("allowed_statuses must be a list of strings")
        if len(statuses) != len(set(statuses)):
            raise PipelineConfigError("allowed_statuses must not contain duplicates")
        if "paused" in statuses or set(statuses) != set(_ALLOWED_STATUSES):
            raise PipelineConfigError("allowed_statuses must contain only the v1 pipeline states")

        sections = {name: _parse_section(name, payload[name], schema) for name, schema in _SECTION_SCHEMAS.items()}
        if sections["panel"].target_size != 200:
            raise PipelineConfigError("panel.target_size must be 200")
        if sections["collection"].valid_persona_limit > sections["panel"].target_size:
            raise PipelineConfigError(
                "collection.valid_persona_limit must not exceed panel.target_size"
            )
        return cls(
            schema_version=payload["schema_version"],
            config_version=payload["config_version"],
            calibration_status=payload["calibration_status"],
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
        """All v1 tunables are sourced from this configuration file."""
        return []


def _parse_section(name: str, value: Any, schema: dict[str, type[int] | type[float] | type[str]]) -> ConfigSection:
    if not isinstance(value, dict) or set(value) != set(schema):
        raise PipelineConfigError(f"{name} must contain exactly its v1 fields")
    parsed: dict[str, int | float | str] = {}
    for field, expected_type in schema.items():
        field_value = value[field]
        if expected_type is float:
            valid = type(field_value) in {int, float} and math.isfinite(field_value)
        else:
            valid = type(field_value) is expected_type
        if not valid:
            raise PipelineConfigError(f"{name}.{field} has the wrong type")
        if isinstance(field_value, (int, float)) and field_value <= 0:
            raise PipelineConfigError(f"{name}.{field} must be positive")
        if isinstance(field_value, str) and not field_value:
            raise PipelineConfigError(f"{name}.{field} must be non-empty")
        parsed[field] = field_value
    return ConfigSection(MappingProxyType(parsed))


def _reject_nonstandard_constant(constant: str) -> None:
    raise PipelineConfigError(f"non-finite JSON number is not allowed: {constant}")
