# Realtime Persona 有限样本闭环与 TikHub 美元硬上限设计

**日期：** 2026-07-30
**状态：** 待用户书面确认
**适用范围：** `codex/realtime-persona-pipeline` 分支的新建 realtime Persona Run
**真实验收 Query：** `我最近想给自己的咖啡店装修，什么风格（颜色/材质/布局）比较受大众喜欢？`

## 1. 目的

本子 SPEC 从第一性原理修复多次真实 Run 暴露的共同故障：前置机制能够触发，但 checkpoint、
Collector、Worker 或下一阶段没有使用同一套终态合同，Run 因而停在第三步、误报
`internal_failure`，或已有真实 Persona 却无法进入 Panel、回答和报告。

本设计的真实验收标准是：

1. 本里程碑全部新真实 TikHub 对外调用的**真实可计费成本**累计不超过 **7.00 美元**；每个可发送
   请求都必须绑定 Provider 官方、机器可验证且不可突破的单请求最高收费合同。Provider 侧账号/项目
   硬封顶若可用，只作为第二道防线，不能替代逐请求上界；
2. 不要求本次 Run 达到 200 Persona；
3. 采集结束时只要至少有 1 个有效 Persona，就必须使用真实有限样本继续完成 Panel、回答和报告；
4. 最终 Run 到达 `report_ready`；`sample_target_met` 独立反映最终 Panel 是否达到 200，不作为本次
   成功门槛；
5. 任一机制触发后都有唯一、可恢复、可测试的后继状态，不再依赖散落的异常分支猜测下一步。

## 2. 权威关系与冲突覆盖

本设计补充并在“显式美元上限及技术受限后的有限样本闭环”上覆盖：

- `2026-07-22-realtime-crawling-pipeline-design.md`；
- `2026-07-28-realtime-persona-funnel-scheduler-design.md` 第 14.4 节：30 帖和 30 分钟不再是
  有限 Panel 的 hard stop；
- `2026-07-28-realtime-persona-resilient-collection-state-machine-design.md` 第 7.3、15–16 节：
  TikHub hard limit 在 N≥1 时改为诚实的有限完成，在 N=0 时仍不生成 Panel；取消语义不变；
- `2026-07-28-realtime-persona-failure-boundaries-design.md` 第 6.4 节：继续禁止把 content failure
  伪装成 evidence exhausted；本设计新增 N≥1 的 technical-limited 后继；
- `2026-07-28-realtime-persona-state-machine-closure-repair-design.md`；
- `2026-07-29-realtime-persona-bounded-search-frontier-design.md` 第 10.3 节；
- `2026-07-29-realtime-persona-state-machine-final-closure-design.md`；
- 所有把 hard budget 一律解释为 `action_required`、禁止有限样本继续的旧约定。

覆盖范围按 provider、stage 与本地排空后的样本区分：TikHub 鉴权、账户、价格或全局故障先禁止新
Admission 并排空已取得证据；最终 eligible N≥1 时可以诚实关闭采集并完成，N=0 时保留 frontier
原位 `action_required`；DeepSeek 在 Candidate、回答或
报告任一阶段不可用时，无论 N 都必须原位 `action_required`。任何故障都不得伪装成
evidence exhausted。

继续有效的核心边界：

- REDnote 是唯一 realtime 真实证据源；
- 只采集图文帖子；
- TikHub 只接收 Planner 生成的短 Tag 级关键词；
- 最多 5 个同时活跃方向；
- 普通路径不调用 `fetch_account`；
- 不新增独立二级评论分页 API；
- 搜索、帖子详情、第一页评论、Candidate 判断保持原子闭环；
- Persona 动态维度保留，缺失维度允许为 `NA`；
- provisional Persona 与正式 Panel 分离；
- 不使用 Mock、历史 Persona、模型生成身份或重复账号补足人数；
- Provider ledger、call key、cache、checkpoint 和 CAS 恢复继续幂等、可审计并 fail closed。

为保证新 checkout、CI 与独立审查可复现，本子 SPEC 是本里程碑的**自包含合同**：上面 11 条就是
从 7 月 22 日设计继续继承的全部有效条款；未在本文件重述的旧条款不构成本次实现或验收的隐藏门禁。
外部原始文档仅作审计来源，读取路径为
`D:\market pilot\docs\superpowers\specs\2026-07-22-realtime-crawling-pipeline-design.md`，审阅时
SHA-256 为 `69999B8B7FD8C683391456B1D57B4B2EF66400C078EA47C51D6792A244F43D39`、894 行；实现、测试和
CI 不依赖该未随当前 worktree 跟踪的文件存在。

## 3. 已确认的真实失败事实

最新代表性失败 Run `4d9954cd-e827-430f-8393-71a6b688cb79` 已经获得：

- 28 个成功处理图文帖子；
- 33 个成功评论页；
- 232 个 Candidate；
- 19 个 accepted Persona；
- 0 个正式 Panel；
- 0 份报告。

它在下一次 Provider reservation 时超过旧的 1800 秒运行上限。`ProviderBudgetExceeded` 从预留
边界原样逃逸，被 Worker 当作未知异常写成 `internal_failure`。这说明问题不是前端轮询，也不是
某一类 Query，而是状态机没有为“停止继续采集、使用现有真实样本进入下游”建立合法状态。

同一 Run 的 212 个 `invalid_response` 也不是 DeepSeek HTTP、JSON 语法或 JSON Schema 失败，
而是模型输出通过 Schema 后又违反本地语义约束：非法 reason code、`NA` 仍带值，或只引用帖子
上下文而没有候选人自己的表达。当前实现把局部坏字段放大成整个人失败。

## 4. 第一性原理不变量

### 4.1 采集与研究完成是两个不同事件

“不能再发新的 TikHub 调用”只关闭采集入口，不等于 Run 失败。已经合法持久化的证据仍然可以：

```text
完成尚未结算的 Candidate 判断
→ 冻结真实有限 Panel
→ 生成 Persona 回答
→ 合成有限样本报告
→ report_ready
```

### 4.2 预算只能在调用前保证

若成本只在 HTTP 返回后记录，就无法保证不超过 7 美元。每个 TikHub 操作必须在网络调用前按
当前冻结价格的最坏成本原子预留；无法证明价格时不得发请求。

### 4.3 一个触发器只能产生一个规范化结果

同一事实不得在不同层被分别解释成 `failed`、`action_required`、`evidence_exhausted` 或
`retry_later`。Collector 产生规范化结果，Worker 只消费该结果，不重新猜测业务含义。

### 4.4 有效 Persona 的最低门槛是自己的有效表达

帖子上下文帮助解释候选人的评论，但不能代替候选人的表达。动态画像字段允许缺失；局部字段无效
不应淘汰整个人。只有缺少候选人自己的非空、非灌水、与研究问题相关的表达，或明确为官方组织，
才淘汰整个 Candidate。

## 5. 选择的架构

保留单 Worker、SQLite、Provider ledger 和现有有界搜索前沿；不引入第二套任务队列。新 Run 使用：

- outer collecting envelope v3；
- inner `CollectionCheckpoint v5`；
- 新的不可变 Config Version；
- 单一 `CollectionOutcome` 合同；
- 单一 TikHub 美元 Admission Ledger；
- 单一 Candidate 字段级语义规范化器。

跨库控制面只新增两个通用 Run-owned source 表：`run_close_intent` 与 `run_abort_intent`；每个 transition
只能有一个事实 owner。所有 authority mutation endpoint 在静态注册表中必须且只能标为
`authority_local` 或 `run_canonical_import`，不得存在 Handler DTO 通用入口或双重归属。

未完成的 v4 Run 不得由 v5 Worker 解释或恢复。历史 Run 只读保留。

## 6. CollectionOutcome 合同

Collector 对 Worker 只允许返回以下结果：

| outcome | 含义 | collecting 是否结束 | 后继 |
|---|---|---:|---|
| `continue_work` | checkpoint 中仍有本轮立即工作 | 否 | 继续同一步 |
| `retry_later` | 只有可恢复 cooling 工作 | 否 | 持久等待后恢复 |
| `action_required` | 内部配置、鉴权、余额、未知价格或全局 Provider 问题 | 否 | 内部修复后 CAS 恢复 |
| `budget_integrity_action_required` | pre-seal 预算 authority 暂不可用，或价格上界被实际结算击穿，7 美元证明尚待内部恢复/对账 | 否 | 全 scope 零 TikHub HTTP；仅从确切 proof/官方账单恢复 |
| `complete_target` | closing 已完成且 eligible total≥200，Panel snapshot 为稳定前 200 人 | 是 | Panel → Answers → Report |
| `complete_exhausted` | 严格证据耗尽且最终 Panel N 为 1..199 | 是 | 有限 Panel → Answers → Report |
| `complete_limited` | 成本或技术限制已诚实关闭采集且最终 Panel N 为 1..199 | 是 | 有限 Panel → Answers → Report |
| `no_valid_persona` | 采集终止且 N=0 | 是 | 诚实失败，不生成伪报告 |
| `fatal_source_technical` | 潜在证据路径因技术/内容失败终结且 N=0 | 是 | 安全技术失败，不冒充证据耗尽 |
| `cancelled` | 用户取消 | 是 | cancelled |
| `fatal_internal` | checkpoint/引用/CAS 不变量损坏 | 是 | internal failure |
| `fatal_budget_integrity` | authority/anchor/proof 已证明不可恢复或官方对账证明累计成本超过 7 美元 | 是 | 安全预算完整性失败，不生成无法证明合规的报告 |

### 6.1 组合阻塞合同

`CollectionOutcome` 是持久事实的确定性投影，不是覆盖前一错误的单槽存储。v5 Run DB 使用
`blocking_obligation` 保存所有同时存在的完成阻塞项，至少包含稳定 obligation ID、run/stage、kind、
safe action code、source event/work/batch ID、recovery generation、input/state digest、priority、
`open | resolved | superseded | failed`、可选的 kind-specific phase、created/resolved/failed sequence。预算相关
obligation 必须区分两个 kind，不能把“账单 shortfall”与“暂时读不到 authority 原件”塞进同一 phase：

- `budget_reconciliation` 的 open phase 只能是
  `shortfall_open | reconciled_pending_disposition | recovery_probe_open`，且只能通过第 8 节规范 authority
  event/Run importer CAS 转换；
- `budget_authority_recovery` 的 open phase 只能是 `authority_unavailable_open`。它是唯一允许由 Run DB
  在没有新 authority event 时本地创建的预算类 obligation，因为触发事实正是 activation 已固定的 authority/
  anchor 原件暂不可访问；但它只允许发生在第 8.2 节 `completion_source_admission=open` 的 **pre-seal**
  阶段。创建它的同一 Run DB 事务必须写不可变 `authority_recovery_intent` 与第 8.2 节
  canonical Run-fact provenance；稳定
  `authority_recovery_obligation_id=H("budget_authority_recovery_obligation:v1" | scope_id | run_id |
  activation_id | authority_database_instance/path_digest | last_trusted_anchor_sequence/digest |
  checkpoint_version/digest | recovery_generation | safe_failure_class)`，
  `authority_recovery_intent_id=H("budget_authority_recovery_intent:v1" |
  authority_recovery_obligation_id | checkpoint_version/digest |
  safe_failure_class)`。它不声明 authority 已发生任何新事实，
  不允许普通 Worker、页面刷新、换路径、换副本或新 Run 解决。`completion_source_admission=sealed` 后，
  trigger 必须拒绝新 `budget_authority_recovery` 与新 `authority_recovery_intent`；已有 recovery saga 必须在
  seal 前完整走到 authority final confirmation，不能一边 recovery、一边签 completion proof。

若 authority 在 `completion_source_admission=sealed` 后暂不可访问，Run DB 只能写/更新本地、可重放且不属于
`blocking_obligation` 的 `post_seal_authority_retry`，其 kind 精确为
`terminal_control_import | completion_barrier_import | budget_proof_read_import | terminal_release`，并绑定 activation、既有 canonical
source/proof/release ID、来源准入 seal digest、最后可信 anchor 及有限 backoff。它不创建新的 Run→authority
业务 source，不声明 authority 新事实，也不递增 recovery generation：authority 恢复后，只能幂等导入已经存在
的 post-barrier abort/completion-barrier source、补锚/读取并导入已经提交的 proof batch，或执行既有 canonical terminal receipt
的唯一 release importer。若 authority 已是 `completion_sealed`，更严格地只允许：（a）原 proof batch 的
补锚/读取与 Run import；（b）把 **该 v8 proof 已明确绑定**、已补锚的
`run_abort_requested`/`run_completion_barrier_imported` event/projection 以 authority 零写的 ID-only importer
补导入 Run DB；（c）既有 canonical terminal receipt 的唯一 release。三类补导都只能追加缺失的 Run-local
ack/proof projection，必须重验 proof ID、event/projection digest、terminal-control set、barrier consumption head、
activation 与 scope integrity seal，并使用 checkpoint CAS；不得创建或改写任何 authority event/projection、
recovery obligation/event、重新结算、重开 gate 或重签 proof。原 instance/chain/
anchor 恢复后与绑定身份不一致时转 `fatal_budget_integrity`，不得用新的 recovery saga 绕过旧 seal。

原 authority instance/chain/anchor 恢复可访问后，内部 owner 必须先在同一 `authority-anchor.lock` 内执行标准
gap reconciliation：intent 保存的 `last_trusted_anchor_sequence/digest` 称为 basis anchor；当前 authority/anchor
只允许处于以下三态之一：（a）authority DB head 与 anchor 均和 basis 完全相等；（b）authority DB 恰好领先
basis **一个**完整、连续、可重算且尚未补锚的原子 event batch；（c）authority DB head 与 anchor 均已位于
basis 的唯一、完整、已补锚直接后继 batch，且 `budget_authority_access_recovered` 尚不存在。状态（b）必须先按
第 8.4 节把该唯一 batch 补锚，再以同一个稳定 gap batch identity 进入状态（c）；若在 anchor replace 后、
recovered event 前崩溃，重启严格识别状态（c）并复用该 identity继续，不得再次补锚或转 fatal。补锚后的 head
可以作为 basis 的已验证直接后继，而不是要求与旧 basis 仍逐字节相等。领先两个 batch、非连续
sequence、部分 batch、batch digest 不符、anchor 已是另一分支或 basis 不是当前 head 的直接已验证祖先，均进入
`fatal_budget_integrity`，不得猜测或跳过事件。

完成上述唯一顺序后，authority 才按第 8.2 节从 canonical Run DB 回读上述 intent，重新验证同一
instance/path/chain、basis anchor、可选 gap batch identity/digest、恢复后的 head 与 active activation，再追加并补锚
唯一 `budget_authority_access_recovered` event。该 event 必须同时绑定 basis anchor、恢复后的 pre-recovery head、
可选 gap batch ID/digest（无则为 `NONE`）及 recovery intent/commit ID，证明没有把未经验证的 batch 当作恢复前驱。
Run importer 导入该 event 后，在同一 Run DB 事务把对应 obligation
`open(authority_unavailable_open)→resolved` 并写 `budget_obligation_transition_receipt`；随后必须完整走
transition ack→Run ack import/final receipt→authority final confirmation，才能视为历史已闭合并参与
`no_attempts` proof。若原件或链已证明不一致/不可恢复，只能进入 `fatal_budget_integrity`，不得伪造 recovered
event。相同机制 identity 有唯一约束；除这一明确的本地检测 kind 外，authority 触发的 scope/run event 仍必须
先幂等导入，再在同一个 Run DB 事务创建对应 obligation。

每个机制只创建、解决或 supersede 自己的 obligation，不能覆盖或清空其他项。恢复 CAS 必须验证该项
ID、旧状态/phase、source digest 与 generation；完成后重新按第 9 节优先级投影当前 outcome。比如货币
对账只把 budget obligation 标为 pending disposition；稳定 disposition 才解决它或原子替换成 recovery
obligation。即使最终解决 budget 项，若 model obligation 仍 open，Run 继续 `action_required`；target override 只
supersede 已不再影响前 200 的 Candidate-stage obligation，绝不能清除 budget、Response 或 Report
obligation。公开 DTO 只显示最高优先级安全摘要，内部仍保留完整集合。

`failed` 是不可逆的终态：必须绑定稳定 `failed_sequence`、source event digest 与 failure reason，且只能由
与该 obligation identity 完全匹配的 fatal terminal receipt 或 release 消费。它不能被 resolve、supersede、
target override、普通 recovery 或成功 probe 清除；存在任一 failed obligation 时，成功 `complete_step`、
Panel、Responses 与 Report 全部 fail closed，只允许进入相匹配的失败终态。

`complete_step` 要求不存在任何 open 或 failed completion-blocking obligation；被 target 明确 supersede 的额外
Candidate work 必须已终态，不能靠隐藏 obligation 越过。未知 kind、同 identity 内容冲突或投影与集合
不一致一律 fail closed。Worker 不得根据异常类、旧 step status 或公开文案二次推断 outcome。所有
分支必须穷举；新增结果或 obligation kind 而未更新 Worker 时，静态测试和运行时校验都 fail closed。
`run_close_intent`/`run_abort_intent` 只记录控制意图与网络 cutoff 握手，不解决任何 budget/model/fatal/
Response/Report obligation；本地 intent commit 只禁止 cooperative Scheduler 创建新工作，真正的 TikHub
网络 cutoff 是对应 authority fence/abort event 补锚。

## 7. 机制到后继状态的唯一迁移表

| 触发事实 | 允许新的 TikHub 调用 | checkpoint 事实 | Collector outcome | Worker 后继 |
|---|---:|---|---|---|
| provisional eligible 达到 200 | 否 | `run_close_intent(target_reached)`→authority 永久 fence→Run ack/closing | 屏障完成后 `complete_target` | 从 `eligibility_commit_sequence` 冻结前 200 |
| 严格 evidence exhausted，排空后 N≥1 | 否 | `run_close_intent(evidence_exhausted)`→authority 永久 fence→Run ack/closing | 重新判定目标后 `complete_target` 或 `complete_exhausted` | 冻结稳定 Panel snapshot |
| 严格 evidence exhausted，排空后 N=0 | 否 | 同一 canonical close intent/ack，屏障后 closed | `no_valid_persona` | 诚实无有效样本，不生成报告 |
| 下一 TikHub 调用会超过 $7，N≥1 或仍有待结算 Candidate | 否 | authority 永久 fence；Run 投影 `intake=closing,tikhub_cost_cap` | 重新判定目标后 `complete_target` 或 `complete_limited` | 冻结稳定 Panel snapshot |
| 下一 TikHub 调用会超过 $7，排空后 N=0 | 否 | 同上 | `no_valid_persona` | 诚实失败，不生成报告 |
| `settlement_decision(shortfall)`，仍有已取得/local Candidate 待结算 | 否 | 同 event 原子写 `reconciliation_fenced`、cutoff/episode/shortfall 与 scope `reconciliation_required`；Run `budget_reconciliation_draining` | 仅本地 `continue_work` / `retry_later` | 排空但不得 complete |
| 上述排空完成，官方账单/修正价格尚未对账 | 否 | 保留 decision/episode、原 frontier、run-local snapshot 与 open budget obligation | `budget_integrity_action_required` | 内部对账；普通用户不提供 key/账单 |
| 官方 billing-final 证据证明累计值≤$7，排空后稳定 N≥1 | 否 | `budget_reconciled` 只记录货币结果并保持 reconciliation blocker；Run 固定 drain/eligible digest 后，authority disposition 原子换成 permanent-close blocker，transition ack→Run final receipt→authority final confirmation 后 closing | 重判后 `complete_target` 或 `complete_limited` | 有限/目标 Panel → 报告 |
| 官方对账证明累计值≤$7，排空后稳定 N=0，且新的不可突破单请求最高收费合同已生效、下一最坏成本仍有额度 | 否，直到 disposition/obligation transition ack、Run 最终导入回执及 authority 单向确认全部持久化，再由 owner-safe probe 证明 availability healthy | `budget_reconciled` 后由不可变 disposition 把 reconciliation blocker 原子换成 recovery-probe provisional blocker，并把旧 budget obligation 原子替换为新 recovery obligation；完整 blocker 集合仍保留 | disposition 完成前 `budget_integrity_action_required`；之后 `retry_later`；probe healthy、最终导入确认已锚定且集合清空后才 `continue_work` | 只恢复原 work并按新证明签发一次 probe；probe 只解决自己的 blocker/obligation，旧 certified maximum 不得复用 |
| 官方对账可证明累计值≤$7，排空后稳定 N=0 且下一调用已无额度 | 否 | 同一 disposition 原子换成 permanent-close blocker；transition ack→Run final receipt→authority final confirmation 后 closing | `no_valid_persona` | 诚实失败 |
| 官方对账证明累计值>$7，或已确认 authority/anchor/proof 信任链不可恢复 | 否 | authority 追加 `budget_integrity_failed`；所有相关 Run 永久 fence | `fatal_budget_integrity` | N 无关的安全失败，不得 complete_limited |
| authority/anchor 在 `completion_source_admission=open` 时暂时缺失或不可访问，但尚可恢复原件 | 否 | 原 gate/claim 不变；本地创建唯一 `budget_authority_recovery(authority_unavailable_open)` obligation/intent，不伪造 authority event | `budget_integrity_action_required` | 同一 instance/chain 恢复后由 authority canonical 回读 intent，追加 recovery event，并走完整 transition ack/final-confirm 后 CAS 继续；未完全闭合不得 seal |
| authority/anchor 在 Run 来源准入已 seal、但 authority completion proof 尚未 seal 时暂不可访问 | 否 | 不创建 recovery obligation/intent；仅持久化绑定既有 post-barrier abort/barrier source 的 `post_seal_authority_retry` | `retry_later` | 恢复后只幂等 import 既有 terminal-control/barrier source并继续原 proof signer；身份漂移则 budget-integrity fatal |
| authority/anchor 在 `completion_sealed` 后暂不可访问 | 否 | 不创建任何新 recovery source/event；仅保留绑定既有 proof/predecessor-ack/release ID 的本地 retry | `retry_later` | 恢复后只补锚/读取/导入原 proof、authority 零写补导 proof 已绑定的 barrier/abort Run ack，或执行唯一 terminal release；禁止重签 proof、重开 gate与新 recovery saga |
| authority 恰好领先 anchor 一个完整、可验证的原子 event batch，或 proof 已签发但 Run 尚未导入 | 否，修复完成前 | 只补锚原 batch / 补导入原 proof | `retry_later` | 幂等 importer 后回到原 closing |
| authority/anchor digest mismatch、回退、领先不止一个 batch、尾部不是完整 batch，或 Run proof tuple 与已锚链冲突 | 否 | 保留取证，禁止自动选边/修补 | `fatal_budget_integrity` | 预算完整性失败，不进入 Panel |
| TikHub 鉴权/账户/未知价格/全局故障，尚有本地/已 admission 证据待结算 | 否 | authority 临时 fence；Run 投影 `provider_pause_draining`，原 TikHub frontier 不变 | `continue_work` / `retry_later` | 先排空本地 Candidate，再按最终 N 决定 |
| TikHub 不可用的本地排空结束，N≥1 | 否 | `run_close_intent(tikhub_unavailable_drained_with_eligible)` 把临时 fence 升级为永久并回 ack | 重新判定目标后 `complete_target` 或 `complete_limited` | 进入真实 Panel |
| TikHub 不可用的本地排空结束，N=0 | 否，直到内部恢复、availability-healthy probe 且完整 blocker 集合为空 | 保留原 TikHub frontier、provider blocker 与安全 action code | `action_required` | 内部修复只重新武装原 work；probe 解决自己的 blocker后，由 authority 投影完整集合并决定 reopen 或 retained |
| 帖数/30 分钟软阈值 | 是 | 仅调度/观测元数据 | `continue_work` | 不终止研究 |
| TikHub 可恢复 transient | 仅其他安全工作 | 原 work cooling，retry cycle 稳定 | `retry_later` 或 `continue_work` | 冷却后同 key 恢复 |
| TikHub circuit open/half-open 非 owner | 否 | authority provisional fence；持久 circuit/next probe/owner lease | `retry_later` | 到期仅一个原 work作为付费 probe；availability healthy 只解决 own blocker，完整 blocker 集合为空才 owner-safe reopen |
| DeepSeek transient（任一阶段） | 不影响 TikHub gate | 原模型 work cooling | `retry_later` | 冷却后重试原模型 work |
| DeepSeek circuit open/half-open 非 owner | collecting 时否；下游无 TikHub work | 持久 circuit、当前 model-stage gate 与 model blocker；collecting 的 authority fence 保持 | `retry_later` | 到期仅一个原模型 work probe；availability healthy 后仍须完成 successor 持久化与 authority ack，且其他 blocker 不得被清除 |
| DeepSeek 鉴权/账户/全局故障（任一阶段） | collecting 时 authority 临时 fence；下游本来即无 TikHub | 保存原模型 work、frontier、model blocker 与安全 action code | `action_required` | 只恢复原 Candidate/Answer/Report；collecting 由 authority resolve-own-blocker 后按完整集合决定 reopen 或 retained，不得跳阶段 |
| Candidate gate 已 paused/action-required，但合法 in-flight success 令 N 达 200 | 否 | 写 `run_close_intent(close_kind=target_reached)`；provisional fence 升级为 permanent target fence | `continue_work`，屏障后 `complete_target` | target override CAS 关闭 gate、supersede 对应 Candidate obligation、终态化非必要 work |
| 单个 search/post/comments 内容失败 | 是 | 当前 work 终态并保留 `content_failure` 原因 | `continue_work` | 不终止 Run，也不计 source exhausted |
| 无可执行工作且至少一个潜在证据路径因 content/technical failure 终结，排空后 N≥1 | 否 | `run_close_intent(source_technical_limit)`→authority 永久 fence→Run ack/closing | 重新判定目标后 `complete_target` 或 `complete_limited` | 技术受限 Panel 或 target 报告 |
| 同上且排空后 N=0 | 否 | 同一 canonical close intent/ack；Run closing 后保留失败 frontier 审计 | `fatal_source_technical` | 诚实技术失败，不生成报告；不得声称可自动恢复 |
| 单个 Candidate 局部字段非法 | 不相关 | 坏字段转安全 `NA` | `continue_work` | 继续结算 Candidate |
| Run DB 可持久化的 checkpoint/CAS/引用不变量破坏 | 否 | 写 `run_abort_intent(local_fatal)`；authority abort ack 后 draining | `fatal_internal` | internal failure；不自动修补 |
| Run DB 已损坏到不能可信写 intent | 否 | authority-owned emergency safety fence；active slot 保留 | `fatal_internal` | 内部取证/恢复；不得伪造 terminal/release |
| 用户取消 | 否 | 写 `run_abort_intent(user_cancel)`；按当前 gate/seal abort 或 local-only | `cancelled` | 不进 Panel；Provider work 终态后 release |

`evidence_exhausted` 只允许所有潜在证据路径以真实 source exhaustion 结束，且不存在任何可能隐藏
证据的 content/technical failure。`30` 篇帖子和 `30` 分钟不再拥有业务终止权。若未来新增任何
hard limit，必须先加入本表、按 provider + stage + N 定义后继路径并写失败测试，才允许接入生产配置。

永久状态改变按触发事实的数据库所有权分流，不能让 Handler 自选入口：

- authority-owned：`tikhub_cost_cap`、shortfall/reconciliation/budget-integrity、TikHub credential/pricing/
  account/provider availability、TikHub circuit/token/lease、authority chain/anchor/scope integrity 与
  completion seal。authority 只依据自己的 ledger/event chain 在同一锁事务产生 fence/blocker/seal，随后
  单向投影到 Run DB；不得反过来要求 Run DTO 证明这些事实；
- Run-owned：`target_reached`、`evidence_exhausted`、`source_technical_limit`、TikHub provisional pause 排空后
  `N>=1` 的永久 `tikhub_unavailable` 决定、未来显式启用的 hard wall-time、用户取消，以及 completion seal 前
  可安全处理的本地 fatal。它们分别通过第 8.2 节 canonical `run_close_intent` 或 `run_abort_intent` 导入，
  不得直接调用 authority 写 `run_fenced`/`run_abort_requested`；
- collecting 的 DeepSeek pause/recovery、预算 disposition、authority recovery 继续使用各自
  专用 canonical intent/receipt；completion seal 后的取消或不破坏 proof 的下游本地 fatal 只走第 9 节
  proof-preserving Run-local CAS，不再创建 authority abort。若 seal 后仍发现 dispatchable TikHub attempt，属于
  proof/invariant 损坏而不是普通本地取消。
