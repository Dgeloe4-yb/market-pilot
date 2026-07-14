# -*- coding: utf-8 -*-
"""聚合器 aggregate.py 的测试（TDD）。确定性：倾向 tally + 诚实 note + 综述 prompt 组装。
运行：python test_aggregate.py"""
import sys
import aggregate as agg

_res = []
def check(name, cond):
    print(f"{'PASS' if cond else 'FAIL'}  {name}")
    _res.append(bool(cond))

ANSWERS = [
    {"态度": "正面"}, {"态度": "负面"}, {"态度": "正面"},
    {"态度": "无相关经验"}, {"态度": "中性"},
]

# ===== tally_sentiment：统计倾向分布（确定性）=====
t = agg.tally_sentiment(ANSWERS)
check("tally·正面2", t["正面"] == 2)
check("tally·负面1", t["负面"] == 1)
check("tally·中性1", t["中性"] == 1)
check("tally·无相关经验1", t["无相关经验"] == 1)

# ===== honesty_note：诚实空结论（确定性）=====
check("honesty·none→明说没人谈过",
      agg.honesty_note("none", 0, 205, 0) == "No one in the sample discussed this specific question.")
check("honesty·多数无经验→如实说",
      "Most respondents" in (agg.honesty_note("full", 100, 205, 80) or ""))
check("honesty·覆盖好→无需提示", agg.honesty_note("full", 100, 205, 10) is None)

# ===== build_summary_prompt：综述 prompt（确定性，约束只基于聚合）=====
msgs = agg.build_summary_prompt("大家对特斯拉的看法", t, ANSWERS[:2], {"关注点": [("价格", 76)]})
check("summary·含query", "特斯拉" in msgs[1]["content"])
check("summary·把倾向数字喂进去", "positive" in msgs[1]["content"])
check("summary·约束只基于给定材料(不编)",
      ("Only use" in msgs[0]["content"]) and ("Do not introduce" in msgs[0]["content"]))

# ===== aggregate：注入假综述，验证装配 =====
out = agg.aggregate("q", ANSWERS, {"关注点": [("价格", 76)]}, {"coverage": "full", "n_relevant": 100, "n_total": 205},
                    call_fn=lambda m: "价格是核心关切。")
check("aggregate·带综述", out["summary"] == "价格是核心关切。")
check("aggregate·带倾向", out["倾向"]["正面"] == 2)

# ===== 结构化报告（A）=====
rmsgs = agg.build_report_prompt("大家对特斯拉的看法", t,
                                {"关注点": [("价格", 76)], "决策阶段": [("已购", 53)]}, ANSWERS[:2])
check("report·prompt含query", "特斯拉" in rmsgs[1]["content"])
check("report·prompt约束(只基于+JSON+不编)",
      ("using only" in rmsgs[0]["content"]) and ("JSON" in rmsgs[0]["content"]) and ("Do not invent" in rmsgs[0]["content"]))
_FR = ('{"执行摘要":"Price is the core concern.","维度深挖":[{"维度":"Price","解读":"Perceived as expensive.","正负":{"正":2,"负":1,"中":0},"代表原话":["Too expensive."]}],'
       '"分群解读":[{"群体":"Owners","n":3,"解读":"Satisfied."}],"共识与争议":{"共识":"Savings","争议":"Price"},"局限":"Small sample.","建议":["Lower the price."]}')
out = agg.generate_report("q", ANSWERS, {"关注点": [("价格", 76)], "决策阶段": []},
                          {"coverage": "full", "n_relevant": 100, "n_total": 205}, call_fn=lambda m: _FR)
check("report·执行摘要", out["report"]["执行摘要"] == "Price is the core concern.")
check("report·维度深挖", out["report"]["维度深挖"][0]["维度"] == "Price")
check("report·分群解读", out["report"]["分群解读"][0]["群体"] == "Owners")
check("report·建议", out["report"]["建议"][0] == "Lower the price.")
check("report·倾向仍在", out["倾向"]["正面"] == 2)
check("report·坏JSON→None", agg.parse_report("不是json") is None)

# ===== mask_report：报告输出统一脱敏（防 LLM 把原始敏感数据抄进报告）=====
_dirty = {"执行摘要": "落地26.3-2+0.8=25.1万", "维度深挖": [{"维度": "Price", "解读": "花了30多万",
          "正负": {}, "代表原话": ["26.3-2+0.8=25.1落地", "加我微信"]}],
          "分群解读": [{"群体": "已购", "n": 1, "解读": "月供2691"}],
          "共识与争议": {"共识": "省", "争议": "贵"}, "局限": "小", "建议": ["手机号13800138000"]}
_cl = agg.mask_report(_dirty)
check("mask_report·摘要算式→XXX", "26.3-2" not in _cl["执行摘要"])
check("mask_report·代表原话算式→XXX", "26.3-2" not in _cl["维度深挖"][0]["代表原话"][0])
check("mask_report·代表原话联系→XXX", "微信" not in _cl["维度深挖"][0]["代表原话"][1])
check("mask_report·分群金额→XXX", "2691" not in _cl["分群解读"][0]["解读"])
check("mask_report·建议手机号→XXX", "13800138000" not in _cl["建议"][0])
check("mask_report·维度名保留", _cl["维度深挖"][0]["维度"] == "Price")
# 新增厚度字段也要脱敏
_dirty2 = {"执行摘要": "ok", "关键发现": ["落地26.3-2+0.8=25.1"],
           "机会与风险": {"机会": ["主推30多万车型"], "风险": ["加微信流失"]}}
_cl2 = agg.mask_report(_dirty2)
check("mask_report·关键发现脱敏", "26.3-2" not in _cl2["关键发现"][0])
check("mask_report·机会脱敏", "30多万" not in _cl2["机会与风险"]["机会"][0])
check("mask_report·风险脱敏", "微信" not in _cl2["机会与风险"]["风险"][0])

print(f"\n{sum(_res)}/{len(_res)} passed")
sys.exit(0 if all(_res) else 1)
