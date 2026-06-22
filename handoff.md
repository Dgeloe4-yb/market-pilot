# Market Pilot · 交接文档 (handoff)

> 给「新 session 的 Claude」与用户接续用。读完这份就能无缝继续。
> 最后更新：**动作3 全栈完成**（离线底座 + 运行引擎 + 真实产品前端 + 结构化报告 + 脱敏层），MVP 可跑端到端。首页(板块一 Home)待迁移。

---

## 0. 这个产品是什么（第一性原理，北极星，贯穿一切）

**Market Pilot（市场领航）**：营销研究产品。从**真实爬取的小红书数据**构建**可信用户画像**，再用 LLM 生成**虚拟用户(multi-agent)**，帮用户完成市场调研 query。

> **对相关数据做拓展 → 聚合用户画像标签 → LLM 生成虚拟用户**

**vs 竞品 atypica.AI（用户骂 atypica 的点）：** atypica 凭空捏造画像；我们**每个标签都能点回一条真实评论，没证据标 NA，绝不编**。**"真实"是命根子。** 引擎里把这焊成系统保证（见 §6）。

**诚实定性：** 这是"**小红书特斯拉讨论人群**"，不是"特斯拉买家总体"（有参与偏差 + 混入约 16 个销售/从业者账号）。报告里如实披露。

---

## 1. 现在进行到哪

```
第一性原理：  对数据做拓展     →  聚合画像标签  →  LLM生成虚拟用户
对应动作：    动作0+动作1        动作2(砍)       动作3(全栈完成)
```

| 动作 | 状态 |
|---|---|
| 动作0 去噪 | ✅ 271→269（/gov） |
| 动作1 抽取 | ✅ 293人三元组画像（/gov1） |
| 动作2 分群聚合 | ❌ mentor 砍掉，跳过 |
| **动作3 生成虚拟agent + 运行 + 前端** | ✅ **全栈完成**（详见 §3） |
| 首页 Home 迁移 | ⬜ 待办（见 `KNOWN_ISSUES.md` A 节） |

**MVP 可跑**：用户在 `localhost:5173/research` 提问 → 真实引擎逐 query 调 LLM → 出脱敏结构化报告。两条 demo query：①"小红书上大家对特斯拉的真实反响"=放行；②"抖音上大家对奔驰的反响"=域外固定话术。

---

## 2. 数据漏斗（每个数字怎么来）

```
27篇帖子(底下平台共11227评论) → 只爬图文+tier1+2闸门+评论取高赞Top10 → 271评论入库 + 307用户缓存
动作0去噪: 271 →(正则去占位/空/纯符号)→ 269保留 / 2删(zero_info)
人的归集: 25作者 + 268评论者 = 293人(抽取单位=人)
动作1抽取: 293人 → 293份三元组画像(NA纪律)
动作3底座: 293 →(硬排除88个零信号空画像)→ 205个可用虚拟用户(富96≥4信号 / 薄109 1-3信号)
其中16个user_id标"从业者"(销售/员工，约11个不同昵称，销售有多号)
```
**spike 教训（动作3 必守）**：88个空画像不排除会编（"开了特斯拉回不去油车…"全凭空捏造）；薄/富画像在"引原话证据"约束下不编。

---

## 3. 动作3 全架构（核心，全在 `D:\market pilot\collector\`）

### 3.1 离线层（建一次）：`gov3_personas.py` → `gov_agents` 表
- 纯确定性打包（零 LLM）：读 gov_profiles(ok=1) → 排除88空 → 205入库。
- 每 agent 装：基础层(性别/IP/账号) + 推断层三元组(值/置信度/证据) + 真实原话grounding + 从业者标 + 核心关注点(能力闸索引) + 决策阶段。
- 看板 `/gov_agents`（owner 自查，原始未脱敏）。
- **决定**：砍掉 handoff 原计划的"DeepSeek 生成150字叙事"——叙事=用嘴压缩会引入编，真相只锚在数据。

