# Realtime Persona State-Machine Final Closure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不调用真实 TikHub/DeepSeek、不读取冻结数据库的前提下，闭合 soft-paused comments 恢复、评论页真实 Persona 收益结算和 canonical work 引用校验三条状态机链路。

**Architecture:** 保留 outer collecting envelope v3 与 inner checkpoint v4。新增无副作用的 canonical work key/graph 校验模块，由 Checkpoint、Scheduler 和 Collector 共同调用；Collector 只在一页评论的全部 Candidate 达到终态后结算该页，并在同一 checkpoint 推进中决定下一页；恢复链路继续使用现有事务 CAS。

**Tech Stack:** Python 3、`unittest`、FastAPI 项目现有 repository/checkpoint DTO、SQLite 临时测试库；所有 Provider/Model 均使用现有 fake，不启动服务。

## Global Constraints

- 实施 Worktree 固定为 `D:\market pilot\realtime-pipeline.local`，分支固定为 `codex/realtime-persona-pipeline`。
- 计划基线为子 SPEC 提交 `5b8d81f882ec4ba7405bd397ac4884246d5cbe52`；开始实施时再次记录完整 HEAD 和工作区状态。
- 不 `reset`、不 `clean`、不覆盖现有 tracked/untracked 修改，不格式化无关文件，不使用 `git add -A`。
- 每个任务只显式暂存其文件，并生成一个独立里程碑 commit。
- 全程不调用真实 TikHub/DeepSeek，不读取或修改活跃/冻结研究数据库，不启动新的真实 Run。
- TDD 顺序固定为 RED（新增测试并确认按预期失败）→ GREEN（最小实现）→ 聚焦回归 → commit。
- 达到 200 个唯一有效 Persona 后立即停止，不再为未处理 Candidate 发起 Provider 调用。
- 旧的已完成 Run 保持可读；旧的未完成 checkpoint 若缺少新来源字段或存在矛盾引用，必须 fail closed，不自动猜测或修复。
- 本计划按用户已选的“当前 Session 内联执行”方式实施；里程碑全部完成后再开独立只读审查 Session。

## File Map

### New files

- `collector/research/work_keys.py`：唯一 canonical work key parser、结构化引用 DTO 与 checkpoint work graph 交叉校验。
- `collector/test_realtime_work_keys.py`：parser 与 graph validator 的纯单元测试。

### Modified files

- `collector/research/collector_service.py`：接入统一校验；同步 soft-paused failure 状态；持久化 Candidate 来源；实现页级结算。
- `collector/research/scheduler.py`：选取工作前校验 graph；使用结构化引用替代分散字符串拆分。
- `collector/research/recovery.py`：恢复时定位并校验唯一 blocked work，保持原 comments page/cursor。
- `collector/test_realtime_collector_v2.py`：恢复、页结算、200 人停止、Provider 调用前 fail-closed 的契约测试。
- `collector/test_realtime_scheduler.py`：Candidate pending 活跃性、损坏 work 不可调度的测试。
- `collector/test_internal_study_recovery.py`：comments action-required 同页、同 cursor、CAS 恢复测试。
- `collector/test_panel_builder.py`：Panel 对损坏 checkpoint fail closed 的回归测试。
- `collector/test_research_worker.py`：Worker 将损坏 checkpoint 归类为内部失败而非证据耗尽的回归测试。

---

## Task 1: 建立唯一 canonical work key parser

**Files:**

- Create: `collector/research/work_keys.py`
- Create: `collector/test_realtime_work_keys.py`

- [ ] **Step 1: 写 parser 的失败测试**

在 `collector/test_realtime_work_keys.py` 新增以下完整测试骨架：

