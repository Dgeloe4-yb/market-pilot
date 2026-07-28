# Realtime Persona Resilient Collection State Machine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让单个 TikHub/DeepSeek 暂时故障只冷却当前工作，不再截断 200 人研究；在真实达到 200 或证据空间可证明耗尽后，才冻结正式 Panel 并进入回答与报告。

**Architecture:** 保留现有 FastAPI、SQLite、`ResearchWorker`、`RealtimeCollector` 和幂等 Provider ledger，在其内部升级为 checkpoint v4 韧性状态机。Provider Client 每个调度 cycle 只发送一次 HTTP；纯 Scheduler 决定执行、扩方向、等待、达标或耗尽；Worker 通过持久化 `retry_wait` 释放执行权，不在线程内长时间 sleep。

**Tech Stack:** Python 3、FastAPI、SQLite、httpx、dataclasses、React、Vite、Node `.mjs` 合约测试。

## Global Constraints

- 权威设计：`docs/superpowers/specs/2026-07-28-realtime-persona-resilient-collection-state-machine-design.md`。
- 冲突时继续以 `D:\market pilot\docs\superpowers\specs\2026-07-22-realtime-crawling-pipeline-design.md` 为上位边界。
- 正式 Panel 目标固定为 `200`；只有 `target_reached` 或 `evidence_exhausted` 属于研究结论。
- 同时最多 `5` 个活跃搜索方向；耗尽方向可以由 DeepSeek 批量补充，但历史关键词不得重复。
- 每个新方向先探测最多 `2` 篇成功打开的图文帖子；两篇完成仍为 `0` 个有效 Persona 才淘汰。
- 只采集图文帖子；不得恢复常规 `fetch_account`；不得新增独立二级评论 API。
- Candidate 出现后立即批量画像并决定是否进入 provisional eligible pool；采集期不得创建正式 Panel。
- `10` Persona/帖、`5` 评论页/帖、`30` 帖/Run、`30` 分钟均为软调度阈值，不得直接结束未达 200 的 Run。
- 单页新增 `0` 个有效 Persona 后永久停止该帖评论深挖；有历史增益的 soft-paused 帖子可在广度不足时恢复。
- 暂时故障退避公式固定为 `min(30s * 2^(failure_round-1), 10m)`。
- `60` 秒内 `3` 个不同工作单元发生 transient failure 时打开 Provider circuit；half-open 只允许 `1` 个探测。
- 合法 `Retry-After` 必须截断在 `600` 秒以内；非法或更大值使用公式。
- HTTP 401/403、402、明确真实配额与显式 hard budget 进入 owner-safe `action_required`，不生成 Panel/Report。
- 旧 Config Version、checkpoint v3、call key v2 Run 只读；不做静默迁移或恢复。
- 新 Run 使用 config schema v3、CollectionCheckpoint v4、Provider collection call key v3。
- 自动化测试只使用 fake、内存或临时 SQLite；禁止调用真实 TikHub/DeepSeek，禁止读取或修改冻结数据库。
- 冻结 Run `b784d44f-262b-4e1e-8653-bb353c5aa484` 只作为只读回归事实，不作为测试 fixture 复制进 Git。
- 不使用 `git add -A`，不覆盖现有 dirty changes，每个里程碑只提交明确列出的本里程碑 hunks。
- 本计划按用户已选定的“当前 Session 内联执行”实施；三个里程碑完成后再开独立审查 Session。

## Existing Dirty-File Gate

以下计划目标文件在计划编写时已有其他工作：

- `collector/research/worker.py`
- `src/research/api.js`

实施每个里程碑前必须保存基线：

```powershell
git status --short --untracked-files=all
git diff -- collector/research/worker.py src/research/api.js
git rev-parse HEAD
```

编辑可以基于当前工作树继续，但暂存必须从 `HEAD` 构造只包含本里程碑新增行的 patch，或使用可核验的逐 hunk 暂存。暂存后必须满足：

```powershell
git diff --cached --name-only
git diff --cached --check
git diff --cached
```

如果 cached diff 包含计划开始前已经存在的 maintenance、runtime config、integration execution-mode 或其他前端状态修改，立即取消该 hunk 的暂存；不得把它们带入本里程碑 commit。

## File Map

### Milestone A: Provider 韧性边界

- Create `collector/research/resilience.py`：退避、工作单元状态、Provider circuit 的纯函数与严格验证。
- Create `collector/test_realtime_resilience.py`：退避、熔断、half-open 与类型化故障单元测试。
- Create `collector/test_research_resilience_schema.py`：migration 008、action-required 字段和 attempt diagnostics 合约。
- Create `collector/config/realtime_pipeline.v3.json`：新 Run 的候选配置。
- Modify `collector/research/errors.py`：三类外部失败和 safe subtype；移除 `unknown` 万能兜底。
- Modify `collector/research/model_client.py`：collecting call key 只做一次 HTTP attempt，意外内部异常原样传播；回答/报告阶段保留现有持久重试合同。
- Modify `collector/research/rednote_client.py`：只保留 HTTP shape/DTO parsing，不拥有 Run 重试权。
- Modify `collector/research/schema.py`：migration 008。
- Modify `collector/research/config.py`：schema v3 与 resilience section。
- Modify `collector/research/repository.py`：attempt 安全诊断、action-required 原子暂停/恢复。
- Modify `collector/research/pipeline.py`：`StepRetry`、`StepActionRequired` 控制结果。
- Modify `collector/research/collector_service.py`：checkpoint v4 的 work-unit/circuit 核心和 typed failure 转换。
- Modify `collector/research/handlers.py`：Collector 结果到 Step 控制结果的桥接。
- Modify `collector/research/worker.py`：使用明确 Step 控制结果；内部异常不再转成 Provider `unknown`。
- Modify tests: `collector/test_provider_clients.py`, `collector/test_research_config.py`, `collector/test_research_repository.py`, `collector/test_research_worker.py`, `collector/test_realtime_collector_v2.py`, `collector/test_research_m2_e2e.py`。

### Milestone B: 自适应采集

- Modify `collector/research/scheduler.py`：五种纯动作、精确 ROI、soft-pause 恢复、evidence-exhausted 判定。
- Modify `collector/research/query_planner.py`：批量方向扩展与 `no_new_direction`。
- Modify `collector/research/collector_service.py`：动态方向、两帖探测、按页画像、软阈值与 terminal authority。
- Modify `collector/research/handlers.py`：初始化/恢复动态方向历史，只有业务终态才进入 screening。
- Modify tests: `collector/test_realtime_scheduler.py`, `collector/test_query_planner.py`, `collector/test_research_preflight.py`, `collector/test_realtime_collector_v2.py`, `collector/test_research_m2_e2e.py`。

### Milestone C: 正式结果和公开事实

- Modify `collector/research/progress.py`：provisional 与 formal Panel 分离、retry/action-required 安全投影。
- Modify `collector/research/reporting.py`：受限报告明确 `N/200`、`sample_target_met=false` 和 evidence-exhausted。
- Modify `collector/research/repository.py`：owner-safe resume 查询与进度 revision。
- Modify `collector/api/studies.py`：`POST /api/studies/{id}/resume` 和安全 Study/Progress 投影。
- Modify `src/research/api.js`：resume 调用。
- Modify `src/research/progressState.js`：新公开字段与状态合约。
- Modify `src/research/studyProgress.js`：retry/action-required 可取消、可恢复语义。
- Modify `src/research/StudyProgress.jsx`：等待/需处理 UI 和 resume 按钮。
- Modify `src/research/ProgressArtifacts.jsx`：采集期显示“暂定有效 Persona”，正式冻结后才显示 Panel。
- Modify `src/i18n/copy.js`：中英文安全文案。
- Modify tests: `collector/test_research_progress.py`, `collector/test_research_progress_api.py`, `collector/test_study_api.py`, `collector/test_panel_builder.py`, `collector/test_report_composer.py`, `src/research/progressState.test.mjs`, `src/research/studyProgress.test.mjs`, `src/research/progressArtifactsState.test.mjs`。

## Test Helper Contract

计划中的测试必须沿用各文件现有风格：现有 `unittest` 文件继续写测试方法；
`collector/test_research_worker.py` 继续使用它现有的 `run_tests()/check()` 脚本风格。
新增 helper 只服务测试：

- `collector/test_provider_clients.py`
  - 复用现有 `SequenceHandler`, `ProviderClientTests.rednote`, `create_claimed_run`, `rows`；
  - 新增模块级 UTC 常量 `NOW`；
  - 新增 `provider_call_id(path, call_key) -> str`，只查 `provider_calls`。
  - 不新增 `self.client` 或第二套 client factory。
- `collector/test_realtime_resilience.py`
  - 定义 UTC 常量 `T0`, `T0_PLUS_5`, `T0_PLUS_10`, `T0_PLUS_20`；
  - `CONFIG` 使用 `SimpleNamespace` 且只含五个 resilience 整数。
- `collector/test_realtime_scheduler.py`
  - 扩展现有 `config`, `direction`, `checkpoint_payload`；
  - 新增 `ready`, `cooling`, `state_with`, `fully_exhausted_state`,
    `persona_ids`，全部返回符合 checkpoint v4 的普通 dict。
