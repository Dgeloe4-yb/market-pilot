from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path


NOW = "2026-07-31T10:00:00Z"
VALID_UNTIL = "2026-08-01T10:00:00Z"


class LocalV5RuntimeProvisioningTests(unittest.TestCase):
    def test_provisions_a_reusable_v5_database_authority_and_preflight(self):
        try:
            from integration.local_v5_runtime import provision_local_v5_runtime
        except ModuleNotFoundError:
            self.fail("local v5 runtime provisioning is missing")

        with tempfile.TemporaryDirectory() as folder:
            collector_root = Path(folder) / "collector"
            local_root = collector_root / ".local" / "manual-v5"
            config_path = (
                Path(__file__).resolve().parent
                / "config"
                / "realtime_pipeline.v5.json"
            )
            database_path = local_root / "study.db"
            authority_path = local_root / "live-budget-authority.sqlite"
            manifest_path = local_root / "budget-authority-manifest.json"
            pricing_artifact = {
                "schema_version": 1,
                "source": "tikhub-account-price-preflight",
                "captured_at": NOW,
                "valid_until": VALID_UNTIL,
                "billing_account_id": "account-fingerprint-1",
                "plan_id": "pay-as-you-go",
                "credential_fingerprint": "a" * 64,
                "currency": "USD",
                "provider_spend_guard_mode": "certified_request_maximum",
                "operations": {
                    "search_posts": {
                        "http_method": "GET",
                        "endpoint": "/api/v1/xiaohongshu/app_v2/search_notes",
                        "billing_sku": "rednote-request",
                        "request_shape_digest": "1" * 64,
                        "certified_request_maximum_microusd": 10_000,
                    },
                    "fetch_post": {
                        "http_method": "GET",
                        "endpoint": "/api/v1/xiaohongshu/app_v2/get_image_note_detail",
                        "billing_sku": "rednote-request",
                        "request_shape_digest": "2" * 64,
                        "certified_request_maximum_microusd": 10_000,
                    },
                    "fetch_comments": {
                        "http_method": "GET",
                        "endpoint": "/api/v1/xiaohongshu/app_v2/get_note_comments",
                        "billing_sku": "rednote-request",
                        "request_shape_digest": "3" * 64,
                        "certified_request_maximum_microusd": 10_000,
                    },
                },
            }

            first = provision_local_v5_runtime(
                collector_root=collector_root,
                database_path=database_path,
                authority_path=authority_path,
                manifest_path=manifest_path,
                config_path=config_path,
                pricing_artifact=pricing_artifact,
                now=NOW,
            )
            second = provision_local_v5_runtime(
                collector_root=collector_root,
                database_path=database_path,
                authority_path=authority_path,
                manifest_path=manifest_path,
                config_path=config_path,
                pricing_artifact=pricing_artifact,
                now=NOW,
            )
            restarted = provision_local_v5_runtime(
                collector_root=collector_root,
                database_path=database_path,
                authority_path=authority_path,
                manifest_path=manifest_path,
                config_path=config_path,
                pricing_artifact=pricing_artifact,
                now="2026-07-31T10:05:00Z",
            )

            self.assertEqual(first, second)
            self.assertEqual(first, restarted)
            self.assertEqual(str(database_path.resolve()), first["APP_DB"])
            self.assertEqual(str(config_path.resolve()), first["MP_RESEARCH_CONFIG_PATH"])
            self.assertEqual(
                str(manifest_path.resolve()),
                first["MP_BUDGET_AUTHORITY_MANIFEST_PATH"],
            )

            con = sqlite3.connect(database_path)
            try:
                self.assertEqual(
                    [(10,)],
                    list(
                        con.execute(
                            "SELECT MAX(version) FROM schema_migrations"
                        )
                    ),
                )
                expected_path_digest = hashlib.sha256(
                    os.path.normcase(str(database_path.resolve())).encode("utf-8")
                ).hexdigest()
                self.assertEqual(
                    [(expected_path_digest, 5)],
                    list(
                        con.execute(
                            "SELECT canonical_path_digest,schema_contract_version "
                            "FROM run_database_metadata"
                        )
                    ),
                )
            finally:
                con.close()

            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(str(authority_path.resolve()), manifest["canonical_database_path"])
            self.assertEqual(7_000_000, manifest["hard_tikhub_cost_microusd"])

            con = sqlite3.connect(authority_path)
            try:
                self.assertEqual(1, con.execute("SELECT COUNT(*) FROM pricing_versions").fetchone()[0])
                self.assertEqual(
                    3,
                    con.execute(
                        "SELECT COUNT(*) FROM pricing_operation_registrations"
                    ).fetchone()[0],
                )
                self.assertEqual(
                    1,
                    con.execute(
                        "SELECT COUNT(*) FROM run_database_preflight_registrations"
                    ).fetchone()[0],
                )
            finally:
                con.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
