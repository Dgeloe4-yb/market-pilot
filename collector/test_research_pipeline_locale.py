# -*- coding: utf-8 -*-
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

_product_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_product_db.close()
os.environ["APP_DB"] = _product_db.name

import gov3_run
from api import db, product, security

db.init_db()
_product_user_id = db.create_user(
    "locale-pipeline@example.test", "fixture", security.now_iso()
)


def _agent():
    evidence = "我在上海试驾后更关心实际路况，电话13800138000"
    return {
        "user_id": "u1",
        "persona_id": "P001",
        "role": "评论者",
        "nickname": "小明车主",
        "ip": "上海",
        "richness": 8,
        "is_practitioner": 0,
        "occupation": "NA",
        "focus_points": ["智驾FSD"],
        "decision_stage": "观望",
        "stance_signals": {
            "决策阶段": {"值": "观望", "置信度": "high", "证据": evidence},
            "核心关注点": {"值": ["智驾FSD"], "置信度": "high", "证据": evidence},
        },
        "态度": "中性",
        "置信": "low",
        "表态": "我会等真实路况更稳定再决定。",
        "证据": evidence,
    }


class ResearchPipelineLocaleTests(unittest.TestCase):
    def test_api_keeps_locale_parameter_without_starting_pipeline(self):
        with patch.object(
            gov3_run,
            "run_with_progress",
            side_effect=AssertionError("legacy research pipeline must not execute"),
        ) as run_mock:
            response = product.run(
                "特斯拉 FSD 怎么样？",
                locale="zh-CN",
                user={"id": _product_user_id},
            )

        self.assertEqual(response["kind"], "plan_required")
        self.assertEqual(response["status"], "planning")
        self.assertNotIn("job_id", response)
        run_mock.assert_not_called()

    def test_chinese_persona_card_localizes_title_and_tags(self):
        cards = gov3_run.persona_cards([_agent()], output_locale="zh-CN")

        self.assertRegex(cards[0]["title"], r"[\u3400-\u9fff]")
        self.assertIn("智驾", " ".join(cards[0]["tags"]))
        self.assertEqual(cards[0]["decision_stage"], "观望")

    def test_chinese_answer_card_keeps_masked_source_language(self):
        card = gov3_run._mask_one(_agent(), output_locale="zh-CN")

        self.assertIn("真实路况", card["表态"])
        self.assertIn("XXX", card["证据"])
        self.assertNotIn("13800138000", card["证据"])
        self.assertEqual(card["置信"], "低")

    def test_chinese_process_uses_masked_real_comments_and_localized_rules(self):
        handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        handle.close()
        try:
            con = sqlite3.connect(handle.name)
            con.execute("CREATE TABLE gov_agents (user_id TEXT)")
            con.execute("""CREATE TABLE gov_comments (
                id INTEGER PRIMARY KEY, text TEXT, likes INT, matched_rule TEXT,
                status TEXT, drop_reason TEXT
            )""")
            con.execute(
                "INSERT INTO gov_comments VALUES (1, ?, 33, '智驾FSD', 'kept', NULL)",
                ("真实车主讨论FSD，联系微信13800138000",),
            )
            con.execute(
                "INSERT INTO gov_comments VALUES (2, '@@@', 0, NULL, 'dropped', 'zero_info')"
            )
            con.commit()
            con.close()

            detail = gov3_run._process_detail(
                "特斯拉 FSD 怎么样？", [_agent()], db=handle.name, output_locale="zh-CN"
            )

            self.assertIn("真实车主讨论", detail["corpus"][0]["text"])
            self.assertIn("XXX", detail["corpus"][0]["text"])
            self.assertNotIn("13800138000", detail["corpus"][0]["text"])
            self.assertIn("智驾", detail["corpus"][0]["rule"])
            self.assertEqual(detail["denoise"]["rules"][0], "空内容占位")
            self.assertEqual(detail["denoise"]["examples"][0]["reason"], "零信息")
            self.assertIn("实际路况", detail["matched"][0]["grounding"])
        finally:
            os.unlink(handle.name)


def tearDownModule():
    for suffix in ("", "-wal", "-shm"):
        path = _product_db.name + suffix
        if os.path.exists(path):
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
