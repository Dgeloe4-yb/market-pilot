# Market Pilot 中英文一键切换功能 Handoff

## 1. 用途

本文件供新的 Codex 会话接手“全站中英文一键切换”功能。开始任何工作前，先阅读：

1. `docs/superpowers/specs/2026-07-21-bilingual-language-switch-design.md`
2. 本文件
3. 仓库根目录 `AGENTS.md`

本文件记录当前基线、分支、已完成与未完成、风险和下一步。长期需求与验收标准以 Spec 为准；本文件不替代 Spec。

## 2. 用户目标

在当前已上线的 Market Pilot 完整版本上增加中英文一键切换：

- 首次访问按显式公开 URL、账户边界、匿名手动 Cookie、浏览器语言、可信 IP 国家和英文兜底判断。
- 用户可在所有主要页面手动切换并长期记住。
- 覆盖 Home、公开营销页、Blog、FAQ、法律页、认证、账户、设置、研究、报告和邮件。
- 报告另一语言按需翻译并缓存，不重新研究，不改变结论、数字、证据或局限。

用户明确要求抛开 Market Pilot 3.0 Spec 中与中英文切换无关的内容。

## 3. 正确代码基线

- 权威远端：公司 GitLab `origin`
- 权威分支：GitLab `main`
- 已实时核对的提交：`179f6ac8acaedc297f4646b3a512ecbd9c8d088e`
- 本地远端跟踪引用：`origin/main`，核对时与 GitLab 远端完全一致
- 功能分支：`codex/bilingual-language-switch`
- 隔离工作树：`D:\market pilot\bilingual.local`

不要使用以下错误基线：

- `D:\market pilot` 当前检出的 `market-pilot-eng@2dc2a64031c`：已与 GitLab main 分叉，且当前目录有大量未提交/未跟踪内容。
- 本地 `main@b3e4f55217a4`：停留在 2026-06-29，已滞后。
- GitHub 工作树或 GitHub 远端：用户明确说明其提交可能滞后，不作为本功能依据。
- `D:\market pilot chinese`：只是较早中文基线，不包含当前 Blog/FAQ/SSG 等完整上线能力。

早期中文标签和英文迁移历史只能作为中文文案来源，不能整体覆盖 GitLab main。

## 4. 当前分支状态

创建隔离工作树时的状态：

```text
Path: D:\market pilot\bilingual.local
Branch: codex/bilingual-language-switch
Upstream: none
HEAD: 179f6ac8acaedc297f4646b3a512ecbd9c8d088e
```

本功能文档应在该工作树中提交。不要切换或清理父工作树 `D:\market pilot`，不要触碰其现有未提交内容。

该功能分支故意不跟踪 `origin/main`。未来即使获得推送授权，也禁止直接执行无参数 `git push`；首次推送必须显式使用功能分支名并建立 `origin/codex/bilingual-language-switch` tracking，不能以 GitLab main 为推送目标。

固定基线是上述 `179f6ac...`。如果新会话发现 GitLab main 已前进，立即停止并向用户报告差异；不得自行 fetch 后 merge、rebase 或把固定基线替换为最新 main。

## 5. 已确认的产品决定

1. 用户当前执行的手动语言选择立即生效；自动判断只在没有明确偏好时使用。
2. 已登录账户已有偏好时，账户胜过共享浏览器里登录前遗留的匿名 Cookie；账户偏好为空时才采纳匿名手动 Cookie。
3. 浏览器语言与 IP 冲突时听浏览器语言。
4. 未登录只把手动选择写入 Cookie；自动结果不长期保存。登录后手动选择写入账户并支持跨设备。
5. `中文 / EN` 开关在普通导航、移动菜单、认证页、研究页和报告页均可用。
6. 所有当前用户页面均覆盖，包括 Blog、FAQ、5 篇文章、Privacy、Terms 和 404。
7. 邮件跟随当前语言。
8. 研究问题可用中文或英文输入，原文保留；报告语言跟随运行开始时的界面语言。
9. 已完成报告切换语言不重新研究。
10. 另一报告语言首次需要时生成并缓存。
11. 新报告保留脱敏后实际捕获的原始引文，译文与原文关系明确；旧报告不伪造未保存的原文。
12. 翻译失败时展示原报告与重试，不展示半成品。
13. 采用一套页面结构加两套语言内容，不维护两个网站。

## 6. 进度

### 6.1 已完成

- 用户已于 2026-07-21 书面批准最终 Spec，并授权在提交文档状态更新、编写实施计划后直接进入编码；当前状态为“已批准 / 代码实施完成 / 待外部发布验收”。
- 阶段 1（语言解析与账户偏好基础层）：已实现独立 `/api/locale/resolve`、受控 `X-MP-Country` 回退、账户 `preferred_locale` SQLite 迁移和认证偏好写入接口；`collector/test_locale.py` 通过。生产代理覆盖国家头仍待真实环境验证。
- 阶段 2（前端 locale 状态与导航入口）：已建立 `LocaleProvider`、匿名 `mp_locale` 写入和导航桌面/移动/AuthShell/研究/报告切换控件；public `/zh` 路由、逐页正文迁移、路径映射测试与构建均已完成。
- 阶段 3（报告持久化不变量）：`user_reports` 增加 `source_locale`，运行绑定 `en`/`zh-CN`，并保证仅在 `save_report()` 成功后发布携带 `report_id` 的 `done`；持久化失败发布安全错误。`collector/test_report_persistence.py` 通过。
- 阶段 4（`report-localization-v1`）：已实现路径白名单 DTO、敏感字段结构化断言、逐叶语言检测、数字/ID/URL/数组/NA 不变量校验、独立 SQLite 缓存、原子 single-flight、失败重试、stale pending 恢复、translator version 选择和旧 `ready` 回退。报告读取与创建翻译 API 均执行所有权校验；翻译器只接收 DTO。`collector/test_report_localization.py` 通过。
- 阶段 5（实时/历史报告切换）：Report API 已按目标 locale 读取，ReportView 与实时完成态会请求/轮询缓存版本；准备或失败时保留原始报告，失败提供重试。运行开始时冻结 source locale，运行中切换不会重启研究。`src/workbench/reportLocale.test.mjs` 与构建通过。
- 使用 `grilling` 逐项确认了语言判断、持久化、切换位置、报告、邮件、输入语言和失败处理。
- 找到早期中文版本和英文迁移提交链，可作为现有中文文案来源。
- 确认 Blog/FAQ 并非缺失：它们存在于 GitLab main 和线上产品。
- 直接查询 GitLab，确认远端 `main` 为 `179f6ac8acae`。
- 确认本地 `origin/main` 与 GitLab 远端完全一致。
- 从该提交建立隔离工作树与 `codex/bilingual-language-switch` 分支。
- 完成 GitLab main 源码盘点：路由、SSG、SEO、Blog、FAQ、认证、邮件、报告存储和报告渲染入口。
- 在隔离工作树执行 `npm.cmd ci`，安装成功。
- 在未修改产品代码的基线上执行 `npm.cmd test`，完整通过。
- 基线 SSG 成功生成 13 个静态页面。
- 已编写长期设计 Spec 和本功能 Handoff。
- 已完成三轮独立只读审阅：产品规则、技术可实现性和新会话交接可读性。
- 已根据审阅冻结共享浏览器账户边界、首绘 resolver、公开 URL、26 个静态路由、中文 404、报告完成时语言切换、版本化报告本地化 DTO、混合历史报告、single-flight 缓存状态机、翻译敏感字段边界与邮件流程。

