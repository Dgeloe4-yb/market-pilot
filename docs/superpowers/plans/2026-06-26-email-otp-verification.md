# 邮箱验证码(OTP)改造 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把邮箱验证从「链接」全面改为「6 位验证码(OTP)」,覆盖注册激活、未激活登录、忘记密码;旧链接流整体移除。

**Architecture:** 后端 FastAPI(`collector/api/`):验证码存 `email_tokens` 表(新增 `attempts` 列),按「邮箱+码+用途」配对校验,一个 (用户,用途) 只留一个有效码;限流/冷却复用 `ratelimit.py`。前端 React:新增共用 `CodeInput` 组件,登录/注册/忘记密码三页单页内联填码。

**Tech Stack:** Python / FastAPI / sqlite3 / bcrypt(后端);React + Vite + Tailwind(前端);测试为 `collector/test_auth.py`(单脚本断言,`python test_auth.py`)。

**分支:** 已在 `feat/email-otp-verification`。设计依据:`docs/superpowers/specs/2026-06-26-email-otp-verification-design.md`。

---

## 文件结构(创建/修改一览)

**后端(`collector/`)**
- 修改 `api/db.py` — `email_tokens` 加 `attempts` 列 + 幂等迁移;新增验证码数据函数。
- 修改 `api/security.py` — 新增 `gen_code()`。
- 修改 `api/mailer.py` — `send_verify`/`send_reset` 改为发 6 位码文本。
- 修改 `api/models.py` — 新增 `SendCodeIn`/`VerifyCodeIn`,改 `ResetIn`,删 `ForgotIn`。
- 重写 `api/auth.py` — 验证码端点(register/send-code/verify-code/login/reset),删 `verify`(token) 与 `forgot`。
- 重写 `test_auth.py` 的 OTP 流程段(保留 product/ratelimit/change-password 段)。

**前端(`src/`)**
- 修改 `auth/api.js` — 加 `sendCode`/`verifyCode`,改 `register`/`login`/`reset`,删 `verify`。
- 修改 `auth/AuthContext.jsx` — `login` 处理 `needCode`。
- 创建 `components/CodeInput.jsx` — 6 位码输入 + 60s 倒计时重发。
- 重写 `pages/Login.jsx` — 未激活内联填码 + 友好错误。
- 重写 `pages/Register.jsx` — 内联填码。
- 重写 `pages/Forgot.jsx` — 内联填码 + 新密码。
- 修改 `App.jsx` — 删 `/verify`、`/reset` 路由与 import。
- 删除 `pages/Verify.jsx`、`pages/Reset.jsx`。

---

## Task B1: DB 层 —— attempts 列 + 验证码函数

**Files:**
- Modify: `collector/api/db.py`
- Test: `collector/test_auth.py`(db 段,约 25-31 行后追加)

- [ ] **Step 1: 写失败测试**(在 `test_auth.py` 第 31 行 `check("置验证后...")` 之后插入)

```python
# ---- 验证码数据层(OTP) ----
db.create_code(uid, "123456", "verify", sec.future_iso(1))
_c = db.get_active_code(uid, "verify")
check("取到有效码", _c["token"], "123456")
check("新码 attempts=0", _c["attempts"], 0)
db.incr_code_attempt(_c["id"])
check("attempts 自增", db.get_active_code(uid, "verify")["attempts"], 1)
db.create_code(uid, "654321", "verify", sec.future_iso(1))
check("发新码作废旧码(只剩最新)", db.get_active_code(uid, "verify")["token"], "654321")
db.use_code(db.get_active_code(uid, "verify")["id"], sec.now_iso())
check("用过后无有效码", db.get_active_code(uid, "verify"), None)
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd collector && python test_auth.py`
Expected: FAIL / AttributeError: module 'api.db' has no attribute 'create_code'

- [ ] **Step 3: 实现 db 改动**

在 `_SCHEMA` 的 `email_tokens` 建表里,把 `used_at TEXT` 行后补一列(改成):
```python
CREATE TABLE IF NOT EXISTS email_tokens (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  token TEXT NOT NULL,
  purpose TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  used_at TEXT,
  attempts INTEGER NOT NULL DEFAULT 0
);
```
(注意:旧版 `token` 有 `UNIQUE`,6 位码会重复,去掉 `UNIQUE`。)

把 `init_db` 改为带迁移:
```python
def init_db():
    con = connect()
    con.executescript(_SCHEMA)
    cols = [r[1] for r in con.execute("PRAGMA table_info(email_tokens)")]
    if "attempts" not in cols:
        con.execute("ALTER TABLE email_tokens ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0")
    con.commit()
    con.close()
```

