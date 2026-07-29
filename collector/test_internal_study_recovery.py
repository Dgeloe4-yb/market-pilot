# -*- coding: utf-8 -*-
"""Internal action-required recovery contracts."""

from __future__ import annotations

import copy
import unittest
from unittest.mock import patch

from research.recovery import InternalStudyRecovery, prepare_action_required_resume
from resume_study import _parser


NOW = "2026-07-28T08:00:00Z"


def canonical_action_required_envelope():
    closed_circuit = {
        "state": "closed",
        "open_round": 0,
        "next_probe_at": None,
        "probe_work_unit_hash": None,
        "transient_events": [],
    }
    return {
        "schema_version": 3,
        "query_plan": {"frozen": "opaque-to-recovery"},
        "collection_checkpoint": {
            "schema_version": 4,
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
            "started_at": NOW,
            "direction_history": [
                {
                    "direction_id": "d1",
                    "keyword": "猫咪软便",
                    "priority": 1,
                    "status": "active",
                }
            ],
            "work_unit_state": {
                "search:d1:0": {
                    "kind": "search",
                    "status": "ready",
                    "retry_cycle": 0,
                    "transient_failure_count": 0,
                    "next_retry_at": None,
                    "last_safe_failure_class": "global_external_failure",
                }
            },
            "provider_circuit_state": {
                "tikhub": dict(closed_circuit),
                "deepseek": dict(closed_circuit),
            },
            "expansion_round": 0,
            "planner_exhausted": False,
        },
    }


def canonical_comment_action_required_envelope():
    envelope = canonical_action_required_envelope()
    checkpoint = envelope["collection_checkpoint"]
    checkpoint["direction_state"]["d1"].update(
        {
            "processed_post_ids": ["p1"],
            "source_exhausted": True,
        }
    )
    checkpoint["post_state"]["p1"] = {
        "direction_id": "d1",
        "comment_cursor": "cursor-4",
        "comment_pages": 4,
        "usable_unique_personas": 3,
        "last_page_gain": 1,
        "has_more": True,
    }
    checkpoint["processed_post_count"] = 1
    checkpoint["comment_page_count"] = 4
    checkpoint["work_unit_state"]["search:d1:0"].update(
        {
            "status": "completed",
            "last_safe_failure_class": None,
        }
    )
    checkpoint["work_unit_state"]["comments:d1:p1:4"] = {
        "kind": "comments",
        "status": "ready",
        "retry_cycle": 2,
        "transient_failure_count": 1,
        "next_retry_at": None,
        "last_safe_failure_class": "global_external_failure",
    }
    return envelope


