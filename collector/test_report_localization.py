import json
import os
import tempfile
import unittest

db_file = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
db_file.close()
os.environ['APP_DB'] = db_file.name

from api import db, security
from api import product
from fastapi import HTTPException
from api.report_localization import (
    TRANSLATOR_VERSION,
    apply_translations,
    build_localization_dto,
    detect_dominant_report_locale,
    detect_report_locale,
    source_hash,
    validate_localized_report,
    translate_and_store,
)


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

    def test_validator_rejects_changed_number_or_identifier(self):
        source = sample_report()
        dto = build_localization_dto(source, target_locale='zh-CN')
        localized = apply_translations(source, dto, {item['id']: item['text'] for item in dto['items']})
        localized['dimensions']['关注点'][0]['count'] = 18
        with self.assertRaisesRegex(ValueError, 'non-translatable'):
            validate_localized_report(source, localized, dto)
        localized = apply_translations(source, dto, {item['id']: item['text'] for item in dto['items']})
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
        self.assertEqual(detail['localization']['version'], 'translator-old')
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


if __name__ == '__main__':
    unittest.main()
