# Realtime Persona Resilient Collection State Machine Design

**日期：** 2026-07-28
**状态：** 用户已逐节确认，待文件审阅
**适用范围：** Market Pilot 3.0 REDnote realtime Persona pipeline v2 的下一版本
**真实回归 Run：** `b784d44f-262b-4e1e-8653-bb353c5aa484`

## 1. 目的

本子 SPEC 从第一性原理重新定义 realtime Persona 采集的终止权、Provider 故障恢复、
动态方向替换、软调度阈值、Panel 冻结和公开进度。

它解决的不是某一个 HTTP 状态，而是以下架构错误：

> 单个搜索方向、帖子或评论页的一次外部调用失败，不得拥有终止整个 200 人研究的权力。

新的自动执行边界是：

```text
研究成功结束 = 达到 200，或证据空间真实耗尽
Run 明确终止 = 用户取消，或发生 Market Pilot 内部不变量故障
Run 可恢复暂停 = 发生需要用户处理的全局外部故障
```

只有“达到 200”或“证据空间真实耗尽”属于研究结论。暂时性 Provider 故障是时间状态，
全局外部故障是可恢复的操作状态，二者都不是研究结论。

## 2. 与现有 SPEC 的关系

本设计补充并在冲突处收窄以下文档：

- `2026-07-22-realtime-crawling-pipeline-design.md`
- `2026-07-28-realtime-persona-funnel-scheduler-design.md`
- `2026-07-28-realtime-persona-failure-boundaries-design.md`
- `2026-07-28-realtime-persona-provider-classification-regression-design.md`

继续有效的边界：

- REDnote 是 realtime 采集的唯一真实证据源；
- 只搜索图文帖子；
- 不恢复常规 `fetch_account`；
- 不新增独立二级评论 API；
- 一级评论接口随页返回的回复可以作为同一评论上下文；
- Persona 必须来自可归属的作者帖子或评论表达；
- 动态 Persona 维度由 DeepSeek Planner 根据原始 Query 生成并冻结；
- 每个 Candidate 出现后立即画像和判断；
- 正式 Panel 目标为 200；
- 不使用 Mock、历史库自动补位或模型生成身份凑人数；
- Provider 调用、失败和重试必须可审计、可恢复和幂等；
- `report_ready` 不代表 `sample_target_met`。

被本设计替代的旧边界：

- 重试耗尽的 `provider_unavailable` 不再自动成为 Run-level 永久失败；
- Query Planner 的“整个 Run 一生最多 5 个方向”改为“同时最多 5 个活跃方向”；
- `30` 篇帖子、`30` 分钟、每帖 `5` 页不再是 Run 硬终止条件；
- Provider `unknown` 不再作为任意异常的万能兜底；
- 采集期 provisional Persona 数不得显示为正式 Panel 人数。

## 3. 真实 Run 证据

Run `b784d44f-262b-4e1e-8653-bb353c5aa484`：

- `status=failed`
- `error_code=collection_technical_failure`
- 总运行约 2 分 10 秒；
- Query Planner 生成 5 个合法短关键词；
- d01 成功处理 1 篇帖子及 1 页评论；
- d02 的 `search_posts` 返回 `invalid_response`，被正确局部耗尽；
- d03 成功处理 1 篇帖子及 1 页评论，产生 11 个 provisional Persona；
- d04 的 `search_posts` 连续 4 次 `provider_unavailable`；
- 4 次失败各自在约 1.2–2.3 秒内结束，不是 30 秒 timeout；
- d05 未运行；
- d01 和 d03 仍为 `source_exhausted=false`；
- `safe_source_observation_count=56`；
- Candidate 共 14：
  - accepted 11；
  - ambiguous `invalid_response` 3；
- 正式 Panel、Persona Response 和 Report 均未创建。

因此，失败时仍存在可运行工作：

1. d05 尚未获得首次探测；
2. d01 和 d03 尚未耗尽；
3. 已有 11 个安全 provisional Persona；
4. 只有 d04 当前工作单元发生暂时性失败。

当前代码却执行：

