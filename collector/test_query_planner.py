# -*- coding: utf-8 -*-
"""V2 Query Planner contract tests."""

from __future__ import annotations

import copy
import unittest
from types import SimpleNamespace

from research.query_planner import (
    DirectionExpansion,
    PlannerOutputInvalid,
    QueryPlanner,
    restore_query_plan,
)


QUESTION = (
    "我们是一家国内宠物食品品牌，想研究养猫人群对肠胃敏感功能性零食的"
    "真实痛点、未满足需求和购买判断。"
)


def valid_payload():
    return {
        "research_question": QUESTION,
        "requested_sources": [
            {"platform": "rednote", "is_evidence_source": True},
        ],
        "target_constraints": [
            {
                "field": "experience",
                "operator": "contains",
                "value": "养猫人群",
            },
        ],
        "persona_dimension_schema": [
            {
                "key": "stance",
                "label": "观点立场",
                "description": "本人对相关问题的核心态度",
                "value_type": "single_label",
                "evidence_rule": "只依据本人公开表达",
                "allow_na": True,
            },
            {
                "key": "decision_factors",
                "label": "判断因素",
                "description": "本人明确提到的选择或判断因素",
                "value_type": "multi_label",
                "evidence_rule": "只保留本人明确提到的因素",
                "allow_na": True,
            },
            {
                "key": "usage_context",
                "label": "使用情境",
                "description": "本人在什么情境下使用或讨论",
                "value_type": "short_text",
                "evidence_rule": "不根据账号资料推测",
                "allow_na": True,
            },
        ],
        "search_directions": [
            {
                "direction_id": "d01",
                "keyword": "猫咪 肠胃敏感",
                "intent_internal": "寻找养猫人的真实问题表达",
                "expected_signal_internal": "症状、困扰、应对方式",
                "initial_priority": 1,
            },
            {
                "direction_id": "d02",
                "keyword": "猫咪 功能零食",
                "intent_internal": "寻找功能性零食的购买讨论",
                "expected_signal_internal": "购买理由、质疑、未满足需求",
                "initial_priority": 2,
            },
        ],
    }


class RecordingModelClient:
    def __init__(self, payload, question=QUESTION):
        self.study_run_id = "run-v2-planner"
        self.stage = "collecting"
        self.payload = payload
        self.responses = list(payload) if isinstance(payload, list) else None
        self.question = question
        self.requests = []

    def assert_frozen_plan(self, query, output_locale):
        if (query, output_locale) != (self.question, "zh-CN"):
            raise AssertionError("planner changed the frozen plan")

    def generate_json(self, request):
        self.requests.append(request)
        payload = (
            self.responses.pop(0)
            if self.responses is not None
            else self.payload
        )
        return SimpleNamespace(data=copy.deepcopy(payload))


