# Market Pilot 3.0 实时 Persona Pipeline M4：双语产品 UI 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement this plan task-by-task. Do not dispatch subagents unless the user separately authorizes delegation. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将 M1–M3 后端接入最新双语产品，交付研究计划/来源确认、后台状态、取消、历史、Persona 库、全部模拟回答和脱敏证据下钻，并删除所有 200 人伪缩放和“模拟回答=原话”展示。

**Architecture:** 保留既有 `LocaleProvider`、`useLocale()`、`runLocaleRef` 和 `useLocalizedReport()`。新增纯 `researchApi`、状态 reducer 和小型研究组件；`Research.jsx` 负责页面编排，不再通过 GET `/api/run` 启动任务。UI 只展示业务阶段；内部搜索词、候选数、阈值、供应商、模型、调用次数和成本不进入浏览器 DTO。

**Tech Stack:** React 18、Vite、现有 `src/i18n/`、现有报告本地化 hook、Node 内置测试、`npm.cmd test` 和 `npm.cmd run build`。

## Global Constraints

- 以 `origin/main` 已完成双语实现为基线；不得新建第二个 locale Context、Cookie 或翻译缓存。
- 当前语言切换不得重新采集、重新回答或生成另一组结论。
- 正式研究必须经过可见 plan confirmation；明确非 REDnote 来源只反问一次。
- UI 不显示目标 200 与实际 N 的缺口警告，但所有人数、比例和 `n` 使用真实成功回答数。
- 不提供暂停按钮；取消是唯一用户中断操作。
- 前端不得接收真实账号 ID、昵称、IP 或直达 URL。
- commit 步骤仅在用户批准里程碑 commit 后执行。

---

### Task 1: 建立纯 researchApi 和状态 reducer

**Files:**
- Create: `src/research/api.js`
- Create: `src/research/studyState.js`
- Create: `src/research/studyState.test.mjs`
- Modify: `package.json`

**Database migration:** 无；前端仅消费 M1–M3 API。

**Interfaces:**
- Produces: `researchApi.preflight(query, outputLocale)`
- Produces: `researchApi.decideSource(draftId, decision)`
- Produces: `researchApi.confirm(draftId, idempotencyKey)`
- Produces: `researchApi.study(id)`、`cancel(id)`、`listStudies()`、`panel(id)`、`responses(id,cursor)`、`report(id,locale)`、`evidence(id,evidenceId)`
- Produces: `studyReducer(state, event) -> state`

- [ ] **Step 1: 写 reducer RED 测试**

```javascript
let state = initialStudyState('zh-CN')
state = studyReducer(state, { type: 'PREFLIGHT_READY', draft: READY_PLAN })
assert.equal(state.phase, 'plan_ready')
state = studyReducer(state, { type: 'RUN_CREATED', run: { id: 'run_1', status: 'queued' } })
assert.equal(state.runId, 'run_1')
state = studyReducer(state, { type: 'STATUS', payload: { status: 'answering' } })
assert.equal(state.phase, 'answering')
state = studyReducer(state, { type: 'LOCALE_CHANGED', locale: 'en' })
assert.equal(state.runId, 'run_1')
```

覆盖重复 STATUS、终态不倒退、取消、失败、报告 ready、来源 unclear 保持确认状态。

- [ ] **Step 2: 运行 RED**

Run: `node src/research/studyState.test.mjs`

Expected: FAIL，因为模块不存在。

- [ ] **Step 3: 实现 API 与 reducer**

所有写请求使用 JSON、`credentials:'include'`。`confirm()` 使用 `crypto.randomUUID()` 生成一次性 idempotency key；网络重试复用同一个 key。API 错误只映射 public error code，不展示后端内部摘要。

- [ ] **Step 4: 运行 GREEN**

Run: `node src/research/studyState.test.mjs`

Expected: 全部 PASS。

---

### Task 2: 将来源确认和计划文案接入既有 i18n