在 `# ---- email_tokens ----` 区块新增(可保留旧 `create_token`/`get_token`/`mark_token_used`,不再被调用,Task B5 后可删):
```python
def create_code(user_id, code, purpose, expires_at):
    con = connect()
    con.execute("DELETE FROM email_tokens WHERE user_id=? AND purpose=? AND used_at IS NULL",
                (user_id, purpose))
    con.execute("INSERT INTO email_tokens(user_id,token,purpose,expires_at,attempts) VALUES(?,?,?,?,0)",
                (user_id, code, purpose, expires_at))
    con.commit(); con.close()

def get_active_code(user_id, purpose):
    con = connect()
    row = con.execute(
        "SELECT * FROM email_tokens WHERE user_id=? AND purpose=? AND used_at IS NULL "
        "ORDER BY id DESC LIMIT 1", (user_id, purpose)).fetchone()
    con.close()
    return row

def incr_code_attempt(token_id):
    con = connect()
    con.execute("UPDATE email_tokens SET attempts=attempts+1 WHERE id=?", (token_id,))
    con.commit(); con.close()

def use_code(token_id, used_at):
    con = connect()
    con.execute("UPDATE email_tokens SET used_at=? WHERE id=?", (used_at, token_id))
    con.commit(); con.close()
```

- [ ] **Step 4: 跑测试确认通过**(db 段)

Run: `cd collector && python test_auth.py`
Expected: 新增的 6 条 db 断言 PASS(后面端点段会因 Task B5 未做而 FAIL,正常)

- [ ] **Step 5: 提交**

```bash
git add collector/api/db.py collector/test_auth.py
git commit -m "feat(auth): email_tokens 加 attempts 列 + 验证码数据函数"
```

---

## Task B2: security.gen_code

**Files:**
- Modify: `collector/api/security.py`
- Test: `collector/test_auth.py`(security 段,约 43 行后)

- [ ] **Step 1: 写失败测试**(在 `check("两次 token 不同"...)` 之后插入)

```python
_codes_seen = {sec.gen_code() for _ in range(50)}
check("验证码是 6 位数字", all(len(c) == 6 and c.isdigit() for c in _codes_seen), True)
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd collector && python test_auth.py`
Expected: FAIL / AttributeError: 'api.security' has no attribute 'gen_code'

- [ ] **Step 3: 实现**(在 `security.py` 的 `new_token` 后加)

```python
def gen_code() -> str:
    """6 位数字验证码(允许前导 0)。"""
    return f"{secrets.randbelow(1000000):06d}"
```

- [ ] **Step 4: 跑测试确认通过**

Run: `cd collector && python test_auth.py`
Expected: 该断言 PASS

- [ ] **Step 5: 提交**

```bash
git add collector/api/security.py collector/test_auth.py
git commit -m "feat(auth): security.gen_code 生成 6 位验证码"
```

---

## Task B3: mailer 改为发验证码文本

**Files:**
- Modify: `collector/api/mailer.py`

- [ ] **Step 1: 实现**(替换 `send_verify` / `send_reset` 两个函数)

```python
def send_verify(to, code):
    _sender(to, "你的 Market Pilot 验证码",
            f'<p>你的验证码是 <b style="font-size:20px;letter-spacing:3px">{code}</b></p>'
            f'<p>10 分钟内有效。若非本人操作请忽略。</p>')

def send_reset(to, code):
    _sender(to, "你的 Market Pilot 重置验证码",
            f'<p>你的重置验证码是 <b style="font-size:20px;letter-spacing:3px">{code}</b></p>'
            f'<p>10 分钟内有效。若非本人操作请忽略。</p>')
```

- [ ] **Step 2: 验证(语法)**

Run: `cd collector && python -c "from api import mailer; mailer.set_sender(lambda t,s,h: print(s, '123456' in h)); mailer.send_verify('a@b.com','123456')"`
Expected: 打印 `你的 Market Pilot 验证码 True`

- [ ] **Step 3: 提交**

```bash
git add collector/api/mailer.py
git commit -m "feat(auth): mailer 改发 6 位验证码(替代链接)"
```

---

## Task B4: models 请求体

**Files:**
- Modify: `collector/api/models.py`

- [ ] **Step 1: 实现**(整文件替换为)

```python
# -*- coding: utf-8 -*-
"""auth 接口的请求体模型（含校验）。"""
from pydantic import BaseModel, EmailStr, constr

class RegisterIn(BaseModel):
    email: EmailStr
    password: constr(min_length=8)

class LoginIn(BaseModel):
    email: EmailStr
    password: str

class SendCodeIn(BaseModel):
    email: EmailStr
    purpose: str  # "verify" | "reset"

class VerifyCodeIn(BaseModel):
    email: EmailStr
    code: constr(min_length=6, max_length=6)

class ResetIn(BaseModel):
    email: EmailStr
    code: constr(min_length=6, max_length=6)
    password: constr(min_length=8)

class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: constr(min_length=8)
```

- [ ] **Step 2: 验证(语法)**

Run: `cd collector && python -c "from api import models; print(models.VerifyCodeIn, models.SendCodeIn, models.ResetIn)"`
Expected: 打印三个类,无报错

- [ ] **Step 3: 提交**

```bash
git add collector/api/models.py
git commit -m "feat(auth): 验证码请求体模型(SendCodeIn/VerifyCodeIn/ResetIn)"
```

---

## Task B5: 重写 auth.py + 重写 test_auth.py 的 OTP 流程段

**Files:**
- Modify (整文件替换): `collector/api/auth.py`
- Modify: `collector/test_auth.py`(替换约 45-124 行:mailer 段 + 捕获 + 注册/验证/登录/forgot/reset 段)

- [ ] **Step 1: 替换 `collector/api/auth.py` 全文为**

