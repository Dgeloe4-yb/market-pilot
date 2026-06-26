# 邮箱验证码(OTP)改造 — 设计文档

> 日期:2026-06-26
> 范围:把邮箱验证从「链接」全面改为「6 位验证码(OTP)」,覆盖**注册激活**、**未激活登录**、**忘记密码**;旧链接流整体移除。前后端一起改。
> 状态:设计已与用户逐项确认(见下「已定决策」)。

## 1. 背景与目标

现状:注册时后端发一封含 `…/verify?token=<长token>` 的**链接邮件**;点链接激活。登录只查 `is_verified`,未激活则拦截「请先完成邮箱验证」,且**没有任何重发入口**——用户一旦错过/链接过期就卡死(已实际发生)。

目标:改成主流的**验证码(OTP)**体系,体验顺、可自助恢复:
- 注册 = 邮箱 + 密码 + 验证码激活。
- 登录 = 邮箱 + 密码(验证码**只**用于激活和改密,登录本身不要码)。
- 未激活登录能**自动重发码**并就地激活,不再卡死。
- 忘记密码 = 邮箱 + 验证码 + 新密码。
- 旧链接端点 / 页面整体移除,不保留双轨。

## 2. 已定决策(用户逐项确认)

| # | 决策 | 选定 |
|---|---|---|
| 登录模型 | 每次都要码 vs 仅激活 vs 无密码 | **仅激活/改密用码,登录=邮箱+密码** |
| 错误提示 | 友好 vs 防枚举 | **友好明确**:未注册→「该邮箱未注册」、密码错→「密码错误」(接受账号存在性泄露,换 MVP 体验) |
| 未激活登录 | 自动发码跳转 vs 手动按钮 | **自动发码 + 同页内联展开验证码框 → 激活并登录** |
| 表单形态 | 单页内联 vs 分屏 | **单页内联**,登录/注册/改密一致,共用验证码组件 |
| 改密 | 是否一起换码 | **一起换**(体系一致) |
| 旧链接 | 是否保留双轨 | **整体移除,全切验证码** |

## 3. 交互流程(单页内联)

### 3.1 登录页(邮箱 + 密码 + [登录])
- ✅ 已激活、密码对 → 进工作台。
- ❌ 邮箱**未注册** → 行内「该邮箱未注册」+「去注册」链接。
- ❌ 已注册、**密码错** → 行内「密码错误」。
- ⚠️ 已注册、密码对、**未激活** → 后端自动发激活码 → 登录页**同页展开验证码框** +「账号未激活,验证码已发至邮箱」+ [激活并登录] → 输对码即激活 + 直接登录。

### 3.2 注册页(邮箱 + 密码 + [发送验证码])
- 点[发送验证码] → 后端发激活码 → **同页展开验证码框** + [完成注册](倒计时内可重发)。
- 输对码 → 激活 + 直接登录进工作台。
- 邮箱**已注册(且已激活)** → 行内「该邮箱已注册,去登录」。

### 3.3 忘记密码页(邮箱 + [发送验证码] → 验证码 + 新密码 + [重置密码])
- 单页内联:填邮箱 → 发码 → 同页填验证码 + 新密码 → 重置。
- 重置成功 → 旧会话全部失效 → 跳登录页用新密码登录(不自动登录,改密属敏感操作)。
- 邮箱未注册 → 行内「该邮箱未注册」(沿用友好策略)。

### 3.4 共用组件 `CodeInput`
6 位数字输入 + 倒计时重发按钮(60s)。登录/注册/改密三处复用同一组件与同一套前端逻辑。

## 4. 后端设计(`collector/api/auth.py` 等)

**核心原则:验证码不是全局唯一长 token,按「邮箱 + 码 + 用途」配对校验。** 一个用户同一用途同时只保留一个有效码——发新码即作废该用户该用途的旧码。

### 4.1 端点
| 方法 路径 | 入参 | 行为 |
|---|---|---|
| `POST /api/auth/register` | `{email,password}` | 邮箱已存在且**已激活**→409「该邮箱已注册」;否则创建/复用未激活用户 → 发 `verify` 码 → 返回 `{ok:true, needCode:true}` |
| `POST /api/auth/send-code` | `{email,purpose}` | `purpose∈{verify,reset}`。重发码,带冷却 + 限流。`verify` 要求用户存在且未激活;`reset` 要求用户存在。不存在→「该邮箱未注册」 |
| `POST /api/auth/verify-code` | `{email,code}` | 校验 `verify` 码 → `set_verified` → **下发会话 Cookie 登录** → 返回 `{ok:true,email}` |
| `POST /api/auth/login` | `{email,password}` | 未注册→401「该邮箱未注册」;密码错→401「密码错误」;未激活→自动发 `verify` 码 + 返回 `{ok:true, needCode:true}`(不下发 Cookie);正常→下发 Cookie `{ok:true,email}` |
| `POST /api/auth/reset` | `{email,code,new_password}` | 校验 `reset` 码 → `update_password` → `delete_user_sessions` → 返回 `{ok:true}`(不自动登录) |
| `POST /api/auth/logout` `/me` `/change-password` | 不变 | 沿用现有 |

