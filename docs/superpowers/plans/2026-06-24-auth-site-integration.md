# 登录态融入站壳 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让营销站导航栏感知登录态（未登录显登录按钮 / 已登录显头像下拉），新建只含真实字段的 /settings 设置页，把 /account 改成纯历史记录页。

**Architecture:** 纯增量改动，沿用现有 React + FastAPI 结构。前端 NavBar 接入 `useAuth()` 分支显示；头像下拉抽成独立 `UserMenu.jsx`；新建 `Settings.jsx`（RequireAuth 守卫）；`Account.jsx` 剥成历史记录页。后端 `/api/auth/me` 增返 `created_at`，新增 `/api/auth/change-password`（登录态 + 当前密码校验，改后踢全部会话）。

**Tech Stack:** React + react-router-dom + Tailwind(Digital Blue) · FastAPI + sqlite3 · 测试沿用 `collector/test_auth.py` 的 `check()` 断言风格（`python test_auth.py`）+ 浏览器端到端手验。

---

## 文件结构

| 文件 | 改动 | 职责 |
|---|---|---|
| `collector/api/models.py` | 改 | 加 `ChangePasswordIn` |
| `collector/api/auth.py` | 改 | `/me` 增返 created_at；加 `/change-password` |
| `collector/test_auth.py` | 改 | me-created_at + change-password 测试 |
| `src/auth/api.js` | 改 | 加 `changePassword` 方法 |
| `src/components/UserMenu.jsx` | 新 | 头像 + 下拉菜单（开合/点外关闭） |
| `src/components/NavBar.jsx` | 改 | 删帮助按钮；接 useAuth；登录按钮 / UserMenu |
| `src/pages/Settings.jsx` | 新 | 设置页（个人资料 + 修改密码） |
| `src/App.jsx` | 改 | 注册 `/settings`（RequireAuth） |
| `src/pages/Account.jsx` | 改 | 剥成纯历史记录页 |

**约定**：后端从 `D:\market pilot\collector` 跑；前端从 `D:\market pilot` 跑。分支 `feat/email-auth`。测试用临时 `APP_DB`（test_auth.py 顶部已设置），不碰真库。当前 `test_auth.py` 共 47 个 check 全绿——新增 check 后以"全部 PASS、0 FAIL"为准，不要纠结总数。

---

## Task 1: 后端 /me 增 created_at + /change-password

**Files:**
- Modify: `collector/api/models.py`
- Modify: `collector/api/auth.py`
- Test: `collector/test_auth.py`

- [ ] **Step 1: 加 ChangePasswordIn 模型**

Edit `collector/api/models.py`，在文件末尾追加：
```python
class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: constr(min_length=8)
```
（`BaseModel`、`constr` 已在文件顶部 import，无需改 import。）

- [ ] **Step 2: /me 返回体增加 created_at**

Edit `collector/api/auth.py`，把现有 `me` 路由的 return 改为带 created_at：
```python
@router.get("/me")
def me(user=Depends(current_user)):
    return {"email": user["email"], "is_verified": bool(user["is_verified"]), "created_at": user["created_at"]}
```
（`user` 是 `app_users` 行，含 `created_at` 列。）

- [ ] **Step 3: 加 /change-password 路由**

Edit `collector/api/auth.py`，在文件末尾追加：
```python
@router.post("/change-password")
def change_password(body: models.ChangePasswordIn, user=Depends(current_user)):
    if not sec.verify_password(body.current_password, user["password_hash"]):
        raise HTTPException(status_code=400, detail="当前密码错误")
    db.update_password(user["id"], sec.hash_password(body.new_password))
    db.delete_user_sessions(user["id"])  # 改密后踢掉所有会话（含当前）
    return {"ok": True, "message": "密码已修改，请重新登录"}
```
（`models`、`sec`、`db`、`current_user`、`HTTPException` 均已在 auth.py 顶部 import。`current_user` 返回的行含 `password_hash` 列。）

- [ ] **Step 4: 加测试（插入到 test_auth.py 的 `def _summary()` 之前）**

