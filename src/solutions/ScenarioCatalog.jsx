import { useEffect, useRef, useState } from 'react'
import Reveal from '../components/Reveal.jsx'
import {
  IconSparkle, IconCoin, IconUsers, IconBolt, IconCompass, IconChart, IconDoc, IconArrowRight,
} from '../components/Icons.jsx'
import { canRunAnimation, readAnimationProfile } from '../performance/animationPolicy.js'
import { getScenarioCategories } from './data.js'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'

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
const ZH_FRAME_LABELS = [
  ['Hook 排序', '卖点证据', 'A/B 改写'], ['价格阈值', '风险话术', '订阅阻力'], ['人群地图', '定位证据', '顾虑地图'], ['概念匹配', '需求证据', '功能优先级'], ['转换触发', '流失原因', '机会缺口'], ['渠道地图', '信任来源', '情绪基线'], ['受众简报', '假设检查', '提案证据'],
]

function BriefFrame({ cat, idx, activeIndex, zh }) {
  const Icon = ICONS[cat.icon]
  const labels = (zh ? ZH_FRAME_LABELS : FRAME_LABELS)[idx] || []
  const distance = Math.abs(activeIndex - idx)
  const active = distance < 0.5

  return (
    <article
      className="sol-film-frame"
      style={{
        opacity: Math.max(0.5, 1 - distance * 0.18),
      }}
    >
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-center gap-3">
          <span className="grid h-12 w-12 place-items-center rounded-2xl bg-blue-500/10 text-[20px] text-blue-400 ring-1 ring-blue-300/10">
            <Icon />
          </span>
            <div className="text-left">
              <div className="font-mono text-[10px] uppercase tracking-[0.2em] text-blue-300">
              {zh ? '场景' : 'frame'} {String(idx + 1).padStart(2, '0')} / 7+
              </div>
            <h3 className="mt-2 font-display text-[26px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[34px]">
              {cat.title}
            </h3>
            <p className="mt-1 text-[13px] text-ink-400">{cat.kicker}</p>
          </div>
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
                {labels[itemIdx] || (zh ? '证据简报' : 'Evidence brief')}
              </span>
            </div>
          </div>
        ))}
      </div>

      <div className="mt-7 flex flex-wrap items-center justify-between gap-3 border-t border-white/[0.08] pt-4">
        <div className="font-mono text-[10px] uppercase tracking-[0.18em] text-ink-400">
          {zh ? '演示 · 隐私安全 · 证据可追溯' : 'demo · privacy-safe · evidence-linked'}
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
  const { locale } = useLocale()
  const zh = isZh(locale)
  const categories = getScenarioCategories(locale)
  const filmRef = useRef(null)
  const [activeIndex, setActiveIndex] = useState(0)
  const [pinned, setPinned] = useState(false)

  function updateActiveIndex() {
    const el = filmRef.current
    if (!el) return
    const maxScroll = Math.max(1, el.scrollWidth - el.clientWidth)
    const progress = el.scrollLeft / maxScroll
    setActiveIndex(Math.round(progress * (categories.length - 1)))
  }

  function scrollByFrame(direction) {
    const el = filmRef.current
    if (!el) return
    setPinned(true)
    const frame = el.querySelector('.sol-film-frame')
    const amount = frame ? frame.getBoundingClientRect().width + 28 : el.clientWidth * 0.75
    el.scrollBy({ left: direction * amount, behavior: 'smooth' })
  }

  useEffect(() => {
    if (pinned || typeof window === 'undefined') return undefined

    const el = filmRef.current
    if (!el) return undefined

    let frameId = 0
    let last = 0
    let autoScrollLeft = el.scrollLeft
    let profile = readAnimationProfile(window)
    let documentVisible = document.visibilityState !== 'hidden'
    let inViewport = typeof window.IntersectionObserver !== 'function'
    const speed = 18

    function stopAnimation() {
      if (frameId) window.cancelAnimationFrame(frameId)
      frameId = 0
      last = 0
    }

    function shouldRun() {
      return canRunAnimation(profile, { inViewport, documentVisible })
        && el.scrollWidth > el.clientWidth
    }

    function tick(now) {
      if (!shouldRun()) {
        el.classList.remove('is-auto-scrolling')
        stopAnimation()
        return
      }

      if (!last) last = now
      const delta = Math.min(64, now - last) / 1000
      const maxScroll = el.scrollWidth - el.clientWidth
      autoScrollLeft = maxScroll > 0 && autoScrollLeft >= maxScroll - 1
        ? 0
        : autoScrollLeft + speed * delta
      el.scrollLeft = autoScrollLeft

      last = now
      frameId = window.requestAnimationFrame(tick)
    }

    function startAnimation() {
      if (!frameId && shouldRun()) {
        autoScrollLeft = el.scrollLeft
        frameId = window.requestAnimationFrame(tick)
      }
    }

    function syncRuntime() {
      const running = shouldRun()
      el.classList.toggle('is-auto-scrolling', running)
      if (running) startAnimation()
      else stopAnimation()
    }

    function handleVisibilityChange() {
      documentVisible = document.visibilityState !== 'hidden'
      syncRuntime()
    }

    function handlePolicyChange() {
      profile = readAnimationProfile(window)
      autoScrollLeft = el.scrollLeft
      syncRuntime()
    }

    const observer = typeof window.IntersectionObserver === 'function'
      ? new window.IntersectionObserver(([entry]) => {
        inViewport = entry.isIntersecting
        syncRuntime()
      }, { threshold: 0.1 })
      : null

    observer?.observe(el)
    document.addEventListener('visibilitychange', handleVisibilityChange)
    window.addEventListener('resize', handlePolicyChange)
    syncRuntime()

    return () => {
      stopAnimation()
      el.classList.remove('is-auto-scrolling')
      observer?.disconnect()
      document.removeEventListener('visibilitychange', handleVisibilityChange)
      window.removeEventListener('resize', handlePolicyChange)
    }
  }, [pinned])

  return (
    <section id="ch-catalog" className="relative mx-auto max-w-6xl px-5 pb-20 pt-8 sm:px-8">
      <Reveal className="mx-auto max-w-2xl text-center">
        <div className="font-mono text-[12px] font-600 uppercase tracking-[0.28em] text-blue-400">{zh ? '7+ 类研究目的' : '7+ research motions'}</div>
        <h2 className="mt-3 font-display text-[30px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[38px]">
          {zh ? 'Market Pilot 能回答什么？' : 'What can Market Pilot answer?'}
        </h2>
      </Reveal>

      <div className="mt-10">
        <div className="flex items-center justify-between border-b border-white/[0.08] pb-5">
          <div className="font-mono text-[10px] uppercase tracking-[0.22em] text-ink-400">
            {zh ? '研究场景胶片' : 'Research film strip'}
          </div>
          <div className="flex items-center gap-3">
            <div className="font-mono text-[10px] uppercase tracking-[0.22em] text-blue-300">
              {String(activeIndex + 1).padStart(2, '0')} / 7+
            </div>
            <button
              type="button"
              onClick={() => setPinned((value) => !value)}
              className={`grid h-8 w-8 place-items-center rounded-full border transition-colors ${
                pinned
                  ? 'border-blue-300/35 bg-blue-500/12'
                  : 'border-white/10 bg-white/[0.03] hover:border-blue-300/30'
              }`}
              aria-label={pinned ? (zh ? '恢复自动滚动' : 'Resume auto scroll') : (zh ? '固定场景胶片' : 'Pin film strip')}
            >
              <span className={`h-2 w-2 rounded-full ${pinned ? 'bg-blue-300' : 'bg-ink-400'}`} />
            </button>
          </div>
        </div>

        <div className="relative mt-8">
          <div className="pointer-events-none absolute inset-y-0 left-0 z-20 w-10 bg-gradient-to-r from-canvas to-transparent lg:w-20" />
          <div className="pointer-events-none absolute inset-y-0 right-0 z-20 w-10 bg-gradient-to-l from-canvas to-transparent lg:w-20" />
          <button
            type="button"
            onClick={() => scrollByFrame(-1)}
            className="sol-film-nav sol-film-nav-left"
            aria-label={zh ? '上一个场景' : 'Previous scenario'}
          >
            <IconArrowRight className="rotate-180" />
          </button>
          <button
            type="button"
            onClick={() => scrollByFrame(1)}
            className="sol-film-nav sol-film-nav-right"
            aria-label={zh ? '下一个场景' : 'Next scenario'}
          >
            <IconArrowRight />
          </button>
          <div
            ref={filmRef}
            onScroll={updateActiveIndex}
            onPointerDown={() => setPinned(true)}
            onWheel={(event) => {
              if (Math.abs(event.deltaX) > Math.abs(event.deltaY)) setPinned(true)
            }}
            className="sol-film-viewport"
          >
            {categories.map((cat, idx) => (
              <BriefFrame key={cat.key} cat={cat} idx={idx} activeIndex={activeIndex} zh={zh} />
            ))}
          </div>
        </div>

        <div className="mt-7 flex items-center gap-2">
          {categories.map((cat, idx) => (
            <button
              key={cat.key}
              type="button"
              onClick={() => {
                const el = filmRef.current
                if (!el) return
                setPinned(true)
                const maxScroll = Math.max(0, el.scrollWidth - el.clientWidth)
                el.scrollTo({
                  left: (idx / Math.max(1, categories.length - 1)) * maxScroll,
                  behavior: 'smooth',
                })
              }}
              className="h-1.5 flex-1 rounded-full bg-white/[0.08]"
              aria-label={cat.title}
            >
              <span
                className="block h-full rounded-full bg-blue-400 transition-opacity"
                style={{ opacity: idx <= activeIndex ? 0.8 : 0 }}
              />
            </button>
          ))}
        </div>
      </div>

    </section>
  )
}