### 6.2 当前验证证据

```text
npm.cmd test: PASS (includes fresh SSG pretest build and the complete frontend regression chain)
npm.cmd run build: PASS (26 static pages)
python test_auth.py: PASS (68/68)
python -m unittest test_locale test_report_localization test_report_persistence -v: PASS (19/19)
git diff --check: PASS
Generated sitemap: 24 indexable URLs
Generated RSS: 5 English items + 5 Chinese items
Generated 404: dist/404.html + dist/zh/404.html
GitLab baseline: origin/main@179f6ac8acae
Deployment performed: No
Push/MR performed: No
```

依赖安装同时报告 3 个既有漏洞：1 个 moderate、2 个 high。未运行 `npm audit fix`，因为自动升级不属于本功能范围。

### 6.3 代码外尚未完成的发布门槛

- 尚未完成 Blog/FAQ/法律内容的中文人工审校。
- 尚未选择并验证生产环境可信国家代码来源。
- 尚未推送、创建 MR、部署。

### 6.4 中文内容来源映射（迁移前建立）

以下映射只授权提取真实文案、内容数据和必要语言键；不得合并、checkout 覆盖或复制旧代码结构。`market-pilot-chinese-final` 是同仓库历史标签，`D:\market pilot chinese` 是只读旧中文工作目录。

| 当前英文页面/组件 | 旧中文来源 | 新中文内容位置 |
| --- | --- | --- |
| Home、NavBar、Footer、ContactFloat、UserMenu | `market-pilot-chinese-final:src/App.jsx`、`src/pages/Home.jsx`、`src/components/{NavBar,Footer,ContactFloat,UserMenu}.jsx` | `src/i18n/copy.js` |
| Solutions 与子组件 | `market-pilot-chinese-final:src/pages/Solutions.jsx`、`src/solutions/{data,HeroGallery,IndustryGrid,ScenarioCatalog}.jsx` | `src/i18n/copy.js`、`src/solutions/data.js` 的 locale 数据 |
| Tech 与展示组件 | `market-pilot-chinese-final:src/pages/Tech.jsx`、相关 `src/components/*` | `src/i18n/copy.js` |
| Login、Register、Forgot、Account、Settings | `market-pilot-chinese-final:src/pages/{Login,Register,Forgot,Account,Settings}.jsx`、`src/components/{AuthShell,CodeInput}.jsx` | `src/i18n/copy.js` |
| Research、ReportView、Result、Persona | `market-pilot-chinese-final:src/pages/{Research,ReportView}.jsx`、`src/workbench/{Result,PersonaCluster}.jsx`、`collector/{answer,aggregate,mask}.py` | `src/i18n/copy.js` 与 `report-localization-v1` 白名单字段 |
| Blog、FAQ、Privacy、Terms、404、SEO | 旧中文来源不完整或不存在；不得伪造已迁移来源 | `src/content/blog/zh.js`、`src/content/faq.zh.js`、`src/content/legal.zh.js`、SEO locale 元数据，均需人工审校 |

## 7. 已核实的仓库事实

### 7.1 页面与 SEO

- `src/App.jsx` 定义 Home、Solutions、Tech、FAQ、Blog、BlogPost、Account、Settings、Research、ReportView、Login、Register、Forgot、Privacy、Terms 和 NotFound。
- `src/main.jsx` 使用 `vite-react-ssg`。
- `src/content/blog/index.js` 定义 5 篇文章。
- `src/content/faq.js` 定义 18 组 FAQ。
- `scripts/language-seo.test.mjs` 已覆盖 26 个双语静态页面、locale 正文、canonical、hreflang、sitemap、RSS 与中文 404。
- 英文公开 URL 保持无前缀，中文公开 URL 使用 `/zh` 前缀。

### 7.2 认证与偏好

- 登录 Cookie 是 `mp_session`，HttpOnly；不得复用。
- `app_users.preferred_locale` 已以迁移安全方式加入；账户偏好优先于遗留 `mp_locale`，空偏好才一次性采纳匿名人工 Cookie。
- `/api/auth/me` 返回账户 locale 信息；`PUT /api/auth/locale` 保存登录用户偏好。
- `AuthContext` 与 `LocaleProvider` 协同处理首次解析、即时切换和跨设备保存状态。
- 验证码与密码重置邮件均按发起时固化的 locale 发送中英文模板。

### 7.3 报告

- 报告持久化表是 `user_reports`，主体字段为 `report_json`。
- `user_reports.source_locale`、独立本地化缓存状态、translator version 与 `report-localization-v1` 已实现。
- `/api/reports/{report_id}` 已按当前用户校验报告所有权。
- 报告渲染主要位于 `src/workbench/Result.jsx`。
- 实时研究与历史回放分别位于 `src/pages/Research.jsx` 与 `src/pages/ReportView.jsx`。
- 当前历史数据库可能包含中文、英文或混合报告，禁止把所有旧记录统一回填成英文。
- 当前持久化的是完整运行快照；用户可见文本不仅在 `report`，还分布于 `summary`、`dimensions`、`voices`、`all_voices`、`persona_cards`、`process`、`honesty` 和 `aspects_uncovered`。
- 当前展示链会把部分中文源文替换为英文 fallback，旧报告不能据此恢复未保存原文。
- 后台 job 仅在报告持久化成功后发布带有效 Report ID 的 `done`；保存失败发布 `error`。