### 3.2 运行层（每次提问）：`gov3_run.py` orchestrator
一条 query 的真实流水线（`run_with_progress(query, progress=cb)`，每步回调真实进度供前端流式展示）：
```
范围闸(gate.route) → 能力闸(capability) → 抽样 → 逐agent作答(answer) → 聚合报告(aggregate) → 脱敏装配契约
```
- **抽样 sample=60**：控延迟。相关 agent>60 时均匀抽 60（`_sample`，不偏富/销售）。
- **进度流**：emit corpus/denoise/match(含真实明细) → answer(逐个 on_done，recent 实时冒泡) → aggregate → done。
- **金句墙** `_quote_wall`：确定性从脱敏声音抽正/中/负混合代表原话（零编）。
- **process 明细** `_process_detail`：每步真实数据结构（语料样本+赞数+规则 / 去噪规则+删除记录 / 完整三元组画像matched），供前端"查看处理过程"溯源。

### 3.3 五个引擎模块（全 TDD）
| 模块 | 职责 | 模型 | 测试 |
|---|---|---|---|
| `gate.py` | **范围闸 + route 分类** | tier1正则 + tier2一句flash非思考 | `test_gate.py` 21 |
| `capability.py` | **能力闸**(域内数据够不够答) | 确定性 | `test_capability.py` 12 |
| `answer.py` | **逐agent作答**(推态度+引原话证据) | **flash 非思考** | `test_answer.py` 10 |
| `aggregate.py` | **结构化报告 + 倾向 + 诚实note** | **pro 非思考**(实测最优) | `test_aggregate.py` 29 |
| `mask.py` | **脱敏层** | 确定性正则 | `test_mask.py` 26 |
| `gov3_run.py` | orchestrator 装配 | — | `test_run.py` 14 |

**两道闸（关键）**：
1. **范围闸**(域)：在不在"特斯拉×小红书"？`gate.route` 三分类——**chat**(你好/闲聊→友好引导) / **reject**(域外研究问题如奔驰抖音→固定商业话术) / **pass**。tier1正则(竞品平台/品牌/特斯拉族词)，灰色才走 tier2 一句 DeepSeek。
2. **能力闸**(覆盖)：域内但手里数据够不够答这个具体问题？`detect_aspects` 抽维度 → 窄维度(FSD/续航…)窄筛、**品牌/口碑/情感当宽问题(全员)**。覆盖 full/partial/none，诚实空结论落这。

**固定话术(逐字)**：`想要尝试更多，更多定制化内容，可以根据网页的联系方式找到我们！`

### 3.4 作答 prompt 三焊点（命根子，写在 answer.PERSONA_SYS）
1. 只推演**态度/立场**（活的，可表达）；
2. 没说过的**具体事实**（收入/家庭/没提过的经历）**绝不编**；
3. **证据必引自己真实原话**，引不出 → 判「无相关经验」。

### 3.5 结构化报告（aggregate.generate_report，pro非思考）
报告 JSON：`执行摘要 / 关键发现[] / 维度深挖[{维度,解读,正负,代表原话}] / 分群解读[{群体,n,解读}] / 共识与争议{} / 机会与风险{机会[],风险[]} / 建议[] / 局限`，外加 gov3_run 注入的 `金句墙[]`。
- **模型实测定论**：pro思考 60s 且维度少；**pro非思考 20s 且最厚(8维度)、料足不编**——锁 pro非思考。flash非思考更快(8s)但略薄。（`REPORT_MODEL/REPORT_THINK` 可切换 + A/B）。
- **坑**：思考模式下 reasoning 吃 max_tokens，必须给足(8000)否则 JSON 内容为空(finish_reason=length)。
- **报告输出统一过 `mask.mask_report`**（防 LLM 把原始敏感数据抄进报告）。

### 3.6 服务层：`serve.py`（已线程化 ThreadingTCPServer）
- 路由：`/`数据看板 `/gov`动作0 `/gov1`动作1 `/gov_agents`底座 `/gov3`结果预览(owner全量) + 统一**流水线步骤条**(pipeline_nav，串联5页) + CORS。
- **产品 API**：`/api/run?q=` → gate.route；chat/reject 即返；pass 起后台线程跑 run_with_progress、返 job_id。`/api/job?id=` 轮询进度/结果。`JOBS` 内存字典。

