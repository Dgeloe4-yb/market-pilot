# -*- coding: utf-8 -*-
"""Versioned, whitelist-only report localization boundary."""
import copy
import hashlib
import ipaddress
import json
import re
import httpx

from research.projection import project_report
from research.model_client import ModelRequest

SCHEMA_VERSION = 'report-localization-v1'
TRANSLATOR_VERSION = SCHEMA_VERSION
SUPPORTED_LOCALES = {'en', 'zh-CN'}
SUPPORTED_REPORT_KINDS = {'legacy', 'm3'}

_EMAIL = re.compile(r'(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b')
_TOKEN_WORD = re.compile(r'(?i)\b(cookie|token|authorization|bearer|password)\b')
_DIRECT_URL = re.compile(r'(?i)(?:\b[a-z][a-z0-9+.-]*://|www\.)\S+')
_DIRECT_APP_LINK = re.compile(
    r'(?i)\b(?:xhsdiscover|rednote|xiaohongshu)://\S+'
)
_INTERNAL_LOCATOR = re.compile(
    r'(?i)\b(?P<prefix>acct|account|ev|evidence|finding|panel|persona|resp|response|run|version)'
    r'[-_:](?P<suffix>[A-Za-z0-9._:-]+)\b'
)
_FIXED_ID_PREFIXES = frozenset({'acct', 'ev', 'resp'})
_NUMBER = re.compile(r'(?<!\w)[+-]?(?:\d+(?:\.\d+)?%?)(?!\w)')
_NA_TOKEN = re.compile(r'(?<!\w)NA(?!\w)', re.IGNORECASE)
_HAN = re.compile(r'[\u3400-\u9fff]')
_LATIN = re.compile(r'[A-Za-z]')

_ROOT_TEXT = {'summary', 'aspects_uncovered', 'practitioner_note', 'honesty'}
_VOICE_TEXT = {'label', 'focus_points', 'decision_stage', '态度', '表态', '证据'}
_PERSONA_TEXT = {'title', 'tags', 'decision_stage', 'occupation', 'stance', 'grounding'}
_PROCESS_PATHS = {
    ('corpus', '*', 'text'), ('corpus', '*', 'rule'),
    ('denoise', 'rules', '*'), ('denoise', 'examples', '*', 'text'),
    ('denoise', 'examples', '*', 'reason'),
}
_M3_REPORT_KEYS = frozenset({
    'core_judgment',
    'findings',
    'recommended_actions',
    'research_boundaries',
    'representative_simulated_responses',
})
_M3_STORED_KEYS = _M3_REPORT_KEYS | {'viewpoint_stats'}
_M3_STORED_FINDING_KEYS = frozenset({
    'finding_id', 'finding_kind', 'content_label', 'statement',
    'business_implication', 'evidence_status', 'scope_text',
    'persona_type_breakdown', 'response_ids', 'evidence_ids',
})
_M3_PUBLIC_FINDING_KEYS = _M3_STORED_FINDING_KEYS - {'response_ids'}
_M3_RESPONSE_KEYS = frozenset({
    'is_simulated', 'content_label', 'persona_type', 'persona_type_label',
    'panel_member_id', 'response_text', 'confidence', 'uncertainty',
    'dynamic_viewpoint_tags', 'evidence_ids',
})


def _safe_text(value):
    if not isinstance(value, str) or not value.strip() or value.strip().upper() == 'NA':
        return False
    if value.startswith(('http://', 'https://', '/', 'mailto:')):
        return False
    return True


def _extract_na_tokens(value):
    return tuple(match.group(0).upper() for match in _NA_TOKEN.finditer(value))


def _walk_report(value, path, out):
    if isinstance(value, dict):
        for key, child in value.items():
            _walk_report(child, path + [key], out)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _walk_report(child, path + [index], out)
    elif _safe_text(value):
        out.append((path, value))


def _walk_selected(value, path, allowed_keys, out):
    if isinstance(value, list):
        for index, child in enumerate(value):
            _walk_selected(child, path + [index], allowed_keys, out)
        return
    if not isinstance(value, dict):
        return
    for key, child in value.items():
        if key not in allowed_keys:
            continue
        if isinstance(child, list):
            for index, item in enumerate(child):
                if _safe_text(item):
                    out.append((path + [key, index], item))
        elif _safe_text(child):
            out.append((path + [key], child))