- terminal release 的唯一 owner class 是 `run_canonical_import`：authority release endpoint 只能由 canonical
  `run_terminal_receipt` ID 驱动，不存在 authority-local release 旁路；静态注册表要求全系统恰好一个
  release mutation endpoint，并验证其 owner class 与 source rows。

### 7.1 正交状态与固定优先级

实现不得再用一个 `status` 覆盖另一机制。以下维度分别持久化并由 projection 组合：Run lifecycle；
run admission gate + abort epoch；scope integrity + blocking obligations；circuit state；attempt 的
reservation/send/settlement state；stage/checkpoint state。它们的冲突优先级固定为：

1. authority chain/anchor 或 spend-guard proof 不可信：所有发送 fail closed；
2. `run_abort_requested`：禁止尚未 `dispatch_started` 的发送，但不丢弃此前已 send-committed 的账务；
3. 每个已 send-committed attempt 必须完成唯一 `settlement_decision`，取消不能吞掉迟到结算；
4. shortfall/budget obligation 可与 cancelled 并存，阻止 completion/release，但不覆盖公开取消状态；
5. circuit outcome 只能改变自己的维度，不能清除 abort、budget block、永久 fence 或 completion seal；
6. 只有前五项均允许时，normal Worker 才能 advance step。

所有 Gateway、恢复器、Collector、Worker 与 Repository 都必须按此顺序使用同一 projection；任何组合
没有列出唯一后继就 fail closed，并由状态组合测试阻止上线。
每次启动恢复和每次选择 TikHub work 前，先扫描当前 activation 已提交但尚未 ack 的 close/abort intent；
存在时不得领取或创建新工作，只能接管同一 source ID 的 canonical import。此规则负责 cooperative 停调度，
Gateway 仍只以 authority 已补锚的 fence/abort 为 socket-send 截止事实。

## 8. TikHub 7 美元 Admission Ledger

### 8.1 配置与价格快照

7 美元是本里程碑的累计上限，不是“每个 Run 各 7 美元”。零成本 preflight 在启动 API/Worker 前
创建一个**固定预算权威库** `live-budget-authority.sqlite`，它位于本里程碑 manifest 冻结的 canonical
绝对路径，不属于任何单 Run 目录。Run 数据库只引用它，不能自称预算权威；所有 TikHub transport
只能由持有该 authority 的 Admission Gateway 内部发起。

authority 创建稳定、不可重置的 `live_budget_scope_id`、`database_instance_id` 与单调 reservation
sequence。scope 还持久化 `scope_lifecycle=open | permanently_closed` 和
`scope_integrity=verified | reconciliation_required | failed`；初始只能是 `open/verified`。scope 的 ID、
cap 和 currency 永不改变。lifecycle 只允许 `open→permanently_closed`；integrity 只允许以下由规范
authority 事件驱动的状态图迁移：`verified --settlement_decision(shortfall)→ reconciliation_required`、
`reconciliation_required --budget_reconciled→ verified`，以及
`verified|reconciliation_required --budget_integrity_failed→ failed`。`failed` 为终态；同一规范事件的
幂等重放不产生新迁移。SQLite trigger/事件投影拒绝任何其他边、UPDATE 绕过或不带规范事件的状态
变化。首个 shortfall 的 canonical `settlement_decision` 在同一 authority 事务创建 stable
reconciliation episode、attempt 级 shortfall row 与不可变 cutoff，并执行第一条迁移；同一 episode 后续
不同 attempt 的 shortfall 仍由各自唯一 `settlement_decision(shortfall)` 原子追加投影，保持
`reconciliation_required→reconciliation_required`，不是新的状态迁移，也不能被误当成首事件重放。
每个 episode 同时最多一个 open，完整 shortfall set 必须先封口再对账。唯一成本口径为：

```text
effective_committed_upper_bound_microusd
= SUM(immutable reservation.reserved_cost_upper_bound_microusd)
+ SUM(immutable reconciliation_adjustment.adjustment_delta_microusd)
```

两类加数都只能追加、不得 update/delete 或为负；下文的 scope committed total、余额、proof 与公开
成本摘要均指该 `effective_committed`，不能退回只求 reservation 和。run-local committed 同理按
run allocation 汇总 reservation 与 adjustment。之后的烟雾、正式 Run、失败重跑、timeout 和 retry
可使用不同 run_id，但必须**串行**绑定同一 authority/scope；同一时刻只允许一个 nonterminal active
Run。重新生成 manifest、改变 run nonce、清空页面、复制 Run DB 或重启服务都不能重置已承诺成本。

manifest 同时冻结 authority 的 canonical absolute path 与 database instance ID。不同路径、不同
instance、重新初始化已有 scope、打开 authority 副本或传入不同 cap 必须在零 HTTP 处失败。首次
付费 reservation 后禁止迁移 authority；authority 丢失、损坏、scope 不一致或无法证明完整性时，
一律视为剩余额度不可证明并 fail closed。不得用 `ATTACH` 拼接预算，也不得让 Run DB 的副本签发
reservation。

authority 使用统一 append-only `budget_authority_event` 的全局单调 sequence 与 hash chain；scope
创建、独立 preflight/recovery pricing version、reservation、dispatch authorization/claim、
`dispatch_started`、canonical settlement decision、run activation/release、run admission fence/reopen、
run abort、budget authority access recovery、budget obligation transition ack/final import confirmation、
reconciliation disposition 和 budget recovery result
和 scope closure 全部是链上事件。可查询的 reservation、adjustment、attempt、gate、pricing 与
settlement 表只是同一 SQLite 事务内更新的投影，必须能从事件链校验。

`reconciliation_adjustment` 是一次 reconciliation 结果 payload 内的 append-only 证据行和查询投影，
**不是独立的 authority chain event**。一次 episode 无论包含多少 adjustment row，只能追加一个 canonical
结果事件：成功为 `budget_reconciled`，失败为 `budget_integrity_failed`；该唯一事件 payload 必须覆盖
全部 adjustment 的有序集合、逐行 digest、集合 digest、官方 statement/cutoff、effective committed
before/after，以及第 8.3 节定义的 `ordered_mapping_evidence_core_digest_set`/集合 digest。每个当前 statement
中的 attempt 恰好贡献一个预先可计算的 canonical-mapping core（首次出现）或 observation core（历史已存在）；
两类 core 都明确排除 reconciliation result event sequence/digest、batch ID/digest、查询 projection row digest
及任何后写元数据。result event 不能反向覆盖保存了自身 event digest 的完整 mapping projection。多 adjustment reconciliation 的全局 event sequence 只推进一次，
不得先写 adjustment event、再写 result event，也不得为每一行推进 sequence。第 8 节在 result 之后为
跨 DB transition ack、稳定 disposition 与 recovery 追加的独立协议事件各自正常推进 sequence；它们不含
adjustment/pricing result，也不构成第二个 reconciliation result event。
同理，由该 reconciliation 生成的 corrected pricing version 也是同一 result payload/投影，不是独立
pricing event；只有对账事务之外、经 owner-safe preflight/recovery 建立的新 pricing version 才单独入链。
一个 authority SQLite 事务可以因同一状态迁移原子追加一个或多个 chain event，但必须在该事务中同时
写入且只写入一个不可变 `budget_authority_event_batch`。每个 event 在 payload/digest 中绑定由 canonical
operation identity 预先确定的 `batch_operation_id`、`batch_index` 与 `batch_count`；事务末尾的 batch row
再保存稳定
`batch_id=H("budget_authority_event_batch:v1" | database_instance | scope_id | batch_operation_id |
pre_sequence/digest | first_sequence | last_sequence | batch_count | ordered_event_digest_set |
final_sequence/digest)`。单 event 事务也是 `batch_count=1` 的合法 batch。batch row、全部 event 与业务投影
必须在同一 SQLite commit 中出现；缺 event、重复 index、count 不符、非连续 sequence、pre/final digest
不符或一个事务出现两个 batch 都 fail closed。这样 `transition ack + run_reopened`、`run_fenced + 多个
NO_SEND decision` 等原子状态变更可以保持多个可审计 event，同时仍只有一个可恢复 commit 单位。

canonical event digest 至少覆盖：event type/payload、database instance/scope、sequence、previous
digest、run/call/attempt 身份、canonical request hash、pricing version/digest、reserved upper bound、
reconciliation adjustment set digest、effective committed before/after、claim/admission epoch、前后状态和创建时间；
对相关事件还必须覆盖 obligation transition/receipt/ack identity、disposition intent/branch/drain/eligible/
guard digest，以及 `batch_operation_id/index/count`；任一 admission-critical 字段都不能遗漏。batch ID
由已完成的 ordered event digest set 派生，不能反向放入 event digest 造成自引用。

固定路径旁的独立 monotonic anchor 持久化最新 event sequence/digest 及最后一个
`batch_id/batch_digest`。所有追加 authority event 的
操作必须先获取固定路径的跨进程 `authority-anchor.lock` 独占锁，并在锁内完成“对账 → authority
commit → anchor 更新”；进程退出由 OS 释放锁。每次对账只有相等才继续；若 authority 恰好领先
anchor **一个完整 batch**，且该 batch 的 pre sequence/digest 等于 anchor、其 event tail/ordered digest
set/final sequence/digest 与不可变 batch row 全部匹配，只允许把该已提交 batch 补锚后继续。authority
落后、同 sequence digest 不同、领先不止一个 batch、尾部跨 batch 或不是完整 batch都 fail closed。旧
writer 在写入前必须重新读取 anchor，并拒绝 sequence 回退。锁在 batch commit 后必须一直持有至 anchor
原子 replace 成功或本进程 fail closed；因此正常 writer 不可能在一个未补锚 batch 后再提交第二个 batch。

event 的落盘顺序固定为：先提交 SQLite 事务；再在 anchor 同目录写临时文件，执行文件 flush/fsync
（Windows 使用 `FlushFileBuffers`）、原子 replace，并在平台支持时同步目录；只有 anchor 已成功
持久化，或恢复流程确认 authority 恰好领先一个完整 batch并完成补锚后，Gateway 才可继续下一个状态或进入
socket send。anchor 写失败不得回滚 event/reservation，只能保留已承诺事实并 fail closed。这可以检测应用误恢复旧
authority 备份。具有本机文件写权限的管理员同时恶意回滚 authority 与 anchor 不在产品威胁模型内；
一旦发生人工替换，7 美元证明作废，必须以 TikHub 官方账单重新建立新的用户授权，系统不得自行继续。

稳定 scope ID 是独立 manifest 字段，不能从包含 run nonce 的 manifest digest 临时推导。创建者只能
是 live preflight；API、Worker 和浏览器均没有创建第二个 scope 的权限。该作用域和每个新真实 Run
必须冻结：

- `hard_tikhub_cost_microusd = 7_000_000`；
- 币种固定为 `USD`；
- `captured_at`、`valid_until`、机器可验证的权威价格来源 artifact 与其 canonical SHA-256 digest；
- TikHub 账号计划、精确 HTTP method、endpoint、计费 SKU 及 operation→SKU 映射；
- 非秘密 `billing_account_id`、`plan_id` 与当前凭证的不可逆 fingerprint；不得输出或持久化原 key；
- 每个允许 TikHub 操作、请求参数等级和最大返回规模的最坏单次成本；
- 允许的操作集合仅含正常路径需要的 `search_posts`、`fetch_post`、`fetch_comments`。

价格 artifact 必须冻结唯一 `provider_spend_guard_mode=certified_request_maximum`。官方计费合同必须证明
对当前账号计划、SKU、全部计价参数、最大返回规模和有效期，报价函数给出的不是估计值，而是
Provider 结算也不可突破的单请求最高收费；每个 canonical request 永久绑定该合同版本，最终 actual
在合同内必然 `<= reservation`。Provider 侧若还能机器验证账号/项目/钱包的累计增量硬限额不高于
7 美元，则把其非秘密 account/scope 身份、不可由本 Run credential 提高的 cap、起始账单游标、
有效期与 proof digest 一并冻结，作为 defense-in-depth；它不能替代逐请求 certified maximum，也不能
放宽 Admission 算法。Provider 因该累计硬限额拒绝请求时固定映射为 `tikhub_cost_cap`，不得误投影为
余额不足或普通 `action_required`。若 cap 可由当前运行凭证提高，则不构成独立防线。

单请求最高收费证明不存在、无法机器校验、存在未封顶的动态附加费/税费/汇率/阶梯计费，或只能得到
历史平均价格时，live preflight 必须零 TikHub 调用。真实 7 美元保证以 Provider 遵守其官方计费合同为
外部信任边界；若 Provider 违反该边界，客户端无法撤销已经发生的收费，只能永久停止并保存证据，
不得把事后 reconciliation 误称为“防止了超支”。

权威 artifact 必须来自当前 TikHub 账号计划可验证的官方价格/账单导出或官方定价资料，并由 preflight
按结构化 schema 解析；任意手填说明字符串不构成价格证据。若价格来源不能证明在 `valid_until`
之前维持该上界，则 manifest 必须使用覆盖整个有效期的更高保守上界，否则零调用 fail closed。

scope 下价格不是永久单值，而是 append-only `pricing_version`。scope ID、cap、currency 不变，
已承诺成本只能随 immutable 事件单调增加；价格到期、计划或凭证轮换后，内部 owner-safe CAS 只能
追加一份与当前非秘密账号身份和
credential fingerprint 匹配的新官方价格版本。新版本绝不能删除旧版本、重置 scope 或降低旧
attempt 的 reservation；每个 attempt 永久绑定其具体 pricing version/digest。当前凭证 fingerprint
在 reservation 与 dispatch 前都必须重新验证；不匹配时零 HTTP。

所有时间为 timezone-aware UTC，并在 preflight、reservation 与 dispatch 分别验证
`captured_at <= now < valid_until` 且 `valid_until > captured_at`。Admission 还必须证明价格证据覆盖
`dispatch_not_after + connection_and_receipt_timeout`；margin 覆盖确定性的队列截止、机器时钟误差、
建连和收据窗口，不能宣称普通 Windows 进程存在可证明的“最坏暂停时长”。唯一 transport 必须把
时钟与 authority attempt 状态检查放在最低可控的 socket-send 边界，超时即零 HTTP。管理员在该检查
与系统调用之间强制挂起进程属于与同时回滚 authority/anchor 相同的本机管理员威胁模型外行为。
若 Provider 价格随 page size、
cursor、返回条数或其他参数变化，价格快照必须包含覆盖该请求形态的
确定性报价函数或可证明上界；仅写一个平均单价不合格。所有金额先按 Provider 规则向上取整到
microusd，再参与 Admission。

报价结果必须是非负且不溢出 SQLite 64 位整数的 microusd，并按官方顺序组合 SKU 基价、参数档位、
分页/返回规模、Provider 最小收费和舍入规则。任一组合项或顺序无法证明时零 HTTP。

缺失、过期、非美元、digest 不匹配、未知操作、未知请求形态、负数或零可信度价格均使 live preflight 失败。
普通路径出现 `fetch_account` 时也必须在网络调用前 fail closed。

### 8.2 原子预留

所有会让 authority **注册/关闸、解决或替换 blocker、reopen、签发 probe、封口或 release** 的 Run DB→authority
输入，共用一个不可绕过的 canonical Run-fact importer，不能由各 Handler 自己决定是否信任 DTO。Run DB 在写
每个 source-specific immutable intent/receipt 的同一事务追加不可变 `run_authority_import_fact`，至少保存
`source_kind`、稳定 source ID、source row core digest、Run DB instance/schema、activation ID（创建前则为
preflight registration ID）、checkpoint/generation、稳定
`run_fact_commit_id=H("run_authority_import_fact:v1" | source_kind | source_id | source_core_digest |
run_database_instance | activation_or_registration_id | checkpoint_or_generation_digest)`。业务行与 provenance 行
以 source ID/commit ID 建双向 UNIQUE/FK，UPDATE/DELETE trigger 拒绝变更；source core digest 明确排除随后才会
产生的 authority event/ack/batch 元数据，也排除 `run_fact_commit_id` 和 provenance row identity。固定计算顺序为
source core→commit ID→同事务双行，禁止把后两者反向放进 source core 造成摘要环。

post-activation importer 的 endpoint 固定 `source_kind`，外部 body **只能含 source ID**；它必须从 authority
activation 解析冻结的 Run DB canonical absolute path/path digest/instance ID，以 SQLite `mode=ro` +
`query_only` 在一致性快照直接读取业务行与 `run_authority_import_fact`，重算 core/commit ID并校验 schema、
activation、checkpoint/generation 与该 source kind 注册的 authority 前驱合同。默认合同要求 expected 前驱
全等；close/abort 的专用合同改为验证 source 保存的 authority ancestor 确实位于同 activation 当前已补锚链上，
并按其允许状态表重验当前 head，而不是要求 intent 创建后的合法 reservation/blocker 事件不存在。无 canonical 行、仅有 caller DTO、错误 path/副本/
instance/schema/commit/source kind 均 fail closed。快照关闭后再获取 `authority-anchor.lock`，并在写 authority
event 前重验 active activation、expected gate/blocker/proof/integrity；源行不可变保证快照后不会被换内容，
authority 前驱漂移则本次 import 失败重试。importer 只读取列出的 immutable provenance/business receipt 行，
不读取或推断 Candidate、Panel、Response、Report、DeepSeek work 等业务表。

唯一 bootstrap 也不得靠 manifest DTO 自证：新隔离 Run DB 由本地 provisioner 建立后，零成本 live preflight
先从服务端配置得到 canonical path，以 `mode=ro/query_only` 验证 bootstrap schema/instance/空执行态，并在
authority 写不可变 `run_database_preflight_registration`，冻结 path/path digest/instance/schema/config/scope 与
有效期；稳定 registration ID 为
`H("run_database_preflight_registration:v1" | scope_id | canonical_path_digest | run_database_instance |
schema/config_digest | preflight_proof_digest | valid_until)`，并以 path/instance/registration 建 UNIQUE。它不创建
active slot，也不能被 refresh 成另一数据库。API 随后只在该已注册数据库写 `study_creation_intent` 和通用 provenance。
activation importer 只收 `creation_request_id`，从 authority-owned registration 解析 path 后回读真实 intent；
registration 过期、已消费、path/instance/schema/config 漂移或数据库副本都零 Provider HTTP。

本协议必须精确穷举所有 Run→authority source kind，并至少强制覆盖 `study_creation_intent`、
`run_close_intent.v1`（close kind 精确枚举为
`target_reached|evidence_exhausted|source_technical_limit|tikhub_unavailable_drained_with_eligible`）、
`run_abort_intent.v1`（abort kind 精确枚举为 `user_cancel|local_fatal`）、
`run_completion_barrier_receipt.v1`、`budget_obligation_transition_receipt`、
`reconciliation_disposition_intent`、`authority_recovery_intent`、TikHub
`provider_recovery_import_receipt`、`model_pause_intent`、DeepSeek `model_recovery_succeeded` receipt、
`budget_authority_ack_import_receipt` 与 `run_terminal_receipt`。后两项可以保留第 8.3/13 节更强的双行协议，
其 source-specific paired provenance 若包含本节全部通用字段并在注册表声明，可替代额外
`run_authority_import_fact` 行，不要求机械写第三行，但不能降低本节真实性/TOCTOU门槛。新增 Run→authority importer 若未登记 source kind、canonical rows、允许的
authority transition 与 RED spoof/crash matrix，静态测试和运行时注册表都 fail closed。
注册项至少声明 `source_kind`、canonical business/provenance rows、source ID/core builder version、唯一 owner
class、allowed predecessor states/events/projections、Run ack 合同和 spoof/crash suite。静态测试反射枚举全部
authority mutation endpoint；未分类、双重归属、把 Run-owned trigger 标成 authority-local，或把
authority-owned cost/ledger trigger 伪装成 Run intent，均构建失败。若 Run DB 已损坏到无法可靠写 intent，
只允许 authority-owned emergency safety fence 停止发送；它不能伪造 Run cancelled/fatal、completion proof
或 release，active slot 在内部恢复前保持占用。

Run-owned permanent close 使用不可变 `run_close_intent`。Repository 必须在验证 close predicate 的同一个
`BEGIN IMMEDIATE` 事务写业务行与通用 provenance，并以双向 UNIQUE/FK 和 UPDATE/DELETE trigger 固定二者。
同一 activation 对 `close_episode_key="collection"` 建 UNIQUE，首个合法 close intent 获胜；后续 in-flight
结算只重判最终 completion outcome，不改写首个审计 close kind，也不创建第二个 permanent fence。
`close_source_core_digest=H("run_close_intent_core:v1" | scope_id | run_id | activation_id |
run_database_instance | config_version_digest | close_episode_key | close_kind | checkpoint_version/digest |
trigger_fact_id/digest | frontier_digest | pending_tikhub_workset_digest | pending_candidate_workset_digest | eligible_count |
eligible_set_digest_or_NONE | target_snapshot_digest_or_NONE | frontier_terminal_set_digest_or_NONE |
candidate_model_state_digest | blocking_obligation_set_digest | authority_ancestor_sequence/digest |
recovery_generation)`，稳定
`close_intent_id=H("run_close_intent:v1" | close_source_core_digest)`，再按本节通用公式计算
`run_fact_commit_id`。无关字段必须规范化为 `NONE`，不能由调用方自由拼接：

- `target_reached` 要求 `eligible_count>=200`，绑定按 `eligibility_commit_sequence` 排序的 eligible set 与前 200
  snapshot digest；若同 activation 已有兼容 authority-owned permanent fence，则禁止新建该 intent，只本地
  重判最终 outcome；
- `evidence_exhausted` 要求完整 frontier terminal/exhaustion digest，且不存在 open、content 或 technical path；
- `source_technical_limit` 要求完整失败聚合/frontier/drain digest；
- `tikhub_unavailable_drained_with_eligible` 要求绑定 authority-owned provider blocker event/digest、完整 drain digest
  且 `eligible_count>=1`；
- 未来 hard wall-time 只有在本表、schema、注册表与 RED 测试同时上线后才能增加新 source kind；未实现时
  运行时不得接受。`tikhub_cost_cap` 属于 authority-owned Admission 事实，严禁伪装成 Run close intent。

close endpoint 固定 `source_kind=run_close_intent.v1`，外部 body 只能含 `close_intent_id`，close kind 只从
canonical row 取得。authority 按本节 canonical
`mode=ro/query_only` 快照回读 intent/provenance、重算 core/ID/commit；关闭快照后在
`authority-anchor.lock` 内重验 active activation、scope chain/integrity、source authority ancestor 是当前
已补锚链同 activation 的真实祖先，以及当前 gate/blocker/head 属于允许状态。合法介入的 reservation、provider/
model/budget blocker 不会使 immutable intent 永久失效，但 seal、release、另一 activation 或链分叉必须拒绝。
允许 `open|provisional_fenced → permanently_fenced`；`reconciliation_fenced` 只增加 permanent blocker并保留
reconciliation blocker；同 activation 已 permanent fenced 只 retained，不清除 budget/model/fatal/abort blocker。
首次接受时同一 authority event batch 写唯一 `run_fenced`、永久 blocker、冻结 effective watermark/
attempt set、推进 kill epoch，并把 fence 前未 `dispatch_started` 的 issued attempt 写为 NO_SEND decision；
已对同 activation 建立兼容 permanent fence 时不写第二个 fence或扩大 watermark，只幂等写/返回
`run_close_intent_accepted_existing_fence` ack。Run DB 只在导入不可变 `run_close_fence_ack` 后投影/确认
`intake=closing` 并继续 close saga。旧 Run 已 release 且 Run B 已 active 时，重放 A 只能返回 A 的既有历史 ack；
A 从未被接受则 stale reject，绝不能触碰 B 的 slot。
authority 同事务写不可变 `run_close_import_projection`，绑定 source kind/ID/core/commit、activation、真实
authority ancestor、消费时前驱、event/batch identity、resulting gate/blocker/watermark digest 与 retained/accepted
disposition。Run-owned fence 的稳定
`close_request_id=H("run_fenced:v2" | scope_id | run_id | activation_id | "run_canonical_import" |
close_intent_id | close_source_core_digest)`；event core 排除 projection、ack 与 batch 后写元数据。

Run-owned cancel/fatal 使用同样双行不可变的 `run_abort_intent`。同一 activation 对
`abort_episode_key="run_terminal_abort"` 建 UNIQUE；稳定
`abort_intent_id=H("run_abort_intent:v1" | scope_id | run_id | run_database_instance | activation_id |
abort_episode_key)`，其
`abort_source_core_digest=H("run_abort_intent_core:v1" | abort_intent_id | config_version_digest |
first_trigger_kind | first_trigger_source_id/digest | authenticated_action_receipt_digest_or_failure_fact_digest |
requested_terminal_class | step | checkpoint_version/digest | blocking_obligation_set_digest |
authority_ancestor_sequence/digest | recovery_generation)`。取消与 local fatal 并发时首个事务赢得唯一 intent，后续
触发仍作为 Run lifecycle/obligation 审计事实持久化，但不能改写 intent或产生第二个 authority abort；公开状态按
第 7.1 节优先级投影。原始 token、用户名、错误正文和秘密不得进入 core，只保存安全 action/failure code 与
非秘密 digest。endpoint 固定 `source_kind=run_abort_intent.v1`，body 只能含
`abort_intent_id`，并执行同一 canonical 快照→关闭快照→authority lock 重验。completion seal 前，authority
同一 batch 幂等写/复用 `run_abort_requested`、推进 kill epoch，按 open/provisional/reconciliation/permanent gate
既有规则冻结或复用 watermark，未 send attempt 全部 NO_SEND、已 `dispatch_started` 只结算；Run 只有导入
`run_abort_fence_ack` 后才能进入 cancelling/fatal drain。seal 已存在时 importer 零 authority 写并返回稳定
`post_seal_local_only`；Run 仅在 proof-preserving CAS 全部通过时本地终态化。terminal preparation 必须拒绝任何
已提交但未 ack/未终态的 close/abort intent。若 abort importer 与 seal 竞争且 seal 先合法补锚，返回必须绑定
该 seal identity；proof/activation/integrity 已损坏时不得借 `post_seal_local_only` release。close/abort importer
自身零 TikHub HTTP、不创建 reservation、
不降低 effective committed、不解决预算 obligation、不 reopen gate且不 release slot。
authority 为每个 abort intent 写不可变 `run_abort_import_projection`，保存与 close projection 等价的 source/
ancestor/event/result 字段；稳定
`abort_request_id=H("run_abort_requested:v2" | scope_id | run_id | activation_id | abort_episode_key)`，确保
user cancel/local fatal 并发只产生一个 authority dispatch-kill 语义事件。
`user_cancel` 必须以 FK 绑定服务端已验证、无秘密的 user-action receipt；`local_fatal` 必须以 FK 绑定同一
Run DB 事务持久化的 immutable failure fact。缺 receipt/fact、只传 action DTO，或 receipt/fact 与
run/activation/checkpoint 不一致，均不得创建 abort intent。

为禁止“Run 已准备封口后又产生一个会改变 completion proof 前驱、却永远无法闭合的 Run-owned source”，
预算 completion seal 前必须经过 canonical `run_completion_barrier_receipt`。本节把两个 seal 明确分开：Run DB
的 `completion_source_admission=sealed` 只关闭 **pre-seal proof source** 的准入；authority 的
`run_integrity_state=completion_sealed` 则由第 13 节 proof 事务产生。前者不能冒充后者。

pre-seal proof source kind 精确为 `run_close_intent.v1 | budget_obligation_transition_receipt |
reconciliation_disposition_intent | authority_recovery_intent | provider_recovery_import_receipt |
model_pause_intent | model_recovery_succeeded | budget_authority_ack_import_receipt`。`study_creation_intent` 已由
固定 activation 消费，`run_abort_intent.v1` 是 seal 后仍允许竞争的 terminal-control source，
`run_terminal_receipt` 则只能在 proof/本地终态提交后产生；三者都不属于该集合。任何新增 Run→authority
source 若可能改变 gate、blocker、watermark、attempt/cost coverage 或 proof predecessor，却未同时加入本集合、
schema trigger、摘要和 RED matrix，构建与运行时都 fail closed。

Repository 只有在所有 TikHub attempt/Candidate/collecting model work 已按对应 terminal-preparation 合同排空，
当前 activation 的全部 pre-seal proof source 都已有匹配、已补锚且已导入的 authority projection/Run ack，
全部 budget recovery/transition saga 已走到 final confirmation，不存在 open/failed/未确认 successor，且
authority fence/watermark/attempt/cost 投影一致时，才能在写 `closing_ready_digest`（成功采集）或对应
no-panel/cancel/fatal terminal-preparation digest 的同一 `BEGIN IMMEDIATE` 事务：

