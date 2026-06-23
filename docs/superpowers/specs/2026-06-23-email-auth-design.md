# Market Pilot · 邮箱登录功能设计 (spec)

> 日期：2026-06-23 · 状态：待用户复核
> 目标：给产品加**真实的用户登录**（访问控制 + 保存"我的"历史报告），首期只做**邮箱+密码**，国外用户，自助注册。

---

## 1. 目标与范围

**要做：**
- 任何人**自助注册**（邮箱+密码）。
- **邮箱验证**：注册后发验证邮件，点链接激活后才能用。
- **登录 / 登出**，登录态保持。
- **找回密码**（邮件重置）。
- **访问控制**：未登录/未验证邮箱 → 不能用 `/research` 等产品接口。
- **保存"我的历史报告"**：用户跑过的研究报告按账号落库，登录后可见。

**首期不做（预留，不实现）：**
- 微信登录、手机号验证码登录 —— 设计成可插拔 provider，资质到位后再补，本期不写。
- 付费/套餐、团队/多租户隔离、第三方 SSO（现 mock 里的"企业 SSO"按钮本期移除）。
- 国内邮箱送达率优化（已决定做国外，发信用 Resend）。

**成功判据：**
1. 用户能用自己的 Gmail 完成"注册 → 收验证邮件 → 激活 → 登录 → 跑研究 → 登出 → 再登录看到历史报告"全流程。
2. 未登录直接调 `/api/run` 返回 401；未验证邮箱的账号登录后调产品接口被拒。
3. 密码以 bcrypt 哈希存储，库里看不到明文。
4. 后端 auth 模块有单测（注册/登录/验证/重置/鉴权各覆盖）。

---

## 2. 架构（路线 C：FastAPI 只接管"产品+登录"，老看板不动）

```
                     ┌─────────────── nginx ───────────────┐
   浏览器  ──────────┤  /api/*   → FastAPI 新服务 (auth+产品) │
   (React)           │  /gov*, / → 老 serve.py 看板 (原样)    │
                     └──────────────────────────────────────┘
```

- **新建 FastAPI 应用**：`collector/api/`，承载 auth 接口 + 把产品接口 `/api/run`、`/api/job` 从 `serve.py` **迁移**过来。
- **老 `serve.py` 原样保留**：`/gov` `/gov1` `/gov_agents` `/gov3` 等 owner 看板继续由它服务，**一行不动**（它们是内部自查工具，无需鉴权，重写纯属增加风险）。
- **nginx 按路径分流**：`/api/*` 反代到 FastAPI 端口；看板路径反代到 serve.py 端口。生产已有 nginx，按 `deploy/nginx-marketpilot.conf` 增补 location。
- **进程**：FastAPI 用 uvicorn 跑，新增一个 systemd unit（仿 `deploy/marketpilot.service`）。

> 决策理由：登录/鉴权是框架最值钱处（自动校验、现成安全方案、async 契合 LLM I/O）；但 owner 看板与登录无关，全量迁移违背"外科手术式改动"。故只迁产品+登录这一面。

---

## 3. 数据库（新建独立 `app.db`，不碰 tesla.db）

**新建 `collector/data/app.db`**（独立文件），放下面三张表。**`tesla.db` 一行不动。**

> 为什么单独建库（不放进 tesla.db）：
> 1. **账号是全局的**，tesla.db 是"按研究项目分"的（serve.py 带项目参数，未来可能有别的品牌库）；账号横跨所有项目，不该塞进某一个项目库。
> 2. tesla.db 的表会被 `gov3_personas.py` 等管线**重建/重写**，账号这种绝不能丢的数据不能放在会被重刷的库里。
> 3. 研究数据（真实昵称/IP）与账号 PII（邮箱/密码哈希）生命周期、安全策略不同，分库最干净。
> 4. tesla.db 已有名为 `users` 的表（=被研究的小红书用户），登录账号表必须避开此名 → 用 `app_users`。

**表结构：**

