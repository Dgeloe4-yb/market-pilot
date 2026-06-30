import { useEffect, useRef, useState } from 'react'
import Reveal from '../components/Reveal.jsx'
import {
  IconSparkle, IconCoin, IconUsers, IconBolt, IconCompass, IconChart, IconDoc, IconArrowRight,
} from '../components/Icons.jsx'
import { SCENARIO_CATEGORIES } from './data.js'

/* 02 · Brief Film Strip —— 纵向滚动驱动横向胶片。
   桌面端是一条研究 brief 胶片带，移动端退化为普通纵向列表，避免任何内容重叠。 */

const ICONS = {
  sparkle: IconSparkle, coin: IconCoin, users: IconUsers, bolt: IconBolt,
  compass: IconCompass, chart: IconChart, doc: IconDoc,
}

const FRAME_LABELS = [
  ['Hook ranking', 'Message proof', 'A/B rewrite'],
  ['Price threshold', 'Risk copy', 'Subscription friction'],
  ['Segment map', 'Positioning proof', 'Objection map'],
  ['Concept fit', 'Demand proof', 'Feature priority'],
  ['Switch trigger', 'Churn reason', 'White-space gap'],
  ['Channel map', 'Trust source', 'Sentiment baseline'],
  ['Audience brief', 'Assumption check', 'Pitch evidence'],
]

function useScrollProgress(ref) {
  const [progress, setProgress] = useState(0)

  useEffect(() => {
    const update = () => {
      const el = ref.current
      if (!el) return
      const rect = el.getBoundingClientRect()
      const max = Math.max(1, rect.height - window.innerHeight)
      setProgress(Math.min(1, Math.max(0, -rect.top / max)))
    }

    update()
    window.addEventListener('scroll', update, { passive: true })
    window.addEventListener('resize', update)
    return () => {
      window.removeEventListener('scroll', update)
      window.removeEventListener('resize', update)
    }
  }, [ref])

  return progress
}

function BriefFrame({ cat, idx, progress }) {
  const Icon = ICONS[cat.icon]
  const labels = FRAME_LABELS[idx] || []
  const distance = Math.abs(progress * (SCENARIO_CATEGORIES.length - 1) - idx)
  const active = distance < 0.52

  return (
    <article
      className="sol-film-frame"
      style={{
        opacity: Math.max(0.42, 1 - distance * 0.22),
        transform: `scale(${active ? 1 : 0.955})`,
      }}
    >
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-center gap-3">
          <span className="grid h-12 w-12 place-items-center rounded-2xl bg-blue-500/10 text-[20px] text-blue-400 ring-1 ring-blue-300/10">
            <Icon />
          </span>
          <div className="text-left">
            <div className="font-mono text-[10px] uppercase tracking-[0.2em] text-blue-300">
              frame {String(idx + 1).padStart(2, '0')} / 07
            </div>
            <h3 className="mt-2 font-display text-[26px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[34px]">
              {cat.title}
            </h3>
            <p className="mt-1 text-[13px] text-ink-400">{cat.kicker}</p>
          </div>
        </div>
        <div className="hidden rounded-full border border-white/10 bg-white/[0.035] px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.16em] text-ink-400 sm:block">
          traceable brief
        </div>
      </div>

      <div className="mt-8 grid gap-3">
        {cat.items.map((it, itemIdx) => (
          <div
            key={it.q}
            className="grid gap-3 rounded-2xl border border-white/[0.07] bg-canvas/35 p-4 text-left sm:grid-cols-[minmax(0,1fr)_190px] sm:items-center"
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
            </div>
          </div>
        ))}
      </div>

      <div className="mt-7 flex flex-wrap items-center justify-between gap-3 border-t border-white/[0.08] pt-4">
        <div className="font-mono text-[10px] uppercase tracking-[0.18em] text-ink-400">
          demo · sanitized · evidence-linked
        </div>
        <div className="flex gap-1.5">
          {cat.items.map((_, itemIdx) => (
            <span
              key={itemIdx}
              className="h-1.5 w-8 rounded-full bg-blue-400/60"
              style={{ opacity: active ? 0.85 - itemIdx * 0.16 : 0.28 }}
            />
          ))}
        </div>
      </div>
    </article>
  )
}

export default function ScenarioCatalog() {
  const railRef = useRef(null)
  const progress = useScrollProgress(railRef)
  const activeIndex = Math.round(progress * (SCENARIO_CATEGORIES.length - 1))
  const translate = progress * (SCENARIO_CATEGORIES.length - 1) * -76

  return (
    <section id="ch-catalog" className="relative mx-auto max-w-6xl px-5 py-20 sm:px-8">
      <Reveal className="mx-auto max-w-2xl text-center">
        <div className="font-mono text-[12px] font-600 tracking-[0.28em] text-blue-400">7 大场景类</div>
        <h2 className="mt-3 font-display text-[30px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[38px]">
          你能拿它问什么
        </h2>
        <p className="mt-3 text-[14.5px] leading-relaxed text-ink-500">
          像浏览一条研究胶片：每一帧是一类可直接开跑的 brief，问题会被转成可溯源交付物。
        </p>
      </Reveal>

      <div ref={railRef} className="sol-film-scroll mt-14 hidden lg:block">
        <div className="sticky top-20 h-[calc(100vh-96px)] min-h-[650px] overflow-hidden">
          <div className="flex items-center justify-between border-b border-white/[0.08] pb-5">
            <div className="font-mono text-[10px] uppercase tracking-[0.22em] text-ink-400">
              Research film strip
            </div>
            <div className="font-mono text-[10px] uppercase tracking-[0.22em] text-blue-300">
              {String(activeIndex + 1).padStart(2, '0')} / 07
            </div>
          </div>

          <div className="relative mt-8 h-[520px]">
            <div className="pointer-events-none absolute inset-y-0 left-0 z-20 w-24 bg-gradient-to-r from-canvas to-transparent" />
            <div className="pointer-events-none absolute inset-y-0 right-0 z-20 w-24 bg-gradient-to-l from-canvas to-transparent" />
            <div
              className="flex h-full gap-7 will-change-transform"
              style={{
                transform: `translate3d(calc(${translate}vw + ${progress * 80}px), 0, 0)`,
                transition: 'transform 120ms linear',
              }}
            >
              {SCENARIO_CATEGORIES.map((cat, idx) => (
                <BriefFrame key={cat.key} cat={cat} idx={idx} progress={progress} />
              ))}
            </div>
          </div>

          <div className="mt-7 flex items-center gap-2">
            {SCENARIO_CATEGORIES.map((cat, idx) => (
              <span
                key={cat.key}
                className="h-1.5 flex-1 rounded-full bg-white/[0.08]"
                aria-label={cat.title}
              >
                <span
                  className="block h-full rounded-full bg-blue-400 transition-opacity"
                  style={{ opacity: idx <= activeIndex ? 0.8 : 0 }}
                />
              </span>
            ))}
          </div>
        </div>
      </div>

      <div className="mt-12 space-y-5 lg:hidden">
        {SCENARIO_CATEGORIES.map((cat, idx) => (
          <Reveal key={cat.key} delay={Math.min(idx * 0.035, 0.18)}>
            <BriefFrame cat={cat} idx={idx} progress={idx / Math.max(1, SCENARIO_CATEGORIES.length - 1)} />
          </Reveal>
        ))}
      </div>
    </section>
  )
}
