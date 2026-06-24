# 邮箱登录功能 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 给 Market Pilot 加真实的邮箱+密码登录（自助注册、邮箱验证、找回密码、访问控制、保存"我的历史报告"）。

**Architecture:** 新建一个 FastAPI 服务（`collector/api/`）承载 auth 接口 + 迁移产品接口 `/api/run` `/api/job`；老 `serve.py` 看板原样不动。登录态用**服务端 session token**（随机串存 `sessions` 表 + HttpOnly Cookie），不用 JWT。账号数据放**独立的 `collector/data/app.db`**，不碰 `tesla.db`。发信用 Resend，做成可替换适配器，开发期无 key 时把链接打到控制台。

**Tech Stack:** Python · FastAPI · uvicorn · sqlite3(标准库) · bcrypt · httpx(调 Resend) · React(前端) · 测试用 `fastapi.testclient.TestClient` + 项目现有 `check()` 断言风格（`python test_auth.py`）。

---

## 文件结构（先锁定边界）

新建 `collector/api/` 包，按职责拆分：

| 文件 | 职责 |
|---|---|
| `collector/api/__init__.py` | 空，标记为包 |
| `collector/api/db.py` | `app.db` 连接 + 建表 + 纯数据层函数（users/tokens/sessions/reports 的增删查） |
| `collector/api/security.py` | 密码 bcrypt 哈希/校验、随机 token 生成、时间过期判断 |
| `collector/api/mailer.py` | Resend 发信适配器（可注入假发信、无 key 时打印链接） |
| `collector/api/models.py` | Pydantic 请求模型（注册/登录/找回/重置） |
| `collector/api/deps.py` | `current_user` 鉴权依赖（读 Cookie→查 session→返回用户，失效抛 401） |
| `collector/api/auth.py` | auth 路由：register/verify/login/logout/me/forgot/reset |
| `collector/api/product.py` | 迁移的产品路由：run/job + reports 列表/详情（挂鉴权） |
| `collector/api/app.py` | FastAPI 应用装配：CORS、挂载 auth/product 路由、uvicorn 入口 |
| `collector/test_auth.py` | 全链路测试（TestClient + check 风格） |
| `collector/requirements.txt` | 新增依赖清单 |

前端（`src/`）：
| 文件 | 职责 |
|---|---|
| `src/auth/api.js` | 封装 fetch（带 `credentials:'include'`）调 `/api/auth/*` |
| `src/auth/AuthContext.jsx` | 全局登录态（`me`/login/logout/刷新） |
| `src/pages/Login.jsx`(改) | 表单接真 `/api/auth/login` |
| `src/pages/Register.jsx`(新) | 注册页 |
| `src/pages/Forgot.jsx`(新) / `src/pages/Reset.jsx`(新) | 找回/重置密码 |
| `src/pages/Verify.jsx`(新) | 邮箱验证落地页 |
| `src/components/RequireAuth.jsx`(新) | 路由守卫 |
| `src/App.jsx`(改) | 注册新路由 + 包 AuthProvider + 守卫 `/research` |

部署：`deploy/marketpilot-api.service`(新) + `deploy/nginx-marketpilot.conf`(改) + `deploy/DEPLOY.md`(补)。

**约定（贯穿全程）：**
- `app.db` 路径：`os.environ.get("APP_DB", <collector>/data/app.db)`——测试用临时路径，不污染真库。
- 邮箱一律 `.strip().lower()` 归一后再存/查。
- FastAPI 端口 **8001**（serve.py 占 8000）。
- Cookie 名 `mp_session`，属性 HttpOnly + SameSite=Lax（生产加 Secure）。
- 时间统一存 ISO8601 字符串（`datetime.utcnow().isoformat()`）。

---

## Task 1: 依赖清单 + app.db 数据层

**Files:**
- Create: `collector/requirements.txt`
- Create: `collector/api/__init__.py`
- Create: `collector/api/db.py`
- Test: `collector/test_auth.py`

- [ ] **Step 1: 写依赖清单**

Create `collector/requirements.txt`:
```
fastapi
uvicorn[standard]
bcrypt
httpx
pydantic[email]
```

- [ ] **Step 2: 安装依赖**

Run: `cd "D:\market pilot\collector" && pip install -r requirements.txt`
Expected: 安装成功，无报错。

- [ ] **Step 3: 建空包文件**

Create `collector/api/__init__.py`:
```python
# market pilot 产品+登录 FastAPI 服务
```

- [ ] **Step 4: 写 db.py（连接 + 建表 + 数据层函数）**

