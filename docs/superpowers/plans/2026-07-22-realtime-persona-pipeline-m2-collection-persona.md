# Market Pilot 3.0 实时 Persona Pipeline M2：实时采集、证据与真实 Persona 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement this plan task-by-task. Do not dispatch subagents unless the user separately authorizes delegation. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 M1 持久任务骨架上交付一次性非 REDnote 来源确认、动态 Query 拆解、统一 TikHub/DeepSeek 客户端、稳定 DTO、预算驱动实时采集、不可变来源证据和真实 Persona 版本化。

**Architecture:** Preflight 先输出持久化研究草稿或来源确认状态；用户确认后 Worker 的 collecting/screening 步骤调用 Query Planner 和统一客户端。供应商原始响应只进入短期 cache；标准化快照不可变，研究 observation 记录本次实时发现；Evidence Service 将本人表达与上下文分离；Persona Service 以 `(source_platform, source_account_id)` upsert 稳定 Persona 并仅用新真实证据创建版本。

**Tech Stack:** Python dataclass/Pydantic、httpx、SQLite、M1 Repository/Worker、现有 DeepSeek/TikHub 服务、标准库 unittest 和固定 JSON fixture。

## Global Constraints

- M1 全部测试必须先通过。
- 日常测试只能使用假客户端、固定 DTO fixture 和临时 SQLite。
- 所有 TikHub 请求必须从 `REDnoteClient` 发出；`xhs_pipeline.py` 只可作为显式 legacy wrapper。
- Query 中出现“抖音”等词不等于指定抖音为证据来源；不得恢复静态平台黑名单。
- 用户含义不明确时停在来源确认状态，不创建 StudyRun。
- 每次确认的新研究都必须执行至少一次新 discovery observation；平台库或 cache 不能代替该动作。
- 不下载或分析图片/视频/音频；DTO 只保留媒体类型、数量和供应商结构化元数据。
- commit 步骤仅在用户批准里程碑 commit 后执行。

---

### Task 1: 建立稳定 REDnote DTO 和供应商解析 fixture

**Files:**
- Create: `collector/research/dto.py`
- Create: `collector/tests/fixtures/rednote/search_page.json`
- Create: `collector/tests/fixtures/rednote/post_detail.json`
- Create: `collector/tests/fixtures/rednote/comment_page.json`
- Create: `collector/tests/fixtures/rednote/account.json`
- Create: `collector/test_rednote_dto.py`

**Database migration:** 无；DTO 和 fixture 不访问数据库。

**Interfaces:**
- Produces: `AccountDTO`、`PostDTO`、`CommentDTO`、`ReplyDTO`、`SearchPageDTO`、`CommentPageDTO`
- Produces: `normalize_search_page(payload, fetched_at) -> SearchPageDTO`
- Produces: `normalize_post_detail(payload, fetched_at) -> tuple[PostDTO, AccountDTO]`
- Produces: `normalize_comment_page(payload, post_id, fetched_at) -> CommentPageDTO`
- Produces: `normalize_account(payload, fetched_at) -> AccountDTO`

- [ ] **Step 1: 写 DTO RED 测试**

```python
page = normalize_search_page(load_fixture("search_page.json"), FIXED_NOW)
check("post id", page.posts[0].source_post_id, "note-fixture-001")
check("published", page.posts[0].published_at, "2026-07-20T08:00:00Z")
check("fetched", page.posts[0].fetched_at, FIXED_NOW)
check("no media text", hasattr(page.posts[0], "ocr_text"), False)
comments = normalize_comment_page(load_fixture("comment_page.json"), "note-fixture-001", FIXED_NOW)
check("reply author", comments.comments[0].replies[0].source_account_id, "account-fixture-003")
```

Fixture 只含虚构 ID、虚构昵称和合成文本；禁止复制真实数据库行。

- [ ] **Step 2: 运行 RED 测试**

Run: `python test_rednote_dto.py`

Expected: FAIL，因为 DTO 与 normalizer 尚不存在。

- [ ] **Step 3: 实现不可变 DTO**

核心字段：

