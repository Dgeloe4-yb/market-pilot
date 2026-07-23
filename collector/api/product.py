# -*- coding: utf-8 -*-
"""产品接口：持久研究兼容入口与历史报告。"""
import json, threading
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from api import db, security as sec, models
from api import report_localization as localization
from api.studies import project_study_run
from api.deps import current_user
from research.repository import StudyRepository

router = APIRouter(prefix="/api")

def _effective_source_locale(row, report):
    if not row.get('source_hash') or not row.get('localization_schema'):
        return localization.detect_report_locale(report)
    value = row.get('source_locale')
    if value in ('en', 'zh-CN'):
        dominant = localization.detect_dominant_report_locale(report)
        if dominant in ('en', 'zh-CN') and dominant != value:
            return dominant
        return value
    return value if value in ('mixed', 'unknown') else localization.detect_report_locale(report)

def _report_source_hash(row, report):
    return row.get('source_hash') or localization.source_hash(report)

def get_report_for_locale(report_id, user_id, target_locale):
    if target_locale not in ('en', 'zh-CN'):
        raise HTTPException(status_code=400, detail='unsupported_locale')
    row = db.get_report(report_id, user_id)
    if not row:
        raise HTTPException(status_code=404, detail='report_not_found')
    report = json.loads(row['report_json'])
    source_locale = _effective_source_locale(row, report)
    digest = _report_source_hash(row, report)
    response = {key: value for key, value in row.items() if key != 'report_json'}
    response.update({'report': report, 'source_locale': source_locale,
                     'display_locale': source_locale,
                     'localization': {'status': 'original', 'version': None, 'error_code': None}})
    if source_locale == target_locale:
        return response
    cached = db.get_report_localization(report_id, target_locale, digest, localization.TRANSLATOR_VERSION)
    if not cached:
        older = db.get_latest_ready_report_localization(
            report_id, target_locale, digest, exclude_version=localization.TRANSLATOR_VERSION)
        if not older:
            response['localization'] = {'status': 'missing', 'version': localization.TRANSLATOR_VERSION, 'error_code': None}
            return response
        response['report'] = json.loads(older['content_json'])
        response['display_locale'] = target_locale
        response['localization'] = {'status': 'ready', 'version': older['translator_version'],
                                    'error_code': None, 'stale': True, 'current_status': 'missing'}
        return response
    response['localization'] = {'status': cached['status'], 'version': cached['translator_version'],
                                'error_code': cached['error_code']}
    if cached['status'] == 'ready' and cached['content_json']:
        response['report'] = json.loads(cached['content_json'])
        response['display_locale'] = target_locale
    elif cached['status'] in ('pending', 'failed'):
        older = db.get_latest_ready_report_localization(
            report_id, target_locale, digest, exclude_version=localization.TRANSLATOR_VERSION)
        if older:
            response['report'] = json.loads(older['content_json'])
            response['display_locale'] = target_locale
            response['localization'] = {'status': 'ready', 'version': older['translator_version'],
                                        'error_code': None, 'stale': True,
                                        'current_status': cached['status']}
    return response

def _start_localization(localization_id, report, target_locale):
    threading.Thread(target=localization.translate_and_store,
                     args=(localization_id, report, target_locale), daemon=True).start()

def request_report_localization(report_id, user_id, target_locale, start_fn=_start_localization):
    if target_locale not in ('en', 'zh-CN'):
        raise HTTPException(status_code=400, detail='unsupported_locale')
    row = db.get_report(report_id, user_id)
    if not row:
        raise HTTPException(status_code=404, detail='report_not_found')
    report = json.loads(row['report_json'])
    source_locale = _effective_source_locale(row, report)
    if source_locale == target_locale:
        return {'status': 'ready', 'display_locale': source_locale, 'version': None, 'error_code': None}
    digest = _report_source_hash(row, report)
    stale_before = (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5)).isoformat()
    current = db.get_report_localization(report_id, target_locale, digest, localization.TRANSLATOR_VERSION)
    claim = db.claim_report_localization(
        report_id, target_locale, digest, localization.TRANSLATOR_VERSION, sec.now_iso(),
        retry_failed=bool(current and current['status'] == 'failed'), stale_before=stale_before)
    if claim['claimed']:
        start_fn(claim['id'], report, target_locale)
    return {'status': claim['status'], 'display_locale': source_locale,
            'version': claim['translator_version'], 'error_code': claim['error_code']}

@router.get("/run")
def run(q: str, locale: str = 'en', user=Depends(current_user)):
    # ``locale`` remains accepted for backward compatibility. Display language
    # is resolved by the existing locale/report projection, not by this draft.
    _ = locale
    draft = StudyRepository(db.DB_PATH).create_draft(
        user["id"], q, datetime.now(timezone.utc)
    )
    return {
        "kind": "plan_required",
        "draft_id": draft["id"],
        "status": draft["status"],
    }

@router.get("/job")
def job(id: str, user=Depends(current_user)):
    run = StudyRepository(db.DB_PATH).get_run_for_user(user["id"], id)
    if run is None:
        return {"status": "unknown"}
    return project_study_run(run)

@router.get("/reports")
def reports(user=Depends(current_user)):
    return {"reports": db.list_reports(user["id"])}

@router.get("/reports/{report_id}")
def report_detail(report_id: int, locale: str = 'en', user=Depends(current_user)):
    return get_report_for_locale(report_id, user['id'], locale)

@router.post("/reports/{report_id}/localizations")
def create_report_localization(report_id: int, body: models.LocaleIn, user=Depends(current_user)):
    return request_report_localization(report_id, user['id'], body.locale)
