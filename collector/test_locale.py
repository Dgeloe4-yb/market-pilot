import os
import tempfile
import unittest
from pathlib import Path

_db_file = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
_db_file.close()
os.environ['APP_DB'] = _db_file.name

from fastapi.testclient import TestClient
from api.app import app


class LocaleResolverTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_prefers_manual_cookie_over_browser_language(self):
        response = self.client.get('/api/locale/resolve', headers={'Accept-Language': 'en-US,en'}, cookies={'mp_locale': 'zh-CN'})
        self.assertEqual(response.json(), {'locale': 'zh-CN', 'source': 'cookie'})

    def test_browser_language_wins_over_country_and_forwarded_for_is_ignored(self):
        response = self.client.get('/api/locale/resolve', headers={
            'Accept-Language': 'zh-CN,zh;q=0.9',
            'X-Forwarded-For': '1.2.3.4',
            'X-MP-Country': 'US',
        })
        self.assertEqual(response.json(), {'locale': 'zh-CN', 'source': 'accept-language'})
        self.assertEqual(response.headers['cache-control'], 'private, no-store')

    def test_country_is_used_only_when_browser_language_is_unsupported(self):
        response = self.client.get('/api/locale/resolve', headers={'Accept-Language': 'fr-FR', 'X-MP-Country': 'CN'})
        self.assertEqual(response.json(), {'locale': 'zh-CN', 'source': 'country'})


if __name__ == '__main__':
    unittest.main()