```python
@dataclass(frozen=True)
class PostDTO:
    source_platform: Literal["rednote"]
    source_post_id: str
    author_account_id: str
    title: str
    body_text: str
    tags: tuple[str, ...]
    published_at: str | None
    fetched_at: str
    media_types: tuple[str, ...]
    media_count: int
    provider_media_meta: dict[str, Any]
    internal_url: str | None

@dataclass(frozen=True)
class CommentDTO:
    source_comment_id: str
    source_post_id: str
    source_account_id: str
    text: str
    published_at: str | None
    fetched_at: str
    replies: tuple[ReplyDTO, ...]
```

Normalizer 遇到缺失 ID 返回 `invalid_response`，但允许缺失发布时间。媒体 URL 不进入用户 DTO；内部 direct URL 只在内部快照保存。

- [ ] **Step 4: 运行 GREEN 测试**

Run: `python test_rednote_dto.py`

Expected: search/post/comment/reply/account 解析、空字段和坏结构测试全部 PASS。

---

### Task 2: 实现统一 ModelClient 和 REDnoteClient

**Files:**
- Create: `collector/research/model_client.py`
- Create: `collector/research/rednote_client.py`
- Create: `collector/test_provider_clients.py`
- Modify: `collector/requirements.txt`

**Database migration:** 无；客户端通过 M1 Repository 写用量账本，不新增表或列。

**Interfaces:**
- Produces: `ModelClient.generate_json(request: ModelRequest) -> ModelResult`
- Produces: `REDnoteClient.search_posts(direction, cursor, call_key) -> SearchPageDTO`
- Produces: `REDnoteClient.fetch_post(post_id, call_key) -> tuple[PostDTO, AccountDTO]`
- Produces: `REDnoteClient.fetch_comments(post_id, cursor, call_key) -> CommentPageDTO`
- Produces: `REDnoteClient.fetch_account(account_id, call_key) -> AccountDTO`
- Both clients consume: `StudyRepository`, `PipelineConfig`, `study_run_id`, injected `httpx.Client`

- [ ] **Step 1: 写统一错误、重试和账本 RED 测试**

```python
transport = SequenceTransport([httpx.Response(429), httpx.Response(200, json=VALID_PAGE)])
result = client.search_posts(direction, None, "run1:search:d1:p1")
check("retried", transport.calls, 2)
check("one logical provider call", repo.count_provider_calls("run1"), 1)
check("two ledger attempts", repo.count_usage_attempts("run1"), 2)
```

再测 401/402 不重试、5xx 重试、timeout、坏 JSON、取消前不发请求、硬预算前不发请求、错误中无密钥。

- [ ] **Step 2: 运行 RED 测试**

Run: `python test_provider_clients.py`

Expected: FAIL，因为统一客户端不存在。

- [ ] **Step 3: 实现一次 logical call 的幂等流程**

```python
existing = repo.get_provider_call(call_key)
if existing and existing["status"] == "succeeded":
    return load_persisted_result(existing)
repo.assert_not_cancelled(study_run_id)
repo.assert_budget_allows(study_run_id, provider, operation, config)
call_id = repo.begin_provider_call(...)
response = http.send(...)
repo.record_provider_attempt(...)
repo.finish_provider_call(call_id, response_ref_type, response_ref_id)
```

每个客户端内部使用配置中的 Semaphore、timeout 和 retry 次数；业务模块不得自行创建新的并发池或重试循环。`ModelClient` 解析 usage token；`REDnoteClient` 每次 HTTP attempt 记录 `request_units=1`。

- [ ] **Step 4: 保持 credentials 边界**

TikHub key 只从 `TIKHUB_KEY` 读取；DeepSeek 继续调用现有 `ds_key.load_ds_key()` 的环境变量优先路径。测试只注入假 transport，不读取本地 key 文件。

- [ ] **Step 5: 运行 GREEN 测试**

Run: `python test_provider_clients.py`

Expected: 重试、限流、预算、取消、幂等和错误脱敏全部 PASS。

---

### Task 3: 实现 Preflight、一次性来源确认和动态 Query Planner

**Files:**
- Create: `collector/research/query_planner.py`
- Create: `collector/research/preflight.py`
- Modify: `collector/api/models.py`
- Modify: `collector/api/studies.py`
- Modify: `collector/gate.py`
- Create: `collector/test_research_preflight.py`
- Replace: `collector/test_gate.py`

**Database migration:** 无；确认结果写入 migration 001 的研究草稿/运行快照字段。