`app_users`
| 列 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| email | TEXT UNIQUE | **存小写归一**后的邮箱（去重、防大小写重复注册） |
| password_hash | TEXT | bcrypt 哈希 |
| is_verified | INTEGER | 0/1，邮箱是否已验证 |
| created_at | TEXT | ISO 时间 |

`email_tokens`（验证邮箱 / 重置密码共用，按 purpose 区分）
| 列 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| user_id | INTEGER FK | |
| token | TEXT UNIQUE | 随机一次性 token（放进邮件链接） |
| purpose | TEXT | `verify` / `reset` |
| expires_at | TEXT | 过期时间（verify 24h、reset 1h） |
| used_at | TEXT NULL | 用过即作废 |

`sessions`（服务端登录态，见 §4 决策）
| 列 | 类型 | 说明 |
|---|---|---|
| token | TEXT PK | 随机不透明 session token（放 HttpOnly Cookie） |
| user_id | INTEGER FK | |
| created_at | TEXT | |
| expires_at | TEXT | 滚动过期（如 30 天） |

`user_reports`（"我的历史报告"）
| 列 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK | |
| user_id | INTEGER FK | |
| query | TEXT | 用户提问 |
| report_json | TEXT | **已脱敏**的最终报告（现在临时存内存/文件的产物，改为按账号落库） |
| created_at | TEXT | |

> `user_reports` 放 app.db（随账号走），而不是 tesla.db：报告是"某用户的产出"，应随账号持久化、不被管线重刷影响。报告内容引用研究但本身是账号范畴的 JSON 快照。

---

## 4. 登录机制（决策：服务端 session token，不用 JWT）

- **注册**：校验邮箱格式+密码强度 → 邮箱小写归一查重 → bcrypt 哈希 → 写 `app_users(is_verified=0)` → 生成 `verify` token → 用 Resend 发验证邮件（链接含 token）。
- **验证邮箱**：用户点链接 → 校验 token 未过期未用过 → 置 `is_verified=1`、token 标记 used。
- **登录**：查邮箱 → bcrypt 校验密码 → 必须 `is_verified=1` → 生成 `sessions` 行 → 下发 **HttpOnly + Secure + SameSite Cookie**（防 XSS 偷 token）。
- **鉴权依赖**：FastAPI dependency 读 Cookie → 查 `sessions` 未过期 → 注入当前 user。`/api/run` 等产品接口挂此依赖；缺/失效 → 401。
- **登出**：删对应 `sessions` 行。
- **找回密码**：提交邮箱 → 生成 `reset` token 发邮件 →（无论邮箱是否存在都返回同样提示，**防邮箱枚举**）→ 用户点链接填新密码 → 校验 token → 更新 `password_hash`、作废该用户所有 `sessions`（强制重新登录）。

> 决策理由（JWT vs 服务端 session）：单服务器 MVP 用不上 JWT 的无状态优势，反而失去"改密/封号即时踢下线"的能力。服务端不透明 token 存表更简单、可吊销、可排查。

---

## 5. 后端接口（FastAPI，全部 `/api/auth/*` + 改造的产品接口）

| 方法 | 路径 | 作用 |
|---|---|---|
| POST | `/api/auth/register` | 注册，发验证邮件 |
| GET  | `/api/auth/verify?token=` | 邮箱验证（点链接落地） |
| POST | `/api/auth/login` | 登录，下发 Cookie |
| POST | `/api/auth/logout` | 登出 |
| GET  | `/api/auth/me` | 返回当前登录用户（前端判登录态） |
| POST | `/api/auth/forgot` | 发重置邮件 |
| POST | `/api/auth/reset` | 用 token 设新密码 |
| GET  | `/api/run` `/api/job` | （迁移）**加鉴权**；run 成功后报告写 `user_reports` |
| GET  | `/api/reports` | 列出当前用户历史报告 |
| GET  | `/api/reports/{id}` | 取某份历史报告详情 |

**校验/安全：**
- Pydantic 校验邮箱格式、密码长度（≥8）。
- **限流**：登录失败、注册、发信类接口按 IP/邮箱限流（防爆破、防发信滥用）—— MVP 用简单内存计数即可。
- 错误信息不泄露"邮箱是否存在"。

---

## 6. 发信（Resend）