def _walk_process(process, out):
    if not isinstance(process, dict):
        return
    corpus = process.get('corpus') or []
    for i, item in enumerate(corpus):
        if not isinstance(item, dict):
            continue
        for key in ('text', 'rule'):
            if _safe_text(item.get(key)):
                out.append((['process', 'corpus', i, key], item[key]))
    denoise = process.get('denoise') or {}
    for i, text in enumerate(denoise.get('rules') or []):
        if _safe_text(text):
            out.append((['process', 'denoise', 'rules', i], text))
    for i, item in enumerate(denoise.get('examples') or []):
        if not isinstance(item, dict):
            continue
        for key in ('text', 'reason'):
            if _safe_text(item.get(key)):
                out.append((['process', 'denoise', 'examples', i, key], item[key]))


def _walk_m3_report(report, out):
    """Collect only the frozen M3 presentation whitelist."""
    if _safe_text(report.get('core_judgment')):
        out.append((['core_judgment'], report['core_judgment']))
    for index, finding in enumerate(report.get('findings') or []):
        if not isinstance(finding, dict):
            continue
        for key in ('statement', 'business_implication', 'scope_text'):
            if _safe_text(finding.get(key)):
                out.append((['findings', index, key], finding[key]))
    for key in ('recommended_actions', 'research_boundaries'):
        for index, text in enumerate(report.get(key) or []):
            if _safe_text(text):
                out.append(([key, index], text))
    for index, response in enumerate(
        report.get('representative_simulated_responses') or []
    ):
        if isinstance(response, dict) and _safe_text(response.get('response_text')):
            out.append((
                ['representative_simulated_responses', index, 'response_text'],
                response['response_text'],
            ))


def _strict_text(value):
    return type(value) is str and bool(value.strip())


def _strict_texts(value):
    return (
        type(value) is list
        and all(_strict_text(item) for item in value)
        and len(value) == len(set(value))
    )


def _validate_stored_m3_report(report):
    if type(report) is not dict or set(report) != _M3_STORED_KEYS:
        raise ValueError('invalid stored report shape')
    if not _strict_text(report['core_judgment']):
        raise ValueError('invalid stored report shape')
    if not _strict_texts(report['recommended_actions']) or not _strict_texts(
        report['research_boundaries']
    ):
        raise ValueError('invalid stored report shape')
    findings = report['findings']
    if type(findings) is not list:
        raise ValueError('invalid stored report shape')
    for finding in findings:
        if (
            type(finding) is not dict
            or set(finding) not in {
                _M3_STORED_FINDING_KEYS,
                _M3_PUBLIC_FINDING_KEYS,
            }
        ):
            raise ValueError('invalid stored report shape')
        if not all(
            _strict_text(finding[key])
            for key in (
                'finding_id', 'finding_kind', 'content_label', 'statement',
                'business_implication', 'evidence_status', 'scope_text',
            )
        ):
            raise ValueError('invalid stored report shape')
        if finding['finding_kind'] not in {
            'real_user_finding', 'user_defined_persona_signal',
            'mixed_persona_signal',
        } or finding['evidence_status'] not in {'supported', 'contested', 'limited'}:
            raise ValueError('invalid stored report shape')
        breakdown = finding['persona_type_breakdown']
        if (
            type(breakdown) is not dict
            or set(breakdown) != {'real', 'custom'}
            or any(type(value) is not int or value < 0 for value in breakdown.values())
            or (
                'response_ids' in finding
                and not _strict_texts(finding['response_ids'])
            )
            or not _strict_texts(finding['evidence_ids'])
        ):
            raise ValueError('invalid stored report shape')
    stats = report['viewpoint_stats']
    if (
        type(stats) is not dict
        or set(stats) != {'denominator', 'groups'}
        or type(stats['denominator']) is not int
        or stats['denominator'] < 0
        or type(stats['groups']) is not list
    ):
        raise ValueError('invalid stored report shape')
    for group in stats['groups']:
        if (
            type(group) is not dict
            or set(group) != {'tag', 'count', 'percentage'}
            or not _strict_text(group['tag'])
            or type(group['count']) is not int
            or group['count'] < 0
            or type(group['percentage']) not in {int, float}
            or not 0 <= group['percentage'] <= 100
        ):
            raise ValueError('invalid stored report shape')
    responses = report['representative_simulated_responses']
    if type(responses) is not list:
        raise ValueError('invalid stored report shape')
    for response in responses:
        if type(response) is not dict or set(response) != _M3_RESPONSE_KEYS:
            raise ValueError('invalid stored report shape')
        if (
            response['is_simulated'] is not True
            or response['persona_type'] not in {'real', 'custom'}
            or response['confidence'] not in {'low', 'medium', 'high'}
            or not all(
                _strict_text(response[key])
                for key in (
                    'content_label', 'persona_type_label', 'panel_member_id',
                    'response_text',
                )
            )
            or (
                response['uncertainty'] is not None
                and type(response['uncertainty']) is not str
            )
            or not _strict_texts(response['dynamic_viewpoint_tags'])
            or not _strict_texts(response['evidence_ids'])
        ):
            raise ValueError('invalid stored report shape')