```text
d04 provider_unavailable
→ Collector 顶层 technical_failure
→ collecting Handler StepFailure
→ Worker 永久 failed
```

这证明旧的 Run-level `provider_unavailable` 假设不成立。

## 4. 冻结证据

本 Run 已使用 SQLite online backup 冻结：

- 数据库：
  `collector/.local/frozen-runs/b784d44f-262b-4e1e-8653-bb353c5aa484/study.frozen.db`
- SHA-256：
  `1d0a0ffcc729296a5aab0add18db3b9f2358a4067e4b8580d52f146103483fab`
- SQLite integrity：`ok`
- 大小：`12931072` bytes
- Provider Calls：16
- 文件属性：只读

冻结数据库和 Manifest 不恢复、不修改、不提交。

## 5. 方案比较

### 5.1 方案 A：继续增加局部异常映射

把更多 Provider code 加入 operation-local allowlist，失败后永久跳过当前工作单元。

优点：

- 改动最小；
- 能避免某些单点失败。

缺点：

- Provider 整体短暂故障时会快速耗尽所有工作单元；
- 没有冷却、熔断和未来可用性；
- 仍可能提前生成小样本或失败；
- 每出现一种新异常都要继续打补丁。

### 5.2 方案 B：现有架构内建立韧性状态机

保留 Collector、Worker、SQLite checkpoint 和幂等 Provider ledger，但明确区分：

- 工作单元内容失败；
- 暂时性外部故障；
- 全局外部故障；
- Market Pilot 内部故障。

在 checkpoint 中加入冷却、retry cycle、熔断和动态方向状态。

优点：

- 修复终止权根因；
- 与现有持久化、Worker 和测试结构兼容；
- 崩溃恢复和真实调用审计可继续复用；
- 可以分里程碑实施。

缺点：

- 需要升级 checkpoint、Config Version 和公开进度；
- 必须严格验证跨状态恢复。

### 5.3 方案 C：拆成独立数据库任务队列

每个搜索页、帖子和评论页成为独立任务，可被多个 Worker 并行处理。

优点：

- 长期扩展性和并发能力最好；
- 单任务重试天然隔离。

缺点：

- 需要重写 Worker、调度、Schema、进度和冻结协议；
- 当前故障不要求多 Worker 并发；
- 范围和迁移风险显著过大。

### 5.4 选择

采用方案 B。本子 SPEC 不进行全量任务队列重构。

## 6. 总体组件边界

### 6.1 Provider Client

Provider Client 只负责：

- 发送一次已授权的 HTTP 请求；
- 将已知外部结果分类；
- 写入 Provider Call 和 attempt ledger；
- 返回成功 DTO 或类型化 Provider Failure。

Provider Client 不决定：

- 当前方向是否淘汰；
- Run 是否结束；
- 是否冻结 Panel；
- 是否生成部分报告。

### 6.2 CollectionCheckpoint v4

Checkpoint v4 是采集恢复的唯一持久状态，保存：

- 方向和帖子状态；
- 工作单元 retry cycle；
- `next_retry_at`；
- Provider circuit breaker；
- 动态方向历史；
- provisional Persona；
- Provider/Model 调用计数；
- 安全 Observation 和内容失败计数；
- 采集开始时间和业务结束原因。

### 6.3 Scheduler

Scheduler 保持无副作用，每轮只返回一个明确动作：

- `ExecuteWork`
- `ExpandDirections`
- `RetryLater`
- `TargetReached`
- `EvidenceExhausted`

Scheduler 不调用 Provider、DeepSeek 或 Repository。

### 6.4 Collector

Collector：

1. 恢复并验证 checkpoint；
2. 请求 Scheduler 选择动作；
3. 执行至多一个工作单元或一次批量方向扩展；
4. 即时画像和更新 provisional Persona；
5. 保存 checkpoint；
6. 继续下一轮，或把明确结果交给 Handler。

### 6.5 Worker

Worker：

- 成功工作继续使用既有 stage progression；
- `RetryLater` 保存 `retry_wait` 和 `available_at`，释放执行权；
- 到期后从同一 checkpoint 恢复；
- `action_required` 停止自动调用，等待用户处理；
- 内部不变量失败使用稳定内部错误结束。

