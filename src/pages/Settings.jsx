import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext.jsx'
import { authApi } from '../auth/api.js'

function fmtTime(ts) {
  if (!ts) return '—'
  const d = new Date(ts)
  if (isNaN(d)) return ts
  return d.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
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
    if (next !== confirm) { setErr('两次输入的新密码不一致'); return }
    setBusy(true)
    try {
      await authApi.changePassword(cur, next)
      await logout()
      navigate('/login')
    } catch (e2) {
      setErr(e2.message || '修改失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto max-w-4xl px-5 py-12 sm:px-8">
      <h1 className="font-display text-[28px] font-800 tracking-tight text-ink-900">设置</h1>
      <p className="mt-1 text-[14px] text-ink-500">管理你的账号和偏好设置</p>

      {/* 个人资料 */}
      <div className="mt-8 rounded-3xl border border-ink-200 bg-surface p-6">
        <div className="text-[15px] font-700 text-ink-800">个人资料</div>
        <p className="mt-0.5 text-[13px] text-ink-500">你的账号详情和验证状态</p>

        <div className="mt-5">
          <div className="text-[13px] text-ink-500">邮箱地址</div>
          <div className="mt-1 rounded-xl border border-ink-200 px-4 py-3 text-[14px] text-ink-800">{user?.email}</div>
        </div>

        <div className="mt-4 flex items-center justify-between rounded-xl border border-ink-100 bg-ink-50/50 px-4 py-3">
          <div>
            <div className="text-[14px] font-600 text-ink-800">邮箱验证</div>
            <div className="text-[12.5px] text-ink-500">{user?.is_verified ? '你的邮箱已验证' : '你的邮箱尚未验证'}</div>
          </div>
          {user?.is_verified
            ? <span className="rounded-full bg-blue-100 px-2.5 py-1 text-[12px] font-700 text-blue-700">已验证</span>
            : <span className="rounded-full bg-ink-200 px-2.5 py-1 text-[12px] font-700 text-ink-600">未验证</span>}
        </div>

        <div className="mt-4">
          <div className="text-[13px] text-ink-500">注册日期</div>
          <div className="mt-1 rounded-xl border border-ink-200 px-4 py-3 text-[14px] text-ink-800">{fmtTime(user?.created_at)}</div>
        </div>
      </div>

      {/* 修改密码 */}
      <form onSubmit={submitPw} className="mt-6 rounded-3xl border border-ink-200 bg-surface p-6">
        <div className="text-[15px] font-700 text-ink-800">修改密码</div>
        {err && <p className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-[13px] text-red-600">{err}</p>}
        <div className="mt-4 space-y-3">
          <input type="password" required placeholder="当前密码" value={cur} onChange={(e) => setCur(e.target.value)}
            className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <input type="password" required placeholder="新密码（至少 8 位）" value={next} onChange={(e) => setNext(e.target.value)}
            className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <input type="password" required placeholder="确认新密码" value={confirm} onChange={(e) => setConfirm(e.target.value)}
            className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
          <button type="submit" disabled={busy}
            className="rounded-xl bg-blue-500 px-5 py-3 text-[14px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
            {busy ? '提交中…' : '修改密码'}
          </button>
        </div>
      </form>
    </div>
  )
}
