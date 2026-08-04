"""Evidence-isolated Candidate Persona profiling in bounded microbatches."""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Callable, Literal, Mapping, Sequence

from .errors import ProviderError
from .filters import FilterCandidate, deterministic_filter
from .model_client import ModelRequest
from .query_planner import PersonaDimension, QueryPlan


@dataclass(frozen=True)
class CandidateEvidencePacket:
    candidate_id: str
    source_account_id: str
    display_name: str
    post_evidence_ref: str
    evidence_text_by_ref: Mapping[str, str]
    expression_context_refs: Mapping[str, tuple[str, ...]]
    allowed_evidence_refs: frozenset[str]
    direction_id: str

    def __post_init__(self) -> None:
        for field_name in (
            "candidate_id",
            "source_account_id",
            "display_name",
            "post_evidence_ref",
            "direction_id",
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


_VISIBLE_SIGNAL = re.compile(r"[A-Za-z0-9\u3400-\u9fff]")


def _failure(
    packet: CandidateEvidencePacket,
    error_code: str,
) -> CandidateProfileFailure:
    return CandidateProfileFailure(packet.candidate_id, error_code)


def _na_dimension(
    dimension: PersonaDimension,
) -> DimensionValue:
    return DimensionValue(dimension.key, None, "NA", "low", ())


def _canonical_confidence(raw: Any) -> Literal["low", "medium", "high"] | None:
    if isinstance(raw, str) and raw in {"low", "medium", "high"}:
        return raw
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    value = float(raw)
    if not math.isfinite(value) or value < 0 or value > 1:
        return None
    if value < 0.4:
        return "low"
    if value < 0.8:
        return "medium"
    return "high"


def _candidate_quality(packet: CandidateEvidencePacket) -> tuple[str, str]:
    own_texts = tuple(
        packet.evidence_text_by_ref[ref]
        for ref in packet.expression_context_refs
    )
    decision = deterministic_filter(
        FilterCandidate(
            source_account_id=packet.source_account_id,
            nickname=packet.display_name,
            bio_text="",
            expressions=own_texts,
            direction_query="candidate_profile",
        )
    )
    if decision.status != "accepted":
        return "invalid", decision.reason_code
    for text in own_texts:
        visible = "".join(_VISIBLE_SIGNAL.findall(text.casefold()))
        if len(visible) >= 4 and len(set(visible)) == 1:
            return "invalid", "low_signal_expression"
    return "usable", "quality_passed"


def _canonical_dimension(
    packet: CandidateEvidencePacket,
    dimension: PersonaDimension,
    raw: Any,
) -> DimensionValue:
    required = {
        "dimension_key",
        "value",
        "status",
        "confidence",
        "evidence_refs",
    }
    if not isinstance(raw, dict) or set(raw) != required:
        return _na_dimension(dimension)
    status = raw.get("status")
    if status == "explicit":
        status = "evidenced"
    refs = raw.get("evidence_refs")
    if not isinstance(refs, list) or any(
        not isinstance(ref, str) or not ref for ref in refs
    ) or len(refs) != len(set(refs)):
        return _na_dimension(dimension)
    confidence = _canonical_confidence(raw.get("confidence"))
    if confidence is None:
        return _na_dimension(dimension)
    if status == "NA":
        if raw.get("value") is None and not refs:
            return _na_dimension(dimension)
        return _na_dimension(dimension)
    if status != "evidenced":
        return _na_dimension(dimension)
    if not set(refs) <= packet.allowed_evidence_refs:
        return _na_dimension(dimension)
    own_refs = set(packet.expression_context_refs)
    if not refs or not set(refs) <= own_refs:
        return _na_dimension(dimension)
    value = raw.get("value")
    if dimension.value_type == "multi_label":
        if not isinstance(value, list) or not value or any(
            not isinstance(item, str) or not item.strip() for item in value
        ):
            return _na_dimension(dimension)
        canonical_value: str | tuple[str, ...] = tuple(
            dict.fromkeys(item.strip() for item in value)
        )
    else:
        if not isinstance(value, str) or not value.strip():
            return _na_dimension(dimension)
        canonical_value = value.strip()
    return DimensionValue(
        dimension.key,
        canonical_value,
        "evidenced",
        confidence,
        tuple(dict.fromkeys(refs)),
    )


def canonicalize_candidate_profile(
    packet: CandidateEvidencePacket,
    dimensions: tuple[PersonaDimension, ...],
    model_value: Any,
) -> CandidateProfile | CandidateProfileFailure:
    """Rebuild one Candidate from local Evidence and field-level model hints."""

    if not isinstance(packet, CandidateEvidencePacket):
        raise TypeError("packet must be a CandidateEvidencePacket")
    if (
        not isinstance(dimensions, tuple)
        or any(not isinstance(item, PersonaDimension) for item in dimensions)
        or len({item.key for item in dimensions}) != len(dimensions)
    ):
        raise ValueError("persona dimensions are invalid")
    if not isinstance(model_value, dict):
        return _failure(packet, "invalid_response")
    if model_value.get("candidate_id") != packet.candidate_id:
        return _failure(packet, "invalid_response")
    if "relevant" not in model_value:
        return _failure(packet, "invalid_response")
    relevant = model_value["relevant"]
    if type(relevant) is not bool:
        return _failure(packet, "invalid_response")
    raw_values = model_value.get("dimension_values")
    if not isinstance(raw_values, list):
        return _failure(packet, "invalid_response")

    raw_by_key: dict[str, list[dict[str, Any]]] = {}
    for raw in raw_values:
        if not isinstance(raw, dict):
            continue
        key = raw.get("dimension_key")
        if isinstance(key, str):
            raw_by_key.setdefault(key, []).append(raw)

    values = []
    for dimension in dimensions:
        matches = raw_by_key.get(dimension.key, [])
        raw = matches[0] if len(matches) == 1 else None
        value = _canonical_dimension(
            packet,
            dimension,
            raw,
        )
        values.append(value)

    validity, reason_code = _candidate_quality(packet)
    if validity == "usable" and not relevant:
        validity, reason_code = "invalid", "not_relevant"
    normalized_own_texts = {
        " ".join(packet.evidence_text_by_ref[ref].casefold().split())
        for ref in packet.expression_context_refs
        if packet.evidence_text_by_ref[ref].strip()
    }
    expression_count = len(normalized_own_texts)
    evidence_depth = (
        "rich"
        if expression_count >= 3
        else "moderate"
        if expression_count == 2
        else "thin"
    )
    return CandidateProfile(
        candidate_id=packet.candidate_id,
        validity=validity,
        reason_code=reason_code,
        evidence_depth=evidence_depth,
        cohort_eligibility="unknown",
        dimension_values=tuple(values),
    )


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
                    "relevant",
                    "dimension_values",
                ],
                "properties": {
                    "candidate_id": {"type": "string"},
                    "relevant": {"type": "boolean"},
                    "validity": {},
                    "reason_code": {},
                    "evidence_depth": {},
                    "cohort_eligibility": {},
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
        query_plan: QueryPlan,
        max_candidates_per_batch: int,
        max_input_tokens: int,
        max_output_tokens: int,
        estimate_tokens: Callable[[CandidateEvidencePacket], int],
    ) -> None:
        if getattr(model_client, "study_run_id", None) != study_run_id:
            raise ValueError("ModelClient must be bound to this StudyRun")
        if getattr(model_client, "stage", None) != "collecting":
            raise ValueError("candidate profiling requires collecting stage")
        if not isinstance(query_plan, QueryPlan):
            raise TypeError("query_plan must be the frozen QueryPlan")
        if (
            not isinstance(query_plan.research_question, str)
            or not query_plan.research_question.strip()
        ):
            raise ValueError("query_plan requires the frozen research question")
        direction_by_id = {
            direction.direction_id: direction
            for direction in query_plan.search_directions
        }
        if (
            not direction_by_id
            or len(direction_by_id) != len(query_plan.search_directions)
        ):
            raise ValueError("query_plan requires unique search directions")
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
        self.query_plan = query_plan
        self._direction_by_id = direction_by_id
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

    def _candidate_payload(
        self, packet: CandidateEvidencePacket
    ) -> dict[str, Any]:
        try:
            direction = self._direction_by_id[packet.direction_id]
        except KeyError:
            raise ValueError(
                "candidate direction is outside the frozen QueryPlan"
            ) from None
        return {
            "candidate_id": packet.candidate_id,
            "source_account_id": packet.source_account_id,
            "display_name": packet.display_name,
            "research_question": self.query_plan.research_question,
            "direction": {
                "direction_id": direction.direction_id,
                "keyword": direction.keyword,
                "intent_internal": direction.intent_internal,
                "expected_signal_internal": direction.expected_signal_internal,
                "initial_priority": direction.initial_priority,
            },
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
                        "context. Judge relevance against the frozen research "
                        "question and that candidate's frozen search direction. "
                        "Never infer missing attributes. Return one "
                        "boolean relevant decision and one "
                        "value per frozen dimension. For every dimension, status "
                        "must be exactly \"evidenced\" or \"NA\". Never return "
                        "\"explicit\", \"implicit\", \"inferred\", \"unsupported\", "
                        "\"not_supported\", or \"not_mentioned\" as a status. Use "
                        "confidence must be exactly \"low\", \"medium\", or \"high\". "
                        "NA with null value, low confidence, and no Evidence refs "
                        "when the candidate's own expression does not directly "
                        "support a value. Every evidenced value must cite only "
                        "the candidate's own supplied expression Evidence refs. "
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

    def _profile(
        self,
        raw: Any,
        packet: CandidateEvidencePacket,
        dimensions: tuple[PersonaDimension, ...],
    ) -> CandidateProfile | CandidateProfileFailure:
        return canonicalize_candidate_profile(packet, dimensions, raw)

    def _profile_group(
        self,
        packets: tuple[CandidateEvidencePacket, ...],
        dimensions: tuple[PersonaDimension, ...],
        results: dict[str, CandidateProfile | CandidateProfileFailure],
        before_request: Callable[[], None] | None = None,
        retry_cycle: int = 0,
    ):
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
                result = _failure(
                    packet,
                    error.code,
                )
                results[packet.candidate_id] = result
                yield {packet.candidate_id: result}
                return
            midpoint = max(1, len(packets) // 2)
            for group in (packets[:midpoint], packets[midpoint:]):
                if group:
                    yield from self._profile_group(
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
            duplicate_ids = set()
            for raw in raw_profiles:
                if not isinstance(raw, dict):
                    continue
                candidate_id = raw.get("candidate_id")
                if not isinstance(candidate_id, str):
                    continue
                if candidate_id in raw_by_id:
                    duplicate_ids.add(candidate_id)
                    continue
                raw_by_id[candidate_id] = raw
        except (KeyError, TypeError, ValueError):
            raw_by_id = {}
            duplicate_ids = set()

        response_results: dict[
            str, CandidateProfile | CandidateProfileFailure
        ] = {}
        failed: list[
            tuple[CandidateEvidencePacket, CandidateProfileFailure | None]
        ] = []
        for packet in packets:
            if packet.candidate_id in duplicate_ids:
                failed.append(
                    (
                        packet,
                        _failure(
                            packet,
                            "invalid_response",
                        ),
                    )
                )
                continue
            try:
                raw = raw_by_id[packet.candidate_id]
                result = self._profile(
                    raw, packet, dimensions
                )
            except (KeyError, TypeError, ValueError):
                failed.append((packet, None))
                continue
            if isinstance(result, CandidateProfileFailure):
                failed.append((packet, result))
                continue
            results[packet.candidate_id] = result
            response_results[packet.candidate_id] = result

        if response_results:
            yield response_results

        if not failed:
            return
        if len(packets) == 1:
            packet = packets[0]
            prior_failure = next(
                (
                    failure
                    for failed_packet, failure in failed
                    if failed_packet.candidate_id == packet.candidate_id
                    and failure is not None
                ),
                None,
            )
            result = prior_failure or _failure(
                packet,
                "invalid_response",
            )
            results[packet.candidate_id] = result
            yield {packet.candidate_id: result}
            return
        failed_packets = [packet for packet, _failure_value in failed]
        midpoint = max(1, len(failed_packets) // 2)
        for group in (
            failed_packets[:midpoint],
            failed_packets[midpoint:],
        ):
            if group:
                yield from self._profile_group(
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
            yield from self._profile_group(
                batch,
                dimensions,
                results,
                before_request=before_request,
                retry_cycle=retry_cycle,
            )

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
