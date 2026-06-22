# -*- coding: utf-8 -*-
"""能力闸 capability.py 的测试（TDD）。运行：python test_capability.py"""
import sys
import capability as cap

_res = []
def check(name, got, want):
    ok = got == want
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"      got : {got!r}")
        print(f"      want: {want!r}")
    _res.append(ok)

AGENTS = [
    {"id": 1, "focus_points": ["价格"], "grounding": "太贵了"},
    {"id": 2, "focus_points": ["智驾FSD"], "grounding": "FSD还不能用"},
    {"id": 3, "focus_points": ["外观"], "grounding": "造型很丑"},
]

# ===== detect_aspects：从 query 抽出涉及的关注维度 =====
check("aspects·FSD", cap.detect_aspects("特斯拉FSD好不好"), ["智驾FSD"])
check("aspects·宽问题无具体维度→空", cap.detect_aspects("大家对特斯拉的总体反响"), [])
check("aspects·多维度按词表序", cap.detect_aspects("价格贵不贵，续航够不够"), ["价格", "续航"])

# ===== capability_gate：域内覆盖度 =====
g_broad = cap.capability_gate("大家对特斯拉的总体反响", AGENTS)
check("cap·宽问题→全员相关", g_broad["n_relevant"], 3)
check("cap·宽问题→full", g_broad["coverage"], "full")

g_fsd = cap.capability_gate("特斯拉FSD怎么样", AGENTS)
check("cap·窄问题→只命中相关agent", [a["id"] for a in g_fsd["relevant"]], [2])
check("cap·少量命中→partial", g_fsd["coverage"], "partial")

g_none = cap.capability_gate("特斯拉保值率如何", AGENTS)
check("cap·无人谈过→0相关", g_none["n_relevant"], 0)
check("cap·无人谈过→none", g_none["coverage"], "none")

# ===== B：品牌/口碑这类整体情感维度 → 当宽问题（全员相关），不再只命中少数 =====
g_brand = cap.capability_gate("特斯拉这个品牌受消费者喜爱吗", AGENTS)
check("B·品牌情感问题→全员相关", g_brand["n_relevant"], 3)
check("B·品牌情感问题→full", g_brand["coverage"], "full")
# 但带具体技术维度的仍走窄匹配
g_mix = cap.capability_gate("特斯拉品牌和FSD怎么样", AGENTS)
check("B·混合(品牌+FSD)→按窄维度FSD命中", [a["id"] for a in g_mix["relevant"]], [2])

print(f"\n{sum(_res)}/{len(_res)} passed")
sys.exit(0 if all(_res) else 1)
