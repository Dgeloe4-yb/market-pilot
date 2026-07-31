# -*- coding: utf-8 -*-
"""Pure ROI scheduler tests for the v2 realtime funnel."""

from __future__ import annotations

import unittest
from collections import Counter
from types import SimpleNamespace

from research.collector_service import CollectionCheckpoint
from research.scheduler import (
    DirectionStats,
    EvidenceExhausted,
    ExecuteWork,
    ExpandDirections,
    PostState,
    ReleaseFrontier,
    RetryLater,
    TargetReached,
    WorkUnit,
    compare_roi,
    credit_usable_account,
    post_can_continue,
    select_direction,
    select_next_action,
    select_next_work,
)
from research.work_keys import safe_fragment


NOW = "2026-07-28T08:00:00Z"


def config():
    return SimpleNamespace(
        scheduler=SimpleNamespace(
            initial_posts_per_direction=2,
            post_probe_target=10,
            max_initial_comment_pages_per_post=1,
            max_comment_pages_per_post=5,
            max_posts_per_run=30,
        ),
        valid_persona_limit=200,
        query_planner=SimpleNamespace(max_directions=5),
    )


def direction(priority, *, posts=0, calls=0, usable=0, exhausted=False):
    post_ids = [f"p-{priority}-{i}" for i in range(posts)]
    return {
        "search_cursor": None,
        "search_pages": 0,
        "discovered_post_ids": list(post_ids),
        "attempted_post_ids": list(post_ids),
        "processed_post_ids": post_ids,
        "frontier_post_ids": [],
        "frontier_has_more": False,
        "provider_calls": calls,
        "usable_unique_personas": usable,
        "source_exhausted": exhausted,
    }


def work(kind, status="ready"):
    return {
        "kind": kind,
        "status": status,
        "retry_cycle": 0,
        "transient_failure_count": 0,
        "next_retry_at": None,
        "last_safe_failure_class": None,
    }


def cooling_search(next_retry_at):
    return {
        **work("search", "cooling_down"),
        "retry_cycle": 1,
        "transient_failure_count": 1,
        "next_retry_at": next_retry_at,
        "last_safe_failure_class": "transient_failure",
    }


