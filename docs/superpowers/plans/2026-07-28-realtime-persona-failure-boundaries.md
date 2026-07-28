# Realtime Persona Failure Boundaries Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让 realtime Persona v2 在单个搜索、帖子或评论页内容失败时继续有效工作，同时保证正式 Panel 只冻结本 Run 证据闭环的 Persona，并在闭环损坏时停在 building_panel。

**Architecture:** Collector 使用版本化 checkpoint 持久化局部内容失败及安全来源计数；可恢复错误在 operation 边界终结当前工作单元，全局 Provider 错误保存 checkpoint 后继续交给 Worker 的重试/失败状态机。PanelBuilder 对 production/integration v2 使用 Run-scoped allowlist，并在同一冻结事务内重新验证 Candidate、Study Profile、Persona Version 与 Evidence 归属；Handler 把稳定内部错误码交给 Worker，公开进度只投影安全业务原因。

**Tech Stack:** Python 3、FastAPI、SQLite、`unittest`、Vite/React、PowerShell、Git

**Design Spec:** `docs/superpowers/specs/2026-07-28-realtime-persona-failure-boundaries-design.md`

## Global Constraints

- 实施 Worktree 固定为 `D:\market pilot\realtime-pipeline.local`，分支固定为 `codex/realtime-persona-pipeline`。
- 计划基线 commit 为 `7bf2b27fa42fb1b01bf740a745c2a60ebc2bd836`。
- 当前既有 13 个 tracked 修改与 14 个 untracked 文件不属于本计划；不得 reset、clean、checkout 覆盖或 `git add -A`。
- 每次只暂存任务 `Files` 中由本计划实际修改的文件，并在 commit 前运行 `git diff --cached --check`。
- 禁止读取、修改或恢复冻结 Run 数据库；所有自动化测试使用内存或 `.local` 临时数据库。
- 自动化阶段禁止真实 TikHub/DeepSeek 调用；真实 Run 只在全部聚焦回归通过、服务重启后由用户从 UI 发起。
- REDnote 仍是唯一实时证据源；只处理图文帖子，不新增独立二级评论接口，不恢复 `fetch_account` 常规调用。
- Query Planner、动态 Persona 维度、每帖停止阈值、方向优先级公式与 Panel 目标 200 不在本计划中改变。
- `invalid_response`、`content_unavailable` 是 operation-local 内容错误；鉴权、配额、重试耗尽后的限流/Provider 不可用及未知错误是 Run-level 错误。
- `cancelled` 保持既有取消状态机；单次 `timeout` 保持 Provider Client 既有重试，耗尽后只按 `provider_unavailable` 的 Run-level 语义处理。
- v2 普通 Panel 成员只来自本 Run accepted Candidate + 同 Run Study Persona Profile；禁止 `platform_library_reuse` 自动补位。
- 0 个合法 Persona 冻结 `actual_size=0` 空快照并以 `no_valid_persona` 结束 building_panel；不得调用 `panel_relevance` 或 `persona_response`。
- Panel 闭环漂移使用内部 `panel_configuration_mismatch`；公开进度必须映射为 `research_step_failed`。
- 用户此前已确认采用当前 Session 内联执行；实现时使用 `superpowers:executing-plans`，里程碑完成后再开独立审查 Session。

---

### Task 1: 隔离新 checkpoint 与新调度语义

**Files:**
- Modify: `collector/config/realtime_pipeline.v2.json`
- Modify: `collector/research/collector_service.py:107-310`
- Modify: `collector/research/handlers.py:211-260`
- Modify: `collector/test_research_config.py`
- Modify: `collector/test_realtime_collector_v2.py`
- Modify: `collector/test_realtime_scheduler.py`
- Modify: `collector/test_research_m2_e2e.py`
- Modify: `collector/test_panel_builder.py`
- Modify: `collector/test_research_m3_e2e.py`
- Modify: `collector/test_pipeline_calibration.py`
- Modify: `collector/test_study_api.py`

**Interfaces:**
- Consumes: 当前 `CollectionCheckpoint.from_dict()` 严格字段校验和 Worker 的 `config_version` claim gate。
- Produces: schema 3 `CollectionCheckpoint`，新增 `recoverable_content_failure_count: int` 与 `safe_source_observation_count: int`；运行配置 `realtime-pipeline-v2-candidate-2`。

- [ ] **Step 1: 写 checkpoint v3 与 config version 的失败测试**

在 `collector/test_realtime_collector_v2.py` 增加严格 round-trip 测试，明确两个新计数器是持久契约而不是临时局部变量：

```python
def test_checkpoint_v3_persists_content_failures_and_safe_observations(self):
    payload = {
        "schema_version": 3,
        "direction_state": {
            "direction-1": {
                "search_cursor": None,
                "search_pages": 0,
                "processed_post_ids": [],
                "provider_calls": 1,
                "usable_unique_personas": 0,
                "source_exhausted": True,
            }
        },
        "post_state": {},
        "observed_account_ids": [],
        "candidate_profile_state": {},
        "provisional_persona_ids": [],
        "processed_post_count": 0,
        "comment_page_count": 0,
        "provider_calls_made": 1,
        "model_calls_made": 0,
        "recoverable_content_failure_count": 1,
        "safe_source_observation_count": 0,
        "stop_reason": "technical_failure",
        "started_at": NOW,
    }

    checkpoint = CollectionCheckpoint.from_dict(
        payload,
        expected_direction_ids=("direction-1",),
    )

    self.assertEqual(checkpoint.to_dict(), payload)
```

在同一测试中分别把两个新字段改为 `True`、`-1`，断言 `ValueError`；删除任一字段，断言旧 checkpoint 被拒绝。

在 `collector/test_research_config.py` 增加：

```python
check(
    "v2 failure-boundary config has a new claim version",
    v2_cfg.config_version,
    "realtime-pipeline-v2-candidate-2",
)
```

