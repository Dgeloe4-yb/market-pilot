import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import {
  IconArrowRight, IconPaperclip, IconUsers, IconMic, IconCommand,
  IconCompass, IconLayers,
} from '../components/Icons.jsx'
import BlurText from '../components/BlurText.jsx'
import ShinyText from '../components/ShinyText.jsx'
import ProductShowcase from '../components/ProductShowcase.jsx'
import Comparison from '../components/Comparison.jsx'
import StatContrast from '../components/StatContrast.jsx'
import LogoLoop from '../components/LogoLoop.jsx'

const SCENARIOS = [
  { key: 'reputation', label: '整体真实口碑', dot: '#c7c9cf', prompt: '我想看看小红书上，大家对特斯拉的真实口碑到底怎么样。' },
  { key: 'fsd', label: '智驾 / FSD 评价', dot: '#9aa1ee', prompt: '小红书用户怎么评价特斯拉的智能驾驶和 FSD？' },
  { key: 'price', label: '价格与降价态度', dot: '#c7c9cf', prompt: '大家对特斯拉的价格和频繁降价，是什么真实态度？' },
  { key: 'proscons', label: '真实槽点与好评', dot: '#9aa1ee', prompt: '小红书上特斯拉车主最常吐槽、和最满意的点分别是什么？' },
  { key: 'intent', label: '潜在买家关注点', dot: '#c7c9cf', prompt: '想买特斯拉的人，在小红书上最关心、最纠结的是什么？' },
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
  { slug: 'xiaohongshu', name: 'REDnote / 小红书' },
  { slug: 'wechat', name: 'WeChat' },
  { slug: 'telegram', name: 'Telegram' },
  { slug: 'discord', name: 'Discord' },
  { slug: 'bilibili', name: 'Bilibili' },
  { slug: 'sinaweibo', name: 'Weibo / 微博' },
  { slug: 'zhihu', name: 'Zhihu / 知乎' },
  { slug: 'quora', name: 'Quora' },
  { slug: 'tumblr', name: 'Tumblr' },
]

// 选择场景后展示「将使用以下能力」—— 对应真实引擎模块
const TOOLS = [
  { name: '范围 + 能力双闸', fn: 'gate · capability', desc: '先判断问题是否在真实数据域、数据是否足够回答' },
  { name: '真实虚拟用户作答', fn: 'answer', desc: '匹配相关画像，逐人推演态度并引用自己的真实原话' },
  { name: '结构化报告 + 脱敏', fn: 'aggregate · mask', desc: '聚合为可溯源报告，敏感信息定向脱敏后交付' },
]