```python
# -*- coding: utf-8 -*-
"""auth 路由 —— 邮箱验证码(OTP)体系。
登录=邮箱+密码;验证码只用于注册激活与改密;旧链接流已移除。"""
import os
from fastapi import APIRouter, Response, HTTPException, Depends, Request
from api import db, security as sec, mailer, models, ratelimit
from api.deps import current_user, COOKIE_NAME

router = APIRouter(prefix="/api/auth")

LOGIN_MAX, LOGIN_WINDOW = 10, 5 * 60          # 登录:每 IP/每邮箱 5 分钟 10 次
SENDCODE_MAX, SENDCODE_WINDOW = 5, 60 * 60    # 发码:每 IP/每邮箱 1 小时 5 次
VERIFYCODE_MAX, VERIFYCODE_WINDOW = 10, 5 * 60  # 验码:每 IP/每邮箱 5 分钟 10 次
CODE_COOLDOWN = 60        # 同邮箱+用途 60 秒重发冷却
CODE_TTL_MIN = 10         # 验证码有效期(分钟)
CODE_MAX_ATTEMPTS = 5     # 单码最多错 5 次
RATE_LIMIT_MSG = "尝试过于频繁，请稍后再试"

SESSION_DAYS = 30
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"

def _set_session_cookie(resp: Response, user_id: int):
    token = sec.new_token()
    db.create_session(token, user_id, sec.now_iso(), sec.future_iso(SESSION_DAYS * 24))
    resp.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax",
                    secure=COOKIE_SECURE, max_age=SESSION_DAYS * 24 * 3600)

def _send_code(email: str, user_id: int, purpose: str, ip: str):
    """限流 + 冷却 → 生成码 → 作废旧码存新码 → 发邮件。"""
    if not (ratelimit.check(f"send:ip:{ip}", SENDCODE_MAX, SENDCODE_WINDOW)
            and ratelimit.check(f"send:email:{email}", SENDCODE_MAX, SENDCODE_WINDOW)):
        raise HTTPException(status_code=429, detail=RATE_LIMIT_MSG)
    if not ratelimit.check(f"cd:{email}:{purpose}", 1, CODE_COOLDOWN):
        raise HTTPException(status_code=429, detail="验证码刚发送过，请稍后再试")
    code = sec.gen_code()
    db.create_code(user_id, code, purpose, sec.future_iso(CODE_TTL_MIN / 60.0))
    (mailer.send_verify if purpose == "verify" else mailer.send_reset)(email, code)

def _check_code(user_id: int, code: str, purpose: str):
    """返回 (ok, errmsg)。"""
    row = db.get_active_code(user_id, purpose)
    if not row or sec.is_expired(row["expires_at"]):
        return False, "验证码无效或已过期"
    if row["attempts"] >= CODE_MAX_ATTEMPTS:
        db.use_code(row["id"], sec.now_iso())
        return False, "验证码错误次数过多，请重新获取"
    if row["token"] != code:
        db.incr_code_attempt(row["id"])
        return False, "验证码错误"
    db.use_code(row["id"], sec.now_iso())
    return True, ""

@router.post("/register")
def register(body: models.RegisterIn, request: Request):
    ip = ratelimit.client_ip(request)
    email = sec.normalize_email(body.email)
    u = db.get_user_by_email(email)
    if u and u["is_verified"]:
        raise HTTPException(status_code=409, detail="该邮箱已注册")
    if u:
        uid = u["id"]
        db.update_password(uid, sec.hash_password(body.password))  # 未激活账号允许重注册覆盖密码
    else:
        uid = db.create_user(email, sec.hash_password(body.password), sec.now_iso())
    _send_code(email, uid, "verify", ip)
    return {"ok": True, "needCode": True, "message": "验证码已发送，请查收"}

@router.post("/send-code")
def send_code(body: models.SendCodeIn, request: Request):
    ip = ratelimit.client_ip(request)
    email = sec.normalize_email(body.email)
    if body.purpose not in ("verify", "reset"):
        raise HTTPException(status_code=400, detail="无效用途")
    u = db.get_user_by_email(email)
    if not u:
        raise HTTPException(status_code=404, detail="该邮箱未注册")
    if body.purpose == "verify" and u["is_verified"]:
        raise HTTPException(status_code=409, detail="该邮箱已激活，请直接登录")
    _send_code(email, u["id"], body.purpose, ip)
    return {"ok": True, "message": "验证码已发送"}

@router.post("/verify-code")
def verify_code(body: models.VerifyCodeIn, resp: Response, request: Request):
    ip = ratelimit.client_ip(request)
    email = sec.normalize_email(body.email)
    if not (ratelimit.check(f"vc:ip:{ip}", VERIFYCODE_MAX, VERIFYCODE_WINDOW)
            and ratelimit.check(f"vc:email:{email}", VERIFYCODE_MAX, VERIFYCODE_WINDOW)):
        raise HTTPException(status_code=429, detail=RATE_LIMIT_MSG)
    u = db.get_user_by_email(email)
    if not u:
        raise HTTPException(status_code=404, detail="该邮箱未注册")
    ok, err = _check_code(u["id"], body.code, "verify")
    if not ok:
        raise HTTPException(status_code=400, detail=err)
    db.set_verified(u["id"])
    _set_session_cookie(resp, u["id"])   # 激活即登录
    return {"ok": True, "email": email}

@router.post("/login")
def login(body: models.LoginIn, resp: Response, request: Request):
    email = sec.normalize_email(body.email)
    ip = ratelimit.client_ip(request)
    if not (ratelimit.check(f"login:ip:{ip}", LOGIN_MAX, LOGIN_WINDOW)
            and ratelimit.check(f"login:email:{email}", LOGIN_MAX, LOGIN_WINDOW)):
        raise HTTPException(status_code=429, detail=RATE_LIMIT_MSG)
    user = db.get_user_by_email(email)
    if not user:
        raise HTTPException(status_code=401, detail="该邮箱未注册")
    if not sec.verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="密码错误")
    if not user["is_verified"]:
        _send_code(email, user["id"], "verify", ip)   # 未激活:自动发码
        return {"ok": True, "needCode": True, "message": "账号未激活，验证码已发送"}
    _set_session_cookie(resp, user["id"])
    return {"ok": True, "email": email}

@router.post("/reset")
def reset(body: models.ResetIn, request: Request):
    ip = ratelimit.client_ip(request)
    if not ratelimit.check(f"vc:ip:{ip}", VERIFYCODE_MAX, VERIFYCODE_WINDOW):
        raise HTTPException(status_code=429, detail=RATE_LIMIT_MSG)
    email = sec.normalize_email(body.email)
    u = db.get_user_by_email(email)
    if not u:
        raise HTTPException(status_code=404, detail="该邮箱未注册")
    ok, err = _check_code(u["id"], body.code, "reset")
    if not ok:
        raise HTTPException(status_code=400, detail=err)
    db.update_password(u["id"], sec.hash_password(body.password))
    db.delete_user_sessions(u["id"])
    return {"ok": True, "message": "密码已重置，请用新密码登录"}

@router.post("/logout")
def logout(request: Request, resp: Response):
    token = request.cookies.get(COOKIE_NAME)
    if token:
        db.delete_session(token)
    resp.delete_cookie(COOKIE_NAME)
    return {"ok": True}

@router.get("/me")
def me(user=Depends(current_user)):
    return {"email": user["email"], "is_verified": bool(user["is_verified"]), "created_at": user["created_at"]}

@router.post("/change-password")
def change_password(body: models.ChangePasswordIn, user=Depends(current_user)):
    if not sec.verify_password(body.current_password, user["password_hash"]):
        raise HTTPException(status_code=400, detail="当前密码错误")
    db.update_password(user["id"], sec.hash_password(body.new_password))
    db.delete_user_sessions(user["id"])
    return {"ok": True, "message": "密码已修改，请重新登录"}
```