Worker 不通过线程长时间 sleep 等待 Provider。

## 7. Provider 失败类型

取消万能 `unknown ProviderError`。外部调用只能产生以下类型化结果。

### 7.1 `content_failure`

适用于当前资源或请求内容不能安全使用，但不证明其他工作单元不可用：

- HTTP 400
- HTTP 404
- HTTP 410
- HTTP 422
- 合法 JSON 但 DTO 结构不符合契约
- 内容身份、帖子类型或归属不一致

属性：

- 非重试；
- 当前工作单元 `exhausted`；
- 不进入 Provider 熔断；
- 继续其他工作。

### 7.2 `transient_failure`

适用于未来可能恢复的外部故障：

- timeout / HTTP 408
- HTTP 429
- HTTP 5xx
- connect failure
- read/write transport failure
- remote/local protocol failure
- 安全分类后的其他 `httpx.TransportError`

属性：

- 当前工作单元 `cooling_down`；
- Scheduler 继续其他 ready 工作；
- 参与 Provider 熔断；
- 不直接结束 Run。

### 7.3 `global_external_failure`

适用于自动重试不会解决的问题：

- HTTP 401/403
- HTTP 402
- 明确的 Provider 账户或真实配额不可用
- 当前产品配置明确启用的 hard budget 已达到

属性：

- 不继续发送外部请求；
- 保留 checkpoint 和已付费资产；
- 进入 `action_required`；
- 用户处理后可从原 checkpoint 手动继续；
- 不冻结 Panel，不生成报告。

本次人工验证 Config 的 Provider/Model budget 继续保持显式近似无上限。

### 7.4 `internal_failure`

适用于 Market Pilot 自身错误：

- 非预期 Python 异常；
- 数据库不变量损坏；
- checkpoint 结构或版本不一致；
- Evidence 跨 Run、跨 Persona 或归属闭环损坏；
- 内部 DTO/状态机不可能状态。

属性：

- 不伪装为 Provider 错误；
- 不局部跳过；
- 使用稳定内部错误码结束；
- 不冻结 Panel，不生成报告。

### 7.5 取消

用户取消保持独立状态：

- 立即停止新调用；
- 已发送调用按现有原子规则结算；
- checkpoint 保留；
- 不冻结 Panel，不生成报告；
- 不转换成失败或证据耗尽。

## 8. 安全可观测性

每个失败 attempt 保存 allowlist 字段：

- failure scope；
- safe subtype，例如：
  - `http_4xx_content`
  - `http_5xx`
  - `rate_limited`
  - `connect_failure`
  - `transport_read`
  - `remote_protocol`
  - `timeout`
- HTTP status category 或 allowlist status code；
- attempt number；
- started/completed time；
- request units；
- retry cycle；
- work unit identity hash。

禁止保存或公开：

- Authorization；
- API key；
- 请求/响应 header 原文；
- 失败响应 body；
- Python exception message 原文；
- Provider URL query string；
- 原始内部 checkpoint。

公开 API 只投影安全业务状态，不暴露 Provider 名称或诊断子类型。

## 9. 工作单元与 retry cycle

工作单元使用稳定业务身份：

```text
search:<direction_id>:<page_no>
post:<post_id>
comments:<post_id>:<page_no>
direction-expansion:<expansion_round>
```

每个 Provider 工作单元持久化：

- `status`: `ready | cooling_down | completed | exhausted`
- `retry_cycle`
- `transient_failure_count`
- `next_retry_at`
- `last_safe_failure_class`

每次 Scheduler 执行 TikHub 工作单元只发送一次 HTTP 请求，不在 Client 内连续快速重打。

call key：

```text
collect:<run>:<work-unit>:cycle:<retry_cycle>:v3
```

规则：