class InternalStudyRecoveryTests(unittest.TestCase):
    def test_prepare_resume_increments_only_unique_blocked_work_cycle(self):
        envelope = canonical_action_required_envelope()
        original = copy.deepcopy(envelope)

        resumed = prepare_action_required_resume(envelope)

        work = resumed["collection_checkpoint"]["work_unit_state"][
            "search:d1:0"
        ]
        self.assertEqual(work["retry_cycle"], 1)
        self.assertEqual(work["status"], "ready")
        self.assertIsNone(work["next_retry_at"])
        self.assertIsNone(work["last_safe_failure_class"])
        self.assertEqual(envelope, original)

    def test_prepare_resume_rejects_zero_or_multiple_blocked_work_units(self):
        zero = canonical_action_required_envelope()
        zero["collection_checkpoint"]["work_unit_state"]["search:d1:0"][
            "last_safe_failure_class"
        ] = None
        multiple = canonical_action_required_envelope()
        multiple["collection_checkpoint"]["direction_state"]["d2"] = {
            "search_cursor": None,
            "search_pages": 0,
            "processed_post_ids": [],
            "provider_calls": 0,
            "usable_unique_personas": 0,
            "source_exhausted": False,
        }
        multiple["collection_checkpoint"]["direction_history"].append(
            {
                "direction_id": "d2",
                "keyword": "猫咪零食",
                "priority": 2,
                "status": "active",
            }
        )
        multiple["collection_checkpoint"]["work_unit_state"]["search:d2:0"] = {
            "kind": "search",
            "status": "ready",
            "retry_cycle": 0,
            "transient_failure_count": 0,
            "next_retry_at": None,
            "last_safe_failure_class": "global_external_failure",
        }

        for envelope in (zero, multiple):
            with self.subTest(
                work_units=len(
                    envelope["collection_checkpoint"]["work_unit_state"]
                )
            ):
                with self.assertRaises(ValueError):
                    prepare_action_required_resume(envelope)

    def test_recovery_rejects_ghost_blocked_comment_before_commit(self):
        envelope = canonical_comment_action_required_envelope()
        checkpoint = envelope["collection_checkpoint"]
        checkpoint["work_unit_state"]["comments:d1:ghost-post:4"] = (
            checkpoint["work_unit_state"].pop("comments:d1:p1:4")
        )

        class Repository:
            committed = False

            def action_required_recovery_snapshot(self, _run_id):
                return {
                    "checkpoint": envelope,
                    "checkpoint_json": "corrupt-checkpoint-json",
                    "action_required_code": "provider_authorization_required",
                    "step_error_code": "provider_authorization_required",
                }

            def commit_action_required_recovery(self, *args):
                self.committed = True
                raise AssertionError("corrupt recovery must not commit")

        repository = Repository()

        with self.assertRaises(ValueError):
            InternalStudyRecovery(repository).resume("run-ghost", NOW)

        self.assertFalse(repository.committed)

    def test_recovery_rejects_terminal_global_failure_before_commit(self):
        envelope = canonical_comment_action_required_envelope()
        checkpoint = envelope["collection_checkpoint"]
        checkpoint["direction_history"][0]["status"] = "exhausted"
        checkpoint["work_unit_state"]["comments:d1:p1:4"][
            "status"
        ] = "completed"

        class Repository:
            committed = False

            def action_required_recovery_snapshot(self, _run_id):
                return {
                    "checkpoint": envelope,
                    "checkpoint_json": "terminal-global-json",
                    "action_required_code": "provider_authorization_required",
                    "step_error_code": "provider_authorization_required",
                }

            def commit_action_required_recovery(self, *args):
                self.committed = True
                raise AssertionError("invalid recovery must not commit")

        repository = Repository()

        with self.assertRaises(ValueError):
            InternalStudyRecovery(repository).resume("run-terminal", NOW)

        self.assertFalse(repository.committed)

    def test_prepare_resume_revalidates_transformed_checkpoint(self):
        envelope = canonical_action_required_envelope()

        with patch(
            "research.recovery.CollectionCheckpoint.from_dict",
            wraps=__import__(
                "research.collector_service",
                fromlist=["CollectionCheckpoint"],
            ).CollectionCheckpoint.from_dict,
        ) as from_dict:
            resumed = prepare_action_required_resume(envelope)

        self.assertEqual(from_dict.call_count, 2)
        self.assertEqual(
            from_dict.call_args_list[1].args[0],
            resumed["collection_checkpoint"],
        )

    def test_service_commits_the_transformed_checkpoint_with_exact_cas_token(self):
        envelope = canonical_action_required_envelope()

        class Repository:
            committed = None

            def action_required_recovery_snapshot(self, run_id):
                self.run_id = run_id
                return {
                    "checkpoint": envelope,
                    "checkpoint_json": "exact-original-json",
                    "action_required_code": "provider_authorization_required",
                    "step_error_code": "provider_authorization_required",
                }

            def commit_action_required_recovery(
                self,
                run_id,
                expected_action_required_code,
                expected_step_error_code,
                expected_checkpoint_json,
                resumed,
                now,
            ):
                self.committed = (
                    run_id,
                    expected_action_required_code,
                    expected_step_error_code,
                    expected_checkpoint_json,
                    resumed,
                    now,
                )
                return {"id": run_id, "status": "collecting"}

        repository = Repository()
        result = InternalStudyRecovery(repository).resume("run-1", NOW)

        self.assertEqual(result, {"id": "run-1", "status": "collecting"})
        self.assertEqual(
            repository.committed[0:4],
            (
                "run-1",
                "provider_authorization_required",
                "provider_authorization_required",
                "exact-original-json",
            ),
        )
        self.assertEqual(
            repository.committed[4]["collection_checkpoint"]["work_unit_state"][
                "search:d1:0"
            ]["retry_cycle"],
            1,
        )

    def test_comment_resume_preserves_page_cursor_and_cas_identity(self):
        envelope = canonical_comment_action_required_envelope()
        original = copy.deepcopy(envelope)

        class Repository:
            committed = None

            def action_required_recovery_snapshot(self, run_id):
                return {
                    "checkpoint": envelope,
                    "checkpoint_json": "exact-comment-checkpoint-json",
                    "action_required_code": "provider_authorization_required",
                    "step_error_code": "provider_authorization_required",
                }

            def commit_action_required_recovery(
                self,
                run_id,
                expected_action_required_code,
                expected_step_error_code,
                expected_checkpoint_json,
                resumed,
                now,
            ):
                self.committed = (
                    run_id,
                    expected_action_required_code,
                    expected_step_error_code,
                    expected_checkpoint_json,
                    resumed,
                    now,
                )
                return {"id": run_id, "status": "collecting"}

        repository = Repository()
        result = InternalStudyRecovery(repository).resume("run-1", NOW)
        resumed = repository.committed[4]
        resumed_checkpoint = resumed["collection_checkpoint"]
        resumed_work = resumed_checkpoint["work_unit_state"][
            "comments:d1:p1:4"
        ]

        self.assertEqual(result, {"id": "run-1", "status": "collecting"})
        self.assertEqual(
            repository.committed[0:4],
            (
                "run-1",
                "provider_authorization_required",
                "provider_authorization_required",
                "exact-comment-checkpoint-json",
            ),
        )
        self.assertEqual(
            tuple(resumed_checkpoint["work_unit_state"]),
            tuple(original["collection_checkpoint"]["work_unit_state"]),
        )
        self.assertEqual(
            resumed_checkpoint["post_state"]["p1"]["comment_cursor"],
            "cursor-4",
        )
        self.assertEqual(resumed_work["retry_cycle"], 3)
        self.assertEqual(resumed_work["status"], "ready")
        self.assertIsNone(resumed_work["last_safe_failure_class"])
        self.assertEqual(envelope, original)

    def test_service_returns_none_when_no_action_required_snapshot_exists(self):
        class Repository:
            def action_required_recovery_snapshot(self, _run_id):
                return None

        self.assertIsNone(InternalStudyRecovery(Repository()).resume("run-1", NOW))

    def test_internal_cli_accepts_only_a_run_id(self):
        parser = _parser()
        self.assertEqual(vars(parser.parse_args(["--run-id", "run-1"])), {
            "run_id": "run-1"
        })
        self.assertEqual(
            {action.dest for action in parser._actions},
            {"help", "run_id"},
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
