import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import Logo from '../components/Logo.jsx'
import { IconArrowRight } from '../components/Icons.jsx'
import { useAuth } from '../auth/AuthContext.jsx'

export default function Login() {
  const navigate = useNavigate()
  const { login } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault()
    setErr(''); setBusy(true)
    try {
      await login(email, password)
      navigate('/')   // 登录后落首页（让用户自己发起研究），不直接进工作台自动跑 case
    } catch (e2) {
      setErr(e2.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="relative hidden overflow-hidden bg-ink-900 p-12 lg:flex lg:flex-col lg:justify-between">
        <div className="pointer-events-none absolute inset-0 bg-dots opacity-50" />
        <div className="pointer-events-none absolute -left-20 top-1/3 h-80 w-80 rounded-full bg-blue-500/30 blur-[100px]" />
        <div className="relative"><Logo /></div>
        <div className="relative">
          <blockquote className="font-display text-[30px] font-700 leading-tight text-white">
            “像与人对话一样,<br />做完一场市场研究。”
          </blockquote>
        </div>
        <div className="relative text-[12px] text-ink-400">Market Pilot</div>
      </div>

      <div className="flex items-center justify-center px-6 py-12">
        <form onSubmit={submit} className="w-full max-w-sm">
          <div className="lg:hidden"><Logo /></div>
          <h1 className="mt-8 font-display text-[28px] font-800 tracking-tight text-ink-900 lg:mt-0">登录 Market Pilot</h1>

          {err && <p className="mt-4 rounded-lg bg-red-50 px-3 py-2 text-[13px] text-red-600">{err}</p>}

          <div className="mt-8 space-y-4">
            <label className="block">
              <span className="text-[13px] font-600 text-ink-600">邮箱</span>
              <input type="email" required value={email} onChange={e => setEmail(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-ink-200 bg-surface px-4 py-3 text-[14px] text-ink-800 outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
            </label>
            <label className="block">
              <span className="text-[13px] font-600 text-ink-600">密码</span>
              <input type="password" required value={password} onChange={e => setPassword(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-ink-200 bg-surface px-4 py-3 text-[14px] text-ink-800 outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
            </label>
            <button type="submit" disabled={busy}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white transition-colors hover:bg-blue-600 disabled:opacity-50">
              {busy ? '登录中…' : <>进入工作台 <IconArrowRight /></>}
            </button>
          </div>

          <p className="mt-4 text-right text-[13px]">
            <Link to="/forgot" className="text-blue-600 hover:underline">忘记密码?</Link>
          </p>
          <p className="mt-6 text-center text-[13px] text-ink-500">
            还没有账号? <Link to="/register" className="font-600 text-blue-600 hover:underline">注册</Link>
          </p>
        </form>
      </div>
    </div>
  )
}
