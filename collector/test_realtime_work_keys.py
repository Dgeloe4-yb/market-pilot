# -*- coding: utf-8 -*-
"""Focused contracts for canonical realtime work keys."""

from __future__ import annotations

import unittest

from research.work_keys import WorkReference, parse_work_key, safe_fragment


class WorkKeyTests(unittest.TestCase):
    def test_parses_every_supported_work_family(self):
        cases = {
            "search:d1:0": WorkReference(
                kind="search", direction_id="d1", page_no=0
            ),
            "post:d1:p:with:colon": WorkReference(
                kind="post", direction_id="d1", post_id="p:with:colon"
            ),
            "comments:d1:p:with:colon:4": WorkReference(
                kind="comments",
                direction_id="d1",
                post_id="p:with:colon",
                page_no=4,
            ),
            "candidate-profile:ca978112ca1bbdcafac2:2": WorkReference(
                kind="candidate_profile",
                account_fragment="ca978112ca1bbdcafac2",
                sequence=2,
            ),
            "direction-expansion:3": WorkReference(
                kind="direction_expansion", expansion_round=3
            ),
        }
        for work_id, expected in cases.items():
            with self.subTest(work_id=work_id):
                self.assertEqual(parse_work_key(work_id), expected)

    def test_safe_fragment_preserves_existing_call_key_identity(self):
        self.assertEqual(safe_fragment("a"), "ca978112ca1bbdcafac2")

    def test_rejects_noncanonical_or_ambiguous_keys(self):
        invalid = (
            "search:d1:-1",
            "search::0",
            "search:d1:00",
            "post:d1:",
            "comments:d1:p:-1",
            "comments:d1:p:00",
            "candidate-profile::1",
            "candidate-profile:abc:1",
            "candidate-profile:abc:0",
            "candidate-profile:abc:01",
            "direction-expansion:0",
            "direction-expansion:01",
            "unknown:d1:0",
        )
        for work_id in invalid:
            with self.subTest(work_id=work_id):
                with self.assertRaises(ValueError):
                    parse_work_key(work_id)


if __name__ == "__main__":
    unittest.main()
