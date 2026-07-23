# Market Pilot 3.0 实时 Persona Pipeline M1：持久任务与 Worker 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement this plan task-by-task. Do not dispatch subagents unless the user separately authorizes delegation. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 用 SQLite 持久状态和独立 Python Worker 替换 GET `/api/run`、内存 `JOBS` 与 daemon thread，交付可幂等提交、查询、取消、租约恢复和内部用量记录的研究任务骨架。

**Architecture:** 认证与既有报告继续使用 `collector/api/db.py` 指向的 `app.db`。新增 `collector/research/` 包保存研究配置、状态机、迁移、Repository、步骤处理器协议和 Worker；FastAPI 只创建/读取状态，不在请求线程内执行长任务。M1 使用注入式假步骤处理器验证完整生命周期，M2/M3 再替换为真实业务步骤。

**Tech Stack:** Python 3.11、FastAPI、Pydantic、SQLite WAL、标准库 dataclass/uuid/hashlib/threading、现有 `TestClient` 测试风格。

## Global Constraints

- 执行基线是 `origin/main` 的双语代码，不是父工作树 `market-pilot-eng`。
- 只修改本计划列出的文件；不得读取测试 fixture 之外的真实行内容。
- 状态集合只允许 `queued/collecting/screening/building_panel/answering/synthesizing/report_ready/cancel_requested/cancelled/failed`，不得添加 `paused`。
- API 创建使用 POST 和一次性幂等键；相同用户与幂等键返回同一个 StudyRun。
- 外部调用期间不得持有 SQLite 写事务。
- M1 不调用 TikHub/DeepSeek，不产生真实成本。
- commit 步骤仅在用户批准里程碑 commit 后执行。

---

### Task 1: 建立版本化配置与执行模式门

**Files:**
- Create: `collector/research/__init__.py`
- Create: `collector/research/config.py`
- Create: `collector/config/realtime_pipeline.v1.json`
- Create: `collector/test_research_config.py`

**Database migration:** 无；本任务只读取并校验版本化 JSON 配置。

**Interfaces:**
- Produces: `PipelineConfig.load(path: str | None = None) -> PipelineConfig`
- Produces: `PipelineConfig.assert_mode_allowed(mode: Literal["fixture","integration","production"]) -> None`
- Produces: `config_version="realtime-pipeline-v1-candidate-1"`

- [ ] **Step 1: 写失败的配置测试**

```python
cfg = PipelineConfig.load(candidate_path)
check("target is 200", cfg.panel.target_size, 200)
check("no pause state", "paused" in cfg.allowed_statuses, False)
check("production rejects candidate", raises(ConfigNotCalibrated, lambda: cfg.assert_mode_allowed("production")), True)
check("fixture accepts candidate", cfg.assert_mode_allowed("fixture"), None)
check("all tunables come from one file", cfg.raw_magic_number_paths(), [])
```

