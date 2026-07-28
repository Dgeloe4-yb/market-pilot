# -*- coding: utf-8 -*-
"""Resilience migration tests. Run with: python test_research_resilience_schema.py"""

from __future__ import annotations

import sqlite3
import unittest

from research.schema import apply_research_migrations


class ResilienceSchemaTests(unittest.TestCase):
    def test_migration_008_adds_only_safe_resilience_columns(self):
        con = sqlite3.connect(":memory:")
        try:
            apply_research_migrations(con)
            versions = [
                row[0]
                for row in con.execute(
                    "SELECT version FROM schema_migrations ORDER BY version"
                )
            ]
            self.assertEqual(versions[-1], 8)
            run_columns = {
                row[1]
                for row in con.execute("PRAGMA table_info(study_runs)")
            }
            self.assertLessEqual(
                {"action_required_code", "action_required_at"},
                run_columns,
            )
            usage_columns = {
                row[1]
                for row in con.execute("PRAGMA table_info(usage_ledger)")
            }
            self.assertLessEqual(
                {
                    "failure_scope",
                    "safe_failure_subtype",
                    "http_status_code",
                    "retry_cycle",
                    "work_unit_hash",
                },
                usage_columns,
            )
            forbidden = {
                "exception_message",
                "response_body",
                "response_headers",
                "request_url",
            }
            self.assertTrue(forbidden.isdisjoint(run_columns | usage_columns))
        finally:
            con.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