1. 把 `completion_source_admission` 单调 CAS 为 `sealed`；SQLite trigger 从此拒绝该 activation 的任何新
   pre-seal proof source。`run_abort_intent.v1` 仍可按本节专用竞态合同创建，terminal receipt 仍受 proof 门禁；
2. 写不可变 `run_completion_barrier_receipt` 与通用 provenance。稳定
   `completion_barrier_core_digest=H("run_completion_barrier_core:v1" | scope_id | run_id | activation_id |
   run_database_instance | expected_pre_barrier_checkpoint_version/digest |
   proof_affecting_run_source_set_digest | proof_affecting_authority_projection_ack_set_digest |
   budget_obligation_history_final_confirmation_digest | authority_fence_projection_digest |
   effective_watermark/attempt_set_digest | blocking_obligation_set_digest |
   authority_ancestor_sequence/digest)`，
   `completion_barrier_receipt_id=H("run_completion_barrier_receipt:v1" | completion_barrier_core_digest)`。
   core **不包含**拟议 outcome、`terminal_preparation_kind`、Candidate/Panel/eligible snapshot、collecting model
   terminal digest、随后 authority event/projection/ack、budget proof、`closing_ready_digest`/terminal-
   preparation digest、新 checkpoint digest 或 batch 元数据；因此晚到 cancel/fatal 只改变本地终态投影，
   不会使已经冻结的预算事实变成一张过时 barrier。固定计算顺序为 proof-source/ack/obligation/fence facts +
   pre-barrier checkpoint→barrier core→receipt ID→provenance commit→同事务写 barrier rows；同事务的
   closing-ready/terminal-preparation digest 单向绑定 receipt/core/commit，禁止反向放入 core 造成摘要环。

barrier importer 的 endpoint 固定 `source_kind=run_completion_barrier_receipt.v1`，body 只能含 receipt ID；按
本节 canonical 快照回读 receipt/provenance 后，在 authority lock 内使用专用 **verified-ancestor** 合同：receipt
保存的 ancestor 必须是同 activation 当前已补锚链的真实祖先；ancestor 与消费 head 之间只允许出现同 Run 的
唯一 `run_abort_requested` terminal-control event，且该 event 只能推进 dispatch-kill、不能改变 permanent fence、
effective watermark、attempt set、cost coverage、pre-seal source/projection/ack 集合或 budget final-confirm
摘要。合法时 projection 必须绑定实际
`barrier_consumption_head_sequence/digest` 与 `observed_preimport_abort_projection_set_digest_or_NONE`；出现
reservation/dispatch/settlement/adjustment/reconciliation/reopen、第二 activation、未知 event 或任一冻结摘要
漂移都 fail closed。全部一致才幂等追加/补锚唯一 `run_completion_barrier_imported` event，写不可变
`run_completion_barrier_import_projection`，并让 Run 导入 barrier ack。

若 abort 在 barrier import 后、proof signer 前赢得同一 authority lock，它仍可追加唯一
`run_abort_requested`；第 13 节 signer 必须重算并绑定完整 `post_barrier_terminal_control_set_digest` 与实际
pre-proof head。若 proof 先赢得锁并产生 `completion_sealed`，abort importer 只能返回绑定既有 seal 的
`post_seal_local_only`，authority 零写。这样 receipt→abort→barrier、receipt→barrier→abort→proof 和
receipt→barrier→proof→local cancel 三种顺序都只有一个合法后继。

`run_budget_drained` 只有在该 barrier projection 已补锚、pre-seal source admission/集合/ack/final-confirm
摘要与当前 activation/fence/attempt set 一致、且不存在未闭合 pre-seal import/recovery obligation 时才允许
authority-local 签发。barrier receipt/event 任一 crash 只重放同一 ID；它不读取 Candidate/Panel 表、不发
TikHub HTTP、不改变额度或 outcome。静态/DB 约束保证 barrier row 一旦存在，晚到 N=200 只能在本地按最终
`eligible_total` 重判 `complete_target`，不能再创建 target close intent。

两种 source core 都明确排除 `run_fact_commit_id`、authority event/ack/batch sequence/digest/identity、Run ack
row identity及后写时间；固定方向是 source core→source ID→provenance commit→authority event→Run ack，禁止
回填造成摘要环。fence/abort 与 reservation、probe、`dispatch_started` 竞争同一个 authority 锁：reservation/
send 先提交则纳入冻结 attempt set 与 7 美元账本，fence/abort 先提交则其后 reservation 和 socket-send 都为 0。

每次 TikHub HTTP 前，Run DB 必须先持久化稳定、唯一的 `provider_call_intent`，至少包含
`provider_call_id`、canonical work key、recovery generation、retry cycle、输入 digest 与期望
authority claim epoch。随后调用方构造不可变 `CanonicalBillableRequest`，包含 operation、HTTP
method、endpoint、全部计价参数、最大请求/返回规模和规范化 payload。报价、request hash、
reservation 与最终 HTTP 参数只能从这一个对象派生，不能分别接收 `safe_request` 与另一份真实
`params`。intent 是 append-only 事实，SQLite trigger 拒绝 UPDATE/DELETE；Gateway 在进入 authority
前只读校验其 ID/digest，缺失或不匹配时零 HTTP。authority event 保存足以对账该 intent 的稳定 ID、
work identity 与 request/input hash，但不保存秘密或原始用户文本。

每个新真实 Run 先完成零成本 authority/chain/spend-guard preflight；它失败时不写 creation intent、不
activation、不创建可见 Run且零 Provider HTTP。preflight proof 除 digest 外必须包含 `captured_at`、
`valid_until`、billing-finality coverage 和足以覆盖 activation、promotion 与首次可发送窗口的确定性
startup horizon。通过后，在任何用户可见 StudyRun 或 Provider work 之前
完成以下 creation/activation/promote saga：

1. API 在已由本节 preflight registration 冻结的 Run DB 本地事务先写不可变、**不可见且不可执行**的
   `study_creation_intent` 与 `run_authority_import_fact`。它保存稳定
   `creation_request_id`、预分配 run ID、完整规范化 Query、完整 Config/Plan 输入快照、locale、目标值、
   preflight registration ID、Run DB instance ID、规范化 canonical absolute Run DB path/path digest 及各自
   canonical digest；Worker、
   Planner、普通 Run 查询和进度 API 必须忽略它；
2. activation importer 的外部输入只有 `creation_request_id`。authority 从自己的 preflight registration
   解析 canonical Run DB并按本节只读协议取得真实 intent/provenance，再从持久行内部派生不含原始用户文本的
   activation manifest；禁止 caller 传入 manifest/path/Query/config digest 自证。authority 在跨进程
   锁与同一事务内重新验证该 manifest 绑定的同一 preflight proof digest、当前时间仍在有效期内且覆盖完整
   startup horizon，并要求 `active_run_id IS NULL`、完整 event chain/anchor、`scope_lifecycle=open`、
   `scope_integrity=verified`，再按 creation/run/intent/manifest digest 幂等追加并补锚 `run_registered`，
   固定 Run DB canonical path/path digest/instance ID，设置唯一 active Run 并创建 open gate；
3. 只有 activation 已补锚，Run DB 才用本地完整 CAS 把同一 intent **promote** 为用户可见 StudyRun。
   promotion 事务必须再次验证 authority activation proof、preflight/pricing digest、finality coverage 与
   `valid_until` 仍覆盖首次可发送窗口，再原子复制完整 Query/配置并投影 activation/gate ID/epoch；
   promotion 成功后才允许创建 Planner、TikHub 或 DeepSeek work。

相同 creation request 与 intent/manifest 的重试返回原 activation/StudyRun；相同 ID 但内容冲突 fail
closed。intent commit 后、authority activation 前 proof 过期时，intent 保持不可见且不可执行；内部 owner
只能绑定同一 intent/run/config digest 追加新的 pricing/preflight proof 与 manifest revision，再重试同一
activation。若无法刷新，则把 intent 终态化为 `configuration_expired`，不占 slot、不创建 StudyRun。
若 slot 已被另一 creation 赢得，则把本 intent 追加终态 `rejected_active_run`，仍不创建 StudyRun。

authority activation 后、promotion 前 proof 过期时，active slot 与 intent 继续保持不可见且零 Provider
work；内部 owner 只能在 authority 事件链追加绑定同一 intent/activation/config digest 的新 pricing proof
与 manifest amendment，随后以新 digest promote 同一 Run。若无法刷新，则 authority 追加唯一
`run_activation_aborted` 并释放该未 promote 的 slot，Run DB 把 intent 终态化为
`configuration_expired`；不得产生 0 样本可见 Run。其他 activation 后/promotion 前崩溃由恢复器从
durable intent 幂等补建同一个 StudyRun；摘要绝不承担反向恢复 Query 的职责。promotion 后/API 响应前
崩溃时，同 creation request 返回既有 Run。

不同 run 在 active slot 未释放时，authority 原子拒绝 activation，API 返回安全 409
`study_in_progress`，**不创建 StudyRun、不调用 DeepSeek/TikHub，也不留下可被 Worker 唤醒的 Run**。
被拒绝的 invisible intent 只追加 `rejected_active_run` 终态并按审计策略归档，不得改写/删除 identity，且
永远不能被 promote。authority 已激活时若 intent 缺失、
完整内容 digest 冲突或指向不同 Run DB instance，保持 active slot 并进入内部 budget-integrity action，
不得让客户端重传 Query 充当恢复源，也不得让另一 Run 抢占。未知 run、重复 gate、第二个 nonterminal
Run 或 intent/manifest/promotion 任一身份冲突均零 HTTP。

用户取消只停止业务工作并拥有最高公开状态优先级，不能解决或
隐藏 budget-integrity obligation；取消时若该 obligation 仍 open，active slot 与 scope fence 保持，直到
内部对账把它 resolved 或把 scope 永久终结为 `fatal_budget_integrity`，期间第二个 Run 零 HTTP。

active slot 只能通过终态 release saga 清除：Run DB 在 `report_ready`、cancelled 或任一显式 fatal/no-panel
终态、所有 Run DB Provider work 已结算、Candidate/Response/Report 各阶段的 DeepSeek circuit/gate/lease
已本地终态化，且不存在 open completion-blocking obligation 后，必须在**同一个 Run DB 事务**写入不可变
`run_terminal_state_committed` 与 `run_terminal_receipt`。两行共享稳定
`terminal_state_digest=H("run_terminal_state:v1" | scope_id | run_id | run_database_instance | activation_id |
terminal_status/reason | checkpoint_version/digest | proof_import_digest | terminal_obligation_set_digest |
deepseek_terminal_digest)`，该 digest 不含 receipt/release/event/batch 身份；再派生
`terminal_commit_id=H("run_terminal_commit:v1" | terminal_state_digest | authority_terminal_proof_identity)`、
`release_id=H("run_terminal_receipt:v2" | terminal_commit_id | terminal_state_digest |
authority_terminal_proof_identity)` 与
`terminal_receipt_state_digest=H("run_terminal_receipt_state:v1" | release_id | terminal_commit_id |
terminal_state_digest | authority_terminal_proof_identity)`。两表以 release/commit/activation 建 UNIQUE/FK，且由 trigger 禁止
UPDATE/DELETE。每个 receipt 绑定唯一 authority terminal proof：正常/有限/no-panel/cancelled/internal-fatal
且预算完整性仍 verified 时，abort/fence 排空后也必须签发并导入同一个 `run_budget_drained` proof，即使不进入
Panel；`fatal_budget_integrity` 则绑定已锚定的 `budget_integrity_failed` terminal event/digest，不伪造
completion proof。

authority release importer 的外部输入**只能是 `release_id`**，不得接受调用方提供的 receipt DTO、path、
terminal status、checkpoint、obligation 或 DeepSeek digest 自证。它从 authority activation 解析已冻结的 Run DB
canonical absolute path/path digest/instance ID，以 SQLite `mode=ro` + `query_only` 在一致性只读快照中读取上述
两条 canonical 行，重算 release/commit/receipt digest，并与 activation、schema version 和 authority terminal
proof 全等；无真实行、只有自洽 DTO、错误 path/副本/instance/schema/commit/proof 均 fail closed。它只读取这两条
terminal provenance 行，不读取或推断 DeepSeek、Candidate、Panel、Response、Report 业务表，因此不越过所有权
边界，也不假装跨库原子。关闭只读快照后，importer 获取 `authority-anchor.lock`；若该 release 已有不可变
`run_release_projection`，只严格核对并返回原 event，绝不能触碰后来已属于 Run B 的 active slot；否则必须重新验证
active slot 仍精确属于 Run A、completion seal/proof/scope integrity 未漂移、authority-owned TikHub
circuit/lease/token 均为 `superseded_terminal`，再在一个 authority 事务幂等追加 `run_released`、写 release
projection 并清空 slot。event payload 绑定由 canonical receipt core 派生且明确排除 release event/batch 元数据的
上述 `terminal_receipt_state_digest`，避免摘要自引用。Run DB 再补 release 投影。release 只清 active slot，绝不改变
scope lifecycle/integrity；已 permanently closed/failed 的 scope 即使释放 Run 也不能再次 activation。
receipt/import/release 任一 crash 只重放同一 ID，内容冲突 fail closed。action-required、
retry、collecting 完成但仍在回答/报告，以及尚未结算 Provider work 都不能生成 canonical receipt 或释放 slot。
后续真实 Run 只能在 release 补锚后串行激活，并继续使用同一 `effective_committed`，不能获得新额度。

authority 自己持有唯一 `dispatch_authorization` 投影，至少包含 `run_id`、canonical call key、
`active_attempt_id`、`claim_owner`、`claim_epoch`、`lease_not_after`、run admission gate/epoch 与
admitted sequence；同一 authority 还持有独立单调的 `dispatch_kill_epoch` 与可选
`run_abort_requested` 投影。Run DB 中的 Worker lease/claim 只是该事实的可恢复投影；Gateway 的 authority
事务绝不读取或假装原子验证另一个 SQLite。Worker 接管顺序只能是“authority 在旧 lease 到期后
CAS claim epoch → Run DB 幂等投影”，不能先改 Run DB。两库不一致时所有发送路径都 fail closed，
恢复器以 authority 事件链为源补投影；旧 epoch 永远零 HTTP。

Admission Gateway 在固定预算 authority 的事务内重新验证完整 event chain/anchor、
`scope_lifecycle=open`、`scope_integrity=verified`、run gate/epoch、dispatch authorization、
当前 `dispatch_kill_epoch` 不存在 abort、时间区间、source digest、账号/计划/凭证 fingerprint、
`provider_spend_guard_mode=certified_request_maximum` 及其有效 proof、method/endpoint/SKU、request hash 与请求报价
形态。gate 只有 `open` 才正常 admission；`provisional_fenced` 只接受第 12.1 节完全匹配且未消费的
一次性 circuit probe authorization；`reconciliation_fenced | permanently_fenced` 或存在
`run_abort_requested` 时无任何例外。随后判断：

```text
effective_committed_upper_bound_microusd
+ next_operation_worst_case_microusd
<= 7_000_000
```

成立才向 immutable reservation 投影追加或幂等读取该 `provider_call_id` 的本轮 attempt；至少持久化
`provider_call_id`、attempt/retry identity、scope、canonical request hash、pricing digest/version、
quote rule/version 与 `reserved_cost_upper_bound_microusd NOT NULL`。不成立则不发 HTTP，产生
`tikhub_cost_cap`。精确等于 7 美元允许，超过 1 microusd 也拒绝。

生产代码只有一个 TikHub transport 出口，而且它是 Admission Gateway 的私有后继；Gateway 不向
调用方返回明文 token、可复用 request 或任何独立发送能力。禁止其他模块直接访问 TikHub 域名、
创建 TikHub HTTP 请求或在报价后改变参数。

reservation 事件补锚成功后，Gateway 可以生成不可变、仅驻留其私有内存的 `DispatchEnvelope`；生成
Envelope 本身不代表允许发送。Envelope 绑定 canonical request、pricing version/digest、
reservation/attempt、`dispatch_not_after`，以及本次实际发送所用 credential handle/fingerprint；transport
不能重新读取环境凭证或重建请求。

`dispatch_started` 是 **socket-send 的唯一不可逆线性化点**，不能在仅生成 Envelope 时提前写入。在最低
可控的 socket-send 边界，Gateway 持有 authority-anchor 独占锁，以 `BEGIN IMMEDIATE` CAS 重新验证
`active_attempt_id`、claim/admission epoch、lease、价格版本、request hash、credential fingerprint、
spend-guard proof、scope lifecycle/integrity、`dispatch_kill_epoch`、完整链锚与时钟，并追加/补锚
`dispatch_started`。只有
rowcount=1 且 event 已补锚的当前 claim 才紧接着执行一次系统发送；第二个进程、旧 claim、超时、abort、
probe token 撤销或同 attempt 重放都零 HTTP。`run_abort_requested` 与它竞争同一锁，结果只能是“abort
先提交，零发送”或“dispatch_started 先提交，视为已经发送/可能收费并只等待 settlement”。进程在
`dispatch_started` 后、HTTP 结果持久化前崩溃按已收费 orphan 处理；event 前崩溃仍是可接管的 issued
attempt，不得误报为已发送。

但“可接管 issued”不等于“任何时候都可以继续发送”。Gateway 在紧贴 socket send 的最后一次 CAS
重验中，只要发现 `dispatch_not_after` 已过、pricing proof 过期、credential fingerprint 已轮换、probe
token/lease 已过期或被撤销、任一 admission/abort/reconciliation/model-pause/completion fence 已提交，
就必须在**零 socket-send**下把该 issued attempt 终态化。authority 在同一事务追加唯一
`settlement_decision(conservative_orphan)`，其 identity 使用
`dispatch_started_digest_or_NO_SEND=NO_SEND` 与 `provider_receipt_digest_or_NO_RECEIPT=NO_RECEIPT`，保留
完整 reservation，撤销 Envelope/claim/single-flight，并写明稳定 no-send reason。纯
`dispatch_not_after` 到期只有在 finite retry policy、当前 pricing/credential proof 仍有效且新 reservation
仍能通过 7 美元 Admission 时，才可创建显式新 retry attempt；pricing/credential/fence/token 类失效不得
沿用旧 attempt 或偷偷重试，必须进入对应 owner-safe recovery。若新 reservation 无法容纳，直接走
`tikhub_cost_cap`。任何 no-send 终态都不能被后续恢复改写为 `dispatch_started`。

active single-flight 唯一性跨越所有 `recovery_generation`。authority 的 partial UNIQUE/事务不变量
保证同一 `(run_id, canonical_call_key)` 同时最多一个 `issued` 或 `dispatch_started` attempt；
`recovery_generation` 只是审计与结果 CAS 元数据，不能放宽唯一性。并发 cache miss 的后到进程只能
等待或读取该 attempt 终态。

`issued` attempt 使用 authority-local 短 lease。reservation/anchor 后、dispatch event 前崩溃时，
新 Gateway 只能在 lease 到期后 CAS 接管**同一 attempt**，不新增 reservation；旧 lease 恢复后 CAS
失败。`dispatch_started` 后结果未知时不得重发同一 attempt；等 transport deadline 后按 orphan 保留
成本，再由明确 retry policy 原子递增 retry cycle、创建新 reservation/attempt。该动作是被 7 美元
ledger 覆盖的显式新重试，不是恢复重放；旧 generation 迟到结果不能改写当前状态。

跨 Run DB 与 authority 的恢复使用确定性 saga：

1. Run DB 先提交稳定 `provider_call_intent`；未提交 intent 时 Gateway 拒绝工作；
2. Gateway 在一个私有入口内完成 authority reserve/复用、anchor、dispatch event、HTTP 与 settlement；
3. Run DB 按 `provider_call_id` 幂等导入 authority settlement；
4. intent 后/reservation 前崩溃时重试同 ID；reservation 后/dispatch 前按 issued lease 接管；dispatch
   后按 orphan 规则；settlement 后/Run 导入前由恢复器从 authority 补投影。

任何跨库持久化边界都只能落到“同 attempt 继续”“已收费 orphan”或“已结算结果补投影”，不会因
丢失一次性能力永久卡住，也不会把一个真实 outbound 伪装成未调用。

### 8.3 失败、重试与恢复

- 成功、Provider 4xx/5xx、timeout、连接中断和结果结构非法都不撤销该次保守预留；
- HTTP 是否已到达 Provider 无法证明时，仍按已收费处理；
- 同一 Run 内已完成的相同 canonical call replay 不产生新成本，但必须证明没有发出新的 outbound
  HTTP，并创建 run-scoped provenance 引用；
- 本真实验证默认禁止跨 Run cache hit，因为它既可能破坏 realtime 语义，也会混淆预算证明；
- expired cache、缺失内容、request hash 不同和并发 miss 都必须重新经过 Admission；
- canonical work key 保持稳定；每次显式授权的真实重试先递增 retry cycle，并创建新的 call key、
  attempt 与成本。单个 retry cycle 内只允许一次 outbound，幂等 replay 不发新 HTTP；
- `reserved_cost_upper_bound_microusd` 只能在 reservation 插入，永不 update/delete；
- Admission 对 scope 下所有 attempt 的 immutable reserved upper bound 求和，不按 final status 排除；
- 物理模型使用 immutable reservation 表与独立 settlement/event 表；SQLite trigger 拒绝 reservation
  的 UPDATE/DELETE；
- finalize 对每个 attempt 只能追加一个 canonical `settlement_decision`。稳定
  `decision_id=H("settlement_decision:v1" | scope_id | attempt_id |
  dispatch_started_digest_or_NO_SEND | provider_receipt_digest_or_NO_RECEIPT | pricing_artifact_digest)`；event
  payload 同时覆盖 transport/billing 终态、`actual_known`、可选 `actual_cost_microusd`、始终存在的
  `certified_cost_upper_bound_microusd`、`billing_cost_basis=exact_actual | certified_upper_bound`、final
  settlement digest 与 `normal | shortfall | conservative_orphan` 决策。没有逐 attempt 精确账单时只能
  使用绑定该请求的 certified maximum 作为完成上界，不得把它写进 actual 字段；
  settlement/event/billing-terminal 投影必须和该唯一 event 在同一 `BEGIN IMMEDIATE` 事务提交；禁止先
  写 settlement、再写 breach/shortfall。相同 decision ID 重放只严格返回原值，相同 attempt 内容冲突
  直接 fail closed；任何路径都不能覆盖或降低 reservation；
- orphan attempt 在恢复时仍保留最坏成本，不得被清零；
- 仅当 Provider 提供可信、可关联到该 attempt 的实际结算值时，另存 actual cost；实际值不得使
  Admission 决策回溯性放宽；
- 对每个可验证 actual 强制检查
  `actual_cost_microusd <= reserved_cost_upper_bound_microusd`。合格的
  `certified_request_maximum` 下该不等式不可被正常 Provider 结算突破；若仍高出 1 microusd，即视为外部
  计费合同/价格证明失效。该 attempt 的同一个 `settlement_decision(shortfall)` 必须在 authority-anchor
  独占锁和单个事务内一次完成以下投影，链只前进一个 event：

  1. 若不存在 open episode，以
     `episode_id=H("budget_reconciliation_episode:v1" | scope_id | active_run_activation_id |
     integrity_epoch_before_breach)` 创建唯一 episode。gate 为 `open` 时同事务切为专用
     `reconciliation_fenced`、创建稳定 budget reconciliation blocker，并把事务开始前最大 admitted sequence 冻结为
     `episode_admitted_watermark`；gate 为 `provisional_fenced` 时先把已经由 authority 合法接纳的
     `probe_tail_watermark` 纳入并冻结 `effective_admitted_watermark=max(base, probe_tail)`，再切为
     `reconciliation_fenced`；已 `permanently_fenced` 时保持永久状态并复用其已冻结 effective watermark。
     这不是事后扩大 cutoff，而是把 fence 后唯一被显式授权的 probe attempt 纳入同一排空集合；冻结后
     绝不再增加。若已有 open episode，只允许复用其精确 ID、effective watermark、attempt-set digest 与
     epoch，gate 必须仍为 `reconciliation_fenced | permanently_fenced`；任何漂移或 shortfall attempt 不在
     cutoff 内都直接 fatal；
  2. 为**首笔也包括在内**的每个 shortfall 生成稳定
     `shortfall_id=H("pricing_shortfall:v1" | episode_id | attempt_id | final_settlement_digest)`，并以
     `shortfall_id` 及 `(episode_id, attempt_id)` 双 UNIQUE 写 attempt 级 row；
  3. 首次创建 episode 时保存 base/probe-tail/effective watermark、cutoff 内按 attempt ID 排序的不可变
     attempt-set digest、gate/dispatch-kill/integrity epoch 与
     active Run activation ID，同时把 scope 切为 `reconciliation_required`，保存相同 budget blocker ID，
     并在 event payload 写稳定
     `budget_obligation_intent_id` 与 desired Run transition=`create_open`；authority 不写 Run DB obligation；
     首笔及后续 shortfall 都由各自的 settlement decision 加入同一 episode，不存在独立
     breach/observed event 的 commit gap；若 attempt 同时是 half-open probe，同一事务把 circuit 投影为
     `blocked_budget_integrity`，probe success 不能覆盖预算阻塞；
  4. `reconciliation_fenced` 无 circuit-probe 例外。cutoff 内已 `issued` 但未 `dispatch_started` 的 attempt
     零 socket-send并以保留全额 reservation 的 orphan decision 终态化；已 `dispatch_started` 的 attempt
     只允许结算。事务提交、anchor 尚未补齐时，authority 投影已经阻止 Admission/dispatch；下一 writer
     只能补锚同一 event，不能在 gap 中新增调用。

  此时当前 active Run 由 authority event 驱动到 `budget_reconciliation_draining`，只允许排空已取得的
  本地 Candidate；不得修改旧 reservation、追加乐观差额、自动 reopen，或复用 TikHub-unavailable /
  `complete_limited`；
- episode sealer 必须重算并严格验证：cutoff 内每个 attempt 都有唯一 settlement decision、全部
  billing-terminal、不存在 pending decision、attempt-set digest 等于冻结值、非空 shortfall set 恰好等于
  所有 `actual > reservation` decision。随后才以按 event sequence 排序的 shortfall ID/digest 集合和
  cutoff 原子追加/补锚唯一 `reconciliation_episode_sealed`；seal 后不得接纳新 decision/shortfall。
  settlement 与 sealer 并发时 sealer 必须失败重试；event commit/anchor 前后 crash 与两个 sealer 并发
  只能产生同一 episode seal；
- 内部预算恢复器只能使用覆盖 sealed episode 中全部 dispatched attempt、并能把每个计费条目唯一映射
  到 authority attempt 的可验证 TikHub 官方账单/结算证据与修正价格合同。artifact 中 scope cutoff 的
  cumulative actual 必须等于所映射 attempt actual 之和；存在未归属费用、遗漏 attempt、重复映射或
  account-level 混合费用时不得用其他 Run 的富余抵扣，保持 action-required/fail closed。稳定
  `reconciliation_id` 为
   `H("budget_reconciliation:v1" | scope_id | episode_id | sealed_shortfall_set_digest |
   billing_account_fingerprint | statement_id/cutoff | official_artifact_digest | corrected_pricing_digest)`；
   authority 以该 ID 及 `(scope_id, episode_id, sealed_shortfall_set_digest, statement/cutoff digest)` 建双
   UNIQUE；
