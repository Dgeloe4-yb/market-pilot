# Realtime Persona 状态机闭环修复实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 修复独立审查确认的六个状态机闭环缺口，使新的 realtime Persona Run 只能在达到 200 或严格证据耗尽时结束，并能从 Provider、Planner 和软暂停状态安全恢复。

**Architecture:** 保留现有单 Worker、SQLite checkpoint、Provider ledger 和 v4 Scheduler 架构。修复集中在 canonical collecting contract、纯 Scheduler、Collector 状态迁移与内部恢复服务；不引入新任务队列，不读取旧 Run，不调用真实 Provider。

**Tech Stack:** Python 3.13、FastAPI、SQLite、`unittest`/现有脚本测试、Vite + React、Node `.mjs` 合约测试。

## Global Constraints

- 实施工作树固定为 `D:\market pilot\realtime-pipeline.local`，分支固定为 `codex/realtime-persona-pipeline`。
- 计划基线为 `978063ea0f8efe0aaffb7aee820cdb308c4765f5`；实施前必须重新核验，不得假定 HEAD 未变化。
- collecting 外层 envelope 固定为 schema v3，内层 `CollectionCheckpoint` 固定为 schema v4，Provider collection call key 固定为 v3。
- 同时最多 5 个活跃方向；历史方向总数不设 5 的上限。
- 达到 200 后停止新的采集调用；未达到 200 时只能由合法 `no_new_direction` 参与证据耗尽。
- TikHub/DeepSeek 密钥、余额和配额属于内部基础设施，普通用户不负责修复或触发恢复。
- 5 页和单帖 10 个有效 Persona 都是软暂停，不是永久停止。
- 自动测试只使用 fake、内存或临时 SQLite；禁止调用真实 TikHub/DeepSeek，禁止读取或修改冻结数据库。
- 不使用 `git add -A`，不 reset、不 clean、不覆盖现有 dirty changes。
- 每个任务只暂存计划明确列出的文件或 hunk；每次 commit 前必须检查 cached diff。
- 按用户既定选择在当前 Session 内联执行；完成聚焦与完整回归后，再启动独立审查 Session。

## Existing Dirty-File Gate

计划编写时，`src/research/api.js` 已有其他 Session 的 tracked 修改；下列文档也是未跟踪状态：

- `docs/superpowers/specs/2026-07-24-local-ten-persona-study-design.md`
- `docs/superpowers/specs/2026-07-28-realtime-persona-state-machine-closure-repair-design.md`
- 本实施计划

每个任务开始前运行：

```powershell
git rev-parse --abbrev-ref HEAD
git rev-parse HEAD
git status --short --untracked-files=all
git diff -- src/research/api.js
```

涉及 `src/research/api.js` 时只使用逐 hunk 暂存。每次 commit 前运行：

```powershell
git diff --cached --name-only
git diff --cached --check
git diff --cached
```

若 cached diff 出现本计划开始前的前端、maintenance、integration、local-study 或报告本地化修改，必须取消对应 hunk 的暂存。

## File Map

### Contract closure

- Modify `collector/research/collector_service.py`：共享 envelope 版本常量、checkpoint v4 状态验证。
- Modify `collector/research/handlers.py`：使用共享版本常量和 canonical envelope 恢复。
- Modify `collector/research/panel.py`：接受 outer v3、验证初始方向子集与合法动态方向。
- Modify `collector/test_panel_builder.py`：canonical envelope、动态方向和篡改 fail-closed 测试。
- Modify `collector/test_research_worker.py`：Handler envelope 版本回归。

### Active-direction scheduling

- Modify `collector/research/scheduler.py`：按 active slot 补方向，加入软暂停恢复动作。
- Modify `collector/research/query_planner.py`：初始 Query Plan 与全量历史方向分离输入。
- Modify `collector/research/collector_service.py`：传递完整历史，不构造超过 5 个方向的 `QueryPlan`。
- Modify `collector/test_realtime_scheduler.py`、`collector/test_query_planner.py`、`collector/test_realtime_collector_v2.py`。

### Circuit closure

- Modify `collector/research/collector_service.py`：half-open content/global/internal 分支显式迁移。
- Modify `collector/test_realtime_resilience.py`、`collector/test_realtime_collector_v2.py`。

### Internal recovery

- Create `collector/research/recovery.py`：checkpoint 恢复纯转换和内部 recovery service。
- Create `collector/resume_study.py`：仅供本机运维调用的恢复命令。
- Create `collector/test_internal_study_recovery.py`：CLI/service 临时库测试。
- Modify `collector/research/repository.py`：读取 action-required 快照与 compare-and-swap 原子恢复。
- Modify `collector/api/studies.py`：移除普通用户 resume route。
- Modify `collector/test_research_repository.py`、`collector/test_study_api.py`。
- Modify `src/research/api.js`、`src/research/studyProgress.js`、`src/research/StudyProgress.jsx`。
- Modify `src/research/resumeApi.test.mjs`、`src/research/studyProgress.test.mjs`。
- Modify `collector/research/progress.py`、`src/research/progressState.js` 及对应测试：公开状态只显示内部服务恢复语义。
- Modify `src/i18n/copy.js`：内部服务恢复的中英文安全文案。

