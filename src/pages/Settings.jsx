import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext.jsx'
import { authApi } from '../auth/api.js'

function fmtTime(ts) {
  if (!ts) return '—'
  const d = new Date(ts)
  if (isNaN(d)) return ts
  return d.toLocaleString('en-US', { year: 'numeric', month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export default function Settings() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  const [cur, setCur] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  async function submitPw(e) {
    e.preventDefault()
    setErr('')
    if (next !== confirm) { setErr('The new passwords do not match'); return }
    setBusy(true)
    try {
      await authApi.changePassword(cur, next)
      await logout()
      navigate('/login')
    } catch (e2) {
      setErr(e2.message || 'Could not update password')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto max-w-4xl px-5 py-12 sm:px-8">
      <h1 className="font-display text-[28px] font-800 tracking-tight text-ink-900">Settings</h1>
      <p className="mt-1 text-[14px] text-ink-500">Manage your account and preferences.</p>

      <div className="mt-8 rounded-3xl border border-ink-200 bg-surface p-6">
        <div className="text-[15px] font-700 text-ink-800">Profile</div>
        <p className="mt-0.5 text-[13px] text-ink-500">Your account details and verification status.</p>

        <div className="mt-5">
          <div className="text-[13px] text-ink-500">Email address</div>
          <div className="mt-1 rounded-xl border border-ink-200 px-4 py-3 text-[14px] text-ink-800">{user?.email}</div>
        </div>

        <div className="mt-4 flex items-center justify-between rounded-xl border border-ink-100 bg-ink-50/50 px-4 py-3">
          <div>
            <div className="text-[14px] font-600 text-ink-800">Email verification</div>
            <div className="text-[12.5px] text-ink-500">{user?.is_verified ? 'Your email is verified' : 'Your email is not verified yet'}</div>
          </div>
          {user?.is_verified
            ? <span className="rounded-full bg-blue-100 px-2.5 py-1 text-[12px] font-700 text-blue-700">Verified</span>
            : <span className="rounded-full bg-ink-200 px-2.5 py-1 text-[12px] font-700 text-ink-600">Unverified</span>}
        </div>

        <div className="mt-4">
          <div className="text-[13px] text-ink-500">Created</div>
          <div className="mt-1 rounded-xl border border-ink-200 px-4 py-3 text-[14px] text-ink-800">{fmtTime(user?.created_at)}</div>
        </div>
      </div>

      <form onSubmit={submitPw} className="mt-6 rounded-3xl border border-ink-200 bg-surface p-6">
        <div className="text-[15px] font-700 text-ink-800">Change password</div>
        {err && <p className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-[13px] text-red-600">{err}</p>}
        <div className="mt-4 space-y-3">
          <input type="password" required placeholder="Current password" value={cur} onChange={(e) => setCur(e.target.value)}
            className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <input type="password" required placeholder="New password, at least 8 characters" value={next} onChange={(e) => setNext(e.target.value)}
            className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <input type="password" required placeholder="Confirm new password" value={confirm} onChange={(e) => setConfirm(e.target.value)}
            className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <button type="submit" disabled={busy}
            className="rounded-xl bg-blue-500 px-5 py-3 text-[14px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
            {busy ? 'Submitting...' : 'Change password'}
          </button>
        </div>
      </form>
    </div>
  )
}