- [ ] **Step 2: 替换 `test_auth.py` 的 mailer 段 + 捕获 + OTP 流程段**

删除原第 45-124 行(从 `from api import mailer` 到 `check("旧密码失效 401"...)` 那一整段),替换为:

```python
from api import mailer

# ---- mailer 层(注入假发信)----
_sent = []
mailer.set_sender(lambda to, subj, html: _sent.append((to, subj, html)))
mailer.send_verify("a@x.com", "123456")
check("verify 邮件发给正确收件人", _sent[-1][0], "a@x.com")
check("verify 邮件含验证码", "123456" in _sent[-1][2], True)
mailer.send_reset("a@x.com", "654321")
check("reset 邮件含验证码", "654321" in _sent[-1][2], True)

from fastapi.testclient import TestClient
from api import app as app_mod, ratelimit

# 拦截发信,捕获 6 位码
_codes = {}
def _capture(to, subj, html):
    import re
    m = re.search(r'(\d{6})', html)
    _codes[to] = m.group(1) if m else None
mailer.set_sender(_capture)

client = TestClient(app_mod.app)

# 注册 → 发激活码 + needCode
ratelimit.reset()
r = client.post("/api/auth/register", json={"email": "u@test.com", "password": "pw12345678"})
check("注册 200", r.status_code, 200)
check("注册返回 needCode", r.json().get("needCode"), True)
check("注册发了激活码", bool(_codes.get("u@test.com")), True)
r3 = client.post("/api/auth/register", json={"email": "bad", "password": "pw12345678"})
check("邮箱格式非法 422", r3.status_code, 422)
r4 = client.post("/api/auth/register", json={"email": "w@test.com", "password": "short"})
check("弱密码 422", r4.status_code, 422)

# 未激活登录 → needCode + 自动重发码
ratelimit.reset()
r = client.post("/api/auth/login", json={"email": "u@test.com", "password": "pw12345678"})
check("未激活登录 200+needCode", (r.status_code, r.json().get("needCode")), (200, True))

# 错误验证码
ratelimit.reset()
r = client.post("/api/auth/verify-code", json={"email": "u@test.com", "code": "000000"})
check("错误验证码 400", r.status_code, 400)

# 正确验证码 → 激活并登录(下发 cookie)
code = _codes["u@test.com"]
r = client.post("/api/auth/verify-code", json={"email": "u@test.com", "code": code})
check("验证码激活成功 200", r.status_code, 200)
check("激活即登录(有 cookie)", "mp_session" in r.cookies, True)
r = client.post("/api/auth/verify-code", json={"email": "u@test.com", "code": code})
check("码用过再验 400", r.status_code, 400)

# 已激活再注册 → 409
r = client.post("/api/auth/register", json={"email": "u@test.com", "password": "pw12345678"})
check("已激活邮箱再注册 409", r.status_code, 409)

# 登录:未注册 / 密码错 / 正常
ratelimit.reset()
r = client.post("/api/auth/login", json={"email": "nobody@test.com", "password": "pw12345678"})
check("未注册登录提示", (r.status_code, r.json()["detail"]), (401, "该邮箱未注册"))
r = client.post("/api/auth/login", json={"email": "u@test.com", "password": "wrongpass1"})
check("密码错提示", (r.status_code, r.json()["detail"]), (401, "密码错误"))
r = client.post("/api/auth/login", json={"email": "u@test.com", "password": "pw12345678"})
check("已激活登录成功", r.status_code, 200)
check("登录设了 session cookie", "mp_session" in r.cookies, True)

# /me
r = client.get("/api/auth/me")
check("me 返回当前用户", r.json()["email"], "u@test.com")

# 登出后 me 401
client.post("/api/auth/logout")
r = client.get("/api/auth/me")
check("登出后 me 401", r.status_code, 401)

# 忘记密码(send-code reset) + 重置
ratelimit.reset()
r = client.post("/api/auth/send-code", json={"email": "u@test.com", "purpose": "reset"})
check("发重置码 200", r.status_code, 200)
r = client.post("/api/auth/send-code", json={"email": "nobody@test.com", "purpose": "reset"})
check("未注册发码 404", r.status_code, 404)
rcode = _codes["u@test.com"]
r = client.post("/api/auth/reset", json={"email": "u@test.com", "code": rcode, "password": "newpass1234"})
check("重置成功 200", r.status_code, 200)
ratelimit.reset()
r = client.post("/api/auth/login", json={"email": "u@test.com", "password": "newpass1234"})
check("新密码可登录", r.status_code, 200)
r = client.post("/api/auth/login", json={"email": "u@test.com", "password": "pw12345678"})
check("旧密码失效 401", r.status_code, 401)
```

