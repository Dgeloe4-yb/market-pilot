# Realtime Persona Funnel And Scheduler Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` (recommended) or `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将 realtime Persona 采集从“长搜索词、逐账号补全、严格相关性淘汰、按方向顺序耗尽预算”改造成“DeepSeek 一次规划短关键词与动态维度、表达优先画像、单帖产出控制、ROI 自适应调度、流式补满 200 人”的可恢复漏斗。

**Architecture:** 新的不可变 v2 配置和 Query Plan 固化 Planner 输出；Provider 层只采图文帖子、点赞排序一级评论和响应中免费附带的回复；新的候选画像服务以 Evidence Packet 做 Token 自适应微批，并将 Study 动态维度持久化在全局 Persona 之外。纯 Python 调度器只根据已持久化的方向/帖子产出和真实 TikHub 调用数选下一工作单元，Collector 在每次画像完成后即时补充 provisional Panel，达到有效目标后不再发起新外部调用。

**Tech Stack:** Python 3、FastAPI、SQLite、`httpx`、DeepSeek JSON API、TikHub REDnote API、React/Vite、Node 测试。

## Global Constraints

- 权威设计为 `docs/superpowers/specs/2026-07-28-realtime-persona-funnel-scheduler-design.md`；范围冲突时继续服从 `2026-07-22-realtime-crawling-pipeline-design.md` 的安全与证据边界。
- TikHub `search_notes.keyword` 只能收到 `SearchDirection.keyword`，不得收到完整原始 Query、方向理由、预期信号或冻结标记。
- Query Planner 是一次 DeepSeek `query_plan` 调用加 Python 严格校验；方向数 `1..5`，动态维度数 `0..8`。
- 搜索参数固定 `note_type=普通笔记`；评论参数固定 `sort_strategy=like_count`；不调用视频详情或独立二级评论接口。
- 普通候选路径不得调用 `fetch_account`；只有明确硬人群条件仍为 `unknown` 时才允许条件式后置补充。
- `post_probe_target=10`，首轮单帖最多 `3` 个评论页，整个 Run 单帖最多 `5` 页，每方向首轮最多 `2` 篇图文帖子，整个 Run 最多 `30` 篇。
- 候选画像每批最多 `8` 人；任何非 `NA` 动态维度值必须引用该候选自己的 Evidence。
- `panel.target_size=200`；本地校准可以使用 `collection.valid_persona_limit=10`，但产品目标仍显示 200。
- Collector 的停止目标为 `effective_collection_target=min(collection.valid_persona_limit, panel.target_size)`；正式产品配置为 200，本地校准配置为 10。
- Panel 达到有效目标后不得发起新的 TikHub 或 `candidate_profile_batch` 请求；已返回数据继续安全持久化，正式 Panel 最多 200 人。
- `report_ready` 只代表报告已经生成，不代表达到产品或校准样本目标。
- 旧 Config Version Run 只能读取历史结果，不得被 v2 调度语义恢复执行。
- 不修改冻结数据库，不自动运行真实 TikHub/DeepSeek 校准，不输出 Prompt、Provider 原始响应或未掩码身份。
- 当前共享 worktree 的既有 43 个 tracked 修改和 18 个原有 untracked 文件均视为他人/前序 Session 工作；禁止 reset、clean、覆盖、`git add -A` 和无关格式化。
- 用户指定本里程碑只在全部聚焦回归通过后创建一个独立 commit，因此 Tasks 1–7 只保留可审查工作树检查点，Task 8 才显式暂存本计划文件集合并提交。

---

## Planned File Structure

### 新建文件

- `collector/config/realtime_pipeline.v2.json`：v2 不可变候选配置。
- `collector/research/candidate_profiles.py`：Evidence Packet、动态维度值、Token 装箱、DeepSeek 微批校验。
- `collector/research/scheduler.py`：方向/帖子状态、ROI、稳定并列和下一工作单元选择。
- `collector/test_query_planner.py`：v2 Planner Prompt、投影、校验和恢复合约。
- `collector/test_candidate_profiles.py`：候选画像批处理和隔离合约。
- `collector/test_realtime_scheduler.py`：纯调度算法与恢复合约。

### 修改文件

- `collector/research/config.py`：同时解析 v1 历史配置和 v2 运行配置，默认指向 v2。
- `collector/research/query_planner.py`：新 Query Plan、短关键词和动态维度 Schema。
- `collector/research/handlers.py`：v2 Query Plan/Checkpoint 序列化、恢复与旧版本执行拒绝。
- `collector/research/dto.py`：保留评论者/回复者响应内昵称，供基础身份与机构过滤使用。
- `collector/research/rednote_client.py`：图文搜索和图文详情硬边界。
- `collector/research/evidence.py`：验证新的 DTO 身份字段不改变不可变正文归属。
- `collector/research/filters.py`：只拒绝明确无效内容，分离 Candidate Validity 与 Cohort Eligibility。
- `collector/research/personas.py`：允许仅凭可归属表达创建/追加全局真实 Persona，不强制账号元数据。
- `collector/research/schema.py`：v7 migration，增加 Study 动态维度和 Study Persona Profile。
- `collector/research/repository.py`：维度 Schema、Study Profile、发现顺序和恢复所需的原子持久化。
- `collector/research/collector_service.py`：按 scheduler 工作单元采集、微批画像、条件式账号补充和立即停止。
- `collector/research/panel.py`：按已持久化 provisional 顺序冻结正式 Panel。
- `collector/research/responses.py`：逐 Persona 请求加入本 Study 动态维度和值。
- `collector/research/reporting.py`：报告上下文加入样本目标、停止原因和回复覆盖限制。
- `collector/research/progress.py`：安全投影图文帖子、评论页、可用候选、Panel 和调用计数。
- `collector/api/studies.py`：Panel API 返回 Study 维度 Schema 与逐成员 Study Profile。
- `collector/calibrate_realtime_pipeline.py`、`collector/research/calibration.py`：新增本次漏斗指标，但不自动触发真实调用。
- `collector/test_research_config.py`
- `collector/test_research_schema.py`
- `collector/test_query_planner.py`
- `collector/test_rednote_dto.py`
- `collector/test_provider_clients.py`
- `collector/test_evidence_persona_schema.py`
- `collector/test_realtime_collection.py`
- `collector/test_panel_builder.py`
- `collector/test_response_service.py`
- `collector/test_report_composer.py`
- `collector/test_study_api.py`
- `collector/test_research_read_api.py`
- `collector/test_pipeline_calibration.py`
- `collector/test_research_m2_e2e.py`
- `collector/test_research_m3_e2e.py`
- `src/research/progressState.js`
- `src/research/progressState.test.mjs`
- `src/research/personaLibraryState.js`
- `src/workbench/PersonaCluster.jsx`
- `src/research/ProgressArtifacts.jsx`
- `src/research/StudyProgress.jsx`
- `src/i18n/copy.js`

## Stable Interfaces

下列名称在实施期间视为跨 Task 合约，不在后续 Task 临时改名：