### Planner contract recovery

- Modify `collector/research/query_planner.py`：三次确定性修复尝试、allowlist 校验码、新 cycle call key。
- Modify `collector/research/collector_service.py`：第三次失败进入内部 action-required，不进入 internal failure。
- Modify `collector/research/progress.py`：内部 `planner_output_invalid` 投影为通用公开恢复状态。
- Modify `collector/test_query_planner.py`、`collector/test_realtime_collector_v2.py`、`collector/test_research_progress.py`。

### Comment soft pause

- Modify `collector/research/collector_service.py`：持久化 `soft_paused` 评论工作并按页恢复。
- Modify `collector/research/scheduler.py`：广度优先，深挖每次只恢复一页。
- Modify `collector/test_realtime_scheduler.py`、`collector/test_realtime_collector_v2.py`。

---

### Task 1: 统一 collecting envelope 与 Panel 动态方向契约

**Files:**

- Modify: `collector/research/collector_service.py:47-90,147-475`
- Modify: `collector/research/handlers.py:50-55,220-255`
- Modify: `collector/research/panel.py:955-996`
- Test: `collector/test_panel_builder.py`
- Test: `collector/test_research_worker.py`
- Include confirmed design: `docs/superpowers/specs/2026-07-28-realtime-persona-state-machine-closure-repair-design.md`
- Include plan: `docs/superpowers/plans/2026-07-28-realtime-persona-state-machine-closure-repair.md`

**Interfaces:**

- Produce `COLLECTING_ENVELOPE_SCHEMA_VERSION = 3` in `collector_service.py`.
- `handlers._envelope()` and `handlers._restore_envelope()` consume that constant.
- `PanelBuilder` consumes the same constant and validates `CollectionCheckpoint.from_dict()` without forcing all directions to equal the initial plan.
- Initial plan directions must be an immutable subset of `direction_history`; their ID, keyword and priority must match exactly.

- [x] **Step 1: 写 Panel 契约失败测试**

在 `collector/test_panel_builder.py` 扩展现有 `_complete_v2_screening` fixture，使 collecting step 写 outer v3 + checkpoint v4。新增三个测试，核心断言为：

```python
def test_panel_accepts_canonical_v3_envelope_with_dynamic_direction(self):
    checkpoint = self._v4_checkpoint(plan=self._plan())
    checkpoint["direction_history"].append({
        "direction_id": "dynamic-2",
        "keyword": "猫咪软便",
        "priority": 2,
        "status": "exhausted",
    })
    checkpoint["direction_state"]["dynamic-2"] = self._exhausted_direction()
    self._complete_v2_screening(
        run_id, plan, persona_ids,
        collecting_schema=3,
        collection_checkpoint=checkpoint,
    )
    panel = self.builder.build(run_id, plan, persona_ids)
    self.assertEqual(panel.actual_size, len(persona_ids))

def test_panel_rejects_mutated_initial_direction_inside_history(self):
    checkpoint = self._v4_checkpoint(plan=plan)
    checkpoint["direction_history"][0]["keyword"] = "被篡改关键词"
    self._complete_v2_screening(run_id, plan, (), collection_checkpoint=checkpoint)
    with self.assertRaises(PanelConfigurationMismatch):
        self.builder.build(run_id, plan, ())

def test_panel_rejects_noncanonical_collecting_envelope_version(self):
    self._complete_v2_screening(run_id, plan, (), collecting_schema=2)
    with self.assertRaises(PanelConfigurationMismatch):
        self.builder.build(run_id, plan, ())
```

- [x] **Step 2: 运行测试并确认按预期失败**

```powershell
Set-Location 'D:\market pilot\realtime-pipeline.local\collector'
python test_panel_builder.py
```

Expected: outer v3 被当前 Panel 的 `schema_version != 2` 拒绝；动态方向被 `expected_direction_ids` 全等校验拒绝。

- [x] **Step 3: 实现最小共享契约**

在 `collector_service.py` 定义：

```python
COLLECTING_ENVELOPE_SCHEMA_VERSION = 3
```

在 Handler 和 Panel 中引用该常量。Panel 恢复 checkpoint 后执行以下语义检查：

