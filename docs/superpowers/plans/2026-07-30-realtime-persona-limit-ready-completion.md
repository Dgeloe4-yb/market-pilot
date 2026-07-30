# Realtime Persona Limit-Ready Completion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让新的 Realtime Persona Run 在任一采集机制触发后都能幂等承接到合法后继状态，并在 TikHub 累计新增成本不超过 7,000,000 microusd 的前提下，用至少 1 个真实有效 Persona 完成 Panel、回答、报告和 `report_ready`。

**Architecture:** 保留单 Worker、Run SQLite、现有 Provider ledger 与八阶段产品流程；新增独立且固定的 TikHub 预算 authority、唯一 Admission Gateway、Run-local completion protocol 和 checkpoint v5。Collector 只产出规范化 `CollectionOutcome`；Run DB 通过 canonical ID-only importer 接收 authority 事实，第三步只有在 close/abort、drain、barrier、proof 与冻结 eligible set 全部闭环后才可推进第四步。

**Tech Stack:** Python 3、FastAPI、SQLite、`unittest`、Vite/React/Node；Provider 测试使用 fake transport，真实验收使用隔离 Run DB 与固定 `live-budget-authority.sqlite`。

## Global Constraints

- 实施 Worktree 固定为 `D:\market pilot\realtime-pipeline.local`，分支固定为 `codex/realtime-persona-pipeline`。
- 计划基线是子 SPEC 提交 `c2aff475e80fccf4deb3e90e17cce25040d3a458`；实施前再次记录完整 HEAD、tracked/untracked 状态和现有 diff。
- 不执行 `reset`、`clean`、覆盖式 checkout、`git add -A` 或无关格式化；所有提交只显式暂存本任务的文件/行。
- 当前 `collector/research/worker.py`、`collector/test_research_preflight.py`、`src/pages/Research.jsx`、`src/research/api.js`、`src/research/studyState.js` 等已有未提交修改；修改前保存逐文件 baseline diff，提交时只纳入本任务新增 hunk。
- 不读取或修改冻结数据库；真实验收创建全新的隔离 Run DB，预算 authority 使用 manifest 冻结的唯一绝对路径与 instance ID。
- 本里程碑 TikHub 全部新真实收费累计不超过 `7_000_000` microusd；DeepSeek 不设产品成本上限，但必须有限重试、幂等调用和可恢复暂停。
- 所有 TikHub request 在 socket-send 前必须有当前有效的 `certified_request_maximum`；无法机器证明价格上界时零 TikHub HTTP、零可见 StudyRun。
- 普通采集路径只允许 `search_posts`、`fetch_post`、`fetch_comments`，且只接受图文帖子；`fetch_account` 在 Gateway 前 fail closed。
- 30 帖和 30 分钟只保留为软阈值/观测指标，不产生 `EvidenceExhausted`，不清空 frontier；达到 200 才立即停止新工作。
- Candidate 只因身份/归因矛盾、foreign evidence、官方组织、空/灌水/不相关自我表达而整条拒绝；单个画像字段错误统一归一为 `NA`。
- `report_ready` 与 `sample_target_met` 分离；真实验收不要求 200，但要求正式 Panel `N>=1`、至少 1 条成功 Persona response、报告可追溯。
- TDD 固定为 RED → 验证预期失败 → 最小 GREEN → 聚焦回归 → 显式提交；没有观察到正确 RED 不写生产代码。
- 完成实现后先做独立只读代码审查和零成本 preflight；全部通过后只启动本地前后端，由用户亲自在 UI 输入 Query 触发真实 Run。

## File Map

### New files

- `collector/config/realtime_pipeline.v5.json`：新 Run 的不可变 v5 配置，冻结 200 目标、软阈值、authority/price manifest 引用与安全重试参数。
- `collector/research/budget_schema.py`：独立 budget authority SQLite schema、migration、immutable triggers 与静态 mutation registry。
- `collector/research/budget_authority.py`：scope/activation、event batch/hash chain、anchor、reservation/settlement/reconciliation、barrier/proof/release 的唯一 owner。
- `collector/research/tikhub_admission.py`：`CanonicalBillableRequest`、报价校验和 TikHub 唯一 socket-send Gateway。
- `collector/research/completion.py`：v5 `CollectionOutcome`、Run-local close/abort/barrier/proof/terminal receipt 协议与 canonical digest builders。
- `collector/test_budget_authority.py`：authority 事件链、跨 Run 上限、并发、崩溃恢复和 release 测试。
- `collector/test_tikhub_admission.py`：逐请求报价、NO_SEND、dispatch、settlement、zero-socket-call 测试。
- `collector/test_research_completion.py`：第三步 closing、barrier、proof、Panel/terminal 承接测试。
- `collector/test_limit_ready_architecture.py`：本里程碑专用唯一 transport/release/importer 静态门禁，避免占用既有 untracked 门禁文件。
- `collector/test_limit_ready_preflight.py`：本里程碑专用零成本 live preflight 与隔离环境测试，避免修改既有 dirty preflight 测试。

