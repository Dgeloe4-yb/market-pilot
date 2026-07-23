const BASE = import.meta.env.VITE_API_BASE || ''

function _errMsg(data, res) {
  const d = data && data.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d) && d.length) {
    const loc = d[0] && d[0].loc
    const field = loc && loc[loc.length - 1]
    if (field === 'email') return 'Enter a valid email address'
    if (field === 'password') return 'Password does not meet the requirements'
    return (d[0] && d[0].msg) || 'Invalid input'
  }
  return res && res.status >= 500 ? 'Service unavailable. Please try again later.' : 'Request failed. Please try again.'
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
    throw new Error('Network connection failed. Please check your connection and try again.')
  }
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(_errMsg(data, res))
  return data
}

export const authApi = {
  register: (email, password, locale = 'en') => call('/api/auth/register', { method: 'POST', body: JSON.stringify({ email, password, locale }) }),
  login: (email, password, locale = 'en') => call('/api/auth/login', { method: 'POST', body: JSON.stringify({ email, password, locale }) }),
  sendCode: (email, purpose, locale = 'en') => call('/api/auth/send-code', { method: 'POST', body: JSON.stringify({ email, purpose, locale }) }),
  verifyCode: (email, code) => call('/api/auth/verify-code', { method: 'POST', body: JSON.stringify({ email, code }) }),
  reset: (email, code, password) => call('/api/auth/reset', { method: 'POST', body: JSON.stringify({ email, code, password }) }),
  logout: () => call('/api/auth/logout', { method: 'POST' }),
  me: () => call('/api/auth/me'),
  reports: () => call('/api/reports'),
  studies: () => call('/api/studies'),
  studyResponses: (studyRunId, cursor = null) => {
    const query = cursor ? `?cursor=${encodeURIComponent(cursor)}` : ''
    return call(`/api/studies/${encodeURIComponent(studyRunId)}/responses${query}`)
  },
  studyEvidence: (studyRunId, evidenceId) => call(
    `/api/studies/${encodeURIComponent(studyRunId)}/evidence/${encodeURIComponent(evidenceId)}`,
  ),
  report: (id, locale = 'en') => call(`/api/reports/${id}?locale=${encodeURIComponent(locale)}`),
  localizeReport: (id, locale) => call(`/api/reports/${id}/localizations`, {
    method: 'POST', body: JSON.stringify({ locale }),
  }),
  changePassword: (current_password, new_password) =>
    call('/api/auth/change-password', { method: 'POST', body: JSON.stringify({ current_password, new_password }) }),
}
