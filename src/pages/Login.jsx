import { useNavigate } from 'react-router-dom'
import Logo from '../components/Logo.jsx'
import { IconArrowRight } from '../components/Icons.jsx'

export default function Login() {
  const navigate = useNavigate()
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      {/* left brand panel */}
      <div className="relative hidden overflow-hidden bg-ink-900 p-12 lg:flex lg:flex-col lg:justify-between">
        <div className="pointer-events-none absolute inset-0 bg-dots opacity-50" />
        <div className="pointer-events-none absolute -left-20 top-1/3 h-80 w-80 rounded-full bg-blue-500/30 blur-[100px]" />
        <div className="relative">
          <Logo />
        </div>
        <div className="relative">
          <blockquote className="font-display text-[30px] font-700 leading-tight text-white">
            “像与人对话一样,<br />做完一场市场研究。”
          </blockquote>
          <p className="mt-5 max-w-sm text-[14px] leading-relaxed text-ink-300">
            30 万真实人设、85% 行为相似度,把消费者研究的周期从数周压缩到几分钟。
          </p>
        </div>
        <div className="relative text-[12px] text-ink-400">演示原型 · 非真实登录</div>
      </div>

      {/* right form */}
      <div className="flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm">
          <div className="lg:hidden"><Logo /></div>
          <h1 className="mt-8 font-display text-[28px] font-800 tracking-tight text-ink-900 lg:mt-0">登录 Market Pilot</h1>
          <p className="mt-2 text-[14px] text-ink-500">演示模式下,任意信息即可进入。</p>

          <div className="mt-8 space-y-4">
            <label className="block">
              <span className="text-[13px] font-600 text-ink-600">邮箱</span>
              <input
                type="email"
                defaultValue="demo@marketpilot.ai"
                className="mt-1.5 w-full rounded-xl border border-ink-200 bg-surface px-4 py-3 text-[14px] text-ink-800 outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50"
              />
            </label>
            <label className="block">
              <span className="text-[13px] font-600 text-ink-600">密码</span>
              <input
                type="password"
                defaultValue="demo1234"
                className="mt-1.5 w-full rounded-xl border border-ink-200 bg-surface px-4 py-3 text-[14px] text-ink-800 outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50"
              />
            </label>
            <button
              onClick={() => navigate('/research')}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-blue-500 py-3.5 text-[15px] font-600 text-white transition-colors hover:bg-blue-600"
            >
              进入工作台 <IconArrowRight />
            </button>
          </div>

          <div className="my-6 flex items-center gap-3 text-[12px] text-ink-400">
            <span className="h-px flex-1 bg-ink-200" /> 或 <span className="h-px flex-1 bg-ink-200" />
          </div>
          <button
            onClick={() => navigate('/research')}
            className="w-full rounded-xl border border-ink-200 py-3 text-[14px] font-600 text-ink-700 hover:bg-ink-50"
          >
            使用企业 SSO 登录
          </button>
          <p className="mt-6 text-center text-[13px] text-ink-500">
            还没有账号? <button onClick={() => navigate('/research')} className="font-600 text-blue-600 hover:underline">免费试用</button>
          </p>
        </div>
      </div>
    </div>
  )
}