**Files:**
- Modify: `src/i18n/copy.js`
- Create: `src/research/copy.js`
- Create: `src/research/copy.test.mjs`

**Database migration:** 无；仅扩展既有 locale 文案映射。

**Interfaces:**
- Produces: `studyCopy(locale, key, vars?) -> string`
- Reuses: `isZh(locale)` and current `LocaleProvider`

- [ ] **Step 1: 写逐字文案 RED 测试**

```javascript
assert.equal(studyCopy('zh-CN', 'source.confirm'), '目前体验版只支持小红书平台，想要试试吗？')
assert.equal(studyCopy('en', 'source.confirm'), 'The current preview only supports REDnote. Would you like to try it?')
assert.equal(studyCopy('zh-CN', 'source.declined'), '想要更多，欢迎联系我们 — contact@renlab.ai')
assert.equal(studyCopy('en', 'source.declined'), 'Want more? Contact us — contact@renlab.ai')
```

再断言 queued/collecting/screening/building_panel/answering/synthesizing/report_ready/cancel_requested/cancelled/failed 各有中英文用户文案；无 provider、search term、candidate、threshold、cost 字样。

- [ ] **Step 2: 实现并跑 GREEN**

Run: `node src/research/copy.test.mjs`

Expected: 全部 PASS。

---

### Task 3: 构建 Preflight/Plan Confirmation 组件

**Files:**
- Create: `src/research/PreflightPanel.jsx`
- Create: `src/research/PlanConfirmation.jsx`
- Create: `src/research/preflightView.js`
- Create: `src/research/preflightView.test.mjs`

**Database migration:** 无；组件状态不绕过后端持久研究草稿。

**Interfaces:**
- `PreflightPanel({state,onSourceDecision})`
- `PlanConfirmation({plan,onConfirm})`
- Produces: `resolvePreflightView(state) -> 'loading'|'source_confirmation'|'source_declined'|'plan'|'error'`

- [ ] **Step 1: 写 view RED 测试**

断言 source confirmation 只能出现一次；用户 unclear 后仍显示相同确认，不自动 accept；decline 后只显示联系文案且 confirm 按钮不存在；accept 后计划显示来源已调整为 REDnote 和原研究主题。

- [ ] **Step 2: 实现最小组件**

计划只显示业务字段：核心问题、目标人群硬条件、来源 `REDnote`、必须参与的个人库 Persona、报告语言。不得显示内部搜索方向或成本账本。

- [ ] **Step 3: 运行 GREEN**

Run: `node src/research/preflightView.test.mjs`

Expected: 全部 PASS。

---

### Task 4: 重构 Research 页面为持久 StudyRun 客户端

**Files:**
- Modify: `src/pages/Research.jsx`
- Create: `src/research/useStudyRun.js`
- Create: `src/research/StudyProgress.jsx`
- Create: `src/research/studyProgress.js`
- Create: `src/research/studyProgress.test.mjs`

**Database migration:** 无；页面通过 Study API 读取 M1–M3 持久状态。

**Interfaces:**
- `useStudyRun({prompt,replay,locale})`
- `StudyProgress({study,onCancel})`
- Polls: `GET /api/studies/{id}` with bounded 1100ms interval while nonterminal
- Reuses: existing `runLocaleRef` behavior to freeze creation locale

- [ ] **Step 1: 写业务阶段 RED 测试**

```javascript
assert.deepEqual(visibleStages({status:'collecting'}), ['collecting'])
assert.equal(canCancel({status:'answering'}), true)
assert.equal(canCancel({status:'report_ready'}), false)
assert.equal(canPause({status:'collecting'}), false)
```

断言刷新/重新进入用 run id 恢复，不重新 POST confirm；locale change 不改 run id、不调用 preflight/confirm；取消后不显示报告。

- [ ] **Step 2: 删除旧启动路径**

移除 `fetch('/api/run?q=...')`、`/api/job` 轮询、前端假计时推进、27/271/205/269 硬编码和 “Tesla scope” 固定文案。`Research.jsx` 不再依赖进程内 progress payload。