```python
history_by_id = {
    item["direction_id"]: item
    for item in collection_checkpoint.direction_history
}
for direction in restored.search_directions:
    history = history_by_id.get(direction.direction_id)
    if history is None or (
        history["keyword"] != direction.keyword
        or history["priority"] != direction.initial_priority
    ):
        raise PanelConfigurationMismatch(
            "initial query-plan direction changed during collection"
        )
```

调用 `CollectionCheckpoint.from_dict()` 时不再传初始 ID 作为完整集合，但继续依赖 checkpoint v4 的内部引用、唯一性和字段验证。

- [x] **Step 4: 跑聚焦测试**

```powershell
python test_panel_builder.py
python test_research_worker.py
python test_realtime_collector_v2.py
```

Expected: all exit 0。

- [x] **Step 5: 检查并提交 Task 1**

```powershell
git diff --check -- collector/research/collector_service.py collector/research/handlers.py collector/research/panel.py collector/test_panel_builder.py collector/test_research_worker.py docs/superpowers/specs/2026-07-28-realtime-persona-state-machine-closure-repair-design.md docs/superpowers/plans/2026-07-28-realtime-persona-state-machine-closure-repair.md
git add -- collector/research/collector_service.py collector/research/handlers.py collector/research/panel.py collector/test_panel_builder.py collector/test_research_worker.py docs/superpowers/specs/2026-07-28-realtime-persona-state-machine-closure-repair-design.md docs/superpowers/plans/2026-07-28-realtime-persona-state-machine-closure-repair.md
git diff --cached --check
git commit -m "fix(research): close collecting panel contract"
```

### Task 2: 将 5 个方向改为活跃槽位上限

**Files:**

- Modify: `collector/research/scheduler.py:239-313`
- Modify: `collector/research/query_planner.py:900-1002`
- Modify: `collector/research/collector_service.py:1262-1399`
- Test: `collector/test_realtime_scheduler.py`
- Test: `collector/test_query_planner.py`
- Test: `collector/test_realtime_collector_v2.py`

**Interfaces:**

- `select_next_action()` computes `active_slots = max_directions - active_count`; it never subtracts `len(direction_history)`.
- `QueryPlanner.expand()` keeps the frozen initial `QueryPlan` separate from `direction_history`.
- Exact signature after this task:

```python
def expand(
    self,
    existing_plan: QueryPlan,
    output_locale: str,
    yield_summary: dict[str, Any],
    expansion_round: int,
    slot_count: int | None = None,
    retry_cycle: int = 0,
    direction_history: tuple[dict[str, Any], ...] = (),
) -> DirectionExpansion:
```

- [x] **Step 1: 写历史超过 5 仍补槽的失败测试**

在 `collector/test_realtime_scheduler.py` 增加：

```python
def test_five_exhausted_history_directions_request_five_active_slots(self):
    state = fully_exhausted_state(direction_count=5, planner_exhausted=False)
    self.assertEqual(
        select_next_action(state, config(), NOW),
        ExpandDirections(slot_count=5, expansion_round=1),
    )

def test_four_active_and_six_historical_directions_request_one_slot(self):
    state = state_with_history(active=4, exhausted=2)
    self.assertEqual(
        select_next_action(state, config(), NOW),
        ExpandDirections(slot_count=1, expansion_round=3),
    )

def test_cooling_direction_still_occupies_active_slot(self):
    state = state_with_history(active=5, exhausted=4)
    state["work_unit_state"]["search:d1:1"] = cooling("2026-07-28T08:10:00Z")
    self.assertIsInstance(select_next_action(state, config(), NOW), RetryLater)
```

在 `collector/test_query_planner.py` 增加历史超过 5 的测试：

```python
def test_expand_accepts_unbounded_history_but_limits_new_batch_to_open_slots(self):
    history = tuple(
        {"direction_id": f"d{i}", "keyword": f"历史词{i}", "priority": i,
         "status": "exhausted"}
        for i in range(1, 9)
    )
    expansion = self.planner.expand(
        self.plan,
        "zh-CN",
        yield_summary(),
        4,
        slot_count=2,
        direction_history=history,
    )
    self.assertEqual(len(expansion.directions), 2)
    self.assertIn('"历史词8"', self.model.last_request.messages[1]["content"])
```

- [x] **Step 2: 运行测试并确认失败**

```powershell
python test_realtime_scheduler.py
python test_query_planner.py
```

Expected: Scheduler 返回 `EvidenceExhausted` 或错误 slot；Planner 拒绝超过 5 个历史方向或没有新参数。

- [x] **Step 3: 实现 active-slot 计算和独立历史输入**

将 Scheduler 的 history slot 逻辑替换为：

```python
active_count = sum(
    1 for item in history
    if isinstance(item, dict) and item.get("status") == "active"
)
active_slots = max(0, max_directions - active_count)
if active_slots and not state.get("planner_exhausted", False):
    return ExpandDirections(
        slot_count=active_slots,
        expansion_round=int(state.get("expansion_round", 0)) + 1,
    )
```