```python
@dataclass(frozen=True)
class PersonaDimension:
    key: str
    label: str
    description: str
    value_type: Literal["single_label", "multi_label", "short_text"]
    evidence_rule: str
    allow_na: bool


@dataclass(frozen=True)
class SearchDirection:
    direction_id: str
    keyword: str
    intent_internal: str
    expected_signal_internal: str
    initial_priority: int


@dataclass(frozen=True)
class QueryPlan:
    research_question: str
    requested_sources: tuple[RequestedSource, ...]
    target_constraints: tuple[TargetConstraint, ...]
    persona_dimension_schema: tuple[PersonaDimension, ...]
    search_directions: tuple[SearchDirection, ...]


@dataclass(frozen=True)
class CandidateEvidencePacket:
    candidate_id: str
    source_account_id: str
    display_name: str
    post_evidence_ref: str
    evidence_text_by_ref: Mapping[str, str]
    expression_context_refs: Mapping[str, tuple[str, ...]]
    allowed_evidence_refs: frozenset[str]


@dataclass(frozen=True)
class DimensionValue:
    dimension_key: str
    value: str | tuple[str, ...] | None
    status: Literal["evidenced", "NA"]
    confidence: Literal["low", "medium", "high"]
    evidence_refs: tuple[str, ...]


@dataclass(frozen=True)
class CandidateProfile:
    candidate_id: str
    validity: Literal["usable", "invalid"]
    reason_code: str
    evidence_depth: Literal["thin", "moderate", "rich"]
    cohort_eligibility: Literal["evidenced", "unknown", "contradicted"]
    dimension_values: tuple[DimensionValue, ...]


@dataclass(frozen=True)
class CandidateProfileFailure:
    candidate_id: str
    error_code: str


@dataclass(frozen=True)
class WorkUnit:
    direction_id: str
    kind: Literal["continue_comments", "open_post"]
    post_id: str | None


@dataclass(frozen=True)
class DirectionStats:
    direction_id: str
    usable_unique: int
    provider_calls: int
    posts: int
    initial_priority: int


@dataclass(frozen=True)
class PostState:
    post_id: str
    comment_pages: int
    usable_unique: int
    has_more: bool
    last_page_gain: int
```

Repository 新接口：

```python
save_persona_dimension_schema(
    run_id: str,
    dimensions: Sequence[Mapping[str, Any]],
    now: str,
) -> dict

upsert_study_persona_profile(
    run_id: str,
    source_account_id: str,
    persona_id: str,
    persona_version_id: str,
    discovered_sequence: int,
    evidence_depth: str,
    cohort_eligibility: str,
    dimension_values: Sequence[Mapping[str, Any]],
    allowed_evidence_refs: tuple[str, ...],
    now: str,
) -> dict

list_provisional_panel_members(run_id: str, limit: int) -> list[dict]
```

---

### Task 1: Freeze The V2 Configuration And Persistence Contract

**Files:**

- Create: `collector/config/realtime_pipeline.v2.json`
- Modify: `collector/research/config.py`
- Modify: `collector/research/schema.py`
- Modify: `collector/research/repository.py`
- Test: `collector/test_research_config.py`
- Test: `collector/test_research_schema.py`
- Test: `collector/test_research_m2_e2e.py`

**Interfaces:**

- Produces: v2 `PipelineConfig.scheduler`、`PipelineConfig.candidate_profile` 和三个 Repository 接口。
- Preserves: v1 配置仍可解析用于历史读取；worker 不用 v2 代码恢复 v1 Run。

- [ ] **Step 1: Write failing config tests for exact v2 values and v1 preservation**

```python
historical = PipelineConfig.load("config/realtime_pipeline.v1.json")
current = PipelineConfig.load("config/realtime_pipeline.v2.json")
checks.extend([
    check("v1 remains readable", historical.schema_version, 1),
    check("v2 schema version", current.schema_version, 2),
    check("v2 direction limit", current.query_planner.max_directions, 5),
    check("v2 dimension limit", current.query_planner.max_persona_dimensions, 8),
    check("v2 profile batch limit", current.candidate_profile.max_candidates_per_batch, 8),
    check("v2 breadth posts", current.scheduler.initial_posts_per_direction, 2),
    check("v2 post target", current.scheduler.post_probe_target, 10),
    check("v2 initial comment pages", current.scheduler.max_initial_comment_pages_per_post, 3),
    check("v2 total comment pages", current.scheduler.max_comment_pages_per_post, 5),
    check("v2 run post cap", current.scheduler.max_posts_per_run, 30),
    check("product target remains 200", current.panel.target_size, 200),
    check("runtime default is v2", PipelineConfig.load().config_version, current.config_version),
])
```

- [ ] **Step 2: Run the focused config tests and verify RED**

Run from `collector`:

```powershell
python test_research_config.py
```

Expected: FAIL because v2 asset and sections do not exist.

- [ ] **Step 3: Add the exact v2 config asset and version-aware parser**

The new JSON uses:

```json
{
  "schema_version": 2,
  "config_version": "realtime-pipeline-v2-candidate-1",
  "calibration_status": "candidate",
  "panel": {"target_size": 200},
  "query_planner": {
    "max_directions": 5,
    "max_persona_dimensions": 8,
    "max_tokens": 1800
  },
  "candidate_profile": {
    "max_candidates_per_batch": 8,
    "max_input_tokens": 12000,
    "max_output_tokens": 2400
  },
  "scheduler": {
    "initial_posts_per_direction": 2,
    "post_probe_target": 10,
    "max_initial_comment_pages_per_post": 3,
    "max_comment_pages_per_post": 5,
    "max_posts_per_run": 30
  }
}
```

Retain the existing worker, rednote, model, budget, retention, quality, retrieval, presentation and allowed-status values. Point `_DEFAULT_PATH` to v2 and select the exact section schema from `payload["schema_version"]`.

- [ ] **Step 4: Write failing migration and repository idempotency tests**

Import `FrozenPlanMismatch` into `test_research_m2_e2e.py`, add the table assertion inside the existing `run_tests()` schema connection, and add the repository test to `HandlerContractTests`:

```python
check(
    "migration 007 tables",
    {"study_persona_dimension_schemas", "study_persona_profiles"}
    <= set(table_names(con)),
    True,
)


def test_dimension_schema_is_idempotent_and_immutable(self):
    dimensions = ({
        "key": "usage_context",
        "label": "使用情境",
        "description": "本人在什么情境下使用",
        "value_type": "short_text",
        "evidence_rule": "只依据本人公开表达",
        "allow_na": True,
    },)
    first = self.repo.save_persona_dimension_schema(
        self.run["id"], dimensions, NOW
    )
    replay = self.repo.save_persona_dimension_schema(
        self.run["id"], dimensions, NOW
    )
    self.assertEqual(replay["schema_hash"], first["schema_hash"])
    changed = ({**dimensions[0], "label": "其他情境"},)
    with self.assertRaises(FrozenPlanMismatch):
        self.repo.save_persona_dimension_schema(
            self.run["id"], changed, NOW
        )
```

