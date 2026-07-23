# -*- coding: utf-8 -*-
"""Legacy gate compatibility tests. Run with: python test_gate.py"""

import sys

import gate


_results = []


def check(name, got, want):
    ok = got == want
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"      got : {got!r}")
        print(f"      want: {want!r}")
    _results.append(ok)


for greeting in ("", "你好", "您好", "hi", "Hello!", "谢谢", "help"):
    check(
        f"chat·{greeting!r}",
        gate.route(greeting)["kind"],
        "chat",
    )

research_queries = (
    "咖啡订阅用户为什么流失？",
    "大家如何评价奔驰的售后服务？",
    "比亚迪车主最在意哪些功能？",
    "护肤品成分党如何做购买决策？",
    "REDnote 用户怎么看抖音的新功能？",
    "请使用抖音评论研究这个功能",
    "Compare discussion across Weibo and Zhihu",
    "你好，我想研究 Tesla Model Y 的家庭安全体验",
)
for query in research_queries:
    routed = gate.route(query)
    check(f"research·{query}", routed["kind"], "plan_required")
    check(f"research has no rejection copy·{query}", routed.get("message"), None)


def forbidden_tier2(_query):
    raise AssertionError("legacy gate must not call a provider")


for query in research_queries:
    result = gate.scope_gate(query, tier2_fn=forbidden_tier2)
    check(f"scope compatibility passes·{query}", result["pass"], True)
    check(f"scope compatibility has no rejection·{query}", result["message"], None)
    check(f"scope compatibility keeps tier type·{query}", result["tier"], 1)

check("tier1 legacy compatibility always passes", gate.tier1("任意品牌和平台"), "pass")
check("static platform list removed", hasattr(gate, "COMPETITOR_PLATFORMS"), False)
check("static Tesla list removed", hasattr(gate, "TESLA_FAMILY"), False)
check("static competitor brand list removed", hasattr(gate, "COMPETITOR_BRANDS"), False)
check("provider fallback removed", hasattr(gate, "_tier2_deepseek"), False)

print(f"\n{sum(_results)}/{len(_results)} passed")
sys.exit(0 if all(_results) else 1)
