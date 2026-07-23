import json
import hashlib
import os
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta, timezone

import httpx

db_file = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
db_file.close()
os.environ['APP_DB'] = db_file.name

from api import db, security
from api import product
from fastapi import HTTPException
from api.report_localization import (
    SCHEMA_VERSION,
    TRANSLATOR_VERSION,
    apply_translations,
    build_localization_dto,
    detect_dominant_report_locale,
    detect_report_locale,
    localize_m3_with_model,
    source_hash,
    validate_localized_report,
    translate_and_store,
)
from research.config import PipelineConfig
from research.model_client import ModelClient, ModelResult
from research.repository import StudyRepository
from research.worker import ResearchWorker
from research.state import InvalidTransition


def sample_report():
    return {
        'query': 'What do buyers think?',
        'summary': 'Buyers value range.',
        'report': {
            '执行摘要': 'Buyers value range.',
            '关键发现': ['Range matters.', 'NA'],
            '维度深挖': [{'维度': 'Range', '解读': 'Evidence is limited.', '代表原话': ['Good range.']}],
            '分群解读': [{'群体': 'Owners', 'n': 17, '解读': 'Mostly positive.'}],
            '共识与争议': {'共识': 'Range is useful.', '争议': 'Price divides opinion.'},
            '机会与风险': {'机会': ['Clarify range.'], '风险': ['Do not overclaim.']},
            '建议': ['Validate with people.'],
            '局限': 'Evidence is limited.',
        },
        'dimensions': {'关注点': [{'name': 'Range', 'count': 17}], '倾向': {'正面': 12, '负面': 5}},
        'voices': [{
            'persona_id': 'P-01', 'avatar': '/p.png', 'label': 'Owner',
            'masked_nick': 'A●●', 'ip': '203.0.113.8', 'email': 'secret@example.test',
            'is_practitioner': False, '态度': 'Positive', '置信': 0.8,
            '表态': 'I value range.', '证据': 'Public discussion.', 'focus_points': ['Range'],
        }],
        'all_voices': [],
        'persona_cards': [{
            'persona_id': 'P-01', 'title': 'Practical owner', 'title_raw': 'Practical owner',
            'masked_nick': 'A●●', 'tags': ['Owner'], 'decision_stage': 'Compare',
            'occupation': 'Engineer', 'stance': 'Positive', 'grounding': 'Public posts',
            'avatar': '/p.png', 'match_level': 'direct', 'answered': True,
        }],
        'process': {
            'corpus': [{'text': 'Sanitized source', 'likes': 10, 'rule': 'relevant'}],
            'denoise': {'dropped': 2, 'kept': 269, 'rules': ['empty placeholder'],
                        'examples': [{'text': 'Low-signal source', 'reason': 'noise'}]},
            'matched': [{'ip': '198.51.100.1', 'nickname': 'raw-name', 'cookie': 'secret'}],
        },
        'aspects_uncovered': 'Pricing is underrepresented.',
        'practitioner_note': 'One practitioner is included.',
        'honesty': 'Evidence is limited.',
        'provenance': {'answered': 17, 'source_url': 'https://example.test/source'},
        'token': 'never-send',
    }


def sample_m3_report():
    return {
        'core_judgment': 'Buyers need proof before committing.',
        'findings': [],
        'viewpoint_stats': {'denominator': 0, 'groups': []},
        'recommended_actions': ['Show verifiable proof.'],
        'research_boundaries': ['This report uses simulated responses.'],
        'representative_simulated_responses': [],
    }