> 注:原第 126 行起的 `import gov3_run, gate` 及 product/job/reports/IDOR 测试段保留不动,但其中第二个用户激活方式要改:把 `client2.get(f"/api/auth/verify?token={tok2}")` 改成 `client2.post("/api/auth/verify-code", json={"email":"u2@test.com","code":_codes["u2@test.com"]})`。同理 IDOR 段之前注册 u2 后用 `_codes` 取码激活。

- [ ] **Step 3: 同步修正 product/IDOR 段的激活方式**

在 `test_auth.py` IDOR 段(约原 159-165 行):
```python
client2 = TestClient(app_mod.app)
ratelimit.reset()
client2.post("/api/auth/register", json={"email": "u2@test.com", "password": "pw12345678"})
client2.post("/api/auth/verify-code", json={"email": "u2@test.com", "code": _codes["u2@test.com"]})
client2.post("/api/auth/login", json={"email": "u2@test.com", "password": "pw12345678"})
r = client2.get(f"/api/job?id={jid}")
check("第二用户读他人 job 404", r.status_code, 404)
```

- [ ] **Step 4: 跑全量测试确认通过**

Run: `cd collector && python test_auth.py`
Expected: 末行 `N/N passed`(全 PASS)。若个别因登录限流 429,检查相应 `ratelimit.reset()` 是否漏加。

- [ ] **Step 5: 提交**

```bash
git add collector/api/auth.py collector/test_auth.py
git commit -m "feat(auth): 验证码端点(register/send-code/verify-code/login/reset),移除链接流"
```

---

## Task F1: 前端 api.js + AuthContext

**Files:**
- Modify: `src/auth/api.js`
- Modify: `src/auth/AuthContext.jsx`

- [ ] **Step 1: 改 `api.js` 的 `authApi`**(替换 `export const authApi = {...}` 整块为)

```javascript
export const authApi = {
  register: (email, password) => call('/api/auth/register', { method: 'POST', body: JSON.stringify({ email, password }) }),
  login: (email, password) => call('/api/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  sendCode: (email, purpose) => call('/api/auth/send-code', { method: 'POST', body: JSON.stringify({ email, purpose }) }),
  verifyCode: (email, code) => call('/api/auth/verify-code', { method: 'POST', body: JSON.stringify({ email, code }) }),
  reset: (email, code, password) => call('/api/auth/reset', { method: 'POST', body: JSON.stringify({ email, code, password }) }),
  logout: () => call('/api/auth/logout', { method: 'POST' }),
  me: () => call('/api/auth/me'),
  reports: () => call('/api/reports'),
  report: (id) => call('/api/reports/' + id),
  changePassword: (current_password, new_password) =>
    call('/api/auth/change-password', { method: 'POST', body: JSON.stringify({ current_password, new_password }) }),
}
```
(`_errMsg`/`call` 保持不变;移除了 `verify` 与 `forgot`。)

- [ ] **Step 2: 改 `AuthContext.jsx` 的 `login`**(替换 `login` 函数为)

```javascript
  async function login(email, password) {
    const r = await authApi.login(email, password)
    if (!r.needCode) await refresh()   // needCode=未激活,尚未登录,交给页面处理
    return r
  }
```

- [ ] **Step 3: 验证(语法/构建)**