def project_stored_m3_report(report, target_locale):
    """Validate and re-project a persisted/cached M3 user report."""
    if target_locale not in SUPPORTED_LOCALES:
        raise ValueError('unsupported target locale')
    _validate_stored_m3_report(report)
    normalized = copy.deepcopy(report)
    normalized['representative_simulated_responses'] = [
        {
            'response_id': f'stored-{index}',
            'panel_member_id': response['panel_member_id'],
            'persona_type': response['persona_type'],
            'response_text': response['response_text'],
            'confidence': response['confidence'],
            'uncertainty': response['uncertainty'],
            'dynamic_viewpoint_tags': response['dynamic_viewpoint_tags'],
            'evidence_ids': response['evidence_ids'],
        }
        for index, response in enumerate(report['representative_simulated_responses'])
    ]
    projected = project_report(
        normalized,
        target_locale,
        sensitive_context=report,
    )
    for finding in projected['findings']:
        finding.pop('response_ids', None)
    _validate_stored_m3_report(projected)
    build_localization_dto(projected, target_locale, report_kind='m3')
    return projected


def build_localization_dto(report, target_locale, report_kind='legacy'):
    if target_locale not in SUPPORTED_LOCALES:
        raise ValueError('unsupported target locale')
    if report_kind not in SUPPORTED_REPORT_KINDS:
        raise ValueError('unsupported report kind')
    candidates = []
    if report_kind == 'm3':
        _walk_m3_report(report, candidates)
        items = [{'id': f't{index:04d}', 'path': path, 'text': text,
                  'source_locale': detect_text_locale(text)}
                 for index, (path, text) in enumerate(candidates)]
        dto = {'schema': SCHEMA_VERSION, 'target_locale': target_locale, 'items': items}
        assert_safe_payload(dto)
        return dto
    for key in _ROOT_TEXT:
        if _safe_text(report.get(key)):
            candidates.append(([key], report[key]))
    _walk_report(report.get('report') or {}, ['report'], candidates)
    dimensions = report.get('dimensions') or {}
    if isinstance(dimensions, dict):
        for group, items in dimensions.items():
            if isinstance(items, list):
                for i, item in enumerate(items):
                    if isinstance(item, dict) and _safe_text(item.get('name')):
                        candidates.append((['dimensions', group, i, 'name'], item['name']))
    for area in ('voices', 'all_voices'):
        _walk_selected(report.get(area) or [], [area], _VOICE_TEXT, candidates)
    _walk_selected(report.get('persona_cards') or [], ['persona_cards'], _PERSONA_TEXT, candidates)
    _walk_process(report.get('process') or {}, candidates)
    items = [{'id': f't{index:04d}', 'path': path, 'text': text,
              'source_locale': detect_text_locale(text)}
             for index, (path, text) in enumerate(candidates)]
    dto = {'schema': SCHEMA_VERSION, 'target_locale': target_locale, 'items': items}
    assert_safe_payload(dto)
    return dto


def _looks_like_ip(token):
    try:
        ipaddress.ip_address(token.strip('[](),.;'))
        return True
    except ValueError:
        return False


def _looks_like_internal_locator(text):
    for match in _INTERNAL_LOCATOR.finditer(text):
        prefix = match.group('prefix').casefold()
        suffix = match.group('suffix')
        compact = ''.join(character for character in suffix if character.isalnum())
        if (
            prefix in _FIXED_ID_PREFIXES
            or any(character.isdigit() for character in suffix)
            or (len(compact) >= 12 and len(set(compact.casefold())) >= 6)
        ):
            return True
    return False