### Modified files

- `collector/research/config.py`、`collector/test_research_config.py`：加载 v5，旧 v3/v4 只读兼容，不允许旧未完成 Run 被 v5 Worker 续跑。
- `collector/research/schema.py`、`collector/test_research_schema.py`：Run DB migration 009，新增 creation/call/close/abort/barrier/proof/obligation/terminal/import facts。
- `collector/research/repository.py`、`collector/test_research_repository.py`：Run-local canonical facts、全字段 CAS、proof-bound completion、N=0 终态、terminal receipt。
- `collector/research/model_client.py`、`collector/research/rednote_client.py`、`collector/test_provider_clients.py`：TikHub 与 DeepSeek 发送边界分离；TikHub 强制走 Admission Gateway。
- `collector/research/scheduler.py`、`collector/test_realtime_scheduler.py`：删除 post/time soft-cap terminal 语义，保留 target、真实 frontier exhausted 与 durable retry。
- `collector/research/collector_service.py`、`collector/test_realtime_collector_v2.py`：checkpoint v5、规范 outcome、原子帖→评论→Candidate 循环、close/abort/drain。
- `collector/research/candidate_profiles.py`、`collector/test_candidate_profiles.py`：字段级 canonical normalization、候选有效性与 cohort eligibility 分离。
- `collector/research/handlers.py`、`collector/research/panel.py`、`collector/test_panel_builder.py`：proof-bound frozen eligible set 与有限 Panel。
- `collector/research/responses.py`、`collector/research/reporting.py`、相应测试：N 条终态 response、M>=1 报告、有限样本措辞。
- `collector/research/recovery.py`、`collector/research/worker.py`、`collector/test_internal_study_recovery.py`、`collector/test_research_worker.py`：唯一恢复顺序、post-seal retry、terminal release。
- `collector/api/studies.py`、`collector/api/models.py`、`collector/research/progress.py`、API/progress 测试：不可见 creation intent、安全公开状态、cancel/恢复语义。
- `src/research/studyProgress.js`、`src/research/studyProgress.test.mjs`、`src/research/progressState.js`、`src/research/progressState.test.mjs`、`src/pages/Research.jsx`：显示 closing/内部暂停/有限样本，不泄漏 Provider/价格/checkpoint。
- `collector/integration/run_real_study.py`、`collector/test_real_study_runner.py`：隔离 DB、固定 authority、7 美元累计审计、冻结与验收。
- `collector/research/resilience.py`：跨 Planner/Candidate/Response/Report 的持久 model stage gate、circuit、half-open 单 probe 和 recovery receipt。

---

## Task 1: 冻结基线并建立 v5 纯合同

**Files:**

- Create: `collector/config/realtime_pipeline.v5.json`
- Create: `collector/research/completion.py`
- Modify: `collector/research/config.py`
- Modify: `collector/test_research_config.py`
- Test: `collector/test_research_completion.py`

**Interfaces:**

- Produces: `CollectionOutcome(kind, checkpoint_digest, close_reason, sample_target_met)`；`canonical_digest(domain, payload)`；`PipelineConfig.schema_version == 5`。
- Consumes: 子 SPEC 第 6、7、10、14 节的 outcome、时间边界和 v5 恢复合同。

- [ ] 写 RED：v5 config 精确字段/7 美元/软阈值，且不再包含 TikHub 600 次、DeepSeek 260 次或 3M/1.5M token 的全 Run hard stop；旧未完成 v4 fail closed；全部合法/非法 outcome；canonical digest 对键序稳定、对字段变化敏感。
- [ ] 运行 `python test_research_config.py` 与 `python test_research_completion.py`，确认分别因 v5 未支持和模块不存在而失败。
- [ ] 最小实现 v5 config parser、不可变 DTO 与 digest builder；不接 Provider、不改 Worker。
- [ ] 重跑两项测试并执行 `python test_research_pipeline_contract.py`。
- [ ] 显式暂存上述文件，提交 `feat(research): define v5 completion contracts`。