Run: `cd "D:\market pilot" && npm.cmd run build` (或确认 dev server 无报错)
Expected: 构建通过

- [ ] **Step 4: 提交**

```bash
git add src/auth/api.js src/auth/AuthContext.jsx
git commit -m "feat(auth-fe): api 增 sendCode/verifyCode,login 处理 needCode"
```

---

## Task F2: CodeInput 共用组件

**Files:**
- Create: `src/components/CodeInput.jsx`

- [ ] **Step 1: 创建文件**

```jsx
import { useEffect, useState } from 'react'

// 6 位验证码输入 + 60s 倒计时重发。受控:value/onChange;onResend 返回 Promise。
export default function CodeInput({ value, onChange, onResend, cooldown = 60 }) {
  const [left, setLeft] = useState(cooldown)
  const [sending, setSending] = useState(false)

  useEffect(() => {
    if (left <= 0) return
    const t = setTimeout(() => setLeft((s) => s - 1), 1000)
    return () => clearTimeout(t)
  }, [left])

  async function resend() {
    if (left > 0 || sending) return
    setSending(true)
    try { await onResend(); setLeft(cooldown) } finally { setSending(false) }
  }

  return (
    <div className="space-y-2">
      <input
        inputMode="numeric" maxLength={6} required placeholder="6 位验证码" value={value}
        onChange={(e) => onChange(e.target.value.replace(/\D/g, '').slice(0, 6))}
        className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] tracking-[0.4em] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
      <button type="button" onClick={resend} disabled={left > 0 || sending}
        className="text-[13px] text-blue-600 hover:underline disabled:text-ink-400 disabled:no-underline">
        {left > 0 ? `${left}s 后可重发` : (sending ? '发送中…' : '重新发送验证码')}
      </button>
    </div>
  )
}
```

- [ ] **Step 2: 提交**

```bash
git add src/components/CodeInput.jsx
git commit -m "feat(auth-fe): 新增 CodeInput 6 位验证码组件(60s 重发)"
```

---

## Task F3: 重写 Login.jsx(未激活内联填码 + 友好错误)

**Files:**
- Modify (整文件替换): `src/pages/Login.jsx`

- [ ] **Step 1: 替换全文为**

```jsx
import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import Logo from '../components/Logo.jsx'
import { IconArrowRight } from '../components/Icons.jsx'
import { useAuth } from '../auth/AuthContext.jsx'
import { authApi } from '../auth/api.js'
import CodeInput from '../components/CodeInput.jsx'

export default function Login() {
  const navigate = useNavigate()
  const { login, refresh } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [stage, setStage] = useState('login')   // 'login' | 'code'(未激活)
  const [err, setErr] = useState('')
  const [notRegistered, setNotRegistered] = useState(false)
  const [busy, setBusy] = useState(false)

  async function submitLogin(e) {
    e.preventDefault()
    setErr(''); setNotRegistered(false); setBusy(true)
    try {
      const r = await login(email, password)
      if (r.needCode) { setStage('code'); return }   // 未激活:就地输码激活
      navigate('/')
    } catch (e2) {
      setErr(e2.message)
      if (e2.message === '该邮箱未注册') setNotRegistered(true)
    } finally { setBusy(false) }
  }

  async function submitCode(e) {
    e.preventDefault()
    setErr(''); setBusy(true)
    try {
      await authApi.verifyCode(email, code)   // 激活并登录
      await refresh()
      navigate('/')
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="relative hidden overflow-hidden bg-ink-900 p-12 lg:flex lg:flex-col lg:justify-between">
        <div className="pointer-events-none absolute inset-0 bg-dots opacity-50" />
        <div className="pointer-events-none absolute -left-20 top-1/3 h-80 w-80 rounded-full bg-blue-500/30 blur-[100px]" />
        <div className="relative"><Logo /></div>
        <div className="relative">
          <blockquote className="font-display text-[30px] font-700 leading-tight text-white">
            “像与人对话一样,<br />做完一场市场研究。”
          </blockquote>
        </div>
        <div className="relative text-[12px] text-ink-400">Market Pilot</div>
      </div>

      <div className="flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm">
          <div className="lg:hidden"><Logo /></div>
          <h1 className="mt-8 font-display text-[28px] font-800 tracking-tight text-ink-900 lg:mt-0">登录 Market Pilot</h1>

          {err && (
            <p className="mt-4 rounded-lg bg-red-50 px-3 py-2 text-[13px] text-red-600">
              {err}{notRegistered && <> · <Link to="/register" className="font-600 underline">去注册</Link></>}
            </p>
          )}

          {stage === 'login' ? (
            <form onSubmit={submitLogin} className="mt-8 space-y-4">
              <label className="block">
                <span className="text-[13px] font-600 text-ink-600">邮箱</span>
                <input type="email" required value={email} onChange={e => setEmail(e.target.value)}
                  className="mt-1.5 w-full rounded-xl border border-ink-200 bg-surface px-4 py-3 text-[14px] text-ink-800 outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
              </label>
              <label className="block">
                <span className="text-[13px] font-600 text-ink-600">密码</span>
                <input type="password" required value={password} onChange={e => setPassword(e.target.value)}
                  className="mt-1.5 w-full rounded-xl border border-ink-200 bg-surface px-4 py-3 text-[14px] text-ink-800 outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
              </label>
              <button type="submit" disabled={busy}
                className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white transition-colors hover:bg-blue-600 disabled:opacity-50">
                {busy ? '登录中…' : <>进入工作台 <IconArrowRight /></>}
              </button>
              <p className="text-right text-[13px]"><Link to="/forgot" className="text-blue-600 hover:underline">忘记密码?</Link></p>
            </form>
          ) : (
            <form onSubmit={submitCode} className="mt-8 space-y-4">
              <p className="rounded-lg bg-blue-50 px-3 py-2 text-[13px] text-blue-700">账号未激活,验证码已发至 {email},请输入激活。</p>
              <CodeInput value={code} onChange={setCode} onResend={() => authApi.sendCode(email, 'verify')} />
              <button type="submit" disabled={busy || code.length !== 6}
                className="w-full rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
                {busy ? '验证中…' : '激活并登录'}
              </button>
            </form>
          )}

          <p className="mt-6 text-center text-[13px] text-ink-500">
            还没有账号? <Link to="/register" className="font-600 text-blue-600 hover:underline">注册</Link>
          </p>
        </div>
      </div>
    </div>
  )
}
```