- [ ] **Step 2: 运行测试，确认 RED**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_checkpoint_v3_persists_content_failures_and_safe_observations -v
python test_research_config.py
```

Expected:

- checkpoint 测试因当前构造器只接受 schema 2 且没有新字段而失败；
- config 测试显示实际值仍为 `realtime-pipeline-v2-candidate-1`。

- [ ] **Step 3: 最小实现 checkpoint v3**

在 `collector/research/collector_service.py` 扩展 dataclass：

```python
@dataclass(frozen=True)
class CollectionCheckpoint:
    schema_version: int
    direction_state: dict[str, dict[str, Any]]
    post_state: dict[str, dict[str, Any]]
    observed_account_ids: tuple[str, ...]
    candidate_profile_state: dict[str, dict[str, Any]]
    provisional_persona_ids: tuple[str, ...]
    processed_post_count: int
    comment_page_count: int
    provider_calls_made: int
    model_calls_made: int
    recoverable_content_failure_count: int
    safe_source_observation_count: int
    stop_reason: StopReason | None
    started_at: str
```

将 `__post_init__()`、`to_dict()` 与 `from_dict()` 的严格字段集合统一更新为 schema 3。两个新字段必须使用 `type(value) is int and value >= 0`；不兼容 payload 直接拒绝，不做静默默认值迁移。

将 `RealtimeCollector._restore_state()` 和 `_checkpoint()` 初始化/复制两个新字段：

```python
"recoverable_content_failure_count": 0,
"safe_source_observation_count": 0,
```

将 `collector/research/handlers.py::_initial_checkpoint()` 改为 `schema_version=3` 并补齐两个零值；`_restore_envelope()` 仍保持外层 envelope `schema_version=2`，只让内层 `CollectionCheckpoint.from_dict()` 验证 v3。

把 `collector/config/realtime_pipeline.v2.json` 的 `config_version` 改为：

```json
"config_version": "realtime-pipeline-v2-candidate-2"
```

精确更新以下代表“当前默认 v2 配置”的测试 fixture：

```python
"config_version": "realtime-pipeline-v2-candidate-2"
```

- `collector/test_research_m2_e2e.py::PLAN`
- `collector/test_study_api.py::PLAN`
- `collector/test_pipeline_calibration.py::create_metrics_db()` 的默认 `config_version`

把以下文件中的 current `CollectionCheckpoint` fixture 从 schema 2 更新为 schema 3，并补两个零值计数器：

- `collector/test_realtime_scheduler.py::checkpoint_payload()`
- `collector/test_research_m2_e2e.py::initial_checkpoint()`
- `collector/test_panel_builder.py` 的 canonical collecting checkpoint
- `collector/test_research_m3_e2e.py::seed_run()` 的 collecting checkpoint

保留专门模拟历史、漂移或独立 Response Service 数据的旧 config 字符串，不做全仓机械替换。

- [ ] **Step 4: 运行 checkpoint、Config 与恢复边界测试，确认 GREEN**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_checkpoint_v3_persists_content_failures_and_safe_observations -v
python test_research_config.py
python test_realtime_scheduler.py
python -m unittest test_research_m2_e2e.ConfigVersionBoundaryTests -v
python -m unittest test_panel_builder.PanelBuilderTests.test_screening_constraints_use_run_scoped_qualification_for_discovered_only -v
python -m unittest test_research_m3_e2e.M3WorkerE2ETests.test_zero_persona_fails_no_valid_persona_with_stable_empty_snapshot -v
python test_pipeline_calibration.py
python test_study_api.py
```

Expected: 全部 PASS；旧 config Run 仍不会被新 Worker claim。

- [ ] **Step 5: 提交 checkpoint/config 隔离**

```powershell
git add -- collector/config/realtime_pipeline.v2.json collector/research/collector_service.py collector/research/handlers.py collector/test_research_config.py collector/test_realtime_collector_v2.py collector/test_realtime_scheduler.py collector/test_research_m2_e2e.py collector/test_panel_builder.py collector/test_research_m3_e2e.py collector/test_pipeline_calibration.py collector/test_study_api.py
git diff --cached --check
git commit -m "refactor(research): version failure boundary checkpoints"
```

---

### Task 2: 在三个 Provider operation 边界局部恢复

**Files:**
- Modify: `collector/research/collector_service.py:418-473`
- Modify: `collector/research/collector_service.py:575-588`
- Modify: `collector/research/collector_service.py:594-827`
- Modify: `collector/research/collector_service.py:1570-1589`
- Modify: `collector/research/handlers.py:386-469`
- Modify: `collector/research/pipeline.py:28-119`
- Modify: `collector/test_realtime_collector_v2.py`
- Modify: `collector/test_research_m2_e2e.py`
- Modify: `collector/test_research_pipeline_contract.py`
- Modify: `collector/test_research_worker.py`

**Interfaces:**
- Consumes: Task 1 的 `recoverable_content_failure_count`、`safe_source_observation_count` 和 checkpoint v3。
- Produces: `_is_recoverable_content_error(error: ProviderError) -> bool`；search/post/comment 各自持久终结；Run-level `ProviderError` 保存 checkpoint 后重新抛出；局部错误全部耗尽时使用内部 `collection_technical_failure`。

- [ ] **Step 1: 扩展 FakeREDnote，使测试能按方向和帖子注入错误**

在 `collector/test_realtime_collector_v2.py` 中让 `plan()` 接受方向列表，让 `FakeREDnote` 接受 `search_results`，并让 `fetch_post()` 与现有 `fetch_comments()` 一样支持 Exception：

```python
def search_posts(self, keyword, cursor, call_key):
    self.calls.append(("search_posts", keyword, cursor))
    result = self.search_results.get((keyword, cursor), self.default_search_page)
    if isinstance(result, Exception):
        self.repo.fail()
        raise result
    self.repo.complete(call_key)
    return result

def fetch_post(self, post_id, call_key):
    self.calls.append(("fetch_post", post_id))
    result = self.details[post_id]
    if isinstance(result, Exception):
        self.repo.fail()
        raise result
    self.repo.complete(call_key)
    return result, account(result.author_account_id)
```

