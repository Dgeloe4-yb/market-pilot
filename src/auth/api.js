// 同源相对请求（与 Research.jsx 一致）：本地经 Vite 代理转发到 :8001，线上经 nginx 转发。
// 必须同源——session cookie 是 SameSite=Lax，跨域 fetch 不会携带。
const BASE = import.meta.env.VITE_API_BASE || ''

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
  reports: () => call('/api/reports'),
  report: (id) => call('/api/reports/' + id),
  changePassword: (current_password, new_password) =>
    call('/api/auth/change-password', { method: 'POST', body: JSON.stringify({ current_password, new_password }) }),
}
