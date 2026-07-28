import unittest

from research.model_client import ModelResult
from research.query_planner import QueryPlanner


QUERY = (
    "我们是一家国内宠物食品品牌，想开发针对「猫咪肠胃敏感」的功能性零食。"
    "希望从社交媒体趋势中寻找产品创新灵感：养猫人群的真实痛点、"
    "功能性零食的未满足需求，以及卖点定义和包装策略建议。"
)


class _RealShapeModelClient:
    study_run_id = "run-real-shape"
    stage = "collecting"

    def assert_frozen_plan(self, query, output_locale):
        if query != QUERY or output_locale != "zh-CN":
            raise AssertionError("unexpected frozen plan")

    def generate_json(self, _request):
        return ModelResult(
            data={
                "research_question": QUERY,
                "requested_sources": [
                    {"platform": "rednote", "is_evidence_source": True}
                ],
                "target_constraints": [
                    {
                        "field": "identity",
                        "operator": "contains",
                        "value": "养猫",
                    }
                ],
                "persona_dimension_schema": [
                    {
                        "key": "pain_point",
                        "label": "真实痛点",
                        "description": "与猫咪肠胃敏感直接相关的困扰",
                        "value_type": "multi_label",
                        "evidence_rule": "仅使用作者或评论者明确表达的信息",
                        "allow_na": True,
                    }
                ],
                "search_directions": [
                    {
                        "direction_id": "1",
                        "keyword": "猫咪肠胃敏感 零食",
                        "intent_internal": "寻找直接痛点",
                        "expected_signal_internal": "喂养困扰与产品反馈",
                        "initial_priority": 5,
                    },
                    {
                        "direction_id": "2",
                        "keyword": "猫咪软便 吃什么",
                        "intent_internal": "寻找解决行为",
                        "expected_signal_internal": "饮食调整与选择依据",
                        "initial_priority": 5,
                    },
                    {
                        "direction_id": "3",
                        "keyword": "猫咪益生菌 零食",
                        "intent_internal": "寻找功能成分认知",
                        "expected_signal_internal": "成分偏好与使用体验",
                        "initial_priority": 4,
                    },
                    {
                        "direction_id": "4",
                        "keyword": "猫零食 配料表",
                        "intent_internal": "寻找配料关注点",
                        "expected_signal_internal": "避雷成分与购买判断",
                        "initial_priority": 4,
                    },
                    {
                        "direction_id": "5",
                        "keyword": "猫咪挑食 零食推荐",
                        "intent_internal": "寻找适口性需求",
                        "expected_signal_internal": "挑食场景与产品取舍",
                        "initial_priority": 3,
                    },
                ],
            },
            input_tokens=673,
            output_tokens=1163,
            provider_call_id="provider-call-real-shape",
        )


class QueryPlannerProjectionRegressionTests(unittest.TestCase):
    def test_derives_internal_ids_and_ranks_from_provider_direction_order(self):
        plan = QueryPlanner(
            _RealShapeModelClient(),
            study_run_id="run-real-shape",
            max_directions=5,
            max_tokens=4096,
        ).plan(QUERY, "zh-CN")

        self.assertEqual(
            [direction.direction_id for direction in plan.search_directions],
            ["d01", "d02", "d03", "d04", "d05"],
        )
        self.assertEqual(
            [direction.initial_priority for direction in plan.search_directions],
            [1, 2, 3, 4, 5],
        )
        self.assertEqual(
            [direction.keyword for direction in plan.search_directions],
            [
                "猫咪肠胃敏感 零食",
                "猫咪软便 吃什么",
                "猫咪益生菌 零食",
                "猫零食 配料表",
                "猫咪挑食 零食推荐",
            ],
        )


if __name__ == "__main__":
    unittest.main()
