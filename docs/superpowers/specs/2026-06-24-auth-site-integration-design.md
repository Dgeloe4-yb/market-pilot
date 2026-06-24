# 登录态融入站壳 + 设置页 + 历史记录 设计 (spec)

> 日期：2026-06-24 · 状态：待用户复核
> 接续「邮箱登录」功能（已完成）。本期把登录态融进产品站壳：导航栏感知登录、新建设置页、把 /account 改成纯历史记录页。

---

## 1. 目标与范围

**要做：**
- 营销站导航栏（`NavBar.jsx`，Home / 技术原理 / 解决方案三页共享）感知登录态：
  - 删除现有「帮助」小问号按钮。
  - **未登录**：`开始研究` 按钮左侧显示 `[→ 登录]`（→ /login）。
  - **已登录**：`开始研究` 按钮右侧显示**头像**（邮箱首字母大写），悬停/点击下拉菜单：邮箱地址 · 历史记录 · 设置 · 退出登录。
- 新建 `/settings` 设置页：Digital Blue 卡片布局，**只展示真实字段**（邮箱、验证状态、注册日期）+ 真实可用的「修改密码」。
- 把 `/account` 改造成「用户历史记录」页：剥掉账号信息，只保留报告列表 + 详情。
- 后端：`/api/auth/me` 增返 `created_at`；新增 `/api/auth/change-password`。

**不做（YAGNI / 守"不编"）：**
- 不做角色/套餐(Paid)/企业用户/商户账号/首次购买/账号状态等**我们没有的字段**——照搬即编造。
- 不做"推荐""奖励里程碑"等 tab（无对应功能）。
- 不做 Home/Solutions/Tech 页**正文内容**的迁移（仍是另一条待办 handoff §8，与本期解耦）。本期只动这些页共享的导航栏。
- 移动端只做不破坏（现有 NavBar 移动菜单按钮保留），不为登录态做移动端专属交互（MVP 只网页）。

**成功判据：**
1. 未登录访问 Home → 导航栏显示「登录」按钮；点击进 /login。
2. 登录后访问 Home → 导航栏显示头像；悬停出下拉，含邮箱、历史记录、设置、退出登录。
3. 退出登录 → 回首页且导航栏恢复「登录」按钮。
4. /settings 显示真实的邮箱/验证状态/注册日期；「修改密码」用当前密码可成功改新密码，改后旧会话失效。
5. /account 只显示历史报告列表与详情，无账号信息。
6. 后端 `change-password` 有测试覆盖（正确/当前密码错/未登录）。

---

## 2. 架构与文件

沿用现有结构。涉及文件：

| 文件 | 改动 |
|---|---|
| `src/components/NavBar.jsx` | 接入 `useAuth()`；删帮助按钮；加登录按钮 / 头像下拉 |
| `src/components/UserMenu.jsx`（新） | 头像 + 下拉菜单组件（封装悬停/点击/点外关闭逻辑） |
| `src/pages/Settings.jsx`（新） | 设置页（个人资料 + 修改密码） |
| `src/pages/Account.jsx` | 改造为纯历史记录（移除账号信息块） |
| `src/auth/api.js` | 加 `changePassword(current, next)` 方法 |
| `src/App.jsx` | 注册 `/settings` 路由（RequireAuth 守卫） |
| `collector/api/auth.py` | `/me` 增返 created_at；新增 `/change-password` |
| `collector/api/models.py` | 新增 `ChangePasswordIn` 模型 |
| `collector/test_auth.py` | 加 change-password + me-created_at 测试 |

**组件边界**：把头像下拉单独抽成 `UserMenu.jsx`，让 `NavBar` 只负责"未登录显示登录按钮 / 已登录挂 UserMenu"的分支，下拉的开合/点外关闭等细节封装在 UserMenu 内部，互不耦合。

---

## 3. 导航栏行为（NavBar.jsx）

```
未登录:  [Logo] [技术原理] [解决方案]          ………  [→ 登录]  [开始研究]
已登录:  [Logo] [技术原理] [解决方案]          ………  [开始研究]  (D▾)
```

