import inspect
import json
import unittest

import display_i18n
import mask


FIXTURE_AGENT = {
    "nickname": "中文昵称",
    "ip": "上海",
    "role": "评论者",
    "is_practitioner": False,
    "richness": 4,
    "focus_points": ["智驾FSD"],
    "decision_stage": "观望",
    "stance_signals": {
        "决策阶段": {"值": "观望", "置信度": "high", "证据": "仍在等待真实道路表现"},
        "核心关注点": {"值": ["智驾FSD"], "置信度": "mid", "证据": "关注辅助驾驶"},
    },
}


class ResearchDisplayLocaleTests(unittest.TestCase):
    def test_chinese_projection_keeps_grounded_chinese_values(self):
        field_label = getattr(display_i18n, "field_label", lambda *_: None)
        display_value = getattr(display_i18n, "display_value", lambda *_: None)
        confidence_label = getattr(display_i18n, "confidence_label", lambda *_: None)

        self.assertEqual(field_label("决策阶段", "zh-CN"), "决策阶段")
        self.assertEqual(display_value("观望", "zh-CN"), "观望")
        self.assertEqual(confidence_label("low", "zh-CN"), "低")

    def test_english_projection_keeps_current_launch_copy(self):
        field_label = getattr(display_i18n, "field_label", lambda *_: None)
        display_value = getattr(display_i18n, "display_value", lambda *_: None)

        self.assertEqual(field_label("决策阶段", "en"), "Decision stage")
        self.assertEqual(display_value("观望", "en"), "Wait-and-see")

    def test_mask_agent_projects_chinese_without_raw_nickname(self):
        self.assertIn("locale", inspect.signature(mask.mask_agent).parameters)
        card = mask.mask_agent(FIXTURE_AGENT, locale="zh-CN")

        self.assertEqual(card["decision_stage"], "观望")
        self.assertEqual(card["focus_points"], ["智驾FSD"])
        self.assertIn("决策阶段", card["stance"])
        self.assertIn("仍在等待真实道路表现", card["grounding"])
        self.assertNotIn(FIXTURE_AGENT["nickname"], json.dumps(card, ensure_ascii=False))

    def test_deidentified_label_is_localized(self):
        self.assertIn("locale", inspect.signature(mask.deident_label).parameters)
        self.assertEqual(mask.deident_label("上海", "观望", True, locale="zh-CN"), "观望 · 从业者")
        self.assertEqual(mask.deident_label("上海", "观望", True, locale="en"), "Wait-and-see · Practitioner")


if __name__ == "__main__":
    unittest.main()
