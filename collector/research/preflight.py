"""Zero-cost study preflight and one-time source confirmation."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal

from .repository import DraftDecisionConflict, StudyRepository


OutputLocale = Literal["en", "zh-CN"]
SourceDecision = Literal["accept_rednote", "decline", "unclear"]

_REDNOTE_ALIASES = frozenset({"小红书", "rednote", "xiaohongshu", "xhs"})
_SOURCE_NAME_HINTS = frozenset(
    {
        *_REDNOTE_ALIASES,
        "抖音",
        "微博",
        "知乎",
        "douyin",
        "reddit",
        "tiktok",
        "weibo",
        "zhihu",
    }
)
_CHINESE_SOURCE_ACTION = (
    r"(?:使用|用|基于|依据|采用|采集|抓取|爬取|搜索|搜集|检索|查找|查看|看看|查)"
)
_CHINESE_EVIDENCE_ARTIFACT = (
    r"(?:评论区|评论|帖子|内容|数据|证据|原文|用户反馈|讨论|回答)"
)
_ENGLISH_SOURCE_ACTION = (
    r"(?:use|using|based\s+on|search|find|collect(?:ing)?|analy[sz]e|"
    r"scrape|scraping)"
)
_ENGLISH_EVIDENCE_ARTIFACT = (
    r"(?:comments?|posts?|reviews?|content|data|evidence|user\s+feedback|"
    r"discussion|responses?)"
)
_CHINESE_AUDIENCE = (
    r"(?:用户|顾客|客户|消费者|受访者|参与者|评论者|作者|居民|游客|家庭|人群)"
)
_ENGLISH_AUDIENCE = (
    r"(?:users?|customers?|consumers?|respondents?|participants?|"
    r"commenters?|reviewers?|authors?|owners?|buyers?|students?|parents?|"
    r"people|residents?|visitors?|families)"
)
_AUDIENCE_NOUNS = frozenset(
    {
        "用户",
        "顾客",
        "客户",
        "消费者",
        "受访者",
        "参与者",
        "评论者",
        "作者",
        "居民",
        "游客",
        "家庭",
        "人群",
        "学生",
        "家长",
        "父母",
        "user",
        "users",
        "customer",
        "customers",
        "consumer",
        "consumers",
        "respondent",
        "respondents",
        "participant",
        "participants",
        "commenter",
        "commenters",
        "reviewer",
        "reviewers",
        "author",
        "authors",
        "people",
        "resident",
        "residents",
        "visitor",
        "visitors",
        "families",
        "student",
        "students",
        "parent",
        "parents",
        "owner",
        "owners",
        "buyer",
        "buyers",
    }
)


def _is_rednote_source(candidate: str) -> bool:
    normalized = re.sub(r"[\s'’\"“”._-]+", "", candidate).casefold()
    return normalized in _REDNOTE_ALIASES


def _is_named_unmarked_source(candidate: str) -> bool:
    """Accept bare action/source/artifact only for aliases or domains."""

    normalized = re.sub(r"[\s'’\"“”._-]+", "", candidate).casefold()
    if normalized in _SOURCE_NAME_HINTS:
        return True
    return _is_domain_source(candidate)


def _is_domain_source(candidate: str) -> bool:
    return re.fullmatch(
        r"(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,63}", candidate
    ) is not None


def _normalize_source_marker(candidate: str) -> tuple[str, bool]:
    stripped = candidate.strip()
    match = re.fullmatch(
        r"(.+?)(?:平台|站点|应用|\s+(?i:platform|site|app))",
        stripped,
    )
    return (match.group(1), True) if match else (stripped, False)


def _is_open_explicit_source(
    candidate: str,
    query: str,
) -> tuple[str, bool]:
    normalized_candidate, marker_in_candidate = _normalize_source_marker(
        candidate
    )
    if _is_audience_noun(normalized_candidate):
        return normalized_candidate, False
    normalized = re.sub(
        r"[\s'’\"“”._-]+", "", normalized_candidate
    ).casefold()
    if normalized in _SOURCE_NAME_HINTS or _is_domain_source(
        normalized_candidate
    ):
        return normalized_candidate, True
    marker_in_query = re.search(
        rf"{re.escape(normalized_candidate)}\s*"
        rf"(?:平台|站点|应用|\b(?:platform|site|app)\b)",
        query,
        re.IGNORECASE,
    ) is not None
    if marker_in_candidate or marker_in_query:
        return normalized_candidate, True
    if re.fullmatch(r"[A-Za-z0-9._-]+", normalized_candidate):
        return normalized_candidate, any(
            char.isupper() or char.isdigit()
            for char in normalized_candidate
        )
    return normalized_candidate, False


def _is_audience_noun(candidate: str) -> bool:
    normalized = re.sub(r"[\s'’\"“”._-]+", "", candidate).casefold()
    return normalized in _AUDIENCE_NOUNS


def _explicit_source_candidates(query: str) -> list[str]:
    """Extract only sources bound to an explicit evidence-source grammar."""

    candidates = []
    explicit_patterns = (
        rf"\b{_ENGLISH_SOURCE_ACTION}\b\s+"
        rf"(?P<source>[A-Za-z][A-Za-z0-9._-]{{0,39}})\s+"
        rf"(?:platform|site|app)\s+{_ENGLISH_EVIDENCE_ARTIFACT}\b",
        rf"(?:来自|基于来自|基于来源于)\s*"
        rf"(?P<source>[A-Za-z0-9._-]{{1,40}}|[\u3400-\u9fff]{{1,12}}?)"
        rf"(?:平台)?\s*{_CHINESE_AUDIENCE}(?:的)?\s*"
        rf"{_CHINESE_EVIDENCE_ARTIFACT}",
        rf"\b{_ENGLISH_EVIDENCE_ARTIFACT}\b\s+from\s+"
        rf"{_ENGLISH_AUDIENCE}\s+on\s+"
        rf"(?P<source>[A-Za-z][A-Za-z0-9._-]{{0,39}})\b",
        rf"(?:从|基于来自|基于来源于)\s*"
        rf"(?P<source>[A-Za-z0-9._-]{{1,40}}|[\u3400-\u9fff]{{1,12}}?)"
        rf"(?:的)?\s*{_CHINESE_EVIDENCE_ARTIFACT}",
        # A platform marker or source-location preposition makes an arbitrary
        # source name explicit and keeps the vocabulary open.
        rf"{_CHINESE_SOURCE_ACTION}\s*"
        rf"(?P<source>[A-Za-z0-9._-]{{1,40}}|[\u3400-\u9fff]{{1,12}}?)"
        rf"(?:平台|站点|应用)(?:上|中|里)?(?:的)?\s*"
        rf"{_CHINESE_EVIDENCE_ARTIFACT}",
        rf"{_CHINESE_SOURCE_ACTION}\s*"
        rf"(?P<source>[A-Za-z0-9._-]{{1,40}}|[\u3400-\u9fff]{{1,12}}?)"
        rf"(?:上|中|里)(?:的)?(?:.{0,16})?"
        rf"{_CHINESE_EVIDENCE_ARTIFACT}",
        rf"{_CHINESE_EVIDENCE_ARTIFACT}\s*(?:来自|来源于)\s*"
        rf"(?P<source>[A-Za-z0-9._-]{{1,40}}|[\u3400-\u9fff]{{1,12}})",
        rf"(?:搜索|搜集|检索|查找|查)\s*"
        rf"(?P<source>[A-Za-z0-9._-]{{1,40}}|[\u3400-\u9fff]{{1,12}}?)"
        rf"(?:(?:平台|站点|应用))?(?:上|中|里|关于)",
        rf"(?:搜索|搜集|检索|查找|查)\s*"
        rf"(?P<source>[A-Za-z0-9._-]{{1,40}}|[\u3400-\u9fff]{{1,12}}?)"
        rf"(?:(?:平台|站点|应用))?关于.{0,24}{_CHINESE_EVIDENCE_ARTIFACT}",
    )
    for pattern in explicit_patterns:
        for match in re.finditer(pattern, query, re.IGNORECASE):
            candidates.append(match.group("source"))

    # Preserve the token after the candidate: a proper-looking name followed
    # by an author/audience noun is a cohort ("Tesla owners"), not a platform.
    for match in re.finditer(
        rf"\b{_ENGLISH_EVIDENCE_ARTIFACT}\b\s+(?:from|on)\s+"
        rf"(?P<source>[A-Za-z][A-Za-z0-9._-]{{0,39}})\b"
        rf"(?:\s+(?P<audience_suffix>{_ENGLISH_AUDIENCE})\b)?",
        query,
        re.IGNORECASE,
    ):
        if match.group("audience_suffix") is None:
            candidates.append(match.group("source"))

    # Without a platform/preposition marker, require a syntactically named
    # source. This prevents "采集用户评论" / "collect customer comments" from
    # treating the audience noun as a provider while still accepting arbitrary
    # proper names and domains.
    unmarked_patterns = (
        rf"{_CHINESE_SOURCE_ACTION}\s*"
        rf"(?P<source>[A-Za-z0-9._-]{{1,40}}|[\u3400-\u9fff]{{1,12}}?)"
        rf"(?:的)?\s*{_CHINESE_EVIDENCE_ARTIFACT}",
        rf"\b{_ENGLISH_SOURCE_ACTION}\b\s+"
        rf"(?P<source>[A-Za-z][A-Za-z0-9._-]{{0,39}})(?:'s)?\s+"
        rf"{_ENGLISH_EVIDENCE_ARTIFACT}\b",
    )
    for pattern in unmarked_patterns:
        for match in re.finditer(pattern, query, re.IGNORECASE):
            candidate = match.group("source")
            if _is_named_unmarked_source(candidate):
                candidates.append(candidate)

    for match in re.finditer(
        r"\b(?:discussion|comments?|posts?|evidence)\s+across\s+"
        r"(?P<first>[A-Za-z][A-Za-z0-9._-]{0,39})\s+and\s+"
        r"(?P<second>[A-Za-z][A-Za-z0-9._-]{0,39})\b",
        query,
        re.IGNORECASE,
    ):
        candidates.extend((match.group("first"), match.group("second")))
    for match in re.finditer(
        r"跨\s*(?P<first>[\u3400-\u9fffA-Za-z0-9._-]{1,20}?)"
        r"(?:和|与|及|、)\s*"
        r"(?P<second>[\u3400-\u9fffA-Za-z0-9._-]{1,20}?)"
        r"(?:找|搜索|搜集|查找|查|采集).{0,12}"
        r"(?:证据|评论|帖子|内容|数据|回答|讨论)",
        query,
        re.IGNORECASE,
    ):
        candidates.extend((match.group("first"), match.group("second")))
    deterministic = []
    for candidate in candidates:
        normalized_candidate, accepted = _is_open_explicit_source(
            candidate, query
        )
        if accepted:
            deterministic.append(normalized_candidate)
    return deterministic


def _requires_source_confirmation(query: str) -> bool:
    """Confirm only explicit non-REDnote evidence-source requests."""

    return any(
        not _is_audience_noun(candidate)
        and not _is_rednote_source(candidate)
        for candidate in _explicit_source_candidates(query)
    )


def _base_plan(
    query: str,
    output_locale: OutputLocale,
    config_version: str,
    confirmation: Literal["not_required", "accepted_rednote"],
) -> dict:
    return {
        "config_version": config_version,
        "research_question": query,
        "requested_sources": ["rednote"],
        "output_locale": output_locale,
        "source_boundary": {
            "evidence_source": "rednote",
            "confirmation": confirmation,
        },
        "target_boundary": {
            "constraint_policy": "explicit_query_only",
        },
    }


@dataclass(frozen=True)
class PreflightResult:
    user_id: int
    draft_id: str
    query: str
    status: str
    code: str | None
    plan: dict | None

    def public_dict(self) -> dict:
        return {
            "draft_id": self.draft_id,
            "status": self.status,
            "code": self.code,
            "plan": self.plan,
        }


class PreflightService:
    """Create and decide study drafts without any external provider call."""

    def __init__(
        self,
        repository: StudyRepository,
        config_version: str | None = None,
    ):
        if not isinstance(repository, StudyRepository):
            raise TypeError("repository must be a StudyRepository")
        if config_version is not None and (
            not isinstance(config_version, str) or not config_version.strip()
        ):
            raise ValueError("config_version must be a non-empty string")
        self.repository = repository
        self.config_version = (
            None if config_version is None else config_version.strip()
        )

    @staticmethod
    def _validate_create(query: str, output_locale: str) -> tuple[str, OutputLocale]:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty string")
        if output_locale not in {"en", "zh-CN"}:
            raise ValueError("output_locale must be en or zh-CN")
        return query.strip(), output_locale

    @staticmethod
    def _result(row: dict) -> PreflightResult:
        confirmation = None
        if row.get("source_confirmation_json"):
            try:
                confirmation = json.loads(row["source_confirmation_json"])
            except json.JSONDecodeError:
                confirmation = None
        plan = None
        if row.get("plan_json"):
            try:
                plan = json.loads(row["plan_json"])
            except json.JSONDecodeError:
                plan = None
        status = row["status"]
        if status == "source_confirmation_required":
            code = (
                "source_decision_unclear"
                if isinstance(confirmation, dict)
                and confirmation.get("last_decision") == "unclear"
                else "rednote_preview_confirmation"
            )
        elif status == "declined":
            code = "contact_more_sources"
        else:
            code = None
        return PreflightResult(
            user_id=row["user_id"],
            draft_id=row["id"],
            query=row["query"],
            status=status,
            code=code,
            plan=plan,
        )

    def create(
        self,
        user_id: int,
        query: str,
        output_locale: OutputLocale,
        now,
    ) -> PreflightResult:
        query, output_locale = self._validate_create(query, output_locale)
        if self.config_version is None:
            raise ValueError("config_version is required to create a draft")
        draft = self.repository.create_draft(user_id, query, now)
        if _requires_source_confirmation(query):
            row = self.repository.complete_preflight(
                user_id,
                draft["id"],
                "source_confirmation_required",
                None,
                {
                    "required": True,
                    "prompted_once": True,
                    "output_locale": output_locale,
                    "config_version": self.config_version,
                    "last_decision": None,
                    "final_decision": None,
                },
                now,
            )
        else:
            row = self.repository.complete_preflight(
                user_id,
                draft["id"],
                "plan_ready",
                _base_plan(
                    query,
                    output_locale,
                    self.config_version,
                    "not_required",
                ),
                None,
                now,
            )
        if row is None:
            raise LookupError("draft not found after creation")
        return self._result(row)

    def decide(
        self,
        user_id: int,
        draft_id: str,
        decision: SourceDecision,
        now,
    ) -> PreflightResult | None:
        if decision not in {"accept_rednote", "decline", "unclear"}:
            raise ValueError("unsupported source decision")
        draft = self.repository.get_draft_for_user(user_id, draft_id)
        if draft is None:
            return None
        plan = None
        if decision == "accept_rednote":
            try:
                confirmation = json.loads(draft["source_confirmation_json"])
            except (TypeError, json.JSONDecodeError):
                raise DraftDecisionConflict(
                    "draft has no valid source confirmation"
                ) from None
            output_locale = confirmation.get("output_locale")
            if output_locale not in {"en", "zh-CN"}:
                # Drafts created by this service freeze locale in the
                # confirmation state; legacy/malformed drafts are not guessed.
                raise DraftDecisionConflict(
                    "draft source confirmation has no valid locale"
                )
            config_version = confirmation.get("config_version")
            if not isinstance(config_version, str) or not config_version:
                raise DraftDecisionConflict(
                    "draft source confirmation has no config version"
                )
            plan = _base_plan(
                draft["query"],
                output_locale,
                config_version,
                "accepted_rednote",
            )
        row = self.repository.decide_source(
            user_id, draft_id, decision, plan, now
        )
        return None if row is None else self._result(row)
