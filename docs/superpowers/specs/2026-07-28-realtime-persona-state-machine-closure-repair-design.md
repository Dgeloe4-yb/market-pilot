# Realtime Persona 状态机闭环修复设计

**日期：** 2026-07-28
**状态：** 子 SPEC 与实施计划均已确认，实施中
**审查基线：** `978063ea0f8efe0aaffb7aee820cdb308c4765f5`
**适用范围：** Market Pilot 3.0 REDnote realtime Persona pipeline 的韧性状态机闭环修复

## 1. 目的

本子 SPEC 修复独立审查在 `978063e` 上确认的六个状态机缺口：

1. collecting envelope 与 Panel 读取契约不一致；
2. 同时最多 5 个活跃方向被错误实现为历史最多 5 个方向；
3. half-open 探针遇内容失败后熔断器悬挂；
4. 内部恢复 action-required 时没有进入新的 retry cycle；
5. Planner 连续返回不合格输出后被错误升级为内部永久失败；
6. 单帖 5 页或 10 Persona 的软暂停没有接入 v4 调度循环。

这些问题会让 Run 在仍有未来可用证据时提前失败、错误耗尽或永久等待。它们全部属于真实 Run 前置门禁。

## 2. 与既有设计的关系

本文件是以下设计的增量修复子 SPEC：

- `2026-07-22-realtime-crawling-pipeline-design.md`
- `2026-07-28-realtime-persona-funnel-scheduler-design.md`
- `2026-07-28-realtime-persona-failure-boundaries-design.md`
- `2026-07-28-realtime-persona-resilient-collection-state-machine-design.md`

冲突时，本文件只在上述六个闭环问题上优先；其余范围继续服从既有子 SPEC。

继续有效的不变边界：

- 只采集 REDnote 图文帖子；
- 不恢复常规 `fetch_account`；
- 不新增独立二级评论 API；
- Candidate 出现后立即画像和判断；
- provisional Persona 与正式 Panel 严格分离；
- 正式目标为 200，达到 200 后停止新的采集调用；
- 不使用 Mock、历史 Persona 或模型虚构身份补足人数；
- 不修改、恢复或读取冻结数据库；
- 自动测试不调用真实 TikHub 或 DeepSeek。

## 3. 核心不变量

任何状态迁移都必须保持：

```text
Run 成功结束 = 达到 200，或证据空间被严格证明已经耗尽
Run 可恢复暂停 = 外部基础设施、Planner 输出或冷却状态仍可能恢复
Run 内部失败 = Market Pilot 自身契约或持久化不变量损坏
```

一次帖子、评论页、搜索页或 Planner 输出失败，不得单独拥有结束整个研究的权力。

## 4. collecting envelope 与 Panel 契约

### 4.1 唯一版本语义

- collecting 外层 envelope 继续使用 `schema_version=3`；
- 内层 `CollectionCheckpoint` 继续使用 `schema_version=4`；
- Handler、screening 与 Panel 必须引用同一个外层版本常量，不得分别硬编码不同版本；
- 本修复不引入无必要的新 checkpoint 版本。

### 4.2 动态方向验证

初始 Query Plan 只冻结初始搜索方向、原始 Query、目标约束和 Persona 维度，不再被当作整个 Run 的完整方向集合。

Panel 读取 collecting checkpoint 时必须验证：

- checkpoint v4 自身结构和跨字段关系合法；
- `direction_history`、`direction_state`、帖子归属和工作单元引用一致；
- 初始 Query Plan 中的方向全部存在于 `direction_history`；
- 初始方向的 ID、keyword 和优先级没有被篡改；
- 动态方向来自已经持久化并通过校验的 Planner 扩展结果；
- 动态方向允许超出初始方向集合，但不得重复 ID 或历史 keyword。

Panel 不得再次用初始方向 ID 集合要求 checkpoint 的完整方向集合完全相等。

## 5. 最多 5 个活跃方向

`max_directions=5` 的唯一业务含义是：

```text
同一时刻 status=active 的方向数量 <= 5
```

规则：

1. 历史方向总数不设为 5；
2. 初始 Planner 生成 1 至 5 个方向；
3. 方向真正耗尽，或只剩可恢复软暂停帖子时，释放一个活跃槽位；
4. 不需要等待其他活跃方向同时耗尽；
5. Panel 未达到 200 且 Planner 未合法声明无新方向时，一次 Planner 调用补满当前所有空槽；
6. `cooling_down` 方向仍占活跃槽位；
7. 所有历史 keyword 永久进入去重输入；
8. 只有成功且合法的 `no_new_direction=true` 才能设置 `planner_exhausted=true`。

方向状态为 `active | soft_paused | exhausted`：

- `active`：仍有即时广度工作或正在 cooling，占用活跃槽位；
- `soft_paused`：当前只剩可恢复的深挖帖子，不占活跃槽位，但仍阻止证据耗尽；
- `exhausted`：搜索源、帖子和所有可恢复深挖工作均已永久结束。

