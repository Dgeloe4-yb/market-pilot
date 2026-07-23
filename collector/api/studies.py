"""Authenticated API for persistent realtime research studies."""

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from api import db, models
from api.deps import current_user
from research.config import ConfigNotCalibrated, PipelineConfig
from research.preflight import PreflightService
from research.repository import (
    DraftDecisionConflict,
    FrozenPlanError,
    FrozenPlanMismatch,
    IdempotencyConflict,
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
        "cancelled",
        "unknown",
    }
)


def _repository() -> StudyRepository:
    return StudyRepository(db.DB_PATH)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _terminal_error(run: dict) -> str | None:
    if run["status"] != "failed" or run.get("error_code") is None:
        return None
    error_code = run["error_code"]
    if error_code in _PUBLIC_ERROR_CODES:
        return error_code
    return "unknown"


def _existing_submission(
    repo: StudyRepository,
    user_id: int,
    draft_id: str,
    plan: dict,
    idempotency_key: str,
    execution_mode: str,
) -> dict | None:
    if repo.get_run_by_idempotency_for_user(user_id, idempotency_key) is None:
        return None
    return repo.confirm_draft(
        user_id,
        draft_id,
        plan,
        idempotency_key,
        execution_mode,
        _now(),
    )


def _confirmation_response(run: dict):
    status_code = 201 if run.pop("_created", False) else 200
    return JSONResponse(project_study_run(run), status_code=status_code)


def project_study_run(run: dict) -> dict:
    """Return the complete public study shape and no orchestration internals."""
    return {
        "id": run["id"],
        "draft_id": run["draft_id"],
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
    config = PipelineConfig.load()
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
        )
        if existing is not None:
            return _confirmation_response(existing)

        config = PipelineConfig.load()
        if frozen_config_version != config.config_version:
            existing = _existing_submission(
                repo,
                user["id"],
                draft_id,
                plan,
                body.idempotency_key,
                body.execution_mode,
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
            )
            if existing is not None:
                return _confirmation_response(existing)
            raise HTTPException(
                status_code=409, detail="pipeline_config_not_calibrated"
            ) from None

        run = repo.confirm_draft(
            user["id"],
            draft_id,
            plan,
            body.idempotency_key,
            body.execution_mode,
            _now(),
        )
    except IdempotencyConflict:
        raise HTTPException(status_code=409, detail="idempotency_key_conflict") from None
    except FrozenPlanMismatch:
        raise HTTPException(status_code=409, detail="study_plan_mismatch") from None
    except FrozenPlanError:
        raise HTTPException(status_code=409, detail="study_plan_invalid") from None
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