### 7.4 IP

- `collector/api/ratelimit.py` 已有 `client_ip()`，优先读取 `X-Forwarded-For`、再读取 `X-Real-IP`。
- 这只证明当前代码可获得请求 IP，不等于已具备可信 GeoIP 国家判断。
- locale resolver 不读取客户端 `X-Forwarded-For`；Nginx 示例清空访客传入的 `X-MP-Country`。
- 生产仍必须由受控边缘层丢弃客户端同名头并覆盖写入内部 `X-MP-Country`；该链路尚未在真实环境验证。

## 8. 风险与技术门

### 8.1 基线风险

父工作树有大量未提交和未跟踪内容。不得在父工作树切分支、reset、clean、批量 stage 或覆盖文件。所有工作只在 `D:\market pilot\bilingual.local` 进行。

### 8.2 内容风险

早期中文版本不包含当前完整 Blog、FAQ、Privacy、Terms、404 和 SEO。上述内容需要人工审校中文，不得直接发布 LLM 草译。

### 8.3 报告风险

当前报告内部字段、显示值和源引文的语言不完全统一。翻译必须先通过版本化 `report-localization-v1` 适配器构造已脱敏白名单 DTO，绝不能把完整 `report_json` 或完整 `process` 发送给翻译器；保存前验证底层数值、实际存在的 ID/URL、数组长度、NA 和局限不变。

当前 `mask_agent()` 返回结构中仍可能带 IP。新报告只能在脱敏后、英文 fallback 前捕获源文，并在翻译调用前断言排除 IP、原始昵称、邮箱、Cookie、token 和所有非白名单字段。

### 8.4 SSG 风险

首次自动判断与静态英文 HTML 共存，容易出现英文闪烁、错误 canonical 或 hydration 不一致。无前缀入口必须在 React 挂载前调用同源 locale resolver，让它统一读取 session/账户、匿名 Cookie、Accept-Language 与可信国家信号；resolver 必须 `private, no-store` 并有短超时和英文兜底。

### 8.5 部署风险

IP 国家判断依赖真实代理/CDN/Nginx 链路。本地或临时故障可跳过 IP，但本功能生产发布前必须验证 `X-MP-Country` 的可信来源和覆盖规则；无法提供时不得假装完成该验收，也不得退而信任可伪造请求头。

### 8.6 依赖风险

基线 `npm.cmd ci` 报告 3 个既有漏洞。不要在本功能中运行 `npm audit fix --force` 或进行无关依赖升级；应另开安全任务处理。

## 9. 新会话的下一步

### 9.1 如果用户尚未批准 Spec

1. 阅读 Spec 与本 Handoff。
2. 运行只读状态检查：

```powershell
git -C "D:\market pilot\bilingual.local" status --short --branch
git -C "D:\market pilot\bilingual.local" log -1 --oneline
```

3. 向用户提供 Spec 文件链接，请用户审阅。
4. 根据用户反馈只修改 Spec 与本 Handoff。
5. 不写实施计划，不改业务代码。

如果状态检查发现分支不是 `codex/bilingual-language-switch`、HEAD 基线关系异常或出现非文档改动，必须停止并报告；不得通过 reset、clean、checkout 或覆盖文件自行“修复”。

### 9.2 用户批准 Spec 后

1. 先把 Spec 状态和本 Handoff 进度更新为“Spec 已批准”并提交文档状态更新。
2. 加载 `superpowers:writing-plans`。
3. 根据 Spec 生成逐文件、逐测试、可执行的实施计划。
4. 计划必须包含：locale resolver 与账户/匿名 Cookie 边界、公开双语路由与 SEO、中文 404、Blog/FAQ/法律内容、认证与两条真实邮件流程、Research UI、先持久化再完成 job、`report-localization-v1`、敏感字段排除、混合历史报告、single-flight/重试/stale pending/translator version、结构不变量测试、真实浏览器与生产代理验证。
5. 让用户审阅实施计划后再开始代码。

### 9.3 实施时的顺序

优先使用测试驱动、小提交：

1. Locale 解析与持久化。
2. 全站切换控件与短文案。
3. 双语公开内容、SSG 与 SEO。
4. 认证、邮件和私有页面。
5. 报告源语言、翻译缓存与校验。
6. 全量回归和生产语言判断验证。

每个有意义的阶段单独提交，只 stage 本阶段有意修改的文件，禁止 `git add -A`。

## 10. 禁止事项

- 不以 GitHub、`market-pilot-eng` 或旧本地 `main` 为基线。
- 不覆盖或清理父工作树。
- 不把早期中文分支整体 merge 到当前功能分支。
- 不在 Spec 批准前修改产品代码。
- 不用浏览器自动翻译代替产品本地化。
- 不让中英文报告分别重新研究。
- 不修改报告数字、证据、样本、排序或局限。
- 不提交数据库、真实爬取数据、日志、密钥、`dist/` 或 `node_modules/`。
- 不部署、不推送、不创建 MR，除非用户明确授权。
- 不直接执行无参数 `git push`，不把功能分支推向 GitLab main。
- 发现 GitLab main 已前进时不自行 merge 或 rebase，先请求用户确认基线处理方式。

## 11. 文档关系

- 长期设计、范围和验收：`docs/superpowers/specs/2026-07-21-bilingual-language-switch-design.md`
- 当前进度、风险与下一步：本文件
- 项目长期规则：根目录 `AGENTS.md`
- Market Pilot 3.0 总体设计只作为背景；本功能不得自动吸收其中其他范围。

## 12. 当前交接结论

Spec 已获用户书面批准，功能代码与本地自动验证已完成。全站内容、双语 SSG/SEO、认证与邮件、账户/匿名偏好、首绘 resolver、实时/历史报告切换及 `report-localization-v1` 均已落地。发布仍受两项外部验收约束：中文编辑/法律人工审校，以及生产受控 CDN/Nginx 对 `X-MP-Country` 的覆盖注入与真实 404 状态验证；不得把这两项误报为本地已通过。

## 13. 2026-07-21 实施进度续记

