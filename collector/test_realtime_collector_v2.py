# -*- coding: utf-8 -*-
"""Focused contracts for the v2 streaming collector."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from research.candidate_profiles import (
    CandidateEvidencePacket,
    CandidateProfile,
    CandidateProfileBatchService,
    CandidateProfileFailure,
    DimensionValue,
)
from research.collector_service import (
    CollectionCheckpoint,
    CollectionResult,
    RealtimeCollector,
)
from research.dto import (
    AccountDTO,
    CommentDTO,
    CommentPageDTO,
    PostDTO,
    ReplyDTO,
    SearchPageDTO,
)
from research.errors import ProviderError
from research.filters import should_fetch_account
from research.pipeline import StepContext
from research.query_planner import (
    DirectionExpansion,
    PersonaDimension,
    PlannerOutputInvalid,
    QueryPlan,
    RequestedSource,
    SearchDirection,
    TargetConstraint,
)
from research.repository import ProviderBudgetExceeded
from research.scheduler import ExecuteWork, ExpandDirections, select_next_action
from research.work_keys import parse_work_key


NOW = "2026-07-28T08:00:00Z"


def valid_v4_checkpoint():
    return {
        "schema_version": 4,
        "direction_state": {
            "direction-1": {
                "search_cursor": None,
                "search_pages": 0,
                "discovered_post_ids": [],
                "attempted_post_ids": [],
                "processed_post_ids": [],
                "frontier_post_ids": [],
                "frontier_has_more": False,
                "provider_calls": 0,
                "usable_unique_personas": 0,
                "source_exhausted": False,
            }
        },
        "direction_history": [
            {
                "direction_id": "direction-1",
                "keyword": "猫咪肠胃零食",
                "priority": 1,
                "status": "active",
            }
        ],
        "post_state": {},
        "work_unit_state": {
            "search:direction-1:0": {
                "kind": "search",
                "status": "ready",
                "retry_cycle": 0,
                "transient_failure_count": 0,
                "next_retry_at": None,
                "last_safe_failure_class": None,
            }
        },
        "provider_circuit_state": {
            "tikhub": {
                "state": "closed",
                "open_round": 0,
                "next_probe_at": None,
                "probe_work_unit_hash": None,
                "transient_events": [],
            },
            "deepseek": {
                "state": "closed",
                "open_round": 0,
                "next_probe_at": None,
                "probe_work_unit_hash": None,
                "transient_events": [],
            },
        },
        "observed_account_ids": [],
        "candidate_profile_state": {},
        "provisional_persona_ids": [],
        "processed_post_count": 0,
        "comment_page_count": 0,
        "provider_calls_made": 0,
        "model_calls_made": 0,
        "recoverable_content_failure_count": 0,
        "safe_source_observation_count": 0,
        "expansion_round": 0,
        "planner_exhausted": False,
        "stop_reason": None,
        "started_at": NOW,
    }


def config(*, target=10, soft_provider_calls=100):
    return SimpleNamespace(
        valid_persona_limit=target,
        panel=SimpleNamespace(target_size=200),
        scheduler=SimpleNamespace(
            initial_posts_per_direction=2,
            post_probe_target=10,
            max_initial_comment_pages_per_post=1,
            max_comment_pages_per_post=5,
            max_posts_per_run=30,
        ),
        candidate_profile=SimpleNamespace(
            max_candidates_per_batch=8,
            max_input_tokens=12000,
            max_output_tokens=2400,
        ),
        budget=SimpleNamespace(
            soft_provider_calls=soft_provider_calls,
            soft_model_calls=100,
        ),
        query_planner=SimpleNamespace(max_directions=5),
        resilience=SimpleNamespace(
            initial_backoff_seconds=30,
            max_backoff_seconds=600,
            circuit_failure_threshold=3,
            circuit_window_seconds=60,
            max_retry_after_seconds=600,
        ),
        collection=SimpleNamespace(time_limit_seconds=1800),
        retention=SimpleNamespace(candidate_days=7),
    )


def plan(*, constraint=None, keywords=None):
    keywords = tuple(keywords or ("猫咪肠胃零食",))
    return QueryPlan(
        research_question="养猫人怎样选择肠胃敏感猫零食？",
        requested_sources=(RequestedSource("rednote", True),),
        target_constraints=((constraint,) if constraint is not None else ()),
        persona_dimension_schema=(
            PersonaDimension(
                "buying_signal",
                "购买信号",
                "本人公开表达的购买兴趣",
                "short_text",
                "只使用本人表达及同帖上下文",
                True,
            ),
        ),
        search_directions=tuple(
            SearchDirection(
                f"direction-{index}",
                keyword,
                "寻找真实购买和喂养信号",
                "作者帖子与评论者表达",
                index,
            )
            for index, keyword in enumerate(keywords, start=1)
        ),
    )


def post(post_id, author_id, text, *, media="image"):
    return PostDTO(
        "rednote",
        post_id,
        author_id,
        "猫咪零食记录",
        text,
        (),
        "2026-07-27T08:00:00Z",
        NOW,
        (media,),
        1,
        {"count": 1, "items": [{"type": media}]},
        None,
    )


def account(account_id):
    return AccountDTO(
        "rednote",
        account_id,
        f"用户{account_id}",
        "",
        None,
        None,
        None,
        None,
        NOW,
    )


def comment(comment_id, post_id, account_id, text):
    return CommentDTO(
        "rednote",
        comment_id,
        post_id,
        account_id,
        f"用户{account_id}",
        text,
        "2026-07-27T09:00:00Z",
        NOW,
        (),
    )


class FakeRepository:
    def __init__(self):
        self.usage = {
            "provider_calls_made": 0,
            "model_calls_made": 0,
        }
        self.completed = set()
        self.checkpoints = []
        self.candidates = {}
        self.profiles = {}

    def is_cancel_requested(self, _run_id):
        return False

    def assert_provider_budget(self, *_args):
        return None

    def get_usage_totals(self, _run_id):
        return dict(self.usage)

    def get_completed_provider_result(
        self,
        _run_id,
        call_key,
        _stage,
        _provider,
        _operation,
        _request,
        *,
        now,
    ):
        del now
        if call_key not in self.completed:
            return None
        return {"provider_call_id": f"call:{call_key}"}

    def complete(self, call_key):
        if call_key not in self.completed:
            self.completed.add(call_key)
            self.usage["provider_calls_made"] += 1

    def fail(self):
        self.usage["provider_calls_made"] += 1

    def save_step_checkpoint(
        self, run_id, step_name, checkpoint, now
    ):
        self.checkpoints.append((run_id, step_name, checkpoint, now))

    def list_collection_asset_ids(self, run_id):
        return {
            "observation_ids": [],
            "persona_ids": sorted(
                row["accepted_persona_id"]
                for row in self.candidates.values()
                if row["study_run_id"] == run_id
                and row["filter_status"] == "accepted"
                and row["accepted_persona_id"] is not None
            ),
        }

    def record_study_candidate(
        self,
        run_id,
        source_account_id,
        account_snapshot_id,
        filter_status,
        reason_code,
        audit,
        ephemeral_body,
        accepted_persona_id,
        config,
        now,
    ):
        del account_snapshot_id, ephemeral_body, config, now
        row = {
            "study_run_id": run_id,
            "source_account_id": source_account_id,
            "filter_status": filter_status,
            "reason_code": reason_code,
            "audit": audit,
            "accepted_persona_id": accepted_persona_id,
        }
        self.candidates[source_account_id] = row
        return row

    def upsert_study_persona_profile(
        self,
        run_id,
        source_account_id,
        persona_id,
        persona_version_id,
        discovered_sequence,
        evidence_depth,
        cohort_eligibility,
        dimension_values,
        allowed_evidence_refs,
        now,
    ):
        del now
        existing = self.profiles.get(source_account_id)
        if discovered_sequence is None:
            discovered_sequence = (
                existing["discovered_sequence"]
                if existing is not None
                else len(self.profiles) + 1
            )
        row = {
            "study_run_id": run_id,
            "source_account_id": source_account_id,
            "persona_id": persona_id,
            "persona_version_id": persona_version_id,
            "discovered_sequence": discovered_sequence,
            "evidence_depth": evidence_depth,
            "cohort_eligibility": cohort_eligibility,
            "dimension_values": dimension_values,
            "allowed_evidence_refs": allowed_evidence_refs,
        }
        self.profiles[source_account_id] = row
        return row


class FakeREDnote:
    def __init__(
        self,
        repo,
        summaries,
        details,
        comment_pages,
        accounts=None,
        search_results=None,
    ):
        self.repo = repo
        self.summaries = tuple(summaries)
        self.details = details
        self.comment_pages = comment_pages
        self.accounts = accounts or {}
        self.search_results = search_results or {}
        self.default_search_page = SearchPageDTO(
            "rednote", self.summaries, None, False, NOW
        )
        self.calls = []

    def search_posts(self, keyword, cursor, call_key):
        self.calls.append(("search_posts", keyword, cursor))
        result = self.search_results.get(
            (keyword, cursor), self.default_search_page
        )
        if isinstance(result, Exception):
            self.repo.fail()
            raise result
        self.repo.complete(call_key)
        return result

    def fetch_post(self, post_id, call_key):
        self.calls.append(("fetch_post", post_id))
        detail = self.details[post_id]
        if isinstance(detail, Exception):
            self.repo.fail()
            raise detail
        self.repo.complete(call_key)
        return detail, account(detail.author_account_id)

    def fetch_comments(self, post_id, cursor, call_key):
        self.calls.append(("fetch_comments", post_id, cursor))
        result = self.comment_pages.get(
            (post_id, cursor),
            CommentPageDTO("rednote", post_id, (), None, False, NOW),
        )
        if isinstance(result, Exception):
            self.repo.fail()
            raise result
        self.repo.complete(call_key)
        return result

    def fetch_account(self, account_id, call_key):
        self.calls.append(("fetch_account", account_id))
        result = self.accounts[account_id]
        if isinstance(result, Exception):
            self.repo.fail()
            raise result
        self.repo.complete(call_key)
        return result


class FakeEvidence:
    def __init__(self):
        self.snapshots = {}
        self.post_context = {}
        self.evidence = {}

    def store_snapshot(self, dto, _provider_call_id):
        if isinstance(dto, AccountDTO):
            identity = dto.source_account_id
            source_type = "account"
        elif isinstance(dto, PostDTO):
            identity = dto.source_post_id
            source_type = "post"
            self.post_context[identity] = (
                f"src:post:{identity}",
                dto.body_text or dto.title,
            )
        elif isinstance(dto, CommentDTO):
            identity = dto.source_comment_id
            source_type = "comment"
        else:
            identity = getattr(dto, "source_reply_id")
            source_type = "reply"
        snapshot_id = f"src:{source_type}:{identity}"
        self.snapshots[snapshot_id] = dto
        return snapshot_id

    def record_observation(self, *_args):
        return f"obs:{len(self.snapshots)}"

    def create_person_expression(
        self, account_id, source_ref, text, context_ref
    ):
        evidence_id = f"ev:{source_ref}"
        self.evidence[evidence_id] = (
            account_id,
            source_ref,
            text,
            context_ref,
        )
        return evidence_id

    def create_account_metadata(self, account_id, source_ref, _now):
        evidence_id = f"ev:account:{source_ref}"
        self.evidence[evidence_id] = (account_id, source_ref)
        return evidence_id

    def load_candidate_evidence_texts(
        self, account_id, expression_context_refs
    ):
        result = {}
        refs = {
            *expression_context_refs,
            *(
                ref
                for context_refs in expression_context_refs.values()
                for ref in context_refs
            ),
        }
        for ref in refs:
            if ref in self.evidence and len(self.evidence[ref]) == 4:
                if self.evidence[ref][0] != account_id:
                    raise ValueError("evidence belongs to another account")
                result[ref] = self.evidence[ref][2]
                continue
            dto = self.snapshots[ref]
            result[ref] = (
                dto.body_text or dto.title
                if isinstance(dto, PostDTO)
                else dto.text
            )
        return result

    def load_account_identity(
        self, account_id, account_snapshot_id, account_evidence_id
    ):
        evidence_account_id, evidence_snapshot_id = self.evidence[
            account_evidence_id
        ]
        if (
            evidence_account_id != account_id
            or evidence_snapshot_id != account_snapshot_id
        ):
            raise ValueError("account identity evidence is misattributed")
        account_dto = self.snapshots[account_snapshot_id]
        if not isinstance(account_dto, AccountDTO):
            raise ValueError("account identity snapshot is invalid")
        return account_dto

    def snapshot_for_post(self, _run_id, post_id):
        return self.post_context[post_id]


class FakePersonaService:
    def __init__(self):
        self.calls = []

    def upsert_real_from_evidence(self, **kwargs):
        self.calls.append(kwargs)
        account_id = kwargs["source_account_id"]
        return f"persona:{account_id}", f"version:{account_id}"


class FakeProfiler:
    def __init__(self, repo, *, cohort_eligibility="evidenced"):
        self.repo = repo
        self.cohort_eligibility = cohort_eligibility
        self.calls = []
        self.packets = []

    def profile(self, packets, dimensions):
        self.packets.extend(packets)
        self.calls.append(tuple(packet.source_account_id for packet in packets))
        self.repo.usage["model_calls_made"] += 1
        return {
            packet.candidate_id: CandidateProfile(
                packet.candidate_id,
                "usable",
                "quality_passed",
                "thin",
                self.cohort_eligibility,
                tuple(
                    DimensionValue(
                        dimension.key,
                        None,
                        "NA",
                        "low",
                        (),
                    )
                    for dimension in dimensions
                ),
            )
            for packet in packets
        }

    def profile_batches(self, packets, dimensions):
        packets = tuple(packets)
        for offset in range(0, len(packets), 8):
            yield self.profile(packets[offset : offset + 8], dimensions)


class PaidSplitProfiler(CandidateProfileBatchService):
    """Exercise the real batch-service yield boundary with a fake response."""

    def __init__(self, repo):
        self.repo = repo
        self.calls = []
        self.max_candidates_per_batch = 8
        self.max_input_tokens = 12000
        self.estimate_tokens = lambda _packet: 1

    def _request(
        self,
        packets,
        dimensions,
        before_request=None,
        retry_cycle=0,
    ):
        del retry_cycle
        packets = tuple(packets)
        if before_request is not None:
            before_request()
        self.calls.append(tuple(packet.source_account_id for packet in packets))
        self.repo.usage["model_calls_made"] += 1
        return SimpleNamespace(
            data={
                "profiles": [
                    {
                        "candidate_id": packet.candidate_id,
                        "relevant": True,
                        "dimension_values": [
                            {
                                "dimension_key": dimension.key,
                                "value": None,
                                "status": "NA",
                                "confidence": "low",
                                "evidence_refs": [],
                            }
                            for dimension in dimensions
                        ],
                    }
                    for packet in packets
                ]
            }
        )


class FailOnceProfiler(FakeProfiler):
    def __init__(self, repo):
        super().__init__(repo)
        self.failed = False

    def profile(self, packets, dimensions):
        if not self.failed:
            self.failed = True
            self.repo.usage["model_calls_made"] += 1
            raise ProviderError(
                "provider_unavailable",
                True,
                "provider_unavailable",
            )
        return super().profile(packets, dimensions)


class OutcomeProfiler(FakeProfiler):
    def __init__(self, repo, outcome):
        super().__init__(repo)
        self.outcome = outcome

    def profile(self, packets, dimensions):
        packets = tuple(packets)
        self.packets.extend(packets)
        self.calls.append(tuple(packet.source_account_id for packet in packets))
        self.repo.usage["model_calls_made"] += 1
        if self.outcome == "content_failure":
            raise ProviderError(
                "invalid_response", False, "invalid_response"
            )
        if self.outcome == "resource_limit":
            raise ProviderError(
                "payment_or_quota_exhausted",
                False,
                "payment_or_quota_exhausted",
            )
        if self.outcome == "ambiguous":
            return {
                packet.candidate_id: CandidateProfileFailure(
                    packet.candidate_id,
                    "relevance_model_limit",
                )
                for packet in packets
            }
        if self.outcome == "rejected":
            return {
                packet.candidate_id: CandidateProfile(
                    packet.candidate_id,
                    "invalid",
                    "insufficient_evidence",
                    "thin",
                    "unknown",
                    tuple(
                        DimensionValue(
                            dimension.key,
                            None,
                            "NA",
                            "low",
                            (),
                        )
                        for dimension in dimensions
                    ),
                )
                for packet in packets
            }
        raise AssertionError(f"unsupported test outcome {self.outcome}")


class NoNewDirectionPlanner:
    def __init__(self):
        self.calls = []

    def expand(
        self,
        existing_plan,
        output_locale,
        yield_summary,
        expansion_round,
        slot_count,
        retry_cycle=0,
        direction_history=(),
    ):
        self.calls.append(
            (
                existing_plan,
                output_locale,
                yield_summary,
                expansion_round,
                slot_count,
                retry_cycle,
                direction_history,
            )
        )
        return DirectionExpansion((), True)


class FailingExpansionPlanner:
    def __init__(self, error):
        self.error = error

    def expand(self, *_args, **_kwargs):
        raise self.error


class Clock:
    def now(self):
        return NOW


def build(
    *,
    summaries,
    details,
    comment_pages=None,
    target=10,
    soft_provider_calls=100,
    query_plan=None,
    cohort_eligibility="evidenced",
    accounts=None,
    search_results=None,
    profiler_factory=None,
    feedback_planner=None,
):
    repo = FakeRepository()
    rednote = FakeREDnote(
        repo,
        summaries,
        details,
        comment_pages or {},
        accounts,
        search_results,
    )
    evidence = FakeEvidence()
    personas = FakePersonaService()
    profiler = (
        profiler_factory(repo)
        if profiler_factory is not None
        else FakeProfiler(
            repo, cohort_eligibility=cohort_eligibility
        )
    )
    query_plan = query_plan or plan()
    collector = RealtimeCollector(
        rednote_client=rednote,
        model_client=SimpleNamespace(),
        evidence_service=evidence,
        persona_service=personas,
        query_plan=query_plan,
        clock=Clock(),
        feedback_planner=feedback_planner,
        candidate_profile_service=profiler,
    )
    ctx = StepContext(
        run={
            "id": "run-1",
            "status": "collecting",
            "current_step": "collecting",
            "execution_mode": "integration",
            "created_at": NOW,
            "step": {"checkpoint": None},
        },
        plan={
            "research_question": plan().research_question,
            "output_locale": "zh-CN",
        },
        config=config(
            target=target, soft_provider_calls=soft_provider_calls
        ),
        repo=repo,
        worker_id="worker-1",
    )
    return collector, ctx, repo, rednote, evidence, personas, profiler


class RealtimeCollectorV2ContractTests(unittest.TestCase):
    def test_elapsed_wall_clock_does_not_stop_collection(self):
        elapsed_times = {
            31: "2026-07-28T08:31:00Z",
            60: "2026-07-28T09:00:00Z",
            120: "2026-07-28T10:00:00Z",
        }

        for elapsed_minutes, current_time in elapsed_times.items():
            with self.subTest(elapsed_minutes=elapsed_minutes):
                collector, ctx, _repo, rednote, *_rest = build(
                    summaries=(),
                    details={},
                )
                collector.clock = SimpleNamespace(
                    now=lambda value=current_time: value
                )

                checkpoint = collector.collect(ctx)

                self.assertNotEqual(checkpoint.stop_reason, "time_limit")
                self.assertIn(
                    checkpoint.stop_reason,
                    {"evidence_exhausted", "sources_exhausted"},
                )
                self.assertEqual(len(rednote.calls), 1)

    @staticmethod
    def _open_due_circuit(state, provider):
        state["provider_circuit_state"][provider] = {
            "state": "open",
            "open_round": 1,
            "next_probe_at": "2026-07-28T07:59:00Z",
            "probe_work_unit_hash": None,
            "transient_events": [],
        }

    @staticmethod
    def _add_second_search_direction(state):
        state["direction_state"]["direction-2"] = {
            "search_cursor": None,
            "search_pages": 0,
            "discovered_post_ids": [],
            "attempted_post_ids": [],
            "processed_post_ids": [],
            "frontier_post_ids": [],
            "frontier_has_more": False,
            "provider_calls": 0,
            "usable_unique_personas": 0,
            "source_exhausted": False,
        }
        state["direction_history"].append(
            {
                "direction_id": "direction-2",
                "keyword": "keyword-2",
                "priority": 2,
                "status": "active",
            }
        )
        state["work_unit_state"]["search:direction-2:0"] = {
            "kind": "search",
            "status": "ready",
            "retry_cycle": 0,
            "transient_failure_count": 0,
            "next_retry_at": None,
            "last_safe_failure_class": None,
        }

    def test_collection_result_enforces_terminal_retry_and_action_contracts(self):
        checkpoint = CollectionCheckpoint.from_dict(valid_v4_checkpoint())

        for disposition in ("target_reached", "evidence_exhausted"):
            with self.subTest(disposition=disposition):
                result = CollectionResult(disposition, checkpoint)
                self.assertEqual(result.disposition, disposition)
        retry = CollectionResult(
            "retry_later",
            checkpoint,
            available_at="2026-07-28T08:00:30Z",
            public_code="source_temporarily_unavailable",
        )
        self.assertEqual(retry.available_at, "2026-07-28T08:00:30Z")
        for kwargs in (
            {"disposition": "retry_later"},
            {
                "disposition": "retry_later",
                "available_at": "2026-07-28T08:00:30Z",
                "public_code": "provider_payment_required",
            },
            {
                "disposition": "action_required",
                "public_code": "source_temporarily_unavailable",
            },
            {
                "disposition": "target_reached",
                "public_code": "provider_authorization_required",
            },
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    CollectionResult(checkpoint=checkpoint, **kwargs)

    def test_b784_topology_continues_after_d04_transient_and_runs_d05(self):
        keywords = tuple(f"keyword-{index}" for index in range(1, 6))
        usable = post("post-5", "author-5", "direct useful expression")
        collector, ctx, _repo, rednote, *_ = build(
            summaries=(),
            details={"post-5": usable},
            search_results={
                ("keyword-4", None): ProviderError(
                    "provider_unavailable",
                    True,
                    "provider_unavailable",
                ),
                ("keyword-5", None): SearchPageDTO(
                    "rednote", (usable,), None, False, NOW
                ),
            },
            query_plan=plan(keywords=keywords),
            target=1,
        )
        checkpoint = valid_v4_checkpoint()
        checkpoint["direction_state"] = {
            f"direction-{index}": {
                "search_cursor": None,
                "search_pages": 0,
                "discovered_post_ids": [],
                "attempted_post_ids": [],
                "processed_post_ids": [],
                "frontier_post_ids": [],
                "frontier_has_more": False,
                "provider_calls": 0,
                "usable_unique_personas": 0,
                "source_exhausted": index <= 3,
            }
            for index in range(1, 6)
        }
        checkpoint["direction_history"] = [
            {
                "direction_id": f"direction-{index}",
                "keyword": f"keyword-{index}",
                "priority": index,
                "status": "exhausted" if index <= 3 else "active",
            }
            for index in range(1, 6)
        ]
        checkpoint["work_unit_state"] = {
            **{
                f"search:direction-{index}:0": {
                    "kind": "search",
                    "status": "exhausted",
                    "retry_cycle": 0,
                    "transient_failure_count": 0,
                    "next_retry_at": None,
                    "last_safe_failure_class": None,
                }
                for index in range(1, 4)
            },
            **{
                f"search:direction-{index}:0": {
                    "kind": "search",
                    "status": "ready",
                    "retry_cycle": 0,
                    "transient_failure_count": 0,
                    "next_retry_at": None,
                    "last_safe_failure_class": None,
                }
                for index in (4, 5)
            },
        }
        checkpoint["planner_exhausted"] = True
        ctx.run["step"]["checkpoint"] = checkpoint

        result = collector.collect(ctx)

        self.assertEqual(result.disposition, "target_reached")
        self.assertEqual(
            result.checkpoint.work_unit_state[
                "search:direction-4:0"
            ]["status"],
            "cooling_down",
        )
        self.assertEqual(
            [
                call[:2]
                for call in rednote.calls
                if call[0] == "search_posts"
            ],
            [
                ("search_posts", "keyword-4"),
                ("search_posts", "keyword-5"),
            ],
        )
        self.assertEqual(
            result.checkpoint.provisional_persona_ids,
            ("persona:author-5",),
        )

    def test_v4_stops_at_exactly_two_hundred_before_any_external_call(self):
        collector, ctx, repo, rednote, *_ = build(
            summaries=(),
            details={},
            target=200,
        )
        checkpoint = valid_v4_checkpoint()
        checkpoint["provisional_persona_ids"] = [
            f"persona-{index}" for index in range(200)
        ]
        repo.candidates = {
            f"account-{index}": {
                "study_run_id": "run-1",
                "filter_status": "accepted",
                "accepted_persona_id": f"persona-{index}",
            }
            for index in range(200)
        }
        ctx.run["step"]["checkpoint"] = checkpoint

        result = collector.collect(ctx)

        self.assertEqual(result.disposition, "target_reached")
        self.assertEqual(result.checkpoint.stop_reason, "target_reached")
        self.assertEqual(rednote.calls, [])

    def test_v4_target_reconciles_durable_accepted_personas_before_stopping(self):
        collector, ctx, repo, rednote, *_ = build(
            summaries=(),
            details={},
            target=200,
        )
        checkpoint = valid_v4_checkpoint()
        checkpoint["provisional_persona_ids"] = [
            f"persona-{index}" for index in range(200)
        ]
        checkpoint["planner_exhausted"] = True
        repo.candidates = {
            f"account-{index}": {
                "study_run_id": "run-1",
                "filter_status": "accepted",
                "accepted_persona_id": f"persona-{index}",
            }
            for index in range(199)
        }
        ctx.run["step"]["checkpoint"] = checkpoint

        result = collector.collect(ctx)

        self.assertEqual(result.disposition, "evidence_exhausted")
        self.assertEqual(
            len(result.checkpoint.provisional_persona_ids), 199
        )
        self.assertEqual(
            [call[0] for call in rednote.calls], ["search_posts"]
        )

    def test_v4_source_exhaustion_at_one_hundred_ninety_nine_finishes_honestly(self):
        collector, ctx, repo, rednote, *_ = build(
            summaries=(),
            details={},
            target=200,
        )
        checkpoint = valid_v4_checkpoint()
        checkpoint["provisional_persona_ids"] = [
            f"persona-{index}" for index in range(199)
        ]
        checkpoint["planner_exhausted"] = True
        checkpoint["direction_state"]["direction-1"][
            "source_exhausted"
        ] = True
        checkpoint["direction_history"][0]["status"] = "exhausted"
        checkpoint["work_unit_state"]["search:direction-1:0"][
            "status"
        ] = "exhausted"
        repo.candidates = {
            f"account-{index}": {
                "study_run_id": "run-1",
                "filter_status": "accepted",
                "accepted_persona_id": f"persona-{index}",
            }
            for index in range(199)
        }
        ctx.run["step"]["checkpoint"] = checkpoint

        result = collector.collect(ctx)

        self.assertEqual(result.disposition, "evidence_exhausted")
        self.assertEqual(result.checkpoint.stop_reason, "evidence_exhausted")
        self.assertEqual(len(result.checkpoint.provisional_persona_ids), 199)
        self.assertEqual(rednote.calls, [])
        self.assertEqual(
            repo.checkpoints[-1][2]["stop_reason"],
            "evidence_exhausted",
        )

    def test_v4_search_uses_rednote_logical_request_for_ledger_replay(self):
        collector, ctx, repo, _rednote, *_ = build(
            summaries=(),
            details={},
        )
        checkpoint = valid_v4_checkpoint()
        expected_request = {
            "query": checkpoint["direction_history"][0]["keyword"],
            "cursor": None,
        }
        observed_requests = []

        def strict_completed_result(
            _run_id,
            call_key,
            _stage,
            _provider,
            _operation,
            request,
            *,
            now,
        ):
            del now
            observed_requests.append(request)
            self.assertEqual(request, expected_request)
            if call_key not in repo.completed:
                return None
            return {"provider_call_id": f"call:{call_key}"}

        repo.get_completed_provider_result = strict_completed_result

        collector._execute_v4_search(
            ctx,
            checkpoint,
            "search:direction-1:0",
        )

        self.assertEqual(
            observed_requests,
            [expected_request, expected_request],
        )

    def test_v4_search_page_releases_one_post_without_prefetching_next_page(self):
        summaries = tuple(
            post(f"post-{index:02d}", f"author-{index:02d}", "direct signal")
            for index in range(20)
        )
        collector, ctx, _repo, rednote, *_ = build(
            summaries=summaries,
            details={},
        )
        state = valid_v4_checkpoint()

        collector._execute_v4_work(
            ctx,
            state,
            "search:direction-1:0",
            10,
        )

        ready_posts = [
            work_id
            for work_id, work_state in state["work_unit_state"].items()
            if work_state["kind"] == "post"
            and work_state["status"] == "ready"
        ]
        self.assertEqual(ready_posts, ["post:direction-1:post-00"])
        self.assertEqual(
            state["direction_state"]["direction-1"]["frontier_post_ids"],
            [f"post-{index:02d}" for index in range(1, 20)],
        )
        self.assertEqual(state["processed_post_count"], 0)
        self.assertNotIn("search:direction-1:1", state["work_unit_state"])
        self.assertEqual(
            [call[0] for call in rednote.calls],
            ["search_posts"],
        )

    def test_v4_post_counts_only_successfully_persisted_image_detail(self):
        summary = post("post-1", "author-1", "summary signal")
        detail = post("post-1", "author-1", "direct useful expression")
        collector, ctx, _repo, _rednote, *_ = build(
            summaries=(summary,),
            details={"post-1": detail},
        )
        state = valid_v4_checkpoint()
        collector._execute_v4_work(
            ctx,
            state,
            "search:direction-1:0",
            10,
        )

        collector._execute_v4_work(
            ctx,
            state,
            "post:direction-1:post-1",
            10,
        )

        direction = state["direction_state"]["direction-1"]
        self.assertEqual(direction["attempted_post_ids"], ["post-1"])
        self.assertEqual(direction["processed_post_ids"], ["post-1"])
        self.assertEqual(state["processed_post_count"], 1)
        self.assertEqual(
            state["post_state"]["post-1"]["detail_status"],
            "processed",
        )
        self.assertIn(
            "comments:direction-1:post-1:0",
            state["work_unit_state"],
        )

    def test_v4_video_detail_is_attempted_but_not_processed(self):
        summary = post("post-1", "author-1", "summary signal")
        video_detail = post(
            "post-1",
            "author-1",
            "video drift",
            media="video",
        )
        collector, ctx, _repo, _rednote, *_ = build(
            summaries=(summary,),
            details={"post-1": video_detail},
        )
        state = valid_v4_checkpoint()
        collector._execute_v4_work(
            ctx,
            state,
            "search:direction-1:0",
            10,
        )

        collector._execute_v4_work(
            ctx,
            state,
            "post:direction-1:post-1",
            10,
        )

        direction = state["direction_state"]["direction-1"]
        self.assertEqual(direction["attempted_post_ids"], ["post-1"])
        self.assertEqual(direction["processed_post_ids"], [])
        self.assertEqual(state["processed_post_count"], 0)
        self.assertEqual(
            state["post_state"]["post-1"]["detail_status"],
            "content_failed",
        )
        self.assertNotIn(
            "comments:direction-1:post-1:0",
            state["work_unit_state"],
        )

    def test_v4_post_content_failure_releases_next_frontier_post(self):
        summaries = (
            post("post-1", "author-1", "first summary"),
            post("post-2", "author-2", "second summary"),
        )
        collector, ctx, _repo, _rednote, *_ = build(
            summaries=summaries,
            details={
                "post-1": ProviderError(
                    "invalid_response", False, "invalid_response"
                ),
            },
        )
        state = valid_v4_checkpoint()
        collector._execute_v4_work(
            ctx,
            state,
            "search:direction-1:0",
            10,
        )

        collector._execute_v4_work(
            ctx,
            state,
            "post:direction-1:post-1",
            10,
        )

        direction = state["direction_state"]["direction-1"]
        self.assertEqual(direction["attempted_post_ids"], ["post-1"])
        self.assertEqual(direction["processed_post_ids"], [])
        self.assertEqual(state["processed_post_count"], 0)
        self.assertEqual(
            state["post_state"]["post-1"]["detail_status"],
            "content_failed",
        )
        self.assertEqual(direction["frontier_post_ids"], [])
        self.assertFalse(direction["source_exhausted"])
        self.assertEqual(
            state["post_state"]["post-2"]["detail_status"],
            "pending",
        )
        self.assertEqual(
            state["work_unit_state"]["post:direction-1:post-2"]["status"],
            "ready",
        )

    def test_v4_release_frontier_action_is_local_and_persisted(self):
        collector, ctx, repo, rednote, *_ = build(
            summaries=(),
            details={},
        )
        state = valid_v4_checkpoint()
        state["direction_state"]["direction-1"].update(
            {
                "discovered_post_ids": ["post-1"],
                "frontier_post_ids": ["post-1"],
            }
        )
        state["work_unit_state"]["search:direction-1:0"][
            "status"
        ] = "completed"

        collector._execute_v4_release_frontier(
            ctx, state, "direction-1"
        )

        self.assertEqual(rednote.calls, [])
        self.assertEqual(
            state["work_unit_state"]["post:direction-1:post-1"]["status"],
            "ready",
        )
        self.assertEqual(repo.checkpoints[-1][2], state)

    def test_v4_comments_use_rednote_logical_request_for_ledger_replay(self):
        detail = post("post-1", "author-1", "direct useful expression")
        collector, ctx, repo, _rednote, *_ = build(
            summaries=(detail,),
            details={"post-1": detail},
        )
        original_completed_result = repo.get_completed_provider_result
        expected_request = {"post_id": "post-1", "cursor": None}
        observed_requests = []

        def strict_completed_result(
            run_id,
            call_key,
            stage,
            provider,
            operation,
            request,
            *,
            now,
        ):
            if operation == "fetch_comments":
                observed_requests.append(request)
                self.assertEqual(request, expected_request)
            return original_completed_result(
                run_id,
                call_key,
                stage,
                provider,
                operation,
                request,
                now=now,
            )

        repo.get_completed_provider_result = strict_completed_result
        checkpoint = valid_v4_checkpoint()
        checkpoint["planner_exhausted"] = True
        ctx.run["step"]["checkpoint"] = checkpoint

        collector.collect(ctx)

        self.assertEqual(
            observed_requests,
            [expected_request, expected_request],
        )

    def test_candidate_profile_transient_resumes_without_repaying_tikhub(self):
        detail = post("post-1", "author-1", "direct useful expression")
        collector, ctx, _repo, rednote, *_ = build(
            summaries=(detail,),
            details={"post-1": detail},
            target=1,
            profiler_factory=FailOnceProfiler,
        )
        checkpoint = valid_v4_checkpoint()
        checkpoint["planner_exhausted"] = True
        ctx.run["step"]["checkpoint"] = checkpoint

        paused = collector.collect(ctx)

        self.assertEqual(paused.disposition, "retry_later")
        self.assertEqual(
            [call for call in rednote.calls if call[0] == "fetch_post"],
            [("fetch_post", "post-1")],
        )
        profile_work_id = next(
            work_id
            for work_id, work in paused.checkpoint.work_unit_state.items()
            if work["kind"] == "candidate_profile"
        )
        resumed_checkpoint = paused.checkpoint.to_dict()
        resumed_checkpoint["work_unit_state"][profile_work_id][
            "next_retry_at"
        ] = NOW
        ctx.run["step"]["checkpoint"] = resumed_checkpoint

        completed = collector.collect(ctx)

        self.assertEqual(completed.disposition, "target_reached")
        self.assertEqual(
            [call for call in rednote.calls if call[0] == "fetch_post"],
            [("fetch_post", "post-1")],
        )
        self.assertEqual(
            completed.checkpoint.provisional_persona_ids,
            ("persona:author-1",),
        )

    def test_v4_profile_restores_post_snapshot_as_context_not_expression(self):
        detail = post("post-1", "author-1", "direct useful expression")
        collector, ctx, _repo, _rednote, evidence, personas, _profiler = build(
            summaries=(detail,),
            details={"post-1": detail},
            target=1,
        )
        original_loader = evidence.load_candidate_evidence_texts

        def strict_loader(account_id, expression_context_refs):
            self.assertNotIn(
                "src:post:post-1",
                expression_context_refs,
            )
            self.assertIn(
                "src:post:post-1",
                {
                    ref
                    for refs in expression_context_refs.values()
                    for ref in refs
                },
            )
            return original_loader(account_id, expression_context_refs)

        evidence.load_candidate_evidence_texts = strict_loader
        checkpoint = valid_v4_checkpoint()
        checkpoint["planner_exhausted"] = True
        ctx.run["step"]["checkpoint"] = checkpoint

        result = collector.collect(ctx)

        self.assertEqual(result.disposition, "target_reached")
        self.assertEqual(
            personas.calls[0]["evidence_ids"],
            (
                "ev:src:post:post-1",
                "ev:account:src:account:author-1",
            ),
        )
        self.assertEqual(
            personas.calls[0]["account"].source_account_id,
            "author-1",
        )

    def test_v4_global_provider_failure_returns_action_required(self):
        query_plan = plan()
        collector, ctx, _repo, _rednote, *_ = build(
            summaries=(),
            details={},
            search_results={
                (
                    query_plan.search_directions[0].keyword,
                    None,
                ): ProviderError(
                    "authentication_failed",
                    False,
                    "authentication_failed",
                )
            },
            query_plan=query_plan,
        )
        ctx.run["step"]["checkpoint"] = valid_v4_checkpoint()

        result = collector.collect(ctx)

        self.assertEqual(result.disposition, "action_required")
        self.assertEqual(
            result.public_code, "provider_authorization_required"
        )
        self.assertIsNone(result.checkpoint.stop_reason)

    def test_v4_hard_model_budget_preserves_existing_personas_and_closes_work(self):
        detail = post("post-1", "author-1", "author expression")
        page = CommentPageDTO(
            "rednote",
            "post-1",
            (comment("comment-1", "post-1", "acct-1", "comment signal"),),
            None,
            False,
            NOW,
        )
        collector, ctx, repo, rednote, _evidence, _personas, profiler = build(
            summaries=(detail,),
            details={"post-1": detail},
            comment_pages={("post-1", None): page},
            target=200,
        )
        state = valid_v4_checkpoint()
        collector._execute_v4_work(
            ctx, state, "search:direction-1:0", target=200
        )
        collector._execute_v4_work(
            ctx, state, "post:direction-1:post-1", target=200
        )
        collector._execute_v4_work(
            ctx, state, "comments:direction-1:post-1:0", target=200
        )
        existing_persona_ids = [
            f"persona:existing-{index}" for index in range(198)
        ]
        state["provisional_persona_ids"] = existing_persona_ids
        calls_before_resume = list(rednote.calls)

        def reject_deepseek(_run_id, provider, _operation, _config):
            if provider == "deepseek":
                raise ProviderBudgetExceeded("hard model call budget is exhausted")

        repo.assert_provider_budget = reject_deepseek
        ctx.run["step"]["checkpoint"] = state

        result = collector.collect(ctx)

        self.assertEqual(result.disposition, "evidence_exhausted")
        self.assertEqual(result.checkpoint.stop_reason, "model_budget")
        self.assertEqual(
            result.checkpoint.provisional_persona_ids,
            tuple(existing_persona_ids),
        )
        self.assertEqual(rednote.calls, calls_before_resume)
        self.assertEqual(profiler.calls, [])
        self.assertEqual(
            result.checkpoint.post_state["post-1"]["settled_comment_pages"],
            result.checkpoint.post_state["post-1"]["comment_pages"],
        )
        self.assertFalse(
            any(
                isinstance(profile.get("pending_profile"), dict)
                for profile in result.checkpoint.candidate_profile_state.values()
            )
        )
        self.assertFalse(
            any(
                work["status"] in {"ready", "cooling_down", "soft_paused"}
                for work in result.checkpoint.work_unit_state.values()
            )
        )
        CollectionCheckpoint.from_dict(result.checkpoint.to_dict())

    def test_v4_tikhub_quota_finishes_from_frozen_personas(self):
        failure = ProviderError(
            "payment_or_quota_exhausted",
            False,
            "payment_or_quota_exhausted",
        )
        collector, ctx, *_ = build(
            summaries=(),
            details={},
            search_results={("keyword-1", None): failure},
            query_plan=plan(keywords=("keyword-1",)),
            target=200,
        )
        state = valid_v4_checkpoint()
        state["direction_history"][0]["keyword"] = "keyword-1"
        state["provisional_persona_ids"] = ["persona:existing"]

        result = collector._execute_v4_work(
            ctx, state, "search:direction-1:0", target=200
        )

        self.assertEqual(result.disposition, "evidence_exhausted")
        self.assertEqual(result.checkpoint.stop_reason, "evidence_exhausted")
        self.assertEqual(
            result.checkpoint.provisional_persona_ids,
            ("persona:existing",),
        )
        self.assertFalse(
            any(
                work["status"] in {"ready", "cooling_down", "soft_paused"}
                for work in result.checkpoint.work_unit_state.values()
            )
        )
        CollectionCheckpoint.from_dict(result.checkpoint.to_dict())

    def test_v4_deepseek_quota_during_profile_finishes_from_frozen_personas(self):
        detail = post("post-1", "author-1", "author expression")
        page = CommentPageDTO(
            "rednote",
            "post-1",
            (comment("comment-1", "post-1", "acct-1", "comment signal"),),
            None,
            False,
            NOW,
        )
        collector, ctx, _repo, _rednote, *_ = build(
            summaries=(detail,),
            details={"post-1": detail},
            comment_pages={("post-1", None): page},
            target=200,
            profiler_factory=lambda repo: OutcomeProfiler(
                repo, "resource_limit"
            ),
        )
        state = valid_v4_checkpoint()
        collector._execute_v4_work(
            ctx, state, "search:direction-1:0", target=200
        )
        collector._execute_v4_work(
            ctx, state, "post:direction-1:post-1", target=200
        )
        collector._execute_v4_work(
            ctx, state, "comments:direction-1:post-1:0", target=200
        )
        state["provisional_persona_ids"] = ["persona:existing"]
        ctx.run["step"]["checkpoint"] = state

        result = collector.collect(ctx)

        self.assertEqual(result.disposition, "evidence_exhausted")
        self.assertEqual(result.checkpoint.stop_reason, "model_budget")
        self.assertEqual(
            result.checkpoint.provisional_persona_ids,
            ("persona:existing",),
        )
        self.assertFalse(self._pending_profiles(result.checkpoint.to_dict()))
        self.assertFalse(
            any(
                work["status"] in {"ready", "cooling_down", "soft_paused"}
                for work in result.checkpoint.work_unit_state.values()
            )
        )
        CollectionCheckpoint.from_dict(result.checkpoint.to_dict())

    def test_v4_hard_model_budget_without_personas_stays_action_required(self):
        detail = post("post-1", "author-1", "author expression")
        page = CommentPageDTO(
            "rednote",
            "post-1",
            (comment("comment-1", "post-1", "acct-1", "comment signal"),),
            None,
            False,
            NOW,
        )
        collector, ctx, repo, rednote, _evidence, _personas, profiler = build(
            summaries=(detail,),
            details={"post-1": detail},
            comment_pages={("post-1", None): page},
            target=200,
        )
        state = valid_v4_checkpoint()
        collector._execute_v4_work(
            ctx, state, "search:direction-1:0", target=200
        )
        collector._execute_v4_work(
            ctx, state, "post:direction-1:post-1", target=200
        )
        collector._execute_v4_work(
            ctx, state, "comments:direction-1:post-1:0", target=200
        )
        calls_before_resume = list(rednote.calls)

        def reject_deepseek(_run_id, provider, _operation, _config):
            if provider == "deepseek":
                raise ProviderBudgetExceeded("hard model call budget is exhausted")

        repo.assert_provider_budget = reject_deepseek
        ctx.run["step"]["checkpoint"] = state

        result = collector.collect(ctx)

        self.assertEqual(result.disposition, "action_required")
        self.assertEqual(result.public_code, "hard_budget_required")
        self.assertIsNone(result.checkpoint.stop_reason)
        self.assertEqual(result.checkpoint.provisional_persona_ids, ())
        self.assertEqual(rednote.calls, calls_before_resume)
        self.assertEqual(profiler.calls, [])
        self.assertTrue(self._pending_profiles(result.checkpoint.to_dict()))

    def test_only_successful_planner_no_new_can_finish_evidence_exhausted(self):
        feedback_planner = NoNewDirectionPlanner()
        collector, ctx, _repo, rednote, *_ = build(
            summaries=(),
            details={},
            feedback_planner=feedback_planner,
        )
        checkpoint = valid_v4_checkpoint()
        checkpoint["direction_state"]["direction-1"][
            "source_exhausted"
        ] = True
        checkpoint["direction_history"][0]["status"] = "exhausted"
        checkpoint["work_unit_state"]["search:direction-1:0"][
            "status"
        ] = "exhausted"
        ctx.run["step"]["checkpoint"] = checkpoint

        result = collector.collect(ctx)

        self.assertEqual(result.disposition, "evidence_exhausted")
        self.assertEqual(
            result.checkpoint.stop_reason, "evidence_exhausted"
        )
        self.assertTrue(result.checkpoint.planner_exhausted)
        self.assertEqual(len(feedback_planner.calls), 1)
        self.assertEqual(
            feedback_planner.calls[0][-1],
            tuple(checkpoint["direction_history"]),
        )
        self.assertEqual(rednote.calls, [])

    def test_three_invalid_planner_outputs_pause_for_internal_recovery(self):
        failure = PlannerOutputInvalid(
            3,
            (
                "invalid_field_type",
                "no_new_conflict",
                "keyword_invalid",
            ),
        )
        collector, ctx, *_ = build(
            summaries=(),
            details={},
            feedback_planner=FailingExpansionPlanner(failure),
        )
        checkpoint = valid_v4_checkpoint()
        checkpoint["direction_state"]["direction-1"][
            "source_exhausted"
        ] = True
        checkpoint["direction_history"][0]["status"] = "exhausted"
        checkpoint["work_unit_state"]["search:direction-1:0"][
            "status"
        ] = "exhausted"
        checkpoint["work_unit_state"]["direction-expansion:1"] = {
            **RealtimeCollector._ready_work("direction_expansion"),
            "status": "cooling_down",
            "retry_cycle": 2,
            "transient_failure_count": 1,
            "next_retry_at": NOW,
            "last_safe_failure_class": "transient_failure",
        }
        self._open_due_circuit(checkpoint, "deepseek")
        ctx.run["step"]["checkpoint"] = checkpoint

        result = collector.collect(ctx)

        work = result.checkpoint.work_unit_state["direction-expansion:1"]
        self.assertEqual(result.disposition, "action_required")
        self.assertEqual(result.public_code, "planner_output_invalid")
        self.assertEqual(work["retry_cycle"], 3)
        self.assertEqual(work["status"], "ready")
        self.assertIsNone(work["next_retry_at"])
        self.assertEqual(
            work["last_safe_failure_class"],
            "global_external_failure",
        )
        self.assertFalse(result.checkpoint.planner_exhausted)
        self.assertIsNone(result.checkpoint.stop_reason)
        self.assertEqual(
            result.checkpoint.provider_circuit_state["deepseek"]["state"],
            "closed",
        )

    def test_half_open_content_failure_closes_and_allows_next_search(self):
        invalid = ProviderError("invalid_response", False, "invalid_response")
        query_plan = plan(keywords=("keyword-1", "keyword-2"))
        collector, ctx, _repo, rednote, *_ = build(
            summaries=(),
            details={},
            search_results={
                ("keyword-1", None): invalid,
                ("keyword-2", None): SearchPageDTO(
                    "rednote", (), None, False, NOW
                ),
            },
            query_plan=query_plan,
        )
        state = valid_v4_checkpoint()
        state["direction_history"][0]["keyword"] = "keyword-1"
        self._add_second_search_direction(state)
        self._open_due_circuit(state, "tikhub")

        collector._execute_v4_work(
            ctx, state, "search:direction-1:0", target=10
        )

        self.assertEqual(
            state["provider_circuit_state"]["tikhub"]["state"],
            "closed",
        )
        self.assertEqual(
            state["work_unit_state"]["search:direction-1:0"]["status"],
            "exhausted",
        )
        self.assertEqual(state["direction_history"][0]["status"], "exhausted")
        self.assertTrue(
            state["direction_state"]["direction-1"]["source_exhausted"]
        )
        collector._execute_v4_work(
            ctx, state, "search:direction-2:0", target=10
        )
        self.assertIn(("search_posts", "keyword-2", None), rednote.calls)

    def test_five_content_failures_release_slots_after_checkpoint_restart(self):
        keywords = tuple(f"keyword-{index}" for index in range(1, 6))
        failure = ProviderError("invalid_response", False, "invalid_response")
        collector, ctx, *_ = build(
            summaries=(),
            details={},
            search_results={(keyword, None): failure for keyword in keywords},
            query_plan=plan(keywords=keywords),
        )
        state = valid_v4_checkpoint()
        state["direction_history"][0]["keyword"] = keywords[0]
        for index in range(2, 6):
            direction_id = f"direction-{index}"
            state["direction_state"][direction_id] = {
                "search_cursor": None,
                "search_pages": 0,
                "discovered_post_ids": [],
                "attempted_post_ids": [],
                "processed_post_ids": [],
                "frontier_post_ids": [],
                "frontier_has_more": False,
                "provider_calls": 0,
                "usable_unique_personas": 0,
                "source_exhausted": False,
            }
            state["direction_history"].append(
                {
                    "direction_id": direction_id,
                    "keyword": keywords[index - 1],
                    "priority": index,
                    "status": "active",
                }
            )
            state["work_unit_state"][f"search:{direction_id}:0"] = {
                "kind": "search",
                "status": "ready",
                "retry_cycle": 0,
                "transient_failure_count": 0,
                "next_retry_at": None,
                "last_safe_failure_class": None,
            }

        for index in range(1, 6):
            collector._execute_v4_work(
                ctx,
                state,
                f"search:direction-{index}:0",
                target=10,
            )

        restarted = CollectionCheckpoint.from_dict(state).to_dict()
        self.assertEqual(
            select_next_action(restarted, ctx.config, NOW),
            ExpandDirections(slot_count=5, expansion_round=1),
        )
        self.assertTrue(
            all(item["status"] == "exhausted" for item in restarted["direction_history"])
        )
        self.assertTrue(
            all(item["source_exhausted"] for item in restarted["direction_state"].values())
        )

    def test_search_content_failure_closes_source_with_soft_paused_comments(self):
        keyword = "keyword-1"
        failure = ProviderError("invalid_response", False, "invalid_response")
        collector, ctx, *_ = build(
            summaries=(),
            details={},
            search_results={(keyword, "page-2"): failure},
            query_plan=plan(keywords=(keyword,)),
        )
        state = valid_v4_checkpoint()
        state["direction_history"][0]["keyword"] = keyword
        state["direction_state"]["direction-1"].update(
            {
                "search_cursor": "page-2",
                "search_pages": 1,
                "discovered_post_ids": ["post-1"],
                "attempted_post_ids": ["post-1"],
                "processed_post_ids": ["post-1"],
            }
        )
        state["post_state"]["post-1"] = {
            "direction_id": "direction-1",
            "detail_status": "processed",
            "comment_cursor": "comment-page-6",
            "comment_pages": 5,
            "settled_comment_pages": 5,
            "usable_unique_personas": 4,
            "last_page_gain": 2,
            "has_more": True,
        }
        state["processed_post_count"] = 1
        state["comment_page_count"] = 5
        state["work_unit_state"]["search:direction-1:1"] = (
            state["work_unit_state"].pop("search:direction-1:0")
        )
        state["work_unit_state"][
            "comments:direction-1:post-1:5"
        ] = {
            **RealtimeCollector._ready_work("comments"),
            "status": "soft_paused",
        }

        collector._execute_v4_work(
            ctx,
            state,
            "search:direction-1:1",
            target=10,
        )

        self.assertTrue(
            state["direction_state"]["direction-1"]["source_exhausted"]
        )
        self.assertIsNone(
            state["direction_state"]["direction-1"]["search_cursor"]
        )
        self.assertEqual(
            state["direction_history"][0]["status"],
            "soft_paused",
        )
        restarted = CollectionCheckpoint.from_dict(state).to_dict()
        self.assertEqual(
            restarted["work_unit_state"][
                "comments:direction-1:post-1:5"
            ]["status"],
            "soft_paused",
        )

    def test_next_search_page_content_failure_clears_frontier_and_resumes_other_direction(self):
        failure = ProviderError("invalid_response", False, "invalid_response")
        query_plan = plan(keywords=("keyword-1", "keyword-2"))
        collector, ctx, *_ = build(
            summaries=(),
            details={},
            search_results={("keyword-1", "page-2"): failure},
            query_plan=query_plan,
        )
        state = valid_v4_checkpoint()
        state["direction_history"][0]["keyword"] = "keyword-1"
        state["direction_state"]["direction-1"].update(
            {
                "search_cursor": "page-2",
                "search_pages": 1,
                "frontier_has_more": True,
            }
        )
        state["work_unit_state"]["search:direction-1:1"] = (
            state["work_unit_state"].pop("search:direction-1:0")
        )
        self._add_second_search_direction(state)

        collector._execute_v4_work(
            ctx,
            state,
            "search:direction-1:1",
            target=200,
        )

        restarted = CollectionCheckpoint.from_dict(state).to_dict()
        direction = restarted["direction_state"]["direction-1"]
        self.assertTrue(direction["source_exhausted"])
        self.assertIsNone(direction["search_cursor"])
        self.assertFalse(direction["frontier_has_more"])
        self.assertEqual(
            select_next_action(restarted, ctx.config, NOW),
            ExecuteWork("search:direction-2:0"),
        )

    def test_half_open_global_failure_closes_before_action_required(self):
        failure = ProviderError(
            "authentication_failed", False, "authentication_failed"
        )
        collector, ctx, *_ = build(
            summaries=(),
            details={},
            search_results={("keyword-1", None): failure},
            query_plan=plan(keywords=("keyword-1",)),
        )
        state = valid_v4_checkpoint()
        state["direction_history"][0]["keyword"] = "keyword-1"
        self._open_due_circuit(state, "tikhub")

        result = collector._execute_v4_work(
            ctx, state, "search:direction-1:0", target=10
        )

        self.assertEqual(result.disposition, "action_required")
        self.assertEqual(
            state["provider_circuit_state"]["tikhub"]["state"],
            "closed",
        )

    def test_half_open_expansion_content_failure_closes_circuit(self):
        failure = ProviderError("invalid_response", False, "invalid_response")
        collector, ctx, *_ = build(
            summaries=(),
            details={},
            feedback_planner=FailingExpansionPlanner(failure),
        )
        state = valid_v4_checkpoint()
        self._open_due_circuit(state, "deepseek")

        result = collector._execute_v4_expansion(
            ctx,
            state,
            ExpandDirections(slot_count=4, expansion_round=1),
        )

        self.assertIsNone(result)
        self.assertEqual(
            state["provider_circuit_state"]["deepseek"]["state"],
            "closed",
        )

    def test_retried_expansion_success_clears_failure_state(self):
        planner = NoNewDirectionPlanner()
        collector, ctx, *_ = build(
            summaries=(),
            details={},
            feedback_planner=planner,
        )
        state = valid_v4_checkpoint()
        state["direction_state"]["direction-1"]["source_exhausted"] = True
        state["direction_history"][0]["status"] = "exhausted"
        state["work_unit_state"]["search:direction-1:0"][
            "status"
        ] = "exhausted"
        state["work_unit_state"]["direction-expansion:1"] = {
            **RealtimeCollector._ready_work("direction_expansion"),
            "status": "cooling_down",
            "retry_cycle": 1,
            "transient_failure_count": 1,
            "next_retry_at": NOW,
            "last_safe_failure_class": "transient_failure",
        }

        result = collector._execute_v4_expansion(
            ctx,
            state,
            ExpandDirections(slot_count=4, expansion_round=1),
        )

        work = state["work_unit_state"]["direction-expansion:1"]
        self.assertIsNone(result)
        self.assertEqual(work["status"], "completed")
        self.assertIsNone(work["next_retry_at"])
        self.assertIsNone(work["last_safe_failure_class"])
        self.assertEqual(planner.calls[0][5], 1)

    def test_half_open_expansion_global_failure_closes_before_action_required(self):
        failure = ProviderError(
            "payment_or_quota_exhausted",
            False,
            "payment_or_quota_exhausted",
        )
        collector, ctx, *_ = build(
            summaries=(),
            details={},
            feedback_planner=FailingExpansionPlanner(failure),
        )
        state = valid_v4_checkpoint()
        self._open_due_circuit(state, "deepseek")

        result = collector._execute_v4_expansion(
            ctx,
            state,
            ExpandDirections(slot_count=4, expansion_round=1),
        )

        self.assertEqual(result.disposition, "action_required")
        self.assertEqual(
            state["provider_circuit_state"]["deepseek"]["state"],
            "closed",
        )

    def test_v4_deepseek_quota_during_expansion_finishes_from_frozen_personas(self):
        failure = ProviderError(
            "payment_or_quota_exhausted",
            False,
            "payment_or_quota_exhausted",
        )
        collector, ctx, *_ = build(
            summaries=(),
            details={},
            feedback_planner=FailingExpansionPlanner(failure),
        )
        state = valid_v4_checkpoint()
        state["provisional_persona_ids"] = ["persona:existing"]
        self._open_due_circuit(state, "deepseek")

        result = collector._execute_v4_expansion(
            ctx,
            state,
            ExpandDirections(slot_count=4, expansion_round=1),
        )

        self.assertEqual(result.disposition, "evidence_exhausted")
        self.assertEqual(result.checkpoint.stop_reason, "model_budget")
        self.assertEqual(
            result.checkpoint.provisional_persona_ids,
            ("persona:existing",),
        )
        self.assertEqual(
            state["provider_circuit_state"]["deepseek"]["state"],
            "closed",
        )
        self.assertFalse(
            any(
                work["status"] in {"ready", "cooling_down", "soft_paused"}
                for work in result.checkpoint.work_unit_state.values()
            )
        )
        CollectionCheckpoint.from_dict(result.checkpoint.to_dict())

    def test_half_open_expansion_internal_exception_is_not_swallowed(self):
        collector, ctx, *_ = build(
            summaries=(),
            details={},
            feedback_planner=FailingExpansionPlanner(
                RuntimeError("internal planner defect")
            ),
        )
        state = valid_v4_checkpoint()
        self._open_due_circuit(state, "deepseek")

        with self.assertRaisesRegex(RuntimeError, "internal planner defect"):
            collector._execute_v4_expansion(
                ctx,
                state,
                ExpandDirections(slot_count=4, expansion_round=1),
            )

        self.assertEqual(
            state["provider_circuit_state"]["deepseek"]["state"],
            "half_open",
        )

    def test_checkpoint_v4_round_trips_work_units_circuit_and_direction_history(self):
        payload = valid_v4_checkpoint()
        checkpoint = CollectionCheckpoint.from_dict(payload)

        self.assertEqual(checkpoint.to_dict(), payload)
        self.assertEqual(checkpoint.schema_version, 4)

    def test_checkpoint_v4_round_trips_bounded_frontier_facts(self):
        payload = valid_v4_checkpoint()
        direction = payload["direction_state"]["direction-1"]
        direction.update(
            {
                "search_cursor": "page-2",
                "search_pages": 1,
                "discovered_post_ids": ["post-1", "post-2", "post-3"],
                "attempted_post_ids": ["post-1"],
                "frontier_post_ids": ["post-2", "post-3"],
                "frontier_has_more": True,
            }
        )
        direction["processed_post_ids"] = ["post-1"]
        payload["post_state"]["post-1"] = {
            "direction_id": "direction-1",
            "detail_status": "processed",
            "comment_cursor": None,
            "comment_pages": 1,
            "settled_comment_pages": 1,
            "usable_unique_personas": 0,
            "last_page_gain": 0,
            "has_more": False,
        }
        payload["processed_post_count"] = 1
        payload["comment_page_count"] = 1
        payload["work_unit_state"]["search:direction-1:0"]["status"] = "completed"

        self.assertEqual(CollectionCheckpoint.from_dict(payload).to_dict(), payload)

    def test_checkpoint_v4_rejects_frontier_overlap_and_false_processed_count(self):
        overlap = valid_v4_checkpoint()
        overlap["direction_state"]["direction-1"].update(
            {
                "discovered_post_ids": ["post-1"],
                "attempted_post_ids": ["post-1"],
                "frontier_post_ids": ["post-1"],
                "frontier_has_more": False,
            }
        )
        with self.assertRaisesRegex(ValueError, "frontier"):
            CollectionCheckpoint.from_dict(overlap)

        wrong_count = valid_v4_checkpoint()
        wrong_count["direction_state"]["direction-1"].update(
            {
                "discovered_post_ids": [],
                "attempted_post_ids": [],
                "frontier_post_ids": [],
                "frontier_has_more": False,
            }
        )
        wrong_count["processed_post_count"] = 1
        with self.assertRaisesRegex(ValueError, "processed post count"):
            CollectionCheckpoint.from_dict(wrong_count)

    def test_checkpoint_v4_rejects_orphan_history_and_duplicate_normalized_keyword(self):
        orphan = valid_v4_checkpoint()
        orphan["direction_history"].append(
            {
                "direction_id": "direction-orphan",
                "keyword": "orphan keyword",
                "priority": 2,
                "status": "exhausted",
            }
        )
        with self.assertRaisesRegex(ValueError, "direction history"):
            CollectionCheckpoint.from_dict(orphan)

        duplicate = valid_v4_checkpoint()
        duplicate["direction_state"]["direction-2"] = {
            "search_cursor": None,
            "search_pages": 0,
            "discovered_post_ids": [],
            "attempted_post_ids": [],
            "processed_post_ids": [],
            "frontier_post_ids": [],
            "frontier_has_more": False,
            "provider_calls": 0,
            "usable_unique_personas": 0,
            "source_exhausted": True,
        }
        duplicate["direction_history"].append(
            {
                "direction_id": "direction-2",
                "keyword": "  \u732b\u54aa   \u80a0\u80c3\u96f6\u98df  ",
                "priority": 2,
                "status": "exhausted",
            }
        )
        duplicate["direction_history"][0]["keyword"] = "\u732b\u54aa \u80a0\u80c3\u96f6\u98df"
        with self.assertRaisesRegex(ValueError, "keyword"):
            CollectionCheckpoint.from_dict(duplicate)

    def test_collector_rejects_six_active_directions_before_provider_work(self):
        keywords = tuple(f"keyword-{index}" for index in range(1, 7))
        collector, ctx, _repo, rednote, *_ = build(
            summaries=(),
            details={},
            search_results={},
            query_plan=plan(keywords=keywords),
        )
        state = valid_v4_checkpoint()
        state["direction_history"][0]["keyword"] = keywords[0]
        for index in range(2, 7):
            direction_id = f"direction-{index}"
            state["direction_state"][direction_id] = {
                "search_cursor": None,
                "search_pages": 0,
                "discovered_post_ids": [],
                "attempted_post_ids": [],
                "processed_post_ids": [],
                "frontier_post_ids": [],
                "frontier_has_more": False,
                "provider_calls": 0,
                "usable_unique_personas": 0,
                "source_exhausted": False,
            }
            state["direction_history"].append(
                {
                    "direction_id": direction_id,
                    "keyword": keywords[index - 1],
                    "priority": index,
                    "status": "active",
                }
            )
            state["work_unit_state"][f"search:{direction_id}:0"] = {
                "kind": "search",
                "status": "ready",
                "retry_cycle": 0,
                "transient_failure_count": 0,
                "next_retry_at": None,
                "last_safe_failure_class": None,
            }
        ctx.run["step"]["checkpoint"] = state

        with self.assertRaisesRegex(ValueError, "active direction count"):
            collector.collect(ctx)
        self.assertEqual(rednote.calls, [])

    def test_checkpoint_v4_accepts_soft_paused_comments_only(self):
        payload = valid_v4_checkpoint()
        payload["direction_state"]["direction-1"].update(
            {
                "discovered_post_ids": ["post-1"],
                "attempted_post_ids": ["post-1"],
                "processed_post_ids": ["post-1"],
                "source_exhausted": True,
            }
        )
        payload["direction_history"][0]["status"] = "soft_paused"
        payload["post_state"]["post-1"] = {
            "direction_id": "direction-1",
            "detail_status": "processed",
            "comment_cursor": "page-6",
            "comment_pages": 5,
            "settled_comment_pages": 5,
            "usable_unique_personas": 4,
            "last_page_gain": 2,
            "has_more": True,
        }
        payload["processed_post_count"] = 1
        payload["comment_page_count"] = 5
        payload["work_unit_state"]["search:direction-1:0"][
            "status"
        ] = "completed"
        payload["work_unit_state"][
            "comments:direction-1:post-1:5"
        ] = {
            **RealtimeCollector._ready_work("comments"),
            "status": "soft_paused",
        }

        self.assertEqual(
            CollectionCheckpoint.from_dict(payload).to_dict(),
            payload,
        )
        payload["direction_state"]["direction-1"][
            "source_exhausted"
        ] = False
        with self.assertRaisesRegex(
            ValueError,
            "soft-paused direction source is not exhausted",
        ):
            CollectionCheckpoint.from_dict(payload)
        payload["direction_state"]["direction-1"][
            "source_exhausted"
        ] = True
        payload["work_unit_state"][
            "comments:direction-1:post-1:5"
        ]["status"] = "completed"
        with self.assertRaises(ValueError):
            CollectionCheckpoint.from_dict(payload)
        payload["work_unit_state"][
            "comments:direction-1:post-1:5"
        ]["status"] = "soft_paused"
        payload["work_unit_state"]["search:direction-1:0"][
            "status"
        ] = "soft_paused"
        with self.assertRaises(ValueError):
            CollectionCheckpoint.from_dict(payload)

    def test_checkpoint_v4_rejects_active_direction_without_immediate_work(self):
        payload = valid_v4_checkpoint()
        payload["work_unit_state"]["search:direction-1:0"][
            "status"
        ] = "exhausted"

        with self.assertRaisesRegex(
            ValueError,
            "active direction has no immediate work",
        ):
            CollectionCheckpoint.from_dict(payload)

    def test_corrupt_work_graph_fails_before_provider_call(self):
        collector, ctx, _repo, rednote, _evidence, _personas, profiler = build(
            summaries=(), details={}, target=200
        )
        checkpoint = valid_v4_checkpoint()
        checkpoint["direction_state"]["direction-1"][
            "source_exhausted"
        ] = True
        checkpoint["work_unit_state"]["search:direction-1:0"][
            "status"
        ] = "completed"
        checkpoint["work_unit_state"][
            "post:direction-1:ghost-post"
        ] = RealtimeCollector._ready_work("post")
        ctx.run["step"]["checkpoint"] = checkpoint

        with self.assertRaises(ValueError):
            collector.collect(ctx)

        self.assertEqual(rednote.calls, [])
        self.assertEqual(profiler.calls, [])

    def test_checkpoint_v4_rejects_exhausted_direction_with_open_search_source(self):
        payload = valid_v4_checkpoint()
        payload["direction_history"][0]["status"] = "exhausted"
        payload["work_unit_state"]["search:direction-1:0"][
            "status"
        ] = "exhausted"

        with self.assertRaisesRegex(
            ValueError,
            "exhausted direction source is not exhausted",
        ):
            CollectionCheckpoint.from_dict(payload)

    def _comment_resume_state(self, *, pages, usable, cursor, work_status):
        state = valid_v4_checkpoint()
        if work_status == "soft_paused":
            state["direction_history"][0]["status"] = "soft_paused"
        state["direction_state"]["direction-1"].update(
            {
                "discovered_post_ids": ["post-1"],
                "attempted_post_ids": ["post-1"],
                "processed_post_ids": ["post-1"],
                "source_exhausted": True,
            }
        )
        state["post_state"]["post-1"] = {
            "direction_id": "direction-1",
            "detail_status": "processed",
            "comment_cursor": cursor,
            "comment_pages": pages,
            "settled_comment_pages": pages,
            "usable_unique_personas": usable,
            "last_page_gain": 1,
            "has_more": True,
        }
        state["processed_post_count"] = 1
        state["comment_page_count"] = pages
        state["work_unit_state"]["search:direction-1:0"][
            "status"
        ] = "completed"
        work_id = f"comments:direction-1:post-1:{pages}"
        state["work_unit_state"][work_id] = {
            **RealtimeCollector._ready_work("comments"),
            "status": work_status,
        }
        return state, work_id

    def _assert_resumable_comment_failure(
        self, checkpoint, work_id, expected_status, expected_failure
    ):
        work = checkpoint["work_unit_state"][work_id]
        self.assertEqual(work["status"], expected_status)
        self.assertEqual(work["last_safe_failure_class"], expected_failure)
        direction_id = parse_work_key(work_id).direction_id
        self.assertIsNotNone(direction_id)
        history = {
            item["direction_id"]: item
            for item in checkpoint["direction_history"]
        }
        self.assertEqual(history[direction_id]["status"], "active")
        CollectionCheckpoint.from_dict(checkpoint)

    def test_soft_paused_comment_transient_failure_reactivates_direction(self):
        collector, ctx, repo, _rednote, evidence, *_ = build(
            summaries=(),
            details={},
            comment_pages={
                ("post-1", "page-6"): ProviderError(
                    "timeout", True, "timeout"
                )
            },
            target=200,
        )
        self._seed_comment_post_context(evidence)
        state, work_id = self._comment_resume_state(
            pages=5,
            usable=4,
            cursor="page-6",
            work_status="soft_paused",
        )
        state["direction_history"][0]["status"] = "soft_paused"

        result = collector._execute_v4_work(
            ctx, state, work_id, target=200
        )

        self.assertIsNone(result)
        self.assertEqual(state["post_state"]["post-1"]["comment_pages"], 5)
        self.assertEqual(
            state["post_state"]["post-1"]["comment_cursor"], "page-6"
        )
        self.assertEqual(
            state["work_unit_state"][work_id]["retry_cycle"], 1
        )
        self._assert_resumable_comment_failure(
            state, work_id, "cooling_down", "transient_failure"
        )
        self.assertEqual(repo.checkpoints[-1][2], state)

    def test_soft_paused_comment_circuit_cooling_reactivates_direction(self):
        collector, ctx, repo, _rednote, _evidence, *_ = build(
            summaries=(), details={}, target=200
        )
        state, work_id = self._comment_resume_state(
            pages=5,
            usable=4,
            cursor="page-6",
            work_status="soft_paused",
        )
        state["direction_history"][0]["status"] = "soft_paused"
        state["provider_circuit_state"]["tikhub"] = {
            "state": "open",
            "open_round": 1,
            "next_probe_at": "2026-07-28T09:00:00Z",
            "probe_work_unit_hash": None,
            "transient_events": [],
        }

        result = collector._execute_v4_work(
            ctx, state, work_id, target=200
        )

        self.assertIsNone(result)
        self._assert_resumable_comment_failure(
            state, work_id, "cooling_down", "transient_failure"
        )
        self.assertEqual(repo.checkpoints[-1][2], state)

    def test_soft_paused_comment_global_failure_is_resumable(self):
        collector, ctx, repo, _rednote, evidence, *_ = build(
            summaries=(),
            details={},
            comment_pages={
                ("post-1", "page-6"): ProviderError(
                    "authentication_failed",
                    False,
                    "authentication_failed",
                )
            },
            target=200,
        )
        self._seed_comment_post_context(evidence)
        state, work_id = self._comment_resume_state(
            pages=5,
            usable=4,
            cursor="page-6",
            work_status="soft_paused",
        )
        state["direction_history"][0]["status"] = "soft_paused"

        result = collector._execute_v4_work(
            ctx, state, work_id, target=200
        )

        self.assertEqual(result.disposition, "action_required")
        self.assertEqual(
            result.public_code, "provider_authorization_required"
        )
        self.assertEqual(state["post_state"]["post-1"]["comment_pages"], 5)
        self.assertEqual(
            state["post_state"]["post-1"]["comment_cursor"], "page-6"
        )
        self.assertEqual(
            state["work_unit_state"][work_id]["retry_cycle"], 0
        )
        self._assert_resumable_comment_failure(
            state, work_id, "ready", "global_external_failure"
        )
        self.assertEqual(repo.checkpoints[-1][2], state)

    @staticmethod
    def _seed_comment_post_context(evidence):
        evidence.store_snapshot(
            post("post-1", "author-1", "帖子上下文"),
            "call:fixture",
        )

    @staticmethod
    def _pending_profiles(state):
        return [
            profile_state["pending_profile"]
            for profile_state in state["candidate_profile_state"].values()
            if isinstance(profile_state.get("pending_profile"), dict)
        ]

    def test_comment_page_waits_for_terminal_profiles_and_counts_actual_gain(self):
        page = CommentPageDTO(
            "rednote",
            "post-1",
            (comment("comment-1", "post-1", "acct-1", "确实容易软便"),),
            "page-2",
            True,
            NOW,
        )
        collector, ctx, _repo, _rednote, evidence, *_ = build(
            summaries=(),
            details={},
            comment_pages={("post-1", None): page},
            target=200,
        )
        self._seed_comment_post_context(evidence)
        state, work_id = self._comment_resume_state(
            pages=0,
            usable=0,
            cursor=None,
            work_status="ready",
        )
        state["post_state"]["post-1"]["last_page_gain"] = 0

        collector._execute_v4_work(ctx, state, work_id, target=200)

        post_state = state["post_state"]["post-1"]
        self.assertEqual(post_state["last_page_gain"], 0)
        self.assertNotIn(
            "comments:direction-1:post-1:1", state["work_unit_state"]
        )
        pending = self._pending_profiles(state)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["source_kind"], "comment_page")
        self.assertEqual(pending[0]["comment_page_no"], 0)
        self.assertEqual(state["direction_history"][0]["status"], "active")

        profile_work_id = pending[0]["work_unit_id"]
        collector._execute_v4_work(
            ctx, state, profile_work_id, target=200
        )

        self.assertEqual(post_state["last_page_gain"], 1)
        self.assertEqual(post_state["usable_unique_personas"], 1)
        self.assertEqual(self._pending_profiles(state), [])
        self.assertEqual(
            state["work_unit_state"]["comments:direction-1:post-1:1"][
                "status"
            ],
            "ready",
        )

    def test_later_invalid_profile_does_not_downgrade_usable_persona(self):
        pages = {
            ("post-1", None): CommentPageDTO(
                "rednote",
                "post-1",
                (comment("comment-1", "post-1", "acct-1", "first signal"),),
                "page-2",
                True,
                NOW,
            ),
            ("post-1", "page-2"): CommentPageDTO(
                "rednote",
                "post-1",
                (comment("comment-2", "post-1", "acct-1", "new signal"),),
                None,
                False,
                NOW,
            ),
        }
        collector, ctx, repo, _rednote, evidence, *_ = build(
            summaries=(),
            details={},
            comment_pages=pages,
            target=200,
        )
        self._seed_comment_post_context(evidence)
        state, first_page_work = self._comment_resume_state(
            pages=0,
            usable=0,
            cursor=None,
            work_status="ready",
        )
        state["post_state"]["post-1"]["last_page_gain"] = 0

        collector._execute_v4_work(
            ctx, state, first_page_work, target=200
        )
        first_profile_work = self._pending_profiles(state)[0]["work_unit_id"]
        collector._execute_v4_work(
            ctx, state, first_profile_work, target=200
        )
        second_page_work = "comments:direction-1:post-1:1"
        collector._execute_v4_work(
            ctx, state, second_page_work, target=200
        )
        collector.candidate_profile_service = OutcomeProfiler(
            repo, "ambiguous"
        )
        second_profile_work = self._pending_profiles(state)[0]["work_unit_id"]

        collector._execute_v4_work(
            ctx, state, second_profile_work, target=200
        )

        self.assertEqual(
            repo.candidates["acct-1"]["filter_status"], "accepted"
        )
        self.assertEqual(
            state["candidate_profile_state"]["acct-1"]["status"], "usable"
        )
        self.assertEqual(
            state["provisional_persona_ids"], ["persona:acct-1"]
        )

    def test_first_page_waits_for_author_and_comment_profiles_before_rotation(self):
        detail = post("post-1", "author-1", "author expression")
        page = CommentPageDTO(
            "rednote",
            "post-1",
            (comment("comment-1", "post-1", "acct-1", "comment signal"),),
            "page-2",
            True,
            NOW,
        )
        collector, ctx, _repo, _rednote, *_ = build(
            summaries=(detail,),
            details={"post-1": detail},
            comment_pages={("post-1", None): page},
            target=200,
        )
        state = valid_v4_checkpoint()
        collector._execute_v4_work(
            ctx, state, "search:direction-1:0", target=200
        )
        collector._execute_v4_work(
            ctx, state, "post:direction-1:post-1", target=200
        )
        collector._execute_v4_work(
            ctx, state, "comments:direction-1:post-1:0", target=200
        )
        pending = {
            item["source_kind"]: item["work_unit_id"]
            for item in self._pending_profiles(state)
        }
        self.assertEqual(set(pending), {"post_author", "comment_page"})

        collector._execute_v4_work(
            ctx, state, pending["comment_page"], target=200
        )

        post_state = state["post_state"]["post-1"]
        self.assertEqual(post_state["settled_comment_pages"], 0)
        self.assertNotIn(
            "comments:direction-1:post-1:1",
            state["work_unit_state"],
        )

        collector._execute_v4_work(
            ctx, state, pending["post_author"], target=200
        )

        self.assertEqual(post_state["settled_comment_pages"], 1)
        self.assertEqual(post_state["last_page_gain"], 1)
        self.assertEqual(
            state["work_unit_state"]["comments:direction-1:post-1:1"][
                "status"
            ],
            "ready",
        )

    def test_two_zero_yield_successful_posts_retire_direction(self):
        first = post("post-1", "author-1", "first expression")
        second = post("post-2", "author-2", "second expression")
        third = post("post-3", "author-3", "third expression")
        collector, ctx, _repo, _rednote, *_ = build(
            summaries=(first, second, third),
            details={"post-1": first, "post-2": second},
            comment_pages={},
            target=200,
            profiler_factory=lambda repo: OutcomeProfiler(repo, "rejected"),
        )
        state = valid_v4_checkpoint()

        collector._execute_v4_work(
            ctx, state, "search:direction-1:0", target=200
        )
        collector._execute_v4_work(
            ctx, state, "post:direction-1:post-1", target=200
        )
        collector._execute_v4_work(
            ctx, state, "comments:direction-1:post-1:0", target=200
        )
        first_profile = self._pending_profiles(state)[0]["work_unit_id"]
        collector._execute_v4_work(
            ctx, state, first_profile, target=200
        )

        direction = state["direction_state"]["direction-1"]
        self.assertEqual(
            direction["frontier_post_ids"], ["post-2", "post-3"]
        )
        self.assertFalse(direction["source_exhausted"])
        self.assertEqual(state["direction_history"][0]["status"], "active")

        collector._execute_v4_release_frontier(
            ctx, state, "direction-1"
        )
        collector._execute_v4_work(
            ctx, state, "post:direction-1:post-2", target=200
        )
        collector._execute_v4_work(
            ctx, state, "comments:direction-1:post-2:0", target=200
        )
        second_profile = self._pending_profiles(state)[0]["work_unit_id"]
        collector._execute_v4_work(
            ctx, state, second_profile, target=200
        )

        self.assertEqual(direction["processed_post_ids"], ["post-1", "post-2"])
        self.assertEqual(direction["usable_unique_personas"], 0)
        self.assertEqual(direction["frontier_post_ids"], [])
        self.assertTrue(direction["source_exhausted"])
        self.assertEqual(state["direction_history"][0]["status"], "exhausted")

    def test_hard_constraint_ineligible_profiles_retire_after_two_zero_yield_posts(self):
        posts = tuple(
            post(
                f"post-{index}",
                f"author-{index}",
                f"expression {index}",
            )
            for index in range(1, 4)
        )
        query_plan = plan(
            constraint=TargetConstraint("age", "range", "25-35")
        )
        collector, ctx, _repo, rednote, *_ = build(
            summaries=posts,
            details={item.source_post_id: item for item in posts},
            comment_pages={},
            target=200,
            query_plan=query_plan,
            cohort_eligibility="unknown",
        )
        checkpoint = valid_v4_checkpoint()
        checkpoint["planner_exhausted"] = True
        ctx.run["step"]["checkpoint"] = checkpoint

        result = collector.collect(ctx)

        direction = result.checkpoint.direction_state["direction-1"]
        self.assertEqual(result.disposition, "evidence_exhausted")
        self.assertEqual(result.checkpoint.provisional_persona_ids, ())
        self.assertEqual(direction["usable_unique_personas"], 0)
        self.assertEqual(direction["processed_post_ids"], ["post-1", "post-2"])
        self.assertEqual(
            [call for call in rednote.calls if call[0] == "fetch_post"],
            [("fetch_post", "post-1"), ("fetch_post", "post-2")],
        )

    def test_post_author_profile_does_not_count_as_comment_page_gain(self):
        detail = post("post-1", "author-1", "作者的真实表达")
        collector, ctx, _repo, _rednote, _evidence, personas, _profiler = build(
            summaries=(), details={"post-1": detail}, target=200
        )
        state, _comments_work_id = self._comment_resume_state(
            pages=0,
            usable=0,
            cursor=None,
            work_status="ready",
        )
        state["post_state"]["post-1"]["last_page_gain"] = 0
        del state["work_unit_state"]["comments:direction-1:post-1:0"]
        state["direction_state"]["direction-1"].update(
            {
                "attempted_post_ids": [],
                "processed_post_ids": [],
                "source_exhausted": False,
            }
        )
        state["post_state"]["post-1"].update(
            {
                "detail_status": "pending",
                "settled_comment_pages": 0,
            }
        )
        state["processed_post_count"] = 0
        post_work_id = "post:direction-1:post-1"
        state["work_unit_state"][post_work_id] = RealtimeCollector._ready_work(
            "post"
        )

        collector._execute_v4_work(ctx, state, post_work_id, target=200)

        pending = self._pending_profiles(state)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["source_kind"], "post_author")
        self.assertIsNone(pending[0]["comment_page_no"])
        collector._execute_v4_work(
            ctx, state, pending[0]["work_unit_id"], target=200
        )

        self.assertEqual(
            personas.calls[0]["account"].source_account_id,
            "author-1",
        )

        self.assertEqual(
            state["direction_state"]["direction-1"][
                "usable_unique_personas"
            ],
            1,
        )
        self.assertEqual(
            state["post_state"]["post-1"]["usable_unique_personas"], 1
        )
        self.assertEqual(
            state["post_state"]["post-1"]["last_page_gain"], 0
        )

    def test_profile_content_failures_settle_comment_page_at_zero_gain(self):
        for outcome in ("rejected", "ambiguous", "content_failure"):
            with self.subTest(outcome=outcome):
                page = CommentPageDTO(
                    "rednote",
                    "post-1",
                    (
                        comment(
                            "comment-1",
                            "post-1",
                            "acct-1",
                            "持续出现软便问题",
                        ),
                    ),
                    "page-2",
                    True,
                    NOW,
                )
                collector, ctx, _repo, _rednote, evidence, *_ = build(
                    summaries=(),
                    details={},
                    comment_pages={("post-1", None): page},
                    target=200,
                    profiler_factory=lambda repo, value=outcome: OutcomeProfiler(
                        repo, value
                    ),
                )
                self._seed_comment_post_context(evidence)
                state, work_id = self._comment_resume_state(
                    pages=0,
                    usable=0,
                    cursor=None,
                    work_status="ready",
                )
                state["post_state"]["post-1"]["last_page_gain"] = 0

                collector._execute_v4_work(
                    ctx, state, work_id, target=200
                )
                pending = self._pending_profiles(state)
                self.assertEqual(len(pending), 1)
                collector._execute_v4_work(
                    ctx, state, pending[0]["work_unit_id"], target=200
                )

                self.assertEqual(self._pending_profiles(state), [])
                self.assertEqual(
                    state["post_state"]["post-1"]["last_page_gain"], 0
                )
                self.assertEqual(
                    state["work_unit_state"][
                        "comments:direction-1:post-1:1"
                    ]["status"],
                    "exhausted",
                )

    def test_profile_settlement_queues_the_next_search_page(self):
        query_plan = plan(keywords=("keyword-1",))
        detail = post("post-1", "author-1", "author expression")
        collector, ctx, _repo, _rednote, *_ = build(
            summaries=(),
            details={"post-1": detail},
            search_results={
                ("keyword-1", None): SearchPageDTO(
                    "rednote", (detail,), "page-2", True, NOW
                )
            },
            target=200,
            query_plan=query_plan,
            profiler_factory=lambda repo: OutcomeProfiler(
                repo, "ambiguous"
            ),
        )
        state = valid_v4_checkpoint()
        state["direction_history"][0]["keyword"] = "keyword-1"

        collector._execute_v4_work(
            ctx, state, "search:direction-1:0", target=200
        )
        collector._execute_v4_work(
            ctx, state, "post:direction-1:post-1", target=200
        )
        collector._execute_v4_work(
            ctx, state, "comments:direction-1:post-1:0", target=200
        )
        profile_work_id = self._pending_profiles(state)[0]["work_unit_id"]

        collector._execute_v4_work(
            ctx, state, profile_work_id, target=200
        )

        direction = state["direction_state"]["direction-1"]
        self.assertFalse(direction["source_exhausted"])
        self.assertTrue(direction["frontier_has_more"])
        self.assertEqual(state["direction_history"][0]["status"], "active")
        self.assertEqual(
            state["work_unit_state"]["search:direction-1:1"]["status"],
            "ready",
        )
        CollectionCheckpoint.from_dict(state)

    def test_soft_post_threshold_drains_ready_search_before_exhaustion(self):
        feedback_planner = NoNewDirectionPlanner()
        collector, ctx, _repo, rednote, *_ = build(
            summaries=(),
            details={},
            target=200,
            feedback_planner=feedback_planner,
        )
        state = valid_v4_checkpoint()
        post_ids = [f"post-{index}" for index in range(1, 31)]
        direction = state["direction_state"]["direction-1"]
        direction.update(
            {
                "search_cursor": "page-2",
                "search_pages": 1,
                "discovered_post_ids": list(post_ids),
                "attempted_post_ids": list(post_ids),
                "processed_post_ids": list(post_ids),
                "frontier_has_more": True,
            }
        )
        state["post_state"] = {
            post_id: {
                "direction_id": "direction-1",
                "detail_status": "processed",
                "comment_cursor": None,
                "comment_pages": 1,
                "settled_comment_pages": 1,
                "usable_unique_personas": 0,
                "last_page_gain": 0,
                "has_more": False,
            }
            for post_id in post_ids
        }
        state["processed_post_count"] = 30
        state["comment_page_count"] = 30
        state["work_unit_state"]["search:direction-1:0"][
            "status"
        ] = "completed"
        state["work_unit_state"]["search:direction-1:1"] = (
            RealtimeCollector._ready_work("search")
        )
        state["work_unit_state"]["direction-expansion:1"] = (
            RealtimeCollector._ready_work("direction_expansion")
        )
        ctx.run["step"]["checkpoint"] = state

        result = collector.collect(ctx)

        self.assertEqual([call[0] for call in rednote.calls], ["search_posts"])
        self.assertEqual(len(feedback_planner.calls), 1)
        self.assertEqual(result.disposition, "evidence_exhausted")
        checkpoint = result.checkpoint
        self.assertEqual(checkpoint.processed_post_count, 30)
        self.assertTrue(checkpoint.planner_exhausted)
        self.assertTrue(
            checkpoint.direction_state["direction-1"]["source_exhausted"]
        )
        self.assertEqual(
            checkpoint.direction_state["direction-1"]["frontier_post_ids"],
            [],
        )
        self.assertFalse(
            checkpoint.direction_state["direction-1"]["frontier_has_more"]
        )
        self.assertEqual(
            checkpoint.work_unit_state["search:direction-1:1"]["status"],
            "completed",
        )
        self.assertEqual(
            checkpoint.work_unit_state["direction-expansion:1"]["status"],
            "completed",
        )

    def test_post_cap_discards_unexecuted_next_expansion_variants(self):
        variants = {
            "ready": RealtimeCollector._ready_work(
                "direction_expansion"
            ),
            "cooling_down": {
                **RealtimeCollector._ready_work("direction_expansion"),
                "status": "cooling_down",
                "retry_cycle": 1,
                "transient_failure_count": 1,
                "next_retry_at": "2026-07-28T08:10:00Z",
                "last_safe_failure_class": "transient_failure",
            },
            "global_failure": {
                **RealtimeCollector._ready_work("direction_expansion"),
                "last_safe_failure_class": "global_external_failure",
            },
        }
        for name, expansion_work in variants.items():
            with self.subTest(name=name):
                state = valid_v4_checkpoint()
                state["work_unit_state"]["direction-expansion:1"] = (
                    expansion_work
                )
                CollectionCheckpoint.from_dict(state)

                RealtimeCollector._seal_v4_post_cap(state)
                state["stop_reason"] = "evidence_exhausted"

                self.assertNotIn(
                    "direction-expansion:1", state["work_unit_state"]
                )
                CollectionCheckpoint.from_dict(state)

    def test_soft_post_threshold_processes_a_released_unattempted_post(self):
        detail = post("post-31", "author-31", "must remain eligible")
        collector, ctx, repo, rednote, *_ = build(
            summaries=(), details={"post-31": detail}, target=200
        )
        state = valid_v4_checkpoint()
        processed = [f"post-{index}" for index in range(1, 31)]
        direction = state["direction_state"]["direction-1"]
        direction.update(
            {
                "discovered_post_ids": [*processed, "post-31"],
                "attempted_post_ids": list(processed),
                "processed_post_ids": list(processed),
            }
        )
        state["post_state"] = {
            **{
                post_id: {
                    "direction_id": "direction-1",
                    "detail_status": "processed",
                    "comment_cursor": None,
                    "comment_pages": 1,
                    "settled_comment_pages": 1,
                    "usable_unique_personas": 0,
                    "last_page_gain": 0,
                    "has_more": False,
                }
                for post_id in processed
            },
            "post-31": {
                "direction_id": "direction-1",
                "detail_status": "pending",
                "comment_cursor": None,
                "comment_pages": 0,
                "settled_comment_pages": 0,
                "usable_unique_personas": 0,
                "last_page_gain": 0,
                "has_more": True,
            },
        }
        state["processed_post_count"] = 30
        state["comment_page_count"] = 30
        state["provisional_persona_ids"] = [
            f"persona:existing-{index}" for index in range(199)
        ]
        repo.candidates = {
            f"existing-{index}": {
                "study_run_id": "run-1",
                "filter_status": "accepted",
                "accepted_persona_id": f"persona:existing-{index}",
            }
            for index in range(199)
        }
        state["work_unit_state"]["search:direction-1:0"][
            "status"
        ] = "completed"
        state["work_unit_state"]["post:direction-1:post-31"] = (
            RealtimeCollector._ready_work("post")
        )
        ctx.run["step"]["checkpoint"] = state

        result = collector.collect(ctx)

        self.assertEqual([call[0] for call in rednote.calls], ["fetch_post"])
        self.assertIn("author-31", repo.candidates)
        checkpoint = result.checkpoint
        self.assertIn("post-31", checkpoint.post_state)
        self.assertEqual(len(checkpoint.provisional_persona_ids), 200)
        self.assertNotIn(
            checkpoint.stop_reason,
            {"post_cap", "evidence_exhausted", "technical_failure"},
        )

    def test_target_200_cancels_remaining_page_profiles(self):
        page = CommentPageDTO(
            "rednote",
            "post-1",
            (
                comment("comment-1", "post-1", "acct-1", "长期反复软便"),
                comment("comment-2", "post-1", "acct-2", "换粮后仍软便"),
            ),
            "page-2",
            True,
            NOW,
        )
        collector, ctx, _repo, _rednote, evidence, _personas, profiler = build(
            summaries=(),
            details={},
            comment_pages={("post-1", None): page},
            target=200,
        )
        self._seed_comment_post_context(evidence)
        state, work_id = self._comment_resume_state(
            pages=0,
            usable=0,
            cursor=None,
            work_status="ready",
        )
        state["post_state"]["post-1"]["last_page_gain"] = 0
        state["provisional_persona_ids"] = [
            f"persona:existing-{index}" for index in range(199)
        ]

        collector._execute_v4_work(ctx, state, work_id, target=200)
        first_profile_work = sorted(
            pending["work_unit_id"]
            for pending in self._pending_profiles(state)
        )[0]
        collector._execute_v4_work(
            ctx, state, first_profile_work, target=200
        )

        action = select_next_action(state, ctx.config, NOW)
        self.assertEqual(action.stop_reason, "target_reached")
        self.assertEqual(len(state["provisional_persona_ids"]), 200)
        self.assertEqual(len(profiler.calls), 1)
        self.assertEqual(len(self._pending_profiles(state)), 1)
        self.assertNotIn(
            "comments:direction-1:post-1:1", state["work_unit_state"]
        )

    def test_fifth_comment_page_soft_pauses_without_losing_cursor(self):
        page = CommentPageDTO(
            "rednote",
            "post-1",
            (comment("comment-5", "post-1", "acct-5", "继续观察"),),
            "page-6",
            True,
            NOW,
        )
        collector, ctx, _repo, rednote, evidence, *_ = build(
            summaries=(),
            details={},
            comment_pages={("post-1", "page-5"): page},
            target=200,
        )
        self._seed_comment_post_context(evidence)
        state, work_id = self._comment_resume_state(
            pages=4,
            usable=4,
            cursor="page-5",
            work_status="ready",
        )

        collector._execute_v4_work(ctx, state, work_id, target=200)
        profile_work_id = next(
            key
            for key, value in state["work_unit_state"].items()
            if value["kind"] == "candidate_profile"
            and value["status"] == "ready"
        )
        collector._execute_v4_work(
            ctx, state, profile_work_id, target=200
        )

        post_state = state["post_state"]["post-1"]
        next_work = state["work_unit_state"][
            "comments:direction-1:post-1:5"
        ]
        self.assertEqual(post_state["comment_pages"], 5)
        self.assertEqual(post_state["comment_cursor"], "page-6")
        self.assertTrue(post_state["has_more"])
        self.assertEqual(next_work["status"], "soft_paused")
        self.assertEqual(
            [call for call in rednote.calls if call[0] == "fetch_comments"],
            [("fetch_comments", "post-1", "page-5")],
        )

    def test_tenth_persona_soft_pauses_pending_next_comment_page(self):
        page = CommentPageDTO(
            "rednote",
            "post-1",
            (comment("comment-10", "post-1", "acct-10", "有效观点"),),
            "page-3",
            True,
            NOW,
        )
        collector, ctx, _repo, _rednote, evidence, *_ = build(
            summaries=(),
            details={},
            comment_pages={("post-1", "page-2"): page},
            target=200,
        )
        self._seed_comment_post_context(evidence)
        state, work_id = self._comment_resume_state(
            pages=2,
            usable=9,
            cursor="page-2",
            work_status="ready",
        )
        state["direction_state"]["direction-1"].update(
            {
                "discovered_post_ids": ["post-1", "post-2"],
                "frontier_post_ids": ["post-2"],
                "frontier_has_more": True,
                "source_exhausted": False,
            }
        )

        collector._execute_v4_work(ctx, state, work_id, target=200)
        profile_work_id = next(
            key
            for key, value in state["work_unit_state"].items()
            if value["kind"] == "candidate_profile"
        )
        collector._execute_v4_work(
            ctx,
            state,
            profile_work_id,
            target=200,
        )

        self.assertEqual(
            state["post_state"]["post-1"]["usable_unique_personas"],
            10,
        )
        self.assertEqual(
            state["work_unit_state"]["comments:direction-1:post-1:3"][
                "status"
            ],
            "soft_paused",
        )
        self.assertEqual(state["direction_history"][0]["status"], "active")
        CollectionCheckpoint.from_dict(state)

    def test_soft_pause_closes_direction_after_last_frontier_post(self):
        state, _work_id = self._comment_resume_state(
            pages=5,
            usable=10,
            cursor="page-6",
            work_status="soft_paused",
        )
        state["direction_state"]["direction-1"]["source_exhausted"] = False

        RealtimeCollector._refresh_v4_direction_status(
            state, "direction-1"
        )

        self.assertTrue(
            state["direction_state"]["direction-1"]["source_exhausted"]
        )
        self.assertEqual(
            state["direction_history"][0]["status"], "soft_paused"
        )
        CollectionCheckpoint.from_dict(state)

    def test_resumed_soft_pause_fetches_exactly_one_zero_gain_page(self):
        empty_page = CommentPageDTO(
            "rednote", "post-1", (), "page-7", True, NOW
        )
        collector, ctx, _repo, rednote, evidence, *_ = build(
            summaries=(),
            details={},
            comment_pages={("post-1", "page-6"): empty_page},
            target=200,
        )
        self._seed_comment_post_context(evidence)
        state, work_id = self._comment_resume_state(
            pages=5,
            usable=4,
            cursor="page-6",
            work_status="soft_paused",
        )

        collector._execute_v4_work(ctx, state, work_id, target=200)

        self.assertEqual(
            [call for call in rednote.calls if call[0] == "fetch_comments"],
            [("fetch_comments", "post-1", "page-6")],
        )
        self.assertEqual(
            state["work_unit_state"]["comments:direction-1:post-1:6"][
                "status"
            ],
            "exhausted",
        )

    def test_checkpoint_v3_persists_content_failures_and_safe_observations(self):
        payload = {
            "schema_version": 3,
            "direction_state": {
                "direction-1": {
                    "search_cursor": None,
                    "search_pages": 0,
                    "processed_post_ids": [],
                    "provider_calls": 1,
                    "usable_unique_personas": 0,
                    "source_exhausted": True,
                }
            },
            "post_state": {},
            "observed_account_ids": [],
            "candidate_profile_state": {},
            "provisional_persona_ids": [],
            "processed_post_count": 0,
            "comment_page_count": 0,
            "provider_calls_made": 1,
            "model_calls_made": 0,
            "recoverable_content_failure_count": 1,
            "safe_source_observation_count": 0,
            "stop_reason": "technical_failure",
            "started_at": NOW,
        }

        checkpoint = CollectionCheckpoint.from_dict(
            payload,
            expected_direction_ids=("direction-1",),
        )

        self.assertEqual(checkpoint.to_dict(), payload)
        for field, value in (
            ("recoverable_content_failure_count", True),
            ("safe_source_observation_count", -1),
        ):
            with self.subTest(field=field, value=value):
                with self.assertRaises(ValueError):
                    CollectionCheckpoint.from_dict(
                        {**payload, field: value},
                        expected_direction_ids=("direction-1",),
                    )
        for field in (
            "recoverable_content_failure_count",
            "safe_source_observation_count",
        ):
            with self.subTest(missing=field):
                missing = dict(payload)
                del missing[field]
                with self.assertRaises(ValueError):
                    CollectionCheckpoint.from_dict(
                        missing,
                        expected_direction_ids=("direction-1",),
                    )

    def test_legacy_v3_time_limit_checkpoint_is_readable_and_resumes_active(self):
        collector, ctx, *_rest = build(summaries=(), details={})
        payload = {
            "schema_version": 3,
            "direction_state": {
                "direction-1": {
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
            "stop_reason": "time_limit",
            "started_at": NOW,
        }

        checkpoint = CollectionCheckpoint.from_dict(
            payload,
            expected_direction_ids=("direction-1",),
        )
        ctx.run["step"]["checkpoint"] = payload
        resumed = collector._restore_state(ctx, collector._directions())

        self.assertEqual(checkpoint.stop_reason, "time_limit")
        self.assertIsNone(resumed["stop_reason"])

    def test_invalid_search_closes_only_that_direction_and_continues_next(self):
        invalid = ProviderError(
            "invalid_response", False, "invalid_response"
        )
        usable = post("post-2", "author-2", "direct useful expression")
        query_plan = plan(keywords=("keyword-1", "keyword-2"))
        collector, ctx, _repo, rednote, *_ = build(
            summaries=(),
            details={"post-2": usable},
            search_results={
                ("keyword-1", None): invalid,
                ("keyword-2", None): SearchPageDTO(
                    "rednote", (usable,), None, False, NOW
                ),
            },
            query_plan=query_plan,
            target=1,
        )

        checkpoint = collector.collect(ctx)

        self.assertEqual(checkpoint.stop_reason, "target_reached")
        self.assertTrue(
            checkpoint.direction_state["direction-1"]["source_exhausted"]
        )
        self.assertIsNone(
            checkpoint.direction_state["direction-1"]["search_cursor"]
        )
        self.assertEqual(checkpoint.recoverable_content_failure_count, 1)
        self.assertEqual(
            checkpoint.provisional_persona_ids,
            ("persona:author-2",),
        )
        self.assertEqual(
            [
                call[:2]
                for call in rednote.calls
                if call[0] == "search_posts"
            ],
            [
                ("search_posts", "keyword-1"),
                ("search_posts", "keyword-2"),
            ],
        )

    def test_unavailable_post_is_checkpointed_and_next_post_is_processed(self):
        unavailable = ProviderError(
            "content_unavailable", False, "content_unavailable"
        )
        first = post("post-1", "author-1", "unavailable detail")
        second = post("post-2", "author-2", "usable detail")
        collector, ctx, _repo, rednote, evidence, personas, _ = build(
            summaries=(first, second),
            details={"post-1": unavailable, "post-2": second},
            target=1,
        )

        checkpoint = collector.collect(ctx)

        self.assertEqual(checkpoint.stop_reason, "target_reached")
        self.assertIn(
            "post-1",
            checkpoint.direction_state["direction-1"][
                "processed_post_ids"
            ],
        )
        self.assertNotIn("post-1", checkpoint.post_state)
        self.assertIn("src:post:post-1", evidence.snapshots)
        self.assertNotIn("src:account:author-1", evidence.snapshots)
        self.assertTrue(
            all(
                call["source_account_id"] != "author-1"
                for call in personas.calls
            )
        )
        self.assertEqual(
            [
                call[1]
                for call in rednote.calls
                if call[0] == "fetch_post"
            ],
            ["post-1", "post-2"],
        )
        self.assertEqual(len(personas.calls), 1)

    def test_all_content_failures_end_as_technical_failure(self):
        keywords = tuple(f"keyword-{index}" for index in range(1, 6))
        failures = {
            (keyword, None): ProviderError(
                "invalid_response", False, "invalid_response"
            )
            for keyword in keywords
        }
        collector, ctx, _repo, _rednote, *_ = build(
            summaries=(),
            details={},
            search_results=failures,
            query_plan=plan(keywords=keywords),
        )

        checkpoint = collector.collect(ctx)

        self.assertEqual(checkpoint.stop_reason, "technical_failure")
        self.assertEqual(checkpoint.safe_source_observation_count, 0)
        self.assertEqual(checkpoint.recoverable_content_failure_count, 5)
        self.assertTrue(
            all(
                state["source_exhausted"]
                for state in checkpoint.direction_state.values()
            )
        )

    def test_run_level_provider_error_stops_before_next_direction(self):
        for code in (
            "authentication_failed",
            "payment_or_quota_exhausted",
            "rate_limited",
            "provider_unavailable",
        ):
            with self.subTest(code=code):
                failure = ProviderError(code, False, code)
                collector, ctx, repo, rednote, *_ = build(
                    summaries=(),
                    details={},
                    search_results={("keyword-1", None): failure},
                    query_plan=plan(
                        keywords=("keyword-1", "keyword-2")
                    ),
                )

                with self.assertRaises(ProviderError) as raised:
                    collector.collect(ctx)

                self.assertEqual(raised.exception.code, code)
                self.assertEqual(
                    repo.checkpoints[-1][2]["stop_reason"],
                    "technical_failure",
                )
                self.assertEqual(
                    [
                        call[:2]
                        for call in rednote.calls
                        if call[0] == "search_posts"
                    ],
                    [("search_posts", "keyword-1")],
                )

    def test_recoverable_failures_are_not_replayed_after_restore(self):
        query_plan = plan(keywords=("keyword-1", "keyword-2"))
        collector, ctx, _repo, rednote, *_ = build(
            summaries=(),
            details={},
            query_plan=query_plan,
        )
        ctx.run["step"]["checkpoint"] = {
            "schema_version": 3,
            "direction_state": {
                "direction-1": {
                    "search_cursor": None,
                    "search_pages": 0,
                    "processed_post_ids": [],
                    "provider_calls": 1,
                    "usable_unique_personas": 0,
                    "source_exhausted": True,
                },
                "direction-2": {
                    "search_cursor": None,
                    "search_pages": 1,
                    "processed_post_ids": ["post-1", "post-2"],
                    "provider_calls": 3,
                    "usable_unique_personas": 1,
                    "source_exhausted": True,
                },
            },
            "post_state": {
                "post-2": {
                    "direction_id": "direction-2",
                    "comment_cursor": None,
                    "comment_pages": 0,
                    "usable_unique_personas": 0,
                    "last_page_gain": 0,
                    "has_more": False,
                }
            },
            "observed_account_ids": ["author-2"],
            "candidate_profile_state": {},
            "provisional_persona_ids": ["persona:author-2"],
            "processed_post_count": 2,
            "comment_page_count": 0,
            "provider_calls_made": 4,
            "model_calls_made": 1,
            "recoverable_content_failure_count": 3,
            "safe_source_observation_count": 1,
            "stop_reason": "sources_exhausted",
            "started_at": NOW,
        }

        checkpoint = collector.collect(ctx)

        self.assertEqual(checkpoint.stop_reason, "sources_exhausted")
        self.assertEqual(rednote.calls, [])

    def test_account_enrichment_predicate_requires_all_five_conditions(self):
        base = {
            "has_explicit_hard_constraint": True,
            "validity": "usable",
            "cohort_eligibility": "unknown",
            "account_can_evidence_constraint": True,
            "target_reached": False,
        }
        self.assertTrue(should_fetch_account(**base))
        for key, value in (
            ("has_explicit_hard_constraint", False),
            ("validity", "invalid"),
            ("cohort_eligibility", "evidenced"),
            ("account_can_evidence_constraint", False),
            ("target_reached", True),
        ):
            with self.subTest(key=key):
                self.assertFalse(
                    should_fetch_account(**{**base, key: value})
                )

    def test_normal_path_streams_profiles_without_fetch_account(self):
        detail = post("post-1", "author-1", "我家猫肠胃敏感")
        comments = CommentPageDTO(
            "rednote",
            "post-1",
            (comment("comment-1", "post-1", "acct-1", "同问"),),
            None,
            False,
            NOW,
        )
        collector, ctx, repo, rednote, _evidence, _personas, profiler = build(
            summaries=(detail,),
            details={"post-1": detail},
            comment_pages={("post-1", None): comments},
            target=2,
        )

        checkpoint = collector.collect(ctx)

        self.assertEqual(checkpoint.stop_reason, "target_reached")
        self.assertEqual(len(checkpoint.provisional_persona_ids), 2)
        self.assertEqual(len(repo.profiles), 2)
        self.assertNotIn(
            "fetch_account", [call[0] for call in rednote.calls]
        )
        self.assertEqual(profiler.calls, [("author-1",), ("acct-1",)])

    def test_video_drift_and_duplicate_post_are_skipped_before_detail(self):
        video = post("video-1", "author-v", "视频", media="video")
        image = post("image-1", "author-i", "图文信号")
        collector, ctx, _repo, rednote, *_rest = build(
            summaries=(video, image, image),
            details={"image-1": image},
            target=1,
        )

        checkpoint = collector.collect(ctx)

        detail_calls = [
            call for call in rednote.calls if call[0] == "fetch_post"
        ]
        self.assertEqual(detail_calls, [("fetch_post", "image-1")])
        self.assertEqual(checkpoint.processed_post_count, 1)

    def test_detail_media_drift_is_checkpointed_and_does_not_loop(self):
        drift_summary = post("drift-1", "author-v", "summary image")
        drift_detail = post(
            "drift-1", "author-v", "detail is video", media="video"
        )
        image = post("image-1", "author-i", "image signal")
        collector, ctx, _repo, rednote, *_rest = build(
            summaries=(drift_summary, image),
            details={"drift-1": drift_detail, "image-1": image},
            target=1,
        )

        checkpoint = collector.collect(ctx)

        self.assertEqual(
            [call for call in rednote.calls if call[0] == "fetch_post"],
            [("fetch_post", "drift-1"), ("fetch_post", "image-1")],
        )
        self.assertEqual(checkpoint.processed_post_count, 2)
        self.assertNotIn("drift-1", checkpoint.post_state)

    def test_reply_packet_contains_parent_comment_text_not_a_placeholder(self):
        detail = post("post-1", "author-1", "post context")
        reply = ReplyDTO(
            "rednote",
            "reply-1",
            "comment-1",
            "post-1",
            "reply-author",
            "Reply author",
            "reply expression",
            "2026-07-27T09:01:00Z",
            NOW,
        )
        parent = CommentDTO(
            "rednote",
            "comment-1",
            "post-1",
            "comment-author",
            "Comment author",
            "parent comment context",
            "2026-07-27T09:00:00Z",
            NOW,
            (reply,),
        )
        page = CommentPageDTO(
            "rednote", "post-1", (parent,), None, False, NOW
        )
        collector, ctx, _repo, _rednote, _evidence, _personas, profiler = build(
            summaries=(detail,),
            details={"post-1": detail},
            comment_pages={("post-1", None): page},
            target=3,
        )

        collector.collect(ctx)

        reply_packet = next(
            packet
            for packet in profiler.packets
            if packet.source_account_id == "reply-author"
        )
        self.assertIn("parent comment context", reply_packet.evidence_text_by_ref.values())
        self.assertNotIn(
            "same-thread reply context",
            reply_packet.evidence_text_by_ref.values(),
        )
        reply_expression_ref = next(iter(reply_packet.expression_context_refs))
        self.assertEqual(
            reply_packet.expression_context_refs[reply_expression_ref],
            ("src:comment:comment-1", "src:post:post-1"),
        )

    def test_empty_parent_comment_context_is_not_queued_as_evidence(self):
        detail = post("post-1", "author-1", "post context")
        reply = ReplyDTO(
            "rednote",
            "reply-1",
            "comment-1",
            "post-1",
            "reply-author",
            "Reply author",
            "reply expression",
            "2026-07-27T09:01:00Z",
            NOW,
        )
        parent = CommentDTO(
            "rednote",
            "comment-1",
            "post-1",
            "comment-author",
            "Comment author",
            "",
            "2026-07-27T09:00:00Z",
            NOW,
            (reply,),
        )
        page = CommentPageDTO(
            "rednote", "post-1", (parent,), None, False, NOW
        )
        collector, ctx, _repo, _rednote, _evidence, _personas, profiler = build(
            summaries=(detail,),
            details={"post-1": detail},
            comment_pages={("post-1", None): page},
            target=2,
        )
        state = valid_v4_checkpoint()

        collector._execute_v4_work(
            ctx, state, "search:direction-1:0", target=2
        )
        collector._execute_v4_work(
            ctx, state, "post:direction-1:post-1", target=2
        )
        collector._execute_v4_work(
            ctx, state, "comments:direction-1:post-1:0", target=2
        )
        pending = state["candidate_profile_state"]["reply-author"][
            "pending_profile"
        ]
        reply_expression_ref = next(iter(pending["expression_context_refs"]))

        self.assertEqual(
            pending["expression_context_refs"][reply_expression_ref],
            ["src:post:post-1"],
        )
        self.assertNotIn(
            "src:comment:comment-1", pending["allowed_evidence_refs"]
        )

    def test_stale_empty_parent_context_does_not_fail_profile_restore(self):
        detail = post("post-1", "author-1", "post context")
        reply = ReplyDTO(
            "rednote",
            "reply-1",
            "comment-1",
            "post-1",
            "reply-author",
            "Reply author",
            "reply expression",
            "2026-07-27T09:01:00Z",
            NOW,
        )
        parent = CommentDTO(
            "rednote",
            "comment-1",
            "post-1",
            "comment-author",
            "Comment author",
            "",
            "2026-07-27T09:00:00Z",
            NOW,
            (reply,),
        )
        page = CommentPageDTO(
            "rednote", "post-1", (parent,), None, False, NOW
        )
        collector, ctx, _repo, _rednote, _evidence, _personas, profiler = build(
            summaries=(detail,),
            details={"post-1": detail},
            comment_pages={("post-1", None): page},
            target=2,
        )
        state = valid_v4_checkpoint()

        collector._execute_v4_work(
            ctx, state, "search:direction-1:0", target=2
        )
        collector._execute_v4_work(
            ctx, state, "post:direction-1:post-1", target=2
        )
        collector._execute_v4_work(
            ctx, state, "comments:direction-1:post-1:0", target=2
        )
        pending = state["candidate_profile_state"]["reply-author"][
            "pending_profile"
        ]
        reply_expression_ref = next(iter(pending["expression_context_refs"]))
        pending["expression_context_refs"][reply_expression_ref] = [
            "src:comment:comment-1",
            "src:post:post-1",
        ]
        pending["allowed_evidence_refs"] = sorted(
            {
                *pending["allowed_evidence_refs"],
                "src:comment:comment-1",
            }
        )
        reply_work_id = pending["work_unit_id"]

        collector._execute_v4_work(
            ctx, state, reply_work_id, target=2
        )

        reply_packet = next(
            packet
            for packet in profiler.packets
            if packet.source_account_id == "reply-author"
        )
        reply_expression_ref = next(iter(reply_packet.expression_context_refs))
        self.assertEqual(
            reply_packet.expression_context_refs[reply_expression_ref],
            ("src:post:post-1",),
        )
        self.assertNotIn("", reply_packet.evidence_text_by_ref.values())
        self.assertIn(
            "persona:reply-author", state["provisional_persona_ids"]
        )

    def test_stale_empty_context_is_removed_from_failure_audit(self):
        detail = post("post-1", "author-1", "post context")
        reply = ReplyDTO(
            "rednote",
            "reply-1",
            "comment-1",
            "post-1",
            "reply-author",
            "Reply author",
            "reply expression",
            "2026-07-27T09:01:00Z",
            NOW,
        )
        parent = CommentDTO(
            "rednote",
            "comment-1",
            "post-1",
            "comment-author",
            "Comment author",
            "",
            "2026-07-27T09:00:00Z",
            NOW,
            (reply,),
        )
        page = CommentPageDTO(
            "rednote", "post-1", (parent,), None, False, NOW
        )
        collector, ctx, repo, _rednote, _evidence, _personas, _profiler = build(
            summaries=(detail,),
            details={"post-1": detail},
            comment_pages={("post-1", None): page},
            target=2,
            profiler_factory=lambda repository: OutcomeProfiler(
                repository, "content_failure"
            ),
        )
        state = valid_v4_checkpoint()

        collector._execute_v4_work(
            ctx, state, "search:direction-1:0", target=2
        )
        collector._execute_v4_work(
            ctx, state, "post:direction-1:post-1", target=2
        )
        collector._execute_v4_work(
            ctx, state, "comments:direction-1:post-1:0", target=2
        )
        pending = state["candidate_profile_state"]["reply-author"][
            "pending_profile"
        ]
        reply_expression_ref = next(iter(pending["expression_context_refs"]))
        pending["expression_context_refs"][reply_expression_ref] = [
            "src:comment:comment-1",
            "src:post:post-1",
        ]
        pending["allowed_evidence_refs"] = sorted(
            {
                *pending["allowed_evidence_refs"],
                "src:comment:comment-1",
            }
        )

        collector._execute_v4_work(
            ctx, state, pending["work_unit_id"], target=2
        )

        audit_refs = repo.candidates["reply-author"]["audit"][
            "allowed_evidence_refs"
        ]
        self.assertNotIn("src:comment:comment-1", audit_refs)
        self.assertIn("src:post:post-1", audit_refs)

    def test_paid_batch_overflow_persists_all_and_caps_panel(self):
        detail = post("post-1", "author-1", "作者信号")
        comments = CommentPageDTO(
            "rednote",
            "post-1",
            tuple(
                comment(
                    f"comment-{index}",
                    "post-1",
                    f"acct-{index}",
                    "在哪里买",
                )
                for index in range(1, 4)
            ),
            None,
            False,
            NOW,
        )
        collector, ctx, repo, _rednote, *_rest = build(
            summaries=(detail,),
            details={"post-1": detail},
            comment_pages={("post-1", None): comments},
            target=2,
            profiler_factory=PaidSplitProfiler,
        )

        checkpoint = collector.collect(ctx)

        self.assertEqual(len(repo.candidates), 4)
        self.assertEqual(len(repo.profiles), 4)
        self.assertEqual(len(checkpoint.provisional_persona_ids), 2)
        self.assertEqual(checkpoint.stop_reason, "target_reached")

    def test_paid_batch_persists_cached_items_after_budget_reaches_limit(self):
        detail = post("post-1", "author-1", "author signal")
        comments = CommentPageDTO(
            "rednote",
            "post-1",
            tuple(
                comment(
                    f"comment-{index}",
                    "post-1",
                    f"acct-{index}",
                    "comment signal",
                )
                for index in range(1, 4)
            ),
            None,
            False,
            NOW,
        )
        collector, ctx, repo, _rednote, *_rest = build(
            summaries=(detail,),
            details={"post-1": detail},
            comment_pages={("post-1", None): comments},
            target=10,
            profiler_factory=PaidSplitProfiler,
        )

        def reject_new_model_call(_run_id, provider, _operation, _config):
            if provider == "deepseek" and repo.usage["model_calls_made"] >= 2:
                raise ProviderBudgetExceeded("hard model call budget is exhausted")

        repo.assert_provider_budget = reject_new_model_call

        checkpoint = collector.collect(ctx)

        self.assertEqual(set(repo.profiles), {
            "author-1",
            "acct-1",
            "acct-2",
            "acct-3",
        })
        self.assertEqual(repo.usage["model_calls_made"], 2)
        self.assertEqual(checkpoint.stop_reason, "sources_exhausted")

    def test_panel_target_cancels_unsent_candidate_profile_batches(self):
        detail = post("post-1", "author-1", "作者信号")
        comments = CommentPageDTO(
            "rednote",
            "post-1",
            tuple(
                comment(
                    f"comment-{index}",
                    "post-1",
                    f"acct-{index}",
                    "在哪里买",
                )
                for index in range(1, 10)
            ),
            None,
            False,
            NOW,
        )
        collector, ctx, repo, _rednote, _evidence, _personas, profiler = build(
            summaries=(detail,),
            details={"post-1": detail},
            comment_pages={("post-1", None): comments},
            target=2,
        )

        checkpoint = collector.collect(ctx)

        self.assertEqual(
            profiler.calls,
            [
                ("author-1",),
                tuple(f"acct-{index}" for index in range(1, 9)),
            ],
        )
        self.assertEqual(len(repo.profiles), 9)
        self.assertNotIn("acct-9", repo.profiles)
        self.assertEqual(len(checkpoint.provisional_persona_ids), 2)

    def test_same_account_merges_new_post_expression_without_double_credit(self):
        first = post("post-1", "shared-author", "第一篇真实表达")
        second = post("post-2", "shared-author", "第二篇补充表达")
        collector, ctx, _repo, _rednote, _evidence, personas, profiler = build(
            summaries=(first, second),
            details={"post-1": first, "post-2": second},
            target=10,
        )

        checkpoint = collector.collect(ctx)

        packets = [
            packet
            for packet in profiler.packets
            if packet.source_account_id == "shared-author"
        ]
        self.assertEqual(len(packets), 2)
        self.assertEqual(
            set(packets[-1].expression_context_refs),
            {"ev:src:post:post-1", "ev:src:post:post-2"},
        )
        self.assertIn(
            "第一篇真实表达",
            packets[-1].evidence_text_by_ref.values(),
        )
        self.assertIn(
            "第二篇补充表达",
            packets[-1].evidence_text_by_ref.values(),
        )
        self.assertTrue(
            {"ev:src:post:post-1", "ev:src:post:post-2"}
            <= set(personas.calls[-1]["evidence_ids"]),
        )
        self.assertEqual(
            checkpoint.direction_state["direction-1"][
                "usable_unique_personas"
            ],
            1,
        )
        self.assertEqual(len(checkpoint.provisional_persona_ids), 1)

    def test_same_account_merge_drops_stale_empty_optional_context(self):
        collector, _ctx, _repo, _rednote, evidence, *_rest = build(
            summaries=(), details={}, target=10
        )
        first_post_ref = evidence.store_snapshot(
            post("post-1", "author-1", "first post context"),
            "call:first-post",
        )
        empty_parent_ref = evidence.store_snapshot(
            comment("comment-1", "post-1", "parent-author", ""),
            "call:empty-parent",
        )
        first_reply = ReplyDTO(
            "rednote",
            "reply-1",
            "comment-1",
            "post-1",
            "shared-account",
            "Shared account",
            "first expression",
            "2026-07-27T09:01:00Z",
            NOW,
        )
        first_reply_ref = evidence.store_snapshot(
            first_reply, "call:first-reply"
        )
        first_expression_ref = evidence.create_person_expression(
            "shared-account",
            first_reply_ref,
            first_reply.text,
            empty_parent_ref,
        )
        second_post_ref = evidence.store_snapshot(
            post("post-2", "author-2", "second post context"),
            "call:second-post",
        )
        second_reply = ReplyDTO(
            "rednote",
            "reply-2",
            "comment-2",
            "post-2",
            "shared-account",
            "Shared account",
            "second expression",
            "2026-07-27T10:01:00Z",
            NOW,
        )
        second_reply_ref = evidence.store_snapshot(
            second_reply, "call:second-reply"
        )
        second_expression_ref = evidence.create_person_expression(
            "shared-account",
            second_reply_ref,
            second_reply.text,
            second_post_ref,
        )
        current_packet = CandidateEvidencePacket(
            candidate_id="candidate:shared-account:post-2",
            source_account_id="shared-account",
            display_name="Shared account",
            post_evidence_ref=second_post_ref,
            evidence_text_by_ref={
                second_post_ref: "second post context",
                second_expression_ref: "second expression",
            },
            expression_context_refs={
                second_expression_ref: (second_post_ref,)
            },
            allowed_evidence_refs=frozenset(
                {second_post_ref, second_expression_ref}
            ),
            direction_id="direction-1",
        )
        state = {
            "candidate_profile_state": {
                "shared-account": {
                    "expression_context_refs": {
                        first_expression_ref: [
                            empty_parent_ref,
                            first_post_ref,
                        ]
                    }
                }
            }
        }

        merged = collector._merge_prior_expressions(
            state,
            SimpleNamespace(source_account_id="shared-account"),
            current_packet,
        )

        self.assertEqual(
            merged.expression_context_refs[first_expression_ref],
            (first_post_ref,),
        )
        self.assertEqual(
            merged.expression_context_refs[second_expression_ref],
            (second_post_ref,),
        )
        self.assertNotIn(empty_parent_ref, merged.evidence_text_by_ref)
        self.assertIn("first expression", merged.evidence_text_by_ref.values())
        self.assertIn("second expression", merged.evidence_text_by_ref.values())

    def test_post_detail_author_mismatch_creates_no_persona_evidence(self):
        summary = post("post-1", "summary-author", "搜索摘要")
        mismatched_detail = post(
            "post-1", "different-author", "错误详情归因"
        )
        collector, ctx, repo, _rednote, evidence, personas, _profiler = build(
            summaries=(summary,),
            details={"post-1": mismatched_detail},
            target=1,
        )

        checkpoint = collector.collect(ctx)

        self.assertEqual(checkpoint.stop_reason, "sources_exhausted")
        self.assertEqual(checkpoint.recoverable_content_failure_count, 1)
        self.assertGreater(checkpoint.safe_source_observation_count, 0)
        self.assertEqual(repo.candidates, {})
        self.assertEqual(personas.calls, [])
        self.assertNotIn(
            "ev:src:post:post-1",
            evidence.evidence,
        )

    def test_invalid_comment_page_skips_post_and_continues_collection(self):
        first = post("post-1", "author-1", "first direct expression")
        second = post("post-2", "author-2", "second direct expression")
        collector, ctx, repo, rednote, *_rest = build(
            summaries=(first, second),
            details={"post-1": first, "post-2": second},
            comment_pages={
                ("post-1", None): ProviderError(
                    "invalid_response", False, "invalid_response"
                ),
            },
            target=2,
        )

        checkpoint = collector.collect(ctx)

        self.assertEqual(
            checkpoint.provisional_persona_ids,
            ("persona:author-1", "persona:author-2"),
        )
        self.assertEqual(checkpoint.stop_reason, "target_reached")
        self.assertEqual(checkpoint.recoverable_content_failure_count, 1)
        self.assertFalse(checkpoint.post_state["post-1"]["has_more"])
        self.assertEqual(
            [call[1] for call in rednote.calls if call[0] == "fetch_post"],
            ["post-1", "post-2"],
        )
        self.assertEqual(set(repo.profiles), {"author-1", "author-2"})

    def test_completed_search_replay_has_zero_roi_cost(self):
        detail = post("post-1", "author-1", "作者信号")
        collector, ctx, repo, _rednote, *_rest = build(
            summaries=(detail,),
            details={"post-1": detail},
            soft_provider_calls=0,
        )
        search_key = "collect:run-1:search:direction-1:0:v2"
        repo.completed.add(search_key)

        checkpoint = collector.collect(ctx)

        self.assertEqual(
            checkpoint.direction_state["direction-1"]["provider_calls"], 0
        )
        self.assertEqual(checkpoint.stop_reason, "provider_budget")

    def test_unknown_region_constraint_allows_one_account_lookup(self):
        detail = post("post-1", "author-1", "我想买这款猫零食")
        region_plan = plan(
            constraint=TargetConstraint("region", "equals", "上海")
        )
        enriched = AccountDTO(
            "rednote",
            "author-1",
            "用户author-1",
            "",
            "上海",
            None,
            None,
            None,
            NOW,
        )
        collector, ctx, repo, rednote, *_rest = build(
            summaries=(detail,),
            details={"post-1": detail},
            target=1,
            query_plan=region_plan,
            cohort_eligibility="unknown",
            accounts={"author-1": enriched},
        )

        checkpoint = collector.collect(ctx)

        self.assertEqual(
            [call for call in rednote.calls if call[0] == "fetch_account"],
            [("fetch_account", "author-1")],
        )
        self.assertEqual(
            repo.profiles["author-1"]["cohort_eligibility"],
            "evidenced",
        )
        self.assertEqual(
            repo.candidates["author-1"]["audit"]["verified_constraints"],
            [
                {
                    "field": "region",
                    "operator": "equals",
                    "value": "上海",
                    "evidence_refs": ["ev:account:src:account:author-1"],
                }
            ],
        )
        self.assertEqual(checkpoint.stop_reason, "target_reached")

    def test_account_endpoint_is_not_called_for_unprovable_age(self):
        detail = post("post-1", "author-1", "我想买这款猫零食")
        age_plan = plan(
            constraint=TargetConstraint("age", "range", "25-35")
        )
        collector, ctx, repo, rednote, *_rest = build(
            summaries=(detail,),
            details={"post-1": detail},
            target=1,
            query_plan=age_plan,
            cohort_eligibility="unknown",
        )

        checkpoint = collector.collect(ctx)

        self.assertNotIn(
            "fetch_account", [call[0] for call in rednote.calls]
        )
        self.assertEqual(
            repo.profiles["author-1"]["cohort_eligibility"], "unknown"
        )
        self.assertEqual(checkpoint.stop_reason, "sources_exhausted")

    def test_model_claim_cannot_bypass_exact_constraint_evidence(self):
        detail = post("post-1", "author-1", "我想买这款猫零食")
        age_plan = plan(
            constraint=TargetConstraint("age", "range", "25-35")
        )
        collector, ctx, repo, rednote, *_rest = build(
            summaries=(detail,),
            details={"post-1": detail},
            target=1,
            query_plan=age_plan,
            cohort_eligibility="evidenced",
        )

        checkpoint = collector.collect(ctx)

        self.assertNotIn(
            "fetch_account", [call[0] for call in rednote.calls]
        )
        self.assertEqual(
            repo.profiles["author-1"]["cohort_eligibility"], "unknown"
        )
        self.assertEqual(
            repo.candidates["author-1"]["audit"]["verified_constraints"],
            [],
        )
        self.assertEqual(checkpoint.provisional_persona_ids, ())
        self.assertEqual(checkpoint.stop_reason, "sources_exhausted")

    def test_commenter_constraint_does_not_borrow_post_author_context(self):
        detail = post(
            "post-1",
            "author-1",
            "\u6211\u6765\u81ea\u5e7f\u4e1c\uff0c\u5206\u4eab\u81ea\u5df1\u7684\u4f7f\u7528\u7ecf\u5386",
        )
        comments = CommentPageDTO(
            "rednote",
            "post-1",
            (
                comment(
                    "comment-1",
                    "post-1",
                    "commenter-1",
                    "\u540c\u95ee\uff0c\u60f3\u4e86\u89e3",
                ),
            ),
            None,
            False,
            NOW,
        )
        region_plan = plan(
            constraint=TargetConstraint("region", "equals", "\u5e7f\u4e1c")
        )
        commenter_account = AccountDTO(
            "rednote",
            "commenter-1",
            "\u8bc4\u8bba\u8005",
            "",
            "\u4e0a\u6d77",
            None,
            None,
            None,
            NOW,
        )
        collector, ctx, repo, _rednote, *_rest = build(
            summaries=(detail,),
            details={"post-1": detail},
            comment_pages={("post-1", None): comments},
            target=2,
            query_plan=region_plan,
            cohort_eligibility="unknown",
            accounts={"commenter-1": commenter_account},
        )

        checkpoint = collector.collect(ctx)

        self.assertEqual(
            repo.profiles["commenter-1"]["cohort_eligibility"], "unknown"
        )
        self.assertEqual(
            repo.candidates["commenter-1"]["audit"]["verified_constraints"],
            [],
        )
        self.assertEqual(
            checkpoint.provisional_persona_ids,
            ("persona:author-1",),
        )
        self.assertEqual(checkpoint.stop_reason, "sources_exhausted")

    def test_terminal_account_failure_keeps_usable_profile_and_is_checkpointed(self):
        detail = post("post-1", "author-1", "direct expression")
        region_plan = plan(
            constraint=TargetConstraint("region", "equals", "Shanghai")
        )
        from research.errors import ProviderError

        collector, ctx, repo, rednote, *_rest = build(
            summaries=(detail,),
            details={"post-1": detail},
            target=1,
            query_plan=region_plan,
            cohort_eligibility="unknown",
            accounts={
                "author-1": ProviderError(
                    "provider_unavailable", True, "provider_unavailable"
                )
            },
        )

        checkpoint = collector.collect(ctx)

        self.assertEqual(
            [call for call in rednote.calls if call[0] == "fetch_account"],
            [("fetch_account", "author-1")],
        )
        self.assertIn("author-1", repo.profiles)
        self.assertEqual(
            checkpoint.candidate_profile_state["author-1"][
                "account_lookup_status"
            ],
            "technical_failure",
        )

    def test_account_budget_guard_makes_zero_call_and_keeps_profile(self):
        detail = post("post-1", "author-1", "direct expression")
        region_plan = plan(
            constraint=TargetConstraint("region", "equals", "Shanghai")
        )
        collector, ctx, repo, rednote, *_rest = build(
            summaries=(detail,),
            details={"post-1": detail},
            target=1,
            soft_provider_calls=2,
            query_plan=region_plan,
            cohort_eligibility="unknown",
        )

        checkpoint = collector.collect(ctx)

        self.assertNotIn(
            "fetch_account", [call[0] for call in rednote.calls]
        )
        self.assertIn("author-1", repo.profiles)
        self.assertEqual(checkpoint.stop_reason, "provider_budget")
        self.assertEqual(
            checkpoint.candidate_profile_state["author-1"][
                "account_lookup_status"
            ],
            "budget_blocked",
        )


if __name__ == "__main__":
    unittest.main()
