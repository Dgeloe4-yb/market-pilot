import { useState } from 'react'
import { useNavigate, Link, useLocation } from 'react-router-dom'
import { IconArrowRight } from '../components/Icons.jsx'
import { useAuth } from '../auth/AuthContext.jsx'
import { authApi } from '../auth/api.js'
import { redirectAfterAuth } from '../auth/researchIntent.js'
import CodeInput from '../components/CodeInput.jsx'
import AuthShell from '../components/AuthShell.jsx'

export default function Login() {
  const navigate = useNavigate()
  const location = useLocation()
  const { login, refresh } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [stage, setStage] = useState('login')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  async function submitLogin(e) {
    e.preventDefault()
    setErr(''); setBusy(true)
    try {
      const r = await login(email, password)
      if (r.needCode) { setStage('code'); return }
      redirectAfterAuth(navigate, location.state)
    } catch (e2) {
      setErr(e2.message)
    } finally { setBusy(false) }
  }

  async function submitCode(e) {
    e.preventDefault()
    setErr(''); setBusy(true)
    try {
      await authApi.verifyCode(email, code)
      await refresh()
      redirectAfterAuth(navigate, location.state)
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }

  return (
    <AuthShell
      title="Sign in"
      footer={<>No account yet? <Link to="/register" state={location.state} className="font-600 text-blue-600 hover:underline">Create one</Link></>}
    >
      {err && (
        <p className="mb-4 rounded-lg bg-red-50 px-3 py-2 text-[13px] text-red-600">
          {err}{err === 'This email is not registered' && <> · <Link to="/register" state={location.state} className="font-600 underline">Create an account</Link></>}
        </p>
      )}

      {stage === 'login' ? (
        <form onSubmit={submitLogin} className="space-y-4">
          <label className="block">
            <span className="text-[13px] font-600 text-ink-600">Email</span>
            <input type="email" required value={email} onChange={e => setEmail(e.target.value)}
              className="mt-1.5 w-full rounded-xl border border-ink-200 bg-surface px-4 py-3 text-[14px] text-ink-800 outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          </label>
          <label className="block">
            <span className="text-[13px] font-600 text-ink-600">Password</span>
            <input type="password" required value={password} onChange={e => setPassword(e.target.value)}
              className="mt-1.5 w-full rounded-xl border border-ink-200 bg-surface px-4 py-3 text-[14px] text-ink-800 outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          </label>
          <button type="submit" disabled={busy}
            className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white transition-colors hover:bg-blue-600 disabled:opacity-50">
            {busy ? 'Signing in...' : <>Enter workspace <IconArrowRight /></>}
          </button>
          <p className="text-right text-[13px]"><Link to="/forgot" className="text-blue-600 hover:underline">Forgot password?</Link></p>
        </form>
      ) : (
        <form onSubmit={submitCode} className="space-y-4">
          <p className="rounded-lg bg-blue-50 px-3 py-2 text-[13px] text-blue-700">This account is not active yet. We sent a code to {email}.</p>
          <CodeInput value={code} onChange={setCode} onResend={() => authApi.sendCode(email, 'verify')} onError={setErr} />
          <button type="submit" disabled={busy || code.length !== 6}
            className="w-full rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
            {busy ? 'Verifying...' : 'Activate and sign in'}
          </button>
        </form>
      )}
    </AuthShell>
  )
}
