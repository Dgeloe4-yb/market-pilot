import { Link } from 'react-router-dom'
import DotField from './DotField.jsx'
import LocaleSwitch from '../i18n/LocaleSwitch.jsx'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'
import { publicPathForLocale } from '../i18n/locale.js'

/**
 * 登录/注册/找回 三页共用的入口外壳:
 * 全站统一的点阵背景 + liquid glass 磨砂玻璃卡。
 */
export default function AuthShell({ title, subtitle, children, footer }) {
  const { locale } = useLocale()
  const zh = isZh(locale)
  return (
    <div className="relative min-h-screen w-full overflow-hidden bg-canvas text-ink-800">
      {/* 全站统一点阵背景 */}
      <div className="pointer-events-none fixed inset-0 z-0">
        <DotField className="h-full w-full" />
      </div>

      {/* 居中 liquid glass 卡片 */}
      <main className="relative z-10 grid min-h-screen place-items-center px-5 py-12">
        <div className="w-full max-w-[420px]">
          <div className="rounded-[28px] border border-white/10 bg-white/[0.04] p-8 shadow-[0_30px_90px_-32px_rgba(0,0,0,0.7),inset_0_1px_0_rgba(255,255,255,0.08)] backdrop-blur-2xl sm:p-9">
            <div className="flex justify-center">
              <Link to={publicPathForLocale('/', locale)} className="group inline-flex items-center gap-2.5">
                <img src="/market-pilot-logo.svg" alt="" className="h-11 w-11 transition-transform group-hover:-translate-y-0.5" />
                <span className="font-display text-[20px] font-700 tracking-tight text-ink-900">
                  Market<span className="text-blue-500"> Pilot</span>
                </span>
              </Link>
            </div>
            <LocaleSwitch className="absolute right-5 top-5 rounded-full px-3 py-2 text-[13px] font-600 text-ink-600 hover:text-ink-900" />

            <h1 className="mt-7 text-center font-display text-[24px] font-800 tracking-tight text-ink-900">{title}</h1>
            {subtitle && <p className="mt-1.5 text-center text-[13.5px] text-ink-500">{subtitle}</p>}

            <div className="mt-7">{children}</div>

            {footer && <div className="mt-6 text-center text-[13px] text-ink-500">{footer}</div>}
          </div>

          <p className="mt-6 text-center text-[12.5px] text-ink-400">
            {zh ? '像对话一样自然地开展市场研究。' : 'Run market research as naturally as a conversation.'}
          </p>
        </div>
      </main>
    </div>
  )
}