`QueryPlanner.expand()` 继续验证初始 `existing_plan` 为 1–5 个方向，但用 `direction_history` 构造全量 `historical_keywords`；`slot_count` 只要求 `1 <= slot_count <= max_directions`。Collector 删除包含全历史的 `replace(...search_directions=...)`，改为：

```python
expansion = planner.expand(
    self.query_plan,
    ctx.plan["output_locale"],
    yield_summary,
    action.expansion_round,
    action.slot_count,
    retry_cycle=work["retry_cycle"],
    direction_history=tuple(state["direction_history"]),
)
```

- [x] **Step 4: 跑聚焦测试**

```powershell
python test_realtime_scheduler.py
python test_query_planner.py
python test_realtime_collector_v2.py
```

Expected: all exit 0；5 个 exhausted 历史方向不再产生假 `EvidenceExhausted`。

- [x] **Step 5: 提交 Task 2**

```powershell
git add -- collector/research/scheduler.py collector/research/query_planner.py collector/research/collector_service.py collector/test_realtime_scheduler.py collector/test_query_planner.py collector/test_realtime_collector_v2.py
git diff --cached --check
git commit -m "fix(research): replenish active direction slots"
```

### Task 3: 闭合 half-open 探针的所有结果

**Files:**

- Modify: `collector/research/collector_service.py:780-865,1262-1400`
- Test: `collector/test_realtime_resilience.py`
- Test: `collector/test_realtime_collector_v2.py`

**Interfaces:**

- `content_failure` proves Provider transport availability and closes a half-open circuit while exhausting only current work.
- `transient_failure` continues to call `record_transient_failure()` and reopens half-open.
- `global_external_failure` returns `action_required`; checkpoint must not retain half-open.

- [x] **Step 1: 写 half-open content failure 集成失败测试**

在 `collector/test_realtime_collector_v2.py` 构造 open circuit 已到期、第一条搜索返回 `invalid_response`：

```python
def test_half_open_content_failure_closes_circuit_and_continues_other_work(self):
    collector, ctx, _repo, rednote, *_ = build_half_open_content_case()
    result = collector.collect(ctx)
    self.assertNotEqual(result.disposition, "retry_later")
    self.assertEqual(result.checkpoint.provider_circuit_state["tikhub"]["state"], "closed")
    self.assertEqual(
        result.checkpoint.work_unit_state["search:direction-1:0"]["status"],
        "exhausted",
    )
    self.assertIn(("search_posts", "第二方向关键词"), rednote.calls)
```

再增加 global failure 探针不悬挂和 internal exception 不吞并的断言。

- [x] **Step 2: 运行测试并确认失败**

```powershell
python test_realtime_resilience.py
python test_realtime_collector_v2.py
```

Expected: content failure 后 checkpoint circuit 仍为 `half_open`，第二工作单元无法执行。

- [x] **Step 3: 实现探针闭合**

在 `_execute_v4_work()` 和 `_execute_v4_expansion()` 捕获分支中，先记录授权前后的 circuit state。对 `content_failure` 执行：

```python
if error.scope == "content_failure":
    work.update({
        "status": "exhausted",
        "next_retry_at": None,
        "last_safe_failure_class": "content_failure",
    })
    state["provider_circuit_state"][provider] = close_circuit(
        state["provider_circuit_state"][provider]
    )
```

对 global failure 在保存 checkpoint 前也退出 half-open，但不把工作标成 completed/exhausted。内部异常保持原样上抛，不进行伪 Provider 状态迁移。

- [x] **Step 4: 跑聚焦测试并提交**

```powershell
python test_realtime_resilience.py
python test_realtime_collector_v2.py
git add -- collector/research/collector_service.py collector/test_realtime_resilience.py collector/test_realtime_collector_v2.py
git diff --cached --check
git commit -m "fix(research): close half-open probe outcomes"
```

### Task 4: 将 action-required 恢复收回内部并生成新 cycle

**Files:**

- Create: `collector/research/recovery.py`
- Create: `collector/resume_study.py`
- Create: `collector/test_internal_study_recovery.py`
- Modify: `collector/research/repository.py:2777-2830`
- Modify: `collector/research/progress.py`
- Modify: `collector/api/studies.py:617-626`
- Modify: `collector/test_research_repository.py`
- Modify: `collector/test_research_progress.py`
- Modify: `collector/test_study_api.py:652-735`
- Modify: `src/research/api.js:81-85` — dirty file，逐 hunk 暂存
- Modify: `src/research/studyProgress.js:49-73`
- Modify: `src/research/StudyProgress.jsx:4-10,118-125,158-176`
- Modify: `src/research/progressState.js:92-130`
- Modify: `src/i18n/copy.js`
- Modify: `src/research/resumeApi.test.mjs`
- Modify: `src/research/studyProgress.test.mjs`

