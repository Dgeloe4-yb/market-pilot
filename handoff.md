# Market Pilot · 交接文档 (handoff)

> **2026-08-04 当前权威入口：** 先读下方“Realtime Persona 无删除收口基线”。本文其余章节是历史记录；凡与本节冲突，以本节和 2026-08-04 连续运行 SPEC 为准。

## 0. Realtime Persona 无删除收口基线（当前）

### 代码身份

- Worktree：`D:\market pilot\realtime-pipeline.local`
- Branch：`codex/realtime-persona-profile-contract-fix`
- GitLab `main` 收口基线：`ce7a1fbe013ac08d66d6e316a31db6d2fe54934a`（MR 18）。
- 已提交跑通基线：`2a832d6af141b20851c6085db6bff8c8523dde37`。
- 已提交连续运行修复：`6b931c27b6a3747d524253222b83fdd62fbbfaa9`。
- 已提交 v5 Provider 预算契约修复：`44507a4bc0be24452dfcb0e10b7702ed199d156f`。
- 已提交历史 schema v3 集成入口兼容修复：`af179ad5001b2bbcfd3a64391020c1310c98f242`；v5 正式入口仍强制走 creation saga。
- `44507a4` 已包含 `collector/research/repository.py` 与 `collector/test_provider_clients.py` 的两处原未提交修复；不得把它们误当成实验代码清掉。
- 2026-08-04 发布前审计确认：当前分支相对 GitLab `main` 有 6 个待发布业务提交；MR 17/18 的 source commits 均在当前祖先链中，两个 merge shell 仅存在于 `main`；双方可无冲突合并。

### 活跃运行身份

- Database：`D:\market pilot\realtime-pipeline.local\collector\.local\manual-live\study.db`
- 最新成功锚点 Run：`ec5d1c0d-298d-46f4-8ac2-42ac724179bd`
- 状态：`report_ready`；配置：`realtime-pipeline-v3-continuous-run-1`
- collecting、screening、building_panel、answering、synthesizing 均为 `completed`
- Provider Calls：456 `succeeded`、22 `technical_failure`
- Candidates：200 accepted、3 ambiguous、20 rejected
- Panel：200 / 200
- Persona Profiles：200 / 200 具有非空动态维度
- Persona Responses：180 success、20 technical_failure
- Report：1 个版本；Findings：6 条 `supported`

### 已完成的零成本验证

- v5 DeepSeek / TikHub 预留边界回归：2 / 2 通过。
- `collector/test_provider_clients.py`：59 / 59 通过。
- `collector/test_research_worker.py`：121 / 121 通过。
- 隔离 `APP_DB` 的 `collector/test_study_api.py`：28 / 28 通过。
- M2 Handler：18 / 18；M3 E2E：4 / 4 通过。
- Realtime collection、resilience、scheduler、v5 runtime、creation saga、report persistence、Persona cards、candidate profiles、read/progress API、completion 聚焦脚本通过。
- `npm.cmd test` 全部通过，包含生产 SSG build 和全部串行前端脚本。
- `python -m compileall research api` 与 `git diff --check` 通过。
- schema v3 真实入口回归：`test_real_study_runner.py` 31 / 31、`integration.test_real_pipeline_smoke` 14 通过 / 1 个 live-provider gate 跳过、`test_study_creation_saga.py` 28 / 28。
- 发布前剩余聚焦回归全部通过；其中 read API 32 / 32、Study API 28 / 28 使用彼此隔离的 `APP_DB`，避免模块导入阶段污染活跃数据库。
- 当前服务监听：前端 `127.0.0.1:5173`，API `127.0.0.1:8001`；研究 Worker 存在。

### 已知测试夹具债（不是当前产品链路回归）

- `test_research_repository.py`、`test_research_progress.py` 的持久化分组，以及 `test_realtime_pipeline_acceptance.py` 仍通过旧的 `production + confirm_draft` 入口直接创建 Run；v5 creation saga 已明确禁止该入口，因此这些脚本在测试准备阶段失败。
- `test_realtime_pipeline_acceptance.py` 还把 migration 固定为 1–8；当前数据库实际包含 1–10。
- `test_study_api.py` 若不显式使用隔离 `APP_DB`，会受到模块导入期全局数据库状态污染；使用隔离数据库后 28 / 28 通过。
- 上述盲区不得用于否定成功 Run，也不得通过放宽正式 v5 边界来“修绿”；后续应单独迁移测试夹具到 creation saga。

### 收口与启动纪律

1. 不删除、重置、clean、checkout 覆盖、迁移或清空活跃数据库。
2. API 与 Worker 必须显式指向同一绝对 `APP_DB`；新 Run 前先核对数据库和 Worker 唯一性。
3. 不再使用本文下方旧 `serve.py:8000`、Tesla 固定样本或 `data/tesla/tesla.db` 作为 Realtime Persona 启动说明。
4. 当前正确入口是 FastAPI `collector/api` 的 `8001` 与 Vite 的 `5173`；前端通过 `/api` 代理访问后端。
5. 真实 Run 数据继续留在本地 SQLite；Git 只收代码、测试和文档，不收 `.local`、数据库、密钥或真实受访者文本。

---

> 给「新 session 的 Claude」与用户接续用。读完这份就能无缝继续。
> 最后更新：**前端 UI 深色 Linear 改版进行中**（分支 `feat/ui-polish`）。当前**两个 session 并行**：A=Home 页、B=技术原理(Tech)页。见 §-4（最新）。OTP 改造见 §-3，邮箱登录见 §-2，P0/部署见 §-1。

---

## -4. 前端 UI 改版（分支 `feat/ui-polish`）—— 双 session 并行：Home + 技术原理

> ⚠️ **本节是给「技术原理(Tech)页 session」的主交接**。Home 页由另一 session(A)在改，两边共享同一工作区,务必按下面的边界来,别互相覆盖。