```python
import unittest

from research.work_keys import WorkReference, parse_work_key, safe_fragment


class WorkKeyTests(unittest.TestCase):
    def test_parses_every_supported_work_family(self):
        cases = {
            "search:d1:0": WorkReference(
                kind="search", direction_id="d1", page_no=0
            ),
            "post:d1:p:with:colon": WorkReference(
                kind="post", direction_id="d1", post_id="p:with:colon"
            ),
            "comments:d1:p:with:colon:4": WorkReference(
                kind="comments",
                direction_id="d1",
                post_id="p:with:colon",
                page_no=4,
            ),
            "candidate-profile:ca978112ca1bbdcafac2:2": WorkReference(
                kind="candidate_profile",
                account_fragment="ca978112ca1bbdcafac2",
                sequence=2,
            ),
            "direction-expansion:3": WorkReference(
                kind="direction_expansion", expansion_round=3
            ),
        }
        for work_id, expected in cases.items():
            with self.subTest(work_id=work_id):
                self.assertEqual(parse_work_key(work_id), expected)

    def test_safe_fragment_preserves_existing_call_key_identity(self):
        self.assertEqual(safe_fragment("a"), "ca978112ca1bbdcafac2")

    def test_rejects_noncanonical_or_ambiguous_keys(self):
        invalid = (
            "search:d1:-1",
            "search::0",
            "search:d1:00",
            "post:d1:",
            "comments:d1:p:-1",
            "comments:d1:p:00",
            "candidate-profile::1",
            "candidate-profile:abc:1",
            "candidate-profile:abc:0",
            "candidate-profile:abc:01",
            "direction-expansion:0",
            "direction-expansion:01",
            "unknown:d1:0",
        )
        for work_id in invalid:
            with self.subTest(work_id=work_id):
                with self.assertRaises(ValueError):
                    parse_work_key(work_id)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: 运行测试，确认 RED**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python test_realtime_work_keys.py
```

Expected: 以 `ModuleNotFoundError: No module named 'research.work_keys'` 失败。

- [ ] **Step 3: 实现最小 parser**

在 `collector/research/work_keys.py` 创建无副作用实现，核心公开 API 固定为：

```python
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Literal


WorkKind = Literal[
    "search",
    "post",
    "comments",
    "candidate_profile",
    "direction_expansion",
]


@dataclass(frozen=True)
class WorkReference:
    kind: WorkKind
    direction_id: str | None = None
    post_id: str | None = None
    page_no: int | None = None
    account_fragment: str | None = None
    sequence: int | None = None
    expansion_round: int | None = None


def safe_fragment(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:20]


def _canonical_integer(value: str, *, minimum: int) -> int:
    if re.fullmatch(r"0|[1-9][0-9]*", value) is None:
        raise ValueError("work key integer is not canonical")
    parsed = int(value)
    if parsed < minimum:
        raise ValueError("work key integer is below its minimum")
    return parsed


def parse_work_key(work_id: str) -> WorkReference:
    if not isinstance(work_id, str) or not work_id:
        raise ValueError("work key must be a non-empty string")
    family = work_id.split(":", 1)[0]
    if family == "search":
        parts = work_id.split(":")
        if len(parts) != 3 or not parts[1]:
            raise ValueError("search work key is invalid")
        return WorkReference(
            kind="search",
            direction_id=parts[1],
            page_no=_canonical_integer(parts[2], minimum=0),
        )
    if family == "post":
        parts = work_id.split(":", 2)
        if len(parts) != 3 or not parts[1] or not parts[2]:
            raise ValueError("post work key is invalid")
        return WorkReference(
            kind="post", direction_id=parts[1], post_id=parts[2]
        )
    if family == "comments":
        parts = work_id.split(":", 2)
        if len(parts) != 3 or not parts[1] or ":" not in parts[2]:
            raise ValueError("comments work key is invalid")
        post_id, page_text = parts[2].rsplit(":", 1)
        if not post_id:
            raise ValueError("comments post reference is empty")
        return WorkReference(
            kind="comments",
            direction_id=parts[1],
            post_id=post_id,
            page_no=_canonical_integer(page_text, minimum=0),
        )
    if family == "candidate-profile":
        parts = work_id.split(":")
        if (
            len(parts) != 3
            or re.fullmatch(r"[0-9a-f]{20}", parts[1]) is None
        ):
            raise ValueError("candidate profile work key is invalid")
        return WorkReference(
            kind="candidate_profile",
            account_fragment=parts[1],
            sequence=_canonical_integer(parts[2], minimum=1),
        )
    if family == "direction-expansion":
        parts = work_id.split(":")
        if len(parts) != 2:
            raise ValueError("direction expansion work key is invalid")
        return WorkReference(
            kind="direction_expansion",
            expansion_round=_canonical_integer(parts[1], minimum=1),
        )
    raise ValueError("work key family is unsupported")
```