- `collector/test_query_planner.py`
  - 扩展现有 `RecordingModelClient`，记录最后一个 `ModelRequest`；
  - 新增 `expansion_payload`, `two_directions`, `yield_summary`，返回严格 JSON fixture。
- `collector/test_realtime_collector_v2.py`
  - 扩展现有 `FakeREDnote`, `FakeRepository`, `FakeProfiler`, `Clock`, `build`；
  - 新增 `valid_v4_checkpoint()`，返回包含所有 v4 必需字段的普通 dict；
  - 新增 `build_b784_topology()`，用 operation/direction 队列分别返回 d01..d05 结果；
    返回 `(collector, context)`；
  - 新增 `build_planner_outcome_case(kind)`，返回 `(collector, context)`，kind
    只允许 `transient`, `invalid`, `no_new`；
  - 新增 `state_at_all_soft_thresholds_with_future_evidence()` 返回严格 v4 state。
- `collector/test_research_worker.py`
  - 复用 `FrozenClock`, `ObservingRepository`, `create_run`, `fetch_one`；
  - 新增 `handler_raising(exception)`，只在调用时 raise 传入 exception；
  - 新增 `build_worker_case(exception)`，返回
    `(worker, repo, run_id, db_path)`，调用方负责把 `db_path` 加入现有清理列表。
- `collector/test_research_progress.py`
  - 复用 `_build_case_connection()`；
  - 新增
    `seed_collecting_progress_case(con, *, accepted, provisional)` 与
    `seed_frozen_panel_case(con, *, accepted, provisional, panel_actual, stop_reason)`，
    只向临时 connection 写规范行。
- `collector/test_report_composer.py`
  - 复用现有 report fixture；
  - 新增测试类方法
    `_compose_factual_result(panel_actual, stop_reason) -> tuple[dict, str]`，
    直接调用 `ReportComposer._factual_limitations()` 与 `_factual_boundary()`。
- `collector/test_research_progress_api.py`
  - 复用 `_user_client()` 与 `_run()`；
  - 新增测试类方法
    `_set_retry_wait(run_id, available_at)`、
    `_set_action_required(run_id, code)` 和
    `_progress(client, run_id)`；前两个只写 migration 008 的 Run 字段和
    collecting step，后者调用真实 progress endpoint。
- `collector/test_study_api.py`
  - 复用 `_user_client`, `_confirm`, `_set_run_state`；
  - 新增 `_set_action_required(run_id, code)`，只写 migration 008 的两个 Run 字段和 collecting step；
  - 新增 `_confirmed_run(user_id, client)`，通过现有 draft/confirm 路径返回 run。

生产代码不得导入这些 helper。计划中出现的大写 `RUN`, `OWNER`, `NOW`, `T1`,
`PLAN`, `CONFIG` 均由对应测试文件的现有 fixture 或上面列出的 helper 提供。

---

### Task 1: Milestone A — Provider 韧性边界

**Files:**

- Create: `collector/research/resilience.py`
- Create: `collector/test_realtime_resilience.py`
- Create: `collector/test_research_resilience_schema.py`
- Create: `collector/config/realtime_pipeline.v3.json`
- Modify: `collector/research/errors.py`
- Modify: `collector/research/model_client.py`
- Modify: `collector/research/rednote_client.py`
- Modify: `collector/research/schema.py`
- Modify: `collector/research/config.py`
- Modify: `collector/research/repository.py`
- Modify: `collector/research/pipeline.py`
- Modify: `collector/research/collector_service.py`
- Modify: `collector/research/handlers.py`
- Modify: `collector/research/worker.py`
- Test: `collector/test_provider_clients.py`
- Test: `collector/test_research_config.py`
- Test: `collector/test_research_repository.py`
- Test: `collector/test_research_worker.py`
- Test: `collector/test_realtime_collector_v2.py`
- Test: `collector/test_research_m2_e2e.py`

**Interfaces:**

- Produces `ProviderError.scope: Literal["content_failure","transient_failure","global_external_failure"]`.
- Produces `ProviderError.safe_subtype`, `http_status_code`, `retry_after_seconds`，均为安全 allowlist 值。
- Produces `next_retry_at(now, failure_round, retry_after_seconds, config) -> str`。
- Produces `record_transient_failure(circuit, work_unit_hash, failed_at, config) -> dict`。
- Produces `authorize_circuit_probe(circuit, work_unit_hash, now) -> dict`。
- Produces checkpoint v4 `work_unit_state`, `provider_circuit_state`, `direction_history`, `expansion_round`, `planner_exhausted`。
- Produces `StepRetry(public_code, checkpoint, available_at)`。
- Produces `StepActionRequired(public_code, checkpoint)`。
- Produces repository methods
  `mark_step_action_required(run_id, step_name, checkpoint, error_code, now) -> dict`
  and `resume_action_required(user_id, run_id, now) -> dict | None`。
- Later tasks consume these exact fields and methods;不得为 Milestone B 再建立第二套 retry/circuit 状态。

- [ ] **Step 1: 写类型化 Provider failure 的失败测试**

在 `collector/test_provider_clients.py` 添加以下行为测试：

```python
def test_http_failures_have_explicit_scope_and_safe_subtype(self):
    cases = (
        (400, "content_failure", "http_4xx_content"),
        (422, "content_failure", "http_4xx_content"),
        (429, "transient_failure", "rate_limited"),
        (503, "transient_failure", "http_5xx"),
        (401, "global_external_failure", "authentication_failed"),
        (402, "global_external_failure", "payment_or_quota_exhausted"),
    )
    for status, scope, subtype in cases:
        response = httpx.Response(
            status,
            headers={"Retry-After": "45"},
            request=httpx.Request("GET", "https://provider.invalid"),
        )
        error = _response_error(response, now=NOW)
        self.assertEqual(error.scope, scope)
        self.assertEqual(error.safe_subtype, subtype)
        self.assertNotIn("body", str(error))

def test_unexpected_internal_exception_is_not_wrapped_as_provider_unknown(self):
    client, _handler = self.rednote(
        [RuntimeError("internal invariant")],
        config=PipelineConfig.load("config/realtime_pipeline.v3.json"),
    )
    with self.assertRaisesRegex(RuntimeError, "internal invariant"):
        client.search_posts("猫咪零食", None, "call:v3")
```

在 `collector/test_provider_clients.py` 把旧的“一个 client call 内执行 initial+retries”断言改成：

```python
def test_one_call_key_executes_at_most_one_http_attempt(self):
    client, transport = self.rednote(
        [httpx.Response(503, json={"safe": "fixture"})],
        config=PipelineConfig.load("config/realtime_pipeline.v3.json"),
    )
    call_key = "collect:r:search:d01:0:cycle:0:v3"
    with self.assertRaises(ProviderError) as caught:
        client.search_posts("猫咪零食", None, call_key)
    self.assertEqual(caught.exception.scope, "transient_failure")
    self.assertEqual(transport.request_count, 1)
    con = sqlite3.connect(self.db_path)
    try:
        provider_call_id = con.execute(
            "SELECT id FROM provider_calls WHERE idempotency_key=?",
            (call_key,),
        ).fetchone()[0]
    finally:
        con.close()
    self.assertEqual(self.repo.count_usage_attempts(provider_call_id), 1)
```

- [ ] **Step 2: 运行 Provider tests，确认 RED**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python test_provider_clients.py
```

Expected: FAIL；现有 `ProviderError` 没有 `scope/safe_subtype`，并且 `_ProviderClientBase._execute()` 仍在一个调用内循环 `max_retries + 1` 次。

- [ ] **Step 3: 最小实现 Provider failure contract**

在 `collector/research/errors.py` 将错误合同收敛为：

```python
ProviderFailureScope = Literal[
    "content_failure",
    "transient_failure",
    "global_external_failure",
]

@dataclass(frozen=True)
class ProviderError(Exception):
    code: ProviderErrorCode
    retryable: bool
    public_code: str
    scope: ProviderFailureScope | None = None
    safe_subtype: str | None = None
    http_status_code: int | None = None
    retry_after_seconds: int | None = None
    def __post_init__(self) -> None:
        scope, subtype = classify_provider_code(self.code)
        object.__setattr__(self, "scope", scope)
        object.__setattr__(self, "safe_subtype", self.safe_subtype or subtype)
        validate_safe_diagnostics(self)