- [ ] **Step 2: 运行 RED 测试**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python test_research_config.py
```

Expected: FAIL，因为 `collector.research.config` 尚不存在。

- [ ] **Step 3: 写入完整 candidate 配置**

`realtime_pipeline.v1.json` 固定为可审计候选值：

```json
{
  "schema_version": 1,
  "config_version": "realtime-pipeline-v1-candidate-1",
  "calibration_status": "candidate",
  "allowed_statuses": ["queued", "collecting", "screening", "building_panel", "answering", "synthesizing", "report_ready", "cancel_requested", "cancelled", "failed"],
  "panel": {"target_size": 200},
  "worker": {"lease_seconds": 60, "heartbeat_seconds": 15, "poll_seconds": 2},
  "query_planner": {"max_directions": 8, "max_expansion_rounds": 3, "low_yield_rounds": 2},
  "rednote": {"max_concurrency": 4, "timeout_seconds": 30, "max_retries": 3, "max_pages_per_direction": 5},
  "model": {"max_concurrency": 8, "timeout_seconds": 120, "max_retries": 2},
  "budget": {"soft_provider_calls": 480, "hard_provider_calls": 600, "soft_model_calls": 220, "hard_model_calls": 260, "hard_input_tokens": 3000000, "hard_output_tokens": 1500000},
  "retention": {"candidate_days": 7, "raw_response_days": 1, "temporary_file_days": 1, "ephemeral_byte_budget": 2147483648},
  "quality": {"minimum_score": 0.55, "richness_weight": 0.15, "expression_weight": 0.45, "identity_weight": 0.20, "attribution_weight": 0.20},
  "retrieval": {"fts_tokenizer": "trigram", "candidate_limit": 600, "ambiguous_llm_limit": 100},
  "presentation": {"representative_response_count": 8, "response_page_size": 25}
}
```

`production` 只接受 `calibration_status="calibrated"`；`fixture` 和显式成本确认后的 `integration` 可使用 candidate 配置。

- [ ] **Step 4: 实现严格解析并跑 GREEN**

`PipelineConfig.load()` 必须拒绝未知顶层键、非正数预算、`target_size != 200`、重复状态以及出现 `paused`。Run:

```powershell
python test_research_config.py
```

Expected: 所有配置测试 PASS。

---

### Task 2: 为 app.db 增加安全连接配置和迁移注册表

**Files:**
- Create: `collector/research/schema.py`
- Modify: `collector/api/db.py`
- Create: `collector/test_research_schema.py`

**Database migration:** migration 001；创建迁移注册表以及研究草稿、运行、步骤、租约、幂等键和用量账本表，并以外键和唯一约束固化关系。

**Interfaces:**
- Produces: `apply_research_migrations(con: sqlite3.Connection) -> None`
- Changes: `api.db.connect()` returns a Row connection with `busy_timeout=5000` and `foreign_keys=ON`
- Changes: `api.db.init_db()` enables WAL then applies auth schema and research migrations

- [ ] **Step 1: 写迁移 RED 测试**

使用临时 `APP_DB`，连续运行两次 `db.init_db()`，断言：

```python
check("wal", con.execute("PRAGMA journal_mode").fetchone()[0], "wal")
check("foreign keys", con.execute("PRAGMA foreign_keys").fetchone()[0], 1)
check("busy timeout", con.execute("PRAGMA busy_timeout").fetchone()[0], 5000)
check("migration versions", migration_versions(con), [1])
check("idempotent schema", table_names(con), EXPECTED_TABLES)
```

- [ ] **Step 2: 运行 RED 测试**

Run:

```powershell
python test_research_schema.py
```

Expected: FAIL，缺少 `schema_migrations` 和研究表。

- [ ] **Step 3: 实现 migration 001**

在一个短事务中创建：

```sql
CREATE TABLE schema_migrations(
  version INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  applied_at TEXT NOT NULL
);
CREATE TABLE study_drafts(
  id TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('planning','source_confirmation_required','plan_ready','confirmed','declined')),
  query TEXT NOT NULL,
  plan_json TEXT,
  source_confirmation_json TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  FOREIGN KEY(user_id) REFERENCES app_users(id)
);
CREATE TABLE study_runs(
  id TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL,
  draft_id TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('queued','collecting','screening','building_panel','answering','synthesizing','report_ready','cancel_requested','cancelled','failed')),
  current_step TEXT,
  plan_json TEXT NOT NULL,
  config_version TEXT NOT NULL,
  execution_mode TEXT NOT NULL CHECK(execution_mode IN ('fixture','integration','production')),
  lease_owner TEXT,
  lease_expires_at TEXT,
  heartbeat_at TEXT,
  cancel_requested_at TEXT,
  report_id INTEGER,
  error_code TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  completed_at TEXT,
  UNIQUE(user_id,idempotency_key),
  FOREIGN KEY(user_id) REFERENCES app_users(id),
  FOREIGN KEY(draft_id) REFERENCES study_drafts(id)
);
CREATE TABLE study_steps(
  id TEXT PRIMARY KEY,
  study_run_id TEXT NOT NULL,
  step_name TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('pending','running','completed','retry_wait','failed','cancelled')),
  idempotency_key TEXT NOT NULL UNIQUE,
  checkpoint_json TEXT,
  attempt_count INTEGER NOT NULL DEFAULT 0,
  available_at TEXT,
  error_code TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(study_run_id,step_name),
  FOREIGN KEY(study_run_id) REFERENCES study_runs(id)
);
CREATE TABLE provider_calls(
  id TEXT PRIMARY KEY,
  study_run_id TEXT NOT NULL,
  idempotency_key TEXT NOT NULL UNIQUE,
  stage TEXT NOT NULL,
  provider TEXT NOT NULL,
  operation TEXT NOT NULL,
  request_hash TEXT NOT NULL,
  status TEXT NOT NULL,
  attempt_count INTEGER NOT NULL DEFAULT 0,
  response_ref_type TEXT,
  response_ref_id TEXT,
  started_at TEXT,
  completed_at TEXT,
  error_code TEXT,
  FOREIGN KEY(study_run_id) REFERENCES study_runs(id)
);
CREATE TABLE usage_ledger(
  id TEXT PRIMARY KEY,
  study_run_id TEXT NOT NULL,
  provider_call_id TEXT NOT NULL,
  attempt_no INTEGER NOT NULL,
  stage TEXT NOT NULL,
  provider TEXT NOT NULL,
  operation TEXT NOT NULL,
  final_status TEXT NOT NULL,
  request_units INTEGER NOT NULL DEFAULT 0,
  input_tokens INTEGER NOT NULL DEFAULT 0,
  output_tokens INTEGER NOT NULL DEFAULT 0,
  estimated_cost_microusd INTEGER NOT NULL DEFAULT 0,
  started_at TEXT NOT NULL,
  completed_at TEXT,
  error_code TEXT,
  UNIQUE(provider_call_id,attempt_no),
  FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
  FOREIGN KEY(provider_call_id) REFERENCES provider_calls(id)
);
```

索引：`study_runs(status,created_at)`、`study_runs(user_id,created_at)`、`study_steps(study_run_id,status)`、`provider_calls(study_run_id,stage)`、`usage_ledger(study_run_id,stage)`。

- [ ] **Step 4: 验证旧表兼容和幂等**

测试先创建旧版 auth/user_reports 表和一条匿名 fixture 记录，再运行迁移，断言旧记录仍可读取、研究表为空、第二次迁移不重复。Run:

```powershell
python test_research_schema.py
python test_auth.py
```

Expected: schema 测试 PASS；最新双语基线 `test_auth.py` 保持全绿。

---

### Task 3: 实现状态机和 Repository 原子操作

**Files:**
- Create: `collector/research/state.py`
- Create: `collector/research/repository.py`
- Create: `collector/test_research_repository.py`

**Database migration:** 无；仅使用 migration 001 已创建的表和索引。

**Interfaces:**
- Produces: `StudyRepository.create_draft(user_id, query, now) -> dict`
- Produces: `StudyRepository.confirm_draft(user_id, draft_id, plan, idempotency_key, execution_mode, now) -> dict`
- Produces: `StudyRepository.claim_next(worker_id, now, lease_seconds) -> dict | None`
- Produces: `StudyRepository.heartbeat(run_id, worker_id, now, lease_seconds) -> bool`
- Produces: `StudyRepository.complete_step(run_id, step_name, checkpoint, next_status, now) -> dict`
- Produces: `StudyRepository.request_cancel(user_id, run_id, now) -> dict`
- Produces: `StudyRepository.record_provider_attempt(...) -> str`

- [ ] **Step 1: 写状态与幂等 RED 测试**

```python
run1 = repo.confirm_draft(uid, draft_id, PLAN, "once-123", "fixture", now)
run2 = repo.confirm_draft(uid, draft_id, PLAN, "once-123", "fixture", now)
check("same run", run2["id"], run1["id"])
check("one row", repo.count_runs(uid), 1)
check("illegal transition", raises(InvalidTransition, lambda: repo.set_status(run1["id"], "report_ready")), True)
```

另测：不同用户可复用同一幂等字符串；非所有者取消返回 `None`；终态不能取消；相同 provider call key 只创建一条逻辑调用。

- [ ] **Step 2: 运行 RED 测试**

Run: `python test_research_repository.py`

Expected: FAIL，因为 Repository 尚不存在。

- [ ] **Step 3: 实现合法状态转换**

```python
ALLOWED = {
    "queued": {"collecting", "cancel_requested", "failed"},
    "collecting": {"screening", "cancel_requested", "failed"},
    "screening": {"building_panel", "cancel_requested", "failed"},
    "building_panel": {"answering", "cancel_requested", "failed"},
    "answering": {"synthesizing", "cancel_requested", "failed"},
    "synthesizing": {"report_ready", "cancel_requested", "failed"},
    "cancel_requested": {"cancelled", "failed"},
    "report_ready": set(), "cancelled": set(), "failed": set(),
}
```

所有 claim/transition/checkpoint 操作使用 `BEGIN IMMEDIATE`，提交后再进行外部工作。租约只允许当前 `lease_owner` 心跳或写步骤结果。

- [ ] **Step 4: 验证并发 claim 和账本唯一性**

用两个 Repository 连接同时 claim：只有一个获得任务；推进时钟超过租约后另一个 Worker 可恢复。对同一 `provider_call_id + attempt_no` 重写必须违反唯一约束而不是重复计费。Run:

```powershell
python test_research_repository.py
```

Expected: 全部 PASS。

---

### Task 4: 建立结构化错误和步骤处理器协议

**Files:**
- Create: `collector/research/errors.py`
- Create: `collector/research/pipeline.py`
- Create: `collector/test_research_pipeline_contract.py`

**Database migration:** 无；结构化错误和步骤结果写入 migration 001 的运行/步骤表。

**Interfaces:**
- Produces: `ProviderError(code: ProviderErrorCode, retryable: bool, public_code: str)`
- Produces: `StepContext(run: dict, plan: dict, config: PipelineConfig, repo: StudyRepository, worker_id: str)`
- Produces: `StepResult(checkpoint: dict, next_status: StudyStatus)`
- Produces: `StepHandler = Callable[[StepContext], StepResult]`

- [ ] **Step 1: 写错误安全 RED 测试**

```python
err = ProviderError.from_exception(HttpStatusError(401, headers={"Authorization": "Bearer secret"}))
check("code", err.code, "authentication_failed")
check("retryable", err.retryable, False)
check("no secret", "secret" in str(err), False)
```

覆盖 408/429/401/402/5xx/坏 JSON/内容不可用/取消/未知异常。

- [ ] **Step 2: 实现错误映射与协议**

`ProviderError.__str__()` 只输出结构化 code 和安全摘要，不保存认证头、API Key、完整请求或响应。`StepResult.next_status` 必须由 Task 3 状态机验证。

- [ ] **Step 3: 运行 GREEN 测试**

Run: `python test_research_pipeline_contract.py`

Expected: 全部 PASS。

---

### Task 5: 实现独立 Worker、租约心跳和检查点恢复

**Files:**
- Create: `collector/research/worker.py`
- Create: `collector/test_research_worker.py`
- Modify: `collector/research/repository.py`
- Modify: `collector/test_research_repository.py`

**Database migration:** 无；补齐 Repository 对 migration 001 既有租约、心跳、检查点、取消、重试和失败列的原子操作，Worker 不直接访问 SQLite。

**Interfaces:**
- Produces: `ResearchWorker(repo, config, handlers, worker_id, clock)`
- Produces: `ResearchWorker.run_once() -> Literal["idle","completed","cancelled","retry_wait","failed"]`
- Produces: `StudyRepository.mark_cancelled(...)`、`mark_step_retry(...)`、`mark_step_failed(...)` 等带当前 claim epoch 校验的短事务操作
- Changes: `StudyRepository.claim_next(...)` 可领取 `cancel_requested` 任务用于崩溃后收口，并跳过 `available_at` 尚未到期的 `retry_wait` 步骤
- CLI: `python -m research.worker --once` 或 `python -m research.worker`

- [ ] **Step 1: 写 Worker RED 测试**

使用 `RecordingHandler` 记录步骤调用：

```python
result = worker.run_once()
check("step completed", result, "completed")
check("checkpoint saved", repo.get_step(run_id, "collect")["checkpoint_json"], '{"cursor":"c1"}')
check("handler once", calls, ["collect"])
```

再模拟进程在 `complete_step()` 后退出：新 Worker 恢复时跳过已完成步骤；模拟 `cancel_requested` 后不得调用下一个 handler；暂时错误写 `retry_wait/available_at`，永久错误写 `failed`。

- [ ] **Step 2: 运行 RED 测试**

Run: `python test_research_worker.py`

Expected: FAIL，Worker 尚不存在。

- [ ] **Step 3: 实现一次领取与循环模式**

```python
def run_once(self):
    run = self.repo.claim_next(self.worker_id, self.clock.now(), self.config.worker.lease_seconds)
    if run is None:
        return "idle"
    if self.repo.is_cancel_requested(run["id"]):
        self.repo.mark_cancelled(run["id"], self.worker_id, self.clock.now())
        return "cancelled"
    step = self.repo.next_incomplete_step(run["id"])
    result = self.handlers[step["step_name"]](self._context(run))
    self.repo.complete_step(run["id"], step["step_name"], result.checkpoint, result.next_status, self.clock.now())
    return "completed"
