# Realtime Persona 取消全局 30 分钟截止与跨阶段连续运行设计

**日期：** 2026-08-04

**状态：** 设计已逐项确认，待用户审阅本文

**适用范围：** 从本文锁定基线派生的新建 Realtime Persona Run

**核心决策：** 删除整条 Run 的 30 分钟累计硬截止；保留单次 Provider 超时、有限重试、取消、幂等与审计机制

## 1. 目标

Market Pilot 即将用于真实用户场景。真实 Run 已多次证明：采集能够取得足够帖子、评论和 Candidate，
但整条 Run 到达 1800 秒时，Provider 预留边界仍会抛出 `ProviderBudgetExceeded`，随后被 Worker 的
兜底异常路径写成 `internal_failure`。结果是 Step 3 突然停止，Step 4–8 无法承接。

本子 SPEC 只解决这一类系统性中断：

1. 删除整条 Run 的 30 分钟累计截止；
2. 任一可恢复的单条 Provider、网络或内容异常只能降低覆盖度，不能终止 Run；
3. Step 3 的所有正常出口必须先持久化，再由 Step 4 承接；
4. 达到 200 Persona 时停止新增采集；未达到 200 但来源耗尽时，使用现有真实样本继续；
5. 用户最终得到可追溯报告，前端不展示内部异常或突然变成不可恢复的红色失败。

本设计不承诺伪造样本或结论，也不把真正的数据完整性损坏伪装成成功。它要求的是：只要已有正常
证据链，时间、单次网络波动和局部数据问题不得打断整条研究链路。

## 2. 权威关系与覆盖范围

本设计是对以下既有设计的窄范围补充：

- `2026-07-22-realtime-crawling-pipeline-design.md`；
- `2026-07-28-realtime-persona-failure-boundaries-design.md`；
- `2026-07-28-realtime-persona-resilient-collection-state-machine-design.md`；
- `2026-07-29-realtime-persona-bounded-search-frontier-design.md`；
- `2026-07-29-realtime-persona-state-machine-final-closure-design.md`；
- `2026-07-30-realtime-persona-limit-ready-completion-design.md`。

发生冲突时，本设计仅在“全局 wall-clock 截止、其异常映射和 Step 3 后继”上覆盖旧约定：

- 30 分钟不再是 hard stop、soft stop、Provider admission gate 或 Worker failure trigger；
- 30 分钟不再产生 `time_limit`、`hard_budget`、`internal_failure` 或任何采集终态；
- 单次请求 timeout、Provider retry、circuit breaker、取消、call key、ledger、cache、Checkpoint 和 CAS
  仍然有效；
- 200 人目标、来源耗尽、用户取消和真实数据完整性边界不变。

## 3. 锁定基线

### 3.1 联合代码身份

本项目当前可运行基线不是单独一个 Git commit，而是下列联合身份：

- Worktree：`D:\market pilot\realtime-pipeline.local`
- Branch：`codex/realtime-persona-profile-contract-fix`
- HEAD：`b5d3c694a06576b73905d0aaab35a9507ed36345`
- HEAD 主题：`fix(research): restore persona profile fields and names`
- tracked diff Git blob：`30bdb2b05e8383b95a247bd932da57fae72dd04a`
- cached diff Git blob：`e69de29bb2d1d6434b8b29ae775ad8c2e48c5391`（空）
- tracked 修改：23 个文件
- untracked 文件：2 个
- `collector/integration/local_v5_runtime.py` SHA-256：
  `E298D6F2ADC972113B0D23DCF5FC228F6300B1ABE25D78A3DDE1E15D7C65228D`
- `collector/test_local_v5_runtime.py` SHA-256：
  `E9A9EEA3310EAEF85A96A46800FAFB51727B67214373772AD2A11395AE5A7401`

以上值与 `collector/.local/manual-live/KNOWN_GOOD_RUNTIME.md` 的标记一致。实施前必须再次重算；任何
一项不一致都先停止并说明，不允许通过 reset、clean、checkout 覆盖或删除现有修改来“恢复基线”。

### 3.2 活跃数据身份