- [ ] **Step 5: Run schema tests and verify RED**

```powershell
python test_research_schema.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python -m unittest test_research_m2_e2e.HandlerContractTests.test_dimension_schema_is_idempotent_and_immutable -v
```

Expected: FAIL because migration 007 and repository methods are absent.

- [ ] **Step 6: Add migration 007 and repository writes**

Use immutable canonical JSON and uniqueness:

```sql
CREATE TABLE study_persona_dimension_schemas(
  study_run_id TEXT PRIMARY KEY,
  schema_version INTEGER NOT NULL CHECK(schema_version=1),
  dimensions_json TEXT NOT NULL CHECK(
    json_valid(dimensions_json) AND json_type(dimensions_json)='array'
  ),
  schema_hash TEXT NOT NULL CHECK(length(schema_hash)=64),
  created_at TEXT NOT NULL,
  FOREIGN KEY(study_run_id) REFERENCES study_runs(id)
);

CREATE TABLE study_persona_profiles(
  id TEXT PRIMARY KEY,
  study_run_id TEXT NOT NULL,
  source_account_id TEXT NOT NULL,
  persona_id TEXT NOT NULL,
  persona_version_id TEXT NOT NULL,
  discovered_sequence INTEGER NOT NULL CHECK(discovered_sequence > 0),
  evidence_depth TEXT NOT NULL CHECK(evidence_depth IN ('thin','moderate','rich')),
  cohort_eligibility TEXT NOT NULL CHECK(
    cohort_eligibility IN ('evidenced','unknown','contradicted')
  ),
  dimension_values_json TEXT NOT NULL CHECK(
    json_valid(dimension_values_json) AND json_type(dimension_values_json)='array'
  ),
  allowed_evidence_refs_json TEXT NOT NULL CHECK(
    json_valid(allowed_evidence_refs_json)
    AND json_type(allowed_evidence_refs_json)='array'
  ),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(study_run_id,source_account_id),
  UNIQUE(study_run_id,discovered_sequence),
  FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
  FOREIGN KEY(persona_id) REFERENCES personas(id),
  FOREIGN KEY(persona_version_id) REFERENCES persona_versions(id)
);
```

Repository must reject non-canonical dimensions, cross-run Persona versions, duplicate discovered sequence assigned to another account and Evidence refs outside the candidate audit.

- [ ] **Step 7: Run Task 1 tests and inspect only intended files**

```powershell
python test_research_config.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python test_research_schema.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python -m unittest test_research_m2_e2e.HandlerContractTests.test_dimension_schema_is_idempotent_and_immutable -v
git diff --check -- collector/config/realtime_pipeline.v2.json collector/research/config.py collector/research/schema.py collector/research/repository.py collector/test_research_config.py collector/test_research_schema.py collector/test_research_m2_e2e.py
```

Expected: PASS. Do not stage or commit.

---

### Task 2: Replace The Planner Contract With Short Keywords And Dynamic Dimensions

**Files:**

- Modify: `collector/research/query_planner.py`
- Modify: `collector/research/handlers.py`
- Create: `collector/test_query_planner.py`
- Test: `collector/test_research_m2_e2e.py`

**Interfaces:**

- Consumes: v2 limits from Task 1.
- Produces: the stable `PersonaDimension`, `SearchDirection` and `QueryPlan` definitions shown above.

- [ ] **Step 1: Write failing planner projection tests**

```python
def test_planner_keeps_full_question_out_of_provider_keyword(self):
    plan = self.planner.plan(self.question, "zh-CN")
    self.assertEqual(plan.research_question, self.question)
    self.assertTrue(plan.search_directions)
    for direction in plan.search_directions:
        self.assertNotEqual(direction.keyword, self.question)
        self.assertNotIn(self.question, direction.keyword)
        self.assertLessEqual(len(direction.keyword), 20)
        self.assertLessEqual(len(direction.keyword.split()), 4)


def test_planner_persists_generic_dynamic_dimensions(self):
    plan = self.planner.plan(self.question, "zh-CN")
    self.assertLessEqual(len(plan.persona_dimension_schema), 8)
    self.assertTrue(all(item.allow_na is True for item in plan.persona_dimension_schema))
    self.assertEqual(
        {item.value_type for item in plan.persona_dimension_schema},
        {"single_label", "multi_label", "short_text"},
    )
```

Use a fixture response with three generic dimensions so the value-type set is exact.

- [ ] **Step 2: Write failing keyword rejection tests**

```python
def test_keyword_contract_rejects_polluted_search_text(self):
    cases = {
        "too_long": "猫咪肠胃敏感功能性零食真实痛点购买决策包装建议超长关键词",
        "sentence": "猫咪软便时应该买什么零食？",
        "frozen_marker": "冻结原题 猫咪零食",
    }
    for name, keyword in cases.items():
        with self.subTest(name=name):
            payload = self.valid_payload()
            payload["search_directions"][0]["keyword"] = keyword
            with self.assertRaises(ProviderError) as raised:
                self.plan_from(payload)
            self.assertEqual(raised.exception.code, "invalid_response")
```

Also test duplicate normalized keywords, six directions, nine dimensions, `allow_na=false`, unsafe dimension key and unsupported value type.

- [ ] **Step 3: Run planner tests and verify RED**

```powershell
python -m unittest test_query_planner -v
```

Expected: FAIL because the current planner uses `query_zh`, appends the frozen query and has no dimension schema.

- [ ] **Step 4: Implement the v2 dataclasses, JSON Schema and prompt**

The system message must convey:

```text
Use the complete original research question only for planning.
Return 1 to 5 short Chinese REDnote search keywords.
Each keyword is passed verbatim to search_notes.keyword and must not contain
the complete question, explanations, punctuation sentences, or internal markers.
Design up to 8 Study-specific Persona dimensions that generalize to the question.
Interpret an author from their image-post text and a commenter/replier from their
own expression together with the same post context. Return strict JSON only.
```

The user message contains the complete original Query, output locale, image-only evidence boundary, direction limit and dimension limit. `_project_plan()` validates exact keys, keyword length/word count/punctuation, priorities `1..5`, dimension keys and evidence rules. Delete `_with_frozen_query_anchor()` and the Python append fallback from the v2 path.

- [ ] **Step 5: Persist and restore the exact v2 plan**

Update `_serialize_plan()`, `_deserialize_plan()`, `_envelope()` and `_restore_envelope()` so the canonical payload includes:

```python
{
    "research_question": plan.research_question,
    "requested_sources": [...],
    "target_constraints": [...],
    "persona_dimension_schema": [asdict(item) for item in plan.persona_dimension_schema],
    "search_directions": [asdict(item) for item in plan.search_directions],
}
```

On the first planning call, invoke `save_persona_dimension_schema()` before collection. A different schema hash on recovery raises `FrozenPlanMismatch`; recovery never calls DeepSeek again.