```

真实实现需在长 handler 执行时以独立 heartbeat timer 续租；timer 只更新租约，不持有外部调用事务。

- [ ] **Step 4: 跑恢复/取消/重试测试**

Run: `python test_research_worker.py`

Expected: 两 Worker 竞争、过期租约恢复、检查点跳过、取消无新步骤和重试等待全部 PASS。

---

### Task 6: 增加持久 Study API 并移除请求线程长任务

**Files:**
- Create: `collector/api/studies.py`
- Modify: `collector/api/models.py`
- Modify: `collector/api/app.py`
- Modify: `collector/api/product.py`
- Modify: `collector/research/repository.py`
- Modify: `collector/test_research_repository.py`
- Modify: `collector/test_auth.py`（仅更新与新 legacy `/api/run`/`/api/job` 契约冲突的旧研究线程断言）
- Modify: `collector/test_report_persistence.py`（仅删除/替换对已移除 `product.JOBS/finish_job` 的过时断言，保留报告持久化契约）
- Modify: `collector/test_research_pipeline_locale.py`（仅更新第一条旧 `/api/run` 立即调用 Gov3 的断言；其余双语 Gov3 helper 回归不变）
- Modify: `collector/test_research_worker.py`（仅让公共 run fixture 在 confirm 前进入 `plan_ready`，Worker 行为断言不变）
- Create: `collector/test_study_api.py`

**Database migration:** 无；补齐 Repository 对 migration 001 既有 draft/run 的所有者查询与历史列表接口，API 不直接访问 SQLite。

**Interfaces:**
- `POST /api/studies/{draft_id}/confirm` body `ConfirmStudyIn`
- `GET /api/studies` returns current user's runs in reverse creation order
- `GET /api/studies/{study_run_id}` returns business status, public stage and terminal error code
- `POST /api/studies/{study_run_id}/cancel` requests cancellation
- `StudyRepository.get_draft_for_user(...)`、`get_run_for_user(...)`、`list_runs_for_user(...)` provide ownership-safe API reads
- Legacy `GET /api/run?q=` creates/returns a plan-required draft; it never starts a Worker thread
- Legacy `GET /api/job?id=` reads the matching persisted StudyRun when `id` is a StudyRun id

`ConfirmStudyIn`:

```python
class ConfirmStudyIn(BaseModel):
    idempotency_key: constr(min_length=16, max_length=128)
    execution_mode: Literal["fixture", "integration", "production"] = "production"