不要更改现有正常 fixture 的默认返回语义。

- [ ] **Step 2: 写 search、post、Run-level 与恢复幂等的失败测试**

在 `RealtimeCollectorV2ContractTests` 增加：

```python
def test_invalid_search_closes_only_that_direction_and_continues_next(self):
    invalid = ProviderError("invalid_response", False, "invalid_response")
    usable = post("post-2", "author-2", "direct useful expression")
    collector, ctx, repo, rednote, *_ = build(
        summaries=(),
        details={"post-2": usable},
        search_results={
            ("keyword-1", None): invalid,
            ("keyword-2", None): SearchPageDTO(
                "rednote", (usable,), None, False, NOW
            ),
        },
        query_plan=plan_with_keywords("keyword-1", "keyword-2"),
        target=1,
    )

    checkpoint = collector.collect(ctx)

    self.assertEqual(checkpoint.stop_reason, "target_reached")
    self.assertTrue(checkpoint.direction_state["direction-1"]["source_exhausted"])
    self.assertIsNone(checkpoint.direction_state["direction-1"]["search_cursor"])
    self.assertEqual(checkpoint.recoverable_content_failure_count, 1)
    self.assertEqual(checkpoint.provisional_persona_ids, ("persona:author-2",))
    self.assertEqual(
        [call[:2] for call in rednote.calls if call[0] == "search_posts"],
        [("search_posts", "keyword-1"), ("search_posts", "keyword-2")],
    )
```

```python
def test_unavailable_post_is_checkpointed_and_next_post_is_processed(self):
    unavailable = ProviderError(
        "content_unavailable", False, "content_unavailable"
    )
    first = post("post-1", "author-1", "unavailable detail")
    second = post("post-2", "author-2", "usable detail")
    collector, ctx, repo, rednote, evidence, personas, _ = build(
        summaries=(first, second),
        details={"post-1": unavailable, "post-2": second},
        target=1,
    )

    checkpoint = collector.collect(ctx)

    self.assertEqual(checkpoint.stop_reason, "target_reached")
    self.assertIn(
        "post-1",
        checkpoint.direction_state["direction-1"]["processed_post_ids"],
    )
    self.assertNotIn("post-1", checkpoint.post_state)
    self.assertFalse(any("post-1" in key for key in evidence.snapshots))
    self.assertEqual(
        [call[1] for call in rednote.calls if call[0] == "fetch_post"],
        ["post-1", "post-2"],
    )
    self.assertEqual(len(personas.calls), 1)
```

再增加两个测试：

- 五个方向的 search 全部返回 `invalid_response`：返回的最终 checkpoint 为 `technical_failure`，`safe_source_observation_count=0`，每个方向都 `source_exhausted=true`。
- 对 `authentication_failed`、`payment_or_quota_exhausted`、重试耗尽后的 `rate_limited`、`provider_unavailable` 与无法安全分类的 `unknown` 做参数化验证：`collector.collect()` 重新抛出相同 `ProviderError`；最后一次持久 checkpoint 的 `stop_reason=technical_failure`；下一方向没有调用。

恢复测试把上述失败 checkpoint 放入 `ctx.run["step"]["checkpoint"]` 后再次调用新的 Collector，断言已经终结的方向、帖子和评论分页均不再次调用 Provider。

在 `collector/test_research_m2_e2e.py` 增加 Handler 测试：Collector 返回 `stop_reason='technical_failure'` 时，Handler 抛出 `StepFailure("collection_technical_failure", envelope)`，且 envelope 内的完整 query plan 与 checkpoint v3 被保留。

在 `collector/test_research_pipeline_contract.py` 与 `collector/test_research_worker.py` 分别验证：

```python
failure = StepFailure(
    "collection_technical_failure",
    {
        "schema_version": 2,
        "query_plan": query_plan,
        "collection_checkpoint": technical_checkpoint,
    },
)
```

- 只有外层精确三字段且内层 `stop_reason == "technical_failure"` 才能构造；
- Worker 将 Run 和 collecting step 的内部 `error_code` 持久化为 `collection_technical_failure`；
- Worker 不创建 completed screening step。

- [ ] **Step 3: 运行新增测试，确认 RED**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python -m unittest `
  test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_invalid_search_closes_only_that_direction_and_continues_next `
  test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_unavailable_post_is_checkpointed_and_next_post_is_processed `
  test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_all_content_failures_end_as_technical_failure `
  test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_run_level_provider_error_stops_before_next_direction `
  test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_recoverable_failures_are_not_replayed_after_restore -v
```

Expected: 当前 search/post 错误会到达 `collect()` 顶层，或 Run-level 错误被吞掉，因此测试失败。

- [ ] **Step 4: 实现最小 operation-local 状态转移**

在 `collector/research/collector_service.py` 定义：

```python
_RECOVERABLE_CONTENT_ERRORS = frozenset(
    {"invalid_response", "content_unavailable"}
)


def _is_recoverable_content_error(error: ProviderError) -> bool:
    return error.code in _RECOVERABLE_CONTENT_ERRORS
```

`_open_next_post()` 只包围 `search_posts` Provider 调用：

```python
try:
    page, call_id, call_key = self._provider_direction_call(
        ctx,
        state,
        direction_id,
        "search_posts",
        {"query": direction["keyword"], "cursor": cursor},
        lambda key: self.rednote_client.search_posts(
            direction["keyword"], cursor, key
        ),
        call_key=(
            f"collect:{ctx.run['id']}:search:{direction_id}:"
            f"{page_no}:v2"
        ),
    )
except ProviderError as error:
    if not _is_recoverable_content_error(error):
        raise
    direction_state["search_cursor"] = None
    direction_state["source_exhausted"] = True
    state["recoverable_content_failure_count"] += 1
    return
```

`_process_new_post()` 把 `fetch_post` 和三方 ID 一致性检查放入同一个 `try`。发生内容级错误时：

