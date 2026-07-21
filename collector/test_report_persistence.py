import json
import os
import tempfile
import unittest
from unittest.mock import patch

db_file = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
db_file.close()
os.environ['APP_DB'] = db_file.name

from api import db, product, security


class ReportPersistenceTests(unittest.TestCase):
    def setUp(self):
        db.init_db()
        self.user_id = db.create_user(f'report-{id(self)}@example.test', 'hash', security.now_iso())

    def test_save_report_returns_source_locale_and_report_id(self):
        report_id = db.save_report(self.user_id, 'question', json.dumps({'report': {}}), 'zh-CN', security.now_iso())
        row = db.get_report(report_id, self.user_id)
        self.assertEqual(row['source_locale'], 'zh-CN')
        self.assertEqual(row['id'], report_id)

    def test_completed_job_is_published_only_after_report_is_saved(self):
        job_id = 'report-ok'
        product.JOBS[job_id] = {'status': 'running', 'user_id': self.user_id, 'query': 'question', 'source_locale': 'zh-CN'}
        product.finish_job(job_id, self.user_id, 'question', {'report': {}}, 'zh-CN')
        job = product.JOBS[job_id]
        self.assertEqual(job['status'], 'done')
        self.assertIsInstance(job['report_id'], int)
        self.assertEqual(job['source_locale'], 'zh-CN')

    def test_save_failure_publishes_error_not_done(self):
        job_id = 'report-fail'
        product.JOBS[job_id] = {'status': 'running', 'user_id': self.user_id, 'query': 'question', 'source_locale': 'en'}
        with patch.object(product.db, 'save_report', side_effect=OSError('disk unavailable')):
            product.finish_job(job_id, self.user_id, 'question', {'report': {}}, 'en')
        self.assertEqual(product.JOBS[job_id]['status'], 'error')
        self.assertNotIn('report_id', product.JOBS[job_id])


if __name__ == '__main__':
    unittest.main()
