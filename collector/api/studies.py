"""Authenticated API for persistent realtime research studies."""

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from api import db, models
from api.deps import current_user
from api.locale import resolve_locale
from research.config import ConfigNotCalibrated, PipelineConfig
from research.budget_authority import (
    ActiveRunConflict,
    ActivationExpired,
    ActivationNotFound,
    BudgetAuthority,
    BudgetAuthorityError,
    BudgetAuthorityIntegrityError,
)
from research.personas import (
    PersonaNotFound,
    PersonaService,
    load_identity_projection_context,
)
from research.preflight import PreflightService
from research.projection import (
    project_evidence,
    project_persona,
    project_public_dimension_value,
    project_public_text,
    project_response,
)
from research.repository import (
    DraftDecisionConflict,
    FrozenPlanError,
    FrozenPlanMismatch,
    IdempotencyConflict,
    RequiredPersonaDuplicate,
    RequiredPersonaLimitExceeded,
    RequiredPersonaUnavailable,
    StudyRepository,
    TERMINAL_STATUSES,
)
from research.state import InvalidTransition


router = APIRouter(prefix="/api/studies")

PUBLIC_STAGE = {
    "queued": "queued",
    "collecting": "collecting",
    "screening": "screening",
    "building_panel": "building_panel",
    "answering": "answering",
    "synthesizing": "generating_report",
    "report_ready": "report_ready",
    "cancel_requested": "cancelling",
    "cancelled": "cancelled",
    "failed": "failed",
}
_PUBLIC_ERROR_CODES = frozenset(
    {
        "timeout",
        "rate_limited",
        "authentication_failed",
        "payment_or_quota_exhausted",
        "provider_unavailable",
        "invalid_response",
        "content_unavailable",
        "no_valid_persona",
        "no_successful_response",
        "cancelled",
        "unknown",
    }
)


def _repository() -> StudyRepository:
    return StudyRepository(db.DB_PATH)


def _now_text(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _creation_config_snapshot(config: PipelineConfig) -> dict[str, object]:
    live_budget = config.live_budget
    if config.schema_version != 5 or live_budget is None:
        raise BudgetAuthorityError("Study creation requires a v5 live budget config")
    return {
        "config_version": config.config_version,
        "pipeline_schema_version": config.schema_version,
        "panel_target_size": int(config.valid_persona_limit),
        "provider_spend_guard_mode": live_budget.provider_spend_guard_mode,
        "tikhub_hard_cap_microusd": int(
            live_budget.hard_tikhub_cost_microusd
        ),
    }


def _open_creation_authority(now: str) -> BudgetAuthority:
    manifest_path = os.environ.get("MP_BUDGET_AUTHORITY_MANIFEST_PATH")
    if not manifest_path:
        raise BudgetAuthorityError("budget authority manifest is not configured")
    try:
        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BudgetAuthorityError("budget authority manifest is unavailable") from exc
    if not isinstance(manifest, dict):
        raise BudgetAuthorityError("budget authority manifest is invalid")
    return BudgetAuthority.open_verified(manifest, now)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _terminal_error(run: dict) -> str | None:
    if run["status"] != "failed" or run.get("error_code") is None:
        return None
    error_code = run["error_code"]
    if error_code in _PUBLIC_ERROR_CODES:
        return error_code
    return "unknown"


def _owned_run(user_id: int, study_run_id: str) -> dict:
    run = _repository().get_run_for_user(user_id, study_run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="study_not_found")
    return run


def _invalid_artifact(detail: str):
    raise HTTPException(status_code=404, detail=detail)


def _reject_json_constant(_value):
    raise ValueError("non-finite JSON value")


def _json_object(value, detail: str) -> dict:
    try:
        parsed = (
            json.loads(value, parse_constant=_reject_json_constant)
            if isinstance(value, str)
            else value
        )
    except (TypeError, ValueError, json.JSONDecodeError):
        _invalid_artifact(detail)
    if type(parsed) is not dict:
        _invalid_artifact(detail)
    return parsed


def _json_array(value, detail: str) -> list:
    try:
        parsed = (
            json.loads(value, parse_constant=_reject_json_constant)
            if isinstance(value, str)
            else value
        )
    except (TypeError, ValueError, json.JSONDecodeError):
        _invalid_artifact(detail)
    if type(parsed) is not list:
        _invalid_artifact(detail)
    return parsed


def _string_array(value, detail: str) -> list[str]:
    parsed = _json_array(value, detail)
    if (
        any(type(item) is not str or not item.strip() for item in parsed)
        or len(parsed) != len(set(parsed))
    ):
        _invalid_artifact(detail)
    return parsed


def _step_completed(con, study_run_id: str, step_name: str) -> bool:
    return con.execute(
        "SELECT 1 FROM study_steps WHERE study_run_id=? AND step_name=? "
        "AND status='completed'",
        (study_run_id, step_name),
    ).fetchone() is not None


def _require_panel_ready(con, run: dict) -> None:
    if run["status"] in {"answering", "synthesizing", "report_ready"}:
        return
    if run["status"] in {"cancel_requested", "cancelled", "failed"} and _step_completed(
        con, run["id"], "building_panel"
    ):
        return
    raise HTTPException(status_code=409, detail="panel_not_ready")


def _require_responses_ready(con, run: dict) -> None:
    if run["status"] in {"synthesizing", "report_ready"}:
        return
    if run["status"] in {"cancel_requested", "cancelled", "failed"} and _step_completed(
        con, run["id"], "answering"
    ):
        return
    raise HTTPException(status_code=409, detail="responses_not_ready")


def _response_cursor(study_run_id: str, panel_snapshot_id: str, response_id: str) -> str:
    payload = f"{study_run_id}\x1f{panel_snapshot_id}\x1f{response_id}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _response_sensitive_context(
    con, response: dict, evidence_ids: list[str]
) -> dict:
    sources = []
    if evidence_ids:
        placeholders = ",".join("?" for _ in evidence_ids)
        rows = con.execute(
            "SELECT ei.attributed_source_account_id,ss.author_source_account_id,"
            "ss.structured_json,ss.internal_url FROM evidence_items ei "
            "JOIN source_snapshots ss ON ss.id=ei.source_snapshot_id "
            f"WHERE ei.id IN ({placeholders})",
            evidence_ids,
        ).fetchall()
        if len(rows) != len(evidence_ids):
            _invalid_artifact("responses_not_found")
        for row in rows:
            source = _json_object(row["structured_json"], "responses_not_found")
            source.update(
                {
                    "attributed_source_account_id": row[
                        "attributed_source_account_id"
                    ],
                    "author_source_account_id": row["author_source_account_id"],
                    "internal_url": row["internal_url"],
                }
            )
            sources.append(source)
    context = {
        "profile": _json_object(
            response.get("profile_json"), "responses_not_found"
        ),
        "source_account_id": response.get("source_account_id"),
        "sources": sources,
    }
    context.update(
        load_identity_projection_context(
            con,
            persona_version_id=response.get("persona_version_id"),
            persona_type=response.get("persona_type"),
            source_platform=response.get("source_platform"),
            source_account_id=response.get("source_account_id"),
        )
    )
    return context


