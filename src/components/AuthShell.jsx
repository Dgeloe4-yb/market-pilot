import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import LiquidEther from './LiquidEther.jsx'

// 蓝色系流体配色 —— 守 Digital Blue,不碰组件默认的紫粉。
// 第一个色标是"静息态"主色(占画面最大面积),在深底上要可见,不能用近黑navy。
const FLUID_COLORS = ['#1452C8', '#2E7BFF', '#8FBEFF']

/**
 * 登录/注册/找回 三页共用的入口外壳:
 * 整屏蓝色 LiquidEther 流体背景 + 居中白卡(表单在静面上始终清晰可读)。
 * reduced-motion 时退化为静态蓝色渐变,不跑 WebGL。
 */
export default function AuthShell({ title, subtitle, children, footer }) {
  const [motion, setMotion] = useState(false)
  useEffect(() => {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)')
    setMotion(!mq.matches)
  }, [])

  return (
    <div className="relative min-h-screen w-full overflow-hidden bg-[#070b18] text-white">
      {/* 静态蓝色底 —— WebGL 起来前/降级时的兜底,避免纯黑闪烁 */}
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(120%_90%_at_15%_0%,rgba(0,102,255,0.28),transparent_55%),radial-gradient(120%_90%_at_85%_100%,rgba(91,155,255,0.20),transparent_55%)]" />

      {/* 流体层 */}
      {motion && (
        <div className="absolute inset-0 opacity-90">
          <LiquidEther
            colors={FLUID_COLORS}
            mouseForce={22}
            cursorSize={100}
            autoIntensity={2.2}
            autoSpeed={0.5}
            resolution={0.5}
            BFECC
          />
        </div>
      )}

      {/* 中心柔化暗角 —— 让卡片所在区域略沉静,流体在四周仍清晰活跃(别盖死) */}
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_62%_55%_at_center,transparent_0%,rgba(7,11,24,0.25)_74%,rgba(7,11,24,0.55)_100%)]" />

      {/* 居中卡片 */}
      <main className="relative z-10 grid min-h-screen place-items-center px-5 py-12">
        <div className="w-full max-w-[420px]">
          <div className="rounded-[26px] border border-white/70 bg-white/[0.97] p-8 shadow-[0_40px_120px_-30px_rgba(0,28,84,0.65)] backdrop-blur-xl sm:p-9">
            <div className="flex justify-center">
              <Link to="/" className="group inline-flex items-center gap-2.5">
                <span className="grid h-9 w-9 place-items-center rounded-[11px] bg-blue-500 shadow-[0_8px_20px_-6px_rgba(0,102,255,0.75)] transition-transform group-hover:-translate-y-0.5">
                  <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="#fff" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M5 18V8l7 6 7-6v10" />
                  </svg>
                </span>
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

          <p className="mt-6 text-center text-[12.5px] text-white/45">
            像与人对话一样,做完一场市场研究 · 每个结论都能点回一条真实声音
          </p>
        </div>
      </main>
    </div>
  )
}