```python
except ProviderError as error:
    if not _is_recoverable_content_error(error):
        raise
    direction_state = state["direction_state"][direction_id]
    direction_state["processed_post_ids"].append(post_id)
    state["processed_post_count"] += 1
    state["recoverable_content_failure_count"] += 1
    return
```

不得为失败帖子写 `post_state`、Source Snapshot、Evidence、Candidate 或 Persona。

保留 `_collect_comment_page()` 现有局部 catch，并补充：

```python
state["recoverable_content_failure_count"] += 1
```

给 `_persist_source()` 增加 `state` 参数；每次 `record_observation()` 成功后：

```python
state["safe_source_observation_count"] += 1
```

更新六个调用点，不改变 Evidence Service 的持久化顺序。

`_terminal_reason()` 在 target/budget/post cap 之后、普通 `sources_exhausted` 之前增加：

```python
if (
    state["safe_source_observation_count"] == 0
    and state["recoverable_content_failure_count"] > 0
    and all(
        item["source_exhausted"]
        for item in state["direction_state"].values()
    )
):
    return "technical_failure"
```

`collect()` 不再吞掉 Run-level ProviderError：

```python
except ProviderError:
    self._save_checkpoint(ctx, state, "technical_failure")
    raise
```

正常局部错误耗尽仍返回已经持久化的 `technical_failure` checkpoint；Handler 使用下面的稳定 domain failure 结束 collecting。

在 `collector/research/pipeline.py::StepFailure` 增加内部码：

```python
"collection_technical_failure": {
    "schema_version",
    "query_plan",
    "collection_checkpoint",
},
```

在要求 `panel_snapshot_id` 之前先验证该分支：

```python
if public_code == "collection_technical_failure":
    if checkpoint["schema_version"] != 2:
        raise ValueError("collection failure envelope must use schema version 2")
    if not isinstance(checkpoint["query_plan"], dict):
        raise TypeError("collection failure query_plan must be an object")
    collection = checkpoint["collection_checkpoint"]
    if (
        not isinstance(collection, dict)
        or collection.get("schema_version") != 3
        or collection.get("stop_reason") != "technical_failure"
    ):
        raise ValueError("collection failure checkpoint is invalid")
    return
```

`handlers.collecting()` 检测最终 stop reason 后保留完整 envelope：

```python
if final_checkpoint.stop_reason == "technical_failure":
    raise StepFailure(
        "collection_technical_failure",
        _envelope(plan, final_checkpoint),
    )
```

这样 Worker 将 collecting 标为失败且不会推进 screening；每次真实 Provider 错误仍由 `provider_calls` ledger 保留。

- [ ] **Step 5: 运行 Collector 与 Handler 测试，确认 GREEN**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python test_realtime_collector_v2.py
python -m unittest `
  test_research_m2_e2e.HandlerContractTests.test_collecting_technical_failure_does_not_advance_to_screening `
  test_research_m2_e2e.IntegrationModeBoundaryTests -v
python test_research_pipeline_contract.py
python test_research_worker.py
```

Expected:

- 三种 operation 的内容错误只终结当前工作单元；
- Run-level 错误不调用下一方向；
- collecting technical failure 不生成 completed screening；
- 全部既有 Collector v2 测试通过。

- [ ] **Step 6: 提交 Provider 错误边界**

```powershell
git add -- collector/research/collector_service.py collector/research/handlers.py collector/research/pipeline.py collector/test_realtime_collector_v2.py collector/test_research_m2_e2e.py collector/test_research_pipeline_contract.py collector/test_research_worker.py
git diff --cached --check
git commit -m "fix(research): localize recoverable provider failures"
```

---

### Task 3: 移除 v2 普通 Panel 的全局库回退

**Files:**
- Modify: `collector/research/panel.py:199-462`
- Modify: `collector/test_panel_builder.py`
- Modify: `collector/test_research_m3_e2e.py`

**Interfaces:**
- Consumes: screening `persona_ids`、`study_candidates.filter_status='accepted'`、`accepted_persona_version_id`、`study_persona_profiles`。
- Produces: v2 普通成员 allowlist；discovered set 为空时 `NoValidPersona(empty_snapshot)`；零次 `panel_relevance`。

- [ ] **Step 1: 写“全局库存在但本 Run 为 0”的失败测试**

在 `collector/test_panel_builder.py` 新增：

先增加一个只服务 canonical v2 Panel 测试的 helper：

```python
def _complete_v2_screening(self, run_id, plan, persona_ids=()):
    persona_ids = list(persona_ids)
    query_plan = self._query_plan_payload(
        plan["research_question"],
        plan.get("target_constraints", []),
    )
    checkpoint = CollectionCheckpoint(
        schema_version=3,
        direction_state={
            "direction-1": {
                "search_cursor": None,
                "search_pages": 1,
                "processed_post_ids": [],
                "provider_calls": 0,
                "usable_unique_personas": len(persona_ids),
                "source_exhausted": True,
            }
        },
        post_state={},
        observed_account_ids=tuple(
            f"acct_{persona_id}" for persona_id in persona_ids
        ),
        candidate_profile_state={},
        provisional_persona_ids=tuple(persona_ids),
        processed_post_count=0,
        comment_page_count=0,
        provider_calls_made=0,
        model_calls_made=0,
        recoverable_content_failure_count=0,
        safe_source_observation_count=len(persona_ids),
        stop_reason="low_yield",
        started_at=NOW,
    ).to_dict()
    collecting = {
        "schema_version": 2,
        "query_plan": query_plan,
        "collection_checkpoint": checkpoint,
    }
    screening = {
        "schema_version": 1,
        "source_step": "collecting",
        "collection_stop_reason": "low_yield",
        "query_plan": query_plan,
        "observation_ids": [],
        "persona_ids": persona_ids,
        "observation_count": 0,
        "persona_count": len(persona_ids),
        "used_mock": False,
    }
    con = self._connect()
    try:
        con.execute(
            "UPDATE study_runs SET execution_mode='integration' WHERE id=?",
            (run_id,),
        )
        for step_name, payload in (
            ("collecting", collecting),
            ("screening", screening),
        ):
            con.execute(
                "INSERT INTO study_steps("
                "id,study_run_id,step_name,status,idempotency_key,"
                "checkpoint_json,attempt_count,created_at,updated_at"
                ") VALUES(?,?,?,'completed',?,?,1,?,?)",
                (
                    f"step-{run_id}-{step_name}",
                    run_id,
                    step_name,
                    f"{run_id}:{step_name}",
                    json.dumps(payload, ensure_ascii=False, sort_keys=True),
                    NOW,
                    NOW,
                ),
            )
        con.commit()
    finally:
        con.close()
