# -*- coding: utf-8 -*-
"""作答 answer.py 的测试（TDD）。确定性部分：prompt 组装 + JSON 解析 + worker。
运行：python test_answer.py"""
import sys
import answer

_res = []
def check(name, cond):
    print(f"{'PASS' if cond else 'FAIL'}  {name}")
    _res.append(bool(cond))

AGENT = {
    "nickname": "西二旗生产队的驴", "gender": "男", "ip": "北京", "account": "创作者",
    "occupation": "", "focus_points": ["价格"], "decision_stage": "",
    "stance_signals": {"核心关注点": {"值": ["价格"], "置信度": "high", "证据": "评论'太贵了，为啥不去年买'"}},
    "grounding": "评论1：\"太贵了，为啥不去年买。。。26.3-2+0.8=25.1落地\"",
}

# ===== build_messages：组装作答 prompt（确定性）=====
msgs = answer.build_messages(AGENT, "你对特斯拉这款车的真实看法？")
check("messages·两条(system+user)", len(msgs) == 2 and msgs[0]["role"] == "system" and msgs[1]["role"] == "user")
check("messages·user含query", "真实看法" in msgs[1]["content"])
check("messages·system含真实原话(grounding)", "太贵了" in msgs[0]["content"])
check("messages·system含诚实空规矩(无相关经验)", "无相关经验" in msgs[0]["content"])
check("messages·system含不编铁律(证据/原话)", ("证据" in msgs[0]["content"]) and ("不" in msgs[0]["content"]))

# ===== parse_answer：解析 LLM 返回（确定性，容错）=====
ok = answer.parse_answer('{"态度":"负面","表态":"太贵了，劝你等等","证据":"太贵了为啥不去年买","置信":"high"}')
check("parse·正常JSON", ok and ok["态度"] == "负面" and ok["置信"] == "high")
ok2 = answer.parse_answer('```json\n{"态度":"中性","表态":"还行","证据":"","置信":"low"}\n```')
check("parse·markdown包裹也能抠", ok2 and ok2["态度"] == "中性")
check("parse·坏内容→None", answer.parse_answer("不是json") is None)

# ===== answer_one：注入假 call_fn，验证串起来 =====
fake = lambda messages: '{"态度":"负面","表态":"现在买太贵","证据":"太贵了","置信":"high"}'
one = answer.answer_one(AGENT, "贵不贵？", call_fn=fake)
check("answer_one·态度解析正确", one["态度"] == "负面")
check("answer_one·带回agent身份", one.get("nickname") == "西二旗生产队的驴")

print(f"\n{sum(_res)}/{len(_res)} passed")
sys.exit(0 if all(_res) else 1)