**Interfaces:**
- `POST /api/studies/preflight` body `PreflightIn(query, output_locale)`
- `POST /api/studies/preflight/{draft_id}/source-decision` body `SourceDecisionIn(decision)`
- Produces: `QueryPlanner.plan(query, output_locale) -> QueryPlan`
- Produces: `QueryPlan(research_question, requested_sources, target_constraints, search_directions)`

Pydantic 请求：

```python
class PreflightIn(BaseModel):
    query: constr(strip_whitespace=True, min_length=3, max_length=4000)
    output_locale: Literal["en", "zh-CN"]

class SourceDecisionIn(BaseModel):
    decision: Literal["accept_rednote", "decline", "unclear"]
```

- [ ] **Step 1: 写产品矩阵 RED 测试**

使用假 ModelClient 返回结构化 source intent：

```python
cases = [
  ("REDnote 用户怎么看抖音的新功能", "plan_ready"),
  ("请使用抖音评论研究这个功能", "source_confirmation_required"),
  ("请跨微博和知乎找证据", "source_confirmation_required"),
  ("What do REDnote users think about TikTok's feature?", "plan_ready"),
]
```

断言同一个 draft 最多产生一次确认；`unclear` 不创建 run；`decline` 返回 `contact_more_sources` code 且 draft=declined；`accept_rednote` 保留原主题、将来源固定为 rednote、返回 plan_ready。

- [ ] **Step 2: 运行 RED 测试**

Run: `python test_research_preflight.py`

Expected: FAIL，因为 Preflight 尚不存在。

- [ ] **Step 3: 实现 LLM 动态拆解 + Python 校验**

Model 输出契约：

```json
{
  "research_question": "string",
  "requested_sources": [{"platform": "rednote|douyin|weibo|zhihu|other", "is_evidence_source": true}],
  "target_constraints": [{"field": "region|age|identity|experience|occupation", "operator": "equals|contains|range", "value": "string"}],
  "search_directions": [{"direction_id": "d01", "query_zh": "string", "rationale_internal": "string"}]
}
```

Python 校验去空、去重、保留专有名词、限制 1–8 个方向、拒绝未知 constraint/operator、英文 Query 允许转为中文搜索表达。搜索词和 rationale 只保存在内部 plan，不进入用户 API。

- [ ] **Step 4: 将 gate.py 降级为 legacy 兼容入口**

删除 Tesla/竞品平台静态词表。`gate.route()` 只保留 chat 检测；研究 Query 返回 `{"kind":"plan_required"}` 并由 `/api/studies/preflight` 处理。禁止 gate 在生产调用供应商或决定主题是否可研究。

- [ ] **Step 5: 验证双语文案 code，不复制 locale 基础设施**

API 返回稳定 code：`rednote_preview_confirmation`、`contact_more_sources`、`source_decision_unclear`。确切中英文文案由 M4 写入现有 `src/i18n/copy.js`。Run:

```powershell
python test_research_preflight.py
python test_gate.py
```

Expected: 任意主题进入计划；明确其他证据来源只反问一次；关键词出现不触发拒绝；全部 PASS。

---

### Task 4: 增加不可变来源、观察、证据和 Persona migration 002

**Files:**
- Modify: `collector/research/schema.py`
- Create: `collector/research/evidence.py`
- Create: `collector/research/personas.py`
- Create: `collector/test_evidence_persona_schema.py`

**Database migration:** migration 002；创建来源快照、实时观察、规范化证据、稳定 Persona、不可变 Persona 版本、平台可见状态和 FTS5 索引。

**Interfaces:**
- Produces: `EvidenceService.store_snapshot(dto, provider_call_id) -> str`
- Produces: `EvidenceService.record_observation(run_id, snapshot_id, direction_id, fetched_at) -> str`
- Produces: `EvidenceService.create_person_expression(account_id, source_ref, text, context_ref) -> str`
- Produces: `PersonaService.upsert_real(account, evidence_ids, quality, now) -> tuple[persona_id, persona_version_id]`

- [ ] **Step 1: 写 migration 002 RED 测试**

断言创建表：`provider_cache`、`source_snapshots`、`study_source_observations`、`evidence_items`、`study_candidates`、`personas`、`persona_versions`、`persona_version_evidence`、`persona_search` FTS5。个人库表留给 migration 003，不在平台库迁移中提前创建。