- authority 还必须为每个已发送 attempt 维护唯一、不可变
  `canonical_attempt_billing_mapping`，并以 `(scope_id, attempt_id)` UNIQUE。先按固定字段顺序计算
  `mapping_core_digest=H("canonical_attempt_billing_mapping_core:v1" | scope_id | run_id | attempt_id |
  provider_billing_item_identity | currency | verified_actual_microusd | billing_finality_identity_digest |
  first_episode_id | first_reconciliation_id | first_statement/cutoff_digest | first_official_artifact_digest |
  corrected_pricing_digest | canonical_adjustment_id_or_ZERO/adjustment_delta)`，再派生稳定
  `canonical_exact_mapping_id=H("canonical_attempt_billing_mapping_id:v1" | mapping_core_digest)`。mapping core/ID
  明确排除 reconciliation result event sequence/digest、batch ID/digest、projection row digest、创建时间与后续
  statement observation。持有
  authority-anchor 锁的串行 writer 让**第一个成功提交 final/sealed per-attempt mapping 的 reconciliation**成为
  canonical；该 mapping row 与首个 reconciliation result event 在同一 authority 事务写入，row 保存首个
  episode/statement/cutoff、billing identity、currency、verified actual、由计费账号/项目/SKU/charge item/
  billing window/finality boundary 等语义事实派生且不含 statement envelope 的
  `billing_finality_identity_digest`、首份 artifact digest、reconciliation ID 与 result
  event digest。后续累计 statement 再次覆盖旧 attempt 时，必须先与 canonical mapping 的 Provider billing
  item identity、currency、verified actual 和 `billing_finality_identity_digest` 逐项全等；后续 statement 自身
  artifact digest 可以不同，但不得改变或扩展已声明 final charge 语义。一致时只追加绑定
  `canonical_exact_mapping_id` 的不可变 statement observation。其预写核心为
  `mapping_observation_core_digest=H("canonical_attempt_billing_observation_core:v1" |
  canonical_exact_mapping_id | scope_id | attempt_id | current_episode/reconciliation_id |
  current_statement/cutoff_digest | current_official_artifact_digest | provider_billing_item_identity | currency |
  verified_actual_microusd | billing_finality_identity_digest | corrected_pricing_digest)`，稳定 observation ID 只从该
  core digest 派生；它同样排除 result event/batch/projection 元数据，不改 canonical mapping、adjustment 或 proof
  provenance。任一字段不一致说明先前声称的 finality 已失真，本里程碑不做静默 supersession，必须原子进入
  `fatal_budget_integrity` 并保持所有新 TikHub HTTP 为 0。proof builder/恢复器无权在多个 statement 中临时选一条；
- reconciliation result event payload 对当前 statement 的每个 attempt，首次 mapping 放入
  `mapping_core_digest`，历史 mapping 放入 `mapping_observation_core_digest`；按 attempt ID 排序形成唯一
  `ordered_mapping_evidence_core_digest_set` 与集合 digest。event digest 计算完成后，canonical mapping/
  observation projection 才单向保存该 result event digest，全部仍在同一 authority commit，不能反向把
  projection digest 放回 event；
- 在同一 authority-anchor 锁与 `BEGIN IMMEDIATE` 事务内，若 reconciliation 不存在，则先只读验证
  artifact 并对它覆盖的每个 attempt `i` 重算：

  ```text
  covered_i = reservation_i + SUM(prior adjustment allocated to attempt_i)
  delta_i = max(0, verified_actual_i - covered_i)
  adjustment_delta_total = SUM(delta_i)
  required_effective = current_effective + adjustment_delta_total
  ```

  每个正 `delta_i` 生成稳定
  `adjustment_id=H("budget_adjustment:v1" | reconciliation_id | attempt_id | verified_actual_i)`，并以该 ID
  及 `(reconciliation_id, attempt_id)` 建双 UNIQUE；row 必须保存原 attempt/run allocation，不能把 Run A
  的保守富余拿来覆盖 Run B 的已知短缺。**所有投影写入前先计算唯一分支，单次 reconciliation 只允许
  追加一个 canonical result event：**

  - 若 `required_effective<=7,000,000`，同一事务写入全部 per-attempt adjustment、修正 pricing projection、
    episode sealed/reconciled、scope `integrity=verified`、desired Run transition=
    `record_reconciled_pending_disposition` 与唯一 `budget_reconciled` event；该 transition 只把原 budget
    obligation 的 phase 从 `shortfall_open` CAS 为 `reconciled_pending_disposition`，其 state 仍为 open，
    reconciliation blocker 也保持 open，绝不在最终 N/disposition 尚未冻结时提前解阻；
  - 若 `required_effective>7,000,000`，同一事务仍写入真实 adjustment/actual 取证投影，把 scope 原子
    置为 `permanently_closed/failed`、desired Run transition=`fail_open`，只追加唯一
    `budget_integrity_failed` event；不得先写 `budget_reconciled` 再写第二个 event。

  corrected pricing version 在这两个分支中只是唯一 result event payload 内的不可变证据与查询投影，
  **不是第二个 authority event**；两个分支都让 scope effective 与每个 run-local effective 保持对应已知
  actual 的保守上界，事务提交后再按统一规则补锚；
- budget `blocking_obligation` 始终由 Run DB 所有。authority shortfall/result/disposition/recovery event 补锚后，
  Run importer 使用 `(budget_obligation_intent_id, authority event identity/digest, expected old obligation
  state/phase, expected successor identity)` 在一个 Run DB 本地事务执行以下唯一 transition：
  `missing→open(shortfall_open)`、`open(shortfall_open)→open(reconciled_pending_disposition)`、
  `open→failed`、`open→resolved`（包括 recovery event 驱动的
  `open(authority_unavailable_open)→resolved`），或
  `open(reconciled_pending_disposition)→resolved + missing successor→open(recovery_probe_open)`；最后一种
  `replace_open` 必须在同一事务解决旧 obligation 并创建稳定 successor obligation，不能留下零 obligation
  或两个可领取 obligation 的中间态。

  每次 CAS 的同一 Run DB 事务必须追加不可变
  `budget_obligation_transition_receipt`。稳定
  `transition_receipt_id=H("budget_obligation_transition:v2" | budget_obligation_intent_id |
  authority_event_identity_digest | old_obligation_id/state/phase | transition | new_obligation_id/state/phase |
  imported_sequence/digest)`；receipt 保存 Run DB instance、activation、checkpoint version/digest 与 transition
  后的完整 budget-obligation set digest。重复导入严格返回原 receipt，旧状态、successor 或 payload 冲突
  fail closed。

  authority importer 的外部输入只有 `transition_receipt_id`；它先按第 8.2 节从 activation 固定 canonical
  Run DB 回读同事务 `budget_obligation_transition_receipt` 与 `run_authority_import_fact`，关闭快照后再在
  `authority-anchor.lock` 内重验原 event/activation/DB instance/expected transition 完全匹配，以稳定
  `transition_ack_id=H("budget_obligation_transition_ack:v2" | transition_receipt_id | receipt_digest |
  authority_event_identity_digest)` 追加并补锚唯一 `budget_obligation_transition_acked` event，同时写
  authority-owned append-only `budget_obligation_ack_projection`。该投影至少保存 source/result/disposition
  event、旧/新 obligation identity/state/phase、Run receipt digest、ack sequence/digest 与 branch。authority
  不把 Run obligation 复制成自己的业务状态，也不读取其他 Run DB 业务表；它只从 canonical
  receipt/provenance 持久证明“指定 Run CAS 已真实提交并被确认”。caller DTO、内存 receipt 或回滚事务不能生成 ack。
  Run DB 再幂等导入该 ack tuple；同一 Run DB 事务既保存 `budget_authority_ack_imported`，又追加不可变、
  **单向** `budget_authority_ack_import_receipt`。稳定
  `ack_import_receipt_id=H("budget_authority_ack_import:v1" | transition_ack_id | ack_sequence/digest |
  run_database_instance | activation_id | checkpoint_version/digest | post_import_budget_obligation_set_digest)`；
  同事务两行共享稳定
  `ack_import_commit_id=H("budget_authority_ack_import_commit:v1" | transition_ack_id |
  ack_import_receipt_id | run_database_instance | activation_id)`。重复导入只返回原 receipt，任一字段冲突
  fail closed。

  final importer 的外部输入只能是 authority 已知 activation 下的 `ack_import_receipt_id`，不得接收调用方
  提供的 receipt DTO、checkpoint、obligation set 或 path 自证。它先从 authority activation 记录解析已固定
  的 Run DB canonical absolute path/path digest/instance ID，以 SQLite `mode=ro` + `query_only` 打开该唯一
  文件，并在一致性只读快照中直接查询 canonical `budget_authority_ack_import_receipt` 行及同事务绑定的
  `budget_authority_ack_imported` 行。两表均 append-only，UPDATE/DELETE trigger 拒绝变更，并以
  `ack_import_receipt_id`、`transition_ack_id`、activation 和同一 `ack_import_commit_id` 建 UNIQUE/FK/完整
  约束。final importer 必须从实际行重算 receipt ID/digest，并与原 transition ack projection、Run DB
  instance、activation、checkpoint 和 obligation-set digest 全等；无行、仅有 caller DTO、路径/instance/
  commit ID/schema version 不符或数据库副本都返回 `retry_later`/fail closed，绝不生成 confirmation。它不写
  Run DB；读快照结束后才获取 `authority-anchor.lock`，重新验证 activation/ack projection仍未改变，再提交
  authority batch，因 receipt 行不可变而不存在 TOCTOU。该只读存在性核验是“authority 不读 Run 业务状态”
  的唯一窄例外；authority 仍不得查询或推断 Candidate、N、Panel、work 或 obligation 业务表。

  authority 从持久行计算独立语义
  `final_state_digest=H("budget_authority_ack_import_state:v1" | transition_ack_id | ack_sequence/digest |
  ack_import_receipt_id/receipt_digest | run_database_instance | activation_id | checkpoint_version/digest |
  post_import_budget_obligation_set_digest)`。该 digest **明确排除** confirmation event sequence/digest、
  `batch_operation_id/index/count`、batch ID/digest、`run_reopened` event/epoch 与其他落盘元数据。
  final importer 追加唯一 `budget_authority_ack_import_confirmed` event，同时写 append-only
  `budget_authority_ack_import_projection`；confirmation event payload、projection core、proof、probe signer、
  blocker 终态化、新 epoch allocator、Gateway authorization 与后续 `run_reopened` 全部绑定同一
  `final_state_digest`。projection 另存 confirmation event sequence/digest 与 batch ID/digest 作为不参与
  `final_state_digest` 的审计元数据；所有 event digest 完成后才计算 batch digest，因而不存在摘要自引用。
  它不触发新的 Run CAS，Run 不再为它返回 receipt/ack，因此确认链在这里单向终止，不会递归。上述门禁
  只认**已补锚 batch 中的 final_state_digest + final projection**，不能只认第一阶段
  `budget_obligation_ack_projection`。Run 后续导入同 batch 的 `run_reopened` 或 completion proof 时仍须按
  authority sequence 校验并保存 final-confirm event identity，但该只读链镜像不是新的业务 CAS，也不再产生
  回执；authority 的安全决策不等待这个镜像。

  完整链为 authority source event commit→anchor→Run CAS/transition receipt→authority transition-ack
  commit→anchor→Run ack import/final receipt→authority final-confirm commit→anchor。任一 crash gap和两个
  importer 并发都只能接管同一 identity。`create_open` final confirmation 未完成前 Run
  completion/recovery 一律视为 budget blocked；`record_reconciled_pending_disposition` final confirmation
  未完成前不得冻结 disposition；`replace_open` final confirmation 未完成前不得签发 recovery probe；
  `resolve_open` final confirmation 未完成前不得 N≥1/N=0 closing 或签 completion proof；`fail_open` final
  confirmation 未完成前不得 fatal terminal receipt/release。authority 自身 gate/scope 始终按 canonical
  event fail closed，不依赖 Run DB 暂时滞后的公开投影。Run importer 必须按 source authority sequence
  严格递增处理，不能跳过 create/result/disposition/recovery 的任一前驱 event 或 ack；
- 若同 reconciliation ID 已存在，只校验原 episode/seal/shortfall set、账单 artifact、cutoff、pricing digest、逐 attempt
  actual/delta/allocation 与既有 event tuple 后原样返回，绝不按已含 adjustment 的新 total 再算或重复追加；相同唯一键内容冲突直接
  `fatal_budget_integrity`。event commit/anchor、Run import、close/reopen 任一 crash 与两个恢复者并发都
  只能接管同一 reconciliation；
- 修正后的 `effective_committed≤7,000,000` 且官方 artifact 证明账单 final 时，`budget_reconciled` 只递增
  integrity epoch、记录货币事实和 current guard，不终态化 reconciliation blocker。Run DB 只有在上述
  result transition ack 的 final confirmation 已完整补锚、cutoff 内 TikHub attempt 全部 billing-terminal、已取得 Candidate/model
  work 全部 terminal、无 in-flight completion dependency 后，才能在一个本地事务重算并冻结
  `candidate_model_drain_digest`、`eligible_set_digest`、稳定 N、原 TikHub frontier digest 与 checkpoint
  version/digest，并追加不可变 `reconciliation_disposition_intent`。稳定 ID 为
  `H("budget_reconciliation_disposition:v1" | reconciliation_id | activation_id | integrity_epoch |
  candidate_model_drain_digest | eligible_set_digest | N | frontier_digest | checkpoint_digest |
  branch | new_guard_digest_or_NO_GUARD)`；同一 reconciliation 只能有一个内容一致的 intent。branch 只能是：

  - `close_with_panel`：稳定 N≥1；
  - `recover_with_probe`：稳定 N=0，且新的 `certified_request_maximum` 已绑定当前账号/计划/凭证、覆盖新
    结算窗口，并满足 `effective_committed + next_worst_case≤7,000,000`；
  - `close_without_panel`：稳定 N=0 且无可容纳的下一请求。

  authority 不读取 Candidate/model 等 Run DB 业务表，也不按瞬时 N 猜分支；disposition importer 的外部输入
  只有 `reconciliation_disposition_intent_id`，必须先按第 8.2 节从 canonical Run DB 回读同事务 intent/
  provenance 并重算冻结的 N/drain/eligible/frontier/checkpoint digest。关闭快照后，它在同一
  authority-anchor 事务重验 reconciliation/result/activation/integrity、expected reconciliation blocker ID/
  source digest、完整 blocker-set/gate epoch、新 guard 与 branch 后，追加唯一
  `budget_reconciliation_dispositioned` event。`close_with_panel|close_without_panel` 在该事务解决
  reconciliation blocker、创建不可逆 permanent-close blocker、永久关闭 scope，并声明 desired Run
  transition=`resolve_open`；`recover_with_probe` 则解决 reconciliation blocker、创建绑定新 guard 的
  provisional recovery-probe blocker，并声明 desired Run transition=`replace_open` 及稳定
  `budget_recovery_probe_obligation_id=H("budget_recovery_probe_obligation:v1" | disposition_intent_id |
  guard_digest | frontier_digest)`。Run importer 必须按上一段生成 transition receipt，authority 持久
  transition ack、Run 导入并生成 final receipt、authority 再补锚 final confirmation。final confirmation 前，
  close 分支不能 closing/proof，recover 分支不能签 probe token；其后也只有
  recovery-probe blocker 是完整集合中唯一 open reversible blocker、无其他 open/failed obligation时才可签
  付费 probe，防止明知无法 reopen 仍消耗预算。此后
  owner-safe availability-healthy probe 的 authority 结果事务先保持 recovery-probe blocker state=`open`、
  把其 kind-specific phase 置为 `recovered_pending_run_ack`，追加 desired Run transition=
  `resolve_open(successor)` 的唯一
  `budget_recovery_probe_succeeded` event，但仍保持 provisional fence。Run importer 解决 successor obligation并
  生成上述 transition receipt；authority 先导入/补锚 transition ack，仍保持 blocker phase=
  `recovered_pending_run_ack` 与 provisional fence。Run 导入该 ack并生成 final receipt 后，authority final
  importer 才能在一个已定义的 event batch 内追加 `budget_authority_ack_import_confirmed`、终态化自己的
  recovery-probe blocker并重新投影完整 blocker 集合：集合为空才追加 `run_reopened`，否则追加
  fence-retained。`run_reopened` 必须递增 admission/claim epoch并绑定上述 `final_state_digest`；Run 只有在
  导入该 `run_reopened` event 后才能创建绑定新 epoch 的本地 claim，Gateway 也只接受 authority 已打开
  epoch 与同一 `final_state_digest` 的 dispatch authorization，并拒绝全部旧 epoch authorization。因此
  transition ack commit、Run ack import/final receipt、authority final confirmation/run_reopened、Run 导入
  reopen 之间的每个 gap 都是零普通 socket-send。因而 probe 只解决自己的 blocker/
  obligation，不会清掉其他项。intent 之后的迟到旧-generation
  Candidate/model result 因 frozen drain/checkpoint CAS 被拒绝，不能把 N=0 分支事后改成 N≥1；
  旧的、已经被 actual 击穿的 certified maximum 永远不能复用。若修正后总额 >7 美元则使用上述唯一
  `budget_integrity_failed` 分支并返回 `fatal_budget_integrity`。对 event chain/anchor mismatch 等无法安全
  追加事件的信任链破坏，后续 activation/reserve/dispatch 的强制全链校验本身永久 fail closed；不得靠
  release、重建投影或换 Run 绕过。账单暂不可得时保持
  action-required；普通轮询、刷新、Worker 重启或普通用户操作都不能完成对账或 reopen；
- authority 恰好领先 anchor 一个完整 event batch、或已锚 proof 尚未导入 Run DB，是可证明的 crash gap，
  只走幂等 `retry_later` 修复。authority/anchor 暂时不可访问时必须按 seal phase 唯一投影：
  `completion_source_admission=open` 才走 `budget_integrity_action_required` 并建立 pre-seal recovery saga；
  Run 来源准入或 authority completion 已 seal 后只走绑定既有 source/proof/release 的
  `post_seal_authority_retry`/`retry_later`。可访问但发生 digest mismatch、sequence 回退、领先不止一个 batch、
  尾部不是完整 batch或 proof tuple 与链冲突时视为信任链已破坏，直接
  `fatal_budget_integrity`，不得自动选择某一副本继续；
- 公开报告显示实际样本与停止原因，内部审计同时显示保守承诺成本、可验证实际成本和价格 digest。

任何需要真实 TikHub 的连通性探测也属于本预算并必须先预留；零成本 preflight 本身不得偷偷调用
TikHub。预算作用域 ledger 只能追加结算事实，不能因 Run 失败、数据库重启或人工刷新而回退。

这套算法只有在第 8.1 节 `certified_request_maximum` 已机器验证时，才以
`effective_committed` 保证本里程碑真实费用累计不超过 7 美元。`actual_cost` 只指 Provider 能关联到
具体 attempt 的真实结算值，不能与 effective committed 混称。若当前账户价格无法形成不可突破的
最高收费证明，真实 Run 必须在用户可见 StudyRun/activation 之前以零 TikHub 调用停止，不能用“请求数
大概等于多少钱”、当前价格网页或事后对账替代。Provider 违反已冻结逐请求官方合同属于外部信任边界
破坏；系统仍会在首个冲突 decision 原子封锁并取证，但不得谎称能撤销已发生的外部扣费。

## 9. 所有成功停止原因共用的 closing 屏障

预算 authority 为每个真实 Run 持有唯一 `run_admission_gate`，包含
`open | provisional_fenced | reconciliation_fenced | permanently_fenced`、admission epoch、close request
ID/reason、`base_admitted_watermark`、单调 `probe_tail_watermark`、`effective_admitted_watermark` 与
`watermark_frozen`。所有 reservation 和 dispatch 只读取 authority-local gate，不能
依赖 Run DB 的瞬时投影。`reconciliation_fenced` 是价格证明失效后的专用状态，禁止新 reservation、
circuit probe 和尚未线性化的 send；它不能被普通 provider recovery reopen。

gate 的 state/reason 只是 authority 内 `run_admission_blocker` 集合的确定性投影，不是可被后一故障覆盖
的单槽字段。每个 blocker 至少包含稳定 blocker ID、activation、kind、source event/digest、owner
(`authority_tikhub | run_model_import | budget | terminal`)、fence class
(`provisional | reconciliation | permanent`)、`open | resolved | superseded | failed`、可选 kind-specific phase
与创建/终态 sequence。budget recovery blocker 的 open phase 至少包含
`probe_ready | probe_in_flight | recovered_pending_run_ack`；phase 变化不能被误投影为 resolved。
相同 identity 唯一；不同 TikHub circuit、DeepSeek model pause、budget reconciliation、target/cost/
exhausted close、abort 与 completion seal 可以并存。投影优先级固定为 permanent/failed > reconciliation >
provisional > open；公开 primary reason 只取最高优先级安全摘要，不能删除其余 blocker。

第一个 blocker 使 gate 从 open 进入 fenced 时才建立 base watermark；fenced 期间新增同级 blocker 不重置
base、不扩大普通 attempt set，只递增 dispatch-kill epoch并撤销可能的 probe。更高优先级 blocker 按既有
probe tail 冻结 effective watermark；较低 blocker 的恢复绝不能降级它。移除一个 blocker 不倒退 epoch/
watermark；最后一个可逆 provisional blocker 只能由成功 availability probe 的组合 CAS 打开 gate。

恢复只能以 expected blocker ID/source digest/generation 终态化自己拥有的 provisional blocker。authority
在同一事务重新投影完整集合：若仍有任何 open/failed blocker，追加唯一
`recovery_acknowledged_fence_retained`，保持现有 gate/fence epoch，绝不写 `run_reopened`；只有 blocker
集合为空、gate 仍是可逆 provisional、base attempt set 已终态、无未决 token/lease 且全部组合 CAS 通过，
才可由 availability-healthy probe 的同一事务追加 `run_reopened` 并设为 open。reconciliation、permanent、abort 与
completion-seal blocker 不可被模型或 TikHub provider recovery 移除；恢复 receipt 即使合法也只能被
确认并保留 fence。任何 blocker import/ack 未完成时均按仍 blocked 处理。

第一次从 `open` 进入 `provisional_fenced` 时，authority 把事务前最大 admitted sequence 写为 base，令
probe tail=base、`watermark_frozen=false`。此后普通 reservation 全部拒绝；只有第 12.1 节同一 authority
事务签发并消费的一次性 probe token 可以创建一个新 attempt。该 token 只能在 base attempt set 全部
billing-terminal、所有 pre-fence issued attempt 已 no-send 终态化，且 Run DB 已导入对应 drain digest 后
签发；并原子、单调推进 probe tail 到该 attempt
的 admitted sequence。由于 provisional gate 下不存在其他合法 reservation，base 到 probe tail 之间只会
出现 authority 事件与被显式授权的 probe attempt。任何永久 close、shortfall、abort 或 completion-seal
转换必须先冻结 `effective=max(base, probe_tail)` 及其 attempt-set digest，随后
`watermark_frozen=true`；冻结后 probe token 失效且 watermark 永不再增。所有“watermark 内”校验均指
这个 effective watermark 与冻结 attempt set，而不是初始 base。

`target_reached`、`evidence_exhausted`、`tikhub_cost_cap`、`source_technical_limit` 和排空后升级的
`tikhub_unavailable` 都不能从
`open` 直接跳到 `closed`。永久关门使用以下可恢复 saga：

1. Run-owned reason 必须先按第 8.2 节提交并 canonical import 唯一 `run_close_intent`；authority-owned
   `tikhub_cost_cap` 则由 Admission ledger 在拒绝超额 reservation 的同一 authority 流程直接产生。两者都在
   `authority-anchor.lock` 内，以 authority 的 `BEGIN IMMEDIATE` 追加/补锚唯一 `run_fenced`
   event，并创建对应不可逆 permanent blocker。若 gate 为 open，投影为 `permanently_fenced`、递增 admission epoch，并把该事务之前已
   admission 的最大 event sequence 同时写为 base/probe tail/effective watermark；若 gate 为
   provisional，则冻结当前 `effective=max(base, probe_tail)`。两类都同时冻结 attempt-set digest 与
   `watermark_frozen=true`；
2. reservation 与 fence 争抢同一 authority 写事务，结果只能是“reservation 先提交并被纳入
   watermark”或“fence 先提交，reservation 零 HTTP 拒绝”；但 reservation 先提交只证明成本已承诺，
   **不赋予 fence 后继续 socket-send 的能力**；
3. fence 事务同时递增 `dispatch_kill_epoch`。所有当时仍为 `issued`、尚未提交 `dispatch_started` 的
   attempt，无论是否位于 effective watermark，都按第 8.2 节的 `NO_SEND/NO_RECEIPT` conservative orphan
   终态化并保留全额 reservation；只有 fence 前已经线性化为 `dispatch_started` 的 attempt 可以继续
   等待 settlement。因而 target 达成后的新 socket-send 数严格为 0，竞态只有“send 先提交并结算”或
   “fence 先提交并 no-send 终态化”；
4. authority-owned reason 由 Run importer 读取 event，Run-owned reason 则由 Run importer 导入对应
   `run_close_fence_ack`；Run DB 以 authority event 内的稳定 `close_request_id` 幂等投影 `intake=closing`、
   close reason、fence epoch/watermark 与 `closing_started_at`。若进程在 authority commit 后、Run 投影前崩溃，恢复器先读 authority event/ack
   再补投影；Run checkpoint 不得覆盖或重新打开 authority fence；
5. 将尚未 admission 的 search/post/comments/expansion work 终态化为
   `closed_unexecuted:<close_reason>`，不得标为 exhausted；
6. 等待 watermark 内 `dispatch_started` attempt 成功、失败或 orphan 终态，接纳其晚返回证据，并完成
   对应 Candidate；watermark 内的 no-send attempt 已是账务终态，不生成虚假 Provider 结果或 Candidate；
7. 所有 attempt/Candidate 终态后，在 Run DB 同一事务重算并验证 collecting/Candidate 阶段全部 DeepSeek
   gate、circuit、work、lease 终态且 model obligation 为零，全部 pre-seal proof source 已完成
   projection/Run ack、所有 budget recovery/transition 已 final-confirm，再写 eligible total、
   `eligibility_commit_sequence`、拟议 completion outcome、
   `collecting_model_terminal_digest` 与不可变 `closing_ready_digest`；该事务还必须验证全部 close intent 已 ack，
   按第 8.2 节原子 seal `completion_source_admission` 并写 `run_completion_barrier_receipt`。此时 `intake` 仍为
   `closing`，不得提前宣称步骤完成。仅 N≥1 时在该事务写 Panel snapshot；N=0 必须证明 snapshot 不存在；
8. canonical barrier importer 补锚 `run_completion_barrier_imported` 并把 ack 导入 Run DB；seal 后若用户
   cancel/local fatal，按 terminal-control 专用合同竞争且只改变本地最终 outcome，不重开 proof-source admission；
9. authority 只在 barrier projection 有效时按第 13 节生成并补锚 `run_budget_drained` proof；
10. 恢复器校验 authority chain/anchor 后，把完整 proof tuple 幂等导入 Run DB；
11. N≥1 时，`complete_step` 在一个 Run DB 本地事务内同时校验 proof tuple、checkpoint、
    `closing_ready_digest` 与 snapshot，最后原子写入 `intake=closed` 和唯一成功 completion outcome；
    N=0 时改由第 13 节 `terminalize_collection_without_panel` 完成失败终态。

TikHub 鉴权、账户、未知价格或全局故障使用 `provisional_fenced`，不能直接销毁 frontier：authority
先以稳定 source identity 创建 TikHub provider provisional blocker，按同样竞争规则禁止普通 Admission，
建立 base/probe-tail watermark，Run 投影为
`provider_pause_draining`；随后把所有未 `dispatch_started` 的 issued attempt 按 no-send 规则终态化，只
排空已真正发送的 TikHub attempt 和本地/DeepSeek Candidate。若排空后 eligible total≥1，临时 fence
升级为永久 fence 并进入下述完成判定；若仍为 0，则保持原 TikHub frontier 和安全 action code，返回
`action_required`。内部修复只允许重新武装原 work 并保持 gate provisional；当前 effective watermark
已终态、无待结算 Candidate、完整链锚、`scope_lifecycle=open`、`scope_integrity=verified` 和价格/凭证
证明都通过后，由 Scheduler CAS `open→half_open` 并签发一次性 probe。只有该 probe 的 provider-
availability outcome 为 healthy 的 authority
事务才能同时把 circuit 设为 `closed`、解决其 TikHub provider blocker、重新投影完整 blocker 集合；
仅当集合为空时才追加 `run_reopened`、递增 admission epoch并重开原 frontier，否则追加
`recovery_acknowledged_fence_retained`；
probe 失败继续 provisional，并按第 12.1 节回到 open/backoff 或达到上限后 suspended。普通 Worker、
轮询、刷新、prepared/import receipt 或“配置已修复”本身都不能 reopen。若排空期间 DeepSeek 也全局不可用，
保持 provisional fence 与原 Candidate 的 `action_required`，不得跳阶段。

