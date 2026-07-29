# Realtime Persona 有界搜索前沿实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在保留 checkpoint v4、Provider ledger、retry、熔断、动态方向、Candidate 结算和恢复机制的前提下，把真实采集恢复为 `search_posts → fetch_post → fetch_comments → Candidate 全部结算 → 再调度` 的有界闭环，并保证公开帖子数只统计成功处理的图文帖子。

**Architecture:** 每个方向在现有 `direction_state` 内持久化一个有界搜索前沿，只保存当前页尚未释放的合法图文 `post_id`，并分开记录 discovered、attempted 和 processed 三种事实。Scheduler 新增不触发外部调用的 `ReleaseFrontier` 动作：首轮先锁定未完成最小闭环，再按成功帖子数、Planner 优先级和方向 ID 做严格广度轮转；首轮完成后复用现有 ROI 与评论续页规则。Collector 仍通过既有 canonical work、Provider call ledger 和 Candidate work 结算外部工作，不新建第二套队列或 Client。

**Tech Stack:** Python 3、FastAPI 后端领域模块、SQLite 持久化 checkpoint、`unittest` 脚本测试、Vite/React 公开进度消费者。

## Global Constraints

- 以 `docs/superpowers/specs/2026-07-29-realtime-persona-bounded-search-frontier-design.md` 为本计划的直接验收依据；冲突时该子 SPEC 优先。
- 正式 Panel 目标固定为 `200`；达到 200 后不得再发出 search/post/comments/profile/Planner 调用。
- Planner 同时最多保留 5 个 active 方向，Provider 只接收 1–5 个短 Tag 级中文 keyword；动态 Persona 维度最多 8 个。
- 只处理图文帖子；不恢复普通路径 `fetch_account`；不新增独立二级评论分页或额外 DeepSeek 帖子排序调用。
- 新帖首轮只抓 1 页一级评论及随页回复，且本页 Candidate 全部进入终态后才允许下一原子工作。
- 首轮严格轮转为 `d01/post-1 → … → d05/post-1 → d01/post-2 → …`；详情失败不占成功探测名额。
- `10 Persona`、`5 评论页` 是 soft pause；不是研究成功终止条件。正常业务成功只允许 `target_reached` 或严格 `evidence_exhausted`。
- 不恢复失败 Run `174aa0cc-d84e-44ff-9fd4-bf2388274bb5`，不读取或修改其数据库，不启动真实 TikHub/DeepSeek 调用。
- 保留 outer collecting envelope v3 和 inner checkpoint v4；通过新的不可变 `config_version` 隔离旧 Run，不迁移或重解释旧 checkpoint。
- 不 reset、clean、checkout 覆盖现有 dirty worktree；不使用 `git add -A`；只暂存本计划列出的里程碑文件。
- 遵守用户工作顺序：先完成 TDD 与聚焦回归，再创建一个独立里程碑 commit；真实烟雾测试仍需另行报告调用上限并获得用户批准。

## File Structure

- `collector/research/collector_service.py`：扩展 checkpoint v4 的前沿/帖子事实，并实现搜索页装载、单帖释放、详情结算和评论页原子结算。
- `collector/research/scheduler.py`：实现 `ReleaseFrontier`、最小闭环锁、严格首轮轮转和首轮后的 ROI 调度。
- `collector/research/work_keys.py`：验证 frontier、post、comments、candidate-profile 之间的持久化引用关系，损坏状态在外部调用前 fail closed。
- `collector/research/handlers.py`：为新 Run 构造新字段齐全的 checkpoint v4。
- `collector/research/progress.py`：把公开 `content_count` 投影到成功处理帖子数，而不是 Source Snapshot 数。
- `collector/config/realtime_pipeline.v3.json`：冻结新 `config_version`，并把首轮评论页数显式收窄为 1。
- `collector/test_realtime_collector_v2.py`：覆盖 checkpoint round-trip、前沿装载/释放、帖子成功/失败、Candidate 页级结算和恢复。
- `collector/test_realtime_scheduler.py`：覆盖最小闭环、严格轮转、ROI、soft pause 和 target 200 调度。
- `collector/test_realtime_work_keys.py`：覆盖损坏/重叠前沿与 ghost work 的 fail-closed 不变量。
- `collector/test_research_progress.py`：覆盖“20 个搜索摘要、1 篇成功详情时公开值为 1”。
- `collector/test_research_config.py`、`collector/test_research_m2_e2e.py`、`collector/test_study_api.py`：同步并验证新的不可变配置版本。
- `collector/test_research_worker.py`：证明旧 config version 的失败 Run 不会被新 Worker 领取。
- `collector/test_realtime_pipeline_acceptance.py`：以 fake Provider 记录完整调用序列，证明前十个 TikHub 工作不会全部是 search。

