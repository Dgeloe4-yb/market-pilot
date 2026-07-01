# -*- coding: utf-8 -*-
"""Persona title abstraction tests.

Run from collector:
python test_persona_titles.py
"""
import persona_titles


def check(name, got, want):
    ok = got == want
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"      got : {got!r}\n      want: {want!r}")
    return ok


materials = [
    {
        "persona_id": "P001",
        "title_raw": "解释Cybertruck在上海中环行驶的不合法性用户",
        "tags": ["解释Cybertruck在上海中环行驶的不合法性"],
    },
    {
        "persona_id": "P002",
        "title_raw": "分享个人购买二手特斯拉的经历，为原帖楼主提供决策参考关注者",
        "tags": ["分享个人购买二手特斯拉的经历，为原帖楼主提供决策参考"],
    },
    {
        "persona_id": "P003",
        "title_raw": "评价他人购车选择，指出版本问题关注者",
        "tags": ["评价他人购车选择，指出版本问题"],
    },
    {
        "persona_id": "P004",
        "title_raw": "产品经理用户",
        "tags": ["产品经理"],
        "occupation": "产品经理",
    },
]

rule_titles = {m["persona_id"]: persona_titles.rule_title(m) for m in materials}
checks = [
    check("rule abstracts regulatory long action", rule_titles["P001"], "Rules Risk Watcher"),
    check("rule abstracts second-hand experience", rule_titles["P002"], "Used-Car Sharer"),
    check("rule abstracts version choice", rule_titles["P003"], "Trim Choice Observer"),
    check("rule abstracts occupation only", rule_titles["P004"], "产品经理 Observer"),
]

dirty = [
    "解释Cybertruck在上海中环行驶的不合法性用户",
    "分享个人购买二手特斯拉的经历，为原帖楼主提供决策参考关注者",
    "Price-Sensitive Buyer",
]
checks += [
    check("long action needs llm", persona_titles.needs_llm_title(dirty[0], ["x"]), True),
    check("bad suffix needs llm", persona_titles.needs_llm_title(dirty[1], ["x"]), True),
    check("clean title skips llm", persona_titles.needs_llm_title(dirty[2], ["price"]), False),
]

cards = [
    {"persona_id": "P001", "title": materials[0]["title_raw"], "tags": materials[0]["tags"]},
    {"persona_id": "P002", "title": materials[1]["title_raw"], "tags": materials[1]["tags"]},
]
normalized = persona_titles.normalize_titles(
    cards,
    call_fn=lambda _messages: '{"titles":[{"persona_id":"P001","title":"Rules Risk Watcher"},{"persona_id":"P002","title":"Used-Car Sharer"}]}',
)
checks += [
    check("llm normalized title applied", normalized[0]["title"], "Rules Risk Watcher"),
    check("title source marked", normalized[0]["title_source"], "llm_normalized"),
]

bad = persona_titles.normalize_titles(
    [{"persona_id": "P003", "title": materials[2]["title_raw"], "tags": materials[2]["tags"]}],
    call_fn=lambda _messages: "not json",
)
checks += [
    check("bad llm falls back to rule", bad[0]["title"], "Trim Choice Observer"),
    check("fallback source marked", bad[0]["title_source"], "rule_fallback"),
]

raise SystemExit(0 if all(checks) else 1)