export default function Home() {
  const navigate = useNavigate()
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
    if (!q) { setHint('请先输入你想研究的问题'); return }   // 空输入不再回退写死示例自动跑
    navigate('/research', { state: { prompt: q } })
  }

  return (
    <div className="relative overflow-hidden">
      {/* 背景点阵已上移到全站 SiteLayout(App.jsx) */}

      <section className="relative mx-auto max-w-4xl px-5 pt-20 pb-10 text-center sm:px-8 sm:pt-28">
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
          拒绝完美的假调研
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
          <BlurText text="对话即洞察" stagger={0.1} startDelay={0.15} />
        </h1>

        <motion.p
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ duration: 0.7, delay: 0.75 }}
          className="mx-auto mt-7 max-w-xl text-[16px] leading-relaxed text-ink-500"
        >
          用真实数据构造智能体 · 每个结论都能溯源对应的真实声音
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
              开始您的研究
            </div>
            <textarea
              value={value}
              onChange={(e) => setValue(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) start()
              }}
              rows={3}
              placeholder="例如:我想看看小红书上,大家对特斯拉的真实反响……"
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
                研究
                <IconArrowRight />
              </button>
            </div>
          </div>
          <div className="mt-2 text-[12px] text-ink-400">
            {hint
              ? <span className="text-red-500">{hint}</span>
              : <>按 <kbd className="rounded border border-ink-200 bg-ink-50 px-1.5 py-0.5 font-mono text-[11px]">⌘ Enter</kbd> 开始 · 演示模式下无需登录</>}
          </div>
        </motion.div>

        {/* Scenario chips */}
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ duration: 0.6, delay: 0.36 }}
          className="mx-auto mt-10 max-w-3xl"
        >
          <div className="mb-3 text-[13px] font-600 text-ink-400">试试这些调研主题（特斯拉）</div>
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
          <div className="mt-10">
            <div className="mb-4 text-[13px] font-600 text-ink-400">数据来源</div>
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
            <div className="mb-2 text-left text-[13px] font-600 text-ink-400">将经过以下真实流水线</div>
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
      <ProductShowcase />

      {/* 分水岭 —— 编的 vs 真抓的 对比 */}
      <Comparison />

      {/* 量变到质变 —— 大数字反差 */}
      <StatContrast />

      {/* credibility strip — mechanism over vanity numbers */}
      <section className="relative mx-auto mt-12 max-w-5xl px-5 sm:px-8">
        <div className="grid grid-cols-2 gap-px overflow-hidden rounded-3xl border border-ink-200 bg-ink-200 sm:grid-cols-4">
          {[
            ['真实', '源自真实平台的公开行为'],
            ['可溯源', '每个标签点回一条真实评论'],
            ['标 NA', '没有证据，绝不编造'],
            ['会拒答', '域外或数据不足时诚实说不知道'],
          ].map(([n, l]) => (
            <div key={l} className="bg-surface px-5 py-7 text-center">
              <div className="font-display text-[26px] font-800 text-ink-900 sm:text-[28px]">{n}</div>
              <div className="mt-1.5 text-[12.5px] leading-snug text-ink-500">{l}</div>
            </div>
          ))}
        </div>
      </section>

      {/* how it works */}
      <section className="relative mx-auto mt-24 max-w-6xl px-5 pb-8 sm:px-8">
        <div className="text-center">
          <div className="text-[13px] font-700 uppercase tracking-[0.2em] text-blue-500">How it works</div>
          <h2 className="mx-auto mt-3 max-w-xl font-display text-[32px] font-800 tracking-tight text-ink-900 sm:text-[40px]">
            一句话进去,一份可溯源的洞察出来
          </h2>
        </div>
        <div className="mt-12 grid gap-5 md:grid-cols-3">
          {[
            { I: IconCompass, t: '采集 · 真实数据', d: '按你的问题，从主流平台采集真实、可溯源、最新的用户声音，并在源头过滤噪声。' },
            { I: IconLayers, t: '治理 · 构建人设', d: '去噪、抽取三元组画像、构建虚拟用户——每个判断都锚定原话，没有证据就标 NA。' },
            { I: IconUsers, t: '提问 · 即得洞察', d: '数百个真实虚拟用户各自表态并引用原话为证，聚合成结构化报告，敏感信息已脱敏。' },
          ].map((s, i) => (
            <motion.div
              key={s.t}
              initial={{ opacity: 0, y: 18 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, margin: '-60px' }}
              transition={{ duration: 0.5, delay: i * 0.08 }}
              className="group relative overflow-hidden rounded-3xl border border-ink-200 bg-surface p-7"
            >
              <div className="absolute right-5 top-5 font-display text-[44px] font-800 text-ink-100">0{i + 1}</div>
              <div className="grid h-12 w-12 place-items-center rounded-2xl bg-blue-50 text-[22px] text-blue-500">
                <s.I />
              </div>
              <div className="mt-5 font-display text-[19px] font-700 text-ink-900">{s.t}</div>
              <p className="mt-2 text-[14px] leading-relaxed text-ink-500">{s.d}</p>
            </motion.div>
          ))}
        </div>

        {/* bridges into the deeper marketing pages — keep Home, Tech, Solutions a connected loop */}
        <div className="mt-10 flex flex-wrap items-center justify-center gap-3">
          <button
            onClick={() => navigate('/tech')}
            className="inline-flex items-center gap-1.5 rounded-full border border-ink-300 bg-surface px-5 py-2.5 text-[14px] font-600 text-ink-700 transition-colors hover:border-blue-300 hover:text-blue-600"
          >
            深入了解技术原理 <IconArrowRight />
          </button>
          <button
            onClick={() => navigate('/solutions')}
            className="inline-flex items-center gap-1.5 rounded-full border border-ink-300 bg-surface px-5 py-2.5 text-[14px] font-600 text-ink-700 transition-colors hover:border-blue-300 hover:text-blue-600"
          >
            查看应用场景 <IconArrowRight />
          </button>
        </div>
      </section>

    </div>
  )
}