- [ ] **Step 6: Reject old config runs before v2 collector construction**

Add a handler guard:

```python
if ctx.config.schema_version != 2:
    raise FrozenPlanMismatch(
        "legacy realtime runs are read-only and cannot use the v2 scheduler"
    )
```

Test that a v1 Run produces zero Provider calls and no checkpoint rewrite.

- [ ] **Step 7: Run Task 2 tests**

```powershell
python -m unittest test_query_planner test_research_m2_e2e.HandlerContractTests -v
git diff --check -- collector/research/query_planner.py collector/research/handlers.py collector/test_query_planner.py collector/test_research_m2_e2e.py
```

Expected: PASS. Do not stage or commit.

---

### Task 3: Enforce Image-Only REDnote Calls And Preserve Embedded Actor Identity

**Files:**

- Modify: `collector/research/dto.py`
- Modify: `collector/research/rednote_client.py`
- Modify: `collector/research/evidence.py`
- Test: `collector/test_rednote_dto.py`
- Test: `collector/test_provider_clients.py`
- Test: `collector/test_evidence_persona_schema.py`

**Interfaces:**

- Produces: `CommentDTO.author_nickname` and `ReplyDTO.author_nickname`.
- Preserves: source text, account attribution, provider cache and `call_key` idempotency.

- [ ] **Step 1: Write failing Provider parameter tests**

```python
def test_search_uses_image_notes_only(self):
    self.client.search_posts("猫咪 软便", None, "search-image-only")
    request = self.transport.requests[0]
    self.assertEqual(request.url.params["keyword"], "猫咪 软便")
    self.assertEqual(request.url.params["note_type"], "普通笔记")


def test_video_summary_never_calls_video_detail(self):
    page = self.client.search_posts("猫咪 软便", None, "search-video-drift")
    self.assertIn("video", page.posts[0].media_types)
    with self.assertRaises(ProviderError) as raised:
        self.client.fetch_post(page.posts[0].source_post_id, "video-detail-blocked")
    self.assertEqual(raised.exception.code, "invalid_response")
    self.assertEqual(len(self.transport.requests), 1)
```

- [ ] **Step 2: Write failing DTO tests for embedded actor identity**

```python
def test_comments_and_embedded_replies_keep_actor_nickname(self):
    page = normalize_comment_page(self.fixture, "post-1", NOW)
    self.assertEqual(page.comments[0].author_nickname, "用户甲")
    self.assertEqual(page.comments[0].replies[0].author_nickname, "用户乙")
```

Also assert the nickname is not inserted into `content_text`. The nickname remains structured source metadata, so a changed Provider identity payload may legitimately produce a new immutable source-snapshot hash.

- [ ] **Step 3: Run the focused tests and verify RED**

```powershell
python test_rednote_dto.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python -m unittest test_provider_clients.ProviderClientTests.test_search_uses_image_notes_only test_provider_clients.ProviderClientTests.test_video_summary_never_calls_video_detail -v
```

Expected: FAIL because search currently uses unlimited note type, video detail can be selected, and comment DTOs discard nicknames.

- [ ] **Step 4: Implement the minimal DTO and Provider changes**

Add required non-empty `author_nickname` fields to `CommentDTO` and `ReplyDTO`, parse them from the embedded `user`/`author` object, and include them only in structured metadata needed for identity validation. Change:

```python
params["note_type"] = "普通笔记"
```

Remove `fetch_video_post` from `_ENDPOINTS`. Keep `_post_kinds` only as a local rejection map populated by search normalization; `fetch_post()` rejects a known video summary before `_get()` and always uses the image endpoint otherwise. The collector also performs a pre-client media check so a drifted video result is skipped without a detail call.

- [ ] **Step 5: Prove no independent sub-comment endpoint exists**

Add a structural assertion:

```python
def test_client_surface_has_no_sub_comment_operation(self):
    self.assertNotIn("fetch_sub_comments", _ENDPOINTS)
    self.assertFalse(hasattr(REDnoteClient, "fetch_sub_comments"))
```

Keep existing embedded `comment.replies` normalization.

- [ ] **Step 6: Run Task 3 tests**

```powershell
python test_rednote_dto.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python -m unittest test_provider_clients test_evidence_persona_schema -v
git diff --check -- collector/research/dto.py collector/research/rednote_client.py collector/research/evidence.py collector/test_rednote_dto.py collector/test_provider_clients.py collector/test_evidence_persona_schema.py
```

Expected: PASS. Do not stage or commit.

---

### Task 4: Build Permissive Candidate Admission And Isolated Profile Microbatches

**Files:**

- Create: `collector/research/candidate_profiles.py`
- Create: `collector/test_candidate_profiles.py`
- Modify: `collector/research/filters.py`
- Modify: `collector/research/personas.py`
- Modify: `collector/research/repository.py`
- Test: `collector/test_realtime_collection.py`
- Test: `collector/test_evidence_persona_schema.py`

**Interfaces:**

- Consumes: Task 2 dimensions and Task 3 embedded actor identity.
- Produces: `pack_candidate_batches()` and `CandidateProfileBatchService.profile()`.

- [ ] **Step 1: Write failing permissive local-filter tests**

```python
def test_thin_human_signals_are_not_rejected_for_low_information(self):
    for text in ("同问", "蹲", "在哪里买"):
        decision = deterministic_filter(
            FilterCandidate(
                source_account_id="acct-1",
                nickname="普通用户",
                bio_text="",
                expressions=(text,),
                direction_query="猫咪 零食",
            )
        )
        self.assertEqual(decision.status, "accepted")


def test_only_explicitly_invalid_expressions_fail_locally(self):
    invalid = ("", "   ", "！！！", "🤖🤖")
    self.assertTrue(all(self.decision(text).status == "rejected" for text in invalid))


def test_evidence_packet_preserves_author_comment_and_reply_context(self):
    author, commenter, replier = self.packets_from_one_post()
    self.assertEqual(author.expression_context_refs["ev-post"], ())
    self.assertEqual(
        commenter.expression_context_refs["ev-comment"],
        ("ev-post",),
    )
    self.assertEqual(
        replier.expression_context_refs["ev-reply"],
        ("ev-comment", "ev-post"),
    )
```

Keep explicit official-organization and bulk-marketing rejection. Do not use lack of richness as rejection.

- [ ] **Step 2: Write failing Token packing tests**

```python
def test_pack_batches_respects_token_budget_and_eight_candidate_cap(self):
    batches = pack_candidate_batches(
        self.packets(17),
        max_candidates=8,
        max_input_tokens=12000,
        estimate_tokens=lambda packet: packet.estimated_tokens,
    )
    self.assertEqual([len(batch) for batch in batches], [8, 8, 1])
    self.assertTrue(all(sum(item.estimated_tokens for item in batch) <= 12000 for batch in batches))


def test_oversized_packet_is_emitted_as_one_candidate_batch(self):
    batches = pack_candidate_batches(
        [self.packet(estimated_tokens=15000)],
        max_candidates=8,
        max_input_tokens=12000,
        estimate_tokens=lambda packet: packet.estimated_tokens,
    )
    self.assertEqual(len(batches), 1)
    self.assertEqual(len(batches[0]), 1)
```

