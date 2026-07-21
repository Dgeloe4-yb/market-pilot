from fastapi import APIRouter, Request, Response
from api import db, security
from api.deps import COOKIE_NAME

router = APIRouter(prefix='/api/locale')
SUPPORTED_LOCALES = {'en', 'zh-CN'}


def normalize_locale(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    if value in SUPPORTED_LOCALES:
        return value
    lowered = value.lower()
    if lowered.startswith('zh'):
        return 'zh-CN'
    if lowered.startswith('en'):
        return 'en'
    return None


def optional_user(request):
    token = request.cookies.get(COOKIE_NAME)
    session = db.get_session(token) if token else None
    if not session or security.is_expired(session['expires_at']):
        return None
    return db.get_user_by_id(session['user_id'])


def browser_locale(header):
    for item in (header or '').split(','):
        locale = normalize_locale(item.split(';', 1)[0])
        if locale:
            return locale
    return None


def resolve_locale(request, user=None):
    if user and user['preferred_locale'] in SUPPORTED_LOCALES:
        return user['preferred_locale'], 'account'
    cookie_locale = normalize_locale(request.cookies.get('mp_locale'))
    if cookie_locale:
        return cookie_locale, 'cookie'
    accepted = browser_locale(request.headers.get('accept-language'))
    if accepted:
        return accepted, 'accept-language'
    # This header is trusted only when the controlled edge overwrites it.
    # No client forwarding header participates in this decision.
    return ('zh-CN', 'country') if request.headers.get('x-mp-country') == 'CN' else ('en', 'default')


@router.get('/resolve')
def resolve(request: Request, response: Response):
    user = optional_user(request)
    locale, source = resolve_locale(request, user)
    has_account_preference = bool(user and user['preferred_locale'] in SUPPORTED_LOCALES)
    if user and not has_account_preference and source == 'cookie':
        db.update_preferred_locale(user['id'], locale)
        has_account_preference = True
    response.headers['Cache-Control'] = 'private, no-store'
    return {'locale': locale, 'source': source, 'has_account_preference': has_account_preference}
