# Query 子维度归纳 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让研究输出的"维度/核心关注点"来自对本次答案的归纳（对题、稳定、不编），取代与 query 无关的画像标签，对所有 prompt 泛化。

**Architecture:** 新增 `collector/induce.py`：作答后插一步，LLM(pro/非思考/t=0) 只做语义聚类（归纳子主题标签 + 逐条归类），代码做确定性计数（人数/正中负）。结果替换 `gov3_run` 输出契约里的 `dimensions.关注点`，并作为报告"维度深挖"的维度列表来源。`决策阶段` 仍由 `_dims` 提供。

**Tech Stack:** Python 3 标准库（urllib/json）、DeepSeek API、既有轻量测试范式（`check()` 自测脚本 + `call_fn` 注入）。

---

## File Structure

- **Create** `collector/induce.py` — query 子维度归纳：LLM 聚类 + 代码确定性计数。单一职责。
- **Create** `collector/test_induce.py` — 注入式单测（不依赖真实 API）。
- **Modify** `collector/gov3_run.py:171-194` — 接入 induce，替换 `dimensions.关注点`，构造报告维度，新增 `aspects_uncovered`。
- **Modify** `src/workbench/Result.jsx:108-112` — 「核心关注点」面板补充 uncovered 诚实提示。

报告无需改：`aggregate.build_report_prompt` 维持原签名，喂入"答案派生的关注点"即可（在 gov3_run 侧构造）。

---

## Task 1: induce.py 核心（LLM 聚类 + 代码计数）

**Files:**
- Create: `collector/induce.py`
- Test: `collector/test_induce.py`

- [ ] **Step 1: 写失败测试 `test_induce.py`**

```python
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

# 边界2：坏 JSON → 兜底不崩、aspects 空
bad = induce.induce_aspects("颜色看法", ANS, call_fn=lambda m: "not a json")
check("坏JSON·aspects空", bad["aspects"], [])
check("坏JSON·有uncovered", bool(bad["uncovered"]), True)

print(f"\n{sum(_res)}/{len(_res)} passed")
sys.exit(0 if all(_res) else 1)
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd collector && python test_induce.py`
Expected: FAIL —— `ModuleNotFoundError: No module named 'induce'`

- [ ] **Step 3: 写 `induce.py` 最小实现**

```python
# -*- coding: utf-8 -*-
"""
归纳层（动作3 · query 子维度归纳）
================================
把这一批真实答案归纳成【本次 query 的子维度】，取代画像标签驱动维度展示。
LLM 只做语义聚类（归纳标签 + 逐条归类），代码做确定性计数（人数/正中负）。
模型：pro 非思考 t=0（维度稳定可复现）。query-agnostic，无任何硬编码词表。
"""
import json, urllib.request

DS_URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-v4-pro"
MIN_VOICED = 3          # 有效表态少于此 → 退化为 uncovered，不调 LLM、不编维度

SYS = """你是严谨的市场研究分析师。下面是若干真实用户对同一个问题的真实表态（已编号）。
请完成两件事，且只能基于这些表态本身：
1. 归纳出他们【实际谈到的】子主题，5-8 个，命名简洁。绝不套用预设清单、绝不新增没出现的主题。
2. 为每条表态标注它归属哪些子主题（用子主题的下标，从 0 开始；一条可属多个；确实无法归类的留空）。
若多数表态并未实质讨论某些方面，在"未覆盖"里如实说明，不要为凑数硬造维度。
严格输出 JSON（不要 markdown 代码块）：
{"维度": ["子主题1", ...], "归类": [{"i": 0, "belong": [0,2]}, ...], "未覆盖": "一句话或空串"}"""


def _key():
    from ds_key import load_ds_key
    return load_ds_key()


def build_messages(query, voiced):
    lines = [f'{i}. [{a.get("态度","")}] {a.get("表态","")}' for i, a in enumerate(voiced)]
    return [{"role": "system", "content": SYS},
            {"role": "user", "content": f"问题：{query}\n\n真实表态（编号）：\n" + "\n".join(lines)}]


def _call_ds(messages):
    body = {"model": MODEL, "messages": messages, "max_tokens": 2000,
            "thinking": {"type": "disabled"}, "temperature": 0,
            "response_format": {"type": "json_object"}}
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(DS_URL, data=data, headers={
        "Authorization": f"Bearer {_key()}", "Content-Type": "application/json"})
    for _ in range(2):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read().decode("utf-8"))["choices"][0]["message"].get("content", "")
        except Exception:
            pass
    return ""


def _parse(content):
    if not content:
        return None
    s, e = content.find("{"), content.rfind("}")
    if s < 0 or e < 0:
        return None
    try:
        d = json.loads(content[s:e + 1])
    except Exception:
        return None
    return d if isinstance(d, dict) and "维度" in d and "归类" in d else None


def induce_aspects(query, answers, call_fn=None):
    """把答案归纳成 query 子维度。LLM 聚类，代码计数。返回 {aspects, uncovered}。
    aspects: [{"name","n","正","中","负"}] 按人数降序。"""
    voiced = [a for a in answers if a.get("态度") != "无相关经验" and a.get("表态")]
    if len(voiced) < MIN_VOICED:
        return {"aspects": [], "uncovered": "样本中几乎无人就该问题给出实质看法"}
    parsed = _parse((call_fn or _call_ds)(build_messages(query, voiced)))
    if not parsed:
        return {"aspects": [], "uncovered": "未能归纳出明确的子主题"}
    labels = parsed.get("维度") or []
    buckets = [{"name": lb, "items": []} for lb in labels]
    for entry in (parsed.get("归类") or []):
        i = entry.get("i")
        if not isinstance(i, int) or not (0 <= i < len(voiced)):
            continue
        for b in (entry.get("belong") or []):
            if isinstance(b, int) and 0 <= b < len(buckets):
                buckets[b]["items"].append(voiced[i])
    aspects = []
    for b in buckets:
        items = b["items"]
        if not items:
            continue
        att = {"正": 0, "中": 0, "负": 0}
        for a in items:
            s = a.get("态度")
            if s == "正面": att["正"] += 1
            elif s == "负面": att["负"] += 1
            elif s == "中性": att["中"] += 1
        aspects.append({"name": b["name"], "n": len(items), **att})
    aspects.sort(key=lambda x: -x["n"])
    return {"aspects": aspects, "uncovered": parsed.get("未覆盖") or ""}
```