- [ ] **Step 3: 实现 hook 与 UI**

从 `location.state.prompt` 进入 preflight；用户确认后把实际 run id 写入 URL query 的 `run` 参数和 session state。页面刷新从 URL 恢复。取消使用 POST，按钮在 `cancel_requested` 后禁用。

- [ ] **Step 4: 运行 GREEN**

Run:

```powershell
node src/research/studyProgress.test.mjs
node src/research/studyState.test.mjs
```

Expected: 生命周期、恢复、取消、无暂停和 locale 不重跑测试全部 PASS。

---

### Task 5: 实现 Persona 库和不可变面板 UI

**Files:**
- Create: `src/research/PersonaLibrary.jsx`
- Create: `src/research/personaLibraryState.js`
- Create: `src/research/personaLibraryState.test.mjs`
- Modify: `src/workbench/PersonaCluster.jsx`

**Database migration:** 无；个人库和冻结面板数据由后端 migration 002–003 持久化。

**Interfaces:**
- `PersonaLibrary` supports favorite real persona, private tags/note/group, custom persona draft/confirm/edit/delete, require-for-study
- `PersonaCluster` displays `真实人设`/`自建人设` or `Real persona`/`Custom persona`

- [ ] **Step 1: 写权限行为 RED 测试**

```javascript
assert.equal(actionsFor({persona_type:'real'}).includes('edit_core'), false)
assert.equal(actionsFor({persona_type:'real'}).includes('favorite'), true)
assert.equal(actionsFor({persona_type:'custom',owned:true}).includes('edit'), true)
assert.equal(actionsFor({persona_type:'custom',owned:false}).includes('edit'), false)
```

- [ ] **Step 2: 实现组件**

真实 Persona 卡只展示用户投影，不显示 source account/nickname/IP/URL；自建草稿明确要求用户确认后保存。冻结面板显示 `panel_member_id`，不把它标成稳定 Persona ID。

- [ ] **Step 3: 运行 GREEN**

Run: `node src/research/personaLibraryState.test.mjs`

Expected: 行为矩阵全部 PASS。

---

### Task 6: 删除 200 缩放并重做报告/回答/证据下钻

**Files:**
- Delete: `src/workbench/segmentCounts.js`
- Delete: `src/workbench/segmentCounts.test.mjs`
- Modify: `src/workbench/Result.jsx`
- Create: `src/research/ResponsesPanel.jsx`
- Create: `src/research/EvidenceDrawer.jsx`
- Create: `src/research/reportStats.js`
- Create: `src/research/reportStats.test.mjs`

**Database migration:** 无；前端显示后端已持久化的实际分母、回答、Finding 和证据投影。

**Interfaces:**
- `actualSegments(items, denominator) -> items with count/percentage validated`
- `ResponsesPanel` pages through all successful simulated responses
- `EvidenceDrawer` reads one projected evidence item on demand

- [ ] **Step 1: 写真实分母 RED 测试**

```javascript
const rows = actualSegments([{name:'A',count:7},{name:'B',count:3}], 10)
assert.deepEqual(rows.map(x => x.count), [7,3])
assert.deepEqual(rows.map(x => x.percentage), [70,30])
assert.throws(() => actualSegments([{name:'A',count:8}], 10))
```

- [ ] **Step 2: 修正文案语义**

删除“Selected quotes”“真实原话”“金句墙”对模拟回答的使用，改为“Representative simulated responses / 代表性人设模拟回答”。只有 EvidenceDrawer 中 `content_type=post|comment|reply` 的脱敏文本可标为“Source excerpt / 来源原文（已脱敏）”。

- [ ] **Step 3: 实现 Finding 下钻**

Finding 展示 statement、business implication、evidence status、persona type breakdown；点击后请求相关 responses/evidence。只有自建 Persona 支持时展示“基于用户设定的人设信号”，不得显示“真实用户发现”。