## Task 2: 建立 Run DB 与独立 authority schema

**Files:**

- Create: `collector/research/budget_schema.py`
- Modify: `collector/research/schema.py`
- Modify: `collector/test_research_schema.py`
- Create: `collector/test_budget_authority.py`

**Interfaces:**

- Produces: `initialize_budget_authority(path, manifest, now)`；Run DB migration 009；authority migration 001。
- Run facts: `study_creation_intent`、`provider_call_intent`、`run_close_intent`、`run_abort_intent`、`run_completion_barrier_receipt`、`run_authority_import_fact`、`blocking_obligation`、`budget_completion_proof`、`run_terminal_receipt`。
- Authority facts: scope/activation/pricing/reservation/attempt/settlement/adjustment/event/batch/anchor projection/completion/release。

- [ ] 写 RED：两套 migration 幂等；所有 append-only 行拒绝 UPDATE/DELETE；状态图非法边失败；source/importer/release registry 数量和 owner 精确匹配 SPEC。
- [ ] 运行 `python test_research_schema.py`、`python test_budget_authority.py`，确认缺表/缺 trigger/缺 API 的预期失败。
- [ ] 实现 migration 和 DB-level invariants；Run DB 不得 `ATTACH` authority，authority 不得写 Run 表。
- [ ] 重跑测试；额外以两个临时 SQLite 连接验证 schema/instance/path 漂移 fail closed。
- [ ] 提交 `feat(research): add completion and budget schemas`。

## Task 3: 实现 authority event batch、anchor 与单 active scope

**Files:**

- Create: `collector/research/budget_authority.py`
- Modify: `collector/test_budget_authority.py`

**Interfaces:**

- Produces: `BudgetAuthority.open_verified(manifest, now)`、`activate_run(intent_id, now)`、`append_event_batch(operation, events, now)`、`verify_anchor()`、`release_run(receipt_id, now)`。
- Invariant: 每个 mutation 在同一 `authority-anchor.lock` 内完成 reconcile → SQLite commit → durable anchor replace；只允许补锚一个完整 batch。

- [ ] 写 RED：同路径/instance/scope 复开幂等；不同 cap/path/copy 拒绝；A/B 并发只有一个 active；单/多 event batch；commit/anchor 三个 crash gap；旧 writer sequence 不回退。
- [ ] 运行指定测试，确认缺少 owner/anchor/chain 行为而失败。
- [ ] 最小实现跨进程锁、canonical event digest、batch digest、atomic replace 和单 active activation。
- [ ] 重跑并增加 tamper 测试：修改 event/batch/anchor 任一关键字段后所有 admission 均零写入。
- [ ] 提交 `feat(research): add anchored budget authority`。

## Task 4: 把 Study 创建改成不可见 intent → authority activation → promotion

**Files:**

- Modify: `collector/research/repository.py`
- Modify: `collector/api/studies.py`
- Modify: `collector/test_research_repository.py`
- Modify: `collector/test_study_api.py`
- Modify: `collector/test_budget_authority.py`

**Interfaces:**

- Produces: `prepare_study_creation_intent(...) -> intent_id`、`promote_activated_study(intent_id, activation_receipt_id, now)`；authority importer 只收 `intent_id` 并以只读 canonical Run DB 回源。

- [ ] 写 RED：preflight/price proof 未就绪时零可见 Run；intent commit、activation、promotion 每个 crash gap可幂等恢复；A/B 并发 loser 返回 `409 study_in_progress` 且零 Planner/Provider work。
- [ ] 运行 `python test_study_api.py`、`python test_research_repository.py`、`python test_budget_authority.py`，确认旧 `confirm_draft()` 提前创建 Run 的预期失败。
- [ ] 实现两阶段创建和 ID-only importer；API 只映射安全产品错误，不输出 authority/Provider 细节。
- [ ] 重跑并验证旧 idempotency/FrozenPlan/required Persona 契约不退化。
- [ ] 提交 `feat(research): activate live studies before promotion`。

## Task 5: 建立 TikHub 唯一 Admission Gateway

**Files:**

- Create: `collector/research/tikhub_admission.py`
- Modify: `collector/research/model_client.py`
- Modify: `collector/research/rednote_client.py`
- Modify: `collector/research/repository.py`
- Create: `collector/test_tikhub_admission.py`
- Modify: `collector/test_provider_clients.py`