---

### Task 1: 冻结新配置版本并建立 checkpoint v4 前沿契约

**Files:**
- Modify: `collector/config/realtime_pipeline.v3.json`
- Modify: `collector/research/collector_service.py:83-112,149-538`
- Modify: `collector/research/handlers.py:262-315`
- Modify: `collector/research/work_keys.py:125-355`
- Modify: `collector/test_realtime_collector_v2.py`
- Modify: `collector/test_realtime_work_keys.py`
- Modify: `collector/test_research_config.py`
- Modify: `collector/test_research_m2_e2e.py`
- Modify: `collector/test_study_api.py`

**Interfaces:**
- Consumes: 现有 `CollectionCheckpoint.from_dict()` / `to_dict()`、`validate_work_graph(state)` 与 collecting envelope v3。
- Produces: `direction_state[direction_id]` 新增 `discovered_post_ids: list[str]`、`attempted_post_ids: list[str]`、`frontier_post_ids: list[str]`、`frontier_has_more: bool`；`post_state[post_id]` 新增 `detail_status: "pending" | "processed" | "content_failed"` 和 `settled_comment_pages: int`。

- [ ] **Step 1: 写 checkpoint round-trip 和集合关系失败测试**

```python
def test_checkpoint_v4_round_trips_bounded_frontier_facts(self):
    payload = valid_v4_checkpoint()
    direction = payload["direction_state"]["direction-1"]
    direction.update({
        "discovered_post_ids": ["post-1", "post-2", "post-3"],
        "attempted_post_ids": ["post-1"],
        "processed_post_ids": ["post-1"],
        "frontier_post_ids": ["post-2", "post-3"],
        "frontier_has_more": True,
    })
    payload["post_state"]["post-1"] = {
        "direction_id": "direction-1",
        "detail_status": "processed",
        "comment_cursor": None,
        "comment_pages": 1,
        "settled_comment_pages": 1,
        "usable_unique_personas": 0,
        "last_page_gain": 0,
        "has_more": False,
    }
    payload["processed_post_count"] = 1
    payload["comment_page_count"] = 1
    assert CollectionCheckpoint.from_dict(payload).to_dict() == payload

def test_checkpoint_v4_rejects_frontier_overlap_and_false_processed_count(self):
    overlap = valid_v4_checkpoint()
    overlap["direction_state"]["direction-1"]["frontier_post_ids"] = ["post-1"]
    overlap["direction_state"]["direction-1"]["attempted_post_ids"] = ["post-1"]
    with self.assertRaises(ValueError):
        CollectionCheckpoint.from_dict(overlap)

    wrong_count = valid_v4_checkpoint()
    wrong_count["processed_post_count"] = 1
    with self.assertRaisesRegex(ValueError, "processed post count"):
        CollectionCheckpoint.from_dict(wrong_count)
```

- [ ] **Step 2: 写 work graph 对 pending/processed 帖子状态的失败测试**