**Interfaces:**

- Produce `prepare_action_required_resume(envelope: dict) -> dict` as a pure function.
- Produce repository methods:

```python
def action_required_recovery_snapshot(self, run_id: str) -> dict | None
def commit_action_required_recovery(
    self,
    run_id: str,
    expected_checkpoint_json: str,
    resumed_checkpoint: dict,
    now,
) -> dict | None
```

- Produce `InternalStudyRecovery.resume(run_id: str, now) -> dict | None`.
- Public progress projects all infrastructure action-required reasons to `service_recovery_required`; `canResume` is always false.

- [ ] **Step 1: 写 checkpoint 纯转换失败测试**

在新文件 `collector/test_internal_study_recovery.py` 添加：

```python
def test_prepare_resume_increments_only_unique_blocked_work_cycle(self):
    envelope = canonical_action_required_envelope()
    resumed = prepare_action_required_resume(envelope)
    work = resumed["collection_checkpoint"]["work_unit_state"]["search:d1:0"]
    self.assertEqual(work["retry_cycle"], 1)
    self.assertEqual(work["status"], "ready")
    self.assertIsNone(work["next_retry_at"])
    self.assertIsNone(work["last_safe_failure_class"])
    self.assertEqual(
        envelope["collection_checkpoint"]["work_unit_state"]["search:d1:0"]["retry_cycle"],
        0,
    )

def test_prepare_resume_rejects_zero_or_multiple_blocked_work_units(self):
    for envelope in (without_blocked_work(), with_two_blocked_work_units()):
        with self.assertRaises(ValueError):
            prepare_action_required_resume(envelope)
```

在 repository 测试中证明 CAS、重复恢复和旧 ledger 不变；在 Study API 测试中把旧 owner resume 的 202 期望改为 405，证明普通用户 route 已移除。

- [ ] **Step 2: 写前端失败测试**

将 `studyProgress.test.mjs` 的 action-required 期望改为：

```javascript
assert.deepEqual(
  resumePresentation({
    operational_state: 'action_required',
    action_required_code: 'service_recovery_required',
  }),
  { messageKey: 'process.serviceRecovery', canResume: false },
)
assert.equal(canResumeProgress({ operational_state: 'action_required' }), false)
```

删除 `resumeApi.test.mjs` 对公开 resume 请求的成功断言，改为断言 `researchApi.resume` 不存在。

- [ ] **Step 3: 运行测试并确认失败**

```powershell
Set-Location 'D:\market pilot\realtime-pipeline.local\collector'
python test_internal_study_recovery.py
python test_research_repository.py
python test_study_api.py
Set-Location 'D:\market pilot\realtime-pipeline.local'
node src/research/resumeApi.test.mjs
node src/research/studyProgress.test.mjs
```

Expected: 当前恢复只清 Run/Step 字段，不改 retry cycle；公开 route/API/button 仍存在。

- [ ] **Step 4: 实现内部恢复纯函数与 CAS**

`prepare_action_required_resume()` 必须深复制 envelope，严格要求 outer v3，并先通过 `CollectionCheckpoint.from_dict()` 完整验证和重序列化 checkpoint v4，再只选择：

```python
blocked = [
    work for work in checkpoint["work_unit_state"].values()
    if work["last_safe_failure_class"] == "global_external_failure"
]
if len(blocked) != 1:
    raise ValueError("action-required checkpoint needs one blocked work unit")
blocked[0]["retry_cycle"] += 1
blocked[0]["status"] = "ready"
blocked[0]["next_retry_at"] = None
blocked[0]["last_safe_failure_class"] = None
```

Repository commit 使用 `BEGIN IMMEDIATE`，并以 run status、step status、action code 和原始 `checkpoint_json` 做 compare-and-swap；先写新 checkpoint，再清 action 字段。第二次调用必须返回 `None`。

- [ ] **Step 5: 实现内部命令并移除普通用户恢复入口**

`collector/resume_study.py` 只接受 `--run-id`，调用 `InternalStudyRecovery`，输出不含 checkpoint/Provider 的 JSON：

```json
{"resumed":true,"run_id":"run-123","status":"collecting"}
```

删除 FastAPI `POST /api/studies/{id}/resume` route、`researchApi.resume`、按钮 handler 和 `canResumeProgress=true`。公共 action-required code 统一投影为 `service_recovery_required`，保留取消能力；在 `src/i18n/copy.js` 增加中英文 `process.serviceRecovery` 文案。

- [ ] **Step 6: 跑聚焦测试**