- [ ] **Step 2: 手动验证**(需后端 + 前端都在跑)

启动后端 `cd collector && python -m uvicorn api.app:app --port 8001`;前端 `npm.cmd run dev`。浏览器 http://localhost:5173/login:
- 输未注册邮箱 → 红字「该邮箱未注册 · 去注册」。
- 输已注册未激活账号 + 对的密码 → 展开验证码框 + 收到激活码 → 输码 → 进工作台。
Expected: 行为符合上述。

- [ ] **Step 3: 提交**

```bash
git add src/pages/Login.jsx
git commit -m "feat(auth-fe): 登录页未激活内联填码激活 + 友好错误提示"
```

---

## Task F4: 重写 Register.jsx(内联填码)

**Files:**
- Modify (整文件替换): `src/pages/Register.jsx`

- [ ] **Step 1: 替换全文为**

```jsx
import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { authApi } from '../auth/api.js'
import { useAuth } from '../auth/AuthContext.jsx'
import CodeInput from '../components/CodeInput.jsx'

export default function Register() {
  const navigate = useNavigate()
  const { refresh } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [stage, setStage] = useState('form')   // 'form' | 'code'
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  async function submitForm(e) {
    e.preventDefault()
    setErr(''); setBusy(true)
    try { await authApi.register(email, password); setStage('code') }
    catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }

  async function submitCode(e) {
    e.preventDefault()
    setErr(''); setBusy(true)
    try {
      await authApi.verifyCode(email, code)   // 激活并登录
      await refresh()
      navigate('/')
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-6 py-12">
      <div className="w-full max-w-sm">
        <h1 className="font-display text-[28px] font-800 text-ink-900">注册 Market Pilot</h1>
        {err && <p className="mt-4 rounded-lg bg-red-50 px-3 py-2 text-[13px] text-red-600">{err}</p>}

        {stage === 'form' ? (
          <form onSubmit={submitForm} className="mt-8 space-y-4">
            <input type="email" required placeholder="邮箱" value={email} onChange={e => setEmail(e.target.value)}
              className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
            <input type="password" required placeholder="密码（至少 8 位）" value={password} onChange={e => setPassword(e.target.value)}
              className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
            <button type="submit" disabled={busy}
              className="w-full rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
              {busy ? '发送中…' : '发送验证码'}
            </button>
          </form>
        ) : (
          <form onSubmit={submitCode} className="mt-8 space-y-4">
            <p className="rounded-lg bg-blue-50 px-3 py-2 text-[13px] text-blue-700">验证码已发至 {email},请输入完成注册。</p>
            <CodeInput value={code} onChange={setCode} onResend={() => authApi.sendCode(email, 'verify')} />
            <button type="submit" disabled={busy || code.length !== 6}
              className="w-full rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
              {busy ? '提交中…' : '完成注册'}
            </button>
          </form>
        )}

        <p className="mt-6 text-center text-[13px] text-ink-500">
          已有账号? <Link to="/login" className="font-600 text-blue-600 hover:underline">登录</Link>
        </p>
      </div>
    </div>
  )
}
```

- [ ] **Step 2: 手动验证**

浏览器 /register:填新邮箱+密码 → 点「发送验证码」→ 展开码框 + 收到码 → 输码 →「完成注册」→ 进工作台。已注册邮箱 → 红字「该邮箱已注册」。
Expected: 符合。

- [ ] **Step 3: 提交**

```bash
git add src/pages/Register.jsx
git commit -m "feat(auth-fe): 注册页单页内联验证码,完成即登录"
```

---

## Task F5: 重写 Forgot.jsx(内联填码 + 新密码)

**Files:**
- Modify (整文件替换): `src/pages/Forgot.jsx`

- [ ] **Step 1: 替换全文为**