Create `collector/api/db.py`:
```python
# -*- coding: utf-8 -*-
"""app.db：账号 / token / session / 历史报告 的数据层。独立库，不碰 tesla.db。"""
import os
import sqlite3

_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # collector/
DB_PATH = os.environ.get("APP_DB", os.path.join(_BASE, "data", "app.db"))

_SCHEMA = """
CREATE TABLE IF NOT EXISTS app_users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  is_verified INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS email_tokens (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  token TEXT UNIQUE NOT NULL,
  purpose TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  used_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_reports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  query TEXT NOT NULL,
  report_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);
"""

def connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    con = connect()
    con.executescript(_SCHEMA)
    con.commit()
    con.close()

# ---- users ----
def create_user(email, password_hash, created_at):
    con = connect()
    cur = con.execute(
        "INSERT INTO app_users(email,password_hash,is_verified,created_at) VALUES(?,?,0,?)",
        (email, password_hash, created_at))
    con.commit()
    uid = cur.lastrowid
    con.close()
    return uid

def get_user_by_email(email):
    con = connect()
    row = con.execute("SELECT * FROM app_users WHERE email=?", (email,)).fetchone()
    con.close()
    return row

def get_user_by_id(uid):
    con = connect()
    row = con.execute("SELECT * FROM app_users WHERE id=?", (uid,)).fetchone()
    con.close()
    return row

def set_verified(uid):
    con = connect()
    con.execute("UPDATE app_users SET is_verified=1 WHERE id=?", (uid,))
    con.commit(); con.close()

def update_password(uid, password_hash):
    con = connect()
    con.execute("UPDATE app_users SET password_hash=? WHERE id=?", (password_hash, uid))
    con.commit(); con.close()

# ---- email_tokens ----
def create_token(user_id, token, purpose, expires_at):
    con = connect()
    con.execute("INSERT INTO email_tokens(user_id,token,purpose,expires_at) VALUES(?,?,?,?)",
                (user_id, token, purpose, expires_at))
    con.commit(); con.close()

def get_token(token, purpose):
    con = connect()
    row = con.execute("SELECT * FROM email_tokens WHERE token=? AND purpose=?",
                      (token, purpose)).fetchone()
    con.close()
    return row

def mark_token_used(token, used_at):
    con = connect()
    con.execute("UPDATE email_tokens SET used_at=? WHERE token=?", (used_at, token))
    con.commit(); con.close()

# ---- sessions ----
def create_session(token, user_id, created_at, expires_at):
    con = connect()
    con.execute("INSERT INTO sessions(token,user_id,created_at,expires_at) VALUES(?,?,?,?)",
                (token, user_id, created_at, expires_at))
    con.commit(); con.close()

def get_session(token):
    con = connect()
    row = con.execute("SELECT * FROM sessions WHERE token=?", (token,)).fetchone()
    con.close()
    return row

def delete_session(token):
    con = connect()
    con.execute("DELETE FROM sessions WHERE token=?", (token,))
    con.commit(); con.close()

def delete_user_sessions(user_id):
    con = connect()
    con.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
    con.commit(); con.close()

# ---- user_reports ----
def save_report(user_id, query, report_json, created_at):
    con = connect()
    cur = con.execute(
        "INSERT INTO user_reports(user_id,query,report_json,created_at) VALUES(?,?,?,?)",
        (user_id, query, report_json, created_at))
    con.commit()
    rid = cur.lastrowid
    con.close()
    return rid

def list_reports(user_id):
    con = connect()
    rows = con.execute(
        "SELECT id,query,created_at FROM user_reports WHERE user_id=? ORDER BY id DESC",
        (user_id,)).fetchall()
    con.close()
    return [dict(r) for r in rows]

def get_report(report_id, user_id):
    con = connect()
    row = con.execute("SELECT * FROM user_reports WHERE id=? AND user_id=?",
                      (report_id, user_id)).fetchone()
    con.close()
    return dict(row) if row else None
```

- [ ] **Step 5: 写 db 层测试**

Create `collector/test_auth.py`:
```python
# -*- coding: utf-8 -*-
"""邮箱登录全链路测试（TDD）。运行：python test_auth.py
用临时 APP_DB，绝不碰真库。"""
import os, sys, tempfile

# 测试用临时库（必须在 import api.db 之前设好环境变量）
_TMP = os.path.join(tempfile.gettempdir(), "mp_auth_test.db")
if os.path.exists(_TMP):
    os.remove(_TMP)
os.environ["APP_DB"] = _TMP

from api import db

_res = []
def check(name, got, want):
    ok = got == want
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"      got : {got!r}")
        print(f"      want: {want!r}")
    _res.append(ok)

db.init_db()

# ---- db 层 ----
uid = db.create_user("a@x.com", "hash1", "2026-06-23T00:00:00")
check("create_user 返回 id", isinstance(uid, int), True)
check("按邮箱查到用户", db.get_user_by_email("a@x.com")["id"], uid)
check("新用户未验证", db.get_user_by_email("a@x.com")["is_verified"], 0)
db.set_verified(uid)
check("置验证后 is_verified=1", db.get_user_by_id(uid)["is_verified"], 1)

def _summary():
    print(f"\n{sum(_res)}/{len(_res)} passed")
    sys.exit(0 if all(_res) else 1)

if __name__ == "__main__":
    _summary()
```

- [ ] **Step 6: 跑测试确认通过**

Run: `cd "D:\market pilot\collector" && python test_auth.py`
Expected: `5/5 passed`

- [ ] **Step 7: 提交**

```bash
git add collector/requirements.txt collector/api/__init__.py collector/api/db.py collector/test_auth.py
git commit -m "feat(auth): app.db 数据层 + 依赖清单"
```

---

## Task 2: security.py（密码哈希 + token + 过期判断）

**Files:**
- Create: `collector/api/security.py`
- Test: `collector/test_auth.py`（追加）

- [ ] **Step 1: 写 security.py**

Create `collector/api/security.py`:
```python
# -*- coding: utf-8 -*-
"""密码哈希、随机 token、时间过期判断。"""
import secrets
from datetime import datetime, timedelta
import bcrypt

def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False

def new_token() -> str:
    return secrets.token_urlsafe(32)

def now_iso() -> str:
    return datetime.utcnow().isoformat()

def future_iso(hours: float) -> str:
    return (datetime.utcnow() + timedelta(hours=hours)).isoformat()

def is_expired(expires_at_iso: str) -> bool:
    return datetime.utcnow() > datetime.fromisoformat(expires_at_iso)

def normalize_email(email: str) -> str:
    return email.strip().lower()
```

- [ ] **Step 2: 追加 security 测试到 test_auth.py（在 `_summary` 定义之前插入）**

Edit `collector/test_auth.py`，在 `def _summary()` 上方加：
```python
from api import security as sec

# ---- security 层 ----
h = sec.hash_password("secret123")
check("哈希不等于明文", h != "secret123", True)
check("正确密码校验通过", sec.verify_password("secret123", h), True)
check("错误密码校验失败", sec.verify_password("wrong", h), False)
check("邮箱归一为小写去空格", sec.normalize_email("  A@X.com "), "a@x.com")
check("未过期判断", sec.is_expired(sec.future_iso(1)), False)
check("已过期判断", sec.is_expired(sec.future_iso(-1)), True)
check("两次 token 不同", sec.new_token() != sec.new_token(), True)
```

- [ ] **Step 3: 跑测试**

Run: `python test_auth.py`
Expected: `12/12 passed`

- [ ] **Step 4: 提交**

```bash
git add collector/api/security.py collector/test_auth.py
git commit -m "feat(auth): security 模块（bcrypt/token/过期/邮箱归一）"
```

---

## Task 3: mailer.py（Resend 适配器，可注入假发信）

**Files:**
- Create: `collector/api/mailer.py`
- Test: `collector/test_auth.py`（追加）

- [ ] **Step 1: 写 mailer.py**

