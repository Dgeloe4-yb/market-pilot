"""Strict deterministic user projections for research artifacts."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import asdict, is_dataclass
from typing import Any

import display_i18n
from answer import CONFIDENCE_LEVELS
from mask import mask_text


_SENSITIVE_KEYS = frozenset(
    {
        "account_id",
        "author_source_account_id",
        "attributed_source_account_id",
        "ip",
        "ip_location",
        "ip_region",
        "nick",
        "nickname",
        "note_id",
        "object_id",
        "post_id",
        "profile_url",
        "rednote_id",
        "source_account_id",
        "source_object_id",
        "url",
        "uri",
    }
)
_PERSONA_TYPES = frozenset({"real", "custom"})
_SOURCE_ORIGINS = frozenset({"realtime", "historical_import", "custom"})
_AVAILABILITY_STATUSES = frozenset({"active", "source_unavailable", "withdrawn"})
_CONTENT_TYPES = frozenset(
    {"account", "post", "comment", "reply", "person_expression", "account_metadata"}
)
_FINDING_KINDS = frozenset(
    {"real_user_finding", "user_defined_persona_signal", "mixed_persona_signal"}
)
_EVIDENCE_STATUSES = frozenset({"supported", "contested", "limited"})
_CONFIDENCE_LEVELS = frozenset(CONFIDENCE_LEVELS)
_SENSITIVE_CONTAINER_KEYS = frozenset(
    {
        "account",
        "accounts",
        "author",
        "identity",
        "rednote",
        "rednote_account",
        "rednote_source",
        "source",
        "source_account",
        "source_context",
        "source_identity",
        "sources",
    }
)
_CONTEXT_IDENTITY_KEYS = frozenset(
    {
        "account_name",
        "deep_link",
        "display_name",
        "handle",
        "homepage",
        "id",
        "link",
        "location",
        "locator",
        "name",
        "permalink",
        "region",
        "username",
    }
)
_REPRESENTATIVE_RESPONSE_KEYS = frozenset(
    {
        "confidence",
        "dynamic_viewpoint_tags",
        "evidence_ids",
        "panel_member_id",
        "persona_type",
        "response_id",
        "response_text",
        "uncertainty",
    }
)


def _locale(value: Any) -> str:
    return display_i18n.normalize_locale(value)


def _mapping(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, Mapping):
        return dict(value)
    to_content = getattr(value, "to_content", None)
    if callable(to_content):
        content = to_content()
        return dict(content) if isinstance(content, Mapping) else {}
    if is_dataclass(value):
        content = asdict(value)
        return dict(content) if isinstance(content, Mapping) else {}
    keys = getattr(value, "keys", None)
    if callable(keys) and not isinstance(value, (str, list, tuple)):
        try:
            return {key: value[key] for key in keys()}
        except (KeyError, TypeError, ValueError):
            return {}
    return {}


def _list(value: Any, *, allow_json: bool = False) -> list[Any]:
    if allow_json and isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError, json.JSONDecodeError):
            return []
    return list(value) if isinstance(value, (list, tuple)) else []


def _string(value: Any, allowed: frozenset[str] | None = None) -> str | None:
    if type(value) is not str or not value.strip():
        return None
    result = value.strip()
    if allowed is not None and result not in allowed:
        return None
    return result


def _non_negative_int(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _percentage(value: Any) -> int | float | None:
    if type(value) not in {int, float} or not math.isfinite(value):
        return None
    return value if 0 <= value <= 100 else None


def _sensitive_values(value: Any) -> tuple[str, ...]:
    found: set[str] = set()

    def visit(item: Any, inside_sensitive_container: bool = False) -> None:
        if isinstance(item, Mapping):
            for key, nested in item.items():
                normalized_key = str(key).casefold()
                is_sensitive_container = (
                    normalized_key in _SENSITIVE_CONTAINER_KEYS
                    or normalized_key.endswith("_account")
                    or normalized_key.endswith("_identity")
                    or normalized_key.endswith("_source")
                )
                is_sensitive_key = (
                    normalized_key in _SENSITIVE_KEYS
                    or normalized_key.endswith("_url")
                    or normalized_key.endswith("_uri")
                )
                is_context_identity = (
                    inside_sensitive_container
                    and normalized_key in _CONTEXT_IDENTITY_KEYS
                )
                if (
                    is_sensitive_key
                    or is_sensitive_container
                    or is_context_identity
                ) and type(nested) in {str, int}:
                    text = str(nested).strip()
                    if len(text) >= 2:
                        found.add(text)
                if is_sensitive_container and isinstance(nested, (list, tuple)):
                    for member in nested:
                        if type(member) in {str, int}:
                            text = str(member).strip()
                            if len(text) >= 2:
                                found.add(text)
                visit(
                    nested,
                    inside_sensitive_container or is_sensitive_container,
                )
        elif isinstance(item, (list, tuple)):
            for nested in item:
                visit(nested, inside_sensitive_container)

    visit(value)
    return tuple(sorted(found, key=len, reverse=True))


def _nickname_values(value: Any) -> tuple[str, ...]:
    found: set[str] = set()

    def visit(item: Any, inside_account_container: bool = False) -> None:
        if isinstance(item, Mapping):
            for key, nested in item.items():
                normalized_key = str(key).casefold()
                is_account_container = (
                    normalized_key
                    in {"account", "accounts", "author", "source_account", "rednote_account"}
                    or normalized_key.endswith("_account")
                )
                is_nickname_key = normalized_key in {"nick", "nickname"} or (
                    inside_account_container
                    and normalized_key
                    in {"account_name", "display_name", "name", "username"}
                )
                if is_nickname_key and type(nested) is str:
                    text = nested.strip()
                    if len(text) >= 2:
                        found.add(text)
                visit(nested, inside_account_container or is_account_container)
        elif isinstance(item, (list, tuple)):
            for nested in item:
                visit(nested, inside_account_container)

    visit(value)
    return tuple(sorted(found, key=len, reverse=True))


def _text(
    value: Any,
    sensitive: tuple[str, ...],
    *,
    nicks: tuple[str, ...] = (),
) -> str:
    if type(value) is not str:
        return ""
    result = mask_text(value, sensitive_values=sensitive)
    for nick in nicks:
        result = mask_text(result, nick=nick)
    return result


def project_public_text(value: Any, projection_context: Any = None) -> str:
    """Apply the canonical deterministic masking policy to one public text value."""

    context = _mapping(projection_context)
    return _text(
        value,
        _sensitive_values(context),
        nicks=_nickname_values(context),
    )


def project_public_dimension_value(
    value: Any, projection_context: Any = None
) -> str | list[str] | None:
    """Mask one persisted dimension value without changing its value type."""

    if type(value) is str:
        return project_public_text(value, projection_context)
    if isinstance(value, (list, tuple)) and all(
        type(item) is str for item in value
    ):
        return [
            project_public_text(item, projection_context) for item in value
        ]
    return None


def _texts(
    value: Any, sensitive: tuple[str, ...], *, nicks: tuple[str, ...] = ()
) -> list[str]:
    return [
        _text(item, sensitive, nicks=nicks)
        for item in _list(value)
        if type(item) is str
    ]


def _identifiers(
    value: Any,
    sensitive: tuple[str, ...] = (),
    *,
    nicks: tuple[str, ...] = (),
    allow_json: bool = False,
) -> list[str]:
    result = []
    for item in _list(value, allow_json=allow_json):
        identifier = _string(item)
        if identifier is None:
            continue
        masked = _text(identifier, sensitive, nicks=nicks)
        if masked == identifier:
            result.append(identifier)
    return result


def _identifier(
    value: Any,
    sensitive: tuple[str, ...] = (),
    *,
    nicks: tuple[str, ...] = (),
) -> str | None:
    result = _identifiers([value], sensitive, nicks=nicks)
    return result[0] if result else None


def _persona_label(persona_type: Any, locale: str) -> str | None:
    if persona_type not in _PERSONA_TYPES:
        return None
    if locale == "zh-CN":
        return "真实人设" if persona_type == "real" else "自建人设"
    return "Real Persona" if persona_type == "real" else "Custom Persona"


def _strict_string_array(value: Any) -> bool:
    return (
        type(value) is list
        and all(type(item) is str and item.strip() for item in value)
        and len(value) == len(set(value))
    )


def _strict_representative_response(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        return {}
    source = dict(value)
    if set(source) != _REPRESENTATIVE_RESPONSE_KEYS:
        return {}
    if (
        _string(source.get("response_id")) is None
        or _string(source.get("panel_member_id")) is None
        or _string(source.get("persona_type"), _PERSONA_TYPES) is None
        or _string(source.get("response_text")) is None
        or _string(source.get("confidence"), _CONFIDENCE_LEVELS) is None
        or (
            source.get("uncertainty") is not None
            and type(source.get("uncertainty")) is not str
        )
        or not _strict_string_array(source.get("dynamic_viewpoint_tags"))
        or not _strict_string_array(source.get("evidence_ids"))
    ):
        return {}
    return source


def _real_profile(
    profile: dict[str, Any],
    sensitive: tuple[str, ...],
    nicks: tuple[str, ...],
) -> dict[str, Any]:
    stable = _mapping(profile.get("stable_fields"))
    stable_fields = {}
    for key in ("follower_count", "following_count", "likes_count"):
        value = _non_negative_int(stable.get(key))
        if value is not None:
            stable_fields[key] = value
    source_platform = _string(stable.get("source_platform"), frozenset({"rednote"}))
    if source_platform is not None:
        stable_fields["source_platform"] = source_platform
    return {
        "evidence_refs": _identifiers(
            profile.get("evidence_refs"), sensitive, nicks=nicks
        ),
        "experience_signals": _texts(
            profile.get("experience_signals"), sensitive, nicks=nicks
        ),
        "expression_style": _texts(
            profile.get("expression_style"), sensitive, nicks=nicks
        ),
        "interest_signals": _texts(
            profile.get("interest_signals"), sensitive, nicks=nicks
        ),
        "stable_fields": stable_fields,
    }


def _custom_profile(
    profile: dict[str, Any],
    sensitive: tuple[str, ...],
    nicks: tuple[str, ...],
) -> dict[str, Any]:
    return {
        "name": _text(profile.get("name"), sensitive, nicks=nicks),
        "description": _text(profile.get("description"), sensitive, nicks=nicks),
        "facts": _texts(profile.get("facts"), sensitive, nicks=nicks),
        "traits": _texts(profile.get("traits"), sensitive, nicks=nicks),
    }


def project_persona(persona_version: Any, membership: Any, locale: str) -> dict[str, Any]:
    """Return the sole user-facing Persona shape for real and custom records."""

    source = _mapping(persona_version)
    selected_locale = _locale(locale)
    persona_type = _string(source.get("persona_type"), _PERSONA_TYPES)
    sensitive = _sensitive_values(source)
    nicks = _nickname_values(source)
    profile = _mapping(source.get("profile"))
    membership_source = _mapping(
        membership if membership is not None else source.get("membership")
    )
    projected_membership = None
    if persona_type == "real":
        projected_membership = {
            "tags": _texts(membership_source.get("tags"), sensitive, nicks=nicks),
            "note": _text(membership_source.get("note"), sensitive, nicks=nicks),
            "group": _text(membership_source.get("group"), sensitive, nicks=nicks),
        }
    result = {}
    scalar_fields = {
        "persona_id": _string(source.get("persona_id")),
        "persona_type": persona_type,
        "source_origin": _string(source.get("source_origin"), _SOURCE_ORIGINS),
        "availability_status": _string(
            source.get("availability_status"), _AVAILABILITY_STATUSES
        ),
        "latest_version_id": _string(source.get("latest_version_id")),
        "version_no": _non_negative_int(source.get("version_no")),
        "created_at": _string(source.get("created_at")),
        "updated_at": _string(source.get("updated_at")),
    }
    for key, value in scalar_fields.items():
        if key in source:
            result[key] = value
    result["persona_type_label"] = _persona_label(persona_type, selected_locale)
    if persona_type == "real":
        result["profile"] = _real_profile(profile, sensitive, nicks)
    elif persona_type == "custom":
        result["profile"] = _custom_profile(profile, sensitive, nicks)
    else:
        result["profile"] = {}
    result["membership"] = projected_membership
    return result


def _project_response(
    response: Any,
    locale: str,
    inherited_sensitive: tuple[str, ...] = (),
    inherited_nicks: tuple[str, ...] = (),
) -> dict[str, Any]:
    source = _mapping(response)
    selected_locale = _locale(locale)
    persona_type = _string(source.get("persona_type"), _PERSONA_TYPES)
    sensitive = inherited_sensitive
    evidence_ids = source.get("evidence_ids")
    evidence_ids_are_json = False
    if evidence_ids is None:
        evidence_ids = source.get("evidence_refs")
    if evidence_ids is None:
        evidence_ids = source.get("evidence_refs_json")
        evidence_ids_are_json = True
    tags = source.get("dynamic_viewpoint_tags")
    tags_are_json = False
    if tags is None:
        tags = source.get("dynamic_viewpoint_tags_json")
        tags_are_json = True
    if tags_are_json:
        tags = _list(tags, allow_json=True)
    confidence = _string(source.get("confidence"), _CONFIDENCE_LEVELS)
    return {
        "is_simulated": True,
        "content_label": (
            "Persona 模拟回答"
            if selected_locale == "zh-CN"
            else "Persona-simulated response"
        ),
        "persona_type": persona_type,
        "persona_type_label": _persona_label(persona_type, selected_locale),
        "panel_member_id": _string(source.get("panel_member_id")),
        "response_text": _text(
            source.get("response_text"), sensitive, nicks=inherited_nicks
        ),
        "confidence": (
            _text(confidence, sensitive, nicks=inherited_nicks)
            if confidence is not None
            else None
        ),
        "uncertainty": (
            _text(source.get("uncertainty"), sensitive, nicks=inherited_nicks)
            if source.get("uncertainty") is not None
            else None
        ),
        "dynamic_viewpoint_tags": _texts(tags, sensitive, nicks=inherited_nicks),
        "evidence_ids": _identifiers(
            evidence_ids,
            sensitive,
            nicks=inherited_nicks,
            allow_json=evidence_ids_are_json,
        ),
    }


def project_response(
    response: Any,
    locale: str,
    sensitive_context: Any = None,
) -> dict[str, Any]:
    """Project one successful model answer with an explicit simulation marker."""

    return _project_response(
        response,
        locale,
        _sensitive_values(sensitive_context),
        _nickname_values(sensitive_context),
    )


def project_evidence(evidence: Any, locale: str) -> dict[str, Any]:
    """Return exactly the six public source-evidence fields from the M3 contract."""

    del locale
    source = _mapping(evidence)
    sensitive = _sensitive_values(source)
    nicks = _nickname_values(source)
    excerpt = source.get("excerpt_masked")
    if excerpt is None:
        excerpt = source.get("text")
    if excerpt is None:
        excerpt = source.get("content_text")
    content_type = source.get("content_type")
    if content_type is None:
        content_type = source.get("source_type")
    if content_type is None:
        content_type = source.get("evidence_type")
    evidence_id = source.get("evidence_id")
    if evidence_id is None:
        evidence_id = source.get("id")
    has_source_unavailable = "source_unavailable" in source
    source_unavailable = source.get("source_unavailable")
    return {
        "evidence_id": _string(evidence_id),
        "content_type": _string(content_type, _CONTENT_TYPES),
        "excerpt_masked": _text(excerpt, sensitive, nicks=nicks),
        "published_at": _string(source.get("published_at")),
        "fetched_at": _string(source.get("fetched_at")),
        "source_unavailable": (
            source_unavailable
            if type(source_unavailable) is bool
            else has_source_unavailable
        ),
    }


def _project_finding(
    finding: Any,
    locale: str,
    sensitive: tuple[str, ...],
    nicks: tuple[str, ...],
) -> dict[str, Any]:
    source = _mapping(finding)
    breakdown = _mapping(source.get("persona_type_breakdown"))
    response_ids = source.get("response_ids")
    if response_ids is None:
        response_ids = [
            _mapping(item).get("response_id")
            for item in _list(source.get("response_links"))
        ]
    evidence_ids = source.get("evidence_ids")
    if evidence_ids is None:
        evidence_ids = [
            _mapping(item).get("evidence_id")
            for item in _list(source.get("evidence_links"))
        ]
    real_count = _non_negative_int(breakdown.get("real"))
    custom_count = _non_negative_int(breakdown.get("custom"))
    projected_breakdown = (
        {"real": real_count, "custom": custom_count}
        if real_count is not None and custom_count is not None
        else {}
    )
    finding_id = source.get("finding_id")
    if finding_id is None:
        finding_id = source.get("id")
    return {
        "finding_id": _identifier(finding_id, sensitive, nicks=nicks),
        "finding_kind": _string(source.get("finding_kind"), _FINDING_KINDS),
        "content_label": "研究发现" if locale == "zh-CN" else "Finding",
        "statement": _text(source.get("statement"), sensitive, nicks=nicks),
        "business_implication": _text(
            source.get("business_implication"), sensitive, nicks=nicks
        ),
        "evidence_status": _string(
            source.get("evidence_status"), _EVIDENCE_STATUSES
        ),
        "scope_text": _text(source.get("scope_text"), sensitive, nicks=nicks),
        "persona_type_breakdown": projected_breakdown,
        "response_ids": _identifiers(response_ids, sensitive, nicks=nicks),
        "evidence_ids": _identifiers(evidence_ids, sensitive, nicks=nicks),
    }


def _project_stats(
    value: Any,
    sensitive: tuple[str, ...],
    nicks: tuple[str, ...],
) -> dict[str, Any]:
    source = _mapping(value)
    groups = []
    for raw_group in _list(source.get("groups")):
        group = _mapping(raw_group)
        groups.append(
            {
                "tag": _text(group.get("tag"), sensitive, nicks=nicks),
                "count": _non_negative_int(group.get("count")),
                "percentage": _percentage(group.get("percentage")),
            }
        )
    return {
        "denominator": _non_negative_int(source.get("denominator")),
        "groups": groups,
    }


def project_report(
    validated_report: Any,
    locale: str,
    sensitive_context: Any = None,
) -> dict[str, Any]:
    """Project only validated report content and recursively mask visible prose."""

    source = _mapping(validated_report)
    selected_locale = _locale(locale)
    sensitive = _sensitive_values(sensitive_context)
    nicks = _nickname_values(sensitive_context)
    representatives = []
    for item in _list(source.get("representative_simulated_responses")):
        projected_source = _strict_representative_response(item)
        if projected_source:
            representatives.append(
                _project_response(
                    projected_source,
                    selected_locale,
                    sensitive,
                    nicks,
                )
            )
    return {
        "core_judgment": _text(
            source.get("core_judgment"), sensitive, nicks=nicks
        ),
        "findings": [
            _project_finding(item, selected_locale, sensitive, nicks)
            for item in _list(source.get("findings"))
        ],
        "viewpoint_stats": _project_stats(
            source.get("viewpoint_stats"), sensitive, nicks
        ),
        "recommended_actions": _texts(
            source.get("recommended_actions"), sensitive, nicks=nicks
        ),
        "research_boundaries": _texts(
            source.get("research_boundaries"), sensitive, nicks=nicks
        ),
        "representative_simulated_responses": representatives,
    }