```

删除 `ProviderErrorCode` 中的 `"unknown"`。`from_exception()` 只允许以下映射：

```python
asyncio.CancelledError -> cancelled
httpx.TimeoutException / TimeoutError -> timeout
httpx.ConnectError -> connect_failure
httpx.ReadError -> transport_read
httpx.WriteError -> transport_write
httpx.RemoteProtocolError -> remote_protocol
other httpx.TransportError -> transport_other
ContentUnavailableError -> content_unavailable
json.JSONDecodeError -> invalid_response
```

`ProviderErrorCode` 新增 `hard_budget_exhausted`，scope 固定为
`global_external_failure`；`ProviderBudgetExceeded` 只在
`RealtimeCollector._guard_external()` 边界转换为这个 code，不能被
`ProviderError.from_exception()` 广泛吞并。

不在 allowlist 内的异常必须 `raise error`，不得构造 ProviderError。

在 `collector/research/model_client.py`：

- `_response_error()` 将 400/404/410/422 和其他非鉴权 4xx 映射到 content；
- 408/429/5xx 映射到 transient；
- 401/403/402 映射到 global；
- 从 429 只解析纯整数或 HTTP-date `Retry-After`，并在 600 秒截断；
- `_execute()` 在 `stage=="collecting"` 时只 reserve/execute/finalize 一个 attempt；
- 非 collecting stage 继续使用现有 durable attempt loop，避免本里程碑改变回答/报告容错；
- 成功 replay 仍优先于预算门禁；
- `except Exception` 只捕获 `ProviderError` 和已知 `httpx`/JSON 外部异常，内部异常原样传播。

在 `collector/research/repository.py` 将 schema v3 的最大 attempt 数固定为 1：

```python
max_attempts = (
    1
    if budget_config.schema_version >= 3 and stage == "collecting"
    else configured_max_retries + 1
)
```

- [ ] **Step 4: 运行 Provider tests，确认 GREEN**

Run:

```powershell
python test_provider_clients.py
```

Expected: PASS；每个 v3 call key 只有一次 attempt，旧 v1/v2 fixture 的只读/兼容验证仍通过。

- [ ] **Step 5: 写 resilience 纯函数失败测试**

创建 `collector/test_realtime_resilience.py`：

```python
def test_backoff_is_exponential_and_capped():
    assert delay_seconds(1, None, CONFIG) == 30
    assert delay_seconds(2, None, CONFIG) == 60
    assert delay_seconds(6, None, CONFIG) == 600
    assert delay_seconds(9, 900, CONFIG) == 600
    assert delay_seconds(2, 45, CONFIG) == 45

def test_circuit_opens_only_after_three_distinct_units_in_sixty_seconds():
    circuit = closed_circuit()
    circuit = record_transient_failure(circuit, "u1", T0, CONFIG)
    circuit = record_transient_failure(circuit, "u1", T0_PLUS_5, CONFIG)
    circuit = record_transient_failure(circuit, "u2", T0_PLUS_10, CONFIG)
    assert circuit["state"] == "closed"
    circuit = record_transient_failure(circuit, "u3", T0_PLUS_20, CONFIG)
    assert circuit["state"] == "open"

def test_half_open_authorizes_exactly_one_probe_and_success_closes():
    circuit = open_circuit(next_probe_at=T0)
    first = authorize_circuit_probe(circuit, "u4", T0)
    assert first["authorized"] is True
    second = authorize_circuit_probe(first["circuit"], "u5", T0)
    assert second["authorized"] is False
    assert close_circuit(first["circuit"]) == closed_circuit()
```

同时覆盖：

- 60 秒窗口外的失败被剔除；
- content failure 不进入 circuit；
- half-open failure 重新 open 并增加 open round；
- 所有状态字段严格拒绝额外 key、负数、naive time 和非 allowlist subtype。

- [ ] **Step 6: 运行 resilience tests，确认 RED**

Run:

```powershell
python test_realtime_resilience.py
```

Expected: FAIL with import error for `research.resilience`。

- [ ] **Step 7: 实现纯 resilience 模块**

创建 `collector/research/resilience.py`，导出：

```python
WorkStatus = Literal["ready", "cooling_down", "completed", "exhausted"]
CircuitStatus = Literal["closed", "open", "half_open"]

def delay_seconds(
    failure_round: int,
    retry_after_seconds: int | None,
    config,
) -> int:
    if type(failure_round) is not int or failure_round < 1:
        raise ValueError("failure_round must be a positive integer")
    computed = min(
        int(config.initial_backoff_seconds) * (2 ** (failure_round - 1)),
        int(config.max_backoff_seconds),
    )
    if retry_after_seconds is None:
        return computed
    if type(retry_after_seconds) is not int or retry_after_seconds < 0:
        raise ValueError("retry_after_seconds must be a non-negative integer")
    return min(retry_after_seconds, int(config.max_retry_after_seconds))

def next_retry_at(
    now: datetime | str,
    failure_round: int,
    retry_after_seconds: int | None,
    config,
) -> str:
    parsed = canonical_utc_datetime(now)
    return canonical_utc_time(
        parsed + timedelta(
            seconds=delay_seconds(failure_round, retry_after_seconds, config)
        )
    )

def closed_circuit() -> dict[str, Any]:
    return {
        "state": "closed",
        "open_round": 0,
        "next_probe_at": None,
        "probe_work_unit_hash": None,
        "transient_events": [],
    }

def validate_circuit(value: Mapping[str, Any]) -> dict[str, Any]:
    return canonicalize_and_validate_circuit(value)

def record_transient_failure(
    circuit: Mapping[str, Any],
    work_unit_hash: str,
    failed_at: datetime | str,
    config,
) -> dict[str, Any]:
    value = validate_circuit(circuit)
    events = events_inside_window(
        value["transient_events"],
        canonical_utc_time(failed_at),
        int(config.circuit_window_seconds),
    )
    events = stable_event_union(events, work_unit_hash, failed_at)
    if len({event["work_unit_hash"] for event in events}) >= int(
        config.circuit_failure_threshold
    ):
        return open_circuit(value, events, failed_at, config)
    return {**value, "transient_events": events}

def authorize_circuit_probe(
    circuit: Mapping[str, Any],
    work_unit_hash: str,
    now: datetime | str,
) -> dict[str, Any]:
    value = validate_circuit(circuit)
    return authorize_one_half_open_probe(value, work_unit_hash, now)

def close_circuit(circuit: Mapping[str, Any]) -> dict[str, Any]:
    validate_circuit(circuit)
    return closed_circuit()
```

同文件实现上面调用的私有 helper：
`canonical_utc_datetime`, `canonical_utc_time`,
`canonicalize_and_validate_circuit`, `events_inside_window`,
`stable_event_union`, `open_circuit`, `authorize_one_half_open_probe`。
每个 helper 都返回新 dict/list，不修改输入。状态只保存 safe subtype、时间、哈希和计数，
不保存 provider payload、URL、header、exception message 或 keyword。

- [ ] **Step 8: 运行 resilience tests，确认 GREEN**

Run:

```powershell
python test_realtime_resilience.py
```

Expected: PASS。

- [ ] **Step 9: 写 config v3 和 migration 008 失败测试**

在 `collector/test_research_config.py` 增加：

```python
def test_v3_has_single_attempt_provider_clients_and_resilience_constants():
    config = PipelineConfig.load("config/realtime_pipeline.v3.json")
    assert config.schema_version == 3
    assert not hasattr(config.rednote, "max_retries")
    assert config.model.max_retries == 2
    assert config.resilience.initial_backoff_seconds == 30
    assert config.resilience.max_backoff_seconds == 600
    assert config.resilience.circuit_failure_threshold == 3
    assert config.resilience.circuit_window_seconds == 60
    assert config.resilience.max_retry_after_seconds == 600
```

创建 `collector/test_research_resilience_schema.py`：

```python
def test_migration_008_adds_only_safe_resilience_columns():
    con = sqlite3.connect(":memory:")
    apply_research_migrations(con)
    versions = [
        row[0]
        for row in con.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        )
    ]
    assert versions[-1] == 8
    run_columns = {
        row[1] for row in con.execute("PRAGMA table_info(study_runs)")
    }
    assert {"action_required_code", "action_required_at"} <= run_columns
    usage_columns = {
        row[1] for row in con.execute("PRAGMA table_info(usage_ledger)")
    }
    assert {
        "failure_scope",
        "safe_failure_subtype",
        "http_status_code",
        "retry_cycle",
        "work_unit_hash",
    } <= usage_columns