1. 同一 cycle 在崩溃恢复后保持相同 call key；
2. Provider attempt 已结算但 checkpoint 尚未推进时，恢复只重放持久结果；
3. transient failure 被持久化为 cooling 后，下一次授权调用才使用新 cycle；
4. 旧 cycle 永不被覆盖或重新计费；
5. success 将工作单元标记为 `completed`，content failure 将其标记为 `exhausted`；
6. success、content failure 和 global failure 都关闭当前 cycle。

## 10. 退避与 Provider 熔断

### 10.1 工作单元退避

```text
next_retry_at
= now + min(30 秒 × 2^(失败轮次 - 1), 10 分钟)
```

若 429 提供合法、安全且有上限的 `Retry-After`，优先使用它；非法或过大值使用公式。

### 10.2 熔断状态

Provider circuit breaker：

- `closed`
- `open`
- `half_open`

转移：

1. closed 状态下，单个 transient failure 只冷却当前工作；
2. 60 秒内三个不同工作单元发生 transient failure，进入 open；
3. open 期间不发送该 Provider 新请求；
4. 到期后进入 half_open，只允许一个探测请求；
5. 探测成功返回 closed，并清空连续暂时故障；
6. 探测失败重新 open，冷却翻倍，最高 10 分钟；
7. 任意成功调用重置连续故障；
8. content failure 不参与熔断；
9. global external failure 直接进入 action_required，不使用熔断。

熔断窗口、不同工作单元标识、状态和到期时间必须进入 checkpoint。

## 11. 动态方向

### 11.1 数量语义

- 同时最多 5 个活跃方向；
- 整个 Run 的历史方向总数不固定为 5；
- 方向耗尽或低收益淘汰后可以生成替代方向；
- 达到 200 后不再补方向。

### 11.2 初始探测

每个新方向先探测最多 2 篇成功打开的唯一图文帖子：

- 每篇抓取帖子原文；
- 每篇先抓一个一级评论页及随页回复；
- Candidate 立即批量画像并判断；
- 两篇完成后仍为 0 个有效 Persona，方向变为
  `low_yield_exhausted`；
- 搜索无更多合法图文结果，方向变为 `source_exhausted`。

帖子详情或评论页 content failure 不伪造为成功探测；如果方向无法再找到合法图文帖子，
按 source exhausted 结束。

### 11.3 方向补充

只有已耗尽或被淘汰的方向才释放活跃槽位。Panel 未达到 200 且活跃方向少于 5 时，
一次性批量补充所有已释放槽位；`cooling_down` 的方向仍占用活跃槽位，不得被同义方向替换。

动态 Planner 输入：

- 完整原始 Query；
- REDnote 搜索及 Persona 模拟目标；
- 冻结的动态 Persona 维度 Schema；
- 历史所有关键词；
- 每方向聚合 yield；
- 安全耗尽原因；
- 当前 provisional Persona 数和距离 200 的差额。

不输入 Provider 失败 payload 或私有诊断。

输出：

- 1–5 个短 Tag 级中文关键词，数量不超过空缺槽位；
- 内部意图；
- 内部预期信号；
- 初始优先级；
- 或合法的 `no_new_direction`。

Python 必须验证：

- keyword 是短 Tag 组合，不含完整原始 Query；
- 能映射原始研究主题；
- 不加入未证实目标人群条件；
- 不与历史关键词规范化重复；
- direction ID、优先级和字段严格合法；
- 整批原子通过或整批拒绝。

Planner 暂时性失败进入 retry_wait，不能解释为没有新方向。

只有一次成功、合法的 Planner 结果明确 `no_new_direction`，且没有 ready/cooling 工作时，
才能参与 evidence exhausted 判定。

## 12. 方向 ROI

方向质量 ROI：

```text
新增有效唯一 Persona
÷ 已结算且可归属于该方向的 TikHub 工作调用
```

分母包括：

- 成功且返回安全 DTO 的调用；
- content failure 调用。

content failure 会消耗该方向的真实采集机会，因此计入分母。transient failure 不进入方向
质量 ROI，避免把 Provider 故障误判成方向质量差；它仍进入真实调用成本、usage ledger
和熔断指标。

比较必须使用精确有理数交叉乘法，不使用浮点近似。

ROI 相同时：