Create `collector/api/mailer.py`:
```python
# -*- coding: utf-8 -*-
"""发信适配器：默认走 Resend；无 key 时把链接打到控制台（开发用）。
测试通过 set_sender 注入假发信，不真发。"""
import os
import httpx

_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FROM_ADDR = os.environ.get("MAIL_FROM", "noreply@marketpilot.worldon.ai")

def _read_key():
    env = os.environ.get("RESEND_API_KEY")
    if env:
        return env.strip()
    path = os.path.join(_BASE, "resend_key.txt")
    if os.path.exists(path):
        return open(path, encoding="utf-8").read().strip()
    return None

def _resend_send(to, subject, html):
    key = _read_key()
    if not key:
        print(f"[mailer:dev] (无 RESEND key) 发往 {to} | {subject}\n{html}")
        return
    r = httpx.post("https://api.resend.com/emails",
                   headers={"Authorization": f"Bearer {key}"},
                   json={"from": FROM_ADDR, "to": [to], "subject": subject, "html": html},
                   timeout=15)
    r.raise_for_status()

# 可被测试替换的发信函数
_sender = _resend_send

def set_sender(fn):
    """测试用：注入假发信，记录调用。"""
    global _sender
    _sender = fn

def send_verify(to, link):
    _sender(to, "验证你的 Market Pilot 邮箱",
            f'<p>点击链接验证邮箱：</p><p><a href="{link}">{link}</a></p><p>24 小时内有效。</p>')

def send_reset(to, link):
    _sender(to, "重置你的 Market Pilot 密码",
            f'<p>点击链接重置密码：</p><p><a href="{link}">{link}</a></p><p>1 小时内有效，若非本人操作请忽略。</p>')
```

- [ ] **Step 2: 追加 mailer 测试（在 `_summary` 上方）**

Edit `collector/test_auth.py`：
```python
from api import mailer

# ---- mailer 层（注入假发信，不真发）----
_sent = []
mailer.set_sender(lambda to, subj, html: _sent.append((to, subj, html)))
mailer.send_verify("a@x.com", "http://localhost/verify?token=T1")
check("verify 邮件发给正确收件人", _sent[-1][0], "a@x.com")
check("verify 邮件含链接", "token=T1" in _sent[-1][2], True)
mailer.send_reset("a@x.com", "http://localhost/reset?token=T2")
check("reset 邮件含链接", "token=T2" in _sent[-1][2], True)
```

- [ ] **Step 3: 跑测试**

Run: `python test_auth.py`
Expected: `15/15 passed`

- [ ] **Step 4: 把 key 文件加进 .gitignore**

Edit `.gitignore`（在文件末尾追加一行）：
```
collector/resend_key.txt
```

- [ ] **Step 5: 提交**

```bash
git add collector/api/mailer.py collector/test_auth.py .gitignore
git commit -m "feat(auth): Resend 发信适配器（可注入假发信、无 key 打印链接）"
```

---

## Task 4: Pydantic 请求模型

**Files:**
- Create: `collector/api/models.py`

- [ ] **Step 1: 写 models.py**

Create `collector/api/models.py`:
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

class ForgotIn(BaseModel):
    email: EmailStr

class ResetIn(BaseModel):
    token: str
    password: constr(min_length=8)
```

- [ ] **Step 2: 验证能导入（无独立测试，下个 Task 经接口覆盖）**

Run: `python -c "from api import models; print('ok')"`
Expected: `ok`

- [ ] **Step 3: 提交**

```bash
git add collector/api/models.py
git commit -m "feat(auth): Pydantic 请求模型"
```

---

## Task 5: deps.py（current_user 鉴权依赖）

**Files:**
- Create: `collector/api/deps.py`

- [ ] **Step 1: 写 deps.py**

Create `collector/api/deps.py`:
```python
# -*- coding: utf-8 -*-
"""鉴权依赖：读 Cookie 里的 session token → 查 session 未过期 → 返回用户。"""
from fastapi import Request, HTTPException
from api import db, security

COOKIE_NAME = "mp_session"

def current_user(request: Request):
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="未登录")
    sess = db.get_session(token)
    if not sess:
        raise HTTPException(status_code=401, detail="会话无效")
    if security.is_expired(sess["expires_at"]):
        db.delete_session(token)
        raise HTTPException(status_code=401, detail="会话已过期")
    user = db.get_user_by_id(sess["user_id"])
    if not user:
        raise HTTPException(status_code=401, detail="用户不存在")
    return user
```

- [ ] **Step 2: 验证能导入**

Run: `python -c "from api import deps; print(deps.COOKIE_NAME)"`
Expected: `mp_session`

- [ ] **Step 3: 提交**

```bash
git add collector/api/deps.py
git commit -m "feat(auth): current_user 鉴权依赖"
```

---

## Task 6: auth.py 路由 + app.py 装配（register/verify/login/logout/me）

**Files:**
- Create: `collector/api/auth.py`
- Create: `collector/api/app.py`
- Test: `collector/test_auth.py`（追加 TestClient 段）

- [ ] **Step 1: 写 auth.py（注册/验证/登录/登出/me）**

Create `collector/api/auth.py`:
```python
# -*- coding: utf-8 -*-
"""auth 路由。"""
import os
from fastapi import APIRouter, Response, HTTPException, Depends
from api import db, security as sec, mailer, models
from api.deps import current_user, COOKIE_NAME

router = APIRouter(prefix="/api/auth")

FRONTEND_BASE = os.environ.get("FRONTEND_BASE", "http://localhost:5173")
SESSION_DAYS = 30
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"

def _set_session_cookie(resp: Response, user_id: int):
    token = sec.new_token()
    db.create_session(token, user_id, sec.now_iso(), sec.future_iso(SESSION_DAYS * 24))
    resp.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax",
                    secure=COOKIE_SECURE, max_age=SESSION_DAYS * 24 * 3600)

@router.post("/register")
def register(body: models.RegisterIn):
    email = sec.normalize_email(body.email)
    if db.get_user_by_email(email):
        raise HTTPException(status_code=409, detail="该邮箱已注册")
    uid = db.create_user(email, sec.hash_password(body.password), sec.now_iso())
    token = sec.new_token()
    db.create_token(uid, token, "verify", sec.future_iso(24))
    mailer.send_verify(email, f"{FRONTEND_BASE}/verify?token={token}")
    return {"ok": True, "message": "验证邮件已发送，请查收"}

@router.get("/verify")
def verify(token: str):
    row = db.get_token(token, "verify")
    if not row or row["used_at"] or sec.is_expired(row["expires_at"]):
        raise HTTPException(status_code=400, detail="验证链接无效或已过期")
    db.set_verified(row["user_id"])
    db.mark_token_used(token, sec.now_iso())
    return {"ok": True, "message": "邮箱验证成功，请登录"}