def assert_safe_payload(dto):
    if set(dto) != {'schema', 'target_locale', 'items'} or dto.get('schema') != SCHEMA_VERSION:
        raise ValueError('invalid localization payload schema')
    for item in dto.get('items', []):
        if set(item) != {'id', 'path', 'text', 'source_locale'}:
            raise ValueError('non-whitelisted localization field')
        text = item['text']
        if (_EMAIL.search(text) or _TOKEN_WORD.search(text) or _DIRECT_URL.search(text)
                or _DIRECT_APP_LINK.search(text) or _looks_like_internal_locator(text)
                or any(_looks_like_ip(part) for part in text.split())):
            raise ValueError('sensitive text in localization payload')
        lowered_path = {str(part).lower() for part in item['path']}
        if lowered_path & {'masked_nick', 'nickname', 'ip', 'email', 'cookie', 'token', 'matched'}:
            raise ValueError('sensitive path in localization payload')


def _get_path(value, path):
    for part in path:
        value = value[part]
    return value


def _set_path(value, path, replacement):
    parent = value
    for part in path[:-1]:
        parent = parent[part]
    parent[path[-1]] = replacement


def apply_translations(source, dto, translations):
    assert_safe_payload(dto)
    expected = {item['id'] for item in dto['items']}
    if set(translations) != expected:
        raise ValueError('translation items do not match payload')
    result = copy.deepcopy(source)
    for item in dto['items']:
        replacement = translations[item['id']]
        if not isinstance(replacement, str) or not replacement.strip():
            raise ValueError('empty translation')
        if _NUMBER.findall(item['text']) != _NUMBER.findall(replacement):
            raise ValueError('translation changed numeric tokens')
        if _extract_na_tokens(item['text']) != _extract_na_tokens(replacement):
            raise ValueError('translation changed NA markers')
        _set_path(result, item['path'], replacement)
    translated_dto = {
        'schema': dto['schema'],
        'target_locale': dto['target_locale'],
        'items': [
            {
                **item,
                'text': translations[item['id']],
                'source_locale': detect_text_locale(translations[item['id']]),
            }
            for item in dto['items']
        ],
    }
    assert_safe_payload(translated_dto)
    for source_item, translated_item in zip(dto['items'], translated_dto['items']):
        source_locale = source_item['source_locale']
        if (
            source_locale in {'en', 'zh-CN', 'mixed'}
            and source_locale != dto['target_locale']
        ):
            source_text = source_item['text']
            replacement = translated_item['text']
            unchanged = replacement.strip().casefold() == source_text.strip().casefold()
            has_target_signal = (
                bool(_HAN.search(replacement))
                if dto['target_locale'] == 'zh-CN'
                else bool(_LATIN.search(replacement))
            )
            if unchanged or not has_target_signal:
                raise ValueError('translation item does not match target locale')
    detected = _dominant_dto_locale(translated_dto)
    requires_target_language = any(
        item['source_locale'] in {'en', 'zh-CN', 'mixed'}
        and item['source_locale'] != dto['target_locale']
        for item in dto['items']
    )
    if requires_target_language and detected != dto['target_locale']:
        raise ValueError('translations do not match target locale')
    validate_localized_report(source, result, dto)
    return result


def _dominant_dto_locale(dto):
    counts = {'en': 0, 'zh-CN': 0}
    for item in dto['items']:
        text = item['text']
        if _HAN.search(text):
            counts['zh-CN'] += 1
        elif _LATIN.search(text):
            counts['en'] += 1
    if counts['en'] == counts['zh-CN']:
        return 'unknown'
    return 'zh-CN' if counts['zh-CN'] > counts['en'] else 'en'


def _masked_copy(value, paths):
    result = copy.deepcopy(value)
    for path in paths:
        _set_path(result, path, '__LOCALIZED_TEXT__')
    return result


def validate_localized_report(source, localized, dto):
    paths = [item['path'] for item in dto['items']]
    if _masked_copy(source, paths) != _masked_copy(localized, paths):
        raise ValueError('non-translatable report data changed')
    for path in paths:
        value = _get_path(localized, path)
        if not isinstance(value, str) or not value.strip():
            raise ValueError('localized text is missing')
    return True


def detect_text_locale(text):
    has_han = bool(_HAN.search(text or ''))
    has_latin = bool(_LATIN.search(text or ''))
    if has_han and has_latin:
        return 'mixed'
    if has_han:
        return 'zh-CN'
    if has_latin:
        return 'en'
    return 'unknown'


