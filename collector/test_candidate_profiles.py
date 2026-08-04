# -*- coding: utf-8 -*-
"""Candidate Persona profile microbatch and evidence-isolation tests."""

from __future__ import annotations

import json
import unittest
from dataclasses import replace
from types import SimpleNamespace

import research.candidate_profiles as candidate_profiles
from research.candidate_profiles import (
    CandidateEvidencePacket,
    CandidateProfile,
    CandidateProfileFailure,
    CandidateProfileBatchService,
    pack_candidate_batches,
)
from research.errors import ProviderError
from research.query_planner import (
    PersonaDimension,
    QueryPlan,
    RequestedSource,
    SearchDirection,
)


DIMENSIONS = (
    PersonaDimension(
        "stance",
        "观点立场",
        "本人对研究问题的态度",
        "single_label",
        "只依据本人表达",
        True,
    ),
    PersonaDimension(
        "usage_context",
        "使用情境",
        "本人明确提到的使用情境",
        "short_text",
        "缺失时返回 NA",
        True,
    ),
)

RESEARCH_QUESTION = "我最近想给自己的咖啡店装修，什么风格更受欢迎？"
DIRECTION = SearchDirection(
    "direction-style",
    "咖啡店 装修 风格",
    "寻找顾客对咖啡店装修风格的真实偏好",
    "颜色、材质或布局的本人观点",
    1,
)

FIELD_DIMENSIONS = (
    PersonaDimension(
        "stance",
        "观点立场",
        "本人对研究问题的态度",
        "single_label",
        "只依据本人表达",
        True,
    ),
    PersonaDimension(
        "usage_modes",
        "使用方式",
        "本人明确提到的使用方式",
        "multi_label",
        "缺失时返回 NA",
        True,
    ),
    PersonaDimension(
        "notes",
        "补充说明",
        "本人明确提到的补充说明",
        "short_text",
        "缺失时返回 NA",
        True,
    ),
)

QUERY_PLAN = QueryPlan(
    research_question=RESEARCH_QUESTION,
    requested_sources=(RequestedSource("rednote", True),),
    target_constraints=(),
    persona_dimension_schema=FIELD_DIMENSIONS,
    search_directions=(DIRECTION,),
)


def packet(candidate_id, account_id, expression_ref, text):
    return CandidateEvidencePacket(
        candidate_id=candidate_id,
        source_account_id=account_id,
        display_name=f"用户-{candidate_id}",
        post_evidence_ref="ev-post",
        evidence_text_by_ref={
            "ev-post": "同一篇图文帖子原文",
            expression_ref: text,
        },
        expression_context_refs={
            expression_ref: ("ev-post",),
        },
        allowed_evidence_refs=frozenset({"ev-post", expression_ref}),
        direction_id=DIRECTION.direction_id,
    )


def dimension_value(
    dimension_key,
    *,
    value=None,
    status="NA",
    confidence="low",
    evidence_refs=None,
):
    return {
        "dimension_key": dimension_key,
        "value": value,
        "status": status,
        "confidence": confidence,
        "evidence_refs": list(evidence_refs or ()),
    }


def model_profile(candidate_id, dimensions=FIELD_DIMENSIONS):
    return {
        "candidate_id": candidate_id,
        "relevant": True,
        "validity": "usable",
        "reason_code": "quality_passed",
        "evidence_depth": "thin",
        "cohort_eligibility": "unknown",
        "dimension_values": [
            dimension_value(dimension.key) for dimension in dimensions
        ],
    }


class StaticProfileModel:
    def __init__(self, raw_profile):
        self.study_run_id = "run-candidate-profile"
        self.stage = "collecting"
        self.raw_profile = raw_profile

    def generate_json(self, _request):
        cloned = json.loads(json.dumps(self.raw_profile, ensure_ascii=False))
        return SimpleNamespace(data={"profiles": [cloned]})


class IsolationModel:
    def __init__(self):
        self.study_run_id = "run-candidate-profile"
        self.stage = "collecting"
        self.batch_sizes = []
        self.requests = []

    def generate_json(self, request):
        self.requests.append(request)
        payload = json.loads(request.messages[-1]["content"])
        candidates = payload["candidates"]
        self.batch_sizes.append(len(candidates))
        profiles = []
        for item in candidates:
            candidate_id = item["candidate_id"]
            expression_ref = item["expressions"][0]["evidence_ref"]
            if candidate_id == "candidate-b":
                expression_ref = "ev-foreign"
            if candidate_id == "thin":
                values = [
                    {
                        "dimension_key": dimension.key,
                        "value": None,
                        "status": "NA",
                        "confidence": "low",
                        "evidence_refs": [],
                    }
                    for dimension in DIMENSIONS
                ]
            else:
                values = [
                    {
                        "dimension_key": "stance",
                        "value": "谨慎",
                        "status": "evidenced",
                        "confidence": "medium",
                        "evidence_refs": [expression_ref],
                    },
                    {
                        "dimension_key": "usage_context",
                        "value": None,
                        "status": "NA",
                        "confidence": "low",
                        "evidence_refs": [],
                    },
                ]
            profiles.append(
                {
                    "candidate_id": candidate_id,
                    "relevant": True,
                    "validity": "usable",
                    "reason_code": "authentic_expression",
                    "evidence_depth": "thin",
                    "cohort_eligibility": "unknown",
                    "dimension_values": values,
                }
            )
        return SimpleNamespace(data={"profiles": profiles})


