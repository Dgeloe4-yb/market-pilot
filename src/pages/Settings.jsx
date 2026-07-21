import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext.jsx'
import { authApi } from '../auth/api.js'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'
import { localizeError } from '../i18n/errors.js'

function fmtTime(ts, locale) {
  if (!ts) return '—'
  const d = new Date(ts)
  if (isNaN(d)) return ts
  return d.toLocaleString(locale === 'zh-CN' ? 'zh-CN' : 'en-US', { year: 'numeric', month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export default function Settings() {
  const { user, logout } = useAuth()
  const { locale, setLocale, saveState } = useLocale()
  const zh = isZh(locale)
  const navigate = useNavigate()

  const [cur, setCur] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  async function submitPw(e) {
    e.preventDefault()
    setErr('')
    if (next !== confirm) { setErr(zh ? '两次输入的新密码不一致' : 'The new passwords do not match'); return }
    setBusy(true)
    try {
      await authApi.changePassword(cur, next)
      await logout()
      navigate('/login')
    } catch (e2) {
      setErr(localizeError(e2.message || 'Could not update password', locale))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto max-w-4xl px-5 py-12 sm:px-8">
      <h1 className="font-display text-[28px] font-800 tracking-tight text-ink-900">{zh ? '设置' : 'Settings'}</h1>
      <p className="mt-1 text-[14px] text-ink-500">{zh ? '管理账户与语言偏好。' : 'Manage your account and preferences.'}</p>

      <div className="mt-8 rounded-3xl border border-ink-200 bg-surface p-6">
        <div className="text-[15px] font-700 text-ink-800">{zh ? '个人资料' : 'Profile'}</div>
        <p className="mt-0.5 text-[13px] text-ink-500">{zh ? '账户详情与验证状态。' : 'Your account details and verification status.'}</p>

        <div className="mt-5">
          <div className="text-[13px] text-ink-500">{zh ? '邮箱地址' : 'Email address'}</div>
          <div className="mt-1 rounded-xl border border-ink-200 px-4 py-3 text-[14px] text-ink-800">{user?.email}</div>
        </div>

        <div className="mt-4 flex items-center justify-between rounded-xl border border-ink-100 bg-ink-50/50 px-4 py-3">
          <div>
            <div className="text-[14px] font-600 text-ink-800">{zh ? '邮箱验证' : 'Email verification'}</div>
            <div className="text-[12.5px] text-ink-500">{user?.is_verified ? (zh ? '邮箱已验证' : 'Your email is verified') : (zh ? '邮箱尚未验证' : 'Your email is not verified yet')}</div>
          </div>
          {user?.is_verified
            ? <span className="rounded-full bg-blue-100 px-2.5 py-1 text-[12px] font-700 text-blue-700">{zh ? '已验证' : 'Verified'}</span>
            : <span className="rounded-full bg-ink-200 px-2.5 py-1 text-[12px] font-700 text-ink-600">{zh ? '未验证' : 'Unverified'}</span>}
        </div>

        <div className="mt-4">
          <div className="text-[13px] text-ink-500">{zh ? '创建时间' : 'Created'}</div>
          <div className="mt-1 rounded-xl border border-ink-200 px-4 py-3 text-[14px] text-ink-800">{fmtTime(user?.created_at, locale)}</div>
        </div>

        <div className="mt-4">
          <div className="text-[13px] text-ink-500">{zh ? '界面语言' : 'Interface language'}</div>
          <div className="mt-1 flex items-center gap-2 rounded-xl border border-ink-200 p-2">
            {['en', 'zh-CN'].map(value => <button key={value} type="button" onClick={() => setLocale(value)} className={`rounded-lg px-4 py-2 text-[13px] font-600 ${locale === value ? 'bg-blue-500 text-white' : 'text-ink-600 hover:bg-ink-50'}`}>{value === 'en' ? 'English' : '中文'}</button>)}
            <span className="ml-auto pr-2 text-[12px] text-ink-400">{saveState === 'saving' ? (zh ? '保存中…' : 'Saving...') : saveState === 'saved' ? (zh ? '已保存到账户' : 'Saved to account') : ''}</span>
          </div>
        </div>
      </div>

      <form onSubmit={submitPw} className="mt-6 rounded-3xl border border-ink-200 bg-surface p-6">
        <div className="text-[15px] font-700 text-ink-800">{zh ? '修改密码' : 'Change password'}</div>
        {err && <p className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-[13px] text-red-600">{err}</p>}
        <div className="mt-4 space-y-3">
          <input type="password" required placeholder={zh ? '当前密码' : 'Current password'} value={cur} onChange={(e) => setCur(e.target.value)}
            className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <input type="password" required placeholder={zh ? '新密码，至少 8 个字符' : 'New password, at least 8 characters'} value={next} onChange={(e) => setNext(e.target.value)}
            className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <input type="password" required placeholder={zh ? '确认新密码' : 'Confirm new password'} value={confirm} onChange={(e) => setConfirm(e.target.value)}
            className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <button type="submit" disabled={busy}
            className="rounded-xl bg-blue-500 px-5 py-3 text-[14px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
            {busy ? (zh ? '提交中…' : 'Submitting...') : (zh ? '修改密码' : 'Change password')}
          </button>
        </div>
      </form>
    </div>
  )
}