**Interfaces:**

- Produces: `CanonicalBillableRequest`；`TikHubAdmissionGateway.execute(request, send, now)`。
- Request binds: run/activation、operation/method/endpoint、canonical params/hash、pricing version/digest、credential fingerprint、`certified_request_maximum_microusd`、dispatch deadline。

- [ ] 写 RED：6,999,999+1 可发、+2 零 HTTP；并发 reservation 不越界；缺失/过期/币种/operation/digest/fingerprint/参数漂移均 zero socket call；cache replay=0；`fetch_account`=0；DeepSeek 不进入 authority。
- [ ] 写 RED：reservation 后 deadline/credential/gate/cancel/fence 变化写唯一 NO_SEND；dispatch 后 success/4xx/5xx/timeout/断连/内容失败均保留保守成本；重放不双发。
- [ ] 运行 `python test_tikhub_admission.py` 与 `python test_provider_clients.py`，确认 send 仍可绕过 authority 的预期失败。
- [ ] 实现 `provider_call_intent → reservation/anchor → dispatch_started → socket send → settlement decision`；让 `rednote_client._get` 成为 Gateway 内唯一 socket 边界。
- [ ] 重跑并使用计数 transport 明确断言每个拒绝场景 `send_count == 0`。
- [ ] 提交 `feat(research): guard every tikhub request by cost admission`。

## Task 5B: 对账 shortfall 并闭合 budget obligation

**Files:**

- Modify: `collector/research/budget_authority.py`
- Modify: `collector/research/completion.py`
- Modify: `collector/research/repository.py`
- Modify: `collector/test_budget_authority.py`
- Modify: `collector/test_research_completion.py`

**Interfaces:**

- Produces: `import_official_billing_artifact(artifact_id, now)`、`reconcile_episode(episode_id, now)`、`import_budget_transition_receipt(receipt_id, now)`、`confirm_budget_transition(final_receipt_id, now)`、`freeze_reconciliation_disposition(intent_id, now)`。
- Fixed order: official artifact → per-attempt exact mapping/observation → append-only adjustment set → exactly one `budget_reconciled|budget_integrity_failed` result event → Run transition receipt → authority ack/batch/anchor → Run final receipt → authority final confirmation → N=0/N>=1 disposition。

- [ ] 写 RED：首个/后续 shortfall 同一 episode 与 frozen cutoff；遗漏/重复/未归属 attempt 或 account-level 费用不得签 result/proof；两个 attempt 不得跨 attempt 抵扣。
- [ ] 写 RED：0/1/多个 adjustment 都只推进一个 result event sequence；adjustment/pricing 属于 result payload，不得各自产生 event；任何 UPDATE/DELETE/负数由 trigger 拒绝。
- [ ] 写 RED：`shortfall_open → reconciled_pending_disposition → resolve_open|replace_open` 的 receipt/ack/final-confirm 每个 commit/anchor/import crash gap和双恢复者；final-confirm 前始终 blocked。
- [ ] 写 RED：N=0 disposition 必须在 Candidate/model/TikHub drain 同一事务冻结；有新有效 Persona 时选 limited completion，无 Persona且有新 certified probe 额度时才 replace-open，否则永久关闭。
- [ ] 运行 `python test_budget_authority.py` 与 `python test_research_completion.py`，确认缺少 mapping/result/ack/final-confirm 的预期失败。
- [ ] 最小实现 official artifact schema、attempt mapping、adjustment set、唯一 result event、双向 receipt/ack/final-confirm 和 frozen disposition；任何冲突 fail closed且零 TikHub HTTP。
- [ ] 重跑 shortfall/reconciliation 全矩阵：正常 admission 的 committed upper bound 永不越过 `7_000_000`；若 Provider 违反 certified maximum 使 `required_effective>7_000_000`，必须完整记录真实 adjustment/actual、永久 `budget_integrity_failed`、后续零 HTTP且不得签成功 proof，不能截断账本伪装合规。
- [ ] 提交 `feat(research): reconcile tikhub billing shortfalls`。

## Task 6: 修复最初的第三步截断并升级 checkpoint v5

**Files:**

- Modify: `collector/research/scheduler.py`
- Modify: `collector/research/collector_service.py`
- Modify: `collector/research/handlers.py`
- Modify: `collector/test_realtime_scheduler.py`
- Modify: `collector/test_realtime_collector_v2.py`
- Modify: `collector/test_realtime_resilience.py`