```

- [ ] **Step 10: 运行 config/schema tests，确认 RED**

Run:

```powershell
python test_research_config.py
python test_research_resilience_schema.py
```

Expected: FAIL；schema v3、v3 JSON 和 migration 008 尚不存在。

- [ ] **Step 11: 实现 config schema v3 与 migration 008**

在 `collector/research/config.py`：

- 新增 `_V3_SECTION_SCHEMAS`；
- v3 `rednote` 只含 `max_concurrency`, `timeout_seconds`；
- v3 `model` 保留 `max_retries`，仅供 answering/synthesizing 等非 collecting 阶段使用；
- 新增 `resilience` section 五个严格正整数；
- `_DEFAULT_PATH` 指向 `realtime_pipeline.v3.json`；
- v1/v2 继续可读取，但 handler 拒绝恢复旧 Run。

创建 `collector/config/realtime_pipeline.v3.json`，完整内容为：

```json
{
  "schema_version": 3,
  "config_version": "realtime-pipeline-v3-resilient-candidate-1",
  "calibration_status": "candidate",
  "allowed_statuses": ["queued", "collecting", "screening", "building_panel", "answering", "synthesizing", "report_ready", "cancel_requested", "cancelled", "failed"],
  "panel": {"target_size": 200},
  "worker": {"lease_seconds": 60, "heartbeat_seconds": 15, "poll_seconds": 2},
  "query_planner": {"max_directions": 5, "max_persona_dimensions": 8, "max_tokens": 1800},
  "candidate_profile": {"max_candidates_per_batch": 8, "max_input_tokens": 12000, "max_output_tokens": 2400},
  "scheduler": {"initial_posts_per_direction": 2, "post_probe_target": 10, "max_initial_comment_pages_per_post": 3, "max_comment_pages_per_post": 5, "max_posts_per_run": 30},
  "collection": {"time_limit_seconds": 1800, "valid_persona_limit": 200},
  "rednote": {"max_concurrency": 4, "timeout_seconds": 30},
  "model": {"max_concurrency": 8, "timeout_seconds": 120, "max_retries": 2, "response_max_tokens": 700, "response_temperature": 0.2, "report_max_tokens": 4000, "report_temperature": 0.2},
  "resilience": {
    "initial_backoff_seconds": 30,
    "max_backoff_seconds": 600,
    "circuit_failure_threshold": 3,
    "circuit_window_seconds": 60,
    "max_retry_after_seconds": 600
  },
  "budget": {"soft_provider_calls": 480, "hard_provider_calls": 600, "soft_model_calls": 220, "hard_model_calls": 260, "hard_input_tokens": 3000000, "hard_output_tokens": 1500000},
  "retention": {"candidate_days": 7, "raw_response_days": 1, "temporary_file_days": 1, "ephemeral_byte_budget": 2147483648},
  "quality": {"minimum_score": 0.55, "richness_weight": 0.15, "expression_weight": 0.45, "identity_weight": 0.20, "attribution_weight": 0.20},
  "retrieval": {"fts_tokenizer": "trigram", "candidate_limit": 600, "ambiguous_llm_limit": 100},
  "presentation": {"representative_response_count": 8, "response_page_size": 25}
}
```

本地真实人工验收继续使用 ignored 的 v3 manual-unbounded 派生配置；不得把无上限配置提交为产品默认值。

在 `collector/research/schema.py` 增加 migration 008：

```sql
ALTER TABLE study_runs ADD COLUMN action_required_code TEXT;
ALTER TABLE study_runs ADD COLUMN action_required_at TEXT;
ALTER TABLE usage_ledger ADD COLUMN failure_scope TEXT;
ALTER TABLE usage_ledger ADD COLUMN safe_failure_subtype TEXT;
ALTER TABLE usage_ledger ADD COLUMN http_status_code INTEGER;
ALTER TABLE usage_ledger ADD COLUMN retry_cycle INTEGER;
ALTER TABLE usage_ledger ADD COLUMN work_unit_hash TEXT;
```

Repository 写入前做严格 allowlist 校验；旧行允许 NULL。不得存储 exception message、body、headers 或 URL query。

- [ ] **Step 12: 运行 config/schema tests，确认 GREEN**

Run:

```powershell
python test_research_config.py
python test_research_resilience_schema.py
```

Expected: PASS。

- [ ] **Step 13: 写 checkpoint v4、StepRetry、action-required 失败测试**

在 `collector/test_realtime_collector_v2.py` 添加：

```python
def test_checkpoint_v4_round_trips_work_units_circuit_and_direction_history(self):
    checkpoint = CollectionCheckpoint.from_dict(valid_v4_checkpoint())
    self.assertEqual(checkpoint.to_dict(), valid_v4_checkpoint())
    self.assertEqual(checkpoint.schema_version, 4)

def test_transient_failure_cools_only_current_work_and_keeps_other_ready_work(self):
    collector, context = build_b784_topology()
    result = collector.collect(context)
    self.assertEqual(result.disposition, "retry_later")
    self.assertEqual(
        result.checkpoint.work_unit_state["search:d04:0"]["status"],
        "cooling_down",
    )
    self.assertGreater(
        result.checkpoint.direction_state["d05"]["search_pages"],
        0,
    )
```

在 `collector/test_research_worker.py` 的现有 `run_tests()` 添加：

```python
retry_worker, retry_repo, retry_run, retry_path = build_worker_case(
    StepRetry("source_temporarily_unavailable", CHECKPOINT, T1)
)
db_paths.append(retry_path)
check("step retry result", retry_worker.run_once(), "retry_wait")
check(
    "step retry available_at",
    retry_repo.get_step(retry_run, "collecting")["available_at"],
    T1,
)
check(
    "step retry keeps run collecting",
    retry_repo.get_run_for_user(1, retry_run)["status"],
    "collecting",
)

action_worker, action_repo, action_run, action_path = build_worker_case(
    StepActionRequired("provider_authorization_required", CHECKPOINT)
)
db_paths.append(action_path)
check("action-required result", action_worker.run_once(), "action_required")
action_state = action_repo.get_run_for_user(1, action_run)
check("action-required keeps run collecting", action_state["status"], "collecting")
check(
    "action-required safe code",
    action_state["action_required_code"],
    "provider_authorization_required",
)
```

再加一条：

```python
internal_worker, internal_repo, internal_run, internal_path = build_worker_case(
    RuntimeError("broken invariant")
)
db_paths.append(internal_path)
check("internal exception result", internal_worker.run_once(), "failed")
check(
    "internal exception code",
    internal_repo.get_run_for_user(1, internal_run)["error_code"],
    "internal_failure",
)
```

- [ ] **Step 14: 运行 checkpoint/worker tests，确认 RED**

Run:

```powershell
python test_realtime_collector_v2.py
python test_research_worker.py
```

Expected: FAIL；checkpoint 仍为 v3，Worker 尚无明确 retry/action-required contract。

- [ ] **Step 15: 实现 checkpoint v4 与 Worker 控制结果**

在 `collector/research/collector_service.py` 将 checkpoint 严格字段升级为：

```python
@dataclass(frozen=True)
class CollectionCheckpoint:
    schema_version: int
    direction_state: dict[str, dict[str, Any]]
    direction_history: tuple[dict[str, Any], ...]
    post_state: dict[str, dict[str, Any]]
    work_unit_state: dict[str, dict[str, Any]]
    provider_circuit_state: dict[str, dict[str, Any]]
    candidate_profile_state: dict[str, dict[str, Any]]
    provisional_persona_ids: tuple[str, ...]
    observed_account_ids: tuple[str, ...]
    processed_post_count: int
    comment_page_count: int
    provider_calls_made: int
    model_calls_made: int
    recoverable_content_failure_count: int
    safe_source_observation_count: int
    expansion_round: int
    planner_exhausted: bool
    stop_reason: Literal["target_reached", "evidence_exhausted"] | None
    started_at: str
```

`work_unit_state` 必须包含 `kind`, `status`, `retry_cycle`, `transient_failure_count`, `next_retry_at`, `last_safe_failure_class`。TikHub 工作 key 使用：

```text
collect:<run>:<work-unit>:cycle:<retry_cycle>:v3
```

Candidate profile batch 作为当前 source work 的内部子工作单元保存为：

```text
candidate-profile:<source-work-unit-hash>:<batch-hash>
```

这样 DeepSeek transient failure 可只冷却 profile 子工作，不重新付费抓取已经成功持久化的帖子/评论页。

在 `collector/research/pipeline.py` 新增：

```python
class StepRetry(Exception):
    def __init__(self, public_code: str, checkpoint: dict, available_at: str):
        self.public_code = validate_pause_code(public_code, retry=True)
        self.checkpoint = canonical_checkpoint(checkpoint)
        self.available_at = canonical_utc_time(available_at)
        super().__init__(self.public_code)

class StepActionRequired(Exception):
    def __init__(self, public_code: str, checkpoint: dict):
        self.public_code = validate_pause_code(public_code, retry=False)
        self.checkpoint = canonical_checkpoint(checkpoint)
        super().__init__(self.public_code)
```

同文件实现 `validate_pause_code`, `canonical_checkpoint`,
`canonical_utc_time`；retry code 只允许 `source_temporarily_unavailable`，
action code 只允许 `provider_authorization_required`,
`provider_payment_required`, `hard_budget_required`。两者都必须 canonical JSON
round-trip。`StepFailure` 保留给业务终止；意外内部异常由 Worker 使用固定
`internal_failure` code 终止。

在 `collector/research/handlers.py`：

- v3 Run 只接受 checkpoint v4；
- Collector 返回 `retry_later` 时 raise `StepRetry`；
- 返回 `action_required` 时 raise `StepActionRequired`；
- `target_reached/evidence_exhausted` 才返回
  `StepResult(_envelope(plan, result.checkpoint), "screening")`；
- 不再把 durable `technical_failure` 包装成 `collection_technical_failure`。

在 `collector/research/worker.py`：

```python
except StepRetry as pause:
    outcome = repo.mark_step_retry(
        run["id"],
        step["step_name"],
        pause.checkpoint,
        pause.available_at,
        pause.public_code,
        self.clock.now(),
    )
    if outcome["status"] == "cancelled":
        return self._terminal_result("cancelled")
    return "retry_wait"
