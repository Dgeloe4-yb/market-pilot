# -*- coding: utf-8 -*-
"""Pure resilience state-machine tests. Run with: python test_realtime_resilience.py"""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from research.resilience import (
    authorize_circuit_probe,
    close_circuit,
    closed_circuit,
    delay_seconds,
    next_retry_at,
    record_transient_failure,
    validate_circuit,
)


T0 = "2026-07-28T10:00:00Z"
T0_PLUS_5 = "2026-07-28T10:00:05Z"
T0_PLUS_10 = "2026-07-28T10:00:10Z"
T0_PLUS_20 = "2026-07-28T10:00:20Z"
T0_PLUS_50 = "2026-07-28T10:00:50Z"
T0_PLUS_61 = "2026-07-28T10:01:01Z"

CONFIG = SimpleNamespace(
    initial_backoff_seconds=30,
    max_backoff_seconds=600,
    circuit_failure_threshold=3,
    circuit_window_seconds=60,
    max_retry_after_seconds=600,
)


class ResilienceTests(unittest.TestCase):
    def _opened_circuit(self):
        circuit = closed_circuit()
        circuit = record_transient_failure(circuit, "u1", T0, CONFIG)
        circuit = record_transient_failure(circuit, "u2", T0_PLUS_5, CONFIG)
        return record_transient_failure(circuit, "u3", T0_PLUS_20, CONFIG)

    def test_backoff_is_exponential_capped_and_retry_after_bounded(self):
        self.assertEqual(delay_seconds(1, None, CONFIG), 30)
        self.assertEqual(delay_seconds(2, None, CONFIG), 60)
        self.assertEqual(delay_seconds(6, None, CONFIG), 600)
        self.assertEqual(delay_seconds(9, 900, CONFIG), 600)
        self.assertEqual(delay_seconds(2, 45, CONFIG), 45)
        self.assertEqual(next_retry_at(T0, 2, None, CONFIG), "2026-07-28T10:01:00Z")

    def test_circuit_opens_only_after_three_distinct_units_in_sixty_seconds(self):
        circuit = closed_circuit()
        circuit = record_transient_failure(circuit, "u1", T0, CONFIG)
        circuit = record_transient_failure(circuit, "u1", T0_PLUS_5, CONFIG)
        circuit = record_transient_failure(circuit, "u2", T0_PLUS_10, CONFIG)
        self.assertEqual(circuit["state"], "closed")

        circuit = record_transient_failure(circuit, "u3", T0_PLUS_20, CONFIG)
        self.assertEqual(circuit["state"], "open")
        self.assertEqual(circuit["open_round"], 1)
        self.assertEqual(circuit["next_probe_at"], T0_PLUS_50)

    def test_events_outside_sixty_second_window_are_pruned(self):
        circuit = closed_circuit()
        circuit = record_transient_failure(circuit, "u1", T0, CONFIG)
        circuit = record_transient_failure(circuit, "u2", T0_PLUS_10, CONFIG)
        circuit = record_transient_failure(circuit, "u3", T0_PLUS_61, CONFIG)

        self.assertEqual(circuit["state"], "closed")
        self.assertEqual(
            [event["work_unit_hash"] for event in circuit["transient_events"]],
            ["u2", "u3"],
        )

    def test_half_open_authorizes_exactly_one_probe_and_success_closes(self):
        opened = self._opened_circuit()
        before_due = authorize_circuit_probe(opened, "u4", T0_PLUS_20)
        self.assertFalse(before_due["authorized"])

        first = authorize_circuit_probe(opened, "u4", T0_PLUS_50)
        self.assertTrue(first["authorized"])
        self.assertEqual(first["circuit"]["state"], "half_open")
        second = authorize_circuit_probe(first["circuit"], "u5", T0_PLUS_50)
        self.assertFalse(second["authorized"])
        self.assertEqual(close_circuit(first["circuit"]), closed_circuit())

    def test_half_open_failure_reopens_with_doubled_round(self):
        opened = self._opened_circuit()
        half_open = authorize_circuit_probe(
            opened, "u4", T0_PLUS_50
        )["circuit"]
        reopened = record_transient_failure(
            half_open,
            "u4",
            T0_PLUS_50,
            CONFIG,
        )

        self.assertEqual(reopened["state"], "open")
        self.assertEqual(reopened["open_round"], 2)
        self.assertEqual(reopened["next_probe_at"], "2026-07-28T10:01:50Z")

    def test_validation_rejects_extra_keys_negative_values_and_naive_times(self):
        cases = (
            {**closed_circuit(), "provider_body": "secret"},
            {**closed_circuit(), "open_round": -1},
            {
                **closed_circuit(),
                "state": "open",
                "open_round": 1,
                "next_probe_at": "2026-07-28T10:00:30",
            },
            {
                **closed_circuit(),
                "transient_events": [
                    {
                        "work_unit_hash": "u1",
                        "failed_at": T0,
                        "safe_subtype": "not_allowlisted",
                    }
                ],
            },
        )
        for value in cases:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_circuit(value)


if __name__ == "__main__":
    unittest.main(verbosity=2)
