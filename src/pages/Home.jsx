import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import {
  IconArrowRight, IconPaperclip, IconUsers, IconMic, IconCommand,
  IconBolt, IconCompass, IconLayers, IconArrowUpRight, IconSparkle,
} from '../components/Icons.jsx'

// 真实可跑的示例问题（全部落在 特斯拉 × 小红书 真实数据域内 → 会真正放行作答）
const DEMO_PROMPT = '我想看看小红书上，大家对特斯拉这款汽车的真实反响。'
const SCENARIOS = [
  { key: 'reputation', label: '整体真实口碑', dot: '#0066ff', prompt: '我想看看小红书上，大家对特斯拉的真实口碑到底怎么样。' },
  { key: 'fsd', label: '智驾 / FSD 评价', dot: '#3385ff', prompt: '小红书用户怎么评价特斯拉的智能驾驶和 FSD？' },
  { key: 'price', label: '价格与降价态度', dot: '#0066ff', prompt: '大家对特斯拉的价格和频繁降价，是什么真实态度？' },
  { key: 'proscons', label: '真实槽点与好评', dot: '#3385ff', prompt: '小红书上特斯拉车主最常吐槽、和最满意的点分别是什么？' },
  { key: 'intent', label: '潜在买家关注点', dot: '#0066ff', prompt: '想买特斯拉的人，在小红书上最关心、最纠结的是什么？' },
]
const SCENARIOS_SOON = [
  { key: 'brands', label: '更多品牌' },
  { key: 'platforms', label: '更多平台' },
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

  const pick = (s) => {
    setActive(s.key)
    setValue(s.prompt)
  }
  const start = () => {
    const q = value.trim() || DEMO_PROMPT
    navigate('/research', { state: { prompt: q } })
  }

  return (
    <div className="relative overflow-hidden">
      {/* atmosphere */}
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[680px] bg-grid [mask-image:linear-gradient(to_bottom,black,transparent)]" />
      <div className="pointer-events-none absolute -left-40 -top-32 h-[460px] w-[460px] rounded-full bg-blue-200/40 blur-[120px]" />
      <div className="pointer-events-none absolute -right-32 top-20 h-[380px] w-[380px] rounded-full bg-blue-100/60 blur-[110px]" />

      <section className="relative mx-auto max-w-4xl px-5 pt-20 pb-10 text-center sm:px-8 sm:pt-28">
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
          真实数据多智能体 · 每个结论都能点回一条真实声音
        </motion.div>

        <motion.h1
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55, delay: 0.06 }}
          className="mx-auto mt-6 max-w-3xl font-display text-[40px] font-800 leading-[1.1] tracking-tight text-ink-900 sm:text-[58px]"
        >
          像与人对话一样,<br className="hidden sm:block" />
          <span className="relative whitespace-nowrap text-blue-500">
            做完一场市场研究
            <svg className="absolute -bottom-2 left-0 w-full" height="10" viewBox="0 0 300 10" fill="none" preserveAspectRatio="none">
              <path d="M2 7C60 2 240 2 298 6" stroke="#0066FF" strokeWidth="3" strokeLinecap="round" opacity="0.4" />
            </svg>
          </span>
        </motion.h1>

        <motion.p
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ duration: 0.6, delay: 0.18 }}
          className="mx-auto mt-7 max-w-xl text-[16px] leading-relaxed text-ink-500"
        >
          Market Pilot 从真实平台数据构建可对话的虚拟用户,问它们,得到有据可查的洞察。
          每个判断都有原话佐证——没有证据,就标注 NA,绝不编造。
        </motion.p>

        {/* Input box */}
        <motion.div
          initial={{ opacity: 0, y: 18 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5, delay: 0.26 }}
          className="mx-auto mt-9 max-w-2xl"
        >
          <div className="group rounded-[22px] border border-ink-200 bg-surface p-2 shadow-[0_30px_70px_-40px_rgba(13,38,76,0.35)] transition-shadow focus-within:border-blue-300 focus-within:shadow-[0_30px_80px_-36px_rgba(0,102,255,0.45)]">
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
                className="inline-flex items-center gap-1.5 rounded-xl bg-blue-500 px-4 py-2.5 text-[14px] font-600 text-white shadow-[0_10px_24px_-10px_rgba(0,102,255,0.8)] transition-all hover:bg-blue-600 active:scale-[0.98]"
              >
                研究
                <IconArrowRight />
              </button>
            </div>
          </div>
          <div className="mt-2 text-[12px] text-ink-400">
            按 <kbd className="rounded border border-ink-200 bg-ink-50 px-1.5 py-0.5 font-mono text-[11px]">⌘ Enter</kbd> 开始 · 演示模式下无需登录
          </div>
        </motion.div>

        {/* Scenario chips */}
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ duration: 0.6, delay: 0.36 }}
          className="mx-auto mt-10 max-w-3xl"
        >
          <div className="mb-3 text-[13px] font-600 text-ink-400">试试这些真实问题（特斯拉 · 小红书）</div>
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
            {SCENARIOS_SOON.map((s) => (
              <span
                key={s.key}
                className="inline-flex items-center gap-2 rounded-full border border-dashed border-ink-200 px-3.5 py-2 text-[13.5px] font-500 text-ink-300"
              >
                {s.label}
                <span className="rounded-full bg-ink-100 px-1.5 py-0.5 text-[10px] text-ink-400">即将开放</span>
              </span>
            ))}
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

      {/* CTA */}
      <section className="relative mx-auto my-24 max-w-6xl px-5 sm:px-8">
        <div className="relative overflow-hidden rounded-[32px] bg-ink-900 px-8 py-16 text-center sm:px-16">
          <div className="pointer-events-none absolute inset-0 bg-dots opacity-[0.5]" />
          <div className="pointer-events-none absolute -right-20 -top-20 h-72 w-72 rounded-full bg-blue-500/30 blur-[90px]" />
          <div className="relative">
            <IconSparkle className="mx-auto text-[28px] text-blue-300" />
            <h2 className="mx-auto mt-4 max-w-xl font-display text-[30px] font-800 leading-tight tracking-tight text-white sm:text-[40px]">
              把下一个决策,交给真实的声音
            </h2>
            <p className="mx-auto mt-4 max-w-md text-[15px] text-ink-300">
              现在就跑一遍真实演示研究,完整体验从提问到可溯源报告的全流程。
            </p>
            <button
              onClick={() => navigate('/research', { state: { prompt: DEMO_PROMPT } })}
              className="mx-auto mt-8 inline-flex items-center gap-2 rounded-full bg-blue-500 px-6 py-3.5 text-[15px] font-600 text-white shadow-[0_16px_40px_-12px_rgba(0,102,255,0.9)] transition-all hover:bg-blue-400 active:scale-[0.98]"
            >
              <IconBolt /> 开始演示研究
              <IconArrowUpRight />
            </button>
          </div>
        </div>
      </section>
    </div>
  )
}
