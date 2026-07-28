"""Evidence-isolated Candidate Persona profiling in bounded microbatches."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Callable, Literal, Mapping, Sequence

from .errors import ProviderError
from .model_client import ModelRequest
from .query_planner import PersonaDimension


@dataclass(frozen=True)
class CandidateEvidencePacket:
    candidate_id: str
    source_account_id: str
    display_name: str
    post_evidence_ref: str
    evidence_text_by_ref: Mapping[str, str]
    expression_context_refs: Mapping[str, tuple[str, ...]]
    allowed_evidence_refs: frozenset[str]

    def __post_init__(self) -> None:
        for field_name in (
            "candidate_id",
            "source_account_id",
            "display_name",
            "post_evidence_ref",
        ):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be non-empty text")
        if not isinstance(self.evidence_text_by_ref, Mapping):
            raise TypeError("evidence_text_by_ref must be a mapping")
        evidence = {}
        for ref, text in self.evidence_text_by_ref.items():
            if (
                not isinstance(ref, str)
                or not ref
                or not isinstance(text, str)
                or not text.strip()
            ):
                raise ValueError("evidence refs and text must be non-empty")
            evidence[ref] = text
        if self.post_evidence_ref not in evidence:
            raise ValueError("post evidence ref is missing from the packet")
        if not isinstance(self.expression_context_refs, Mapping):
            raise TypeError("expression_context_refs must be a mapping")
        contexts = {}
        for expression_ref, context_refs in self.expression_context_refs.items():
            if expression_ref not in evidence:
                raise ValueError("expression ref is missing from the packet")
            if (
                not isinstance(context_refs, tuple)
                or any(ref not in evidence for ref in context_refs)
            ):
                raise ValueError("expression context refs are invalid")
            contexts[expression_ref] = context_refs
        if not contexts:
            raise ValueError("candidate packet requires an attributable expression")
        allowed = frozenset(self.allowed_evidence_refs)
        required_refs = {
            self.post_evidence_ref,
            *contexts,
            *(ref for refs in contexts.values() for ref in refs),
        }
        if not required_refs <= allowed or not allowed <= set(evidence):
            raise ValueError("allowed evidence refs do not match packet evidence")
        object.__setattr__(
            self, "evidence_text_by_ref", MappingProxyType(evidence)
        )
        object.__setattr__(
            self, "expression_context_refs", MappingProxyType(contexts)
        )
        object.__setattr__(self, "allowed_evidence_refs", allowed)


@dataclass(frozen=True)
class DimensionValue:
    dimension_key: str
    value: str | tuple[str, ...] | None
    status: Literal["evidenced", "NA"]
    confidence: Literal["low", "medium", "high"]
    evidence_refs: tuple[str, ...]


@dataclass(frozen=True)
class CandidateProfile:
    candidate_id: str
    validity: Literal["usable", "invalid"]
    reason_code: str
    evidence_depth: Literal["thin", "moderate", "rich"]
    cohort_eligibility: Literal["evidenced", "unknown", "contradicted"]
    dimension_values: tuple[DimensionValue, ...]


@dataclass(frozen=True)
class CandidateProfileFailure:
    candidate_id: str
    error_code: str


def pack_candidate_batches(
    packets: Sequence[Any],
    *,
    max_candidates: int,
    max_input_tokens: int,
    estimate_tokens: Callable[[Any], int],
) -> tuple[tuple[Any, ...], ...]:
    """Pack in discovery order, respecting count and estimated-token limits."""

    if type(max_candidates) is not int or max_candidates <= 0:
        raise ValueError("max_candidates must be a positive integer")
    if type(max_input_tokens) is not int or max_input_tokens <= 0:
        raise ValueError("max_input_tokens must be a positive integer")
    if not callable(estimate_tokens):
        raise TypeError("estimate_tokens must be callable")
    batches = []
    current = []
    current_tokens = 0
    for packet in packets:
        estimated = estimate_tokens(packet)
        if type(estimated) is not int or estimated <= 0:
            raise ValueError("estimated tokens must be a positive integer")
        if current and (
            len(current) >= max_candidates
            or current_tokens + estimated > max_input_tokens
        ):
            batches.append(tuple(current))
            current = []
            current_tokens = 0
        current.append(packet)
        current_tokens += estimated
        if len(current) >= max_candidates or current_tokens >= max_input_tokens:
            batches.append(tuple(current))
            current = []
            current_tokens = 0
    if current:
        batches.append(tuple(current))
    return tuple(batches)


_PROFILE_SCHEMA = {
    "type": "object",
    "required": ["profiles"],
    "properties": {
        "profiles": {
            "type": "array",
            "items": {
                "type": "object",
                "required": [
                    "candidate_id",
                    "validity",
                    "reason_code",
                    "evidence_depth",
                    "cohort_eligibility",
                    "dimension_values",
                ],
                "properties": {
                    "candidate_id": {"type": "string"},
                    "validity": {
                        "type": "string",
                        "enum": ["usable", "invalid"],
                    },
                    "reason_code": {"type": "string"},
                    "evidence_depth": {
                        "type": "string",
                        "enum": ["thin", "moderate", "rich"],
                    },
                    "cohort_eligibility": {
                        "type": "string",
                        "enum": ["evidenced", "unknown", "contradicted"],
                    },
                    "dimension_values": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": [
                                "dimension_key",
                                "value",
                                "status",
                                "confidence",
                                "evidence_refs",
                            ],
                            "properties": {
                                "dimension_key": {"type": "string"},
                                "value": {},
                                "status": {
                                    "type": "string",
                                    "enum": ["evidenced", "NA"],
                                },
                                "confidence": {
                                    "type": "string",
                                    "enum": ["low", "medium", "high"],
                                },
                                "evidence_refs": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                },
                            },
                            "additionalProperties": False,
                        },
                    },
                },
                "additionalProperties": False,
            },
        },
    },
    "additionalProperties": False,
}


class CandidateProfileBatchService:
    """Profile candidates while isolating every output to its own Evidence."""

    def __init__(
        self,
        model_client,
        *,
        study_run_id: str,
        max_candidates_per_batch: int,
        max_input_tokens: int,
        max_output_tokens: int,
        estimate_tokens: Callable[[CandidateEvidencePacket], int],
    ) -> None:
        if getattr(model_client, "study_run_id", None) != study_run_id:
            raise ValueError("ModelClient must be bound to this StudyRun")
        if getattr(model_client, "stage", None) != "collecting":
            raise ValueError("candidate profiling requires collecting stage")
        if (
            type(max_candidates_per_batch) is not int
            or not 1 <= max_candidates_per_batch <= 8
        ):
            raise ValueError("candidate batch size must be between 1 and 8")
        if type(max_input_tokens) is not int or max_input_tokens <= 0:
            raise ValueError("max_input_tokens must be positive")
        if type(max_output_tokens) is not int or max_output_tokens <= 0:
            raise ValueError("max_output_tokens must be positive")
        if not callable(estimate_tokens):
            raise TypeError("estimate_tokens must be callable")
        self.model_client = model_client
        self.study_run_id = study_run_id
        self.max_candidates_per_batch = max_candidates_per_batch
        self.max_input_tokens = max_input_tokens
        self.max_output_tokens = max_output_tokens
        self.estimate_tokens = estimate_tokens

    @staticmethod
    def _dimension_payload(dimension: PersonaDimension) -> dict[str, Any]:
        return {
            "key": dimension.key,
            "label": dimension.label,
            "description": dimension.description,
            "value_type": dimension.value_type,
            "evidence_rule": dimension.evidence_rule,
            "allow_na": dimension.allow_na,
        }

    @staticmethod
    def _candidate_payload(packet: CandidateEvidencePacket) -> dict[str, Any]:
        return {
            "candidate_id": packet.candidate_id,
            "source_account_id": packet.source_account_id,
            "display_name": packet.display_name,
            "post_context": {
                "evidence_ref": packet.post_evidence_ref,
                "text": packet.evidence_text_by_ref[
                    packet.post_evidence_ref
                ],
            },
            "expressions": [
                {
                    "evidence_ref": ref,
                    "text": packet.evidence_text_by_ref[ref],
                    "context": [
                        {
                            "evidence_ref": context_ref,
                            "text": packet.evidence_text_by_ref[context_ref],
                        }
                        for context_ref in context_refs
                    ],
                }
                for ref, context_refs in packet.expression_context_refs.items()
            ],
        }

    def _request(
        self,
        packets: tuple[CandidateEvidencePacket, ...],
        dimensions: tuple[PersonaDimension, ...],
        before_request: Callable[[], None] | None = None,
        retry_cycle: int = 0,
    ):
        if type(retry_cycle) is not int or retry_cycle < 0:
            raise ValueError("retry_cycle must be a non-negative integer")
        payload = {
            "persona_dimension_schema": [
                self._dimension_payload(item) for item in dimensions
            ],
            "candidates": [
                self._candidate_payload(packet) for packet in packets
            ],
        }
        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        request = ModelRequest(
            call_key=(
                f"candidate-profile:{self.study_run_id}:{digest}:"
                f"cycle:{retry_cycle}:v3"
            ),
            operation="candidate_profile_batch",
            messages=(
                {
                    "role": "system",
                    "content": (
                        "Profile each candidate independently from only that "
                        "candidate's supplied public expressions and same-post "
                        "context. Never infer missing attributes. Return one "
                        "value per frozen dimension; use NA with null value and "
                        "no Evidence refs when unsupported. Every non-NA value "
                        "must cite only the candidate's supplied Evidence refs. "
                        "Do not generate a simulated response. Return strict JSON."
                    ),
                },
                {"role": "user", "content": canonical},
            ),
            max_tokens=self.max_output_tokens,
            temperature=0,
            json_schema=_PROFILE_SCHEMA,
        )
        if before_request is not None:
            before_request()
        return self.model_client.generate_json(request)

    @staticmethod
    def _dimension_value(
        raw: Any,
        dimension: PersonaDimension,
        packet: CandidateEvidencePacket,
    ) -> DimensionValue:
        fields = {
            "dimension_key",
            "value",
            "status",
            "confidence",
            "evidence_refs",
        }
        if not isinstance(raw, dict) or set(raw) != fields:
            raise ValueError("dimension value fields are invalid")
        if raw["dimension_key"] != dimension.key:
            raise ValueError("dimension key does not match the frozen schema")
        status = raw["status"]
        confidence = raw["confidence"]
        refs = raw["evidence_refs"]
        if (
            status not in {"evidenced", "NA"}
            or confidence not in {"low", "medium", "high"}
            or not isinstance(refs, list)
            or any(not isinstance(ref, str) or not ref for ref in refs)
            or len(refs) != len(set(refs))
        ):
            raise ValueError("dimension evidence metadata is invalid")
        if status == "NA":
            if raw["value"] is not None or refs:
                raise ValueError("NA values cannot carry a value or evidence")
            value = None
        else:
            if (
                not refs
                or not set(refs) <= packet.allowed_evidence_refs
                or not set(refs) & set(packet.expression_context_refs)
            ):
                raise ValueError("dimension cites foreign or missing evidence")
            if dimension.value_type == "multi_label":
                value = raw["value"]
                if (
                    not isinstance(value, list)
                    or not value
                    or any(
                        not isinstance(item, str) or not item.strip()
                        for item in value
                    )
                ):
                    raise ValueError("multi-label dimension value is invalid")
                value = tuple(dict.fromkeys(item.strip() for item in value))
            else:
                value = raw["value"]
                if not isinstance(value, str) or not value.strip():
                    raise ValueError("text dimension value is invalid")
                value = value.strip()
        return DimensionValue(
            dimension_key=dimension.key,
            value=value,
            status=status,
            confidence=confidence,
            evidence_refs=tuple(refs),
        )

    def _profile(
        self,
        raw: Any,
        packet: CandidateEvidencePacket,
        dimensions: tuple[PersonaDimension, ...],
    ) -> CandidateProfile:
        fields = {
            "candidate_id",
            "validity",
            "reason_code",
            "evidence_depth",
            "cohort_eligibility",
            "dimension_values",
        }
        if not isinstance(raw, dict) or set(raw) != fields:
            raise ValueError("candidate profile fields are invalid")
        if raw["candidate_id"] != packet.candidate_id:
            raise ValueError("candidate profile identity mismatch")
        if raw["validity"] not in {"usable", "invalid"}:
            raise ValueError("candidate validity is invalid")
        if (
            not isinstance(raw["reason_code"], str)
            or re.fullmatch(
                r"[a-z][a-z0-9_]{0,63}", raw["reason_code"]
            )
            is None
        ):
            raise ValueError("candidate reason code is unsafe")
        if raw["evidence_depth"] not in {"thin", "moderate", "rich"}:
            raise ValueError("candidate evidence depth is invalid")
        if raw["cohort_eligibility"] not in {
            "evidenced",
            "unknown",
            "contradicted",
        }:
            raise ValueError("candidate cohort eligibility is invalid")
        raw_values = raw["dimension_values"]
        if not isinstance(raw_values, list) or len(raw_values) != len(dimensions):
            raise ValueError("candidate dimension count is invalid")
        by_key = {}
        for item in raw_values:
            if not isinstance(item, dict):
                raise ValueError("candidate dimension value is invalid")
            key = item.get("dimension_key")
            if key in by_key:
                raise ValueError("candidate dimension keys are duplicated")
            by_key[key] = item
        if set(by_key) != {dimension.key for dimension in dimensions}:
            raise ValueError("candidate dimensions do not match the schema")
        values = tuple(
            self._dimension_value(by_key[dimension.key], dimension, packet)
            for dimension in dimensions
        )
        return CandidateProfile(
            candidate_id=packet.candidate_id,
            validity=raw["validity"],
            reason_code=raw["reason_code"],
            evidence_depth=raw["evidence_depth"],
            cohort_eligibility=raw["cohort_eligibility"],
            dimension_values=values,
        )

    def _profile_group(
        self,
        packets: tuple[CandidateEvidencePacket, ...],
        dimensions: tuple[PersonaDimension, ...],
        results: dict[str, CandidateProfile | CandidateProfileFailure],
        before_request: Callable[[], None] | None = None,
        retry_cycle: int = 0,
    ) -> None:
        try:
            generated = self._request(
                packets,
                dimensions,
                before_request=before_request,
                retry_cycle=retry_cycle,
            )
        except ProviderError as error:
            if error.code != "invalid_response":
                raise
            if len(packets) == 1:
                packet = packets[0]
                results[packet.candidate_id] = CandidateProfileFailure(
                    packet.candidate_id, error.code
                )
                return
            midpoint = max(1, len(packets) // 2)
            for group in (packets[:midpoint], packets[midpoint:]):
                if group:
                    self._profile_group(
                        group,
                        dimensions,
                        results,
                        before_request=before_request,
                        retry_cycle=retry_cycle,
                    )
            return
        try:
            data = getattr(generated, "data", None)
            if not isinstance(data, dict) or set(data) != {"profiles"}:
                raise ValueError("candidate batch root is invalid")
            raw_profiles = data["profiles"]
            if not isinstance(raw_profiles, list):
                raise ValueError("candidate profiles must be an array")
            raw_by_id = {}
            for raw in raw_profiles:
                if not isinstance(raw, dict):
                    continue
                candidate_id = raw.get("candidate_id")
                if (
                    not isinstance(candidate_id, str)
                    or candidate_id in raw_by_id
                ):
                    continue
                raw_by_id[candidate_id] = raw
        except (KeyError, TypeError, ValueError):
            raw_by_id = {}

        failed = []
        expected_ids = {packet.candidate_id for packet in packets}
        if set(raw_by_id) - expected_ids:
            raw_by_id = {}
        for packet in packets:
            try:
                raw = raw_by_id[packet.candidate_id]
                results[packet.candidate_id] = self._profile(
                    raw, packet, dimensions
                )
            except (KeyError, TypeError, ValueError):
                failed.append(packet)

        if not failed:
            return
        if len(packets) == 1:
            packet = packets[0]
            results[packet.candidate_id] = CandidateProfileFailure(
                packet.candidate_id, "invalid_response"
            )
            return
        midpoint = max(1, len(failed) // 2)
        for group in (failed[:midpoint], failed[midpoint:]):
            if group:
                self._profile_group(
                    tuple(group),
                    dimensions,
                    results,
                    before_request=before_request,
                    retry_cycle=retry_cycle,
                )

    def profile_batches(
        self,
        packets: Sequence[CandidateEvidencePacket],
        dimensions: Sequence[PersonaDimension],
        *,
        before_request: Callable[[], None] | None = None,
        retry_cycle: int = 0,
    ):
        packets = tuple(packets)
        dimensions = tuple(dimensions)
        if any(not isinstance(item, CandidateEvidencePacket) for item in packets):
            raise TypeError("packets must contain CandidateEvidencePacket")
        if len({packet.candidate_id for packet in packets}) != len(packets):
            raise ValueError("candidate IDs must be unique")
        if (
            len(dimensions) > 8
            or any(not isinstance(item, PersonaDimension) for item in dimensions)
            or len({item.key for item in dimensions}) != len(dimensions)
        ):
            raise ValueError("persona dimensions are invalid")
        for batch in pack_candidate_batches(
            packets,
            max_candidates=self.max_candidates_per_batch,
            max_input_tokens=self.max_input_tokens,
            estimate_tokens=self.estimate_tokens,
        ):
            results = {}
            self._profile_group(
                batch,
                dimensions,
                results,
                before_request=before_request,
                retry_cycle=retry_cycle,
            )
            yield {
                packet.candidate_id: results[packet.candidate_id]
                for packet in batch
            }

    def profile(
        self,
        packets: Sequence[CandidateEvidencePacket],
        dimensions: Sequence[PersonaDimension],
        *,
        before_request: Callable[[], None] | None = None,
        retry_cycle: int = 0,
    ) -> dict[str, CandidateProfile | CandidateProfileFailure]:
        packets = tuple(packets)
        results = {}
        for batch_results in self.profile_batches(
            packets,
            dimensions,
            before_request=before_request,
            retry_cycle=retry_cycle,
        ):
            results.update(batch_results)
        return {
            packet.candidate_id: results[packet.candidate_id]
            for packet in packets
        }