```python
def test_rejects_comments_for_unprocessed_post_and_ghost_frontier_reference(self):
    pending = valid_pending_graph()
    pending["post_state"]["p1"]["detail_status"] = "pending"
    with self.assertRaisesRegex(ValueError, "processed post"):
        validate_work_graph(pending)

    ghost = valid_pending_graph()
    ghost["direction_state"]["d1"]["frontier_post_ids"] = ["ghost"]
    ghost["direction_state"]["d1"]["discovered_post_ids"] = ["p1"]
    with self.assertRaisesRegex(ValueError, "frontier"):
        validate_work_graph(ghost)
```

- [ ] **Step 3: 运行测试并确认 RED**

Run: `Set-Location collector; python test_realtime_collector_v2.py; python test_realtime_work_keys.py`

Expected: 新测试因 checkpoint 不接受前沿字段、帖子没有 `detail_status`/`settled_comment_pages` 而失败；既有测试仍能启动。

- [ ] **Step 4: 最小扩展 checkpoint 字段与严格不变量**

```python
_DIRECTION_FIELDS = {
    "search_cursor", "search_pages", "discovered_post_ids",
    "attempted_post_ids", "processed_post_ids", "frontier_post_ids",
    "frontier_has_more", "provider_calls", "usable_unique_personas",
    "source_exhausted",
}
_POST_FIELDS = {
    "direction_id", "detail_status", "comment_cursor", "comment_pages",
    "settled_comment_pages", "usable_unique_personas", "last_page_gain",
    "has_more",
}
```

校验必须明确保证：

```python
set(processed_post_ids) <= set(attempted_post_ids) <= set(discovered_post_ids)
set(frontier_post_ids) <= set(discovered_post_ids)
set(frontier_post_ids).isdisjoint(attempted_post_ids)
processed_post_count == sum(len(state["processed_post_ids"]) for state in direction_state.values())
settled_comment_pages <= comment_pages
```

同时要求跨方向 `discovered_post_ids` 全局唯一；`processed` 帖子必须同时存在于 `post_state` 且 `detail_status == "processed"`；comments/candidate work 只能引用已成功处理帖子。

- [ ] **Step 5: 初始化新字段并冻结新 config version**

将 `collector/config/realtime_pipeline.v3.json` 改为：

```json
"config_version": "realtime-pipeline-v3-bounded-frontier-1"
```

并把：

```json
"max_initial_comment_pages_per_post": 1
```

`_initial_checkpoint()` 与测试 fixture 对每个方向初始化四个空集合字段和 `frontier_has_more=false`。只同步测试中的当前 runtime 版本常量，不改旧文档和历史 Run 数据。

- [ ] **Step 6: 运行契约与配置测试并确认 GREEN**

Run: `Set-Location collector; python test_realtime_collector_v2.py; python test_realtime_work_keys.py; python test_research_config.py; python test_research_m2_e2e.py; python test_study_api.py`

Expected: 全部退出码 0；没有真实 Provider 调用。

- [ ] **Step 7: 检查本任务差异，不提交**

Run: `git diff -- collector/config/realtime_pipeline.v3.json collector/research/collector_service.py collector/research/handlers.py collector/research/work_keys.py collector/test_realtime_collector_v2.py collector/test_realtime_work_keys.py collector/test_research_config.py collector/test_research_m2_e2e.py collector/test_study_api.py`

Expected: 只有 checkpoint 契约、初始化、配置版本与对应测试变化；按用户顺序留到聚焦回归后统一创建里程碑 commit。

### Task 2: 实现搜索页有界装载、单帖释放和真实帖子计数

**Files:**
- Modify: `collector/research/collector_service.py:826-1178`
- Modify: `collector/test_realtime_collector_v2.py`

**Interfaces:**
- Consumes: Task 1 的 frontier/discovered/attempted/processed 字段和既有 `_provider_direction_call()`、`_persist_source()`、canonical work key。
- Produces: `_release_v4_frontier_post(state, direction_id) -> bool`；`_settle_v4_post_detail(state, direction_id, post_id, status) -> None`，其中 `status` 仅允许 `processed` 或 `content_failed`。

- [ ] **Step 1: 写“一页 20 帖只释放一帖”的失败测试**

