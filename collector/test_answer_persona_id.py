# -*- coding: utf-8 -*-
"""answer.py should preserve persona_id through the answer layer."""
import answer


def check(name, got, want):
    ok = got == want
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"      got : {got!r}\n      want: {want!r}")
    return ok


agent = {
    "user_id": "u1",
    "persona_id": "P143",
    "nickname": "test",
    "match_level": "direct",
    "focus_points": [],
    "stance_signals": {},
    "grounding": "价格和车型选择。",
}

out = answer.answer_one(
    agent,
    "小红书上特斯拉车主最常吐槽、和最满意的点分别是什么？",
    call_fn=lambda _messages: '{"态度":"中性","表态":"价格会影响选择","证据":"价格","置信":"mid"}',
    legacy_demo=True,
)

raise SystemExit(0 if check("persona_id preserved", out.get("persona_id"), "P143") else 1)
