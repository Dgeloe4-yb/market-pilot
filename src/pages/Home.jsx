import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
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

const SCENARIOS = [
  { key: 'reputation', label: 'Real reputation', dot: '#c7c9cf', prompt: 'What do people on REDnote really think about Tesla?' },
  { key: 'fsd', label: 'Autopilot / FSD', dot: '#9aa1ee', prompt: 'How do REDnote users talk about Tesla Autopilot and FSD?' },
  { key: 'price', label: 'Price and discounts', dot: '#c7c9cf', prompt: 'How do people feel about Tesla pricing and frequent discounts?' },
  { key: 'proscons', label: 'What people love and hate', dot: '#9aa1ee', prompt: 'What do Tesla owners on REDnote complain about most, and what do they like most?' },
  { key: 'intent', label: 'Buyer concerns', dot: '#c7c9cf', prompt: 'What do potential Tesla buyers on REDnote care about, hesitate over, and compare?' },
]
// 数据来源平台(logo 墙)—— 单色处理,贴合产品色调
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

// 选择场景后展示「将使用以下能力」—— 对应真实引擎模块
const TOOLS = [
  { name: 'Scope and signal gate', fn: 'gate · capability', desc: 'Check whether the question fits real data and has enough signal.' },
  { name: 'Respondent simulation', fn: 'answer', desc: 'Match real profiles, infer each response, and cite source evidence.' },
  { name: 'Report and redaction', fn: 'aggregate · mask', desc: 'Synthesize a traceable report and remove sensitive identifiers.' },
]

