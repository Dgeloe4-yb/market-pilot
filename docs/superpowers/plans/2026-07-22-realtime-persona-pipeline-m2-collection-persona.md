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
- 只有符合显式证据来源语法的非 REDnote 请求才进入来源确认；模糊平台提及直接按 REDnote-only `plan_ready`，不得猜测或自动追问。
- 每次确认的新研究都必须执行至少一次新 discovery observation；平台库或 cache 不能代替该动作。
- 不下载或分析图片/视频/音频；DTO 只保留媒体类型、数量和供应商结构化元数据。
- commit 步骤仅在用户批准里程碑 commit 后执行。

## Execution Order Correction

按依赖顺序执行 `Task 1 → Task 4 → Task 2 → Task 3 → Task 5 → Task 6 → Task 7`。Task 2 的跨进程幂等结果加载必须使用 migration 002 的 `provider_cache`；不得在 migration 002 之前用进程内缓存或复用 `provider_calls.response_ref_id` 保存响应正文。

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
- Modify: `collector/research/repository.py`
- Modify: `collector/research/config.py`
- Modify: `collector/config/realtime_pipeline.v1.json`
- Modify: `collector/test_research_config.py`
- Modify: `collector/test_research_repository.py`

**Database migration:** 无；客户端通过 M1 Repository 写用量账本，并使用 migration 002 的内容寻址 `provider_cache`，不新增表或列。`httpx` 已在 `collector/requirements.txt` 中，无需改依赖文件。

**Interfaces:**
- Produces: `ModelClient.generate_json(request: ModelRequest) -> ModelResult`
- Produces: `REDnoteClient.search_posts(direction, cursor, call_key) -> SearchPageDTO`
- Produces: `REDnoteClient.fetch_post(post_id, call_key) -> tuple[PostDTO, AccountDTO]`
- Produces: `REDnoteClient.fetch_comments(post_id, cursor, call_key) -> CommentPageDTO`
- Produces: `REDnoteClient.fetch_account(account_id, call_key) -> AccountDTO`
- Both clients consume: `StudyRepository`, `PipelineConfig`, `study_run_id`, injected `httpx.Client`
- `ModelRequest` contains `call_key`, `operation`, immutable `messages`, `max_tokens`, `temperature`, and an optional local JSON-schema subset; `ModelResult` contains any schema-valid parsed JSON plus provider-reported input/output tokens. The supported schema keywords are exactly `type` (`object`、`array`、`string`、`integer`、`number`、`boolean`、`null`), `required`, `properties`, boolean `additionalProperties`, `items`, and `enum`; constructors reject unknown keywords and malformed schemas recursively.
- REDnote canonical requests are exact non-secret objects: search `{query,cursor}`、post `{post_id}`、comments `{post_id,cursor}`、account `{account_id}`；client 与 Evidence Service 复用 `canonical_request_json()`、`provider_request_hash()`、`provider_cache_key()`。
- Repository produces `get_completed_provider_result(..., now=injected_now)`、`reserve_provider_attempt(..., budget_config=config)`、`record_provider_success_with_cache(...)`；成功账本、内容寻址 cache 和 `provider_calls.response_ref_*` 在一个事务中完成，失败 attempt 继续使用 `record_provider_attempt(...)`。Reservation 返回数据库确定的 durable `attempt_no`，客户端不得使用进程内循环编号覆盖它；客户端不在 reservation 前另做预算预检。
- Provider persistence consumes: `canonical_request_json(request)`, `provider_request_hash(request)`, `provider_cache_key(provider, operation, request, raw_response)` from `research.evidence`

- [ ] **Step 1: 写统一错误、重试和账本 RED 测试**

```python
transport = SequenceTransport([httpx.Response(429), httpx.Response(200, json=VALID_PAGE)])
result = client.search_posts(direction, None, "run1:search:d1:p1")
check("retried", transport.calls, 2)
check("one logical provider call", repo.count_provider_calls("run1"), 1)
check("two ledger attempts", repo.count_usage_attempts("run1"), 2)
```

再测 401/402 不重试、5xx 重试、timeout、坏 JSON、取消前不发请求、硬预算前不发请求、错误中无密钥。
再测成功后跨进程重放不发 HTTP、不重复计费；成功引用的 cache 已删除或相对注入时钟已经过期时返回 `content_unavailable` 且不得重新调用供应商；新 logical call 得到相同内容时，在成功事务内删除同 cache key 的过期行再以当前完成时间重建；未过期内容继续跨 logical call 共享。同一 logical call 不得因 crash/retry 重复产生成功账本。