except StepActionRequired as pause:
    outcome = repo.mark_step_action_required(
        run["id"],
        step["step_name"],
        pause.checkpoint,
        pause.public_code,
        self.clock.now(),
    )
    if outcome["status"] == "cancelled":
        return self._terminal_result("cancelled")
    return "action_required"
except StepFailure as failure:
    outcome = repo.mark_step_failed(
        run["id"],
        step["step_name"],
        failure.checkpoint,
        failure.public_code,
        self.clock.now(),
    )
    return self._terminal_result(
        "cancelled" if outcome["status"] == "cancelled" else "failed"
    )
except ProviderError:
    # Handler boundary漏出的 ProviderError 是内部接线错误。
    repo.mark_step_failed(
        run["id"],
        step["step_name"],
        latest_durable_checkpoint(repo, run, step),
        "internal_failure",
        self.clock.now(),
    )
    return "failed"
except Exception:
    repo.mark_step_failed(
        run["id"],
        step["step_name"],
        latest_durable_checkpoint(repo, run, step),
        "internal_failure",
        self.clock.now(),
    )
    return "failed"
```

同文件新增私有 `latest_durable_checkpoint(repo, run, step) -> dict`，复用当前
`get_step()` 逻辑，不读取 exception message。把 `WorkerResult` 扩展为
`Literal["idle","completed","cancelled","retry_wait","action_required","failed"]`。
不得改动该文件中计划开始前已经存在的 maintenance 行为；只加入新的控制结果分支并移除
broad `ProviderError.from_exception(failure)`。

在 `collector/research/repository.py`：

- `mark_step_action_required()` 原子写入 step `retry_wait`、`available_at=NULL`、Run `action_required_code/action_required_at`，清 lease；
- `claim_next()` 排除 `action_required_code IS NOT NULL`；
- `resume_action_required(user_id, run_id, now)` 校验 owner、当前 collecting/retry_wait、非 terminal，清 action 字段并把 step `available_at=now`；
- cancel 始终可以覆盖 retry/action-required；
- attempt ledger 写入 safe diagnostics。

- [ ] **Step 16: 运行 checkpoint/worker/repository tests，确认 GREEN**

Run:

```powershell
python test_realtime_collector_v2.py
python test_research_worker.py
python test_research_repository.py
python test_research_m2_e2e.py
```

Expected: PASS。

- [ ] **Step 17: Milestone A 聚焦回归**

Run:

```powershell
python test_provider_clients.py
python test_realtime_resilience.py
python test_research_resilience_schema.py
python test_research_config.py
python test_research_repository.py
python test_research_worker.py
python test_realtime_collector_v2.py
python test_research_m2_e2e.py
git diff --check
```

Expected: 全部 PASS；不得调用真实 Provider。

- [ ] **Step 18: 审核并提交 Milestone A**

只暂存 Task 1 列出的新文件与本里程碑 hunks。特别检查 `collector/research/worker.py` 没有带入原有 maintenance diff。

```powershell
git diff --cached --name-only
git diff --cached --check
git diff --cached
git commit -m "fix(research): make provider collection resumable"
```

提交后：

```powershell
git status --short --untracked-files=all
git show --stat --oneline -1
```

---

### Task 2: Milestone B — 自适应方向、评论循环和真实终止权

**Files:**

- Modify: `collector/research/scheduler.py`
- Modify: `collector/research/query_planner.py`
- Modify: `collector/research/collector_service.py`
- Modify: `collector/research/handlers.py`
- Test: `collector/test_realtime_scheduler.py`
- Test: `collector/test_query_planner.py`
- Test: `collector/test_research_preflight.py`
- Test: `collector/test_realtime_collector_v2.py`
- Test: `collector/test_research_m2_e2e.py`

**Interfaces:**

- Consumes checkpoint v4、work-unit cooling 和 circuit contract。
- Produces `SchedulerAction` union:
  `ExecuteWork | ExpandDirections | RetryLater | TargetReached | EvidenceExhausted`。
- Produces `DirectionExpansion(directions, no_new_direction)`。
- Produces `CollectionResult(disposition, checkpoint, available_at, public_code)`。
- Milestone C consumes only formal stop reason and provisional/formal counts；不得读取 Scheduler 私有状态。

- [ ] **Step 1: 写 Scheduler action 的失败测试**

在 `collector/test_realtime_scheduler.py` 添加：

```python
def test_target_200_has_absolute_priority_over_all_other_work():
    state = state_with(provisional_persona_ids=persona_ids(200))
    assert select_next_action(state, CONFIG) == TargetReached()

def test_transient_d04_does_not_block_ready_d05():
    state = state_with(
        work_units={
            "search:d04:0": cooling(T1),
            "search:d05:0": ready(),
        }
    )
    assert select_next_action(state, CONFIG) == ExecuteWork("search:d05:0")

def test_all_cooling_returns_earliest_retry_without_sleeping():
    state = state_with(
        work_units={
            "search:d01:0": cooling(T2),
            "search:d02:0": cooling(T1),
        }
    )
    assert select_next_action(state, CONFIG) == RetryLater(T1)

def test_exhausted_slot_requests_one_batched_expansion():
    state = state_with(active_directions=3, planner_exhausted=False)
    assert select_next_action(state, CONFIG) == ExpandDirections(
        slot_count=2,
        expansion_round=2,
    )

def test_five_active_directions_never_request_a_sixth_slot():
    state = state_with(active_directions=5, planner_exhausted=False)
    assert not isinstance(select_next_action(state, CONFIG), ExpandDirections)

def test_evidence_exhausted_requires_no_ready_no_cooling_no_soft_pause_and_no_new():
    state = fully_exhausted_state(planner_exhausted=True)
    assert select_next_action(state, CONFIG) == EvidenceExhausted()
```

还要覆盖：

- `cooling_down` direction 继续占活跃槽；
- 两篇成功图文、零 Persona 才 `low_yield_exhausted`；
- 单页零增益后不再生成下一评论页 work；
- 10 人/5 页只 soft pause；
- 30 帖和 1800 秒不返回 terminal；
- 广度无 ready 工作时恢复历史有增益 soft-paused 帖；
- ROI 通过交叉乘法排序，transient attempt 不进入方向分母；
- 同 ROI 按帖子少、priority 高、direction id 稳定排序。

- [ ] **Step 2: 运行 Scheduler tests，确认 RED**

Run:

```powershell
python test_realtime_scheduler.py
```

Expected: FAIL；当前 `select_next_work()` 只返回 `WorkUnit | None`，并在 30 帖时硬停止。

- [ ] **Step 3: 实现五种 Scheduler action**

在 `collector/research/scheduler.py` 定义：

```python
@dataclass(frozen=True)
class ExecuteWork:
    work_unit_id: str

@dataclass(frozen=True)
class ExpandDirections:
    slot_count: int
    expansion_round: int

@dataclass(frozen=True)
class RetryLater:
    available_at: str

@dataclass(frozen=True)
class TargetReached:
    stop_reason: Literal["target_reached"] = "target_reached"

@dataclass(frozen=True)
class EvidenceExhausted:
    stop_reason: Literal["evidence_exhausted"] = "evidence_exhausted"

SchedulerAction = (
    ExecuteWork
    | ExpandDirections
    | RetryLater
    | TargetReached
    | EvidenceExhausted
)
```

实现 `select_next_action(state, config, now) -> SchedulerAction`，按以下固定优先顺序：

1. provisional unique count >= 200 → `TargetReached`；
2. circuit/工作单元允许的 ready breadth work；
3. ready productive continuation；
4. 可恢复的 soft-paused historical-gain work；
5. 活跃槽空缺 → `ExpandDirections`；
6. 存在 cooling/circuit future → earliest `RetryLater`；
7. Planner 尚未成功确认 no-new → `ExpandDirections`；
8. 其余严格满足条件 → `EvidenceExhausted`。

删除 `max_posts_per_run` 和 `time_limit_seconds` 的 terminal 分支；它们只改变 work priority/diagnostic。

- [ ] **Step 4: 运行 Scheduler tests，确认 GREEN**

Run:

```powershell
python test_realtime_scheduler.py
```

Expected: PASS。

- [ ] **Step 5: 写 DeepSeek 动态扩方向失败测试**

在 `collector/test_query_planner.py` 添加：

```python
def test_expand_requests_only_open_slots_and_keeps_original_query_out_of_keywords():
    result = planner.expand(
        existing_plan=PLAN,
        output_locale="zh-CN",
        yield_summary=YIELD_SUMMARY,
        expansion_round=2,
        slot_count=2,
    )
    assert len(result.directions) == 2
    assert result.no_new_direction is False
    assert all(PLAN.research_question not in item.keyword for item in result.directions)
    assert captured.operation == "query_plan_expand"
    assert captured.payload["open_slots"] == 2

def test_expand_accepts_explicit_no_new_direction():
    model.returns({"directions": [], "no_new_direction": True})
    result = planner.expand(PLAN, "zh-CN", YIELD_SUMMARY, 3, 2)
    assert result == DirectionExpansion((), True)