- [ ] **Step 3: Write failing output-isolation and fallback tests**

```python
def test_foreign_evidence_invalidates_only_that_candidate(self):
    results = self.service.profile((self.packet_a, self.packet_b), self.dimensions)
    self.assertEqual(results["candidate-a"].validity, "usable")
    self.assertIsInstance(results["candidate-b"], CandidateProfileFailure)
    self.assertEqual(self.model.batch_sizes, [2, 1])


def test_na_dimension_has_no_evidence_and_usable_thin_signal_survives(self):
    result = self.service.profile((self.thin_packet,), self.dimensions)["thin"]
    self.assertEqual(result.validity, "usable")
    value = result.dimension_values[0]
    self.assertEqual((value.status, value.value, value.evidence_refs), ("NA", None, ()))
```

- [ ] **Step 4: Run Task 4 tests and verify RED**

```powershell
python -m unittest test_candidate_profiles -v
python -m unittest test_realtime_collection.FilterContractTests -v
```

Expected: FAIL because the service and new contracts are absent.

- [ ] **Step 5: Implement strict per-candidate JSON validation**

`CandidateProfileBatchService` builds one `ModelRequest` with operation `candidate_profile_batch`. Each input object contains only:

```python
{
    "candidate_id": packet.candidate_id,
    "source_account_id": packet.source_account_id,
    "display_name": packet.display_name,
    "post_context": {
        "evidence_ref": packet.post_evidence_ref,
        "text": packet.evidence_text_by_ref[packet.post_evidence_ref],
    },
    "expressions": [
        {
            "evidence_ref": ref,
            "text": packet.evidence_text_by_ref[ref],
            "context": [
                {
                    "evidence_ref": context_ref,
                    "text": packet.evidence_text_by_ref[context_ref],
                }
                for context_ref in packet.expression_context_refs[ref]
            ],
        }
        for ref in packet.expression_context_refs
    ],
}
```

Validation requires exact `candidate_id`, one value per frozen dimension, valid value shape for the dimension type and:

```python
set(output_evidence_refs) <= packet.allowed_evidence_refs
```

Yield legal peers immediately so the Collector can persist them before retrying failures. Retry only illegal candidates, halving the failed group until single-candidate requests. The profile operation never returns `response_text`.

- [ ] **Step 6: Allow expression-backed real Persona versions without account metadata**

Keep `PersonaService.upsert_real(AccountDTO, ...)` for historical and enriched paths. Add:

```python
def upsert_real_from_evidence(
    self,
    *,
    source_account_id: str,
    display_name: str,
    evidence_ids: Sequence[str],
    quality: Mapping[str, Any],
    now: str,
    account: AccountDTO | None = None,
) -> tuple[str, str]:
```

The method must require at least one authentic `person_expression` attributed to the same REDnote account. When `account is None`, no account snapshot or `account_metadata` evidence is required; `profile_json.stable_fields` contains only `source_platform` and masked internal display identity. When an account exists, preserve current account-snapshot verification.

Update `StudyRepository.validate_collection_assets()` with the same invariant: a nullable `study_candidates.account_snapshot_id` is valid only when the frozen Persona Version has at least one attributable post/comment/reply Evidence observed by this Run. Add:

```python
def test_collection_assets_accept_expression_only_persona(self):
    persona_id, version_id = self.seed_expression_only_realtime_persona()
    validated = self.repo.validate_collection_assets(
        self.run_id,
        self.observation_ids,
        [persona_id],
        NOW,
    )
    self.assertEqual(validated["persona_ids"], [persona_id])
```

- [ ] **Step 7: Persist Study profile separately from global Persona**

After Persona upsert, call `upsert_study_persona_profile()` with the profile's scalar fields. Assert:

```python
self.assertNotIn("dimension_values", global_persona_version["profile"])
self.assertEqual(study_profile["dimension_values"][0]["dimension_key"], "feeding_context")
```

Map `usable` to the existing candidate audit status `accepted`, explicit invalid to `rejected`, and terminal profile-structure failure to `ambiguous`. Keep the detailed validity/reason in audit JSON.

- [ ] **Step 8: Run Task 4 tests**

```powershell
python -m unittest test_candidate_profiles test_realtime_collection.FilterContractTests test_evidence_persona_schema -v
git diff --check -- collector/research/candidate_profiles.py collector/research/filters.py collector/research/personas.py collector/research/repository.py collector/test_candidate_profiles.py collector/test_realtime_collection.py collector/test_evidence_persona_schema.py
```

Expected: PASS. Do not stage or commit.

---

### Task 5: Implement The Pure ROI Scheduler And Durable Checkpoint V2

**Files:**

- Create: `collector/research/scheduler.py`
- Create: `collector/test_realtime_scheduler.py`
- Modify: `collector/research/collector_service.py`
- Modify: `collector/research/handlers.py`
- Test: `collector/test_realtime_collection.py`
- Test: `collector/test_research_m2_e2e.py`

**Interfaces:**

- Consumes: `WorkUnit`, direction priorities, limits and profiles from Tasks 1–4.
- Produces: deterministic `select_next_work(state, config) -> WorkUnit | None`.

- [ ] **Step 1: Write failing ROI and tie-break tests**

```python
def test_roi_counts_new_usable_accounts_over_real_tikhub_calls(self):
    high = DirectionStats("d1", usable_unique=12, provider_calls=6, posts=2, initial_priority=2)
    low = DirectionStats("d2", usable_unique=10, provider_calls=10, posts=1, initial_priority=1)
    self.assertEqual(select_direction((low, high)).direction_id, "d1")


def test_roi_ties_use_fewer_posts_then_planner_priority_then_id(self):
    values = (
        DirectionStats("d3", 4, 2, 3, 1),
        DirectionStats("d2", 4, 2, 2, 2),
        DirectionStats("d1", 4, 2, 2, 2),
    )
    self.assertEqual(select_direction(values).direction_id, "d1")
```

Cache replay increments neither `provider_calls` nor cost; failed real attempts do.

- [ ] **Step 2: Write failing breadth and post-continuation tests**

```python
def test_breadth_probe_opens_at_most_two_image_posts_per_direction(self):
    units = drain_scheduler(self.state_with_three_directions())
    opened = Counter(unit.direction_id for unit in units if unit.kind == "open_post")
    self.assertEqual(opened, {"d1": 2, "d2": 2, "d3": 2})


def test_adaptive_work_continues_yielding_post_before_opening_another(self):
    state = self.after_breadth_probe(
        direction="d1",
        post=PostState("p1", comment_pages=3, usable_unique=7, has_more=True, last_page_gain=2),
    )
    self.assertEqual(
        select_next_work(state, self.config),
        WorkUnit("d1", "continue_comments", "p1"),
    )
```

- [ ] **Step 3: Write failing hard-limit tests**