Edit `collector/test_auth.py`，在 `def _summary()` 上方追加：
```python
# ---- /me 含 created_at ----
import api.ratelimit as _rl
_rl.reset()
client.post("/api/auth/login", json={"email": "u@test.com", "password": "newpass1234"})
_me = client.get("/api/auth/me").json()
check("me 返回含 created_at", "created_at" in _me and bool(_me["created_at"]), True)

# ---- change-password ----
# 未登录 401
_fresh = TestClient(app_mod.app)
_r = _fresh.post("/api/auth/change-password", json={"current_password": "newpass1234", "new_password": "changed12345"})
check("未登录改密 401", _r.status_code, 401)
# 当前密码错 400
_r = client.post("/api/auth/change-password", json={"current_password": "WRONGpw", "new_password": "changed12345"})
check("当前密码错改密 400", _r.status_code, 400)
# 正确改密成功
_r = client.post("/api/auth/change-password", json={"current_password": "newpass1234", "new_password": "changed12345"})
check("正确改密成功", _r.status_code, 200)
# 改后旧会话失效（同一 client 的 cookie 已被踢）
check("改密后旧会话失效(me 401)", client.get("/api/auth/me").status_code, 401)
# 新密码可登录
_rl.reset()
check("新密码可登录", client.post("/api/auth/login", json={"email": "u@test.com", "password": "changed12345"}).status_code, 200)
```
> 注：`u@test.com` 在前面的测试块里已注册并验证；这里用它最近一次的密码 `newpass1234`（Task7 找回密码测试把它改成了 `newpass1234`）。`_rl.reset()` 清限流计数，避免前面的登录调用触发 429。

- [ ] **Step 5: 跑测试**

Run: `cd "D:\market pilot\collector" && python test_auth.py`
Expected: 全部 PASS，0 FAIL（总数从 47 增至 53）。

- [ ] **Step 6: 提交**

```bash
git add collector/api/models.py collector/api/auth.py collector/test_auth.py
git commit -m "feat(auth): /me 增返 created_at + /change-password（登录态改密踢会话）"
```

---

## Task 2: 前端 api.js 加 changePassword

**Files:**
- Modify: `src/auth/api.js`

- [ ] **Step 1: 加方法**

Edit `src/auth/api.js`，在 `authApi` 对象内（`report` 那一行之后）追加：
```javascript
  changePassword: (current_password, new_password) =>
    call('/api/auth/change-password', { method: 'POST', body: JSON.stringify({ current_password, new_password }) }),
```

- [ ] **Step 2: 提交**

```bash
git add src/auth/api.js
git commit -m "feat(auth): api.js 加 changePassword"
```

---

## Task 3: UserMenu 组件（头像 + 下拉）

**Files:**
- Create: `src/components/UserMenu.jsx`

- [ ] **Step 1: 写 UserMenu.jsx**

Create `src/components/UserMenu.jsx`:
```javascript
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext.jsx'

export default function UserMenu() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const ref = useRef(null)

  useEffect(() => {
    function onDocClick(e) {
      if (ref.current && !ref.current.contains(e.target)) setOpen(false)
    }
    document.addEventListener('click', onDocClick)
    return () => document.removeEventListener('click', onDocClick)
  }, [])

  if (!user) return null
  const initial = (user.email?.[0] || '?').toUpperCase()

  async function handleLogout() {
    setOpen(false)
    await logout()
    navigate('/')
  }

  return (
    <div
      ref={ref}
      className="relative"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      <button
        onClick={() => setOpen((v) => !v)}
        className="grid h-9 w-9 place-items-center rounded-full bg-ink-900 text-[14px] font-700 text-white"
        aria-label="账户菜单"
      >
        {initial}
      </button>

      {open && (
        <div className="absolute right-0 top-11 w-56 overflow-hidden rounded-2xl border border-ink-200 bg-surface shadow-lg">
          <div className="px-4 py-3 text-[13px] text-ink-500 break-all border-b border-ink-100">{user.email}</div>
          <button onClick={() => { setOpen(false); navigate('/account') }} className="block w-full px-4 py-2.5 text-left text-[14px] text-ink-700 hover:bg-ink-50">历史记录</button>
          <button onClick={() => { setOpen(false); navigate('/settings') }} className="block w-full px-4 py-2.5 text-left text-[14px] text-ink-700 hover:bg-ink-50">设置</button>
          <button onClick={handleLogout} className="block w-full border-t border-ink-100 px-4 py-2.5 text-left text-[14px] text-ink-700 hover:bg-ink-50">退出登录</button>
        </div>
      )}
    </div>
  )
}
```