### 13.1 已完成：编辑内容与公开路由骨架

- 已建立 18 组中英文 FAQ、5 篇相同 slug 的中文文章、Privacy、Terms 与 404 中文内容目录；当前代码位置为 `src/content/faq.zh.js`、`src/content/blog/zh.js` 与 `src/content/legal.js`。
- 已将 FAQ、Blog、文章页、Privacy、Terms、404、Breadcrumb 接入 locale，并为全部英文公开 URL 建立 `/zh` 对应路由。
- SSG 当前生成 26 个静态页面，包括 `dist/404.html` 与 `dist/zh/404.html`；canonical、`hreflang=en`、`hreflang=zh-CN`、`x-default` 与 `og:locale` 已由自动测试覆盖。
- `public/sitemap.xml` 已包含 12 对英文/中文可索引 URL；`public/blog/rss.xml` 与 `public/zh/blog/rss.xml` 各包含 5 篇文章。
- Nginx 示例配置已加入独立中文 404 路由，并清空访客传入的 `X-MP-Country`。生产受控 CDN/边缘层如何覆盖注入该头仍是无法在本地证明的部署门槛。
- 无前缀公开页在 React 首次绘制前调用 `/api/locale/resolve`；700ms 超时后回退英文。自动判断不写 `mp_locale`，显式 `/zh` 与私有页不执行自动改路由。

### 13.2 本阶段验证

```text
node src/content/content.test.mjs: PASS
node src/i18n/locale.test.mjs: PASS
node scripts/locale-prepaint.test.mjs: PASS
node scripts/nginx-routing.test.mjs: PASS
node scripts/language-seo.test.mjs: PASS (26 static pages)
```

### 13.3 尚未完成与下一步

- Home、Nav、Footer、Solutions、Tech 及其展示组件的完整正文仍需逐项接入已映射的旧中文真实文案。
- Login、Register、Forgot、Account、Settings、Research、ReportView、Result/Persona 界面与验证错误仍需本地化。
- 验证码和密码重置邮件仍需绑定发起时 locale；账户偏好为空时采纳匿名手动 Cookie 的数据库行为仍需补充回归。
- Blog、FAQ、Privacy、Terms 属于旧中文版本缺失或不完整内容；代码已具备完整中文稿，但发布所要求的真人编辑/法律审校是外部审批，不能由自动测试冒充完成。

### 13.4 已完成：公开产品页面完整正文

- 已按迁移映射从 `market-pilot-chinese-final` 逐项复用 Home、Solutions 与 Tech 的中文产品表达，没有合并或覆盖旧分支代码。
- Home、Nav、移动导航、Footer、ContactFloat、UserMenu、ProductShowcase、Comparison、StatContrast 已接入同一 locale 状态。
- Solutions 的 7 类研究场景、14 个行业、图片标签、胶片控制文案与内部 `/zh` 链接已本地化。
- Tech 的证据账本、数据基础、双循环、治理、NA 纪律、证据回溯与演示数据均已本地化；数值、置信度和脱敏示例保持不变。
- `scripts/language-seo.test.mjs` 现在除 metadata 外，还断言 `/zh`、`/zh/solutions`、`/zh/tech` 的中文正文关键短语，防止只翻译 SEO 而遗漏页面主体。

本阶段验证：`node src/i18n/copy.test.mjs`、`npm.cmd run build`、`node scripts/language-seo.test.mjs` 均通过，SSG 仍为 26 页。

下一步：认证、账户、设置、研究工作台、结果外壳与邮件 locale；随后全量回归和文档收口。

### 13.5 已完成：认证、私有工作流与邮件

- Register、Login、未激活账户重发、Forgot/Reset 请求会携带当前 locale；`email_tokens.locale` 固化发起时语言，验证码与密码重置邮件均有中英文主题和正文。
- Login、Register、Forgot、AuthShell、CodeInput、Account、Settings、Research、ReportView、Result、PersonaCluster 已接入同一 locale；切换语言不会重置表单输入或重启研究。
- Research 启动时用 `runLocaleRef` 冻结 source locale；运行中切换只改变 UI 和读取目标报告语言，不会再次调用 `/api/run`。
- Settings 提供账户语言偏好控件与保存状态；历史报告日期按当前显示语言格式化。
- 首绘 resolver 现在也覆盖私有页面：页面保持隐藏直到账户、Cookie、Accept-Language 与可信国家信号的统一后端决策可用；私有页不改 URL，公开中文页仍跳转 `/zh`。
- 登录账户已有偏好时覆盖浏览器遗留 Cookie；账户偏好为空且存在人工选择 Cookie 时，一次性采纳并写入账户。

本阶段验证：`python test_auth.py` 68/68、`python -m unittest test_locale test_report_localization test_report_persistence -v` 19 项通过、`node scripts/private-locale.test.mjs`、`node scripts/locale-prepaint.test.mjs` 与 `npm.cmd run build` 通过。

本阶段已由 13.6 的最终回归与交付状态取代。

### 13.6 最终回归与交付状态

- `npm.cmd test` 完整通过；其 pretest 重新生成 26 个静态页面，并覆盖双语正文、路由、首绘 locale、SEO、FAQ 18 组、5 篇文章、性能与现有动画/滚动回归。
- `npm.cmd run build` 独立通过；产物包含英文无前缀页、对应 `/zh` 页、`dist/404.html` 与 `dist/zh/404.html`。
- `python test_auth.py` 为 68/68；`python -m unittest test_locale test_report_localization test_report_persistence -v` 为 19/19。
- 生成物人工结构检查通过：sitemap 为 24 条可索引 URL，英文与中文 RSS 各 5 篇，中文首页和中文 404 均具有 `lang=zh-CN`、en/zh-CN/x-default hreflang；中文 404 正文为“页面不存在”。
- `git diff --check` 通过。构建仍报告既有的大 chunk 警告，未进行与本功能无关的拆包、重构或依赖升级。
- 报告语言切换只读取或生成缓存本地化版本，不重新爬取或研究；历史报告只翻译数据库实际保存的白名单文本，不声称恢复未保存的中文原文。
- 翻译边界仍由测试保证：不会发送完整 `report_json`、完整 `process`、IP、原始昵称、Cookie、token、邮箱或任何未白名单字段。

代码实施完成后仍有两个真实外部门槛：