- 活跃数据库：
  `D:\market pilot\realtime-pipeline.local\collector\.local\manual-live\study.db`
- 数据库继续作为运行数据，不纳入 Git，不得因本里程碑被清理、覆盖或迁移到另一份临时库。

### 3.3 成功与失败锚点

成功锚点 Run：`7d9efb83-cad9-434e-9699-48e131519077`

- `status=report_ready`
- 480 次 Provider Call，全部 `succeeded`
- 204 条 Candidate
- 正式 Panel `actual_size=200`
- 200 条 Persona Response
- 1 个 Report Version
- Step 3–8 对应的五个后端步骤全部 `completed`

失败锚点 Run：`ff279a65-75e4-4bc8-9c2f-7d6582058749`

- 创建：`2026-08-04T06:07:18.935775Z`
- 失败：`2026-08-04T06:37:20.471560Z`
- 总时长约 30 分 01 秒
- `status=failed`
- `current_step=failed`
- `error_code=internal_failure`
- collecting `attempt_count=5`
- 311 次 Provider Call：306 `succeeded`、5 `technical_failure`
- 数据库已有 250 条 Candidate
- Panel、Response、Report 均为 0

Worker 日志已定位到 Candidate Profiling 的 Provider reservation：全局 30 分钟截止抛出
`ProviderBudgetExceeded("hard run time limit is exhausted")`，再被未知异常兜底映射为
`internal_failure`。这不是前端轮询问题，也不是证据不足。

## 4. 第一性原理不变量

### 4.1 运行时间不是业务完成条件

Wall clock 不能判断“是否已经找到足够证据”，也不能决定“下游是否可以工作”。Run 排队时间、
Step 1–2 时间和 Step 3 时间均不得参与 Provider admission 或采集终止判断。

### 4.2 采集关闭必须是数据状态，不是异常

Collector 退出前必须形成一个持久化、可识别的结果。正常控制流不得依赖从 Provider repository 深处
抛出的异常来猜测下一步。

### 4.3 局部失败不能升级为整条 Run 失败

帖子、评论页、模型批次或某个搜索方向失败时，只能影响对应 work item。系统记录失败、有限重试、
必要时跳过该项，然后继续剩余工作。

### 4.4 先落盘，再交接

Step 3 必须先提交帖子、评论、Candidate、Provider ledger 和最终 Checkpoint，再关闭新增采集并启动
Step 4。Step 4 只读取持久状态，不依赖 Step 3 的内存对象。

### 4.5 跑通优先，但不伪造

允许少量字段缺失、局部 Provider 失败和 Panel 少于 200；不允许生成不存在的账号、证据、Persona 或
观点。内部异常不能泄露为用户可见的原始错误。

## 5. 选定方案

选择“彻底删除全局 Run 截止”，而不是延长时间或在 30 分钟处强制有限完成。

### 5.1 删除的行为

当前实现中的以下语义必须消失：

1. Collector 根据 `started_at + collection.time_limit_seconds` 抛 `_StopCollection("time_limit")`；
2. Provider reservation 根据 `study_runs.created_at + collection.time_limit_seconds` 拒绝 TikHub 或
   DeepSeek 调用；
3. `hard run time limit is exhausted` 作为 `ProviderBudgetExceeded`；
4. Worker 把上述时间边界映射为 `internal_failure`；
5. progress DTO 把 `time_limit` 投影为用户可见的研究停止。

### 5.2 保留的行为

- TikHub 和 DeepSeek 的单次请求 timeout；
- 每个 work item 的有限 retry；
- circuit breaker 与持久 `retry_wait`；
- Provider call ledger、reservation、settlement、call key 与 cache replay；
- 用户取消；
- 唯一 Persona、候选、帖子、评论页去重；
- Panel 目标 200；
- source exhaustion；
- checkpoint/schema/CAS 的真实完整性校验。

### 5.3 配置兼容策略

为避免再次把一个小修复扩散为整套运行版本迁移，本里程碑继续基于锁定的 schema v3 运行路径：

- `time_limit_seconds` 暂时保留为旧配置的兼容读取字段，但运行时不得引用它做 admission、停止、
  状态迁移或进度投影；