def test_expand_rejects_duplicate_historical_keyword_atomically():
    model.returns(two_directions(one_keyword="猫咪零食"))
    with self.assertRaises(ProviderError) as caught:
        planner.expand(PLAN, "zh-CN", YIELD_SUMMARY, 2, 2)
    self.assertEqual(caught.exception.scope, "content_failure")
    self.assertEqual(caught.exception.code, "invalid_response")
```

还要断言 prompt 输入包含：

- 完整原始 Query；
- REDnote 搜索与作者/评论者 Persona 模拟目标；
- 已冻结 Persona dimension schema；
- 历史 keyword；
- 每方向聚合 yield、耗尽原因、provisional count 和距 200 差额；
- 不包含 Provider payload、HTTP 或 exception subtype。

- [ ] **Step 6: 运行 Planner tests，确认 RED**

Run:

```powershell
python test_query_planner.py
```

Expected: FAIL；当前 `expand()` 固定返回空 tuple。

- [ ] **Step 7: 实现批量方向扩展**

在 `collector/research/query_planner.py` 新增：

```python
@dataclass(frozen=True)
class DirectionExpansion:
    directions: tuple[SearchDirection, ...]
    no_new_direction: bool

def expand(
    self,
    existing_plan: QueryPlan,
    output_locale: str,
    yield_summary: dict[str, Any],
    expansion_round: int,
    slot_count: int,
) -> DirectionExpansion:
    request = self._expansion_request(
        existing_plan,
        output_locale,
        yield_summary,
        expansion_round,
        slot_count,
    )
    result = self.model_client.generate_json(request)
    return _project_direction_expansion(
        result.data,
        existing_plan,
        expansion_round,
        slot_count,
    )
```

call key：

```text
query-planner:<run>:expand:<round>:cycle:<retry_cycle>:v3
```

严格 JSON schema 要求 `directions` 和 `no_new_direction` 同时存在；`no_new_direction=true` 时 directions 必须为空，反之必须为 `1..slot_count`。Python 原子验证：

- keyword 是短 Tag 级中文文本；
- 不含完整 Query、换行长句、内部标记；
- normalized keyword 不与全部 direction history 重复；
- 方向能映射原始主题且不新增未证实 hard target；
- direction id 由 Python 依据历史序号生成，模型不得决定持久 ID；
- priority 必须在 1..5；
- 整批任一项不合法时整批 `invalid_response`。

同文件新增 `_EXPANSION_SCHEMA`, `_normalized_keyword`,
`_project_direction_expansion` 和 `QueryPlanner._expansion_request`。这些 helper
必须复用初始 plan 已有的短 keyword、约束投影与中文校验规则，不复制第二套宽松规则。

transient ProviderError 交给 enclosing `direction-expansion:<round>` work unit 冷却；invalid response 属 content failure，但不得伪装成 `no_new_direction`。

- [ ] **Step 8: 运行 Planner tests，确认 GREEN**

Run:

```powershell
python test_query_planner.py
```

Expected: PASS。

- [ ] **Step 9: 写真实失败拓扑和软阈值的 Collector 失败测试**

在 `collector/test_realtime_collector_v2.py` 添加与真实 Run 同构的 fake：

```python
def test_b784_topology_continues_after_d04_transient_and_runs_d05(self):
    fake = FakeProviders(
        d01=productive(1),
        d02=content_failure("invalid_response"),
        d03=productive(11),
        d04=transient_failure("provider_unavailable"),
        d05=productive(3),
    )
    result = collector(fake).collect(ctx)
    self.assertNotEqual(result.disposition, "internal_failure")
    self.assertIn("search:d04:0", result.checkpoint.work_unit_state)
    self.assertGreater(
        result.checkpoint.direction_state["d05"]["search_pages"],
        0,
    )
    self.assertGreaterEqual(
        len(result.checkpoint.provisional_persona_ids),
        14,
    )

def test_thirty_posts_thirty_minutes_and_five_pages_are_soft():
    state = state_at_all_soft_thresholds_with_future_evidence()
    action = select_next_action(state, CONFIG, NOW)
    self.assertIsInstance(action, (ExecuteWork, ExpandDirections))

def test_only_successful_no_new_can_finish_evidence_exhausted():
    transient = collector(planner_transient()).collect(ctx)
    self.assertEqual(transient.disposition, "retry_later")
    invalid = collector(planner_invalid()).collect(ctx)
    self.assertNotEqual(invalid.checkpoint.stop_reason, "evidence_exhausted")
    no_new = collector(planner_no_new(), all_sources_exhausted=True).collect(ctx)
    self.assertEqual(no_new.checkpoint.stop_reason, "evidence_exhausted")
```

再覆盖：

- 200 个唯一 Persona 后不再调用 TikHub/DeepSeek；
- 199 且仍有 future work 不结束；
- 0 人但有 cooling 不结束；
- 视频结果被忽略且继续寻找图文帖子；
- 搜索/评论请求继续使用已确认的图文过滤和 `like_count` 排序参数；
- 常规路径的 Provider ledger 中 `fetch_account` 调用数为 0；
- Candidate profile transient 只冷却 profile 子工作，TikHub 成功结果不重抓；
- checkpoint 崩溃恢复不重复 accepted Persona、方向或 call cycle；
- Embedded replies 只作为一级评论页上下文，不调用新 endpoint。

- [ ] **Step 10: 运行 Collector/M2 tests，确认 RED**

Run:

```powershell
python test_realtime_collector_v2.py
python test_research_m2_e2e.py
```

Expected: FAIL；Collector 仍使用旧 terminal reason 和固定 plan。

- [ ] **Step 11: 接入自适应 Collector 循环**

在 `collector/research/collector_service.py` 新增：

```python
@dataclass(frozen=True)
class CollectionResult:
    disposition: Literal[
        "target_reached",
        "evidence_exhausted",
        "retry_later",
        "action_required",
    ]
    checkpoint: CollectionCheckpoint
    available_at: str | None = None
    public_code: str | None = None
```

`__post_init__` 必须保证：完成结果没有 pause 字段；retry_later 同时有
`available_at` 和 `source_temporarily_unavailable`；action_required 没有
`available_at` 且 public code 属于三个 action allowlist。

将 `collect()` 主循环固定为：

```python
while True:
    checkpoint = save_valid_checkpoint()
    action = select_next_action(state, ctx.config, now())
    if isinstance(action, ExecuteWork):
        execute_exactly_one_work_unit(action)
        continue
    if isinstance(action, ExpandDirections):
        execute_one_batched_expansion(action)
        continue
    if isinstance(action, RetryLater):
        return CollectionResult(
            disposition="retry_later",
            checkpoint=checkpoint,
            available_at=action.available_at,
            public_code="source_temporarily_unavailable",
        )
    if isinstance(action, TargetReached):
        return completed("target_reached")
    if isinstance(action, EvidenceExhausted):
        return completed("evidence_exhausted")