```powershell
Set-Location 'D:\market pilot\realtime-pipeline.local\collector'
python test_internal_study_recovery.py
python test_research_repository.py
python test_research_progress.py
python test_study_api.py
Set-Location 'D:\market pilot\realtime-pipeline.local'
node src/research/progressState.test.mjs
node src/research/studyProgress.test.mjs
node src/research/resumeApi.test.mjs
```

Expected: all exit 0；公共 UI 无 resume，内部恢复产生新 cycle。

- [ ] **Step 7: 逐 hunk 暂存并提交**

```powershell
git add -- collector/research/recovery.py collector/resume_study.py collector/test_internal_study_recovery.py collector/research/repository.py collector/research/progress.py collector/api/studies.py collector/test_research_repository.py collector/test_research_progress.py collector/test_study_api.py src/research/studyProgress.js src/research/StudyProgress.jsx src/research/progressState.js src/research/resumeApi.test.mjs src/research/studyProgress.test.mjs src/research/progressState.test.mjs src/i18n/copy.js
git add -p -- src/research/api.js
git diff --cached --check
git diff --cached
git commit -m "fix(research): make provider recovery internal"
```

### Task 5: 让 Planner 不合格输出进入三次修复与可恢复暂停

**Files:**

- Modify: `collector/research/query_planner.py:249-250,900-1002`
- Modify: `collector/research/collector_service.py:1262-1400`
- Modify: `collector/research/progress.py`
- Test: `collector/test_query_planner.py`
- Test: `collector/test_realtime_collector_v2.py`
- Test: `collector/test_research_progress.py`

**Interfaces:**

- Produce `PlannerOutputInvalid`, containing only `next_retry_cycle: int` and `validation_codes: tuple[str, ...]`.
- Validation codes are restricted to:

```python
PLANNER_VALIDATION_CODES = frozenset({
    "response_not_object",
    "missing_required_field",
    "invalid_field_type",
    "direction_count_exceeds_slots",
    "keyword_invalid",
    "historical_keyword_duplicate",
    "no_new_conflict",
})
```

- One `expand()` invocation makes at most three deterministic cycles: base, base+1, base+2.
- Exhausting three contract attempts returns Collector disposition `action_required` with internal code `planner_output_invalid`.

- [ ] **Step 1: 写 Planner 三次修复失败测试**

扩展 `RecordingModelClient` 支持响应队列并记录 call keys：

```python
def test_expand_repairs_two_invalid_outputs_with_distinct_cycles(self):
    model = RecordingModelClient([
        {"directions": "bad"},
        {"directions": [], "no_new_direction": False},
        expansion_payload("新方向"),
    ])
    planner = self.planner_with(model)
    result = planner.expand(
        self.plan, "zh-CN", yield_summary(), 2,
        slot_count=1, retry_cycle=4,
        direction_history=self.history,
    )
    self.assertEqual(result.directions[0].keyword, "新方向")
    self.assertEqual(
        [request.call_key for request in model.requests],
        [
            "query-planner:run-1:expand:2:cycle:4:v3",
            "query-planner:run-1:expand:2:cycle:5:v3",
            "query-planner:run-1:expand:2:cycle:6:v3",
        ],
    )
    self.assertIn(
        "previous_validation_codes=",
        model.requests[2].messages[1]["content"],
    )
```

再写三次均非法时抛 `PlannerOutputInvalid(next_retry_cycle=3)`，以及非法响应永不产生 `no_new_direction=True` 的测试。

- [ ] **Step 2: 写 Collector 第三次失败不进入 internal failure 的测试**

```python
def test_three_invalid_planner_outputs_pause_for_internal_recovery(self):
    collector, ctx, *_ = build_planner_contract_failure_case()
    result = collector.collect(ctx)
    work = result.checkpoint.work_unit_state["direction-expansion:1"]
    self.assertEqual(result.disposition, "action_required")
    self.assertEqual(result.public_code, "service_recovery_required")
    self.assertEqual(work["retry_cycle"], 3)
    self.assertFalse(result.checkpoint.planner_exhausted)
    self.assertIsNone(result.checkpoint.stop_reason)
```

- [ ] **Step 3: 运行测试并确认失败**

```powershell
python test_query_planner.py
python test_realtime_collector_v2.py
python test_research_progress.py
```

Expected: 当前第三个 expansion round 重新抛 `ProviderError`，Worker 路径会成为 internal failure。

- [ ] **Step 4: 实现 allowlist 校验反馈与三 cycle 循环**

QueryPlanner 每次 parse 失败只生成 allowlist code，不保存模型原文或 Python 异常文本。下一次 user prompt 增加：

```text
previous_validation_codes=["invalid_field_type"]
Return one complete JSON object matching the schema. Do not explain.
```

三次均失败时抛 `PlannerOutputInvalid(base_retry_cycle + 3, codes)`。Collector 捕获它后：

