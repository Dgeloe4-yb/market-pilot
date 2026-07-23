# -*- coding: utf-8 -*-
"""Legacy aggregate compatibility and dynamic viewpoint statistics tests."""

import json
import unittest

import aggregate
from induce import compute_viewpoint_stats


class DynamicViewpointStatsTests(unittest.TestCase):
    def test_only_successful_responses_form_the_true_denominator(self):
        responses = [
            {
                "id": "response-price",
                "response_status": "success",
                "dynamic_viewpoint_tags": ["price transparency"],
            },
            {
                "id": "response-proof",
                "response_status": "success",
                "dynamic_viewpoint_tags": ["needs proof", "secondary tag"],
            },
            {
                "id": "response-unknown",
                "response_status": "success",
                "dynamic_viewpoint_tags": [],
            },
            {
                "id": "response-failed",
                "response_status": "technical_failure",
                "dynamic_viewpoint_tags": ["must not count"],
            },
        ]

        result = compute_viewpoint_stats(
            responses,
            [
                {"label": "price transparency", "response_ids": ["response-price"]},
                {"label": "needs proof", "response_ids": ["response-proof"]},
                {"label": "unknown", "response_ids": ["response-unknown"]},
            ],
        )

        self.assertEqual(result["denominator"], 3)
        self.assertEqual(sum(group["count"] for group in result["groups"]), 3)
        for group in result["groups"]:
            self.assertEqual(
                group["percentage"],
                round(group["count"] / result["denominator"] * 100, 6),
            )
        self.assertEqual(
            {group["tag"] for group in result["groups"]},
            {"price transparency", "needs proof", "unknown"},
        )
        self.assertNotIn("must not count", str(result))

    def test_dynamic_groups_do_not_add_fixed_sentiment_or_purchase_stages(self):
        responses = [
            {
                "id": "response-one",
                "response_status": "success",
                "dynamic_viewpoint_tags": ["positive", "purchase stage"],
            }
        ]
        result = compute_viewpoint_stats(
            responses,
            [
                {
                    "label": "wants independent evidence",
                    "response_ids": ["response-one"],
                }
            ],
        )

        self.assertEqual(
            result,
            {
                "denominator": 1,
                "groups": [
                    {
                        "tag": "wants independent evidence",
                        "count": 1,
                        "percentage": 100.0,
                    }
                ],
            },
        )
        serialized = str(result).casefold()
        for forbidden in ("positive", "negative", "purchase", "decision stage"):
            self.assertNotIn(forbidden, serialized)


class LegacyAggregateCompatibilityTests(unittest.TestCase):
    def test_generate_report_rejects_invalid_json_without_fabricated_fallback(self):
        with self.assertRaises(aggregate.ReportGenerationError) as raised:
            aggregate.generate_report(
                "question",
                [],
                {},
                {"coverage": "none", "n_relevant": 0, "n_total": 0},
                call_fn=lambda _messages: "not-json",
            )

        self.assertEqual(raised.exception.code, "invalid_response")
        self.assertEqual(str(raised.exception), "invalid_response")

    def test_generate_report_keeps_valid_legacy_payload(self):
        valid = json.dumps(
            {
                "执行摘要": "bounded conclusion",
                "维度深挖": [],
                "分群解读": [],
                "共识与争议": {"共识": "", "争议": ""},
                "局限": "small sample",
                "建议": [],
            },
            ensure_ascii=False,
        )

        result = aggregate.generate_report(
            "question",
            [],
            {},
            {"coverage": "none", "n_relevant": 0, "n_total": 0},
            call_fn=lambda _messages: valid,
        )

        self.assertEqual(result["report"]["执行摘要"], "bounded conclusion")


if __name__ == "__main__":
    unittest.main(verbosity=2)