```

```python
def test_v2_empty_discovery_never_reuses_relevant_global_library(self):
    plan = self._plan(question="cat sensitive stomach snack")
    run_id = self._create_run(plan=plan)
    self._complete_v2_screening(run_id, plan, ())
    self._seed_persona(
        "per_global_related",
        profile={
            "stable_fields": {"nickname": "global related"},
            "interest_signals": ["cat sensitive stomach snack"],
        },
    )
    model = FakeRelevanceModel(run_id)
    builder = PanelBuilder(
        self.repo,
        self.config,
        clock=FixedClock(),
        model_client=model,
    )

    with self.assertRaises(NoValidPersona) as raised:
        builder.build(run_id, plan, [])

    self.assertEqual(raised.exception.snapshot.actual_size, 0)
    self.assertEqual(model.requests, [])
    con = self._connect()
    try:
        reasons = con.execute(
            "SELECT selection_reason FROM study_panel_members "
            "WHERE panel_snapshot_id=?",
            (raised.exception.snapshot.id,),
        ).fetchall()
    finally:
        con.close()
    self.assertEqual(reasons, [])
```

在 `collector/test_research_m3_e2e.py` 的 zero-persona 用例中，先放入一个与问题相关的全局 real Persona，再断言：

```python
self.assertEqual((run["status"], run["error_code"]), ("failed", "no_valid_persona"))
self.assertEqual(snapshot["actual_size"], 0)
self.assertEqual(stage_calls.count("building_panel"), 0)
self.assertEqual(stage_calls.count("answering"), 0)
self.assertNotIn("answering", stage_calls)
```

同时加强现有 `test_v2_panel_uses_discovery_sequence_and_does_not_fill_from_library`：除 required member 外，所有普通成员的 `selection_reason` 必须等于 `realtime_discovery`，结果中不得出现 `platform_library_reuse`。

- [ ] **Step 2: 运行测试，确认 RED**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python -m unittest test_panel_builder.PanelBuilderTests.test_v2_empty_discovery_never_reuses_relevant_global_library -v
python -m unittest test_research_m3_e2e.M3WorkerE2ETests.test_zero_persona_ignores_global_library_and_stops_before_answering -v
```

Expected: 当前 `v2_discovered_order` 为空时进入旧的普通候选 breadth selection，旧库 Persona 被选中或触发 `panel_relevance`，测试失败。

- [ ] **Step 3: 实现 v2 Run-scoped allowlist**

在 `PanelBuilder.build()` 根据已经要求 canonical screening 的 production/integration 路径定义：

```python
formal_realtime = run["execution_mode"] in {"production", "integration"}
```

对 `formal_realtime`：

- 普通 Candidate 只保留 `persona_id in discovered_ids`；
- `discovered_ids` 已经是 screening IDs 与同 Run accepted IDs 的交集；
- 不把其他 `_candidate_rows()` 结果加入 `ambiguous`；
- 不为普通成员计算全局 FTS 召回；
- 不调用 `_judge_ambiguous()`；
- `v2_discovered_order` 即使为空，也必须走 Run-scoped 分支：

```python
if formal_realtime:
    ordinary_by_id = {
        candidate.persona_id: candidate
        for candidate in ordinary_candidates
        if candidate.discovered
    }
    ordinary_ranked = [
        (ordinary_by_id[persona_id], 0)
        for persona_id in v2_discovered_order
        if persona_id in ordinary_by_id
    ][:ordinary_limit]
else:
    ordinary_ranked = _select_with_breadth(
        ordinary_candidates,
        ordinary_limit,
        initial_seen_entries=required_entries,
    )
```

Required Custom Persona 继续走既有 `required_personal` 契约；不要删除 fixture/legacy 检索路径。

