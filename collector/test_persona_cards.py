# -*- coding: utf-8 -*-
"""Persona card contract tests.

Run from collector:
python test_persona_cards.py
"""
import gov3_run


def check(name, got, want):
    ok = got == want
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"      got : {got!r}\n      want: {want!r}")
    return ok


def agent(i, stage="准买纠结", focus=None, match_level="direct"):
    focus = focus or ["价格补贴", "车型选择"]
    return {
        "user_id": f"u{i}",
        "nickname": f"user{i}",
        "ip": "北京",
        "role": "普通用户",
        "decision_stage": stage,
        "focus_points": focus,
        "is_practitioner": False,
        "richness": 4,
        "match_level": match_level,
        "stance_signals": {
            "决策阶段": {"值": stage, "置信度": "high", "证据": "评论提到还在对比"},
            "核心关注点": {"值": focus, "置信度": "high", "证据": "评论提到价格和车型"},
            "具体意图": {"值": "对比购车成本", "置信度": "mid", "证据": "评论提到补贴"},
        },
        "grounding": "价格和补贴我会重点看，也会纠结3和Y。",
    }


panel = [agent(i) for i in range(13)]
gov3_run.assign_persona_ids(panel)
cards = gov3_run.persona_cards(panel)

answers = [dict(a, **{"态度": "中性", "置信": "mid", "表态": "价格补贴影响决定", "证据": "价格补贴"}) for a in panel]
all_voices = gov3_run._all_voices(answers)
voices = gov3_run._voices(answers, k=4)

checks = [
    check("persona ids assigned sequentially", [a["persona_id"] for a in panel[:3]], ["P001", "P002", "P003"]),
    check("persona cards preserve count", len(cards), 13),
    check("persona card id", cards[0]["persona_id"], "P001"),
    check("persona card avatar cycles", cards[12]["avatar"], "/personas/persona-01.png"),
    check("persona card has title", bool(cards[0]["title"]), True),
    check("persona card title is abstract", cards[0]["title"].endswith(("用户", "关注者")), False),
    check("persona card tags are values only", cards[0]["tags"][:3], ["Shortlisting", "Price and incentives", "Model choice"]),
    check("persona card tags are english display", any("\u4e00" <= ch <= "\u9fff" for ch in "".join(cards[0]["tags"])), False),
    check("persona card stance values are english display", cards[0]["stance"]["Decision stage"]["value"], "Shortlisting"),
    check("all voices carry persona id", all_voices[0]["persona_id"], "P001"),
    check("selected voices carry persona id", bool(voices and voices[0].get("persona_id")), True),
]

raise SystemExit(0 if all(checks) else 1)