@router.post("/login")
def login(body: models.LoginIn, resp: Response):
    email = sec.normalize_email(body.email)
    user = db.get_user_by_email(email)
    if not user or not sec.verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="邮箱或密码错误")
    if not user["is_verified"]:
        raise HTTPException(status_code=403, detail="请先完成邮箱验证")
    _set_session_cookie(resp, user["id"])
    return {"ok": True, "email": email}

@router.post("/logout")
def logout(request_resp: Response, user=Depends(current_user)):
    # 注：从 cookie 取 token 删除；user 依赖确保已登录
    pass

@router.get("/me")
def me(user=Depends(current_user)):
    return {"email": user["email"], "is_verified": bool(user["is_verified"])}
```

注：`logout` 需读 cookie，下一步用 Request 重写。

- [ ] **Step 2: 修正 logout 实现（替换上面占位的 logout 函数）**

Edit `collector/api/auth.py`，把 `logout` 函数整体替换为：
```python
from fastapi import Request

@router.post("/logout")
def logout(request: Request, resp: Response):
    token = request.cookies.get(COOKIE_NAME)
    if token:
        db.delete_session(token)
    resp.delete_cookie(COOKIE_NAME)
    return {"ok": True}
```
（并把顶部 `from fastapi import ...` 补上 `Request`。）

- [ ] **Step 3: 写 app.py 装配**

Create `collector/api/app.py`:
```python
# -*- coding: utf-8 -*-
"""FastAPI 应用：CORS + 挂 auth/product 路由。跑：uvicorn api.app:app --port 8001"""
import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from api import db, auth

db.init_db()
app = FastAPI(title="Market Pilot API")

_origins = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=True,   # 必须 True 才能带 Cookie
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)

@app.get("/api/health")
def health():
    return {"ok": True}
```

- [ ] **Step 4: 追加 TestClient 测试（在 `_summary` 上方）**

Edit `collector/test_auth.py`：
```python
from fastapi.testclient import TestClient
from api import app as app_mod

# 测试中拦截发信，捕获链接
_links = {}
def _capture(to, subj, html):
    import re
    m = re.search(r'token=([\w\-]+)', html)
    _links[to] = m.group(1) if m else None
mailer.set_sender(_capture)

client = TestClient(app_mod.app)

# 注册
r = client.post("/api/auth/register", json={"email": "u@test.com", "password": "pw12345678"})
check("注册成功", r.status_code, 200)
r2 = client.post("/api/auth/register", json={"email": "u@test.com", "password": "pw12345678"})
check("重复邮箱 409", r2.status_code, 409)
r3 = client.post("/api/auth/register", json={"email": "bad", "password": "pw12345678"})
check("邮箱格式非法 422", r3.status_code, 422)
r4 = client.post("/api/auth/register", json={"email": "w@test.com", "password": "short"})
check("弱密码 422", r4.status_code, 422)

# 未验证不能登录
r = client.post("/api/auth/login", json={"email": "u@test.com", "password": "pw12345678"})
check("未验证登录 403", r.status_code, 403)

# 验证邮箱
tok = _links["u@test.com"]
r = client.get(f"/api/auth/verify?token={tok}")
check("验证成功", r.status_code, 200)
r = client.get(f"/api/auth/verify?token={tok}")
check("token 用过再验 400", r.status_code, 400)

# 登录（成功后带 cookie）
r = client.post("/api/auth/login", json={"email": "u@test.com", "password": "pw12345678"})
check("验证后登录成功", r.status_code, 200)
check("登录设了 session cookie", "mp_session" in r.cookies, True)

# /me（TestClient 自动保留 cookie）
r = client.get("/api/auth/me")
check("me 返回当前用户", r.json()["email"], "u@test.com")

# 密码错
r = client.post("/api/auth/login", json={"email": "u@test.com", "password": "wrongpass1"})
check("密码错 401", r.status_code, 401)

# 登出后 me 401
client.post("/api/auth/logout")
r = client.get("/api/auth/me")
check("登出后 me 401", r.status_code, 401)
```

- [ ] **Step 5: 跑测试**

Run: `python test_auth.py`
Expected: `26/26 passed`

- [ ] **Step 6: 提交**

```bash
git add collector/api/auth.py collector/api/app.py collector/test_auth.py
git commit -m "feat(auth): 注册/验证/登录/登出/me 路由 + FastAPI 装配"
```

---

## Task 7: 找回密码 forgot/reset

**Files:**
- Modify: `collector/api/auth.py`
- Test: `collector/test_auth.py`（追加）

- [ ] **Step 1: 在 auth.py 追加 forgot/reset 路由**

Edit `collector/api/auth.py`，在文件末尾追加：
```python
@router.post("/forgot")
def forgot(body: models.ForgotIn):
    email = sec.normalize_email(body.email)
    user = db.get_user_by_email(email)
    if user:  # 邮箱不存在也返回相同提示，防枚举
        token = sec.new_token()
        db.create_token(user["id"], token, "reset", sec.future_iso(1))
        mailer.send_reset(email, f"{FRONTEND_BASE}/reset?token={token}")
    return {"ok": True, "message": "若该邮箱已注册，重置邮件已发送"}

@router.post("/reset")
def reset(body: models.ResetIn):
    row = db.get_token(body.token, "reset")
    if not row or row["used_at"] or sec.is_expired(row["expires_at"]):
        raise HTTPException(status_code=400, detail="重置链接无效或已过期")
    db.update_password(row["user_id"], sec.hash_password(body.password))
    db.mark_token_used(body.token, sec.now_iso())
    db.delete_user_sessions(row["user_id"])  # 改密后所有旧登录失效
    return {"ok": True, "message": "密码已重置，请用新密码登录"}
```

- [ ] **Step 2: 追加 forgot/reset 测试（在 `_summary` 上方）**

Edit `collector/test_auth.py`：
```python
# 找回密码
r = client.post("/api/auth/forgot", json={"email": "u@test.com"})
check("forgot 已注册邮箱 200", r.status_code, 200)
r = client.post("/api/auth/forgot", json={"email": "nobody@test.com"})
check("forgot 不存在邮箱也 200(防枚举)", r.status_code, 200)
check("forgot 不存在邮箱不发信", "nobody@test.com" in _links, False)