- [ ] **Step 4: 运行 Panel 与 M3 测试，确认 GREEN**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python test_panel_builder.py
python test_research_m3_e2e.py
```

Expected:

- 0 discovered 时稳定空快照；
- 全局相关 Persona 不入选；
- 0 次 Panel relevance、0 次 Persona response；
- required Custom Persona 与既有 M3 回归不变。

- [ ] **Step 5: 提交 Run-scoped Panel**

```powershell
git add -- collector/research/panel.py collector/test_panel_builder.py collector/test_research_m3_e2e.py
git diff --cached --check
git commit -m "fix(research): scope realtime panels to the current run"
```

---

### Task 4: 在 Panel 冻结事务内验证 Study Profile 与 Evidence 闭环

**Files:**
- Modify: `collector/research/panel.py:65-86`
- Modify: `collector/research/panel.py:366-382`
- Modify: `collector/research/panel.py:466-566`
- Modify: `collector/research/pipeline.py:28-119`
- Modify: `collector/research/handlers.py:301-308`
- Modify: `collector/research/handlers.py:527-563`
- Modify: `collector/research/progress.py:96-100`
- Modify: `collector/test_panel_builder.py`
- Modify: `collector/test_research_pipeline_contract.py`
- Modify: `collector/test_research_worker.py`
- Modify: `collector/test_research_progress.py`

**Interfaces:**
- Consumes: Task 3 的 Run-scoped ordinary selection。
- Produces: `_valid_realtime_profile(con, run_id, profile, accepted_version_id, has_hard_constraints)`、事务内 `_assert_realtime_member_closure(con, run_id, candidate, has_hard_constraints)`；稳定内部错误 `panel_configuration_mismatch`、`required_persona_unavailable`；公开安全原因。

- [ ] **Step 1: 写普通成员闭环与 required real 失败测试**

在 `collector/test_panel_builder.py` 增加以下用例：

1. accepted Candidate 没有 Study Profile：冻结空快照并 `NoValidPersona`；
2. Study Profile 的 `persona_version_id` 与 Candidate audit 的 `accepted_persona_version_id` 不一致：不入选；
3. `dimension_values_json` 不是数组，或 `allowed_evidence_refs_json` 含空字符串/重复值：不入选；
4. allowed Evidence 没有链接到该 Persona Version、归属其他账号或没有本 Run `study_source_observations`：不入选；
5. 无硬条件时合法 `cohort_eligibility='unknown'` thin Persona 可以进入；
6. 有硬条件时只有 `evidenced` 可以进入；
7. required real Persona 缺少同 Run Study Profile：抛出 `RequiredPersonaUnavailable`；
8. 在初选后、`BEGIN IMMEDIATE` 防御校验前删除或漂移 Study Profile：回滚非空快照并抛出 `PanelConfigurationMismatch`。

第 8 个测试不增加生产 test hook。用 `patch.object(builder, "_connect", side_effect=connection_factory)` 统计连接次数：第一次连接完成初选查询；第二次连接返回前，使用独立 SQLite connection 删除/漂移 profile，再让 builder 进入冻结事务。

合法 profile fixture 必须使用真实 Evidence 闭环，不再用空数组占位：

```python
dimension_values = [
    {
        "dimension_key": "usage_context",
        "value": "direct expression",
        "status": "evidenced",
        "confidence": "medium",
        "evidence_refs": [evidence_id],
    }
]
allowed_evidence_refs = [evidence_id]
```

并建立：

```sql
persona_version_evidence(persona_version_id, evidence_id, 'expression')
study_source_observations(study_run_id, source_snapshot_id, direction_id, fetched_at, provider_call_id)
```

把 `PanelBuilderTests._seed_persona()` 新增为可接收 `run_id`，并将它生成的每个 snapshot 同时写入本 Run observation：

```python
con.execute(
    "INSERT INTO study_source_observations("
    "id,study_run_id,source_snapshot_id,direction_id,fetched_at,provider_call_id"
    ") VALUES(?,?,?,?,?,?)",
    (
        f"obs_{persona_id}_{index}",
        run_id,
        snapshot_id,
        "direction-1|fetch_post|fixture",
        NOW,
        call_id,
    ),
)
```

把 `_accept_discovered()` 的 `audit_json` 改成来自该 Persona 当前 Version 与真实 Evidence 的精确审计：

```python
version_id = f"ver_{persona_id}"
evidence_refs = [
    row[0]
    for row in con.execute(
        "SELECT evidence_id FROM persona_version_evidence "
        "WHERE persona_version_id=? ORDER BY evidence_id",
        (version_id,),
    )
]
audit = {
    "accepted_persona_version_id": version_id,
    "allowed_evidence_refs": evidence_refs,
}
```

Task 4 涉及的 accepted real Persona fixture 必须调用 `_seed_persona(persona_id, evidence_texts=("direct expression",), run_id=run_id)`；不改变只用于 legacy/global-library 检索的 fixture。

- [ ] **Step 2: 运行闭环测试，确认 RED**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python -m unittest `
  test_panel_builder.PanelBuilderTests.test_accepted_candidate_without_study_profile_is_not_frozen `
  test_panel_builder.PanelBuilderTests.test_profile_version_mismatch_is_not_frozen `
  test_panel_builder.PanelBuilderTests.test_profile_evidence_must_be_persona_and_run_closed `
  test_panel_builder.PanelBuilderTests.test_required_real_without_same_run_profile_is_unavailable `
  test_panel_builder.PanelBuilderTests.test_freeze_transaction_rolls_back_profile_drift -v
```

Expected: 当前 PanelBuilder 只按 persona_id/cohort 排序，缺少 version、JSON 与 Run Evidence 闭环校验，测试失败。

- [ ] **Step 3: 实现初选 allowlist 校验**

将 profile query 扩为：

```sql
SELECT id,source_account_id,persona_id,persona_version_id,
       discovered_sequence,cohort_eligibility,
       dimension_values_json,allowed_evidence_refs_json
FROM study_persona_profiles
WHERE study_run_id=?
ORDER BY discovered_sequence,id
```

新增纯校验 helper，返回解析后的不可变数据或 `None`：

```python
def _valid_realtime_profile(
    con,
    *,
    run_id: str,
    profile,
    accepted_version_id: str,
    has_hard_constraints: bool,
) -> dict[str, Any] | None:
    if profile["persona_version_id"] != accepted_version_id:
        return None
    try:
        dimension_values = json.loads(profile["dimension_values_json"])
        allowed_refs = json.loads(profile["allowed_evidence_refs_json"])
    except (TypeError, json.JSONDecodeError):
        return None
    if (
        not isinstance(dimension_values, list)
        or not isinstance(allowed_refs, list)
        or not allowed_refs
        or any(not isinstance(ref, str) or not ref for ref in allowed_refs)
        or len(allowed_refs) != len(set(allowed_refs))
        or profile["cohort_eligibility"] == "contradicted"
        or (
            has_hard_constraints
            and profile["cohort_eligibility"] != "evidenced"
        )
    ):
        return None
    placeholders = ",".join("?" for _ in allowed_refs)
    owned = con.execute(
        "SELECT 1 FROM persona_version_evidence link "
        "JOIN evidence_items evidence ON evidence.id=link.evidence_id "
        f"WHERE link.persona_version_id=? AND evidence.id IN ({placeholders}) "
        "AND evidence.attributed_source_account_id=? "
        "AND EXISTS("
        "SELECT 1 FROM study_source_observations observation "
        "WHERE observation.study_run_id=? "
        "AND observation.source_snapshot_id IN "
        "(evidence.source_snapshot_id,evidence.context_snapshot_id)"
        ") LIMIT 1",
        (
            accepted_version_id,
            *allowed_refs,
            profile["source_account_id"],
            run_id,
        ),
    ).fetchone()
    if owned is None:
        return None
    return {
        "dimension_values": tuple(dimension_values),
        "allowed_evidence_refs": tuple(allowed_refs),
    }