- [ ] **Step 4: 跑测试确认通过**

Run: `cd collector && python test_induce.py`
Expected: PASS —— `11/11 passed`

- [ ] **Step 5: 提交**

```bash
git add collector/induce.py collector/test_induce.py
git commit -m "feat: induce.py — query 子维度归纳（LLM聚类+代码计数，含稀疏/坏JSON退化）"
```

---

## Task 2: 接入 gov3_run（替换画像标签维度）

**Files:**
- Modify: `collector/gov3_run.py:171-194`

- [ ] **Step 1: 在作答后、报告前插入 induce，并改维度来源**

把 `collector/gov3_run.py` 第 11 行的 import 补上 induce：
```python
import gate, capability, answer, aggregate, mask, induce
```

将第 172-188 行（`emit("aggregate")` 到 `dimensions` 块）替换为：
```python
    emit("aggregate")
    dims = _dims(pool)                               # 决策阶段分群仍用画像
    induced = induce.induce_aspects(query, answers)  # ★ 维度从答案归纳（对题、稳定）
    asp_dims = [(a["name"], a["n"]) for a in induced["aspects"]]
    report_dims = {"关注点": asp_dims, "决策阶段": dims["决策阶段"]}  # 报告深挖答案派生维度
    av = _all_voices(answers)
    agg = aggregate.generate_report(query, answers, report_dims, cap,
                                    model=report_model, thinking=report_think, call_fn=summary_call)
    agg["report"]["金句墙"] = _quote_wall(av)   # 确定性·真实脱敏原话集锦
    result = {
        "in_scope": True, "query": query,
        "provenance": {"corpus": {"notes": 27, "comments": 271}, "denoised": 269,
                       "agent_pool": len(agents), "relevant": cap["n_relevant"],
                       "answered": len(answers), "coverage": cap["coverage"]},
        "aspects": cap["aspects"],
        "summary": agg["report"].get("执行摘要", ""),
        "report": agg["report"],
        "dimensions": {"关注点": [{"name": n, "count": c} for n, c in asp_dims],  # ★ 答案派生
                       "决策阶段": [{"name": n, "count": c} for n, c in dims["决策阶段"]],
                       "倾向": agg["倾向"]},
        "aspects_uncovered": induced["uncovered"],   # ★ 诚实提示
```
（其余 `voices` / `all_voices` / `process` / `practitioner_note` / `honesty` 行保持不变。）

- [ ] **Step 2: 注入式冒烟（不打真实 API）**

Run:
```bash
cd collector && python -c "
import gov3_run, induce
# 打桩 induce，避免真实 API
induce.induce_aspects = lambda q,a,**k: {'aspects':[{'name':'黑色','n':2,'正':2,'中':0,'负':0}], 'uncovered':'测试'}
r = gov3_run.run_with_progress('颜色看法',
        answer_call=lambda m: '{\"态度\":\"正面\",\"表态\":\"黑色好\",\"证据\":\"\",\"置信\":\"high\"}',
        summary_call=lambda m: '{\"执行摘要\":\"x\",\"维度深挖\":[],\"分群解读\":[],\"共识与争议\":{},\"局限\":\"\",\"建议\":[]}')
print('关注点来源对不对:', r['dimensions']['关注点'])
print('uncovered:', r['aspects_uncovered'])
"
```
Expected: `关注点来源对不对: [{'name': '黑色', 'count': 2}]` 且 `uncovered: 测试`（证明维度已来自 induce，不再是画像标签）。