- [ ] **Step 2: 提交**

```bash
git add src/components/UserMenu.jsx
git commit -m "feat(auth): UserMenu 头像下拉组件"
```

---

## Task 4: NavBar 接入登录态

**Files:**
- Modify: `src/components/NavBar.jsx`

- [ ] **Step 1: 改 NavBar.jsx**

Replace the entire contents of `src/components/NavBar.jsx` with:
```javascript
import { Link, NavLink } from 'react-router-dom'
import Logo from './Logo.jsx'
import { IconMenu, IconChevronDown } from './Icons.jsx'
import { useAuth } from '../auth/AuthContext.jsx'
import UserMenu from './UserMenu.jsx'

const NAV = [
  { to: '/tech', label: '技术原理' },
  { to: '/solutions', label: '解决方案', caret: true },
]

export default function NavBar() {
  const { user, loading } = useAuth()
  return (
    <header className="sticky top-0 z-40 border-b border-ink-200/70 bg-canvas/80 backdrop-blur-xl">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-5 sm:px-8">
        <div className="flex items-center gap-9">
          <Logo />
          <nav className="hidden items-center gap-1 md:flex">
            {NAV.map((n) => (
              <NavLink
                key={n.to}
                to={n.to}
                className={({ isActive }) =>
                  `inline-flex items-center gap-1 rounded-full px-3.5 py-2 text-[14px] font-500 transition-colors ${
                    isActive ? 'text-blue-600' : 'text-ink-600 hover:text-ink-900'
                  }`
                }
              >
                {n.label}
                {n.caret && <IconChevronDown className="text-ink-400" />}
              </NavLink>
            ))}
          </nav>
        </div>

        <div className="flex items-center gap-2">
          {!loading && !user && (
            <Link
              to="/login"
              className="hidden items-center gap-1 rounded-full px-3.5 py-2 text-[14px] font-600 text-ink-700 transition-colors hover:text-ink-900 sm:inline-flex"
            >
              <span aria-hidden>→]</span> 登录
            </Link>
          )}
          <Link
            to="/research"
            className="rounded-full bg-ink-900 px-4 py-2 text-[14px] font-600 text-white transition-transform hover:-translate-y-0.5"
          >
            开始研究
          </Link>
          {!loading && user && <UserMenu />}
          <button className="grid h-9 w-9 place-items-center rounded-full text-ink-600 hover:bg-ink-100 md:hidden">
            <IconMenu />
          </button>
        </div>
      </div>
    </header>
  )
}
```
> 改动点：移除 `IconHelp` import 及帮助按钮；引入 `useAuth`/`UserMenu`；未登录显「登录」、已登录显头像。`loading` 时两者都不渲染，避免闪烁。

- [ ] **Step 2: 构建验证**

Run: `cd "D:\market pilot" && npm run build`
Expected: 构建成功，无 import/语法错误（特别确认 `IconHelp` 不再被引用而报错——若 Icons.jsx 仍导出它没关系，只是 NavBar 不再 import）。

- [ ] **Step 3: 提交**

```bash
git add src/components/NavBar.jsx
git commit -m "feat(auth): 导航栏感知登录态（登录按钮/头像下拉，删帮助）"
```

---

## Task 5: 设置页 /settings

**Files:**
- Create: `src/pages/Settings.jsx`
- Modify: `src/App.jsx`

- [ ] **Step 1: 写 Settings.jsx**

