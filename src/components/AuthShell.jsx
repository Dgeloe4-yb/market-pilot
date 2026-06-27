import { Link } from 'react-router-dom'
import DotField from './DotField.jsx'

/**
 * 登录/注册/找回 三页共用的入口外壳:
 * 全站统一的点阵背景 + liquid glass 磨砂玻璃卡。
 */
export default function AuthShell({ title, subtitle, children, footer }) {
  return (
    <div className="relative min-h-screen w-full overflow-hidden bg-[#f7f9fc] text-ink-800">
      {/* 全站统一点阵背景 */}
      <div className="pointer-events-none fixed inset-0 z-0">
        <DotField className="h-full w-full" />
      </div>

      {/* 居中 liquid glass 卡片 */}
      <main className="relative z-10 grid min-h-screen place-items-center px-5 py-12">
        <div className="w-full max-w-[420px]">
          <div className="rounded-[28px] border border-white/60 bg-white/45 p-8 shadow-[0_30px_90px_-32px_rgba(0,46,128,0.28),inset_0_1px_0_rgba(255,255,255,0.85)] backdrop-blur-2xl sm:p-9">
            <div className="flex justify-center">
              <Link to="/" className="group inline-flex items-center gap-2.5">
                <img src="/market-pilot-logo.svg" alt="" className="h-11 w-11 transition-transform group-hover:-translate-y-0.5" />
                <span className="font-display text-[20px] font-700 tracking-tight text-ink-900">
                  Market<span className="text-blue-500"> Pilot</span>
                </span>
              </Link>
            </div>

            <h1 className="mt-7 text-center font-display text-[24px] font-800 tracking-tight text-ink-900">{title}</h1>
            {subtitle && <p className="mt-1.5 text-center text-[13.5px] text-ink-500">{subtitle}</p>}

            <div className="mt-7">{children}</div>

            {footer && <div className="mt-6 text-center text-[13px] text-ink-500">{footer}</div>}
          </div>

          <p className="mt-6 text-center text-[12.5px] text-ink-400">
            像与真人对话一样，进行一场市场调研。
          </p>
        </div>
      </main>
    </div>
  )
}
