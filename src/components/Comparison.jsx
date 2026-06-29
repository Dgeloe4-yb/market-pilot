import SpotlightCard from './SpotlightCard.jsx'
import { IconUsers, IconCheck } from './Icons.jsx'

/* 命门核心论点图:别人「凭空编」 vs 我们「实时抓真人 → pipeline」。
   Home + Tech 共用(谁先建谁拥有,另一边只读复用)。无 framer 依赖,保证可见。 */

const FAKE_FLOW = ['一句 query', 'LLM 直接生成', '一个「用户」']
const REAL_FLOW = ['query + 目标平台', '实时抓真实声音', '数据治理 pipeline', '可溯源真实人设']

function Flow({ steps, tone }) {
  const color = tone === 'real' ? 'text-blue-300' : 'text-ink-400'
  const sep = tone === 'real' ? 'text-blue-400/60' : 'text-ink-300'
  return (
    <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1 font-mono text-[11.5px]">
      {steps.map((s, i) => (
        <span key={s} className="flex items-center gap-1.5">
          <span className={color}>{s}</span>
          {i < steps.length - 1 && <span className={sep}>→</span>}
        </span>
      ))}
    </div>
  )
}

export default function Comparison() {
  return (
    <section className="relative mx-auto mt-28 max-w-5xl px-5 sm:px-8">
      <div className="text-center">
        <div className="font-mono text-[12px] font-600 uppercase tracking-[0.32em] text-blue-500">
          The difference · 分水岭
        </div>
        <h2 className="mx-auto mt-4 max-w-2xl font-display text-[32px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[44px]">
          同行在「编」用户，<br className="sm:hidden" />我们在「找」用户
        </h2>
        <p className="mx-auto mt-4 max-w-xl text-[15px] leading-relaxed text-ink-500">
          一样是「虚拟用户」，区别在于：背后到底有没有一个真实的人。
        </p>
      </div>

      <div className="mt-12 grid items-stretch gap-4 md:grid-cols-[1fr_auto_1fr]">
        {/* 左:其他产品 —— 灰、虚、查无此人 */}
        <div className="rounded-[24px] border border-dashed border-ink-300 bg-white/[0.015] p-6">
          <div className="font-mono text-[11.5px] font-700 uppercase tracking-[0.18em] text-ink-400">其他产品 · 凭空生成</div>
          <div className="mt-4"><Flow steps={FAKE_FLOW} tone="fake" /></div>

          <div className="mt-6 rounded-2xl border border-dashed border-ink-300 bg-white/[0.02] p-4 opacity-80">
            <div className="flex items-center gap-2 text-[12.5px]">
              <span className="grid h-7 w-7 place-items-center rounded-lg bg-ink-200 text-ink-400"><IconUsers /></span>
              <span className="font-700 text-ink-500">虚拟用户 · 想象</span>
            </div>
            <div className="mt-3 space-y-1.5 text-[12px] text-ink-400">
              <div className="flex justify-between"><span>偏好</span><span className="italic">看起来很合理</span></div>
              <div className="flex justify-between"><span>证据</span><span className="rounded bg-ink-200 px-1.5 text-[10.5px]">无</span></div>
              <div className="flex justify-between"><span>能否溯源</span><span className="text-ink-400">✗ 查无此人</span></div>
            </div>
          </div>
          <p className="mt-4 text-[12.5px] leading-relaxed text-ink-400">
            说得头头是道，却没有一个真人为它背书 —— 太完美，所以不可信。
          </p>
        </div>

        {/* 中:VS */}
        <div className="flex items-center justify-center">
          <span className="grid h-11 w-11 place-items-center rounded-full border border-white/10 bg-surface font-display text-[15px] font-800 text-ink-500">VS</span>
        </div>

        {/* 右:Market Pilot —— 靛蓝、实、可溯源 */}
        <SpotlightCard className="rounded-[24px] border border-blue-400/25 bg-blue-500/[0.05] p-6 backdrop-blur-xl">
          <div className="font-mono text-[11.5px] font-700 uppercase tracking-[0.18em] text-blue-400">Market Pilot · 真实提炼</div>
          <div className="mt-4"><Flow steps={REAL_FLOW} tone="real" /></div>

          <div className="mt-6 rounded-2xl border border-blue-400/25 bg-canvas/40 p-4">
            <div className="flex items-center gap-2 text-[12.5px]">
              <span className="grid h-7 w-7 place-items-center rounded-lg bg-blue-500/15 text-blue-300"><IconUsers /></span>
              <span className="font-700 text-ink-800">真实人设 #1042</span>
              <span className="ml-auto rounded-full bg-white/[0.05] px-1.5 py-0.5 font-mono text-[10px] text-ink-400">Reddit</span>
            </div>
            <div className="mt-3 space-y-1.5 text-[12px] text-ink-600">
              <div className="flex justify-between"><span>偏好</span><span className="font-600 text-ink-800">看重成分透明度</span></div>
              <div className="flex justify-between"><span>证据</span><span className="rounded bg-blue-500/15 px-1.5 text-[10.5px] text-blue-300">原话 · 置信度 0.92</span></div>
              <div className="flex justify-between"><span>能否溯源</span><span className="inline-flex items-center gap-1 text-blue-300"><IconCheck className="text-[11px]" />点回真实评论</span></div>
            </div>
          </div>
          <p className="mt-4 text-[12.5px] leading-relaxed text-ink-500">
            每个判断 = 推断值 + 置信度 + 原话证据；缺证据就标 NA，绝不编造。
          </p>
        </SpotlightCard>
      </div>
    </section>
  )
}