def seed_ready_m3_report(user_id):
    suffix = uuid.uuid4().hex[:12]
    run_id = f'run-loc-{suffix}'
    draft_id = f'draft-loc-{suffix}'
    panel_id = f'panel-loc-{suffix}'
    version_id = f'version-loc-{suffix}'
    report = sample_m3_report()
    report_json = json.dumps(
        report, ensure_ascii=False, sort_keys=True, separators=(',', ':')
    )
    report_id = db.save_report(user_id, 'q', report_json, 'en', security.now_iso())
    internal_json = json.dumps(
        {'validated_report': True}, sort_keys=True, separators=(',', ':')
    )
    con = db.connect()
    try:
        con.execute(
            "INSERT INTO study_drafts(id,user_id,status,query,plan_json,created_at,updated_at) "
            "VALUES(?,?,'confirmed','q','{}',?,?)",
            (draft_id, user_id, security.now_iso(), security.now_iso()),
        )
        con.execute(
            "INSERT INTO study_runs(id,user_id,draft_id,idempotency_key,status,current_step,"
            "plan_json,config_version,execution_mode,report_id,created_at,updated_at,completed_at) "
            "VALUES(?,?,?,?,'report_ready',NULL,'{}','v1','integration',?,?,?,?)",
            (
                run_id, user_id, draft_id, f'idempotency-{suffix}', report_id,
                security.now_iso(), security.now_iso(), security.now_iso(),
            ),
        )
        con.execute(
            "INSERT INTO study_panel_snapshots(id,study_run_id,target_size,actual_size,"
            "config_version,frozen_at) VALUES(?,?,200,0,'v1',?)",
            (panel_id, run_id, security.now_iso()),
        )
        con.execute(
            "INSERT INTO report_versions(id,report_id,version_no,study_run_id,"
            "panel_snapshot_id,source_locale,content_json,source_hash,created_at) "
            "VALUES(?,?,1,?,?,'en',?,?,?)",
            (
                version_id, report_id, run_id, panel_id, internal_json,
                hashlib.sha256(internal_json.encode('utf-8')).hexdigest(),
                security.now_iso(),
            ),
        )
        con.commit()
    finally:
        con.close()
    return {
        'run_id': run_id,
        'report_id': report_id,
        'report_version_id': version_id,
        'report': report,
    }


class LocalizationDtoTests(unittest.TestCase):
    def test_dto_contains_only_whitelisted_text_and_paths(self):
        dto = build_localization_dto(sample_report(), target_locale='zh-CN')
        serialized = json.dumps(dto, ensure_ascii=False).lower()
        self.assertEqual(dto['schema'], 'report-localization-v1')
        self.assertNotIn('masked_nick', serialized)
        self.assertNotIn('raw-name', serialized)
        self.assertNotIn('203.0.113.8', serialized)
        self.assertNotIn('secret@example.test', serialized)
        self.assertNotIn('never-send', serialized)
        self.assertNotIn('matched', serialized)
        self.assertTrue(any(item['path'] == ['summary'] for item in dto['items']))
        self.assertTrue(any(item['path'] == ['voices', 0, '表态'] for item in dto['items']))

    def test_apply_translations_preserves_structure_and_invariants(self):
        source = sample_report()
        dto = build_localization_dto(source, target_locale='zh-CN')
        translated = {item['id']: f"译文：{item['text']}" for item in dto['items']}
        localized = apply_translations(source, dto, translated)
        validate_localized_report(source, localized, dto)
        self.assertEqual(localized['provenance'], source['provenance'])
        self.assertEqual(localized['voices'][0]['persona_id'], 'P-01')
        self.assertEqual(localized['dimensions']['关注点'][0]['count'], 17)

    def test_apply_translations_rejects_unchanged_wrong_target_language(self):
        source = sample_report()
        dto = build_localization_dto(source, target_locale='zh-CN')
        with self.assertRaisesRegex(ValueError, 'target locale'):
            apply_translations(
                source,
                dto,
                {item['id']: item['text'] for item in dto['items']},
            )

    def test_apply_translations_rejects_one_untranslated_leaf(self):
        source = sample_m3_report()
        dto = build_localization_dto(
            source, target_locale='zh-CN', report_kind='m3'
        )
        translations = {
            item['id']: f"中文 {item['text']}" for item in dto['items']
        }
        translations[dto['items'][0]['id']] = dto['items'][0]['text']
        with self.assertRaisesRegex(ValueError, 'target locale'):
            apply_translations(source, dto, translations)

    def test_apply_translations_preserves_pure_number_and_na_without_language_signal(self):
        source = {'summary': '2691', 'honesty': 'NA'}
        dto = build_localization_dto(source, target_locale='zh-CN')
        localized = apply_translations(
            source,
            dto,
            {item['id']: item['text'] for item in dto['items']},
        )
        self.assertEqual(localized, source)

    def test_apply_translations_does_not_treat_na_substrings_as_markers(self):
        source = {'summary': 'National names natural FSD 2691'}
        dto = build_localization_dto(source, target_locale='zh-CN')

        localized = apply_translations(
            source,
            dto,
            {dto['items'][0]['id']: '全国名称自然 FSD 2691'},
        )

        self.assertEqual(localized['summary'], '全国名称自然 FSD 2691')

    def test_apply_translations_preserves_independent_na_tokens_case_insensitively(self):
        source = {'summary': 'Status NA, (na) and （Na）'}
        dto = build_localization_dto(source, target_locale='zh-CN')

        localized = apply_translations(
            source,
            dto,
            {dto['items'][0]['id']: '状态 NA，（na）以及（Na）'},
        )

        self.assertEqual(localized['summary'], '状态 NA，（na）以及（Na）')

    def test_apply_translations_rejects_deleted_or_added_independent_na_token(self):
        cases = (
            ('Status NA', '状态正常'),
            ('names overview', '名称概览 NA'),
        )
        for source_text, translated_text in cases:
            with self.subTest(source_text=source_text):
                source = {'summary': source_text}
                dto = build_localization_dto(source, target_locale='zh-CN')
                with self.assertRaisesRegex(ValueError, 'NA markers'):
                    apply_translations(
                        source,
                        dto,
                        {dto['items'][0]['id']: translated_text},
                    )

    def test_validator_rejects_changed_number_or_identifier(self):
        source = sample_report()
        dto = build_localization_dto(source, target_locale='zh-CN')
        translations = {
            item['id']: f"translated Chinese text {item['text']} 中文"
            for item in dto['items']
        }
        localized = apply_translations(source, dto, translations)
        localized['dimensions']['关注点'][0]['count'] = 18
        with self.assertRaisesRegex(ValueError, 'non-translatable'):
            validate_localized_report(source, localized, dto)
        localized = apply_translations(source, dto, translations)
        localized['voices'][0]['persona_id'] = 'P-02'
        with self.assertRaisesRegex(ValueError, 'non-translatable'):
            validate_localized_report(source, localized, dto)

    def test_mixed_language_is_detected_per_leaf(self):
        report = sample_report()
        report['summary'] = '用户重视续航。'
        self.assertEqual(detect_report_locale(report), 'mixed')

    def test_dominant_locale_treats_chinese_with_product_terms_as_chinese(self):
        report = {
            'summary': '小红书用户谨慎看待 FSD。',
            'report': {
                '执行摘要': '用户更关注实际路况与价格。',
                '关键发现': ['多数受访者保持观望。'],
            },
        }
        self.assertEqual(detect_dominant_report_locale(report), 'zh-CN')

    def test_effective_source_locale_corrects_mislabeled_historical_snapshot(self):
        row = {
            'source_hash': source_hash(sample_report()),
            'localization_schema': 'report-localization-v1',
            'source_locale': 'zh-CN',
        }
        self.assertEqual(product._effective_source_locale(row, sample_report()), 'en')


