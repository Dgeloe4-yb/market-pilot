import unittest

from research.completion import CollectionOutcome, canonical_digest


_DIGEST = "a" * 64


class CanonicalDigestTests(unittest.TestCase):
    def test_digest_is_stable_across_mapping_order(self):
        left = canonical_digest("checkpoint:v5", {"a": 1, "b": ["x"]})
        right = canonical_digest("checkpoint:v5", {"b": ["x"], "a": 1})

        self.assertEqual(left, right)

    def test_digest_changes_when_a_bound_field_changes(self):
        left = canonical_digest("checkpoint:v5", {"eligible_total": 1})
        right = canonical_digest("checkpoint:v5", {"eligible_total": 2})

        self.assertNotEqual(left, right)


class CollectionOutcomeTests(unittest.TestCase):
    def test_complete_limited_requires_a_nonempty_subtarget_sample(self):
        outcome = CollectionOutcome(
            kind="complete_limited",
            checkpoint_digest=_DIGEST,
            close_reason="tikhub_cost_cap",
            eligible_total=19,
            sample_target_met=False,
        )

        self.assertEqual(outcome.eligible_total, 19)

    def test_complete_target_requires_target_met_and_at_least_200(self):
        with self.assertRaises(ValueError):
            CollectionOutcome(
                kind="complete_target",
                checkpoint_digest=_DIGEST,
                close_reason="target_reached",
                eligible_total=199,
                sample_target_met=True,
            )

    def test_no_valid_persona_is_terminal_without_a_panel_sample(self):
        outcome = CollectionOutcome(
            kind="no_valid_persona",
            checkpoint_digest=_DIGEST,
            close_reason="source_exhausted",
            eligible_total=0,
            sample_target_met=False,
        )

        self.assertFalse(outcome.successful_completion)

    def test_retry_later_cannot_claim_collection_is_closed(self):
        with self.assertRaises(ValueError):
            CollectionOutcome(
                kind="retry_later",
                checkpoint_digest=_DIGEST,
                close_reason="tikhub_cost_cap",
                eligible_total=1,
                sample_target_met=False,
                available_at="2026-07-30T01:02:03Z",
                public_code="source_temporarily_unavailable",
            )

    def test_action_required_uses_only_safe_public_code(self):
        with self.assertRaises(ValueError):
            CollectionOutcome(
                kind="action_required",
                checkpoint_digest=_DIGEST,
                public_code="provider_payment_required",
            )


if __name__ == "__main__":
    unittest.main()