Create `src/pages/Settings.jsx`:
```javascript
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext.jsx'
import { authApi } from '../auth/api.js'

function fmtTime(ts) {
  if (!ts) return '—'
  const d = new Date(ts)
  if (isNaN(d)) return ts
  return d.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export default function Settings() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  const [cur, setCur] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  async function submitPw(e) {
    e.preventDefault()
    setErr('')
    if (next !== confirm) { setErr('两次输入的新密码不一致'); return }
    setBusy(true)
    try {
      await authApi.changePassword(cur, next)
      await logout()
      navigate('/login')
    } catch (e2) {
      setErr(e2.message || '修改失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto max-w-4xl px-5 py-12 sm:px-8">
      <h1 className="font-display text-[28px] font-800 tracking-tight text-ink-900">设置</h1>
      <p className="mt-1 text-[14px] text-ink-500">管理你的账号和偏好设置</p>

      {/* 个人资料 */}
      <div className="mt-8 rounded-3xl border border-ink-200 bg-surface p-6">
        <div className="text-[15px] font-700 text-ink-800">个人资料</div>
        <p className="mt-0.5 text-[13px] text-ink-500">你的账号详情和验证状态</p>

        <div className="mt-5">
          <div className="text-[13px] text-ink-500">邮箱地址</div>
          <div className="mt-1 rounded-xl border border-ink-200 px-4 py-3 text-[14px] text-ink-800">{user?.email}</div>
        </div>

        <div className="mt-4 flex items-center justify-between rounded-xl border border-ink-100 bg-ink-50/50 px-4 py-3">
          <div>
            <div className="text-[14px] font-600 text-ink-800">邮箱验证</div>
            <div className="text-[12.5px] text-ink-500">{user?.is_verified ? '你的邮箱已验证' : '你的邮箱尚未验证'}</div>
          </div>
          {user?.is_verified
            ? <span className="rounded-full bg-blue-100 px-2.5 py-1 text-[12px] font-700 text-blue-700">已验证</span>
            : <span className="rounded-full bg-ink-200 px-2.5 py-1 text-[12px] font-700 text-ink-600">未验证</span>}
        </div>

        <div className="mt-4">
          <div className="text-[13px] text-ink-500">注册日期</div>
          <div className="mt-1 rounded-xl border border-ink-200 px-4 py-3 text-[14px] text-ink-800">{fmtTime(user?.created_at)}</div>
        </div>
      </div>

      {/* 修改密码 */}
      <form onSubmit={submitPw} className="mt-6 rounded-3xl border border-ink-200 bg-surface p-6">
        <div className="text-[15px] font-700 text-ink-800">修改密码</div>
        {err && <p className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-[13px] text-red-600">{err}</p>}
        <div className="mt-4 space-y-3">
          <input type="password" required placeholder="当前密码" value={cur} onChange={(e) => setCur(e.target.value)}
            className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <input type="password" required placeholder="新密码（至少 8 位）" value={next} onChange={(e) => setNext(e.target.value)}
            className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <input type="password" required placeholder="确认新密码" value={confirm} onChange={(e) => setConfirm(e.target.value)}
            className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <button type="submit" disabled={busy}
            className="rounded-xl bg-blue-500 px-5 py-3 text-[14px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
            {busy ? '提交中…' : '修改密码'}
          </button>
        </div>
      </form>
    </div>
  )
}
```

- [ ] **Step 2: 注册 /settings 路由（守卫）**

Edit `src/App.jsx`：
1. 顶部加 import：`import Settings from './pages/Settings.jsx'`
2. 在 `/account` 路由附近，按 `/research` 同样的守卫写法加：
```jsx
<Route path="/settings" element={<RequireAuth><Settings /></RequireAuth>} />
```
（`RequireAuth` 已在 App.jsx import 过。）

- [ ] **Step 3: 构建验证**

Run: `cd "D:\market pilot" && npm run build`
Expected: 构建成功无错误。

- [ ] **Step 4: 提交**

```bash
git add src/pages/Settings.jsx src/App.jsx
git commit -m "feat(auth): 设置页（真实个人资料 + 修改密码）+ /settings 守卫路由"
```

---

## Task 6: Account 改造为纯历史记录页

**Files:**
- Modify: `src/pages/Account.jsx`

- [ ] **Step 1: 移除账号信息块与登出按钮，改标题**

Edit `src/pages/Account.jsx`：

