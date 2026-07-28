# Realtime Persona Provider Classification Regression Implementation Plan

> **执行方式：** 当前 Session 内联执行；严格使用 TDD，里程碑完成后再开独立审查 Session。

**Goal:** 修复 TikHub 请求分类盲区和 collecting Handler 的异常旁路，使单资源内容失败
继续采集、真实 Run-level 故障稳定记录为 `collection_technical_failure`。

**Design Spec:** `docs/superpowers/specs/2026-07-28-realtime-persona-provider-classification-regression-design.md`

**Tech Stack:** Python 3、httpx、SQLite、unittest、Git

## 全局约束

- Worktree 固定为 `D:\market pilot\realtime-pipeline.local`。
- 分支固定为 `codex/realtime-persona-pipeline`。
- 基线 HEAD 为 `c80e5681a309772b9660e0f86404b2e27ffb55b7`。
- 保留开工时已有的 13 个 tracked 修改与 14 个 untracked 文件。
- 禁止 reset、clean、checkout 覆盖、`git add -A` 和无关格式化。
- 自动测试不得调用真实 TikHub/DeepSeek，不读取或修改冻结数据库。
- 只暂存本计划实际修改的文件。

## Task 1：RED — Provider 分类与重试

**Files:**

- Modify: `collector/test_provider_clients.py`

1. 将 TikHub `400/422` 的现有断言从 `unknown` 改为 `invalid_response`，并验证：
   - 不重试；
   - Provider Call/ledger 记录 `invalid_response`；
   - 不泄露 API key。
2. 增加 `httpx.RemoteProtocolError` 后接成功 fixture 的测试，验证：
   - 第一次 ledger 为 retryable `provider_unavailable`；
   - 第二次请求成功；
   - 同一 idempotency key 最终只有一个成功 Provider Call。
3. 先运行精确测试，确认新断言在生产代码未改前失败：

```powershell
python -m unittest `
  test_provider_clients.ProviderClientTests.test_timeout_and_connect_error_retry_but_auth_quota_and_bad_json_do_not
```

## Task 2：GREEN — Provider 最小实现

**Files:**

- Modify: `collector/research/rednote_client.py`
- Modify: `collector/research/errors.py`

1. 在 REDnote `_get.send()` 中仅对 TikHub `400/422` 抛出非重试
   `invalid_response`。
2. 在 `ProviderError.from_exception()` 中：
   - timeout 保持优先分类；
   - 其余 `httpx.TransportError` 映射为 retryable
     `provider_unavailable`。
3. 运行 Task 1 精确测试与完整 `collector/test_provider_clients.py`。

## Task 3：RED — collecting 异常旁路

**Files:**

- Modify: `collector/test_research_m2_e2e.py`

1. 使用已有 `CheckpointThenRetryCollector` 构造：
   - Collector 先保存最新 checkpoint；
   - 随后重新抛出 `ProviderError`。
2. 断言当前实现失败于以下预期：
   - Handler 抛出 `StepFailure`；
   - `public_code=collection_technical_failure`；
   - 携带的是 Repository 中最新 durable envelope；
   - screening step 不存在。
3. 运行新增精确测试并保存 RED 证据。

## Task 4：GREEN — Handler 稳定领域边界

**Files:**

- Modify: `collector/research/handlers.py`

1. 在 `collector.collect()` 调用边界捕获 `ProviderError`。
2. 从 Repository 读取 collecting step 的最新 checkpoint。
3. 用 `_restore_envelope()` 严格校验 durable envelope。
4. 仅当 durable collection checkpoint 为 `technical_failure` 时抛出
   `StepFailure("collection_technical_failure", durable_envelope)`。
5. 运行新增精确测试与完整 `collector/test_research_m2_e2e.py`。

## Task 5：聚焦回归

运行：

```powershell
python test_provider_clients.py
python test_realtime_collector_v2.py
python test_research_m2_e2e.py
python test_research_pipeline_contract.py
python test_research_worker.py
```

验证：

- 单资源内容失败仍为 operation-local；
- 鉴权、配额与重试耗尽仍为 Run-level；
- checkpoint 恢复与 Worker 状态机无回退；
- 所有调用均为 mock/本地临时数据库。

## Task 6：完整回归、提交与本地重启

1. 运行当前仓库既有完整无外部调用回归清单。
2. 运行 `git diff --check`。
3. 只暂存本计划代码文件：

```powershell
git add -- `
  collector/research/errors.py `
  collector/research/rednote_client.py `
  collector/research/handlers.py `
  collector/test_provider_clients.py `
  collector/test_research_m2_e2e.py
```

4. 运行 `git diff --cached --check` 并提交独立里程碑：

```powershell
git commit -m "fix(research): classify provider collection failures"
```

5. 精确识别当前 worktree 的 API/Worker 进程，重启两者加载新代码；不主动关闭
   浏览器或前端。
6. 不自动发起真实 Run。由用户从 UI 新建 Run，历史失败 Run 不恢复。