- [ ] **Step 2: 实现 schema**

关键约束：

```sql
CREATE TABLE provider_cache(
  cache_key TEXT PRIMARY KEY,
  provider TEXT NOT NULL,
  operation TEXT NOT NULL,
  response_json TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  byte_count INTEGER NOT NULL CHECK(byte_count >= 0)
);
CREATE TABLE source_snapshots(
  id TEXT PRIMARY KEY,
  source_platform TEXT NOT NULL,
  source_type TEXT NOT NULL CHECK(source_type IN ('account','post','comment','reply')),
  source_object_id TEXT NOT NULL,
  parent_source_object_id TEXT,
  author_source_account_id TEXT,
  content_text TEXT,
  structured_json TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  provider_call_id TEXT NOT NULL,
  UNIQUE(source_platform,source_type,source_object_id,content_hash),
  FOREIGN KEY(provider_call_id) REFERENCES provider_calls(id)
);
CREATE TABLE study_source_observations(
  id TEXT PRIMARY KEY,
  study_run_id TEXT NOT NULL,
  source_snapshot_id TEXT NOT NULL,
  direction_id TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  UNIQUE(study_run_id,source_snapshot_id,direction_id),
  FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
  FOREIGN KEY(source_snapshot_id) REFERENCES source_snapshots(id)
);
CREATE TABLE evidence_items(
  id TEXT PRIMARY KEY,
  evidence_type TEXT NOT NULL CHECK(evidence_type IN ('person_expression','account_metadata')),
  source_snapshot_id TEXT NOT NULL,
  context_snapshot_id TEXT,
  attributed_source_account_id TEXT NOT NULL,
  text TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE(evidence_type,source_snapshot_id,content_hash),
  FOREIGN KEY(source_snapshot_id) REFERENCES source_snapshots(id),
  FOREIGN KEY(context_snapshot_id) REFERENCES source_snapshots(id)
);
CREATE TABLE study_candidates(
  id TEXT PRIMARY KEY,
  study_run_id TEXT NOT NULL,
  source_platform TEXT NOT NULL,
  source_account_id TEXT NOT NULL,
  account_snapshot_id TEXT,
  filter_status TEXT NOT NULL CHECK(filter_status IN ('pending','accepted','rejected','ambiguous')),
  filter_reason_code TEXT,
  audit_json TEXT NOT NULL,
  ephemeral_body_json TEXT,
  accepted_persona_id TEXT,
  expires_at TEXT NOT NULL,
  UNIQUE(study_run_id,source_platform,source_account_id),
  FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
  FOREIGN KEY(account_snapshot_id) REFERENCES source_snapshots(id),
  FOREIGN KEY(accepted_persona_id) REFERENCES personas(id)
);
CREATE TABLE personas(
  id TEXT PRIMARY KEY,
  persona_type TEXT NOT NULL CHECK(persona_type IN ('real','custom')),
  owner_user_id INTEGER,
  source_platform TEXT,
  source_account_id TEXT,
  source_origin TEXT NOT NULL CHECK(source_origin IN ('realtime','historical_import','custom','mock','dev_seed')),
  availability_status TEXT NOT NULL DEFAULT 'active' CHECK(availability_status IN ('active','source_unavailable','withdrawn')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(source_platform,source_account_id),
  CHECK((persona_type='real' AND owner_user_id IS NULL AND source_account_id IS NOT NULL)
     OR (persona_type='custom' AND owner_user_id IS NOT NULL AND source_account_id IS NULL))
);
CREATE TABLE persona_versions(
  id TEXT PRIMARY KEY,
  persona_id TEXT NOT NULL,
  version_no INTEGER NOT NULL,
  profile_json TEXT NOT NULL,
  evidence_digest TEXT NOT NULL,
  quality_json TEXT NOT NULL,
  created_reason TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE(persona_id,version_no),
  UNIQUE(persona_id,evidence_digest),
  FOREIGN KEY(persona_id) REFERENCES personas(id)
);
CREATE TABLE persona_version_evidence(
  persona_version_id TEXT NOT NULL,
  evidence_id TEXT NOT NULL,
  evidence_role TEXT NOT NULL CHECK(evidence_role IN ('identity','expression','experience','interest')),
  PRIMARY KEY(persona_version_id,evidence_id,evidence_role),
  FOREIGN KEY(persona_version_id) REFERENCES persona_versions(id),
  FOREIGN KEY(evidence_id) REFERENCES evidence_items(id)
);
CREATE VIRTUAL TABLE persona_search USING fts5(
  persona_version_id UNINDEXED,
  body,
  tokenize='trigram'
);
```

