# Market Pilot 3.0 实时 Persona Pipeline M5：迁移、保留、真实校准与验收计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement this plan task-by-task. Do not dispatch subagents unless the user separately authorizes delegation. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 完成旧 `gov_agents` 审核迁移工具、短期数据清理、全链路恢复/幂等验收、真实 TikHub+DeepSeek 集成、目标 200 人真实研究、参数校准和最终交付证据。

**Architecture:** 旧库始终只读，CLI 先生成内部迁移批次和重新验证状态，只有显式管理员审批批次才能写平台 Persona 库。清理器只删除未被 PersonaVersion/报告引用的短期 cache。真实测试通过显式环境门和用户成本确认运行，输出写入 `.local/` 与 ignored SQLite；校准工具将观测值转为新的 `calibrated` 配置版本。

**Tech Stack:** Python、SQLite、M1–M4 服务、unittest、PowerShell、现有双语前端构建、可选 systemd 模板（需单独生产配置授权）。

## Global Constraints

- 旧 `collector/data/tesla/tesla.db` 和备份库只读；不得就地更新或删除。
- 本地环境不得直接写正式平台库；迁移 fixture 使用临时 SQLite，真实预览输出到 `.local/`。
- 真实 Persona 迁移必须经过重新验证和管理员批准；旧 Tesla 字段/richness 结论不直接继承。
- 任何真实 TikHub/DeepSeek 调用前必须给用户展示范围、最大调用/Token、预计成本和停止条件，并获得明确确认。
- 真实研究未运行时必须报告 `NOT RUN`，不得声称端到端完成。
- 生产配置、push 和部署分别需要明确授权；计划确认不自动授权。
- commit 步骤仅在用户批准里程碑 commit 后执行。

---

### Task 1: 增加审核迁移 migration 004 和 CLI

**Files:**
- Modify: `collector/research/schema.py`
- Create: `collector/research/legacy_import.py`
- Create: `collector/import_legacy_personas.py`
- Create: `collector/test_legacy_persona_import.py`

**Database migration:** migration 004；创建导入批次、审核决策、撤回记录和导入 provenance，并以批准批次外键阻止未审核数据进入平台 Persona 库。

**Interfaces:**
- CLI preview: `python import_legacy_personas.py preview --source PATH --target PATH --output .local/import-preview.json`
- CLI validate: `python import_legacy_personas.py validate --batch BATCH_ID --target PATH`
- CLI approve: `python import_legacy_personas.py approve --batch BATCH_ID --target PATH --reviewer REVIEWER_ID`
- CLI import: `python import_legacy_personas.py import --batch BATCH_ID --target PATH --confirm-approved-batch BATCH_ID`
- CLI withdraw: `python import_legacy_personas.py withdraw --batch BATCH_ID --target PATH --reason TEXT`

- [ ] **Step 1: 写只读与审批 RED 测试**

用临时 legacy fixture DB：

```python
before = sha256(source_path)
batch = importer.preview(source_path, target_path)
check("source unchanged", sha256(source_path), before)
check("nothing imported", repo.count_platform_personas(), 0)
check("needs validation", batch.status, "draft")
check("import before approval blocked", raises(BatchNotApproved, lambda: importer.import_batch(batch.id)), True)
```

- [ ] **Step 2: 实现 migration 004**