从 `collector_service.py` 删除本地 `_safe_fragment()`，改用 `from .work_keys import safe_fragment as _safe_fragment`，保留全部调用点和生成值不变，确保 work/call identity 不漂移。

- [ ] **Step 4: 运行 GREEN 与旧调用身份回归**

Run:

```powershell
python test_realtime_work_keys.py
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_candidate_profile_transient_resumes_without_repaying_tikhub -v
```

Expected: 两条命令均退出码 0。

- [ ] **Step 5: 显式暂存并提交 Task 1**

```powershell
git add -- collector/research/work_keys.py collector/test_realtime_work_keys.py collector/research/collector_service.py
git diff --cached --check
git commit -m "feat(research): parse canonical work keys"
```

---

## Task 2: 修复 soft-paused comments 的 failure/recovery 迁移

**Files:**

- Modify: `collector/research/collector_service.py`
- Modify: `collector/research/recovery.py`
- Modify: `collector/test_realtime_collector_v2.py`
- Modify: `collector/test_internal_study_recovery.py`

- [ ] **Step 1: 写 transient、circuit cooling 与 global failure 的失败测试**

在 `RealtimeCollectorV2ContractTests` 中基于现有 `_comment_resume_state()` fixture 增加三个测试，明确断言：

```python
def _assert_resumable_comment_failure(
    self, checkpoint, work_id, expected_status, expected_failure
):
    work = checkpoint["work_unit_state"][work_id]
    self.assertEqual(work["status"], expected_status)
    self.assertEqual(work["last_safe_failure_class"], expected_failure)
    direction_id = parse_work_key(work_id).direction_id
    self.assertIsNotNone(direction_id)
    history = {
        item["direction_id"]: item
        for item in checkpoint["direction_history"]
    }
    self.assertEqual(history[direction_id]["status"], "active")
```

每个测试还必须保存后再执行 `CollectionCheckpoint.from_dict(checkpoint)`，并断言：

- transient/circuit：同一 comments work 变为 `cooling_down`，page/cursor 不变；
- global：同一 comments work 变为 `ready` 且 `global_external_failure`，page/cursor/retry cycle 不变；
- 三种路径对应 direction history 均为 `active`。

- [ ] **Step 2: 写内部恢复保持同页与 CAS token 的失败测试**

在 `collector/test_internal_study_recovery.py` 增加一个 canonical comments envelope。调用 `prepare_action_required_resume()` 后断言：

```python
self.assertEqual(
    tuple(resumed["collection_checkpoint"]["work_unit_state"]),
    tuple(original["collection_checkpoint"]["work_unit_state"]),
)
self.assertEqual(
    resumed["collection_checkpoint"]["post_state"]["p1"][
        "comment_cursor"
    ],
    "cursor-4",
)
self.assertEqual(resumed_work["retry_cycle"], original_cycle + 1)
self.assertEqual(resumed_work["status"], "ready")
self.assertIsNone(resumed_work["last_safe_failure_class"])
```

服务级测试继续断言 repository 收到 snapshot 中原始 `action_required_code`、`step_error_code` 和 `checkpoint_json`，不得用恢复后的值充当 CAS token。

- [ ] **Step 3: 运行测试，确认 RED 是当前 checkpoint 非法**

Run:

```powershell
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_soft_paused_comment_transient_failure_reactivates_direction -v
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_soft_paused_comment_global_failure_is_resumable -v
python -m unittest test_internal_study_recovery.InternalStudyRecoveryTests.test_comment_resume_preserves_page_cursor_and_cas_identity -v
```

Expected: Collector 测试以 `ValueError: soft-paused direction state is invalid` 或状态断言失败；恢复测试因缺少合法迁移失败。

- [ ] **Step 4: 实现单一 reactivation helper 并覆盖三条失败路径**

在 `RealtimeCollectorService` 中加入：

```python
@staticmethod
def _reactivate_v4_direction(state, direction_id):
    if direction_id is None:
        return
    direction = next(
        item
        for item in state["direction_history"]
        if item["direction_id"] == direction_id
    )
    direction["status"] = "active"
```

