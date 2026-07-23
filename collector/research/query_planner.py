"""Run-bound dynamic Query Planner with deterministic Python projection."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

from .errors import ProviderError
from .model_client import ModelRequest


_PLATFORMS = frozenset({"rednote", "douyin", "weibo", "zhihu", "other"})
_CONSTRAINT_FIELDS = frozenset(
    {"region", "age", "identity", "experience", "occupation"}
)
_CONSTRAINT_OPERATORS = frozenset({"equals", "contains", "range"})

_QUERY_PLAN_SCHEMA = {
    "type": "object",
    "required": [
        "research_question",
        "requested_sources",
        "target_constraints",
        "search_directions",
    ],
    "properties": {
        "research_question": {"type": "string"},
        "requested_sources": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["platform", "is_evidence_source"],
                "properties": {
                    "platform": {
                        "type": "string",
                        "enum": ["rednote", "douyin", "weibo", "zhihu", "other"],
                    },
                    "is_evidence_source": {"type": "boolean"},
                },
                "additionalProperties": False,
            },
        },
        "target_constraints": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["field", "operator", "value"],
                "properties": {
                    "field": {
                        "type": "string",
                        "enum": [
                            "region",
                            "age",
                            "identity",
                            "experience",
                            "occupation",
                        ],
                    },
                    "operator": {
                        "type": "string",
                        "enum": ["equals", "contains", "range"],
                    },
                    "value": {"type": "string"},
                },
                "additionalProperties": False,
            },
        },
        "search_directions": {
            "type": "array",
            "items": {
                "type": "object",
                "required": [
                    "direction_id",
                    "query_zh",
                    "rationale_internal",
                ],
                "properties": {
                    "direction_id": {"type": "string"},
                    "query_zh": {"type": "string"},
                    "rationale_internal": {"type": "string"},
                },
                "additionalProperties": False,
            },
        },
    },
    "additionalProperties": False,
}


@dataclass(frozen=True)
class RequestedSource:
    platform: str
    is_evidence_source: bool


@dataclass(frozen=True)
class TargetConstraint:
    field: str
    operator: str
    value: str


@dataclass(frozen=True)
class SearchDirection:
    direction_id: str
    query_zh: str
    rationale_internal: str


@dataclass(frozen=True)
class QueryPlan:
    research_question: str
    requested_sources: tuple[RequestedSource, ...]
    target_constraints: tuple[TargetConstraint, ...]
    search_directions: tuple[SearchDirection, ...]


def _invalid_response() -> ProviderError:
    return ProviderError("invalid_response", False, "invalid_response")


def _required_text(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("required non-empty text")
    return value.strip()


def _exact_object(value: Any, fields: set[str]) -> dict:
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError("object fields do not match the query plan contract")
    return value


def _has_chinese(value: str) -> bool:
    return re.search(r"[\u3400-\u9fff]", value) is not None


def _normalized_literal(value: str) -> str:
    return " ".join(value.casefold().split())


def _literal_pattern(value: str) -> str:
    return r"\s+".join(re.escape(part) for part in value.split())


_HUMAN_TARGET = (
    r"(?:users?|people|consumers?|customers?|residents?|famil(?:y|ies)|"
    r"visitors?|participants?|用户|消费者|顾客|客户|居民|家庭|人群|游客|受访者)"
)
_SUBJECT_ACTION = (
    r"(?:evaluate|think|feel|use|prefer|review|say|choose|buy|"
    r"评价|评估|认为|觉得|使用|偏好|选择|购买|怎么看)"
)
def _constraint_field_projection(
    field: str,
    value: str,
    query: str,
) -> str | None:
    normalized_value = _normalized_literal(value)
    normalized_query = _normalized_literal(query)
    if not normalized_value or normalized_value not in normalized_query:
        return None
    literal = _literal_pattern(normalized_value)

    if field == "region":
        patterns = (
            rf"{literal}\s*{_HUMAN_TARGET}",
            rf"{_HUMAN_TARGET}\s*(?:in|from|at|of|位于|来自|居住在)\s*{literal}",
            rf"(?:来自|居住在|位于)\s*{literal}\s*(?:的)?\s*{_HUMAN_TARGET}",
        )
        return field if any(
            re.search(pattern, normalized_query) for pattern in patterns
        ) else None

    if field == "age":
        patterns = (
            rf"\baged\s+{literal}(?:\s+years?\s+old)?"
            rf"(?:\s+{_HUMAN_TARGET})?",
            rf"\b{literal}\s*(?:-| )year(?:-| )old"
            rf"(?:\s+{_HUMAN_TARGET})?",
            rf"\b{literal}\s+years?\s+old(?:\s+{_HUMAN_TARGET})?",
            rf"(?:年龄\s*(?:为|是)?\s*{literal}|{literal}\s*岁)"
            rf"(?:\s*{_HUMAN_TARGET})?",
        )
        return field if any(
            re.search(pattern, normalized_query) for pattern in patterns
        ) else None

    experience_patterns = (
        rf"{literal}\s+(?:owners?|users?|buyers?)\b",
        rf"(?:owners?|users?|buyers?)\s+of\s+{literal}\b",
        rf"(?:use|uses|using|used|own|owns|owned|buy|buys|bought|"
        rf"try|tries|tried)\s+{literal}\b",
        rf"experience\s+with\s+{literal}\b",
        rf"(?:使用过|使用|拥有过|拥有|购买过|购买|买过|试过|体验过|体验)"
        rf"\s*{literal}",
        rf"{literal}\s*(?:用户|车主|买家)",
    )
    full_literal_experience_subject = bool(
        re.search(
            r"(?:owners?|users?|buyers?|用户|车主|买家)$",
            normalized_value,
        )
        and re.search(rf"{literal}\s*{_SUBJECT_ACTION}", normalized_query)
    )
    has_experience_context = full_literal_experience_subject or any(
        re.search(pattern, normalized_query)
        for pattern in experience_patterns
    )
    if has_experience_context:
        return "experience" if field == "experience" else None

    occupation_patterns = (
        rf"(?:work|working|works)\s+as\s+(?:an?\s+)?{literal}",
        rf"{literal}\s+(?:by\s+profession|professionals?|workers?|"
        rf"employees?|practitioners?)",
        rf"(?:profession|occupation)\s*(?:is|as|:)\s*{literal}",
        rf"(?:职业为|职业是|职业|从事)\s*{literal}",
        rf"{literal}\s*(?:从业者|工作者|员工)",
    )
    has_occupation_context = any(
        re.search(pattern, normalized_query)
        for pattern in occupation_patterns
    )
    if has_occupation_context:
        return "occupation" if field == "occupation" else None

    identity_patterns = (
        rf"{literal}.{{0,20}}{_SUBJECT_ACTION}",
        rf"(?:identify|identifies|identified)\s+as\s+{literal}",
        rf"(?:身份为|身份是|认同为)\s*{literal}",
    )
    has_identity_context = any(
        re.search(pattern, normalized_query)
        for pattern in identity_patterns
    )
    if not has_identity_context:
        return None
    if field == "identity":
        return "identity"
    if field == "occupation":
        return "identity"
    return None


def _with_frozen_query_anchor(query_zh: str, original_query: str) -> str:
    """Preserve the complete frozen question without guessing token semantics."""

    return f"{query_zh} ［冻结原题：{original_query}］"


def _without_frozen_query_anchor(query_zh: str, original_query: str) -> str:
    suffix = f" ［冻结原题：{original_query}］"
    if query_zh.endswith(suffix):
        return query_zh[: -len(suffix)].strip()
    return query_zh.strip()


def _plan_payload(plan: QueryPlan) -> dict[str, Any]:
    return {
        "research_question": plan.research_question,
        "requested_sources": [
            {
                "platform": source.platform,
                "is_evidence_source": source.is_evidence_source,
            }
            for source in plan.requested_sources
        ],
        "target_constraints": [
            {
                "field": constraint.field,
                "operator": constraint.operator,
                "value": constraint.value,
            }
            for constraint in plan.target_constraints
        ],
        "search_directions": [
            {
                "direction_id": direction.direction_id,
                "query_zh": direction.query_zh,
                "rationale_internal": direction.rationale_internal,
            }
            for direction in plan.search_directions
        ],
    }


def restore_query_plan(
    payload: Any,
    original_query: str,
    max_directions: int,
) -> QueryPlan:
    """Restore a persisted plan through the same frozen-boundary projection."""

    original_query = _required_text(original_query)
    if type(max_directions) is not int or not 1 <= max_directions <= 8:
        raise ValueError("max_directions must be between 1 and 8")
    root = _exact_object(payload, set(_QUERY_PLAN_SCHEMA["required"]))
    raw_directions = root["search_directions"]
    if not isinstance(raw_directions, list):
        raise ValueError("search_directions must be an array")
    restored_directions = []
    for raw_direction in raw_directions:
        item = _exact_object(
            raw_direction,
            {"direction_id", "query_zh", "rationale_internal"},
        )
        persisted_query = _required_text(item["query_zh"])
        projected_query = _without_frozen_query_anchor(
            persisted_query, original_query
        )
        if (
            not projected_query
            or _with_frozen_query_anchor(projected_query, original_query)
            != persisted_query
        ):
            raise ValueError(
                "persisted direction does not contain the frozen query anchor"
            )
        restored_directions.append(
            {
                "direction_id": item["direction_id"],
                "query_zh": projected_query,
                "rationale_internal": item["rationale_internal"],
            }
        )
    projected = _project_plan(
        {
            "research_question": root["research_question"],
            "requested_sources": root["requested_sources"],
            "target_constraints": root["target_constraints"],
            "search_directions": restored_directions,
        },
        original_query,
        max_directions,
    )
    if _plan_payload(projected) != payload:
        raise ValueError("persisted query plan is not canonical")
    return projected


def _canonical_feedback_payload(
    plan: QueryPlan,
    output_locale: str,
    yield_summary: dict[str, Any],
    expansion_round: int,
) -> str:
    try:
        return json.dumps(
            {
                "existing_plan": _plan_payload(plan),
                "expansion_round": expansion_round,
                "output_locale": output_locale,
                "yield_summary": yield_summary,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("yield_summary must contain finite JSON values") from exc


def _project_plan(data: Any, original_query: str, max_directions: int) -> QueryPlan:
    root = _exact_object(
        data,
        {
            "research_question",
            "requested_sources",
            "target_constraints",
            "search_directions",
        },
    )
    research_question = _required_text(root["research_question"])
    if research_question != original_query:
        raise ValueError("research question changed from the frozen query")

    raw_sources = root["requested_sources"]
    if not isinstance(raw_sources, list) or not raw_sources:
        raise ValueError("requested_sources must not be empty")
    sources = []
    seen_sources = set()
    for raw_source in raw_sources:
        item = _exact_object(
            raw_source, {"platform", "is_evidence_source"}
        )
        platform = _required_text(item["platform"]).casefold()
        is_evidence_source = item["is_evidence_source"]
        if platform not in _PLATFORMS or type(is_evidence_source) is not bool:
            raise ValueError("unknown source platform or invalid source flag")
        identity = (platform, is_evidence_source)
        if identity in seen_sources:
            continue
        seen_sources.add(identity)
        sources.append(RequestedSource(platform, is_evidence_source))
    if not any(
        source.platform == "rednote" and source.is_evidence_source
        for source in sources
    ):
        raise ValueError("query plan changed the frozen REDnote boundary")
    if any(
        source.platform != "rednote" and source.is_evidence_source
        for source in sources
    ):
        raise ValueError("query plan expanded beyond the frozen source boundary")

    raw_constraints = root["target_constraints"]
    if not isinstance(raw_constraints, list):
        raise ValueError("target_constraints must be an array")
    constraints = []
    seen_constraints = set()
    for raw_constraint in raw_constraints:
        item = _exact_object(raw_constraint, {"field", "operator", "value"})
        field = _required_text(item["field"]).casefold()
        operator = _required_text(item["operator"]).casefold()
        value = _required_text(item["value"])
        if field not in _CONSTRAINT_FIELDS or operator not in _CONSTRAINT_OPERATORS:
            raise ValueError("unknown target constraint")
        projected_field = _constraint_field_projection(
            field, value, original_query
        )
        if projected_field is None:
            raise ValueError(
                "target constraint is not explicit in the frozen research question"
            )
        identity = (projected_field, operator, value.casefold())
        if identity in seen_constraints:
            continue
        seen_constraints.add(identity)
        constraints.append(
            TargetConstraint(projected_field, operator, value)
        )

    raw_directions = root["search_directions"]
    if (
        not isinstance(raw_directions, list)
        or not 1 <= len(raw_directions) <= max_directions
    ):
        raise ValueError("search direction count is outside the configured range")
    directions = []
    direction_ids = set()
    direction_queries = set()
    for raw_direction in raw_directions:
        item = _exact_object(
            raw_direction,
            {"direction_id", "query_zh", "rationale_internal"},
        )
        direction_id = _required_text(item["direction_id"])
        query_zh = _required_text(item["query_zh"])
        rationale = _required_text(item["rationale_internal"])
        if direction_id in direction_ids:
            raise ValueError("direction ids must be unique")
        direction_ids.add(direction_id)
        if not _has_chinese(query_zh):
            raise ValueError("search directions must contain Chinese")
        normalized_query = " ".join(query_zh.casefold().split())
        if normalized_query in direction_queries:
            continue
        direction_queries.add(normalized_query)
        directions.append(
            SearchDirection(
                direction_id,
                _with_frozen_query_anchor(query_zh, original_query),
                rationale,
            )
        )
    if not directions:
        raise ValueError("search directions must not be empty after deduplication")

    return QueryPlan(
        research_question=research_question,
        requested_sources=tuple(sources),
        target_constraints=tuple(constraints),
        search_directions=tuple(directions),
    )


class QueryPlanner:
    """Generate one internal search plan for an already-created StudyRun."""

    def __init__(
        self,
        model_client,
        *,
        study_run_id: str,
        max_directions: int,
        max_tokens: int,
    ):
        if not isinstance(study_run_id, str) or not study_run_id.strip():
            raise ValueError("study_run_id must be a non-empty string")
        if getattr(model_client, "study_run_id", None) != study_run_id:
            raise ValueError("ModelClient must be bound to this StudyRun")
        if getattr(model_client, "stage", None) != "collecting":
            raise ValueError("Query Planner requires a collecting ModelClient")
        if type(max_directions) is not int or not 1 <= max_directions <= 8:
            raise ValueError("max_directions must be between 1 and 8")
        if type(max_tokens) is not int or max_tokens <= 0:
            raise ValueError("max_tokens must be a positive integer")
        self.model_client = model_client
        self.study_run_id = study_run_id
        self.max_directions = max_directions
        self.max_tokens = max_tokens

    def plan(self, query: str, output_locale: str) -> QueryPlan:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty string")
        if output_locale not in {"en", "zh-CN"}:
            raise ValueError("output_locale must be en or zh-CN")
        query = query.strip()
        assert_frozen_plan = getattr(
            self.model_client, "assert_frozen_plan", None
        )
        if not callable(assert_frozen_plan):
            raise ValueError(
                "ModelClient must validate the live run's frozen plan"
            )
        assert_frozen_plan(query, output_locale)
        request = ModelRequest(
            call_key=f"query-planner:{self.study_run_id}:v1",
            operation="query_plan",
            messages=(
                {
                    "role": "system",
                    "content": (
                        "Create a REDnote-only research search plan as strict JSON. "
                        "Search directions must be Chinese and must not add "
                        "unsupported target constraints or evidence sources. "
                        "Python appends the complete frozen original question to "
                        "each projected direction, so do not translate by dropping "
                        "or replacing its topic. Constraint values must quote exact "
                        "wording from the original question so Python can verify "
                        "the confirmed target boundary. Internal rationales are "
                        "never user-visible."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"output_locale={output_locale}\n"
                        f"original_research_question={query}"
                    ),
                },
            ),
            max_tokens=self.max_tokens,
            temperature=0,
            json_schema=_QUERY_PLAN_SCHEMA,
        )
        result = self.model_client.generate_json(request)
        try:
            return _project_plan(result.data, query, self.max_directions)
        except (TypeError, ValueError, KeyError):
            raise _invalid_response() from None

    def expand(
        self,
        existing_plan: QueryPlan,
        output_locale: str,
        yield_summary: dict[str, Any],
        expansion_round: int,
    ) -> tuple[SearchDirection, ...]:
        """Return only new directions while preserving the frozen plan boundary."""

        if not isinstance(existing_plan, QueryPlan):
            raise TypeError("existing_plan must be a QueryPlan")
        if output_locale not in {"en", "zh-CN"}:
            raise ValueError("output_locale must be en or zh-CN")
        if type(yield_summary) is not dict:
            raise TypeError("yield_summary must be a JSON object")
        if type(expansion_round) is not int or expansion_round < 1:
            raise ValueError("expansion_round must be a positive integer")
        if not 1 <= len(existing_plan.search_directions) <= self.max_directions:
            raise ValueError("existing_plan direction count is outside the budget")

        assert_frozen_plan = getattr(
            self.model_client, "assert_frozen_plan", None
        )
        if not callable(assert_frozen_plan):
            raise ValueError(
                "ModelClient must validate the live run's frozen plan"
            )
        assert_frozen_plan(existing_plan.research_question, output_locale)

        canonical_payload = _canonical_feedback_payload(
            existing_plan,
            output_locale,
            yield_summary,
            expansion_round,
        )
        remaining_directions = (
            self.max_directions - len(existing_plan.search_directions)
        )
        if remaining_directions == 0:
            return ()

        digest = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()
        request = ModelRequest(
            call_key=(
                f"query-planner-expand:{self.study_run_id}:"
                f"r{expansion_round}:{digest}:v1"
            ),
            operation="query_plan_expand",
            messages=(
                {
                    "role": "system",
                    "content": (
                        "Expand a REDnote-only research search plan as strict JSON. "
                        "Return the complete frozen research question, requested "
                        "sources, and target constraints unchanged, plus only "
                        "candidate new Chinese search directions. Do not reuse "
                        "existing direction IDs. Python rejects any frozen-boundary "
                        "change and returns only directions not already present."
                    ),
                },
                {
                    "role": "user",
                    "content": canonical_payload,
                },
            ),
            max_tokens=self.max_tokens,
            temperature=0,
            json_schema=_QUERY_PLAN_SCHEMA,
        )
        result = self.model_client.generate_json(request)
        try:
            projected = _project_plan(
                result.data,
                existing_plan.research_question,
                remaining_directions,
            )
            if (
                projected.research_question != existing_plan.research_question
                or projected.requested_sources != existing_plan.requested_sources
                or projected.target_constraints != existing_plan.target_constraints
            ):
                raise ValueError("feedback expansion changed the frozen boundary")

            existing_ids = {
                direction.direction_id
                for direction in existing_plan.search_directions
            }
            if any(
                direction.direction_id in existing_ids
                for direction in projected.search_directions
            ):
                raise ValueError("feedback expansion reused a direction id")
            existing_queries = {
                _normalized_literal(
                    _without_frozen_query_anchor(
                        direction.query_zh,
                        existing_plan.research_question,
                    )
                )
                for direction in existing_plan.search_directions
            }
            return tuple(
                direction
                for direction in projected.search_directions
                if _normalized_literal(
                    _without_frozen_query_anchor(
                        direction.query_zh,
                        existing_plan.research_question,
                    )
                )
                not in existing_queries
            )
        except (TypeError, ValueError, KeyError):
            raise _invalid_response() from None