再测进程/claim epoch 切换后的 durable retry：只有 `timeout`、`rate_limited`、`provider_unavailable` 且总 attempt 未耗尽时，才从账本最大 `attempt_no + 1` 重绑新 live claim 并继续；认证、配额、invalid/content/unknown 和 `orphaned_reservation` 永不重放；耗尽时返回最后一个安全错误码且不触网。另测合法 JSON 的坏 REDnote 结构、raw response 中 `NaN`/`Infinity`、模型 schema 的 required/type/additionalProperties/enum/items 失败与回放重验证，全部必须结算 `invalid_response` failure ledger 且不写 success cache。Semaphore 上限、注入 timeout 以及 `KeyboardInterrupt`/`SystemExit` 不被转换成 provider failure 也必须有断言。

- [ ] **Step 2: 运行 RED 测试**

Run: `python test_provider_clients.py`

Expected: FAIL，因为统一客户端不存在。

- [ ] **Step 3: 实现一次 logical call 的幂等流程**

```python
existing = repo.get_provider_call(call_key)
if existing and existing["status"] == "succeeded":
    return load_persisted_result(existing)
repo.assert_not_cancelled(study_run_id)
reservation = repo.reserve_provider_attempt(..., budget_config=config)
response = http.send(...)
repo.record_provider_attempt(...)
cache_key = provider_cache_key(provider, operation, safe_request, response.json())
insert_immutable_provider_cache(cache_key, safe_request, response.json(), ...)
repo.finish_provider_call(call_id, response_ref_type, response_ref_id)
```

实际最小实现必须把“写成功 attempt + 写内容寻址 cache + 将 provider call 切换到 `response_ref_type='provider_cache'`”合并为 Repository 单事务；不得保留上述伪代码中的成功写入崩溃窗口。完成态重放必须按注入时钟拒绝过期行，并重新验证 cache key、provider、operation、request hash 和有限 JSON，再交给 DTO/Model parser。HTTP JSON 解析后、成功持久化前递归拒绝 `NaN`/`Infinity`；Model content 使用拒绝非有限常量的严格 `json.loads`，首次响应与重放使用同一本地 schema 验证器。

唯一硬预算门位于 `reserve_provider_attempt(..., budget_config=config)` 的 `BEGIN IMMEDIATE` 写事务内，并且只在确认将插入新的 HTTP attempt 时检查：TikHub 使用已完成/已预留的 request units 对照 `hard_provider_calls`，DeepSeek 使用 model call 数与已完成 token 对照 `hard_model_calls`、`hard_input_tokens`、`hard_output_tokens`。已有 nonretryable、retry exhausted 或 orphan logical call 必须先恢复其持久终态，不得被饱和预算覆盖；客户端只保留取消前置，不得再调用独立预算预检。软预算只供采集编排停止扩张，不由客户端把已授权原子调用改成软失败。

每个 operation 必须构造精确的非敏感 request allowlist，再调用公共 canonical/hash/cache-key helper；不得把 headers、Cookie、Bearer、API key 或其他 credential 写入 request/cache。相同 provider + operation + canonical request + canonical raw response 必须复用同一个 content-addressed cache key；新的逻辑调用可以引用同一 immutable cache row。每个客户端内部使用配置中的 Semaphore、timeout 和 retry 次数；业务模块不得自行创建新的并发池或重试循环。`ModelClient` 解析 usage token；`REDnoteClient` 每次 HTTP attempt 记录 `request_units=1`。

- [ ] **Step 4: 保持 credentials 边界**

TikHub key 只从 `TIKHUB_KEY` 读取；DeepSeek 继续调用现有 `ds_key.load_ds_key()` 的环境变量优先路径。测试只注入假 transport，不读取本地 key 文件。

- [ ] **Step 5: 运行 GREEN 测试**

Run: `python test_provider_clients.py`

Expected: 重试、限流、预算、取消、幂等和错误脱敏全部 PASS。

---

### Task 3: 实现 Preflight、一次性来源确认和 run 后动态 Query Planner