### ① 并行协作边界（最重要，先读）
- **能并行，前提=各改各的文件。** 同一个 `D:\market pilot` 文件夹、同一 git 工作区。
- **Home session(A) 拥有**：`src/pages/Home.jsx`、`src/components/{ProductShowcase,BlurText,ShinyText,RotatingText,SpotlightCard}.jsx`。
- **Tech session(B) 只动**：`src/pages/Tech.jsx` + 新建 `Tech*` 前缀的组件（如 `TechPipeline.jsx`）。
- **高危共享区 = `src/index.css`**：两边都可能加样式 → 约定**只追加、各加各的块、不改对方的**；能用组件 inline/类就别动全局 css。
- **共享组件**（`SpotlightCard`、`BlurText`、`ShinyText`、`RotatingText`、`Icons.jsx`）：**只读复用，别改签名/删 prop**。要改先在本节留言。
- **提交纪律**：别用 `git add -A`（会暂存对方半成品）。各自 `git add <自己的文件>`；commit message scope 写 `(home)` 或 `(tech)`。push 前 `git pull --rebase`。

### ② ⚠️ 预览环境的 framer / CSS 过渡坑（必读，省你半小时）
**preview/截图渲染器是「隐藏标签页」，浏览器会暂停 framer 动画 + CSS 过渡。** 后果：
- `whileInView`（IntersectionObserver 入场）**不触发** → 元素永远停在 `initial`（常见 `opacity:0` → 整块看不见）。
- `AnimatePresence` 的 **exit 回调不触发** → 退场元素不卸载、会**堆叠**。
- `height: 0 → auto`、Tailwind 任意值 `max-h-[...]`、`grid-rows-[1fr]` 在预览里**量到 0px**（过渡卡在首帧）。
- `preview_screenshot` 在有动画画布(DotField)/无限 CSS 动画的页上**超时**。
**对策（已在 ProductShowcase 落地，照抄）**：
- 关键内容**别依赖 framer 才可见**：要么不写 `initial:opacity0`，要么用 `animate`(挂载即播)替代 `whileInView`。
- 折叠/展开用 **inline `style={{maxHeight: open?600:0, transition:'max-height 320ms'}}`**（inline 必生效），别用 framer height、别用 Tailwind 任意值。
- 验证别靠截图：用 `preview_inspect` / `preview_eval` 读 DOM + `getComputedStyle`；动画/过渡类的视觉**以用户真实浏览器为准**（预览看不到是正常的）。

### ③ 设计语言（深色 Linear，已锁定）
- **主题**：近黑底 + Linear 靛蓝强调。token 在 `src/index.css @theme`：`--color-canvas:#0b0c0e`、`--color-surface:#16171a`、强调 `--color-blue-500:#5e6ad2`(hover 更亮 600/700)；`ink-*` 深色**反转**(高档=浅=文字，低档=暗=表面/边框)。**改色只动 token，全站 className 自动跟。**
- **字体**：拉丁/数字=Inter；**中文大标题=思源宋体**(`font-display`)；正文中文=Noto Sans SC；mono=SF Mono 栈。大标题用 `font-display`，正文 `font-sans`。
- **视觉招数**（学 atypica/aaru/Linear，已在用）：① mono 小标签(`font-mono uppercase tracking-[0.18em] text-blue-500`)做 eyebrow；② 玻璃卡 `border-white/10 bg-white/[0.035] backdrop-blur-2xl`；③ `SpotlightCard` 光标跟随光晕；④ 靛蓝辉光 `bg-blue-500/20 blur-[130px]`；⑤ 把**真产品 UI 缩小成 mock 截图**当实证(不是抽象描述)。
- **审美红线**(用户全局)：无高饱和紫粉渐变、无 emoji 当图标、克制留白有质感。

### ④ 品牌价值框架（已和用户聊定，Tech 页要承接这套）
- **品牌主张**：「**拒绝完美的假调研**」/「太完美的调研，往往是假的」。反套路——同行的合成数据"太完美所以是假的"，我们敢标 NA、敢说不知道。
- **命门(为什么信我们)**：真实数据建模 → 可溯源(每个结论点回一条原话) + 不编造(NA 纪律) + 脱敏。**这是和所有同行的分水岭**(别人是 LLM 拿 query 直接编 agent，我们是 query+平台 → 实时抓真实数据 → pipeline → 才生成 agent)。
- **两大技术护城河(并列，都吹)**：① 强数据爬取(顺着用户要研究的任意平台实时抓真人建模，按问题现做 Panel)；② 真实 pipeline(数据治理)。
- **规模(放心吹，后续兑现)**：上百个 agent 同时仿真，量变引起质变——既吹「数量多」，也讲「看的是声音的**分布**(分歧/长尾)而非平均」。
- **资产飞轮**：私有人设库，用一次沉淀一次，越用越值钱。
- **平台口径**：愿景版图覆盖国际平台 **Reddit / TikTok / YouTube / Instagram**(见用户的行业矩阵：父行业/子品类/孙人群/主料源)。营销页按愿景吹，但用**假案例**要标「演示·已脱敏」。（注意：现网真实产品当前写死「小红书×特斯拉」，Tech 页吹愿景时口径要圆得过去。）

### ⑤ Home 页进度（A session 已做，供 B 参考风格，勿改）
- 首屏：门牌「拒绝完美的假调研」+ ShinyText 英文 kicker `Insight, by conversation.` + 思源宋体巨幕「对话即洞察」(BlurText 逐字浮现) + 靛蓝辉光。
- `ProductShowcase`：两张**缩小版真面板**(左=数据治理流水线/每步可展开+内部滚动；右=可溯源报告)，案例=美妆·35-45 成分怀疑党(Reddit+TikTok)，全演示假数据。**这是 atypica 式「产品 UI 当实证」的范本，Tech 页可复用同套视觉。**
- 待接：「编的 vs 真抓的」对比图、CountUp 大数字反差屏。