`source_snapshots` 以 `source_platform/source_type/source_object_id/content_hash` 唯一，不覆盖旧版本；`study_source_observations` 记录每次研究的新 fetched_at，即使快照内容 hash 已存在也能证明实时发现动作。

- [ ] **Step 3: 写身份与版本 RED 测试**

```python
p1, v1 = service.upsert_real(account("a1"), ["e1"], QUALITY, now1)
p2, v2 = service.upsert_real(account("a1"), ["e1", "e2"], QUALITY, now2)
check("stable persona", p2, p1)
check("new version", v2 == v1, False)
check("two accounts stay separate", service.upsert_real(account("a2"), ["e3"], QUALITY, now2)[0] == p1, False)
```

同一 evidence digest 重试返回同一 version；模型回答不能作为 `created_reason=real_evidence` 输入；没有本人有效表达只保留 study candidate，不创建 Persona。

- [ ] **Step 4: 实现真实 Persona upsert**

`persona_id` 使用 `uuid4().hex` 并加 `per_` 前缀；不可由 source id 推导。版本 profile 只含来源支持的稳定字段、表达风格、兴趣/经历信号和 evidence refs；不保存本次观点标签。

- [ ] **Step 5: 运行 schema/service GREEN**

Run: `python test_evidence_persona_schema.py`

Expected: migration 幂等、不可变快照、实时 observation、稳定身份和新版本测试全部 PASS。

---

### Task 5: 实现两阶段过滤和预算驱动采集循环

**Files:**
- Create: `collector/research/filters.py`
- Create: `collector/research/collector_service.py`
- Create: `collector/test_realtime_collection.py`

**Database migration:** 无；采集循环只写 migration 002 的来源、观察、证据和 Persona 表，以及 migration 001 的步骤/账本表。

**Interfaces:**
- Produces: `deterministic_filter(candidate) -> FilterDecision`
- Produces: `relevance_filter(candidate, plan, model_client) -> FilterDecision`
- Produces: `RealtimeCollector.collect(ctx: StepContext) -> CollectionCheckpoint`
- `CollectionCheckpoint` contains direction cursors, observations, valid_persona_ids, rounds, stop_reason

- [ ] **Step 1: 写过滤 RED 测试**

确定性拒绝：空文本、占位符、纯符号、重复、明显广告机器人、官方组织、批量营销；不得包含 Tesla 词表或正/负平衡规则。真实创作者、测评者、行业从业者保留，但 `account_category` 进入后续重排信号。

- [ ] **Step 2: 写采集停止 RED 测试**

使用假客户端产生 203 个账号，其中重复 2、无本人表达 1：

```python
checkpoint = collector.collect(ctx)
check("valid unique", len(checkpoint.valid_persona_ids), 200)
check("stop", checkpoint.stop_reason, "target_reached")
check("no extra search", fake.search_calls_after_200, 0)
```

另测 soft budget 停扩张、hard budget 禁止新调用、连续两轮低产出、provider 重试耗尽、用户取消；不足 200 返回实际数且 `used_mock=False`。

- [ ] **Step 3: 运行 RED 测试**

Run: `python test_realtime_collection.py`

Expected: FAIL，因为过滤和采集循环不存在。

- [ ] **Step 4: 实现循环**

每轮顺序固定：search page → post/detail/account → comments/replies/account → DTO → snapshot/observation → deterministic filter → ambiguous relevance → evidence → Persona upsert → yield 计算。每个外部 call 前调用 M1 的取消和硬预算检查；每轮完成写 checkpoint。

停止原因只能是：`target_reached`、`soft_budget`、`hard_budget`、`time_limit`、`low_yield`、`provider_unavailable`、`cancelled`。目标数按唯一有效 Persona 计算，不按帖子/候选数。

- [ ] **Step 5: 运行 GREEN 测试**

Run: `python test_realtime_collection.py`

Expected: 200、37、0、取消和 provider failure 五类 case 全部 PASS，且无 Mock 路径。