在以下分支保存 checkpoint 前调用它：

1. `authorize_circuit_probe()` 返回未授权、work 进入 cooling；
2. transient `ProviderError`、work 进入 cooling；
3. global external `ProviderError`、work 重置为 ready 并返回 `action_required`。

`direction_id` 必须来自 Task 1 的 `parse_work_key()` 或后续统一 work reference；不得再次新增字符串拆分逻辑。global 分支同时执行：

```python
work.update(
    {
        "status": "ready",
        "next_retry_at": None,
        "last_safe_failure_class": "global_external_failure",
    }
)
```

内部恢复只改变唯一 blocked work 的 `retry_cycle/status/failure`，不创建新 work、不推进 comment page、不改 cursor。

- [ ] **Step 5: 运行聚焦回归**

```powershell
python test_internal_study_recovery.py
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_candidate_profile_transient_resumes_without_repaying_tikhub -v
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_checkpoint_v4_accepts_soft_paused_comments_only -v
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_soft_paused_comment_transient_failure_reactivates_direction -v
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_soft_paused_comment_global_failure_is_resumable -v
```

Expected: 全部退出码 0；fake Provider 的 call key 仍指向原 work/page，未出现新的搜索或评论页调用。

- [ ] **Step 6: 显式暂存并提交 Task 2**

```powershell
git add -- collector/research/collector_service.py collector/research/recovery.py collector/test_realtime_collector_v2.py collector/test_internal_study_recovery.py
git diff --cached --check
git commit -m "fix(research): persist resumed comment failures"
```

---

## Task 3: 用最终入选的唯一 Persona 结算评论页

**Files:**

- Modify: `collector/research/collector_service.py`
- Modify: `collector/research/scheduler.py`
- Modify: `collector/test_realtime_collector_v2.py`
- Modify: `collector/test_realtime_scheduler.py`

- [ ] **Step 1: 写来源字段与翻页屏障的失败测试**

在 `collector/test_realtime_collector_v2.py` 增加测试，使用一页 3 个评论 Candidate：第一个 accepted、新增唯一 Persona；第二个 rejected；第三个与已入选账号重复。首次 comments work 完成后、profile work 尚未全部终态时断言：

```python
self.assertEqual(post_state["last_page_gain"], 0)
self.assertNotIn("comments:d1:p1:1", checkpoint["work_unit_state"])
self.assertEqual(
    {
        pending["source_kind"]
        for pending in pending_profiles(checkpoint)
    },
    {"comment_page"},
)
self.assertEqual(
    {
        pending["comment_page_no"]
        for pending in pending_profiles(checkpoint)
    },
    {0},
)
```

全部 profile 终态后断言：

```python
self.assertEqual(post_state["last_page_gain"], 1)
self.assertEqual(post_state["usable_unique_personas"], 1)
self.assertIn("comments:d1:p1:1", checkpoint["work_unit_state"])
```

另加 author 来源测试，要求 `source_kind == "post_author"`、`comment_page_no is None`；作者成功入 Panel/方向计数，但不增加 `last_page_gain`。

- [ ] **Step 2: 写 rejected/ambiguous/content failure 的零收益测试**

构造一页所有 Candidate 分别进入 rejected、`CandidateProfileFailure` 和 `ProviderError("invalid_response", False, "invalid_response")`，断言：

- 三者 pending 均被终态清除；
- `last_page_gain == 0`；
- 下一 comments work 被创建后立即标记 `exhausted`，不会被 Scheduler 执行；
- transient/global Candidate 不清除 pending、不结算页面、不创建下一页。

- [ ] **Step 3: 写 200 人立即停止与 Candidate 活跃方向测试**

在 Collector 测试中把 `provisional_persona_ids` 预置为 199，第一个评论 Candidate 入选成为第 200 人；断言后续 Candidate profiler 未被调用、没有下一 comments work，最终动作是 `TargetReached`。

在 Scheduler 测试中构造没有 ready comments、只有来源为 `d1` 的 ready candidate-profile work，断言 `d1` 仍是 active immediate work，不能被写为 exhausted，也不能释放给 expansion 覆盖。

- [ ] **Step 4: 运行测试，确认 RED**