1. 已成功探测帖子更少；
2. 初始或新增方向优先级更高；
3. direction ID 字典序更稳定。

## 13. 单帖评论调度

每次只抓一页评论，完成后立即画像和判断。

规则：

- 当前页新增 0 个有效 Persona：帖子评论状态 exhausted；
- 累计获得 10 个有效 Persona：soft paused；
- 累计达到 5 页：soft paused；
- Provider `has_more=false`：exhausted；
- content failure：exhausted；
- transient failure：cooling_down；
- global failure：action_required。

soft paused 不是永久停止：

- 优先保证活跃方向和新帖子广度；
- 新方向和新帖子暂时无 ready 工作但仍不足 200 时；
- 可以重新深挖仍有 cursor 且历史有增益的 soft-paused 帖子；
- 每次仍只增加一页；
- 新页 0 增益后永久停止该帖。

不新增独立二级评论接口。只有一级评论调用随页返回的回复进入上下文。

## 14. 软化全局阈值

以下配置不再直接产生 Run 终止：

- `max_posts_per_run=30`
- `collection.time_limit_seconds=1800`
- `max_comment_pages_per_post=5`
- `post_probe_target=10`

新语义：

- 30 篇是首轮广度目标；
- 30 分钟只用于进度/SLA 诊断，不改变业务结果；
- 5 页和 10 人是换帖优先级；
- 未达到 200 且证据仍有未来可用性时继续采集。

未来若产品需要真正的用户预算上限，必须是显式 hard budget，并进入 action_required；
不得伪装成证据耗尽或 report ready。

## 15. 即时 Persona 与正式 Panel

### 15.1 暂定入选

Candidate Evidence Packet 形成后立即批量画像：

- 每个 Candidate 立即接受、拒绝或标记 ambiguous；
- 合格 Persona 立即进入 provisional eligible pool；
- Scheduler 立即看到有效唯一 Persona 数；
- 达到 200 后停止发送新的外部请求。

provisional pool 不是正式 Panel Snapshot。

### 15.2 正式冻结

只在以下业务结果后冻结 Panel：

- target reached；
- evidence exhausted 且实际人数大于 0。

每个 real member 继续满足：

- 本 Run accepted Candidate；
- 同 Run Study Persona Profile；
- Persona Version 一致；
- Evidence 属于本 Run 和本人；
- 动态维度和 evidence refs 合法；
- 目标人群约束已按既有规则验证。

global external failure、internal failure、cancelled 或 action required 时不冻结 Panel。

## 16. Run 结果

### 16.1 达到目标

- actual size = 200；
- `sample_target_met=true`；
- 冻结 Panel；
- 进入回答和报告；
- 达到目标后不再发送 Provider 或 Model 采集调用。

### 16.2 证据耗尽但有 1–199 人

evidence exhausted 必须同时满足：

- 没有 ready 工作；
- 没有 cooling 工作；
- 所有已知帖子和方向 exhausted；
- 没有可恢复的 soft-paused 增益帖子；
- 一次成功合法的 Planner 扩展返回 no new direction。

结果：

- 冻结实际 Panel；
- `sample_target_met=false`；
- 使用实际人数回答和生成报告；
- UI 和报告明确说明证据空间已耗尽及 N/200；
- 不补造 Persona。

### 16.3 证据耗尽且 0 人

- 冻结 0 人空快照；
- `no_valid_persona`；
- 不回答；
- 不生成报告。

### 16.4 Action Required

鉴权、真实配额或显式 hard budget：

- 保持已完成 checkpoint；
- 停止自动调用；
- 不冻结 Panel；
- 不生成报告；
- 所有权验证后允许用户手动恢复；
- 恢复使用相同 Config Version 和 checkpoint v4。

### 16.5 Internal Failure

- 保存最后一个已验证 checkpoint；
- 稳定内部错误码；
- 不冻结 Panel；
- 不生成报告；
- 不自动恢复为新语义。

## 17. 公开进度与 UI

采集阶段：

- 第 3–5 步显示“当前有效 Persona”或“暂定入选人数”；
- 不显示“面板人数”；
- 不把 accepted Candidate、历史 Persona 或全局库数量冒充正式 Panel。