- 新 Run 使用新的、不可变的 `config_version` 字符串以区分行为合同，schema 版本和其余参数不变；
- 已冻结的旧 Run 保持只读，不用新 Worker 偷换其配置；
- 完成本里程碑后生成新的 known-good runtime 标记，不覆盖 2026-08-04 的历史标记。

## 6. Step 3 规范化结果与后继

Step 3 只允许下列控制结果：

| 结果 | 条件 | Step 3 | 后继 |
|---|---|---:|---|
| `continue_work` | 仍有 ready work | 保持运行 | 继续调度 |
| `retry_later` | 当前只剩 cooling work | 保持运行 | 到期后恢复 |
| `complete_target` | eligible Panel 达到 200 | 完成 | Step 4 |
| `complete_exhausted` | 来源确定耗尽且已有真实候选 | 完成 | Step 4 |
| `cancelled` | 用户主动取消 | 取消 | 不进入下游 |
| `action_required` | 内部鉴权、余额或 Provider 全局故障无法自动恢复 | 保存现场 | 内部恢复后继续 |
| `fatal_internal` | checkpoint、引用或 CAS 已证明损坏 | fail closed | 内部告警 |

全局时间不在此表中，也不得通过别名重新进入结果集合。

`complete_target` 和 `complete_exhausted` 必须执行同一交接顺序：

```text
完成当前已 dispatch 的调用结算
→ 持久化所有已取得结果
→ 写最终 CollectionCheckpoint
→ 原子完成 collecting step
→ 激活 screening step
```

达到 200 时立即停止创建新工作，但已 dispatch 的调用仍必须完成唯一 settlement；其返回结果若已合法
取得，必须持久化或明确审计为 target closing 后未纳入 Panel，不能成为 orphan。

## 7. 局部异常降级合同

### 7.1 TikHub

- 单个 `search_posts` 失败：有限重试；仍失败则记录该 cursor/work item，继续其他方向；
- 单个 `fetch_post` 失败：有限重试；仍失败则关闭该帖子 work item；
- 单个 `fetch_comments` 失败：有限重试；仍失败则保留已有评论并继续其他帖子；
- 同一个失败 work item 不得 busy-loop，不得重复付费，不得清空其他方向的 frontier。

### 7.2 DeepSeek

- 单个 Candidate Profile 批次失败：有限重试；仍失败则保留原始表达和帖子上下文，进入后续可重试或
  跳过该批次，不删除其他已完成 Candidate；
- 单个 Persona Response 失败：有限重试并记录该 member 的失败，不回滚完整 Panel；
- Report Compose 失败：持久化已完成 Responses，并从同一报告阶段重试，不回到采集阶段。

### 7.3 前端公开状态

- 可恢复 Provider 异常显示“研究正在后台恢复”，不得显示红色“已停止”；
- 内部错误码、HTTP 文本、Provider 名、凭证、余额和调用栈不得进入公开 DTO；
- 页面刷新只读取持久状态，不改变或重新解释 Run；
- `report_ready` 与 `sample_target_met` 独立，Panel 少于 200 仍可发布有限样本报告。

## 8. 防止取消时间上限后无限运行

取消全局 wall-clock 不等于允许无界循环。终止性来自工作图，而不是时间：

- direction、search cursor、post、comment page 和 Candidate batch 均有稳定 work key；
- 每个 work item 只能在有限状态间单向转换；
- retry 次数有限，cooldown 持久化；
- 已处理或已关闭 work item 不得重新入队；
- Planner 新方向必须唯一，最多 5 个 active direction；
- 无 ready/cooling/open work 且 Planner 给出合法 no-new 证明时，来源耗尽；
- 达到 200 时不再创建新 work。

因此，运行可以超过 30 分钟，但不能通过重复 cursor、重复帖子、重复 Candidate 或无休止 retry 无限消耗。

## 9. TDD 与跨阶段回归矩阵

实现前必须先写会失败的测试，随后只写使其通过的最小代码。

### 9.1 时间边界