1. Blog、FAQ、Privacy、Terms 及相关中文 SEO 文案须由真人编辑/法律人员完成发布前审校；当前仓库提供完整待审稿，自动测试不代表人工批准。
2. 生产 CDN/受控边缘层须丢弃访客同名头并覆盖注入可信 `X-MP-Country`，同时在真实 Nginx/CDN 链路验证未知 `/zh/*` 与其他未知路径均返回 HTTP 404。该链路无法在本地工作树证明。

未经用户新增授权，下一步不得推送、创建 MR 或部署；本分支无 upstream，禁止无参数 `git push`。

### 13.7 本地 case 生成失败排查与修复

- 2026-07-21 对本地失败 case 进行了端到端排查。`collector/aggregate.py` 与 `collector/gov3_run.py` 相对指定 GitLab 基线未被双语功能改写；失败不来自报告本地化、JSON 解析或语言切换。
- `deepseek_key.txt` 当前为单行、无占位符、无内部空白；隔离工作树与父项目使用同一把 key。诊断请求不记录 key、报告正文、Cookie、token、邮箱或其他敏感值。
- 使用与生产报告相同的模型、prompt 结构和请求参数连续验证三次，DeepSeek 均返回 HTTP 402。现有实现此前吞掉该 HTTP 异常并返回空字符串，随后错误地保存 `Report generation failed. Showing statistical fallback only.`，因此页面把计费/额度问题伪装成了报告生成问题。
- `collector/aggregate.py` 现会把报告调用的 HTTP 错误提升为安全的 `DeepSeekAPIError`；HTTP 402 明确提示检查 API balance/billing，不读取或回显供应商错误正文。后台 job 已有统一异常边界，会把任务置为 `error`，不再把空 fallback 当成成功报告持久化。
- 新增 `collector/test_aggregate_provider_error.py`；已按 TDD 先观察旧代码失败，再验证修复后通过。当前本地后端已从 `D:\market pilot\bilingual.local\collector` 重启，`GET /api/health` 返回 HTTP 200 与 `{"ok":true}`。
- 修复后验证：`python -m unittest test_locale test_report_localization test_report_persistence test_aggregate_provider_error -v` 为 20/20，`python test_auth.py` 为 68/68，`npm.cmd test`、`npm.cmd run build` 与 `git diff --check` 均通过；构建仍只有既有大 chunk 警告。

当前真实阻塞：同一把 DeepSeek key 仍返回 HTTP 402，代码无法在本地绕过外部额度/计费限制。要恢复真实 case，需为该 key 补充可用额度，或把 `collector/deepseek_key.txt` 替换为另一把有额度的 DeepSeek key，然后重启 8001 后端。不得把这一外部阻塞误报为已验证通过。

### 13.8 已批准：研究管线 locale 贯穿修正

- 用户实测确认中文研究中的最终报告、受访者、分析回答、匹配受访者和采集来源仍泄漏英文，并于 2026-07-21 批准按单管线 locale 分流方案修正。
- 根因已定位：`collector/api/product.py` 只保存 `source_locale`，调用 `gov3_run.run_with_progress()` 时未传 locale；下游 `display_i18n`、`answer`、`induce`、`aggregate`、`persona_titles` 和过程明细均固定输出英文。
- 最新本地成功报告存在 `source_locale=zh-CN`、实际主要内容英文的错配。历史兼容必须检测实际白名单叶子语言，不能盲信错误元数据，也不能伪造未保存的中文原文。
- 本地 `bilingual.local` 研究库是英文占位库；旧中文目录的同名库保留 269 条中文 kept comment。用户已授权先备份 local 占位库，再把旧中文库只读复制到 local 被忽略的数据目录；数据库不得提交 Git。
- 已批准修正设计：`docs/superpowers/specs/2026-07-21-bilingual-research-pipeline-locale-correction-design.md`。下一步是写实施计划并直接按 TDD 执行，不再等待计划审批。
- 实施计划已写入 `docs/superpowers/plans/2026-07-21-bilingual-research-pipeline-locale-correction.md`；按用户既有授权选择当前会话内联执行，不调度子代理。计划顺序为本地中文库恢复、确定性展示投影、模型 prompt、单管线 locale 贯穿、历史错标兼容和全量验收。

### 13.9 已完成：本地真实中文研究库恢复

- 已把原 local 英文占位库备份到 `D:\market pilot\bilingual.local\.local\research-db-backups\tesla-before-locale-correction.db`；备份 SHA-256 与覆盖前目标一致。
- 已将 `D:\market pilot chinese\collector\data\tesla\tesla.db` 只读复制到 local 被忽略的 `collector/data/tesla/tesla.db`；复制后目标 SHA-256 与源一致，源文件哈希未改变。
- 恢复后的研究库包含 `notes`、`users`、`gov_comments`、`gov_profiles` 和 `gov_agents`；269/269 条 kept comment 检测到中文。数据库未进入 Git status，也不得在后续提交中 stage。
- 下一步按 TDD 实现 locale-aware 确定性展示投影，再贯穿模型 prompt 与单一研究管线。

### 13.10 已完成：研究展示值 locale 投影

- `collector/display_i18n.py` 已增加 locale 归一、字段名、单值/列表值和置信度投影；`en` 保持现有英文映射，`zh-CN` 优先保留数据库实际中文值并把固定内部状态映射为中文。
- `collector/mask.py` 的 `mask_agent()` 与 `deident_label()` 已接受 locale。中文画像展示脱敏后的中文阶段、关注点、画像字段、源证据和“从业者”；昵称、联系方式和金额仍先走现有掩码。
- 新增 `collector/test_research_display_locale.py`，已先观察 4 项预期失败，再验证 4/4 通过；`python test_mask.py` 保持 26/26 通过。
- 下一步给回答、维度归纳、报告和受访者标题 prompt 增加同结构中英文模板。

### 13.11 已完成：研究生成 prompt 按 locale 分流

