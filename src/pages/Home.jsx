import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext.jsx'
import { saveResearchPrompt } from '../auth/researchIntent.js'
import {
  IconArrowRight, IconPaperclip, IconUsers, IconMic, IconCommand,
} from '../components/Icons.jsx'
import BlurText from '../components/BlurText.jsx'
import ShinyText from '../components/ShinyText.jsx'
import ProductShowcase from '../components/ProductShowcase.jsx'
import Comparison from '../components/Comparison.jsx'
import StatContrast from '../components/StatContrast.jsx'
import LogoLoop from '../components/LogoLoop.jsx'
import ScrollRails from '../components/ScrollRails.jsx'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh, t } from '../i18n/copy.js'
import { publicPathForLocale } from '../i18n/locale.js'

const SCENARIOS = [
  { key: 'reputation', label: ['Real reputation', '整体真实口碑'], dot: '#c7c9cf', prompt: ['What do people on REDnote really think about Tesla?', '我想看看小红书上，大家对特斯拉的真实口碑到底怎么样。'] },
  { key: 'fsd', label: ['Autopilot / FSD', '智驾 / FSD 评价'], dot: '#9aa1ee', prompt: ['How do REDnote users talk about Tesla Autopilot and FSD?', '小红书用户怎么评价特斯拉的智能驾驶和 FSD？'] },
  { key: 'price', label: ['Price and discounts', '价格与降价态度'], dot: '#c7c9cf', prompt: ['How do people feel about Tesla pricing and frequent discounts?', '大家对特斯拉的价格和频繁降价，是什么真实态度？'] },
  { key: 'proscons', label: ['What people love and hate', '真实槽点与好评'], dot: '#9aa1ee', prompt: ['What do Tesla owners on REDnote complain about most, and what do they like most?', '小红书上特斯拉车主最常吐槽、和最满意的点分别是什么？'] },
  { key: 'intent', label: ['Buyer concerns', '潜在买家关注点'], dot: '#c7c9cf', prompt: ['What do potential Tesla buyers on REDnote care about, hesitate over, and compare?', '想买特斯拉的人，在小红书上最关心、最纠结的是什么？'] },
]

const SOURCES = [
  { slug: 'facebook', name: 'Facebook' },
  { slug: 'whatsapp', name: 'WhatsApp' },
  { slug: 'snapchat', name: 'Snapchat' },
  { slug: 'pinterest', name: 'Pinterest' },
  { slug: 'reddit', name: 'Reddit' },
  { slug: 'instagram', name: 'Instagram' },
  { slug: 'tiktok', name: 'TikTok' },
  { slug: 'threads', name: 'Threads' },
  { slug: 'linkedin', name: 'LinkedIn' },
  { slug: 'lemon8', name: 'Lemon8' },
  { slug: 'youtube', name: 'YouTube' },
  { slug: 'x', name: 'X / Twitter' },
  { slug: 'xiaohongshu', name: 'REDnote' },
  { slug: 'wechat', name: 'WeChat' },
  { slug: 'telegram', name: 'Telegram' },
  { slug: 'discord', name: 'Discord' },
  { slug: 'bilibili', name: 'Bilibili' },
  { slug: 'sinaweibo', name: 'Weibo' },
  { slug: 'zhihu', name: 'Zhihu' },
  { slug: 'quora', name: 'Quora' },
  { slug: 'tumblr', name: 'Tumblr' },
]

const TOOLS = [
  { name: ['Scope and signal gate', '范围 + 能力双闸'], fn: 'gate / capability', desc: ['Check whether the question fits real data and has enough signal.', '先判断问题是否在真实数据域、数据是否足够回答'] },
  { name: ['Respondent simulation', '真实虚拟用户作答'], fn: 'answer', desc: ['Match real profiles, infer each response, and cite source evidence.', '匹配相关画像，逐人推演态度并引用自己的真实原话'] },
  { name: ['Report and redaction', '结构化报告 + 脱敏'], fn: 'aggregate / mask', desc: ['Synthesize a traceable report and remove sensitive identifiers.', '聚合为可溯源报告，敏感信息定向脱敏后交付'] },
]

