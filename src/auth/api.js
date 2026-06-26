// 同源相对请求（与 Research.jsx 一致）：本地经 Vite 代理转发到 :8001，线上经 nginx 转发。
// 必须同源——session cookie 是 SameSite=Lax，跨域 fetch 不会携带。
const BASE = import.meta.env.VITE_API_BASE || ''

// 把后端错误归一成一句可读中文。FastAPI 校验失败时 detail 是数组对象，
// 直接 new Error 会显示 [object Object]，这里按情况转成主流文案。
function _errMsg(data, res) {
  const d = data && data.detail
  if (typeof d === 'string') return d                       // 后端给的明确话术，直接用
  if (Array.isArray(d) && d.length) {                       // 422 字段校验错误
    const loc = d[0] && d[0].loc
    const field = loc && loc[loc.length - 1]
    if (field === 'email') return '请输入有效的邮箱地址'
    if (field === 'password') return '密码格式不符合要求'
    return (d[0] && d[0].msg) || '输入格式不正确'
  }
  return res && res.status >= 500 ? '服务异常，请稍后重试' : '请求失败，请稍后重试'
}

async function call(path, opts = {}) {
  let res
  try {
    res = await fetch(BASE + path, {
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      ...opts,
    })
  } catch {
    throw new Error('网络连接失败，请检查后重试')
  }
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(_errMsg(data, res))
  return data
}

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