```sql
CREATE TABLE legacy_import_batches(
  id TEXT PRIMARY KEY,
  source_path_hash TEXT NOT NULL,
  source_db_hash TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('draft','validated','approved','imported','withdrawn')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  imported_at TEXT,
  withdrawn_at TEXT,
  UNIQUE(source_db_hash)
);
CREATE TABLE legacy_import_items(
  id TEXT PRIMARY KEY,
  batch_id TEXT NOT NULL,
  source_ref_hash TEXT NOT NULL,
  revalidation_status TEXT NOT NULL CHECK(revalidation_status IN ('pending','valid','rejected')),
  rejection_reason_code TEXT,
  proposed_profile_json TEXT NOT NULL,
  proposed_evidence_json TEXT NOT NULL,
  imported_persona_id TEXT,
  imported_persona_version_id TEXT,
  UNIQUE(batch_id,source_ref_hash),
  FOREIGN KEY(batch_id) REFERENCES legacy_import_batches(id),
  FOREIGN KEY(imported_persona_id) REFERENCES personas(id),
  FOREIGN KEY(imported_persona_version_id) REFERENCES persona_versions(id)
);
CREATE TABLE legacy_import_reviews(
  id TEXT PRIMARY KEY,
  batch_id TEXT NOT NULL,
  reviewer_user_id INTEGER NOT NULL,
  decision TEXT NOT NULL CHECK(decision IN ('approve','withdraw')),
  reason TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  FOREIGN KEY(batch_id) REFERENCES legacy_import_batches(id),
  FOREIGN KEY(reviewer_user_id) REFERENCES app_users(id)
);
CREATE TABLE legacy_persona_provenance(
  batch_id TEXT NOT NULL,
  item_id TEXT NOT NULL,
  persona_id TEXT NOT NULL,
  persona_version_id TEXT NOT NULL,
  active INTEGER NOT NULL CHECK(active IN (0,1)),
  PRIMARY KEY(batch_id,item_id),
  FOREIGN KEY(batch_id) REFERENCES legacy_import_batches(id),
  FOREIGN KEY(item_id) REFERENCES legacy_import_items(id),
  FOREIGN KEY(persona_id) REFERENCES personas(id),
  FOREIGN KEY(persona_version_id) REFERENCES persona_versions(id)
);
```

不得把旧真实昵称写入用户投影。批次审批/撤回只追加 `legacy_import_reviews` 审计记录；不得覆盖既有 review。

- [ ] **Step 3: 实现重新验证与显式审批**

`validate` 使用 M2 `REDnoteClient` 检查来源仍可访问并重新跑当前质量规则；无凭据或未获真实成本确认时命令拒绝运行，不能假装 validated。`approve` 只允许所有 item 为 `valid/rejected` 且至少一个 valid；`import` 只导入 valid item，source_origin=`historical_import`。

- [ ] **Step 4: 实现撤回**

撤回将本批次创建的平台 membership 归档、Persona 标记不可自动入选；历史面板与报告快照保留。不同批次共同引用同一 Persona 时不得删除实体。

- [ ] **Step 5: 运行 GREEN**

Run: `python test_legacy_persona_import.py`

Expected: 只读、审批门、部分拒绝、幂等导入和撤回测试全部 PASS。

---

### Task 2: 实现短期 cache/候选清理并保护正式证据

**Files:**
- Create: `collector/research/maintenance.py`
- Create: `collector/test_research_retention.py`

**Database migration:** 无；清理器只删除 migration 001–002 中已过期且未被正式研究引用的短期数据。

**Interfaces:**
- Produces: `cleanup_ephemeral(repo, now, config) -> CleanupResult`
- Deletes only expired unreferenced `provider_cache`、未采用候选全文和临时 provider raw response

- [ ] **Step 1: 写保留矩阵 RED 测试**

```python
result = cleanup_ephemeral(repo, day_8, config)
check("expired cache deleted", repo.has_cache("old-unreferenced"), False)
check("persona evidence kept", repo.has_snapshot("persona-linked"), True)
check("report evidence kept", repo.has_snapshot("report-linked"), True)
check("filter audit kept without body", repo.filter_record("rejected")["body"], None)
```

- [ ] **Step 2: 实现短事务清理**

先选出明确未被 `persona_version_evidence/finding_links/study_panel_members` 引用的 ids，再分批删除；每批 100 条并提交。不得删除 source snapshot 的被引用版本。

- [ ] **Step 3: 接入 Worker 安全点并跑 GREEN**

Worker 启动和每个 terminal run 后调用一次 cleanup；这不是 Persona 全库重爬。Run: `python test_research_retention.py`