def _response_finding_ids(con, study_run_id: str, response_id: str) -> list[str]:
    rows = con.execute(
        "SELECT fl.finding_id,f.study_run_id FROM finding_links fl "
        "JOIN findings f ON f.id=fl.finding_id WHERE fl.response_id=? "
        "ORDER BY fl.finding_id",
        (response_id,),
    ).fetchall()
    if any(row["study_run_id"] != study_run_id for row in rows):
        _invalid_artifact("responses_not_found")
    return list(dict.fromkeys(row["finding_id"] for row in rows))


def _evidence_projection_context(
    con, study_run_id: str, evidence_id: str
) -> dict:
    """Authorize evidence through the frozen panel and load masking context."""

    rows = con.execute(
        "SELECT DISTINCT pm.persona_version_id,pm.persona_type,"
        "p.source_platform,p.source_account_id "
        "FROM study_panel_snapshots ps "
        "JOIN study_panel_members pm ON pm.panel_snapshot_id=ps.id "
        "JOIN personas p ON p.id=pm.persona_id "
        "AND p.persona_type=pm.persona_type "
        "JOIN persona_versions pv ON pv.id=pm.persona_version_id "
        "AND pv.persona_id=pm.persona_id "
        "JOIN persona_version_evidence pve "
        "ON pve.persona_version_id=pv.id "
        "JOIN evidence_items ei ON ei.id=pve.evidence_id "
        "WHERE ps.study_run_id=? AND pve.evidence_id=? "
        "AND (pm.persona_type='custom' OR (pm.persona_type='real' "
        "AND ei.attributed_source_account_id=p.source_account_id)) "
        "ORDER BY pm.persona_version_id",
        (study_run_id, evidence_id),
    ).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="evidence_not_found")

    accounts = []
    custom_closed = False
    for row in rows:
        if row["persona_type"] == "custom":
            custom_closed = True
            continue
        context = load_identity_projection_context(
            con,
            persona_version_id=row["persona_version_id"],
            persona_type=row["persona_type"],
            source_platform=row["source_platform"],
            source_account_id=row["source_account_id"],
        )
        for account in context.get("accounts", []):
            if account not in accounts:
                accounts.append(account)
    if not accounts and not custom_closed:
        raise HTTPException(status_code=404, detail="evidence_not_found")
    return {"accounts": accounts} if accounts else {}