collecting 阶段任一 model-blocking transition（transient circuit open/suspended、鉴权/全局、stage-wide
contract action-required）都按第 12.1 节创建 model blocker并 provisional fence TikHub，保存原 TikHub
frontier 与模型 work 后进入 `retry_later/action_required`；model availability 恢复、business 后继持久化且
该 blocker 获得 authority ack 前不得 reopen TikHub，其他 blocker 仍在时继续保留 fence。回答或报告阶段本来
没有 TikHub work，只需原位恢复对应模型 work。用户取消与 fatal internal 不走 Panel，但 completion seal
前必须先在 Run DB 同事务写 canonical `run_abort_intent`/provenance，并由第 8.2 节 ID-only importer 在
authority 追加唯一 `run_abort_requested`；该 event 与 reservation、probe token 和
`dispatch_started` 竞争同一锁，递增独立 `dispatch_kill_epoch`，撤销未 send-committed 的 claim、Envelope
与 probe token。它不覆盖 budget-integrity obligation，固定后继为：

- `open`：同一个 `run_abort_requested` 事务把 gate 设为 `permanently_fenced`，令 base/probe tail/
  effective 都等于当前最大 admitted sequence，并冻结 attempt set；
- `provisional_fenced`：同一事务先把已经合法 admission 的 probe tail 纳入 effective watermark 并冻结，
  再升级为 `permanently_fenced`；`reconciliation_fenced` 复用其已冻结 effective watermark。两者都不
  接纳新的 attempt；已有 reconciliation obligation 继续保持；
- 已 `permanently_fenced` 但尚未 completion sealed：不写第二个 fence、不改 watermark，但仍必须写或
  幂等复用 `run_abort_requested`，使 authority-local Gateway 能看到 dispatch kill；
- 以上三类中，abort 前尚未 `dispatch_started` 的 issued TikHub attempt 一律零 socket-send，以保留全额
  reservation 的 orphan settlement decision 终态化；abort 前已经 `dispatch_started` 的 attempt 只允许
  结算且禁止 retry。Run DB 随后 CAS 为 `cancelling`/fatal draining，所有 TikHub、Candidate、模型 work
  与可能的预算 obligation 合法终态后才写 cancelled/internal failure；
- 已 `completion_sealed`：合法 proof 已证明不存在 dispatchable TikHub attempt，authority 不再写 fence、
  abort 或修改 proof。用户取消、或不影响已导入 proof/activation identity 的下游本地 fatal，只在 Run DB
  以 proof import digest、activation ID、step version 和 obligation set 做完整 CAS，停止新模型发送，把
  in-flight 模型工作结算/孤儿化后写 cancelled/internal failure，再生成 terminal receipt/release；若此时
  仍发现 dispatchable TikHub attempt，属于 proof/invariant 损坏而不是普通取消；
- 若 fatal 已破坏 completion proof、activation、scope integrity 或 receipt 身份，不能走普通 internal
  failure/release，必须创建 budget-integrity obligation 并保持 active slot，直到内部恢复或
  `fatal_budget_integrity`。公开取消可以优先显示，但 abort 后迟到的 pre-abort settlement 仍可创建
  reconciliation episode；对账结束前不能 release。

Candidate 策略按 close reason 分开：

- `target_reached`：不再发送尚未 admission 的 Candidate-profile；将它们终态化为
  `not_needed_target_reached`。已在途模型结果可以审计落库，但不得改变 `eligibility_commit_sequence` 前 200 人
  eligible snapshot；超出者标为 `not_selected_target_reached`。一旦前 200 的本地稳定 snapshot 已
  成立，所有额外 Candidate-profile（包括 in-flight、blocked 与 unsent）都不是完成依赖：成功结果只
  进审计，transient/global/content 失败统一终态化为 `not_needed_target_reached`，不得把 Run 反向改为
  `action_required`；
- `evidence_exhausted`、`tikhub_cost_cap`、已升级的 `tikhub_unavailable`、`source_technical_limit`：对
  watermark 内所有证据产生的 Candidate 完成字段级画像结算，且不得生成新的 TikHub work；
- 若 authority-owned `tikhub_cost_cap` 或其他兼容永久 fence 已先成立，排空中的 Candidate 令 N 达到 200
  只在 Run DB 重算 proposed/final outcome 与前 200 snapshot，不创建新的
  `run_close_intent(target_reached)`，也不改写首个 close trigger reason；completion barrier seal 前统一冻结最终 N。
- Candidate transient 在当前 recovery generation 使用最多 3 次总尝试和持久退避；耗尽后以
  `ambiguous/technical_failure` 终态结算，不得永久阻塞 closing；
- 除上述已证明 target 的额外 Candidate 外，Candidate DeepSeek global failure 保持
  `action_required`，因为结果仍可能改变有限 Panel；内部修复后从精确 batch/work set 恢复 closing。
  进入 answering 后，Response/Report 自身的 DeepSeek 故障仍按第 12 节 action-required，不能借 target
  snapshot 跳过；

Candidate 进入 eligible 时，Repository 在同一写事务分配全 Run 单调 `eligibility_commit_sequence`；
target snapshot 固定取该序列前 200，而不是依赖并发模型返回的墙钟顺序。针对“先暂停、后达标”竞态，
定义可恢复 `target_override` saga：若 N=199 时 Candidate A 的 global failure 已把 gate CAS 为
`paused_global`/action-required，而仍在途的 B 随后成功并使 N=200，B 的提交事务必须冻结前 200、写
`run_close_intent(close_kind=target_reached)`（历史字段名 `target_close_intent` 只允许作为兼容 view，不得成为第二个 writer）
和 snapshot digest。collecting Handler 随后仅以 `close_intent_id` 调 canonical importer，把 authority provisional
fence 升级为永久 target fence；Run 导入 `run_close_fence_ack` 并完成投影后，一个本地 CAS 同时验证原 Candidate obligation ID/digest、gate generation、
target digest 与 fence epoch，把 gate 改为 `closed`，仅 supersede 该 Candidate-stage obligation，把
`blocked_global`/`unsent` 改为 `completed` 且 terminal reason=`not_needed_target_reached`，并把其他
in-flight 标为 `completion_dependency=false`。这些 in-flight 仍须由 ledger 结算为成功、明确失败或
orphan，随后统一转 `completed/not_needed_target_reached`，所以最终不存在未结算 work；其结果不能改写
已冻前 200。任一 crash 都从同一 `close_intent_id` 接管，不要求 owner 增加 recovery generation，也不
回到 action-required。
- 任意 close reason 排空后统一重算 `eligible_total`。若 ≥200，稳定截取 `eligibility_commit_sequence`
  前 200 作为 Panel
  snapshot，返回 `complete_target`、`sample_target_met=true`；最初成本/技术/耗尽触发原因仅作为
  审计 `close_trigger_reason` 保留。只有 1..199 才按真实原因返回 `complete_exhausted` 或
  `complete_limited`、`sample_target_met=false` 并冻结全部 N 人；
- 成本上限或真实 evidence exhaustion 排空后 N=0 返回 `no_valid_persona`；technical/content 聚合失败
  N=0 返回诚实 `fatal_source_technical`。任何 N=0 技术路径都不得先销毁 frontier 再声称可以
  action-required 恢复。

冲突优先级固定为：用户取消 > budget integrity breach/tamper > 会破坏 snapshot/proof 的 fatal internal
> 已持久化且验证通过的 target snapshot > 仍影响 Panel 的 Provider action-required >
exhausted/limited completion。已建立 `run_close_intent(close_kind=target_reached)` 时，Candidate-stage paused/action-required
必须按上述 CAS 被 target 覆盖；预算完整性失败仍不得被 target 覆盖。该优先级
只决定公开主状态与允许执行的业务工作，不会 resolve 低优先级 obligation。它只允许忽略与前 200
无关的额外 Candidate-profile，绝不允许忽略预算完整性、回答或报告失败。

这样既不会因最后一页尚未画像而丢失真实 Persona，也不会让 in-flight 证据成为孤儿，或在停采后
悄悄继续花 TikHub 费用。

## 10. 时间边界

旧 `collection.time_limit_seconds` 不得继续覆盖 Panel、回答和报告阶段。新语义分离为：

- 采集调度软阈值：只影响优先级和观测，不结束 Run；
- 单次 Provider timeout：只结算当前 attempt；
- Worker lease/heartbeat：只决定是否由另一 Worker 恢复；
- 下游阶段各自的 retry/timeout：不继承采集耗时；
- 若未来配置采集 hard wall-time，必须使用与 `tikhub_cost_cap` 相同的 closing 屏障，并满足第 7 节。

因此一个 Run 采集超过 30 分钟后，不能再让下一次 reservation 抛出未分类异常，也不能阻止已采集
样本完成回答和报告。

DeepSeek 不使用跨阶段的产品成本硬上限。现有类似 `max_model_calls=260` 的全 Run 固定上限不得继续
阻断 Candidate 结算、N 人回答或报告合成；否则即使 TikHub 停采正确，下游仍会被另一个预算机制
截断。防失控由 canonical work 数、一人一次幂等键、每个 recovery generation 最多 3 次自动尝试和 Worker lease
保证，而不是用一个无法覆盖 `Planner + Candidate + N Responses + Report` 的常数预算。

## 11. Candidate 字段级容错与入选标准

### 11.1 可执行的单一合同

DeepSeek Prompt、wire schema、本地规范化器和 canonical validator 共享同一组枚举、条件和
Evidence ID 规则，但职责分两层：

- **wire schema** 只保证 response envelope、candidate 边界、candidate ID、dimension ID 和字段可定位；
- **canonical schema** 在逐 Candidate、逐字段规范化后严格保证值类型、状态、reason 与 Evidence 角色。

因此完整 envelope 可以先进入规范化器，不会因为一个 `NA` 带值就整包提前失败。缺失 candidate ID、
无法解析 envelope 或无法把结果关联到输入 Candidate 时，按第 12 节做有限重试并只终态化受影响
Candidate；同批合法 Candidate 不得回滚。

canonical 规则为：

- `status=NA` 时 `value` 必须为空；
- reason code 只能来自公开白名单；
- Candidate 维度只能引用相对于该 Candidate 标记为 own-expression 的 Evidence ID；
- Evidence 角色由本地账号归属确定：同一帖子对帖子作者是 `author_expression`，对评论者是
  `post_context`；评论对其作者是 `comment_expression`，父评论对回复者是 `parent_context`；
- 模型不能改变 Evidence 角色，也不能让评论者引用帖子作者的原文作为自己的观点；
- 多标签维度保持数组，单值维度保持字符串；
- 未提供证据的动态维度明确为 `NA`，不猜测、不补全。

### 11.2 字段级规范化

完整 JSON envelope 可解析时，每个动态维度独立校验：

- 合法且有 Candidate 自身证据：保留；
- `NA` 但带值：清空值并保留 `NA`；
- reason code 非法：该字段转为 `NA/invalid_dimension_output`；
- 只引用 context：该字段转为 `NA/no_candidate_expression`；
- 类型错误：该字段转为 `NA/invalid_dimension_output`。

局部字段转 `NA` 不触发额外 DeepSeek 修复调用，也不把整个人标为 `invalid_response`。原始模型
输出、字段错误码和安全 fingerprint 进入内部审计。

模型返回的 Candidate 顶层 `validity`、`reason_code`、`evidence_depth` 与 `cohort_eligibility` 同样只是
wire hints，不能直接成为 canonical 枚举或让整个人抛错。除 candidate ID 缺失/错配、envelope 无法
关联或决定相关性的核心布尔值不可解析外，顶层字段按本地事实重建：

- `validity` 由第 11.3 节的自身表达、信号质量、相关性和组织账号规则推导；
- `reason_code` 由本地分支固定映射；模型的未知/不安全 reason 只留 raw audit；
- `evidence_depth` 按去重后的 candidate-own expression 数确定：1=`thin`、2=`moderate`、≥3=`rich`；
- `cohort_eligibility` 由本地约束集合和逐约束证据 verdict 推导：无硬约束=`not_applicable`，任一明确
  冲突=`contradicted`，全部有自身证据=`evidenced`，其余=`unknown`。

PlanCheckpoint 必须从原始 Query 冻结逐项 `hard_constraint`，每项含稳定 `constraint_id`、类型与原文
边界；不允许模型在 Candidate 阶段新增人群约束。Relevance wire 只把 `relevant` 作为顶层布尔判断，
并为每个 frozen constraint 输出一条
`constraint_id → verdict(evidenced|unknown|contradicted) + own_expression_evidence_ids`。没有硬约束时该
集合必须为空。本地要求 frozen ID 恰好各出现一次、拒绝重复/未知 ID，并逐 ref 验证确属该 Candidate
自身表达；context-only、缺失、非法 verdict 或无合法 own ref 的 `evidenced/contradicted` 只把该约束
规范化为 `unknown` 并记录安全审计，不淘汰有效 Persona。只有 `relevant` 缺失/非法或 Candidate envelope
无法关联才是 item 级 model-contract failure，按第 12 节有限重试。

本地映射固定为：`relevant=false` 才是 `not_relevant`；`relevant=true` 的 Candidate validity 仍按第
11.3 节判断，约束证据不足只影响 cohort/Panel 资格，不得再把整个人拒绝为
`target_constraint_not_evidenced`。因此“有效证据 + 枚举/约束字段漂移”不会毒化整个 Persona。

### 11.3 Candidate 有效性与 Panel 人群资格分离

Candidate Validity 只需同时满足：

1. 有至少一条自己的非空表达（评论者的评论，或作者的该篇帖子原文）；
2. 表达不是纯表情、灌水、广告、无意义复制或结构垃圾；
3. 表达与原始研究 Query 或 Planner 的某个研究方向相关；
4. 不是明确官方组织账号；

以上四项只决定表达是否有效；重复只决定幂等写入与增量收益，不得把原本有效的 Persona 改判为
invalid。同一账号后续出现新的、非重复且相关的表达仍是 usable Evidence，并
幂等合并到同一 Run Persona/PersonaVersion；它的 `new_unique_persona_gain=0`，不会重复增加 N。
只有相同 `(source object, expression author)`，或同一账号的相同规范化内容 hash 才直接跳过；不同
账号即使短文本相同也必须分别做信号有效性判断，不能被全局文本去重吞掉。动态维度缺失、只有一个
有效观点、画像不完整都不是 Candidate 淘汰理由。有效 Candidate 进入 provisional valid pool。

若原始 Query 存在明确年龄、地域、职业、经历等人群硬约束，另计算 Cohort Eligibility：

- `evidenced`：Candidate 自己的证据正向支持全部硬约束，可进入本 Run eligible pool；
- `unknown`：证据不足，保留有效 Persona，但不计 Panel N；
- `contradicted`：证据直接冲突，不进入本 Run eligible pool；
- `not_applicable`：Query 没有硬人群约束，有效 Candidate 直接 eligible。

不得通过 `fetch_account`、模型猜测或“没有反证”把 unknown 提升为 evidenced。公开 provisional
Persona 与 Panel eligible N 必须使用清晰口径，不得把 valid 但 unknown 的人数显示成可冻结 Panel。

## 12. 跨阶段 Provider 失败承接

Provider 分类不能只存在于 collecting。Query Planner、Candidate Profile、Persona Response 和
Report Compose 共用以下 `StepProviderOutcome`：

| 事实 | 统一结果 | 持久状态与后继 |
|---|---|---|
| 请求成功且语义合法 | `success` | 原子持久化结果，继续 canonical 后继 |
| timeout/5xx/可恢复网络故障 | `retry_later` | 同一业务 work，递增 retry cycle，退避后恢复 |
| 鉴权/余额/全局 Provider 故障 | `action_required` | 保存安全 action code，内部修复后 CAS 恢复 |
| 已知 item 级内容失败 | `item_terminal_failure` | 只终结当前 item，不升级为 Run internal failure |
| 本地 checkpoint/CAS/引用损坏 | `fatal_internal` | 零新调用 fail closed |

### 12.1 持久熔断器合同

熔断器不是隐藏在进程内存里的异常计数。Run DB 持久化 DeepSeek circuit；TikHub circuit 以 authority
事件为准并幂等投影到 Run DB。稳定 circuit key 为 **run activation ID、provider、operation/stage 与
Config Version**；不同 Run 永不共享 probe work。状态、连续 transient 数、opened sequence/time、
`next_probe_at`、backoff exponent、recovery generation、half-open owner/lease/probe work ID、token 状态
和 source digest 都必须 round-trip。circuit 状态至少包含
`closed | open | half_open | suspended_action_required | blocked_budget_integrity |
superseded_terminal`，唯一后继为：

本真实验收 Config Version 冻结：60 秒滚动窗口内 3 个不同 canonical work 的 transient 打开 circuit，
首次冷却 30 秒，指数退避但不超过 600 秒；这些值改变必须生成新 Config Version，不能由重启重置。

```text
closed --达到冻结阈值的连续 transient--> open
open --now >= next_probe_at 且单 owner CAS--> half_open
half_open --provider availability healthy（business success/content/contract）--> closed
half_open --transient 且 generation attempt 未耗尽--> open（递增有限 backoff）
open|half_open --本 generation 第三次 attempt 失败（含 transient/token/lease expiry）--> suspended_action_required
closed|open|half_open --鉴权/余额/全局失败--> suspended_action_required
closed|open|half_open --settlement shortfall--> blocked_budget_integrity
suspended_action_required --owner-safe Provider 恢复 + generation+1--> open(next_probe_at=now)
blocked_budget_integrity --reconcile result final confirmation + frozen N=0 disposition + replace-open final confirmation + 新 guard--> open(next_probe_at=now,new integrity generation)
closed|open|half_open|suspended_action_required|blocked_budget_integrity --本地 fatal/abort/有限完成/Run terminal--> superseded_terminal
superseded_terminal --迟到 settlement--> superseded_terminal（只投影账务，不复活 circuit）
```

每次 Provider result 必须在同一持久事务产生两个正交投影：
`provider_availability_outcome=healthy | transient_unavailable | global_unavailable` 与
`business_work_outcome=success | content_failure | contract_failure | item_terminal | retry_later`。HTTP/模型
可达但内容为空或 envelope/contract 非法属于 availability `healthy`，会关闭 transient circuit；它并不
伪造 business success，原 work 仍按自己的有限 content/contract retry 或 terminal 规则。transient/global
才使 availability circuit open/suspended。任一代码路径若只返回一个模糊 `success/failure`、留下
`closed circuit + provisional blocker` 或用 business failure 覆盖 availability recovery，均 fail closed。

`open` 且尚未到期不调用 Provider，统一返回 `retry_later`；普通 Worker 重启、页面刷新和轮询不能改变
计时或抢占 probe。到期后只有一个 lease owner 能把 circuit CAS 为 `half_open`；其他 Worker 返回
`retry_later`。probe 不是独立健康检查，而是本 Run 冻结 workset 中按顺序最早、仍属 completion
dependency 的 canonical work：TikHub probe 必须经过同一个
美元 Admission、single-flight、reservation/dispatch 与 7 美元 gate，DeepSeek probe 也复用原
work/call-key 合同。若下一 TikHub probe 已无额度，成本 close 优先，不得为了熔断恢复超额调用。

TikHub provisional fence 默认拒绝全部新 Admission。唯一例外由 open→half_open 的 authority CAS 在同一
事务生成一次性 `circuit_probe_authorization`，绑定 circuit key/generation、原 canonical work/call key、
owner/lease、probe attempt、当前 fence/admission epoch 与失效时间；Gateway 仍执行全部价格、scope、预算
和 single-flight 检查，只额外允许这一个 token 对应的请求。token 生命周期固定为
`issued → bound_to_attempt → send_committed | expired | revoked`：reservation 只把 token 绑定到同一稳定
attempt，不创建第二份能力，并在同一 authority 事务把 gate 的 `probe_tail_watermark` 推进到该 attempt
的 admitted sequence；`dispatch_started` 才原子变为 `send_committed`。token 不能复用、转给其他 work
或把 gate 整体 reopen。tail 推进后即使 token 在发送前过期，该 attempt 也必须以 conservative orphan
终态化，不能从排空集合删除。

owner 在 reservation 前崩溃或 token 到期时，authority 必须追加唯一
`probe_expired_without_dispatch`：没有 reservation 时 `half_open→open` 并推进有限 backoff；已有 issued
reservation 时由新 lease owner接管同一 attempt，若 token 已过期则把该 attempt conservative orphan，
在同一结果事务按 attempt 上限转回 `open` 或进入 `suspended_action_required`，不得新增 reservation。
`dispatch_started` 后 token 到期不改变发送事实，
只等待同一 attempt 的 settlement decision。abort/Run terminal 原子 `revoked + superseded_terminal`。
连续 token/lease expiry 与 transient 共用本 recovery generation 的三次上限，不能形成零调用 busy-loop。

TikHub circuit `open|half_open` 时 authority 同步保持 provisional fence，先排空已 admission/local
Candidate；probe 的 provider-availability outcome 为 healthy 后，只有在无其他 authority blocker、原
watermark 已终态且 pricing/claim 校验通过时，owner-safe CAS 才能关闭 circuit并按第 9 节重开原 frontier；
若还有 blocker，只确认 recovery并保持 fence。DeepSeek collecting circuit 同样保持
TikHub provisional fence；下游 DeepSeek circuit 只冻结当前 model stage。item content/contract failure
证明 Provider availability healthy，因此 half-open circuit 关闭并清 transient/backoff、解决 availability
blocker，但 work 自身仍按第 12 节的有限 content/contract retry 或 terminal 规则继续；若该 business
结果同时达到 stage-wide action-required 上限，success receipt 必须携带 successor model blocker identity，
authority 在同一事务“解决 availability blocker + 创建 successor blocker + 重新投影”，不得短暂 reopen。
global failure 转 `suspended_action_required`，不能自动
half-open，必须走第 12 节 owner-safe action-required recovery。local fatal、未知 outcome、abort、target/
cost close 都 supersede circuit；shortfall 的 `blocked_budget_integrity` 优先于 probe success，绝不能 reopen。

两个持久阻塞态必须有 owner-safe 出口，但“已修复配置”与“恢复成功”是两件事。DeepSeek 的 owner-safe
恢复在 Run DB 一个事务内校验 expected action code/source digest、递增 recovery generation、把 circuit
转为 `open(next_probe_at=now)` 并重新武装确定性的 pending probe work；对应 obligation 保持 open，直到该
probe work 的 availability outcome 为 healthy 后，才按 blocker/ack saga 关闭 circuit并解决 obligation；
business work 结果另行按有限规则处理。TikHub 因跨库不能伪装成
一个事务：authority 先追加稳定
`provider_recovery_prepared(recovery_id, circuit_digest_before, g+1, proof_digest)`，把 circuit 转 open，
但 gate 保持 provisional；Run DB importer 以同一 recovery ID 重武装原 work，并在同一事务生成不可变
`provider_recovery_import_receipt` 与通用 provenance。稳定
`provider_recovery_import_receipt_id=H("provider_recovery_import:v1" | recovery_id | activation_id |
generation | rearmed_workset_digest | checkpoint_version/digest | provider_obligation_set_digest)`；对应 obligation
仍保持 open。authority importer 外部只收该 receipt ID，按第 8.2 节回读 canonical 双行并在锁内重验
prepared/circuit/gate/activation 后也**只确认 probe 已准备**；无 canonical 行的 DTO 不得签发 probe。随后 Scheduler 以
同一 recovery ID CAS `open→half_open`、签发一次性 probe token；只有 probe availability healthy 的 authority 事务才可
按上述 availability/business 双投影关闭 circuit、解决自己的 blocker并重新投影完整集合；集合为空才写
`run_reopened`，否则写 fence-retained ack。Run DB 导入对应 ack 后解决该 provider-availability obligation。
probe availability 失败时
gate 继续 provisional，circuit 回到 open/backoff，或在本 generation attempt 上限耗尽时进入
`suspended_action_required` 并写新的稳定 failed generation/source fact。任一 crash 只接管原 recovery ID；
receipt 内容冲突 fail closed，未导入 probe success 时零普通 TikHub Admission。

`blocked_budget_integrity` 只有在唯一 `budget_reconciled` event/transition ack、冻结 N=0 的
`recover_with_probe` disposition、新 certified maximum、Run DB `replace_open` receipt、authority transition-ack
projection、Run ack import/final receipt 与 authority final-import projection 全部成立时，才使用同样
prepared→Run import→half-open probe→availability-healthy result pending Run ack→Run resolve-successor
receipt→authority transition ack→Run final receipt→authority final confirmation/resolve-own-blocker→完整
blocker/obligation 集合投影 saga 进入新
integrity/circuit generation；集合不为空时只能 fence-retained，N≥1
有限完成、成本无剩余、取消或 fatal 则直接 supersede。`suspended_action_required` 与
`blocked_budget_integrity` 在取消、有限完成、fatal 或任一 Run terminal 时也必须终态化；若是 TikHub，
authority 先终态化自身 circuit/lease/token，Run DB 只导入 digest。迟到结算只能改变 attempt/预算投影，
不能把 `superseded_terminal` 反向改回 open/closed。

同一 canonical work 在一个 recovery generation 内仍受最多 3 次总尝试约束；half-open 不重置次数。
第三次 transient 后不再自动安排 probe，而进入
`action_required/provider_temporarily_unavailable`。TikHub 的第三次失败必须在一个 authority 事务撤销
当前 probe token/lease、保持 gate provisional、把 circuit 写为 `suspended_action_required`，并追加稳定
`provider_generation_suspended` action fact；Run DB importer 以该 event digest 创建/保持对应 obligation。
DeepSeek 在一个 Run DB 事务完成等价的 circuit、gate、work 与 obligation 投影。两者第三次失败后都不
存在自动 probe、定时 reopen 或普通 Worker 可领取的 ready work。内部 owner-safe recovery 递增 generation 后才可重新
武装同一 work，防止 open/half-open busy-loop。进程在 open→half_open CAS、Provider ledger、结果提交或
half_open→closed/open 之间崩溃，只能按同一 attempt/lease 接管；双 Worker 不能产生两个 probe。Run 在
生成 terminal receipt 前，Run DB terminal-preparation 必须终态化全部 DeepSeek circuit/gate/lease；
authority terminal-preparation 必须终态化全部 TikHub circuit/lease/token。取消/fatal 的 TikHub 部分由
`run_abort_requested` 同时完成，正常结束按各自所有权完成并由稳定 digest/receipt 握手。Run B 只创建绑定自身 activation 的 `closed` circuit，永不继承 Run A 的 work、generation、
token 或 backoff；A 的迟到结果只允许账务结算，不能复活 circuit。

所有并发 DeepSeek 阶段共用持久化 `model_stage_gate`，按 run + stage + recovery generation 标识
`open | paused_global | recovered_pending_fence_ack | closed`。一个批次在提交首个请求前冻结 `batch_id`、输入 work ID 有序集合和
digest；每个 work 只能处于 `completed | in_flight | blocked_global | unsent` 之一；
`not_needed_target_reached` 是 `completed` 的 terminal reason，不是第五种状态。Executor 最多先提交
`max_concurrency` 个；每次准备补位前必须重新读取 gate。为兼容已有持久 schema，`paused_global` 与
`blocked_global` 是历史字段名，本 SPEC 中分别表示任意 stage-wide provider-blocking pause 与被该 pause
阻塞的 work，精确原因必须读 `pause_trigger_kind`，不能从字段名猜测。只有仍属于该阶段 completion dependency
集合的 work，触发第 12.1 节任一 model-blocking transition 时才可用 CAS 把 gate 切到 `paused_global`，从该时刻起
不再补位；已经因稳定 target snapshot 变为 `not_needed_target_reached` 的额外 Candidate work 不得暂停
gate 或反向改变 Run 状态。产生 blocking transition 的必要在途项变为 `blocked_global`，其余已在途
调用只允许结算，尚未提交的输入保持 `unsent`。进程崩溃时，Provider ledger 先把未知 in-flight
结算为成功、明确失败或 orphan，
才能形成 action-required snapshot。

owner-safe `generation g → g+1` 恢复必须校验 batch digest 与四类工作集，只重新武装
`blocked_global` 及明确需要重试的失败项；`completed` 永不重发，`unsent` 依稳定顺序首次发送，旧
generation 的迟到结果被 CAS 拒绝。Candidate Profile 与 Persona Response 的批处理都使用该 gate；
初始/扩展 Planner 和 Report Compose 虽是单 work，也使用相同 gate/attempt 终态合同。collecting 中
gate paused 时同时遵守第 9 节 TikHub provisional fence。

collecting 中 DeepSeek pause 与 TikHub authority fence 必须使用可恢复的跨 SQLite saga，而不能依赖
内存回调：