单帖软暂停不直接等于整个方向耗尽。方向进入 `soft_paused` 后可以补入新方向；只有新方向与新帖子都无法继续时，Scheduler 才逐页恢复该方向的历史增益帖子。

## 6. half-open 熔断闭环

熔断器衡量 Provider 可用性，不衡量单条内容质量。

half-open 只允许一个探针，且该探针结束后必须离开 half-open：

| 探针结果 | 当前工作单元 | 熔断器结果 |
| --- | --- | --- |
| 成功 | `completed` | `closed` |
| `content_failure` | `exhausted` | `closed` |
| `transient_failure` | `cooling_down` | 重新 `open` 并增加退避轮次 |
| `global_external_failure` | 保留为可恢复阻塞工作 | 进入内部 `action_required` 流程 |
| Market Pilot 内部异常 | 不伪装成 Provider 失败 | `internal_failure` |

不允许任何分支在一次探针结束后继续保留无法释放的 half-open 状态。

## 7. 内部 action-required 恢复

TikHub 和 DeepSeek 的密钥、账户余额及配额属于 Market Pilot 内部基础设施。普通产品用户不负责修改这些配置，也不承担恢复操作。

### 7.1 产品边界

- 普通用户只看到脱敏状态：“研究服务正在恢复”或“外部研究服务暂时不可用”；
- UI 不要求用户充值 Provider、替换 API key 或判断技术故障；
- 具体 Provider、HTTP 状态和配置诊断只进入内部可观测性；
- 恢复由可信内部恢复入口、运维操作或后台恢复控制器触发。

### 7.2 原子恢复

一次恢复必须在同一数据库事务中：

1. 验证 Run 仍处于 collecting/action-required；
2. 读取并严格验证 collecting envelope 与 checkpoint v4；
3. 找到唯一一个触发当前 action-required 的阻塞工作单元；
4. 将该工作单元的 `retry_cycle` 加 1；
5. 清除其 `next_retry_at` 和旧的安全失败标记，并重新设为可执行；
6. 持久化新 checkpoint；
7. 最后清除 Run 的 action-required 状态并恢复 Step。

如果无法找到唯一阻塞工作、checkpoint 不合法或状态已被其他恢复者推进，整个事务失败，不得部分清除 action-required。

新 cycle 生成新的 call key，因此会发起一次新的、明确授权的外部尝试。旧失败调用和 usage ledger 永久保留，不覆盖、不重新计费。重复恢复请求必须幂等拒绝，不得再次增加 cycle。

## 8. Planner 输出契约恢复

“Planner 输出契约无效”是指 DeepSeek 请求已经返回，但结果不能通过严格 DTO 和业务校验，例如：

- 非 JSON 或截断 JSON；
- 缺少必需字段或字段类型错误；
- keyword 为空、过长或包含完整研究问题；
- 超出当前空槽数量；
- 与历史 keyword 重复；
- 同时返回新方向和 `no_new_direction=true`；
- 动态 Persona 维度或方向字段不符合冻结契约。

它不是违法内容，也不是证据耗尽。

恢复规则：

1. 第一次不合格后，把安全、结构化的校验错误反馈给 Planner；
2. 使用新 retry cycle 和 call key 重新请求；
3. 每个扩展轮次最多连续尝试 3 次；
4. 任意一次返回合格方向后继续采集；
5. 只有合格的 `no_new_direction=true` 才能设置 Planner 耗尽；
6. 连续 3 次仍不合格时进入内部 `action_required`，安全错误码为 `planner_output_invalid`；
7. 此状态不得转换成 `internal_failure`、`evidence_exhausted` 或部分报告；
8. 内部恢复后使用新 cycle 继续原扩展轮次，历史失败记录保持不变。

Planner 输出无效不参与 Provider 可用性熔断；若它恰好是 half-open 探针，传输已经成功，熔断器应关闭，Planner 自身按上述契约恢复。

## 9. 单帖评论软暂停

每页评论完成后立即画像、判断并更新 provisional Persona。以下任一条件触发帖子评论软暂停：

- 累计采集 5 页评论；
- 该帖子累计贡献 10 个有效唯一 Persona。

软暂停必须持久保存：

- 当前 comment cursor；
- 已采集页数；
- 该帖有效唯一 Persona 数；
- 最近一页增益；
- Provider `has_more`；
- 可恢复的软暂停状态。

调度规则：

1. 软暂停后先探索其他活跃方向和新帖子；
2. 某方向只剩软暂停帖子时，方向也进入 `soft_paused` 并释放活跃槽位；
3. 新方向和新帖子暂时没有 ready 工作、Panel 仍小于 200 时，才恢复软暂停帖子；
4. 每次恢复只增加一页，完成后立即重新评估；
5. 多个帖子可恢复时，优先最近一页仍有增益者，同分使用稳定顺序；
6. 新页增益为 0、`has_more=false` 或内容永久不可用时，帖子评论真正 `exhausted`；
7. 5 页和 10 Persona 不是永久上限；
8. 全局硬目标仍然是正式 Panel 达到 200。