```powershell
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_comment_page_waits_for_terminal_profiles_and_counts_actual_gain -v
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_profile_content_failures_settle_comment_page_at_zero_gain -v
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_target_200_cancels_remaining_page_profiles -v
python -m unittest test_realtime_scheduler.RealtimeSchedulerTests.test_pending_comment_profile_keeps_direction_active -v
```

Expected: 当前实现因 `last_page_gain = queued`、立即创建下一页、pending 缺少来源或方向被过早耗尽而失败。

- [ ] **Step 5: 持久化 Candidate 来源**

扩展 `_queue_v4_profile_candidates()` 的必填参数：

```python
def _queue_v4_profile_candidates(
    self,
    ctx,
    state,
    direction_id,
    post_id,
    candidates,
    *,
    source_kind,
    comment_page_no,
    target=None,
) -> int:
```

写入 pending：

```python
"source_kind": source_kind,
"comment_page_no": comment_page_no,
```

调用约束固定为：

- `_execute_v4_post()`：`source_kind="post_author"`、`comment_page_no=None`；
- `_collect_v4_comment_page()`：`source_kind="comment_page"`、`comment_page_no=page_no`。

- [ ] **Step 6: 实现同一 checkpoint 内的 page settlement**

新增三个窄 helper，职责不得混合 Provider 调用：

```python
def _pending_v4_comment_profiles(
    state, direction_id, post_id, page_no
):
    return [
        profile_state["pending_profile"]
        for profile_state in state["candidate_profile_state"].values()
        if isinstance(profile_state.get("pending_profile"), dict)
        and profile_state["pending_profile"]["source_kind"]
        == "comment_page"
        and profile_state["pending_profile"]["direction_id"]
        == direction_id
        and profile_state["pending_profile"]["post_id"] == post_id
        and profile_state["pending_profile"]["comment_page_no"]
        == page_no
    ]
```

`_settle_v4_profile()` 必须按以下顺序修改同一个内存 checkpoint：

1. 若来源为 `comment_page`，仅把本次实际 `gained`（0 或 1）加到 `last_page_gain`；
2. 将 `gained` 加到对应 post 的 `usable_unique_personas`；
3. 移除当前 `pending_profile`；
4. 若同页仍有 pending，立即返回；
5. 若已达 target，立即返回且不创建新 work；
6. 否则调用 `_finalize_v4_comment_page()`。

`_finalize_v4_comment_page()` 只创建当前 `post_state["comment_pages"]` 对应的下一 work，然后复用 `_refresh_v4_comment_work_status()` 得到唯一分支：`exhausted`、`soft_paused` 或 `ready`。

`_collect_v4_comment_page()` 在持久化页信息后固定执行：

```python
post_state["comment_pages"] += 1
state["comment_page_count"] += 1
post_state["comment_cursor"] = page.cursor if page.has_more else None
post_state["has_more"] = bool(page.has_more)
post_state["last_page_gain"] = 0
```

它不再把 `queued` 写成收益；若 `queued == 0`，直接用收益 0 结算；否则等待 profile work。

Candidate 的 `CandidateProfileFailure`、deterministic reject、重复 Persona 与 content failure 都调用 `_settle_v4_profile(ctx, state, work_id, gained=0, target=target)`；transient/global 分支不调用结算。accepted 路径只使用 `credit_usable_account()` 之后计算出的真实方向增量作为 `gained`。

- [ ] **Step 7: 让 candidate-profile work 归属于来源方向**

修改 `_v4_work_direction_id()` / `_v4_work_belongs_to_direction()`，对 `candidate_profile` 从唯一 pending payload 读取 direction，不从 account fragment 猜测。`_refresh_v4_direction_status()` 因此在页面等待 profile 期间保持 direction `active`。

- [ ] **Step 8: 运行 Task 3 聚焦回归**

```powershell
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_comment_page_waits_for_terminal_profiles_and_counts_actual_gain -v
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_profile_content_failures_settle_comment_page_at_zero_gain -v
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_target_200_cancels_remaining_page_profiles -v
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_resumed_soft_pause_fetches_exactly_one_zero_gain_page -v
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_panel_target_cancels_unsent_candidate_profile_batches -v
python test_realtime_scheduler.py
```