**Interfaces:**

- Consumes: v5 outcome、Admission Gateway、现有 canonical work keys。
- Produces: v5 checkpoint，显式 `intake=open|closing|closed`、close/abort identity、pending work、obligations、eligible snapshot 与 authority projection。

- [ ] 先反转现有 post-cap 测试：30/31 帖与时间阈值不能返回 `EvidenceExhausted`、不能清 frontier，仍按帖→评论→Candidate 原子循环；200 target 优先立即关闭新 admission。
- [ ] 写 RED：真实 frontier/planner exhaustion、cost cap、source technical、cancel、retry/action-required 各自只产生一个规范 outcome，不被 Worker 二次解释。
- [ ] 运行三个测试文件，保存原始失败断言，确认复现的正是“第三步停止且第四步不承接”。
- [ ] 删除 `_seal_v4_post_cap` 的终止语义，新增 v5 路径；已完成 v4 只读，未完成 v4 fail closed。
- [ ] 重跑；额外断言普通路径全程 `fetch_account_calls == 0`、图文过滤发生在 post detail 后且视频不进评论。
- [ ] 提交 `fix(research): keep soft limits from terminating collection`。

## Task 7: Candidate 字段级归一与逐人入池

**Files:**

- Modify: `collector/research/candidate_profiles.py`
- Modify: `collector/research/collector_service.py`
- Modify: `collector/research/repository.py`
- Modify: `collector/test_candidate_profiles.py`
- Modify: `collector/test_realtime_collector_v2.py`

**Interfaces:**

- Produces: `canonicalize_candidate_profile(packet, dimensions, model_value) -> CandidateProfile | CandidateProfileFailure`。
- Invariant: candidate validity、cohort eligibility、dimension completeness 是三个独立结果；同 account 合并，distinct account 同文案不合并。

- [ ] 写 RED：NA 携值/ref、single/multi 类型错误、缺失/重复维度只把该字段归一为 `NA`；顶层 reason/depth/cohort 从本地证据重算。
- [ ] 写 RED：foreign ref/identity mismatch、官方组织、空/灌水/不相关自我表达整候选失败；一条可归因有效表达即 usable thin；作者使用自己的帖子表达，评论者使用评论+同帖上下文。
- [ ] 运行 `python test_candidate_profiles.py` 和相关 collector 测试，确认当前单字段放大为整候选失败。
- [ ] 实现纯 canonicalizer 并在 `_settle_v4_profile` 的 v5 successor 中逐候选持久化；一个候选终态后即可进入 provisional/eligible pool，不等待整批。
- [ ] 重跑并验证 10/10 合法 Candidate 可全部进入 eligible，不引入主观分数门槛。
- [ ] 提交 `fix(research): normalize partial persona profiles`。

## Task 7B: 统一 TikHub/DeepSeek 持久 gate、熔断器与恢复 saga

**Files:**

- Modify: `collector/research/schema.py`
- Modify: `collector/research/repository.py`
- Modify: `collector/research/resilience.py`
- Modify: `collector/research/budget_schema.py`
- Modify: `collector/research/budget_authority.py`
- Modify: `collector/research/tikhub_admission.py`
- Modify: `collector/research/model_client.py`
- Modify: `collector/research/handlers.py`
- Modify: `collector/research/recovery.py`
- Modify: `collector/research/worker.py`
- Modify: `collector/test_realtime_resilience.py`
- Modify: `collector/test_budget_authority.py`
- Modify: `collector/test_tikhub_admission.py`
- Modify: `collector/test_provider_clients.py`
- Modify: `collector/test_internal_study_recovery.py`
- Modify: `collector/test_research_worker.py`

**Interfaces:**

- Produces: `StepProviderOutcome`；Run-local `model_stage_gate`/`model_pause_intent`/`deepseek_recovery_receipt`；authority-owned TikHub `provider_circuit`/provisional fence/`circuit_probe_authorization`/probe lease projection；TikHub circuit 与 probe owner 的稳定 key 必须精确绑定 `(run_activation_id, provider, operation_or_stage, config_version)`，DeepSeek 则绑定 `(run_activation_id, model_stage, config_version)`，不得跨 Run、跨 operation 或跨配置继承。
- Stages: TikHub transport，以及 DeepSeek Planner、Candidate profile、Persona response、Report compose；共享安全 failure taxonomy，但 authority ownership、计费与恢复 receipt 按 Provider 边界分离。