```python
def test_v4_search_page_releases_one_post_without_prefetching_next_page(self):
    summaries = tuple(post(f"post-{i}", f"author-{i}", "signal") for i in range(20))
    collector, ctx, _repo, rednote, *_ = build(summaries=summaries, details={})
    state = valid_v4_checkpoint()

    collector._execute_v4_search(ctx, state, "search:direction-1:0")

    ready_posts = [
        key for key, work in state["work_unit_state"].items()
        if work["kind"] == "post" and work["status"] == "ready"
    ]
    self.assertEqual(ready_posts, ["post:direction-1:post-0"])
    self.assertEqual(len(state["direction_state"]["direction-1"]["frontier_post_ids"]), 19)
    self.assertEqual(state["processed_post_count"], 0)
    self.assertEqual([call[0] for call in rednote.calls], ["search_posts"])
```

- [ ] **Step 2: 写 Provider 顺序、视频/重复/非法摘要过滤测试**

构造 `video → duplicate → valid-a → valid-b`，断言只释放 `valid-a`、前沿只留下 `valid-b`、全局 discovered 不允许另一方向再次释放 `valid-a`，且不产生 DeepSeek 排序调用。

- [ ] **Step 3: 写帖子成功/内容失败计数测试**

```python
def test_v4_post_counts_only_valid_persisted_image_detail(self):
    # search summary 后 processed 仍为 0
    # fetch_post 成功、post_id/author 归属一致并持久化后 processed 变为 1
    # 视频漂移或 content_failure 只进入 attempted，processed 保持 0
    self.assertEqual(state["processed_post_count"], 1)
    self.assertEqual(post_state["detail_status"], "processed")
```

- [ ] **Step 4: 运行新测试并确认 RED**

Run: `Set-Location collector; python test_realtime_collector_v2.py`

Expected: 当前实现会创建整页 ready post 并提前增加 `processed_post_count`，新断言失败。

- [ ] **Step 5: 实现前沿装载与单帖释放**

`_execute_v4_search()` 保持 Provider 原始顺序持久化所有安全摘要，但只把合法且全局未发现的图文 ID 追加到 `discovered_post_ids` 和 `frontier_post_ids`。成功页完成后：

```python
direction_state["search_pages"] += 1
direction_state["search_cursor"] = page.cursor if page.has_more else None
direction_state["frontier_has_more"] = bool(page.has_more)
direction_state["source_exhausted"] = False
self._release_v4_frontier_post(state, direction_id)
```

`_release_v4_frontier_post()` 只弹出第一个 ID，建立 `detail_status="pending"` 的 `post_state` 与一个 ready `post:` work。仅当前页已空时，才根据 `frontier_has_more` 创建下一页 `search:` work；无下一页则把方向 source 标为 exhausted。

- [ ] **Step 6: 实现详情 attempted/processed 结算**

`fetch_post` 成功通过 ID、author 归属和图文校验并完成安全持久化后，才同时写入 attempted/processed、设置 `detail_status="processed"` 并增加 `processed_post_count`。视频漂移或 content failure 只写 attempted 与 `detail_status="content_failed"`；wrapper 的 content-failure 分支调用同一结算 helper，避免重启后重复付费。

- [ ] **Step 7: 运行 Collector 聚焦测试并确认 GREEN**

Run: `Set-Location collector; python test_realtime_collector_v2.py`

Expected: 全部退出码 0；搜索页只释放一帖；失败详情不污染成功处理计数。

- [ ] **Step 8: 检查本任务差异，不提交**

Run: `git diff -- collector/research/collector_service.py collector/test_realtime_collector_v2.py`

Expected: 不出现新 Client、独立任务表、fetch_account 或额外模型排序。

### Task 3: 用最小闭环锁和 ReleaseFrontier 恢复严格轮转

**Files:**
- Modify: `collector/research/scheduler.py:229-340`
- Modify: `collector/research/collector_service.py:34-43,769-795`
- Modify: `collector/test_realtime_scheduler.py`