# 重置
rtok = _links["u@test.com"]
r = client.post("/api/auth/reset", json={"token": rtok, "password": "newpass1234"})
check("重置成功", r.status_code, 200)
r = client.post("/api/auth/reset", json={"token": rtok, "password": "newpass1234"})
check("重置 token 用过再用 400", r.status_code, 400)
r = client.post("/api/auth/login", json={"email": "u@test.com", "password": "newpass1234"})
check("新密码可登录", r.status_code, 200)
r = client.post("/api/auth/login", json={"email": "u@test.com", "password": "pw12345678"})
check("旧密码失效 401", r.status_code, 401)
```

- [ ] **Step 3: 跑测试**

Run: `python test_auth.py`
Expected: `33/33 passed`

- [ ] **Step 4: 提交**

```bash
git add collector/api/auth.py collector/test_auth.py
git commit -m "feat(auth): 找回/重置密码（防枚举 + 改密踢旧登录）"
```

---

## Task 8: 迁移产品接口 run/job（加鉴权）+ 报告落库 + reports 查询

**Files:**
- Create: `collector/api/product.py`
- Modify: `collector/api/app.py`
- Test: `collector/test_auth.py`（追加，gov3_run 打桩）

- [ ] **Step 1: 写 product.py**

Create `collector/api/product.py`:
```python
# -*- coding: utf-8 -*-
"""产品接口：run/job（迁自 serve.py，加鉴权）+ 历史报告。
run 跑完把已脱敏报告按 user 落 user_reports。"""
import json, uuid, threading
from fastapi import APIRouter, Depends, HTTPException
from api import db, security as sec
from api.deps import current_user
import gov3_run

router = APIRouter(prefix="/api")
JOBS = {}  # job_id -> {status, progress, result, user_id}

@router.get("/run")
def run(q: str, user=Depends(current_user)):
    import gate
    r = gate.route(q)
    if r["kind"] != "pass":
        return {"kind": r["kind"], "message": r["message"]}
    jid = uuid.uuid4().hex[:12]
    JOBS[jid] = {"status": "running", "progress": {"stage": "start"}, "user_id": user["id"], "query": q}
    def work(jid=jid, q=q, uid=user["id"]):
        state = {"stage": "start"}
        def prog(stage, kw):
            state.update(kw); state["stage"] = stage
            if jid in JOBS:
                JOBS[jid]["progress"] = dict(state)
        try:
            res = gov3_run.run_with_progress(q, progress=prog)
            JOBS[jid] = {"status": "done", "result": res}
            db.save_report(uid, q, json.dumps(res, ensure_ascii=False), sec.now_iso())
        except Exception as e:
            JOBS[jid] = {"status": "error", "error": str(e)[:200]}
    threading.Thread(target=work, daemon=True).start()
    return {"kind": "pass", "job_id": jid}

@router.get("/job")
def job(id: str, user=Depends(current_user)):
    return JOBS.get(id, {"status": "unknown"})

@router.get("/reports")
def reports(user=Depends(current_user)):
    return {"reports": db.list_reports(user["id"])}

@router.get("/reports/{report_id}")
def report_detail(report_id: int, user=Depends(current_user)):
    row = db.get_report(report_id, user["id"])
    if not row:
        raise HTTPException(status_code=404, detail="报告不存在")
    row["report"] = json.loads(row.pop("report_json"))
    return row
```

- [ ] **Step 2: app.py 挂载 product 路由**

Edit `collector/api/app.py`，在 `app.include_router(auth.router)` 下一行加：
```python
from api import product
app.include_router(product.router)
```
（把 `from api import db, auth` 改为 `from api import db, auth, product`，或单独 import 均可。）

- [ ] **Step 3: 追加产品接口测试（在 `_summary` 上方；打桩 gov3_run 避免真跑 LLM）**

Edit `collector/test_auth.py`：
```python
import gov3_run, gate
# 打桩：route 直接放行 + run 立即返回假报告（不调 LLM）
gate.route = lambda q: {"kind": "pass", "message": ""}
gov3_run.run_with_progress = lambda q, progress=None: {"执行摘要": "假报告", "query": q}

# 未登录调 run → 401
fresh = TestClient(app_mod.app)
r = fresh.get("/api/run?q=特斯拉反响")
check("未登录调 run 401", r.status_code, 401)

# 登录后调 run
client.post("/api/auth/login", json={"email": "u@test.com", "password": "newpass1234"})
r = client.get("/api/run?q=特斯拉反响")
check("登录后 run 返回 job_id", "job_id" in r.json(), True)
jid = r.json()["job_id"]

# 轮询 job 到 done
import time
for _ in range(50):
    jr = client.get(f"/api/job?id={jid}").json()
    if jr["status"] == "done":
        break
    time.sleep(0.05)
check("job 完成", jr["status"], "done")

# 报告已落库且属于该用户
r = client.get("/api/reports")
check("历史报告列表非空", len(r.json()["reports"]) >= 1, True)
rid = r.json()["reports"][0]["id"]
r = client.get(f"/api/reports/{rid}")
check("报告详情含内容", r.json()["report"]["执行摘要"], "假报告")
```

- [ ] **Step 4: 跑测试**

Run: `python test_auth.py`
Expected: `38/38 passed`

- [ ] **Step 5: 提交**

```bash
git add collector/api/product.py collector/api/app.py collector/test_auth.py
git commit -m "feat(auth): 迁移 run/job 加鉴权 + 报告按账号落库 + reports 查询"
```

---

## Task 9: 本地手动跑通后端（冒烟验证）

**Files:** 无（验证步骤）

- [ ] **Step 1: 启动 FastAPI 服务**

Run（后台）: `cd "D:\market pilot\collector" && python -m uvicorn api.app:app --port 8001`
Expected: 输出 `Uvicorn running on http://127.0.0.1:8001`

- [ ] **Step 2: 健康检查 + 自动文档**

Run: `curl http://localhost:8001/api/health`
Expected: `{"ok":true}`
浏览器开 `http://localhost:8001/docs` 应看到 Swagger，列出全部 auth/product 接口。

- [ ] **Step 3: 走一遍注册（无 Resend key 时链接打印在 uvicorn 控制台）**