### ⑥ 技术原理(Tech)页 —— 优化思路 & 当前任务（B session 干这个）
**现状**：`src/pages/Tech.jsx` 已有内容骨架(论证是对的)，但排版还是「卡片宫格」太平、缺重音节奏，且**视觉未按深色 Linear 精修**。现有结构：Hero → 三信条(真实/可溯源/不编造) → 数据来源三种 → **端到端流水线五阶段** → 自研数据治理三道工序 → 可靠性护城河四条 → CTA。

**优化思路(把"宫格"换成"一屏一论点+一个视觉装置")**：
1. **保留论证骨架，重排呈现**——内容基本对，主要是换装置、做深色精修、加节奏。
2. **三信条** → 改成**编号叙事段 01·02·03**(学 atypica 的章节脊柱)，别再三张并列卡。
3. **数据来源三种** → 配真实**平台 logo**(Reddit/TikTok/YT/IG)实证。
4. **流水线五阶段(重头戏)** → 做成**滚动逐步点亮的流程图**：一句 query 从左流到报告。⚠️ 入场动画用 `animate`(挂载即播)或纯 CSS，别用 `whileInView`(预览不触发)。可考虑复用 Home 的 `ProductShowcase` 那种「真面板 mock」当某一步的展开示例。
5. **数据治理三道工序** → 做成**分层堆叠图**(学 atypica 四层数据集)，强调「逐层提炼，不是凭空生成」=命门可视化。
6. **护城河** → 把 **NA 纪律**单独拎出来做一个**反差金句屏**(「同行永远有答案，我们敢说不知道」)，呼应品牌主张。
7. 可加一屏 **「编的 vs 真抓的」对比图**(左 LLM 凭空编 / 右 实时抓真人→pipeline)——命门的核心论点图，Home 也想要，谁先做谁建组件、另一边复用。

**可直接复用的组件**：`SpotlightCard`(光标光晕卡)、`BlurText`(逐字浮现，仅挂载播放，安全)、`ShinyText`(高光扫字)、`RotatingText`(词条轮播)、`Icons.jsx`。需要展开/折叠就抄 `ProductShowcase` 里 `PipelineStep` 的 inline-maxHeight 写法。

**本地怎么跑**：见 §-3 C（后端在 collector 起 8001，前端 `npm.cmd run dev` 起 5173）。Tech 页路由 `/tech`。

---

## -3. 最新：邮箱验证码(OTP)改造 + Resend 真发信打通（分支 `feat/email-otp-verification`，**未合并 main**）

**一句话**：邮箱验证从「链接」**全面改为「6 位验证码(OTP)」**；Resend 真发信已打通（域名 Verified + key 就位 + 真邮件送达 Gmail/163）。后端 64/64 测试、前端构建通过、两轮代码评审 + 终审 Ready to Merge。**分支保留未合并**，等 UI 优化后一并合/开 MR。spec/plan：`docs/superpowers/*/2026-06-26-email-otp-verification*`。

**A. OTP 改造（前后端）**
- **登录模型**：登录=邮箱+密码（**验证码只用于注册激活和改密**，登录本身不要码）。
- **三条流**（全单页内联，共用 `components/CodeInput.jsx`）：① 注册=邮箱+密码→发码→同页填码→完成即登录；② **未激活登录**=输对邮箱密码→后端自动发码+同页弹码框→输码激活并登录（**根治之前"未激活卡死、无重发入口"**）；③ 忘记密码=邮箱→发码→同页填码+新密码→重置→回登录。
- **友好报错**（用户选，接受泄露邮箱存在性换体验）：未注册→「该邮箱未注册·去注册」；密码错→「密码错误」。
- **安全默认**：码 6 位 / 10 分钟有效 / 60 秒重发冷却 / 单码错 5 次作废；`send-code`·`verify-code`·`reset` 均按 IP+邮箱限流；**register 限流前置**（防僵尸账号）。
- **后端**（`auth.py`）端点：`register`·`send-code`·`verify-code`·`login`·`reset`；**移除旧 `GET /verify?token=` 和 `POST /forgot`**。`email_tokens` 加 `attempts` 列（`init_db` 幂等迁移），`token` 列改存 6 位码、去 UNIQUE；新增 `db.create_code/get_active_code/incr_code_attempt/use_code`；`security.gen_code`；`mailer.send_verify/send_reset` 改发码文本；`models` 新增 `SendCodeIn/VerifyCodeIn/ResetIn` 删 `ForgotIn`。
- **前端**：新增 `CodeInput`；重写 `Login/Register/Forgot`；**删 `pages/Verify.jsx`·`Reset.jsx` 及 `/verify`·`/reset` 路由**；`auth/api.js` 增 `sendCode/verifyCode`、改 `register/login/reset`、删 `verify/forgot`；`AuthContext.login` 处理 `needCode`。
- **顺手修**：登录页 `[object Object]` 报错 → `api.js._errMsg` 归一化 FastAPI 的 string / 422-array detail。

**B. Resend 真发信已打通（旧 §⚑ 待办现已完成）**
- 域名 `marketpilot.worldon.ai` 在 Resend **Verified**（Spaceship DNS：DKIM/SPF/MX 生效，DMARC p=none）。
- key 在**本地** `collector/resend_key.txt`（已 gitignore、git 历史无泄露）；发件人 `noreply@marketpilot.worldon.ai`。
- 实测：注册/重置邮件真发到 **Gmail、163 都收得到**（163 这类国内邮箱也通；送达性以实测为准，国内优化本期不做）。
- ⚠️ **生产服务器还没放 key**：上线时要把 key 也放到服务器 `collector/resend_key.txt` 并重启 API 服务（本地已验证，生产是另一台机 47.251.243.127）。