def _load_panel_artifact(con, run: dict, user_id: int):
    _require_panel_ready(con, run)
    snapshot = con.execute(
        "SELECT id,target_size,actual_size,config_version,frozen_at "
        "FROM study_panel_snapshots WHERE study_run_id=?",
        (run["id"],),
    ).fetchone()
    if snapshot is None or snapshot["config_version"] != run["config_version"]:
        _invalid_artifact("panel_not_found")
    rows = con.execute(
        "SELECT pm.panel_member_id,pm.persona_id,pm.persona_version_id,"
        "pm.persona_type,pm.source_origin,p.owner_user_id,p.availability_status,"
        "p.created_at,p.updated_at,p.source_platform,p.source_account_id,pv.version_no,"
        "pv.profile_json,m.private_tags_json,m.private_note,m.private_group,"
        "m.owner_user_id AS membership_owner,sp.evidence_depth,"
        "sp.cohort_eligibility,sp.dimension_values_json "
        "FROM study_panel_members pm "
        "JOIN persona_versions pv ON pv.id=pm.persona_version_id "
        "AND pv.persona_id=pm.persona_id "
        "JOIN personas p ON p.id=pm.persona_id "
        "LEFT JOIN persona_library_memberships m ON m.persona_id=pm.persona_id "
        "AND m.owner_user_id=? "
        "LEFT JOIN study_persona_profiles sp ON sp.study_run_id=? "
        "AND sp.persona_id=pm.persona_id "
        "AND sp.persona_version_id=pm.persona_version_id "
        "WHERE pm.panel_snapshot_id=? ORDER BY pm.panel_member_id",
        (user_id, run["id"], snapshot["id"]),
    ).fetchall()
    if len(rows) != snapshot["actual_size"]:
        _invalid_artifact("panel_not_found")
    artifacts = []
    for row in rows:
        if row["persona_type"] == "custom" and row["owner_user_id"] != user_id:
            _invalid_artifact("panel_not_found")
        profile = _json_object(row["profile_json"], "panel_not_found")
        membership = None
        if row["membership_owner"] is not None:
            tags = _string_array(row["private_tags_json"], "panel_not_found")
            membership = {
                "tags": tags,
                "note": row["private_note"],
                "group": row["private_group"],
            }
        artifacts.append((row, profile, membership))
    return snapshot, artifacts


def _load_frozen_responses(con, run: dict, user_id: int):
    _require_responses_ready(con, run)
    snapshot, _members = _load_panel_artifact(con, run, user_id)
    rows = con.execute(
        "SELECT pr.*,pv.profile_json,p.source_platform,p.source_account_id,p.owner_user_id "
        "FROM persona_responses pr "
        "JOIN persona_versions pv ON pv.id=pr.persona_version_id "
        "AND pv.persona_id=pr.persona_id "
        "JOIN personas p ON p.id=pr.persona_id "
        "WHERE pr.study_run_id=? ORDER BY pr.id",
        (run["id"],),
    ).fetchall()
    if len(rows) != snapshot["actual_size"] or any(
        row["response_status"] not in {"success", "technical_failure"}
        for row in rows
    ):
        _invalid_artifact("responses_not_found")
    successful = []
    for row in rows:
        if row["persona_type"] == "custom" and row["owner_user_id"] != user_id:
            _invalid_artifact("responses_not_found")
        _json_object(row["profile_json"], "responses_not_found")
        evidence_ids = _string_array(
            row["evidence_refs_json"], "responses_not_found"
        )
        _string_array(row["dynamic_viewpoint_tags_json"], "responses_not_found")
        if evidence_ids:
            placeholders = ",".join("?" for _ in evidence_ids)
            linked = con.execute(
                "SELECT count(DISTINCT evidence_id) FROM persona_version_evidence "
                f"WHERE persona_version_id=? AND evidence_id IN ({placeholders})",
                [row["persona_version_id"], *evidence_ids],
            ).fetchone()[0]
            if linked != len(evidence_ids):
                _invalid_artifact("responses_not_found")
        if row["persona_type"] == "custom" and evidence_ids:
            _invalid_artifact("responses_not_found")
        if row["response_status"] == "success":
            if (
                type(row["response_text"]) is not str
                or not row["response_text"].strip()
                or row["confidence"] not in {"low", "medium", "high"}
                or (
                    row["uncertainty"] is not None
                    and type(row["uncertainty"]) is not str
                )
            ):
                _invalid_artifact("responses_not_found")
            successful.append((row, evidence_ids))
    return snapshot, successful