- `collector/answer.py` 已为英文与中文运行选择同结构 prompt；中文回答要求自然中文表态和扎根源文的中文证据，JSON 键、模型参数和态度枚举保持不变。
- `collector/induce.py` 已支持中文子主题、未覆盖提示和确定性 fallback 维度；英文路径维持原有标签。
- `collector/aggregate.py` 已支持中文摘要、结构化报告、诚实边界和失败兜底；中文报告值经过脱敏后不再被英文 guardrail 替换。
- `collector/persona_titles.py` 已支持中文角色标题与中文 LLM 归一模板；信息不足时使用确定性中文抽象角色，不编造身份。
- 新增 `collector/test_research_prompt_locale.py`，6 项测试先红后绿；现有 `test_answer.py` 10/10、`test_induce.py` 15/15、`test_persona_titles.py` 和 `test_aggregate_provider_error` 均通过。
- 下一步把冻结 locale 从 `/api/run` 贯穿 `gov3_run` 的画像、过程、回答、维度和报告组装。

### 13.12 已完成：单一研究管线贯穿 locale

- `/api/run` 继续只有一个研究入口；冻结后的 `source_locale` 现在会显式传入 `gov3_run.run_with_progress()`，没有新建中文路由，也不会因语言切换重新采集或重新研究。
- `gov3_run` 已把同一 locale 贯穿受访者卡片、匹配明细、作答进度、全部/代表性声音、维度、从业者提示和最终报告生成；英文默认路径保持不变。
- 中文采集过程会展示数据库实际保存并经过联系方式/金额掩码的中文评论，不再用英文占位句替代；去噪规则、匹配依据、置信度、画像标签和人物标题均按中文投影。
- 新增 `collector/test_research_pipeline_locale.py`，先验证旧实现的 4 项失败，再覆盖 API locale 传递、中文受访者卡、中文回答卡和中文采集/匹配明细。
- `test_auth.py` 的研究任务替身已同步新 `output_locale` 参数；首次全量回归准确暴露该替身签名不兼容，修正后重新验证为 68/68。
- 本阶段回归：`python -m unittest test_research_pipeline_locale -v` 4/4；`test_mask.py` 26/26、`test_answer.py` 10/10、`test_induce.py` 15/15、`test_persona_titles.py` 全部通过；研究展示、prompt 和报告持久化 unittest 13/13。
- 下一步修正历史报告错误 `source_locale` 元数据的兼容判定，然后进行全量回归、重启本地服务并跑真实中文 case。

### 13.13 已完成：历史报告语言错标兼容

- `report_localization` 新增只读取 `report-localization-v1` 白名单文本叶子的主语言判定；包含 `FSD` 等英文产品词的中文叶子仍按中文计算，平票返回 `unknown`，不会武断覆盖元数据。
- 对具备新元数据但 `source_locale` 与实际白名单内容主语言相反的历史快照，读取层改用实际主语言；不修改历史数据库行，也不声称恢复数据库未保存的中文原文。
- 该兼容使此前“标记为 `zh-CN`、实际主要为英文”的成功报告按英文原稿处理，用户切到中文时会进入既有白名单翻译缓存状态机，不会重新爬取或研究。
- 新增两项回归：中文内容混有产品英文词仍识别为中文；英文历史快照即使被错标 `zh-CN` 仍识别为英文。`test_report_localization` 13/13，`test_locale` 与 `test_report_persistence` 合计 8/8。
- 下一步执行前后端全量回归、重启 local 8001 服务，并真实生成一条中文 case 验证五个用户可见面。

### 13.14 真实中文 case 验收进度

- 已从 local 8001 通过真实认证与 `/api/run?locale=zh-CN` 完成一条 200 位受访者的中文研究任务，保存为本地报告 ID 38；未使用测试替身，任务实际经过 `answer` 与 `aggregate` 阶段。
- 结构化语言检查未输出报告正文或源评论：最终报告 87/87 个文本叶子含中文且无纯英文叶子；受访者、分析回答、匹配受访者的用户可见内容均无非预期纯英文。
- 首轮检查在采集来源发现两个 `denoise/examples/*/reason` 仍显示内部码 `zero_info`。已新增失败回归并把该确定性状态投影为“零信息”；研究管线与展示回归重新通过。
- 下一步重启后端加载该最后修正，重新检查报告结构和浏览器页面，再执行最终全量测试与 Git 清洁度检查。

### 13.15 已完成：真实中文 case 与浏览器验收

- 后端加载最后修正后，第二条真实中文任务完成 200/200 作答并保存为本地报告 ID 39。API 返回 `source_locale=zh-CN`、`display_locale=zh-CN`、`localization.status=original`。
- 按用户可见字段统计且排除 persona ID、头像路径、脱敏昵称和内部状态：最终报告检查 85 个文本叶子、受访者 3170 个、分析回答 527 个、匹配受访者 92 个、采集来源 12 个；五组的非预期纯英文计数均为 0。
- Playwright 使用本机 Edge 访问 `http://localhost:5173/report/39`，真实登录后确认最终报告和受访者中文界面可见，已知英文泄漏词计数 0，报告页面控制台错误 0。
- 浏览器验收同时发现私有中文页正文虽为中文，`<html lang>` 仍被 SSG hydration 重置为 `en`。首绘 resolver 现在在解析 locale 时同步设置文档语言，LocaleProvider 在下一帧再次固化并在手动切换时即时更新；重新验证 `lang=zh-CN`。
- 验收截图仅保存在被忽略的 `D:\market pilot\bilingual.local\.local\report-39-zh.png`，不进入 Git，也未记录 Cookie、token、原始昵称、源评论或报告正文。
- 下一步仅剩最终全量测试、`git diff --check`、工作树与本地服务状态核对。

### 13.16 最终收口状态

- 功能分支 `codex/bilingual-language-switch` 的中英文切换及研究管线 locale 修正已完成；按用户既有授权选择“保留本地分支与隔离工作树”，未推送、未创建 MR、未部署，也未修改父工作树。
- 最终后端验证：指定 36 项 unittest 全部通过；`test_mask.py` 26/26、`test_answer.py` 10/10、`test_induce.py` 15/15、`test_persona_titles.py` 全部通过、`test_auth.py` 68/68。
- 最终前端验证：`npm.cmd test` 完整通过并生成/检查 26 个 SSG 页面；独立 `npm.cmd run build` 通过。构建只有既有的 Three.js 大 chunk 警告，未做无关拆包或依赖升级。
- 最终浏览器验证：`http://localhost:5173/report/39` 为中文报告，文档 `lang=zh-CN`，五个用户可见研究区域的已知英文泄漏词为 0，报告页控制台错误为 0。
- local 服务保持可用：Vite 在 `http://localhost:5173`，FastAPI 在 `http://127.0.0.1:8001`，`GET /api/health` 返回 200。测试账号与真实 API key 仍只存在本地被忽略文件/数据库中。