export default function Home() {
  const navigate = useNavigate()
  const { user, loading } = useAuth()
  const [value, setValue] = useState('')
  const [active, setActive] = useState(null)

  const [hint, setHint] = useState('')
  const pick = (s) => {
    setActive(s.key)
    setValue(s.prompt)
    setHint('')
  }
  const start = () => {
    const q = value.trim()
    if (!q) { setHint('Enter a research question first.'); return }   // 空输入不再回退写死示例自动跑
    if (loading) { setHint('Checking your sign-in status. One moment.'); return }
    saveResearchPrompt(q)
    if (user) navigate('/research', { state: { prompt: q } })
    else navigate('/login', { state: { from: { pathname: '/research', state: { prompt: q } } } })
  }

  return (
    <div className="relative overflow-hidden">
      {/* 背景点阵已上移到全站 SiteLayout(App.jsx) */}

      <ScrollRails />

      <section id="ch-hero" className="relative mx-auto max-w-4xl px-5 pt-20 pb-10 text-center sm:px-8 sm:pt-28">
        {/* 标题后方的靛蓝辉光(Linear 招牌) */}
        <div className="pointer-events-none absolute left-1/2 top-28 -z-0 h-[280px] w-[640px] max-w-[90vw] -translate-x-1/2 rounded-full bg-blue-500/20 blur-[130px]" />

        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5 }}
          className="inline-flex items-center gap-2 rounded-full border border-blue-200 bg-blue-50/70 px-3.5 py-1.5 text-[13px] font-600 text-blue-600"
        >
          <span className="relative flex h-2 w-2">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-blue-400 opacity-75" />
            <span className="relative inline-flex h-2 w-2 rounded-full bg-blue-500" />
          </span>
          Stop trusting perfect fake research
        </motion.div>

        {/* 英文 kicker —— 一道高光横扫 */}
        <motion.div
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, delay: 0.05 }}
          className="mt-9"
        >
          <ShinyText
            text="Insight, by conversation."
            speed={6}
            className="font-display text-[18px] font-600 tracking-[0.18em] sm:text-[21px]"
          />
        </motion.div>

        {/* 中文巨幕标题 —— 思源宋体,逐字从模糊到清晰 */}
        <h1 className="mx-auto mt-3 font-display text-[60px] font-800 leading-[1.04] tracking-tight text-ink-900 sm:text-[92px]">
          <BlurText text="Ask the market" stagger={0.065} startDelay={0.15} />
        </h1>

        <motion.p
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ duration: 0.7, delay: 0.75 }}
          className="mx-auto mt-7 max-w-xl text-[16px] leading-relaxed text-ink-500"
        >
          Build respondent panels from real social voices, then turn them into research you can trace.
        </motion.p>

        {/* Input box */}
        <motion.div
          initial={{ opacity: 0, y: 18 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5, delay: 0.26 }}
          className="mx-auto mt-9 max-w-2xl"
        >
          <div className="group rounded-[22px] border border-white/10 bg-white/[0.05] p-2 shadow-[0_30px_80px_-36px_rgba(0,0,0,0.7),inset_0_1px_0_rgba(255,255,255,0.08)] backdrop-blur-2xl transition-all focus-within:border-blue-400/50 focus-within:bg-white/[0.08]">
            <div className="flex items-center gap-1.5 px-3 pt-2 text-[13px] font-600 text-ink-400">
              <IconCommand className="text-blue-500" />
              Start a research run
            </div>
            <textarea
              value={value}
              onChange={(e) => setValue(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) start()
              }}
              rows={3}
              placeholder="Example: What do REDnote users really think about Tesla?"
              className="w-full resize-none bg-transparent px-3 py-2 text-left text-[15px] leading-relaxed text-ink-800 outline-none placeholder:text-ink-400"
            />
            <div className="flex items-center justify-between px-2 pb-1">
              <div className="flex items-center gap-1 text-ink-400">
                {[IconPaperclip, IconUsers, IconMic].map((I, i) => (
                  <button key={i} className="grid h-9 w-9 place-items-center rounded-xl transition-colors hover:bg-ink-100 hover:text-ink-700">
                    <I className="text-[18px]" />
                  </button>
                ))}
              </div>
              <button
                onClick={start}
                className="inline-flex items-center gap-1.5 rounded-xl bg-blue-500 px-4 py-2.5 text-[14px] font-600 text-white shadow-[0_10px_24px_-10px_rgba(0, 0, 0,0.8)] transition-all hover:bg-blue-600 active:scale-[0.98]"
              >
                Research
                <IconArrowRight />
              </button>
            </div>
          </div>
          <div className="mt-2 text-[12px] text-ink-400">
            {hint
              ? <span className="text-red-500">{hint}</span>
              : <>Press <kbd className="rounded border border-ink-200 bg-ink-50 px-1.5 py-0.5 font-mono text-[11px]">⌘ Enter</kbd> to start. Sign-in is required for full runs.</>}
          </div>
        </motion.div>

        {/* Scenario chips */}
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ duration: 0.6, delay: 0.36 }}
          className="mx-auto mt-10 max-w-3xl"
        >
          <div className="mb-3 text-[13px] font-600 text-ink-400">Try a Tesla research brief</div>
          <div className="flex flex-wrap justify-center gap-2">
            {SCENARIOS.map((s) => (
              <button
                key={s.key}
                onClick={() => pick(s)}
                className={`inline-flex items-center gap-2 rounded-full border px-3.5 py-2 text-[13.5px] font-500 transition-all ${
                  active === s.key
                    ? 'border-blue-300 bg-blue-50 text-blue-700'
                    : 'border-ink-200 bg-surface text-ink-600 hover:border-ink-300 hover:text-ink-900'
                }`}
              >
                <span className="h-2 w-2 rounded-full" style={{ background: s.dot }} />
                {s.label}
              </button>
            ))}
          </div>

          {/* 数据来源 —— 平台 logo 墙 */}
          <div id="ch-sources" className="mt-10">
            <div className="mb-4 text-[13px] font-600 text-ink-400">Data sources</div>
            <LogoLoop logos={SOURCES} />
          </div>
        </motion.div>

        {/* capabilities preview when a scenario is chosen */}
        {active && (
          <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            className="mx-auto mt-7 max-w-2xl"
          >
            <div className="mb-2 text-left text-[13px] font-600 text-ink-400">This run will use the real pipeline</div>
            <div className="grid gap-2 sm:grid-cols-3">
              {TOOLS.map((t) => (
                <div key={t.fn} className="rounded-2xl border border-ink-200 bg-surface p-3 text-left">
                  <div className="font-mono text-[12px] text-blue-500">{t.fn}</div>
                  <div className="mt-1 text-[13.5px] font-600 text-ink-800">{t.name}</div>
                  <div className="mt-1 text-[12px] leading-snug text-ink-500">{t.desc}</div>
                </div>
              ))}
            </div>
          </motion.div>
        )}
      </section>

      {/* 真实流水线 —— 两张产品缩小 mock(过程可信 + 结果可溯源) */}
      <div id="ch-pipeline"><ProductShowcase /></div>

      {/* 分水岭 —— 编的 vs 真抓的 对比 */}
      <div id="ch-diff"><Comparison /></div>

      {/* 量变到质变 —— 大数字反差 */}
      <div id="ch-stats"><StatContrast /></div>

      {/* credibility strip — mechanism over vanity numbers */}
      <section className="relative mx-auto mt-12 max-w-5xl px-5 sm:px-8">
        <div className="grid grid-cols-2 gap-px overflow-hidden rounded-3xl border border-ink-200 bg-ink-200 sm:grid-cols-4">
          {[
            ['Real', 'Grounded in public social behavior'],
            ['Traceable', 'Each claim points back to evidence'],
            ['Says NA', 'No evidence means no invention'],
            ['Refuses', 'Out-of-scope questions are marked clearly'],
          ].map(([n, l]) => (
            <div key={l} className="bg-surface px-5 py-7 text-center">
              <div className="font-display text-[26px] font-800 text-ink-900 sm:text-[28px]">{n}</div>
              <div className="mt-1.5 text-[12.5px] leading-snug text-ink-500">{l}</div>
            </div>
          ))}
        </div>
      </section>

      {/* 通往深层营销页的桥 —— 保持 Home / 技术原理 / 场景 的回环 */}
      <section className="relative mx-auto mt-24 max-w-6xl px-6 pb-8 sm:px-8">
        <div className="flex flex-wrap items-center justify-center gap-4">
          <button
            onClick={() => navigate('/tech')}
            className="inline-flex h-10 items-center gap-2 rounded-full border border-ink-300 bg-surface px-5 text-[14px] font-600 text-ink-700 transition-colors hover:border-blue-300 hover:text-blue-600"
          >
            See how it works <IconArrowRight />
          </button>
          <button
            onClick={() => navigate('/solutions')}
            className="inline-flex h-10 items-center gap-2 rounded-full border border-ink-300 bg-surface px-5 text-[14px] font-600 text-ink-700 transition-colors hover:border-blue-300 hover:text-blue-600"
          >
            Explore use cases <IconArrowRight />
          </button>
        </div>
      </section>

    </div>
  )
}