```python
work["retry_cycle"] = error.next_retry_cycle
work["last_safe_failure_class"] = "global_external_failure"
checkpoint = self._save_checkpoint(ctx, state, None)
return CollectionResult(
    "action_required",
    checkpoint,
    public_code="service_recovery_required",
)
```

删除 `if action.expansion_round >= 3: raise`。`expansion_round` 只表示有效扩展轮次，不再冒充格式重试次数。

- [ ] **Step 5: 跑聚焦测试并提交**

```powershell
python test_query_planner.py
python test_realtime_collector_v2.py
python test_research_progress.py
git add -- collector/research/query_planner.py collector/research/collector_service.py collector/research/progress.py collector/test_query_planner.py collector/test_realtime_collector_v2.py collector/test_research_progress.py
git diff --cached --check
git commit -m "fix(research): recover invalid planner output"
```

### Task 6: 将 5 页与 10 Persona 软暂停接入 v4 调度

**Files:**

- Modify: `collector/research/collector_service.py:76-90,235-265,1008-1087`
- Modify: `collector/research/scheduler.py:227-313`
- Test: `collector/test_realtime_scheduler.py`
- Test: `collector/test_realtime_collector_v2.py`

**Interfaces:**

- v4 `work_unit_state.status` adds `soft_paused` only for comments work；direction history also accepts `soft_paused` for a direction whose immediate breadth work is exhausted but whose productive posts remain recoverable.
- A soft-paused comments work keeps `next_retry_at=None`, `has_more=True`, cursor and last positive gain.
- Scheduler may return `ExecuteWork(work_id)` for one soft-paused comments unit only after no ready/cooling/breadth work remains.
- Direction `soft_paused` does not occupy one of the five active slots but prevents `EvidenceExhausted`.
- Stable recovery ordering: greater `last_page_gain`, then fewer `comment_pages`, then lexical `work_id`.

- [ ] **Step 1: 写 checkpoint 与纯 Scheduler 失败测试**

```python
def test_checkpoint_v4_accepts_soft_paused_comments_only(self):
    payload = checkpoint_v4_with_soft_paused_comments()
    self.assertEqual(CollectionCheckpoint.from_dict(payload).to_dict(), payload)
    payload["work_unit_state"]["search:d1:0"]["status"] = "soft_paused"
    with self.assertRaises(ValueError):
        CollectionCheckpoint.from_dict(payload)

def test_ready_breadth_work_wins_over_soft_paused_comments(self):
    state = state_with_ready_search_and_soft_paused_comment()
    self.assertEqual(
        select_next_action(state, config(), NOW),
        ExecuteWork("search:d2:0"),
    )

def test_soft_paused_comment_resumes_one_page_after_breadth_exhaustion(self):
    state = state_with_only_soft_paused_comments()
    self.assertEqual(
        select_next_action(state, config(), NOW),
        ExecuteWork("comments:d1:p-high:5"),
    )

def test_direction_with_only_soft_paused_posts_releases_active_slot(self):
    state = state_with_soft_paused_direction_and_four_active_directions()
    self.assertEqual(
        select_next_action(state, config(), NOW),
        ExpandDirections(slot_count=1, expansion_round=3),
    )
```

- [ ] **Step 2: 写 Collector 的 5 页、10 Persona 与一页恢复测试**

```python
def test_fifth_comment_page_soft_pauses_without_losing_cursor(self):
    result = collect_productive_five_page_post()
    post = result.checkpoint.post_state["post-1"]
    work = result.checkpoint.work_unit_state["comments:d1:post-1:5"]
    self.assertEqual(post["comment_pages"], 5)
    self.assertEqual(post["comment_cursor"], "page-6")
    self.assertTrue(post["has_more"])
    self.assertEqual(work["status"], "soft_paused")

def test_tenth_persona_soft_pauses_and_new_post_runs_first(self):
    collector, ctx, rednote = build_ten_persona_then_new_post_case()
    result = collector.collect(ctx)
    self.assertEqual(result.checkpoint.post_state["post-1"]["usable_unique_personas"], 10)
    self.assertLess(
        rednote.calls.index(("fetch_post", "post-2")),
        rednote.calls.index(("fetch_comments", "post-1", "page-after-pause")),
    )

def test_resumed_soft_pause_fetches_exactly_one_page_before_reselection(self):
    result, rednote = collect_from_only_soft_paused_posts()
    self.assertEqual(
        len([call for call in rednote.calls if call[0] == "fetch_comments"]),
        1,
    )
```

- [ ] **Step 3: 运行测试并确认失败**

```powershell
python test_realtime_scheduler.py
python test_realtime_collector_v2.py
```

Expected: checkpoint 拒绝 `soft_paused`；v4 Collector 在正增益时立即连续排下一页，不执行 5/10 阈值。

- [ ] **Step 4: 实现软暂停状态和调度优先级**