class CandidateProfileTests(unittest.TestCase):
    def service(self, model=None):
        return CandidateProfileBatchService(
            model or IsolationModel(),
            study_run_id="run-candidate-profile",
            query_plan=QUERY_PLAN,
            max_candidates_per_batch=8,
            max_input_tokens=12000,
            max_output_tokens=2400,
            estimate_tokens=lambda item: (
                sum(len(text) for text in item.evidence_text_by_ref.values())
                + 100
            ),
        )

    def canonicalize(self, packet_value, raw, dimensions=FIELD_DIMENSIONS):
        canonicalizer = getattr(
            candidate_profiles,
            "canonicalize_candidate_profile",
            None,
        )
        if callable(canonicalizer):
            return canonicalizer(packet_value, tuple(dimensions), raw)
        legacy_raw = dict(raw)
        legacy_raw.pop("relevant", None)
        return self.service(StaticProfileModel(legacy_raw)).profile(
            (packet_value,),
            tuple(dimensions),
        )[packet_value.candidate_id]

    @staticmethod
    def values_by_key(profile):
        return {
            value.dimension_key: value
            for value in profile.dimension_values
        }

    def test_task7_exposes_the_pure_candidate_canonicalizer(self):
        self.assertTrue(
            callable(
                getattr(
                    candidate_profiles,
                    "canonicalize_candidate_profile",
                    None,
                )
            ),
            "Task 7 requires canonicalize_candidate_profile(packet, "
            "dimensions, model_value)",
        )

    def test_request_payload_contains_frozen_query_and_candidate_direction(self):
        model = IsolationModel()

        self.service(model).profile(
            (packet("candidate-context", "acct-context", "ev-context", "我喜欢木质桌面"),),
            DIMENSIONS,
        )

        payload = json.loads(model.requests[0].messages[-1]["content"])
        candidate = payload["candidates"][0]
        self.assertEqual(candidate["research_question"], RESEARCH_QUESTION)
        self.assertEqual(
            candidate["direction"],
            {
                "direction_id": "direction-style",
                "keyword": "咖啡店 装修 风格",
                "intent_internal": "寻找顾客对咖啡店装修风格的真实偏好",
                "expected_signal_internal": "颜色、材质或布局的本人观点",
                "initial_priority": 1,
            },
        )

    def test_candidate_direction_outside_frozen_plan_fails_before_model_call(self):
        model = IsolationModel()
        candidate = replace(
            packet(
                "candidate-unknown-direction",
                "acct-unknown-direction",
                "ev-unknown-direction",
                "我喜欢木质桌面",
            ),
            direction_id="direction-outside-frozen-plan",
        )

        with self.assertRaisesRegex(
            ValueError,
            "candidate direction is outside the frozen QueryPlan",
        ):
            self.service(model).profile((candidate,), DIMENSIONS)

        self.assertEqual(model.requests, [])

    def test_na_with_value_or_refs_is_cleared_without_rejecting_candidate(self):
        candidate = packet(
            "candidate-na",
            "acct-na",
            "ev-na",
            "我实际购买后觉得颗粒偏硬",
        )
        raw = model_profile(candidate.candidate_id)
        raw["dimension_values"][0] = dimension_value(
            "stance",
            value="模型不应保留的值",
            status="NA",
            evidence_refs=("ev-na",),
        )

        result = self.canonicalize(candidate, raw)

        self.assertIsInstance(result, CandidateProfile)
        self.assertEqual(result.validity, "usable")
        value = self.values_by_key(result)["stance"]
        self.assertEqual(
            (value.status, value.value, value.evidence_refs),
            ("NA", None, ()),
        )

    def test_single_and_multi_type_errors_degrade_only_the_bad_field(self):
        cases = (
            (
                "single_label_received_array",
                "stance",
                ["谨慎", "积极"],
            ),
            (
                "multi_label_received_string",
                "usage_modes",
                "日常使用",
            ),
        )
        for name, dimension_key, bad_value in cases:
            with self.subTest(name=name):
                candidate = packet(
                    f"candidate-{name}",
                    f"acct-{name}",
                    f"ev-{name}",
                    "我实际用过两周，体验一般",
                )
                raw = model_profile(candidate.candidate_id)
                index = next(
                    index
                    for index, dimension in enumerate(FIELD_DIMENSIONS)
                    if dimension.key == dimension_key
                )
                raw["dimension_values"][index] = dimension_value(
                    dimension_key,
                    value=bad_value,
                    status="evidenced",
                    confidence="medium",
                    evidence_refs=(f"ev-{name}",),
                )

                result = self.canonicalize(candidate, raw)

                self.assertIsInstance(result, CandidateProfile)
                self.assertEqual(result.validity, "usable")
                value = self.values_by_key(result)[dimension_key]
                self.assertEqual(
                    (value.status, value.value, value.evidence_refs),
                    ("NA", None, ()),
                )

    def test_missing_dimension_is_inserted_as_na_without_rejecting_candidate(self):
        candidate = packet(
            "candidate-missing",
            "acct-missing",
            "ev-missing",
            "我买过三次，最近一次包装漏气",
        )
        raw = model_profile(candidate.candidate_id)
        raw["dimension_values"] = [
            value
            for value in raw["dimension_values"]
            if value["dimension_key"] != "usage_modes"
        ]

        result = self.canonicalize(candidate, raw)

        self.assertIsInstance(result, CandidateProfile)
        self.assertEqual(result.validity, "usable")
        self.assertEqual(
            (
                self.values_by_key(result)["usage_modes"].status,
                self.values_by_key(result)["usage_modes"].value,
            ),
            ("NA", None),
        )

    def test_duplicate_dimension_degrades_that_dimension_and_keeps_others(self):
        candidate = packet(
            "candidate-duplicate",
            "acct-duplicate",
            "ev-duplicate",
            "我通常在通勤时使用，续航够一天",
        )
        raw = model_profile(candidate.candidate_id)
        raw["dimension_values"] = [
            dimension_value(
                "stance",
                value="谨慎",
                status="evidenced",
                confidence="medium",
                evidence_refs=("ev-duplicate",),
            ),
            dimension_value(
                "stance",
                value="积极",
                status="evidenced",
                confidence="medium",
                evidence_refs=("ev-duplicate",),
            ),
            dimension_value("usage_modes"),
            dimension_value(
                "notes",
                value="续航够一天",
                status="evidenced",
                confidence="high",
                evidence_refs=("ev-duplicate",),
            ),
        ]

        result = self.canonicalize(candidate, raw)

        self.assertIsInstance(result, CandidateProfile)
        self.assertEqual(result.validity, "usable")
        values = self.values_by_key(result)
        self.assertEqual(
            (values["stance"].status, values["stance"].value),
            ("NA", None),
        )
        self.assertEqual(
            (values["notes"].status, values["notes"].value),
            ("evidenced", "续航够一天"),
        )

    def test_top_level_hints_are_recomputed_from_local_evidence(self):
        candidate = packet(
            "candidate-local",
            "acct-local",
            "ev-local",
            "我连续用了一个月，清洁更省时间",
        )
        raw = model_profile(candidate.candidate_id)
        raw.update(
            {
                "validity": "invalid",
                "reason_code": "model_claimed_rejection",
                "evidence_depth": "rich",
                "cohort_eligibility": "contradicted",
            }
        )

        result = self.canonicalize(candidate, raw)

        self.assertIsInstance(result, CandidateProfile)
        self.assertEqual(
            (
                result.validity,
                result.reason_code,
                result.evidence_depth,
                result.cohort_eligibility,
            ),
            ("usable", "quality_passed", "thin", "unknown"),
        )

    def test_evidence_depth_counts_unique_candidate_owned_expressions(self):
        for count, expected_depth in ((2, "moderate"), (3, "rich")):
            with self.subTest(count=count):
                own_refs = tuple(f"ev-own-{index}" for index in range(count))
                evidence = {
                    "ev-post": "同帖上下文",
                    **{
                        ref: f"第 {index + 1} 条本人真实表达"
                        for index, ref in enumerate(own_refs)
                    },
                }
                candidate = CandidateEvidencePacket(
                    f"candidate-depth-{count}",
                    f"acct-depth-{count}",
                    f"用户-{count}",
                    "ev-post",
                    evidence,
                    {ref: ("ev-post",) for ref in own_refs},
                    frozenset(evidence),
                    DIRECTION.direction_id,
                )
                raw = model_profile(candidate.candidate_id)
                raw["evidence_depth"] = "thin"

                result = self.canonicalize(candidate, raw)

                self.assertIsInstance(result, CandidateProfile)
                self.assertEqual(result.evidence_depth, expected_depth)

    def test_identity_mismatch_is_an_item_level_candidate_failure(self):
        candidate = packet(
            "candidate-expected",
            "acct-expected",
            "ev-expected",
            "我实际试过这个功能",
        )
        raw = model_profile("candidate-other")

        result = self.canonicalize(candidate, raw)

        self.assertIsInstance(result, CandidateProfileFailure)

    def test_official_empty_spam_and_irrelevant_candidates_are_invalid(self):
        cases = (
            (
                "official",
                CandidateEvidencePacket(
                    "candidate-official",
                    "acct-official",
                    "品牌官方旗舰店",
                    "ev-post",
                    {
                        "ev-post": "产品发布说明",
                        "ev-official": "欢迎关注官方新品",
                    },
                    {"ev-official": ("ev-post",)},
                    frozenset({"ev-post", "ev-official"}),
                    DIRECTION.direction_id,
                ),
                {},
            ),
            (
                "visually_empty",
                packet(
                    "candidate-empty",
                    "acct-empty",
                    "ev-empty",
                    "\u200b",
                ),
                {},
            ),
            (
                "spam",
                packet(
                    "candidate-spam",
                    "acct-spam",
                    "ev-spam",
                    "顶顶顶顶顶顶顶顶",
                ),
                {},
            ),
            (
                "irrelevant",
                packet(
                    "candidate-irrelevant",
                    "acct-irrelevant",
                    "ev-irrelevant",
                    "我更喜欢蓝色外套",
                ),
                {"relevant": False},
            ),
        )
        for name, candidate, wire_override in cases:
            with self.subTest(name=name):
                raw = model_profile(candidate.candidate_id)
                raw.update(wire_override)

                result = self.canonicalize(candidate, raw)

                self.assertIsInstance(result, CandidateProfile)
                self.assertEqual(result.validity, "invalid")
                if name == "irrelevant":
                    self.assertEqual(result.reason_code, "not_relevant")

    def test_author_owns_post_but_commenter_owns_only_the_comment(self):
        author = CandidateEvidencePacket(
            "candidate-author",
            "acct-author",
            "作者",
            "ev-post",
            {"ev-post": "我用了三个月，电池仍能撑一天"},
            {"ev-post": ()},
            frozenset({"ev-post"}),
            DIRECTION.direction_id,
        )
        author_raw = model_profile(author.candidate_id)
        author_raw["dimension_values"][0] = dimension_value(
            "stance",
            value="续航满意",
            status="evidenced",
            confidence="high",
            evidence_refs=("ev-post",),
        )

        author_result = self.canonicalize(author, author_raw)

        self.assertIsInstance(author_result, CandidateProfile)
        self.assertEqual(
            self.values_by_key(author_result)["stance"].status,
            "evidenced",
        )

        commenter = CandidateEvidencePacket(
            "candidate-commenter",
            "acct-commenter",
            "评论者",
            "ev-post",
            {
                "ev-post": "作者说电池能撑一天",
                "ev-comment": "我自己的机器半天就没电",
            },
            {"ev-comment": ("ev-post",)},
            frozenset({"ev-post", "ev-comment"}),
            DIRECTION.direction_id,
        )
        context_only = model_profile(commenter.candidate_id)
        context_only["dimension_values"][0] = dimension_value(
            "stance",
            value="续航满意",
            status="evidenced",
            confidence="high",
            evidence_refs=("ev-post",),
        )

        commenter_result = self.canonicalize(commenter, context_only)

        self.assertIsInstance(commenter_result, CandidateProfile)
        self.assertEqual(commenter_result.validity, "usable")
        self.assertEqual(
            (
                self.values_by_key(commenter_result)["stance"].status,
                self.values_by_key(commenter_result)["stance"].value,
            ),
            ("NA", None),
        )

        own_comment = model_profile(commenter.candidate_id)
        own_comment["dimension_values"][0] = dimension_value(
            "stance",
            value="续航不满意",
            status="evidenced",
            confidence="high",
            evidence_refs=("ev-comment",),
        )

        own_comment_result = self.canonicalize(commenter, own_comment)

        self.assertIsInstance(own_comment_result, CandidateProfile)
        self.assertEqual(
            (
                self.values_by_key(own_comment_result)["stance"].status,
                self.values_by_key(own_comment_result)["stance"].value,
                self.values_by_key(own_comment_result)[
                    "stance"
                ].evidence_refs,
            ),
            ("evidenced", "续航不满意", ("ev-comment",)),
        )

    def test_valid_candidate_is_emitted_before_an_unmatched_peer_retry_crashes(self):
        candidate_a = packet(
            "candidate-a",
            "acct-a",
            "ev-a",
            "我买过并实际使用了一周",
        )
        candidate_b = packet(
            "candidate-b",
            "acct-b",
            "ev-b",
            "我也实际使用过",
        )

        class PartialThenCrashModel:
            study_run_id = "run-candidate-profile"
            stage = "collecting"

            def __init__(self):
                self.calls = 0

            def generate_json(self, _request):
                self.calls += 1
                if self.calls == 1:
                    return SimpleNamespace(
                        data={
                            "profiles": [
                                model_profile(candidate_a.candidate_id)
                            ]
                        }
                    )
                raise RuntimeError("simulated retry crash")

        model = PartialThenCrashModel()
        batches = self.service(model).profile_batches(
            (candidate_a, candidate_b),
            FIELD_DIMENSIONS,
        )

        try:
            first_terminal = next(batches)
        except RuntimeError as exc:
            self.fail(
                "candidate-a was not emitted before retrying candidate-b: "
                f"{exc}"
            )

        self.assertEqual(tuple(first_terminal), (candidate_a.candidate_id,))
        self.assertIsInstance(
            first_terminal[candidate_a.candidate_id],
            CandidateProfile,
        )
        with self.assertRaisesRegex(RuntimeError, "simulated retry crash"):
            next(batches)

    def test_evidence_packet_preserves_author_comment_and_reply_context(self):
        author = CandidateEvidencePacket(
            "author",
            "acct-author",
            "作者",
            "ev-post",
            {"ev-post": "图文原文"},
            {"ev-post": ()},
            frozenset({"ev-post"}),
            DIRECTION.direction_id,
        )
        commenter = CandidateEvidencePacket(
            "commenter",
            "acct-commenter",
            "评论者",
            "ev-post",
            {"ev-post": "图文原文", "ev-comment": "同问"},
            {"ev-comment": ("ev-post",)},
            frozenset({"ev-post", "ev-comment"}),
            DIRECTION.direction_id,
        )
        replier = CandidateEvidencePacket(
            "replier",
            "acct-replier",
            "回复者",
            "ev-post",
            {
                "ev-post": "图文原文",
                "ev-comment": "在哪里买",
                "ev-reply": "蹲",
            },
            {"ev-reply": ("ev-comment", "ev-post")},
            frozenset({"ev-post", "ev-comment", "ev-reply"}),
            DIRECTION.direction_id,
        )

        self.assertEqual(author.expression_context_refs["ev-post"], ())
        self.assertEqual(
            commenter.expression_context_refs["ev-comment"],
            ("ev-post",),
        )
        self.assertEqual(
            replier.expression_context_refs["ev-reply"],
            ("ev-comment", "ev-post"),
        )

    def test_pack_batches_respects_token_budget_and_eight_candidate_cap(self):
        packets = [
            SimpleNamespace(estimated_tokens=1000, identity=index)
            for index in range(17)
        ]

        batches = pack_candidate_batches(
            packets,
            max_candidates=8,
            max_input_tokens=12000,
            estimate_tokens=lambda item: item.estimated_tokens,
        )

        self.assertEqual([len(batch) for batch in batches], [8, 8, 1])
        self.assertTrue(
            all(
                sum(item.estimated_tokens for item in batch) <= 12000
                for batch in batches
            )
        )

    def test_oversized_packet_is_emitted_as_one_candidate_batch(self):
        oversized = SimpleNamespace(estimated_tokens=15000)

        batches = pack_candidate_batches(
            [oversized],
            max_candidates=8,
            max_input_tokens=12000,
            estimate_tokens=lambda item: item.estimated_tokens,
        )

        self.assertEqual(len(batches), 1)
        self.assertEqual(len(batches[0]), 1)

    def test_foreign_evidence_degrades_only_that_dimension_to_na(self):
        model = IsolationModel()
        service = self.service(model)
        packet_a = packet("candidate-a", "acct-a", "ev-a", "我会谨慎选择")
        packet_b = packet("candidate-b", "acct-b", "ev-b", "我也在关注")

        results = service.profile((packet_a, packet_b), DIMENSIONS)

        self.assertEqual(results["candidate-a"].validity, "usable")
        self.assertIsInstance(results["candidate-b"], CandidateProfile)
        value = self.values_by_key(results["candidate-b"])["stance"]
        self.assertEqual(
            (value.status, value.value, value.evidence_refs),
            ("NA", None, ()),
        )
        self.assertEqual(model.batch_sizes, [2])

    def test_context_only_dimension_degrades_to_na(self):
        class ContextOnlyModel(IsolationModel):
            def generate_json(self, request):
                generated = super().generate_json(request)
                generated.data["profiles"][0]["dimension_values"][0][
                    "evidence_refs"
                ] = ["ev-post"]
                return generated

        result = self.service(ContextOnlyModel()).profile(
            (packet("candidate-a", "acct-a", "ev-a", "我会谨慎选择"),),
            DIMENSIONS,
        )["candidate-a"]

        self.assertIsInstance(result, CandidateProfile)
        value = self.values_by_key(result)["stance"]
        self.assertEqual(
            (value.status, value.value, value.evidence_refs),
            ("NA", None, ()),
        )

    def test_mixed_candidate_and_context_refs_degrade_to_na(self):
        class MixedEvidenceModel(IsolationModel):
            def generate_json(self, request):
                generated = super().generate_json(request)
                generated.data["profiles"][0]["dimension_values"][0][
                    "evidence_refs"
                ] = ["ev-a", "ev-post"]
                return generated

        result = self.service(MixedEvidenceModel()).profile(
            (packet("candidate-a", "acct-a", "ev-a", "我喜欢木质桌面"),),
            DIMENSIONS,
        )["candidate-a"]

        self.assertIsInstance(result, CandidateProfile)
        value = self.values_by_key(result)["stance"]
        self.assertEqual(
            (value.status, value.evidence_refs),
            ("NA", ()),
        )

    def test_missing_or_invalid_relevant_is_an_item_failure(self):
        candidate = packet(
            "candidate-relevant",
            "acct-relevant",
            "ev-relevant",
            "我喜欢暖色照明",
        )
        for label, relevant in (("missing", None), ("invalid", "yes")):
            with self.subTest(label=label):
                raw = model_profile(candidate.candidate_id)
                if relevant is None:
                    raw.pop("relevant")
                else:
                    raw["relevant"] = relevant

                result = self.canonicalize(candidate, raw)

                self.assertIsInstance(result, CandidateProfileFailure)
                self.assertEqual(result.error_code, "invalid_response")

    def test_invalid_dimension_output_degrades_to_na(self):
        candidate = packet(
            "candidate-invalid-field",
            "acct-invalid-field",
            "ev-invalid-field",
            "我更喜欢能移动的桌椅",
        )
        raw = model_profile(candidate.candidate_id)
        raw["dimension_values"][0] = dimension_value(
            "stance",
            value=["wrong-type"],
            status="evidenced",
            confidence="medium",
            evidence_refs=("ev-invalid-field",),
        )

        result = self.canonicalize(candidate, raw)

        self.assertIsInstance(result, CandidateProfile)
        value = self.values_by_key(result)["stance"]
        self.assertEqual(
            (value.status, value.value, value.evidence_refs),
            ("NA", None, ()),
        )

    def test_explicit_status_with_own_evidence_normalizes_to_evidenced(self):
        candidate = packet(
            "candidate-explicit",
            "acct-explicit",
            "ev-explicit",
            "我喜欢暖色灯光和木质桌面",
        )
        raw = model_profile(candidate.candidate_id)
        raw["dimension_values"][0] = dimension_value(
            "stance",
            value="偏好暖色灯光和木质桌面",
            status="explicit",
            confidence="high",
            evidence_refs=("ev-explicit",),
        )

        result = self.canonicalize(candidate, raw)

        self.assertIsInstance(result, CandidateProfile)
        value = self.values_by_key(result)["stance"]
        self.assertEqual(
            (value.status, value.value, value.confidence, value.evidence_refs),
            (
                "evidenced",
                "偏好暖色灯光和木质桌面",
                "high",
                ("ev-explicit",),
            ),
        )

    def test_numeric_confidence_with_own_evidence_is_normalized(self):
        candidate = packet(
            "candidate-numeric-confidence",
            "acct-numeric-confidence",
            "ev-numeric-confidence",
            "I prefer warm lighting and wooden tables",
        )
        raw = model_profile(candidate.candidate_id)
        raw["dimension_values"][0] = dimension_value(
            "stance",
            value="prefers warm lighting and wooden tables",
            status="evidenced",
            confidence=0.7,
            evidence_refs=("ev-numeric-confidence",),
        )

        result = self.canonicalize(candidate, raw)

        self.assertIsInstance(result, CandidateProfile)
        value = self.values_by_key(result)["stance"]
        self.assertEqual(
            (value.status, value.value, value.confidence, value.evidence_refs),
            (
                "evidenced",
                "prefers warm lighting and wooden tables",
                "medium",
                ("ev-numeric-confidence",),
            ),
        )

    def test_explicit_status_with_foreign_evidence_degrades_to_na(self):
        candidate = packet(
            "candidate-explicit-foreign",
            "acct-explicit-foreign",
            "ev-explicit-own",
            "我喜欢暖色灯光和木质桌面",
        )
        raw = model_profile(candidate.candidate_id)
        raw["dimension_values"][0] = dimension_value(
            "stance",
            value="偏好暖色灯光和木质桌面",
            status="explicit",
            confidence="high",
            evidence_refs=("ev-foreign",),
        )

        result = self.canonicalize(candidate, raw)

        self.assertIsInstance(result, CandidateProfile)
        value = self.values_by_key(result)["stance"]
        self.assertEqual(
            (value.status, value.value, value.evidence_refs),
            ("NA", None, ()),
        )

    def test_inferred_status_never_becomes_an_evidenced_dimension(self):
        candidate = packet(
            "candidate-inferred",
            "acct-inferred",
            "ev-inferred",
            "我喜欢暖色灯光",
        )
        raw = model_profile(candidate.candidate_id)
        raw["dimension_values"][0] = dimension_value(
            "stance",
            value="可能偏好复古风",
            status="inferred",
            confidence="high",
            evidence_refs=("ev-inferred",),
        )

        result = self.canonicalize(candidate, raw)

        self.assertIsInstance(result, CandidateProfile)
        value = self.values_by_key(result)["stance"]
        self.assertEqual(
            (value.status, value.value, value.evidence_refs),
            ("NA", None, ()),
        )

    def test_unknown_peer_does_not_delay_a_valid_candidate(self):
        candidate_a = packet(
            "candidate-a", "acct-a", "ev-a", "我喜欢木质桌面"
        )
        candidate_b = packet(
            "candidate-b", "acct-b", "ev-b", "我喜欢通透布局"
        )

        class UnknownPeerModel(IsolationModel):
            def generate_json(self, request):
                self.requests.append(request)
                payload = json.loads(request.messages[-1]["content"])
                self.batch_sizes.append(len(payload["candidates"]))
                requested = [item["candidate_id"] for item in payload["candidates"]]
                if len(requested) == 2:
                    return SimpleNamespace(
                        data={
                            "profiles": [
                                model_profile("candidate-a"),
                                model_profile("candidate-unknown"),
                            ]
                        }
                    )
                return SimpleNamespace(
                    data={"profiles": [model_profile(requested[0])]}
                )

        model = UnknownPeerModel()
        batches = self.service(model).profile_batches(
            (candidate_a, candidate_b), FIELD_DIMENSIONS
        )

        first = next(batches)

        self.assertEqual(tuple(first), ("candidate-a",))
        self.assertEqual(model.batch_sizes, [2])
        self.assertEqual(tuple(next(batches)), ("candidate-b",))
        self.assertEqual(model.batch_sizes, [2, 1])

    def test_duplicate_peer_is_retried_without_rolling_back_valid_peer(self):
        candidate_a = packet(
            "candidate-a", "acct-a", "ev-a", "我喜欢木质桌面"
        )
        candidate_b = packet(
            "candidate-b", "acct-b", "ev-b", "我喜欢通透布局"
        )

        class DuplicatePeerModel(IsolationModel):
            def generate_json(self, request):
                self.requests.append(request)
                payload = json.loads(request.messages[-1]["content"])
                self.batch_sizes.append(len(payload["candidates"]))
                requested = [item["candidate_id"] for item in payload["candidates"]]
                if len(requested) == 2:
                    duplicate = model_profile("candidate-b")
                    return SimpleNamespace(
                        data={
                            "profiles": [
                                model_profile("candidate-a"),
                                duplicate,
                                dict(duplicate),
                            ]
                        }
                    )
                return SimpleNamespace(
                    data={"profiles": [model_profile(requested[0])]}
                )

        model = DuplicatePeerModel()
        batches = self.service(model).profile_batches(
            (candidate_a, candidate_b), FIELD_DIMENSIONS
        )

        self.assertEqual(tuple(next(batches)), ("candidate-a",))
        self.assertEqual(model.batch_sizes, [2])
        self.assertEqual(tuple(next(batches)), ("candidate-b",))
        self.assertEqual(model.batch_sizes, [2, 1])

    def test_provider_failure_propagates_without_recursive_split(self):
        class FailingModel:
            study_run_id = "run-candidate-profile"
            stage = "collecting"

            def __init__(self):
                self.calls = 0

            def generate_json(self, _request):
                self.calls += 1
                raise ProviderError(
                    "authentication_failed",
                    False,
                    "authentication_failed",
                )

        model = FailingModel()
        packets = tuple(
            packet(
                f"candidate-{index}",
                f"acct-{index}",
                f"ev-{index}",
                "本人真实表达",
            )
            for index in range(8)
        )

        with self.assertRaisesRegex(
            ProviderError,
            "authentication_failed",
        ):
            self.service(model).profile(packets, DIMENSIONS)

        self.assertEqual(model.calls, 1)

    def test_invalid_model_response_isolated_to_candidate_failures(self):
        class InvalidResponseModel:
            study_run_id = "run-candidate-profile"
            stage = "collecting"

            def __init__(self):
                self.calls = 0

            def generate_json(self, _request):
                self.calls += 1
                raise ProviderError(
                    "invalid_response",
                    False,
                    "invalid_response",
                )

        model = InvalidResponseModel()
        packets = (
            packet("candidate-a", "acct-a", "ev-a", "本人真实表达"),
            packet("candidate-b", "acct-b", "ev-b", "另一条真实表达"),
        )

        results = self.service(model).profile(packets, DIMENSIONS)

        self.assertEqual(set(results), {"candidate-a", "candidate-b"})
        self.assertTrue(
            all(
                isinstance(result, CandidateProfileFailure)
                and result.error_code == "invalid_response"
                for result in results.values()
            )
        )
        self.assertEqual(model.calls, 3)

    def test_before_request_gate_runs_for_each_split_request(self):
        class InvalidPeerModel(IsolationModel):
            def generate_json(self, request):
                generated = super().generate_json(request)
                for profile in generated.data["profiles"]:
                    if profile["candidate_id"] == "candidate-b":
                        profile.pop("relevant")
                return generated

        model = InvalidPeerModel()
        gates = []

        self.service(model).profile(
            (
                packet("candidate-a", "acct-a", "ev-a", "我会谨慎选择"),
                packet("candidate-b", "acct-b", "ev-b", "我也在关注"),
            ),
            DIMENSIONS,
            before_request=lambda: gates.append("checked"),
        )

        self.assertEqual(gates, ["checked", "checked"])

    def test_na_dimension_has_no_evidence_and_usable_thin_signal_survives(self):
        thin = packet("thin", "acct-thin", "ev-thin", "同问")

        result = self.service().profile((thin,), DIMENSIONS)["thin"]

        self.assertEqual(result.validity, "usable")
        value = result.dimension_values[0]
        self.assertEqual(
            (value.status, value.value, value.evidence_refs),
            ("NA", None, ()),
        )

    def test_profile_request_never_asks_for_a_simulated_response(self):
        model = IsolationModel()
        service = self.service(model)

        service.profile(
            (packet("thin", "acct-thin", "ev-thin", "蹲"),),
            DIMENSIONS,
        )

        request = model.requests[0]
        self.assertEqual(request.operation, "candidate_profile_batch")
        encoded = repr(request.json_schema)
        self.assertNotIn("response_text", encoded)

    def test_profile_request_freezes_dimension_status_vocabulary(self):
        model = IsolationModel()

        self.service(model).profile(
            (packet("contract", "acct-contract", "ev-contract", "我喜欢通透布局"),),
            DIMENSIONS,
        )

        prompt = "\n".join(
            message["content"] for message in model.requests[0].messages
        )
        self.assertIn(
            'status must be exactly "evidenced" or "NA"',
            prompt,
        )
        self.assertIn(
            'Never return "explicit", "implicit", "inferred", "unsupported", '
            '"not_supported", or "not_mentioned" as a status',
            prompt,
        )
        dimension_schema = (
            model.requests[0]
            .json_schema["properties"]["profiles"]["items"]
            ["properties"]["dimension_values"]["items"]["properties"]
        )
        self.assertEqual(
            dict(dimension_schema["status"]),
            {"type": "string", "enum": ("evidenced", "NA")},
        )
        self.assertEqual(
            dict(dimension_schema["confidence"]),
            {"type": "string", "enum": ("low", "medium", "high")},
        )
        self.assertEqual(
            dimension_schema["evidence_refs"]["type"],
            "array",
        )
        self.assertEqual(
            dict(dimension_schema["evidence_refs"]["items"]),
            {"type": "string"},
        )
        self.assertIn(
            'confidence must be exactly "low", "medium", or "high"',
            prompt,
        )

    def test_candidate_contract_has_no_subjective_score_threshold(self):
        model = IsolationModel()

        self.service(model).profile(
            (
                packet(
                    "candidate-scoreless",
                    "acct-scoreless",
                    "ev-scoreless",
                    "我买过并实际使用了一周",
                ),
            ),
            DIMENSIONS,
        )

        request = model.requests[0]
        contract = repr(request.json_schema).casefold()
        prompt = "\n".join(
            message["content"] for message in request.messages
        ).casefold()
        self.assertNotIn("score", contract)
        self.assertNotIn("threshold", contract)
        self.assertNotIn("score threshold", prompt)


if __name__ == "__main__":
    unittest.main()