**C. 怎么本地跑（OTP 版，已替代 §-2 的链接版跑法）**
- 后端：**必须在 collector 目录起** → `cd "D:\market pilot\collector"` 然后 `python -m uvicorn api.app:app --port 8001`。
- 前端：`cd "D:\market pilot"` 然后 **`npm.cmd run dev`**（PowerShell 下用 `npm.cmd` 不是 `npm`；命令分行，别用 `&&`）。
- 重启后端要在**同一窗口** Ctrl+C 再起，别新开窗口（否则撞 8001 → `Errno 10048`）。需要释放端口：`Stop-Process -Id (Get-NetTCPConnection -LocalPort 8001 -State Listen).OwningProcess -Force`。
- 验证码真发到邮箱（Resend 已通）；无 key 时仍打印到控制台。

**D. 分支状态**：`feat/email-otp-verification`（从 main 切出，含 spec/plan + B1-B5 后端 + F1-F6 前端 + 两轮评审整改，共 15 commits）。**未合并 main**——用户选"保留分支先做 UI 优化"，之后再合并/开 MR（远程 GitLab，开 MR 走网页，不是 `gh`）。

---

## -2. 邮箱登录功能（分支 `feat/email-auth`，**已被 §-3 的 OTP 版取代**；本节为历史）

**做到哪了：** 邮箱+密码登录**核心全栈已完成并验证**（后端 47/47 测试 + 浏览器端到端通过）。当前正在补"登录态融入站壳"的前端（导航栏/设置页/历史记录），按计划逐任务做。

**A. 已完成（在 `feat/email-auth` 分支上，~18 commits）**
- **后端**：新建 FastAPI 服务 `collector/api/`（与老 `serve.py` 看板分离，老看板不动）。模块：`db.py`(独立 `app.db`，4 表 app_users/email_tokens/sessions/user_reports) · `security.py`(bcrypt/token/过期) · `mailer.py`(Resend 适配器，**无 key 时把链接打到控制台**) · `models.py` · `deps.py`(current_user 鉴权) · `auth.py`(注册/验证/登录/登出/me/找回/重置) · `product.py`(迁移 /api/run /api/job 加鉴权 + 报告按账号落库 + /api/reports) · `ratelimit.py`(内存限流) · `app.py`(装配+CORS)。
- **前端**：`src/auth/`(api.js 同源相对请求 + AuthContext) · 改造 Login 接真 · 新增 Register/Forgot/Reset/Verify 页 · RequireAuth 守卫 · Account 页历史报告列表+详情。
- **同源关键决策**：session cookie 是 **SameSite=Lax，跨域 fetch 不携带** → 前端全部走**同源相对请求**，Vite 代理 `/api`→**8001**（不是 8000！老 serve.py 看板才是 8000），生产 nginx 同样 `/api`→8001。
- **审查修掉的真 bug**：①`/api/job` 越权(IDOR)已加归属校验；②Account 历史没解包 `{reports:[...]}` 已修。
- **测试**：`collector/test_auth.py`（`python test_auth.py`，临时 APP_DB 不碰真库、打桩不真发信/不调 LLM）。

**B. 站壳登录态整合（已完成）**：导航栏感知登录态（未登录显「登录」/已登录显头像下拉：邮箱·历史记录·设置·退出，删了帮助按钮）；新建 `/settings` 设置页（**只放真实字段**：邮箱/验证状态/注册日期 + 修改密码，无任何伪造字段/付费 tab）；`/account` 改为纯「历史记录」页；后端 `/me` 增返 created_at + 新增 `/change-password`（校验当前密码、改后踢全部会话）。spec/plan：`docs/superpowers/*/2026-06-24-auth-site-integration*`。

**C. 历史报告 1:1 回放（已完成）**：新建 `/report/:id` 回放页——点历史记录进入，**1:1 还原当时跑完的样子**（左栏流水线各步已完成可展开溯源 + 右栏完整报告 + 提问回显，无假加载）。实现=**复用 Research 加 `replay` 入参**（传入已存完整 result 即跳过 fetch/轮询/动画，以 done 态渲染）；**不重跑、不调 DeepSeek**，只读 `/api/reports/:id`。spec：`docs/superpowers/specs/2026-06-24-history-replay-design.md`。

**D. 一批 UX 修复（已完成）**：① 头像下拉悬停空隙导致点不到 → top-full+pt-2 透明桥接；② 登录后跳 `/research` 自动跑 case → 改跳首页 `/`；③ 删「开始研究」导航按钮 + 删首页「开始演示研究」按钮 + `/research` 无 prompt 跳回首页 + 空输入提示不跑 —— **全站再无"点一下就拿写死问题真跑、烧 DeepSeek"的入口**；④ Account 历史列表正确解包 `{reports:[...]}`；⑤ `/api/job` 越权(IDOR)加归属校验。

**E. 收尾**：`mp.db`→`early_test.db` 改名 + 3 处引用更新（已完成，零残留）。

**⚠ 数据来源说明**：回溯读的是 `app.db/user_reports` 里存下的完整 result JSON——历史里那些当时没真正跑完/报错的记录，回放也是不完整的（存的是当时真实状态）。要干净演示数据就跑几个能完整出报告的 case。

**C. 怎么跑（本地自测，不依赖 Resend）**
```
后端: cd collector && python -m uvicorn api.app:app --port 8001
前端: cd "D:\market pilot" && npm run dev   # /api 自动代理到 8001
```
注册后**验证链接打印在 uvicorn 控制台**（无 Resend key 时），复制 `…/verify?token=…` 打开即激活。已建测试账号：`testui@gmail.com` / `pw12345678`（已验证）。

---

## ⚑ Resend 上线落地清单 —— ✅ **本地已全部完成（见 §-3 B）**，仅剩"生产服务器放 key + 重启"