Expected: 全部退出码 0；Provider fake 证明同一评论页只抓一次、下页在结算前零调用、达到 200 后零新增调用。

- [ ] **Step 9: 显式暂存并提交 Task 3**

```powershell
git add -- collector/research/collector_service.py collector/research/scheduler.py collector/test_realtime_collector_v2.py collector/test_realtime_scheduler.py
git diff --cached --check
git commit -m "fix(research): settle actual comment page gain"
```

---

## Task 4: 对完整 work graph 做 fail-closed 交叉校验

**Files:**

- Modify: `collector/research/work_keys.py`
- Modify: `collector/research/collector_service.py`
- Modify: `collector/research/scheduler.py`
- Modify: `collector/test_realtime_work_keys.py`
- Modify: `collector/test_realtime_collector_v2.py`
- Modify: `collector/test_realtime_scheduler.py`

- [ ] **Step 1: 写 graph corruption 矩阵测试**

在 `collector/test_realtime_work_keys.py` 基于最小合法 v4 state 增加表驱动测试。每个 mutation 都必须使 `validate_work_graph(state)` 抛 `ValueError`：

```python
mutations = (
    "kind_mismatch",
    "missing_direction",
    "missing_post",
    "post_owned_by_other_direction",
    "comment_page_ahead_of_cursor",
    "comment_page_behind_without_terminal_status",
    "candidate_without_pending_payload",
    "duplicate_pending_work",
    "candidate_fragment_mismatch",
    "comment_source_without_page",
    "author_source_with_page",
    "expansion_round_mismatch",
    "active_direction_without_immediate_work",
    "soft_paused_direction_without_soft_work",
)
```

同时添加两个合法样本：

- comments 页已完成、同页 candidate-profile pending，direction active；
- source 已耗尽、comments work soft-paused，direction soft-paused。

- [ ] **Step 2: 写“Provider 调用前失败”的 Collector 测试**

构造 `comments:d1:ghost-post:0` 和 kind/key mismatch 两个 checkpoint，调用执行入口，断言：

```python
with self.assertRaises(ValueError):
    service.collect(context)
self.assertEqual(rednote.calls, [])
self.assertEqual(profile_service.calls, [])
```

该测试必须让 fake circuit/proxy 可记录调用，以证明校验发生在 `authorize_circuit_probe()` 和 `_provider_direction_call()` 之前。

- [ ] **Step 3: 运行测试，确认 RED**

```powershell
python test_realtime_work_keys.py
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_corrupt_work_graph_fails_before_provider_call -v
python -m unittest test_realtime_scheduler.RealtimeSchedulerTests.test_scheduler_rejects_ghost_work_reference -v
```

Expected: parser 测试仍通过；graph/Collector/Scheduler 新测试因缺少统一交叉校验而失败。

- [ ] **Step 4: 实现共享 `validate_work_graph()`**

在 `collector/research/work_keys.py` 增加：

```python
def validate_work_graph(state: dict) -> dict[str, WorkReference]:
    references = {
        work_id: parse_work_key(work_id)
        for work_id in state["work_unit_state"]
    }
    return references
```

在返回前逐项执行以下精确约束：

1. `WorkReference.kind == work["kind"]`；
2. search/post/comments direction 必须存在；
3. post/comments post 必须存在且 `post_state[post_id]["direction_id"]` 匹配；
4. comments page 与 `comment_pages`、work status、当前 cursor 关系合法；
5. 每个非终态 candidate-profile work 恰有一个 pending，每个 pending 恰有一个 work；
6. `safe_fragment(account_id)` 与 key 的 account fragment 相同；
7. pending 的 direction/post 存在且匹配 source；
8. `post_author` 必须 page 为 `None`，`comment_page` 必须 page 为非负整数且与已抓页对应；
9. direction-expansion round 与 `state["expansion_round"]` 的合法当前/下一轮关系一致；
10. active direction 至少存在一个 ready/cooling candidate/search/post/comments work；
11. soft-paused direction 只允许对应 soft-paused comments work，且搜索来源已耗尽。

错误消息使用稳定的类别文本，例如 `"candidate work has no unique pending payload"`，测试只匹配类别，不依赖 dict 顺序。

- [ ] **Step 5: 三个消费者统一接入**