- [ ] 写 RED：60 秒窗口内 3 个不同 canonical work 的 transient failure 才使 `closed→open`；首次冷却 30 秒，后续指数退避且不超过 600 秒；global auth/quota/service failure 直接 `suspended`；half-open 只能单 probe，其他 Worker `retry_later`；probe success/re-failure 只有一个 canonical transition。上述窗口、阈值与 backoff 必须进入 v5 config 并冻结进 circuit projection。
- [ ] 写 RED：非法/content/contract output 必须证明 Provider availability `healthy` 并关闭 transient circuit；该业务 work 独立有限重试并终态化，达到 stage-wide 上限时原子创建 successor model blocker/action-required，绝不能把 content failure 计入 availability circuit。
- [ ] 写 RED：TikHub probe token 只能 `issued→bound→send|expired|revoked`；由 authority 创建 provisional fence，单 probe 仍通过同一美元 Admission Gateway并计入7美元；同一 recovery generation 的第 3 次 probe transient/token/lease failure 才进入 `suspended_action_required`，不得把首次 3-work 开路阈值误当 suspension 阈值；terminal close/abort 可唯一 supersede 未使用 token。
- [ ] 写 RED：Run A 释放 active slot 后 Run B 不继承 Run A 的 circuit/token/lease；同一 Run 的 `search_posts`、`fetch_post`、`fetch_comments` 使用彼此独立的 circuit 与 half-open owner。
- [ ] 写 RED：pause intent、authority/model fence、recovery receipt、Run CAS 每个 crash gap和双恢复者；旧 call key不可复用，新 recovery cycle 必须生成稳定新 key。
- [ ] 写 RED：collecting closing 前 Candidate gate/work/lease 必须全部 terminal；Panel/answer/report 阶段 action-required 不得释放 active Run或伪造报告。
- [ ] 逐一运行全部六个门禁：`python test_realtime_resilience.py`、`python test_budget_authority.py`、`python test_tikhub_admission.py`、`python test_provider_clients.py`、`python test_internal_study_recovery.py`、`python test_research_worker.py`，确认当前 Handler/Worker 对不同阶段重复猜测 ProviderError 的预期失败。
- [ ] 实现统一 taxonomy 与分属 authority/Run DB 的 gate/circuit/recovery；删除 v5 路径中的 DeepSeek 全 Run call/token hard stop，只保留逐 work 有限 retry、并发与单请求输出 token 边界。
- [ ] 重跑四阶段矩阵和 Worker 生命周期回归，逐项确认无 busy-loop、无重复模型调用、无跨阶段误恢复。
- [ ] 仅暂存本任务 hunk，提交 `fix(research): persist provider stage recovery`。

## Task 8: 实现 close/abort、obligation drain、barrier 与 v8 proof

**Files:**

- Modify: `collector/research/completion.py`
- Modify: `collector/research/budget_authority.py`
- Modify: `collector/research/repository.py`
- Modify: `collector/research/recovery.py`
- Modify: `collector/test_budget_authority.py`
- Modify: `collector/test_research_completion.py`
- Modify: `collector/test_internal_study_recovery.py`

**Interfaces:**

- Produces: `request_collection_close`、`request_run_abort`、`drain_obligations`、`seal_completion_barrier`、`sign_run_budget_drained_v8`、`import_budget_completion_proof`。
- Fixed order: intent → authority event/anchor → Run ack → drain → source-admission seal/barrier → proof/anchor → predecessor ack补导 → proof import。

- [ ] 写 RED：target/exhausted/source-technical/provider-drained 并发只一个 close；cancel/internal fatal 只一个 abort；post-seal cancel authority 零写。
- [ ] 写 RED：barrier/abort/proof 三种线性化顺序、pre-seal recovery 与 seal 竞态、proof 已签但 Run ack 缺失、双 importer、authority 暂不可用 post-seal retry。
- [ ] 写 RED：shortfall fence、跨 Run effective committed、reconciliation adjustment、final-confirm obligation；未排空 Candidate/model/TikHub work 或 open blocker 时不得签 proof。
- [ ] 运行三个测试文件，确认缺少 barrier/proof/ack 导致预期 RED。
- [ ] 实现 Run-local intents、ID-only importers、组合 obligation、`completion_source_admission=sealed` 和 `run_budget_drained:v8`；`complete_step()` 只读本地已导入 proof，不跨库事务。
- [ ] 重跑 crash/concurrency 矩阵；每个重放只产生一个 canonical event/ack/proof且零重复 HTTP。
- [ ] 提交 `feat(research): seal collection with canonical completion proof`。