```

- [ ] **Step 1: 写 API RED 测试**

用临时 DB 和直接插入的 `plan_ready` draft：

```python
r = client.post(f"/api/studies/{draft_id}/confirm", json={
    "idempotency_key": "client-submit-0001",
    "execution_mode": "fixture",
})
check("created", r.status_code, 201)
check("queued", r.json()["status"], "queued")
check("no in-process handler", fake_worker.calls, [])
```

覆盖未登录 401、非所有者 404、未 plan_ready 409、candidate 配置下默认 `production` 返回 409 且不建任务、重复提交返回 200 同 id、取消 202、终态取消 409、历史只含当前用户。

- [ ] **Step 2: 运行 RED 测试**

Run: `python test_study_api.py`

Expected: FAIL，因为路由不存在。

- [ ] **Step 3: 实现 API 和 legacy adapter**

`collector/api/studies.py` 只调用 Repository。删除 `product.py` 的 `JOBS`、`threading.Thread` 和对 `gov3_run.run_with_progress()` 的直接调用；既有 `/api/reports` 与报告本地化逻辑保持原样。

用户阶段映射固定为：

```python
PUBLIC_STAGE = {
    "queued": "queued",
    "collecting": "collecting",
    "screening": "screening",
    "building_panel": "building_panel",
    "answering": "answering",
    "synthesizing": "generating_report",
    "report_ready": "report_ready",
    "cancel_requested": "cancelling",
    "cancelled": "cancelled",
    "failed": "failed",
}
```

API 不返回搜索词、候选数、阈值、供应商、模型、调用次数、成本、Prompt、CoT 或内部过滤原因。

- [ ] **Step 4: 运行 API 与 auth 回归**

Run:

```powershell
python test_study_api.py
python test_auth.py
```

Expected: 新 API 测试 PASS；auth/locale/报告持久化基线测试保持 PASS。

---

### Task 7: 建立 M1 fixture 全生命周期验收

**Files:**
- Create: `collector/test_research_m1_e2e.py`
- Modify: `collector/research/worker.py`

**Database migration:** 无；验收在临时 SQLite 上从空库应用 migration 001。

**Interfaces:**
- Produces: fixture handlers for all six业务状态，不访问外部网络
- Verifies: `queued → collecting → screening → building_panel → answering → synthesizing → report_ready`

- [ ] **Step 1: 写失败的全生命周期测试**

```python
while repo.get_run(run_id)["status"] not in TERMINAL:
    worker.run_once()