Cover:

```python
def test_post_stops_at_ten_or_zero_yield_or_five_pages(self): ...
def test_initial_post_phase_never_reads_more_than_three_comment_pages(self): ...
def test_run_never_opens_thirty_first_unique_post(self): ...
def test_duplicate_account_only_credits_first_discovery_direction(self): ...
def test_target_reached_returns_no_next_work(self): ...
```

- [ ] **Step 4: Run scheduler tests and verify RED**

```powershell
python -m unittest test_realtime_scheduler -v
```

Expected: FAIL because the scheduler module is absent.

- [ ] **Step 5: Implement scheduler as side-effect-free state transitions**

Use rational comparison rather than float rounding:

```python
def compare_roi(left: DirectionStats, right: DirectionStats) -> int:
    left_cost = max(left.provider_calls, 1)
    right_cost = max(right.provider_calls, 1)
    return left.usable_unique * right_cost - right.usable_unique * left_cost
```

During breadth probing, select directions by fewer opened posts, then `initial_priority`, then `direction_id`. During adaptive scheduling, select direction by ROI, then apply the same stable ties. Within a direction, choose an eligible continuation Cursor before a new post.

Around every TikHub call, record durable usage before and after:

```python
before = state["provider_calls_made"]
try:
    return self._provider_call(...)
finally:
    self._sync_usage(ctx, state)
    state["direction_state"][direction_id]["provider_calls"] += (
        state["provider_calls_made"] - before
    )
```

This credits actual successful or failed attempts while a completed Provider Cache replay contributes zero.

- [ ] **Step 6: Replace CollectionCheckpoint with schema version 2**

Persist exact fields:

```python
{
    "schema_version": 2,
    "direction_state": {
        direction_id: {
            "search_cursor": None,
            "search_pages": 0,
            "processed_post_ids": [],
            "provider_calls": 0,
            "usable_unique_personas": 0,
            "source_exhausted": False,
        }
    },
    "post_state": {
        post_id: {
            "direction_id": "direction_1",
            "comment_cursor": None,
            "comment_pages": 0,
            "usable_unique_personas": 0,
            "last_page_gain": 0,
            "has_more": True,
        }
    },
    "observed_account_ids": [],
    "candidate_profile_state": {},
    "provisional_persona_ids": [],
    "processed_post_count": 0,
    "comment_page_count": 0,
    "provider_calls_made": 0,
    "model_calls_made": 0,
    "stop_reason": None,
    "started_at": NOW,
}
```

`from_dict()` rejects missing/extra keys, mismatched direction IDs, duplicate discovery sequence and v1 checkpoint semantics under v2.

- [ ] **Step 7: Integrate explicit pre-client dedup and image drift handling**

Before `fetch_post`, check `processed_post_ids` and `summary_post.media_types`. Before candidate profiling, check `observed_account_ids`. These are clarity and persistence protections; retain Provider call-key/cache protection as the final idempotency layer.

- [ ] **Step 8: Run Task 5 tests**

```powershell
python -m unittest test_realtime_scheduler test_realtime_collection test_research_m2_e2e -v
git diff --check -- collector/research/scheduler.py collector/research/collector_service.py collector/research/handlers.py collector/test_realtime_scheduler.py collector/test_realtime_collection.py collector/test_research_m2_e2e.py
```

Expected: PASS. Do not stage or commit.

---

### Task 6: Stream Profiles Into The Panel And Gate Conditional Account Enrichment

**Files:**

- Modify: `collector/research/collector_service.py`
- Modify: `collector/research/filters.py`
- Modify: `collector/research/panel.py`
- Modify: `collector/research/repository.py`
- Test: `collector/test_realtime_collection.py`
- Test: `collector/test_panel_builder.py`

**Interfaces:**

- Consumes: usable Candidate Profiles and scheduler state.
- Produces: provisional member ordering and exact stop semantics.

- [ ] **Step 1: Write failing no-account-call and conditional-enrichment tests**

```python
def test_normal_candidate_path_never_fetches_account(self):
    checkpoint = self.collect(query_plan=self.plan_without_hard_constraints())
    self.assertGreater(len(checkpoint.provisional_persona_ids), 0)
    self.assertEqual(self.rednote.operation_count("fetch_account"), 0)


def test_unknown_hard_constraint_allows_one_post_profile_account_lookup(self):
    checkpoint = self.collect(
        query_plan=self.plan_with_constraint("region", "equals", "上海"),
        account_profile={"ip_location": "上海"},
    )
    self.assertEqual(self.rednote.operation_count("fetch_account"), 1)
    profile = self.repo.study_profile_for_account(self.run_id, "acct-1")
    self.assertEqual(profile["cohort_eligibility"], "evidenced")
```

Add negative cases: no hard constraint, invalid candidate, already evidenced/contradicted, account endpoint cannot prove the field, target already reached and budget guard failure all yield zero `fetch_account`.

- [ ] **Step 2: Write failing immediate-panel and overflow tests**

```python
def test_each_usable_profile_enters_provisional_panel_immediately(self):
    self.collect_one_profile("acct-1")
    members = self.repo.list_provisional_panel_members(self.run_id, 200)
    self.assertEqual([item["source_account_id"] for item in members], ["acct-1"])


def test_paid_batch_overflow_persists_all_but_caps_panel_by_sequence(self):
    self.seed_provisional(198)
    self.collect_profile_batch(["acct-199", "acct-200", "acct-201", "acct-202"])
    candidates = self.repo.study_candidate_count(self.run_id)
    panel = self.repo.list_provisional_panel_members(self.run_id, 200)
    self.assertEqual(candidates, 202)
    self.assertEqual(len(panel), 200)
    self.assertEqual(panel[-1]["source_account_id"], "acct-200")
    self.assertEqual(self.external_calls_after_target, 0)
```

- [ ] **Step 3: Run focused tests and verify RED**

```powershell
python -m unittest test_realtime_collection.RealtimeCollectorContractTests.test_normal_candidate_path_never_fetches_account test_realtime_collection.RealtimeCollectorContractTests.test_unknown_hard_constraint_allows_one_post_profile_account_lookup test_realtime_collection.RealtimeCollectorContractTests.test_paid_batch_overflow_persists_all_but_caps_panel_by_sequence -v
```

Expected: FAIL because current collector fetches every commenter account and formal Panel is created later by ranking.

- [ ] **Step 4: Implement the exact enrichment predicate**

Use one pure function:

```python
def should_fetch_account(
    *,
    has_explicit_hard_constraint: bool,
    validity: str,
    cohort_eligibility: str,
    account_can_evidence_constraint: bool,
    target_reached: bool,
) -> bool:
    return (
        has_explicit_hard_constraint
        and validity == "usable"
        and cohort_eligibility == "unknown"
        and account_can_evidence_constraint
        and not target_reached
    )
```

Budget and cancel guards still run immediately before the call. One successful or terminal attempt is checkpointed by account ID so recovery does not repeat it. After a successful lookup, create attributable account metadata and recompute only the hard-condition result:

