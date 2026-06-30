import Reveal from '../components/Reveal.jsx'
import {
  IconSparkle, IconCoin, IconUsers, IconBolt, IconCompass, IconChart, IconDoc, IconArrowRight,
} from '../components/Icons.jsx'
import { SCENARIO_CATEGORIES } from './data.js'

/* 02 · Evidence Desk —— 每个场景像一张研究桌面：问题 brief、交付物切片、证据票据。
   目标是更有设计感，但仍保持 Market Pilot 的可信、克制、产品实证气质。 */

const ICONS = {
  sparkle: IconSparkle, coin: IconCoin, users: IconUsers, bolt: IconBolt,
  compass: IconCompass, chart: IconChart, doc: IconDoc,
}

const DESK_META = [
  { code: 'HOOK', metric: '3s hold', proof: '原话引用 42 条', risk: '伪卖点剔除' },
  { code: 'PRICE', metric: '$49 edge', proof: '价格反感阈值', risk: '订阅抵触' },
  { code: 'SEG', metric: '4 cohorts', proof: '核心诉求聚类', risk: '错位人群' },
  { code: 'FIT', metric: 'must-have', proof: '需求真伪证据', risk: '功能噱头' },
  { code: 'SWITCH', metric: 'trigger map', proof: '弃购原因链', risk: '竞品锁定' },
  { code: 'GROWTH', metric: 'trust source', proof: '渠道偏好分布', risk: '踩雷词' },
  { code: 'AGENCY', metric: 'pitch ammo', proof: '客户假设校验', risk: '提案空话' },
]

function EvidenceBars({ index }) {
  const base = [68, 44, 82, 56]
  return (
    <div className="space-y-2">
      {base.map((value, i) => (
        <div key={i} className="grid grid-cols-[54px_minmax(0,1fr)_34px] items-center gap-3">
          <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-ink-400">
            S{index + 1}.{i + 1}
          </span>
          <span className="h-1.5 overflow-hidden rounded-full bg-white/[0.06]">
            <span
              className="block h-full rounded-full bg-blue-400/70"
              style={{ width: `${Math.min(92, value + index * 3 - i * 4)}%` }}
            />
          </span>
          <span className="text-right font-mono text-[9px] text-ink-400">
            {Math.min(92, value + index * 3 - i * 4)}%
          </span>
        </div>
      ))}
    </div>
  )
}

function QuoteSlip({ children }) {
  return (
    <div className="rounded-2xl border border-white/[0.08] bg-white/[0.035] p-4 text-left shadow-[0_18px_70px_rgba(0,0,0,0.18)]">
      <div className="font-mono text-[9px] uppercase tracking-[0.18em] text-blue-300/80">receipt</div>
      <p className="mt-2 text-[12.5px] leading-relaxed text-ink-600">{children}</p>
    </div>
  )
}