Run: `curl -X POST http://localhost:8001/api/auth/register -H "Content-Type: application/json" -d "{\"email\":\"me@gmail.com\",\"password\":\"pw12345678\"}"`
Expected: `{"ok":true,...}`，且 uvicorn 控制台打印出含 `verify?token=...` 的链接。

- [ ] **Step 4: 停服务**（验证完即可停，前端联调时再开）

---

## Task 10: 前端 auth API 封装 + AuthContext

**Files:**
- Create: `src/auth/api.js`
- Create: `src/auth/AuthContext.jsx`

- [ ] **Step 1: 写 api.js**

Create `src/auth/api.js`:
```javascript
const BASE = import.meta.env.VITE_API_BASE || 'http://localhost:8001'

async function call(path, opts = {}) {
  const res = await fetch(BASE + path, {
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(data.detail || '请求失败')
  return data
}

export const authApi = {
  register: (email, password) => call('/api/auth/register', { method: 'POST', body: JSON.stringify({ email, password }) }),
  login: (email, password) => call('/api/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  logout: () => call('/api/auth/logout', { method: 'POST' }),
  me: () => call('/api/auth/me'),
  verify: (token) => call('/api/auth/verify?token=' + encodeURIComponent(token)),
  forgot: (email) => call('/api/auth/forgot', { method: 'POST', body: JSON.stringify({ email }) }),
  reset: (token, password) => call('/api/auth/reset', { method: 'POST', body: JSON.stringify({ token, password }) }),
}
```

- [ ] **Step 2: 写 AuthContext.jsx**

Create `src/auth/AuthContext.jsx`:
```javascript
import { createContext, useContext, useEffect, useState } from 'react'
import { authApi } from './api.js'

const Ctx = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)

  async function refresh() {
    try { setUser(await authApi.me()) } catch { setUser(null) }
    setLoading(false)
  }
  useEffect(() => { refresh() }, [])

  async function login(email, password) {
    await authApi.login(email, password)
    await refresh()
  }
  async function logout() {
    await authApi.logout()
    setUser(null)
  }

  return <Ctx.Provider value={{ user, loading, login, logout, refresh }}>{children}</Ctx.Provider>
}

export const useAuth = () => useContext(Ctx)
```

- [ ] **Step 3: 提交**

```bash
git add src/auth/api.js src/auth/AuthContext.jsx
git commit -m "feat(auth): 前端 auth API 封装 + AuthContext"
```

---

## Task 11: 改造 Login.jsx 接真接口

**Files:**
- Modify: `src/pages/Login.jsx`

- [ ] **Step 1: 改 Login 表单逻辑（保留现有 UI 样式，只换交互；不动演示文案——用户后续统一改）**

Edit `src/pages/Login.jsx`，把组件内部改为受控表单 + 调真接口。将现有 `export default function Login()` 整体替换为：
```javascript
import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import Logo from '../components/Logo.jsx'
import { IconArrowRight } from '../components/Icons.jsx'
import { useAuth } from '../auth/AuthContext.jsx'

export default function Login() {
  const navigate = useNavigate()
  const { login } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault()
    setErr(''); setBusy(true)
    try {
      await login(email, password)
      navigate('/research')
    } catch (e2) {
      setErr(e2.message)
    } finally {
      setBusy(false)
    }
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
        <form onSubmit={submit} className="w-full max-w-sm">
          <div className="lg:hidden"><Logo /></div>
          <h1 className="mt-8 font-display text-[28px] font-800 tracking-tight text-ink-900 lg:mt-0">登录 Market Pilot</h1>

          {err && <p className="mt-4 rounded-lg bg-red-50 px-3 py-2 text-[13px] text-red-600">{err}</p>}

          <div className="mt-8 space-y-4">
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
          </div>

          <p className="mt-4 text-right text-[13px]">
            <Link to="/forgot" className="text-blue-600 hover:underline">忘记密码?</Link>
          </p>
          <p className="mt-6 text-center text-[13px] text-ink-500">
            还没有账号? <Link to="/register" className="font-600 text-blue-600 hover:underline">注册</Link>
          </p>
        </form>
      </div>
    </div>
  )
}
```

- [ ] **Step 2: 提交**

```bash
git add src/pages/Login.jsx
git commit -m "feat(auth): Login 接真登录接口"
```

---

## Task 12: 注册 / 找回 / 重置 / 验证 四个页面

**Files:**
- Create: `src/pages/Register.jsx`
- Create: `src/pages/Forgot.jsx`
- Create: `src/pages/Reset.jsx`
- Create: `src/pages/Verify.jsx`

- [ ] **Step 1: 写 Register.jsx**

Create `src/pages/Register.jsx`:
```javascript
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { authApi } from '../auth/api.js'

export default function Register() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault()
    setErr(''); setMsg(''); setBusy(true)
    try {
      const r = await authApi.register(email, password)
      setMsg(r.message || '验证邮件已发送，请查收')
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-6 py-12">
      <form onSubmit={submit} className="w-full max-w-sm">
        <h1 className="font-display text-[28px] font-800 text-ink-900">注册 Market Pilot</h1>
        {err && <p className="mt-4 rounded-lg bg-red-50 px-3 py-2 text-[13px] text-red-600">{err}</p>}
        {msg && <p className="mt-4 rounded-lg bg-blue-50 px-3 py-2 text-[13px] text-blue-700">{msg}</p>}
        <div className="mt-8 space-y-4">
          <input type="email" required placeholder="邮箱" value={email} onChange={e => setEmail(e.target.value)}
            className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <input type="password" required placeholder="密码（至少 8 位）" value={password} onChange={e => setPassword(e.target.value)}
            className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <button type="submit" disabled={busy}
            className="w-full rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
            {busy ? '提交中…' : '注册'}
          </button>
        </div>
        <p className="mt-6 text-center text-[13px] text-ink-500">
          已有账号? <Link to="/login" className="font-600 text-blue-600 hover:underline">登录</Link>
        </p>
      </form>
    </div>
  )
}
```

- [ ] **Step 2: 写 Forgot.jsx**

