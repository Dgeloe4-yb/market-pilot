# -*- coding: utf-8 -*-
"""产品接口：持久研究兼容入口与历史报告。"""
import hmac, json, threading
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

def _versioned_m3_metadata(report_id, user_id):
    con = db.connect()
    try:
        hint = con.execute(
            "SELECT 1 FROM report_versions rv WHERE rv.report_id=? "
            "OR EXISTS(SELECT 1 FROM study_runs sr "
            "WHERE sr.id=rv.study_run_id AND sr.report_id=?) LIMIT 1",
            (report_id, report_id),
        ).fetchone()
        if hint is None:
            return None
        row = con.execute(
            "SELECT ur.id AS user_report_id,ur.user_id AS report_user_id,"
            "ur.report_json,ur.source_hash AS user_source_hash,"
            "ur.source_locale AS user_source_locale,rv.id,rv.report_id,"
            "rv.version_no,rv.study_run_id,rv.panel_snapshot_id,"
            "rv.source_locale,rv.content_json,rv.source_hash AS version_source_hash,"
            "sr.user_id AS run_user_id,sr.report_id AS run_report_id,"
            "ps.study_run_id AS panel_run_id "
            "FROM user_reports ur "
            "JOIN study_runs sr ON sr.report_id=ur.id "
            "JOIN report_versions rv ON rv.study_run_id=sr.id "
            "JOIN study_panel_snapshots ps ON ps.id=rv.panel_snapshot_id "
            "WHERE ur.id=? AND ur.user_id=? "
            "ORDER BY rv.version_no DESC LIMIT 1",
            (report_id, user_id),
        ).fetchone()
    finally:
        con.close()
    if row is None:
        raise HTTPException(status_code=404, detail='report_not_found')
    metadata = dict(row)
    try:
        report_json = json.loads(metadata['report_json'])
        version_json = json.loads(metadata['content_json'])
        projection_hash = localization.source_hash(report_json)
        internal_hash = localization.source_hash(version_json)
    except (json.JSONDecodeError, TypeError, ValueError):
        raise HTTPException(status_code=404, detail='report_not_found') from None
    if (
        metadata['user_report_id'] != report_id
        or metadata['report_id'] != report_id
        or metadata['report_user_id'] != user_id
        or metadata['run_user_id'] != user_id
        or metadata['run_report_id'] != report_id
        or metadata['panel_run_id'] != metadata['study_run_id']
        or type(metadata['version_no']) is not int
        or metadata['version_no'] < 1
        or metadata['source_locale'] not in ('en', 'zh-CN')
        or metadata['user_source_locale'] != metadata['source_locale']
        or type(metadata['user_source_hash']) is not str
        or type(metadata['version_source_hash']) is not str
        or not hmac.compare_digest(
            metadata['user_source_hash'], projection_hash
        )
        or not hmac.compare_digest(
            metadata['version_source_hash'], internal_hash
        )
    ):
        raise HTTPException(status_code=404, detail='report_not_found')
    return metadata

def _project_versioned_m3(row, report, metadata, locale):
    try:
        if json.loads(metadata['report_json']) != report:
            raise ValueError('version content mismatch')
        return _project_m3_payload(report, locale)
    except (json.JSONDecodeError, TypeError, ValueError):
        raise HTTPException(status_code=404, detail='report_not_found') from None

def _project_m3_payload(report, locale):
    try:
        return localization.project_stored_m3_report(report, locale)
    except (json.JSONDecodeError, TypeError, ValueError):
        raise HTTPException(status_code=404, detail='report_not_found') from None

def get_report_for_locale(report_id, user_id, target_locale):
    if target_locale not in ('en', 'zh-CN'):
        raise HTTPException(status_code=400, detail='unsupported_locale')
    row = db.get_report(report_id, user_id)
    if not row:
        raise HTTPException(status_code=404, detail='report_not_found')
    report = json.loads(row['report_json'])
    metadata = _versioned_m3_metadata(report_id, user_id)
    source_locale = (
        metadata['source_locale']
        if metadata is not None
        else _effective_source_locale(row, report)
    )
    digest = _report_source_hash(row, report)
    if metadata is not None:
        report = _project_versioned_m3(row, report, metadata, source_locale)
    response = {key: value for key, value in row.items() if key != 'report_json'}
    response.update({'report': report, 'source_locale': source_locale,
                     'display_locale': source_locale,
                     'localization': {'status': 'original', 'version': None, 'error_code': None}})
    if metadata is not None:
        response['study_run_id'] = metadata['study_run_id']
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
        if metadata is not None:
            response['report'] = _project_m3_payload(response['report'], target_locale)
        response['display_locale'] = target_locale
        response['localization'] = {'status': 'ready', 'version': localization.SCHEMA_VERSION,
                                    'error_code': None, 'stale': True, 'current_status': 'missing'}
        return response
    response['localization'] = {'status': cached['status'], 'version': localization.SCHEMA_VERSION,
                                'error_code': cached['error_code']}
    if cached['status'] == 'ready' and cached['content_json']:
        response['report'] = json.loads(cached['content_json'])
        if metadata is not None:
            response['report'] = _project_m3_payload(response['report'], target_locale)
        response['display_locale'] = target_locale
    elif cached['status'] in ('pending', 'failed'):
        older = db.get_latest_ready_report_localization(
            report_id, target_locale, digest, exclude_version=localization.TRANSLATOR_VERSION)
        if older:
            response['report'] = json.loads(older['content_json'])
            if metadata is not None:
                response['report'] = _project_m3_payload(response['report'], target_locale)
            response['display_locale'] = target_locale
            response['localization'] = {'status': 'ready', 'version': localization.SCHEMA_VERSION,
                                        'error_code': None, 'stale': True,
                                        'current_status': cached['status']}
    return response