```python
final_eligibility = evaluate_cohort_eligibility(
    constraints=query_plan.target_constraints,
    expression_evidence=packet.evidence_text_by_ref,
    account=account_dto,
)
profile = replace(profile, cohort_eligibility=final_eligibility)
```

Do not rerun dynamic-dimension extraction or turn account metadata into a new attitude signal.

- [ ] **Step 5: Flush profiles at each scheduling decision**

Flush when any condition is true:

```python
len(pending_packets) == config.candidate_profile.max_candidates_per_batch
or pending_input_tokens + next_packet_tokens > config.candidate_profile.max_input_tokens
or scheduler_requires_profile_yield
or collection_is_stopping
```

After each legal `usable` result:

1. create/append the global Persona Version;
2. upsert the Study Persona Profile;
3. assign `discovered_sequence` atomically if it is the account's first usable result;
4. append to checkpoint provisional IDs if there is capacity;
5. save the checkpoint before requesting another external unit.

- [ ] **Step 6: Freeze formal Panel from provisional order**

Modify `PanelBuilder.build()` so confirmed required Personas retain their existing precedence, then v2 discovered Personas are ordered by `study_persona_profiles.discovered_sequence`. Do not fill remaining slots from unrelated platform-library Personas. Existing v1/history snapshots remain readable.

Stop reasons use:

```python
{
    "target_reached",
    "post_cap",
    "provider_budget",
    "model_budget",
    "time_limit",
    "sources_exhausted",
    "low_yield",
    "cancelled",
    "technical_failure",
}
```

Map hard/soft Provider budget to `provider_budget` and hard/soft model limit to `model_budget` while retaining the private usage ledger detail.

- [ ] **Step 7: Run Task 6 tests**

```powershell
python -m unittest test_realtime_collection test_panel_builder -v
git diff --check -- collector/research/collector_service.py collector/research/filters.py collector/research/panel.py collector/research/repository.py collector/test_realtime_collection.py collector/test_panel_builder.py
```

Expected: PASS. Do not stage or commit.

---

### Task 7: Carry Study Dimensions Through Responses, Reports, API And Progress UI

**Files:**

- Modify: `collector/research/responses.py`
- Modify: `collector/research/reporting.py`
- Modify: `collector/research/progress.py`
- Modify: `collector/api/studies.py`
- Modify: `collector/research/calibration.py`
- Modify: `collector/calibrate_realtime_pipeline.py`
- Modify: `collector/test_response_service.py`
- Modify: `collector/test_report_composer.py`
- Modify: `collector/test_study_api.py`
- Modify: `collector/test_research_read_api.py`
- Modify: `collector/test_pipeline_calibration.py`
- Modify: `src/research/progressState.js`
- Modify: `src/research/progressState.test.mjs`
- Modify: `src/research/personaLibraryState.js`
- Modify: `src/workbench/PersonaCluster.jsx`
- Modify: `src/research/ProgressArtifacts.jsx`
- Modify: `src/research/StudyProgress.jsx`
- Modify: `src/i18n/copy.js`

**Interfaces:**

- Consumes: frozen Study Dimension Schema, Study Persona Profile and Panel snapshot.
- Produces: safe panel/progress/report projections without internal Prompt or identity leakage.

- [ ] **Step 1: Write failing Response isolation tests**

```python
def test_persona_response_receives_only_its_study_profile_and_evidence(self):
    self.service.answer_panel(self.ctx, self.panel_snapshot_id)
    requests = self.model.requests_by_operation("persona_response")
    self.assertEqual(len(requests), 2)
    self.assertIn("feeding_context", requests[0].messages[1]["content"])
    self.assertNotIn("acct-2-private-evidence", requests[0].messages[1]["content"])
    self.assertNotIn("candidate_profile_batch", requests[0].messages[1]["content"])
```

The response schema remains `response_text`, `confidence`, `evidence_refs`, `uncertainty`, dynamic viewpoint tags and Persona type.

- [ ] **Step 2: Write failing report limitation tests**

```python
def test_report_context_separates_ready_state_from_sample_attainment(self):
    draft = self.compose(actual_size=37, stop_reason="post_cap")
    context = self.model.last_user_message
    self.assertIn("panel_target_size=200", context)
    self.assertIn("panel_actual_size=37", context)
    self.assertIn("target_met=false", context)
    self.assertIn("collection_stop_reason=post_cap", context)
    self.assertIn("directions_probed=5", context)
    self.assertIn("image_posts_processed=12", context)
    self.assertIn("comment_pages_processed=21", context)
    self.assertIn("independent_reply_pagination=false", context)
```

- [ ] **Step 3: Write failing safe progress tests**

Expected public fields:

```python
{
    "metrics": {
        "direction_count": 5,
        "probed_direction_count": 3,
        "active_direction_index": 2,
        "content_count": 12,
        "comment_page_count": 21,
        "candidate_count": 87,
        "usable_candidate_count": 54,
        "panel_actual": 54,
        "source_call_count": 39,
        "model_call_count": 11,
    },
    "coverage": {
        "image_posts_only": True,
        "comment_sort": "like_count",
        "independent_reply_pagination": False,
    },
}
```

Add assertions that `prompt`, raw response, nickname, source account ID, endpoint path and complete scheduler audit remain absent.

- [ ] **Step 4: Write failing Panel API and UI-state tests**

```python
def test_panel_returns_frozen_dimension_schema_and_member_values(self):
    payload = self.client.get(f"/api/studies/{self.run_id}/panel").json()
    self.assertEqual(payload["persona_dimension_schema"][0]["key"], "feeding_context")
    self.assertEqual(
        payload["members"][0]["study_profile"]["dimension_values"][0]["status"],
        "evidenced",
    )
```

In `progressState.test.mjs`, assert new metrics and `coverage` are accepted while strings in metric slots or unexpected private keys fail closed.

- [ ] **Step 5: Run Task 7 tests and verify RED**

```powershell
python -m unittest test_response_service test_report_composer test_study_api test_research_read_api test_pipeline_calibration -v
npm.cmd test
```

Expected: FAIL on absent Study profile projection and progress coverage.

- [ ] **Step 6: Load Study profiles for each response without cross-candidate joins**

`ResponseService._load_members()` joins the frozen member's exact Persona Version to its same-run `study_persona_profiles` row. `_request_for_member()` includes:

```python
{
    "research_question": ctx.plan["research_question"],
    "persona_dimension_schema": dimensions,
    "dimension_values": member.dimension_values,
    "evidence_packet": member.own_evidence,
    "output_locale": ctx.plan["output_locale"],
}
```

Validate every response Evidence ref against that member's allowed refs.

- [ ] **Step 7: Extend report and calibration summaries with factual limits**

Report composition and calibration output include actual posts, comment pages, directions used, candidate/profile counts, provisional/formal Panel size, source/model calls, per-direction ROI, profile batch sizes/fallbacks, conditional account-call count, stop reason, local target result and product-200 result. Calibration code only reads an explicitly named Run; it never starts a new Run.