```

工作结果：

- success → work `completed`，Provider circuit closed；
- content → work `exhausted`，继续其他 ready work；
- transient → work `cooling_down`，更新 `next_retry_at` 和 circuit，继续其他 ready work；
- global → `CollectionResult(
  disposition="action_required",
  checkpoint=current_checkpoint,
  available_at=None,
  public_code=public_action_code(error),
  )`；
- unexpected internal exception → 原样上抛给 Worker 作为 `internal_failure`。

`public_action_code()` 固定映射：

```text
authentication_failed => provider_authorization_required
payment_or_quota_exhausted => provider_payment_required
hard_budget_exhausted => hard_budget_required
```

`save_valid_checkpoint()` 调用现有 `_save_checkpoint()` 后再从
`CollectionCheckpoint.from_dict()` round-trip；`execute_exactly_one_work_unit()`
按 work kind 委托现有 `_open_next_post`, `_process_new_post`,
`_collect_comment_page`, `_profile_candidates`；`execute_one_batched_expansion()`
只调用一次 `QueryPlanner.expand()`；`completed(reason)` 保存 reason 后返回对应
`CollectionResult`。这些私有 helper 不得自行选择下一个工作。

方向/评论规则：

- 新方向先完成两篇图文 breadth；
- 每篇先详情和第一页一级评论；
- 每页结束立即执行 Candidate profile batch、持久化 accepted/ambiguous/rejected 并更新 provisional；
- 两帖总增益 0 → `low_yield_exhausted`；
- 单页增益 0 → 该帖 comment `exhausted`；
- 10 人或 5 页 → `soft_paused`；
- 广度不足时只恢复 `last_page_gain > 0` 且 `has_more=true` 的帖；
- `processed_post_count >= 30` 和 elapsed >= 1800 只写 safe diagnostic，不设置 stop_reason。

在 `collector/research/handlers.py` 初始化 checkpoint v4 的 direction history，并从 checkpoint 恢复动态方向；不把新增 directions 写回冻结 Persona schema。
增加 handler 回归：config schema v1/v2 和 checkpoint v3 Run 一律 fail closed 为
read-only，不得被新 handler 静默升级。

- [ ] **Step 12: 运行 Collector/M2 tests，确认 GREEN**

Run:

```powershell
python test_realtime_collector_v2.py
python test_research_m2_e2e.py
```

Expected: PASS。

- [ ] **Step 13: Milestone B 聚焦回归**

Run:

```powershell
python test_realtime_scheduler.py
python test_query_planner.py
python test_research_preflight.py
python test_realtime_collector_v2.py
python test_research_m2_e2e.py
python test_realtime_resilience.py
python test_provider_clients.py
git diff --check
```

Expected: 新增测试全部 PASS。若 `test_research_preflight.py` 仍出现计划开始前已知的旧 fixture/`max_directions=8` 失败，必须拆分证明失败与本里程碑无关；不得把已知脏 fixture 当作本实现成功。与新 Planner/expand 相关的测试必须全部通过。

- [ ] **Step 14: 审核并提交 Milestone B**

```powershell
git diff --cached --name-only
git diff --cached --check
git diff --cached
git commit -m "feat(research): adapt collection until evidence exhaustion"
git show --stat --oneline -1
```

提交只包含 Task 2 列出的实现与测试 hunks。

---

### Task 3: Milestone C — 正式 Panel、受限报告和真实公开进度

**Files:**

- Modify: `collector/research/progress.py`
- Modify: `collector/research/reporting.py`
- Modify: `collector/research/repository.py`
- Modify: `collector/api/studies.py`
- Modify: `src/research/api.js`
- Modify: `src/research/progressState.js`
- Modify: `src/research/studyProgress.js`
- Modify: `src/research/StudyProgress.jsx`
- Modify: `src/research/ProgressArtifacts.jsx`
- Modify: `src/i18n/copy.js`
- Test: `collector/test_research_progress.py`
- Test: `collector/test_research_progress_api.py`
- Test: `collector/test_study_api.py`
- Test: `collector/test_panel_builder.py`
- Test: `collector/test_report_composer.py`
- Test: `src/research/progressState.test.mjs`
- Test: `src/research/studyProgress.test.mjs`
- Test: `src/research/progressArtifactsState.test.mjs`

**Interfaces:**

- Consumes collecting stop reason `target_reached | evidence_exhausted`。
- Public progress adds `operational_state`, `next_retry_at`, `action_required_code` and metric `provisional_persona_count`。
- `metrics.panel_actual` and `sample.actual` always mean frozen formal Panel actual size；采集期固定为 0。
- Owner resume endpoint consumes `StudyRepository.resume_action_required(user_id, run_id, now)`。
- Report factual limitation uses formal Panel target/actual and collecting stop reason；不得读取 accepted candidate count 代替 Panel。

- [ ] **Step 1: 写 provisional/formal Panel 分离的失败测试**

在 `collector/test_research_progress.py` 添加：

```python
def test_collecting_projects_provisional_count_but_formal_panel_remains_zero(self):
    con = _build_case_connection()
    seed_collecting_progress_case(con, accepted=11, provisional=11)
    progress = project_public_progress(con, RUN_ID, NOW, runtime_target_size=200)
    self.assertEqual(progress["metrics"]["provisional_persona_count"], 11)
    self.assertEqual(progress["metrics"]["panel_actual"], 0)
    self.assertEqual(progress["sample"]["actual"], 0)
    self.assertFalse(progress["tabs"]["panel"])

def test_frozen_partial_panel_is_the_only_public_actual(self):
    con = _build_case_connection()
    seed_frozen_panel_case(
        con,
        accepted=93,
        provisional=93,
        panel_actual=37,
        stop_reason="evidence_exhausted",
    )
    progress = project_public_progress(con, RUN_ID, NOW, runtime_target_size=200)
    self.assertEqual(progress["metrics"]["provisional_persona_count"], 93)
    self.assertEqual(progress["metrics"]["panel_actual"], 37)
    self.assertEqual(progress["sample"]["actual"], 37)
    self.assertFalse(progress["sample"]["target_met"])
```

在 `collector/test_report_composer.py` 添加：

```python
def test_evidence_exhausted_report_states_exact_n_over_200_and_false_target(self):
    limitations, factual_boundary = self._compose_factual_result(
        panel_actual=37,
        stop_reason="evidence_exhausted",
    )
    self.assertEqual(limitations["panel_actual_size"], 37)
    self.assertEqual(limitations["panel_target_size"], 200)
    self.assertFalse(limitations["target_met"])
    self.assertIn("37/200", factual_boundary)
    self.assertIn("evidence_exhausted", factual_boundary)
```

在 `collector/test_panel_builder.py` 增加或收紧：

```python
def test_zero_persona_evidence_exhausted_freezes_zero_and_never_advances(self):
    run_id = self._create_run()
    with self.assertRaises(NoValidPersona) as caught:
        self.builder.build(run_id, self._plan(), [])
    self.assertEqual(caught.exception.snapshot.actual_size, 0)
    self.assertIsNone(self.repo.get_step(run_id, "answering"))
    self.assertIsNone(self.repo.get_step(run_id, "synthesizing"))
```

- [ ] **Step 2: 运行 Progress/Report tests，确认 RED**

Run:

```powershell
python test_research_progress.py
python test_report_composer.py
```

Expected: FAIL；当前 progress 在没有 Panel 时回退到 accepted count。

- [ ] **Step 3: 修正后端正式结果语义**

在 `collector/research/progress.py`：

```python
provisional_count = len(
    collecting.get("provisional_persona_ids") or ()
)
formal_actual = int(panel["actual_size"]) if panel else 0
metrics = {
    "content_count": int(source_counts.get("content_count") or 0),
    "comment_page_count": int(collecting.get("comment_page_count") or 0),
    "provisional_persona_count": provisional_count,
    "panel_actual": formal_actual,
}
sample["actual"] = formal_actual
sample["target_met"] = bool(panel) and formal_actual >= run_target
```

删除 `accepted_count if panel_actual is None else panel_actual` fallback。

只有 collecting 已完成且 stop reason 为：

- `target_reached`：正式 Panel 必须 exact 200；
- `evidence_exhausted`：1..199 可冻结并继续回答/报告；
- `evidence_exhausted` 且 0：PanelBuilder 保留 exact 0 snapshot，`NoValidPersona` 终止，不回答、不报告。

`collector/research/reporting.py` 使用已有 `_factual_limitations()`，增加严格断言：

- partial report 的 collecting stop reason 必须为 `evidence_exhausted`；
- target reached 的 actual 必须为 200；
- factual boundary 固定包含 actual/target、target met、stop reason；
- `report_ready` 与 `target_met` 始终分离。

- [ ] **Step 4: 运行 Progress/Panel/Report tests，确认 GREEN**

Run:

```powershell
python test_research_progress.py
python test_panel_builder.py
python test_report_composer.py
```

Expected: PASS。

- [ ] **Step 5: 写 retry/action-required API 失败测试**

在 `collector/test_research_progress_api.py` 添加：

```python
def test_retry_wait_is_live_and_exposes_only_safe_resume_time(self):
    user_id, client = self._user_client()
    run = self._run(user_id, run_target_size=200)
    self._set_retry_wait(run["id"], T1)
    response = client.get(f"/api/studies/{run['id']}/progress")
    self.assertEqual(response.status_code, 200)
    payload = response.json()
    self.assertEqual(payload["operational_state"], "retry_wait")
    self.assertEqual(payload["next_retry_at"], T1)
    self.assertIsNone(payload["action_required_code"])
    self.assertNotIn("provider", json.dumps(payload).lower())

def test_action_required_exposes_safe_action_but_no_private_diagnostics(self):
    user_id, client = self._user_client()
    run = self._run(user_id, run_target_size=200)
    self._set_action_required(run["id"], "provider_authorization_required")
    payload = self._progress(client, run["id"])
    self.assertEqual(payload["operational_state"], "action_required")
    self.assertEqual(
        payload["action_required_code"],
        "provider_authorization_required",
    )
    self.assertIsNone(payload["next_retry_at"])
```

在 `collector/test_study_api.py` 添加：

```python
def test_owner_can_resume_action_required_and_other_user_gets_uniform_404(self):
    owner_id, owner_client = self._user_client()
    _other_id, other_client = self._user_client()
    run = self._confirmed_run(owner_id, owner_client)
    self._set_action_required(run["id"], "provider_authorization_required")
    foreign = other_client.post(f"/api/studies/{run['id']}/resume")
    self.assertEqual(foreign.status_code, 404)
    resumed = owner_client.post(f"/api/studies/{run['id']}/resume")
    self.assertEqual(resumed.status_code, 202)
    persisted = self.repo.get_run_for_user(owner_id, run["id"])
    self.assertIsNone(persisted["action_required_code"])
    self.assertEqual(
        self.repo.get_step(run["id"], "collecting")["status"],
        "retry_wait",
    )

def test_resume_rejects_non_action_required_or_terminal_run(self):
    owner_id, client = self._user_client()
    run = self._confirmed_run(owner_id, client)
    normal = client.post(f"/api/studies/{run['id']}/resume")
    self.assertEqual(normal.status_code, 409)
    self._set_run_state(run["id"], "failed", error_code="internal_failure")
    terminal = client.post(f"/api/studies/{run['id']}/resume")
    self.assertEqual(terminal.status_code, 409)