### 3.7 前端（板块一 React，`D:\market pilot\src\`）
- **配色**：`src/index.css` `@theme` 就是 Digital Blue(50→950，500=#0066FF) + ink 中性 + Sora/IBM Plex 字体。**产品页只用蓝/ink，无绿**（绿只在 owner Python 看板）。
- **`pages/Research.jsx`**（真·产品工作台 /research，已接真）：
  - `/api/run`→轮询`/api/job`；chat/reject/pass 三态。
  - **左栏动态分层 pipeline**：4 大步聚光逐个跑(active 计时推进 0→2，作答步等后端真完成)、当前步展开内核小步、跑完自动收起；每步「查看处理过程」展开真实数据结构溯源(语料/去噪规则/完整三元组画像/逐agent作答)；**第5张「最终报告·汇总」卡**(CompactReport)。
  - **右栏 `workbench/Result.jsx`**：顶部**锚点TOC(11节)** + 执行摘要 + 关键发现 + 倾向条/关注点 + 8维度深挖 + 分群 + 共识争议 + 机会与风险 + 金句墙 + 代表声音(精选+「展开全部」) + 行动建议 + 局限。
- 其余页(Home/Pricing/Solutions/Tech/Account)仍是旧 mock（data.js 虚构），**待迁移**。

### 3.8 脱敏策略（mask.py，与用户对齐定稿）
**按"暴露了什么"定向掩，不按字数。视觉用 ●/XXX。**
- `mask_nickname`：身份最敏感 → 留首字、其余 ●。
- `mask_text`：手机号/带单位金额(含30多万)/标签金额(月供X)/促销金额(省补减礼遇)/区间上界/**裸价算式(26.3-2+0.8=25.1)**/联系token(微信/私信)/自称名(ASCII+中文词干) → XXX；**公开规格(593公里/5.9秒/0.22)不误杀**。
- `deident_label`：去标识描述符(IP·决策阶段·从业者，如"四川·已购·从业者")。
- `mask_agent`：维度值全展(是总结，安全)、证据/原话掩码、昵称掩、出描述符。
- **一份真实数据两个出口**：内部板块二看原始，用户面经 mask 脱敏。残留极少长尾(已基本清)。

---

## 4. 文件地图（`D:\market pilot\collector\`）

| 文件 | 作用 |
|---|---|
| `xhs_pipeline.py` | 爬虫(已没钱不再爬) |
| `gov0_denoise.py` / `gov_view.py` | 动作0 去噪 + /gov 看板 |
| `gov1_extract.py` / `gov1_view.py` | 动作1 抽取(DeepSeek三元组) + /gov1 看板。**复用其 DeepSeek 客户端/并发写法** |
| `gov3_personas.py` | **动作3 离线**：建 gov_agents 底座 |
| `gov_agents_view.py` | /gov_agents 底座看板(owner) |
| `gate.py` `capability.py` `answer.py` `aggregate.py` `mask.py` | **动作3 引擎五模块** |
| `gov3_run.py` | **动作3 orchestrator**(run_with_progress / run_query) |
| `gov3_view.py` | /gov3 结果预览页(owner 全量，读 gov3_sample.json) |
| `pipeline_nav.py` | 流水线步骤条(串联5页，serve 注入) |
| `serve.py` | HTTP 服务(看板路由 + /api/run /api/job + CORS + 线程化) |
| `test_*.py` | gate/capability/answer/aggregate/mask/run/capability 的 TDD（共112+ 断言全绿） |
| `gov3_spike.py` | Phase① 探索 spike(throwaway，可删) |
| `deepseek_key.txt` | DeepSeek key(代码读取，**勿打印**) |
| `data/tesla/tesla.db` | 主库 / `data/tesla/gov3_sample.json` owner结果缓存 / `gov.log` |

**根目录**：Vite+React 产品页。`src/pages/Research.jsx`(已接真)、`src/workbench/Result.jsx`(报告渲染)。`KNOWN_ISSUES.md` 记着待办。

---

## 5. 数据库表（`data/tesla/tesla.db`，SQLite，血缘纪律=每层只读上层、写新表、原表不动）

| 表 | 层 | 说明 |
|---|---|---|
| `notes` `users` | L0 | 27笔记 / 307缓存用户。**join key 用表列 user_id，非 doc 内 userid** |
| `gov_comments` | L1 | 动作0：271评论拍平+去噪(status kept/dropped,drop_reason) |
| `gov_profiles` | L2 | 动作1：293三元组画像(profile_json,全 flash_think) |
| `gov_agents` | **L3** | **动作3底座**：205可用agent(user_id,role,nickname,gender,ip,account,richness,is_practitioner,occupation,focus_points,decision_stage,stance_signals,grounding,profile_json) |

---

## 6. 关键决策与教训（别重犯）

1. **真相锚在数据不在嘴**：宏观聚合(确定性)是真相 + 能力闸；per-agent 作答是"由真实背景推演态度+引原话证据"(三元组纪律)，不是自由扮演。
2. **88空画像必排除**(spike 证)；薄/富在证据约束下不编。
3. **模型选型(实测定论)**：作答=flash非思考(克制不编)；报告=**pro非思考**(最厚最快不编，pro思考反而慢且少)；闸门tier2=flash非思考。**思考模式 reasoning 吃 max_tokens 要给足(8000)**。
4. **两道闸 + chat 三分类**：域外研究→商业话术；闲聊→友好引导(不套话术)；品牌/情感=宽问题。
5. **脱敏**：定向按敏感类别，不按字数；报告输出也要过 mask_report；owner看板看原始。
6. **延迟**：单次约 40s(作答~20s 实时流 + pro报告~20s)。可降样本(60→40)提速，或聚合步加进度态——**未做，待用户定**。
7. **前端动态分层**：大步聚光是前端计时(因 corpus/denoise/match 是瞬时确定性 op)，作答步同步后端真实进度；内容全真。
8. **SQLite 跨线程** worker 纯函数返回、主线程写库；**Windows 后台服务**用 Bash run_in_background；**改后端必重启 serve.py**(import 时加载)，前端 Vite 自动 HMR。
9. **截图工具**(preview_screenshot)常被页面动画拖超时——用 DOM(preview_eval)逐项验，不靠截图。

---

## 7. 怎么跑

**后端(引擎+看板+API)**：
```
cd "D:\market pilot\collector" && PYTHONIOENCODING=utf-8 python serve.py tesla   # 端口8000
```
- 看板：`/` `/gov` `/gov1` `/gov_agents` `/gov3`（顶部步骤条串联）
- 产品 API：`GET /api/run?q=<query>` → {kind:chat/reject/pass, job_id?}；`GET /api/job?id=<jid>` 轮询
- 重建底座：`python gov3_personas.py`；离线生成owner结果：`python gov3_run.py`(写gov3_sample.json)

**前端(产品页)**：
```
cd "D:\market pilot" && npm run dev   # localhost:5173 ；产品工作台 /research
```
（预览用 .claude/launch.json 的 market-pilot；React 调 http://localhost:8000 已开 CORS）

**测试**：`python test_mask.py` / `test_gate.py` / `test_capability.py` / `test_answer.py` / `test_aggregate.py` / `test_run.py`（全绿）

---

## 8. 待办（`KNOWN_ISSUES.md` 有详单）
- **首页 Home.jsx 迁移**：场景卡/文案/数字仍是虚构(国潮气泡水/30万人设/访谈播客)，纯Enter不提交 → 换成特斯拉真示例 + 诚实文案 + Enter提交。
- 脱敏裸数极长尾(LLM mop-up，用户选A延后)。
- 手机版：用户明确**不做**(MVP只网页)。
- 延迟优化(可选)。

## 9. 安全/行为约束
- 不打印 API key。破坏性操作前确认。
- 避免 AI 套路审美；产品页守 Digital Blue 无绿。
- **不顺从、要独立思考**(用户多次强调"独立性思考是对我最大的负责")；数据驱动、求证再说、实测定论。
- 命根子=真实/不编/可溯源/脱敏。

*（更细历史在 `C:\Users\lenovo\.claude\projects\D--market-pilot\` 的 jsonl。）*
