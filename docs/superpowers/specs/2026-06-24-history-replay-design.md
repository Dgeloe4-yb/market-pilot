# 历史报告回溯（1:1 回放）设计 (spec)

> 日期：2026-06-24 · 状态：待用户复核
> 让用户点击历史记录中的某次 case，进入一个 1:1 还原当时跑完样子的回放页（不重跑、不调 DeepSeek）。

---

## 1. 目标与范围

**要做：**
- 历史记录页（/account）每条记录点击 → 跳转独立回放页 `/report/:id`（不再就地在列表下方展开）。
- 回放页 **1:1 还原**用户当时跑完的样子：左栏数据治理流水线（各步已完成、可点开看处理过程溯源）+ 右栏完整报告 + 顶部回显当时的提问。
- **纯回放**：进去就是"已完成"态，**没有任何虚伪的加载/步进动画**；**不重跑、不调 /api/run、不碰 DeepSeek**——直接读已存的完整 result 渲染。

**不做（YAGNI / 守"真实不编"）：**
- 不重新播放步进动画（那是假加载，与"真实"调性冲突）。
- 不重跑研究、不调任何 LLM。
- 不改后端（数据已存在，复用现成只读接口 `/api/reports/:id`）。
- 不动实时 /research 页的实时行为。

**成功判据：**
1. /account 点任一历史记录 → 进入 `/report/:id`，URL 可分享、浏览器后退可用。
2. 回放页与当时跑完的 /research 画面一致：左栏 4 步全完成、每步可"查看处理过程"展开真实溯源（语料/去噪/命中画像/逐 agent 作答）、最终报告汇总卡、右栏完整报告。
3. 回放页加载期间不调用 /api/run、/api/job（只调 /api/reports/:id）。
4. 直接刷新 `/report/:id` 仍能正确渲染（按 id 重新拉数据，不依赖内存 state）。
5. 实时 /research 跑新 case 的行为不被破坏（回归验证）。

---

## 2. 关键洞察与实现路径

**洞察：Research 的"done"状态本身就是 1:1 回放视图。**
`Research.jsx` 在 `phase==='done'` 时：左栏每步 `done=true`、带"查看处理过程"开关、`StepBody` 从 `result` 渲染溯源、最终报告卡、右栏 `<Result data={result}/>`。这正是"当时跑完的样子"。

**因此最优实现 = 复用 Research，加一个"回放模式"，而非抽新组件或重写。** 这样 100% 一致、改动最小、风险最低（DRY + 外科手术式改动）。

**改动点（Research.jsx 加可选 `replay` 入参）：**
- `export default function Research({ replay })`（不传 = 实时模式，行为不变）。
- prompt 来源：`const prompt = replay?.query || state?.prompt`。
- 初始 state：回放时 `phase` 初始为 `'done'`、`result` 初始为 `replay`、`active` 设为最后一步之后（各步皆完成）。
- 两个 `useEffect`（① fetch/轮询运行；② 步进动画计时）在回放模式下**直接早返回**，不发请求、不起定时器。
- 既有的 `!prompt → navigate('/')` 兜底：调整为"既无 prompt 又无 replay"才跳首页。
- 其余 JSX 不动 → done 态原样渲染。

---

## 3. 文件改动

| 文件 | 改动 | 职责 |
|---|---|---|
| `src/pages/ReportView.jsx` | 新建 | `/report/:id` 页：按 id 拉 `/api/reports/:id`，loading/error 处理，拿到后渲染 `<Research replay={result} />` |
| `src/pages/Research.jsx` | 改 | 加可选 `replay` 入参 + 回放模式（跳过 fetch/轮询/动画，以 done 态初始化）；实时模式行为不变 |
| `src/auth/api.js` | （已具备）| `report(id)` 方法已存在，直接复用 |
| `src/pages/Account.jsx` | 改 | 列表项点击：由"就地展开详情"改为 `navigate('/report/' + id)`；移除内联 detail 渲染相关 state/JSX（openReport/detail/selectedId 等）|
| `src/App.jsx` | 改 | 注册 `/report/:id` 路由（RequireAuth 守卫）|

> Account 改动顺带清理：内联详情那套（`selectedId/detail/detailLoading/detailError/openReport` + 底部 `<Result>` 块）不再需要，删除（外科手术式：删自己刚才引入、现在被取代的代码）。列表项保留，只改 onClick。

## 4. ReportView.jsx 行为

```
读取 :id → 调 authApi.report(id)
  加载中：显示"加载报告中…"
  失败/404：显示"报告不存在或无权访问" + 返回历史记录链接
  成功：detail.report 是完整 result 对象 → <Research replay={detail.report} />
```
- RequireAuth 守卫（未登录跳 /login）。
- 后端 `/api/reports/:id` 已做归属校验（只能取本人报告，非本人 404）——无需前端额外鉴权。

## 5. Research 回放模式细节

- `replay` 为真时：
  - `prompt = replay.query`（顶部蓝色气泡回显当时提问）。
  - `useState` 初始：`phase='done'`、`result=replay`、`active=STEP_TITLES.length`（保证所有步骤 `i < active` 判定为已完成）。
  - 运行用的 `useEffect`（含 fetch /api/run、轮询 /api/job）开头 `if (replay) return`。
  - 步进动画 `useEffect` 开头 `if (replay) return`（无需计时推进）。
- `replay` 为假（实时模式）：一切照旧（prompt 来自 state、fetch、轮询、动画）。
- 顶部 header 的「新研究」按钮（→ `/`）保留；回放页也可经浏览器后退回 /account。

## 6. 数据来源（零成本）

- 全部来自 `app.db` 的 `user_reports.report_json`（**完整 result 对象**：`report/process/all_voices/dimensions/voices/provenance/aspects/...` 全字段），经 `/api/reports/:id` 只读返回。
- 不触发任何重算、不调 DeepSeek、不写库。

## 7. 测试 / 验证

- 后端无改动，无需新增后端测试（`/api/reports/:id` 已有归属隔离测试覆盖）。
- 前端按项目惯例手动 + 浏览器端到端验证：
  1. /account 点某条 → 进 `/report/:id`，URL 正确。
  2. 回放页左栏 4 步全完成、可逐步展开溯源；最终报告卡 + 右栏报告与当时一致。
  3. 加载期间网络面板只见 `/api/reports/:id`，无 `/api/run`、`/api/job`。
  4. 直接刷新 `/report/:id` 正常渲染。
  5. 取他人报告 id → 404 提示。
  6. **回归**：/research 跑一个新 query（带 prompt）仍正常实时运行、出报告。

## 8. 安全 / 约束

- /report/:id RequireAuth；后端按 user_id 隔离，杜绝跨用户读取。
- 守 Digital Blue 无绿；回放是只读展示，不产生新数据、不编造（就是当时存下来的真实结果）。

## 9. 遗留 / 解耦

- Resend 上线（等 mentor）与本功能无关。
- 报告体量大时的存储优化（压缩/分表）属未来事项，MVP 不做。
