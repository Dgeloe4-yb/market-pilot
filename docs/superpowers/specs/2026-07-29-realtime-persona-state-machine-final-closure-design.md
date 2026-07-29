# Realtime Persona 状态机最终闭环补充设计

**日期：** 2026-07-29
**状态：** 已完成逐项设计确认，等待书面 SPEC 审阅
**适用范围：** `codex/realtime-persona-pipeline` 分支上的 realtime Persona collecting checkpoint v4、Scheduler、Collector 与内部恢复链路

## 1. 背景与优先级

第三轮独立只读复审确认，上一轮状态机修复仍有三个闭环缺口：

1. 从 `soft_paused` 恢复的 comments work 遇到 transient 或 global Provider failure 后，work 已变化但 direction 仍为 `soft_paused`，导致 checkpoint v4 无法持久化；
2. `last_page_gain` 当前记录“已入队 Candidate 数”，不是该评论页最终新增的唯一有效 Persona 数，rejected、ambiguous 和重复 Persona 会被误判为正收益；
3. work key、`work.kind`、direction、post、comment page、Candidate pending payload 和 expansion round 没有经过统一 canonical 交叉验证，损坏引用可能进入 Scheduler 或执行器。

本补充设计只覆盖这三个问题。发生范围冲突时，本设计优先于：

- `2026-07-28-realtime-persona-resilient-collection-state-machine-design.md`；
- `2026-07-28-realtime-persona-state-machine-closure-repair-design.md`。

未被本设计修改的既有合同继续有效。

## 2. 目标

完成以下可验证结果：

- `soft_paused` comments work 的 transient/global failure 可以形成合法、可保存、可重新加载的 checkpoint；
- 一页评论的收益只等于该页最终新增到 Panel 候选集合的唯一 Persona 数；
- 同一评论页所有 Candidate 判断终态前，不得执行下一页；
- 任意损坏或互相矛盾的工作引用在外部调用前 fail closed；
- collecting 仍然只以 `target_reached` 或严格的 `evidence_exhausted` 结束；
- Panel 达到 200 时立即停止；
- 修复不调用真实 TikHub/DeepSeek，不读取冻结数据库。

## 3. 非目标

本设计不：

- 改变 Query Planner、最多五个方向或关键词生成规则；
- 改变 Persona 的证据门槛、动态维度或 Panel 目标 200；
- 恢复 `fetch_account`；
- 新增任务队列、并行 Worker 或新的公开恢复按钮；
- 自动修复损坏 checkpoint；
- 为历史已完成 Run 重算统计；
- 启动新的真实 Run。

## 4. 总体架构约束

保留现有：

- 单 Worker；
- SQLite 持久化；
- outer collecting envelope v3；
- inner collection checkpoint v4；
- 独立的 search、post、comments、candidate-profile 和 direction-expansion work；
- Provider call ledger、call key 与 cache 幂等边界。

本次不新增 checkpoint 顶层版本，也不新增 work status。修复通过以下三个局部合同完成：

1. `soft_paused` 执行失败时同步迁移 work 与 direction；
2. Candidate pending payload 显式记录来源，并由页级结算器决定何时创建下一页；
3. 单一 canonical work parser/validator 统一验证所有工作引用。

## 5. `soft_paused` comments failure 合同

### 5.1 Transient failure

从 `soft_paused` 被 Scheduler 选中的 comments work 遇到 transient failure 时，保存 checkpoint 前必须同时完成：

- 当前 work `status = cooling_down`；
- `retry_cycle += 1`；
- `transient_failure_count += 1`；
- 写入 canonical `next_retry_at`；
- `last_safe_failure_class = transient_failure`；
- 对应 direction history `status = active`；
- 原 direction、post、cursor 和 page 保持不变。

Collector 返回 `retry_later`。冷却结束后重试同一 work，不跳页。

`direction_state.source_exhausted` 仍表达搜索广度来源是否耗尽；它不得被 transient failure 伪造为新的证据结论。

### 5.2 Global external failure

从 `soft_paused` 被选中的 comments work 遇到鉴权、支付/配额或 hard-budget 类 global failure 时，保存 checkpoint 前必须同时完成：

- 当前 work `status = ready`；
- `next_retry_at = None`；
- `last_safe_failure_class = global_external_failure`；
- 对应 direction history `status = active`；
- 原 direction、post、cursor、page 和 retry cycle 保持不变。

Collector 返回 `action_required`。内部恢复服务在同一 CAS 事务中将该 work 的 `retry_cycle` 加一、清除旧 failure 标记，再重试同一页。普通用户不负责填写或修复 TikHub/DeepSeek 的内部配置。

### 5.3 其他失败