- `CollectionCheckpoint._validate_v4_state()`：完成现有字段类型检查后调用 `validate_work_graph(self.to_dict())`，删除重复的 work key 字符串拆分验证；
- `select_next_action()`：进入 target/ready/cooling/soft 排序前调用 `validate_work_graph(state)`，排序使用返回的 `WorkReference`；
- `_execute_v4_work()`：第一行逻辑调用 `validate_work_graph(state)` 并取当前 reference，再据 `reference.kind` 决定 provider；该动作必须先于 circuit 授权和任何 Provider/Model 调用。

执行器内 search/post/comments 的 direction/post/page 读取改用 `WorkReference`，但 Provider call key 文本与 retry cycle 保持不变。

- [ ] **Step 6: 运行 canonical 聚焦回归**

```powershell
python test_realtime_work_keys.py
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_checkpoint_v4_round_trips_work_units_circuit_and_direction_history -v
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_checkpoint_v4_rejects_orphan_history_and_duplicate_normalized_keyword -v
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_checkpoint_v4_rejects_active_direction_without_immediate_work -v
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2ContractTests.test_corrupt_work_graph_fails_before_provider_call -v
python test_realtime_scheduler.py
```

Expected: 全部退出码 0，损坏 graph 的 fake Provider 调用计数保持 0。

- [ ] **Step 7: 显式暂存并提交 Task 4**

```powershell
git add -- collector/research/work_keys.py collector/research/collector_service.py collector/research/scheduler.py collector/test_realtime_work_keys.py collector/test_realtime_collector_v2.py collector/test_realtime_scheduler.py
git diff --cached --check
git commit -m "fix(research): reject noncanonical work references"
```

---

## Task 5: 锁住 Recovery、Panel 与 Worker 的消费边界

**Files:**

- Modify: `collector/research/recovery.py`
- Modify: `collector/test_internal_study_recovery.py`
- Modify: `collector/test_panel_builder.py`
- Modify: `collector/test_research_worker.py`

- [ ] **Step 1: 写三个消费端失败测试**

1. Recovery：snapshot 中 global blocked comments 引用 ghost post 时，`prepare_action_required_resume()` 抛 `ValueError`，repository commit 未调用。
2. Panel：checkpoint 存在重复 pending 或不匹配 comment page 时，PanelBuilder 在冻结快照前抛错，Panel/response/report 写入计数均为 0。
3. Worker：collecting checkpoint graph 损坏时，Run 进入 `internal_failure`/现有内部失败路径；不得被转写成 `evidence_exhausted`、`no_valid_persona` 或 report-ready。

- [ ] **Step 2: 运行测试，确认 RED**

```powershell
python -m unittest test_internal_study_recovery.InternalStudyRecoveryTests.test_recovery_rejects_ghost_blocked_comment_before_commit -v
python -m unittest test_panel_builder.PanelBuilderTests.test_panel_rejects_noncanonical_candidate_pending_graph -v
python -m unittest test_research_worker.ResearchWorkerTests.test_corrupt_collecting_graph_is_internal_failure -v
```

Expected: 至少一个消费者在当前边界接受损坏状态或给出错误终止分类，测试失败。

- [ ] **Step 3: 只做最小边界接入**

- Recovery 继续通过 `CollectionCheckpoint.from_dict()` 获取已校验 checkpoint，并按 work ID 定位唯一 global blocked work；不得仅按 failure class 取无 ID 的 dict value。
- PanelBuilder 继续使用 checkpoint DTO 作为冻结前门禁，不复制 graph 校验代码。
- Worker 捕获 checkpoint/graph 的 `ValueError` 时走现有内部失败处理，不将其转换为证据耗尽。

恢复选择 blocked work 的结构固定为：

```python
blocked = [
    (work_id, work)
    for work_id, work in checkpoint_payload["work_unit_state"].items()
    if work["last_safe_failure_class"] == "global_external_failure"
]
if len(blocked) != 1:
    raise ValueError(
        "action-required checkpoint needs one blocked work unit"
    )
blocked_work_id, work = blocked[0]
```

`blocked_work_id` 用于测试和审计，不改变现有 public envelope schema。

- [ ] **Step 4: 运行消费端与状态机聚焦回归**

