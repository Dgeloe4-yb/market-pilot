"""Run-bound dynamic Query Planner with deterministic Python projection."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Literal

from .errors import ProviderError
from .model_client import ModelRequest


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
        "persona_dimension_schema",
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
                        "enum": ["rednote"],
                    },
                    "is_evidence_source": {
                        "type": "boolean",
                        "enum": [True],
                    },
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
        "persona_dimension_schema": {
            "type": "array",
            "items": {
                "type": "object",
                "required": [
                    "key",
                    "label",
                    "description",
                    "value_type",
                    "evidence_rule",
                    "allow_na",
                ],
                "properties": {
                    "key": {
                        "type": "string",
                        "pattern": r"^[a-z][a-z0-9_]{0,63}$",
                    },
                    "label": {"type": "string"},
                    "description": {"type": "string"},
                    "value_type": {
                        "type": "string",
                        "enum": [
                            "single_label",
                            "multi_label",
                            "short_text",
                        ],
                    },
                    "evidence_rule": {"type": "string"},
                    "allow_na": {"type": "boolean", "enum": [True]},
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
                    "keyword",
                    "intent_internal",
                    "expected_signal_internal",
                    "initial_priority",
                ],
                "properties": {
                    "direction_id": {"type": "string"},
                    "keyword": {"type": "string"},
                    "intent_internal": {"type": "string"},
                    "expected_signal_internal": {"type": "string"},
                    "initial_priority": {
                        "type": "integer",
                        "enum": [1, 2, 3, 4, 5],
                    },
                },
                "additionalProperties": False,
            },
        },
    },
    "additionalProperties": False,
}

_EXPANSION_SCHEMA = {
    "type": "object",
    "required": ["directions", "no_new_direction"],
    "properties": {
        "directions": {
            "type": "array",
            "items": {
                "type": "object",
                "required": [
                    "keyword",
                    "intent_internal",
                    "expected_signal_internal",
                    "initial_priority",
                ],
                "properties": {
                    "keyword": {"type": "string"},
                    "intent_internal": {"type": "string"},
                    "expected_signal_internal": {"type": "string"},
                    "initial_priority": {
                        "type": "integer",
                        "enum": [1, 2, 3, 4, 5],
                    },
                },
                "additionalProperties": False,
            },
        },
        "no_new_direction": {"type": "boolean"},
    },
    "additionalProperties": False,
}

PLANNER_VALIDATION_CODES = frozenset(
    {
        "response_not_object",
        "missing_required_field",
        "invalid_field_type",
        "direction_count_exceeds_slots",
        "keyword_invalid",
        "historical_keyword_duplicate",
        "no_new_conflict",
    }
)


class PlannerOutputInvalid(Exception):
    """Safe signal that three Planner contract attempts were rejected."""

    __slots__ = ("next_retry_cycle", "validation_codes")

    def __init__(
        self,
        next_retry_cycle: int,
        validation_codes: tuple[str, ...],
    ) -> None:
        if type(next_retry_cycle) is not int or next_retry_cycle < 1:
            raise ValueError("next_retry_cycle must be a positive integer")
        if (
            not isinstance(validation_codes, tuple)
            or len(validation_codes) != 3
            or any(
                code not in PLANNER_VALIDATION_CODES
                for code in validation_codes
            )
        ):
            raise ValueError("validation_codes must contain three safe codes")
        super().__init__()
        self.next_retry_cycle = next_retry_cycle
        self.validation_codes = validation_codes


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
class PersonaDimension:
    key: str
    label: str
    description: str
    value_type: Literal["single_label", "multi_label", "short_text"]
    evidence_rule: str
    allow_na: bool


@dataclass(frozen=True)
class SearchDirection:
    direction_id: str
    keyword: str
    intent_internal: str
    expected_signal_internal: str = ""
    initial_priority: int = 1

    @property
    def query_zh(self) -> str:
        """Temporary read-only alias for v1 collector callers during migration."""

        return self.keyword

    @property
    def rationale_internal(self) -> str:
        """Temporary read-only alias for v1 progress callers during migration."""

        return self.intent_internal


@dataclass(frozen=True)
class QueryPlan:
    research_question: str
    requested_sources: tuple[RequestedSource, ...]
    target_constraints: tuple[TargetConstraint, ...]
    persona_dimension_schema: tuple[PersonaDimension, ...] = ()
    search_directions: tuple[SearchDirection, ...] = ()

    def __post_init__(self) -> None:
        if (
            not self.search_directions
            and self.persona_dimension_schema
            and all(
                isinstance(item, SearchDirection)
                for item in self.persona_dimension_schema
            )
        ):
            object.__setattr__(
                self, "search_directions", self.persona_dimension_schema
            )
            object.__setattr__(self, "persona_dimension_schema", ())


@dataclass(frozen=True)
class DirectionExpansion:
    directions: tuple[SearchDirection, ...]
    no_new_direction: bool

    def __post_init__(self) -> None:
        if not isinstance(self.directions, tuple) or any(
            not isinstance(item, SearchDirection)
            for item in self.directions
        ):
            raise TypeError("directions must contain SearchDirection values")
        if type(self.no_new_direction) is not bool:
            raise TypeError("no_new_direction must be a boolean")
        if self.no_new_direction != (not self.directions):
            raise ValueError(
                "no_new_direction must match whether directions are empty"
            )


def _invalid_response() -> ProviderError:
    return ProviderError("invalid_response", False, "invalid_response")


def _initial_plan_validation_code(data: Any, original_query: str) -> str:
    if not isinstance(data, dict):
        return "response_not_object"
    required = set(_QUERY_PLAN_SCHEMA["required"])
    if not required.issubset(data):
        return "missing_required_field"
    directions = data.get("search_directions")
    if isinstance(directions, list):
        normalized_keywords: set[str] = set()
        for direction in directions:
            if not isinstance(direction, dict):
                continue
            try:
                _validated_keyword(
                    direction.get("keyword"),
                    original_query,
                    normalized_keywords,
                )
            except (TypeError, ValueError):
                return "keyword_invalid"
    return "invalid_field_type"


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
_HARD_CONSTRAINT_CUE = re.compile(
    r"(?:仅限|只限|仅研究|只研究|必须|限定|排除|不包括|不包含|"
    r"目标受访者|受访者要求|eligible\s+respondents?|only|must|"
    r"limited\s+to|exclude)",
    re.IGNORECASE,
)


def _has_explicit_hard_constraint(value: str, query: str) -> bool:
    normalized_value = _normalized_literal(value)
    if not normalized_value:
        return False
    clauses = re.split(r"[，。！？,;；\r\n]+", _normalized_literal(query))
    return any(
        normalized_value in clause and _HARD_CONSTRAINT_CUE.search(clause)
        for clause in clauses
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
    compound_human_context = bool(
        re.search(
            rf"{literal}[^\s，。！？,;；]{{0,4}}{_HUMAN_TARGET}",
            normalized_query,
        )
    )

    if field == "region":
        patterns = (
            rf"{literal}\s*{_HUMAN_TARGET}",
            rf"{literal}[^\s，。！？,;；]{{0,4}}{_HUMAN_TARGET}",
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
    chinese_pet_care_cohort = bool(
        re.fullmatch(r"(?:养|饲养)[^\s]{1,12}", normalized_value)
        and (
            re.search(rf"{literal}\s*人群", normalized_query)
            or (
                re.search(r"(?:人群|用户|人士|家庭)$", normalized_value)
                and re.search(literal, normalized_query)
            )
        )
    )
    has_experience_context = (
        full_literal_experience_subject
        or chinese_pet_care_cohort
        or any(
            re.search(pattern, normalized_query)
            for pattern in experience_patterns
        )
    )
    if has_experience_context:
        if field == "experience" or (chinese_pet_care_cohort and field == "identity"):
            return "experience"
        return None

    occupation_patterns = (
        rf"(?:work|working|works)\s+as\s+(?:an?\s+)?{literal}",
        rf"{literal}\s+(?:by\s+profession|professionals?|workers?|"
        rf"employees?|practitioners?)",
        rf"(?:profession|occupation)\s*(?:is|as|:)\s*{literal}",
        rf"(?:职业为|职业是|职业|从事)\s*{literal}",
        rf"{literal}\s*(?:从业者|工作者|员工)",
    )
    has_occupation_context = (
        field == "occupation" and compound_human_context
    ) or any(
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
    full_literal_identity_cohort = compound_human_context or bool(
        re.search(rf"{_HUMAN_TARGET}$", normalized_value)
        and re.search(rf"{literal}\s*(?:的|如何|怎么看|$)", normalized_query)
    )
    has_identity_context = full_literal_identity_cohort or any(
        re.search(pattern, normalized_query) for pattern in identity_patterns
    )
    if not has_identity_context:
        return None
    if field == "identity":
        return "identity"
    if field == "occupation":
        return "identity"
    return None


def _clearly_non_persona_constraint(field: str, value: str, query: str) -> bool:
    normalized_value = _normalized_literal(value)
    normalized_query = _normalized_literal(query)
    if not normalized_value or normalized_value not in normalized_query:
        return False
    if re.search(rf"{_HUMAN_TARGET}$", normalized_value):
        return False
    literal = _literal_pattern(normalized_value)
    non_persona_nouns = (
        r"(?:品牌|公司|企业|产品|市场|问题|症状|趋势|需求|卖点|包装|功能)"
    )
    audience_relation = r"(?:面向|针对|服务(?:于)?|聚焦|主打|专为|给|向)"
    if re.search(
        rf"{literal}(?:(?!{_HUMAN_TARGET})[^，。！？,;；\n]){{0,24}}"
        rf"{audience_relation}(?:(?![，。！？,;；\n]).){{0,16}}{_HUMAN_TARGET}",
        normalized_query,
    ):
        return True
    if re.search(
        rf"{literal}(?:(?!{_HUMAN_TARGET})[^，。！？,;；\n]){{0,24}}"
        rf"(?:为(?:(?![，。！？,;；\n]).){{0,12}}{_HUMAN_TARGET}(?:(?![，。！？,;；\n]).){{0,8}}提供"
        rf"|以(?:(?![，。！？,;；\n]).){{0,12}}{_HUMAN_TARGET}为(?:(?![，。！？,;；\n]).){{0,8}}(?:顾客|客户|用户|受众|对象))",
        normalized_query,
    ):
        return True
    if re.search(
        rf"{literal}(?:(?!(?:{_HUMAN_TARGET}|{_SUBJECT_ACTION}))[^，。！？,;；\n]){{0,16}}{non_persona_nouns}",
        normalized_query,
    ):
        return True
    if field == "region" and re.search(
        rf"{non_persona_nouns}[^\s，。！？,;；]{{0,2}}{literal}", normalized_query
    ):
        return True
    return False


_DIMENSION_FIELDS = {
    "key",
    "label",
    "description",
    "value_type",
    "evidence_rule",
    "allow_na",
}
_DIRECTION_FIELDS = {
    "direction_id",
    "keyword",
    "intent_internal",
    "expected_signal_internal",
    "initial_priority",
}
_KEYWORD_PUNCTUATION = re.compile(r"[，,。！？?!；;：:\[\]［］【】（）()\r\n]")
_FORBIDDEN_KEYWORD_MARKERS = (
    "冻结原题",
    "原始问题",
    "研究问题",
    "内部理由",
    "预期信号",
)


def _validated_keyword(
    value: Any,
    original_query: str,
    normalized_keywords: set[str],
) -> str:
    keyword = _required_text(value)
    normalized_keyword = _normalized_literal(keyword)
    if (
        not _has_chinese(keyword)
        or len(keyword) > 20
        or len(keyword.split()) > 4
        or _KEYWORD_PUNCTUATION.search(keyword)
        or original_query in keyword
        or any(marker in keyword for marker in _FORBIDDEN_KEYWORD_MARKERS)
        or normalized_keyword in normalized_keywords
    ):
        raise ValueError("provider keyword is polluted or duplicated")
    normalized_keywords.add(normalized_keyword)
    return keyword


def _v2_plan_payload(plan: QueryPlan) -> dict[str, Any]:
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
        "persona_dimension_schema": [
            {
                "key": dimension.key,
                "label": dimension.label,
                "description": dimension.description,
                "value_type": dimension.value_type,
                "evidence_rule": dimension.evidence_rule,
                "allow_na": dimension.allow_na,
            }
            for dimension in plan.persona_dimension_schema
        ],
        "search_directions": [
            {
                "direction_id": direction.direction_id,
                "keyword": direction.keyword,
                "intent_internal": direction.intent_internal,
                "expected_signal_internal": (
                    direction.expected_signal_internal
                ),
                "initial_priority": direction.initial_priority,
            }
            for direction in plan.search_directions
        ],
    }


def _project_v2_plan(
    data: Any,
    original_query: str,
    max_directions: int,
    max_persona_dimensions: int,
) -> QueryPlan:
    root = _exact_object(data, set(_QUERY_PLAN_SCHEMA["required"]))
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
        if platform != "rednote" or is_evidence_source is not True:
            raise ValueError("query plan changed the REDnote evidence boundary")
        identity = (platform, is_evidence_source)
        if identity in seen_sources:
            raise ValueError("requested sources must be unique")
        seen_sources.add(identity)
        sources.append(RequestedSource(platform, is_evidence_source))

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
        if not _has_explicit_hard_constraint(value, original_query):
            continue
        if _clearly_non_persona_constraint(field, value, original_query):
            continue
        projected_field = _constraint_field_projection(
            field, value, original_query
        )
        if projected_field is None:
            raise ValueError("target constraint is not evidenced by the query")
        identity = (projected_field, operator, value.casefold())
        if identity in seen_constraints:
            raise ValueError("target constraints must be unique")
        seen_constraints.add(identity)
        constraints.append(
            TargetConstraint(projected_field, operator, value)
        )

    raw_dimensions = root["persona_dimension_schema"]
    if (
        not isinstance(raw_dimensions, list)
        or len(raw_dimensions) > max_persona_dimensions
    ):
        raise ValueError("persona dimension count is outside the configured range")
    dimensions = []
    dimension_keys = set()
    for raw_dimension in raw_dimensions:
        item = _exact_object(raw_dimension, _DIMENSION_FIELDS)
        key = _required_text(item["key"])
        if (
            re.fullmatch(r"[a-z][a-z0-9_]{0,63}", key) is None
            or key in dimension_keys
        ):
            raise ValueError("persona dimension key is unsafe or duplicated")
        dimension_keys.add(key)
        value_type = _required_text(item["value_type"])
        if value_type not in {
            "single_label",
            "multi_label",
            "short_text",
        }:
            raise ValueError("unsupported persona dimension value type")
        if item["allow_na"] is not True:
            raise ValueError("persona dimensions must allow NA")
        dimensions.append(
            PersonaDimension(
                key=key,
                label=_required_text(item["label"]),
                description=_required_text(item["description"]),
                value_type=value_type,
                evidence_rule=_required_text(item["evidence_rule"]),
                allow_na=True,
            )
        )

    raw_directions = root["search_directions"]
    if (
        not isinstance(raw_directions, list)
        or not 1 <= len(raw_directions) <= max_directions
    ):
        raise ValueError("search direction count is outside the configured range")
    directions = []
    provided_direction_ids = []
    normalized_keywords = set()
    provided_priorities = []
    for raw_direction in raw_directions:
        item = _exact_object(raw_direction, _DIRECTION_FIELDS)
        direction_id = _required_text(item["direction_id"])
        provided_direction_ids.append(direction_id)
        keyword = _validated_keyword(
            item["keyword"],
            original_query,
            normalized_keywords,
        )
        priority = item["initial_priority"]
        if (
            type(priority) is not int
            or not 1 <= priority <= 5
        ):
            raise ValueError("direction priority is invalid")
        provided_priorities.append(priority)
        directions.append(
            SearchDirection(
                direction_id=direction_id,
                keyword=keyword,
                intent_internal=_required_text(item["intent_internal"]),
                expected_signal_internal=_required_text(
                    item["expected_signal_internal"]
                ),
                initial_priority=priority,
            )
        )
    canonical_ids = (
        len(set(provided_direction_ids)) == len(provided_direction_ids)
        and all(
            re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", direction_id)
            is not None
            for direction_id in provided_direction_ids
        )
    )
    canonical_priorities = set(provided_priorities) == set(
        range(1, len(directions) + 1)
    )
    if canonical_ids and canonical_priorities:
        directions.sort(key=lambda item: item.initial_priority)
    else:
        directions = [
            SearchDirection(
                direction_id=f"d{index:02d}",
                keyword=direction.keyword,
                intent_internal=direction.intent_internal,
                expected_signal_internal=direction.expected_signal_internal,
                initial_priority=index,
            )
            for index, direction in enumerate(directions, start=1)
        ]

    return QueryPlan(
        research_question=research_question,
        requested_sources=tuple(sources),
        target_constraints=tuple(constraints),
        persona_dimension_schema=tuple(dimensions),
        search_directions=tuple(directions),
    )


def _project_direction_expansion(
    data: Any,
    existing_plan: QueryPlan,
    expansion_round: int,
    slot_count: int,
    direction_history: tuple[dict[str, Any], ...] = (),
) -> DirectionExpansion:
    root = _exact_object(data, {"directions", "no_new_direction"})
    raw_directions = root["directions"]
    no_new_direction = root["no_new_direction"]
    if type(no_new_direction) is not bool or not isinstance(
        raw_directions, list
    ):
        raise TypeError("direction expansion result is invalid")
    if no_new_direction:
        if raw_directions:
            raise ValueError("no-new expansion must not contain directions")
        return DirectionExpansion((), True)
    if not 1 <= len(raw_directions) <= slot_count:
        raise ValueError("direction expansion exceeds its open slots")

    normalized_keywords = {
        _normalized_literal(item.keyword)
        for item in existing_plan.search_directions
    }
    normalized_keywords.update(
        _normalized_literal(item["keyword"])
        for item in direction_history
    )
    used_direction_ids = {
        item.direction_id for item in existing_plan.search_directions
    }
    used_direction_ids.update(
        item["direction_id"] for item in direction_history
    )
    directions = []
    next_index = max(
        len(existing_plan.search_directions),
        len(direction_history),
    ) + 1
    for raw_direction in raw_directions:
        item = _exact_object(
            raw_direction,
            {
                "keyword",
                "intent_internal",
                "expected_signal_internal",
                "initial_priority",
            },
        )
        priority = item["initial_priority"]
        if type(priority) is not int or not 1 <= priority <= 5:
            raise ValueError("direction priority is invalid")
        while f"d{next_index:02d}" in used_direction_ids:
            next_index += 1
        direction_id = f"d{next_index:02d}"
        used_direction_ids.add(direction_id)
        next_index += 1
        directions.append(
            SearchDirection(
                direction_id=direction_id,
                keyword=_validated_keyword(
                    item["keyword"],
                    existing_plan.research_question,
                    normalized_keywords,
                ),
                intent_internal=_required_text(item["intent_internal"]),
                expected_signal_internal=_required_text(
                    item["expected_signal_internal"]
                ),
                initial_priority=priority,
            )
        )
    return DirectionExpansion(tuple(directions), False)


def _expansion_validation_code(
    data: Any,
    existing_plan: QueryPlan,
    slot_count: int,
    direction_history: tuple[dict[str, Any], ...],
) -> str | None:
    required_root = {"directions", "no_new_direction"}
    if not isinstance(data, dict):
        return "response_not_object"
    if not required_root.issubset(data):
        return "missing_required_field"
    if set(data) != required_root:
        return "invalid_field_type"

    raw_directions = data["directions"]
    no_new_direction = data["no_new_direction"]
    if not isinstance(raw_directions, list) or type(no_new_direction) is not bool:
        return "invalid_field_type"
    if no_new_direction != (not raw_directions):
        return "no_new_conflict"
    if no_new_direction:
        return None
    if len(raw_directions) > slot_count:
        return "direction_count_exceeds_slots"

    required_direction = {
        "keyword",
        "intent_internal",
        "expected_signal_internal",
        "initial_priority",
    }
    normalized_keywords = {
        _normalized_literal(item.keyword)
        for item in existing_plan.search_directions
    }
    normalized_keywords.update(
        _normalized_literal(item["keyword"])
        for item in direction_history
    )
    for raw_direction in raw_directions:
        if not isinstance(raw_direction, dict):
            return "invalid_field_type"
        if not required_direction.issubset(raw_direction):
            return "missing_required_field"
        if set(raw_direction) != required_direction:
            return "invalid_field_type"
        if (
            not isinstance(raw_direction["intent_internal"], str)
            or not raw_direction["intent_internal"].strip()
            or not isinstance(raw_direction["expected_signal_internal"], str)
            or not raw_direction["expected_signal_internal"].strip()
            or type(raw_direction["initial_priority"]) is not int
            or not 1 <= raw_direction["initial_priority"] <= 5
        ):
            return "invalid_field_type"

        keyword = raw_direction["keyword"]
        if not isinstance(keyword, str) or not keyword.strip():
            return "keyword_invalid"
        keyword = keyword.strip()
        normalized_keyword = _normalized_literal(keyword)
        if normalized_keyword in normalized_keywords:
            return "historical_keyword_duplicate"
        if (
            not _has_chinese(keyword)
            or len(keyword) > 20
            or len(keyword.split()) > 4
            or _KEYWORD_PUNCTUATION.search(keyword)
            or existing_plan.research_question in keyword
            or any(
                marker in keyword for marker in _FORBIDDEN_KEYWORD_MARKERS
            )
        ):
            return "keyword_invalid"
        normalized_keywords.add(normalized_keyword)
    return None


def restore_query_plan(
    payload: Any,
    original_query: str,
    max_directions: int,
    max_persona_dimensions: int = 8,
) -> QueryPlan:
    """Restore only the exact canonical v2 plan; never call the model."""

    original_query = _required_text(original_query)
    if type(max_directions) is not int or not 1 <= max_directions <= 5:
        raise ValueError("max_directions must be between 1 and 5")
    if (
        type(max_persona_dimensions) is not int
        or not 0 <= max_persona_dimensions <= 8
    ):
        raise ValueError("max_persona_dimensions must be between 0 and 8")
    projected = _project_v2_plan(
        payload,
        original_query,
        max_directions,
        max_persona_dimensions,
    )
    if _v2_plan_payload(projected) != payload:
        raise ValueError("persisted query plan is not canonical")
    return projected


class QueryPlanner:
    """Generate one internal search plan for an already-created StudyRun."""

    def __init__(
        self,
        model_client,
        *,
        study_run_id: str,
        max_directions: int,
        max_tokens: int,
        max_persona_dimensions: int = 8,
    ):
        if not isinstance(study_run_id, str) or not study_run_id.strip():
            raise ValueError("study_run_id must be a non-empty string")
        if getattr(model_client, "study_run_id", None) != study_run_id:
            raise ValueError("ModelClient must be bound to this StudyRun")
        if getattr(model_client, "stage", None) != "collecting":
            raise ValueError("Query Planner requires a collecting ModelClient")
        if type(max_directions) is not int or not 1 <= max_directions <= 5:
            raise ValueError("max_directions must be between 1 and 5")
        if (
            type(max_persona_dimensions) is not int
            or not 0 <= max_persona_dimensions <= 8
        ):
            raise ValueError(
                "max_persona_dimensions must be between 0 and 8"
            )
        if type(max_tokens) is not int or max_tokens <= 0:
            raise ValueError("max_tokens must be a positive integer")
        self.model_client = model_client
        self.study_run_id = study_run_id
        self.max_directions = max_directions
        self.max_persona_dimensions = max_persona_dimensions
        self.max_tokens = max_tokens

    def plan(
        self,
        query: str,
        output_locale: str,
        retry_cycle: int = 0,
    ) -> QueryPlan:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty string")
        if output_locale not in {"en", "zh-CN"}:
            raise ValueError("output_locale must be en or zh-CN")
        if type(retry_cycle) is not int or retry_cycle < 0:
            raise ValueError("retry_cycle must be a non-negative integer")
        query = query.strip()
        assert_frozen_plan = getattr(
            self.model_client, "assert_frozen_plan", None
        )
        if not callable(assert_frozen_plan):
            raise ValueError(
                "ModelClient must validate the live run's frozen plan"
            )
        assert_frozen_plan(query, output_locale)
        validation_codes = []
        for attempt in range(3):
            cycle = retry_cycle + attempt
            feedback = ""
            if validation_codes:
                feedback = (
                    "\nprevious_validation_codes="
                    + json.dumps(validation_codes, separators=(",", ":"))
                    + "\nReturn one complete JSON object matching the schema. "
                    "Do not explain."
                )
            request = ModelRequest(
                call_key=(
                    f"query-planner:{self.study_run_id}:cycle:{cycle}:v3"
                ),
                operation="query_plan",
                messages=(
                    {
                        "role": "system",
                        "content": (
                            "Use the complete original research question only for "
                            "planning. Return 1 to 5 short Chinese REDnote search "
                            "keywords. Each keyword is passed verbatim to "
                            "search_notes.keyword and must not contain the complete "
                            "question, explanations, punctuation sentences, or "
                            "internal markers. Design up to 8 Study-specific Persona "
                            "dimensions that generalize to the question. Each "
                            "dimension key must be stable ASCII snake_case matching "
                            "^[a-z][a-z0-9_]{0,63}$; localized human-readable text "
                            "belongs in label. Interpret an author from their "
                            "image-post text and a commenter/replier from their own "
                            "expression together with the same post context. Every "
                            "dimension must allow NA. Keep internal intent and "
                            "expected-signal text separate from keywords. Return "
                            "strict JSON only."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"output_locale={output_locale}\n"
                            "evidence_boundary=REDnote image posts, their authors, "
                            "comments and embedded replies\n"
                            f"maximum_search_directions={self.max_directions}\n"
                            "maximum_persona_dimensions="
                            f"{self.max_persona_dimensions}\n"
                            f"original_research_question={query}"
                            f"{feedback}"
                        ),
                    },
                ),
                max_tokens=self.max_tokens,
                temperature=0,
                json_schema=_QUERY_PLAN_SCHEMA,
            )
            try:
                result = self.model_client.generate_json(request)
            except ProviderError as error:
                if error.code != "invalid_response":
                    raise
                validation_codes.append("invalid_field_type")
                continue
            plan_data = result.data
            if isinstance(plan_data, dict):
                plan_data = dict(plan_data)
                plan_data["research_question"] = query
            try:
                return _project_v2_plan(
                    plan_data,
                    query,
                    self.max_directions,
                    self.max_persona_dimensions,
                )
            except (TypeError, ValueError, KeyError):
                validation_codes.append(
                    _initial_plan_validation_code(result.data, query)
                )
        raise PlannerOutputInvalid(
            retry_cycle + 3,
            tuple(validation_codes),
        )

    def expand(
        self,
        existing_plan: QueryPlan,
        output_locale: str,
        yield_summary: dict[str, Any],
        expansion_round: int,
        slot_count: int | None = None,
        retry_cycle: int = 0,
        direction_history: tuple[dict[str, Any], ...] = (),
    ) -> DirectionExpansion:
        """Request one atomic batch of new directions for open slots."""

        if not isinstance(existing_plan, QueryPlan):
            raise TypeError("existing_plan must be a QueryPlan")
        if output_locale not in {"en", "zh-CN"}:
            raise ValueError("output_locale must be en or zh-CN")
        if type(yield_summary) is not dict:
            raise TypeError("yield_summary must be a JSON object")
        if type(expansion_round) is not int or expansion_round < 1:
            raise ValueError("expansion_round must be a positive integer")
        if type(retry_cycle) is not int or retry_cycle < 0:
            raise ValueError("retry_cycle must be a non-negative integer")
        if not isinstance(direction_history, tuple):
            raise TypeError("direction_history must be a tuple")
        for item in direction_history:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("direction_id"), str)
                or not item["direction_id"]
                or not isinstance(item.get("keyword"), str)
                or not item["keyword"].strip()
            ):
                raise ValueError("direction_history item is invalid")
        if not 1 <= len(existing_plan.search_directions) <= self.max_directions:
            raise ValueError("existing_plan direction count is outside the budget")
        remaining = self.max_directions - len(existing_plan.search_directions)
        if slot_count is None:
            slot_count = remaining
        if type(slot_count) is not int or slot_count < 1:
            if remaining == 0 and slot_count == 0:
                return DirectionExpansion((), True)
            raise ValueError("slot_count must be a positive integer")
        if slot_count > self.max_directions:
            raise ValueError("slot_count exceeds the active direction budget")
        try:
            yield_json = json.dumps(
                yield_summary,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
        except (TypeError, ValueError):
            raise ValueError("yield_summary must be finite JSON") from None
        plan_payload = _v2_plan_payload(existing_plan)
        dimensions_json = json.dumps(
            plan_payload["persona_dimension_schema"],
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        historical_keywords = json.dumps(
            (
                [item["keyword"] for item in direction_history]
                if direction_history
                else [item.keyword for item in existing_plan.search_directions]
            ),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        validation_codes = []
        for attempt in range(3):
            cycle = retry_cycle + attempt
            feedback = ""
            if validation_codes:
                feedback = (
                    "\nprevious_validation_codes="
                    + json.dumps(validation_codes, separators=(",", ":"))
                    + "\nReturn one complete JSON object matching the schema. "
                    "Do not explain."
                )
            request = ModelRequest(
                call_key=(
                    f"query-planner:{self.study_run_id}:expand:"
                    f"{expansion_round}:cycle:{cycle}:v3"
                ),
                operation="query_plan_expand",
                messages=(
                    {
                        "role": "system",
                        "content": (
                            "Expand a REDnote image-post research plan with short "
                            "Chinese tag-level search keywords only. The complete "
                            "question is planning context, never a provider keyword. "
                            "Use the frozen Persona dimensions and seek author post "
                            "text plus commenter expressions from the same post. "
                            "Do not add unsupported target constraints. Return "
                            "strict JSON; set no_new_direction=true only when no "
                            "non-duplicate evidence direction remains."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"output_locale={output_locale}\n"
                            f"open_slots={slot_count}\n"
                            f"expansion_round={expansion_round}\n"
                            "original_research_question="
                            f"{existing_plan.research_question}\n"
                            "persona_dimension_schema="
                            f"{dimensions_json}\n"
                            f"historical_keywords={historical_keywords}\n"
                            f"yield_summary={yield_json}"
                            f"{feedback}"
                        ),
                    },
                ),
                max_tokens=self.max_tokens,
                temperature=0,
                json_schema=_EXPANSION_SCHEMA,
                defer_json_validation=True,
            )
            result = self.model_client.generate_json(request)
            validation_code = _expansion_validation_code(
                result.data,
                existing_plan,
                slot_count,
                direction_history,
            )
            if validation_code is None:
                return _project_direction_expansion(
                    result.data,
                    existing_plan,
                    expansion_round,
                    slot_count,
                    direction_history,
                )
            validation_codes.append(validation_code)
        raise PlannerOutputInvalid(
            retry_cycle + 3,
            tuple(validation_codes),
        )