## Task 9: 承接第三步到 Panel、回答、报告和唯一 release

**Files:**

- Modify: `collector/research/handlers.py`
- Modify: `collector/research/panel.py`
- Modify: `collector/research/responses.py`
- Modify: `collector/research/reporting.py`
- Modify: `collector/research/repository.py`
- Modify: `collector/research/worker.py`
- Modify: `collector/test_panel_builder.py`
- Modify: `collector/test_response_service.py`
- Modify: `collector/test_report_composer.py`
- Modify: `collector/test_research_worker.py`
- Modify: `collector/test_research_completion.py`

**Interfaces:**

- Produces: `terminalize_collection_without_panel(...)`、proof-bound stable Panel snapshot、`N` terminal response rows、`run_terminal_receipt`、authority 唯一 `release_run(receipt_id)`。

- [ ] 写 RED：缺 barrier/proof 不进 screening；`N=0` 无 Panel/Response/Report；`1<=N<200` 冻结 N 人 limited Panel；`N>=200` 只取稳定前 200。
- [ ] 写 RED：每个 Panel member 恰有 success/technical-failure response；`M=0` action-required，`M>=1` 才合成报告；报告显示 `N/200`、`M/N responded`、真实 stop reason。
- [ ] 写 RED：每次阶段 CAS 重验 proof/integrity/activation；终态 receipt 前必须排空 DeepSeek work；release endpoint 全系统恰好一个，A release 重放不能释放 B。
- [ ] 运行五个测试文件，确认旧 handler/Worker 会提前推进或本地终态化。
- [ ] 最小实现 proof-bound handoff、N=0 专用终态、有限 Panel/Responses/Report、terminal receipt/release；逐块合并并保护 `worker.py` 原有 maintenance 修改。
- [ ] 重跑现有 M2/M3 E2E：`python test_research_m2_e2e.py`、`python test_research_m3_e2e.py`。
- [ ] 仅暂存本任务 hunk，提交 `fix(research): carry limited samples through report ready`。

## Task 10: 公开状态、取消/恢复与前端稳定显示

**Files:**

- Modify: `collector/api/models.py`
- Modify: `collector/api/studies.py`
- Modify: `collector/research/progress.py`
- Modify: `collector/test_research_progress.py`
- Modify: `collector/test_research_progress_api.py`
- Modify: `collector/test_study_api.py`
- Modify: `src/research/studyProgress.js`
- Modify: `src/research/studyProgress.test.mjs`
- Modify: `src/research/progressState.js`
- Modify: `src/research/progressState.test.mjs`
- Modify: `src/pages/Research.jsx`

**Interfaces:**

- Public states: `running|retry_wait|action_required|complete|cancelled|failed`；新增安全 reason 只表达“正在安全停止采集”“内部数据服务暂不可用”“内部成本校验暂未完成”。
- Public sample: `product_target`、`run_target`、`actual`、`target_met`；Candidate/provisional 与正式 Panel 分离。

- [ ] 写 API/JS RED：closing 不显示“已停止”；cost cap 显示正在用现有样本完成；Provider/价格/checkpoint/internal code 永不出 DTO；`report_ready` 不等于 target met。
- [ ] 运行 `python test_research_progress.py`、`python test_research_progress_api.py`、`python test_study_api.py` 和两个 Node 测试，确认当前 contract 不支持新状态。
- [ ] 实现安全投影和前端文案；轮询/刷新只读，不拥有状态迁移权；保留当前 dirty UI 的既有行为。
- [ ] 重跑聚焦测试与 `npm.cmd run build`。
- [ ] 仅暂存本任务 hunk，提交 `feat(research): expose safe completion progress`。

## Task 11: 真实 Runner、架构门禁与零成本总回归

**Files:**

- Modify: `collector/integration/run_real_study.py`
- Modify: `collector/research/preflight.py`
- Modify: `collector/test_real_study_runner.py`
- Create: `collector/test_limit_ready_architecture.py`
- Create: `collector/test_limit_ready_preflight.py`
- Modify: `collector/test_realtime_pipeline_acceptance.py`

**Interfaces:**

- Produces: 一次性 manifest-bound real runner；输出新的 Run DB、budget authority、审计 JSON 与 frozen copy 的绝对路径，不输出密钥。