**Interfaces:**
- Consumes: Task 1/2 的 durable frontier、`detail_status`、`settled_comment_pages`、现有 `DirectionStats`、`select_direction()` 与 `post_can_continue()`。
- Produces: `@dataclass(frozen=True) class ReleaseFrontier: direction_id: str`；`select_next_action()` 可返回该纯本地动作，Collector 处理后立即保存 checkpoint，不经过 Provider circuit 或 ledger。

- [ ] **Step 1: 写最小闭环锁失败测试**

```python
def test_open_post_chain_beats_every_other_direction_search(self):
    state = five_direction_state()
    state["post_state"]["p1"] = processed_post("d1", settled_pages=0)
    state["work_unit_state"]["comments:d1:p1:0"] = work("comments", "ready")
    self.assertEqual(
        select_next_action(state, config(), NOW),
        ExecuteWork("comments:d1:p1:0"),
    )
```

再加入 author candidate 已 ready 时 page-0 comments 仍先执行、page-0 完成后所有 candidate-profile work 先结算、任何 Candidate 未终态时不得 search/release/续页的断言。

- [ ] **Step 2: 写五方向严格轮转失败测试**

以状态推进器模拟每个动作完成，记录成功闭环方向，断言：

```python
self.assertEqual(
    closed_directions[:10],
    ["d01", "d02", "d03", "d04", "d05",
     "d01", "d02", "d03", "d04", "d05"],
)
```

同时断言详情 content failure 后从该方向已有 frontier 释放下一帖，不先抓新搜索页，且失败不占两篇成功探测名额。

- [ ] **Step 3: 运行 Scheduler 测试并确认 RED**

Run: `Set-Location collector; python test_realtime_scheduler.py`

Expected: 当前 `_work_sort_key()` 的 search 绝对优先使闭环锁和严格轮转断言失败。

- [ ] **Step 4: 增加 ReleaseFrontier 与闭环优先选择**

`select_next_action()` 先验证最多只有一个尚未完成首个评论页结算的 open chain。若存在，顺序固定为：

```text
pending post detail
→ first comments page
→ all pending profiles for that post/page
→ mark first page settled
```

只有不存在 open chain 时才选择方向。广度阶段方向 key 为：

```python
(
    len(direction["processed_post_ids"]),
    int(history_item["priority"]),
    direction_id,
)
```

选中方向后依次返回：有 frontier 则 `ReleaseFrontier(direction_id)`；frontier 为空且有 ready search 则 `ExecuteWork(search_id)`。Collector 收到 `ReleaseFrontier` 后只调用 `_release_v4_frontier_post()` 并保存 checkpoint。

- [ ] **Step 5: 保留首轮后的 ROI 与 productive comment 规则**

所有 active 方向完成两篇成功闭环后，复用现有 `DirectionStats`：

```python
roi = usable_unique_personas / provider_calls
```

同 ROI 继续按更少成功帖子、Planner priority、direction ID 决胜；选中方向优先续抓 `last_page_gain > 0` 且可继续的 1 页评论，否则 release 当前 frontier，再否则请求下一搜索页。

- [ ] **Step 6: 两篇零 Persona 释放方向槽位**

第二篇成功帖的首个评论页 Candidate 全部结算后，若方向 `usable_unique_personas == 0`，清空/结算该方向未执行的本地前沿与 ready work，标记 history/source exhausted，从而让现有 expansion 逻辑一次性补齐空槽；有至少 1 个 Persona 的方向保持 active。

- [ ] **Step 7: 运行 Scheduler 与 Collector 聚焦测试并确认 GREEN**

Run: `Set-Location collector; python test_realtime_scheduler.py; python test_realtime_collector_v2.py`

Expected: 全部退出码 0；不再依赖 `search < candidate < comments < post` 的全局 kind 排序。

- [ ] **Step 8: 检查本任务差异，不提交**

Run: `git diff -- collector/research/scheduler.py collector/research/collector_service.py collector/test_realtime_scheduler.py`

