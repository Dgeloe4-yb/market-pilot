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
