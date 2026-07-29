# -*- coding: utf-8 -*-
"""Real REDnote DTO and identity integration assertions."""

import unittest

from integration.test_real_pipeline_smoke import require_real_approval, run_real_smoke


class RealREDnoteClientIntegrationTest(unittest.TestCase):
    def test_real_rednote_client(self):
        approval_id = require_real_approval()
        receipt = run_real_smoke(approval_id)
        self.assertEqual(receipt["status"], "report_ready")
        self.assertIs(receipt["assets"]["identity_links_valid"], True)
        self.assertEqual(receipt["attempts"]["search"], 1)
        self.assertGreaterEqual(receipt["attempts"]["post_detail"], 1)
        self.assertLessEqual(receipt["attempts"]["post_detail"], 2)
        self.assertEqual(receipt["attempts"]["comments_page"], 1)
        self.assertGreaterEqual(receipt["attempts"]["account"], 0)
        self.assertLessEqual(receipt["attempts"]["account"], 5)


if __name__ == "__main__":
    unittest.main()