def _existing_submission(
    repo: StudyRepository,
    user_id: int,
    draft_id: str,
    plan: dict,
    idempotency_key: str,
    execution_mode: str,
    required_persona_ids: list[str],
) -> dict | None:
    existing = repo.get_run_by_idempotency_for_user(user_id, idempotency_key)
    if existing is None:
        return None
    if execution_mode != "fixture":
        promoted = repo.get_promoted_v5_run_by_idempotency_for_user(
            user_id, idempotency_key
        )
        if promoted is None or promoted["id"] != existing["id"]:
            raise IdempotencyConflict(
                "non-fixture Run has no matching v5 promotion provenance"
            )
        existing = promoted
        confirmed_plan = dict(plan)
        confirmed_plan["required_persona_ids"] = required_persona_ids
        confirmed_plan_json = json.dumps(
            confirmed_plan,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        if (
            existing["draft_id"] != draft_id
            or existing["execution_mode"] != execution_mode
            or existing["plan_json"] != confirmed_plan_json
        ):
            raise IdempotencyConflict(
                "idempotency key refers to a different study submission"
            )
        result = dict(existing)
        result["_created"] = False
        return result
    return repo.confirm_draft(
        user_id,
        draft_id,
        plan,
        idempotency_key,
        execution_mode,
        _now(),
        required_persona_ids,
        None,
        existing.get("run_target_size"),
    )


def _existing_creation_intent(
    repo: StudyRepository,
    user_id: int,
    draft_id: str,
    plan: dict,
    idempotency_key: str,
    execution_mode: str,
    required_persona_ids: list[str],
) -> dict | None:
    intent = repo.get_study_creation_intent_for_submission(
        user_id, idempotency_key
    )
    if intent is None:
        return None
    frozen_plan = dict(plan)
    frozen_plan["required_persona_ids"] = required_persona_ids
    frozen_plan_json = json.dumps(
        frozen_plan,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    if (
        intent["user_id"] != user_id
        or intent["draft_id"] != draft_id
        or intent["idempotency_key"] != idempotency_key
        or intent["execution_mode"] != execution_mode
        or intent["plan_json"] != frozen_plan_json
    ):
        raise IdempotencyConflict(
            "idempotency key refers to a different study creation intent"
        )
    return intent


def _raise_creation_integrity_failure() -> None:
    raise HTTPException(
        status_code=503, detail="study_creation_integrity_failure"
    ) from None


def _confirmation_response(run: dict):
    status_code = 201 if run.pop("_created", False) else 200
    return JSONResponse(project_study_run(run), status_code=status_code)


def _public_research_question(run: dict) -> str | None:
    raw_plan = run.get("plan_json")
    if not isinstance(raw_plan, str):
        return None
    try:
        plan = json.loads(raw_plan)
    except json.JSONDecodeError:
        return None
    if not isinstance(plan, dict):
        return None
    for key in ("research_question", "question"):
        value = plan.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def project_study_run(run: dict) -> dict:
    """Return the complete public study shape and no orchestration internals."""
    return {
        "id": run["id"],
        "draft_id": run["draft_id"],
        "research_question": _public_research_question(run),
        "status": run["status"],
        "public_stage": PUBLIC_STAGE[run["status"]],
        "report_id": run.get("report_id"),
        "error_code": _terminal_error(run),
        "created_at": run["created_at"],
        "updated_at": run["updated_at"],
        "completed_at": run.get("completed_at"),
    }


@router.post("/preflight", status_code=201)
def preflight_study(
    body: models.PreflightIn,
    user=Depends(current_user),
):
    config = PipelineConfig.load_runtime()
    result = PreflightService(
        _repository(), config.config_version
    ).create(user["id"], body.query, body.output_locale, _now())
    return result.public_dict()


@router.post("/preflight/{draft_id}/source-decision")
def decide_preflight_source(
    draft_id: str,
    body: models.SourceDecisionIn,
    user=Depends(current_user),
):
    service = PreflightService(_repository())
    try:
        result = service.decide(
            user["id"], draft_id, body.decision, _now()
        )
    except DraftDecisionConflict:
        raise HTTPException(
            status_code=409, detail="source_decision_conflict"
        ) from None
    if result is None:
        raise HTTPException(status_code=404, detail="study_draft_not_found")
    return result.public_dict()


@router.post("/{draft_id}/confirm")
def confirm_study(
    draft_id: str,
    body: models.ConfirmStudyIn,
    user=Depends(current_user),
):
    repo = _repository()
    draft = repo.get_draft_for_user(user["id"], draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="study_draft_not_found")
    if draft.get("plan_json") is None:
        raise HTTPException(status_code=409, detail="study_plan_not_ready")
    try:
        plan = json.loads(draft["plan_json"])
    except (TypeError, json.JSONDecodeError):
        raise HTTPException(status_code=409, detail="study_plan_invalid") from None
    if not isinstance(plan, dict):
        raise HTTPException(status_code=409, detail="study_plan_invalid")
    frozen_config_version = plan.get("config_version")
    if not isinstance(frozen_config_version, str) or not frozen_config_version:
        raise HTTPException(status_code=409, detail="study_plan_invalid")

    try:
        existing = _existing_submission(
            repo,
            user["id"],
            draft_id,
            plan,
            body.idempotency_key,
            body.execution_mode,
            list(body.required_persona_ids),
        )
        if existing is not None:
            return _confirmation_response(existing)

        required_persona_ids = list(body.required_persona_ids)
        existing_intent = None
        if body.execution_mode != "fixture":
            existing_intent = _existing_creation_intent(
                repo,
                user["id"],
                draft_id,
                plan,
                body.idempotency_key,
                body.execution_mode,
                required_persona_ids,
            )

        config = None
        if existing_intent is None:
            config = PipelineConfig.load_runtime()
            if frozen_config_version != config.config_version:
                existing = _existing_submission(
                    repo,
                    user["id"],
                    draft_id,
                    plan,
                    body.idempotency_key,
                    body.execution_mode,
                    required_persona_ids,
                )
                if existing is not None:
                    return _confirmation_response(existing)
                raise HTTPException(status_code=409, detail="pipeline_config_stale")
            try:
                config.assert_mode_allowed(body.execution_mode)
            except ConfigNotCalibrated:
                existing = _existing_submission(
                    repo,
                    user["id"],
                    draft_id,
                    plan,
                    body.idempotency_key,
                    body.execution_mode,
                    required_persona_ids,
                )
                if existing is not None:
                    return _confirmation_response(existing)
                raise HTTPException(
                    status_code=409, detail="pipeline_config_not_calibrated"
                ) from None

        legacy_v3_integration = (
            body.execution_mode == "integration"
            and config is not None
            and int(config.schema_version) < 5
        )
        if body.execution_mode == "fixture" or legacy_v3_integration:
            if config is None:
                raise RuntimeError("legacy confirmation requires runtime config")
            now = _now()
            run = repo.confirm_draft(
                user["id"],
                draft_id,
                plan,
                body.idempotency_key,
                body.execution_mode,
                now,
                required_persona_ids,
                int(config.panel.target_size),
                int(config.valid_persona_limit),
                allow_legacy_integration=legacy_v3_integration,
            )
        else:
            try:
                authority = _open_creation_authority(_now_text(_now()))
                if existing_intent is None:
                    if config is None:
                        raise RuntimeError(
                            "new non-fixture confirmation requires runtime config"
                        )
                    snapshot = _creation_config_snapshot(config)
                    config_digest = hashlib.sha256(
                        json.dumps(
                            snapshot,
                            ensure_ascii=False,
                            sort_keys=True,
                            separators=(",", ":"),
                        ).encode("utf-8")
                    ).hexdigest()
                    registration_id = authority.resolve_preflight_registration(
                        db.DB_PATH, config_digest, _now_text(_now())
                    )
            except BudgetAuthorityIntegrityError:
                _raise_creation_integrity_failure()
            except BudgetAuthorityError:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "study_activation_unavailable"
                        if existing_intent is not None
                        else "study_preflight_unavailable"
                    ),
                ) from None

            if existing_intent is None:
                intent_now = _now()
                try:
                    intent_id = repo.prepare_study_creation_intent(
                        user_id=user["id"],
                        draft_id=draft_id,
                        plan=plan,
                        idempotency_key=body.idempotency_key,
                        execution_mode=body.execution_mode,
                        config_snapshot=snapshot,
                        preflight_registration_id=registration_id,
                        now=intent_now,
                        required_persona_ids=required_persona_ids,
                        required_persona_limit=int(config.panel.target_size),
                        run_target_size=int(config.valid_persona_limit),
                    )
                except BudgetAuthorityIntegrityError:
                    _raise_creation_integrity_failure()
            else:
                intent_id = str(existing_intent["creation_request_id"])
            outcome = repo.get_study_creation_intent_outcome(intent_id)
            if outcome is not None:
                detail = {
                    "rejected_active_run": "study_in_progress",
                    "configuration_expired": "study_configuration_expired",
                }.get(outcome["outcome"])
                if detail is None:
                    raise HTTPException(
                        status_code=409, detail="study_creation_state_conflict"
                    )
                raise HTTPException(status_code=409, detail=detail)
            try:
                receipt = None
                for activation_attempt in range(2):
                    try:
                        receipt = authority.activate_run(intent_id, _now_text(_now()))
                        break
                    except ActiveRunConflict:
                        recovered = False
                        if activation_attempt == 0:
                            try:
                                recovered = (
                                    authority.reconcile_terminal_active_run(
                                        _now_text(_now())
                                    )
                                    is not None
                                )
                            except BudgetAuthorityIntegrityError:
                                _raise_creation_integrity_failure()
                            except BudgetAuthorityError:
                                recovered = False
                        if recovered:
                            continue
                        rejected_at = _now()
                        repo.finalize_study_creation_intent(
                            intent_id,
                            "rejected_active_run",
                            "active_run_slot_occupied",
                            rejected_at,
                        )
                        raise HTTPException(
                            status_code=409, detail="study_in_progress"
                        ) from None
            except ActivationExpired:
                try:
                    authority.abort_expired_activation(
                        intent_id, _now_text(_now())
                    )
                except ActivationNotFound:
                    pass
                except BudgetAuthorityIntegrityError:
                    _raise_creation_integrity_failure()
                except BudgetAuthorityError:
                    raise HTTPException(
                        status_code=409, detail="study_activation_unavailable"
                    ) from None
                expired_at = _now()
                repo.finalize_study_creation_intent(
                    intent_id,
                    "configuration_expired",
                    "preflight_registration_expired",
                    expired_at,
                )
                raise HTTPException(
                    status_code=409, detail="study_configuration_expired"
                ) from None
            except BudgetAuthorityIntegrityError:
                _raise_creation_integrity_failure()
            except BudgetAuthorityError:
                raise HTTPException(
                    status_code=409, detail="study_activation_unavailable"
                ) from None
            if receipt is None:
                raise HTTPException(
                    status_code=409, detail="study_activation_unavailable"
                )
            try:
                promotion_now = _now()
                run = repo.promote_activated_study(
                    intent_id, receipt["activation_receipt_id"], promotion_now
                )
            except ActivationExpired:
                try:
                    authority.abort_expired_activation(
                        intent_id, _now_text(_now())
                    )
                except BudgetAuthorityIntegrityError:
                    _raise_creation_integrity_failure()
                except BudgetAuthorityError:
                    raise HTTPException(
                        status_code=409, detail="study_activation_unavailable"
                    ) from None
                expired_at = _now()
                repo.finalize_study_creation_intent(
                    intent_id,
                    "configuration_expired",
                    "activation_preflight_expired",
                    expired_at,
                )
                raise HTTPException(
                    status_code=409, detail="study_configuration_expired"
                ) from None
            except BudgetAuthorityIntegrityError:
                _raise_creation_integrity_failure()
            except BudgetAuthorityError:
                raise HTTPException(
                    status_code=409, detail="study_activation_unavailable"
                ) from None
    except IdempotencyConflict:
        raise HTTPException(status_code=409, detail="idempotency_key_conflict") from None
    except FrozenPlanMismatch:
        raise HTTPException(status_code=409, detail="study_plan_mismatch") from None
    except FrozenPlanError:
        raise HTTPException(status_code=409, detail="study_plan_invalid") from None
    except RequiredPersonaDuplicate:
        raise HTTPException(status_code=422, detail="required_persona_duplicate") from None
    except RequiredPersonaLimitExceeded:
        raise HTTPException(
            status_code=422, detail="required_persona_limit_exceeded"
        ) from None
    except RequiredPersonaUnavailable:
        raise HTTPException(
            status_code=422, detail="required_persona_unavailable"
        ) from None
    except InvalidTransition:
        raise HTTPException(status_code=409, detail="study_not_ready") from None
    except LookupError:
        raise HTTPException(status_code=404, detail="study_draft_not_found") from None

    return _confirmation_response(run)