Expected: Scheduler 仍是单动作选择器；`ReleaseFrontier` 不触发 circuit、Provider call 或模型调用。

### Task 4: 固化评论页与 Candidate 的原子结算、soft pause 和恢复

**Files:**
- Modify: `collector/research/collector_service.py:1179-1574`
- Modify: `collector/research/work_keys.py:125-355`
- Modify: `collector/test_realtime_collector_v2.py`
- Modify: `collector/test_realtime_work_keys.py`

**Interfaces:**
- Consumes: 现有 `_queue_v4_profile_candidates()`、`_settle_v4_profile()`、`_finalize_v4_comment_page()` 与 pending profile durable payload。
- Produces: `_pending_v4_post_profiles(state, direction_id, post_id) -> list[dict]`；`settled_comment_pages` 只在该页作者与评论者 Candidate 全部终态后增加。

- [ ] **Step 1: 写 author + comments 同页原子结算失败测试**

```python
def test_first_page_waits_for_author_and_comment_profiles_before_rotation(self):
    # fetch_post 产生 author pending，fetch_comments 产生 comment pending
    # 只结算 comment 时 settled_comment_pages 仍为 0
    # author 也结算后才变为 1，并允许下一方向
    self.assertEqual(state["post_state"]["post-1"]["settled_comment_pages"], 1)
```

- [ ] **Step 2: 写 checkpoint restart 不重复外部调用测试**

在 comment page 已完成但仍有一个 pending candidate 时 round-trip checkpoint，重启后断言：search/post/comments ledger 均不新增调用，只继续相同 candidate work；结算后才生成下一评论页 work。

- [ ] **Step 3: 写 soft pause/恢复一页测试**

达到 10 个 Persona 或 5 页时 work 进入 `soft_paused`；当所有广度工作耗尽且 Panel 未满 200 时，每次只恢复历史有增益帖的 1 页，结算后重新调度。

- [ ] **Step 4: 运行测试并确认 RED**

Run: `Set-Location collector; python test_realtime_collector_v2.py; python test_realtime_work_keys.py`

Expected: 当前实现只等待同一 comment page 的 pending profiles，没有把 post author 纳入首页闭环，也没有 durable `settled_comment_pages`。

- [ ] **Step 5: 收紧页级结算 helper**

把 pending 查询统一为 post 级集合；`_settle_v4_profile()` 只有在该 post 当前原子页相关 pending 全部清空后才调用 `_finalize_v4_comment_page()`。Finalize 先增加 `settled_comment_pages`，再依据真实 `last_page_gain` 创建 ready、soft_paused 或 exhausted 的下一页 work。

- [ ] **Step 6: 加强 work graph 恢复不变量**

拒绝：`settled_comment_pages > comment_pages`、未结算页与下一页 work 重叠、pending author 丢失 source post、pending comment 指向非最新已抓页、soft-paused work 无真实 cursor/gain。所有拒绝测试断言 Provider 与 Model 调用记录均为空。

- [ ] **Step 7: 运行原子结算回归并确认 GREEN**

Run: `Set-Location collector; python test_realtime_collector_v2.py; python test_realtime_work_keys.py`

Expected: 全部退出码 0；页面收益只在唯一 usable Persona 正式进入本 Run provisional pool 时增加。

- [ ] **Step 8: 检查本任务差异，不提交**

Run: `git diff -- collector/research/collector_service.py collector/research/work_keys.py collector/test_realtime_collector_v2.py collector/test_realtime_work_keys.py`

Expected: 不降低 retry cycle、CAS、熔断或 target cancellation 的既有不变量。

### Task 5: 修正公开进度并阻止旧 Run 被新 Worker 领取

**Files:**
- Modify: `collector/research/progress.py:323-464`
- Modify: `collector/test_research_progress.py`
- Modify: `collector/test_research_worker.py`