## 10. 终止判定

修复后，`EvidenceExhausted` 必须同时满足：

- Panel 未达到 200；
- 没有 ready 工作；
- 没有 cooling 工作；
- 没有 action-required 阻塞工作；
- 没有仍可恢复且历史有增益的软暂停帖子；
- 所有历史方向均真正耗尽；
- 最近一次成功且合法的 Planner 扩展明确返回无新方向。

任何 Planner 非法输出、Provider 暂时故障、half-open 悬挂或未完成的内部恢复，都不能充当证据耗尽证明。

## 11. TDD 验收矩阵

### 11.1 Panel 契约

- outer envelope v3 + checkpoint v4 能通过 screening 和 Panel；
- checkpoint 包含合法动态方向时 Panel 成功；
- 初始方向被篡改、动态方向重复或跨字段引用损坏时 fail closed；
- collecting、screening 和 Panel 使用同一版本常量。

### 11.2 动态方向

- 5 个历史方向已耗尽、`planner_exhausted=false` 时返回 `ExpandDirections`，不是 `EvidenceExhausted`；
- 4 个活跃方向和任意数量历史方向时只补 1 个槽；
- cooling 方向继续占槽；
- 只剩软暂停帖子的方向释放槽位，但仍阻止 evidence exhausted；
- 历史 keyword 重复被拒绝；
- 合法 no-new 之前不能 evidence exhausted。

### 11.3 熔断器

- half-open success 后 closed；
- half-open content failure 后当前工作 exhausted、熔断器 closed；
- half-open transient failure 后重新 open；
- 任一探针结果后均不存在悬挂 half-open；
- content failure 不污染 Provider transient failure 计数。

### 11.4 内部恢复

- action-required 恢复原子增加唯一阻塞工作的 retry cycle；
- 新 cycle 产生新 call key 并真正执行 Provider；
- 旧失败 ledger 不变；
- 重复恢复不重复调用；
- checkpoint 损坏或阻塞工作不唯一时不清除 action-required；
- 公共 DTO 不泄露 Provider、HTTP、key 或内部 checkpoint。

### 11.5 Planner

- 前两次非法输出可由带校验反馈的新 cycle 修复；
- 第三次非法输出进入内部 `planner_output_invalid` action-required；
- 不得落入 Worker `internal_failure`；
- 非法输出不得设置 `planner_exhausted`；
- 内部恢复后能继续同一扩展轮次；
- 合法 no-new 是唯一 Planner 耗尽信号。

### 11.6 评论软暂停

- 第 5 页后有更多评论时进入 soft pause；
- 第 10 个有效 Persona 后进入 soft pause；
- soft pause 保留 cursor 且不等于 exhausted；
- 方向只剩 soft pause 工作时进入 direction `soft_paused`；
- 存在新帖子时不恢复深挖；
- 广度工作耗尽且不足 200 时只恢复一页；
- 恢复页 0 增益后永久结束该帖子；
- 达到 200 后不再恢复或发起新调用。

## 12. 实施与验证边界

实施必须：

- 先编写会失败的聚焦测试，再修改生产代码；
- 按契约闭环、活跃方向、熔断恢复、Planner/评论调度拆分小步验证；
- 只暂存本修复明确修改的文件；
- 不使用 `git add -A`；
- 不覆盖当前工作树其他 tracked/untracked 修改；
- 聚焦回归通过后运行完整无外部调用回归；
- 独立里程碑 commit；
- 真实 TikHub/DeepSeek Run 必须等待代码、回归和独立审查均通过，并再次获得用户确认。

## 13. 非目标

本修复不包含：

- 多 Worker 并行任务队列重构；
- 新 Provider 或视频帖子；
- 独立二级评论抓取；
- 恢复常规 `fetch_account`；
- 普通用户管理 Provider 密钥、余额或配额；
- 修改动态 Persona 维度的既定含义；
- 自动读取、恢复或迁移旧失败 Run；
- 自动发起真实 Provider 验证。

## 14. 完成定义

本修复只有在以下条件全部满足后才算完成：

- 六项审查发现均有先失败后通过的自动化测试；
- Panel 可消费含合法动态方向的 canonical collecting envelope；
- 方向历史不再错误阻止补槽；
- half-open 所有结果均有闭合迁移；
- 内部恢复产生新 retry cycle 且保持账本幂等；
- Planner 非法输出不再伪装成内部失败或证据耗尽；
- 5 页与 10 Persona 软暂停实际进入 v4 调度；
- 聚焦与完整无外部调用回归通过；
- `git diff --check` 通过；
- 独立审查不再发现 P1/P2 阻断项；
- 用户另行确认后，才允许启动全新的真实 Run。