@router.get("")
def list_studies(user=Depends(current_user)):
    runs = _repository().list_runs_for_user(user["id"])
    return {"studies": [project_study_run(run) for run in runs]}


@router.get("/{study_run_id}")
def study_detail(study_run_id: str, user=Depends(current_user)):
    run = _repository().get_run_for_user(user["id"], study_run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="study_not_found")
    return project_study_run(run)


@router.get("/{study_run_id}/progress")
def study_progress(study_run_id: str, user=Depends(current_user)):
    repo = _repository()
    run = repo.get_run_for_user(user["id"], study_run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="study_not_found")
    try:
        snapshot = repo.get_progress_snapshot(study_run_id)
    except ValueError:
        snapshot = None
    if snapshot is not None:
        return snapshot

    config = PipelineConfig.load_runtime()
    runtime_target = (
        int(config.valid_persona_limit)
        if config.config_version == run["config_version"]
        else None
    )
    return repo.refresh_progress_snapshot(
        study_run_id,
        _now(),
        runtime_target_size=runtime_target,
        runtime_config_version=config.config_version,
    )


@router.post("/{study_run_id}/cancel", status_code=202)
def cancel_study(study_run_id: str, user=Depends(current_user)):
    repo = _repository()
    run = repo.get_run_for_user(user["id"], study_run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="study_not_found")
    if run["status"] in TERMINAL_STATUSES:
        raise HTTPException(status_code=409, detail="study_already_terminal")
    cancelled = repo.request_cancel(user["id"], study_run_id, _now())
    if cancelled is None:
        raise HTTPException(status_code=409, detail="study_already_terminal")
    return project_study_run(cancelled)