---

### Task 6: 把 legacy xhs_pipeline 收口到统一客户端

**Files:**
- Modify: `collector/xhs_pipeline.py`
- Create: `collector/test_xhs_legacy_adapter.py`

**Database migration:** 无；旧入口改为调用统一客户端，不再维护自己的新表结构。

**Interfaces:**
- Retains: `search_notes`、`get_note_detail`、`get_comments`、`cached_user`、`crawl` CLI for explicit legacy/demo use
- Changes: all provider HTTP is delegated to `REDnoteClient`; module contains no `requests.get(BASE + path)` or direct Authorization header

- [ ] **Step 1: 写禁止直连 RED 测试**

```python
source = Path("xhs_pipeline.py").read_text(encoding="utf-8")
check("no direct TikHub request", "requests.get(BASE + path" in source, False)
check("no Authorization construction", '"Authorization": f"Bearer {KEY}"' in source, False)
```

适配器测试注入 fake client，验证旧函数返回旧形状，便于 owner 工具继续使用。

- [ ] **Step 2: 实现 legacy wrapper**

删除模块级 TikHub/DeepSeek key、`_get`、Tesla tier1/tier2 正式过滤。`crawl()` 必须要求 `mode="demo"` 或 `mode="legacy_import"`，否则抛 `LegacyPathDisabled`；它不得写平台 Persona 库。

- [ ] **Step 3: 运行 GREEN**

Run: `python test_xhs_legacy_adapter.py`

Expected: 兼容签名和禁止直连测试 PASS。

---

### Task 7: 将 collecting/screening 处理器接入 Worker

**Files:**
- Create: `collector/research/handlers.py`
- Modify: `collector/research/worker.py`
- Create: `collector/test_research_m2_e2e.py`

**Database migration:** 无；处理器使用 migration 001–002 的既有结构。

**Interfaces:**
- Produces: `build_handlers(deps) -> dict[str, StepHandler]`
- `collecting` handler persists QueryPlan + CollectionCheckpoint
- `screening` handler finalizes valid evidence/Persona and returns `building_panel`

- [ ] **Step 1: 写 M2 fixture E2E RED 测试**

从已确认 plan 开始，用固定 7 人 fixture：其中 1 重复、1 只有基本资料、5 个有效 Persona。断言：发生新 observation；平台库有 5 个 stable persona；面板步骤尚未执行；StudyRun 到 `building_panel`；provider usage 与 fake calls 一致。

- [ ] **Step 2: 实现 handler 并跑 GREEN**

Run: `python test_research_m2_e2e.py`

Expected: 全部 PASS；无真实网络。

- [ ] **Step 3: 运行 M2 完整回归**

Run:

```powershell
python test_rednote_dto.py
python test_provider_clients.py
python test_research_preflight.py
python test_gate.py
python test_evidence_persona_schema.py
python test_realtime_collection.py
python test_xhs_legacy_adapter.py
python test_research_m2_e2e.py
python test_research_m1_e2e.py
```

Expected: 全部 PASS；真实 TikHub/DeepSeek 仍为 `NOT RUN`。

- [ ] **Step 4: 里程碑 commit 授权门**

仅在用户已批准里程碑 commit 时，显式 stage M2 文件：

```powershell
git add -- collector/research/dto.py collector/research/model_client.py collector/research/rednote_client.py collector/research/query_planner.py collector/research/preflight.py collector/research/evidence.py collector/research/personas.py collector/research/filters.py collector/research/collector_service.py collector/research/handlers.py collector/research/schema.py collector/research/worker.py collector/api/models.py collector/api/studies.py collector/gate.py collector/xhs_pipeline.py collector/requirements.txt collector/tests/fixtures/rednote/search_page.json collector/tests/fixtures/rednote/post_detail.json collector/tests/fixtures/rednote/comment_page.json collector/tests/fixtures/rednote/account.json collector/test_rednote_dto.py collector/test_provider_clients.py collector/test_research_preflight.py collector/test_gate.py collector/test_evidence_persona_schema.py collector/test_realtime_collection.py collector/test_xhs_legacy_adapter.py collector/test_research_m2_e2e.py
git commit -m "feat(research): add realtime REDnote persona discovery"
```

Expected: 不包含 `collector/data/`、数据库、真实响应、日志、图片或密钥。
