# -*- coding: utf-8 -*-
"""Two-stage filters and realtime collection tests.

Run with: python test_realtime_collection.py
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from research.collector_service import CollectionCheckpoint, RealtimeCollector
from research.dto import (
    AccountDTO,
    CommentDTO,
    CommentPageDTO,
    PostDTO,
    SearchPageDTO,
)
from research.errors import ProviderError
from research.filters import (
    FilterCandidate,
    deterministic_filter,
    relevance_filter,
)
from research.pipeline import StepContext
from research.repository import ProviderBudgetExceeded


NOW = "2026-07-23T08:00:00Z"


def account(account_id: str) -> AccountDTO:
    return AccountDTO(
        source_platform="rednote",
        source_account_id=account_id,
        nickname=f"测试用户{account_id}",
        bio_text="记录日常体验",
        ip_location=None,
        follower_count=10,
        following_count=3,
        likes_count=20,
        fetched_at=NOW,
    )


def post(post_id: str, account_id: str, text: str) -> PostDTO:
    return PostDTO(
        source_platform="rednote",
        source_post_id=post_id,
        author_account_id=account_id,
        title="咖啡订阅记录" if text else "",
        body_text=text,
        tags=(),
        published_at="2026-07-22T08:00:00Z",
        fetched_at=NOW,
        media_types=(),
        media_count=0,
        provider_media_meta={"count": 0, "items": []},
        internal_url=None,
    )


def page(posts, *, cursor=None, has_more=False):
    return SearchPageDTO("rednote", tuple(posts), cursor, has_more, NOW)


class FixedClock:
    def __init__(self, value=NOW):
        self.value = value

    def now(self):
        return self.value


class FakeRepository:
    def __init__(self):
        self.cancel_requested = False
        self.cancel_after_checks = None
        self.cancel_checks = 0
        self.hard_error = None
        self.hard_after_budget_checks = None
        self.usage_totals = {
            "provider_calls_made": 0,
            "model_calls_made": 0,
            "input_tokens": 0,
            "output_tokens": 0,
        }
        self.provider_call_units = {}
        self._completed_call_keys = set()
        self.budget_checks = []
        self.checkpoints = []
        self.checkpoint_candidate_counts = []
        self.candidates = {}

    def is_cancel_requested(self, _run_id):
        self.cancel_checks += 1
        if (
            self.cancel_after_checks is not None
            and self.cancel_checks >= self.cancel_after_checks
        ):
            return True
        return self.cancel_requested

    def assert_provider_budget(self, run_id, provider, operation, config):
        self.budget_checks.append((run_id, provider, operation, config))
        if self.hard_error is not None and (
            self.hard_after_budget_checks is None
            or len(self.budget_checks) >= self.hard_after_budget_checks
        ):
            raise self.hard_error

    def get_usage_totals(self, _run_id):
        return self.usage_totals

    def get_completed_provider_result(
        self, run_id, call_key, stage, provider, operation, request, *, now
    ):
        if call_key not in self._completed_call_keys:
            return None
        return {
            "provider_call_id": f"call:{call_key}",
            "fetched_at": NOW,
            "raw_response": {},
        }

    def complete_provider_call(self, call_key):
        if call_key not in self._completed_call_keys:
            self._completed_call_keys.add(call_key)
            self.usage_totals["provider_calls_made"] += self.provider_call_units.get(
                call_key, 1
            )

    def save_step_checkpoint(self, run_id, step_name, checkpoint, now):
        self.checkpoints.append((run_id, step_name, checkpoint, now))
        self.checkpoint_candidate_counts.append(len(self.candidates))
        return {
            "status": "running",
            "attempt_count": 0,
            "checkpoint": checkpoint,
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
        row = {
            "study_run_id": run_id,
            "source_account_id": source_account_id,
            "account_snapshot_id": account_snapshot_id,
            "filter_status": filter_status,
            "filter_reason_code": reason_code,
            "audit": dict(audit),
            "ephemeral_body": ephemeral_body,
            "accepted_persona_id": accepted_persona_id,
            "now": now,
            "candidate_days": config.retention.candidate_days,
        }
        self.candidates[source_account_id] = row
        return row


class FakeREDnoteClient:
    def __init__(
        self,
        pages,
        *,
        fail=None,
        comments_by_post=None,
        account_failures=None,
        search_failures=None,
        post_failures=None,
        comment_failures=None,
        bill_failures=False,
    ):
        self.pages = list(pages)
        self.fail = fail
        self.calls = []
        self.comments_by_post = comments_by_post or {}
        self.account_failures = account_failures or {}
        self.search_failures = search_failures or {}
        self.post_failures = post_failures or {}
        self.comment_failures = comment_failures or {}
        self.bill_failures = bill_failures
        self.repo = None
        self.posts = {
            item.source_post_id: item
            for search_page in self.pages
            for item in search_page.posts
        }

    def search_posts(self, direction, cursor, call_key):
        self.calls.append(("search", direction, cursor, call_key))
        if self.fail is not None:
            if self.bill_failures and self.repo is not None:
                self.repo.usage_totals["provider_calls_made"] += 1
            raise self.fail
        if direction in self.search_failures:
            if self.bill_failures and self.repo is not None:
                self.repo.usage_totals["provider_calls_made"] += 1
            raise self.search_failures[direction]
        if not self.pages:
            result = page(())
        else:
            result = self.pages.pop(0)
        if self.repo is not None:
            self.repo.complete_provider_call(call_key)
        return result

    def fetch_post(self, post_id, call_key):
        self.calls.append(("post", post_id, call_key))
        if post_id in self.post_failures:
            raise self.post_failures[post_id]
        item = self.posts[post_id]
        if self.repo is not None:
            self.repo.complete_provider_call(call_key)
        return item, account(item.author_account_id)

    def fetch_comments(self, post_id, cursor, call_key):
        self.calls.append(("comments", post_id, cursor, call_key))
        if post_id in self.comment_failures:
            raise self.comment_failures[post_id]
        result = self.comments_by_post.get(
            (post_id, cursor),
            self.comments_by_post.get(
                post_id,
                CommentPageDTO("rednote", post_id, (), None, False, NOW),
            ),
        )
        if self.repo is not None:
            self.repo.complete_provider_call(call_key)
        return result

    def fetch_account(self, account_id, call_key):
        self.calls.append(("account", account_id, call_key))
        if account_id in self.account_failures:
            raise self.account_failures[account_id]
        if self.repo is not None:
            self.repo.complete_provider_call(call_key)
        return account(account_id)


class FakeEvidenceService:
    def __init__(self):
        self.snapshots = []
        self.observations = []
        self.expressions = []

    def store_snapshot(self, dto, provider_call_id):
        if isinstance(dto, AccountDTO):
            object_id = dto.source_account_id
            source_type = "account"
        else:
            if isinstance(dto, PostDTO):
                object_id = dto.source_post_id
            elif hasattr(dto, "source_comment_id"):
                object_id = dto.source_comment_id
            else:
                object_id = dto.source_reply_id
            source_type = type(dto).__name__.removesuffix("DTO").casefold()
        snapshot_id = f"src:{source_type}:{object_id}:{len(self.snapshots)}"
        self.snapshots.append((snapshot_id, dto, provider_call_id))
        return snapshot_id

    def record_observation(
        self, run_id, snapshot_id, direction_id, fetched_at, provider_call_id
    ):
        observation_id = f"obs:{len(self.observations)}"
        self.observations.append(
            (
                observation_id,
                run_id,
                snapshot_id,
                direction_id,
                fetched_at,
                provider_call_id,
            )
        )
        return observation_id

    def create_person_expression(
        self, account_id, source_ref, text, context_ref
    ):
        evidence_id = f"ev:expression:{len(self.expressions)}"
        self.expressions.append(
            (evidence_id, account_id, source_ref, text, context_ref)
        )
        return evidence_id

    def create_account_metadata(self, account_id, source_ref, now):
        return f"ev:identity:{account_id}:{source_ref}"


class FakePersonaService:
    def __init__(self):
        self.calls = []
        self.personas = {}

    def upsert_real(self, account_dto, evidence_ids, quality, now):
        persona_id = self.personas.setdefault(
            account_dto.source_account_id,
            f"persona:{account_dto.source_account_id}",
        )
        self.calls.append(
            (account_dto, tuple(evidence_ids), dict(quality), now)
        )
        return persona_id, f"version:{account_dto.source_account_id}"


class FakeModelClient:
    def __init__(self, config):
        self.study_run_id = "run-1"
        self.config = config
        self.requests = []
        self.repo = None
        self.call_units = 1
        self._completed_call_keys = set()

    def assert_frozen_plan(self, _question, _locale):
        return None

    def generate_json(self, request):
        self.requests.append(request)
        if self.repo is not None and request.call_key not in self._completed_call_keys:
            self._completed_call_keys.add(request.call_key)
            self.repo.usage_totals["model_calls_made"] += self.call_units
        return SimpleNamespace(
            data={
                "relevant": True,
                "constraints_supported": True,
                "reason_code": "relevant",
            }
        )


def config(**changes):
    values = {
        "panel": SimpleNamespace(target_size=200),
        "rednote": SimpleNamespace(max_pages_per_direction=5),
        "query_planner": SimpleNamespace(
            max_directions=8, max_expansion_rounds=3, low_yield_rounds=2
        ),
        "collection": SimpleNamespace(
            time_limit_seconds=1800,
            minimum_new_personas_per_round=1,
            relevance_max_tokens=160,
            valid_persona_limit=200,
        ),
        "budget": SimpleNamespace(
            soft_provider_calls=480,
            hard_provider_calls=600,
            soft_model_calls=220,
            hard_model_calls=260,
            hard_input_tokens=3_000_000,
            hard_output_tokens=1_500_000,
        ),
        "retrieval": SimpleNamespace(ambiguous_llm_limit=100),
        "quality": SimpleNamespace(minimum_score=0.55),
        "retention": SimpleNamespace(candidate_days=7),
    }
    values.update(changes)
    values["valid_persona_limit"] = min(
        values["panel"].target_size,
        values["collection"].valid_persona_limit,
    )
    return SimpleNamespace(**values)


def context(repo, pipeline_config, *, created_at=NOW, checkpoint=None, plan=None):
    return StepContext(
        run={
            "id": "run-1",
            "status": "collecting",
            "current_step": "collecting",
            "execution_mode": "production",
            "created_at": created_at,
            "step": {"checkpoint": checkpoint},
        },
        plan=plan or {
            "research_question": "咖啡订阅用户体验",
            "output_locale": "zh-CN",
            "config_version": "realtime-pipeline-v1-candidate-2",
        },
        config=pipeline_config,
        repo=repo,
        worker_id="worker-1",
    )


def query_plan():
    return {
        "research_question": "咖啡订阅用户体验",
        "target_constraints": [],
        "search_directions": [
            {
                "direction_id": "direction-1",
                "query_zh": "咖啡订阅用户体验",
                "rationale_internal": "固定测试方向",
            }
        ],
    }


def build_collector(
    search_pages,
    *,
    pipeline_config=None,
    repo=None,
    clock=None,
    fail=None,
    query_plan_value=None,
    personas=None,
    model=None,
    feedback_planner=None,
    comments_by_post=None,
    account_failures=None,
    search_failures=None,
    post_failures=None,
    comment_failures=None,
    bill_failures=False,
):
    pipeline_config = pipeline_config or config()
    repo = repo or FakeRepository()
    rednote = FakeREDnoteClient(
        search_pages,
        fail=fail,
        comments_by_post=comments_by_post,
        account_failures=account_failures,
        search_failures=search_failures,
        post_failures=post_failures,
        comment_failures=comment_failures,
        bill_failures=bill_failures,
    )
    rednote.repo = repo
    evidence = FakeEvidenceService()
    personas = personas or FakePersonaService()
    model = model or FakeModelClient(pipeline_config)
    if hasattr(model, "repo"):
        model.repo = repo
    collector = RealtimeCollector(
        rednote_client=rednote,
        model_client=model,
        evidence_service=evidence,
        persona_service=personas,
        query_plan=query_plan_value or query_plan(),
        clock=clock or FixedClock(),
        feedback_planner=feedback_planner,
    )
    return collector, repo, rednote, evidence, personas, model


def checkpoint_payload(**changes):
    payload = {
        "direction_cursors": {"direction-1": None},
        "direction_pages": {"direction-1": 0},
        "exhausted_direction_ids": [],
        "expanded_directions": [],
        "observations": [],
        "valid_persona_ids": [],
        "accepted_account_ids": [],
        "rounds": 0,
        "expansion_rounds": 0,
        "stop_reason": None,
        "used_mock": False,
        "provider_calls_made": 0,
        "model_calls_made": 0,
        "ambiguous_model_calls": 0,
        "consecutive_low_yield_rounds": 0,
        "started_at": NOW,
    }
    payload.update(changes)
    return payload


class FilterContractTests(unittest.TestCase):
    def candidate(self, **changes):
        values = {
            "source_account_id": "account-1",
            "nickname": "普通用户",
            "bio_text": "记录日常体验",
            "expressions": ("我连续用了三个月咖啡订阅，配送速度很稳定。",),
            "direction_query": "咖啡订阅用户体验",
            "duplicate": False,
        }
        values.update(changes)
        return FilterCandidate(**values)

    def test_deterministic_filter_rejects_only_low_cost_quality_failures(self):
        cases = (
            (self.candidate(expressions=("",)), "empty_expression"),
            (self.candidate(expressions=("暂无",)), "placeholder_expression"),
            (self.candidate(expressions=("……！！！",)), "symbol_only_expression"),
            (self.candidate(duplicate=True), "duplicate_persona"),
            (
                self.candidate(
                    nickname="品牌官方旗舰店",
                    bio_text="官方客服账号",
                    expressions=("欢迎关注品牌官方资讯",),
                ),
                "official_organization",
            ),
            (
                self.candidate(
                    nickname="优惠发布机器人",
                    bio_text="批量发布",
                    expressions=("加微信领取优惠，代理招商批发",),
                ),
                "bulk_marketing",
            ),
        )
        for candidate, reason in cases:
            with self.subTest(reason=reason):
                decision = deterministic_filter(candidate)
                self.assertEqual(decision.status, "rejected")
                self.assertEqual(decision.reason_code, reason)

    def test_thin_human_signals_are_not_rejected_for_low_information(self):
        for text in ("同问", "蹲", "在哪里买"):
            with self.subTest(text=text):
                decision = deterministic_filter(
                    self.candidate(
                        bio_text="",
                        expressions=(text,),
                        direction_query="猫咪 零食",
                    )
                )
                self.assertEqual(decision.status, "accepted")

    def test_only_explicitly_invalid_expressions_fail_locally(self):
        for text in ("", "   ", "！！！", "🤖🤖"):
            with self.subTest(text=text):
                self.assertEqual(
                    deterministic_filter(
                        self.candidate(expressions=(text,))
                    ).status,
                    "rejected",
                )

    def test_filter_has_no_brand_or_sentiment_balance_rule(self):
        negative = self.candidate(
            expressions=("Tesla 的服务让我很失望，我不会推荐。",)
        )
        positive = self.candidate(
            source_account_id="account-2",
            expressions=("Tesla 的服务让我满意，我愿意推荐。",),
        )
        self.assertEqual(deterministic_filter(negative).status, "accepted")
        self.assertEqual(deterministic_filter(positive).status, "accepted")

    def test_real_creators_reviewers_and_practitioners_are_retained_with_category(self):
        cases = (
            (self.candidate(bio_text="生活方式创作者"), "creator"),
            (self.candidate(bio_text="家电测评者"), "reviewer"),
            (self.candidate(bio_text="咖啡行业从业者"), "industry"),
        )
        for candidate, category in cases:
            with self.subTest(category=category):
                decision = deterministic_filter(candidate)
                self.assertEqual(decision.status, "accepted")
                self.assertEqual(decision.account_category, category)

    def test_relevance_uses_literal_evidence_before_model(self):
        class NoCallModel:
            def generate_json(self, _request):
                raise AssertionError("literal relevance must not call the model")

        decision = relevance_filter(
            self.candidate(),
            {
                "research_question": "咖啡订阅用户体验",
                "target_constraints": [],
            },
            NoCallModel(),
        )
        self.assertEqual(decision.status, "accepted")
        self.assertEqual(decision.reason_code, "relevant_literal")

    def test_ambiguous_relevance_uses_versioned_model_limit_and_strict_result(self):
        class FakeModel:
            study_run_id = "run-1"
            config = SimpleNamespace(
                collection=SimpleNamespace(relevance_max_tokens=321)
            )

            def __init__(self):
                self.requests = []
                self.frozen_checks = []

            def assert_frozen_plan(self, question, output_locale):
                self.frozen_checks.append((question, output_locale))

            def generate_json(self, request):
                self.requests.append(request)
                return SimpleNamespace(
                    data={
                        "relevant": True,
                        "constraints_supported": True,
                        "reason_code": "relevant",
                    }
                )

        model = FakeModel()
        decision = relevance_filter(
            self.candidate(expressions=("只记录周末跑步。",)),
            {
                "research_question": "咖啡订阅用户体验",
                "output_locale": "zh-CN",
                "target_constraints": [],
            },
            model,
        )
        self.assertEqual(decision.status, "accepted")
        self.assertEqual(decision.reason_code, "relevant_model")
        self.assertEqual(len(model.requests), 1)
        self.assertEqual(model.requests[0].max_tokens, 321)
        self.assertEqual(model.requests[0].temperature, 0)
        self.assertIsNotNone(model.requests[0].json_schema)
        self.assertEqual(
            model.frozen_checks, [("咖啡订阅用户体验", "zh-CN")]
        )

    def test_relevance_call_key_is_stable_for_same_evidence_and_changes_with_evidence(self):
        class FakeModel:
            study_run_id = "run-key"
            config = SimpleNamespace(
                collection=SimpleNamespace(relevance_max_tokens=160)
            )

            def __init__(self):
                self.requests = []

            def assert_frozen_plan(self, _question, _locale):
                return None

            def generate_json(self, request):
                self.requests.append(request)
                return SimpleNamespace(
                    data={
                        "relevant": False,
                        "constraints_supported": False,
                        "reason_code": "insufficient_evidence",
                    }
                )

        model = FakeModel()
        plan = {
            "research_question": "咖啡订阅用户体验",
            "output_locale": "zh-CN",
            "target_constraints": [],
        }
        relevance_filter(
            self.candidate(expressions=("只记录周末跑步。",)), plan, model
        )
        relevance_filter(
            self.candidate(expressions=("只记录周末跑步。",)), plan, model
        )
        relevance_filter(
            self.candidate(expressions=("只记录周末骑行。",)), plan, model
        )
        keys = [request.call_key for request in model.requests]
        self.assertEqual(keys[0], keys[1])
        self.assertNotEqual(keys[0], keys[2])

    def test_relevance_rejects_inconsistent_or_extra_model_fields(self):
        class FakeModel:
            study_run_id = "run-invalid"
            config = SimpleNamespace(
                collection=SimpleNamespace(relevance_max_tokens=160)
            )

            def __init__(self, data):
                self.data = data

            def assert_frozen_plan(self, _question, _locale):
                return None

            def generate_json(self, _request):
                return SimpleNamespace(data=self.data)

        plan = {
            "research_question": "咖啡订阅用户体验",
            "output_locale": "zh-CN",
            "target_constraints": [],
        }
        invalid = (
            {
                "relevant": True,
                "constraints_supported": True,
                "reason_code": "not_relevant",
            },
            {
                "relevant": 1,
                "constraints_supported": True,
                "reason_code": "relevant",
            },
            {
                "relevant": True,
                "constraints_supported": True,
                "reason_code": "relevant",
                "extra": "forbidden",
            },
        )
        for data in invalid:
            with self.subTest(data=data):
                with self.assertRaisesRegex(Exception, "invalid_response"):
                    relevance_filter(
                        self.candidate(expressions=("只记录周末跑步。",)),
                        plan,
                        FakeModel(data),
                    )

    def test_target_constraint_requires_literal_person_evidence_before_model(self):
        class NoConstraintGuessModel:
            study_run_id = "run-constraint"
            config = SimpleNamespace(
                collection=SimpleNamespace(relevance_max_tokens=160)
            )

            def __init__(self):
                self.requests = []

            def assert_frozen_plan(self, _question, _locale):
                return None

            def generate_json(self, request):
                self.requests.append(request)
                return SimpleNamespace(
                    data={
                        "relevant": True,
                        "constraints_supported": True,
                        "reason_code": "relevant",
                    }
                )

        model = NoConstraintGuessModel()
        decision = relevance_filter(
            self.candidate(expressions=("咖啡订阅配送很稳定。",)),
            {
                "research_question": "上海用户的咖啡订阅体验",
                "output_locale": "zh-CN",
                "target_constraints": [
                    {"field": "region", "operator": "equals", "value": "上海"}
                ],
            },
            model,
        )
        self.assertEqual(decision.status, "rejected")
        self.assertEqual(
            decision.reason_code, "target_constraint_not_evidenced"
        )
        self.assertEqual(model.requests, [])

    def test_hard_constraint_fields_require_self_evidence_not_topic_mentions(self):
        class RejectAmbiguousModel:
            study_run_id = "run-hard-constraints"
            config = SimpleNamespace(
                collection=SimpleNamespace(relevance_max_tokens=160)
            )

            def __init__(self):
                self.requests = []

            def assert_frozen_plan(self, _question, _locale):
                return None

            def generate_json(self, request):
                self.requests.append(request)
                return SimpleNamespace(
                    data={
                        "relevant": False,
                        "constraints_supported": False,
                        "reason_code": "insufficient_evidence",
                    }
                )

        cases = (
            (
                "region",
                "equals",
                "上海",
                "我居住在上海，咖啡订阅配送很稳定。",
                "去上海旅游时喝了咖啡。",
            ),
            (
                "experience",
                "contains",
                "Tesla",
                "我拥有 Tesla 三年了，也长期使用咖啡订阅。",
                "我看过 Tesla 的广告，也研究咖啡订阅。",
            ),
            (
                "occupation",
                "equals",
                "designer",
                "I work as a designer，咖啡订阅很方便。",
                "I like a designer's review，咖啡订阅很方便。",
            ),
            (
                "identity",
                "equals",
                "Gen Z",
                "I identify as Gen Z，咖啡订阅很方便。",
                "I study Gen Z habits，咖啡订阅很方便。",
            ),
        )
        for field, operator, value, positive, ambiguous in cases:
            plan = {
                "research_question": "咖啡订阅用户体验",
                "output_locale": "zh-CN",
                "target_constraints": [
                    {"field": field, "operator": operator, "value": value}
                ],
            }
            with self.subTest(field=field, kind="positive"):
                decision = relevance_filter(
                    self.candidate(expressions=(positive,)), plan, None
                )
                self.assertEqual(decision.status, "accepted")
            with self.subTest(field=field, kind="ambiguous"):
                model = RejectAmbiguousModel()
                decision = relevance_filter(
                    self.candidate(expressions=(ambiguous,)), plan, model
                )
                self.assertEqual(decision.status, "rejected")
                self.assertEqual(len(model.requests), 1)

    def test_pet_care_experience_accepts_direct_ownership_but_not_topic_mentions(self):
        plan = {
            "research_question": "养猫人群如何选择功能性零食？",
            "output_locale": "zh-CN",
            "target_constraints": [
                {"field": "experience", "operator": "contains", "value": "养猫人群"}
            ],
        }

        accepted = relevance_filter(
            self.candidate(
                expressions=("我家猫最近肠胃敏感，会认真挑选功能性零食。",)
            ),
            plan,
            None,
        )
        mentioned = relevance_filter(
            self.candidate(expressions=("最近在研究猫咪肠胃敏感这个话题。",)),
            plan,
            None,
        )

        self.assertEqual(accepted.status, "accepted")
        self.assertNotEqual(mentioned.status, "accepted")
        for expression in (
            "我养了一只猫，会认真挑选功能性零食。",
            "我有一只猫，会认真挑选功能性零食。",
            "本人一直养着两只猫，会认真挑选功能性零食。",
            "我养了四只猫，会认真挑选功能性零食。",
            "我养了十二只猫，会认真挑选功能性零食。",
            "我养猫并且会认真挑选功能性零食。",
            "我养猫也会认真挑选功能性零食。",
            "我养猫三年了，会认真挑选功能性零食。",
            "我家猫每天吃功能性零食。",
        ):
            with self.subTest(accepted_expression=expression):
                direct = relevance_filter(
                    self.candidate(expressions=(expression,)), plan, None
                )
                self.assertEqual(direct.status, "accepted")
        for expression in (
            "我不养猫，只是在研究功能性零食。",
            "客户家里有猫，常问我功能性零食。",
            "我家附近有流浪猫，也有人投喂功能性零食。",
            "我正在研究养猫人群的功能性零食需求。",
            "我采访了养猫人群，讨论功能性零食。",
            "我家店里有猫粮，也卖功能性零食。",
            "我的猫咪玩偶旁边是功能性零食样品。",
            "我在养猫知识社群做运营，自己没有宠物，只研究功能性零食。",
            "我照顾猫咪玩偶，旁边放着功能性零食样品。",
            "我照料猫咪玩具的展示，只在做品牌内容。",
            "我照料猫咪道具的展示，只在做品牌内容。",
            "我照料猫咪的仿真雕塑，只在做展示。",
            "我照料猫咪会馆的展示，只在做品牌内容。",
            "我有猫咪吃播账号，主要做品牌内容。",
            "我有猫咪喜欢的玩具店，主要做商业运营。",
            "我家猫粮店卖功能性零食，但我没有养宠物。",
            "我的猫粮品牌做功能性零食，但我没有猫。",
        ):
            with self.subTest(expression=expression):
                rejected = relevance_filter(
                    self.candidate(expressions=(expression,)), plan, None
                )
                self.assertNotEqual(rejected.status, "accepted")

    def test_age_range_uses_explicit_self_reported_age(self):
        plan = {
            "research_question": "15-24 岁用户的咖啡订阅体验",
            "output_locale": "zh-CN",
            "target_constraints": [
                {"field": "age", "operator": "range", "value": "15-24"}
            ],
        }
        accepted = relevance_filter(
            self.candidate(expressions=("我今年20岁，咖啡订阅很方便。",)),
            plan,
            None,
        )
        rejected = relevance_filter(
            self.candidate(expressions=("我今年30岁，咖啡订阅很方便。",)),
            plan,
            None,
        )
        self.assertEqual(accepted.status, "accepted")
        self.assertEqual(rejected.status, "rejected")
        self.assertEqual(
            rejected.reason_code, "target_constraint_not_evidenced"
        )

    def test_model_cannot_promote_a_location_mention_to_region_qualification(self):
        class OverconfidentModel:
            study_run_id = "run-overconfident"
            config = SimpleNamespace(
                collection=SimpleNamespace(relevance_max_tokens=160)
            )

            def __init__(self):
                self.requests = []

            def assert_frozen_plan(self, _question, _locale):
                return None

            def generate_json(self, request):
                self.requests.append(request)
                return SimpleNamespace(
                    data={
                        "relevant": True,
                        "constraints_supported": True,
                        "reason_code": "relevant",
                    }
                )

        model = OverconfidentModel()
        decision = relevance_filter(
            self.candidate(
                expressions=("I visited Shanghai and use a coffee subscription.",)
            ),
            {
                "research_question": "Shanghai users coffee subscription experience",
                "output_locale": "en",
                "target_constraints": [
                    {"field": "region", "operator": "equals", "value": "Shanghai"}
                ],
            },
            model,
        )
        self.assertEqual(len(model.requests), 1)
        self.assertEqual(decision.status, "rejected")
        self.assertEqual(
            decision.reason_code, "target_constraint_not_evidenced"
        )

    def test_age_parser_rejects_duration_and_region_token_is_not_topic_relevance(self):
        age = relevance_filter(
            self.candidate(
                expressions=("I am 20 minutes from the cafe and use a coffee subscription.",)
            ),
            {
                "research_question": "15-24 year old coffee subscription users",
                "output_locale": "en",
                "target_constraints": [
                    {"field": "age", "operator": "range", "value": "15-24"}
                ],
            },
            None,
        )
        self.assertNotEqual(age.status, "accepted")

        region_only = relevance_filter(
            self.candidate(
                expressions=("I live in Shanghai, but only discuss running.",)
            ),
            {
                "research_question": "Shanghai users coffee subscription experience",
                "output_locale": "en",
                "target_constraints": [
                    {"field": "region", "operator": "equals", "value": "Shanghai"}
                ],
            },
            None,
        )
        self.assertNotEqual(region_only.status, "accepted")


from test_realtime_collector_v2 import RealtimeCollectorV2ContractTests


class LegacyV1RealtimeCollectorContract:
    def test_public_progress_checkpoint_precedes_final_candidate_result(self):
        local = config(panel=SimpleNamespace(target_size=1))
        collector, repo, *_rest = build_collector(
            [page([post("post-progress", "account-progress", "真实体验内容")])],
            pipeline_config=local,
        )

        checkpoint = collector.collect(context(repo, local))

        self.assertEqual(checkpoint.stop_reason, "target_reached")
        self.assertEqual(len(repo.candidates), 1)
        self.assertEqual(repo.checkpoint_candidate_counts[0], 0)
        self.assertEqual(repo.checkpoint_candidate_counts[-1], 1)

    def test_accepted_candidate_persists_constraint_qualification_with_evidence_refs(self):
        local = config(
            collection=SimpleNamespace(
                time_limit_seconds=1800,
                minimum_new_personas_per_round=1,
                relevance_max_tokens=160,
                valid_persona_limit=1,
            )
        )
        plan = {
            "research_question": "养猫人群如何选择功能性零食？",
            "target_constraints": [
                {"field": "experience", "operator": "contains", "value": "养猫人群"}
            ],
            "search_directions": [
                {
                    "direction_id": "direction-1",
                    "query_zh": "养猫 功能性零食",
                    "rationale_internal": "测试资格证据",
                }
            ],
        }
        collector, repo, _rednote, _evidence, _personas, _model = build_collector(
            [page([post("post-1", "account-1", "我家猫会吃功能性零食。")])],
            pipeline_config=local,
            query_plan_value=plan,
        )

        checkpoint = collector.collect(context(repo, local))

        self.assertEqual(checkpoint.stop_reason, "target_reached")
        qualification = repo.candidates["account-1"]["audit"][
            "verified_constraints"
        ]
        self.assertEqual(
            [(item["field"], item["operator"], item["value"]) for item in qualification],
            [("experience", "contains", "养猫人群")],
        )
        self.assertTrue(qualification[0]["evidence_refs"])
        self.assertEqual(
            repo.candidates["account-1"]["audit"][
                "accepted_persona_version_id"
            ],
            "version:account-1",
        )

    def test_one_unavailable_commenter_does_not_abort_later_candidates(self):
        bad_comment = CommentDTO(
            "rednote", "comment-bad", "post-1", "account-bad",
            "咖啡订阅体验一般。", "2026-07-22T09:00:00Z", NOW, (),
        )
        good_comment = CommentDTO(
            "rednote", "comment-good", "post-1", "account-good",
            "咖啡订阅体验稳定。", "2026-07-22T09:01:00Z", NOW, (),
        )
        comments = CommentPageDTO(
            "rednote", "post-1", (bad_comment, good_comment), None, False, NOW
        )
        local = config(
            collection=SimpleNamespace(
                time_limit_seconds=1800,
                minimum_new_personas_per_round=1,
                relevance_max_tokens=160,
                valid_persona_limit=1,
            )
        )
        collector, repo, rednote, _evidence, personas, _model = build_collector(
            [page([post("post-1", "author-1", "")])],
            pipeline_config=local,
            comments_by_post={"post-1": comments},
            account_failures={
                "account-bad": ProviderError(
                    "content_unavailable", False, "content_unavailable"
                )
            },
        )

        checkpoint = collector.collect(context(repo, local))

        self.assertEqual(checkpoint.stop_reason, "target_reached")
        self.assertEqual(checkpoint.valid_persona_ids, ("persona:account-good",))
        self.assertEqual(
            [item[0].source_account_id for item in personas.calls], ["account-good"]
        )
        self.assertEqual(
            [call[1] for call in rednote.calls if call[0] == "account"],
            ["account-bad", "account-good"],
        )

    def test_invalid_search_direction_does_not_abort_other_directions(self):
        local = config(
            collection=SimpleNamespace(
                time_limit_seconds=1800,
                minimum_new_personas_per_round=1,
                relevance_max_tokens=160,
                valid_persona_limit=1,
            )
        )
        plan = query_plan()
        plan["search_directions"] = [
            {
                "direction_id": "direction-bad",
                "query_zh": "失效方向",
                "rationale_internal": "测试局部失败",
            },
            {
                "direction_id": "direction-good",
                "query_zh": "咖啡订阅用户体验",
                "rationale_internal": "测试继续采集",
            },
        ]
        collector, repo, rednote, _evidence, _personas, _model = build_collector(
            [page([post("post-1", "account-1", "咖啡订阅体验稳定。")])],
            pipeline_config=local,
            query_plan_value=plan,
            search_failures={
                "失效方向": ProviderError(
                    "invalid_response", False, "invalid_response"
                )
            },
        )

        checkpoint = collector.collect(context(repo, local))

        self.assertEqual(checkpoint.stop_reason, "target_reached")
        self.assertEqual(len(checkpoint.valid_persona_ids), 1)
        self.assertEqual(
            [call[1] for call in rednote.calls if call[0] == "search"],
            ["失效方向", "咖啡订阅用户体验"],
        )

    def test_repeated_invalid_search_shapes_escalate_provider_failure(self):
        plan = query_plan()
        plan["search_directions"] = [
            {
                "direction_id": f"direction-{index}",
                "query_zh": query,
                "rationale_internal": "测试连续契约错误",
            }
            for index, query in enumerate(("失效方向一", "失效方向二"), start=1)
        ]
        failure = ProviderError("invalid_response", False, "invalid_response")
        collector, repo, _rednote, _evidence, _personas, _model = build_collector(
            [],
            query_plan_value=plan,
            search_failures={"失效方向一": failure, "失效方向二": failure},
        )

        checkpoint = collector.collect(context(repo, config()))

        self.assertEqual(checkpoint.stop_reason, "provider_unavailable")

    def test_invalid_post_and_comment_shapes_do_not_share_an_error_streak(self):
        local = config(
            collection=SimpleNamespace(
                time_limit_seconds=1800,
                minimum_new_personas_per_round=1,
                relevance_max_tokens=160,
                valid_persona_limit=1,
            )
        )
        failure = ProviderError("invalid_response", False, "invalid_response")
        collector, repo, _rednote, _evidence, _personas, _model = build_collector(
            [
                page(
                    [
                        post("post-bad-detail", "account-bad", "咖啡订阅体验。"),
                        post("post-bad-comments", "account-good", "咖啡订阅体验稳定。"),
                    ]
                )
            ],
            pipeline_config=local,
            post_failures={"post-bad-detail": failure},
            comment_failures={"post-bad-comments": failure},
        )

        checkpoint = collector.collect(context(repo, local))

        self.assertEqual(checkpoint.stop_reason, "target_reached")
        self.assertEqual(len(checkpoint.valid_persona_ids), 1)

    def test_one_unknown_comment_failure_isolated_and_later_post_fills_target(self):
        local = config(
            collection=SimpleNamespace(
                time_limit_seconds=1800,
                minimum_new_personas_per_round=1,
                relevance_max_tokens=160,
                valid_persona_limit=2,
            )
        )
        failure = ProviderError("unknown", False, "unknown")
        collector, repo, _rednote, _evidence, _personas, _model = build_collector(
            [
                page(
                    [
                        post("post-comments-unavailable", "account-1", "咖啡订阅体验稳定。"),
                        post("post-comments-good", "account-2", "咖啡订阅体验方便。"),
                    ]
                )
            ],
            pipeline_config=local,
            comment_failures={"post-comments-unavailable": failure},
        )

        checkpoint = collector.collect(context(repo, local))

        self.assertEqual(checkpoint.stop_reason, "target_reached")
        self.assertEqual(len(checkpoint.valid_persona_ids), 2)

    def test_repeated_unknown_comment_failures_escalate_after_preserving_first_author(self):
        local = config(
            collection=SimpleNamespace(
                time_limit_seconds=1800,
                minimum_new_personas_per_round=1,
                relevance_max_tokens=160,
                valid_persona_limit=2,
            )
        )
        failure = ProviderError("unknown", False, "unknown")
        collector, repo, _rednote, _evidence, _personas, _model = build_collector(
            [
                page(
                    [
                        post("post-comments-unknown-1", "account-1", "咖啡订阅体验稳定。"),
                        post("post-comments-unknown-2", "account-2", "咖啡订阅体验方便。"),
                    ]
                )
            ],
            pipeline_config=local,
            comment_failures={
                "post-comments-unknown-1": failure,
                "post-comments-unknown-2": failure,
            },
        )

        checkpoint = collector.collect(context(repo, local))

        self.assertEqual(checkpoint.stop_reason, "provider_unavailable")
        self.assertEqual(checkpoint.valid_persona_ids, ("persona:account-1",))

    def test_recoverable_failure_syncs_durable_usage_into_checkpoint(self):
        failure = ProviderError("invalid_response", False, "invalid_response")
        collector, repo, _rednote, _evidence, _personas, _model = build_collector(
            [], fail=failure, bill_failures=True
        )

        checkpoint = collector.collect(context(repo, config()))

        self.assertEqual(checkpoint.provider_calls_made, 1)

    def test_checkpoint_round_trips_exactly_and_accepts_only_seven_stop_reasons(self):
        for reason in (
            "target_reached",
            "soft_budget",
            "hard_budget",
            "time_limit",
            "low_yield",
            "provider_unavailable",
            "cancelled",
        ):
            with self.subTest(reason=reason):
                payload = checkpoint_payload(stop_reason=reason)
                checkpoint = CollectionCheckpoint.from_dict(payload)
                self.assertEqual(checkpoint.to_dict(), payload)
        with self.assertRaises(ValueError):
            CollectionCheckpoint.from_dict(
                checkpoint_payload(stop_reason="unknown_reason")
            )
        with self.assertRaises(ValueError):
            CollectionCheckpoint.from_dict(
                {**checkpoint_payload(), "unexpected": True}
            )

    def test_target_counts_200_unique_valid_personas_and_never_mocks(self):
        candidates = [
            post("post-0", "duplicate-account", "咖啡订阅的配送很稳定。"),
            post("post-1", "duplicate-account", "咖啡订阅价格可以接受。"),
            post("post-2", "empty-account", ""),
        ]
        candidates.extend(
            post(
                f"post-{index}",
                f"account-{index}",
                f"咖啡订阅体验记录 {index}",
            )
            for index in range(3, 203)
        )
        collector, repo, rednote, evidence, personas, model = build_collector(
            [page(candidates)]
        )

        checkpoint = collector.collect(context(repo, config()))

        self.assertEqual(len(checkpoint.valid_persona_ids), 200)
        self.assertEqual(checkpoint.stop_reason, "target_reached")
        self.assertFalse(checkpoint.used_mock)
        self.assertEqual(len(personas.personas), 200)
        self.assertEqual(len(model.requests), 0)
        self.assertEqual([item[0] for item in rednote.calls[:3]], ["search", "post", "comments"])
        self.assertEqual(sum(item[0] == "search" for item in rednote.calls), 1)
        self.assertEqual(sum(item[0] == "post" for item in rednote.calls), 202)
        self.assertGreater(len(evidence.observations), 0)
        self.assertGreaterEqual(len(repo.checkpoints), 1)
        self.assertEqual(len(repo.budget_checks), len(rednote.calls))

    def test_local_valid_persona_limit_stops_at_ten(self):
        candidates = [
            post(f"post-{index}", f"account-{index}", "咖啡订阅体验")
            for index in range(11)
        ]
        local = config(
            collection=SimpleNamespace(
                time_limit_seconds=1800,
                minimum_new_personas_per_round=1,
                relevance_max_tokens=160,
                valid_persona_limit=10,
            )
        )
        collector, repo, rednote, _evidence, personas, _model = build_collector(
            [page(candidates)], pipeline_config=local
        )

        checkpoint = collector.collect(context(repo, local))

        self.assertEqual(checkpoint.stop_reason, "target_reached")
        self.assertEqual(len(checkpoint.valid_persona_ids), 10)
        self.assertEqual(len(personas.personas), 10)
        self.assertEqual(sum(call[0] == "post" for call in rednote.calls), 10)

    def test_insufficient_results_return_actual_37_without_mock(self):
        candidates = [
            post(f"post-{index}", f"account-{index}", "咖啡订阅体验")
            for index in range(37)
        ]
        pipeline_config = config()
        collector, repo, _rednote, _evidence, _personas, _model = build_collector(
            [page(candidates)], pipeline_config=pipeline_config
        )
        checkpoint = collector.collect(context(repo, pipeline_config))
        self.assertEqual(len(checkpoint.valid_persona_ids), 37)
        self.assertEqual(checkpoint.stop_reason, "low_yield")
        self.assertFalse(checkpoint.used_mock)

    def test_soft_budget_stops_expansion_after_existing_call(self):
        pipeline_config = config(
            budget=SimpleNamespace(
                soft_provider_calls=1,
                hard_provider_calls=10,
                soft_model_calls=10,
                hard_model_calls=10,
                hard_input_tokens=1000,
                hard_output_tokens=1000,
            )
        )
        collector, repo, rednote, _evidence, _personas, _model = build_collector(
            [page([post("post-1", "account-1", "咖啡订阅体验")])],
            pipeline_config=pipeline_config,
        )
        checkpoint = collector.collect(context(repo, pipeline_config))
        self.assertEqual(checkpoint.stop_reason, "soft_budget")
        self.assertEqual(
            [item[0] for item in rednote.calls],
            ["search"],
        )
        self.assertEqual(checkpoint.provider_calls_made, 1)
        self.assertEqual(checkpoint.direction_pages["direction-1"], 0)
        self.assertIsNone(checkpoint.direction_cursors["direction-1"])

    def test_soft_provider_budget_blocks_new_post_and_comment_page_attempts(self):
        def budget(limit):
            return SimpleNamespace(
                soft_provider_calls=limit,
                hard_provider_calls=20,
                soft_model_calls=10,
                hard_model_calls=20,
                hard_input_tokens=1000,
                hard_output_tokens=1000,
            )

        multi_post_config = config(budget=budget(2))
        multi_post, repo, rednote, *_ = build_collector(
            [
                page(
                    [
                        post("post-1", "account-1", "咖啡订阅体验"),
                        post("post-2", "account-2", "咖啡订阅体验"),
                    ]
                )
            ],
            pipeline_config=multi_post_config,
        )
        stopped = multi_post.collect(context(repo, multi_post_config))
        self.assertEqual(stopped.stop_reason, "soft_budget")
        self.assertEqual([call[0] for call in rednote.calls], ["search", "post"])
        self.assertEqual(repo.usage_totals["provider_calls_made"], 2)
        self.assertEqual(stopped.direction_pages["direction-1"], 0)

        comment_one = CommentPageDTO(
            "rednote", "post-3", (), "comment-cursor-1", True, NOW
        )
        comment_two = CommentPageDTO(
            "rednote", "post-3", (), None, False, NOW
        )
        multi_comment_config = config(budget=budget(3))
        multi_comment, repo2, rednote2, *_ = build_collector(
            [page([post("post-3", "account-3", "咖啡订阅体验")])],
            pipeline_config=multi_comment_config,
            comments_by_post={
                ("post-3", None): comment_one,
                ("post-3", "comment-cursor-1"): comment_two,
            },
        )
        stopped2 = multi_comment.collect(context(repo2, multi_comment_config))
        self.assertEqual(stopped2.stop_reason, "soft_budget")
        self.assertEqual(
            [call[0] for call in rednote2.calls],
            ["search", "post", "comments"],
        )
        self.assertEqual(repo2.usage_totals["provider_calls_made"], 3)
        self.assertEqual(stopped2.direction_pages["direction-1"], 0)

    def test_soft_budget_allows_exact_completed_replay_but_no_new_attempt(self):
        pipeline_config = config(
            budget=SimpleNamespace(
                soft_provider_calls=1,
                hard_provider_calls=20,
                soft_model_calls=10,
                hard_model_calls=20,
                hard_input_tokens=1000,
                hard_output_tokens=1000,
            )
        )
        repo = FakeRepository()
        repo.usage_totals["provider_calls_made"] = 1
        repo._completed_call_keys.update(
            {
                "collect:run-1:search:direction-1:0:v1",
                "collect:run-1:post:post-1:v1",
            }
        )
        collector, _repo, rednote, *_ = build_collector(
            [page([post("post-1", "account-1", "咖啡订阅体验")])],
            repo=repo,
            pipeline_config=pipeline_config,
        )
        checkpoint = collector.collect(context(repo, pipeline_config))
        self.assertEqual(checkpoint.stop_reason, "soft_budget")
        self.assertEqual([call[0] for call in rednote.calls], ["search", "post"])
        self.assertEqual(repo.usage_totals["provider_calls_made"], 1)
        self.assertEqual(checkpoint.direction_pages["direction-1"], 0)

    def test_hard_budget_is_checked_before_and_forbids_external_call(self):
        repo = FakeRepository()
        repo.hard_error = ProviderBudgetExceeded("hard")
        collector, _repo, rednote, _evidence, _personas, _model = build_collector(
            [page([post("post-1", "account-1", "咖啡订阅体验")])],
            repo=repo,
        )
        checkpoint = collector.collect(context(repo, config()))
        self.assertEqual(checkpoint.stop_reason, "hard_budget")
        self.assertEqual(rednote.calls, [])

    def test_two_consecutive_zero_yield_rounds_stop_collection(self):
        empty_one = post("post-1", "account-1", "")
        empty_two = post("post-2", "account-2", "")
        collector, repo, rednote, _evidence, _personas, _model = build_collector(
            [
                page([empty_one], cursor="cursor-1", has_more=True),
                page([empty_two], cursor="cursor-2", has_more=True),
            ]
        )
        checkpoint = collector.collect(context(repo, config()))
        self.assertEqual(checkpoint.stop_reason, "low_yield")
        self.assertEqual(checkpoint.rounds, 2)
        self.assertEqual(sum(item[0] == "search" for item in rednote.calls), 2)

    def test_expansion_round_limit_does_not_limit_normal_pagination_rounds(self):
        pipeline_config = config(
            panel=SimpleNamespace(target_size=3),
            query_planner=SimpleNamespace(
                max_directions=8,
                max_expansion_rounds=1,
                low_yield_rounds=2,
            ),
        )
        collector, repo, rednote, *_ = build_collector(
            [
                page(
                    [post("post-1", "account-1", "咖啡订阅体验")],
                    cursor="cursor-1",
                    has_more=True,
                ),
                page([post("post-2", "account-2", "咖啡订阅体验")]),
            ],
            pipeline_config=pipeline_config,
        )
        checkpoint = collector.collect(context(repo, pipeline_config))
        self.assertEqual(checkpoint.rounds, 2)
        self.assertEqual(len(checkpoint.valid_persona_ids), 2)
        self.assertEqual(sum(call[0] == "search" for call in rednote.calls), 2)

    def test_provider_retry_exhaustion_maps_to_provider_unavailable(self):
        failure = ProviderError(
            "provider_unavailable", True, "provider_unavailable"
        )
        collector, repo, rednote, _evidence, _personas, _model = build_collector(
            [], fail=failure
        )
        checkpoint = collector.collect(context(repo, config()))
        self.assertEqual(checkpoint.stop_reason, "provider_unavailable")
        self.assertEqual(len(rednote.calls), 1)

    def test_user_cancellation_stops_before_external_call(self):
        repo = FakeRepository()
        repo.cancel_requested = True
        collector, _repo, rednote, _evidence, _personas, _model = build_collector(
            [page([post("post-1", "account-1", "咖啡订阅体验")])],
            repo=repo,
        )
        checkpoint = collector.collect(context(repo, config()))
        self.assertEqual(checkpoint.stop_reason, "cancelled")
        self.assertEqual(rednote.calls, [])

    def test_time_limit_uses_injected_clock_and_run_start(self):
        collector, repo, rednote, _evidence, _personas, _model = build_collector(
            [page([post("post-1", "account-1", "咖啡订阅体验")])],
            clock=FixedClock("2026-07-23T08:30:01Z"),
        )
        checkpoint = collector.collect(context(repo, config()))
        self.assertEqual(checkpoint.stop_reason, "time_limit")
        self.assertEqual(rednote.calls, [])

    def test_ambiguous_model_limit_is_global_and_prevents_extra_model_calls(self):
        unrelated = [
            post("post-1", "account-1", "只记录周末跑步。"),
            post("post-2", "account-2", "只记录周末骑行。"),
        ]
        pipeline_config = config(
            retrieval=SimpleNamespace(ambiguous_llm_limit=1)
        )
        collector, repo, _rednote, _evidence, _personas, model = build_collector(
            [page(unrelated)], pipeline_config=pipeline_config
        )
        checkpoint = collector.collect(context(repo, pipeline_config))
        self.assertEqual(len(model.requests), 1)
        self.assertEqual(len(checkpoint.valid_persona_ids), 1)
        self.assertFalse(checkpoint.used_mock)

    def test_exhausted_direction_checkpoint_survives_restart_without_search_replay(self):
        first, repo, rednote, _evidence, _personas, _model = build_collector(
            [page(())]
        )
        stopped = first.collect(context(repo, config()))
        persisted = repo.checkpoints[-1][2]
        self.assertEqual(stopped.stop_reason, "low_yield")
        self.assertEqual(persisted["exhausted_direction_ids"], ["direction-1"])

        restarted, _repo, restarted_rednote, *_ = build_collector(
            [page([post("should-not-load", "account-x", "咖啡订阅体验")])],
            repo=repo,
        )
        resumed = restarted.collect(context(repo, config(), checkpoint=persisted))
        self.assertEqual(resumed.stop_reason, "low_yield")
        self.assertEqual(restarted_rednote.calls, [])
        self.assertEqual(sum(item[0] == "search" for item in rednote.calls), 1)

    def test_restart_uses_checkpoint_cursor_and_never_recreates_accepted_persona(self):
        shared_personas = FakePersonaService()
        resume = checkpoint_payload(
            direction_cursors={"direction-1": "cursor-1"},
            direction_pages={"direction-1": 1},
            valid_persona_ids=["persona:account-1"],
            accepted_account_ids=["account-1"],
            rounds=1,
        )
        collector, repo, rednote, _evidence, personas, _model = build_collector(
            [
                page(
                    [
                        post("post-old", "account-1", "咖啡订阅体验"),
                        post("post-new", "account-2", "咖啡订阅体验"),
                    ]
                )
            ],
            personas=shared_personas,
        )
        checkpoint = collector.collect(
            context(repo, config(), checkpoint=resume)
        )
        self.assertEqual(rednote.calls[0][2], "cursor-1")
        self.assertTrue(
            any(call[0] == "post" and call[1] == "post-old" for call in rednote.calls)
        )
        self.assertEqual(len(personas.calls), 1)
        self.assertEqual(personas.calls[0][0].source_account_id, "account-2")
        self.assertIn("persona:account-1", checkpoint.valid_persona_ids)
        self.assertIn("persona:account-2", checkpoint.valid_persona_ids)

    def test_accepted_author_does_not_hide_new_commenter_on_another_post(self):
        resume = checkpoint_payload(
            valid_persona_ids=["persona:author-1"],
            accepted_account_ids=["author-1"],
        )
        new_comment = CommentDTO(
            "rednote",
            "comment-1",
            "post-2",
            "commenter-1",
            "咖啡订阅配送很稳定。",
            "2026-07-22T09:00:00Z",
            NOW,
            (),
        )
        comment_page = CommentPageDTO(
            "rednote", "post-2", (new_comment,), None, False, NOW
        )
        collector, repo, rednote, _evidence, personas, _model = build_collector(
            [page([post("post-2", "author-1", "咖啡订阅体验")])],
            comments_by_post={"post-2": comment_page},
        )
        checkpoint = collector.collect(
            context(repo, config(), checkpoint=resume)
        )
        self.assertTrue(any(call[0] == "post" for call in rednote.calls))
        self.assertTrue(any(call[0] == "comments" for call in rednote.calls))
        self.assertIn("persona:commenter-1", checkpoint.valid_persona_ids)
        self.assertEqual(
            [call[0].source_account_id for call in personas.calls],
            ["commenter-1"],
        )

    def test_durable_usage_enforces_soft_budget_after_restart(self):
        pipeline_config = config(
            budget=SimpleNamespace(
                soft_provider_calls=2,
                hard_provider_calls=20,
                soft_model_calls=10,
                hard_model_calls=20,
                hard_input_tokens=1000,
                hard_output_tokens=1000,
            )
        )
        repo = FakeRepository()
        repo.usage_totals = {
            "provider_calls_made": 2,
            "model_calls_made": 0,
            "input_tokens": 0,
            "output_tokens": 0,
        }
        collector, _repo, rednote, *_ = build_collector(
            [page([post("post-1", "account-1", "咖啡订阅体验")])],
            repo=repo,
            pipeline_config=pipeline_config,
        )
        checkpoint = collector.collect(
            context(repo, pipeline_config, checkpoint=checkpoint_payload())
        )
        self.assertEqual(checkpoint.stop_reason, "soft_budget")
        self.assertEqual(rednote.calls, [])
        self.assertEqual(checkpoint.provider_calls_made, 2)

    def test_cache_replay_does_not_increase_soft_usage_and_multi_attempt_call_does(self):
        pipeline_config = config(
            budget=SimpleNamespace(
                soft_provider_calls=2,
                hard_provider_calls=20,
                soft_model_calls=10,
                hard_model_calls=20,
                hard_input_tokens=1000,
                hard_output_tokens=1000,
            )
        )
        search_key = "collect:run-1:search:direction-1:0:v1"
        replay_repo = FakeRepository()
        replay_repo.usage_totals["provider_calls_made"] = 1
        replay_repo._completed_call_keys.add(search_key)
        replay_collector, _repo, _rednote, *_ = build_collector(
            [page(())], repo=replay_repo, pipeline_config=pipeline_config
        )
        replayed = replay_collector.collect(
            context(replay_repo, pipeline_config, checkpoint=checkpoint_payload(
                provider_calls_made=1
            ))
        )
        self.assertEqual(replayed.provider_calls_made, 1)
        self.assertEqual(replayed.stop_reason, "low_yield")

        attempt_repo = FakeRepository()
        attempt_repo.provider_call_units[search_key] = 3
        attempt_collector, _repo, attempt_rednote, *_ = build_collector(
            [page(())], repo=attempt_repo, pipeline_config=pipeline_config
        )
        attempted = attempt_collector.collect(
            context(attempt_repo, pipeline_config)
        )
        self.assertEqual(attempted.provider_calls_made, 3)
        self.assertEqual(attempted.stop_reason, "soft_budget")
        self.assertEqual(sum(call[0] == "search" for call in attempt_rednote.calls), 1)

    def test_multi_attempt_model_usage_is_synced_before_soft_stop(self):
        pipeline_config = config(
            budget=SimpleNamespace(
                soft_provider_calls=20,
                hard_provider_calls=30,
                soft_model_calls=2,
                hard_model_calls=10,
                hard_input_tokens=1000,
                hard_output_tokens=1000,
            )
        )
        model = FakeModelClient(pipeline_config)
        model.call_units = 3
        collector, repo, _rednote, _evidence, _personas, _model = build_collector(
            [page([post("post-1", "account-1", "只记录周末跑步。")])],
            pipeline_config=pipeline_config,
            model=model,
        )
        checkpoint = collector.collect(context(repo, pipeline_config))
        self.assertEqual(checkpoint.model_calls_made, 3)
        self.assertEqual(checkpoint.stop_reason, "soft_budget")

    def test_mid_page_cancel_and_hard_budget_do_not_advance_page_checkpoint(self):
        for expected, hard_after, cancel_after in (
            ("cancelled", None, 3),
            ("hard_budget", 2, None),
        ):
            with self.subTest(expected=expected):
                repo = FakeRepository()
                repo.cancel_after_checks = cancel_after
                repo.hard_after_budget_checks = hard_after
                if hard_after is not None:
                    repo.hard_error = ProviderBudgetExceeded("hard")
                collector, _repo, rednote, *_ = build_collector(
                    [page([post("post-1", "account-1", "咖啡订阅体验")])],
                    repo=repo,
                )
                checkpoint = collector.collect(context(repo, config()))
                persisted = repo.checkpoints[-1][2]
                self.assertEqual(checkpoint.stop_reason, expected)
                self.assertEqual([call[0] for call in rednote.calls], ["search"])
                self.assertEqual(persisted["direction_pages"]["direction-1"], 0)
                self.assertIsNone(
                    persisted["direction_cursors"]["direction-1"]
                )
                self.assertEqual(persisted["exhausted_direction_ids"], [])

    def test_candidate_audit_records_accepted_rejected_and_ambiguous_stages(self):
        pipeline_config = config(
            retrieval=SimpleNamespace(ambiguous_llm_limit=0)
        )
        candidates = [
            post("post-empty", "account-empty", ""),
            post("post-ambiguous", "account-ambiguous", "只记录周末跑步。"),
            post("post-accepted", "account-accepted", "咖啡订阅体验很稳定。"),
        ]

        collector, repo, *_ = build_collector(
            [page(candidates)], pipeline_config=pipeline_config
        )
        collector.collect(context(repo, pipeline_config))
        rejected = repo.candidates["account-empty"]
        ambiguous = repo.candidates["account-ambiguous"]
        accepted = repo.candidates["account-accepted"]
        self.assertEqual(
            (rejected["filter_status"], rejected["audit"]["filter_stage"]),
            ("rejected", "quality"),
        )
        self.assertEqual(
            (ambiguous["filter_status"], ambiguous["audit"]["filter_stage"]),
            ("ambiguous", "relevance"),
        )
        self.assertEqual(
            (accepted["filter_status"], accepted["audit"]["filter_stage"]),
            ("accepted", "relevance"),
        )

    def test_collector_enforces_query_plan_constraint_when_base_plan_has_none(self):
        constrained_plan = {
            "research_question": "上海用户的咖啡订阅体验",
            "requested_sources": [
                {"platform": "rednote", "is_evidence_source": True}
            ],
            "target_constraints": [
                {"field": "region", "operator": "equals", "value": "上海"}
            ],
            "search_directions": [
                {
                    "direction_id": "direction-1",
                    "query_zh": "咖啡订阅用户体验",
                    "rationale_internal": "固定测试方向",
                }
            ],
        }
        base_plan = {
            "research_question": "上海用户的咖啡订阅体验",
            "output_locale": "zh-CN",
            "config_version": "realtime-pipeline-v1-candidate-2",
        }
        collector, repo, _rednote, _evidence, personas, model = build_collector(
            [page([post("post-1", "account-1", "咖啡订阅体验很稳定。")])],
            query_plan_value=constrained_plan,
        )
        collector.collect(context(repo, config(), plan=base_plan))
        audit = repo.candidates["account-1"]
        self.assertEqual(audit["filter_status"], "rejected")
        self.assertEqual(
            audit["filter_reason_code"], "target_constraint_not_evidenced"
        )
        self.assertEqual(audit["audit"]["filter_stage"], "relevance")
        self.assertEqual(personas.calls, [])
        self.assertEqual(model.requests, [])

    def test_collection_call_keys_are_stable_and_distinct_at_identifier_boundaries(self):
        candidates = [
            post("post:a", "account:a", "咖啡订阅体验"),
            post("post:a:0", "account:a:0", "咖啡订阅体验"),
        ]
        first, repo, rednote, *_ = build_collector([page(candidates)])
        first.collect(context(repo, config()))
        first_keys = [call[-1] for call in rednote.calls]
        self.assertEqual(len(first_keys), len(set(first_keys)))

        second, repo2, rednote2, *_ = build_collector([page(candidates)])
        second.collect(context(repo2, config()))
        self.assertEqual(first_keys, [call[-1] for call in rednote2.calls])

    def test_low_yield_feedback_expansion_is_checkpointed_and_restart_safe(self):
        class FakeFeedbackPlanner:
            def __init__(self):
                self.calls = []

            def expand(self, existing_plan, locale, summary, expansion_round):
                self.calls.append(
                    (existing_plan, locale, dict(summary), expansion_round)
                )
                return (
                    SimpleNamespace(
                        direction_id="direction-feedback-1",
                        query_zh="咖啡订阅 价格 真实体验",
                        rationale_internal="低产出后扩展价格角度",
                    ),
                )

        pipeline_config = config(
            panel=SimpleNamespace(target_size=1),
            query_planner=SimpleNamespace(
                max_directions=8,
                max_expansion_rounds=1,
                low_yield_rounds=1,
            ),
        )
        repo = FakeRepository()
        repo.cancel_after_checks = 4
        planner = FakeFeedbackPlanner()
        first, _repo, first_rednote, *_ = build_collector(
            [page(())],
            repo=repo,
            pipeline_config=pipeline_config,
            feedback_planner=planner,
        )
        interrupted = first.collect(context(repo, pipeline_config))
        persisted = repo.checkpoints[-1][2]
        self.assertEqual(interrupted.stop_reason, "cancelled")
        self.assertEqual(len(planner.calls), 1)
        self.assertEqual(persisted["expansion_rounds"], 1)
        self.assertEqual(
            persisted["expanded_directions"][0]["direction_id"],
            "direction-feedback-1",
        )
        self.assertEqual(sum(call[0] == "search" for call in first_rednote.calls), 1)

        repo.cancel_after_checks = None
        repo.cancel_checks = 0
        second, _repo, second_rednote, *_ = build_collector(
            [page([post("post-new", "account-new", "咖啡订阅体验")])],
            repo=repo,
            pipeline_config=pipeline_config,
            feedback_planner=planner,
        )
        resumed = second.collect(
            context(repo, pipeline_config, checkpoint=persisted)
        )
        self.assertEqual(resumed.stop_reason, "target_reached")
        self.assertEqual(len(planner.calls), 1)
        self.assertEqual(second_rednote.calls[0][1], "咖啡订阅 价格 真实体验")

    def test_feedback_expansion_obeys_soft_and_hard_budget_before_model(self):
        class NoCallFeedback:
            def __init__(self):
                self.calls = 0

            def expand(self, *_args):
                self.calls += 1
                raise AssertionError("budget must stop feedback before model")

        base_query_config = SimpleNamespace(
            max_directions=8,
            max_expansion_rounds=1,
            low_yield_rounds=1,
        )
        cases = []
        soft_config = config(
            query_planner=base_query_config,
            budget=SimpleNamespace(
                soft_provider_calls=10,
                hard_provider_calls=20,
                soft_model_calls=1,
                hard_model_calls=20,
                hard_input_tokens=1000,
                hard_output_tokens=1000,
            ),
        )
        soft_repo = FakeRepository()
        soft_repo.usage_totals = {
            "provider_calls_made": 0,
            "model_calls_made": 1,
            "input_tokens": 0,
            "output_tokens": 0,
        }
        cases.append(("soft_budget", soft_repo, soft_config))
        hard_repo = FakeRepository()
        hard_repo.hard_error = ProviderBudgetExceeded("hard")
        hard_repo.hard_after_budget_checks = 2
        cases.append(("hard_budget", hard_repo, config(query_planner=base_query_config)))

        for expected, repo, pipeline_config in cases:
            with self.subTest(expected=expected):
                planner = NoCallFeedback()
                collector, _repo, *_ = build_collector(
                    [page(())],
                    repo=repo,
                    pipeline_config=pipeline_config,
                    feedback_planner=planner,
                )
                checkpoint = collector.collect(context(repo, pipeline_config))
                self.assertEqual(checkpoint.stop_reason, expected)
                self.assertEqual(planner.calls, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