正式 Panel：

- 第 6 步完成后才显示正式 Panel 人数；
- Panel 数来自冻结 Snapshot。

Retry wait：

- 显示“数据源暂时不可用，研究将在稍后继续”；
- 可以显示安全、取整后的预计重试时间；
- Run 仍属于 collecting；
- 不显示 Provider、keyword、HTTP status 或 exception class。

Action required：

- 显示用户可执行的授权、余额或预算处理提示；
- 不自动重试；
- 提供所有权安全、幂等的继续操作。

Report：

- `report_ready` 与 `sample_target_met` 分开；
- actual size 始终来自正式 Panel；
- 受限报告明确显示 N/200 和证据耗尽；
- 报告完成不等于样本目标达成。

## 18. 持久化与版本

- 新 Config Version；
- CollectionCheckpoint schema version 4；
- Provider collection call key v3；
- 旧 Config Version Run 不得使用新 Handler 恢复；
- 旧 checkpoint 不静默迁移；
- 旧失败 Run 和冻结数据库保持只读；
- 新增字段必须严格验证类型、枚举、时间、唯一性和跨字段一致性；
- checkpoint 写入继续服从现有 claim/epoch 所有权；
- progress revision 只在公开事实改变时增加。

## 19. 实施里程碑

### Milestone A：Provider 韧性边界

- 类型化 Provider Failure；
- 安全诊断 subtype；
- TikHub 单次调用；
- retry cycle；
- cooling 和 RetryLater；
- circuit breaker；
- action required；
- Worker 恢复。

### Milestone B：自适应采集

- Checkpoint v4；
- 方向状态；
- 最多 5 个活跃方向；
- 两帖零产出淘汰；
- DeepSeek 批量方向补充；
- soft cap；
- 深挖恢复；
- evidence exhausted。

### Milestone C：正式结果与公开状态

- provisional 与 Panel 分离；
- partial Panel/report；
- `sample_target_met`；
- retry/action-required progress；
- UI 人数和文案修正；
- API 安全投影。

每个 Milestone：

- TDD；
- 聚焦回归；
- 独立 commit；
- 不混入既有 dirty files；
- 不使用 `git add -A`。

全部完成后再开独立审查 Session。

## 20. 验收测试

### 20.1 Provider 和 Worker

- d04 transient failure 后 d05 继续；
- d01/d03 未耗尽时不会因 d04 失败停止；
- 所有工作 cooling 时返回 RetryLater；
- RetryLater 持久化 available_at；
- 冷却到期进入新 cycle；
- 同 cycle 崩溃恢复不重复 HTTP；
- 三个不同工作单元 transient failure 才 open circuit；
- half-open 只允许一个探测；
- success 关闭熔断；
- 400/422 不进入熔断；
- 401/402 进入 action required；
- action required 前的资产保留；
- internal exception 不包装成 Provider Failure；
- 取消优先于 retry、success 和 action-required commit。

### 20.2 动态方向

- 初始最多 5 个方向；
- 两篇零 Persona 的方向淘汰；
- 有产出的方向保留；
- 多个空槽只调用一次 Planner；
- 新方向是短关键词；
- 新方向不能重复历史关键词；
- Planner 临时失败进入 RetryLater；
- 合法 no-new 才参与 evidence exhausted；
- 达到 200 后不调用 Planner。

### 20.3 帖子和评论

- 每页完成后即时画像；
- 0 增益停止当前帖；
- 10 人和 5 页只 soft pause；
- 广度耗尽后能恢复有增益帖子；
- 30 帖和 30 分钟不结束未达标 Run；
- embedded reply 保留 parent comment context；
- 不调用独立二级评论 endpoint。

### 20.4 Panel 和报告

- collecting 期正式 Panel 为 0；
- provisional 数不投影成 Panel；
- 200 人冻结 exact 200；
- 37 人 evidence exhausted 冻结 exact 37；
- 37 人报告显示 37/200 和 sample target false；
- 0 人不回答、不生成报告；
- action required 不冻结 Panel；
- internal failure 不冻结 Panel；
- run-scoped Evidence 闭环继续 fail closed。