- comments content failure：当前页 work 终态为 `exhausted`，不得伪装成 transient/global；
- internal exception：原样上抛为内部失败，不写成 `evidence_exhausted`；
- half-open circuit 的成功、transient、content 和 global 迁移继续遵守既有 circuit 合同。

## 6. 评论页真实收益与结算合同

### 6.1 `last_page_gain` 的唯一语义

`last_page_gain` 只表示：

> 最近一次已完整结算的评论页，最终新增到当前研究 Panel 候选集合的唯一 Persona 数。

当最近一页仍有 `pending_profile` 时，该字段是从 0 开始累积的页内计数器，尚不得作为翻页或停帖依据。只有该页不存在任何未终态 Candidate 后，它才成为最终收益并参与调度。

以下项目均不计入收益：

- 仅创建或入队的 Candidate；
- rejected；
- ambiguous；
- 技术失败；
- 已由其他方向或其他帖子计入的重复 Persona；
- 帖子作者 Persona。

帖子作者仍可成为有效 Persona，并计入该帖与方向的有效 Persona 总数；它只是不属于“评论页收益”。

### 6.2 Candidate 来源

每个非终态 `pending_profile` 必须在既有 direction、post 和 work 引用之外，显式保存：

- `source_kind = post_author | comment_page`；
- `comment_page_no = null | 非负整数`。

约束：

- `post_author` 必须使用 `comment_page_no = null`；
- `comment_page` 必须使用与产生它的 comments work 相同的 page number；
- pending payload、candidate-profile work 和账号之间是一对一关系。

### 6.3 一页评论的生命周期

一页 comments work 成功后必须按以下顺序推进：

1. 持久化本页 source snapshot、observation 和 Candidate 证据；
2. 创建本页 candidate-profile work，并写入显式来源；
3. `comment_pages += 1`，保存下一 cursor/`has_more`；
4. 将 `last_page_gain` 初始化为 `0`；
5. 将当前 comments work 标为 `completed`；
6. 在本页所有 Candidate 终态前，不创建下一页 comments work。

如果本页没有可判断 Candidate，立即以收益 0 结算。

### 6.4 Candidate 终态结算

每个 candidate-profile work 终态时：

- `usable` 且确实新增唯一 Persona：若来源是本评论页，`last_page_gain += 1`；
- rejected、ambiguous、重复 Persona 或技术性 content failure：增益为 0；
- transient/global failure：Candidate 仍未结算，本页继续等待；
- pending payload 的移除、实际增益更新和可能的下一页创建必须在同一个 checkpoint 推进中发生。

现有 Persona/Study Persona upsert 与 Provider ledger 继续提供幂等性。若 Persona 数据已落库但 checkpoint 尚未推进即崩溃，恢复会重放同一 candidate-profile work；checkpoint 中尚未存在 credit，因此只会补记一次收益。若 checkpoint 已推进，则 pending 已移除，不会再次执行。

### 6.5 页完成后的唯一分支

Panel 达到 200 的全局目标检查优先于页级结算：一旦达到 200，立即返回 `target_reached`，不再创建或执行任何采集工作；本页尚未处理的 Candidate 不再需要消耗 Provider 调用。

未达到 200 时，只有本页所有 Candidate 都已终态，才计算下一步：

- `has_more = false`：该帖 comments 结束；
- `last_page_gain = 0`：该帖 comments 结束；
- 达到单帖评论页或 Persona 探测上限：创建现有 `soft_paused` comments work；
- 其他情况：创建下一页 `ready` comments work。

候选中仍有 cooling 或 action-required work 时，不得进入上述分支。

### 6.6 Direction 活跃性

等待本页 Candidate 结算时，candidate-profile work 是其来源 direction 的合法即时工作。Direction 必须保持 `active`，不得因为暂时没有下一页 comments work 而被误写成 `exhausted`。

## 7. Canonical work 引用合同

### 7.1 单一解析入口

新增一个无副作用的 canonical parser，将 work key 转为结构化引用。Scheduler、Collector 和 checkpoint 校验不得继续各自使用不一致的字符串拆分逻辑。

支持的 key 族保持不变：

- `search:{direction_id}:{page_no}`；
- `post:{direction_id}:{post_id}`；
- `comments:{direction_id}:{post_id}:{page_no}`；
- `candidate-profile:{account_fragment}:{sequence}`；
- `direction-expansion:{round}`。

解析失败、负数 page/round/sequence、空引用或多余片段均非法。

### 7.2 全量交叉验证

`CollectionCheckpoint._validate_v4_state()` 必须验证：