```jsx
import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { authApi } from '../auth/api.js'
import CodeInput from '../components/CodeInput.jsx'

export default function Forgot() {
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [stage, setStage] = useState('email')   // 'email' | 'reset'
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  async function submitEmail(e) {
    e.preventDefault()
    setErr(''); setBusy(true)
    try { await authApi.sendCode(email, 'reset'); setStage('reset') }
    catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }

  async function submitReset(e) {
    e.preventDefault()
    setErr(''); setBusy(true)
    try {
      await authApi.reset(email, code, password)
      navigate('/login')   // 改密后回登录页(不自动登录)
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-6 py-12">
      <div className="w-full max-w-sm">
        <h1 className="font-display text-[28px] font-800 text-ink-900">找回密码</h1>
        {err && <p className="mt-4 rounded-lg bg-red-50 px-3 py-2 text-[13px] text-red-600">{err}</p>}

        {stage === 'email' ? (
          <form onSubmit={submitEmail} className="mt-8 space-y-4">
            <input type="email" required placeholder="注册邮箱" value={email} onChange={e => setEmail(e.target.value)}
              className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
            <button type="submit" disabled={busy}
              className="w-full rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
              {busy ? '发送中…' : '发送验证码'}
            </button>
          </form>
        ) : (
          <form onSubmit={submitReset} className="mt-8 space-y-4">
            <p className="rounded-lg bg-blue-50 px-3 py-2 text-[13px] text-blue-700">验证码已发至 {email}。</p>
            <CodeInput value={code} onChange={setCode} onResend={() => authApi.sendCode(email, 'reset')} />
            <input type="password" required placeholder="新密码（至少 8 位）" value={password} onChange={e => setPassword(e.target.value)}
              className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
            <button type="submit" disabled={busy || code.length !== 6}
              className="w-full rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
              {busy ? '重置中…' : '重置密码'}
            </button>
          </form>
        )}

        <p className="mt-6 text-center text-[13px]"><Link to="/login" className="text-blue-600 hover:underline">返回登录</Link></p>
      </div>
    </div>
  )
}
```

- [ ] **Step 2: 手动验证**

浏览器 /forgot:输注册邮箱 → 发码 → 输码 + 新密码 → 重置 → 跳登录页 → 用新密码登录成功。
Expected: 符合。

- [ ] **Step 3: 提交**

```bash
git add src/pages/Forgot.jsx
git commit -m "feat(auth-fe): 忘记密码页单页内联(验证码+新密码)"
```

---

## Task F6: 移除旧链接页与路由

**Files:**
- Delete: `src/pages/Verify.jsx`, `src/pages/Reset.jsx`
- Modify: `src/App.jsx`

- [ ] **Step 1: 删除两个文件**

```bash
git rm src/pages/Verify.jsx src/pages/Reset.jsx
```

- [ ] **Step 2: 改 `App.jsx`**

删除这两行 import(第 15-16 行):
```javascript
import Reset from './pages/Reset.jsx'
import Verify from './pages/Verify.jsx'
```
删除这两条路由(第 52-53 行):
```javascript
        <Route path="/reset" element={<Reset />} />
        <Route path="/verify" element={<Verify />} />
```
(`/forgot` 路由保留。)

- [ ] **Step 3: 验证构建**

Run: `cd "D:\market pilot" && npm.cmd run build`
Expected: 构建通过,无对已删除模块的引用报错。

- [ ] **Step 4: 提交**

```bash
git add -A
git commit -m "chore(auth-fe): 移除旧验证/重置链接页与 /verify /reset 路由"
```

---

## Self-Review(规划自审)

**Spec 覆盖核对:**
- 登录=邮箱+密码、码仅激活/改密 → B5 login/verify-code、F3。✅
- 友好错误(未注册/密码错) → B5 login(detail 文案)、F3(去注册链接)。✅
- 未激活登录自动发码 + 内联激活 → B5 login(needCode)、F3 stage='code'。✅
- 单页内联(登录/注册/改密) → F3/F4/F5 + F2 共用组件。✅
- 改密换码、改后回登录 → B5 reset、F5 navigate('/login')。✅
- 旧链接整体移除 → B5(删 verify/forgot 端点)、F6(删页与路由)。✅
- 安全默认(6位/10min/60s/5次/限流) → B5 常量 + `_send_code`/`_check_code`。✅
- 数据层 attempts + 迁移 → B1。✅
- 测试要点 → B5 test_auth.py 覆盖注册/未激活登录/错码/激活登录/重复注册/未注册/密码错/重置/旧密码失效;product/ratelimit/change-password 段保留。✅

**占位扫描:** 无 TBD/TODO;每步含完整代码或确切命令。✅

**类型/命名一致性:** db `create_code/get_active_code/incr_code_attempt/use_code`;security `gen_code`;mailer `send_verify(to,code)/send_reset(to,code)`;auth `_send_code(email,user_id,purpose,ip)/_check_code(user_id,code,purpose)`;api `sendCode/verifyCode/reset(email,code,password)`——前后端调用处一致。✅

**已知取舍(spec §6/§9):** 友好提示泄露邮箱存在性(用户接受);改密不自动登录;老库旧长 token 行留存无害。

---

## 执行说明

- 后端任务(B1-B5)严格 TDD,每步跑 `python test_auth.py`。
- 前端任务(F1-F6)无 JS 测试框架,用 `npm.cmd run build` 验证构建 + 浏览器手动验证(需后端在 :8001、前端在 :5173)。
- PowerShell 下 npm 用 `npm.cmd`;命令分行或用 `;`,勿用 `&&`。
