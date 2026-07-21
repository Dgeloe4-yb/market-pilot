import inspect
import unittest

import aggregate
import answer
import induce
import persona_titles


AGENT = {
    "nickname": "测试用户",
    "ip": "上海",
    "account": "评论者",
    "occupation": "普通用户",
    "decision_stage": "观望",
    "focus_points": ["智驾FSD"],
    "grounding": "我更关心真实道路中的表现。",
    "stance_signals": {},
}

TALLY = {"正面": 1, "负面": 0, "中性": 1, "无相关经验": 0}
DIMS = {"关注点": [("智驾", 2)], "决策阶段": [("观望", 2)]}
ANSWERS = [
    {"态度": "中性", "表态": "我会继续观察真实道路表现。", "证据": "关注辅助驾驶的可靠性。"}
]


class ResearchPromptLocaleTests(unittest.TestCase):
    def test_chinese_answer_prompt_requires_chinese_values(self):
        self.assertIn("output_locale", inspect.signature(answer.build_messages).parameters)
        messages = answer.build_messages(AGENT, "用户如何评价 FSD？", output_locale="zh-CN")
        prompt = "\n".join(item["content"] for item in messages)

        self.assertIn("自然中文", prompt)
        self.assertNotIn("Never output Chinese characters", prompt)

    def test_english_answer_prompt_keeps_no_chinese_output_rule(self):
        self.assertIn("output_locale", inspect.signature(answer.build_messages).parameters)
        messages = answer.build_messages(AGENT, "How do users view FSD?", output_locale="en")
        self.assertIn("Never output Chinese characters", messages[0]["content"])

    def test_chinese_dimension_prompt_requires_chinese_labels(self):
        self.assertIn("output_locale", inspect.signature(induce.build_messages).parameters)
        messages = induce.build_messages("用户如何评价 FSD？", ANSWERS, output_locale="zh-CN")
        self.assertIn("中文子主题", messages[0]["content"])

    def test_chinese_report_prompt_keeps_schema_and_requires_chinese_values(self):
        self.assertIn("output_locale", inspect.signature(aggregate.build_report_prompt).parameters)
        messages = aggregate.build_report_prompt(
            "用户如何评价 FSD？", TALLY, DIMS, ANSWERS, output_locale="zh-CN"
        )

        self.assertIn('"执行摘要"', messages[0]["content"])
        self.assertIn("所有值使用中文", messages[0]["content"])

    def test_chinese_generated_report_values_are_not_replaced_by_english_guardrail(self):
        self.assertIn("output_locale", inspect.signature(aggregate.generate_report).parameters)
        raw = (
            '{"执行摘要":"用户对智驾保持谨慎关注。","关键发现":["更重视真实道路表现。"],'
            '"维度深挖":[],"分群解读":[],"共识与争议":{"共识":"需要可靠证据。","争议":"是否值得付费。"},'
            '"机会与风险":{"机会":[],"风险":[]},"建议":["展示真实道路证据。"],"局限":"样本有限。"}'
        )
        result = aggregate.generate_report(
            "问题", ANSWERS, DIMS, {"coverage": "full", "n_relevant": 2, "n_total": 2},
            call_fn=lambda _messages: raw, output_locale="zh-CN"
        )

        self.assertEqual(result["report"]["执行摘要"], "用户对智驾保持谨慎关注。")

    def test_chinese_persona_title_uses_chinese_role(self):
        self.assertIn("locale", inspect.signature(persona_titles.rule_title).parameters)
        title = persona_titles.rule_title(
            {"title_raw": "关注智驾可靠性", "tags": ["智驾FSD"], "decision_stage": "观望"},
            locale="zh-CN",
        )
        self.assertIn("智驾", title)
        self.assertNotRegex(title, r"[A-Za-z]{4,}")


if __name__ == "__main__":
    unittest.main()