```powershell
python test_internal_study_recovery.py
python test_panel_builder.py
python test_research_worker.py
python test_realtime_collector_v2.py
python test_realtime_scheduler.py
python test_realtime_work_keys.py
```

Expected: 全部命令退出码 0；所有测试使用 fake 或临时数据库，无外部调用。

- [ ] **Step 5: 显式暂存并提交 Task 5**

```powershell
git add -- collector/research/recovery.py collector/test_internal_study_recovery.py collector/test_panel_builder.py collector/test_research_worker.py
git diff --cached --check
git commit -m "test(research): lock state-machine consumer boundaries"
```

---

## Task 6: 聚焦回归、变更边界核对与独立复审门禁

**Files:**

- Verify only; do not modify production files during this task.

- [ ] **Step 1: 记录最终 Git 边界**

```powershell
git branch --show-current
git rev-parse HEAD
git status --short --untracked-files=all
git log --oneline 5b8d81f..HEAD
git diff --stat 5b8d81f..HEAD
git diff --check 5b8d81f..HEAD
```

Expected: 分支正确；只出现计划明确列出的里程碑 commits；原有脏文件仍原样存在；`git diff --check` 退出码 0。

- [ ] **Step 2: 运行无外部调用的最终聚焦回归**

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python test_realtime_work_keys.py
python test_realtime_scheduler.py
python test_realtime_resilience.py
python test_realtime_collector_v2.py
python test_internal_study_recovery.py
python test_panel_builder.py
python test_research_worker.py
python test_realtime_pipeline_acceptance.py
```

Expected: 所有列出的脚本退出码 0。若仓库既有无关失败出现，必须逐项证明 BASE/HEAD 同样失败并单独报告，不能把聚焦集合描述为“全量 suite 全绿”。

- [ ] **Step 3: 对抗性自检**

逐项回答并附测试证据：

- soft-paused comments 的 circuit/transient/global 分支是否都能保存并重载？
- action-required 是否仍恢复原 work、原 page、原 cursor，并开始新 retry cycle？
- queued/rejected/ambiguous/重复/技术失败是否都不会虚增 `last_page_gain`？
- 页面仍有 pending 时是否绝无下一页 Provider 调用？
- 第 200 个 Persona 入选后是否绝无后续 Provider 调用？
- author Persona 是否能入选但不计入评论页收益？
- candidate-profile 是否始终维持来源 direction 的 active 状态？
- 损坏 work/pending/post/page/round 是否在 circuit/Provider 前 fail closed？
- Recovery、Panel、Worker 是否复用同一 checkpoint graph 门禁？

- [ ] **Step 4: 开独立只读审查 Session**

审查范围锁定为：

```text
BASE = 5b8d81f882ec4ba7405bd397ac4884246d5cbe52
HEAD = 实施完成后的完整 HEAD
```

审查不得修改文件、不得启动服务、不得读取冻结数据库、不得调用 TikHub/DeepSeek。输出必须区分：

- P1/P2 可复现问题；
- 聚焦测试通过证据；
- 未运行的全量 suite、浏览器、人验、live-provider 验证；
- 原工作区既有失败/脏文件与本范围问题。

- [ ] **Step 5: 保持真实 Run 门禁关闭**

只有独立审查明确“无 P1/P2”后，才向用户汇报已满足代码门禁。即使代码门禁通过，也必须再次获得用户对真实 TikHub/DeepSeek 调用范围、停止条件和成本上限的单独确认，才能启动新 Run。

## Plan Self-Review Checklist

- [ ] 三个已确认问题分别映射到 Task 2、Task 3、Task 4，没有引入 Query Planner、Persona 维度或 UI 改动。
- [ ] 每个业务改动都先有明确 RED 测试，再有最小 GREEN 实现。
- [ ] 所有 Provider 调用验证均使用 fake；计划中没有真实密钥、数据库或 Run 命令。
- [ ] work status、failure class、source kind、page/round/sequence 的类型和值域与已确认 SPEC 一致。
- [ ] 计划不存在未决标记、模糊类比或省略实现责任的占位语。
- [ ] 每个里程碑都显式列出暂存文件，没有 `git add -A`。
- [ ] 最终复审与真实 Run 授权是两个独立门禁。
