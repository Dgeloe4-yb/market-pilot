import Reveal from '../components/Reveal.jsx'
import {
  IconSparkle, IconCoin, IconUsers, IconBolt, IconCompass, IconChart, IconDoc, IconArrowRight,
} from '../components/Icons.jsx'
import { SCENARIO_CATEGORIES } from './data.js'

/* 02 · Research Brief Stack —— 7 类研究任务不再做卡片墙，而是一叠可扫读的 brief。
   保持 Market Pilot 的克制产品气质：像咨询 brief / 产品报告切片，不做大屏雷达或星图。 */

const ICONS = {
  sparkle: IconSparkle, coin: IconCoin, users: IconUsers, bolt: IconBolt,
  compass: IconCompass, chart: IconChart, doc: IconDoc,
}

const OUTPUT_LABELS = [
  ['Hook ranking', 'Message proof', 'A/B rewrite'],
  ['Price threshold', 'Risk copy', 'Subscription friction'],
  ['Segment map', 'Positioning proof', 'Objection map'],
  ['Concept fit', 'Demand proof', 'Feature priority'],
  ['Switch trigger', 'Churn reason', 'White-space gap'],
  ['Channel map', 'Trust source', 'Sentiment baseline'],
  ['Audience brief', 'Assumption check', 'Pitch evidence'],
]

export default function ScenarioCatalog() {
  return (
    <section id="ch-catalog" className="relative mx-auto max-w-6xl px-5 py-20 sm:px-8">
      <Reveal className="mx-auto max-w-2xl text-center">
        <div className="font-mono text-[12px] font-600 tracking-[0.28em] text-blue-400">7 大场景类</div>
        <h2 className="mt-3 font-display text-[30px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[38px]">
          你能拿它问什么
        </h2>
        <p className="mt-3 text-[14.5px] leading-relaxed text-ink-500">
          按研究目的分成 7 类。每一条都是可直接开跑的研究 brief，问题会被转成可溯源交付物。
        </p>
      </Reveal>

      <div className="mt-14 grid gap-8 lg:grid-cols-[260px_minmax(0,1fr)]">
        <Reveal className="hidden lg:block">
          <aside className="sticky top-24 rounded-[28px] border border-white/10 bg-white/[0.025] p-5 backdrop-blur-xl">
            <div className="font-mono text-[10px] uppercase tracking-[0.22em] text-ink-400">Research menu</div>
            <div className="mt-4 space-y-1.5">
              {SCENARIO_CATEGORIES.map((cat, idx) => {
                const Icon = ICONS[cat.icon]
                return (
                  <a
                    key={cat.key}
                    href={`#scenario-${cat.key}`}
                    className="group flex items-center gap-3 rounded-2xl px-3 py-2.5 text-left transition-colors hover:bg-white/[0.04]"
                  >
                    <span className="font-mono text-[10px] text-ink-400 group-hover:text-blue-400">
                      {String(idx + 1).padStart(2, '0')}
                    </span>
                    <Icon className="text-[15px] text-blue-400/80" />
                    <span className="text-[12.5px] font-600 text-ink-600 group-hover:text-ink-900">
                      {cat.title}
                    </span>
                  </a>
                )
              })}
            </div>
          </aside>
        </Reveal>

        <div className="space-y-5">
          {SCENARIO_CATEGORIES.map((cat, idx) => {
            const Icon = ICONS[cat.icon]
            const labels = OUTPUT_LABELS[idx] || []
            return (
              <Reveal
                key={cat.key}
                delay={Math.min(idx * 0.035, 0.18)}
                y={22}
                className="relative"
              >
                <article
                  id={`scenario-${cat.key}`}
                  className="group relative overflow-hidden rounded-[30px] border border-white/10 bg-surface/90 p-5 shadow-[0_24px_90px_rgba(0,0,0,0.20)] backdrop-blur-xl transition-colors hover:border-blue-400/30 sm:p-7"
                >
                  <div className="pointer-events-none absolute -right-20 -top-24 h-52 w-52 rounded-full bg-blue-500/10 blur-[95px] opacity-0 transition-opacity duration-500 group-hover:opacity-100" />
                  <div className="relative grid gap-6 xl:grid-cols-[260px_minmax(0,1fr)]">
                    <header className="text-left">
                      <div className="flex items-center gap-3">
                        <span className="grid h-12 w-12 place-items-center rounded-2xl bg-blue-500/10 text-[20px] text-blue-400 ring-1 ring-blue-300/10">
                          <Icon />
                        </span>
                        <div className="font-mono text-[11px] uppercase tracking-[0.22em] text-blue-400">
                          {String(idx + 1).padStart(2, '0')} / 07
                        </div>
                      </div>
                      <h3 className="mt-5 font-display text-[24px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[30px]">
                        {cat.title}
                      </h3>
                      <p className="mt-2 text-[13px] text-ink-400">{cat.kicker}</p>
                      <div className="mt-6 hidden max-w-[210px] border-t border-white/10 pt-4 text-[12px] leading-relaxed text-ink-500 xl:block">
                        每个 brief 都对应一类真实可问的问题，输出不追求完美答案，而是给出证据链和风险边界。
                      </div>
                    </header>

                    <div className="space-y-3">
                      {cat.items.map((it, itemIdx) => (
                        <div
                          key={it.q}
                          className="grid gap-3 rounded-2xl border border-white/[0.06] bg-white/[0.025] p-4 text-left transition-colors group-hover:border-white/[0.09] sm:grid-cols-[minmax(0,1fr)_220px] sm:items-center"
                        >
                          <div>
                            <div className="flex items-start gap-2.5">
                              <IconArrowRight className="mt-1 shrink-0 text-blue-400" />
                              <p className="text-[14px] font-700 leading-snug text-ink-850 sm:text-[15px]">
                                {it.q}
                              </p>
                            </div>
                            <p className="mt-2 pl-6 text-[12.5px] leading-relaxed text-ink-500">
                              {it.deliver}
                            </p>
                          </div>
                          <div className="flex flex-wrap gap-2 sm:justify-end">
                            <span className="rounded-full border border-blue-300/15 bg-blue-500/[0.07] px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.12em] text-blue-300">
                              {labels[itemIdx] || 'Evidence brief'}
                            </span>
                            <span className="rounded-full border border-white/10 bg-white/[0.03] px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.12em] text-ink-400">
                              Traceable
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                </article>
              </Reveal>
            )
          })}
        </div>
      </div>
    </section>
  )
}
