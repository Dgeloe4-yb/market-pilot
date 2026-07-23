# -*- coding: utf-8 -*-
"""orchestrator gov3_run.py 的 wiring 测试（DI 注入假 LLM，零成本）。
运行：python test_run.py"""
import sys
import gov3_run as run

_res = []
def check(name, cond):
    print(f"{'PASS' if cond else 'FAIL'}  {name}")
    _res.append(bool(cond))

fake_a = lambda m: '{"态度":"正面","表态":"还不错","证据":"太贵了但值","置信":"high"}'
fake_s = lambda m: "综述：价格是核心关切。"

# ===== 任意主题 → scope gate 不拒绝，注入假 LLM 保持零成本 =====
r2 = run.run_query(
    "咖啡订阅用户为什么流失？",
    limit=3,
    answer_call=fake_a,
    summary_call=fake_s,
)
check("scope·任意主题in_scope True", r2["in_scope"] is True)
check("scope·任意主题使用注入调用", r2["provenance"]["answered"] == 3)

# ===== 放行 → 装配契约（注入假作答/综述，limit=3 仅跑3个）=====
r = run.run_query("大家对特斯拉这款车的真实看法", limit=3, answer_call=fake_a, summary_call=fake_s)

check("pass·in_scope True", r["in_scope"] is True)
check("pass·provenance全量池205", r["provenance"]["agent_pool"] == 205)
check("pass·宽问题relevant=205", r["provenance"]["relevant"] == 205)
check("pass·answered=limit", r["provenance"]["answered"] == 3)
check("pass·综述装配", r["summary"] == "综述：价格是核心关切。")
check("pass·倾向统计(3正面)", r["dimensions"]["倾向"]["正面"] == 3)
check("pass·有维度分布", len(r["dimensions"]["关注点"]) > 0)
check("pass·voices已脱敏(描述符+●昵称)",
      len(r["voices"]) >= 1 and "●" in r["voices"][0]["masked_nick"] and r["voices"][0]["label"])

# ===== _prac_note 单元：有从业者才披露 =====
check("prac·有从业者→披露", "1 sales or industry practitioner" in (run._prac_note([{"is_practitioner": 1}, {"is_practitioner": 0}]) or ""))
check("prac·无从业者→None", run._prac_note([{"is_practitioner": 0}]) is None)

# ===== 全量(假LLM瞬时)：答全205 → 含16从业者，必披露 =====
rf = run.run_query("大家对特斯拉这款车的真实看法", answer_call=fake_a, summary_call=fake_s)
check("full·answered=205", rf["provenance"]["answered"] == 205)
check("full·从业者披露(全量含16)", rf["practitioner_note"] and "sales or industry practitioner" in rf["practitioner_note"])

# ===== _pick_voices：镜像态度分布 + 限从业者(修正偏正偏销售) =====
from collections import Counter
def _mk(att, prac, i):
    return {"user_id": f"{att}-{prac}-{i}", "态度": att, "is_practitioner": prac,
            "置信": "high", "richness": 4, "表态": "x", "证据": "y", "nickname": "n"}
synth = ([_mk("正面", 1, i) for i in range(3)] + [_mk("正面", 0, i) for i in range(3)]
         + [_mk("中性", 0, i) for i in range(4)] + [_mk("负面", 0, i) for i in range(2)]
         + [_mk("无相关经验", 0, 0)])
pv = run._pick_voices(synth, k=8, prac_cap=2)
cc = Counter(a["态度"] for a in pv)
check("voices·选满8条", len(pv) == 8)
check("voices·从业者≤2(不再被销售刷屏)", sum(1 for a in pv if a["is_practitioner"]) <= 2)
check("voices·负面不被淹没(≥1)", cc["负面"] >= 1)
check("voices·中性有代表(≥1)", cc["中性"] >= 1)
check("voices·不含无相关经验", cc["无相关经验"] == 0)
check("voices·正面占比最高(镜像分布)", cc["正面"] >= cc["负面"])

# ===== 用户面英文兜底：LLM 若回显中文证据/昵称，最终展示层不能漏中文 =====
masked = run._mask_one({
    "persona_id": "P999", "nickname": "嗯嗯用户", "ip": "上海", "decision_stage": "已购",
    "is_practitioner": 0, "focus_points": ["价格"], "richness": 1,
    "stance_signals": {}, "态度": "中性", "置信": "low",
    "表态": "I care most about running cost.",
    "证据": "正文提到FSD需要额外付费且只能用残血版",
})
check("english·昵称不露中文首字", not run.display_i18n.has_cjk(masked["masked_nick"]))
check("english·证据不露中文", masked["证据"] and not run.display_i18n.has_cjk(masked["证据"]))

print(f"\n{sum(_res)}/{len(_res)} passed")
sys.exit(0 if all(_res) else 1)
