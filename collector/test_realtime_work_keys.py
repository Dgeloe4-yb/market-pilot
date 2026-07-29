# -*- coding: utf-8 -*-
"""Focused contracts for canonical realtime work keys."""

from __future__ import annotations

import copy
import unittest

from research.work_keys import (
    WorkReference,
    parse_work_key,
    safe_fragment,
    validate_work_graph,
)


def work(kind, status):
    return {
        "kind": kind,
        "status": status,
        "retry_cycle": 0,
        "transient_failure_count": 0,
        "next_retry_at": None,
        "last_safe_failure_class": None,
    }


def valid_pending_graph():
    candidate_work_id = (
        f"candidate-profile:{safe_fragment('acct-1')}:1"
    )
    return {
        "direction_state": {
            "d1": {
                "search_cursor": None,
                "search_pages": 1,
                "discovered_post_ids": ["p1"],
                "attempted_post_ids": ["p1"],
                "processed_post_ids": ["p1"],
                "frontier_post_ids": [],
                "frontier_has_more": False,
                "provider_calls": 3,
                "usable_unique_personas": 0,
                "source_exhausted": True,
            }
        },
        "direction_history": [
            {
                "direction_id": "d1",
                "keyword": "猫咪软便",
                "priority": 1,
                "status": "active",
            }
        ],
        "post_state": {
            "p1": {
                "direction_id": "d1",
                "detail_status": "processed",
                "comment_cursor": "page-2",
                "comment_pages": 1,
                "settled_comment_pages": 0,
                "usable_unique_personas": 0,
                "last_page_gain": 0,
                "has_more": True,
            }
        },
        "candidate_profile_state": {
            "acct-1": {
                "pending_profile": {
                    "work_unit_id": candidate_work_id,
                    "direction_id": "d1",
                    "post_id": "p1",
                    "candidate_id": "candidate:acct-1:source",
                    "display_name": "用户acct-1",
                    "post_evidence_ref": "src:post:p1",
                    "expression_context_refs": {
                        "ev:comment:c1": ["src:post:p1"]
                    },
                    "allowed_evidence_refs": [
                        "ev:comment:c1",
                        "src:post:p1",
                    ],
                    "account_snapshot_id": None,
                    "account_evidence_id": None,
                    "source_kind": "comment_page",
                    "comment_page_no": 0,
                }
            }
        },
        "work_unit_state": {
            "search:d1:0": work("search", "completed"),
            "comments:d1:p1:0": work("comments", "completed"),
            candidate_work_id: work("candidate_profile", "ready"),
        },
        "expansion_round": 0,
    }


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

    def test_accepts_pending_comment_page_and_soft_paused_graphs(self):
        pending = valid_pending_graph()
        references = validate_work_graph(pending)
        candidate_work_id = next(
            work_id
            for work_id, reference in references.items()
            if reference.kind == "candidate_profile"
        )
        self.assertEqual(
            references[candidate_work_id].account_fragment,
            safe_fragment("acct-1"),
        )

        soft_paused = valid_pending_graph()
        soft_paused["candidate_profile_state"] = {}
        candidate_work_id = next(
            work_id
            for work_id, value in soft_paused["work_unit_state"].items()
            if value["kind"] == "candidate_profile"
        )
        del soft_paused["work_unit_state"][candidate_work_id]
        soft_paused["direction_history"][0]["status"] = "soft_paused"
        soft_paused["post_state"]["p1"]["last_page_gain"] = 1
        soft_paused["post_state"]["p1"]["settled_comment_pages"] = 1
        soft_paused["work_unit_state"]["comments:d1:p1:1"] = work(
            "comments", "soft_paused"
        )

        validate_work_graph(soft_paused)

    def test_rejects_comments_for_pending_post_and_ghost_frontier_reference(self):
        pending_post = valid_pending_graph()
        pending_post["post_state"]["p1"].update(
            {
                "detail_status": "pending",
                "settled_comment_pages": 0,
            }
        )
        with self.assertRaisesRegex(ValueError, "processed post"):
            validate_work_graph(pending_post)

        ghost_frontier = valid_pending_graph()
        ghost_frontier["direction_state"]["d1"].update(
            {
                "discovered_post_ids": ["p1"],
                "attempted_post_ids": ["p1"],
                "frontier_post_ids": ["ghost"],
                "frontier_has_more": False,
            }
        )
        with self.assertRaisesRegex(ValueError, "frontier"):
            validate_work_graph(ghost_frontier)

    def test_rejects_next_comment_page_before_previous_page_settles(self):
        state = valid_pending_graph()
        candidate_work_id = next(
            work_id
            for work_id, value in state["work_unit_state"].items()
            if value["kind"] == "candidate_profile"
        )
        del state["work_unit_state"][candidate_work_id]
        state["candidate_profile_state"] = {}
        state["post_state"]["p1"].update(
            {
                "comment_pages": 1,
                "settled_comment_pages": 0,
            }
        )
        state["work_unit_state"]["comments:d1:p1:1"] = work(
            "comments", "ready"
        )

        with self.assertRaisesRegex(ValueError, "settled"):
            validate_work_graph(state)

    def test_rejects_cross_reference_corruption(self):
        def kind_mismatch(state):
            candidate_work_id = next(
                work_id
                for work_id, value in state["work_unit_state"].items()
                if value["kind"] == "candidate_profile"
            )
            state["work_unit_state"][candidate_work_id]["kind"] = "comments"

        def completed_with_global_failure(state):
            state["work_unit_state"]["search:d1:0"][
                "last_safe_failure_class"
            ] = "global_external_failure"

        def ready_with_transient_failure(state):
            candidate_work_id = next(
                work_id
                for work_id, value in state["work_unit_state"].items()
                if value["kind"] == "candidate_profile"
            )
            state["work_unit_state"][candidate_work_id][
                "last_safe_failure_class"
            ] = "transient_failure"

        def cooling_with_global_failure(state):
            candidate_work_id = next(
                work_id
                for work_id, value in state["work_unit_state"].items()
                if value["kind"] == "candidate_profile"
            )
            state["work_unit_state"][candidate_work_id].update(
                {
                    "status": "cooling_down",
                    "retry_cycle": 1,
                    "transient_failure_count": 1,
                    "next_retry_at": "2026-07-28T08:01:00Z",
                    "last_safe_failure_class": "global_external_failure",
                }
            )

        def missing_direction(state):
            pending = state["candidate_profile_state"]["acct-1"][
                "pending_profile"
            ]
            pending["direction_id"] = "ghost"

        def missing_post(state):
            state["candidate_profile_state"]["acct-1"][
                "pending_profile"
            ]["post_id"] = "ghost"

        def post_owned_by_other_direction(state):
            state["direction_state"]["d2"] = {
                **state["direction_state"]["d1"],
                "processed_post_ids": ["p1"],
            }
            state["post_state"]["p1"]["direction_id"] = "d2"

        def comment_page_ahead_of_cursor(state):
            del state["work_unit_state"]["comments:d1:p1:0"]
            state["work_unit_state"]["comments:d1:p1:2"] = work(
                "comments", "completed"
            )

        def comment_page_behind_without_terminal_status(state):
            state["work_unit_state"]["comments:d1:p1:0"][
                "status"
            ] = "ready"

        def candidate_without_pending_payload(state):
            state["candidate_profile_state"] = {}

        def duplicate_pending_work(state):
            state["candidate_profile_state"]["acct-2"] = copy.deepcopy(
                state["candidate_profile_state"]["acct-1"]
            )

        def candidate_fragment_mismatch(state):
            candidate_work_id = next(
                work_id
                for work_id, value in state["work_unit_state"].items()
                if value["kind"] == "candidate_profile"
            )
            replacement = f"candidate-profile:{'0' * 20}:1"
            state["work_unit_state"][replacement] = state[
                "work_unit_state"
            ].pop(candidate_work_id)
            state["candidate_profile_state"]["acct-1"][
                "pending_profile"
            ]["work_unit_id"] = replacement

        def comment_source_without_page(state):
            state["candidate_profile_state"]["acct-1"][
                "pending_profile"
            ]["comment_page_no"] = None

        def comment_pending_without_completed_source_page(state):
            del state["work_unit_state"]["comments:d1:p1:0"]

        def old_comment_pending_with_later_work(state):
            state["post_state"]["p1"]["comment_pages"] = 2
            state["work_unit_state"]["comments:d1:p1:1"] = work(
                "comments", "completed"
            )
            state["work_unit_state"]["comments:d1:p1:2"] = work(
                "comments", "ready"
            )

        def author_source_with_page(state):
            pending = state["candidate_profile_state"]["acct-1"][
                "pending_profile"
            ]
            pending["source_kind"] = "post_author"
            pending["comment_page_no"] = 0

        def expansion_round_mismatch(state):
            state["work_unit_state"]["direction-expansion:3"] = work(
                "direction_expansion", "ready"
            )

        def multiple_nonterminal_expansions(state):
            state["expansion_round"] = 1
            state["work_unit_state"]["direction-expansion:1"] = work(
                "direction_expansion", "ready"
            )
            state["work_unit_state"]["direction-expansion:2"] = work(
                "direction_expansion", "cooling_down"
            )
            state["work_unit_state"]["direction-expansion:2"].update(
                {
                    "retry_cycle": 1,
                    "transient_failure_count": 1,
                    "next_retry_at": "2026-07-28T08:01:00Z",
                    "last_safe_failure_class": "transient_failure",
                }
            )

        def active_direction_without_immediate_work(state):
            candidate_work_id = next(
                work_id
                for work_id, value in state["work_unit_state"].items()
                if value["kind"] == "candidate_profile"
            )
            del state["work_unit_state"][candidate_work_id]
            state["candidate_profile_state"] = {}

        def soft_paused_direction_without_soft_work(state):
            state["direction_history"][0]["status"] = "soft_paused"

        mutations = (
            kind_mismatch,
            completed_with_global_failure,
            ready_with_transient_failure,
            cooling_with_global_failure,
            missing_direction,
            missing_post,
            post_owned_by_other_direction,
            comment_page_ahead_of_cursor,
            comment_page_behind_without_terminal_status,
            candidate_without_pending_payload,
            duplicate_pending_work,
            candidate_fragment_mismatch,
            comment_source_without_page,
            comment_pending_without_completed_source_page,
            old_comment_pending_with_later_work,
            author_source_with_page,
            expansion_round_mismatch,
            multiple_nonterminal_expansions,
            active_direction_without_immediate_work,
            soft_paused_direction_without_soft_work,
        )
        for mutate in mutations:
            state = valid_pending_graph()
            mutate(state)
            with self.subTest(mutation=mutate.__name__):
                with self.assertRaises(ValueError):
                    validate_work_graph(state)


if __name__ == "__main__":
    unittest.main()
