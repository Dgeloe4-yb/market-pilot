import { useState } from 'react'
import { useNavigate, Link, useLocation } from 'react-router-dom'
import { authApi } from '../auth/api.js'
import { useAuth } from '../auth/AuthContext.jsx'
import { redirectAfterAuth } from '../auth/researchIntent.js'
import CodeInput from '../components/CodeInput.jsx'
import AuthShell from '../components/AuthShell.jsx'

export default function Register() {
  const navigate = useNavigate()
  const location = useLocation()
  const { refresh } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [stage, setStage] = useState('form')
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
      await authApi.verifyCode(email, code)
      await refresh()
      redirectAfterAuth(navigate, location.state)
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }

  return (
    <AuthShell
      title="Create account"
      footer={<>Already have an account? <Link to="/login" state={location.state} className="font-600 text-blue-600 hover:underline">Sign in</Link></>}
    >
      {err && <p className="mb-4 rounded-lg bg-red-50 px-3 py-2 text-[13px] text-red-600">{err}</p>}

      {stage === 'form' ? (
        <form onSubmit={submitForm} className="space-y-4">
          <input type="email" required placeholder="Email" value={email} onChange={e => setEmail(e.target.value)}
            className="w-full rounded-xl border border-ink-200 bg-surface px-4 py-3 text-[14px] text-ink-800 outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <input type="password" required placeholder="Password, at least 8 characters" minLength={8} value={password} onChange={e => setPassword(e.target.value)}
            className="w-full rounded-xl border border-ink-200 bg-surface px-4 py-3 text-[14px] text-ink-800 outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <button type="submit" disabled={busy}
            className="w-full rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
            {busy ? 'Sending...' : 'Send code'}
          </button>
        </form>
      ) : (
        <form onSubmit={submitCode} className="space-y-4">
          <p className="rounded-lg bg-blue-50 px-3 py-2 text-[13px] text-blue-700">We sent a code to {email}. Enter it to finish creating your account.</p>
          <CodeInput value={code} onChange={setCode} onResend={() => authApi.sendCode(email, 'verify')} onError={setErr} />
          <button type="submit" disabled={busy || code.length !== 6}
            className="w-full rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
            {busy ? 'Submitting...' : 'Finish signup'}
          </button>
        </form>
      )}
    </AuthShell>
  )
}
