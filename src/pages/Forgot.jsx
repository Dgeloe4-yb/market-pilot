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
            <CodeInput value={code} onChange={setCode} onResend={() => authApi.sendCode(email, 'reset')} onError={setErr} />
            <button type="button" onClick={() => { setStage('email'); setCode(''); setErr('') }}
              className="text-[13px] text-ink-500 hover:underline">← 重新输入邮箱</button>
            <input type="password" required placeholder="新密码（至少 8 位）" minLength={8} value={password} onChange={e => setPassword(e.target.value)}
              className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
            <button type="submit" disabled={busy || code.length !== 6 || password.length < 8}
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