**Files:**
- Create: `collector/research/query_planner.py`
- Create: `collector/research/preflight.py`
- Modify: `collector/api/models.py`
- Modify: `collector/api/studies.py`
- Modify: `collector/gate.py`
- Modify: `collector/research/model_client.py`
- Modify: `collector/research/repository.py`
- Modify: `collector/research/config.py`
- Modify: `collector/config/realtime_pipeline.v1.json`
- Modify: `collector/test_research_config.py`
- Modify: `collector/test_research_repository.py`
- Modify: `collector/test_provider_clients.py`
- Modify: `collector/test_study_api.py`
- Create: `collector/test_research_preflight.py`
- Replace: `collector/test_gate.py`
- Modify: `collector/test_run.py`（仅替换与子 SPEC 冲突的静态 Tesla/平台拒绝断言；其余 legacy Gov3 wiring 断言保持）

**Database migration:** 无；来源确认和基础冻结计划写入 migration 001 的 `study_drafts.source_confirmation_json/plan_json`。Query Planner 的模型调用发生在 StudyRun 创建之后，由 collecting 步骤的 provider ledger/checkpoint 持久化；Preflight 不发外部请求。

**Interfaces:**
- `POST /api/studies/preflight` body `PreflightIn(query, output_locale)`
- `POST /api/studies/preflight/{draft_id}/source-decision` body `SourceDecisionIn(decision)`
- Produces: `QueryPlanner.plan(query, output_locale) -> QueryPlan`
- Produces: `QueryPlan(research_question, requested_sources, target_constraints, search_directions)`
- Produces: `PreflightService.create(user_id, query, output_locale, now) -> PreflightResult`
- Produces: `PreflightService.decide(user_id, draft_id, decision, now) -> PreflightResult`
- Consumes: versioned `query_planner.max_tokens=1800` candidate calibration（测试校准参数，不是产品 TBD）
- Freezes: `config_version=realtime-pipeline-v1-candidate-2`；Query Planner 触网前必须与注入 `PipelineConfig.config_version` 一致，旧 run 不得用新配置继续执行
- Repository performs draft state transitions atomically and ownership-safely；API/Service 不直接写 SQLite。

Pydantic 请求：

```python
class PreflightIn(BaseModel):
    query: constr(strip_whitespace=True, min_length=3, max_length=4000)
    output_locale: Literal["en", "zh-CN"]

class SourceDecisionIn(BaseModel):
    decision: Literal["accept_rednote", "decline", "unclear"]
```

- [ ] **Step 1: 写产品矩阵 RED 测试**

Preflight 产品矩阵不调用 ModelClient；使用开放但确定性的显式来源语法区分“研究对象/作者/地区”和“证据平台”。裸 `action + name + artifact` 只接受已知来源别名；未知英文来源必须是域名、专名或带 `platform/site/app` 标记，未知中文来源必须带 `平台/站点/应用` 或域名标记；`from/on` 不把普通主题或作者人群当来源，且 `in/at` 不作为平台位置介词。来源词汇不使用封闭平台列表，`采集用户评论` / `collect customer comments`、`Analyze Tesla reviews` 均不触发确认：

```python
cases = [
  ("REDnote 用户怎么看抖音的新功能", "plan_ready"),
  ("请使用抖音评论研究这个功能", "source_confirmation_required"),
  ("请跨微博和知乎找证据", "source_confirmation_required"),
  ("What do REDnote users think about TikTok's feature?", "plan_ready"),
  ("comments from FooBar", "source_confirmation_required"),
  ("请用微博评论研究这个功能", "source_confirmation_required"),
  ("请从微博评论中找证据", "source_confirmation_required"),
  ("采集用户评论来研究这个功能", "plan_ready"),
  ("comments from customers", "plan_ready"),
  ("comments from users on TikTok", "source_confirmation_required"),
  ("来自抖音用户的评论", "source_confirmation_required"),
  ("comments on pricing", "plan_ready"),
  ("comments from students", "plan_ready"),
  ("来自上海用户的评论", "plan_ready"),
  ("Analyze Tesla reviews", "plan_ready"),
  ("看看小红书上的用户反馈", "plan_ready"),
]
```

断言同一个 draft 最多产生一次确认；`unclear` 不创建 run；`decline` 返回 `contact_more_sources` code 且 draft=declined；`accept_rednote` 保留原主题、将来源固定为 rednote、返回 plan_ready。