- 用 `useAuth()` 取 `{ user, loading, logout }`。
- `loading` 时右侧不闪烁：登录区先占位（什么都不显示或显示骨架），`loading` 结束再决定显示登录按钮还是头像。
- **登录按钮**：幽灵风格（无填充、ink 文字 + 箭头图标），`<Link to="/login">`。
- **头像（已登录）**：圆形，深色底（ink-900）+ 白色首字母（`user.email[0].toUpperCase()`）。
- `开始研究` 保持 `<Link to="/research">` 不变。
- 删除 `IconHelp` 那个按钮及其 import（若 IconHelp 仅此处用，连带清理未用 import）。

## 4. 头像下拉（UserMenu.jsx）

- 触发：鼠标悬停展开 + 点击切换（兼容性），点击菜单外区域关闭（监听 document click）。
- 菜单内容（自上而下）：
  - **邮箱地址**（`user.email`，不可点，作信息展示）。
  - **历史记录** → `navigate('/account')`。
  - **设置** → `navigate('/settings')`。
  - 分隔线。
  - **退出登录** → `await logout()` 然后 `navigate('/')`。
- Digital Blue / ink 配色，圆角卡片 + 轻投影，仿图2 结构但不含 "Paid" 徽章。

## 5. 设置页（Settings.jsx，/settings，RequireAuth）

布局参考图一（标题"设置" + 副标题"管理您的账号和偏好设置" + 个人资料卡），**配色 Digital Blue，无绿**。**不放顶部 tab**（无推荐/奖励功能）。

**个人资料卡**（只放真实字段）：
- 邮箱地址：`user.email`。
- 邮箱验证状态：`user.is_verified` → 蓝色「已验证」徽章（未验证则灰色「未验证」）。
- 注册日期：`user.created_at`（来自 /me，格式化为 `YYYY-MM-DD HH:mm`）。

**修改密码卡**：
- 三个输入：当前密码、新密码（≥8）、确认新密码（前端校验两次一致）。
- 提交调 `authApi.changePassword(current, next)` → 成功提示"密码已修改，请重新登录"，并因后端踢掉会话而需重新登录（前端可直接 `logout()` 跳 /login）。
- 失败（当前密码错）显示错误。

## 6. 历史记录页（Account.jsx 改造，/account，RequireAuth）

- **移除**账号信息块（邮箱展示、登出按钮——登出移到导航栏下拉）。
- **保留**：标题改为「历史记录」+ 副标题如"你发起过的研究报告"；报告列表（`authApi.reports()` → `.reports`）；点开详情用 `<Result data={detail.report} />`；空状态引导去 /research。
- 维持现有"正确解包 {reports:[...]}"的修复。

## 7. 后端改动（auth.py / models.py）

**`/api/auth/me`**：返回体增加 `created_at`：
```python
return {"email": user["email"], "is_verified": bool(user["is_verified"]), "created_at": user["created_at"]}
```

**新增 `/api/auth/change-password`**（登录态）：
- 模型 `ChangePasswordIn { current_password: str, new_password: constr(min_length=8) }`。
- 依赖 `current_user`；校验 `current_password` 与库中哈希匹配（不匹配 → 400「当前密码错误」）；
- `db.update_password(uid, hash(new))`；`db.delete_user_sessions(uid)`（踢掉所有会话，含当前）；返回 `{ok: True}`。
- 复用现有 `db.update_password` / `db.delete_user_sessions` / `security`。

## 8. 前端 api.js

加：
```javascript
changePassword: (current_password, new_password) =>
  call('/api/auth/change-password', { method: 'POST', body: JSON.stringify({ current_password, new_password }) }),
```

## 9. 测试

后端 `test_auth.py` 追加：
- `/me` 返回含 `created_at`。
- change-password：未登录 401；当前密码错 400；正确改密成功且改后旧 session 失效（用旧 cookie 调 /me → 401）、新密码可登录。

前端无独立单测（沿项目惯例），由实现期手动/浏览器端到端验证：导航栏两态、下拉、设置页字段、改密、历史记录页。

## 10. 安全/约束

- change-password 必须校验当前密码（防"借会话改密"）；改后踢全部会话。
- 设置页/历史记录页均 RequireAuth；created_at 不涉敏感。
- 守 Digital Blue 无绿；不编造任何账号字段。
- 退出登录清服务端会话 + cookie（复用现有 logout）。

## 11. 遗留/解耦

- Home/Solutions/Tech 正文 mock 迁移仍是独立待办（handoff §8），不在本期。
- mp.db→early_test.db 改名仍待 SQLiteStudio 释放。
- Resend key + DNS 为上线运维前置（另见 deploy 文档），与本期前端无关。
