# -*- coding: utf-8 -*-
"""Pure ROI scheduler tests for the v2 realtime funnel."""

from __future__ import annotations

import unittest
from collections import Counter
from types import SimpleNamespace

from research.collector_service import CollectionCheckpoint
from research.scheduler import (
    DirectionStats,
    PostState,
    WorkUnit,
    compare_roi,
    credit_usable_account,
    post_can_continue,
    select_direction,
    select_next_work,
)


def config():
    return SimpleNamespace(
        scheduler=SimpleNamespace(
            initial_posts_per_direction=2,
            post_probe_target=10,
            max_initial_comment_pages_per_post=3,
            max_comment_pages_per_post=5,
            max_posts_per_run=30,
        ),
        valid_persona_limit=200,
    )


def direction(priority, *, posts=0, calls=0, usable=0, exhausted=False):
    return {
        "search_cursor": None,
        "search_pages": 0,
        "processed_post_ids": [f"p-{priority}-{i}" for i in range(posts)],
        "provider_calls": calls,
        "usable_unique_personas": usable,
        "source_exhausted": exhausted,
    }


def state_with_three_directions():
    return {
        "direction_state": {
            "d1": direction(1),
            "d2": direction(2),
            "d3": direction(3),
        },
        "post_state": {},
        "observed_account_ids": [],
        "provisional_persona_ids": [],
        "processed_post_count": 0,
    }


def checkpoint_payload(**changes):
    payload = {
        "schema_version": 3,
        "direction_state": {
            "d1": {
                "search_cursor": None,
                "search_pages": 0,
                "processed_post_ids": [],
                "provider_calls": 0,
                "usable_unique_personas": 0,
                "source_exhausted": False,
            }
        },
        "post_state": {},
        "observed_account_ids": [],
        "candidate_profile_state": {},
        "provisional_persona_ids": [],
        "processed_post_count": 0,
        "comment_page_count": 0,
        "provider_calls_made": 0,
        "model_calls_made": 0,
        "recoverable_content_failure_count": 0,
        "safe_source_observation_count": 0,
        "stop_reason": None,
        "started_at": "2026-07-28T08:00:00Z",
    }
    payload.update(changes)
    return payload


