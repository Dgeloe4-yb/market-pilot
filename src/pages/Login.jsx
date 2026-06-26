import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import Logo from '../components/Logo.jsx'
import { IconArrowRight } from '../components/Icons.jsx'
import { useAuth } from '../auth/AuthContext.jsx'
import { authApi } from '../auth/api.js'
import CodeInput from '../components/CodeInput.jsx'

export default function Login() {
  const navigate = useNavigate()
  const { login, refresh } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [stage, setStage] = useState('login')   // 'login' | 'code'(未激活)
  const [err, setErr] = useState('')
  const [notRegistered, setNotRegistered] = useState(false)
  const [busy, setBusy] = useState(false)

  async function submitLogin(e) {
    e.preventDefault()
    setErr(''); setNotRegistered(false); setBusy(true)
    try {
      const r = await login(email, password)
      if (r.needCode) { setStage('code'); return }   // 未激活:就地输码激活
      navigate('/')
    } catch (e2) {
      setErr(e2.message)
      if (e2.message === '该邮箱未注册') setNotRegistered(true)
    } finally { setBusy(false) }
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
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="relative hidden overflow-hidden bg-ink-900 p-12 lg:flex lg:flex-col lg:justify-between">
        <div className="pointer-events-none absolute inset-0 bg-dots opacity-50" />
        <div className="pointer-events-none absolute -left-20 top-1/3 h-80 w-80 rounded-full bg-blue-500/30 blur-[100px]" />
        <div className="relative"><Logo /></div>
        <div className="relative">
          <blockquote className="font-display text-[30px] font-700 leading-tight text-white">
            "像与人对话一样,<br />做完一场市场研究。"
          </blockquote>
        </div>
        <div className="relative text-[12px] text-ink-400">Market Pilot</div>
      </div>

      <div className="flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm">
          <div className="lg:hidden"><Logo /></div>
          <h1 className="mt-8 font-display text-[28px] font-800 tracking-tight text-ink-900 lg:mt-0">登录 Market Pilot</h1>

          {err && (
            <p className="mt-4 rounded-lg bg-red-50 px-3 py-2 text-[13px] text-red-600">
              {err}{notRegistered && <> · <Link to="/register" className="font-600 underline">去注册</Link></>}
            </p>
          )}

          {stage === 'login' ? (
            <form onSubmit={submitLogin} className="mt-8 space-y-4">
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
              <p className="text-right text-[13px]"><Link to="/forgot" className="text-blue-600 hover:underline">忘记密码?</Link></p>
            </form>
          ) : (
            <form onSubmit={submitCode} className="mt-8 space-y-4">
              <p className="rounded-lg bg-blue-50 px-3 py-2 text-[13px] text-blue-700">账号未激活,验证码已发至 {email},请输入激活。</p>
              <CodeInput value={code} onChange={setCode} onResend={() => authApi.sendCode(email, 'verify')} />
              <button type="submit" disabled={busy || code.length !== 6}
                className="w-full rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white hover:bg-blue-600 disabled:opacity-50">
                {busy ? '验证中…' : '激活并登录'}
              </button>
            </form>
          )}

          <p className="mt-6 text-center text-[13px] text-ink-500">
            还没有账号? <Link to="/register" className="font-600 text-blue-600 hover:underline">注册</Link>
          </p>
        </div>
      </div>
    </div>
  )
}