除轻量投影测试外，必须在临时 SQLite 创建并确认真实 StudyRun、claim 到 `collecting`，用真实 ModelClient + 假 httpx transport 调 Query Planner；断言 provider call 的 run/stage/call key 与 usage ledger。Query Planner 在触网前必须通过 Repository 的 live-claim epoch/lease 读取冻结 plan，并逐字比较 `research_question/output_locale/config_version`；不存在的 run、未 claim、错误 stage、query/locale 与 run 冻结 plan 不一致、旧 run 与新注入配置不一致，均不得发送 HTTP 或占用 call key。Preflight 测试的 provider call 数始终为 0。

- [ ] **Step 2: 运行 RED 测试**

Run: `python test_research_preflight.py`

Expected: FAIL，因为 Preflight 尚不存在。

- [ ] **Step 3: 实现 run 后 LLM 动态拆解 + Python 校验**

Query Planner 只能在 StudyRun 创建后由 Worker 调用统一 ModelClient。Model 输出契约：

```json
{
  "research_question": "string",
  "requested_sources": [{"platform": "rednote|douyin|weibo|zhihu|other", "is_evidence_source": true}],
  "target_constraints": [{"field": "region|age|identity|experience|occupation", "operator": "equals|contains|range", "value": "string"}],
  "search_directions": [{"direction_id": "d01", "query_zh": "string", "rationale_internal": "string"}]
}
```

Python 校验要求 `research_question.strip()` 与冻结 Query 完全相同；constraint value 经 Unicode casefold 和空白归一化后必须是原 Query 中可追溯的字面值，并且字段语义必须处于显式目标人群上下文（例如“上海用户”，不能把“上海迪士尼”误当地区筛选；年龄只接受 `aged 15`、`15-year-old`、`15岁/年龄...` 等显式年龄语法，不能把 `iPhone 15 users` 的型号升级为年龄硬条件）。`identity`、`occupation`、`experience` 使用开放语法而非实体 allowlist：`experience` 只由 use/used/owned/bought/tried、`X owners|users|buyers`、`owners|users|buyers of X` 及对应中文使用/拥有/购买/体验语法证明；`occupation` 只由 work as、by profession、professionals/workers、职业/从事/从业等明确职业语法证明；其余处于主体动作位置的任意人群字面值归入 `identity`。如果模型在没有职业语法时把普通人群误填为 `occupation`，Python 确定性投影为 `identity`；显式经历或职业写入错误字段仍拒绝。完整字面值如 `Tesla owners` 紧邻主体动作时归入 `experience`，不能归入 identity/occupation。这些是已冻结的校验规则，不是产品 TBD。模型方向先验证为中文并按基础方向去重，Python 再把完整冻结 Query 以规范性锚点附加到每个投影 `query_zh`；因此普通英文可以合法翻译，任意小写品牌/主题与中文专名仍可审计保真，不依赖词长或开放式 stopword 黑名单猜测“普通词 vs 品牌”。同时限制 1–8 个方向并拒绝未知 constraint/operator。搜索词和 rationale 只进入 collecting checkpoint/内部 QueryPlan，不写入 Preflight 用户响应。

Preflight 使用零外部调用的确定性来源意图边界：平台名称仅作为研究对象出现时直接 `plan_ready`；只有明确要求非 REDnote 平台作为证据来源时进入 `source_confirmation_required`，不存在“模糊来源自动确认”。`reviews from Tesla owners`、`comments from Shanghai residents` 等“artifact + from/on + 人群短语”必须保留后缀上下文并按 cohort 处理，不能因首词大写误判为平台；带 platform/site/app 标记、域名或确切平台名的来源请求仍进入确认。基础冻结 `plan_json` 只保存原始研究问题、`requested_sources=['rednote']`、界面语言、`config_version` 和确认后的目标边界，不伪造尚未运行的搜索方向或模型约束。source-decision 端点只读取 draft 冻结的 locale/config，不重新加载当前配置；重复 accept 只有 canonical plan 与已冻结 plan 相同时幂等。所有 DeepSeek 调用仍关联创建后的 `study_run_id`，符合用量账本要求；`query_planner.max_tokens=1800` 从 versioned candidate config 注入 ModelRequest。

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
- Modify: `collector/test_research_schema.py`（将全局 schema 基线从 migration 001 升级为 001–002，保留并发、回滚、FK 与旧数据兼容断言）

**Database migration:** migration 002；创建来源快照、实时观察、规范化证据、稳定 Persona、不可变 Persona 版本、平台可见状态和 FTS5 索引。