@router.get("/{study_run_id}/panel")
def study_panel(
    study_run_id: str,
    request: Request,
    user=Depends(current_user),
):
    run = _owned_run(user["id"], study_run_id)
    locale, _ = resolve_locale(request, user)
    con = db.connect()
    try:
        snapshot, artifacts = _load_panel_artifact(con, run, user["id"])
        schema_row = con.execute(
            "SELECT dimensions_json FROM study_persona_dimension_schemas "
            "WHERE study_run_id=?",
            (run["id"],),
        ).fetchone()
        persona_dimension_schema = (
            _json_array(schema_row["dimensions_json"], "panel_not_found")
            if schema_row is not None
            else []
        )
        answered_count = con.execute(
            "SELECT COUNT(*) FROM persona_responses "
            "WHERE study_run_id=? AND panel_snapshot_id=? "
            "AND response_status='success'",
            (run["id"], snapshot["id"]),
        ).fetchone()[0]
        members = []
        for row, profile, membership in artifacts:
            projection_context = load_identity_projection_context(
                con,
                persona_version_id=row["persona_version_id"],
                persona_type=row["persona_type"],
                source_platform=row["source_platform"],
                source_account_id=row["source_account_id"],
            )
            persona = project_persona(
                {
                    "persona_id": row["persona_id"],
                    "persona_type": row["persona_type"],
                    "source_origin": row["source_origin"],
                    "source_account_id": row["source_account_id"],
                    "availability_status": row["availability_status"],
                    "latest_version_id": row["persona_version_id"],
                    "version_no": row["version_no"],
                    "profile": profile,
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                    "_projection_context": projection_context,
                },
                membership,
                locale,
            )
            study_profile = None
            if row["dimension_values_json"] is not None:
                dimension_values = _json_array(
                    row["dimension_values_json"], "panel_not_found"
                )
                for dimension in dimension_values:
                    if isinstance(dimension, dict) and dimension.get("value") is not None:
                        dimension["value"] = project_public_dimension_value(
                            dimension.get("value"), projection_context
                        )
                study_profile = {
                    "evidence_depth": row["evidence_depth"],
                    "cohort_eligibility": row["cohort_eligibility"],
                    "dimension_values": dimension_values,
                }
            elif persona_dimension_schema and row["persona_type"] == "custom":
                study_profile = {
                    "evidence_depth": "thin",
                    "cohort_eligibility": "unknown",
                    "dimension_values": [
                        {
                            "dimension_key": dimension.get("key"),
                            "value": None,
                            "status": "NA",
                            "confidence": "low",
                            "evidence_refs": [],
                        }
                        for dimension in persona_dimension_schema
                    ],
                }
            elif persona_dimension_schema:
                _invalid_artifact("panel_not_found")
            members.append(
                {
                    "panel_member_id": row["panel_member_id"],
                    "display_name": (
                        f"匿名受访者 {row['panel_member_id']}"
                        if locale == "zh-CN"
                        else f"Anonymous respondent {row['panel_member_id']}"
                    ),
                    "persona_type": persona.get("persona_type"),
                    "persona_type_label": persona.get("persona_type_label"),
                    "source_origin": persona.get("source_origin"),
                    "availability_status": row["availability_status"],
                    "profile": persona.get("profile", {}),
                    "study_profile": study_profile,
                    "membership": persona.get("membership"),
                }
            )
    finally:
        con.close()
    return {
        "panel_snapshot_id": snapshot["id"],
        "target_size": snapshot["target_size"],
        "actual_size": snapshot["actual_size"],
        "answered_count": answered_count,
        "config_version": snapshot["config_version"],
        "frozen_at": snapshot["frozen_at"],
        "persona_dimension_schema": persona_dimension_schema,
        "members": members,
    }