- key 族与 `work.kind` 完全匹配；
- search/post/comments 引用的 direction 存在；
- post 存在、只属于一个 direction，且 key direction 与 `post_state.direction_id` 一致；
- comments page 与 `post_state.comment_pages`、cursor、`has_more` 和 work status 的阶段关系一致；
- 每个非终态 candidate-profile work 恰好对应一个 `pending_profile.work_unit_id`；
- 每个 pending payload 恰好对应一个非终态 candidate-profile work；
- pending 账号、direction、post、来源类型和 comment page 一致；
- 同一个 pending 或 work 不得被重复引用；
- direction-expansion key、work kind 和 checkpoint `expansion_round` 的阶段关系一致：已完成或 exhausted 的 round 不得大于 `expansion_round`；最多存在一个非终态 expansion work，且其 round 只能等于 `expansion_round` 或 `expansion_round + 1`；
- active direction 必须至少有一个属于自己的可执行或 cooling search/post/comments/candidate-profile work；
- `soft_paused` direction 仍只能由合法的 `soft_paused` comments work 支撑。

已完成或 exhausted 的历史 work 仍保留审计价值，但其 key/kind 和静态引用同样必须合法。

### 7.3 执行前校验

checkpoint 加载通过后，Collector 在授权 circuit probe 或发起 Provider 调用前，必须再次校验 Scheduler 返回的具体 action：

- work 仍存在且状态可执行；
- structured reference 与 checkpoint 当前状态一致；
- Provider 类型由 canonical work kind 决定；
- 不允许 Scheduler 选择 ghost work 或过期页。

任意失败均为内部 contract failure，外部调用数必须为 0；不得自动改写为另一个帖子、页码或 Candidate。

## 8. 兼容与恢复边界

- 历史已完成 Run 保持只读展示，不重算；
- 旧未完成 checkpoint 若缺少 Candidate 来源关系、包含重叠未结算评论页或无法通过新 canonical 关系校验，则安全拒绝恢复；
- 不对损坏 checkpoint 做推断式迁移；
- 不读取、修改或删除冻结数据库；
- 新真实 Run 仍受独立审查与用户批准门禁约束。

## 9. TDD 验收矩阵

### 9.1 `soft_paused` 恢复

测试必须证明：

- comments transient failure 后 checkpoint 可保存、round-trip，work 为 `cooling_down`、direction 为 `active`；
- comments global failure 后 checkpoint 可保存、round-trip，work 可重试、direction 为 `active`；
- 两类失败都保留原 direction/post/cursor/page；
- 恢复后只重试原工作；
- action-required 内部恢复继续满足完整 CAS。

### 9.2 评论页结算

测试必须覆盖：

- 入队 10 个 Candidate、最终全部 rejected，收益为 0 且该帖停止；
- accepted/rejected/ambiguous/重复 Persona 混合时，只计算实际新增唯一 Persona；
- 作者 Persona 不增加 `last_page_gain`；
- 同页一个 accepted、另一个 cooling 时，不创建或执行下一页；
- Candidate content failure 以增益 0 终态结算，不留下永久 pending；
- 中途 checkpoint round-trip 后不丢失、不重复累计收益；
- 达到 200 后立即停止。

### 9.3 Canonical 引用

逐类构造并拒绝：

- key 与 `work.kind` 不一致；
- ghost direction；
- ghost post 或错误 post 归属；
- comments page 与当前进度不一致；
- candidate-profile work 与 pending payload 不一致、孤儿或重复；
- Candidate 来源 direction/post/page 不一致；
- direction-expansion round 不一致。

每个坏 checkpoint 都必须在 TikHub/DeepSeek 调用前失败，并断言外部调用数为 0。

## 10. 回归、提交与独立审查

实施阶段必须：

1. 每个问题先写失败测试，确认 RED；
2. 只做使该组测试转绿的最小实现；
3. 运行 Collector、Scheduler、Panel、Recovery、Worker 聚焦回归；
4. 运行 `git diff --check`；
5. 只显式暂存本次修改文件，不使用 `git add -A`；
6. 建立独立里程碑 commit；
7. 在全新独立只读工作树中复审该 commit；
8. 复审仍有 P1/P2 时继续修复并重新审查；
9. 只有复审无 P1/P2 且用户另行批准，才允许新的真实 Run。

## 11. 成功判据

本补充设计只有在以下条件全部满足时才算实施完成：

- 三项复审问题均有对应 RED/GREEN 测试；
- 所有目标状态都能通过 checkpoint round-trip；
- 评论页收益严格等于实际新增唯一 Persona；
- 未结算页无法提前翻页；
- 损坏引用无法触发 Provider 调用；
- 聚焦回归通过且没有覆盖既有脏工作树修改；
- 独立只读复审没有 P1/P2；
- 尚未进行任何未经用户批准的真实 Run。