**Interfaces:**
- Consumes: collecting checkpoint 中语义已修正的 `processed_post_count`、`comment_page_count`、`provisional_persona_ids`，以及 Worker 现有 `runtime_config_version` claim 过滤。
- Produces: 公开 `metrics.content_count` 等于成功处理图文数；旧版本 Run 在 claim 查询中保持不可见。

- [ ] **Step 1: 写公开帖子计数失败测试**

```python
def test_search_summaries_do_not_inflate_public_content_count(self):
    # 数据库持久化 20 个 search post snapshots
    # collecting checkpoint 只有 1 个 processed post
    progress = project_public_progress(con, run_id, NOW, runtime_target_size=200)
    self.assertEqual(progress["metrics"]["content_count"], 1)
    self.assertEqual(
        progress["steps"][2]["metrics"]["content_count"], 1
    )
```

- [ ] **Step 2: 写旧 config Run 不被领取测试**

在临时数据库插入 config version 为 `realtime-pipeline-v3-resilient-candidate-1` 的 collecting Run，以新 runtime version 调用 Worker claim，断言返回 `None`；同版本新 Run 可正常领取。

- [ ] **Step 3: 运行测试并确认 RED**

Run: `Set-Location collector; python test_research_progress.py; python test_research_worker.py`

Expected: 公开计数测试当前会得到 20；版本隔离测试若已有实现则应直接通过，作为防回归门禁保留。

- [ ] **Step 4: 改用 checkpoint 成功处理数投影**

```python
metrics = {
    "content_count": int(collecting.get("processed_post_count") or 0),
    "comment_page_count": int(collecting.get("comment_page_count") or 0),
    "provisional_persona_count": len(collecting.get("provisional_persona_ids") or ()),
}
```

保留数据库 `source_counts` 仅用于内部 evidence 完整性判断，不再用于公开帖子数。Frontend 保持消费 `content_count`，无需改 UI 或复制新字段。

- [ ] **Step 5: 运行进度与 Worker 测试并确认 GREEN**

Run: `Set-Location collector; python test_research_progress.py; python test_research_worker.py`

Expected: 全部退出码 0；公开 DTO 不暴露 discovered/frontier/attempted/provider 等私有字段。

- [ ] **Step 6: 检查本任务差异，不提交**

Run: `git diff -- collector/research/progress.py collector/test_research_progress.py collector/test_research_worker.py`

Expected: 前端文件零修改；旧失败 Run 和冻结数据库零修改。

### Task 6: 建立完整 fake 调用序列回归并完成里程碑验证

**Files:**
- Modify: `collector/test_realtime_pipeline_acceptance.py`
- Verify only: 本计划列出的所有生产文件和测试文件

**Interfaces:**
- Consumes: Task 1–5 的最终生产路径。
- Produces: 一个无外部调用的端到端回归，直接证明搜索不会膨胀，并形成可供独立审查锁定的单一里程碑 commit。

- [ ] **Step 1: 写完整形态 fake Provider 序列测试**

使用五个方向、每页 20 个图文摘要、每帖一页评论和确定性 Candidate 结果运行 collecting，记录 TikHub operation 序列，断言：

```python
self.assertEqual(operations[:3], [
    "search_posts", "fetch_post", "fetch_comments",
])
self.assertNotEqual(operations[:10], ["search_posts"] * 10)
self.assertLessEqual(max_ready_post_work_seen, 1)
self.assertEqual(closed_directions[:5], ["d01", "d02", "d03", "d04", "d05"])
```

再断言 target 200 后 fake Provider/Model 调用计数不再增加，1–199 只有严格 evidence exhausted 才能返回 limited 结果。

- [ ] **Step 2: 运行 acceptance 测试并确认 RED/GREEN 证据完整**

Run: `Set-Location collector; python test_realtime_pipeline_acceptance.py`

Expected: 新测试退出码 0；调用日志中可直接观察 `search_posts → fetch_post → fetch_comments`。

- [ ] **Step 3: 运行聚焦 Python 回归**

Run:

```powershell
Set-Location collector
python test_realtime_scheduler.py
python test_realtime_collector_v2.py
python test_realtime_work_keys.py
python test_research_progress.py
python test_research_worker.py
python test_research_config.py
python test_research_m2_e2e.py
python test_study_api.py
python test_realtime_pipeline_acceptance.py
```

Expected: 每个脚本退出码 0；无真实 TikHub/DeepSeek 请求。

- [ ] **Step 4: 运行相邻状态机回归**

Run:

```powershell
Set-Location collector
python test_query_planner.py
python test_panel_builder.py
python test_research_repository.py
python test_research_m3_e2e.py
```

Expected: 每个脚本退出码 0；target、evidence exhausted、Panel run-scope、CAS 和 Planner expansion 不回归。

- [ ] **Step 5: 运行前端公开 DTO 合约测试**

Run: `node src/research/progressState.test.mjs`

Expected: 退出码 0；无需改变公开字段名或 React 组件。

- [ ] **Step 6: 做静态与工作树边界检查**

Run:

```powershell
git diff --check
git status --short --untracked-files=all
git diff --stat
```

Expected: `git diff --check` 退出码 0；明确区分本里程碑文件与用户既有 dirty 文件；没有真实数据、DB、日志、密钥或 Run 产物进入差异。

- [ ] **Step 7: 只暂存本里程碑文件并复核 staged diff**

Run:

```powershell
git add -- collector/config/realtime_pipeline.v3.json collector/research/collector_service.py collector/research/scheduler.py collector/research/work_keys.py collector/research/handlers.py collector/research/progress.py collector/test_realtime_collector_v2.py collector/test_realtime_scheduler.py collector/test_realtime_work_keys.py collector/test_research_progress.py collector/test_research_worker.py collector/test_research_config.py collector/test_research_m2_e2e.py collector/test_study_api.py collector/test_realtime_pipeline_acceptance.py docs/superpowers/specs/2026-07-29-realtime-persona-bounded-search-frontier-design.md docs/superpowers/plans/2026-07-29-realtime-persona-bounded-search-frontier.md
git diff --cached --check
git diff --cached --stat
```

Expected: staged 文件只包含上面的显式清单；不包含当前工作树里其他 Session 的修改和未跟踪文件。

- [ ] **Step 8: 创建独立里程碑 commit**

Run: `git commit -m "fix(research): bound realtime search frontier"`

Expected: commit 成功；提交后工作树仍可能保留用户既有 dirty 文件，但本里程碑文件没有未提交差异。

- [ ] **Step 9: 发起独立只读审查**

审查者只锁定 `BASE..HEAD` 的新里程碑范围，核对：有界前沿、严格轮转、Candidate 原子结算、公开计数、旧版本隔离、无真实调用测试；P1/P2 必须归零后才允许进入真实烟雾测试门禁。

- [ ] **Step 10: 向用户报告真实烟雾测试提案并等待批准**

只报告最小烟雾测试的目的、全新非宠物 Prompt、隔离数据库、精确 TikHub/DeepSeek 最大调用数、停止条件和预计成本。未获得用户再次批准前，不启动 Worker、不创建真实 Run、不调用 Provider。

## Self-Review

- **Spec coverage:** Tasks 1–4 覆盖有界前沿、帖子事实分离、首轮闭环、严格轮转、ROI、soft pause、动态方向和恢复；Task 5 覆盖公开指标与旧版本隔离；Task 6 覆盖 target/evidence exhausted、回归、独立 commit、独立审查和真实调用门禁。
- **Placeholder scan:** 计划不含占位标记或未定义接口；每项生产改动均有明确失败测试、实现边界和运行命令。
- **Type consistency:** `ReleaseFrontier(direction_id: str)`、四个 direction 新字段、两个 post 新字段在初始化、round-trip、work graph、Scheduler 和 Collector 任务中名称一致。
- **Scope control:** 不新增 Provider Client、数据库任务表、fetch_account、二级回复 API、额外模型排序、前端视觉改造或旧 Run 迁移。