**Interfaces:**
- Produces: `canonical_request_json(request) -> str`
- Produces: `provider_request_hash(request) -> str`
- Produces: `provider_cache_key(provider, operation, request, raw_response) -> str`
- Produces: `EvidenceService.store_snapshot(dto, provider_call_id) -> str`
- Produces: `EvidenceService.record_observation(run_id, snapshot_id, direction_id, fetched_at, provider_call_id) -> str`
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
  request_json TEXT NOT NULL CHECK(json_valid(request_json) AND json_type(request_json)='object'),
  response_json TEXT NOT NULL CHECK(json_valid(response_json)),
  fetched_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  byte_count INTEGER NOT NULL CHECK(
    byte_count >= 0 AND byte_count = length(CAST(response_json AS BLOB))
  )
);
CREATE TABLE source_snapshots(
  id TEXT PRIMARY KEY,
  source_platform TEXT NOT NULL CHECK(source_platform='rednote'),
  source_type TEXT NOT NULL CHECK(source_type IN ('account','post','comment','reply')),
  source_object_id TEXT NOT NULL,
  parent_source_object_id TEXT,
  author_source_account_id TEXT,
  content_text TEXT,
  structured_json TEXT NOT NULL CHECK(json_valid(structured_json)),
  content_hash TEXT NOT NULL CHECK(length(content_hash)=64),
  fetched_at TEXT NOT NULL,
  provider_call_id TEXT NOT NULL,
  UNIQUE(source_platform,source_type,source_object_id,content_hash),
  FOREIGN KEY(provider_call_id) REFERENCES provider_calls(id)
);
CREATE TABLE study_source_observations(
  id TEXT PRIMARY KEY,
  study_run_id TEXT NOT NULL,
  source_snapshot_id TEXT NOT NULL,
  provider_call_id TEXT NOT NULL,
  direction_id TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  UNIQUE(study_run_id,source_snapshot_id,direction_id),
  FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
  FOREIGN KEY(source_snapshot_id) REFERENCES source_snapshots(id),
  FOREIGN KEY(provider_call_id) REFERENCES provider_calls(id)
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
  source_origin TEXT NOT NULL CHECK(source_origin IN ('realtime','historical_import','custom')),
  availability_status TEXT NOT NULL DEFAULT 'active' CHECK(availability_status IN ('active','source_unavailable','withdrawn')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(source_platform,source_account_id),
  CHECK((persona_type='real' AND owner_user_id IS NULL
         AND source_platform='rednote' AND source_account_id IS NOT NULL
         AND source_origin IN ('realtime','historical_import'))
     OR (persona_type='custom' AND owner_user_id IS NOT NULL
         AND source_platform IS NULL AND source_account_id IS NULL
         AND source_origin='custom'))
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

`provider_cache.request_json` 保存非敏感的 canonical request object；Python helper 递归检查任意嵌套对象，migration 的 BEFORE INSERT trigger 使用 `json_tree` 做同一套大小写不敏感、精确键 denylist，拒绝 authorization、api_key、access_token、refresh_token、cookie(s)、headers、password、secret、bearer、tikhub_key、deepseek_key 等 credential 键，但不误拒绝 `max_tokens`。错误不得回显 credential value。`provider_calls.request_hash` 必须等于 canonical request JSON 的 SHA-256。`byte_count` 只计算原始 `response_json`。

`provider_cache.cache_key` 是 provider、operation、canonical request JSON 与 canonical raw response JSON 的内容地址。cache 行禁止 UPDATE、允许 retention DELETE；读取时必须重算 cache key，并同时匹配 `provider_calls.response_ref_id` 和 cache 行主键。因此删除后用原 key 重建不同正文必须失败，同内容重建仍可通过。相同正文的多个新 provider call 共享同一 cache key；fresh discovery 由新的 provider call 及其时间窗证明，不能要求 `cache.fetched_at` 等于本次 DTO/observation 时间。

`store_snapshot` 必须从缓存的 TikHub 原始响应按 operation 重新归一化，并仅在传入 DTO 与归一化结果完全一致时写入；`record_observation` 复用同一解析路径，且目标 snapshot 的 platform/type/object_id/content_hash 必须是该次响应的成员。operation/DTO 不匹配、request 非 canonical、hash/cache key 不匹配、响应畸形或无关 snapshot 均报 `UntrustedSourceError`。

正式来源链只允许 `production` 或 `integration` StudyRun 的成功 TikHub 调用；`fixture` 不得写入正式 snapshot、evidence 或 Persona。`source_snapshots` 以 `source_platform/source_type/source_object_id/content_hash` 唯一，不覆盖旧版本；`study_source_observations` 必须绑定本次 `StudyRun` 的成功 TikHub provider call，并记录新的 fetched_at。即使快照内容 hash 已存在，也必须有本次新 discovery call 才能证明实时发现动作。Observation 禁止 UPDATE、允许在短期引用清理时 DELETE；Persona 的身份列不可更新，只有 `availability_status` 和 `updated_at` 可变。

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
- Modify: `collector/research/query_planner.py`
- Modify: `collector/test_research_preflight.py`
- Modify: `collector/research/repository.py`
- Modify: `collector/test_research_repository.py`

**Database migration:** 无；采集循环只写 migration 002 的来源、观察、证据和 Persona 表，以及 migration 001 的步骤/账本表。

**Interfaces:**
- Produces: `deterministic_filter(candidate) -> FilterDecision`
- Produces: `relevance_filter(candidate, plan, model_client) -> FilterDecision`
- Produces: `QueryPlanner.expand(existing_plan, output_locale, yield_summary, expansion_round) -> tuple[SearchDirection, ...]`（只返回预算内新增方向）
- Produces: `RealtimeCollector.collect(ctx: StepContext) -> CollectionCheckpoint`
- Produces: `StudyRepository.record_study_candidate(...) -> dict` 与 `StudyRepository.get_usage_totals(study_run_id) -> dict`
- `CollectionCheckpoint` 精确序列化方向 cursor/page、耗尽方向、新增方向、observation、有效 Persona、已接受账号、采集/扩展轮次、七类 stop reason 和持久账本计数；拒绝未知字段或 Mock 标记。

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

另测 soft budget 停扩张、hard budget 禁止新调用、连续两轮低产出、provider 重试耗尽、用户取消；不足 200 返回实际数且 `used_mock=False`。软预算只读取持久 `usage_ledger` 汇总：每个潜在的新 Provider logical call 前必须重新同步 durable usage，达到 `soft_provider_calls` 后不得进入客户端、HTTP、reservation 或 ledger；精确已完成 logical call 的 cache replay 仍允许执行且新增 usage 为零。多帖子、多评论分页在页中触达 soft budget 时必须诚实保存部分进度，不推进整页 cursor/page；多 attempt/request unit 在一次原子调用后立即反映，重启不能依赖进程内 `+1`。页中取消或硬预算同样不得推进整页 cursor；耗尽 sentinel、已接受账号和扩展轮次必须跨重启保真。已接受作者的新帖子仍采集评论者，不得按作者跳过整帖。低产出反馈扩展复用 collecting 阶段统一 `ModelClient`；相同反馈和 round 产生相同稳定 call key，round 或反馈变化必须产生不同 key。模型返回必须逐项保持冻结的 `research_question`、`target_constraints` 和来源边界；方向保持中文、总数 1–8、按规范化搜索表达去重，且不得复用既有 direction ID。`max_expansion_rounds` 只限制反馈扩展，不限制普通分页轮次。

- [ ] **Step 3: 运行 RED 测试**

Run: `python test_realtime_collection.py`

Expected: FAIL，因为过滤和采集循环不存在。

- [ ] **Step 4: 实现循环**

每轮顺序固定：search page → post/detail/account → comments/replies/account → DTO → snapshot/observation → deterministic filter → ambiguous relevance → evidence → Persona upsert → candidate audit → yield 计算。地域、年龄、身份、使用经历、职业硬条件只有明确本人证据才可确定性通过；纯主题/地点/产品提及进入严格相关性判断，明确反证或完全无证据拒绝，模型猜测不能补字段。预算允许且反馈表明需要扩展时，调用 `QueryPlanner.expand(...)`，仅把返回的新增方向并入 checkpoint；扩展不得重写既有计划或用户确认边界。每个潜在的新 Provider call 前先检查取消/时间、同步持久 usage，再执行 soft gate 和 M1 原子 hard gate；精确成功 replay 在 soft gate 外零成本恢复。每个原子外呼或 replay 后再次同步持久 usage；页中停止不推进整页 cursor/page，每轮完整完成后写 checkpoint。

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

- [x] **Step 1: 写 M2 fixture E2E RED 测试**

从已确认 plan 开始，在临时 SQLite 中注入固定 7 人 fixture 和 fake client：其中 1 重复、1 只有基本资料、5 个有效 Persona。为覆盖正式写入契约，测试中的 StudyRun 使用 `execution_mode='production'`；fixture 仅替代外部 I/O，不得使用 `fixture` mode 写正式 snapshot、evidence 或 Persona。断言：发生新 observation；平台库有 5 个 stable persona；面板步骤尚未执行；StudyRun 到 `building_panel`；provider usage 与 fake calls 一致。

- [x] **Step 2: 实现 handler 并跑 GREEN**

Run: `python test_research_m2_e2e.py`

Expected: 全部 PASS；无真实网络。

- [x] **Step 3: 运行 M2 完整回归**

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

**Task 7 实施进度（2026-07-23）：**

- 已完成 `collecting`/`screening` production handler、版本化 QueryPlan + CollectionCheckpoint envelope、plan-first checkpoint、跨 Worker 重启与正式资产交接校验；M2 registry 仅包含 `collecting`/`screening`，默认 CLI 在 M3 补齐 `building_panel`/`answering`/`synthesizing` 前 fail closed，不领取或改变任何 run。
- 经实施审查确认的最小 scope 扩展：`StudyRepository.validate_collection_assets(...)` 负责活租约、精确 observation/persona 集合与任一合法 Persona version 的本研究可归因证据校验；`query_planner.restore_query_plan(...)` 让首次计划和持久化恢复使用同一冻结边界；相应 Repository/Worker 回归同步更新。无数据库迁移。
- 重启 E2E 使用 production StudyRun、真实 `ModelClient`/`REDnoteClient`/Repository/Evidence/Persona 服务和 `httpx.MockTransport`：首 Worker 在 durable search 后中断，第二 Worker 恢复时 Query Planner 与 search HTTP/usage 均不重复，最终 7 个账号出现（1 重复、1 仅基本资料、5 有效）形成 5 个 stable Persona 并停在 `building_panel`。
- 聚焦结果：`test_research_m2_e2e.py` 8/8、`test_research_repository.py` 196/196、`test_research_worker.py` 76/76、`test_research_m1_e2e.py` 27/27、`test_realtime_collection.py` 37/37、`test_provider_clients.py` 32/32、`test_xhs_legacy_adapter.py` 10/10；新增 E2E 使用真实 Repository/客户端与 `httpx.MockTransport` 证明 soft gate 后没有新 HTTP/ledger，精确 search replay 零成本；真实 TikHub/DeepSeek 为 `NOT RUN`。
- 后续审查点：默认 provider client 的显式资源生命周期由后续里程碑统一处理；Task 7 不在仍可能调用 client 时提前关闭连接。

- [ ] **Step 4: 里程碑 commit 授权门**

仅在用户已批准里程碑 commit 时，显式 stage M2 文件：

```powershell
git add -- collector/research/config.py collector/config/realtime_pipeline.v1.json collector/research/repository.py collector/research/dto.py collector/research/model_client.py collector/research/rednote_client.py collector/research/query_planner.py collector/research/preflight.py collector/research/evidence.py collector/research/personas.py collector/research/filters.py collector/research/collector_service.py collector/research/handlers.py collector/research/schema.py collector/research/worker.py collector/api/models.py collector/api/studies.py collector/gate.py collector/xhs_pipeline.py collector/requirements.txt collector/tests/fixtures/rednote/search_page.json collector/tests/fixtures/rednote/post_detail.json collector/tests/fixtures/rednote/comment_page.json collector/tests/fixtures/rednote/account.json collector/test_research_config.py collector/test_research_repository.py collector/test_research_schema.py collector/test_research_worker.py collector/test_rednote_dto.py collector/test_provider_clients.py collector/test_research_preflight.py collector/test_study_api.py collector/test_gate.py collector/test_run.py collector/test_evidence_persona_schema.py collector/test_realtime_collection.py collector/test_xhs_legacy_adapter.py collector/test_research_m2_e2e.py docs/superpowers/plans/2026-07-22-realtime-persona-pipeline-m2-collection-persona.md
git commit -m "feat(research): add realtime REDnote persona discovery"
```

Expected: 不包含 `collector/data/`、数据库、真实响应、日志、图片或密钥。