1. 任一仍属于 completion dependency 的 collecting model transition，只要会阻止继续消费 pending model
   work，就必须进入同一 saga：包括 transient threshold 使 circuit `closed→open`、本 generation 尝试耗尽
   进入 `suspended_action_required`、鉴权/余额/global failure，以及达到有限上限的 stage-wide contract
   action-required。Run DB 在一个事务写对应 Provider/work result、circuit transition、把
   `model_stage_gate` CAS 为既有 `paused_global` 持久值、创建/保持对应 obligation，并追加唯一
   `model_pause_intent` 与通用 provenance。稳定
   `pause_id=H("model_pause:v2" | activation_id | stage | recovery_generation | batch_id |
   ordered_workset_digest | first_blocking_trigger_kind | circuit_digest_after | first_failure_call_digest)`；intent
   保存 trigger kind、完整 circuit digest、暂停前 TikHub frontier digest 与 expected authority activation/
   gate epoch。同一 pause episode 后续从 open 升级 suspended 只追加绑定同 pause ID 的 transition，不创建
   第二个 blocker；item 已本地终态且不再阻止任何 pending work 时不创建 pause；
2. 该事务提交后 cooperative Scheduler 立即停止新的 TikHub claim。启动/恢复以及每次准备 TikHub
   scheduling 前，必须优先处理所有未 ack pause intent；但跨库网络截止的唯一线性化点明确是 authority
   `model_pause_fenced` commit/anchor，而不是较早的 Run DB intent。Gateway send 若在该 fence 前竞赢
   `dispatch_started`，属于合法 pre-fence attempt并只结算；fence 先赢时，所有尚未 send 的 issued attempt
   依第 9 节 no-send 终态化。不得声称 intent commit 后绝对零发送；
3. `model_pause_intent` 与通用 provenance 已在同一 Run DB 事务提交；authority importer 的外部输入只有
   `pause_id`，必须按第 8.2 节从 canonical Run DB 回读双行并在 authority 锁内重验 activation/gate/frontier，
   然后才幂等追加并补锚 `model_pause_fenced`，创建对应
   `run_model_import` provisional blocker、重新投影 gate、递增 dispatch-kill epoch、终态化未发送 attempt，
   并返回绑定 pause/blocker/intake/frontier/base watermark/authority event 的 digest；Run DB 再幂等导入
   `model_pause_fence_ack`。intent commit、Gateway dispatch CAS、authority event/anchor、ack import 任一
   crash/竞态只落在“pre-fence send 后结算”或“fence 先提交后 no-send”并接管同一 identity；冲突 fail closed；
4. 内部 DeepSeek owner-safe recovery 在 Run DB 递增 generation、重新武装原 batch/workset，并以其中
   最早仍属 completion dependency 的 canonical work 作 probe；TikHub gate 在整个过程保持 provisional，ack、配置修复或 probe prepared 都
   不能重开；
5. 只有 DeepSeek probe 的 **provider-availability success** 才能在 Run DB 事务追加稳定
   `model_recovery_succeeded(recovery_id,pause_id,batch/workset,result_digest,generation,
   successor_model_blocker_set_digest)` receipt 与通用 provenance；稳定
   `model_recovery_receipt_id=H("model_recovery_succeeded:v1" | recovery_id | pause_id | activation_id |
   batch/workset/result_digest | generation | successor_model_blocker_set_digest | checkpoint_version/digest)`。
   该事务把 availability circuit 置 closed；无 successor 时 stage
   gate 置 `recovered_pending_fence_ack`，有 successor 时同一 Run DB 事务追加其稳定
   `model_pause_intent`、保持 `paused_global`，并让 receipt 绑定有序 successor descriptors/digest。旧
   obligation 在 authority ack 前仍 open，新 successor obligation 同事务已 open。authority importer 外部只收
   `model_recovery_receipt_id`，按第 8.2 节回读 canonical receipt/provenance，并在锁内重验当前
   pause/blocker/activation/generation 完全匹配后，才在同一事务解决该 model blocker并重新
   幂等导入 receipt 声明的 stage-wide successor blocker，再投影**完整 blocker 集合**：集合为空且 gate 为
   可逆 provisional 时追加 `run_reopened`；仍有 TikHub、
   budget、其他 model、permanent/abort/seal blocker 时追加 `recovery_acknowledged_fence_retained` 并保持
   fence。Run DB 导入任一合法 ack 后才解决旧 model obligation；只有无 successor 且无其他 model blocker
   时把 stage gate 转 open，否则保持 paused并继续 successor recovery。stale/mismatch receipt、旧 work 结果
   或两个并发恢复者都不能 reopen或解决 obligation；
6. DeepSeek availability probe 失败保持 model blocker 与 TikHub fence，并按当前 generation 的有限 circuit 后继退避或进入
   `suspended_action_required`。TikHub 自身的 provider recovery 使用相同原则：prepared/import receipt
   只重武装 probe；只有 TikHub provider-availability success 才能关闭 circuit、解决其 own blocker并
   重新投影完整集合，集合仍非空时同样只能 fence-retained ack，不能重开 gate。

已知 `ProviderError` 子类不得越过 Handler 变成 Worker 的未知异常。各阶段的内容失败后继为：

- **初始 Planner：** 在 v5 checkpoint 创建前使用 durable PlanCheckpoint，保存原始 Query digest、
  Config Version、work key、attempt/retry cycle、call key、next retry、输入 digest 和安全 action code。
  timeout/5xx/transient、malformed 或非法语义在每个 recovery generation 都最多 3 次总尝试；第三次
  transient 后进入 `action_required/provider_temporarily_unavailable`，第三次 contract failure 后进入
  `action_required/model_contract_unavailable`，不得伪造 `no_new_direction` 或 evidence exhausted；
- **扩展 Planner：** 是 v5 内 canonical direction-expansion work，使用相同的三次 transient/contract
  上限、action code 与 generation 恢复；
  合法且真正无新唯一关键词才可写 `no_new_direction`；恢复只重试原 expansion round；
- **Candidate Profile：** 完整 envelope 非法最多 3 次总尝试；仍失败则该 Candidate 以
  `ambiguous/model_contract_unavailable` 终态结算；item 级 transient 三次后同样以
  `ambiguous/technical_failure` 终态结算。局部字段错误按第 11 节本地规范化，不重试；
- **Persona Response：** 每人最多 3 次总尝试；仍失败只把该人记为 `technical_failure`，继续其他
  Panel 成员。至少 1 份成功回答时允许生成诚实的部分响应报告，并显示 responded N / panel N；
- **Report Compose：** malformed、transient 或 content failure 最多 3 次总尝试；仍失败进入
  `action_required/model_contract_unavailable`，不得把已有回答丢弃或把 Run 标成未知内部故障；
- **全局故障：** 任一阶段都保存原 step、work key、retry cycle、输入 digest 和安全 action code；
  恢复必须重试原工作，不能跳到下一人或下一阶段。

work 尝试上限与共享 availability circuit 尝试上限是两个独立计数器，同一 Provider result 必须原子更新
二者，不允许二选一。例如 Candidate/Response 的第三次 transient 可以把当前 work 终态化为本 generation
的 `ambiguous/technical_failure`，同时把共享 circuit 置为 `suspended_action_required` 并阻塞其余 pending
work；这两个事实不冲突。owner-safe circuit recovery 的 probe work 不固定为刚刚终态化的触发 item，
而从该 stage 冻结有序 workset 中选择第一个仍为 completion dependency 且可重试的 canonical work；已
永久 item-terminal 的 Candidate 不得复活。若没有 pending dependency，stage terminal-preparation 可以把
circuit supersede，而不是为已完成 work 发健康检查。Response 在 M=0 的显式 stage recovery 中，只有先
按 generation+1 合同重新武装失败 response work 后，最早的该 work 才可成为 probe。availability healthy
只解除 provider blocker；work 的 terminal/retry/action-required 仍由 business outcome 决定。

如果 Panel N≥1 但 Persona Response 成功数为 0，不得生成模型臆造报告；保持可恢复
`action_required`，直到至少一份真实回答成功或用户取消。

“最多 3 次”是每个 `recovery_generation` 的自动尝试上限，不是永久禁止修复。只有内部 owner-safe
恢复事务可以在验证 expected action code、run/step/checkpoint version、input digest、Config Version
及所需 pricing/model contract version 后递增 generation，并按 work 类型重新武装原业务 identity：仍可重试
的单 work 使用同一 canonical work；共享 circuit 若触发 work 已 item-terminal，则从 frozen ordered workset
选择最早 pending dependency；Response M=0 recovery 先按新 generation 重武装原失败 response work。
普通轮询、Worker 重启或用户刷新不能递增 generation。

canonical work key 永久稳定；Provider call key 还包含 recovery generation 与 attempt/retry cycle。
旧 generation 的迟到结果不能通过新 generation CAS。Planner/Report 的 action-required、Response
的 terminal technical row 和 DeepSeek global failure Candidate 都必须定义 `generation g → g+1` 的
显式 CAS；既有 ledger 只读保留，自动尝试计数从新 generation 重新开始，但不得形成无人授权的循环。

## 13. Panel、回答与报告承接

跨库完成不能伪装成一个 SQLite 事务。这里的 TikHub attempt “终态”必须同时是
`transport_terminal` 与 `billing_terminal`：后者要么有 Provider 对该请求的最终结算凭据，要么由
Pricing Manifest 中可验证的官方最坏价格合同证明该 canonical 请求不存在后续加价。若 Provider 允许
账后追加费用、finality 窗口未知或价格证据不能覆盖完整计费生命周期，则 attempt 不能成为
`billing_terminal`，live preflight 必须零 HTTP fail closed，Run 也不能签发完成 proof。

authority 在 run gate 已永久 fenced、effective watermark/attempt set 内所有 TikHub attempt 都
billing-terminal、该 activation 下 **authority-owned TikHub** circuit/lease/token 已
`superseded_terminal`、当前 active slot 仍属于该 Run、最新已补锚 `run_completion_barrier_import_projection`
绑定同一 activation/fence/effective watermark/attempt set、其 receipt 声明的全部 pre-seal proof source 都有
匹配 source projection/Run ack/final-confirm、`completion_source_admission=sealed` 后不存在合法新 pre-seal
source，且 authority 自身
确认该 activation 从未产生 budget obligation，或其按 authority sequence 最大、已补锚的 terminal
`budget_authority_ack_import_projection` 已持久证明最终 budget disposition/terminal transition ack 已被
Run 导入。该 terminal head 的 post-import obligation-set digest 必须覆盖该 activation **全部历史预算类
obligation/transition**，逐项可追溯到有序前驱 confirmation，且没有未确认、open、failed 或可继续推进的
successor budget transition；不能只挑最后一条 resolved row 隐藏更早 blocker。随后才
在同一 authority lock 内重算 seal 后全部 terminal-control projection：barrier import 前已出现的 abort 必须
等于 barrier projection 的 observed set；barrier import 后出现的 abort 必须仍属于同 activation、只推进
dispatch-kill 且不改变任何预算冻结事实。二者按 canonical event identity 排序得到
`post_barrier_terminal_control_set_digest`，当前链 head 则作为
`proof_predecessor_head_sequence/digest`。proof signer 与 abort importer 由同一锁线性化：abort 先则 proof
必须绑定它，proof 先则后到 abort authority 零写并走 `post_seal_local_only`。同时 signer 必须重新确认不存在
seal 前未闭合的 authority-recovery intent/obligation；任何 recovery intent 与 barrier 竞态都只能得到“recovery
完整 final-confirm 后 barrier 才 seal”或“barrier 先 seal，新的 recovery source 被 Run trigger 拒绝”，不存在
第三种半闭合状态。随后才
先在统一事件链追加并补锚不可变
`run_budget_drained`。其 canonical payload 至少包含
`proof_id`、`scope_id`、run ID、gate/fence epoch、fence event sequence、base/probe-tail/effective
watermark、该 Run 在 effective watermark 内的 billing-terminal attempt-set digest、run-local effective
committed upper bound、active-run activation ID、scope integrity epoch、
`completion_barrier_receipt_id/core_digest/run_fact_commit_id`、
`completion_barrier_import_projection_digest/event_identity_digest/barrier_consumption_head_digest`、
`post_barrier_terminal_control_set_digest`、`proof_predecessor_head_sequence/digest`、
`budget_final_ack_import_state_digest_or_NONE`、
`budget_final_ack_confirmation_batch_identity_or_NONE`，以及以下两类彼此分离的证明：

`run_completion_barrier_imported`/`run_abort_requested` 的 Run-local ack 不反向进入 authority proof 的签名
前驱，否则会形成跨库等待环；proof signer 只认可已补锚 authority event/projection，并把它们的完整身份按
上述字段写入 v8 proof。若 authority event/anchor 已提交而 Run ack 尚未落库，proof 可以在线性化锁内继续
seal，但这会产生确定性的 post-seal import 顺序：先以 proof 绑定身份 authority 零写补导全部缺失
barrier/abort Run ack，再导入 proof，最后执行本地 terminal CAS。缺任一 proof 绑定、ack 内容冲突、错误
checkpoint/activation、或 importer 试图追加 authority event时均 fail closed；不得让“event 已锚、ack 未导”
变成新的 recovery obligation。

该 activation 从未产生 budget obligation 时上述两个字段必须同时为 `NONE`；曾产生时必须同时为非空且
指向上述 terminal head 的同一已补锚 confirmation batch，禁止半空、跨 transition 拼接或遗漏更早 obligation。

- `historical_dispatch_guard_chain_digest`：覆盖每个 `dispatch_started` attempt 在其 send 线性化时实际
  验证过的 certified maximum/pricing/credential/request/guard digest 与对应 authority event。它证明“当时
  按哪份 guard 放行”，允许包含后来被 Provider shortfall 证明失效的历史 guard，绝不能把它描述为
  当前仍有效；no-send attempt 以 `NO_SEND` decision 纳入该链；
- `completion_cost_coverage_scheme=per_attempt_v3`、`completion_cost_coverage_digest` 与派生只读摘要
  `coverage_summary_mode=no_attempts | all_certified | all_exact_reconciled | mixed`。非空 coverage set 必须
  与 frozen billing-terminal attempt set **一一全等**，每个 attempt 恰好一项。分类是以下按顺序执行的
  互斥、穷举确定性函数，不能由调用方选择：

  1. `exact_reconciled`：仅当 attempt 已 `dispatch_started`，且存在第 8.3 节唯一
     `canonical_attempt_billing_mapping` 时使用；它绑定 `canonical_exact_mapping_id/mapping_core_digest`、verified actual、
     adjustment（允许 0）、首个 sealed episode、statement/cutoff、corrected pricing 与唯一 reconciliation
     result event digest。后续一致的累计 statement observation 只供审计，不进入 coverage entry 或改变 proof。
     是否该
     attempt 自身发生 shortfall不改变分类；旧 breached guard 只作为历史 dispatch 事实，不能作为完成覆盖；
  2. `certified_upper_bound`：仅当上项不成立，且 attempt 为可证明 `NO_SEND/NO_RECEIPT`，或已
     `dispatch_started` 但没有 official exact mapping、未发生 shortfall且其 dispatch-time certified maximum
     仍覆盖完整 billing finality 时使用。entry 绑定 guard/NO_SEND、reservation、settlement/finality digest、
     `actual_known` 与 deterministic `coverage_cost_microusd`；NO_SEND 可保存 `actual_known=true,actual=0`，但因
     本 SPEC 的 append-only reservation 不释放，它和已发送但无 exact mapping 一样都固定
     coverage cost=该 attempt 的 certified upper bound，可附较低 exact actual但不得降低保守聚合值；
  3. 其余情况均不能签 proof：尤其发生 shortfall却没有 official per-attempt final mapping 的 attempt，既
     不能退回 certified entry，也不能使用 scope aggregate 或别的 attempt 抵扣。

  因此 official cutoff 内“未 shortfall但有 exact mapping”的 sent attempt 只能是 `exact_reconciled`，
  `NO_SEND` 永远只能是 `certified_upper_bound`，两类谓词没有交集。任何遗漏、重复、双重归类或跨 attempt
  抵扣都 fail closed。

coverage set 以 `SUM(coverage_cost_microusd)` 重算 run-local billed-cost coverage；certified contribution
等于其不可释放的 upper bound，exact-reconciled contribution 等于 verified actual。authority 另从 append-only
reservation + positive adjustment 重算 admission effective committed；两者不能混成一个字段，必须满足
`billed_cost_coverage_total <= admission_effective_committed_total <= 7,000,000`，并分别与 run/scope 投影
逐项对账。summary 按以下顺序确定且互斥：空 set 只能进入下述合法 `no_attempts`；非空 set 全为
certified entries 时是 `all_certified`，全为 exact entries 时是 `all_exact_reconciled`，非空且两类都存在时
是 `mixed`。唯一合法的 `no_attempts` 分支要求：frozen attempt set、该 activation 的 reservation、
dispatch、settlement 和 reconciliation adjustment 必须全为空，run-local billed-cost coverage 与 run-local
effective committed 必须均为 0，`historical_dispatch_guard_chain_digest` 与 coverage digest 必须分别等于各自
域隔离 canonical empty digest。`coverage_summary_mode` 只由 attempt/计费事实决定，不由历史 blocker 行数决定：
若该 activation 从未产生 budget obligation，则 proof 的 final-state/batch 两字段必须同时为 `NONE`；若曾产生，
则即使 coverage 仍为 `no_attempts`，两字段也必须同时非空、绑定同一已补锚 final confirmation，且不存在
open、failed、未确认或可继续推进的 successor budget obligation。任一 reservation 即使尚未 dispatch，也使
`no_attempts` 非法并必须按正常 NO_SEND settlement/coverage 路径排空。`no_attempts` 只允许 promotion 后、
首次 TikHub reservation 前的 cancelled/no-panel/internal-fatal terminal preparation，不允许伪装已有 attempt 的
零成本 proof。N=0 shortfall 对账后用
新 certified maximum probe/继续产生的 tail 与旧 exact-reconciled cutoff 合并为 `mixed`，仍能覆盖完整
frozen attempt set并签 proof。N≥1 的 shortfall Run 可以据此有限完成；N=0 若要 reopen/继续发送，仍必须
另行取得**当前有效**的新 `certified_request_maximum`，它只覆盖新 attempt，绝不能覆盖旧 shortfall。
`proof_id` 是对
`run_budget_drained:v8 | scope_id | run_id | fence_epoch | fence_event_sequence |
base_watermark | probe_tail_watermark | effective_watermark | historical_dispatch_guard_chain_digest |
completion_cost_coverage_scheme | coverage_summary_mode | completion_cost_coverage_digest |
completion_barrier_receipt_id/core_digest/run_fact_commit_id |
completion_barrier_import_projection_digest/event_identity_digest/barrier_consumption_head_digest |
post_barrier_terminal_control_set_digest | proof_predecessor_head_sequence/digest |
budget_final_ack_import_state_digest_or_NONE | budget_final_ack_confirmation_batch_identity_or_NONE`
的域隔离稳定摘要。事件自己
的 sequence/digest **不进入 payload**；
event row 生成后，导出 proof tuple 才附带
`event_sequence` 与 `event_digest`，避免哈希自引用。该事件一旦补锚，永久 fence 保证不会再有扩大该
Run watermark 的 TikHub admission；scope active slot 又禁止其他 Run 在本 Run 终态 release 前开始。
因此 proof/import/complete_step 窗口内不存在合法的新 reservation 或迟到 billing settlement；任何
breach 都必须发生并投影在 proof 签发之前。

`run_budget_drained` 事件与投影还在同一 authority 事务把当前 active Run 的
`run_integrity_state` 从 `unsealed` CAS 为 `completion_sealed`，并冻结 scope integrity epoch。seal 补锚
后、`run_released` 前，authority trigger 拒绝该 scope 的新 pricing/reconciliation/settlement、gate
reopen、Run activation、authority recovery obligation/event 或任何会改变 proof 的事件；只允许原 proof
幂等补锚/读取/Run import、proof 已绑定的既有 barrier/abort event/projection 的 authority 零写 Run-ack
补导、审计读取和最终 `run_released`。这就是下游本地 CAS 所引用的最终 completion seal，而不是可被稍后 authority 事件
静默失效的瞬时快照。

该 proof 名称中的 completion 指“本 Run 的 TikHub 预算集合已排空并封口”，不等于研究报告成功。
`no_valid_persona`、`fatal_source_technical`、cancelled 和预算完整性仍 verified 的 internal fatal 也必须在
abort/permanent fence、TikHub terminal-preparation 与全部 settlement 完成后签发/导入它，随后才可释放
active slot；只有 `fatal_budget_integrity` 改用已锚定的 fatal terminal event。下游 Panel 的
`complete_step` 仍只接受本节列出的三个成功 collection outcome，不会因存在预算 proof 而伪造报告。

authority 在同一 anchor 锁和 `BEGIN IMMEDIATE` 事务内维护 `run_budget_completion` 不可变投影，并以
`proof_id` 及 `(scope_id, run_id, fence_epoch, fence_event_sequence, effective_watermark)` 分别建立 UNIQUE
约束。签发前必须从 authority 自身重算 billing-terminal attempt-set digest、run/scope certified upper
bound、`completion_cost_coverage_scheme`、互斥 coverage set/digest、派生 summary 与 run-local effective
committed upper bound；若该 activation 曾产生 budget obligation，还必须验证最终 budget disposition/
terminal Run transition ack 已存在匹配的 `budget_authority_ack_import_projection`，其 `final_state_digest`
按 canonical core 重算一致，且 confirmation event 所在 batch 已补锚。若唯一 `run_budget_completion`
记录不存在，读取当时全 scope 累计值并把 proof event 与投影同事务追加；若已存在，只严格比较该 Run 的
fence/run-local/activation/integrity 字段。active slot 仍属于该 Run 时当前 scope total 必须等于 proof
时点快照；该 Run 已终态 release、后续串行 Run 已增加成本时，只要求当前 scope total ≥ 历史快照且
≤ 7,000,000，然后返回原有 event sequence/digest。不得拿当前更高的 scope total 改写或否定历史
快照；任一不可变字段冲突、scope total 回退或超 cap 都 fail closed。两个恢复者并发、proof commit
后/import 前崩溃或重复恢复都只能得到同一个 proof tuple，不能追加第二个合法 proof。

恢复器验证 authority event chain 与 anchor 后，把上述 payload、event sequence/digest 幂等导入 Run DB 的 append-only
`budget_completion_proof`，并写入其本地 import digest；不得只复制一个布尔值。authority proof commit
后/import 前崩溃只会触发同 proof 补导入，Run DB 不能自行制造、更新或删除 proof。

收集步骤准备以 `complete_target`、`complete_exhausted` 或 `complete_limited` 完成时，Repository 的
`complete_step` 只在**Run DB 本地事务**验证并提交：

- collecting checkpoint 仍为 `intake=closing`，且拥有不可变 `closing_ready_digest`；写入该 digest 的同一
  Run DB 事务已经本地重算并验证 collecting/Candidate 阶段全部 DeepSeek gate、circuit、work 和 lease
  终态、对应 model obligation 为零，并把 `collecting_model_terminal_digest` 纳入 digest；该事务还写入并
  seal 了 proof 所绑定的 `run_completion_barrier_receipt`，之后不存在新 pre-seal proof source；
- checkpoint 中的 authority fence/base-probe-tail-effective watermark、run-local billing-terminal attempt-set digest、run-local
  effective committed、active-run activation ID、scope integrity epoch 与
  `budget_final_ack_import_state_digest_or_NONE`、
  `budget_final_ack_confirmation_batch_identity_or_NONE` 必须与本地不可变 completion
  proof tuple 完全一致；
- proof 中的 completion-barrier receipt/core/commit 与 authority import projection/event/consumption head、
  pre-seal proof-source/projection/ack/final-confirm set digest 必须和 Run DB canonical receipt、barrier ack 完全
  一致，且 barrier 后没有新 pre-seal proof source；proof 的
  `post_barrier_terminal_control_set_digest` 与 `proof_predecessor_head_sequence/digest` 必须覆盖 seal 后、proof 前
  全部合法 abort，缺失、重复或 abort 改变任一预算冻结事实都 fail closed；
- `historical_dispatch_guard_chain_digest` 必须覆盖完整 frozen attempt set；非空时 `per_attempt_v3`
  coverage set 与该 attempt set 一一全等。逐 attempt 重新执行第 13 节互斥分类函数，核验 certified
  guard/NO_SEND 或
  唯一 canonical official per-attempt mapping 的 finality、settlement 与成本；entry type、
  `coverage_cost_microusd` 和
  派生 summary 必须等于重算值，且
  `billed_cost_coverage_total <= admission_effective_committed_total <= 7,000,000`。NO_SEND 只能是
  certified/coverage cost=不可释放 upper bound；sent exact mapping 只能是
  exact-reconciled/cost=verified actual；sent non-exact 只有无 shortfall且 certified finality 完整时才可为
  certified/cost=upper bound。exact entry 必须绑定 `canonical_exact_mapping_id/mapping_core_digest`、首个 official billing、
  adjustment 与 reconciliation result event；后续 statement observation 不得替换它。
  历史 dispatch guard 不需要当前仍有效，新 guard 不得覆盖旧 shortfall。若 summary 为 `no_attempts`，则
  必须按第 13 节重算并验证 attempt/reservation/dispatch/settlement/adjustment 全空、两个 canonical
  empty digest、run-local 两个成本均为 0；历史 budget obligation 不要求物理全空，但 proof 的 final-state/
  confirmation batch 字段必须按历史是否存在而成对为空或非空，且所有历史项均已 final-confirmed、无
  open/failed successor。任一计费事实或未闭合 budget obligation 都拒绝。active-run 单飞保证本 Run完成前不会被
  另一 Run改变；
- 没有未结算 Candidate；
- `eligible_total` 与有序 Persona version 集合一致；Panel snapshot 是其稳定前 `min(200, eligible_total)`
  人，ID 唯一且人数 N 与 completion reason 一致；
- `completion_reason`、`sample_target_met`、cost summary、checkpoint version 与 proof import digest 已
  持久化，并使用完整 CAS；
- 上述校验全部通过后，同一事务才写 `intake=closed`、唯一 completion outcome 与 step completed；任何
  中途失败均保留 `closing`，由恢复器从同一 `closing_ready_digest` 接管。

N=0 不得调用上述成功 `complete_step`，也不得创建空 Panel 再让下游失败。Repository 提供独立、幂等的
`terminalize_collection_without_panel` CAS，只接受 `no_valid_persona` 与 `fatal_source_technical`：同一个
Run DB 本地事务必须验证 `intake=closing`、匹配的 close reason 与 immutable closing-ready digest、已导入
且 proof kind 合法的 TikHub completion proof、`eligible_total=0`、不存在 Panel snapshot、Candidate/
model work 全部终态、零 outstanding lease/work、collecting model terminal digest 一致，以及 obligation
集合只包含与该失败终态兼容的 resolved/superseded 项。随后该事务一次写入 `intake=closed`、collecting
step terminal、Run terminal status/reason、proof import digest 与 terminal-receipt eligibility；它明确不
创建 Panel、Response 或 Report 记录。cancelled、fatal internal 与 fatal budget integrity 使用各自已定义
终态路径，不能借用本 CAS。`closing_ready→proof commit/anchor→proof import→terminal CAS→terminal
receipt/release` 每个 crash gap 都只能重放同一 identity；已写 terminal CAS 时重复调用严格返回原结果，
内容冲突 fail closed。

promotion 后、首次 TikHub reservation 前发生 cancelled/no-panel/internal-fatal 时也必须走完整
terminal-proof/release saga，不能因为 attempt set 为空跳过 proof。对应终态 CAS 必须只接受第 13 节
`no_attempts` proof，并再次验证 activation 下 TikHub attempt/reservation/dispatch/settlement/adjustment
全空、run-local 成本为 0、empty digests 匹配，以及历史 budget obligation 若存在则均已通过同一最终
confirmation 链闭合且无 open/failed successor；随后才可生成 `run_terminal_receipt` 并由
authority `run_released` 清空 active slot。Planner/DeepSeek work 仍须先按其本地 terminal-preparation 合同
终态化。任何“空 attempt set 但存在一条 reservation/dispatch”的输入都 fail closed，不得释放 slot。