```

校验顺序固定为：

1. `profile.persona_version_id == accepted_version_id`；
2. `dimension_values_json` 解码为 list；
3. `allowed_evidence_refs_json` 解码为非空、唯一、非空字符串 list；
4. `cohort_eligibility != 'contradicted'`；
5. 有硬条件时必须为 `evidenced`；
6. 至少一个 allowed Evidence 同时：
   - 通过 `persona_version_evidence` 链接到该 `persona_version_id`；
   - `evidence_items.attributed_source_account_id == profile.source_account_id`；
   - Evidence 的 source 或 context snapshot 出现在本 Run `study_source_observations`。

普通 invalid profile 从 allowlist 过滤，不抛内部配置错误；全部过滤后走空快照 `no_valid_persona`。

Required real Persona 如果没有通过同一校验，立即抛 `RequiredPersonaUnavailable`。Required Custom Persona 仍按既有 NA 规则，不要求 Study Profile。

- [ ] **Step 4: 在冻结事务内重新验证**

把 `PanelConfigurationMismatch.code` 从旧的 `panel_config_mismatch` 改为：

```python
code = "panel_configuration_mismatch"
```

在 `BEGIN IMMEDIATE` 之后、插入 `study_panel_snapshots` 之前，对所有 selected real members 重新查询并调用：

```python
def _assert_realtime_member_closure(
    con,
    run_id: str,
    candidate: _Candidate,
    *,
    has_hard_constraints: bool,
) -> None:
    accepted = con.execute(
        "SELECT audit_json FROM study_candidates "
        "WHERE study_run_id=? AND filter_status='accepted' "
        "AND accepted_persona_id=?",
        (run_id, candidate.persona_id),
    ).fetchone()
    profile = con.execute(
        "SELECT source_account_id,persona_version_id,cohort_eligibility,"
        "dimension_values_json,allowed_evidence_refs_json "
        "FROM study_persona_profiles "
        "WHERE study_run_id=? AND persona_id=? AND persona_version_id=?",
        (
            run_id,
            candidate.persona_id,
            candidate.persona_version_id,
        ),
    ).fetchone()
    try:
        accepted_version_id = json.loads(accepted["audit_json"])[
            "accepted_persona_version_id"
        ]
    except (TypeError, KeyError, json.JSONDecodeError):
        accepted_version_id = None
    if (
        profile is None
        or not isinstance(accepted_version_id, str)
        or _valid_realtime_profile(
            con,
            run_id=run_id,
            profile=profile,
            accepted_version_id=accepted_version_id,
            has_hard_constraints=has_hard_constraints,
        )
        is None
    ):
        raise PanelConfigurationMismatch(
            "selected realtime member lost its run-scoped closure"
        )
```

若 Candidate、accepted version、Study Profile 或 Evidence 任一漂移，抛 `PanelConfigurationMismatch`。现有 `except Exception: con.rollback(); raise` 必须保证：

- 不留下非空 snapshot；
- 不留下 member；
- 不发生 `persona_response`；
- 已经存在的合法 frozen snapshot 仍按原幂等逻辑返回。

插入完成但 commit 前再断言：

```python
member_count = con.execute(
    "SELECT COUNT(*) FROM study_panel_members WHERE panel_snapshot_id=?",
    (snapshot_id,),
).fetchone()[0]
if member_count != len(selected):
    raise PanelConfigurationMismatch(
        "panel member count differs from selected closure"
    )
```

- [ ] **Step 5: 定义稳定 Handler/Worker 错误契约**

在 `collector/research/pipeline.py::StepFailure` 增加两个严格 checkpoint：

```python
"panel_configuration_mismatch": {"schema_version", "source_step"},
"required_persona_unavailable": {"schema_version", "source_step"},
```

验证：

```python
if public_code in {
    "panel_configuration_mismatch",
    "required_persona_unavailable",
}:
    if checkpoint != {"schema_version": 1, "source_step": "screening"}:
        raise ValueError("panel failure checkpoint is invalid")
    return
```

在 `handlers.py` 增加：

```python
def _panel_failure_checkpoint() -> dict[str, Any]:
    return {"schema_version": 1, "source_step": "screening"}
```

并在 building_panel handler 中明确捕获：

```python
except RequiredPersonaUnavailable:
    raise StepFailure(
        "required_persona_unavailable",
        _panel_failure_checkpoint(),
    ) from None
except PanelConfigurationMismatch:
    raise StepFailure(
        "panel_configuration_mismatch",
        _panel_failure_checkpoint(),
    ) from None
```

`NoValidPersona` 继续携带空 snapshot checkpoint。

在 `_PUBLIC_ERROR_REASONS` 中只加入：

```python
"required_persona_unavailable": "no_verified_respondents",
```

不要加入 `panel_configuration_mismatch`，让现有默认分支把它公开映射为 `research_step_failed`。

- [ ] **Step 6: 写并运行错误投影测试**

在 `collector/test_research_pipeline_contract.py` 验证两个新 StepFailure 只接受精确 checkpoint；在 `collector/test_research_worker.py` 验证 Worker 持久化内部码。

在 `collector/test_research_progress.py` 增加：

```python
def test_panel_configuration_mismatch_is_publicly_generic(self):
    con = _build_case_connection()
    con.execute(
        "UPDATE study_runs SET status='failed',current_step='failed',"
        "error_code='panel_configuration_mismatch' WHERE id=?",
        (RUN_ID,),
    )
    con.execute(
        "UPDATE study_steps SET status='failed',"
        "error_code='panel_configuration_mismatch' "
        "WHERE study_run_id=? AND step_name='building_panel'",
        (RUN_ID,),
    )
    con.commit()

    snapshot = project_public_progress(con, RUN_ID, NOW, runtime_target_size=200)

    self.assertEqual(snapshot["steps"][5]["status"], "failed")
    self.assertEqual(
        snapshot["steps"][5]["reason_code"],
        "research_step_failed",
    )
    self.assertEqual(snapshot["steps"][6]["status"], "waiting")