- [ ] **Step 8: Project and render the safe public state**

Update backend validation, frontend normalization and copy together. `PersonaCluster` card chips render only non-NA Study dimension values; expanded detail lists every frozen dimension and explicitly displays `NA` when evidence is missing. Do not merge Study values into the permanent `profile` object; use `member.study_profile`.

- [ ] **Step 9: Run Task 7 tests and frontend build**

```powershell
python -m unittest test_response_service test_report_composer test_study_api test_research_read_api test_pipeline_calibration -v
npm.cmd test
npm.cmd run build
git diff --check -- collector/research/responses.py collector/research/reporting.py collector/research/progress.py collector/api/studies.py collector/research/calibration.py collector/calibrate_realtime_pipeline.py collector/test_response_service.py collector/test_report_composer.py collector/test_study_api.py collector/test_research_read_api.py collector/test_pipeline_calibration.py src/research/progressState.js src/research/progressState.test.mjs src/research/personaLibraryState.js src/workbench/PersonaCluster.jsx src/research/ProgressArtifacts.jsx src/research/StudyProgress.jsx src/i18n/copy.js
```

Expected: PASS. Do not stage or commit.

---

### Task 8: Focused Regression, Boundary Audit And One Milestone Commit

**Files:**

- Test: all files changed in Tasks 1–7
- Verify: `docs/superpowers/specs/2026-07-28-realtime-persona-funnel-scheduler-design.md`
- Verify: `docs/superpowers/plans/2026-07-28-realtime-persona-funnel-scheduler.md`

**Interfaces:**

- Consumes: complete implementation.
- Produces: verified worktree delta and one independent milestone commit.

- [ ] **Step 1: Run the complete focused Python regression**

From `collector`:

```powershell
$focusedTests = @(
  'test_research_config.py',
  'test_research_schema.py',
  'test_query_planner.py',
  'test_rednote_dto.py',
  'test_provider_clients.py',
  'test_evidence_persona_schema.py',
  'test_candidate_profiles.py',
  'test_realtime_scheduler.py',
  'test_realtime_collection.py',
  'test_panel_builder.py',
  'test_response_service.py',
  'test_report_composer.py',
  'test_study_api.py',
  'test_research_read_api.py',
  'test_pipeline_calibration.py',
  'test_research_m2_e2e.py',
  'test_research_m3_e2e.py'
)
foreach ($testFile in $focusedTests) {
  python $testFile
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
```

Expected: PASS with no network transport beyond test doubles.

- [ ] **Step 2: Run frontend and static verification**

From repository root:

```powershell
npm.cmd test
npm.cmd run build
python -m compileall -q collector/research collector/api
git diff --check
```

Expected: PASS.

- [ ] **Step 3: Run forbidden-boundary regression**

```powershell
Set-Location collector
python -m unittest test_forbidden_dependencies test_realtime_pipeline_acceptance -v
```

Expected:

- no Mock Persona in formal runs;
- no LinkedIn or alternate evidence source;
- no video-detail or sub-comment client surface;
- no full original Query in TikHub safe request;
- no secret keys or raw provider responses in progress/API;
- no new external request after target reached.

- [ ] **Step 4: Audit TDD acceptance against the SPEC**

Create a temporary checklist in terminal output, not a repository file, and confirm one passing test for every subsection `20.1` through `20.7` of the approved SPEC. Any uncovered item returns to the owning Task before staging.

- [ ] **Step 5: Inspect the exact worktree boundary**

```powershell
git status --short --untracked-files=all
git diff --stat
git diff --name-only
```

Compare against the pre-session baseline. Do not include unrelated pre-existing files merely because they are modified. Confirm the two new modules, two new test files, v2 config, SPEC, plan and only intentionally edited existing files.

- [ ] **Step 6: Stage only the verified milestone files**

Use explicit paths:

```powershell
git add -- `
  collector/config/realtime_pipeline.v2.json `
  collector/research/candidate_profiles.py `
  collector/research/scheduler.py `
  collector/research/config.py `
  collector/research/query_planner.py `
  collector/research/handlers.py `
  collector/research/dto.py `
  collector/research/rednote_client.py `
  collector/research/evidence.py `
  collector/research/filters.py `
  collector/research/personas.py `
  collector/research/schema.py `
  collector/research/repository.py `
  collector/research/collector_service.py `
  collector/research/panel.py `
  collector/research/responses.py `
  collector/research/reporting.py `
  collector/research/progress.py `
  collector/research/calibration.py `
  collector/api/studies.py `
  collector/calibrate_realtime_pipeline.py `
  collector/test_candidate_profiles.py `
  collector/test_realtime_scheduler.py `
  collector/test_research_config.py `
  collector/test_research_schema.py `
  collector/test_query_planner.py `
  collector/test_rednote_dto.py `
  collector/test_provider_clients.py `
  collector/test_evidence_persona_schema.py `
  collector/test_realtime_collection.py `
  collector/test_panel_builder.py `
  collector/test_response_service.py `
  collector/test_report_composer.py `
  collector/test_study_api.py `
  collector/test_research_read_api.py `
  collector/test_pipeline_calibration.py `
  collector/test_research_m2_e2e.py `
  collector/test_research_m3_e2e.py `
  src/research/progressState.js `
  src/research/progressState.test.mjs `
  src/research/personaLibraryState.js `
  src/workbench/PersonaCluster.jsx `
  src/research/ProgressArtifacts.jsx `
  src/research/StudyProgress.jsx `
  src/i18n/copy.js `
  docs/superpowers/specs/2026-07-28-realtime-persona-funnel-scheduler-design.md `
  docs/superpowers/plans/2026-07-28-realtime-persona-funnel-scheduler.md
```

Immediately run:

```powershell
git diff --cached --name-only
git diff --cached --check
```

If a listed existing file contains unrelated pre-session hunks, use `git add -p -- <path>` and stage only the new milestone hunks.

- [ ] **Step 7: Create the independent milestone commit**

```powershell
git commit -m "feat(research): optimize realtime persona funnel"
```

Expected: one commit containing only the approved SPEC, implementation plan, v2 funnel/scheduler implementation and tests.

- [ ] **Step 8: Report verification truthfully**

Final handoff must state:

- commit SHA;
- focused Python, frontend test and build results;
- no real TikHub/DeepSeek calibration was run;
- frozen Run `32536744-c15c-4495-b8d7-377004fd2b15` was read-only;
- remaining pre-existing tracked/untracked worktree changes;
- live local-10 calibration requires a separate explicit user authorization because it incurs external calls.

## Execution Gate

This plan does not authorize implementation by itself. After the user confirms the plan and chooses an execution mode, implementation must use `superpowers:test-driven-development` and either:

1. `superpowers:executing-plans` in the current session, with a review checkpoint after each Task; or
2. `superpowers:subagent-driven-development`, with a fresh implementation subagent and two-stage review per Task.

No real Provider calibration is part of either mode without a separate explicit approval.