**移除**:`GET /api/auth/verify?token=`(旧链接激活)、`POST /api/auth/forgot`(被 `send-code purpose=reset` 取代)。

### 4.2 验证码生命周期
- 生成:`secrets.randbelow` 生成 6 位数字(`f"{n:06d}"`,允许前导 0)。
- 发码时:先删除该 `(user_id, purpose)` 下所有未使用码,再插入新码,`expires_at = now+10min`,`attempts=0`。
- 校验:按 `(user_id, code, purpose)` 查未用、未过期的码;命中→`used_at` 置时间;不命中→对应码 `attempts+1`,达 5 次则作废(删除/标记),提示「验证码错误次数过多,请重新获取」。

## 5. 数据 / 存储(`collector/api/db.py`)

复用 `email_tokens` 表,`token` 列存 6 位码;**新增 `attempts INTEGER NOT NULL DEFAULT 0` 列**。
- `init_db` 的 `CREATE TABLE IF NOT EXISTS` 不会给老库加列 → 加一段幂等迁移:启动时检测列不存在则 `ALTER TABLE email_tokens ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0`。
- 新增/调整数据层函数:`create_code(user_id,code,purpose,expires_at)`(内部先清旧)、`get_active_code(user_id,code,purpose)`、`incr_code_attempts`/`invalidate_codes(user_id,purpose)`。
- `purpose` 取值从旧的 `verify`/`reset`(链接 token)语义平移到「码」,字段名不变。

## 6. 安全默认

| 项 | 值 |
|---|---|
| 码 | 6 位数字,`secrets` 随机 |
| 有效期 | 10 分钟 |
| 重发冷却 | 60 秒(前端倒计时 + 后端强制:同 `(email,purpose)` 60s 内拒发) |
| 单码最大尝试 | 5 次错 → 作废,需重新获取 |
| 限流(复用 `ratelimit.py`) | `send-code`:每 IP / 每邮箱 1 小时 5 次;`verify-code`:每 IP / 每邮箱 5 分钟 10 次 |
| 单活码 | 同 `(user,purpose)` 仅保留最新一个有效码 |

**枚举权衡(已知并接受)**:友好提示会泄露「邮箱是否注册过」。这是用户为 MVP 体验主动选择的取舍,已记录;未来要收紧可改回统一话术 + forgot 防枚举。

## 7. 前端改动(`src/`)

- `auth/api.js`:新增 `sendCode(email,purpose)`、`verifyCode(email,code)`;改 `register`(返回 `needCode`)、`login`(处理 `needCode`)、`reset(email,code,newPassword)`;**移除 `verify(token)`**。错误文案沿用上一轮已修的 `_errMsg`(string detail 直显)。
- 新增共用组件 `components/CodeInput.jsx`(6 位 + 60s 倒计时重发)。
- `pages/Login.jsx`:加「未激活→内联展开验证码框→激活并登录」分支;未注册/密码错按友好文案显示。
- `pages/Register.jsx`:改为「邮箱+密码→发送验证码→内联填码→完成注册→自动登录」。
- `pages/Forgot.jsx`:改为「邮箱→发码→内联填码+新密码→重置」;**移除 `pages/Reset.jsx` 与 `pages/Verify.jsx`**(及 `App.jsx` 里 `/verify`、`/reset` 路由)。
- `mailer.py`:`send_verify`/`send_reset` 文案从「点击链接」改为「你的验证码是 XXXXXX,10 分钟内有效」。

## 8. 测试要点(`collector/test_auth.py` 扩展)

- 注册→发 verify 码→verify-code→已激活 + 已登录(有 Cookie)。
- 登录未激活→`needCode:true` + 自动发了新码。
- 验证码:错 5 次作废、过期失效、60s 内重发被拒、发新码作废旧码。
- 登录:未注册返回「该邮箱未注册」、密码错返回「密码错误」、已激活正常登录。
- 改密:发 reset 码→reset→旧会话失效→用新密码可登录、旧密码不可。
- 限流:`send-code`/`verify-code` 超限返回 429。

## 9. 假设与未决

- **改密不自动登录**(重置后回登录页),如需自动登录可调。
- **forgot 也用友好提示**(沿用全局友好策略);若要对 forgot 单独防枚举,后续再收紧。
- 老库 `app.db` 里**已有的旧 token 行**(长 token)留着无害,新流程按 6 位码走;如需可清理。
- 邮件送达仍依赖 Resend(已验证可用);163 等国内邮箱送达性以实测为准(本期不处理国内送达优化)。