> ✅ 域名已 Verified、key 已就位、真邮件已送达（Gmail/163 实测通过）。下面为历史步骤备查；**生产上线只差**：把 key 放服务器 `collector/resend_key.txt` 并重启 API 服务。
> （原始目标：让验证/重置邮件**真的发出去**，面向**国外用户**，用 **Resend**，零备案。）

**前置（用户做，基本不用找 mentor，除非域名/服务器权限不在手）：**
1. **注册 Resend**（resend.com，免费档 3000 封/月、100/天，够 MVP），拿 **API Key**。
2. **验证发信域名**：在 Resend 添加并验证 `marketpilot.worldon.ai`（或 `worldon.ai`），它会给出 **SPF / DKIM（+DMARC）** 记录 → 去 **Spaceship DNS** 添加（用户之前配过 Spaceship，应有权限）。
3. **发件人地址**：`noreply@marketpilot.worldon.ai`。

**接代码（很简单，已留好插槽）：**
- key 放服务器 `collector/resend_key.txt`（已在 `.gitignore`），或设环境变量 `RESEND_API_KEY`。`mailer.py` 自动读取：有 key 走 Resend HTTP API，无 key 打印链接。
- 发件人可用环境变量 `MAIL_FROM` 覆盖（默认 `noreply@marketpilot.worldon.ai`）。
- 验证：注册一个真实 Gmail，确认收到验证邮件（Resend 发 Gmail 送达率好）。

**部署（FastAPI 服务上线，文件已备好在 `deploy/`）：**
- `deploy/marketpilot-api.service`（systemd，uvicorn :8001，已含 `COOKIE_SECURE=1`/`FRONTEND_BASE`/`CORS_ORIGINS`，`WorkingDirectory=/home/intern/marketpilot/collector`）。
- `deploy/nginx-marketpilot.conf` 已把 `/api/` 反代到 8001。
- 步骤详见 `deploy/DEPLOY.md` 的「邮箱登录 API（FastAPI, 8001）」小节：装依赖 → 放 key → 配 DNS → 装服务 → reload nginx → `curl /api/health`。

**只需问 mentor（田）的：** 域名 `worldon.ai` DNS / 服务器 是否自己有权限改；公司对"以公司域名对外发信"有无合规流程。**技术 key/记录都在 Resend 后台自取，不用找 mentor。**

---

## -1. 最新进展（P0 内核迭代 / GitLab / 上线 / 基建）

**A. P0 内核迭代：query 子维度归纳（已合并 main 6d37a27，已上线生产）**
- **问题根因**：旧「核心关注点/维度」来自**画像标签**(`_dims` 统计抽样 agent 的 `focus_points`，与 query 无关)。query="特斯拉的颜色"时右栏显示 价格/FSD/转弯半径——完全不对题。这对**所有 query 都错**，颜色只是暴露最明显的用例。
- **方案**：新增 `collector/induce.py`，在「逐 agent 作答后、报告生成前」插一步。**LLM 只做语义聚类，代码做确定性计数**——LLM(`deepseek-v4-pro`/非思考/temperature=0/json_object) 归纳本批答案实际谈到的 5-8 个子主题 + 把每条表态归类；代码统计人数/正中负/排序。维度稳定(t=0)、计数 100% 可复现。
- **设计/计划/实现**：`docs/superpowers/specs/2026-06-22-query-conditioned-aspects-design.md` + `plans/2026-06-22-...md`，子代理驱动 TDD，`test_induce.py` 15 断言全绿。
- **验证**：颜色 query → 个人喜好31/经典耐看21/价格选装17/耐脏10/视觉6(对题)；宽问题"真实反响" → 价格补贴24/讨论热度16/驾驶体验12(未退化)。
- **改动文件**：`induce.py`(新) + `gov3_run.py`(L11 import、L172-194 插 induce 并改 report_dims) + `Result.jsx` + `Research.jsx`。
- **两个 bug 修复(code review 抓到)**：①重复计数——LLM 返回 belong:[0,0] 会双计，改 `idx: set()` 计 distinct；②宽问题 uncovered 文案漏入内部答案编号"如i54..."，加 `_clean_uncovered`(`_IDX_RE` 正则剥除) + prompt 禁引编号。

**B. UI 精简（按用户意见，已上线）**
- 删「整体倾向」面板 → 核心关注点改整宽(94f362b)。
- 删维度旁 正/中/负 小拆分(MiniPN 组件、Bar 组件)——理解成本高(8c91c78)。
- `aspects_uncovered` 非空时在核心关注点下显眼蓝框提示。
- TOC 标签「倾向/关注点」→「核心关注点」。

**C. GitLab 接入（替代 scp 直传）**
- 仓库：`http://gitlab.nb-ai.com/wangyb/market-pilot.git`(公司自建 GitLab，用户名 wangyb)。
- **大坑**：`ssh -T git@gitlab.nb-ai.com` 走的是**宿主机 sshd(22端口)不是 GitLab**(反代在别处)，SSH 推不动。**改用 HTTP + Personal Access Token(write_repository)**，Git Credential Manager 缓存凭证，push 成功。
- **绝不进 git**(用户明确"不进git,scp单独传")：`collector/data/`(42MB真实用户图+tesla.db)、`*.db`、含真实昵称/IP 的 `run_report.json`/`sample_pipeline.json`、`deepseek_key.txt`。已全进 `.gitignore`。
- mentor 田要看代码：项目是 private，需在 GitLab **Members 加成员**(不是改 Visibility)。