```

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python test_research_pipeline_contract.py
python test_research_worker.py
python -m unittest test_research_progress.PublicProgressContractTests.test_panel_configuration_mismatch_is_publicly_generic -v
python test_panel_builder.py
```

Expected: 全部 PASS，内部错误与公开原因严格分层。

- [ ] **Step 7: 提交冻结闭环**

```powershell
git add -- collector/research/panel.py collector/research/pipeline.py collector/research/handlers.py collector/research/progress.py collector/test_panel_builder.py collector/test_research_pipeline_contract.py collector/test_research_worker.py collector/test_research_progress.py
git diff --cached --check
git commit -m "fix(research): validate run-scoped panel closure"
```

---

### Task 5: 聚焦回归、服务重启与真实 Run 验收

**Files:**
- Modify only if a failing test proves a requirement gap: files already listed in Tasks 1-4
- Do not modify: frozen/active `.db` files, Provider cache, unrelated dirty files

**Interfaces:**
- Consumes: Tasks 1-4 的四个 commits。
- Produces: 自动化回归证据、用户发起的新 Run 审计、独立里程碑 commit 状态。

- [ ] **Step 1: 运行聚焦 Python 回归**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python test_research_config.py
python test_realtime_collector_v2.py
python test_realtime_scheduler.py
python test_provider_clients.py
python test_research_m2_e2e.py
python test_panel_builder.py
python test_research_pipeline_contract.py
python test_research_worker.py
python test_research_progress.py
python test_research_m3_e2e.py
python test_response_service.py
python test_research_repository.py
```

Expected: 全部 PASS。若失败，先判断是本计划回归还是既有脏工作树污染；不得修改无关文件来“消绿”。

`test_provider_clients.py` 必须继续证明单次 timeout 使用既有重试、重试耗尽后产出 `provider_unavailable`；`test_research_worker.py` 必须继续证明 `cancelled` 使用取消状态机，不被新技术失败码覆盖。

- [ ] **Step 2: 运行 API/前端聚焦回归**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python test_study_api.py
python test_research_progress_api.py
python test_research_read_api.py

Set-Location "D:\market pilot\realtime-pipeline.local"
npm.cmd test
npm.cmd run build
```

Expected:

- API/DTO 安全字段测试通过；
- frontend tests 与 build 通过；
- 不新增 Provider 名称、关键词、Candidate Funnel 或内部错误对象到公开 DTO。

- [ ] **Step 3: 验证 Git 边界**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local"
git diff --check 7bf2b27fa42fb1b01bf740a745c2a60ebc2bd836..HEAD
git log --oneline --decorate 7bf2b27fa42fb1b01bf740a745c2a60ebc2bd836..HEAD
git status --short --untracked-files=all
```

Expected:

- 本计划 commits 只包含计划列出的文件；
- staged 区为空；
- 原有 13 个 tracked、14 个 untracked 文件仍被保留，除非某文件已明确进入本计划并由逐文件 diff 证明仅包含本任务改动。

- [ ] **Step 4: 重启本地服务并验证进程**

只停止当前 worktree 的已知 API/Worker/Frontend PID；不得按端口模糊杀死其他项目进程。复用本 Session 已验证的 ignored runtime launcher，不读取或输出其中的本地凭据：

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python .local\manual_runtime.py api

Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python .local\manual_runtime.py worker

Set-Location "D:\market pilot\realtime-pipeline.local"
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

launcher 必须让 API 与 Worker 使用 `collector\config\realtime_pipeline.v2.json`。验证：

- `127.0.0.1:5173` 正常监听；
- `127.0.0.1:8001/api/health` 返回 200；
- Worker 使用 `realtime-pipeline-v2-candidate-2`；
- 旧 candidate-1 Run 不被领取。

- [ ] **Step 5: 由用户从 UI 发起一个新真实 Run**

自动化代理不得代替用户创建真实 Provider Run。用户提交后，记录新 Run ID，并只读监控：

- Query Planner 仍生成最多 5 个短关键词；
- 一个 `search_posts=invalid_response/content_unavailable` 时会继续其他方向；
- 一个 `fetch_post` 失败时会继续其他帖子；
- 一个 `fetch_comments` 失败时终结该帖分页并继续；
- Panel 只包含同 Run Study Persona Profile；
- `selection_reason` 不出现 `platform_library_reuse`；
- Panel 人数为本 Run 实际合法人数，达到 200 即停止；
- 0 Persona 时 building_panel 失败、collect_viewpoints waiting；
- 0 Persona 时 `panel_relevance=0`、`persona_response=0`；
- 有合法 Persona 时回答数不超过 frozen Panel `actual_size`。

若真实 Run 暴露新故障，先冻结/备份并审计，不直接修改活跃数据库。

- [ ] **Step 6: 完成里程碑核验**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local"
git status --short --untracked-files=all
git log -5 --oneline --decorate
```

汇报：

- 完整 HEAD；
- 每个 RED→GREEN 测试的命令与结果；
- 前端/API/Worker 状态；
- 新 Run 的 Steps、Provider Calls、Candidate Funnel、Study Profiles、Panel、Responses；
- 自动化验证、浏览器人工验证与真实 Provider 验证分别标记；
- 未完成项不得包装为完成。

本 Session 不启动独立子代理审查。里程碑完成并经用户确认后，再创建独立审查 Session，对 Tasks 1-4 commits 做 P1/P2 审查。