class RealtimeSchedulerTests(unittest.TestCase):
    def test_roi_counts_new_usable_accounts_over_real_tikhub_calls(self):
        high = DirectionStats(
            "d1", usable_unique=12, provider_calls=6, posts=2,
            initial_priority=2,
        )
        low = DirectionStats(
            "d2", usable_unique=10, provider_calls=10, posts=1,
            initial_priority=1,
        )

        self.assertGreater(compare_roi(high, low), 0)
        self.assertEqual(
            select_direction((low, high)).direction_id,
            "d1",
        )

    def test_roi_ties_use_fewer_posts_then_planner_priority_then_id(self):
        values = (
            DirectionStats("d3", 4, 2, 3, 1),
            DirectionStats("d2", 4, 2, 2, 2),
            DirectionStats("d1", 4, 2, 2, 2),
        )

        self.assertEqual(select_direction(values).direction_id, "d1")

    def test_breadth_probe_opens_at_most_two_image_posts_per_direction(self):
        state = state_with_three_directions()
        units = []
        for index in range(6):
            unit = select_next_work(
                state, config(), {"d1": 1, "d2": 2, "d3": 3}
            )
            units.append(unit)
            post_id = f"{unit.direction_id}-post-{index}"
            state["direction_state"][unit.direction_id][
                "processed_post_ids"
            ].append(post_id)
            state["post_state"][post_id] = {
                "direction_id": unit.direction_id,
                "comment_cursor": None,
                "comment_pages": 3,
                "usable_unique_personas": 0,
                "last_page_gain": 0,
                "has_more": False,
            }
            state["processed_post_count"] += 1

        opened = Counter(
            unit.direction_id for unit in units if unit.kind == "open_post"
        )
        self.assertEqual(opened, Counter({"d1": 2, "d2": 2, "d3": 2}))

    def test_adaptive_work_continues_yielding_post_before_opening_another(self):
        state = {
            "direction_state": {
                "d1": direction(1, posts=2, calls=4, usable=7),
            },
            "post_state": {
                "p1": {
                    "direction_id": "d1",
                    "comment_cursor": "next",
                    "comment_pages": 3,
                    "usable_unique_personas": 7,
                    "last_page_gain": 2,
                    "has_more": True,
                },
            },
            "observed_account_ids": [],
            "provisional_persona_ids": ["persona"] * 7,
            "processed_post_count": 2,
        }

        self.assertEqual(
            select_next_work(state, config(), {"d1": 1}),
            WorkUnit("d1", "continue_comments", "p1"),
        )

    def test_post_stops_at_ten_or_zero_yield_or_five_pages(self):
        cfg = config()
        cases = (
            PostState("p1", 2, 10, True, 2),
            PostState("p2", 2, 5, True, 0),
            PostState("p3", 5, 5, True, 1),
            PostState("p4", 2, 5, False, 1),
        )
        self.assertTrue(
            all(not post_can_continue(item, cfg.scheduler) for item in cases)
        )
        self.assertTrue(
            post_can_continue(
                PostState("p5", 3, 7, True, 2), cfg.scheduler
            )
        )

    def test_initial_post_phase_never_reads_more_than_three_comment_pages(self):
        state = {
            "direction_state": {
                "d1": direction(1, posts=1, calls=4, usable=7),
                "d2": direction(2, posts=0),
            },
            "post_state": {
                "p1": {
                    "direction_id": "d1",
                    "comment_cursor": "next",
                    "comment_pages": 3,
                    "usable_unique_personas": 7,
                    "last_page_gain": 2,
                    "has_more": True,
                },
            },
            "observed_account_ids": [],
            "provisional_persona_ids": ["persona"] * 7,
            "processed_post_count": 1,
        }

        self.assertEqual(
            select_next_work(state, config(), {"d1": 1, "d2": 2}),
            WorkUnit("d2", "open_post", None),
        )

    def test_run_never_opens_thirty_first_unique_post(self):
        state = {
            "direction_state": {
                "d1": direction(1, posts=30, exhausted=False),
            },
            "post_state": {},
            "observed_account_ids": [],
            "provisional_persona_ids": [],
            "processed_post_count": 30,
        }

        self.assertIsNone(select_next_work(state, config()))

    def test_duplicate_account_only_credits_first_discovery_direction(self):
        state = state_with_three_directions()

        self.assertTrue(credit_usable_account(state, "acct-1", "d2"))
        self.assertFalse(credit_usable_account(state, "acct-1", "d1"))
        self.assertEqual(
            state["direction_state"]["d2"]["usable_unique_personas"],
            1,
        )
        self.assertEqual(
            state["direction_state"]["d1"]["usable_unique_personas"],
            0,
        )

    def test_target_reached_returns_no_next_work(self):
        state = state_with_three_directions()
        state["provisional_persona_ids"] = [
            f"persona-{index}" for index in range(200)
        ]

        self.assertIsNone(select_next_work(state, config()))

    def test_v2_checkpoint_round_trips_exact_fields(self):
        payload = checkpoint_payload()

        checkpoint = CollectionCheckpoint.from_dict(
            payload, expected_direction_ids=("d1",)
        )

        self.assertEqual(checkpoint.to_dict(), payload)

    def test_v2_checkpoint_rejects_legacy_extra_and_mismatched_directions(self):
        with self.assertRaises(ValueError):
            CollectionCheckpoint.from_dict(
                {**checkpoint_payload(), "direction_pages": {"d1": 0}},
                expected_direction_ids=("d1",),
            )
        with self.assertRaises(ValueError):
            CollectionCheckpoint.from_dict(
                checkpoint_payload(), expected_direction_ids=("d2",)
            )

    def test_v2_checkpoint_rejects_duplicate_discovery_sequence(self):
        duplicated = checkpoint_payload(
            candidate_profile_state={
                "acct-1": {"discovered_sequence": 1},
                "acct-2": {"discovered_sequence": 1},
            }
        )

        with self.assertRaises(ValueError):
            CollectionCheckpoint.from_dict(
                duplicated, expected_direction_ids=("d1",)
            )


if __name__ == "__main__":
    unittest.main()