check("status history", recorded_statuses, EXPECTED_STATUSES)
check("all checkpoints", repo.completed_step_names(run_id), EXPECTED_STEPS)
check("provider calls", repo.count_provider_calls(run_id), 0)
```

第二个 case 在 answering 前取消，断言最终 cancelled 且后续 handler 调用数为 0；第三个 case 在 screening 后替换 Worker，断言从 building_panel 恢复。

- [ ] **Step 2: 跑 RED、实现最小 fixture handler 注册、跑 GREEN**

Run: `python test_research_m1_e2e.py`

Expected: 三条 lifecycle case 全部 PASS。

- [ ] **Step 3: 运行 M1 完整验证**

Run:

```powershell
python test_research_config.py
python test_research_schema.py
python test_research_repository.py
python test_research_pipeline_contract.py
python test_research_worker.py
python test_study_api.py
python test_research_m1_e2e.py
python test_auth.py
```

Expected: 全部 PASS；无网络请求；真实 API 标记 `NOT RUN`。

- [ ] **Step 4: 里程碑 commit 授权门**

仅在用户已经批准按里程碑 commit 时执行：

```powershell
git add -- collector/research/__init__.py collector/research/config.py collector/research/schema.py collector/research/state.py collector/research/repository.py collector/research/errors.py collector/research/pipeline.py collector/research/worker.py collector/config/realtime_pipeline.v1.json collector/api/db.py collector/api/models.py collector/api/app.py collector/api/product.py collector/api/studies.py collector/test_research_config.py collector/test_research_schema.py collector/test_research_repository.py collector/test_research_pipeline_contract.py collector/test_research_worker.py collector/test_study_api.py collector/test_research_m1_e2e.py
git commit -m "feat(research): add persistent study worker foundation"
```

Expected: 只包含 M1 文件；不得 stage 数据库、日志、图片、密钥或其他 Session 文件。