def soft_paused_action_state(*, planner_exhausted=True):
    return {
        "provisional_persona_ids": [],
        "direction_state": {
            "d1": {
                **direction(1, calls=6, usable=4, exhausted=True),
                "discovered_post_ids": ["p-high"],
                "attempted_post_ids": ["p-high"],
                "processed_post_ids": ["p-high"],
            },
        },
        "direction_history": [
            {
                "direction_id": "d1",
                "keyword": "猫咪 软便",
                "priority": 1,
                "status": "soft_paused",
            }
        ],
        "post_state": {
            "p-high": {
                "direction_id": "d1",
                "detail_status": "processed",
                "comment_cursor": "page-6",
                "comment_pages": 5,
                "settled_comment_pages": 5,
                "usable_unique_personas": 4,
                "last_page_gain": 2,
                "has_more": True,
            }
        },
        "work_unit_state": {
            "comments:d1:p-high:5": work("comments", "soft_paused"),
        },
        "planner_exhausted": planner_exhausted,
        "expansion_round": 2,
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
    def test_open_post_chain_beats_every_other_direction_search(self):
        profile_work_id = (
            f"candidate-profile:{safe_fragment('author-1')}:1"
        )
        state = {
            "provisional_persona_ids": [],
            "direction_state": {
                "d1": {
                    **direction(1, posts=1, exhausted=True),
                    "discovered_post_ids": ["p1"],
                    "attempted_post_ids": ["p1"],
                    "processed_post_ids": ["p1"],
                },
                "d2": direction(2),
            },
            "direction_history": [
                {
                    "direction_id": "d1",
                    "keyword": "方向一",
                    "priority": 1,
                    "status": "active",
                },
                {
                    "direction_id": "d2",
                    "keyword": "方向二",
                    "priority": 2,
                    "status": "active",
                },
            ],
            "post_state": {
                "p1": {
                    "direction_id": "d1",
                    "detail_status": "processed",
                    "comment_cursor": None,
                    "comment_pages": 0,
                    "settled_comment_pages": 0,
                    "usable_unique_personas": 0,
                    "last_page_gain": 0,
                    "has_more": True,
                }
            },
            "candidate_profile_state": {
                "author-1": {
                    "pending_profile": {
                        "work_unit_id": profile_work_id,
                        "direction_id": "d1",
                        "post_id": "p1",
                        "candidate_id": "candidate:author-1:post",
                        "display_name": "作者",
                        "post_evidence_ref": "src:post:p1",
                        "expression_context_refs": {
                            "ev:post:p1": ["src:post:p1"]
                        },
                        "allowed_evidence_refs": [
                            "ev:post:p1",
                            "src:post:p1",
                        ],
                        "account_snapshot_id": "src:account:author-1",
                        "account_evidence_id": "ev:account:author-1",
                        "source_kind": "post_author",
                        "comment_page_no": None,
                    }
                }
            },
            "work_unit_state": {
                "post:d1:p1": work("post", "completed"),
                "comments:d1:p1:0": work("comments"),
                profile_work_id: work("candidate_profile"),
                "search:d2:0": work("search"),
            },
            "planner_exhausted": True,
            "expansion_round": 0,
        }

        self.assertEqual(
            select_next_action(state, config(), NOW),
            ExecuteWork("comments:d1:p1:0"),
        )
        state["work_unit_state"]["comments:d1:p1:0"][
            "status"
        ] = "completed"
        state["post_state"]["p1"]["comment_pages"] = 1

        self.assertEqual(
            select_next_action(state, config(), NOW),
            ExecuteWork(profile_work_id),
        )

    def test_breadth_selection_releases_one_frontier_post_locally(self):
        state = {
            "provisional_persona_ids": [],
            "direction_state": {
                "d1": {
                    **direction(1),
                    "discovered_post_ids": ["d1-p1", "d1-p2"],
                    "frontier_post_ids": ["d1-p1", "d1-p2"],
                },
                "d2": direction(2),
            },
            "direction_history": [
                {
                    "direction_id": "d1",
                    "keyword": "方向一",
                    "priority": 1,
                    "status": "active",
                },
                {
                    "direction_id": "d2",
                    "keyword": "方向二",
                    "priority": 2,
                    "status": "active",
                },
            ],
            "post_state": {},
            "candidate_profile_state": {},
            "work_unit_state": {"search:d2:0": work("search")},
            "planner_exhausted": True,
            "expansion_round": 0,
        }

        self.assertEqual(
            select_next_action(state, config(), NOW),
            ReleaseFrontier("d1"),
        )

    def test_five_directions_rotate_by_successful_post_count(self):
        direction_ids = [f"d0{index}" for index in range(1, 6)]
        state = {
            "provisional_persona_ids": [],
            "direction_state": {},
            "direction_history": [],
            "post_state": {},
            "candidate_profile_state": {},
            "work_unit_state": {},
            "planner_exhausted": True,
            "expansion_round": 0,
        }
        for priority, direction_id in enumerate(direction_ids, start=1):
            post_ids = [f"{direction_id}-p1", f"{direction_id}-p2"]
            state["direction_state"][direction_id] = {
                **direction(priority),
                "discovered_post_ids": list(post_ids),
                "frontier_post_ids": list(post_ids),
            }
            state["direction_history"].append(
                {
                    "direction_id": direction_id,
                    "keyword": f"方向{priority}",
                    "priority": priority,
                    "status": "active",
                }
            )

        selected = []
        for index in range(10):
            action = select_next_action(state, config(), NOW)
            self.assertIsInstance(action, ReleaseFrontier)
            direction_id = action.direction_id
            selected.append(direction_id)
            direction_state = state["direction_state"][direction_id]
            post_id = direction_state["frontier_post_ids"].pop(0)
            direction_state["attempted_post_ids"].append(post_id)
            direction_state["processed_post_ids"].append(post_id)
            state["post_state"][post_id] = {
                "direction_id": direction_id,
                "detail_status": "processed",
                "comment_cursor": None,
                "comment_pages": 1,
                "settled_comment_pages": 1,
                "usable_unique_personas": 0,
                "last_page_gain": 0,
                "has_more": False,
            }
            if not direction_state["frontier_post_ids"] and index < 9:
                direction_state["source_exhausted"] = True
                next(
                    item
                    for item in state["direction_history"]
                    if item["direction_id"] == direction_id
                )["status"] = "exhausted"

        self.assertEqual(
            selected,
            [
                "d01", "d02", "d03", "d04", "d05",
                "d01", "d02", "d03", "d04", "d05",
            ],
        )

    def test_adaptive_action_uses_roi_then_productive_comment_page(self):
        d1 = direction(1, posts=2, calls=10, usable=1)
        d1["discovered_post_ids"].append("d1-next")
        d1["frontier_post_ids"] = ["d1-next"]
        d2 = direction(2, posts=2, calls=4, usable=2)
        d2["discovered_post_ids"].append("d2-next")
        d2["frontier_post_ids"] = ["d2-next"]
        state = {
            "provisional_persona_ids": [],
            "direction_state": {"d1": d1, "d2": d2},
            "direction_history": [
                {
                    "direction_id": "d1",
                    "keyword": "方向一",
                    "priority": 1,
                    "status": "active",
                },
                {
                    "direction_id": "d2",
                    "keyword": "方向二",
                    "priority": 2,
                    "status": "active",
                },
            ],
            "post_state": {},
            "candidate_profile_state": {},
            "work_unit_state": {},
            "planner_exhausted": True,
            "expansion_round": 0,
        }

        self.assertEqual(
            select_next_action(state, config(), NOW),
            ReleaseFrontier("d2"),
        )

        state["post_state"]["p-2-0"] = {
            "direction_id": "d2",
            "detail_status": "processed",
            "comment_cursor": "page-2",
            "comment_pages": 1,
            "settled_comment_pages": 1,
            "usable_unique_personas": 2,
            "last_page_gain": 1,
            "has_more": True,
        }
        state["work_unit_state"]["comments:d2:p-2-0:1"] = work(
            "comments"
        )

        self.assertEqual(
            select_next_action(state, config(), NOW),
            ExecuteWork("comments:d2:p-2-0:1"),
        )

    def test_ready_breadth_work_wins_over_soft_paused_comments(self):
        state = soft_paused_action_state()
        state["direction_state"]["d2"] = direction(2)
        state["direction_history"].append(
            {
                "direction_id": "d2",
                "keyword": "猫咪 零食",
                "priority": 2,
                "status": "active",
            }
        )
        state["work_unit_state"]["search:d2:0"] = work("search")

        self.assertEqual(
            select_next_action(state, config(), NOW),
            ExecuteWork("search:d2:0"),
        )

    def test_soft_paused_comment_resumes_after_breadth_exhaustion(self):
        state = soft_paused_action_state()

        self.assertEqual(
            select_next_action(state, config(), NOW),
            ExecuteWork("comments:d1:p-high:5"),
        )

    def test_soft_paused_direction_releases_one_active_slot(self):
        state = soft_paused_action_state(planner_exhausted=False)
        for index in range(2, 6):
            direction_id = f"d{index}"
            state["direction_state"][direction_id] = direction(index)
            state["direction_history"].append(
                {
                    "direction_id": direction_id,
                    "keyword": f"方向{index}",
                    "priority": index,
                    "status": "active",
                }
            )
            state["work_unit_state"][f"search:{direction_id}:0"] = (
                cooling_search(f"2026-07-28T08:{10 + index}:00Z")
            )

        self.assertEqual(
            select_next_action(state, config(), NOW),
            ExpandDirections(slot_count=1, expansion_round=3),
        )

    def test_soft_paused_comments_use_stable_gain_page_and_id_order(self):
        state = soft_paused_action_state()
        state["direction_state"]["d1"]["processed_post_ids"] = [
            "p-high",
            "p-fewer",
            "p-lower",
        ]
        state["direction_state"]["d1"]["discovered_post_ids"] = [
            "p-high",
            "p-fewer",
            "p-lower",
        ]
        state["direction_state"]["d1"]["attempted_post_ids"] = [
            "p-high",
            "p-fewer",
            "p-lower",
        ]
        state["post_state"].update(
            {
                "p-fewer": {
                    "direction_id": "d1",
                    "detail_status": "processed",
                    "comment_cursor": "next",
                    "comment_pages": 4,
                    "settled_comment_pages": 4,
                    "usable_unique_personas": 3,
                    "last_page_gain": 2,
                    "has_more": True,
                },
                "p-lower": {
                    "direction_id": "d1",
                    "detail_status": "processed",
                    "comment_cursor": "next",
                    "comment_pages": 3,
                    "settled_comment_pages": 3,
                    "usable_unique_personas": 3,
                    "last_page_gain": 1,
                    "has_more": True,
                },
            }
        )
        state["work_unit_state"].update(
            {
                "comments:d1:p-fewer:4": work("comments", "soft_paused"),
                "comments:d1:p-lower:3": work("comments", "soft_paused"),
            }
        )

        self.assertEqual(
            select_next_action(state, config(), NOW),
            ExecuteWork("comments:d1:p-fewer:4"),
        )

    def test_target_200_has_absolute_priority_over_all_other_work(self):
        state = state_with_three_directions()
        state.update({
            "provisional_persona_ids": [
                f"persona-{index}" for index in range(200)
            ],
            "direction_history": [
                {
                    "direction_id": direction_id,
                    "keyword": direction_id,
                    "priority": index,
                    "status": "active",
                }
                for index, direction_id in enumerate(
                    ("d1", "d2", "d3"), start=1
                )
            ],
            "work_unit_state": {
                "search:d1:0": {
                    "kind": "search",
                    "status": "ready",
                    "retry_cycle": 0,
                    "transient_failure_count": 0,
                    "next_retry_at": None,
                    "last_safe_failure_class": None,
                }
            },
            "planner_exhausted": False,
            "expansion_round": 0,
        })

        self.assertEqual(
            select_next_action(state, config(), NOW),
            TargetReached(),
        )

    def test_post_cap_drains_the_open_thirtieth_post_before_stopping(self):
        profile_work_id = (
            f"candidate-profile:{safe_fragment('author-30')}:1"
        )
        post_ids = [f"post-{index}" for index in range(1, 31)]
        state = {
            "provisional_persona_ids": [],
            "processed_post_count": 30,
            "direction_state": {
                "d1": {
                    **direction(1),
                    "search_cursor": "page-2",
                    "search_pages": 1,
                    "discovered_post_ids": list(post_ids),
                    "attempted_post_ids": list(post_ids),
                    "processed_post_ids": list(post_ids),
                    "frontier_has_more": True,
                },
            },
            "direction_history": [
                {
                    "direction_id": "d1",
                    "keyword": "direction one",
                    "priority": 1,
                    "status": "active",
                }
            ],
            "post_state": {
                "post-30": {
                    "direction_id": "d1",
                    "detail_status": "processed",
                    "comment_cursor": None,
                    "comment_pages": 0,
                    "settled_comment_pages": 0,
                    "usable_unique_personas": 0,
                    "last_page_gain": 0,
                    "has_more": False,
                }
            },
            "candidate_profile_state": {
                "author-30": {
                    "pending_profile": {
                        "work_unit_id": profile_work_id,
                        "direction_id": "d1",
                        "post_id": "post-30",
                        "candidate_id": "candidate:author-30:post",
                        "display_name": "Author 30",
                        "post_evidence_ref": "src:post:post-30",
                        "expression_context_refs": {
                            "ev:post:post-30": [
                                "src:post:post-30"
                            ]
                        },
                        "allowed_evidence_refs": [
                            "ev:post:post-30",
                            "src:post:post-30",
                        ],
                        "account_snapshot_id": None,
                        "account_evidence_id": None,
                        "source_kind": "post_author",
                        "comment_page_no": None,
                    }
                }
            },
            "work_unit_state": {
                "comments:d1:post-30:0": {
                    **work("comments", "exhausted"),
                    "last_safe_failure_class": "content_failure",
                },
                profile_work_id: work("candidate_profile"),
            },
            "planner_exhausted": False,
            "expansion_round": 0,
        }

        self.assertEqual(
            select_next_action(state, config(), NOW),
            ExecuteWork(profile_work_id),
        )

    def test_soft_post_threshold_continues_ready_search_work(self):
        post_ids = [f"post-{index}" for index in range(1, 31)]
        state = {
            "provisional_persona_ids": [],
            "processed_post_count": 30,
            "direction_state": {
                "d1": {
                    **direction(1),
                    "search_cursor": "page-2",
                    "search_pages": 1,
                    "discovered_post_ids": list(post_ids),
                    "attempted_post_ids": list(post_ids),
                    "processed_post_ids": list(post_ids),
                    "frontier_has_more": True,
                },
            },
            "direction_history": [
                {
                    "direction_id": "d1",
                    "keyword": "direction one",
                    "priority": 1,
                    "status": "active",
                }
            ],
            "post_state": {},
            "candidate_profile_state": {},
            "work_unit_state": {
                "search:d1:1": work("search"),
            },
            "planner_exhausted": False,
            "expansion_round": 0,
        }

        self.assertEqual(
            select_next_action(state, config(), NOW),
            ExecuteWork("search:d1:1"),
        )

    def test_soft_post_threshold_executes_a_locally_released_post(self):
        processed = [f"post-{index}" for index in range(1, 31)]
        state = {
            "provisional_persona_ids": [],
            "processed_post_count": 30,
            "direction_state": {
                "d1": {
                    **direction(1),
                    "discovered_post_ids": [*processed, "post-31"],
                    "attempted_post_ids": list(processed),
                    "processed_post_ids": list(processed),
                },
            },
            "direction_history": [
                {
                    "direction_id": "d1",
                    "keyword": "direction one",
                    "priority": 1,
                    "status": "active",
                }
            ],
            "post_state": {
                "post-31": {
                    "direction_id": "d1",
                    "detail_status": "pending",
                    "comment_cursor": None,
                    "comment_pages": 0,
                    "settled_comment_pages": 0,
                    "usable_unique_personas": 0,
                    "last_page_gain": 0,
                    "has_more": True,
                }
            },
            "candidate_profile_state": {},
            "work_unit_state": {
                "post:d1:post-31": work("post"),
            },
            "planner_exhausted": False,
            "expansion_round": 0,
        }

        self.assertEqual(
            select_next_action(state, config(), NOW),
            ExecuteWork("post:d1:post-31"),
        )

    def test_scheduler_rejects_ghost_work_reference(self):
        state = {
            "provisional_persona_ids": [],
            "direction_state": {
                "d1": direction(1, exhausted=True),
            },
            "direction_history": [
                {
                    "direction_id": "d1",
                    "keyword": "猫咪软便",
                    "priority": 1,
                    "status": "active",
                }
            ],
            "post_state": {},
            "candidate_profile_state": {},
            "work_unit_state": {
                "comments:d1:ghost-post:0": work("comments"),
            },
            "planner_exhausted": True,
            "expansion_round": 0,
        }

        with self.assertRaises(ValueError):
            select_next_action(state, config(), NOW)

    def test_transient_d04_does_not_block_ready_d05(self):
        state = {
            "provisional_persona_ids": [],
            "direction_state": {
                "d04": direction(4),
                "d05": direction(5),
            },
            "direction_history": [
                {
                    "direction_id": "d04",
                    "keyword": "方向四",
                    "priority": 4,
                    "status": "active",
                },
                {
                    "direction_id": "d05",
                    "keyword": "方向五",
                    "priority": 5,
                    "status": "active",
                },
            ],
            "post_state": {},
            "work_unit_state": {
                "search:d04:0": {
                    "kind": "search",
                    "status": "cooling_down",
                    "retry_cycle": 1,
                    "transient_failure_count": 1,
                    "next_retry_at": "2026-07-28T08:01:00Z",
                    "last_safe_failure_class": "transient_failure",
                },
                "search:d05:0": {
                    "kind": "search",
                    "status": "ready",
                    "retry_cycle": 0,
                    "transient_failure_count": 0,
                    "next_retry_at": None,
                    "last_safe_failure_class": None,
                },
            },
            "planner_exhausted": True,
            "expansion_round": 1,
        }

        self.assertEqual(
            select_next_action(state, config(), NOW),
            ExecuteWork("search:d05:0"),
        )

    def test_all_cooling_returns_earliest_retry_without_sleeping(self):
        state = {
            "provisional_persona_ids": [],
            "direction_state": {
                f"d{index}": direction(index) for index in range(1, 3)
            },
            "direction_history": [
                {
                    "direction_id": f"d{index}",
                    "keyword": f"方向{index}",
                    "priority": index,
                    "status": "active",
                }
                for index in range(1, 3)
            ],
            "post_state": {},
            "work_unit_state": {
                "search:d1:0": cooling_search("2026-07-28T08:02:00Z"),
                "search:d2:0": cooling_search("2026-07-28T08:01:00Z"),
            },
            "planner_exhausted": True,
            "expansion_round": 1,
        }

        self.assertEqual(
            select_next_action(state, config(), NOW),
            RetryLater("2026-07-28T08:01:00Z"),
        )

    def test_exhausted_slot_requests_one_batched_expansion(self):
        state = {
            "provisional_persona_ids": [],
            "direction_state": {
                f"d{index}": direction(index, exhausted=True)
                for index in range(1, 4)
            },
            "direction_history": [
                {
                    "direction_id": f"d{index}",
                    "keyword": f"方向{index}",
                    "priority": index,
                    "status": "exhausted",
                }
                for index in range(1, 4)
            ],
            "post_state": {},
            "work_unit_state": {},
            "planner_exhausted": False,
            "expansion_round": 1,
        }

        self.assertEqual(
            select_next_action(state, config(), NOW),
            ExpandDirections(slot_count=5, expansion_round=2),
        )

    def test_persisted_expansion_retry_reuses_its_round_and_open_slots(self):
        base = {
            "provisional_persona_ids": [],
            "direction_state": {
                f"d{index}": direction(index, exhausted=True)
                for index in range(1, 4)
            },
            "direction_history": [
                {
                    "direction_id": f"d{index}",
                    "keyword": f"方向{index}",
                    "priority": index,
                    "status": "exhausted",
                }
                for index in range(1, 4)
            ],
            "post_state": {},
            "candidate_profile_state": {},
            "planner_exhausted": False,
            "expansion_round": 1,
        }
        due = {
            **work("direction_expansion", "cooling_down"),
            "retry_cycle": 1,
            "transient_failure_count": 1,
            "next_retry_at": NOW,
            "last_safe_failure_class": "transient_failure",
        }
        recovered = {
            **work("direction_expansion", "ready"),
            "retry_cycle": 2,
        }

        for expansion_work in (due, recovered):
            with self.subTest(status=expansion_work["status"]):
                state = {
                    **base,
                    "work_unit_state": {
                        "direction-expansion:2": expansion_work,
                    },
                }
                self.assertEqual(
                    select_next_action(state, config(), NOW),
                    ExpandDirections(slot_count=5, expansion_round=2),
                )

    def test_five_exhausted_history_directions_request_five_active_slots(self):
        state = {
            "provisional_persona_ids": [],
            "direction_state": {
                f"d{index}": direction(index, exhausted=True)
                for index in range(1, 6)
            },
            "direction_history": [
                {
                    "direction_id": f"d{index}",
                    "keyword": f"历史词{index}",
                    "priority": index,
                    "status": "exhausted",
                }
                for index in range(1, 6)
            ],
            "post_state": {},
            "work_unit_state": {},
            "planner_exhausted": False,
            "expansion_round": 0,
        }

        self.assertEqual(
            select_next_action(state, config(), NOW),
            ExpandDirections(slot_count=5, expansion_round=1),
        )

    def test_four_active_and_six_historical_directions_request_one_slot(self):
        history = [
            {
                "direction_id": f"d{index}",
                "keyword": f"历史词{index}",
                "priority": index,
                "status": "active" if index <= 4 else "exhausted",
            }
            for index in range(1, 7)
        ]
        state = {
            "provisional_persona_ids": [],
            "direction_state": {
                item["direction_id"]: direction(
                    item["priority"],
                    exhausted=item["status"] == "exhausted",
                )
                for item in history
            },
            "direction_history": history,
            "post_state": {},
            "work_unit_state": {
                f"search:d{index}:0": cooling_search(
                    f"2026-07-28T08:{10 + index}:00Z"
                )
                for index in range(1, 5)
            },
            "planner_exhausted": False,
            "expansion_round": 2,
        }

        self.assertEqual(
            select_next_action(state, config(), NOW),
            ExpandDirections(slot_count=1, expansion_round=3),
        )

    def test_cooling_direction_still_occupies_active_slot(self):
        history = [
            {
                "direction_id": f"d{index}",
                "keyword": f"历史词{index}",
                "priority": index,
                "status": "active" if index <= 5 else "exhausted",
            }
            for index in range(1, 10)
        ]
        state = {
            "provisional_persona_ids": [],
            "direction_state": {
                item["direction_id"]: direction(
                    item["priority"],
                    exhausted=item["status"] == "exhausted",
                )
                for item in history
            },
            "direction_history": history,
            "post_state": {},
            "work_unit_state": {
                f"search:d{index}:0": cooling_search(
                    f"2026-07-28T08:{9 + index}:00Z"
                )
                for index in range(1, 6)
            },
            "planner_exhausted": False,
            "expansion_round": 3,
        }

        self.assertEqual(
            select_next_action(state, config(), NOW),
            RetryLater("2026-07-28T08:10:00Z"),
        )

    def test_five_directions_never_request_a_sixth_slot(self):
        state = {
            "provisional_persona_ids": [],
            "direction_state": {
                f"d{index}": direction(index, exhausted=True)
                for index in range(1, 6)
            },
            "direction_history": [
                {
                    "direction_id": f"d{index}",
                    "keyword": f"方向{index}",
                    "priority": index,
                    "status": "exhausted",
                }
                for index in range(1, 6)
            ],
            "post_state": {},
            "work_unit_state": {},
            "planner_exhausted": True,
            "expansion_round": 2,
        }

        self.assertNotIsInstance(
            select_next_action(state, config(), NOW),
            ExpandDirections,
        )

    def test_evidence_exhausted_requires_no_ready_no_cooling_and_no_new(self):
        state = {
            "provisional_persona_ids": [],
            "direction_state": {
                f"d{index}": direction(index, exhausted=True)
                for index in range(1, 6)
            },
            "direction_history": [
                {
                    "direction_id": f"d{index}",
                    "keyword": f"方向{index}",
                    "priority": index,
                    "status": "exhausted",
                }
                for index in range(1, 6)
            ],
            "post_state": {},
            "work_unit_state": {
                "search:d1:0": {
                    "kind": "search",
                    "status": "exhausted",
                    "retry_cycle": 0,
                    "transient_failure_count": 0,
                    "next_retry_at": None,
                    "last_safe_failure_class": "content_failure",
                }
            },
            "planner_exhausted": True,
            "expansion_round": 2,
        }

        self.assertEqual(
            select_next_action(state, config(), NOW),
            EvidenceExhausted(),
        )

    def test_evidence_exhausted_rejects_unclosed_planner_with_ghost_active_slots(self):
        state = {
            "provisional_persona_ids": [],
            "direction_state": {
                f"d{index}": direction(index)
                for index in range(1, 6)
            },
            "direction_history": [
                {
                    "direction_id": f"d{index}",
                    "keyword": f"ghost-{index}",
                    "priority": index,
                    "status": "active",
                }
                for index in range(1, 6)
            ],
            "post_state": {},
            "work_unit_state": {
                f"search:d{index}:0": work("search", "exhausted")
                for index in range(1, 6)
            },
            "planner_exhausted": False,
            "expansion_round": 2,
        }

        with self.assertRaisesRegex(
            ValueError,
            "active direction has no immediate work",
        ):
            select_next_action(state, config(), NOW)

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

    def test_page_zero_can_start_before_any_gain_is_observed(self):
        cfg = config()

        self.assertTrue(
            post_can_continue(
                PostState("page-zero", 0, 0, True, 0),
                cfg.scheduler,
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