- 用 **Resend**（国际、零备案、有免费额度），后端通过 HTTP API 发信。
- 发信域名 `marketpilot.worldon.ai`，需在 Spaceship DNS 配 **SPF / DKIM（+DMARC）**（Resend 会给具体记录），否则邮件进垃圾箱。
- **API Key 不进 git**：存 `collector/resend_key.txt` 或环境变量，加进 `.gitignore`（仿 `deepseek_key.txt` 的处理）。
- 发信做成**一个 provider 适配器**（`mailer.py`）：以后换腾讯云/阿里云邮件推送，只改这一个文件，auth 逻辑不动。
- 邮件模板：验证邮件、重置邮件两封，纯文本+简单 HTML，文案诚实克制。

---

## 7. 前端（React）

- **改造已存在的 `src/pages/Login.jsx`**：保留 UI 框架（Digital Blue 左右分栏），表单接 `/api/auth/login`。
  - 注：演示文案（"30 万真实人设/85%"）、假"企业 SSO"按钮等 UI 字样，**本期不动**——用户后续会统一改前端文案。本期只接登录逻辑，不碰这些视觉文字。
- **新增页面**：
  - 注册页（`Register`）。
  - 找回密码页（`Forgot`）+ 重置密码页（`Reset`，读 URL token）。
  - 邮箱验证落地页（`Verify`，读 URL token，显示成功/失败）。
- **登录态**：前端用 `/api/auth/me` 判断；提供 `AuthContext`。
- **路由守卫**：未登录访问 `/research` → 跳 `/login`；登录后导航栏显示账号/登出。
- **历史报告入口**：登录后在工作台或账号页（`Account.jsx`）列出"我的历史报告"，点开复用 `Result.jsx` 渲染。
- 请求带 Cookie（`credentials: 'include'`），CORS 配置允许携带凭证。

---

## 8. 测试（TDD，沿用项目风格）

后端新增 `test_auth.py`（或拆分），断言覆盖：
- 注册：正常 / 重复邮箱 / 弱密码 / 邮箱格式非法。
- 验证：有效 token / 过期 token / 已用 token。
- 登录：正确 / 密码错 / 未验证邮箱 / 不存在邮箱。
- 鉴权：带有效 Cookie 过 / 无 Cookie 401 / 过期 session 401。
- 重置：发信不泄露邮箱存在性 / token 有效设密成功 / 旧 session 全失效。
- 报告：跑完写入 `user_reports` 且只属于该用户 / 列表只返回本人报告。

bcrypt、Resend 发信在测试中打桩（不真发信、不真算慢哈希可调低 cost）。

---

## 9. 部署改动

- 新增 uvicorn + FastAPI 的 systemd unit（仿 `deploy/marketpilot.service`）。
- `deploy/nginx-marketpilot.conf` 增 `/api/*` location 反代到 FastAPI 端口。
- Spaceship DNS 加 SPF/DKIM/DMARC。
- `requirements`：新增 `fastapi`、`uvicorn`、`bcrypt`、`pydantic[email]`、`httpx`（调 Resend）等；记录到 `collector/requirements.txt`（若无则新建）。

---

## 10. 安全与行为约束（守命根子）

- 不打印任何 key（DeepSeek / Resend）。
- 密码只存 bcrypt 哈希；session/邮件 token 随机且会过期、用后作废。
- Cookie：HttpOnly + Secure + SameSite。
- 防邮箱枚举、登录爆破限流。
- owner 看板（/gov*）保持私有，与本登录体系隔离（生产 `MP_PUBLIC` 边界不变）。
- 前端守 Digital Blue 无绿；登录相关文案诚实、不夸大。

---

## 11. 遗留待办（不阻塞本期）

- `collector/mp.db`（早期遗留小库）改名为 `early_test.db` + 更新 3 处引用（`fetch_images.py`/`view.py`/`xhs_pipeline.py`）—— 当前被 Trae IDE 占用未改成，IDE 释放后补做。
- 微信 / 手机号登录 provider 适配（资质到位后）。
- 国内邮箱送达率（若日后拓展国内用户）。