- fake clock 位于 Run 创建后 31、60、120 分钟，TikHub reservation 仍可正常执行；
- 同样时间点的 DeepSeek Candidate Profile reservation 仍可正常执行；
- config 中存在旧 `time_limit_seconds=1800` 时也不产生任何时间终态；
- 全仓搜索确认生产路径没有 `hard run time limit is exhausted`。

### 9.2 Step 3 局部失败

- search、post、comments、Candidate Profile 各自在有其他 work 时失败，Run 均继续；
- 一个方向失败不关闭其他方向；
- retry exhausted 后 work item 被确定性关闭，不 busy-loop；
- 失败调用只写一次最终 ledger 结果，重启不重复发送。

### 9.3 Step 3 → Step 4

- 199 人且来源耗尽：完成 Step 3，启动 Step 4；
- 第 200 人在边界调用中产生：先持久化，再 `complete_target`；
- 数据库已有 200 人以上：关闭新增采集，Panel 稳定选择 200；
- Worker 在最终 Checkpoint 提交前、提交后、Step 4 激活前分别崩溃，重启后均能幂等承接；
- 不允许出现 collecting 已完成但 screening 永久 queued/缺失的中间态。

### 9.4 Step 4–8

- 有限 Panel 能依次完成 Screening、Panel、Responses、Report；
- 单个 Response 失败不回滚其他成功回答；
- Report 重试不重复生成成功 Response；
- 最终公开 DTO 与前端显示 `report_ready`，样本未达标时只显示诚实限制说明。

### 9.5 真实验证

自动测试全部通过后，另行确认一次真实 TikHub + DeepSeek Case 的调用范围和停止条件。真实验收必须：

1. 使用本 SPEC 派生的新代码身份与同一活跃数据库；
2. 记录新 Run ID；
3. 运行超过 30 分钟时不失败；
4. 到达 Step 8 并生成可读取报告；
5. 保存 Run、Steps、Provider Calls、Candidate、Panel、Responses 和 Report 的只读审计结果；
6. 不用历史 Run、Mock 或手工数据库修补伪造通过。

## 10. 实施边界

本里程碑允许修改：

- 30 分钟 enforcement 的 Collector、repository 和 progress 映射；
- 直接相关的 Worker/Handler 结果承接；
- config compatibility 与新 config version；
- 对应 Python 和前端状态测试；
- 新的 known-good runtime 标记。

本里程碑禁止：

- 重写 Planner、Candidate 通过规则、Persona 动态维度或 Panel 排序算法；
- 恢复 `fetch_account`；
- 新增二级评论独立分页；
- 修改 200 人目标；
- 清理、覆盖或提交活跃数据库和真实抓取数据；
- reset、clean、checkout 覆盖现有 23 个 tracked 修改或 2 个 untracked 文件；
- `git add -A` 或顺手格式化无关文件。

## 11. 验收门禁

本里程碑只有同时满足以下条件才算完成：

1. 全局 30 分钟规则在所有生产调用路径中不再具有运行效果；
2. 超过 30 分钟不会产生 `ProviderBudgetExceeded`、`time_limit` 或 `internal_failure`；
3. 任一局部外部调用失败不会终止整个 Run；
4. Step 3 的每一种规范化退出路径都有 Step 4 或明确恢复状态承接；
5. 新增的跨阶段测试先 RED 后 GREEN；
6. 聚焦 Python、API、Worker、Repository、前端状态测试全部通过；
7. `git diff --check` 通过，且只提交本里程碑明确拥有的文件；
8. 真实 Case 到达 Step 8 并可读取报告；
9. 独立审查无 P0/P1 阻塞；
10. 最终创建独立里程碑 commit，并记录新 HEAD、diff 指纹、数据库路径和成功 Run ID。

## 12. 回滚策略

回滚只允许撤销本里程碑的明确提交，不得 reset 或清理共享工作树。回滚后恢复本文第 3 节联合基线，
并重新核对 HEAD、tracked diff blob 和两个 untracked SHA-256。任何已产生的真实 Run 和 Provider ledger
只读保留，不能通过删除数据库掩盖失败。
