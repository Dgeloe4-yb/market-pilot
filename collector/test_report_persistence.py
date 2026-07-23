import json
import os
import tempfile
import unittest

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

    def test_saved_reports_are_listed_newest_first_for_the_owner(self):
        first_id = db.save_report(
            self.user_id, 'first', json.dumps({'report': {'order': 1}}),
            'en', security.now_iso())
        second_id = db.save_report(
            self.user_id, 'second', json.dumps({'report': {'order': 2}}),
            'zh-CN', security.now_iso())
        rows = db.list_reports(self.user_id)
        self.assertEqual([row['id'] for row in rows[:2]], [second_id, first_id])
        self.assertEqual(db.get_report(second_id, self.user_id)['source_locale'], 'zh-CN')
        self.assertIsNone(db.get_report(second_id, self.user_id + 999))

    def test_product_no_longer_exposes_in_memory_research_jobs(self):
        self.assertFalse(hasattr(product, 'JOBS'))
        self.assertFalse(hasattr(product, 'finish_job'))


if __name__ == '__main__':
    unittest.main()
