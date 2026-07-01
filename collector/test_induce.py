# -*- coding: utf-8 -*-
"""induce.py 的测试（TDD）。运行：python test_induce.py
关键：注入 call_fn，不打真实 API；验证"代码计数"的确定性与边界退化。"""
import sys, json
import induce

_res = []
def check(name, got, want):
    ok = got == want
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"      got : {got!r}\n      want: {want!r}")
    _res.append(ok)

# 构造 5 条作答：3 正 / 1 中 / 1 负 + 1 条无相关经验（应被过滤）
ANS = [
    {"态度": "正面", "表态": "黑色免费又耐脏", "置信": "high"},
    {"态度": "正面", "表态": "黑色经典", "置信": "mid"},
    {"态度": "负面", "表态": "白色要加钱不值", "置信": "high"},
    {"态度": "中性", "表态": "颜色看个人喜好", "置信": "low"},
    {"态度": "正面", "表态": "快银好看", "置信": "high"},
    {"态度": "无相关经验", "表态": "这个我没关注", "置信": "NA"},
]
# 假 LLM：返回 2 个维度 + 逐条归类（编号针对"过滤无相关经验后"的 5 条 voiced）
FAKE = json.dumps({
    "维度": ["黑色", "白色/快银"],
    "归类": [{"i": 0, "belong": [0]}, {"i": 1, "belong": [0]},
             {"i": 2, "belong": [1]}, {"i": 3, "belong": []},
             {"i": 4, "belong": [1]}],
    "未覆盖": "多数人未深入具体颜色",
}, ensure_ascii=False)

out = induce.induce_aspects("颜色看法", ANS, call_fn=lambda m: FAKE)
asp = {a["name"]: a for a in out["aspects"]}
check("黑色·人数=2", asp["黑色"]["n"], 2)
check("黑色·正2", asp["黑色"]["正"], 2)
check("白色/快银·人数=2", asp["白色/快银"]["n"], 2)
check("白色/快银·负1中0正1", (asp["白色/快银"]["负"], asp["白色/快银"]["正"]), (1, 1))
check("按人数降序", [a["name"] for a in out["aspects"]], ["黑色", "白色/快银"])
check("uncovered 透传", out["uncovered"], "多数人未深入具体颜色")

# 边界1：有效表态过少（<3）→ 退化，且【绝不调用 LLM】
called = {"n": 0}
def spy(m): called["n"] += 1; return FAKE
few = [{"态度": "正面", "表态": "黑色好", "置信": "high"}]
deg = induce.induce_aspects("颜色看法", few, call_fn=spy)
check("稀疏退化·aspects空", deg["aspects"], [])
check("稀疏退化·有uncovered", bool(deg["uncovered"]), True)
check("稀疏退化·未调用LLM", called["n"], 0)

# 边界2：坏 JSON → 兜底不崩、从表态文本抽取非空维度
bad = induce.induce_aspects("颜色看法", ANS, call_fn=lambda m: "not a json")
check("坏JSON·aspects非空", bool(bad["aspects"]), True)
check("坏JSON·uncovered空", bad["uncovered"], "")

# 去重：LLM 返回重复编号（同一条被归到同一维度两次）→ n 只算一次
DUP = json.dumps({
    "维度": ["黑色"],
    "归类": [{"i": 0, "belong": [0, 0]},   # 同一条 belong 里重复
             {"i": 0, "belong": [0]}],      # 跨 entry 再重复同一条
    "未覆盖": "",
}, ensure_ascii=False)
dup = induce.induce_aspects("颜色看法", ANS, call_fn=lambda m: DUP)
check("去重·黑色n=1(不重复计数)", dup["aspects"][0]["n"], 1)
check("去重·黑色正=1", dup["aspects"][0]["正"], 1)

# uncovered 清洗：LLM 在未覆盖里漏了内部编号 → 必须剥除，不出现在用户面
LEAK = json.dumps({
    "维度": ["黑色"],
    "归类": [{"i": 0, "belong": [0]}, {"i": 1, "belong": [0]}, {"i": 2, "belong": [0]}],
    "未覆盖": "部分表态未涉及具体维度，如i54仅关注车本身，无法归类",
}, ensure_ascii=False)
leak = induce.induce_aspects("颜色看法", ANS, call_fn=lambda m: LEAK)
check("uncovered剥除编号·无i54", "i54" in leak["uncovered"], False)
check("uncovered剥除编号·仍非空", bool(leak["uncovered"].strip()), True)

print(f"\n{sum(_res)}/{len(_res)} passed")
sys.exit(0 if all(_res) else 1)