Expected: 保留矩阵和幂等清理全部 PASS。

---

### Task 3: 建立 fixture 全链路、重启、幂等和禁止能力验收

**Files:**
- Create: `collector/test_realtime_pipeline_acceptance.py`
- Create: `collector/test_forbidden_dependencies.py`
- Modify: `package.json`

**Database migration:** 无；验收从空临时库顺序应用 migration 001–004。

**Interfaces:**
- Fixture E2E runs Preflight → confirm → Worker restart → report_ready using temp SQLite
- Forbidden dependency test scans runtime imports/config

- [ ] **Step 1: 写完整 fixture E2E**

覆盖：任意品牌 Query；非 REDnote 一次确认 accept/decline/unclear；新 observation；37 人实际面板；3 技术失败；34 分母；同一提交幂等；Worker 在 collection/answer 各重启一次；取消后无新调用；报告可回 panel/version/evidence；金额保留且无 ID/昵称/IP/URL。

- [ ] **Step 2: 写禁止能力测试**

```python
FORBIDDEN = ["redis", "celery", "chromadb", "faiss", "pinecone", "qdrant", "weaviate", "sentence_transformers", "open_clip", "pytesseract", "easyocr", "whisper"]
check("runtime imports clean", scan_imports("collector/research", FORBIDDEN), [])
check("frontend deps clean", scan_package_json(FORBIDDEN), [])
check("no auto mock", scan_calls("collector/research", ["ensure_research_db", "dev_seed"]), [])
```

