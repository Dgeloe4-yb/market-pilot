# -*- coding: utf-8 -*-
"""Regression tests for deterministic aspect fallback.

Run from collector:
python test_induce_fallback.py
"""
import sys
import induce


_res = []


def check(name, got, want):
    ok = got == want
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"      got : {got!r}\n      want: {want!r}")
    _res.append(ok)


ANSWERS = [
    {"态度": "中性", "表态": "价格和补贴是我最纠结的点，降价太频繁会担心背刺。"},
    {"态度": "负面", "表态": "FSD缺失和配置选择让我纠结，不知道选3还是Y。"},
    {"态度": "正面", "表态": "空间、防晒和充电便利性这些实用点我最关心。"},
    {"态度": "中性", "表态": "二手车保值和后续换车成本也会影响决定。"},
]


out = induce.induce_aspects(
    "想买特斯拉的人最关心什么",
    ANSWERS,
    call_fn=lambda _messages: "not a json",
)
names = [a["name"] for a in out["aspects"]]

check("bad json still yields fallback aspects", bool(out["aspects"]), True)
check("fallback clears uncovered placeholder", out["uncovered"], "")
check("fallback includes price topic", "Price and incentives" in names, True)
check("fallback includes product topic", any(n in names for n in ["Models and configuration", "FSD and driving assistance", "Space and practicality"]), True)

print(f"\n{sum(_res)}/{len(_res)} passed")
sys.exit(0 if all(_res) else 1)
