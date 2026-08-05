"""Durable, independent Persona responses for a frozen study panel."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from answer import (
    RESPONSE_JSON_SCHEMA,
    PersonaResponseResult,
    build_response_messages,
    parse_response,
)

from .errors import ProviderError
from .model_client import RETRYABLE_PROVIDER_ERRORS, ModelRequest, ModelResult


_RESOURCE_LIMIT_PROVIDER_ERRORS = frozenset(
    {"payment_or_quota_exhausted", "hard_budget_exhausted"}
)
_PROFILE_SIGNAL_KEYS = (
    "description",
    "facts",
    "provided_facts",
    "traits",
    "experience_signals",
    "expression_style",
    "interest_signals",
)


@dataclass(frozen=True)
class ResponseSummary:
    panel_snapshot_id: str
    total_count: int
    success_count: int
    technical_failure_count: int
    pending_count: int
    successful_response_ids: tuple[str, ...]
    failed_response_ids: tuple[str, ...]


@dataclass(frozen=True)
class _Member:
    panel_member_id: str
    persona_id: str
    persona_version_id: str
    persona_type: str
    profile_json: str
    dimension_schema: tuple[dict[str, Any], ...]
    dimension_values: tuple[dict[str, Any], ...]
    evidence: tuple[dict[str, str], ...]


def _time(value: Any) -> str:
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("response clock must be timezone-aware")
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    if not isinstance(value, str) or not value.strip():
        raise ValueError("response clock must return an ISO string or datetime")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("response clock must include a timezone")
    return value


def _response_id(run_id: str, member: _Member) -> str:
    identity = (
        f"{run_id}\0{member.panel_member_id}\0{member.persona_version_id}"
    ).encode("utf-8")
    return "resp_" + hashlib.sha256(identity).hexdigest()[:32]


class ResponseService:
    """Answer only pending frozen members and persist each outcome independently."""

    def __init__(self, model_client: Any, *, now: Callable[[], Any]):
        if not callable(getattr(model_client, "generate_json_many", None)):
            raise TypeError("model_client must provide generate_json_many")
        if not callable(now):
            raise TypeError("now must be callable")
        self.model_client = model_client
        self.now = now

    @staticmethod
    def _connect(db_path: str) -> sqlite3.Connection:
        con = sqlite3.connect(db_path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=5000")
        con.execute("PRAGMA foreign_keys=ON")
        return con

    def _load_members(self, con, run_id: str, panel_snapshot_id: str, config_version: str):
        snapshot = con.execute(
            "SELECT * FROM study_panel_snapshots WHERE id=? AND study_run_id=?",
            (panel_snapshot_id, run_id),
        ).fetchone()
        if snapshot is None:
            raise ValueError("panel snapshot does not belong to the study run")
        if snapshot["config_version"] != config_version:
            raise ValueError("panel snapshot config differs from the frozen run")
        schema_row = con.execute(
            "SELECT dimensions_json FROM study_persona_dimension_schemas "
            "WHERE study_run_id=?",
            (run_id,),
        ).fetchone()
        dimension_schema = (
            json.loads(schema_row["dimensions_json"]) if schema_row is not None else []
        )
        if not isinstance(dimension_schema, list):
            raise ValueError("frozen Persona dimension schema must be an array")
        rows = con.execute(
            "SELECT m.panel_member_id,m.persona_id,m.persona_version_id,"
            "m.persona_type,v.profile_json,sp.dimension_values_json,"
            "sp.allowed_evidence_refs_json "
            "FROM study_panel_members m "
            "JOIN persona_versions v ON v.id=m.persona_version_id "
            "LEFT JOIN study_persona_profiles sp ON sp.study_run_id=? "
            "AND sp.persona_id=m.persona_id "
            "AND sp.persona_version_id=m.persona_version_id "
            "WHERE m.panel_snapshot_id=? ORDER BY m.panel_member_id",
            (run_id, panel_snapshot_id),
        ).fetchall()
        if len(rows) != snapshot["actual_size"]:
            raise ValueError("panel snapshot member count differs from actual_size")
        members = []
        for row in rows:
            if row["dimension_values_json"] is not None:
                dimension_values = json.loads(row["dimension_values_json"])
                allowed_refs = json.loads(row["allowed_evidence_refs_json"])
            elif dimension_schema and row["persona_type"] == "custom":
                dimension_values = [
                    {
                        "dimension_key": dimension["key"],
                        "value": None,
                        "status": "NA",
                        "confidence": "low",
                        "evidence_refs": [],
                    }
                    for dimension in dimension_schema
                ]
                allowed_refs = []
            elif dimension_schema:
                raise ValueError(
                    "real panel member has no Study Persona profile"
                )
            else:
                dimension_values = []
                allowed_refs = None
            if not isinstance(dimension_values, list):
                raise ValueError("Study Persona dimension values must be an array")
            if allowed_refs is not None and (
                not isinstance(allowed_refs, list)
                or any(not isinstance(ref, str) or not ref for ref in allowed_refs)
            ):
                raise ValueError("Study Persona evidence boundary is invalid")
            evidence = con.execute(
                "SELECT e.id AS evidence_id,e.text "
                "FROM persona_version_evidence link "
                "JOIN evidence_items e ON e.id=link.evidence_id "
                "WHERE link.persona_version_id=? AND trim(e.text)<>'' ORDER BY e.id",
                (row["persona_version_id"],),
            ).fetchall()
            if allowed_refs is not None:
                allowed_ref_set = set(allowed_refs)
                evidence = [
                    item for item in evidence if item["evidence_id"] in allowed_ref_set
                ]
            members.append(
                _Member(
                    panel_member_id=row["panel_member_id"],
                    persona_id=row["persona_id"],
                    persona_version_id=row["persona_version_id"],
                    persona_type=row["persona_type"],
                    profile_json=row["profile_json"],
                    dimension_schema=tuple(dimension_schema),
                    dimension_values=tuple(dimension_values),
                    evidence=tuple(
                        {"evidence_id": item["evidence_id"], "text": item["text"]}
                        for item in evidence
                    ),
                )
            )
        return members

    def _ensure_pending_rows(self, con, run_id, panel_snapshot_id, members, now):
        con.execute("BEGIN IMMEDIATE")
        try:
            for member in members:
                con.execute(
                    "INSERT OR IGNORE INTO persona_responses("
                    "id,study_run_id,panel_snapshot_id,panel_member_id,persona_id,"
                    "persona_version_id,persona_type,response_status,created_at,updated_at) "
                    "VALUES(?,?,?,?,?,?,?,'pending',?,?)",
                    (
                        _response_id(run_id, member), run_id, panel_snapshot_id,
                        member.panel_member_id, member.persona_id,
                        member.persona_version_id, member.persona_type, now, now,
                    ),
                )
            con.commit()
        except Exception:
            con.rollback()
            raise

    @staticmethod
    def _technical_failure(member: _Member, error: Exception) -> PersonaResponseResult:
        error_code = (
            error.code
            if isinstance(error, ProviderError)
            else getattr(error, "code", "unknown")
        )
        if not isinstance(error_code, str) or not error_code:
            error_code = "unknown"
        return PersonaResponseResult(
            response_status="technical_failure",
            response_text=None,
            confidence=None,
            evidence_refs=(),
            uncertainty=None,
            dynamic_viewpoint_tags=(),
            persona_type=member.persona_type,
            error_code=error_code,
        )

    @staticmethod
    def _grounded_text_values(value: Any) -> list[str]:
        if isinstance(value, str):
            text = " ".join(value.split())
            if text and text.upper() not in {"NA", "N/A", "UNKNOWN"}:
                return [text[:240]]
            return []
        if isinstance(value, (list, tuple)):
            values = []
            for item in value:
                values.extend(ResponseService._grounded_text_values(item))
            return values
        return []

    @classmethod
    def _resource_limited_success(
        cls, ctx, member: _Member, error: ProviderError
    ) -> PersonaResponseResult | None:
        if error.code not in _RESOURCE_LIMIT_PROVIDER_ERRORS:
            return None

        evidence_ids = {item["evidence_id"] for item in member.evidence}
        schema_labels = {
            item.get("key"): item.get("label") or item.get("key")
            for item in member.dimension_schema
            if isinstance(item, dict) and isinstance(item.get("key"), str)
        }
        signals: list[tuple[str | None, str]] = []
        referenced_evidence: list[str] = []
        for item in member.dimension_values:
            if not isinstance(item, dict) or item.get("status") == "NA":
                continue
            values = cls._grounded_text_values(item.get("value"))
            label = schema_labels.get(item.get("dimension_key"))
            signals.extend((label, value) for value in values)
            refs = item.get("evidence_refs")
            if isinstance(refs, list):
                referenced_evidence.extend(
                    ref for ref in refs if isinstance(ref, str) and ref in evidence_ids
                )

        if not signals:
            profile = json.loads(member.profile_json)
            if isinstance(profile, dict):
                for key in _PROFILE_SIGNAL_KEYS:
                    signals.extend(
                        (None, value)
                        for value in cls._grounded_text_values(profile.get(key))
                    )
                refs = profile.get("evidence_refs")
                if isinstance(refs, list):
                    referenced_evidence.extend(
                        ref for ref in refs if isinstance(ref, str) and ref in evidence_ids
                    )

        deduplicated: list[tuple[str | None, str]] = []
        seen = set()
        for label, value in signals:
            normalized = value.casefold()
            if normalized in seen:
                continue
            seen.add(normalized)
            deduplicated.append((label, value))
            if len(deduplicated) == 3:
                break
        if not deduplicated:
            return None

        zh = str(ctx.plan.get("output_locale", "")).lower().startswith("zh")
        rendered = [f"{label}: {value}" if label else value for label, value in deduplicated]
        if zh:
            response_text = (
                "回答模型资源已用尽；本条仅依据该受访者已冻结画像作保守归纳："
                + "；".join(rendered)
                + "。"
            )
            uncertainty = (
                "资源上限触发后的冻结画像归纳；未调用模型补充推断，未新增事实。"
            )
        else:
            response_text = (
                "The response-model resource limit was reached. This entry "
                "conservatively summarizes the respondent's frozen profile: "
                + "; ".join(rendered)
                + "."
            )
            uncertainty = (
                "Resource-limited frozen-profile summary; no model inference or "
                "new facts were added."
            )
        return PersonaResponseResult(
            response_status="success",
            response_text=response_text,
            confidence="low",
            evidence_refs=tuple(dict.fromkeys(referenced_evidence)),
            uncertainty=uncertainty,
            dynamic_viewpoint_tags=tuple(value for _, value in deduplicated),
            persona_type=member.persona_type,
            error_code=error.code,
        )

    @staticmethod
    def _retry_wait(member: _Member, error: ProviderError) -> PersonaResponseResult:
        return PersonaResponseResult(
            response_status="retry_wait",
            response_text=None,
            confidence=None,
            evidence_refs=(),
            uncertainty=None,
            dynamic_viewpoint_tags=(),
            persona_type=member.persona_type,
            error_code=error.code,
        )

    @staticmethod
    def _request_for_member(
        ctx, member: _Member, *, retry_cycle: int = 0
    ) -> ModelRequest:
        if type(retry_cycle) is not int or retry_cycle < 0:
            raise ValueError("response retry cycle must be a non-negative integer")
        profile = json.loads(member.profile_json)
        if not isinstance(profile, dict):
            raise ValueError("persona profile must be a JSON object")
        evidence_ids = {item["evidence_id"] for item in member.evidence}
        profile_refs = profile.get("evidence_refs")
        if isinstance(profile_refs, list):
            profile = dict(profile)
            profile["evidence_refs"] = [
                ref for ref in profile_refs if ref in evidence_ids
            ]
        messages = build_response_messages(
            {"id": member.persona_version_id, "profile_json": profile},
            list(member.evidence),
            ctx.plan["research_question"],
            member.persona_type,
            ctx.plan["output_locale"],
            persona_dimension_schema=member.dimension_schema,
            persona_dimension_values=member.dimension_values,
        )
        call_key = (
            f"{ctx.run['id']}:response:{member.panel_member_id}:"
            f"{member.persona_version_id}"
        )
        if retry_cycle:
            call_key += f":cycle:{retry_cycle}:v3"
        return ModelRequest(
            call_key=call_key,
            operation="persona_response",
            messages=tuple(messages),
            max_tokens=ctx.config.model.response_max_tokens,
            temperature=ctx.config.model.response_temperature,
            json_schema=RESPONSE_JSON_SCHEMA,
        )

    def _outcome_for_result(
        self, ctx, member: _Member, result: ModelResult | Exception
    ) -> PersonaResponseResult | None:
        try:
            if isinstance(result, Exception):
                raise result
            if not isinstance(result, ModelResult):
                return PersonaResponseResult.invalid()
            return parse_response(
                result.data,
                allowed_evidence_refs={
                    item["evidence_id"] for item in member.evidence
                },
                expected_persona_type=member.persona_type,
            )
        except Exception as error:
            if ctx.repo.is_cancel_requested(ctx.run["id"]):
                return None
            if isinstance(error, ProviderError):
                fallback = self._resource_limited_success(ctx, member, error)
                if fallback is not None:
                    return fallback
            if isinstance(error, ProviderError) and error.retryable:
                return self._retry_wait(member, error)
            return self._technical_failure(member, error)

    @staticmethod
    def _requeue_retryable_failures(con, run_id: str, panel_snapshot_id: str, now: str):
        placeholders = ",".join("?" for _ in RETRYABLE_PROVIDER_ERRORS)
        con.execute("BEGIN IMMEDIATE")
        try:
            con.execute(
                "UPDATE persona_responses SET response_status='retry_wait',updated_at=? "
                "WHERE study_run_id=? AND panel_snapshot_id=? "
                "AND response_status='technical_failure' "
                f"AND error_code IN ({placeholders})",
                (
                    now,
                    run_id,
                    panel_snapshot_id,
                    *sorted(RETRYABLE_PROVIDER_ERRORS),
                ),
            )
            con.commit()
        except Exception:
            con.rollback()
            raise

    def _persist_outcome(self, con, run_id, panel_snapshot_id, member, outcome, now):
        con.execute("BEGIN IMMEDIATE")
        try:
            frozen = con.execute(
                "SELECT 1 FROM study_panel_members WHERE panel_snapshot_id=? "
                "AND panel_member_id=? AND persona_id=? AND persona_version_id=? "
                "AND persona_type=?",
                (
                    panel_snapshot_id, member.panel_member_id, member.persona_id,
                    member.persona_version_id, member.persona_type,
                ),
            ).fetchone()
            if frozen is None:
                raise ValueError("frozen panel member identity changed before response write")
            row = con.execute(
                "SELECT response_status FROM persona_responses "
                "WHERE study_run_id=? AND panel_member_id=?",
                (run_id, member.panel_member_id),
            ).fetchone()
            if row is None:
                raise ValueError("pending response record disappeared")
            if row["response_status"] not in {"pending", "retry_wait"}:
                con.commit()
                return
            con.execute(
                "UPDATE persona_responses SET response_status=?,response_text=?,"
                "confidence=?,evidence_refs_json=?,uncertainty=?,"
                "dynamic_viewpoint_tags_json=?,attempt_count=attempt_count+1,"
                "error_code=?,updated_at=? WHERE study_run_id=? AND panel_member_id=?",
                (
                    outcome.response_status, outcome.response_text, outcome.confidence,
                    json.dumps(list(outcome.evidence_refs), ensure_ascii=False),
                    outcome.uncertainty,
                    json.dumps(
                        list(outcome.dynamic_viewpoint_tags), ensure_ascii=False
                    ),
                    outcome.error_code, now, run_id, member.panel_member_id,
                ),
            )
            con.commit()
        except Exception:
            con.rollback()
            raise

    def _summary(self, con, run_id, panel_snapshot_id):
        rows = con.execute(
            "SELECT id,response_status FROM persona_responses "
            "WHERE study_run_id=? AND panel_snapshot_id=? ORDER BY panel_member_id",
            (run_id, panel_snapshot_id),
        ).fetchall()
        successful = tuple(row["id"] for row in rows if row["response_status"] == "success")
        failed = tuple(
            row["id"] for row in rows
            if row["response_status"] == "technical_failure"
        )
        pending = sum(
            row["response_status"] in {"pending", "retry_wait"} for row in rows
        )
        return ResponseSummary(
            panel_snapshot_id=panel_snapshot_id,
            total_count=len(rows),
            success_count=len(successful),
            technical_failure_count=len(failed),
            pending_count=pending,
            successful_response_ids=successful,
            failed_response_ids=failed,
        )

    def answer_panel(self, ctx, panel_snapshot_id: str) -> ResponseSummary:
        run_id = ctx.run.get("id")
        if (
            not isinstance(run_id, str)
            or ctx.run.get("status") != "answering"
            or ctx.run.get("current_step") != "answering"
        ):
            raise ValueError("ResponseService requires an answering step context")
        if (
            ctx.run.get("config_version") != ctx.config.config_version
            or ctx.plan.get("config_version") != ctx.config.config_version
        ):
            raise ValueError("response inputs differ from the frozen config")
        if getattr(self.model_client, "study_run_id", None) != run_id:
            raise ValueError("model client is bound to another study run")
        if getattr(self.model_client, "stage", None) != "answering":
            raise ValueError("model client is bound to another stage")
        con = self._connect(ctx.repo.db_path)
        try:
            members = self._load_members(
                con, run_id, panel_snapshot_id, ctx.config.config_version
            )
            now = _time(self.now())
            self._ensure_pending_rows(con, run_id, panel_snapshot_id, members, now)
            self._requeue_retryable_failures(
                con, run_id, panel_snapshot_id, _time(self.now())
            )
            states = {
                row["panel_member_id"]: {
                    "response_status": row["response_status"],
                    "attempt_count": row["attempt_count"],
                }
                for row in con.execute(
                    "SELECT panel_member_id,response_status,attempt_count "
                    "FROM persona_responses "
                    "WHERE study_run_id=? AND panel_snapshot_id=?",
                    (run_id, panel_snapshot_id),
                ).fetchall()
            }
            pending = [
                member for member in members
                if states.get(member.panel_member_id, {}).get("response_status")
                in {"pending", "retry_wait"}
            ]
            prepared = []
            for member in pending:
                if ctx.repo.is_cancel_requested(run_id):
                    break
                try:
                    request = self._request_for_member(
                        ctx,
                        member,
                        retry_cycle=states[member.panel_member_id]["attempt_count"],
                    )
                except Exception as error:
                    if ctx.repo.is_cancel_requested(run_id):
                        break
                    self._persist_outcome(
                        con,
                        run_id,
                        panel_snapshot_id,
                        member,
                        self._technical_failure(member, error),
                        _time(self.now()),
                    )
                    continue
                prepared.append((member.panel_member_id, member, request))

            if ctx.repo.is_cancel_requested(run_id):
                return self._summary(con, run_id, panel_snapshot_id)

            by_key = {key: member for key, member, _request in prepared}
            expected_keys = set(by_key)
            seen_keys = set()
            transient_failure_streak = 0
            circuit_threshold = ctx.config.resilience.circuit_failure_threshold
            if type(circuit_threshold) is not int or circuit_threshold < 1:
                raise ValueError("response circuit threshold must be positive")
            batch_paused = False
            keyed_requests = tuple(
                (key, request) for key, _member, request in prepared
            )
            results = self.model_client.generate_json_many(keyed_requests)
            try:
                for key, result in results:
                    member = by_key.get(key)
                    if member is None:
                        raise ValueError("model batch returned an unknown member key")
                    if key in seen_keys:
                        raise ValueError("model batch returned a duplicate member key")
                    seen_keys.add(key)
                    if ctx.repo.is_cancel_requested(run_id):
                        continue
                    outcome = self._outcome_for_result(ctx, member, result)
                    if outcome is None or ctx.repo.is_cancel_requested(run_id):
                        continue
                    self._persist_outcome(
                        con,
                        run_id,
                        panel_snapshot_id,
                        member,
                        outcome,
                        _time(self.now()),
                    )
                    if outcome.response_status == "retry_wait":
                        transient_failure_streak += 1
                        if transient_failure_streak >= circuit_threshold:
                            batch_paused = True
                            break
                    else:
                        transient_failure_streak = 0
            finally:
                if batch_paused and callable(getattr(results, "close", None)):
                    results.close()
            missing_keys = expected_keys - seen_keys
            if missing_keys and not batch_paused:
                raise ValueError(
                    "model batch returned missing member keys: "
                    + ", ".join(sorted(missing_keys))
                )
            return self._summary(con, run_id, panel_snapshot_id)
        finally:
            con.close()