export default function Home() {
  const navigate = useNavigate()
  const { locale } = useLocale()
  const zh = isZh(locale)
  const { user, loading } = useAuth()
  const [value, setValue] = useState('')
  const [active, setActive] = useState(null)
  const [hint, setHint] = useState('')

  const pick = (scenario) => {
    setActive(scenario.key)
    setValue(scenario.prompt[zh ? 1 : 0])
    setHint('')
  }

  const start = () => {
    const q = value.trim()
    if (!q) {
      setHint(t(locale, 'home.empty'))
      return
    }
    if (loading) {
      setHint(t(locale, 'home.checking'))
      return
    }
    saveResearchPrompt(q)
    if (user) navigate('/research', { state: { prompt: q } })
    else navigate('/login', { state: { from: { pathname: '/research', state: { prompt: q } } } })
  }

  return (
    <div className="relative overflow-hidden">
      <ScrollRails />

      <section id="ch-hero" className="relative mx-auto max-w-4xl px-5 pt-20 pb-10 text-center sm:px-8 sm:pt-28">
        <div className="pointer-events-none absolute left-1/2 top-28 -z-0 h-[280px] w-[640px] max-w-[90vw] -translate-x-1/2 rounded-full bg-blue-500/20 blur-[130px]" />

        <div className="mp-enter mp-enter-badge inline-flex items-center gap-2 rounded-full border border-blue-200 bg-blue-50/70 px-3.5 py-1.5 text-[13px] font-600 text-blue-600">
          <span className="relative flex h-2 w-2">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-blue-400 opacity-75" />
            <span className="relative inline-flex h-2 w-2 rounded-full bg-blue-500" />
          </span>
          {t(locale, 'home.badge')}
        </div>

        <div className="mp-enter mp-enter-kicker mt-9">
          <ShinyText
            text="Insight, by conversation."
            speed={6}
            className="font-display text-[18px] font-600 tracking-[0.18em] sm:text-[21px]"
          />
        </div>

        <h1 className="mx-auto mt-3 font-display text-[60px] font-800 leading-[1.04] tracking-tight text-ink-900 sm:text-[92px]">
          <BlurText text={t(locale, 'home.title')} stagger={0.065} startDelay={0.15} />
        </h1>

        <p className="mp-enter-copy mx-auto mt-7 max-w-xl text-[16px] leading-relaxed text-ink-500">
          {t(locale, 'home.subtitle')}
        </p>

        <div className="mp-enter mp-enter-input mx-auto mt-9 max-w-2xl">
          <div className="group rounded-[22px] border border-white/10 bg-white/[0.05] p-2 shadow-[0_30px_80px_-36px_rgba(0,0,0,0.7),inset_0_1px_0_rgba(255,255,255,0.08)] backdrop-blur-2xl transition-all focus-within:border-blue-400/50 focus-within:bg-white/[0.08]">
            <div className="flex items-center gap-1.5 px-3 pt-2 text-[13px] font-600 text-ink-400">
              <IconCommand className="text-blue-500" />
              {t(locale, 'home.start')}
            </div>
            <textarea
              value={value}
              onChange={(e) => setValue(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) start()
              }}
              rows={3}
              placeholder={t(locale, 'home.placeholder')}
              className="w-full resize-none bg-transparent px-3 py-2 text-left text-[15px] leading-relaxed text-ink-800 outline-none placeholder:text-ink-400"
            />
            <div className="flex items-center justify-between px-2 pb-1">
              <div className="flex items-center gap-1 text-ink-400">
                {[IconPaperclip, IconUsers, IconMic].map((Icon, index) => (
                  <button key={index} className="grid h-9 w-9 place-items-center rounded-xl transition-colors hover:bg-ink-100 hover:text-ink-700">
                    <Icon className="text-[18px]" />
                  </button>
                ))}
              </div>
              <button
                onClick={start}
                className="inline-flex items-center gap-1.5 rounded-xl bg-blue-500 px-4 py-2.5 text-[14px] font-600 text-white shadow-[0_10px_24px_-10px_rgba(0,0,0,0.8)] transition-all hover:bg-blue-600 active:scale-[0.98]"
              >
                {t(locale, 'home.research')}
                <IconArrowRight />
              </button>
            </div>
          </div>
          <div className="mt-2 text-[12px] text-ink-400">
            {hint
              ? <span className="text-red-500">{hint}</span>
              : <>{zh ? '按' : 'Press'} <kbd className="rounded border border-ink-200 bg-ink-50 px-1.5 py-0.5 font-mono text-[11px]">Cmd/Ctrl Enter</kbd> {t(locale, 'home.shortcut')}</>}
          </div>
        </div>

        <div className="mp-enter-scenarios mx-auto mt-10 max-w-3xl">
          <div className="mb-3 text-[13px] font-600 text-ink-400">{t(locale, 'home.try')}</div>
          <div className="flex flex-wrap justify-center gap-2">
            {SCENARIOS.map((scenario) => (
              <button
                key={scenario.key}
                onClick={() => pick(scenario)}
                className={`inline-flex items-center gap-2 rounded-full border px-3.5 py-2 text-[13.5px] font-500 transition-all ${
                  active === scenario.key
                    ? 'border-blue-300 bg-blue-50 text-blue-700'
                    : 'border-ink-200 bg-surface text-ink-600 hover:border-ink-300 hover:text-ink-900'
                }`}
              >
                <span className="h-2 w-2 rounded-full" style={{ background: scenario.dot }} />
                {scenario.label[zh ? 1 : 0]}
              </button>
            ))}
          </div>

          <div id="ch-sources" className="mt-10">
            <div className="mb-4 text-[13px] font-600 text-ink-400">{t(locale, 'home.sources')}</div>
            <LogoLoop logos={SOURCES} />
          </div>
        </div>

        {active && (
          <div className="mp-enter-capability mx-auto mt-7 max-w-2xl">
            <div className="mb-2 text-left text-[13px] font-600 text-ink-400">{t(locale, 'home.pipeline')}</div>
            <div className="grid gap-2 sm:grid-cols-3">
              {TOOLS.map((tool) => (
                <div key={tool.fn} className="rounded-2xl border border-ink-200 bg-surface p-3 text-left">
                  <div className="font-mono text-[12px] text-blue-500">{tool.fn}</div>
                  <div className="mt-1 text-[13.5px] font-600 text-ink-800">{tool.name[zh ? 1 : 0]}</div>
                  <div className="mt-1 text-[12px] leading-snug text-ink-500">{tool.desc[zh ? 1 : 0]}</div>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      <div id="ch-pipeline"><ProductShowcase /></div>
      <div id="ch-diff"><Comparison /></div>
      <div id="ch-stats"><StatContrast /></div>

      <section className="relative mx-auto mt-12 max-w-5xl px-5 sm:px-8">
        <div className="grid grid-cols-2 gap-px overflow-hidden rounded-3xl border border-ink-200 bg-ink-200 sm:grid-cols-4">
          {(zh ? [
            ['真实', '源自真实平台的公开行为'], ['可溯源', '每个标签点回一条真实评论'], ['标 NA', '没有证据，绝不编造'], ['会拒答', '域外或数据不足时诚实说不知道'],
          ] : [
            ['Real', 'Grounded in public social behavior'], ['Traceable', 'Each claim points back to evidence'], ['Says NA', 'No evidence means no invention'], ['Refuses', 'Out-of-scope questions are marked clearly'],
          ]).map(([number, label]) => (
            <div key={label} className="bg-surface px-5 py-7 text-center">
              <div className="font-display text-[26px] font-800 text-ink-900 sm:text-[28px]">{number}</div>
              <div className="mt-1.5 text-[12.5px] leading-snug text-ink-500">{label}</div>
            </div>
          ))}
        </div>
      </section>

      <section className="relative mx-auto mt-24 max-w-6xl px-6 pb-8 sm:px-8">
        <div className="flex flex-wrap items-center justify-center gap-4">
          <button
            onClick={() => navigate(publicPathForLocale('/tech', locale))}
            className="inline-flex h-10 items-center gap-2 rounded-full border border-ink-300 bg-surface px-5 text-[14px] font-600 text-ink-700 transition-colors hover:border-blue-300 hover:text-blue-600"
          >
            {t(locale, 'home.tech')} <IconArrowRight />
          </button>
          <button
            onClick={() => navigate(publicPathForLocale('/solutions', locale))}
            className="inline-flex h-10 items-center gap-2 rounded-full border border-ink-300 bg-surface px-5 text-[14px] font-600 text-ink-700 transition-colors hover:border-blue-300 hover:text-blue-600"
          >
            {t(locale, 'home.useCases')} <IconArrowRight />
          </button>
        </div>
      </section>
    </div>
  )
}