### 20.5 公开进度

- retry wait 不显示 failed；
- action required 显示安全处理提示；
- collecting 显示有效 Persona；
- building panel 后才显示 Panel；
- report ready 与 target met 独立；
- DTO 不包含 Provider、keyword、HTTP、异常或内部 checkpoint。

所有自动测试使用 mock、内存或临时数据库，不调用真实 TikHub/DeepSeek，不读取或修改冻结数据库。

## 21. 对抗性审查

### 21.1 Provider 永久离线会不会无限高速请求？

不会。工作单元指数退避、Provider 熔断、half-open 单探测，最大冷却 10 分钟。Run 保持可见
retry wait，用户可以取消。

### 21.2 是否可能永远停在 retry wait？

可能，这是外部 Provider 永久不可用但未出现鉴权/配额明确错误时的真实状态。系统不能把
“未来可能恢复”伪装成“证据已耗尽”。用户可以取消，或等待 Provider 恢复。

### 21.3 动态 Planner 会不会无限生成同义词？

历史关键词严格去重，输出必须映射原始 Query。成功合法的 no-new response 是证据空间耗尽的
必要条件。非法或暂时失败的响应不能充当 no-new。

### 21.4 动态方向是否会放大 DeepSeek 调用？

只在方向槽位出现空缺时批量调用一次，不逐 Persona 调用。Planner 调用和结果进入版本化审计。

### 21.5 transient failure 会不会污染方向 ROI？

不会。暂时性基础设施故障不进入方向质量分母，但其真实调用仍进入 usage ledger 和熔断指标。

### 21.6 新 retry cycle 会不会重复付费？

同 cycle 使用稳定 call key。只有 transient failure 和 cooling 已持久化后，Scheduler 才能授权
新 cycle。每次新 cycle 是明确的新外部尝试，旧结果不被覆盖。

### 21.7 取消 unknown 会不会让程序更容易失败？

会让真正的内部 Bug 更早、更加明确地失败，这是正确行为。外部故障只按 allowlist 分类；内部
异常不能被吞掉后继续污染 Evidence。

### 21.8 软化上限会不会导致单帖或单方向垄断？

不会。两帖广度探测、5 个活跃方向、10 人/5 页 soft pause 和 ROI 调度优先保证分布。只有广度
工作不足且仍未达到 200 时才恢复深挖。

### 21.9 部分报告是否会冒充 200 人结论？

不会。正式 Panel actual size、`sample_target_met`、报告限制和 UI N/200 必须一致。

## 22. 非目标

本子 SPEC 不包含：

- 全量独立任务队列重构；
- 多 Worker 并行采集；
- 新 Provider；
- 视频帖子；
- 独立二级评论 API；
- 恢复常规 `fetch_account`；
- 修改已确认的动态 Persona 维度含义；
- 历史 Persona 自动补位；
- 恢复或修改历史失败 Run；
- 自动发起真实 TikHub/DeepSeek 验证；
- 将真实数据库、Provider payload 或用户文本提交到 Git。

## 23. 完成定义

只有同时满足以下条件，本子 SPEC 才算实施完成：

- 单工作单元暂时失败不再终止 Run；
- 所有 cooling 工作通过 Worker retry wait 恢复；
- 熔断和 retry cycle 具备崩溃恢复测试；
- 动态方向替换实际接入 Collector；
- 30 帖、30 分钟、5 页只作为软调度阈值；
- provisional 和正式 Panel 在 Repository、API 和 UI 中一致分离；
- 1–199 人只在真实 evidence exhausted 后生成受限报告；
- action required 可安全停止并手动继续；
- Provider 和内部错误不再共享 unknown；
- 聚焦与完整无外部调用回归通过；
- 新服务加载新 Config Version；
- 用户从 UI 发起全新真实 Run；
- 真实 Run 达到 200 或以可证明的 evidence exhausted 诚实结束；
- 独立审查 Session 未发现 P1/P2 阻断项；
- 每个里程碑有独立 commit。