export default function ScenarioCatalog() {
  return (
    <section id="ch-catalog" className="relative mx-auto max-w-6xl px-5 py-20 sm:px-8">
      <Reveal className="mx-auto max-w-2xl text-center">
        <div className="font-mono text-[12px] font-600 tracking-[0.28em] text-blue-400">7 大场景类</div>
        <h2 className="mt-3 font-display text-[30px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[38px]">
          你能拿它问什么
        </h2>
        <p className="mt-3 text-[14.5px] leading-relaxed text-ink-500">
          不是问题清单，而是一张张研究桌面：问题、证据、交付物和风险边界放在同一个视野里。
        </p>
      </Reveal>

      <div className="mt-14 grid gap-8 lg:grid-cols-[250px_minmax(0,1fr)]">
        <Reveal className="hidden lg:block">
          <aside className="sticky top-24 rounded-[28px] border border-white/10 bg-white/[0.025] p-5 backdrop-blur-xl">
            <div className="font-mono text-[10px] uppercase tracking-[0.22em] text-ink-400">Evidence desk</div>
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

        <div className="space-y-8">
          {SCENARIO_CATEGORIES.map((cat, idx) => {
            const Icon = ICONS[cat.icon]
            const meta = DESK_META[idx]
            return (
              <Reveal key={cat.key} delay={Math.min(idx * 0.035, 0.18)} y={22}>
                <article
                  id={`scenario-${cat.key}`}
                  className="relative overflow-hidden rounded-[34px] border border-white/10 bg-[#111215]/95 p-4 shadow-[0_30px_110px_rgba(0,0,0,0.24)] sm:p-6"
                >
                  <div className="pointer-events-none absolute inset-0 bg-[linear-gradient(rgba(255,255,255,0.035)_1px,transparent_1px),linear-gradient(90deg,rgba(255,255,255,0.03)_1px,transparent_1px)] bg-[size:48px_48px] opacity-40" />
                  <div className="pointer-events-none absolute -right-24 -top-24 h-64 w-64 rounded-full bg-blue-500/10 blur-[110px]" />

                  <div className="relative grid gap-5 xl:grid-cols-[300px_minmax(0,1fr)]">
                    <header className="rounded-[26px] border border-white/[0.08] bg-canvas/45 p-5 text-left">
                      <div className="flex items-center justify-between gap-3">
                        <span className="grid h-12 w-12 place-items-center rounded-2xl bg-blue-500/10 text-[20px] text-blue-400 ring-1 ring-blue-300/10">
                          <Icon />
                        </span>
                        <span className="font-mono text-[11px] uppercase tracking-[0.22em] text-blue-300">
                          {String(idx + 1).padStart(2, '0')} / 07
                        </span>
                      </div>
                      <h3 className="mt-5 font-display text-[25px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[31px]">
                        {cat.title}
                      </h3>
                      <p className="mt-2 text-[13px] text-ink-400">{cat.kicker}</p>

                      <div className="mt-7 grid grid-cols-2 gap-3">
                        <div className="rounded-2xl border border-white/[0.08] bg-white/[0.03] p-3">
                          <div className="font-mono text-[9px] uppercase tracking-[0.16em] text-ink-400">mode</div>
                          <div className="mt-1 font-mono text-[13px] uppercase tracking-[0.12em] text-ink-850">{meta.code}</div>
                        </div>
                        <div className="rounded-2xl border border-white/[0.08] bg-white/[0.03] p-3">
                          <div className="font-mono text-[9px] uppercase tracking-[0.16em] text-ink-400">signal</div>
                          <div className="mt-1 font-mono text-[13px] uppercase tracking-[0.12em] text-blue-300">{meta.metric}</div>
                        </div>
                      </div>
                    </header>

                    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_260px]">
                      <div className="rounded-[28px] border border-white/[0.08] bg-white/[0.035] p-4 sm:p-5">
                        <div className="flex items-center justify-between gap-3 border-b border-white/[0.08] pb-4">
                          <div className="text-left">
                            <div className="font-mono text-[10px] uppercase tracking-[0.18em] text-ink-400">questions to run</div>
                            <div className="mt-1 text-[13px] text-ink-500">真实问题会落到证据链，而不是一句万能回答。</div>
                          </div>
                          <span className="hidden rounded-full border border-blue-300/15 bg-blue-500/[0.08] px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-blue-300 sm:inline-flex">
                            traceable
                          </span>
                        </div>

                        <div className="mt-4 space-y-3">
                          {cat.items.map((it, itemIdx) => (
                            <div
                              key={it.q}
                              className="grid gap-3 rounded-2xl bg-canvas/35 p-4 text-left sm:grid-cols-[minmax(0,1fr)_180px] sm:items-center"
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
                              <div className="rounded-xl border border-white/[0.08] bg-white/[0.035] px-3 py-2">
                                <div className="font-mono text-[9px] uppercase tracking-[0.16em] text-ink-400">
                                  output {itemIdx + 1}
                                </div>
                                <div className="mt-1 text-[12px] font-700 text-blue-300">
                                  {itemIdx === 0 ? meta.proof : itemIdx === 1 ? meta.risk : '证据链交付'}
                                </div>
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>

                      <div className="relative min-h-[280px]">
                        <div className="absolute inset-x-0 top-0 rotate-[-2deg] rounded-[24px] border border-white/[0.08] bg-[#17181c] p-4 shadow-[0_22px_80px_rgba(0,0,0,0.24)]">
                          <div className="flex items-center justify-between">
                            <span className="font-mono text-[9px] uppercase tracking-[0.18em] text-ink-400">sample panel</span>
                            <span className="h-2 w-2 rounded-full bg-blue-400/80" />
                          </div>
                          <div className="mt-4">
                            <EvidenceBars index={idx} />
                          </div>
                        </div>

                        <div className="absolute inset-x-4 top-[112px] rotate-[1.5deg]">
                          <QuoteSlip>
                            "我不是反对这个卖点，但它必须解释为什么现在值得换。"
                          </QuoteSlip>
                        </div>

                        <div className="absolute bottom-0 right-1 w-[82%] rotate-[-1deg] rounded-[22px] border border-blue-300/15 bg-blue-500/[0.07] p-4 text-left shadow-[0_18px_70px_rgba(0,0,0,0.20)]">
                          <div className="font-mono text-[9px] uppercase tracking-[0.18em] text-blue-300">boundary</div>
                          <p className="mt-2 text-[12.5px] leading-relaxed text-ink-600">
                            证据不足时标 NA；有分歧时保留长尾，不把平均值伪装成共识。
                          </p>
                        </div>
                      </div>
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