Create `src/pages/Forgot.jsx`:
```javascript
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { authApi } from '../auth/api.js'

export default function Forgot() {
  const [email, setEmail] = useState('')
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    try { const r = await authApi.forgot(email); setMsg(r.message) }
    catch (e2) { setMsg(e2.message) } finally { setBusy(false) }
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-6 py-12">
      <form onSubmit={submit} className="w-full max-w-sm">
        <h1 className="font-display text-[28px] font-800 text-ink-900">找回密码</h1>
        {msg && <p className="mt-4 rounded-lg bg-blue-50 px-3 py-2 text-[13px] text-blue-700">{msg}</p>}
        <div className="mt-8 space-y-4">
          <input type="email" required placeholder="注册邮箱" value={email} onChange={e => setEmail(e.target.value)}
            className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <button type="submit" disabled={busy}
            className="w-full rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
            {busy ? '发送中…' : '发送重置邮件'}
          </button>
        </div>
        <p className="mt-6 text-center text-[13px]"><Link to="/login" className="text-blue-600 hover:underline">返回登录</Link></p>
      </form>
    </div>
  )
}
```

- [ ] **Step 3: 写 Reset.jsx**

Create `src/pages/Reset.jsx`:
```javascript
import { useState } from 'react'
import { useSearchParams, useNavigate, Link } from 'react-router-dom'
import { authApi } from '../auth/api.js'

export default function Reset() {
  const [params] = useSearchParams()
  const token = params.get('token') || ''
  const navigate = useNavigate()
  const [password, setPassword] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault()
    setErr(''); setBusy(true)
    try { await authApi.reset(token, password); navigate('/login') }
    catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }

  if (!token) return <div className="flex min-h-screen items-center justify-center text-ink-500">链接无效。<Link to="/forgot" className="ml-1 text-blue-600">重新申请</Link></div>

  return (
    <div className="flex min-h-screen items-center justify-center px-6 py-12">
      <form onSubmit={submit} className="w-full max-w-sm">
        <h1 className="font-display text-[28px] font-800 text-ink-900">设置新密码</h1>
        {err && <p className="mt-4 rounded-lg bg-red-50 px-3 py-2 text-[13px] text-red-600">{err}</p>}
        <div className="mt-8 space-y-4">
          <input type="password" required placeholder="新密码（至少 8 位）" value={password} onChange={e => setPassword(e.target.value)}
            className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <button type="submit" disabled={busy}
            className="w-full rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
            {busy ? '提交中…' : '重置密码'}
          </button>
        </div>
      </form>
    </div>
  )
}
```

- [ ] **Step 4: 写 Verify.jsx**

Create `src/pages/Verify.jsx`:
```javascript
import { useEffect, useState } from 'react'
import { useSearchParams, Link } from 'react-router-dom'
import { authApi } from '../auth/api.js'

export default function Verify() {
  const [params] = useSearchParams()
  const [state, setState] = useState('verifying')  // verifying | ok | fail
  const [msg, setMsg] = useState('')

  useEffect(() => {
    const token = params.get('token')
    if (!token) { setState('fail'); setMsg('链接无效'); return }
    authApi.verify(token)
      .then(r => { setState('ok'); setMsg(r.message) })
      .catch(e => { setState('fail'); setMsg(e.message) })
  }, [params])

  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 text-center">
      {state === 'verifying' && <p className="text-ink-500">验证中…</p>}
      {state === 'ok' && <><p className="text-[18px] font-700 text-ink-900">{msg}</p><Link to="/login" className="rounded-xl bg-blue-500 px-6 py-3 text-white">去登录</Link></>}
      {state === 'fail' && <><p className="text-[18px] font-700 text-red-600">{msg}</p><Link to="/register" className="text-blue-600 hover:underline">重新注册</Link></>}
    </div>
  )
}
```

- [ ] **Step 5: 提交**

```bash
git add src/pages/Register.jsx src/pages/Forgot.jsx src/pages/Reset.jsx src/pages/Verify.jsx
git commit -m "feat(auth): 注册/找回/重置/验证 四个页面"
```

---

## Task 13: 路由守卫 + 注册新路由 + 包 AuthProvider

**Files:**
- Create: `src/components/RequireAuth.jsx`
- Modify: `src/App.jsx`

- [ ] **Step 1: 写 RequireAuth.jsx**

Create `src/components/RequireAuth.jsx`:
```javascript
import { Navigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext.jsx'

export default function RequireAuth({ children }) {
  const { user, loading } = useAuth()
  if (loading) return <div className="flex min-h-screen items-center justify-center text-ink-400">加载中…</div>
  if (!user) return <Navigate to="/login" replace />
  return children
}
```

- [ ] **Step 2: 读现有 App.jsx 看路由写法**

Run: 查看 `src/App.jsx` 现有路由结构（router 用法、`/research` 怎么注册的）。
按其现有 `react-router-dom` 写法，做下面三处改动（保持其余不变）：

- [ ] **Step 3: 改 App.jsx**

Edit `src/App.jsx`：
1. 顶部加 import：
```javascript
import { AuthProvider } from './auth/AuthContext.jsx'
import RequireAuth from './components/RequireAuth.jsx'
import Register from './pages/Register.jsx'
import Forgot from './pages/Forgot.jsx'
import Reset from './pages/Reset.jsx'
import Verify from './pages/Verify.jsx'
```
2. 用 `<AuthProvider>` 包住最外层路由容器（在 `<BrowserRouter>`/`<Routes>` 外层包一层）。
3. 新增路由，并把 `/research` 用守卫包起来：
```jsx
<Route path="/register" element={<Register />} />
<Route path="/forgot" element={<Forgot />} />
<Route path="/reset" element={<Reset />} />
<Route path="/verify" element={<Verify />} />
<Route path="/research" element={<RequireAuth><Research /></RequireAuth>} />
```
（`/login` 路由若已存在保持不变；`Research` 的 import 已存在。）

- [ ] **Step 4: 启前后端，手动验证守卫**

Run（两个后台）:
`cd "D:\market pilot\collector" && python -m uvicorn api.app:app --port 8001`
`cd "D:\market pilot" && npm run dev`
浏览器开 `localhost:5173/research` → 应被重定向到 `/login`。

- [ ] **Step 5: 提交**

```bash
git add src/components/RequireAuth.jsx src/App.jsx
git commit -m "feat(auth): 路由守卫 + 注册 auth 路由 + AuthProvider"
```

---

## Task 14: Research 调用带 Cookie + 端到端验证

**Files:**
- Modify: `src/pages/Research.jsx`（仅确认/调整 fetch 带 `credentials:'include'` 与 API base）

- [ ] **Step 1: 检查 Research.jsx 的 fetch 调用**