- [ ] **Step 4: 运行 GREEN**

Run:

```powershell
node src/research/reportStats.test.mjs
node src/workbench/reportLocale.test.mjs
```

Expected: 分母回算、模拟/来源命名、本地化报告状态全部 PASS。

---

### Task 7: 升级历史页与 ReportView，保持同一报告版本双语

**Files:**
- Modify: `src/pages/Account.jsx`
- Modify: `src/pages/ReportView.jsx`
- Modify: `src/auth/api.js`
- Create: `src/research/historyState.js`
- Create: `src/research/historyState.test.mjs`

**Database migration:** 无；历史和报告版本由后端既有用户报告表及 migration 003 提供。

**Interfaces:**
- History displays queued/running/report_ready/failed/cancelled
- ReportView continues to use `useLocalizedReport(id, locale)` and never re-runs research
- `authApi.report()` remains backward compatible for legacy report links

- [ ] **Step 1: 写历史状态 RED 测试**

断言所有状态有中英文标签；运行中记录按实际 run id 链接到 `/research?run={run_id}`；报告就绪记录按实际 report id 链接到 `/report/{report_id}`；failed/cancelled 不显示伪报告入口。

- [ ] **Step 2: 实现并跑 GREEN**

Run: `node src/research/historyState.test.mjs`

Expected: 全部 PASS。

---

### Task 8: 前端完整回归与 UI 证据

**Files:**
- Modify: `package.json`

**Database migration:** 无；本任务只运行前端回归、构建和浏览器验证。

**Interfaces:**
- `npm.cmd test` includes new pure tests
- `npm.cmd run build` produces production bundle

- [ ] **Step 1: 运行全部前端测试**

Run:

```powershell
npm.cmd test
```

Expected: 最新双语/SEO/locale/报告现有测试与 M4 新测试全部 PASS。

- [ ] **Step 2: 运行生产构建**

Run:

```powershell
npm.cmd run build
```

Expected: build PASS；既有 chunk 警告可记录但不得通过无关依赖重构处理。

- [ ] **Step 3: 浏览器验收（本地假客户端）**

在不调用真实 API 的 fixture server 下验证：中文/英文一次性来源确认、plan confirm、离页后历史恢复、取消、37 人面板、34 成功回答、Finding 下钻、金额保留、无 ID/昵称/IP/URL、语言切换不重跑。保留浏览器会话，不主动 close。

Expected: DOM/state 与最终像素均符合；若浏览器工具不可用，明确标记 browser evidence `NOT RUN`，不能用 build 代替。

- [ ] **Step 4: 里程碑 commit 授权门**

仅在用户已批准里程碑 commit 时执行：

```powershell
git add -- src/research/api.js src/research/studyState.js src/research/studyState.test.mjs src/research/copy.js src/research/copy.test.mjs src/research/PreflightPanel.jsx src/research/PlanConfirmation.jsx src/research/preflightView.js src/research/preflightView.test.mjs src/research/useStudyRun.js src/research/StudyProgress.jsx src/research/studyProgress.js src/research/studyProgress.test.mjs src/research/PersonaLibrary.jsx src/research/personaLibraryState.js src/research/personaLibraryState.test.mjs src/research/ResponsesPanel.jsx src/research/EvidenceDrawer.jsx src/research/reportStats.js src/research/reportStats.test.mjs src/research/historyState.js src/research/historyState.test.mjs src/i18n/copy.js src/pages/Research.jsx src/pages/Account.jsx src/pages/ReportView.jsx src/workbench/PersonaCluster.jsx src/workbench/Result.jsx src/auth/api.js package.json
git add -u -- src/workbench/segmentCounts.js src/workbench/segmentCounts.test.mjs
git commit -m "feat(research): add bilingual realtime study experience"
```

Expected: `src/index.css` 不在变更或 stage 清单；新增研究组件只用现有 token、Tailwind 类和组件内样式，不覆盖另一 Session 的全局样式。
