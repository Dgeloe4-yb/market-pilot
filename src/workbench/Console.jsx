import { motion } from 'framer-motion'
import {
  CLARIFY, TODOS, PANEL, INTERVIEW_LINES, REPORT,
} from '../data.js'
import { IconCheck, IconMic, IconDoc, IconPlay, IconSparkle } from '../components/Icons.jsx'

function Spinner({ label }) {
  return (
    <div className="flex items-center gap-2 text-[13px] text-ink-500">
      <span className="flex gap-1">
        {[0, 1, 2].map((i) => (
          <span key={i} className="dot-pulse h-1.5 w-1.5 rounded-full bg-blue-500" style={{ animationDelay: `${i * 0.16}s` }} />
        ))}
      </span>
      {label}
    </div>
  )
}

function EmptyConsole() {
  return (
    <div className="flex h-full flex-col items-center justify-center text-center">
      <div className="grid h-14 w-14 place-items-center rounded-2xl bg-blue-50 text-blue-400">
        <IconSparkle className="text-[26px]" />
      </div>
      <p className="mt-4 text-[14px] font-600 text-ink-600">研究产出将在此展示</p>
      <p className="mt-1 text-[12.5px] text-ink-400">报告、Panel、访谈与播客会实时出现在这里</p>
    </div>
  )
}

function Clarify() {
  return (
    <div>
      <div className="flex gap-1 border-b border-ink-100 pb-3">
        {CLARIFY.tabs.map((t, i) => (
          <span
            key={t}
            className={`rounded-full px-3 py-1.5 text-[12.5px] font-600 ${
              i === 0 ? 'bg-blue-50 text-blue-600' : 'text-ink-400'
            }`}
          >
            {t}
          </span>
        ))}
      </div>
      <p className="mt-4 text-[14px] leading-relaxed text-ink-700">{CLARIFY.question}</p>
      <div className="mt-4 space-y-2">
        {CLARIFY.options.map((o, i) => (
          <button
            key={i}
            className="flex w-full items-center gap-3 rounded-2xl border border-ink-200 bg-surface px-4 py-3 text-left text-[13.5px] text-ink-700 transition-colors hover:border-blue-300 hover:bg-blue-50/50"
          >
            <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full border border-ink-300 text-[11px] font-700 text-ink-400">
              {String.fromCharCode(65 + i)}
            </span>
            {o}
          </button>
        ))}
      </div>
      <div className="mt-4 flex gap-2">
        <button className="flex-1 rounded-xl border border-ink-200 py-2.5 text-[13px] font-600 text-ink-600 hover:bg-ink-50">直接补充</button>
        <button className="flex-1 rounded-xl bg-blue-500 py-2.5 text-[13px] font-600 text-white hover:bg-blue-600">确认并继续</button>
      </div>
    </div>
  )
}

function Plan() {
  return (
    <div>
      <div className="rounded-2xl border border-blue-100 bg-blue-50/40 p-4">
        <div className="text-[13px] font-700 text-blue-700">研究计划 · 国潮气泡水广告创意测试</div>
        <p className="mt-1.5 text-[12.5px] leading-relaxed text-ink-600">
          通过两轮共 10 人深度访谈,对比三版广告创意在 Z 世代尝鲜人群中的第一反应与购买意向,产出投放建议。
        </p>
      </div>
      <ol className="mt-4 space-y-3">
        {TODOS.map((t, i) => (
          <li key={i} className="flex gap-3">
            <span className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full text-[11px] ${
              t.done ? 'bg-blue-500 text-white' : 'border border-dashed border-ink-300 text-ink-400'
            }`}>
              {t.done ? <IconCheck className="text-[12px]" /> : i + 1}
            </span>
            <div>
              <div className="text-[13.5px] font-600 text-ink-800">{t.title}</div>
              <div className="mt-0.5 text-[12px] leading-snug text-ink-500">
                <span className="font-mono text-blue-500">{t.tool}</span> · {t.desc}
              </div>
            </div>
          </li>
        ))}
      </ol>
    </div>
  )
}

function Building({ label }) {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-4">
      <div className="relative h-16 w-16">
        <span className="absolute inset-0 animate-ping rounded-full bg-blue-200/60" />
        <span className="relative grid h-16 w-16 place-items-center rounded-full bg-blue-50 text-blue-500">
          <IconSparkle className="text-[26px]" />
        </span>
      </div>
      <Spinner label={label} />
    </div>
  )
}

function Personas() {
  return (
    <div>
      <div className="mb-3 flex items-center justify-between">
        <span className="text-[13px] font-700 text-ink-800">已匹配 {PANEL.count} 个 AI 人设</span>
        <span className="text-[12px] text-blue-500">查看详情</span>
      </div>
      <div className="grid grid-cols-2 gap-2.5">
        {PANEL.members.map((m) => (
          <motion.div
            key={m.name}
            initial={{ opacity: 0, scale: 0.96 }}
            animate={{ opacity: 1, scale: 1 }}
            className="rounded-2xl border border-ink-200 bg-surface p-3"
          >
            <div className="flex items-center gap-2">
              <span className="grid h-9 w-9 place-items-center rounded-xl bg-blue-50 text-[18px]">{m.emoji}</span>
              <div className="min-w-0">
                <div className="truncate text-[13px] font-700 text-ink-800">{m.name}</div>
                <div className="truncate text-[11px] text-ink-400">{m.city} · {m.tag}</div>
              </div>
            </div>
          </motion.div>
        ))}
      </div>
    </div>
  )
}

function Interview() {
  return (
    <div className="flex h-full flex-col">
      <div className="mb-2 inline-flex w-fit items-center gap-1.5 rounded-full bg-blue-50 px-2.5 py-1 text-[12px] font-600 text-blue-600">
        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-blue-500" /> 访谈进行中 · 第 7 / 10 轮
      </div>
      <div className="flex-1 space-y-3 overflow-y-auto pr-1">
        {INTERVIEW_LINES.map((l, i) => (
          <motion.div
            key={i}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: i * 0.12 }}
            className={`flex gap-2.5 ${l.who === 'ai' ? '' : 'flex-row-reverse'}`}
          >
            <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-xl text-[16px] ${
              l.who === 'ai' ? 'bg-ink-900 text-white' : 'bg-blue-50'
            }`}>
              {l.who === 'ai' ? '🧭' : l.emoji}
            </span>
            <div className={`max-w-[78%] rounded-2xl px-3.5 py-2.5 text-[13px] leading-relaxed ${
              l.who === 'ai'
                ? 'rounded-tl-md bg-ink-100 text-ink-700'
                : 'rounded-tr-md bg-blue-500 text-white'
            }`}>
              <div className={`mb-0.5 text-[11px] font-600 ${l.who === 'ai' ? 'text-ink-400' : 'text-blue-100'}`}>{l.name}</div>
              {l.text}
            </div>
          </motion.div>
        ))}
        <Spinner label="林小满 正在输入…" />
      </div>
    </div>
  )
}