@router.post("/{study_run_id}/panel/{panel_member_id}/favorite")
def favorite_panel_member(
    study_run_id: str,
    panel_member_id: str,
    user=Depends(current_user),
):
    run = _owned_run(user["id"], study_run_id)
    con = db.connect()
    try:
        _snapshot, artifacts = _load_panel_artifact(con, run, user["id"])
        selected = next(
            (row for row, _profile, _membership in artifacts
             if row["panel_member_id"] == panel_member_id),
            None,
        )
        if (
            selected is None
            or selected["persona_type"] != "real"
            or selected["availability_status"] != "active"
        ):
            raise HTTPException(status_code=404, detail="panel_member_not_found")
        persona_id = selected["persona_id"]
    finally:
        con.close()
    try:
        _persona, created = PersonaService(db.DB_PATH).favorite_real(
            user["id"], persona_id, _now().isoformat()
        )
    except PersonaNotFound:
        raise HTTPException(status_code=404, detail="panel_member_not_found") from None
    return JSONResponse(
        {"panel_member_id": panel_member_id, "favorited": True},
        status_code=201 if created else 200,
    )


@router.get("/{study_run_id}/responses")
def study_responses(
    study_run_id: str,
    request: Request,
    cursor: str | None = None,
    limit: int | None = None,
    user=Depends(current_user),
):
    run = _owned_run(user["id"], study_run_id)
    page_size = int(
        PipelineConfig.load_runtime().presentation.response_page_size
    )
    effective_limit = page_size if limit is None else limit
    if effective_limit < 1 or effective_limit > page_size:
        raise HTTPException(status_code=422, detail="invalid_response_page_limit")
    locale, _ = resolve_locale(request, user)
    con = db.connect()
    try:
        snapshot, rows = _load_frozen_responses(con, run, user["id"])
        cursor_positions = {
            _response_cursor(study_run_id, snapshot["id"], row["id"]): index + 1
            for index, (row, _evidence_ids) in enumerate(rows)
        }
        if cursor is not None and cursor not in cursor_positions:
            raise HTTPException(status_code=422, detail="invalid_response_cursor")
        start = 0 if cursor is None else cursor_positions[cursor]
        visible_rows = rows[start : start + effective_limit]
        has_more = start + effective_limit < len(rows)
        responses = []
        for row, evidence_ids in visible_rows:
            raw = dict(row)
            projected = project_response(
                raw,
                locale,
                sensitive_context=_response_sensitive_context(
                    con, raw, evidence_ids
                ),
            )
            projected["finding_ids"] = _response_finding_ids(
                con, study_run_id, row["id"]
            )
            responses.append(projected)
    finally:
        con.close()
    return {
        "responses": responses,
        "next_cursor": (
            _response_cursor(study_run_id, snapshot["id"], visible_rows[-1][0]["id"])
            if has_more and visible_rows
            else None
        ),
        "has_more": has_more,
    }