class LocalizationCacheTests(unittest.TestCase):
    def setUp(self):
        db.init_db()
        self.user_id = db.create_user(f'loc-{id(self)}@example.test', 'hash', security.now_iso())
        self.report_id = db.save_report(self.user_id, 'q', json.dumps(sample_report()), 'en', security.now_iso())

    def test_atomic_claim_is_single_flight_and_failed_can_retry(self):
        digest = source_hash(sample_report())
        first = db.claim_report_localization(self.report_id, 'zh-CN', digest, TRANSLATOR_VERSION, security.now_iso())
        second = db.claim_report_localization(self.report_id, 'zh-CN', digest, TRANSLATOR_VERSION, security.now_iso())
        self.assertTrue(first['claimed'])
        self.assertFalse(second['claimed'])
        db.fail_report_localization(first['id'], 'translator_unavailable', security.now_iso())
        retry = db.claim_report_localization(self.report_id, 'zh-CN', digest, TRANSLATOR_VERSION, security.now_iso(), retry_failed=True)
        self.assertTrue(retry['claimed'])
        self.assertEqual(retry['attempt_count'], 2)

    def test_stale_pending_can_be_reclaimed(self):
        digest = source_hash(sample_report())
        first = db.claim_report_localization(self.report_id, 'zh-CN', digest, TRANSLATOR_VERSION, '2020-01-01T00:00:00')
        reclaimed = db.claim_report_localization(
            self.report_id, 'zh-CN', digest, TRANSLATOR_VERSION, '2020-01-01T00:10:00',
            stale_before='2020-01-01T00:05:00')
        self.assertTrue(first['claimed'])
        self.assertTrue(reclaimed['claimed'])
        self.assertEqual(reclaimed['attempt_count'], 2)

    def test_translate_and_store_sends_only_dto_and_caches_valid_result(self):
        report = sample_report()
        digest = source_hash(report)
        claim = db.claim_report_localization(self.report_id, 'zh-CN', digest, TRANSLATOR_VERSION, security.now_iso())
        captured = {}

        def translator(dto):
            captured['dto'] = dto
            return {item['id']: f"中文 {item['text']}" for item in dto['items']}

        translate_and_store(claim['id'], report, 'zh-CN', translator)
        cached = db.get_report_localization(self.report_id, 'zh-CN', digest, TRANSLATOR_VERSION)
        self.assertEqual(cached['status'], 'ready')
        self.assertEqual(json.loads(cached['content_json'])['summary'], '中文 Buyers value range.')
        payload = json.dumps(captured['dto'], ensure_ascii=False).lower()
        self.assertNotIn('report_json', payload)
        self.assertNotIn('matched', payload)
        self.assertNotIn('secret@example.test', payload)

    def test_translate_and_store_records_structured_failure(self):
        report = sample_report()
        digest = source_hash(report)
        claim = db.claim_report_localization(self.report_id, 'zh-CN', digest, TRANSLATOR_VERSION, security.now_iso())

        def broken(_dto):
            raise RuntimeError('provider leaked internal message')

        translate_and_store(claim['id'], report, 'zh-CN', broken)
        cached = db.get_report_localization(self.report_id, 'zh-CN', digest, TRANSLATOR_VERSION)
        self.assertEqual(cached['status'], 'failed')
        self.assertEqual(cached['error_code'], 'translator_failed')
        self.assertNotIn('provider', cached['error_code'])

    def test_report_read_returns_cached_target_without_research(self):
        report = sample_report()
        row = db.get_report(self.report_id, self.user_id)
        claim = db.claim_report_localization(self.report_id, 'zh-CN', row['source_hash'], TRANSLATOR_VERSION, security.now_iso())
        translated = dict(report)
        translated['summary'] = '用户重视续航。'
        db.complete_report_localization(claim['id'], json.dumps(translated, ensure_ascii=False), security.now_iso())
        detail = product.get_report_for_locale(self.report_id, self.user_id, 'zh-CN')
        self.assertEqual(detail['report']['summary'], '用户重视续航。')
        self.assertEqual(detail['localization']['status'], 'ready')
        self.assertEqual(detail['display_locale'], 'zh-CN')

    def test_old_ready_version_remains_readable_while_current_version_failed(self):
        report = sample_report()
        row = db.get_report(self.report_id, self.user_id)
        old = db.claim_report_localization(self.report_id, 'zh-CN', row['source_hash'], 'translator-old', security.now_iso())
        translated = dict(report)
        translated['summary'] = '旧版中文可读。'
        db.complete_report_localization(old['id'], json.dumps(translated, ensure_ascii=False), security.now_iso())
        current = db.claim_report_localization(self.report_id, 'zh-CN', row['source_hash'], TRANSLATOR_VERSION, security.now_iso())
        db.fail_report_localization(current['id'], 'translator_failed', security.now_iso())
        detail = product.get_report_for_locale(self.report_id, self.user_id, 'zh-CN')
        self.assertEqual(detail['report']['summary'], '旧版中文可读。')
        self.assertEqual(detail['localization']['status'], 'ready')
        self.assertEqual(detail['localization']['version'], SCHEMA_VERSION)
        self.assertNotIn('translator', detail['localization']['version'])
        self.assertTrue(detail['localization']['stale'])

    def test_localization_request_is_single_flight_and_checks_ownership(self):
        starts = []
        first = product.request_report_localization(
            self.report_id, self.user_id, 'zh-CN',
            start_fn=lambda localization_id, report, target: starts.append(localization_id),
        )
        second = product.request_report_localization(
            self.report_id, self.user_id, 'zh-CN',
            start_fn=lambda localization_id, report, target: starts.append(localization_id),
        )
        self.assertEqual(first['status'], 'pending')
        self.assertEqual(second['status'], 'pending')
        self.assertEqual(len(starts), 1)
        with self.assertRaises(HTTPException) as caught:
            product.request_report_localization(self.report_id, self.user_id + 999, 'zh-CN', start_fn=lambda *_: None)
        self.assertEqual(caught.exception.status_code, 404)

    def test_m3_localization_request_enqueues_durable_worker_job_without_thread(self):
        seeded = seed_ready_m3_report(self.user_id)
        starts = []
        result = product.request_report_localization(
            seeded['report_id'],
            self.user_id,
            'zh-CN',
            start_fn=lambda *_: starts.append(True),
        )
        self.assertEqual(result['status'], 'pending')
        self.assertEqual(result['version'], SCHEMA_VERSION)
        self.assertEqual(starts, [])
        con = db.connect()
        try:
            row = con.execute(
                "SELECT rl.status,rl.attempt_count,j.study_run_id,"
                "j.report_version_id,j.version_source_hash,j.job_key "
                "FROM report_localizations rl JOIN report_localization_jobs j "
                "ON j.localization_id=rl.id WHERE rl.report_id=?",
                (seeded['report_id'],),
            ).fetchone()
        finally:
            con.close()
        self.assertIsNotNone(row)
        self.assertEqual(row['status'], 'pending')
        self.assertEqual(row['attempt_count'], 0)
        self.assertEqual(row['study_run_id'], seeded['run_id'])
        self.assertEqual(row['report_version_id'], seeded['report_version_id'])
        self.assertEqual(
            row['job_key'],
            f"{seeded['run_id']}:report_localization:"
            f"{seeded['report_version_id']}:zh-CN:{TRANSLATOR_VERSION}",
        )
        self.assertEqual(len(row['version_source_hash']), 64)

    def test_m3_localization_claim_is_lease_backed_and_stale_work_recovers(self):
        seeded = seed_ready_m3_report(self.user_id)
        product.request_report_localization(
            seeded['report_id'], self.user_id, 'zh-CN'
        )
        first_repo = StudyRepository(db.DB_PATH)
        second_repo = StudyRepository(db.DB_PATH)
        now = datetime(2026, 7, 23, tzinfo=timezone.utc)
        first = first_repo.claim_next_localization('worker-a', now, 10)
        self.assertEqual(first['study_run_id'], seeded['run_id'])
        self.assertEqual(first['status'], 'pending')
        self.assertEqual(first['attempt_count'], 1)
        with self.assertRaises(InvalidTransition):
            first_repo.reserve_provider_attempt(
                seeded['run_id'],
                'forbidden-localization-call',
                'report_localization',
                'tikhub',
                'fetch_post',
                'a' * 64,
                1,
                now,
            )
        self.assertIsNone(
            second_repo.claim_next_localization(
                'worker-b', now + timedelta(seconds=5), 10
            )
        )
        recovered = second_repo.claim_next_localization(
            'worker-b', now + timedelta(seconds=11), 10
        )
        self.assertEqual(recovered['localization_id'], first['localization_id'])
        self.assertEqual(recovered['attempt_count'], 2)

    def test_m3_localization_worker_uses_model_client_ledger_and_replays_once(self):
        con = db.connect()
        try:
            con.execute("DELETE FROM report_localization_jobs")
            con.execute("DELETE FROM report_localizations")
            con.commit()
        finally:
            con.close()
        seeded = seed_ready_m3_report(self.user_id)
        product.request_report_localization(
            seeded['report_id'], self.user_id, 'zh-CN'
        )
        calls = []

        def transport(request):
            calls.append(request)
            body = json.loads(request.content)
            dto = json.loads(body['messages'][1]['content'])
            translations = {
                item['id']: f"中文 {item['text']}" for item in dto['items']
            }
            return httpx.Response(
                200,
                json={
                    'choices': [
                        {'message': {'content': json.dumps(
                            {'translations': translations}, ensure_ascii=False
                        )}}
                    ],
                    'usage': {'prompt_tokens': 12, 'completion_tokens': 7},
                },
            )

        config = PipelineConfig.load()
        clock = type('Clock', (), {
            'now': staticmethod(
                lambda: datetime(2026, 7, 23, 1, tzinfo=timezone.utc)
            )
        })()
        repo = StudyRepository(db.DB_PATH)

        def client_factory(run_id, stage):
            return ModelClient(
                repository=repo,
                config=config,
                study_run_id=run_id,
                stage=stage,
                http_client=httpx.Client(transport=httpx.MockTransport(transport)),
                api_key='fixture-key',
                now=clock.now,
            )

        worker = ResearchWorker(
            repo,
            config,
            {},
            'localization-worker',
            clock,
            localization_model_client_factory=client_factory,
        )
        self.assertEqual(worker.run_once(), 'completed')
        self.assertEqual(worker.run_once(), 'idle')
        self.assertEqual(len(calls), 1)
        con = db.connect()
        try:
            localization_row = con.execute(
                "SELECT status,content_json,error_code FROM report_localizations "
                "WHERE report_id=?",
                (seeded['report_id'],),
            ).fetchone()
            call_row = con.execute(
                "SELECT study_run_id,idempotency_key,stage,operation,status "
                "FROM provider_calls WHERE study_run_id=? "
                "AND stage='report_localization'",
                (seeded['run_id'],),
            ).fetchone()
            usage_row = con.execute(
                "SELECT final_status,input_tokens,output_tokens FROM usage_ledger "
                "WHERE study_run_id=? AND stage='report_localization'",
                (seeded['run_id'],),
            ).fetchone()
            run_status = con.execute(
                "SELECT status FROM study_runs WHERE id=?",
                (seeded['run_id'],),
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(localization_row['status'], 'ready')
        self.assertIsNotNone(localization_row['content_json'])
        self.assertIsNone(localization_row['error_code'])
        self.assertEqual(call_row['study_run_id'], seeded['run_id'])
        self.assertEqual(call_row['stage'], 'report_localization')
        self.assertEqual(call_row['operation'], 'localize_report')
        self.assertEqual(call_row['status'], 'succeeded')
        self.assertEqual(usage_row['final_status'], 'succeeded')
        self.assertEqual(usage_row['input_tokens'], 12)
        self.assertEqual(usage_row['output_tokens'], 7)
        self.assertEqual(run_status, 'report_ready')

    def test_m3_localization_tampered_sources_fail_before_model_reservation(self):
        for table, column, value, identity_column, identity_key in (
            ('user_reports', 'report_json', '{"tampered":true}', 'id', 'report_id'),
            ('report_versions', 'content_json', '{"tampered":true}', 'id', 'report_version_id'),
            ('user_reports', 'source_hash', 'f' * 64, 'id', 'report_id'),
            ('report_versions', 'source_hash', 'e' * 64, 'id', 'report_version_id'),
            ('user_reports', 'source_locale', 'zh-CN', 'id', 'report_id'),
            ('study_runs', 'report_id', None, 'id', 'run_id'),
            (
                'report_localization_jobs', 'job_key', 'drifted-job-key',
                'study_run_id', 'run_id',
            ),
        ):
            with self.subTest(table=table, column=column):
                con = db.connect()
                try:
                    con.execute("DELETE FROM report_localization_jobs")
                    con.execute("DELETE FROM report_localizations")
                    con.commit()
                finally:
                    con.close()
                seeded = seed_ready_m3_report(self.user_id)
                product.request_report_localization(
                    seeded['report_id'], self.user_id, 'zh-CN'
                )
                identity = seeded[identity_key]
                con = db.connect()
                try:
                    con.execute(
                        f"UPDATE {table} SET {column}=? WHERE {identity_column}=?",
                        (value, identity),
                    )
                    con.commit()
                finally:
                    con.close()
                model_calls = []
                config = PipelineConfig.load()
                clock = type('Clock', (), {
                    'now': staticmethod(
                        lambda: datetime(2026, 7, 23, 2, tzinfo=timezone.utc)
                    )
                })()
                worker = ResearchWorker(
                    StudyRepository(db.DB_PATH),
                    config,
                    {},
                    f'tamper-worker-{table}',
                    clock,
                    localization_model_client_factory=lambda *_: model_calls.append(True),
                )
                self.assertEqual(worker.run_once(), 'failed')
                self.assertEqual(model_calls, [])
                con = db.connect()
                try:
                    row = con.execute(
                        "SELECT status,error_code FROM report_localizations "
                        "WHERE report_id=? AND target_locale='zh-CN'",
                        (seeded['report_id'],),
                    ).fetchone()
                    provider_count = con.execute(
                        "SELECT count(*) FROM provider_calls WHERE study_run_id=? "
                        "AND stage='report_localization'",
                        (seeded['run_id'],),
                    ).fetchone()[0]
                finally:
                    con.close()
                self.assertEqual(tuple(row), ('failed', 'source_integrity_failed'))
                self.assertEqual(provider_count, 0)

    def test_m3_localization_claim_epoch_revalidates_before_reservation(self):
        other_user_id = db.create_user(
            f'loc-attacker-{uuid.uuid4().hex}@example.test',
            'hash',
            security.now_iso(),
        )
        mutations = (
            ('user_reports', 'user_id', other_user_id, 'id', 'report_id'),
            (
                'report_localization_jobs', 'job_key', 'drifted-job-key',
                'study_run_id', 'run_id',
            ),
            (
                'report_localizations', 'target_locale', 'en',
                'report_id', 'report_id',
            ),
            (
                'report_localizations', 'translator_version', 'drifted-version',
                'report_id', 'report_id',
            ),
            ('user_reports', 'report_json', '{"tampered":true}', 'id', 'report_id'),
            ('user_reports', 'source_hash', 'd' * 64, 'id', 'report_id'),
        )
        for table, column, value, identity_column, identity_key in mutations:
            with self.subTest(table=table, column=column):
                con = db.connect()
                try:
                    con.execute("DELETE FROM report_localization_jobs")
                    con.execute("DELETE FROM report_localizations")
                    con.commit()
                finally:
                    con.close()
                seeded = seed_ready_m3_report(self.user_id)
                product.request_report_localization(
                    seeded['report_id'], self.user_id, 'zh-CN'
                )
                now = datetime(2026, 7, 23, 3, tzinfo=timezone.utc)
                repo = StudyRepository(db.DB_PATH)
                job = repo.claim_next_localization('claim-epoch-worker', now, 10)
                con = db.connect()
                try:
                    con.execute(
                        f"UPDATE {table} SET {column}=? WHERE {identity_column}=?",
                        (value, seeded[identity_key]),
                    )
                    con.commit()
                finally:
                    con.close()
                http_calls = []

                def transport(_request):
                    http_calls.append(True)
                    return httpx.Response(500)

                model = ModelClient(
                    repository=repo,
                    config=PipelineConfig.load(),
                    study_run_id=seeded['run_id'],
                    stage='report_localization',
                    http_client=httpx.Client(
                        transport=httpx.MockTransport(transport)
                    ),
                    api_key='fixture-key',
                    now=lambda: now,
                )
                try:
                    localize_m3_with_model(
                        job['report'],
                        job['target_locale'],
                        model,
                        job['job_key'],
                        PipelineConfig.load().model.report_max_tokens,
                    )
                except Exception:
                    pass
                self.assertEqual(http_calls, [])
                con = db.connect()
                try:
                    localization = con.execute(
                        "SELECT status,error_code FROM report_localizations "
                        "WHERE report_id=?",
                        (seeded['report_id'],),
                    ).fetchone()
                    provider_count = con.execute(
                        "SELECT count(*) FROM provider_calls WHERE study_run_id=? "
                        "AND stage='report_localization'",
                        (seeded['run_id'],),
                    ).fetchone()[0]
                    usage_count = con.execute(
                        "SELECT count(*) FROM usage_ledger WHERE study_run_id=? "
                        "AND stage='report_localization'",
                        (seeded['run_id'],),
                    ).fetchone()[0]
                finally:
                    con.close()
                self.assertEqual(
                    tuple(localization), ('failed', 'source_integrity_failed')
                )
                self.assertEqual(provider_count, 0)
                self.assertEqual(usage_count, 0)

    def test_m3_localization_worker_rejects_partially_untranslated_result(self):
        con = db.connect()
        try:
            con.execute("DELETE FROM report_localization_jobs")
            con.execute("DELETE FROM report_localizations")
            con.commit()
        finally:
            con.close()
        seeded = seed_ready_m3_report(self.user_id)
        product.request_report_localization(
            seeded['report_id'], self.user_id, 'zh-CN'
        )
        http_calls = []

        def transport(request):
            http_calls.append(True)
            body = json.loads(request.content)
            dto = json.loads(body['messages'][1]['content'])
            translations = {
                item['id']: f"中文 {item['text']}" for item in dto['items']
            }
            translations[dto['items'][0]['id']] = dto['items'][0]['text']
            return httpx.Response(
                200,
                json={
                    'choices': [{'message': {'content': json.dumps(
                        {'translations': translations}, ensure_ascii=False
                    )}}],
                    'usage': {'prompt_tokens': 9, 'completion_tokens': 5},
                },
            )

        now = datetime(2026, 7, 23, 4, tzinfo=timezone.utc)
        config = PipelineConfig.load()
        repo = StudyRepository(db.DB_PATH)
        worker = ResearchWorker(
            repo,
            config,
            {},
            'partial-translation-worker',
            type('Clock', (), {'now': staticmethod(lambda: now)})(),
            localization_model_client_factory=lambda run_id, stage: ModelClient(
                repository=repo,
                config=config,
                study_run_id=run_id,
                stage=stage,
                http_client=httpx.Client(
                    transport=httpx.MockTransport(transport)
                ),
                api_key='fixture-key',
                now=lambda: now,
            ),
        )
        self.assertEqual(worker.run_once(), 'failed')
        self.assertEqual(len(http_calls), 1)
        con = db.connect()
        try:
            row = con.execute(
                "SELECT status,content_json,error_code FROM report_localizations "
                "WHERE report_id=?",
                (seeded['report_id'],),
            ).fetchone()
        finally:
            con.close()
        self.assertEqual(tuple(row), ('failed', None, 'validation_failed'))

    def test_m3_localization_crash_after_provider_success_replays_without_http(self):
        con = db.connect()
        try:
            con.execute("DELETE FROM report_localization_jobs")
            con.execute("DELETE FROM report_localizations")
            con.commit()
        finally:
            con.close()
        seeded = seed_ready_m3_report(self.user_id)
        product.request_report_localization(
            seeded['report_id'], self.user_id, 'zh-CN'
        )
        config = PipelineConfig.load()
        first_now = datetime(2026, 7, 23, 5, tzinfo=timezone.utc)
        first_repo = StudyRepository(db.DB_PATH)
        first_job = first_repo.claim_next_localization(
            'crashing-worker', first_now, 10
        )
        first_http = []

        def first_transport(request):
            first_http.append(True)
            body = json.loads(request.content)
            dto = json.loads(body['messages'][1]['content'])
            translations = {
                item['id']: f"中文 {item['text']}" for item in dto['items']
            }
            return httpx.Response(
                200,
                json={
                    'choices': [{'message': {'content': json.dumps(
                        {'translations': translations}, ensure_ascii=False
                    )}}],
                    'usage': {'prompt_tokens': 13, 'completion_tokens': 8},
                },
            )

        first_model = ModelClient(
            repository=first_repo,
            config=config,
            study_run_id=seeded['run_id'],
            stage='report_localization',
            http_client=httpx.Client(
                transport=httpx.MockTransport(first_transport)
            ),
            api_key='fixture-key',
            now=lambda: first_now,
        )
        localized = localize_m3_with_model(
            first_job['report'],
            first_job['target_locale'],
            first_model,
            first_job['job_key'],
            config.model.report_max_tokens,
        )
        self.assertIsInstance(localized, dict)
        self.assertEqual(len(first_http), 1)

        second_now = first_now + timedelta(seconds=11)
        replay_http = []
        second_repo = StudyRepository(db.DB_PATH)

        def replay_transport(_request):
            replay_http.append(True)
            raise AssertionError('durable replay must not call the provider')

        replay_worker = ResearchWorker(
            second_repo,
            config,
            {},
            'replay-worker',
            type('Clock', (), {'now': staticmethod(lambda: second_now)})(),
            localization_model_client_factory=lambda run_id, stage: ModelClient(
                repository=second_repo,
                config=config,
                study_run_id=run_id,
                stage=stage,
                http_client=httpx.Client(
                    transport=httpx.MockTransport(replay_transport)
                ),
                api_key='fixture-key',
                now=lambda: second_now,
            ),
        )
        self.assertEqual(replay_worker.run_once(), 'completed')
        self.assertEqual(replay_http, [])
        con = db.connect()
        try:
            localization = con.execute(
                "SELECT status,attempt_count FROM report_localizations "
                "WHERE report_id=?",
                (seeded['report_id'],),
            ).fetchone()
            provider_count = con.execute(
                "SELECT count(*) FROM provider_calls WHERE study_run_id=? "
                "AND stage='report_localization'",
                (seeded['run_id'],),
            ).fetchone()[0]
            usage_count = con.execute(
                "SELECT count(*) FROM usage_ledger WHERE study_run_id=? "
                "AND stage='report_localization'",
                (seeded['run_id'],),
            ).fetchone()[0]
        finally:
            con.close()
        self.assertEqual(tuple(localization), ('ready', 2))
        self.assertEqual(provider_count, 1)
        self.assertEqual(usage_count, 1)

    def test_worker_reports_failed_when_source_drifts_before_publish(self):
        con = db.connect()
        try:
            con.execute("DELETE FROM report_localization_jobs")
            con.execute("DELETE FROM report_localizations")
            con.commit()
        finally:
            con.close()
        seeded = seed_ready_m3_report(self.user_id)
        product.request_report_localization(
            seeded['report_id'], self.user_id, 'zh-CN'
        )

        class DriftBeforePublishModel:
            def generate_json(_self, request):
                dto = json.loads(request.messages[1]['content'])
                translations = {
                    item['id']: f"中文 {item['text']}" for item in dto['items']
                }
                drift = db.connect()
                try:
                    drift.execute(
                        "UPDATE user_reports SET source_hash=? WHERE id=?",
                        ('b' * 64, seeded['report_id']),
                    )
                    drift.commit()
                finally:
                    drift.close()
                return ModelResult(
                    {'translations': translations}, 1, 1, 'fixture-call'
                )

        now = datetime(2026, 7, 23, 6, tzinfo=timezone.utc)
        worker = ResearchWorker(
            StudyRepository(db.DB_PATH),
            PipelineConfig.load(),
            {},
            'publish-drift-worker',
            type('Clock', (), {'now': staticmethod(lambda: now)})(),
            localization_model_client_factory=lambda *_: DriftBeforePublishModel(),
        )
        self.assertEqual(worker.run_once(), 'failed')
        con = db.connect()
        try:
            row = con.execute(
                "SELECT status,error_code FROM report_localizations "
                "WHERE report_id=?",
                (seeded['report_id'],),
            ).fetchone()
        finally:
            con.close()
        self.assertEqual(tuple(row), ('failed', 'source_integrity_failed'))


if __name__ == '__main__':
    unittest.main()