function Report() {
  return (
    <div className="overflow-y-auto pr-1">
      {/* magazine cover */}
      <div className="relative overflow-hidden rounded-2xl border border-ink-200">
        <div className="aspect-[16/10] bg-gradient-to-br from-blue-400 via-blue-500 to-blue-700 p-5">
          <div className="font-mono text-[10px] uppercase tracking-[0.3em] text-white/70">Market Pilot · Insights</div>
          <div className="mt-8 font-display text-[30px] font-800 leading-none text-white">{REPORT.cover}</div>
          <div className="mt-2 text-[13px] text-white/85">{REPORT.coverZh}</div>
        </div>
      </div>
      <div className="mt-3 text-[11px] font-600 text-ink-400">设计哲学 · {REPORT.philosophy}</div>
      <div className="mt-3 space-y-2.5">
        {REPORT.findings.map((f, i) => (
          <motion.div
            key={i}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: i * 0.1 }}
            className="rounded-2xl border border-ink-200 bg-surface p-4"
          >
            <span className="inline-block rounded-full bg-blue-50 px-2 py-0.5 text-[11px] font-700 text-blue-600">{f.tag}</span>
            <p className="mt-2 text-[13px] leading-relaxed text-ink-700">{f.text}</p>
          </motion.div>
        ))}
      </div>
    </div>
  )
}

function Podcast() {
  return (
    <div className="flex h-full flex-col">
      <div className="relative overflow-hidden rounded-2xl border border-ink-200">
        <div className="aspect-[16/9] bg-gradient-to-br from-rose-300 via-orange-200 to-blue-300 p-5">
          <div className="font-display text-[26px] font-800 leading-none text-white drop-shadow">{REPORT.cover}</div>
          <div className="mt-1.5 text-[12px] text-white/90">一期 10 分钟 · 国潮气泡水广告创意洞察</div>
        </div>
      </div>
      <div className="mt-4 flex items-center gap-3 rounded-2xl border border-ink-200 bg-surface p-3">
        <button className="grid h-11 w-11 place-items-center rounded-full bg-blue-500 text-white">
          <IconPlay className="text-[20px]" />
        </button>
        <div className="flex-1">
          <div className="text-[13px] font-700 text-ink-800">EARLY JOURNEY · EP.01</div>
          <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-ink-100">
            <div className="h-full w-1/3 rounded-full bg-blue-500" />
          </div>
        </div>
        <span className="font-mono text-[11px] text-ink-400">03:12 / 10:04</span>
      </div>
      <div className="mt-4 flex items-center gap-2 text-[12px] text-ink-400">
        <IconMic className="text-blue-500" /> 双主播对谈 · 由本次研究自动脚本生成
      </div>
    </div>
  )
}

const HEADERS = {
  empty: { label: 'Console', icon: IconSparkle },
  clarify: { label: '澄清', icon: IconDoc },
  plan: { label: '研究计划', icon: IconDoc },
  design: { label: '研究方案', icon: IconDoc },
  personas: { label: '人设库', icon: IconDoc },
  panel: { label: 'Panel', icon: IconDoc },
  interview: { label: '访谈', icon: IconDoc },
  report: { label: '报告', icon: IconDoc },
  podcast: { label: '播客', icon: IconMic },
}

export default function Console({ view }) {
  const head = HEADERS[view] || HEADERS.empty
  return (
    <div className="flex h-full flex-col overflow-hidden rounded-3xl border-2 border-blue-200 bg-surface shadow-[0_0_0_4px_rgba(0,102,255,0.04)]">
      <div className="flex items-center justify-between border-b border-ink-100 px-4 py-3">
        <span className="inline-flex items-center gap-1.5 rounded-lg bg-ink-50 px-2.5 py-1.5 text-[12.5px] font-700 text-ink-700">
          <head.icon className="text-blue-500" /> {head.label}
        </span>
        <span className="font-mono text-[11px] text-ink-300">research-output</span>
      </div>
      <div className="flex-1 overflow-hidden p-4">
        {view === 'empty' && <EmptyConsole />}
        {view === 'clarify' && <Clarify />}
        {view === 'plan' && <Plan />}
        {view === 'design' && <Building label="正在设计研究方案…" />}
        {view === 'personas' && <Personas />}
        {view === 'panel' && <Building label="正在构建 Panel…" />}
        {view === 'interview' && <Interview />}
        {view === 'report' && <Report />}
        {view === 'podcast' && <Podcast />}
      </div>
    </div>
  )
}