```

- [ ] **Step 6: 运行 API tests，确认 RED**

Run:

```powershell
python test_research_progress_api.py
python test_study_api.py
```

Expected: FAIL；公开 DTO 和 resume endpoint 尚不存在。

- [ ] **Step 7: 实现安全公开状态和 owner resume**

在 `collector/research/progress.py` 新增公开字段：

```python
"operational_state": (
    "running"
    | "retry_wait"
    | "action_required"
    | "complete"
    | "cancelled"
    | "failed"
),
"next_retry_at": str | None,
"action_required_code": (
    "provider_authorization_required"
    | "provider_payment_required"
    | "hard_budget_required"
    | None
),
```

公开进度不得包含 provider 名称、keyword、HTTP status、safe subtype、work-unit hash、checkpoint 或 exception。

在 `collector/api/studies.py`：

```python
@router.post("/{study_run_id}/resume", status_code=202)
def resume_study(study_run_id: str, user=Depends(current_user)):
    repo = _repository()
    run = repo.get_run_for_user(user["id"], study_run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="study_not_found")
    resumed = repo.resume_action_required(user["id"], study_run_id, _now())
    if resumed is None:
        raise HTTPException(status_code=409, detail="study_not_action_required")
    return project_study_run(resumed)
```

`project_study_run()` 只投影安全 `action_required` 布尔/公共 code；不得把数据库诊断字段原样返回。

- [ ] **Step 8: 运行 API tests，确认 GREEN**

Run:

```powershell
python test_research_progress_api.py
python test_study_api.py
```

Expected: PASS。

- [ ] **Step 9: 写前端公开合约和交互失败测试**

更新 `src/research/progressState.test.mjs` fixture：

```javascript
metrics: {
  content_count: 40,
  comment_page_count: 2,
  provisional_persona_count: 11,
  panel_actual: 0,
},
sample: {
  product_target: 200,
  run_target: 200,
  actual: 0,
  target_met: false,
},
operational_state: 'retry_wait',
next_retry_at: '2026-07-28T10:04:00Z',
action_required_code: null,
```

断言：

```javascript
assert.equal(normalized.metrics.provisional_persona_count, 11)
assert.equal(normalized.metrics.panel_actual, 0)
assert.equal(normalized.sample.actual, 0)
assert.throws(
  () => normalizeProgress({ ...fixture, provider_status: 503 }),
  /unknown fields/,
)
```

更新 `src/research/studyProgress.test.mjs`：

```javascript
assert.equal(canCancelProgress({ operational_state: 'retry_wait' }), true)
assert.equal(canResumeProgress({ operational_state: 'action_required' }), true)
assert.equal(canResumeProgress({ operational_state: 'retry_wait' }), false)
assert.equal(stepTone('waiting'), 'muted')
```

- [ ] **Step 10: 运行前端 tests，确认 RED**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local"
node src/research/progressState.test.mjs
node src/research/studyProgress.test.mjs
```

Expected: FAIL；当前合约没有 operational state/provisional metric。

- [ ] **Step 11: 实现前端真实语义**

在 `src/research/progressState.js`：

- `PUBLIC_METRICS` 加 `provisional_persona_count`；
- `PROGRESS_KEYS` 加三个 operational 字段；
- 严格验证允许枚举和 nullable timestamp/code；
- history snapshot 的 complete 状态不被 live snapshot 覆盖。

在 `src/research/ProgressArtifacts.jsx`：

- 采集/筛选期第三张卡显示 `provisional_persona_count`，label 为“暂定有效 Persona”；
- 只有 `progress.tabs.panel=true` 后显示 `panel_actual`，label 为“已冻结 Panel”；
- 样本 actual 始终显示正式 Panel actual，采集期为 0；
- retry wait 显示“数据源暂时不可用，研究将在稍后继续”，可显示取整后的预计时间；
- action required 显示安全操作提示，不显示 Provider 名、HTTP 或关键词。

在 `src/research/StudyProgress.jsx`：

- `operational_state=retry_wait` 保持第 3 步 active/muted，不标红失败；
- `action_required` 使用 warning tone；
- action required 时显示 resume 按钮；
- resume 使用 `researchApi.resume(progress.study_run_id)`，按钮 single-flight，成功后由现有 progress polling 刷新；
- retry/action-required 都保留取消按钮。

在 `src/research/api.js` 只加入：

```javascript
resume: (id) => post(`/api/studies/${segment(id)}/resume`, {}),
```

该文件已有其他 dirty changes；暂存时只允许这个新增 hunk。

在 `src/i18n/copy.js` 加入严格对应的中英文 key：

```text
process.metrics.provisional_persona_count
process.metrics.panel_actual
process.reasons.source_temporarily_unavailable
process.reasons.provider_authorization_required
process.reasons.provider_payment_required
process.reasons.hard_budget_required
action.resume
artifacts.provisionalHint
artifacts.frozenPanelHint
```

- [ ] **Step 12: 运行前端 tests，确认 GREEN**

Run:

```powershell
node src/research/progressState.test.mjs
node src/research/studyProgress.test.mjs
node src/research/progressArtifactsState.test.mjs
```

Expected: PASS。

- [ ] **Step 13: Milestone C 聚焦回归**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python test_research_progress.py
python test_research_progress_api.py
python test_study_api.py
python test_panel_builder.py
python test_report_composer.py
python test_research_read_api.py
python test_research_worker.py
Set-Location "D:\market pilot\realtime-pipeline.local"
node src/research/progressState.test.mjs
node src/research/studyProgress.test.mjs
node src/research/progressArtifactsState.test.mjs
npm.cmd run build
git diff --check
```

Expected: 全部 PASS。Build 失败若来自已知环境依赖缺失，必须报告实际命令、错误和未执行范围，不能写成代码通过。

- [ ] **Step 14: 审核并提交 Milestone C**

特别检查：

- cached `src/research/api.js` 只有 `resume` hunk；
- 没有暂存 `src/pages/Research.jsx`, `src/research/useStudyRun.js`, `src/research/studyState.js` 的既有修改；
- 公开 DTO 不含 Provider、keyword、HTTP、exception 或 checkpoint；
- collecting 的 Panel actual 为 0，provisional 单独显示；
- 37/200 report 与 `target_met=false` 一致。

```powershell
git diff --cached --name-only
git diff --cached --check
git diff --cached
git commit -m "feat(research): expose resilient collection outcomes"
git show --stat --oneline -1
```

---

## Final Focused Regression

三个里程碑 commit 完成后，先验证 HEAD 和原有 dirty 边界：

```powershell
git log --oneline -6
git status --short --untracked-files=all
git diff --check
```

运行无真实外部调用的完整相关集合：

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python test_provider_clients.py
python test_realtime_resilience.py
python test_research_resilience_schema.py
python test_research_config.py
python test_realtime_scheduler.py
python test_query_planner.py
python test_realtime_collector_v2.py
python test_research_m2_e2e.py
python test_research_repository.py
python test_research_worker.py
python test_research_progress.py
python test_research_progress_api.py
python test_study_api.py
python test_panel_builder.py
python test_report_composer.py
python test_research_read_api.py
Set-Location "D:\market pilot\realtime-pipeline.local"
node src/research/progressState.test.mjs
node src/research/studyProgress.test.mjs
node src/research/progressArtifactsState.test.mjs
npm.cmd run build
```

完成定义：

- d04 transient 后 d05 实际被调度；
- all-cooling 进入持久 `retry_wait`，不 fail、不 busy-loop；
- auth/quota/hard budget 进入 owner-safe action-required；
- 30 帖、30 分钟、5 页不再结束未达标 Run；
- dynamic Planner 能补空槽并以合法 no-new 证明方向空间耗尽；
- 200 人 exact stop；
- 1..199 只在 evidence exhausted 后冻结 partial Panel/report；
- 0 人不回答、不报告；
- UI 采集期显示 provisional，不显示虚假 Panel；
- 原有 dirty 文件和冻结数据均未混入三个 commit。

## Human/Live Validation Gate

自动化和三个里程碑提交完成后，不自动启动新的真实研究。先向用户汇报：

- 三个 commit hash；
- 每组测试的实际 pass/fail；
- 未解决的既有脏测试；
- API、Worker、frontend 服务状态；
- 将使用的新 config version；
- 真实 Run 会调用 TikHub/DeepSeek 且可能产生费用。

只有用户再次明确授权后，才从 UI 发起一个全新 integration Run。真实验收必须观察：

1. 前端进入 collecting；
2. provisional count 增长而 Panel actual 保持 0；
3. transient 故障时 Run 显示 retry wait 并能恢复；
4. action required 不自动重试且 owner 能 resume；
5. 最终 exact 200，或以可审计 `evidence_exhausted` 结束；
6. Panel、responses、report 和 N/200 一致。

真实验收结束后冻结新 Run、记录 SHA-256/SQLite integrity/Provider calls，并在独立审查 Session 审查三个里程碑；不得把真实数据库或 payload 提交到 Git。