@router.get("/{study_run_id}/report")
def study_report(
    study_run_id: str,
    locale: str = "en",
    user=Depends(current_user),
):
    from api import product

    return product.get_study_report_for_locale(study_run_id, user["id"], locale)


@router.get("/{study_run_id}/evidence/{evidence_id}")
def study_evidence(
    study_run_id: str,
    evidence_id: str,
    request: Request,
    user=Depends(current_user),
):
    run = _owned_run(user["id"], study_run_id)
    locale, _ = resolve_locale(request, user)
    con = db.connect()
    try:
        _load_panel_artifact(con, run, user["id"])
        projection_context = _evidence_projection_context(
            con, study_run_id, evidence_id
        )
        row = con.execute(
            "SELECT ei.id,ei.evidence_type,ei.text,ei.attributed_source_account_id,"
            "ss.source_type,ss.source_object_id,ss.author_source_account_id,"
            "ss.structured_json,ss.fetched_at,ss.internal_url,"
            "EXISTS(SELECT 1 FROM personas p WHERE p.source_platform='rednote' "
            "AND p.source_account_id=ei.attributed_source_account_id "
            "AND p.availability_status<>'active') AS source_unavailable "
            "FROM evidence_items ei "
            "JOIN source_snapshots ss ON ss.id=ei.source_snapshot_id "
            "WHERE ei.id=?",
            (evidence_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="evidence_not_found")
        structured = _json_object(row["structured_json"], "evidence_not_found")
        raw = {
            "evidence_id": row["id"],
            "content_type": row["source_type"] or row["evidence_type"],
            "text": row["text"],
            "published_at": structured.get("published_at"),
            "fetched_at": row["fetched_at"],
            "source_unavailable": bool(row["source_unavailable"]),
            "attributed_source_account_id": row[
                "attributed_source_account_id"
            ],
            "source_object_id": row["source_object_id"],
            "author_source_account_id": row["author_source_account_id"],
            "source_context": structured,
            "internal_url": row["internal_url"],
            "_projection_context": projection_context,
        }
        return project_evidence(raw, locale)
    finally:
        con.close()