仍需如实保留的外部发布门槛没有变化：Blog、FAQ、Privacy、Terms 和相关中文 SEO 待真人编辑/法律审校；生产 CDN/Nginx 的可信 `X-MP-Country` 注入与未知路由 HTTP 404 必须在真实边缘链路验证。本地实现和测试不能替代这两项生产验收。

### 13.17 已完成：已打开页面的全站语言同步

- 用户实测指出：在 A 页面切换语言时，其他已打开页面也应同步，而不是只更新当前 document。复现确认原实现只更新当前 `LocaleContext`；共享 `mp_locale` Cookie 不会向其他标签页触发事件，因此 B 页面保持旧 URL 和旧语言。
- 手动切换现在仍以 `mp_locale` Cookie（以及登录账户偏好）为真源，同时通过 `mp_locale_sync` 发送一次性 `storage` 事件；发送后立即删除该 localStorage 键，不把 localStorage 变成新的长期偏好存储。
- 其他已打开页面收到事件后会同步 React locale、`window.__MP_RESOLVED_LOCALE__`、文档 `lang` 和公开页 `/zh` 路由；私有页保持原 URL，只同步整页界面语言。事件不会再次广播，不会形成循环，也不会重新运行研究。
- TDD：`scripts/private-locale.test.mjs` 先因缺少跨页监听而失败，修复后通过，并约束 storage 监听、公开路由同步、resolver 更新与同步键即时删除。
- Playwright 双页验证：`/zh/solutions + /zh/tech` 可一起切到 `/solutions + /tech` 和 `lang=en`，再一起切回 `/zh/* + lang=zh-CN`；公开页与已打开的 `/login` 私有页也可双向同步，私有 URL 保持不变。
- 最终验证：`npm.cmd test` 完整通过并检查 26 个 SSG 页面，独立 `npm.cmd run build` 通过；仍只有既有 Three.js 大 chunk 警告。浏览器双页与公私页双向同步回归通过。下一步提交本修复并保持 local 服务，不推送、不建 MR、不部署。

### 13.18 2026-07-22 发布前门禁

- 用户已明确授权按“GitLab 内部合并 → 生产部署与验收 → 脱敏同步 GitHub → 本地工作树收拢”的顺序自行完成外部发布；仍禁止无参数 `git push`、force push 和携带本地密钥/数据库/真实数据。
- 发布前发现 `unittest discover` 不适用于仓库内“导入即退出”的独立测试脚本；该入口会把正常 `SystemExit(0)` 误报为导入错误并因共享模块状态产生顺序污染。改用项目实际的 unittest 模块与逐文件测试入口后，`test_gate.py` 22/22、`test_gov3_config.py` 全部通过。
- `test_aggregate.py` 的中文报告 fixture 仍使用新增双语接口的默认 `en`，因此被英文输出 guardrail 按设计替换。已保留 24/29 的 RED 证据，并仅把中文报告和脱敏 fixture 显式标注为 `output_locale="zh-CN"`；生产代码未改动，修正后 29/29 通过。
- 新鲜后端验证：双语核心 36/36、aggregate 29/29、mask 26/26、answer 10/10、induce 15/15、gate 22/22、auth 68/68，persona title 与 gov3 配置测试全部通过。
- 新鲜前端验证：`npm.cmd test` 完整通过并重新生成/检查 26 个 SSG 页面；独立 `npm.cmd run build` 通过，仍只有既有 Three.js 大 chunk 警告。
- 当前跟踪树以及 `origin/main..HEAD` 提交历史的严格密钥模式扫描均为 0；`collector/deepseek_key.txt`、`collector/resend_key.txt`、`collector/data/` 和 `collector/users.db` 均保持 Git 忽略。
- 下一步：提交本次测试维护与门禁记录，显式推送 `codex/bilingual-language-switch` 到 GitLab 并创建 MR；远端合并前再次确认 GitLab `main` 仍为固定基线。

### 13.19 已完成：GitLab 内部集成

- 发布前测试维护与门禁记录已提交为 `283fd61`；首次推送显式使用 `git push -u origin codex/bilingual-language-switch`，没有执行无参数 push。
- GitLab 已创建 MR `!16`，服务端 `refs/merge-requests/16/head` 与功能分支均为 `283fd61`；仓库没有 `.gitlab-ci.yml`，因此不存在可等待的 GitLab CI pipeline。
- 合并前再次通过 `git ls-remote` 确认远端 `main` 仍是获批基线 `179f6ac8`，且该提交是功能分支祖先；随后显式 fast-forward `codex/bilingual-language-switch:main`。
- 合并后 GitLab `main` 与功能分支均指向 `283fd61`，未使用 rebase、force push 或未验证的合并提交。
- 下一步：只读盘点生产服务与代理配置，建立数据库、Web、后端和 Nginx 可恢复备份，再从该 GitLab main 提交部署并做真实边缘链路验收。

### 13.20 已完成：生产部署与真实边缘回归

