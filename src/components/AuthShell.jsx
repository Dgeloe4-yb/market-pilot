import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import LiquidEther from './LiquidEther.jsx'

// 浅色蓝调流体配色 —— 第一个色标是静息态(占面积最大),在浅底上要够淡;高速处才到 Digital Blue。
const FLUID_COLORS = ['#BFD8FF', '#6AA8FF', '#1E6BFF']

/**
 * 登录/注册/找回 三页共用的入口外壳(浅色版):
 * 浅蓝底 + 蓝色为主的交互流体 + 一层"克制的蓝青色散虹彩点缀"(只在边缘、低饱和、不跑成彩虹)
 * + liquid glass 磨砂玻璃卡(与背景无硬边界)。reduced-motion 时退化为静态浅蓝渐变。
 */
export default function AuthShell({ title, subtitle, children, footer }) {
  const [motion, setMotion] = useState(false)
  useEffect(() => {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)')
    setMotion(!mq.matches)
  }, [])

  return (
    <div className="relative min-h-screen w-full overflow-hidden bg-[#f7f9fc] text-ink-800">
      {/* 浅蓝柔光底 */}
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(120%_80%_at_50%_-12%,#e6f0ff,transparent_58%),radial-gradient(95%_70%_at_88%_112%,#eaf1ff,transparent_55%)]" />

      {/* 交互流体层(浅蓝) */}
      {motion && (
        <div className="absolute inset-0 opacity-70">
          <LiquidEther
            colors={FLUID_COLORS}
            mouseForce={20}
            cursorSize={100}
            autoIntensity={1.8}
            autoSpeed={0.5}
            resolution={0.5}
            BFECC
          />
        </div>
      )}

      {/* 克制虹彩点缀 —— 只用蓝/青/紫蓝(不碰暖色),低饱和 + 大模糊 + 径向遮罩只留边缘,绝不跑成全彩虹 */}
      <div
        className="pointer-events-none absolute inset-0 opacity-[0.16] blur-[60px]"
        style={{
          background:
            'conic-gradient(from 210deg at 50% 50%, #7cc6ff 0deg, #9db8ff 70deg, #b6a8ff 140deg, #88d6ff 220deg, #a9c4ff 300deg, #7cc6ff 360deg)',
          WebkitMaskImage: 'radial-gradient(closest-side, transparent 52%, #000 86%)',
          maskImage: 'radial-gradient(closest-side, transparent 52%, #000 86%)',
        }}
      />

      {/* 居中 liquid glass 卡片 */}
      <main className="relative z-10 grid min-h-screen place-items-center px-5 py-12">
        <div className="w-full max-w-[420px]">
          <div className="rounded-[28px] border border-white/60 bg-white/45 p-8 shadow-[0_30px_90px_-32px_rgba(0,46,128,0.28),inset_0_1px_0_rgba(255,255,255,0.85)] backdrop-blur-2xl sm:p-9">
            <div className="flex justify-center">
              <Link to="/" className="group inline-flex items-center gap-2.5">
                <img src="/market-pilot-logo.svg" alt="" className="h-9 w-9 transition-transform group-hover:-translate-y-0.5" />
                <span className="font-display text-[18px] font-700 tracking-tight text-ink-900">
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
            像与人对话一样,做完一场市场研究 · 每个结论都能点回一条真实声音
          </p>
        </div>
      </main>
    </div>
  )
}