Run: 在 `src/pages/Research.jsx` 找 `fetch(`/`/api/run`/`/api/job` 调用处。
确保：①请求指向 `http://localhost:8001`（或 `import.meta.env.VITE_API_BASE`）而非旧的 8000；②带 `credentials: 'include'`。
若原本写死 `http://localhost:8000`，改为复用 `src/auth/api.js` 的 BASE 常量或 `VITE_API_BASE`。

- [ ] **Step 2: 端到端手动验证（沿用 handoff §6.9：用 DOM 验，不靠截图）**

完整走一遍（前后端已起）：
1. `/register` 注册 `me@gmail.com` → 看 uvicorn 控制台拿验证链接 → 浏览器打开该 `/verify?token=...` → 显示验证成功。
2. `/login` 登录 → 跳 `/research`。
3. 提一个域内 query（如"大家对特斯拉的真实反响"）→ 报告正常出。
4. 刷新页面仍登录（session cookie 生效）。
5. 退出登录 → 再访问 `/research` 跳回 `/login`。

Expected: 全部通过。任一步失败按 systematic-debugging 排查。

- [ ] **Step 3: 提交（若有改动）**

```bash
git add src/pages/Research.jsx
git commit -m "feat(auth): Research 请求带 cookie 指向 8001"
```

---

## Task 15: 部署配置（systemd + nginx + DNS 文档）

**Files:**
- Create: `deploy/marketpilot-api.service`
- Modify: `deploy/nginx-marketpilot.conf`
- Modify: `deploy/DEPLOY.md`

- [ ] **Step 1: 写 systemd unit（仿现有 marketpilot.service）**

Create `deploy/marketpilot-api.service`:
```ini
[Unit]
Description=Market Pilot API (FastAPI auth + product)
After=network.target

[Service]
WorkingDirectory=/path/to/market-pilot/collector
Environment=COOKIE_SECURE=1
Environment=FRONTEND_BASE=https://marketpilot.worldon.ai
Environment=CORS_ORIGINS=https://marketpilot.worldon.ai
Environment=RESEND_API_KEY=__set_on_server__
ExecStart=/usr/bin/python3 -m uvicorn api.app:app --host 127.0.0.1 --port 8001
Restart=always

[Install]
WantedBy=multi-user.target
```
（`WorkingDirectory` 与真实路径对齐 `marketpilot.service` 里的值。）

- [ ] **Step 2: nginx 增 /api 反代到 8001**

Edit `deploy/nginx-marketpilot.conf`，在 server 块内加（置于静态资源 location 之前）：
```nginx
location /api/ {
    proxy_pass http://127.0.0.1:8001;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```
（注意：原 `serve.py` 看板路径 /gov* 保持其原反代不变；只有 /api/ 指向 8001。）

- [ ] **Step 3: 在 DEPLOY.md 补上线步骤**

Edit `deploy/DEPLOY.md`，追加一节"邮箱登录服务上线"：
```markdown
## 邮箱登录 API（FastAPI, 8001）
1. 服务器装依赖：`pip install -r collector/requirements.txt`
2. 配 Resend：在服务器 `collector/resend_key.txt` 放 API Key（勿进 git）；或写进 service 的 RESEND_API_KEY。
3. DNS：在 Spaceship 给 marketpilot.worldon.ai 配 Resend 提供的 SPF/DKIM/DMARC 记录。
4. 装服务：`cp deploy/marketpilot-api.service /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now marketpilot-api`
5. nginx：合入 /api/ location，`nginx -t && systemctl reload nginx`
6. 验证：`curl https://marketpilot.worldon.ai/api/health` → {"ok":true}
```

- [ ] **Step 4: 提交**

```bash
git add deploy/marketpilot-api.service deploy/nginx-marketpilot.conf deploy/DEPLOY.md
git commit -m "feat(auth): 部署配置（FastAPI systemd + nginx /api 反代 + DEPLOY 文档）"
```

---

## Task 16: 收尾 — mp.db 改名（待 SQLiteStudio 释放文件）

**Files:**
- Rename: `collector/mp.db` → `collector/early_test.db`
- Modify: `collector/fetch_images.py:15`, `collector/view.py`, `collector/xhs_pipeline.py:259`

- [ ] **Step 1: 确认文件未被占用**

Run: `python -c "open(r'D:\market pilot\collector\mp.db','r+b').close(); print('free')"`
Expected: `free`（若报错说明 SQLiteStudio/其他程序仍开着该库，先关掉再继续）

- [ ] **Step 2: 改名**

Run: `cd "D:\market pilot\collector" && mv mp.db early_test.db`

- [ ] **Step 3: 更新 3 处引用**

Edit `collector/fetch_images.py:15`：`DB = "mp.db"` → `DB = "early_test.db"`
Edit `collector/xhs_pipeline.py:259`：`def __init__(self, path="mp.db"):` → `path="early_test.db"`
Edit `collector/view.py`：把读取 `mp.db` 的路径改为 `early_test.db`（注释里的"mp.db"可一并改，非必须）。

- [ ] **Step 4: 验证引用无残留**

Run: `grep -rn "mp.db" collector/*.py`
Expected: 无输出（或仅注释）。

- [ ] **Step 5: 提交**

```bash
git add collector/fetch_images.py collector/xhs_pipeline.py collector/view.py
git commit -m "chore: mp.db 改名 early_test.db + 更新引用"
```
（注：`early_test.db` 本体若在 .gitignore 的 `*.db` 范围内则不入库，仅提交代码引用改动。）

---

## 自检备注（写计划时已核对）

- **spec 覆盖**：注册/验证/登录/登出/me/找回/重置（Task 6-7）、鉴权(Task 5)、报告落库+查询(Task 8)、独立 app.db 四表(Task 1)、Resend 可替换(Task 3)、前端五页+守卫(Task 10-13)、部署(Task 15)、mp.db 改名(Task 16) —— 均有对应 Task。
- **本期不动前端 UI 文案**：Task 11 Step 1 已注明保留演示文案，只换交互。
- **不碰 tesla.db**：所有 DB 操作走 `api/db.py` 的 `app.db`，产品接口只读 `gov3_run`（其内部读 tesla.db，本计划不改）。
- **测试隔离**：test_auth.py 用临时 `APP_DB` + 打桩 `gate.route`/`gov3_run.run_with_progress`/`mailer.set_sender`，不真发信、不真调 LLM、不污染真库。