**D. 生产部署（已替换旧版上线）**
- 服务器 47.251.243.127，`marketpilot.worldon.ai`(HTTPS/certbot Let's Encrypt)。
- **worldon.ai / www.worldon.ai → 301 跳转 marketpilot**：`deploy/worldon-redirect.conf`(nginx 80端口 return 301) + certbot `--nginx -d` expand 证书覆盖三个域名。Spaceship DNS 两域名都解析到同 IP。
- 部署流程总结：`deploy/上线全流程总结.md`。新 bundle `index-BUQ77RRq.js` 已上线，首页 200、/api 正常。
- **安全边界**：owner 看板(/gov*)保持私有(`MP_PUBLIC=1` 时 404，nginx 只反代 /api)。

**E. 全局 CLAUDE.md 更新**(`C:\Users\lenovo\.claude\CLAUDE.md`)
- 加了 Karpathy 编码准则(Think Before Coding/Simplicity First/Surgical Changes/Goal-Driven Execution，英文逐字完整版)。
- 加了「教训捕获」偏好规则(犯错→归纳成可复用原则→旧坑自检→通用原则提议进 CLAUDE.md 需确认 / 项目专属交 claude-mem)。**铁律:存原则不存实例。**
- 用户问"Karpathy 中文版要不要也放"→ 我判定**不必**(同 4 条原则、英文版更全、中文 outcome 是描述非指令、重复违背"存原则不存实例")。

**F. 待办/可选(均未确认)**
- 把本会话项目级教训写 claude-mem(进行中)。
- 删冗余的 karpathy-guidelines skill(内容已进 CLAUDE.md)。
- 下载 karpathy repo 的 EXAMPLES.md/README.zh.md(可选)。

---

## 0. 这个产品是什么（第一性原理，北极星，贯穿一切）

**Market Pilot（市场领航）**：营销研究产品。从**真实爬取的小红书数据**构建**可信用户画像**，再用 LLM 生成**虚拟用户(multi-agent)**，帮用户完成市场调研 query。

> **对相关数据做拓展 → 聚合用户画像标签 → LLM 生成虚拟用户**

**vs 竞品 atypica.AI（用户骂 atypica 的点）：** atypica 凭空捏造画像；我们**每个标签都能点回一条真实评论，没证据标 NA，绝不编**。**"真实"是命根子。** 引擎里把这焊成系统保证（见 §6）。

**诚实定性：** 这是"**小红书特斯拉讨论人群**"，不是"特斯拉买家总体"（有参与偏差 + 混入约 16 个销售/从业者账号）。报告里如实披露。

---

## 1. 现在进行到哪

```
第一性原理：  对数据做拓展     →  聚合画像标签  →  LLM生成虚拟用户
对应动作：    动作0+动作1        动作2(砍)       动作3(全栈完成)
```

| 动作 | 状态 |
|---|---|
| 动作0 去噪 | ✅ 271→269（/gov） |
| 动作1 抽取 | ✅ 293人三元组画像（/gov1） |
| 动作2 分群聚合 | ❌ mentor 砍掉，跳过 |
| **动作3 生成虚拟agent + 运行 + 前端** | ✅ **全栈完成**（详见 §3） |
| 首页 Home 迁移 | ⬜ 待办（见 `KNOWN_ISSUES.md` A 节） |

**MVP 可跑**：用户在 `localhost:5173/research` 提问 → 真实引擎逐 query 调 LLM → 出脱敏结构化报告。两条 demo query：①"小红书上大家对特斯拉的真实反响"=放行；②"抖音上大家对奔驰的反响"=域外固定话术。

---

## 2. 数据漏斗（每个数字怎么来）

```
27篇帖子(底下平台共11227评论) → 只爬图文+tier1+2闸门+评论取高赞Top10 → 271评论入库 + 307用户缓存
动作0去噪: 271 →(正则去占位/空/纯符号)→ 269保留 / 2删(zero_info)
人的归集: 25作者 + 268评论者 = 293人(抽取单位=人)
动作1抽取: 293人 → 293份三元组画像(NA纪律)
动作3底座: 293 →(硬排除88个零信号空画像)→ 205个可用虚拟用户(富96≥4信号 / 薄109 1-3信号)
其中16个user_id标"从业者"(销售/员工，约11个不同昵称，销售有多号)
```
**spike 教训（动作3 必守）**：88个空画像不排除会编（"开了特斯拉回不去油车…"全凭空捏造）；薄/富画像在"引原话证据"约束下不编。

---

## 3. 动作3 全架构（核心，全在 `D:\market pilot\collector\`）

### 3.1 离线层（建一次）：`gov3_personas.py` → `gov_agents` 表
- 纯确定性打包（零 LLM）：读 gov_profiles(ok=1) → 排除88空 → 205入库。
- 每 agent 装：基础层(性别/IP/账号) + 推断层三元组(值/置信度/证据) + 真实原话grounding + 从业者标 + 核心关注点(能力闸索引) + 决策阶段。
- 看板 `/gov_agents`（owner 自查，原始未脱敏）。
- **决定**：砍掉 handoff 原计划的"DeepSeek 生成150字叙事"——叙事=用嘴压缩会引入编，真相只锚在数据。

### 3.2 运行层（每次提问）：`gov3_run.py` orchestrator
一条 query 的真实流水线（`run_with_progress(query, progress=cb)`，每步回调真实进度供前端流式展示）：
```
范围闸(gate.route) → 能力闸(capability) → 抽样 → 逐agent作答(answer) → 聚合报告(aggregate) → 脱敏装配契约
```
- **抽样 sample=200**：覆盖最大化（接近全量 205 agent）。相关 agent>200 时均匀抽 200（`_sample`，不偏富/销售）；不足则全要。注意延迟随 agent 数线性增长。
- **进度流**：emit corpus/denoise/match(含真实明细) → answer(逐个 on_done，recent 实时冒泡) → aggregate → done。
- **金句墙** `_quote_wall`：确定性从脱敏声音抽正/中/负混合代表原话（零编）。
- **process 明细** `_process_detail`：每步真实数据结构（语料样本+赞数+规则 / 去噪规则+删除记录 / 完整三元组画像matched），供前端"查看处理过程"溯源。

### 3.3 五个引擎模块（全 TDD）
| 模块 | 职责 | 模型 | 测试 |
|---|---|---|---|
| `gate.py` | **范围闸 + route 分类** | tier1正则 + tier2一句flash非思考 | `test_gate.py` 21 |
| `capability.py` | **能力闸**(域内数据够不够答) | 确定性 | `test_capability.py` 12 |
| `answer.py` | **逐agent作答**(推态度+引原话证据) | **flash 非思考** | `test_answer.py` 10 |
| `aggregate.py` | **结构化报告 + 倾向 + 诚实note** | **pro 非思考**(实测最优) | `test_aggregate.py` 29 |
| `mask.py` | **脱敏层** | 确定性正则 | `test_mask.py` 26 |
| `gov3_run.py` | orchestrator 装配 | — | `test_run.py` 14 |

**两道闸（关键）**：
1. **范围闸**(域)：在不在"特斯拉×小红书"？`gate.route` 三分类——**chat**(你好/闲聊→友好引导) / **reject**(域外研究问题如奔驰抖音→固定商业话术) / **pass**。tier1正则(竞品平台/品牌/特斯拉族词)，灰色才走 tier2 一句 DeepSeek。
2. **能力闸**(覆盖)：域内但手里数据够不够答这个具体问题？`detect_aspects` 抽维度 → 窄维度(FSD/续航…)窄筛、**品牌/口碑/情感当宽问题(全员)**。覆盖 full/partial/none，诚实空结论落这。

**固定话术(逐字)**：`想要尝试更多，更多定制化内容，可以根据网页的联系方式找到我们！`

### 3.4 作答 prompt 三焊点（命根子，写在 answer.PERSONA_SYS）
1. 只推演**态度/立场**（活的，可表达）；
2. 没说过的**具体事实**（收入/家庭/没提过的经历）**绝不编**；
3. **证据必引自己真实原话**，引不出 → 判「无相关经验」。

### 3.5 结构化报告（aggregate.generate_report，pro非思考）
报告 JSON：`执行摘要 / 关键发现[] / 维度深挖[{维度,解读,正负,代表原话}] / 分群解读[{群体,n,解读}] / 共识与争议{} / 机会与风险{机会[],风险[]} / 建议[] / 局限`，外加 gov3_run 注入的 `金句墙[]`。
- **模型实测定论**：pro思考 60s 且维度少；**pro非思考 20s 且最厚(8维度)、料足不编**——锁 pro非思考。flash非思考更快(8s)但略薄。（`REPORT_MODEL/REPORT_THINK` 可切换 + A/B）。
- **坑**：思考模式下 reasoning 吃 max_tokens，必须给足(8000)否则 JSON 内容为空(finish_reason=length)。
- **报告输出统一过 `mask.mask_report`**（防 LLM 把原始敏感数据抄进报告）。

### 3.6 服务层：`serve.py`（已线程化 ThreadingTCPServer）
- 路由：`/`数据看板 `/gov`动作0 `/gov1`动作1 `/gov_agents`底座 `/gov3`结果预览(owner全量) + 统一**流水线步骤条**(pipeline_nav，串联5页) + CORS。
- **产品 API**：`/api/run?q=` → gate.route；chat/reject 即返；pass 起后台线程跑 run_with_progress、返 job_id。`/api/job?id=` 轮询进度/结果。`JOBS` 内存字典。

### 3.7 前端（板块一 React，`D:\market pilot\src\`）
- **配色**：`src/index.css` `@theme` 就是 Digital Blue(50→950，500=#0066FF) + ink 中性 + Sora/IBM Plex 字体。**产品页只用蓝/ink，无绿**（绿只在 owner Python 看板）。
- **`pages/Research.jsx`**（真·产品工作台 /research，已接真）：
  - `/api/run`→轮询`/api/job`；chat/reject/pass 三态。
  - **左栏动态分层 pipeline**：4 大步聚光逐个跑(active 计时推进 0→2，作答步等后端真完成)、当前步展开内核小步、跑完自动收起；每步「查看处理过程」展开真实数据结构溯源(语料/去噪规则/完整三元组画像/逐agent作答)；**第5张「最终报告·汇总」卡**(CompactReport)。
  - **右栏 `workbench/Result.jsx`**：顶部**锚点TOC(11节)** + 执行摘要 + 关键发现 + 倾向条/关注点 + 8维度深挖 + 分群 + 共识争议 + 机会与风险 + 金句墙 + 代表声音(精选+「展开全部」) + 行动建议 + 局限。
- 其余页(Home/Pricing/Solutions/Tech/Account)仍是旧 mock（data.js 虚构），**待迁移**。

### 3.8 脱敏策略（mask.py，与用户对齐定稿）
**按"暴露了什么"定向掩，不按字数。视觉用 ●/XXX。**
- `mask_nickname`：身份最敏感 → 留首字、其余 ●。
- `mask_text`：手机号/带单位金额(含30多万)/标签金额(月供X)/促销金额(省补减礼遇)/区间上界/**裸价算式(26.3-2+0.8=25.1)**/联系token(微信/私信)/自称名(ASCII+中文词干) → XXX；**公开规格(593公里/5.9秒/0.22)不误杀**。
- `deident_label`：去标识描述符(IP·决策阶段·从业者，如"四川·已购·从业者")。
- `mask_agent`：维度值全展(是总结，安全)、证据/原话掩码、昵称掩、出描述符。
- **一份真实数据两个出口**：内部板块二看原始，用户面经 mask 脱敏。残留极少长尾(已基本清)。

---

## 4. 文件地图（`D:\market pilot\collector\`）

| 文件 | 作用 |
|---|---|
| `xhs_pipeline.py` | 爬虫(已没钱不再爬) |
| `gov0_denoise.py` / `gov_view.py` | 动作0 去噪 + /gov 看板 |
| `gov1_extract.py` / `gov1_view.py` | 动作1 抽取(DeepSeek三元组) + /gov1 看板。**复用其 DeepSeek 客户端/并发写法** |
| `gov3_personas.py` | **动作3 离线**：建 gov_agents 底座 |
| `gov_agents_view.py` | /gov_agents 底座看板(owner) |
| `gate.py` `capability.py` `answer.py` `aggregate.py` `mask.py` | **动作3 引擎五模块** |
| `gov3_run.py` | **动作3 orchestrator**(run_with_progress / run_query) |
| `gov3_view.py` | /gov3 结果预览页(owner 全量，读 gov3_sample.json) |
| `pipeline_nav.py` | 流水线步骤条(串联5页，serve 注入) |
| `serve.py` | HTTP 服务(看板路由 + /api/run /api/job + CORS + 线程化) |
| `test_*.py` | gate/capability/answer/aggregate/mask/run/capability 的 TDD（共112+ 断言全绿） |
| `gov3_spike.py` | Phase① 探索 spike(throwaway，可删) |
| `deepseek_key.txt` | DeepSeek key(代码读取，**勿打印**) |
| `data/tesla/tesla.db` | 主库 / `data/tesla/gov3_sample.json` owner结果缓存 / `gov.log` |

**根目录**：Vite+React 产品页。`src/pages/Research.jsx`(已接真)、`src/workbench/Result.jsx`(报告渲染)。`KNOWN_ISSUES.md` 记着待办。

---

## 5. 数据库表（`data/tesla/tesla.db`，SQLite，血缘纪律=每层只读上层、写新表、原表不动）

| 表 | 层 | 说明 |
|---|---|---|
| `notes` `users` | L0 | 27笔记 / 307缓存用户。**join key 用表列 user_id，非 doc 内 userid** |
| `gov_comments` | L1 | 动作0：271评论拍平+去噪(status kept/dropped,drop_reason) |
| `gov_profiles` | L2 | 动作1：293三元组画像(profile_json,全 flash_think) |
| `gov_agents` | **L3** | **动作3底座**：205可用agent(user_id,role,nickname,gender,ip,account,richness,is_practitioner,occupation,focus_points,decision_stage,stance_signals,grounding,profile_json) |

---

## 6. 关键决策与教训（别重犯）

1. **真相锚在数据不在嘴**：宏观聚合(确定性)是真相 + 能力闸；per-agent 作答是"由真实背景推演态度+引原话证据"(三元组纪律)，不是自由扮演。
2. **88空画像必排除**(spike 证)；薄/富在证据约束下不编。
3. **模型选型(实测定论)**：作答=flash非思考(克制不编)；报告=**pro非思考**(最厚最快不编，pro思考反而慢且少)；闸门tier2=flash非思考。**思考模式 reasoning 吃 max_tokens 要给足(8000)**。
4. **两道闸 + chat 三分类**：域外研究→商业话术；闲聊→友好引导(不套话术)；品牌/情感=宽问题。
5. **脱敏**：定向按敏感类别，不按字数；报告输出也要过 mask_report；owner看板看原始。
6. **延迟**：作答逐 agent 调 LLM，延迟随样本数线性增长。**当前 `sample=200`**（覆盖最大化，见 §3.2），作答阶段约为旧 60 样本的 ~3 倍；要提速可下调 `gov3_run.run_with_progress` 的 `sample` 默认值，或聚合步加进度态。
7. **前端动态分层**：大步聚光是前端计时(因 corpus/denoise/match 是瞬时确定性 op)，作答步同步后端真实进度；内容全真。
8. **SQLite 跨线程** worker 纯函数返回、主线程写库；**Windows 后台服务**用 Bash run_in_background；**改后端必重启 serve.py**(import 时加载)，前端 Vite 自动 HMR。
9. **截图工具**(preview_screenshot)常被页面动画拖超时——用 DOM(preview_eval)逐项验，不靠截图。

---

## 7. 怎么跑

**后端(引擎+看板+API)**：
```
cd "D:\market pilot\collector" && PYTHONIOENCODING=utf-8 python serve.py tesla   # 端口8000
```
- 看板：`/` `/gov` `/gov1` `/gov_agents` `/gov3`（顶部步骤条串联）
- 产品 API：`GET /api/run?q=<query>` → {kind:chat/reject/pass, job_id?}；`GET /api/job?id=<jid>` 轮询
- 重建底座：`python gov3_personas.py`；离线生成owner结果：`python gov3_run.py`(写gov3_sample.json)

**前端(产品页)**：
```
cd "D:\market pilot" && npm run dev   # localhost:5173 ；产品工作台 /research
```
（预览用 .claude/launch.json 的 market-pilot；React 调 http://localhost:8000 已开 CORS）

**测试**：`python test_mask.py` / `test_gate.py` / `test_capability.py` / `test_answer.py` / `test_aggregate.py` / `test_run.py`（全绿）

---

## 8. 待办（`KNOWN_ISSUES.md` 有详单）
- **首页 Home.jsx 迁移**：场景卡/文案/数字仍是虚构(国潮气泡水/30万人设/访谈播客)，纯Enter不提交 → 换成特斯拉真示例 + 诚实文案 + Enter提交。
- 脱敏裸数极长尾(LLM mop-up，用户选A延后)。
- 手机版：用户明确**不做**(MVP只网页)。
- 延迟优化(可选)。

## 9. 安全/行为约束
- 不打印 API key。破坏性操作前确认。
- 避免 AI 套路审美；产品页守 Digital Blue 无绿。
- **不顺从、要独立思考**(用户多次强调"独立性思考是对我最大的负责")；数据驱动、求证再说、实测定论。
- 命根子=真实/不编/可溯源/脱敏。

*（更细历史在 `C:\Users\lenovo\.claude\projects\D--market-pilot\` 的 jsonl。）*
