import os
import tempfile
import unittest
from pathlib import Path

_db_file = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
_db_file.close()
os.environ['APP_DB'] = _db_file.name

from fastapi.testclient import TestClient
from api.app import app
from api import db, security


class LocaleResolverTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_prefers_manual_cookie_over_browser_language(self):
        response = self.client.get('/api/locale/resolve', headers={'Accept-Language': 'en-US,en'}, cookies={'mp_locale': 'zh-CN'})
        self.assertEqual(response.json(), {'locale': 'zh-CN', 'source': 'cookie', 'has_account_preference': False})

    def test_browser_language_wins_over_country_and_forwarded_for_is_ignored(self):
        response = self.client.get('/api/locale/resolve', headers={
            'Accept-Language': 'zh-CN,zh;q=0.9',
            'X-Forwarded-For': '1.2.3.4',
            'X-MP-Country': 'US',
        })
        self.assertEqual(response.json(), {'locale': 'zh-CN', 'source': 'accept-language', 'has_account_preference': False})
        self.assertEqual(response.headers['cache-control'], 'private, no-store')

    def test_country_is_used_only_when_browser_language_is_unsupported(self):
        response = self.client.get('/api/locale/resolve', headers={'Accept-Language': 'fr-FR', 'X-MP-Country': 'CN'})
        self.assertEqual(response.json(), {'locale': 'zh-CN', 'source': 'country', 'has_account_preference': False})

    def test_signed_in_account_preference_wins_over_legacy_cookie(self):
        uid = db.create_user('locale-account@test.com', 'hash', security.now_iso())
        db.update_preferred_locale(uid, 'en')
        db.create_session('locale-account-token', uid, security.now_iso(), security.future_iso(1))
        response = self.client.get('/api/locale/resolve', cookies={'mp_session': 'locale-account-token', 'mp_locale': 'zh-CN'})
        self.assertEqual(response.json(), {'locale': 'en', 'source': 'account', 'has_account_preference': True})

    def test_signed_in_null_preference_adopts_manual_cookie_once(self):
        uid = db.create_user('locale-adopt@test.com', 'hash', security.now_iso())
        db.create_session('locale-adopt-token', uid, security.now_iso(), security.future_iso(1))
        response = self.client.get('/api/locale/resolve', cookies={'mp_session': 'locale-adopt-token', 'mp_locale': 'zh-CN'})
        self.assertEqual(response.json(), {'locale': 'zh-CN', 'source': 'cookie', 'has_account_preference': True})
        self.assertEqual(db.get_user_by_id(uid)['preferred_locale'], 'zh-CN')


if __name__ == '__main__':
    unittest.main()