- [ ] **Step 3: 跑既有测试确认无回归**

Run: `cd collector && python test_gate.py && python test_answer.py && python test_run.py`
Expected: 各自全 PASS（若 test_run.py 依赖旧 `dimensions` 结构需同步小改，仅改断言不改逻辑）。

- [ ] **Step 4: 提交**

```bash
git add collector/gov3_run.py
git commit -m "feat: gov3_run 接入 induce，dimensions.关注点 改为答案派生 + 新增 aspects_uncovered"
```

---

## Task 3: 前端展示 uncovered 诚实提示

**Files:**
- Modify: `src/workbench/Result.jsx:108-112`

- [ ] **Step 1: 在「核心关注点」面板下补一行 uncovered**

将 `src/workbench/Result.jsx` 第 108-111 行的「核心关注点」卡片块替换为：
```jsx
        <div className="rounded-2xl border border-ink-200 bg-surface p-4">
          <div className="mb-2.5 text-[12px] font-700 text-ink-600">核心关注点</div>
          <div className="flex flex-wrap gap-1.5">{(dim.关注点 || []).slice(0, 8).map((d, i) => <span key={i} className="rounded-full border border-blue-100 bg-blue-50 px-2.5 py-0.5 text-[12px] text-blue-700">{d.name} <b>{d.count}</b></span>)}</div>
          {data.aspects_uncovered && <div className="mt-2.5 rounded-lg bg-amber-50 px-2.5 py-1.5 text-[11.5px] leading-snug text-amber-700">{data.aspects_uncovered}</div>}
        </div>
```
（`data` 已是 `Result({ data })` 的入参，可直接用 `data.aspects_uncovered`。）

- [ ] **Step 2: 构建确认前端无语法错误**

Run: `npm run build`
Expected: 构建成功，无报错（产出 dist/）。

- [ ] **Step 3: 提交**

```bash
git add src/workbench/Result.jsx
git commit -m "feat: 核心关注点面板展示 aspects_uncovered 诚实提示"
```

---

## Task 4: 真实 case 端到端验证

**Files:** 无（验证 + 收尾）

- [ ] **Step 1: 起后端，用真实 API 跑"颜色"问题**

Run:
```bash
cd collector && PYTHONIOENCODING=utf-8 python -c "
import gov3_run, json
r = gov3_run.run_with_progress('大家对特斯拉的颜色有什么看法')
print('核心关注点:', [(a['name'],a['count']) for a in r['dimensions']['关注点']])
print('uncovered:', r['aspects_uncovered'])
print('维度深挖维度名:', [d.get('维度') for d in r['report'].get('维度深挖',[])])
"
```
Expected（人工判断）：
- 「核心关注点」是 黑/白/快银/颜色加价/耐脏 等**颜色子主题**，不再是 价格/FSD/转弯半径；
- 「维度深挖」不再出现"FSD/充电维度下无颜色讨论"；
- uncovered 类似"多数人未深入颜色、转向价格"。

- [ ] **Step 2: 宽问题回归验证（确认未退化）**

Run:
```bash
cd collector && PYTHONIOENCODING=utf-8 python -c "
import gov3_run
r = gov3_run.run_with_progress('我想看看在小红书平台上，大家对特斯拉这款汽车的真实反响')
print('核心关注点:', [(a['name'],a['count']) for a in r['dimensions']['关注点']])
"
```
Expected：宽问题归纳出价格/续航/做工/服务等**真实大主题**，维度合理、未退化为空。

- [ ] **Step 3: 浏览器端确认（前端 + 后端都在跑）**

打开 `http://localhost:5173`，输入"大家对特斯拉的颜色有什么看法"，确认右栏「核心关注点」对题、底部 uncovered 提示出现、「分维度深挖」无废话维度。截图留存。

- [ ] **Step 4: 收尾提交（如有微调）**

```bash
git add -A
git commit -m "test: 颜色/宽问题端到端验证通过（query子维度归纳生效）"
```

---

## Self-Review 记录

- **Spec 覆盖**：§4.1 induce → Task 1；§4.2 gov3_run → Task 2；§4.3 报告维度（经 report_dims 复用现签名）→ Task 2；§4.4 前端 → Task 3；§6 泛化边界（稀疏/坏JSON/宽问题）→ Task 1 单测 + Task 4 回归；§7 测试 → Task 1/4。无遗漏。
- **Placeholder**：无 TBD；阈值 `MIN_VOICED=3` 已落为常量。
- **类型一致**：`induce_aspects` 返回 `{aspects:[{name,n,正,中,负}], uncovered}` 在 Task 1 定义，Task 2 按 `a["name"]/a["n"]` 消费，一致。