authority 中已存在并补锚的 proof 仅尚未导入时，`complete_step` 保持 closing 并返回 `retry_later` 给
幂等 importer；若 proof 已 bind 的 barrier/abort event 已补锚但对应 Run ack 缺失，也保持 closing 并由
ID-only、authority 零写 importer 先补 ack、再补 proof。此 post-seal 窗口中 authority 暂不可访问仍唯一返回
`retry_later`，并持久化 `post_seal_authority_retry`；只有 `completion_source_admission=open` 的 pre-seal
authority 暂不可访问才返回 `budget_integrity_action_required`。已导入 tuple 不一致或
chain/anchor 验证失败时返回 `fatal_budget_integrity`，零外部调用且不得进入 Panel。`complete_step`
不在事务中读取另一个 SQLite，也不信任一个可能过期的 authority 运行时查询。

`building_panel` 只能从该不可变 Panel snapshot 冻结正式 Panel，不能重新查询一个已经变化的 live
pool。target 路径固定 200；有限路径的 N 必须在 1..199。排空后超出 200 的其他 eligible Persona
仍保留审计与后续复用，但不进入本 Run Panel。

随后严格按现有八阶段推进：

```text
screening
→ building_panel（冻结真实 N）
→ answering（仅对 N 人调用）
→ synthesizing（只引用真实回答与证据）
→ report_ready
```

`screening` 之后的每一次 step advancement 与最终 `report_ready` CAS 都必须在同一 Run DB 事务验证
已导入的 scope integrity epoch、completion proof import digest、active-run activation ID，以及不存在
open budget/fatal obligation；不能只在 collecting 完成时验证一次。由于 authority 禁止第二个 active
Run，且 proof 只在全部 attempt billing-terminal 后签发，这个本地 gate 不存在“B Run breach 尚未投影”
的合法竞态。Response/Report 每个阶段完成或 action-required 时均在 Run DB 终态化其 DeepSeek
circuit/gate/work；Run 到达 report_ready 或其他显式终态且 Provider work 全部结算后，本地
terminal-preparation 重算包含 Candidate、Response 与 Report 的 `deepseek_terminal_digest`，再按第 8.2 节
生成 terminal receipt 并释放 active slot；释放前不得启动下一真实 Run。

回答阶段必须为 Panel 的每个人持久化一条终态 response row：`success` 或安全 technical failure。
因此口径固定为 `Panel=N`、`terminal response rows=N`、`successful responses=M`。只有 M≥1 才可
进入 synthesizing，报告只消费这 M 份真实成功回答并显示 `M/N responded`；M=0 保持可恢复
`action_required`。

有限样本报告必须显示 `N/200`、`M/N responded`、`sample_target_met=false` 和真实停止原因；不得使用
“代表总体”、“分布均匀”或“统计显著”等超出样本的措辞。target 报告显示 `200/200` 与
`sample_target_met=true`；close trigger 的审计原因不能把它改写成 false。`report_ready` 只表示链路
完成；只有独立字段 `sample_target_met` 表示 200 人目标是否达成。

## 14. 恢复与幂等

- 启动恢复先对账完整 invisible `study_creation_intent`、activation manifest、authority active slot 与
  Run DB promotion：authority 未激活时不得创建可见 Run；已激活但 Run 缺失时只能从 digest 匹配的完整
  intent 补建同一 ID，不能从摘要或客户端重传恢复；不同 creation request 不能在 slot 释放后自动复活；
- 随后扫描 `run_close_intent`/`run_abort_intent`、`run_completion_barrier_receipt` 与 authority source projection/Run ack；intent/receipt commit 后/import
  前、event commit/anchor 前、anchor 后/Run ack 前、ack 后/Run lifecycle 投影前都只重放同一 source ID。
  任一未 ack intent 阻止新 cooperative work与 terminal preparation，但不允许旧 checkpoint 自行声称网络已停；
- v5 checkpoint 必须 round-trip 保存 intake gate、close reason、completion source admission/barrier、价格 digest、美元
  ledger 汇总、所有 pending Candidate、eligible snapshot 和 completion reason；
- checkpoint 的 gate/claim/fence 只是 authority event 的投影；恢复必须先对账 authority-local
  dispatch authorization 与 run admission gate，再补 Run DB，不能从旧 checkpoint 反向覆盖 authority；
- 恢复前验证 Provider ledger 汇总与 checkpoint 成本摘要一致；不一致时零外部调用 fail closed；
- `intake=closing/closed` 的 Run 不能再选择 TikHub work；
- milestone budget scope 的 effective committed 必须覆盖所有 run_id，恢复不能按单 Run 重新计零；
- Panel 冻结、Persona 回答和报告合成继续使用 run-scoped 幂等 key；
- Worker 在每次 step completion 前使用 run/step/checkpoint version 的完整 CAS；
- 进程在任意一次持久化后崩溃，恢复只能重做未完成的幂等工作，不能重复收费或重复计入 Persona；
- 前端刷新、重连或轮询不拥有业务状态迁移权。

## 15. 公开状态

公开 DTO 使用稳定、安全的产品语义：

- collecting 中显示成功帖子、已结算评论页和 provisional Persona；
- collecting 结束后才显示正式 Panel actual size；
- 7 美元 spend guard 无法机器验证时，创建接口在任何可见 StudyRun 前返回“内部采集成本配置未就绪，
  请稍后再试”，不暴露 Provider/价格细节，也不留下第三步已停止的 0 样本 Run；
- active slot 已被另一真实 Run 占用时，创建接口返回“已有一项研究正在运行，请稍后再试”，不返回一个
  永久等待的假 Run；
- `tikhub_cost_cap` 显示为“已达到本次采集成本上限，正在使用现有真实样本完成研究”；
- close/abort intent 已在 Run DB 提交但 authority ack 尚未导入时，只显示“正在安全停止采集，进度已保存”，
  不声称 Provider 已完全停止；authority fence/abort 已补锚后才显示相应已停止/取消状态；
- `action_required` 只显示“内部数据服务暂不可用，研究进度已安全保存”，不要求普通用户填写 key、
  充值或理解 Provider 名称；
- `budget_integrity_action_required` 使用“内部成本校验暂未完成，研究进度已安全保存”，不要求普通
  用户上传账单或处理内部配置；
- `fatal_budget_integrity` 显示“本次研究无法完成成本完整性校验，已安全停止且未生成报告”，不泄漏
  价格、密钥、Provider、账本或取证细节；
- `report_ready` 与 `sample_target_met` 分开显示；
- 内部价格、调用、checkpoint、reason code 和 Provider 名不得泄漏到公开 DTO。

## 16. TDD 验收矩阵

### 16.1 美元上限

- 每个 live request 都必须绑定 `certified_request_maximum`；provider hard cap fake 只验证第二道累计
  防线，不能单独放行。缺少 certified maximum、只给当前网页价格/历史均价、账号计划或 credential
  不绑定、有效期不覆盖 billing finality、存在未封顶附加费时，
  必须在 creation intent/activation/StudyRun 前零 TikHub HTTP 失败；
- 合规 Provider fake 强制 actual≤certified maximum；`reserved=7,000,000, actual=7,000,001` 只能作为
  Provider 合同破坏反例，必须原子封锁、不得再调用或声称仍有硬保证。provider-side cap fake 必须在
  收费前拒绝第 7,000,001 microusd；
- provider-side cap 拒绝必须固定映射 `tikhub_cost_cap`，不得映射为 balance/auth/global
  `action_required`；没有 provider hard cap 的 fake 仍必须完全依靠 certified maximum 安全通过；
- 6,999,999 microusd 后预留 1 成功；预留 2 在 HTTP 前拒绝；
- 两个并发 reservation 不能共同越过 7,000,000；
- reservation 合计 6,000,000、reconciliation adjustment 500,000 后，下一 worst-case 800,000 必须按
  `effective_committed=6,500,000` 在 HTTP 前拒绝；任何 Admission、proof、reopen 使用 reservation-only
  sum 的测试都必须失败；
- 跨 Run 反例固定为：Run A reservation/actual=`6,000,000/1,000,000`，Run B 为
  `500,000/1,000,000`；reconciliation 必须给 B 的 attempt 追加 `500,000` adjustment，使 scope
  effective=`7,000,000`、B run-local effective=`1,000,000`，不得因 A 的富余让 adjustment 变成 0；
- 官方 artifact 有未归属 account-level 费用、遗漏/重复 attempt，或 cumulative actual 不等于映射的
  attempt actual 之和时，reconciliation 保持零新 TikHub HTTP且不得签 completion proof；
- 单一 shortfall 必须在首个 canonical settlement decision 同时创建一个 episode、首笔 attempt 级
  shortfall ID、`reconciliation_fenced`、不可变 admitted watermark/attempt-set digest 与 obligation；
  sealed shortfall set 不得为空；
- 同一 cutoff 的 A、B 两个 attempt 依次或并发 shortfall 时，各自唯一 settlement decision 加入同一
  episode；首笔/后续 decision 的 transaction commit 后、anchor 前、anchor 后/Run import 前及 sealer
  并发 crash 中，Admission、dispatch、socket-send 与提前 seal 均为零，且不丢事件、不双记；
- gate=open 且 A shortfall/B issued、A/B 并发，以及已有 provisional/permanent fence 三类场景都冻结同一
  可重算 cutoff；issued 未 send 的 B orphan，已 send 的 B 只结算，episode seal 必须覆盖 cutoff 内每个
  attempt 的唯一 decision 与完整 shortfall set；
- reconciliation adjustment 的 UPDATE/DELETE/负数被 trigger/validator 拒绝；
- `settlement_decision(shortfall)` 只允许 `verified→reconciliation_required`，后续同 episode shortfall
  只允许状态保持；成功对账只允许
  `reconciliation_required→verified`，fatal 只允许 `verified|reconciliation_required→failed`；直接 SQL、
  两个并发触发器、重复同事件与所有其他逆转都只能得到一次合法迁移或零写入 fail closed；
- reconciliation 先计算 `required_effective` 再写投影：≤7 只产生一个 `budget_reconciled` event；>7 只
  产生一个 `budget_integrity_failed` event，仍保存 adjustment/actual 证据，并分别携带 Run importer 所需
  `record_reconciled_pending_disposition|fail_open` transition。成功货币对账不得提前 resolve obligation或
  reconciliation blocker。任何
  reconciliation 产生两个 canonical result event、或先 resolved 再 failed 的测试都必须失败；
- 同一次 reconciliation 含 0/1/多个 adjustment row 时，row 与逐行/set digest 都只存在于上述唯一 result
  event payload/投影；authority event sequence 恰好增加 1。把任一 adjustment 当独立 chain event、按行
  增加 sequence 或先写 row event 再写 result event 的实现必须失败；
- success、4xx、5xx、timeout、连接中断、内容失败和 orphan 都保留保守成本；
- cache replay 成本为 0；
- 缺失/过期/错误币种/未知 operation/错误 digest 在零调用处失败；
- 普通路径 `fetch_account` 在零调用处失败；
- 第一个 Run 从 activation 到 answering/reporting/任一 nonterminal action-required 期间，第二个 Run
  registration/reservation 均零 HTTP；只有第一个 Run terminal receipt 被 authority 幂等 release 后，
  第二个 Run 才能串行激活并继续消费同一 effective committed，不能再获得 7 美元；
- Run A 写入 `budget_integrity_failed` 并进入 fatal 后，即使 terminal receipt/release 清除了 active slot，
  scope 仍保持 `permanently_closed/failed`；Run B activation、reservation、dispatch 和 reopen 全部零 HTTP；
  fatal 与 release 并发、event commit/anchor/Run import 各 crash 边界也不能把 scope 恢复为 open；
- 用户取消与 open budget-integrity obligation 同时存在时，Run 停止业务工作但不得签 terminal
  release；scope 与 active slot 保持 fenced，第二个 Run 零 HTTP，直到 obligation 被对账解决或 scope
  永久进入 fatal budget integrity；
- `study_creation_intent` commit、authority activation/anchor、intent promotion/用户可见 StudyRun、gate
  投影、terminal receipt/authority release/Run release 投影各边界逐一 crash 后可幂等恢复；activation
  前崩溃只从完整 invisible intent 重试，activation 后/promotion 前崩溃只从该 intent 补建同一 Run，不能
  从 digest 或客户端重传反推 Query；
- fake clock 覆盖 preflight proof 在 intent 后/activation 前、activation 后/promotion 前、promotion CAS
  读取时刚好过期：前者只能刷新同 intent 的 manifest revision 或终态化 invisible intent；后者只能刷新
  同 activation 的 amendment 后 promote，或 abort activation/释放 slot。三种路径都不得产生可见 0 样本
  Run、Planner 或 Provider work；
- A/B creation 并发抢 active slot 只有胜者 intent 可 promote，败者得到 `409 study_in_progress` 且没有
  可见 Run/Planner/Provider work；intent 缺失、完整内容冲突、不同 Run DB instance/config digest、重复
  gate/release 与 active slot 冲突均零 HTTP；
- terminal release importer 只接受 `release_id`，必须从 activation 固定的 canonical Run DB
  `mode=ro/query_only` 读取同事务 `run_terminal_state_committed` 与 `run_terminal_receipt`。无 canonical 行但
  caller 提供完全自洽 DTO、错误 path/数据库副本/instance/schema/terminal commit/proof 均拒绝且 slot 不变；
  receipt commit 后/release 前崩溃可重放同一 ID，两个 importer 只能产生一个 `run_released`。只读快照关闭/
  authority lock 前 active/proof/integrity 漂移必须 fail closed；A 已 release、B 已 activation 后重放 A 只返回
  历史 release，绝不能清 B 的 slot；
- Run→authority importer 注册表必须逐项覆盖 `study_creation_intent`、`run_close_intent.v1` 的全部已启用
  close kind、`run_abort_intent.v1` 的全部 abort kind、`run_completion_barrier_receipt.v1`、budget transition receipt、reconciliation disposition intent、
  authority-recovery intent、TikHub recovery import receipt、model pause intent、DeepSeek
  recovery receipt、budget final receipt 与 terminal receipt。对每一种 source kind 注入“只有完全自洽 DTO但无
  canonical 行”、事务回滚后的内存 receipt、错误 path/副本/instance/schema/commit/source kind、快照后 authority
  前驱漂移及双 importer；所有能 close/reopen/签 probe/解决 blocker 的 transition 均必须保持 0 次越权状态变更和
  0 次越权 HTTP。bootstrap creation 还要验证 authority-owned preflight registration 过期/已消费/路径漂移时
  不创建 active slot；静态测试枚举所有 authority importer，任何未注册入口直接失败。close/abort 还必须覆盖
  source intent commit→authority event commit→anchor replace→Run ack import 每个 crash gap、双 importer、
  close/abort 与 reservation/probe/dispatch 的竞态、target intent 与 model pause 的竞态、abort+shortfall、
  seal+cancel，以及 A release/B active 后重放 A；每条路径只有一次 canonical event/ack、0 越权 HTTP且 B slot 不变；
- target/evidence/source-technical/provider-drained close reason 并发只形成一个 collection close episode；首个审计
  reason 不变，最终 N 仍可重判 completion outcome。user cancel/local fatal 并发只有一个 abort event，后续事实
  不丢失且不得改写首个 intent；post-seal cancel/fatal 使 authority 零写，只走绑定既有 seal 的本地 CAS；
- authority-owned cost cap 已永久 fence、在途 Candidate 令 N 达 200：若 completion barrier 尚未 seal，最终 N
  只重判本地 outcome而不创建第二个 close；barrier receipt 同事务 seal 后，任何晚 target close 或其他
  pre-seal proof source insert 均被 trigger 拒绝。barrier receipt commit/import/event/anchor/Run ack 各 crash gap
  可重放；缺 barrier projection、proof-source/projection/ack/final-confirm set digest 不符或 barrier 后新增
  pre-seal source 时 `run_budget_drained:v8` 必须拒绝，不能留下 sealed+unacked source；
- 对 completion barrier 与 abort 的三个线性化顺序做 RED：`receipt→abort→barrier` 必须由 verified-ancestor
  importer 接受并绑定消费 head；`receipt→barrier→abort→proof` 必须由 proof 绑定完整 terminal-control set；
  `receipt→barrier→proof→cancel` 必须 authority 零写并走绑定原 seal 的本地 CAS。任一 abort 改变 fence/
  watermark/attempt/cost/source 摘要、遗漏 abort projection、重复 abort event或消费 head 错误都不得签 proof；
- 对 authority recovery 与 seal 做 RED：pre-seal 已有 recovery intent 时 barrier 必须等待完整 final-confirm；
  barrier seal 与新 recovery intent 并发只能一方提交，后者若输必须被 Run trigger 拒绝。来源准入 seal 后
  authority 暂不可用只能落 `post_seal_authority_retry` 并重放既有 terminal-control/barrier source；
  `completion_sealed` 后暂不可用只能零写补导 proof 已绑定的 predecessor ack、补锚/读取/导入原 proof或
  release，绝不能创建 recovery obligation/event、
  重签 proof或静默解除 active slot；
- 对跨库 predecessor ack 做 RED：分别在 `run_completion_barrier_imported` 与 `run_abort_requested` 的
  authority event commit、anchor replace 后/Run ack 前崩溃，让 proof signer 抢先提交 v8 proof 与
  `completion_sealed`；重启必须按 proof 绑定集合先 authority 零写补导缺失 ack、再导 proof、完成 terminal
  CAS/release。双 importer 只能追加一份 Run ack；authority 暂不可访问时持续同一 `retry_later`，恢复后续接。
  proof 未绑定该 event、event/projection digest冲突、错误 activation/checkpoint或补 ack 企图 authority 写时必须
  fail closed且 active slot不被错误释放；
- authority-owned cost cap/shortfall/emergency fence 在无 Run intent 时仍可依据自己的 canonical ledger 合法执行；
  target/exhausted/technical/cancel 伪装成 authority-local 入口必须被静态注册表和运行时一并拒绝；
- release mutation endpoint 全系统精确为 1，owner class 必须是 `run_canonical_import` 且 source kind 为
  `run_terminal_receipt`；任何 authority-local release、无 canonical receipt release 或第二入口都使构建失败；
- 第二个 scope、第二份 manifest、不同 run nonce 或复制数据库不能重置额度；
- Run DB 副本不能签发额度；authority 副本、不同 path/instance 和首次 reservation 后迁移在零 HTTP 处失败；
- authority 旧备份与 monotonic anchor 对账失败后零 HTTP；
- 任一 authority event commit 后/anchor replace 前、anchor 临时文件写半、anchor replace 后/进入下一
  状态前三种 crash 都只允许 authority 领先一个完整 event batch 的补锚恢复；reservation 不回滚、不双发；
- 旧 writer 延迟到新 writer 之后时不得让 anchor sequence 回退；跨进程锁崩溃释放后下一 Admission
  只可以补锚恰好一个完整 event batch；
- hash-chain 任一 scope/pricing/reservation/dispatch/settlement-decision/shortfall/fence/abort identity 或成本字段被改写，
  都使 anchor 对账失败并零 HTTP；
- 任意收费连通性探测也进入同一 ledger；
- 可变请求参数没有可证明价格上界时零调用失败；
- 价格在 Run 中途过期、账号计划变化、endpoint/method/SKU 映射不一致时，下一 admission 零 HTTP；
- future-dated、反向时间区间、naive timezone 和 credential fingerprint 不匹配时零 HTTP；
- owner-safe 新 pricing version 可以恢复同一 scope，但 effective committed 不下降；
- CAS 后挂起超过 `dispatch_not_after` 时零 HTTP、保留全额；CAS 后凭证轮换也零 HTTP，transport 不得
  从环境重新读取新凭证；
- 对 deadline、pricing expiry、credential rotation、gate/abort/model-pause/reconciliation fence、token/
  lease expiry 分别验证：dispatch 最终 CAS 失败后 socket-send=0，唯一 settlement decision 使用
  `NO_SEND/NO_RECEIPT` conservative orphan，reservation 不降低，claim/single-flight 释放，旧 attempt 永不
  变成 dispatch_started。仅纯 deadline 可在有限策略、有效 proof 和剩余额度下创建新 attempt；无法容纳
  时确定性进入 `tikhub_cost_cap`；
- finalize 和 orphan recovery 不能覆盖或降低 append-only reservation；
- 可验证 actual 等于 reserved upper bound 时正常追加唯一 settlement decision；高出 1 microusd 时同一
  event/事务原子写 settlement、首笔 shortfall、episode/cutoff、integrity/gate/obligation，并发请求全部
  零新 HTTP；禁止出现 settlement 已落盘但 shortfall 尚未落盘的可恢复状态；
- reconciliation event/adjustment/pricing/integrity state commit 后/anchor 前、anchor 后/Run CAS/receipt 前、
  authority transition ack commit/anchor 前、Run ack import/final receipt 前、authority final-confirm commit/
  anchor 前、disposition intent 前逐一 crash，及两个恢复者并发时，都只返回同一 reconciliation
  ID/event/transition receipt/ack/final import receipt/confirmation；adjustment 只追加一次。相同
  statement/cutoff 唯一键但 artifact/pricing 内容冲突时 fatal；
- shortfall `create_open`、budget_reconciled `record_reconciled_pending_disposition`、
  budget_integrity_failed `fail_open`，以及 disposition 的 `resolve_open|replace_open` 分别覆盖
  authority event commit→anchor→Run importer CAS/不可变 transition receipt→authority transition-ack
  event/projection commit→anchor→Run ack import/final receipt→authority final-confirm event/projection
  commit→anchor 的完整 crash/并发矩阵。authority DB 从不写 Run obligation，也不能缺少两阶段 projection；
  final confirmation 前始终 blocked，错误 expected state/phase/source/successor/receipt identity fail closed，
  重复导入只返回原 transition/ack/final receipt/confirmation sequence；
- Run transition receipt 已提交但 authority transition ack 尚未提交、ack 已提交但尚未补锚、authority ack
  已锚但 Run 尚未导入、Run final receipt 已提交但 authority 尚未确认、final-confirm 已提交但尚未补锚五种
  状态下，`run_budget_drained` signer、N≥1 closing、N=0 probe、新 epoch allocator 与 terminal release 都必须
  fail closed；只允许补接同一 receipt/ack/final confirmation，完整单向握手后才继续；
- final importer 只接受 receipt ID并从 activation 固定的 canonical Run DB `mode=ro/query_only` 读取。无
  canonical receipt row但调用方提供完全正确字段/哈希、错误 path、复制 DB、instance/schema/commit ID
  不符都必须拒绝且 projection 数量保持 0；真实 ack-import 与 receipt 同事务 commit 后两个 final importer
  竞争只能追加一个 confirmation。只读快照结束/authority lock 前状态变化时必须重新校验原 ack projection；
- `budget_reconciled` final confirmation 完整补锚后，Run 只有在 Candidate/model 全排空的同一事务才能冻结唯一
  disposition intent。覆盖 pending Candidate 结算使 N 从 0→1、两个恢复者跨该变化并发，以及 intent commit
  后/authority disposition 前、disposition commit/anchor 后/Run replace-or-resolve 前、transition receipt 后/
  transition ack 前、Run final receipt 前、authority final confirmation 前的所有崩溃点；最终 branch 必须由
  frozen drain/eligible digest 唯一决定。N=0
  `replace_open` 必须在一个 Run 事务 resolve 旧 budget obligation并创建新 recovery-probe obligation；N≥1
  或 N=0 无额度只能 resolve 旧 obligation并永久 close。任何提前 probe、零 obligation 窗口、双 obligation
  可领取或瞬时 N 决策都失败；replace-open final confirmation 后若仍有 model/TikHub/permanent/failed blocker 或其他
  completion-blocking obligation，付费 budget probe 必须为 0；竞态中新增 blocker 时 probe result 只能
  fence-retained；
- reconciliation 内 corrected pricing projection 与所有 adjustment rows 都只属于唯一 result event payload；
  即使多 adjustment + 新 pricing 同时存在，**result 事务**的 authority sequence 也只增加 1；后续
  transition ack/disposition/recovery 各自是独立协议事件，不得重复携带 adjustment 或伪装成第二个 result；
- authority event batch 的单 event 与多 event 事务分别覆盖 commit 前、commit 后/anchor replace 前、补锚后
  crash。合法恢复只接受一个完整 batch；batch row 缺失、event index/count/digest 不符、尾部跨两个 batch、
  DB 领先不止一个 batch或部分 batch 一律零 HTTP/fatal。重点覆盖 transition-confirm + `run_reopened`、
  `run_fenced` + 多个 NO_SEND decision 两类多 event 原子事务；
- 两个独立 builder 对相同 final-import canonical core 必须逐字节得到相同 `final_state_digest`；修改任一
  transition/ack/receipt/DB instance/activation/checkpoint/obligation-set 字段必须改变 digest。仅修改
  confirmation event sequence/digest、batch ID/digest 或 reopen epoch不得改变 core digest；final-confirm +
  `run_reopened` 的 event digests 完成后才能计算 batch digest，commit 后/anchor 前恢复必须重算同一 batch，
  不得出现 digest 递归或由实现方自行排除字段；
- 直接 SQL UPDATE/DELETE immutable reservation 被 SQLite trigger 拒绝；
- 直接 SQL UPDATE/DELETE provider-call intent 被 Run DB trigger 拒绝；intent 缺失或 digest 不匹配时
  Gateway 零 HTTP；
- 组合报价缺项、顺序错误、非整数、负数或整数溢出时零 HTTP；
- 报价后任何参数变化使 canonical request/attempt hash 不匹配，零 HTTP；
- 两个独立进程争抢最后额度时只有一个 reservation 成功；
- 两个进程并发 dispatch 同一 attempt、同进程重复 dispatch 都只允许一次 HTTP；dispatch event 后
  crash 仍占全额；
- 旧 Worker 未退出、lease 切换和 recovery generation 递增时，同一 canonical work 跨 generation 仍
  只有一个 active attempt；旧 claim epoch 零 HTTP；
- Run DB 不得独立切换 claim；伪造的新 Run DB claimant 在 authority 未更新时零 HTTP。authority claim
  已更新但 Run checkpoint 未提交时旧 Worker 零 HTTP，恢复器从 authority 补投影；
- provider-call intent 后/reservation 前、reservation/anchor 后/dispatch_started 前、dispatch_started 后/
  settlement decision 前、decision 后/Run 导入前五个 crash 边界分别只做同 ID 重试、同 attempt 接管、
  conservative orphan、结果补投影；
- 恢复到 dispatch event 或 shortfall decision 之前的 authority 备份，即使 reservation 集合相同，也因统一
  event chain/anchor 不一致而零 HTTP；
- 两个进程相同 canonical cache miss 只产生一个 reservation 和一次 HTTP；
- forbidden-dependency 测试证明除 Admission Gateway 外没有 TikHub 网络出口；
- same-Run cache hit 零成本，expired/missing/concurrent miss 和跨 Run 请求重新 admission；
- ledger、checkpoint 与公开安全摘要 round-trip 一致。
- `run_budget_drained` canonical payload 不含自身 event sequence/digest；生成 event 后再导出 tuple，
  hash-chain 与 proof import 可确定性 round-trip；
- 未发生 shortfall且无 official exact mapping 的 sent fake 生成 `certified_upper_bound` entry；没有逐 attempt
  最终账单、但 certified maximum 覆盖 billing finality 时保存 `actual_known=false`，
  `coverage_cost_microusd` 固定为 upper bound并仍可签 proof。`NO_SEND` 也只能生成 certified entry；可记录
  actual=0，但其 coverage cost 仍为不可释放的 upper bound。存在 sealed official per-attempt
  mapping 的 sent attempt 无论自身是否 shortfall，都只能生成 `exact_reconciled` entry并绑定 official
  actual/adjustment/reconciliation digest。两类 entry 都必须生成覆盖每个 send-time guard 或 NO_SEND 的
  `historical_dispatch_guard_chain_digest`；任何实现把 reservation 写入 actual字段、让同一 attempt 双重归类、
  把 NO_SEND 归 exact、把 exact-mapped non-shortfall 归 certified，或要求 exact actual 才能完成的测试都失败；
- 同一 sealed cutoff 内 A=sent shortfall、B=sent non-shortfall且有 official mapping、C=NO_SEND：A/B 必须唯一
  归 exact，C 唯一归 certified；两个 proof builder/恢复者必须生成逐字相同的 entry order、summary 与 digest，
  不得因“自身是否 shortfall”选择不同类型；
- 跨两个 reconciliation episode：E1 首次把 A 映射为 exact，E2 累计 statement 再覆盖 A+B 且 A 的 billing
  identity/currency/actual/finality 完全一致时，A 的 `canonical_exact_mapping_id/mapping_core_digest` 永远保持
  E1，E2 只追加
  observation、不得产生第二次 adjustment；两个 proof builder、两个恢复器及 proof commit 后/import 前重启
  必须逐字生成同一 proof。E2 对 A 的任一 canonical 字段不一致时原子进入 `fatal_budget_integrity`，不得静默
  改选新 statement 或继续 HTTP；
