import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { authApi } from '../auth/api.js'
import CodeInput from '../components/CodeInput.jsx'
import AuthShell from '../components/AuthShell.jsx'

export default function Forgot() {
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [stage, setStage] = useState('email')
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
      navigate('/login')
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }

  return (
    <AuthShell
      title="Reset password"
      footer={<Link to="/login" className="text-blue-600 hover:underline">Back to sign in</Link>}
    >
      {err && <p className="mb-4 rounded-lg bg-red-50 px-3 py-2 text-[13px] text-red-600">{err}</p>}

      {stage === 'email' ? (
        <form onSubmit={submitEmail} className="space-y-4">
          <input type="email" required placeholder="Account email" value={email} onChange={e => setEmail(e.target.value)}
            className="w-full rounded-xl border border-ink-200 bg-surface px-4 py-3 text-[14px] text-ink-800 outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <button type="submit" disabled={busy}
            className="w-full rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
            {busy ? 'Sending...' : 'Send code'}
          </button>
        </form>
      ) : (
        <form onSubmit={submitReset} className="space-y-4">
          <p className="rounded-lg bg-blue-50 px-3 py-2 text-[13px] text-blue-700">We sent a code to {email}.</p>
          <CodeInput value={code} onChange={setCode} onResend={() => authApi.sendCode(email, 'reset')} onError={setErr} />
          <button type="button" onClick={() => { setStage('email'); setCode(''); setErr('') }}
            className="text-[13px] text-ink-500 hover:underline">Enter a different email</button>
          <input type="password" required placeholder="New password, at least 8 characters" minLength={8} value={password} onChange={e => setPassword(e.target.value)}
            className="w-full rounded-xl border border-ink-200 bg-surface px-4 py-3 text-[14px] text-ink-800 outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <button type="submit" disabled={busy || code.length !== 6 || password.length < 8}
            className="w-full rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
            {busy ? 'Resetting...' : 'Reset password'}
          </button>
        </form>
      )}
    </AuthShell>
  )
}