- [ ] **Step 3: 运行完整本地验证**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python test_realtime_pipeline_acceptance.py
python test_forbidden_dependencies.py
Get-ChildItem -Filter 'test_research_*.py' | ForEach-Object { python $_.FullName; if ($LASTEXITCODE -ne 0) { throw "failed: $($_.Name)" } }
Set-Location "D:\market pilot\realtime-pipeline.local"
npm.cmd test
npm.cmd run build
git diff --check
```

Expected: 全部 PASS；没有网络调用。浏览器证据按 M4 结果报告 PASS 或 `NOT RUN`。

---

### Task 4: 建立真实集成测试的显式环境门

**Files:**
- Create: `collector/integration/test_real_rednote_client.py`
- Create: `collector/integration/test_real_model_client.py`
- Create: `collector/integration/test_real_pipeline_smoke.py`
- Create: `collector/integration/README.md`

**Database migration:** 无；真实测试仅使用临时或忽略的 SQLite，并从空库应用 migration 001–004。

**Interfaces:**
- Requires: `MP_RUN_REAL_INTEGRATION=1`
- Requires: `MP_REAL_TEST_APPROVAL_ID` 必须是本次用户确认真实 API 成本后记录的非空批准标识；测试在变量为空时直接 skip。
- Uses: `TIKHUB_KEY` and existing DeepSeek key loader
- Writes: only ignored `.local/integration/` and temp/ignored SQLite

- [ ] **Step 1: 写默认 skip 测试**

未设置两个 gate 时，三个测试必须 `unittest.skip` 并打印 `NOT RUN: real API approval gate is closed`；不得读取 key 或创建 provider call。

- [ ] **Step 2: 实现 smoke 范围**

真实 smoke 只允许：1 个 Query Planner 调用、1 页 REDnote 搜索、最多 2 个 post detail、最多 1 页 comments、最多 5 个 account、最多 3 个 Persona response、1 个 report composer。硬限制在测试代码和 config overlay 双重检查。

- [ ] **Step 3: 验证默认门**

Run:

```powershell
python -m unittest integration.test_real_rednote_client integration.test_real_model_client integration.test_real_pipeline_smoke -v
```

Expected: 测试进程 PASS，3 个 case 明确 SKIPPED/NOT RUN；真实 API 请求数为 0。

---

### Task 5: 实现校准工具和确定性选值规则

**Files:**
- Create: `collector/research/calibration.py`
- Create: `collector/calibrate_realtime_pipeline.py`
- Create: `collector/test_pipeline_calibration.py`

**Database migration:** 无；校准读取已完成 run 的只读指标并输出版本化 JSON，不改研究记录。

**Interfaces:**
- CLI: `python calibrate_realtime_pipeline.py --run-id RUN --labels .local/review-labels.json --out collector/config/realtime_pipeline.v1.calibrated.json`
- Produces: calibrated config plus metrics/audit digest

- [ ] **Step 1: 写算法 RED 测试**

```python
cfg = calibrate(metrics, labels, candidate)
check("status", cfg.calibration_status, "calibrated")
check("timeout", cfg.rednote.timeout_seconds, 60)  # fixture p95=30 → ceil(2*p95)
check("hard above soft", cfg.budget.hard_provider_calls > cfg.budget.soft_provider_calls, True)
check("quality precision", evaluate(cfg.quality.minimum_score, labels).precision >= .95, True)
```

- [ ] **Step 2: 实现确定性规则**

- timeout：`ceil(clamp(2*p95_latency, 30, 180))`。
- retry：瞬时错误率 `<=5%` 用 2 次，`>5%` 用 3 次；认证/支付错误永不重试。
- soft budget：实际成功研究调用量 `ceil(actual*1.10)`；hard budget：`ceil(max(soft*1.20, actual+5))`。
- concurrency：从本次 run 已观测并发桶中选择没有 429 且吞吐最高者；没有合格桶则校准失败。
- quality threshold：在人工标注样本上选择 precision `>=0.95` 时 recall 最高的阈值；没有合格阈值则校准失败。
- richness weight：在 `[0,0.05,0.10,0.15,0.20]` 网格中选择同一 precision 条件下 F1 最高者。
- retention：按观测日增量和 `ephemeral_byte_budget` 计算可承受天数，上限分别为 candidate 7 天、raw/temp 1 天，下限 1 天。
- 代表回答数：在人工覆盖标注上选择覆盖所有占比 `>=10%` 观点所需的最小值，上限 12；分页固定从候选 25 起，仅当单页投影 JSON 超过 256 KiB 才降为 20。

- [ ] **Step 3: 输出审计记录**

配置必须包含 `calibrated_from_run_id`、metrics SHA-256、labels SHA-256、generated_at；若真实 run 或人工 labels 缺失，命令失败，不得输出 calibrated 状态。

- [ ] **Step 4: 运行 GREEN**

Run: `python test_pipeline_calibration.py`

Expected: 边界、失败条件、重复输入同输出全部 PASS。

---

### Task 6: 第一次真实 API 成本确认门

**Files:**
- No code changes

**Database migration:** 无；这是显式授权门。

**Interfaces:**
- Input: M1 candidate config,真实 smoke Query,最大调用/Token和停止条件
- Output: 用户明确批准或拒绝

- [ ] **Step 0: 运行未授权失败测试**

Run:

```powershell
$env:MP_RUN_REAL_INTEGRATION=''
$env:MP_REAL_TEST_APPROVAL_ID=''
python -m unittest integration.test_real_pipeline_smoke -v
```

Expected: 测试只报告 skip/NOT RUN，provider fake 计数和真实账本计数均为 0；任何网络调用都使测试 FAIL。

- [ ] **Step 1: 在任何真实调用前向用户报告**

必须列出：

- smoke Query 及其不会包含秘密/真实用户私有文本的说明；
- TikHub 上限：搜索 1、post detail 2、comments 2、account 5，共最多 10 个 request attempt；
- DeepSeek 上限：Query Planner 1、Persona response 3、Report 1，共最多 5 个 logical calls；
- 超时、错误、取消或达到任一上限立即停止；
- 以当时有效供应商价格计算的预计成本区间；价格必须在执行时重新核验，不能使用本计划中的历史估计。

- [ ] **Step 2: 等待明确确认**

未确认或拒绝：跳过 Task 7–8 的真实调用，最终写 `真实 API：NOT RUN pending user approval`。确认后才设置两个环境门。

---

### Task 7: 运行真实 smoke 并修复契约问题

**Files:**
- Allowed Modify: `collector/research/dto.py`
- Allowed Modify: `collector/research/rednote_client.py`
- Allowed Modify: `collector/research/model_client.py`
- Allowed Modify: `collector/integration/test_real_rednote_client.py`
- Allowed Modify: `collector/integration/test_real_model_client.py`
- Allowed Modify: `collector/integration/test_real_pipeline_smoke.py`
- Create ignored outputs only under: `.local/integration/`

**Database migration:** 无；若 smoke 暴露 schema 问题则停止并报告，不在真实测试阶段临时发明 migration 005。

**Interfaces:**
- Input: Task 6 已批准的 smoke 范围、真实供应商响应和显式环境门。
- Output: 三个真实集成测试 PASS，或带结构化 provider 错误和实际调用计数的 FAIL。

- [ ] **Step 1: 运行真实 smoke**

Run:

```powershell
$env:MP_RUN_REAL_INTEGRATION='1'
if ([string]::IsNullOrWhiteSpace($env:MP_REAL_TEST_APPROVAL_ID)) { throw '先将本次用户批准标识写入 MP_REAL_TEST_APPROVAL_ID' }
python -m unittest integration.test_real_rednote_client integration.test_real_model_client integration.test_real_pipeline_smoke -v
```

Expected: Query 拆解、DTO、帖子/评论/回复/账号关系、一人一调用、账本、非 REDnote 确认、无多模态、无向量依赖全部 PASS；实际调用量不超过 Task 6 上限。

- [ ] **Step 2: 只修真实暴露的契约差异**

按 TDD 先将供应商差异写入匿名 fixture 和失败测试，再用 `apply_patch` 修 normalizer/client；不得把真实响应、ID、昵称、URL 或内容提交 Git。

- [ ] **Step 3: 重跑聚焦及本地全量测试**

Expected: real smoke PASS；所有 fixture 回归 PASS。

---

### Task 8: 请求并运行目标 200 人真实研究

**Files:**
- Create: `collector/integration/run_real_study.py`
- Outputs only: `.local/real-study/{actual_run_id}/`，并将实际 run id 写入 `.local/real-study/latest-run-id.txt`。

**Database migration:** 无；研究使用已应用 migration 001–004 的忽略数据库。

**Interfaces:**
- CLI: `python integration/run_real_study.py --query-file .local/approved-query.txt --target 200 --approval-id ID`
- Stops at target 200、candidate config hard budget/time limit、low yield、provider unavailable or user cancellation

- [ ] **Step 1: 给用户第二份具体成本范围并确认**

使用 smoke 实际平均请求/Persona、Token/response、重试率计算 200 目标的预计区间，同时列出 candidate hard budget 的绝对最大成本。未明确确认不得运行。

- [ ] **Step 2: 执行真实研究**

运行时每个业务阶段写持久 checkpoint；在 Worker 进入 answering 中段后执行一次受控进程重启，验证恢复不重复 TikHub/response/report logical call。

Run:

```powershell
if ([string]::IsNullOrWhiteSpace($env:MP_REAL_TEST_APPROVAL_ID)) { throw '先记录本次目标 200 研究的用户批准标识' }
if (-not (Test-Path '.local/approved-query.txt')) { throw '缺少已批准且不含私密用户内容的 query 文件' }
python integration/run_real_study.py --query-file .local/approved-query.txt --target 200 --approval-id $env:MP_REAL_TEST_APPROVAL_ID
```

- [ ] **Step 3: 自动验收**

断言：新实时 observation；无静态主题闸；最多 200；不足时无 Mock；真实成功分母；技术失败独立；模拟回答不进 source excerpt；report 回到 panel/version/evidence；重复提交/恢复不重复计费；用户投影无账号 ID/昵称/IP/URL且金额保留。

- [ ] **Step 4: 人工质量审查**

从有效 Persona 分层抽 30 个，标注身份可归属、本人表达、目标条件、档案不编造；审查全部 Finding 的 response/evidence link；标注代表回答观点覆盖。自动 PASS 不能替代该步骤。

Expected: 达到 200 时停止；未达到 200 时以实际人数验收；0 Persona 或 0 success 时无报告并判本次研究未完成。

---

### Task 9: 生成 calibrated config 并完成最终全量验收

**Files:**
- Create after successful real run: `collector/config/realtime_pipeline.v1.calibrated.json`
- Modify: `collector/config/realtime_pipeline.v1.json`
- Modify: `handoff.md`
- Create: `docs/verification/2026-07-22-realtime-persona-pipeline.md`

**Database migration:** 无；本任务只生成校准配置、运行全量验证并更新交付证据。

**Interfaces:**
- Input: fixture 全链路结果；若获批并成功运行真实研究，再加入实际 run 指标和人工标签。
- Output: candidate config 始终保留；真实研究成功时另产出 calibrated config；最终验证文档对每项写 PASS、FAIL 或 NOT RUN。

- [ ] **Step 1: 运行校准工具**

Run:

```powershell
$runId = (Get-Content '.local/real-study/latest-run-id.txt' -Raw).Trim()
if ([string]::IsNullOrWhiteSpace($runId)) { throw 'latest-run-id.txt 未记录真实 run id' }
python calibrate_realtime_pipeline.py --run-id $runId --labels ".local/real-study/$runId/review-labels.json" --out collector/config/realtime_pipeline.v1.calibrated.json
```

Expected: 输出 `calibration_status=calibrated`、run/metrics/labels digest，且所有 config 测试 PASS。若真实研究未运行，本步骤不创建 calibrated 文件。

- [ ] **Step 2: 运行最终验证**

Run M1–M5 全部 Python 聚焦测试、`npm.cmd test`、`npm.cmd run build`、`git diff --check`、禁止依赖扫描和工作树状态检查。

- [ ] **Step 3: 写 evidence-boundary 交付文档**

文档逐项列出子 SPEC 1–27 覆盖、修改文件、migration 001–004、测试命令与实际结果、真实 API 调用量/成本、200 目标实际有效 Persona 和成功回答数、人工审查结果、未验证边界、Git 状态、commit/push/deploy 状态。未运行项逐项写 `NOT RUN`。

- [ ] **Step 4: 生产 Worker 模板授权门**

只有用户明确批准修改生产配置模板后，才创建 `deploy/marketpilot-worker.service` 并修改 `deploy/DEPLOY.md`；否则最终报告写 `生产 Worker 配置：NOT MODIFIED pending authorization`。即使模板获批，也不得部署或重启生产服务。

- [ ] **Step 5: 里程碑 commit 授权门**

仅在用户已批准里程碑 commit 时，显式 stage 已真实存在的 M5 源码、测试、校准配置和验证文档；不得 stage `.local/`、数据库、真实响应或审查原文：

```powershell
git add -- collector/research/schema.py collector/research/legacy_import.py collector/research/maintenance.py collector/research/calibration.py collector/import_legacy_personas.py collector/calibrate_realtime_pipeline.py collector/integration/test_real_rednote_client.py collector/integration/test_real_model_client.py collector/integration/test_real_pipeline_smoke.py collector/integration/run_real_study.py collector/integration/README.md collector/test_legacy_persona_import.py collector/test_research_retention.py collector/test_realtime_pipeline_acceptance.py collector/test_forbidden_dependencies.py collector/test_pipeline_calibration.py collector/config/realtime_pipeline.v1.json package.json handoff.md docs/verification/2026-07-22-realtime-persona-pipeline.md
if (Test-Path 'collector/config/realtime_pipeline.v1.calibrated.json') { git add -- collector/config/realtime_pipeline.v1.calibrated.json }
git commit -m "test(research): validate realtime persona pipeline end to end"
```

Expected: push、MR、生产配置和部署仍保持未执行，除非各自获得明确授权。