def get_study_report_for_locale(study_run_id, user_id, target_locale):
    """Read one owned, versioned study report through the legacy locale cache."""
    run = StudyRepository(db.DB_PATH).get_run_for_user(user_id, study_run_id)
    if run is None:
        raise HTTPException(status_code=404, detail='study_not_found')
    if run['status'] != 'report_ready':
        raise HTTPException(status_code=409, detail='report_not_ready')
    report_id = run.get('report_id')
    if report_id is None:
        raise HTTPException(status_code=404, detail='report_not_found')
    con = db.connect()
    try:
        version = con.execute(
            "SELECT id,version_no,panel_snapshot_id FROM report_versions "
            "WHERE study_run_id=? AND report_id=?",
            (study_run_id, report_id),
        ).fetchone()
        panel = con.execute(
            "SELECT id,actual_size,config_version FROM study_panel_snapshots "
            "WHERE study_run_id=?",
            (study_run_id,),
        ).fetchone()
        member_count = con.execute(
            "SELECT count(*) FROM study_panel_members pm "
            "JOIN study_panel_snapshots ps ON ps.id=pm.panel_snapshot_id "
            "WHERE ps.study_run_id=?",
            (study_run_id,),
        ).fetchone()[0]
        foreign_custom = con.execute(
            "SELECT 1 FROM study_panel_members pm "
            "JOIN study_panel_snapshots ps ON ps.id=pm.panel_snapshot_id "
            "JOIN personas p ON p.id=pm.persona_id "
            "WHERE ps.study_run_id=? AND p.persona_type='custom' "
            "AND p.owner_user_id IS NOT ? LIMIT 1",
            (study_run_id, user_id),
        ).fetchone()
    finally:
        con.close()
    if (
        version is None
        or panel is None
        or version['panel_snapshot_id'] != panel['id']
        or panel['config_version'] != run['config_version']
        or member_count != panel['actual_size']
        or foreign_custom is not None
    ):
        raise HTTPException(status_code=404, detail='report_not_found')
    try:
        detail = get_report_for_locale(report_id, user_id, target_locale)
        projected_report = localization.project_stored_m3_report(
            detail['report'], detail['display_locale']
        )
    except (AttributeError, json.JSONDecodeError, TypeError, ValueError):
        raise HTTPException(status_code=404, detail='report_not_found') from None
    return {
        'study_run_id': study_run_id,
        'report_id': report_id,
        'report_version_id': version['id'],
        'version_no': version['version_no'],
        'panel_snapshot_id': version['panel_snapshot_id'],
        'source_locale': detail['source_locale'],
        'display_locale': detail['display_locale'],
        'localization': detail['localization'],
        'report': projected_report,
    }

def _start_localization(
    localization_id, report, target_locale, report_kind='legacy'
):
    threading.Thread(
        target=localization.translate_and_store,
        args=(localization_id, report, target_locale),
        kwargs={'report_kind': report_kind},
        daemon=True,
    ).start()

def request_report_localization(report_id, user_id, target_locale, start_fn=_start_localization):
    if target_locale not in ('en', 'zh-CN'):
        raise HTTPException(status_code=400, detail='unsupported_locale')
    row = db.get_report(report_id, user_id)
    if not row:
        raise HTTPException(status_code=404, detail='report_not_found')
    report = json.loads(row['report_json'])
    metadata = _versioned_m3_metadata(report_id, user_id)
    source_locale = (
        metadata['source_locale']
        if metadata is not None
        else _effective_source_locale(row, report)
    )
    digest = _report_source_hash(row, report)
    if metadata is not None:
        report = _project_versioned_m3(row, report, metadata, source_locale)
    if source_locale == target_locale:
        return {'status': 'ready', 'display_locale': source_locale, 'version': None, 'error_code': None}
    if metadata is not None:
        claim = db.enqueue_m3_report_localization(
            report_id,
            metadata['study_run_id'],
            metadata['id'],
            target_locale,
            digest,
            metadata['version_source_hash'],
            localization.TRANSLATOR_VERSION,
            sec.now_iso(),
        )
        return {
            'status': claim['status'],
            'display_locale': source_locale,
            'version': localization.SCHEMA_VERSION,
            'error_code': claim['error_code'],
        }
    stale_before = (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=5)).isoformat()
    current = db.get_report_localization(report_id, target_locale, digest, localization.TRANSLATOR_VERSION)
    claim = db.claim_report_localization(
        report_id, target_locale, digest, localization.TRANSLATOR_VERSION, sec.now_iso(),
        retry_failed=bool(current and current['status'] == 'failed'), stale_before=stale_before)
    if claim['claimed']:
        if start_fn is _start_localization:
            start_fn(
                claim['id'],
                report,
                target_locale,
                report_kind='m3' if metadata is not None else 'legacy',
            )
        else:
            start_fn(claim['id'], report, target_locale)
    return {'status': claim['status'], 'display_locale': source_locale,
            'version': localization.SCHEMA_VERSION, 'error_code': claim['error_code']}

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