`CollectionCheckpoint._validate_v4_state()` 只允许 comments work 使用 work `soft_paused`，并允许 direction history 使用 `active | soft_paused | exhausted`。评论页结束后按以下顺序决定：

```python
if not post_state["has_more"] or post_state["last_page_gain"] == 0:
    next_status = "exhausted"
elif (
    post_state["comment_pages"] >= ctx.config.scheduler.max_comment_pages_per_post
    or post_state["usable_unique_personas"]
    >= ctx.config.scheduler.post_probe_target
):
    next_status = "soft_paused"
else:
    next_status = "ready"
```

软暂停 work ID 始终指向下一页 cursor。某方向没有即时 work、搜索广度已结束但仍有 soft-paused 帖子时，把方向标为 `soft_paused` 并释放 active slot。Scheduler 先选 ready、到期 cooling、方向补槽；只有这些均不存在且 Planner 尚不能产生新广度时，才把一个 soft-paused comments work 临时授权为执行。执行完成后必须重新进入 Scheduler，不能在 Collector 内循环读取第二页。

- [ ] **Step 5: 跑聚焦测试并提交**

```powershell
python test_realtime_scheduler.py
python test_realtime_collector_v2.py
git add -- collector/research/collector_service.py collector/research/scheduler.py collector/test_realtime_scheduler.py collector/test_realtime_collector_v2.py
git diff --cached --check
git commit -m "fix(research): schedule productive comment soft pauses"
```

### Task 7: 聚焦回归、完整回归与里程碑门禁

**Files:**

- Verify all files committed by Tasks 1–6
- No production edits unless a failing test proves a regression in this repair

**Interfaces:**

- Six review findings each have an explicit regression test.
- No test or verification command reads frozen databases or calls live providers.
- Final Git index and worktree provenance remain auditable.

- [ ] **Step 1: 运行六项聚焦回归**

```powershell
Set-Location 'D:\market pilot\realtime-pipeline.local\collector'
python test_panel_builder.py
python test_research_worker.py
python test_realtime_scheduler.py
python test_query_planner.py
python test_realtime_resilience.py
python test_realtime_collector_v2.py
python test_internal_study_recovery.py
python test_research_repository.py
python test_research_progress.py
python test_study_api.py
```

Expected: all exit 0。

- [ ] **Step 2: 运行相关前端合约测试**

```powershell
Set-Location 'D:\market pilot\realtime-pipeline.local'
node src/research/progressState.test.mjs
node src/research/studyProgress.test.mjs
node src/research/resumeApi.test.mjs
```

Expected: all exit 0。

- [ ] **Step 3: 运行完整无外部调用 Python 回归**

从 `collector` 目录枚举所有 `test_*.py`，逐个独立执行并记录退出码；不要运行 `collector/integration/test_real_*`：

```powershell
$tests = Get-ChildItem -LiteralPath . -File -Filter 'test_*.py' | Sort-Object Name
$failed = @()
foreach ($test in $tests) {
    python $test.FullName
    if ($LASTEXITCODE -ne 0) { $failed += $test.Name }
}
if ($failed.Count -gt 0) { throw "Failed tests: $($failed -join ', ')" }
```

Expected: no failed test names。

- [ ] **Step 4: 运行前端全套与 build**

```powershell
Set-Location 'D:\market pilot\realtime-pipeline.local'
npm.cmd test
npm.cmd run build
```

Expected: both exit 0。若依赖缺失，必须记录为环境阻塞，不得把未执行写成代码通过；不得联网安装依赖，除非用户另行确认。

- [ ] **Step 5: 验证提交与工作树边界**

```powershell
git diff --check 978063ea0f8efe0aaffb7aee820cdb308c4765f5..HEAD
git log -7 --oneline
git status --short --untracked-files=all
git diff --cached --name-only
```

Expected:

- 最近六个 repair commit 与计划任务一一对应；
- index 为空；
- 原有 unrelated tracked/untracked 修改仍存在且未进入 repair commits；
- 没有数据库、Provider payload、真实文本或密钥进入 Git。

- [ ] **Step 6: 独立审查门禁**

在六个修复 commit 和全部本地回归完成后，按用户既定选择创建独立审查 Session。审查范围固定为本计划六个 commit，不启动服务、不读取冻结库、不调用 TikHub/DeepSeek。

独立审查必须验证：

```text
Panel v3/v4 contract closes
active directions <= 5 while history is unbounded
half-open always exits after one probe
internal recovery creates exactly one new retry cycle
invalid Planner output never becomes no-new/internal failure
5-page/10-Persona thresholds are resumable soft pauses
```

发现 P1/P2 时回到对应 Task 重新 TDD；无 P1/P2 后，才向用户请求全新真实 Run 的单独授权。