class QueryPlannerV2Tests(unittest.TestCase):
    def planner(self, payload=None, *, question=QUESTION):
        client = RecordingModelClient(payload or valid_payload(), question)
        return (
            QueryPlanner(
                client,
                study_run_id=client.study_run_id,
                max_directions=5,
                max_persona_dimensions=8,
                max_tokens=1800,
            ),
            client,
        )

    def test_research_topic_audience_is_not_projected_as_hard_constraint(self):
        question = (
            "\u6211\u4eec\u60f3\u4ece\u793e\u4ea4\u5a92\u4f53\u4e2d\u4e86\u89e3"
            "\u517b\u732b\u4eba\u7fa4\u7684\u771f\u5b9e\u75db\u70b9\u548c"
            "\u529f\u80fd\u6027\u96f6\u98df\u9700\u6c42\u3002"
        )
        payload = valid_payload()
        payload["research_question"] = question
        payload["target_constraints"] = [
            {
                "field": "experience",
                "operator": "contains",
                "value": "\u517b\u732b",
            },
        ]

        plan = self.planner(payload, question=question)[0].plan(
            question, "zh-CN"
        )

        self.assertEqual(plan.target_constraints, ())

    def test_planner_keeps_full_question_out_of_provider_keyword(self):
        planner, _client = self.planner()
        plan = planner.plan(QUESTION, "zh-CN")

        self.assertEqual(plan.research_question, QUESTION)
        self.assertTrue(plan.search_directions)
        for direction in plan.search_directions:
            self.assertNotEqual(direction.keyword, QUESTION)
            self.assertNotIn(QUESTION, direction.keyword)
            self.assertLessEqual(len(direction.keyword), 20)
            self.assertLessEqual(len(direction.keyword.split()), 4)

    def test_plan_uses_frozen_question_when_model_echo_changes_punctuation(self):
        payload = valid_payload()
        payload["research_question"] = QUESTION + "\u3002"
        planner, _client = self.planner(payload)

        plan = planner.plan(QUESTION, "zh-CN")

        self.assertEqual(plan.research_question, QUESTION)

    def test_planner_persists_generic_dynamic_dimensions(self):
        planner, _client = self.planner()
        plan = planner.plan(QUESTION, "zh-CN")

        self.assertLessEqual(len(plan.persona_dimension_schema), 8)
        self.assertTrue(
            all(item.allow_na is True for item in plan.persona_dimension_schema)
        )
        self.assertEqual(
            {item.value_type for item in plan.persona_dimension_schema},
            {"single_label", "multi_label", "short_text"},
        )

    def test_prompt_explains_keyword_and_persona_evidence_roles(self):
        planner, client = self.planner()
        planner.plan(QUESTION, "zh-CN")

        self.assertEqual(len(client.requests), 1)
        prompt = "\n".join(
            message["content"] for message in client.requests[0].messages
        )
        self.assertIn(QUESTION, prompt)
        self.assertIn("search_notes.keyword", prompt)
        self.assertIn("image-post text", prompt)
        self.assertIn("same post context", prompt)
        self.assertIn("maximum_search_directions=5", prompt)
        self.assertIn("maximum_persona_dimensions=8", prompt)

    def test_plan_contract_guides_stable_ascii_snake_case_dimension_keys(self):
        planner, client = self.planner()

        planner.plan(QUESTION, "zh-CN")

        request = client.requests[0]
        prompt = "\n".join(message["content"] for message in request.messages)
        key_schema = request.json_schema["properties"][
            "persona_dimension_schema"
        ]["items"]["properties"]["key"]
        self.assertIn("ASCII snake_case", prompt)
        self.assertIn("localized human-readable text belongs in label", prompt)
        self.assertEqual(key_schema["pattern"], r"^[a-z][a-z0-9_]{0,63}$")

    def test_plan_repairs_chinese_dimension_key_with_distinct_cycles(self):
        invalid = valid_payload()
        invalid["persona_dimension_schema"][0]["key"] = "装修风格偏好"
        planner, client = self.planner([invalid, valid_payload()])

        plan = planner.plan(QUESTION, "zh-CN")

        self.assertEqual(plan.persona_dimension_schema[0].key, "stance")
        self.assertEqual(
            [request.call_key for request in client.requests],
            [
                "query-planner:run-v2-planner:cycle:0:v3",
                "query-planner:run-v2-planner:cycle:1:v3",
            ],
        )
        self.assertNotIn(
            "previous_validation_codes=",
            client.requests[0].messages[1]["content"],
        )
        self.assertIn(
            'previous_validation_codes=["invalid_field_type"]',
            client.requests[1].messages[1]["content"],
        )

    def test_keyword_contract_rejects_polluted_search_text(self):
        cases = {
            "too_long": "猫咪肠胃敏感功能性零食真实痛点购买决策包装建议超长关键词",
            "sentence": "猫咪软便时应该买什么零食？",
            "frozen_marker": "冻结原题 猫咪零食",
        }
        for name, keyword in cases.items():
            with self.subTest(name=name):
                payload = valid_payload()
                payload["search_directions"][0]["keyword"] = keyword
                with self.assertRaises(PlannerOutputInvalid) as raised:
                    self.planner(payload)[0].plan(QUESTION, "zh-CN")
                self.assertEqual(len(raised.exception.validation_codes), 3)

    def test_plan_limits_and_dimension_contract_are_strict(self):
        cases = []

        duplicate = valid_payload()
        duplicate["search_directions"][1]["keyword"] = "  猫咪   肠胃敏感  "
        cases.append(duplicate)

        six_directions = valid_payload()
        six_directions["search_directions"] = [
            {
                "direction_id": f"d{index:02d}",
                "keyword": f"猫咪 信号{index}",
                "intent_internal": "测试方向",
                "expected_signal_internal": "真实表达",
                "initial_priority": index,
            }
            for index in range(1, 7)
        ]
        cases.append(six_directions)

        nine_dimensions = valid_payload()
        nine_dimensions["persona_dimension_schema"] = [
            {
                "key": f"dimension_{index}",
                "label": f"维度{index}",
                "description": "通用画像维度",
                "value_type": "short_text",
                "evidence_rule": "只依据本人表达",
                "allow_na": True,
            }
            for index in range(9)
        ]
        cases.append(nine_dimensions)

        allow_na_false = valid_payload()
        allow_na_false["persona_dimension_schema"][0]["allow_na"] = False
        cases.append(allow_na_false)

        unsafe_key = valid_payload()
        unsafe_key["persona_dimension_schema"][0]["key"] = "购买-偏好"
        cases.append(unsafe_key)

        unsupported_type = valid_payload()
        unsupported_type["persona_dimension_schema"][0]["value_type"] = "number"
        cases.append(unsupported_type)

        for index, payload in enumerate(cases):
            with self.subTest(index=index):
                with self.assertRaises(PlannerOutputInvalid) as raised:
                    self.planner(payload)[0].plan(QUESTION, "zh-CN")
                self.assertEqual(len(raised.exception.validation_codes), 3)

    def test_plan_three_invalid_dimension_keys_raise_safe_error(self):
        invalid = valid_payload()
        invalid["persona_dimension_schema"][0]["key"] = "装修风格偏好"
        planner, client = self.planner([invalid, invalid, invalid])

        with self.assertRaises(PlannerOutputInvalid) as raised:
            planner.plan(QUESTION, "zh-CN")

        self.assertEqual(raised.exception.next_retry_cycle, 3)
        self.assertEqual(
            raised.exception.validation_codes,
            ("invalid_field_type",) * 3,
        )
        self.assertEqual(len(client.requests), 3)

    def test_restore_requires_the_exact_canonical_v2_payload(self):
        planner, _client = self.planner()
        plan = planner.plan(QUESTION, "zh-CN")
        payload = {
            "research_question": plan.research_question,
            "requested_sources": [
                {
                    "platform": item.platform,
                    "is_evidence_source": item.is_evidence_source,
                }
                for item in plan.requested_sources
            ],
            "target_constraints": [
                {
                    "field": item.field,
                    "operator": item.operator,
                    "value": item.value,
                }
                for item in plan.target_constraints
            ],
            "persona_dimension_schema": [
                {
                    "key": item.key,
                    "label": item.label,
                    "description": item.description,
                    "value_type": item.value_type,
                    "evidence_rule": item.evidence_rule,
                    "allow_na": item.allow_na,
                }
                for item in plan.persona_dimension_schema
            ],
            "search_directions": [
                {
                    "direction_id": item.direction_id,
                    "keyword": item.keyword,
                    "intent_internal": item.intent_internal,
                    "expected_signal_internal": item.expected_signal_internal,
                    "initial_priority": item.initial_priority,
                }
                for item in plan.search_directions
            ],
        }

        restored = restore_query_plan(payload, QUESTION, 5, 8)
        self.assertEqual(restored, plan)

    def test_expand_requests_only_open_slots_and_keeps_query_out_of_keywords(self):
        planner, client = self.planner()
        plan = planner.plan(QUESTION, "zh-CN")
        client.payload = {
            "directions": [
                {
                    "keyword": "猫咪 软便",
                    "intent_internal": "寻找软便养护讨论",
                    "expected_signal_internal": "症状和零食选择理由",
                    "initial_priority": 3,
                },
                {
                    "keyword": "猫咪 零食适口",
                    "intent_internal": "寻找适口性讨论",
                    "expected_signal_internal": "拒食和复购信号",
                    "initial_priority": 4,
                },
            ],
            "no_new_direction": False,
        }

        expanded = planner.expand(
            plan,
            "zh-CN",
            {
                "directions": [
                    {
                        "direction_id": "d01",
                        "usable_unique": 2,
                        "provider_calls": 8,
                        "exhaustion_reason": "low_yield",
                    }
                ],
                "provisional_count": 7,
                "remaining_to_target": 193,
            },
            expansion_round=2,
            slot_count=2,
        )

        self.assertIsInstance(expanded, DirectionExpansion)
        self.assertFalse(expanded.no_new_direction)
        self.assertEqual(len(expanded.directions), 2)
        self.assertEqual(
            [item.direction_id for item in expanded.directions],
            ["d03", "d04"],
        )
        self.assertTrue(
            all(QUESTION not in item.keyword for item in expanded.directions)
        )
        request = client.requests[-1]
        self.assertEqual(request.operation, "query_plan_expand")
        prompt = "\n".join(item["content"] for item in request.messages)
        self.assertIn("open_slots=2", prompt)
        self.assertIn(QUESTION, prompt)
        self.assertIn("persona_dimension_schema", prompt)
        self.assertIn("historical_keywords", prompt)
        self.assertIn("remaining_to_target", prompt)

    def test_expand_accepts_explicit_no_new_direction(self):
        planner, client = self.planner()
        plan = planner.plan(QUESTION, "zh-CN")
        client.payload = {"directions": [], "no_new_direction": True}

        expanded = planner.expand(
            plan,
            "zh-CN",
            {"directions": [], "provisional_count": 9, "remaining_to_target": 191},
            expansion_round=2,
            slot_count=2,
        )

        self.assertEqual(expanded, DirectionExpansion((), True))

    def test_expand_accepts_unbounded_history_but_limits_batch_to_open_slots(self):
        planner, client = self.planner()
        plan = planner.plan(QUESTION, "zh-CN")
        client.payload = {
            "directions": [
                {
                    "keyword": "猫咪 软便",
                    "intent_internal": "寻找新的症状表达",
                    "expected_signal_internal": "作者或评论者的直接经历",
                    "initial_priority": 1,
                },
                {
                    "keyword": "猫咪 零食适口",
                    "intent_internal": "寻找新的选择信号",
                    "expected_signal_internal": "作者或评论者的购买判断",
                    "initial_priority": 2,
                },
            ],
            "no_new_direction": False,
        }
        history = tuple(
            {
                "direction_id": f"history-{index}",
                "keyword": f"历史词{index}",
                "priority": index,
                "status": "exhausted",
            }
            for index in range(1, 9)
        )

        expansion = planner.expand(
            plan,
            "zh-CN",
            {"directions": [], "remaining_to_target": 189},
            expansion_round=4,
            slot_count=2,
            direction_history=history,
        )

        self.assertEqual(len(expansion.directions), 2)
        self.assertEqual(
            [item.direction_id for item in expansion.directions],
            ["d09", "d10"],
        )
        prompt = client.requests[-1].messages[1]["content"]
        self.assertIn('"历史词8"', prompt)

    def test_expand_rejects_duplicate_historical_keyword_after_repairs(self):
        planner, client = self.planner()
        plan = planner.plan(QUESTION, "zh-CN")
        client.payload = {
            "directions": [
                {
                    "keyword": "  猫咪   肠胃敏感  ",
                    "intent_internal": "重复历史方向",
                    "expected_signal_internal": "不应接受",
                    "initial_priority": 3,
                }
            ],
            "no_new_direction": False,
        }

        with self.assertRaises(PlannerOutputInvalid) as raised:
            planner.expand(
                plan,
                "zh-CN",
                {
                    "directions": [],
                    "provisional_count": 1,
                    "remaining_to_target": 199,
                },
                expansion_round=2,
                slot_count=1,
            )

        self.assertEqual(raised.exception.next_retry_cycle, 3)
        self.assertEqual(
            raised.exception.validation_codes,
            ("historical_keyword_duplicate",) * 3,
        )
        self.assertEqual(
            len(
                [
                    request
                    for request in client.requests
                    if request.operation == "query_plan_expand"
                ]
            ),
            3,
        )

    def test_expand_repairs_two_invalid_outputs_with_distinct_cycles(self):
        payloads = [
            {"directions": "bad", "no_new_direction": False},
            {"directions": [], "no_new_direction": False},
            {
                "directions": [
                    {
                        "keyword": "猫咪 软便护理",
                        "intent_internal": "寻找新的护理经验",
                        "expected_signal_internal": "真实症状和处理选择",
                        "initial_priority": 1,
                    }
                ],
                "no_new_direction": False,
            },
        ]
        planner, client = self.planner(payloads)
        existing_plan = self.planner()[0].plan(QUESTION, "zh-CN")

        result = planner.expand(
            existing_plan,
            "zh-CN",
            {"remaining_to_target": 10},
            2,
            slot_count=1,
            retry_cycle=4,
        )

        self.assertEqual(result.directions[0].keyword, "猫咪 软便护理")
        self.assertEqual(
            [request.call_key for request in client.requests],
            [
                "query-planner:run-v2-planner:expand:2:cycle:4:v3",
                "query-planner:run-v2-planner:expand:2:cycle:5:v3",
                "query-planner:run-v2-planner:expand:2:cycle:6:v3",
            ],
        )
        self.assertNotIn(
            "previous_validation_codes=",
            client.requests[0].messages[1]["content"],
        )
        self.assertIn(
            'previous_validation_codes=["invalid_field_type",'
            '"no_new_conflict"]',
            client.requests[2].messages[1]["content"],
        )

    def test_expand_three_invalid_outputs_raise_safe_recoverable_error(self):
        planner, client = self.planner(
            [
                "truncated",
                {"directions": []},
                {"directions": [], "no_new_direction": False},
            ]
        )
        existing_plan = self.planner()[0].plan(QUESTION, "zh-CN")

        with self.assertRaises(PlannerOutputInvalid) as raised:
            planner.expand(
                existing_plan,
                "zh-CN",
                {"remaining_to_target": 10},
                1,
                slot_count=1,
                retry_cycle=0,
            )

        self.assertEqual(raised.exception.next_retry_cycle, 3)
        self.assertEqual(
            raised.exception.validation_codes,
            (
                "response_not_object",
                "missing_required_field",
                "no_new_conflict",
            ),
        )
        self.assertEqual(len(client.requests), 3)


if __name__ == "__main__":
    unittest.main()