- [ ] 写 RED：exact Query digest、固定 authority/path/instance、全里程碑 7 美元累计、单 active Run、price validity 覆盖、隔离 DB、禁止 frozen DB、退出时冻结审计。
- [ ] 写静态 RED：TikHub socket-send 只有 Gateway 一处；release mutation 一处；authority importers 全在 registry；无 `fetch_account` 普通路径；前端/DTO 无敏感字段；不要读取或提交既有 untracked `test_forbidden_dependencies.py`。
- [ ] 写 runner RED：删除 600 次 TikHub、260 次 DeepSeek、3M/1.5M token 的全 Run终止条件；TikHub只受美元 authority约束，DeepSeek只受逐 work 有限重试/熔断约束。
- [ ] 写 preflight RED：authority/path/instance、official price artifact、credential fingerprint、有效期和逐 operation certified maximum 任一不合法时，零 TikHub/DeepSeek、零可见 Run；只输出安全产品错误。
- [ ] 运行 `python test_real_study_runner.py`、`python test_limit_ready_architecture.py`、`python test_limit_ready_preflight.py`、`python test_realtime_pipeline_acceptance.py`，确认旧 call-count runner 与旧 preflight 不满足美元协议。
- [ ] 更新 runner/preflight、把 runtime default 切换到 v5，并实现专用门禁；任何 live 条件不满足时必须在零 Provider 调用处停止。
- [ ] 运行本计划全部 Python 聚焦测试、仓库 Python test 脚本集合、前端 Node tests 与 build；保存逐命令退出码和失败归属。
- [ ] 提交 `test(research): gate limit-ready live validation`。

## Task 12: 独立复审、服务启动与用户亲测交接

**Files:**

- No production-file change unless review first produces a new failing test.
- Create under ignored `.local`: fresh Run DB、authority、anchor、query/manifest/audit artifacts。

- [ ] 派发独立只读审查，锁定 BASE/HEAD，检查 SPEC 第 16–20 节、全部 changed lines、dirty-file 边界和可复现测试；P1/P2 必须先回到 RED→GREEN 修复。
- [ ] 零成本 preflight：创建空的 ignored 隔离 Run DB 与测试用户但不创建 Run；冻结 v5 config、authority path/instance、price manifest/digest；验证密钥只存在不输出值、certified maximum、authority integrity、active slot 为空、端口占用和 TikHub/DeepSeek 调用计数均为 0。
- [ ] API 与 Worker 启动前在各自进程显式设置同一 `APP_DB`、`MP_RESEARCH_CONFIG_PATH`、authority/manifest path；启动后从健康检查与只读诊断回读并比对 Run DB绝对路径、config digest、authority instance/scope，任一不一致立即停服且零 Provider 调用。
- [ ] 在 `127.0.0.1:8001` 启动 API、在 `127.0.0.1:5173` 启动前端、启动一个 Worker；确认 UI 登录后可见 Run 数为 0，不代用户提交 Query。
- [ ] 给用户测试账号/密码、地址和唯一测试 Query；用户提交后持续监控 authority effective committed、Run/step/provider/candidate/panel/response/report 状态，每 60 秒报告真实进度。
- [ ] 若 Run 到达 `report_ready`，冻结 DB 和审计；若遇可复现代码 bug，先写 RED 再修并从同一 scope 新隔离 Run 重试；若遇确凿外部不可控问题，保留 `action_required` 证据且不突破 7 美元。
- [ ] 最终核对 `git diff --check`、显式 staged diff、测试证据、真实 Run 审计和未触碰的既有 dirty files，创建独立里程碑 commit；不 push。

## Completion Evidence

- 所有 Task 的 RED 都曾按预期失败，随后 GREEN；测试日志可定位到命令和退出码。
- 独立审查无未解决 P1/P2；P3 明确记录。
- 用户在本地 UI 提交：`我最近想给自己的咖啡店装修，什么风格（颜色/材质/布局）比较受大众喜欢？`
- 全里程碑 TikHub authority `effective_committed_upper_bound_microusd <= 7_000_000`，无未归属收费 attempt。
- 最终 Run 为 `report_ready`，正式 Panel `N>=1`，terminal response rows=`N`，successful responses `M>=1`，report=1；`sample_target_met` 独立且可为 false。
- 新 Run DB、authority、anchor、冻结副本与审计文件均位于 ignored `.local`，冻结历史 DB 未读未改。
- 最终提交只包含本里程碑文件/行，原有 tracked/untracked 修改完整保留。
