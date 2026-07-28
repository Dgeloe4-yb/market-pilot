# -*- coding: utf-8 -*-
"""Candidate Persona profile microbatch and evidence-isolation tests."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

from research.candidate_profiles import (
    CandidateEvidencePacket,
    CandidateProfileFailure,
    CandidateProfileBatchService,
    pack_candidate_batches,
)
from research.errors import ProviderError
from research.query_planner import PersonaDimension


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
    )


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
            max_candidates_per_batch=8,
            max_input_tokens=12000,
            max_output_tokens=2400,
            estimate_tokens=lambda item: (
                sum(len(text) for text in item.evidence_text_by_ref.values())
                + 100
            ),
        )

    def test_evidence_packet_preserves_author_comment_and_reply_context(self):
        author = CandidateEvidencePacket(
            "author",
            "acct-author",
            "作者",
            "ev-post",
            {"ev-post": "图文原文"},
            {"ev-post": ()},
            frozenset({"ev-post"}),
        )
        commenter = CandidateEvidencePacket(
            "commenter",
            "acct-commenter",
            "评论者",
            "ev-post",
            {"ev-post": "图文原文", "ev-comment": "同问"},
            {"ev-comment": ("ev-post",)},
            frozenset({"ev-post", "ev-comment"}),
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

    def test_foreign_evidence_invalidates_only_that_candidate(self):
        model = IsolationModel()
        service = self.service(model)
        packet_a = packet("candidate-a", "acct-a", "ev-a", "我会谨慎选择")
        packet_b = packet("candidate-b", "acct-b", "ev-b", "我也在关注")

        results = service.profile((packet_a, packet_b), DIMENSIONS)

        self.assertEqual(results["candidate-a"].validity, "usable")
        self.assertIsInstance(
            results["candidate-b"], CandidateProfileFailure
        )
        self.assertEqual(model.batch_sizes, [2, 1])

    def test_context_only_dimension_cannot_replace_candidate_expression(self):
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

        self.assertIsInstance(result, CandidateProfileFailure)
        self.assertEqual(result.error_code, "invalid_response")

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
        model = IsolationModel()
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


if __name__ == "__main__":
    unittest.main()