def detect_report_locale(report, report_kind='legacy'):
    dto = build_localization_dto(report, 'en', report_kind=report_kind)
    locales = {item['source_locale'] for item in dto['items']} - {'unknown'}
    if not locales:
        return 'unknown'
    if locales == {'en'}:
        return 'en'
    if locales == {'zh-CN'}:
        return 'zh-CN'
    return 'mixed'


def detect_dominant_report_locale(report, report_kind='legacy'):
    """Infer the actual primary language from localization-whitelisted leaves.

    A Chinese leaf may legitimately contain Latin product terms such as FSD,
    so mixed leaves with Han characters count as Chinese. Ties stay unknown
    rather than overriding stored metadata without a clear signal.
    """
    counts = {'en': 0, 'zh-CN': 0}
    for item in build_localization_dto(
        report, 'en', report_kind=report_kind
    )['items']:
        text = item.get('text') or ''
        if _HAN.search(text):
            counts['zh-CN'] += 1
        elif _LATIN.search(text):
            counts['en'] += 1
    if counts['en'] == counts['zh-CN']:
        return 'unknown'
    return 'zh-CN' if counts['zh-CN'] > counts['en'] else 'en'


def source_hash(report):
    payload = json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def localize_m3_with_model(
    report,
    target_locale,
    model_client,
    call_key,
    max_tokens,
):
    """Translate only the frozen M3 DTO through the unified model client."""

    dto = build_localization_dto(report, target_locale, report_kind='m3')
    item_ids = [item['id'] for item in dto['items']]
    translations_schema = {
        'type': 'object',
        'properties': {item_id: {'type': 'string'} for item_id in item_ids},
        'required': item_ids,
        'additionalProperties': False,
    }
    request = ModelRequest(
        call_key=call_key,
        operation='localize_report',
        messages=(
            {
                'role': 'system',
                'content': (
                    'Translate each supplied presentation string to the requested '
                    'target locale. Preserve every number and NA marker. Return only '
                    'the requested JSON object and do not add item IDs.'
                ),
            },
            {
                'role': 'user',
                'content': json.dumps(
                    dto, ensure_ascii=False, separators=(',', ':')
                ),
            },
        ),
        max_tokens=max_tokens,
        temperature=0,
        json_schema={
            'type': 'object',
            'properties': {'translations': translations_schema},
            'required': ['translations'],
            'additionalProperties': False,
        },
    )
    result = model_client.generate_json(request)
    return apply_translations(report, dto, result.data['translations'])


def translate_dto(dto):
    """Send only the asserted whitelist DTO to the configured translator."""
    assert_safe_payload(dto)
    try:
        from ds_key import load_ds_key
        key = load_ds_key()
    except (OSError, RuntimeError):
        raise RuntimeError('translator unavailable')
    system = (
        'Translate each item text to the requested locale. Preserve every number, URL, ID and NA marker. '
        'Return strict JSON only as {"translations":{"t0000":"..."}}. Do not add or remove item IDs.'
    )
    response = httpx.post(
        'https://api.deepseek.com/chat/completions',
        headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'},
        json={
            'model': 'deepseek-chat',
            'messages': [
                {'role': 'system', 'content': system},
                {'role': 'user', 'content': json.dumps(dto, ensure_ascii=False, separators=(',', ':'))},
            ],
            'response_format': {'type': 'json_object'},
            'temperature': 0,
        },
        timeout=45,
    )
    response.raise_for_status()
    content = response.json()['choices'][0]['message']['content']
    parsed = json.loads(content)
    translations = parsed.get('translations')
    if not isinstance(translations, dict):
        raise ValueError('invalid translator response')
    return translations


def translate_and_store(
    localization_id,
    report,
    target_locale,
    translator=translate_dto,
    report_kind='legacy',
):
    """Translate, validate, and cache without ever logging report text or provider errors."""
    from api import db, security
    try:
        dto = build_localization_dto(
            report, target_locale, report_kind=report_kind
        )
        translations = translator(dto)
        localized = apply_translations(report, dto, translations)
        db.complete_report_localization(
            localization_id,
            json.dumps(localized, ensure_ascii=False, separators=(',', ':')),
            security.now_iso(),
        )
        return localized
    except ValueError:
        db.fail_report_localization(localization_id, 'validation_failed', security.now_iso())
    except Exception:
        db.fail_report_localization(localization_id, 'translator_failed', security.now_iso())
    return None
