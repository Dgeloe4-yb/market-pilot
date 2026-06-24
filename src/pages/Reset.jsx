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