- mapping/observation core builder 两次、reconciliation result commit/anchor crash 重放和两个并发 writer 必须
  生成同一 ordered evidence core digest set、event digest 与 mapping/observation projection；event payload 若包含
  result event/batch/projection 后写元数据，或任一 evidence core 反向包含 result event digest，测试必须检测
  摘要环并 fail closed；
- N≥1 shortfall 经 exact official billing+adjustment 对账后 effective≤7，即使旧 dispatch guard 已失效也可
  依历史 guard chain + exact reconciliation coverage 签 proof并有限完成；实现若强制旧 guard“当前有效”
  必须失败。相同状态 N=0 试图 reopen 时，没有新当前 certified maximum 必须零 HTTP；
- `shortfall→N=0→reconcile→新 guard→probe/后续 attempt 无 exact actual→永久 close` 必须生成
  `coverage_summary_mode=mixed` 并成功签 proof；漏任一旧 cutoff/new tail attempt、用旧 guard 覆盖 tail、
  用新 guard 覆盖 old shortfall、重复 entry 或 aggregate>7 都必须失败；
- 两个恢复者并发签发同一 proof、proof commit 后/import 前重启，都只能返回同一个 `proof_id` 与原
  event sequence/digest；相同唯一键但不可变 payload 冲突时 fail closed；A terminal release 后 B
  串行增加 scope total，再读取 A 历史 proof 仍返回旧时点快照，不把合法增长当冲突；
- Run A 从 closing-ready 到 report_ready/release 前，Run B activation/reservation 均被拒绝；A 的
  proof/import/complete_step 窗口内 scope effective total 保持不变；

### 16.2 Closing 屏障

- 四种永久 close reason 与升级后的 TikHub-unavailable 都先经过 authority fence 和 Run closing，不能
  从 open 直达 closed；
- close 与 reservation 并发竞争只能得到“纳入 watermark”或“零 HTTP 拒绝”，不存在 watermark 外
  已授权 attempt；authority fence commit 后/Run 投影前崩溃可以补投影；
- open/provisional/reconciliation/permanent/target fence 分别与已 reserved+issued、已 dispatch_started 两类
  attempt 竞争：前者一律 `NO_SEND/NO_RECEIPT` conservative orphan，后者只 settlement；target 达成后
  新 socket-send 严格为 0，不能把“位于 watermark 内”误当成 fence 后可发送；
- provisional fence 后授权一个 probe 时，reservation 必须原子推进 `probe_tail_watermark`；probe send/
  orphan 后再发生 permanent close、shortfall 或 abort，都冻结
  `effective=max(base,probe_tail)`，attempt-set/proof 必须包含该 probe。冻结后第二个 probe、晚 token 或
  任何 watermark 推进均零 HTTP；
- base attempt set 未全部 billing-terminal 或 pre-fence issued 尚未 no-send 终态时不能签 probe token；
  prepared/import/config-fixed 不能 reopen。只有确定性 pending work 的 probe availability healthy 能关闭
  circuit并解决 own blocker；完整 blocker 集合为空时才追加 `run_reopened` 并打开 gate，否则 retained。
  availability failure 保持 provisional 并退避/达到上限后 suspended；
- 成本上限触发后 search/post/comments/expansion 新调用均为 0；
- watermark 内晚返回的 TikHub 证据仍可结算，watermark 外工作被标记 closed-unexecuted；
- Pricing Manifest 不能证明 billing finality 时 live preflight 零 HTTP；任一 watermark attempt 只有
  transport terminal、尚未 billing terminal 时不得签发 `run_budget_drained`；
- 所有 attempt billing-terminal、active slot 仍属于当前 Run 后才可签 proof；proof import 到
  `complete_step` 之间第二个 Run 无法激活，且不存在合法迟到 settlement。伪造 post-final settlement、
  错误 integrity epoch 或未投影 breach 都必须被触发器/CAS 拒绝，不能完成 collecting；
- target 路径不发送未 admission Candidate，并稳定冻结前 200；
- 前 200 snapshot/proof 成立后，额外 in-flight Candidate 的 DeepSeek global/transient/content failure
  终态化为 not-needed，不触发 action-required；Response/Report 失败仍会触发；
- exhausted/limited 路径排空 watermark 内全部证据对应 Candidate；
- TikHub unavailable 在 N=0 且存在 pending Candidate 时先 provisional fence 排空；结算到 N≥1 后
  永久关闭并完成，仍为 0 时保留 frontier 进入 action-required，恢复以新 epoch 重开原 work；
- collecting 中所有 model-blocking transition 都用 stable pause/blocker 临时 fence TikHub 并保留两类原
  work；availability 恢复、authority ack 与其他 blocker 合流前不会偷偷重开 TikHub；
- N 从 0 结算为 1 后返回 `complete_limited`；
- 任一 close reason 在 N=199+2、N=0+200 时统一返回 `complete_target`，Panel 稳定前 200 且
  `sample_target_met=true`；close trigger 仅留审计；
- 成本上限或真实 exhausted 排空仍为 0 时返回 `no_valid_persona`；
- exhausted 与 content failure 混合时不能误报 exhausted：N≥1 为 technical-limited，N=0 为
  `fatal_source_technical`；
- N=0 的 `no_valid_persona` 与 `fatal_source_technical` 分别覆盖
  `closing_ready→proof commit/anchor→proof import→terminalize_collection_without_panel→terminal receipt/
  release` 全 crash matrix：完整 CAS 后无 Panel/Response/Report row；缺 proof、Panel snapshot 存在、非零
  eligible、outstanding work、错误 reason/obligation 或并发 checkpoint 漂移都保持 closing/fail closed；
- promotion 后首次 TikHub reservation 前取消、Planner action-required 后取消，以及零 attempt 的
  no-panel/internal-fatal 分别生成 `coverage_summary_mode=no_attempts` proof；验证 attempt/reservation/
  dispatch/settlement/adjustment 全空、run-local 两个成本为 0、empty digests 匹配，再完成 terminal
  receipt/release并允许下一 Run activation。另覆盖“首次 reservation 前 authority 暂不可用→同事务创建
  `budget_authority_recovery(authority_unavailable_open)` obligation/intent/provenance→同 instance/chain 恢复→
  authority canonical 回读 intent并补锚 `budget_authority_access_recovered`→Run resolve receipt→transition ack→
  Run final receipt→authority final-confirm→cancel/no-panel/internal-fatal”：仍生成 `no_attempts`，但
  proof 两个 final 字段必须非空且绑定同一 confirmation batch；从未创建 obligation 时两字段同时为 `NONE`。
  obligation open/failed、缺 confirmation 或存在 successor 均不能签 proof。伪造空 attempt set但存在任一
  reservation/dispatch 时必须 fail closed且不能释放 active slot；
- `authority_recovery_intent` basis anchor 为 S、authority 已完整提交 S+1 batch 但 anchor replace 前崩溃并暂时
  不可访问：恢复后必须在同一 authority lock 先验证并补锚唯一完整 S+1，再把 S 作为已验证直接祖先导入
  recovery intent；覆盖 anchor replace 成功后/recovered event 前再次崩溃与重启，重启必须识别“DB/anchor
  均为已补锚 S+1、S 是直接祖先、同 gap identity 且 recovered event 不存在”并继续唯一 event。recovered
  event 同时绑定 S、S+1 head 与 gap batch identity。精确相等无 gap 也成功；
  两个 batch、部分 batch、错误 batch digest、非直接祖先或并发 head 漂移一律 fatal/fail closed，不能让
  recovery obligation、`no_attempts` proof 或 active-slot release静默卡住；
- crash/restart 后不重新打开 intake、不重复 TikHub 调用；
- Candidate transient 三次后终态，不永久阻塞；DeepSeek global 保持 action-required 并原位恢复；
- `settlement_decision(shortfall)` 同一事务先写 `reconciliation_fenced` 并使全 scope 零 HTTP，再排空
  已取得的本地工作，随后进入专用 budget integrity
  action-required；官方对账≤cap 时 append-only adjustment 后才可关闭/恢复，>cap 时 N 无关地
  `fatal_budget_integrity`；任何分支都不能伪装成 complete_limited；
- authority 恰好领先 anchor 一个完整 batch 与 proof 尚未导入只走 retry importer；authority 暂时不可访问
  按 seal phase 唯一分流：pre-seal open 走 budget action-required，Run 来源准入或 authority completion 已 seal
  走 `post_seal_authority_retry/retry_later`；digest mismatch、回退、领先不止一个 batch、尾部不完整与 proof-chain 冲突走
  fatal budget integrity；
- closing 期间 cooling/action-required Candidate 不会被误冻结或越过；
- closed 时稳定 eligible snapshot 与 run-scoped eligible versions 完全一致。
- `run_close_intent`/`run_abort_intent` 缺 canonical 行、只有自洽 DTO、事务已回滚、错误 path/副本/instance/
  schema/source kind/commit、快照后 gate/active 漂移时，authority 0 状态变化且 0 HTTP；已接受 ack 的重放返回
  原结果，旧 Run 重放不触碰新 active slot；
- `run_abort_requested` 与 reservation/probe/dispatch_started 竞争只能得到“abort 先提交，未发送 attempt
  全部 orphan、零 HTTP”或“send 先提交，只允许 settlement”；permanent fence 后 abort 仍写独立
  dispatch-kill epoch，而不写第二个 fence或扩大 watermark；
- 在 open、provisional-fenced、reconciliation-fenced、permanently-fenced closing、proof 已导入、
  completion-sealed、answering 和 reporting 分别触发 cancel/fatal：seal 前均能幂等写/复用 abort，sealed
  后只做本地完整 CAS且必须不存在 dispatchable TikHub attempt；proof 身份损坏不能普通 release；
- abort 与 shortfall 并发时公开取消可优先，但 pre-abort send 的迟到 settlement 仍进入 episode，预算
  obligation 未解决前不能 release；所有合法终态在 circuits/tokens superseded 后生成唯一 receipt。

### 16.3 Candidate 合同

- 一个 Candidate 的一个坏维度转 NA，其余有效维度和 Persona 保留；
- `NA` 带值、非法 reason、context-only ref、错误单/多值类型分别被确定性规范化；
- Candidate 顶层 validity/reason/evidence-depth/cohort 枚举漂移时由本地事实重建，不淘汰有效 Persona；
- Relevance 布尔值合法但 reason 漂移时使用本地 reason；核心布尔值非法时只重试该 item；
- 只有一条相关有效评论也可以通过；
- 纯表情、灌水、广告、无本人表达、明确不相关和官方组织被拒绝；
- 作者使用该篇帖子原文作为自己的表达可以通过；
- 评论者只能把帖子原文作为 context，不能冒充自己的表达；
- 同一 Evidence 根据 Candidate 账号被确定性标为 author_expression 或 context；
- 同账号第二条新证据合并进同一 PersonaVersion，但 unique Persona N 与页收益不增加；
- 不同账号发表相同短文本时不做跨账号文本去重，各自按信号有效性决定 Persona；
- 同一 Candidate 的幂等重放返回既有有效结果，不得因“已处理”而把 Persona validity 改成 invalid；
- 有硬约束时 valid+unknown 保留 Persona 但不计 Panel N，只有 evidenced 才 eligible；
- 年龄+地域两个 frozen constraint 的完整支持、只支持一个、一个明确冲突、遗漏/重复/未知 ID、以及
  `evidenced|contradicted` 只引用 context 分别确定性聚合为 evidenced/unknown/contradicted；局部坏约束
  只转 unknown，不把相关有效 Persona 记为 `target_constraint_not_evidenced` 拒绝；
- 字段级错误不会触发额外模型修复调用；
- 重放同一 Candidate 不重复 Persona 或页收益。

### 16.4 状态承接

- 迁移表每一行都有 Worker 终态与恢复测试；
- 未知 outcome 不能被默认转成 `internal_failure` 后继续；必须显式 fail closed；
- 30 帖和 30 分钟软阈值不能结束 collecting；
- `complete_limited` 的 1..199 人依次完成 Panel、Responses、Report 并到 `report_ready`；跨过 200 的
  closing 必须改走 `complete_target`；
- Run `closing_ready`、authority `run_budget_drained` commit/anchor、Run proof import、`complete_step`
  四段握手的每个 crash 边界均可幂等恢复；proof 缺失、tuple/digest 被改写或旧 checkpoint 试图覆盖时
  本地 CAS fail closed，且不得留下 `closed` 但 step 未完成的中间态；
- `closing_ready_digest` 必须绑定 collecting/Candidate 阶段 Run DB 本地重算的 DeepSeek terminal digest；
  任一 Candidate circuit/gate/work/lease 非终态或 model obligation open 时不能签 closing-ready，也不要求
  authority 越权读取 DeepSeek 表。Response/Report 的 DeepSeek terminal digest 在 terminal receipt 前
  本地重算；authority 不读取这些业务表，但 release importer 必须从 activation 固定 canonical Run DB 回读
  同事务、不可变的 terminal-state/receipt provenance 行，而不能信任 caller receipt DTO；
- no-panel/cancelled/verified-internal-fatal 在释放前也必须得到 TikHub `run_budget_drained` proof，但不得
  因此进入 Panel；`fatal_budget_integrity` 只接受对应 fatal authority event。错误 terminal proof kind、
  缺失 digest 或试图用 fatal event 完成成功 Run 都 fail closed；
- closing-ready 与 proof 只严格比较本 Run base/probe-tail/effective watermark、冻结的 billing-terminal
  attempt-set digest 和 run-local
  effective committed；active-run 单飞使其他 Run 无法在该窗口增加 scope 累计；
- `complete_step` 测试禁止在 Run DB 事务中打开/读取 authority DB；
- 下游不继承采集 wall time；
- `report_ready=true` 与 `sample_target_met=false` 可以同时成立；
- 前端刷新和重连只读取持久状态，不改变阶段。
- 从 trigger→Run-owned intent/provenance→authority source projection/event/anchor→Run ack/lifecycle→
  closing barrier→Panel/Answers/Report 的每段均有承接测试；`report_ready` 前必须证明本 activation 不存在未 ack
  close/abort intent，且 source projection、Run ack 与 lifecycle digest 可对账；
- collecting 后每个 step advancement 与 `report_ready` 都验证相同 completion proof、scope integrity
  epoch、active-run activation 与零 open budget/fatal obligation；任一字段漂移不得前进；
- Candidate global failure 与 budget breach 同时存在时，货币对账只推进 budget obligation 的 own phase，
  disposition/recovery 也只能替换或解决 budget own obligation；Run 仍投影 model action-required。反向只恢复
  模型也仍投影 budget action-required；
- target override 只能 supersede Candidate-stage obligation，budget/fatal/Response/Report obligation
  保持不变；TikHub unavailable 与 model failure 并存时，恢复其中一项不会丢失另一项；
- authority event 已导入但 obligation 投影前 crash 可幂等补投影；重复 identity 内容冲突、未知 kind、
  obligation 集合与公开 primary 状态不一致都 fail closed；
- obligation 的 `open→resolved|superseded|failed` 允许边和所有逆向/交叉非法边均 round-trip；failed 保存
  稳定 sequence/source/reason，不能被 target override、恢复或 probe success 清除，成功 complete_step 必须
  拒绝；只有 identity 完全匹配的 fatal terminal receipt/release 可消费它；
- authority admission blocker set 的新增/解决/failed/永久不可逆边、优先级投影与公开 primary reason 均
  round-trip；恢复 A 只能终态化 A，B 仍 open 时 gate 保持 fenced并写 retained ack。reconciliation/
  permanent/abort/seal blocker 与任何 provider/model recovery 并发都不能被 reopen；blocker set 与单槽 gate
  投影不一致时零 Admission fail closed；

### 16.5 跨阶段 Provider 失败

- TikHub/DeepSeek circuit 的 closed→open→half_open 以及 success、transient、global、content、contract、
  local-fatal、abort/terminal、budget-shortfall 每个后继都 round-trip；content/contract 关闭 transient circuit
  但继续 work 级有限重试，shortfall/abort 优先且不能被 probe success reopen；
- `suspended_action_required` 经 owner-safe generation+1 恢复到 open；`blocked_budget_integrity` 经唯一
  reconciliation/result transition ack、frozen N=0 disposition、replace-open transition ack、Run final import
  receipt、authority final confirmation、新 guard 与恢复授权进入新
  integrity generation 的 open；两者经 cancel/有限完成/fatal/
  terminal 都进入 superseded，迟到 settlement 不复活。DeepSeek 同事务恢复与 TikHub prepared/import/
  receipt/reopen saga 的每个 crash gap、两个并发恢复者均只能产生一个 recovery ID；
- open 冷却期零调用，到期双 Worker 只有一个 probe owner；TikHub probe 正常预留并计入 7 美元；
  `issued→bound_to_attempt→send_committed|expired|revoked` 每条 token 边都有 crash/并发测试；
- reservation 前 token expiry 回 open；绑定后/send 前 expiry 复用同 attempt reservation并 conservative
  orphan，不新建 reservation；send 后 expiry 只等待 settlement；lease/token 连续过期计入三次上限，
  不产生 ghost half-open 或 busy-loop；
- 第三次 transient/token expiry/lease expiry 都在持久事务进入 `suspended_action_required`，撤销 token/lease、
  保持 TikHub gate provisional 并产生稳定 action fact/Run obligation；之后时钟推进、重启、轮询均零 probe。
  owner-safe generation+1 只重新武装 probe；availability failure 不开 gate，availability healthy 才 closed+
  resolve-own-blocker，且只有完整 blocker 集合为空时 run_reopened；
- half-open 对 `business success/content/contract` 三种结果都投影 availability healthy、关闭 availability
  circuit并解决 own blocker，同时分别投影 work success/retry/terminal；content/contract 达 stage-wide
  action-required 时用 successor blocker 原子替换，不能出现 closed+unblocked 的瞬时窗口。transient/global
  则保持/升级 availability blocker；三元 `circuit + gate/blocker set + work outcome` 全组合均有唯一后继；
- provisional fence 下只有一次性 circuit probe authorization 绑定的本 Run 原 work 可通过 Admission；token
  重放、过期、换 owner/work/epoch、并发消费或试图借 token 普通 reopen 均零 HTTP；
- Run A 在 circuit open/half-open 时 cancel、fatal 或正常 terminal，必须先 supersede circuit/lease/token 再
  release；Run B 以自身 activation 的 closed circuit 开始，零 A outbound、零旧 work 继承；
- TikHub circuit open 时 provisional fence 排空、成功 probe 后 owner-safe reopen；DeepSeek collecting
  circuit 同步 fence TikHub，下游 circuit 只冻结当前模型阶段；global failure 转 action-required；第三次
  transient 后不再 half-open busy-loop，普通重启/轮询不新增 generation；
- Planner、Candidate、Response、Report 的 transient/global/content 每类均有持久化后继测试；
- 初始 PlanCheckpoint 与 v5 expansion work 都能按原 call key/CAS 恢复；
- 已知 Provider failure 不得进入 Worker 未知异常分支；
- Planner 非法三次后 action-required，不能伪装成无新方向；
- 初始与扩展 Planner 连续三次 timeout/5xx 后进入
  `action_required/provider_temporarily_unavailable`，generation+1 只重试原 work；
- 并发 Candidate/Response 批次首次 global failure 后 model stage gate 立即停止补位，精确持久化
  completed/in-flight/blocked/unsent 及 digest；in-flight 结算后仅 blocked/unsent 在新 generation 恢复，
  completed 不重发；
- collecting 的 transient threshold→open、generation limit→suspended、global/auth 与 stage-wide contract
  action-required 都创建/复用绑定 trigger kind+circuit digest 的 `model_pause_intent`；每类跨库 saga覆盖 Run
  intent commit、authority `model_pause_fenced` commit/anchor、Run fence ack、recovery prepared、availability
  probe result、`model_recovery_succeeded` receipt、authority reopen-or-fence-retained、Run ack 每个 crash gap
  及两个并发恢复者。startup/每次 TikHub scheduling 必须先处理未 ack intent；
- intent commit、既有 Gateway dispatch CAS 与 authority fence 的三方竞态明确以 authority fence 为网络
  cutoff：dispatch 先赢则只作为 pre-fence send 结算，fence 先赢则 NO_SEND；不得宣称 intent 后绝对零发送；
- DeepSeek + TikHub circuit、DeepSeek + budget reconciliation、两个 model pause 以及 model + permanent/
  abort/seal blocker 并存时，success receipt 只解决 own blocker；其余 blocker 保持且返回
  `recovery_acknowledged_fence_retained`。只有空集合才 run_reopened，stale/mismatch receipt 零变化；
- Candidate/Response work 第三次 transient 与 shared circuit suspension 同事务并存：work 可本 generation
  terminal，circuit 阻塞其他 pending work；generation+1 probe 选择最早仍可重试的 pending work，不复活
  permanent Candidate item。无 pending 时 terminal-preparation supersede circuit，零健康检查；
- target snapshot 已稳定后，额外 Candidate work 的 global failure 终态化为 not-needed，不能暂停 gate
  或把 Run 反向切成 action-required；
- N=199 时 A 先触发 paused_global/action-required、B 后成功到 200：`run_close_intent(close_kind=target_reached)` 可幂等升级
  permanent target fence，并以一个 CAS 关闭 gate、supersede 对应 Candidate obligation、把 blocked/unsent 归入
  `completed/not_needed_target_reached`；in-flight 全部结算后也归入同一 terminal reason，最终零未结算
  work，且 frozen 200 不变；
- Candidate envelope 非法三次后只终结该 Candidate，closing 屏障可以排空；
- Persona Response 部分失败时以成功回答继续并显示 responded N / panel N；
- Persona Response 全部失败或 Report 三次失败时保持可恢复 action-required；
- 显式内部恢复递增 recovery generation 并重新武装同一 Planner/Response/Report work；旧 generation
  迟到结果被 CAS 拒绝，普通 Worker 不会自动开启新 generation；
- 恢复只重试相同 canonical item，已成功 item 不重复调用；
- 删除全 Run DeepSeek 260 次硬截断后，有限 Panel 到报告仍有确定有限调用上界。

### 16.6 回归

- 有界搜索前沿保持 `search → post → comments → Candidate` 原子顺序；
- 最多 5 个活跃方向、图文过滤、去重、无 `fetch_account` 不回归；
- target 200 仍会立即停止新调用；
- transient/circuit/action-required/CAS/cancel contracts 不回归；
- source exhaustion 与 content/technical failure 聚合原因不可互换；
- Panel N、terminal response rows N、successful responses M 和 Report 输入 M 可逐项对账；
- 自动测试不调用真实 TikHub/DeepSeek，不读取或修改冻结数据库。

## 17. 实施与审查门禁

1. 子 SPEC 经用户书面确认；
2. 子 SPEC 独立 commit；
3. 编写逐文件、逐测试的实施计划并经用户确认；
4. 每组问题先观察失败测试 RED，再最小实现转 GREEN；
5. 运行 Provider、Collector、Scheduler、Candidate、Panel、Repository、Worker、API/前端聚焦回归；
6. `git diff --check` 通过；
7. 只显式暂存本里程碑文件，创建独立 commit；
8. 独立只读审查确认无 P1/P2；
9. 在新的隔离数据库中完成零成本 preflight；
10. 使用本 SPEC 的真实 Query、真实 TikHub/DeepSeek 和 7 美元硬上限运行；
11. 成功后立即冻结数据库和调用账本，审计全部 Steps、Provider Calls、Funnel、Panel 与 Report；
12. 真实内容、数据库、日志与密钥均不提交 Git。

## 18. 真实 Run 成功与停止条件

真实 Run 的配置固定为：

- Query 使用本文件顶部原文；
- product target 仍为 200，但本次验收不要求达到；
- 本里程碑固定预算 authority 内的唯一 milestone budget scope hard cap 为 7,000,000 microusd，
  所有真实尝试累计共享；Run DB 只引用该 authority，不保存可自行重置的额度；
- DeepSeek 不设产品成本上限，但保留单请求 timeout、幂等和防无限循环不变量；
- 只使用新隔离数据库和新 Config Version；
- 不恢复任何失败 Run；
- 不读取或修改冻结数据库。

成功定义：`status=report_ready`、真实 Panel N≥1、terminal response rows=N、成功 Response
M≥1、Report 使用的响应数=M、`budget_integrity=verified`、TikHub milestone scope 的 effective committed
累计≤7美元；`completion_cost_coverage_scheme=per_attempt_v3`，其完整 coverage set/digest、派生
`all_certified|all_exact_reconciled|mixed` 非空摘要与 `historical_dispatch_guard_chain_digest` 均有效。certified
entry 在没有精确 actual 时明确 `actual_known=false`，exact-reconciled entry 证明官方 billing+adjustment；
两类 entry 由互斥函数唯一决定，且
`billed_cost_coverage_total <= admission_effective_committed_total <= 7,000,000`。若触发过 budget
obligation，最终 transition receipt/transition-ack projection/Run final import receipt/authority
`final_state_digest` 与已补锚 confirmation batch identity 必须和 proof 一致；
不得伪造实际成本，也不得让新旧 guard 越界覆盖。无未结算 work、无未对账 shortfall、
无因恢复或重放造成的重复付费；显式授权 retry cycle 的不同真实 attempt 分别计费，并能从冻结
数据库复现完整证据链；当前 activation 的 close/abort intent 全部 ack/终态，completion barrier receipt/import/
proof 绑定一致，authority source projection、Run ack、lifecycle/closing digest 与 frozen evidence 可以一一对账。

立即停止新的 TikHub Admission 的条件：用户取消、下一调用将超过 7 美元、无法证明价格、
TikHub 凭证/账户异常或 checkpoint/CAS 不变量损坏。普通 TikHub 可用性问题先用 provisional fence
排空已取得证据；排空后 eligible N≥1 才永久 closing，N=0 保留 frontier 并 action-required。
`settlement_decision(shortfall)` 不属于普通可用性问题：它必须原子进入专用 budget reconciliation
路径；未对账不能 complete。`certified_request_maximum` 被实际突破时原价格证明失效，不得仅因账单暂时
≤7 美元就自动恢复。官方 exact reconciliation 后 N≥1 可永久关闭采集并以现有样本完成；N=0 只有取得
新的不可突破官方合同，并完成 frozen drain/N disposition、旧 obligation→recovery obligation 原子替换、
transition ack、Run final receipt 与 authority final confirmation 后，才可通过 owner-safe probe recovery
重开；否则保持关闭/action-required。官方
累计>7 美元则 `fatal_budget_integrity`。authority/anchor
可证明 crash gap 只重试 importer；暂不可访问在 pre-seal open 时才 budget action-required，任一 seal 后只
`post_seal_authority_retry/retry_later`；信任链 mismatch 则 fatal。
DeepSeek 问题无论发生在 Candidate、回答还是报告，都必须保留原工作并
action-required，恢复后继续原阶段；不能因为已有 Panel 就假装下游可以脱离 DeepSeek 完成。

## 19. 非目标

本修复不包含：

- 以 7 美元保证达到 200 Persona；
- 新数据源、视频或独立二级评论分页；
- 恢复普通 `fetch_account`；
- 多 Worker、分布式队列或全状态机重写；
- 前端视觉重设计；
- 自动猜测 TikHub 价格或汇率；
- 用模型修复、补造或推断缺失身份；
- 修改、恢复或删除历史失败/冻结 Run；
- 清理或覆盖当前 dirty worktree 的既有修改。

## 20. 完成定义

只有同时满足以下条件，本里程碑才完成：

- 本 SPEC 和实施计划均已确认；
- 所有新增合同具备 RED/GREEN 测试；
- 每个机制触发后的 checkpoint、Worker、阶段和恢复后继都可穷举；
- 每个 authority mutation 入口有唯一事实 owner；所有 Run-owned close/abort 均只经 canonical importer，
  且不存在未 ack intent；completion source admission/barrier 已 seal/import并被 `run_budget_drained:v8` 绑定；
- TikHub 美元上限在网络调用前原子保证；
- Candidate 局部坏字段不再毒化整个人；
- 有限样本能够稳定贯通 Panel、回答和报告；
- 聚焦回归通过、独立审查无 P1/P2；
- 真实隔离 Run 达到 `report_ready` 并冻结；
- 最终里程碑 commit 只包含本任务授权文件。
