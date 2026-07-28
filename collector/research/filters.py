"""Two-stage, research-bound quality and relevance filtering."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Literal

from .errors import ProviderError
from .model_client import ModelRequest


FilterStatus = Literal["accepted", "rejected", "ambiguous"]


def should_fetch_account(
    *,
    has_explicit_hard_constraint: bool,
    validity: str,
    cohort_eligibility: str,
    account_can_evidence_constraint: bool,
    target_reached: bool,
) -> bool:
    """Use account enrichment only for an unresolved, evidenceable hard constraint."""

    return (
        has_explicit_hard_constraint
        and validity == "usable"
        and cohort_eligibility == "unknown"
        and account_can_evidence_constraint
        and not target_reached
    )


@dataclass(frozen=True)
class FilterCandidate:
    source_account_id: str
    nickname: str
    bio_text: str
    expressions: tuple[str, ...]
    direction_query: str
    duplicate: bool = False

    def __post_init__(self) -> None:
        for field_name in (
            "source_account_id",
            "nickname",
            "bio_text",
            "direction_query",
        ):
            if not isinstance(getattr(self, field_name), str):
                raise TypeError(f"{field_name} must be a string")
        if not self.source_account_id.strip():
            raise ValueError("source_account_id must not be empty")
        if not isinstance(self.expressions, tuple) or any(
            not isinstance(item, str) for item in self.expressions
        ):
            raise TypeError("expressions must be a tuple of strings")
        if type(self.duplicate) is not bool:
            raise TypeError("duplicate must be a boolean")


@dataclass(frozen=True)
class FilterDecision:
    status: FilterStatus
    reason_code: str
    account_category: Literal["general", "creator", "reviewer", "industry"]

    def __post_init__(self) -> None:
        if self.status not in {"accepted", "rejected", "ambiguous"}:
            raise ValueError("unsupported filter status")
        if re.fullmatch(r"[a-z][a-z0-9_]{0,63}", self.reason_code) is None:
            raise ValueError("reason_code must be a safe identifier")
        if self.account_category not in {
            "general",
            "creator",
            "reviewer",
            "industry",
        }:
            raise ValueError("unsupported account category")


_PLACEHOLDERS = frozenset(
    {"na", "n/a", "none", "null", "placeholder", "暂无", "无", "占位"}
)
_VISIBLE_TEXT = re.compile(r"[A-Za-z0-9\u3400-\u9fff]")
_OFFICIAL = re.compile(
    r"(?:官方(?:账号|客服|旗舰店|资讯)?|旗舰店|企业号|机构账号|"
    r"\bofficial\b|\bcustomer\s+support\b)",
    re.IGNORECASE,
)
_MARKETING = re.compile(
    r"(?:加(?:微|v|微信)|扫码|私信领取|代理招商|招商代理|批发代理|"
    r"优惠发布机器人|批量发布|lead\s*generation|wholesale)",
    re.IGNORECASE,
)
_CATEGORY_PATTERNS = (
    ("reviewer", re.compile(r"(?:测评|评测|reviewer|product\s+review)", re.I)),
    ("creator", re.compile(r"(?:创作者|博主|up主|creator|blogger)", re.I)),
    (
        "industry",
        re.compile(r"(?:行业从业|从业者|工程师|设计师|研究员|consultant|practitioner)", re.I),
    ),
)


def _account_category(candidate: FilterCandidate) -> str:
    account_text = f"{candidate.nickname}\n{candidate.bio_text}"
    for category, pattern in _CATEGORY_PATTERNS:
        if pattern.search(account_text):
            return category
    return "general"


def deterministic_filter(candidate: FilterCandidate) -> FilterDecision:
    """Reject only low-cost, source-independent quality failures."""

    if not isinstance(candidate, FilterCandidate):
        raise TypeError("candidate must be a FilterCandidate")
    category = _account_category(candidate)
    if candidate.duplicate:
        return FilterDecision("rejected", "duplicate_persona", category)

    non_empty = tuple(item.strip() for item in candidate.expressions if item.strip())
    if not non_empty:
        return FilterDecision("rejected", "empty_expression", category)
    if all(item.casefold() in _PLACEHOLDERS for item in non_empty):
        return FilterDecision("rejected", "placeholder_expression", category)
    if not any(_VISIBLE_TEXT.search(item) for item in non_empty):
        return FilterDecision("rejected", "symbol_only_expression", category)

    account_text = f"{candidate.nickname}\n{candidate.bio_text}"
    if _OFFICIAL.search(account_text):
        return FilterDecision("rejected", "official_organization", category)
    combined = f"{account_text}\n{' '.join(non_empty)}"
    if _MARKETING.search(combined):
        return FilterDecision("rejected", "bulk_marketing", category)
    return FilterDecision("accepted", "quality_passed", category)


_ASCII_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]+")
_CJK_TOKEN = re.compile(r"[\u3400-\u9fff]{2,}")
_STOPWORDS = frozenset(
    {
        "about",
        "and",
        "for",
        "from",
        "how",
        "the",
        "think",
        "user",
        "users",
        "what",
        "体验",
        "关于",
        "如何",
        "怎么看",
        "用户",
        "研究",
    }
)


def _plan_value(plan: Any, field_name: str, default: Any = None) -> Any:
    if isinstance(plan, dict):
        return plan.get(field_name, default)
    return getattr(plan, field_name, default)


def _constraint_value(item: Any) -> str:
    value = item.get("value") if isinstance(item, dict) else getattr(item, "value", None)
    return value if isinstance(value, str) else ""


def _constraint_field(item: Any) -> str:
    value = item.get("field") if isinstance(item, dict) else getattr(item, "field", None)
    return value.casefold() if isinstance(value, str) else ""


def _constraint_operator(item: Any) -> str:
    value = item.get("operator") if isinstance(item, dict) else getattr(item, "operator", None)
    return value.casefold() if isinstance(value, str) else ""


def _constraint_projection(item: Any) -> dict[str, Any]:
    if isinstance(item, dict):
        return {
            "field": item.get("field"),
            "operator": item.get("operator"),
            "value": item.get("value"),
        }
    return {
        "field": getattr(item, "field", None),
        "operator": getattr(item, "operator", None),
        "value": getattr(item, "value", None),
    }


def _meaningful_tokens(value: str) -> tuple[str, ...]:
    tokens = [item.casefold() for item in _ASCII_TOKEN.findall(value)]
    for sequence in _CJK_TOKEN.findall(value):
        tokens.append(sequence)
        tokens.extend(
            sequence[index : index + 2]
            for index in range(len(sequence) - 1)
        )
    return tuple(
        dict.fromkeys(token for token in tokens if token not in _STOPWORDS)
    )


def _literal_relevance(candidate: FilterCandidate, plan: Any) -> bool:
    evidence = " ".join((candidate.bio_text, *candidate.expressions)).casefold()
    question = _plan_value(plan, "research_question", "")
    if not isinstance(question, str):
        return False
    constraint_tokens = {
        token
        for item in (_plan_value(plan, "target_constraints", ()) or ())
        for token in _meaningful_tokens(_constraint_value(item))
    }
    tokens = tuple(
        token
        for token in _meaningful_tokens(question)
        if token not in constraint_tokens
    )
    return bool(tokens) and any(token in evidence for token in tokens)


def _constraint_evidence_state(item: Any, evidence: str) -> bool | None:
    field = _constraint_field(item)
    operator = _constraint_operator(item)
    raw_value = _constraint_value(item).strip()
    if not field or not operator or not raw_value:
        return False
    value = raw_value.casefold()
    literal = r"\s+".join(re.escape(part) for part in value.split())

    if field == "age":
        age_values = []
        age_patterns = (
            r"我(?:今年)?\s*(\d{1,3})\s*岁",
            r"\bi\s+am\s+(\d{1,3})\s+years?\s+old\b",
            r"\baged\s+(\d{1,3})(?:\s+years?\s+old)?\b",
        )
        for pattern in age_patterns:
            age_values.extend(
                int(match) for match in re.findall(pattern, evidence, re.I)
            )
        if not age_values:
            return None if re.search(literal, evidence, re.I) else False
        if operator == "range":
            bounds = re.fullmatch(
                r"\s*(\d{1,3})\s*(?:-|–|—|to|至|到)\s*(\d{1,3})\s*",
                value,
                re.I,
            )
            if bounds is None:
                return False
            lower, upper = sorted((int(bounds.group(1)), int(bounds.group(2))))
            return any(lower <= age <= upper for age in age_values)
        numbers = re.findall(r"\d{1,3}", value)
        return bool(numbers) and any(age == int(numbers[0]) for age in age_values)

    if field == "experience":
        experience_cohort = re.sub(
            r"\s*(?:人群|用户|人士|家庭)\s*$", "", value, flags=re.I
        ).strip()
        pet_care = re.fullmatch(r"(?:养|饲养)([^\s]{1,12})", experience_cohort)
        if pet_care is not None:
            pet = re.escape(pet_care.group(1))
            pet_object = rf"{pet}(?:咪)?"
            chinese_quantity = r"[零〇一二两三四五六七八九十百千万几]+"
            care_predicate = (
                r"(?:吃|喝|食用|挑选|选择|购买|使用|需要|喜欢|出现|患有|过敏|不耐受)"
            )
            hard_boundary = r"(?=$|[\s，。！？、；,;])"
            temporal_boundary = (
                r"(?=(?:已经|最近|每天|平时|经常|目前|现在|多年|很久|期间|以后|以来))"
            )
            duration_boundary = (
                rf"(?=(?:{chinese_quantity}|\d+)年(?:了|多)?)"
            )
            stated_predicate_boundary = (
                rf"(?=(?:(?:也)?会(?:认真)?)?{care_predicate})"
            )
            care_verb_boundary = (
                rf"(?:{hard_boundary}|{temporal_boundary}|{duration_boundary}"
                rf"|(?=(?:所以|但是|并且|而且))|(?=(?:也)?会(?:认真)?{care_predicate}))"
            )
            possession_boundary = (
                rf"(?:{hard_boundary}|{temporal_boundary}|{duration_boundary})"
            )
            possessive_subject_boundary = (
                rf"(?:{hard_boundary}|{temporal_boundary}|{duration_boundary}"
                rf"|{stated_predicate_boundary})"
            )
            negative = (
                rf"(?:我|本人).{{0,6}}(?:不|没|未|从不|从来不).{{0,4}}(?:养|饲养|照顾).{{0,8}}{pet}",
                rf"(?:我|本人|自己).{{0,8}}(?:没有|没养|不养).{{0,4}}(?:宠物|{pet})",
                rf"(?:我|本人)家(?:附近|旁边|楼下|小区).{{0,8}}{pet}",
                rf"(?:我|本人).{{0,8}}(?:研究|调研|采访|观察|分析).{{0,12}}(?:养|饲养)?{pet}",
                rf"(?:客户|顾客|朋友|同事|邻居|受访者|被访者).{{0,12}}(?:养|饲养|照顾|有).{{0,8}}{pet}",
                rf"(?:我|本人)家(?:店|店里|店铺|公司|品牌|产品).{{0,12}}{pet}",
                rf"(?:我的|我家).{{0,4}}{pet}(?:咪)?(?:玩偶|玩具|模型|公仔|摆件|图案)",
                rf"{pet}(?:咪)?(?:玩偶|玩具|模型|公仔|摆件|图案)",
                rf"(?:我家|我的).{{0,4}}{pet}(?:粮|砂|用品|品牌|店|店铺|产品)",
                rf"(?:养|饲养){pet}(?:知识|话题|内容|社群|账号|业务)",
            )
            if any(re.search(pattern, evidence, re.I) for pattern in negative):
                return False
            positive = (
                rf"(?:我|本人)(?:现在|一直|也|已经|正在|目前)?(?:在)?(?:养|饲养|照顾|照料)(?:着|了)?\s*(?:(?:{chinese_quantity}|\d+)\s*)?只?{pet_object}{care_verb_boundary}",
                rf"(?:我|本人)(?:现在|一直|也|已经|目前)?\s*有\s*(?:(?:{chinese_quantity}|\d+)\s*)?只?{pet_object}{possession_boundary}",
                rf"(?:我|本人)家(?:里)?\s*(?:有|养了|养着)\s*(?:(?:{chinese_quantity}|\d+)\s*)?只?{pet_object}{possession_boundary}",
                rf"(?:我|本人)家\s*{pet_object}{possessive_subject_boundary}",
                rf"(?:我的|我养的|本人养的)\s*{pet_object}{possessive_subject_boundary}",
            )
            if any(re.search(pattern, evidence, re.I) for pattern in positive):
                return True
            return None if re.search(pet, evidence, re.I) else False

    if re.search(literal, evidence, re.I) is None:
        return False

    if field == "region":
        positive = (
            rf"(?:我|本人)\s*(?:居住在|住在|来自)\s*{literal}",
            rf"我\s*是\s*{literal}\s*(?:人|居民|用户)",
            rf"\bi\s+(?:live\s+in|am\s+from)\s+{literal}\b",
        )
    elif field == "experience":
        cohort = re.sub(
            r"\s*(?:owners?|users?|buyers?|车主|用户|买家|人群|人士|家庭)\s*$",
            "",
            value,
            flags=re.I,
        ).strip()
        subject = r"\s+".join(re.escape(part) for part in cohort.split()) or literal
        positive = (
            rf"(?:我|本人).{{0,12}}(?:使用过|使用|拥有过|拥有|购买过|购买|买过|试过|体验过|开过|开了).{{0,8}}{subject}",
            rf"我\s*是\s*{subject}\s*(?:车主|用户|买家)",
            rf"\bi\s+(?:use|used|own|owned|bought|tried|drive|drove)\s+{subject}\b",
            rf"\bi\s+am\s+(?:an?\s+)?{subject}\s+(?:owner|user|buyer)\b",
        )
    elif field == "occupation":
        positive = (
            rf"(?:我的)?职业\s*(?:为|是|:)\s*{literal}",
            rf"我\s*(?:从事|任职为|工作为)\s*{literal}",
            rf"\bi\s+(?:work|worked)\s+as\s+(?:an?\s+)?{literal}\b",
            rf"\bmy\s+(?:profession|occupation)\s+is\s+{literal}\b",
        )
    elif field == "identity":
        positive = (
            rf"我\s*(?:是|属于|认同为)\s*{literal}",
            rf"作为\s*{literal}",
            rf"\bi\s+(?:am|identify\s+as)\s+(?:an?\s+)?{literal}\b",
        )
    else:
        return False
    return True if any(re.search(pattern, evidence, re.I) for pattern in positive) else None


def constraint_evidence_state(item: Any, evidence: str) -> bool | None:
    """Return the strict, source-local evidence state for one hard constraint."""

    if not isinstance(evidence, str):
        raise TypeError("evidence must be text")
    return _constraint_evidence_state(item, evidence.casefold())


def _target_constraints_evidenced(
    candidate: FilterCandidate, plan: Any
) -> bool | None:
    constraints = _plan_value(plan, "target_constraints", ()) or ()
    if not constraints:
        return True
    evidence = " ".join((candidate.bio_text, *candidate.expressions)).casefold()
    states = tuple(_constraint_evidence_state(item, evidence) for item in constraints)
    if any(state is False for state in states):
        return False
    if all(state is True for state in states):
        return True
    return None


_RELEVANCE_SCHEMA = {
    "type": "object",
    "required": ["relevant", "constraints_supported", "reason_code"],
    "properties": {
        "relevant": {"type": "boolean"},
        "constraints_supported": {"type": "boolean"},
        "reason_code": {
            "type": "string",
            "enum": ["relevant", "not_relevant", "insufficient_evidence"],
        },
    },
    "additionalProperties": False,
}


def relevance_filter(
    candidate: FilterCandidate, plan: Any, model_client: Any
) -> FilterDecision:
    """Apply exact evidence checks first, then one strict model judgment."""

    quality = deterministic_filter(candidate)
    if quality.status == "rejected":
        return quality
    constraint_evidence = _target_constraints_evidenced(candidate, plan)
    if constraint_evidence is False:
        return FilterDecision(
            "rejected",
            "target_constraint_not_evidenced",
            quality.account_category,
        )
    if constraint_evidence is True and _literal_relevance(candidate, plan):
        return FilterDecision(
            "accepted", "relevant_literal", quality.account_category
        )
    if model_client is None:
        return FilterDecision(
            "ambiguous", "relevance_model_required", quality.account_category
        )

    question = _plan_value(plan, "research_question", "")
    constraints = _plan_value(plan, "target_constraints", ()) or ()
    run_id = getattr(model_client, "study_run_id", "unbound")
    output_locale = _plan_value(plan, "output_locale", None)
    if output_locale not in {"en", "zh-CN"}:
        raise ValueError("relevance plan requires a frozen output_locale")
    assert_frozen_plan = getattr(model_client, "assert_frozen_plan", None)
    if not callable(assert_frozen_plan):
        raise ValueError("model client must validate the frozen run plan")
    assert_frozen_plan(question, output_locale)
    try:
        max_tokens = model_client.config.collection.relevance_max_tokens
    except AttributeError as exc:
        raise ValueError(
            "model client requires versioned collection relevance config"
        ) from exc
    call_payload = {
        "bio_text": candidate.bio_text,
        "direction_query": candidate.direction_query,
        "expressions": list(candidate.expressions),
        "nickname": candidate.nickname,
        "output_locale": output_locale,
        "research_question": question,
        "source_account_id": candidate.source_account_id,
        "target_constraints": [
            _constraint_projection(item) for item in constraints
        ],
    }
    call_digest = hashlib.sha256(
        json.dumps(
            call_payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()
    request = ModelRequest(
        call_key=(
            f"relevance:{run_id}:{candidate.source_account_id}:"
            f"{call_digest}:v1"
        ),
        operation="relevance_filter",
        messages=(
            {
                "role": "system",
                "content": (
                    "Judge only whether the supplied public text is relevant to "
                    "the frozen research question and explicitly supports every "
                    "target constraint. Never infer missing identity attributes. "
                    "Return strict JSON."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"research_question={question}\n"
                    f"target_constraints={constraints!r}\n"
                    f"bio={candidate.bio_text}\n"
                    f"expressions={candidate.expressions!r}"
                ),
            },
        ),
        max_tokens=max_tokens,
        temperature=0,
        json_schema=_RELEVANCE_SCHEMA,
    )
    result = model_client.generate_json(request)
    data = getattr(result, "data", None)
    if (
        not isinstance(data, dict)
        or set(data)
        != {"relevant", "constraints_supported", "reason_code"}
        or type(data["relevant"]) is not bool
        or type(data["constraints_supported"]) is not bool
        or data["reason_code"]
        not in {"relevant", "not_relevant", "insufficient_evidence"}
    ):
        raise ProviderError("invalid_response", False, "invalid_response")
    if data["relevant"] and data["constraints_supported"]:
        if data["reason_code"] != "relevant":
            raise ProviderError("invalid_response", False, "invalid_response")
        if constraint_evidence is not True:
            return FilterDecision(
                "rejected",
                "target_constraint_not_evidenced",
                quality.account_category,
            )
        return FilterDecision(
            "accepted", "relevant_model", quality.account_category
        )
    reason = data["reason_code"]
    if data["relevant"] or reason not in {
        "not_relevant",
        "insufficient_evidence",
    }:
        raise ProviderError("invalid_response", False, "invalid_response")
    return FilterDecision("rejected", reason, quality.account_category)