- 生产部署来源为 GitLab `main@9ae90728ae0937c275fac069c54440b9dae22246`。本地生成的 Web、collector 与 deploy 三份归档在上传前后分别核验 SHA-256，一致后才进入候选目录。
- 切换前已在服务器本地建立仅 `intern` 可访问的完整备份：`/home/intern/marketpilot-backups/pre-9ae9072`，包含旧 Web、旧 collector（含生产数据库与本地密钥）、`.env`、Nginx 配置和两个 systemd unit；旧活动目录另保留为 `/home/intern/marketpilot/web.pre-9ae9072` 与 `/home/intern/marketpilot/collector.pre-9ae9072`。
- 部署脚本先停止 `marketpilot-api.service` 与 `marketpilot.service`，再最终同步生产 `data/`、数据库和本地密钥，原子切换 Web/collector；任何失败都会恢复旧目录、旧 Nginx 配置并重启服务。实际切换成功，`marketpilot-api.service`、`marketpilot.service` 与 `nginx.service` 均为 active，`GET http://127.0.0.1:8001/api/health` 返回 200。
- 真实 HTTPS 回归：`/`、`/zh`、`/api/health`、`/sitemap.xml`、英文 RSS 与中文 RSS 均返回 200；英文未知路由和 `/zh/*` 未知路由均返回真实 404，中文 404 的 `<html lang>` 为 `zh-CN`。
- SEO/静态产物回归：英文与中文首页均包含 en、zh-CN、x-default hreflang；sitemap、英文 RSS、中文 RSS 均可按 XML 解析。24 个公开页面与 Login、Register、Forgot、Account、Settings、Research、Report 壳层共 31 个入口逐页请求，失败数为 0；未登录 `/api/auth/me` 按预期返回 401。
- locale 安全边界已在真实 Nginx 链路验证：访客伪造 `X-MP-Country: CN` 且使用不支持的浏览器语言时，resolver 返回 `en/default`；同时伪造 `X-Forwarded-For` 也不会参与 locale 决策。自动判断请求没有写入 `mp_locale` Cookie。
- 仍需如实保留的生产能力边界：当前受控 Nginx 已清空访客传入的 `X-MP-Country`，但服务器前方没有已确认的可信 CDN/GeoIP 国家信号可供覆盖注入，因此“按可信 IP 国家自动判断”目前安全降级为英文默认值，不能宣称国家判断已启用。Blog、FAQ、Privacy、Terms 与中文 SEO 已由用户完成功能层面的手工检查，但正式编辑/法律批准仍属于产品发布流程之外的人工责任。
- 下一步：把已经单独构建和验证的公开脱敏提交推送至 GitHub 特性分支，经 GitHub CI/PR 后合并公开 `main`；随后只做只读本地工作树归类，不删除父工作树的用户文件、数据库、密钥或其他未跟踪内容。

### 13.21 已完成：GitHub 脱敏公开发布

- 公开发布从 GitHub `main@3ed77546ed598ba88f2b7cefb44443f6e0ae47ab` 建立 `codex/public-bilingual-release`，只迁移双语产品代码、公开测试与公开文档；没有携带 GitLab 地址、生产 IP、部署目录、内部 Spec/Handoff、`AGENTS.md`、数据库、密钥或本地运行产物。
- 发布前重新通过 `npm.cmd test`（26 个 SSG 页面）以及公开仓库全部 `collector/test_*.py`；92 个变更文件的禁止路径计数为 0，严格敏感模式命中为 0，`git diff --check` 通过。
- 已显式推送 GitHub 特性分支并创建 PR [#3](https://github.com/Dgeloe4-yb/market-pilot/pull/3)。push 与 pull_request 两组 GitHub Actions 的 frontend/backend 共 4 个检查全部通过。
- PR #3 已 squash 合并；公开 GitHub `main` 当前提交为 `2513ad2dbd611c210606a71dbce8534211fedac5`，远端 main tree 与经过本地测试和敏感信息门禁的公开发布 tree 完全一致。
- 下一步仅剩本地工作树归类。公开 GitHub 工作树属于外部路径命名 worktree，按完成分支规则保留，不自动删除；父工作树的所有未跟踪用户内容保持不动。

### 13.22 已完成：本地工作树安全收拢

- 已分别核对每个 worktree 的已跟踪差异、折叠未跟踪条目与展开后的未跟踪文件数。父工作树 `D:\market pilot` 的真实状态为：1 个已跟踪差异、46 个折叠未跟踪条目、105 个未跟踪文件；不得再把 46/47 个状态行误称为代码改动。
- 已移除两个状态干净、路径位于 `.claude/worktrees/` 且 HEAD 已被 GitLab `main` 包含的旧 worktree：`fervent-banzai-a86f18` 与 `solutions-page`；随后执行 `git worktree prune`，清理已不存在的临时 worktree 登记。对应提交和分支仍可从 Git 恢复。
- 继续保留五个有明确用途或不具备自动删除授权的工作目录：父工作树、`bilingual.local` 发布源、`market pilot chinese` 历史中文来源、GitHub 公开发布 worktree、GitLab 旧热修 worktree。后四者状态均干净；外部命名 worktree 按完成分支规则不自动删除。
- `bilingual.local` 仍含被 Git 忽略的本地 API key、测试数据库与运行产物；父工作树仍含用户未提交内容。若未来要真正收敛为单一物理目录，必须先逐项迁移并核验这些非 Git 数据，再由用户确认具体删除目标，不能把本次安全归类等同于已经删除全部重复目录。

### 13.23 已完成：生产 DeepSeek key 刷新与 402 修复

- 用户上线实测发现研究请求返回 DeepSeek HTTP 402。只读追踪确认 `collector/ds_key.py` 在生产优先读取 systemd `EnvironmentFile=/home/intern/marketpilot/.env` 中的 `DEEPSEEK_KEY`；生产 `collector/deepseek_key.txt` 实际为空，运行进程持有的 key 与旧 `.env` 一致、与用户确认可用的本地 key 不一致。
- 修复前使用生产运行配置发送不输出响应正文的最小 DeepSeek 请求，稳定复现 HTTP 402；本地候选 key 通过单行、非空、无占位符检查，并在服务器临时候选目录直接验证为 HTTP 200 后才进入替换。
- 旧 `.env` 已备份为 `/home/intern/marketpilot-backups/pre-key-refresh-20260722T104415/marketpilot.env`，目录与文件权限限制为仅 `intern` 可访问。替换过程只原子更新唯一的 `DEEPSEEK_KEY`，其他环境配置行保持不变；正式 `.env` 权限仍为 `600`。
- `marketpilot-api.service` 与 `marketpilot.service` 已重启并保持 active；运行中 FastAPI 进程持有的 key 与候选一致，`GET /api/health` 返回 200。使用运行进程实际 key 再次发送同一最小 DeepSeek 请求返回 HTTP 200，线上 `/api/health`、`/` 与 `/zh` 均返回 200。
- 服务器临时候选 key 文件和候选目录已在成功验证后删除；正式 key 只保留在生产 `.env` 与本地被 Git 忽略的源文件中，未输出、未提交、未同步 GitHub。
- 可复用部署结论：代码部署按设计保留生产 `.env`，因此不会自动采用开发机的密钥轮换。以后发布前必须把“生产运行进程当前 secret 是否需要显式轮换”作为独立门禁；如需轮换，应先候选验证、服务器内备份、原子替换、重启并用运行进程实际配置做最小供应商请求。
