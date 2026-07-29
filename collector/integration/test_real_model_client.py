# -*- coding: utf-8 -*-
"""Real Query Planner, Persona response, and report integration assertions."""

import unittest

from integration.test_real_pipeline_smoke import require_real_approval, run_real_smoke


class RealModelClientIntegrationTest(unittest.TestCase):
    def test_real_model_client(self):
        approval_id = require_real_approval()
        receipt = run_real_smoke(approval_id)
        self.assertEqual(receipt["attempts"]["query_planner"], 1)
        self.assertEqual(
            receipt["attempts"]["persona_response"],
            receipt["assets"]["successful_responses"],
        )
        self.assertGreater(receipt["attempts"]["persona_response"], 0)
        self.assertLessEqual(receipt["attempts"]["persona_response"], 3)
        self.assertEqual(receipt["attempts"]["report"], 1)
        self.assertGreater(receipt["ledger"]["input_tokens"], 0)
        self.assertGreater(receipt["ledger"]["output_tokens"], 0)


if __name__ == "__main__":
    unittest.main()