1. 删除不再需要的 import 与逻辑——把 `import { useAuth } from '../auth/AuthContext.jsx'` 删除；把 `const { user, logout } = useAuth()` 删除；把 `handleLogout` 函数整段删除；`useNavigate`/`navigate` 若在删除 handleLogout 后不再被使用则一并删除其 import 和声明（确认文件内无其他 `navigate(` 调用后再删）。

2. 把顶部标题区（现在的 `<div className="flex items-start justify-between gap-4">...</div>` 整块，含账户中心标题、`{user?.email}`、登出按钮）替换为：
```jsx
      <div>
        <h1 className="font-display text-[28px] font-800 tracking-tight text-ink-900">历史记录</h1>
        <p className="mt-1 text-[14px] text-ink-500">你发起过的研究报告</p>
      </div>
```

3. 卡片内那行 `我的历史报告` 标题保持或改为 `报告列表` 均可；其余（列表、空状态、详情渲染 `<Result data={detail.report} />`）**全部保留不动**。

- [ ] **Step 2: 构建验证**

Run: `cd "D:\market pilot" && npm run build`
Expected: 构建成功；确认没有遗留对 `useAuth`/`logout`/`user` 的引用导致报错（若有则一并清理）。

- [ ] **Step 3: 提交**

```bash
git add src/pages/Account.jsx
git commit -m "feat(auth): /account 改造为纯历史记录页（账号信息移至设置/导航）"
```

---

## Task 7: 端到端验证

**Files:** 无（验证步骤）

- [ ] **Step 1: 起前后端**

后端（若未运行）：`cd "D:\market pilot\collector" && python -m uvicorn api.app:app --port 8001`
前端：用 preview 启动 `market-pilot`（端口 5173），或 `cd "D:\market pilot" && npm run dev`。

- [ ] **Step 2: 未登录态导航栏（用 DOM 验，不靠截图）**

打开 `http://localhost:5173/`（确保未登录）。验证导航栏右侧出现「登录」按钮、无「帮助」问号、`开始研究` 仍在、无头像。点「登录」应到 `/login`。

- [ ] **Step 3: 已登录态导航栏 + 下拉**

用已验证账号登录（`testui@gmail.com` / `pw12345678`，或新注册并取控制台验证链接）。回到 `/` → 导航栏右侧出现头像（首字母）。悬停/点击 → 下拉含：邮箱、历史记录、设置、退出登录。

- [ ] **Step 4: 设置页**

点下拉「设置」→ `/settings`。验证显示真实邮箱、「已验证」蓝徽章、注册日期（非空）。无角色/企业/付费等假字段。

- [ ] **Step 5: 修改密码**

在设置页用错误的当前密码提交 → 显示「当前密码错误」。用正确当前密码 + 新密码（两次一致）提交 → 跳 `/login`；用新密码可重新登录；用旧密码登录失败。

- [ ] **Step 6: 历史记录页 + 退出**

点下拉「历史记录」→ `/account`，标题为「历史记录」，无账号信息块/登出按钮，报告列表与点开详情正常。点下拉「退出登录」→ 回 `/` 且导航栏恢复「登录」按钮。

- [ ] **Step 7: 记录验证结果**

把第 2–6 步的通过情况如实汇报。任一失败按 systematic-debugging 排查后再标完成。

---

## 自检备注（写计划时已核对）

- **spec 覆盖**：导航栏两态+删帮助(Task4)、UserMenu 下拉(Task3)、/settings 真实字段+改密(Task5/Task1)、/account 改历史(Task6)、/me 增 created_at + change-password(Task1)、api.js(Task2)、端到端(Task7) —— 全覆盖。
- **不编造**：设置页只放 email/验证状态/注册日期；无角色/企业/付费/推荐/奖励字段或 tab。
- **类型一致**：后端 `change_password` 用 `models.ChangePasswordIn`(current_password/new_password)，前端 `changePassword(current_password, new_password)` 与之对应；`/me` 增 `created_at` 被 Settings 的 `user?.created_at` 消费。
- **不碰 tesla.db**：仅改 auth/me 与新增 change-password，走 app.db 既有 db 函数（update_password/delete_user_sessions 已存在）。
- **测试隔离**：沿用 test_auth.py 临时 APP_DB + 打桩；新增块先 `ratelimit.reset()` 防 429。
