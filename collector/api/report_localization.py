# -*- coding: utf-8 -*-
"""Versioned, whitelist-only report localization boundary."""
import copy
import hashlib
import ipaddress
import json
import re
import httpx

SCHEMA_VERSION = 'report-localization-v1'
TRANSLATOR_VERSION = 'deepseek-chat-v1'
SUPPORTED_LOCALES = {'en', 'zh-CN'}

_EMAIL = re.compile(r'(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b')
_TOKEN_WORD = re.compile(r'(?i)\b(cookie|token|authorization|bearer|password|session)\b')
_NUMBER = re.compile(r'(?<!\w)[+-]?(?:\d+(?:\.\d+)?%?)(?!\w)')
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


def _safe_text(value):
    if not isinstance(value, str) or not value.strip() or value.strip().upper() == 'NA':
        return False
    if value.startswith(('http://', 'https://', '/', 'mailto:')):
        return False
    return True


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


def build_localization_dto(report, target_locale):
    if target_locale not in SUPPORTED_LOCALES:
        raise ValueError('unsupported target locale')
    candidates = []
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


def assert_safe_payload(dto):
    if set(dto) != {'schema', 'target_locale', 'items'} or dto.get('schema') != SCHEMA_VERSION:
        raise ValueError('invalid localization payload schema')
    for item in dto.get('items', []):
        if set(item) != {'id', 'path', 'text', 'source_locale'}:
            raise ValueError('non-whitelisted localization field')
        text = item['text']
        if _EMAIL.search(text) or _TOKEN_WORD.search(text) or any(_looks_like_ip(part) for part in text.split()):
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
        if item['text'].upper().count('NA') != replacement.upper().count('NA'):
            raise ValueError('translation changed NA markers')
        _set_path(result, item['path'], replacement)
    validate_localized_report(source, result, dto)
    return result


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


def detect_report_locale(report):
    dto = build_localization_dto(report, 'en')
    locales = {item['source_locale'] for item in dto['items']} - {'unknown'}
    if not locales:
        return 'unknown'
    if locales == {'en'}:
        return 'en'
    if locales == {'zh-CN'}:
        return 'zh-CN'
    return 'mixed'


def detect_dominant_report_locale(report):
    """Infer the actual primary language from localization-whitelisted leaves.

    A Chinese leaf may legitimately contain Latin product terms such as FSD,
    so mixed leaves with Han characters count as Chinese. Ties stay unknown
    rather than overriding stored metadata without a clear signal.
    """
    counts = {'en': 0, 'zh-CN': 0}
    for item in build_localization_dto(report, 'en')['items']:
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


def translate_and_store(localization_id, report, target_locale, translator=translate_dto):
    """Translate, validate, and cache without ever logging report text or provider errors."""
    from api import db, security
    try:
        dto = build_localization_dto(report, target_locale)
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
