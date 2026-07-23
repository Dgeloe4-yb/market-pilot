"""Authenticated personal Persona library API."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from api import db, models
from api.deps import current_user
from api.locale import resolve_locale
from research.personas import (
    PersonaConflict,
    PersonaNotFound,
    PersonaService,
    PersonaValidationError,
)
from research.projection import project_persona


router = APIRouter(prefix="/api/personas")


def _service() -> PersonaService:
    return PersonaService(db.DB_PATH)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )


def custom_persona_structurer(request: Request):
    """Optional local structurer; deterministic drafting is the default."""

    return getattr(request.app.state, "custom_persona_structurer", None)


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="persona_not_found")


def _validation_error() -> HTTPException:
    return HTTPException(status_code=422, detail="persona_validation_failed")


def _project(request: Request, user, persona):
    locale, _ = resolve_locale(request, user)
    return project_persona(persona, persona.get("membership"), locale)


@router.get("/library")
def persona_library(request: Request, user=Depends(current_user)):
    return {
        "personas": [
            _project(request, user, persona)
            for persona in _service().library(user["id"])
        ]
    }


@router.post("/custom/draft", status_code=201)
def draft_custom_persona(
    body: models.CustomPersonaDraftIn,
    user=Depends(current_user),
    structurer=Depends(custom_persona_structurer),
):
    try:
        return _service().structure_custom(
            user["id"],
            body.name,
            body.description,
            list(body.provided_facts),
            _now(),
            structurer=structurer,
        )
    except PersonaValidationError:
        raise _validation_error() from None


@router.post("/custom")
def confirm_custom_persona(
    body: models.CustomPersonaConfirmIn,
    request: Request,
    user=Depends(current_user),
):
    try:
        persona, created = _service().confirm_custom(
            user["id"], body.draft_id, _now()
        )
    except PersonaNotFound:
        raise _not_found() from None
    except PersonaConflict:
        raise HTTPException(status_code=409, detail="persona_draft_conflict") from None
    return JSONResponse(
        _project(request, user, persona), status_code=201 if created else 200
    )


@router.patch("/custom/{persona_id}")
def patch_custom_persona(
    persona_id: str,
    body: models.CustomPersonaPatchIn,
    request: Request,
    user=Depends(current_user),
):
    patch = body.profile.model_dump(exclude_none=True)
    try:
        persona = _service().update_custom(
            user["id"], persona_id, body.base_version_id, patch, _now()
        )
        return _project(request, user, persona)
    except PersonaNotFound:
        raise _not_found() from None
    except PersonaConflict:
        raise HTTPException(status_code=409, detail="persona_version_conflict") from None
    except PersonaValidationError:
        raise _validation_error() from None


@router.delete("/custom/{persona_id}", status_code=204)
def delete_custom_persona(persona_id: str, user=Depends(current_user)):
    try:
        _service().delete_custom(user["id"], persona_id, _now())
    except PersonaNotFound:
        raise _not_found() from None
    return Response(status_code=204)


@router.post("/{persona_id}/favorite")
def favorite_persona(
    persona_id: str, request: Request, user=Depends(current_user)
):
    try:
        persona, created = _service().favorite_real(user["id"], persona_id, _now())
    except PersonaNotFound:
        raise _not_found() from None
    return JSONResponse(
        _project(request, user, persona), status_code=201 if created else 200
    )


@router.patch("/{persona_id}/membership")
def patch_persona_membership(
    persona_id: str,
    body: models.PersonaMembershipIn,
    request: Request,
    user=Depends(current_user),
):
    try:
        persona = _service().update_membership(
            user["id"],
            persona_id,
            list(body.tags),
            body.note,
            body.group,
            _now(),
        )
        return _project(request, user, persona)
    except PersonaNotFound:
        raise _not_found() from None
    except PersonaValidationError:
        raise _validation_error() from None


@router.delete("/{persona_id}/favorite", status_code=204)
def unfavorite_persona(persona_id: str, user=Depends(current_user)):
    try:
        _service().remove_favorite(user["id"], persona_id)
    except PersonaNotFound:
        raise _not_found() from None
    return Response(status_code=204)


@router.patch("/{persona_id}")
def reject_real_persona_edit(persona_id: str, user=Depends(current_user)):
    del persona_id, user
    raise HTTPException(status_code=405, detail="real_persona_not_editable")
