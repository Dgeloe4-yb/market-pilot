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
            <input type="password" required placeholder="密码（至少 8 位）" minLength={8} value={password} onChange={e => setPassword(e.target.value)}
              className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
            <button type="submit" disabled={busy}
              className="w-full rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
              {busy ? '发送中…' : '发送验证码'}
            </button>
          </form>
        ) : (
          <form onSubmit={submitCode} className="mt-8 space-y-4">
            <p className="rounded-lg bg-blue-50 px-3 py-2 text-[13px] text-blue-700">验证码已发至 {email},请输入完成注册。</p>
            <CodeInput value={code} onChange={setCode} onResend={() => authApi.sendCode(email, 'verify')} onError={setErr} />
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
