import { useNavigate } from 'react-router-dom'
import {
  IconUsers, IconLayers, IconTarget, IconArrowRight, IconMic, IconCompass,
  IconDoc, IconCheck, IconShare, IconGrid, IconSparkle, IconList,
} from '../components/Icons.jsx'

/* 三信条 — 真实 / 可溯源 / 不编造（页面的可信度地基） */
const CREEDS = [
  { I: IconSparkle, t: '真实', d: '源自真实平台的公开行为，而非凭空设定的受众。' },
  { I: IconCompass, t: '可溯源', d: '每一个标签，都能点回一条真实评论原文。' },
  { I: IconCheck, t: '不编造', d: '没有证据的维度一律标 NA，宁可不答也不杜撰。' },
]

/* 数据来源 — 三种来源模式（去掉无法证实的 vanity 数字，按能力呈现） */
const SOURCES = [
  { I: IconUsers, t: '公开社媒', d: '从主流社交平台的公开讨论中蒸馏可对话的真实人设，覆盖广泛人群画像。' },
  { I: IconMic, t: '深度访谈', d: '基于真实深度访谈构建，表达更细腻、动机更立体。' },
  { I: IconGrid, t: '私有自建', d: '上传你的第一方用户数据，共建专属、可复用的私有 Panel。' },
]

/* 端到端研究流水线 — 五阶段（横向流程图，匹配既有视觉语汇） */
const PIPE = [
  { I: IconTarget, t: '意图澄清与路由', d: '解析研究目标与样本边界，先判断问题是否在可回答范围内。', meta: '双层范围闸 · 正则秒判 + 模型兜底' },
  { I: IconCompass, t: '动态数据采集', d: '按你的具体问题，决定从哪些平台、抓取哪些真实声音。', meta: '多平台 · query 驱动 · 信噪比闸门' },
  { I: IconLayers, t: '数据治理', d: '去噪、抽取、构建可信人设——我们自研的核心工序。', meta: '去噪 → 三元组画像 → 人设底座' },
  { I: IconUsers, t: '多智能体作答', d: '数百个真实人设各自表态，并引用自己的原话为证。', meta: '逐人推演态度 · 必引原话' },
  { I: IconDoc, t: '报告与脱敏交付', d: '聚合为结构化报告，敏感信息定向脱敏后交付。', meta: '11 节结构化 · 金句墙 · 定向脱敏' },
]

/* 自研数据治理机制 — 三道工序深挖（颗粒度） */
const GOVERN = [
  { n: '01', I: IconList, t: '去噪治理', d: '剔除占位、空洞、纯符号的无效声音，只留有信息量的真实表达。每条增删都留痕、可审计。' },
  { n: '02', I: IconSparkle, t: '三元组画像', d: '每一个判断 = 推断值 + 置信度 + 原话证据。缺乏原话支撑的维度，强制标注 NA。' },
  { n: '03', I: IconUsers, t: '人设底座', d: '硬性剔除零信号的空画像，只保留有真实表达的人。每个虚拟用户都锚定真实背景。' },
]

/* 可靠性护城河 — 写进系统的硬约束 */
const MOAT = [
  { I: IconTarget, t: '两道闸', d: '范围闸只答领域内的问题，能力闸只在数据足够时回答；数据不够，我们诚实地说「不知道」，绝不硬凑。' },
  { I: IconCheck, t: 'NA 纪律', d: '任何缺乏证据的维度一律标 NA。宁可信息少，也不要虚假的丰满。' },
  { I: IconUsers, t: '作答三原则', d: '只推演态度立场，绝不编造没说过的事实，每条结论必须引用人设自己的真实原话。' },
  { I: IconShare, t: '定向脱敏', d: '同一份真实数据，内部可溯源、对外经脱敏。手机号、金额、联系方式精准掩码，公开规格不误伤。' },
]

function Eyebrow({ children }) {
  return <div className="text-[13px] font-700 uppercase tracking-[0.2em] text-blue-500">{children}</div>
}

export default function Tech() {
  const navigate = useNavigate()
  return (
    <div className="relative overflow-hidden">
      <div className="pointer-events-none absolute -right-32 top-10 h-96 w-96 rounded-full bg-blue-500/10 blur-[120px]" />
      <div className="pointer-events-none absolute -left-40 top-[640px] h-96 w-96 rounded-full bg-blue-500/[0.06] blur-[130px]" />

      <div className="relative mx-auto max-w-6xl px-5 py-16 sm:px-8">
        {/* ── Hero ── */}
        <div className="max-w-3xl">
          <Eyebrow>核心技术原理</Eyebrow>
          <h1 className="mt-3 font-display text-[36px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[48px]">
            每一个洞察，<br />都能点回一条真实的声音
          </h1>
          <p className="mt-5 max-w-2xl text-[15px] leading-relaxed text-ink-500">
            Market Pilot 从多个主流平台采集真实、可溯源、最新的用户声音，构建可对话的虚拟用户。
            从一句提问到一份报告，每个判断都有原文佐证——没有证据，就标注 NA，绝不编造。
          </p>
        </div>

        {/* ── 三信条 ── */}
        <div className="mt-10 grid gap-4 sm:grid-cols-3">
          {CREEDS.map((c) => (
            <div key={c.t} className="flex items-start gap-3.5 rounded-2xl border border-ink-200 bg-surface p-5">
              <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-blue-50 text-[19px] text-blue-500"><c.I /></div>
              <div>
                <div className="font-display text-[15px] font-700 text-ink-900">{c.t}</div>
                <p className="mt-1 text-[13px] leading-relaxed text-ink-500">{c.d}</p>
              </div>
            </div>
          ))}
        </div>

        {/* ── 数据来源 ── */}
        <section className="mt-20">
          <Eyebrow>Data Sources</Eyebrow>
          <h2 className="mt-3 font-display text-[26px] font-800 tracking-tight text-ink-900 sm:text-[30px]">真实数据，三种来源</h2>
          <p className="mt-3 max-w-2xl text-[14px] leading-relaxed text-ink-500">
            无论是公开社媒、深度访谈，还是你自己的第一方数据，都被还原成可对话、可追溯的真实人设。
          </p>
          <div className="mt-8 grid gap-5 md:grid-cols-3">
            {SOURCES.map((s) => (
              <div key={s.t} className="rounded-3xl border border-ink-200 bg-surface p-7 transition-transform hover:-translate-y-0.5">
                <div className="grid h-12 w-12 place-items-center rounded-2xl bg-blue-50 text-[22px] text-blue-500"><s.I /></div>
                <div className="mt-5 font-display text-[18px] font-700 text-ink-900">{s.t}</div>
                <p className="mt-2 text-[14px] leading-relaxed text-ink-500">{s.d}</p>
              </div>
            ))}
          </div>
        </section>

        {/* ── 端到端研究流水线（横向流程图） ── */}
        <section className="mt-20">
          <Eyebrow>Pipeline</Eyebrow>
          <h2 className="mt-3 font-display text-[26px] font-800 tracking-tight text-ink-900 sm:text-[30px]">端到端研究流水线</h2>
          <p className="mt-3 max-w-2xl text-[14px] leading-relaxed text-ink-500">
            一句话 query 进，结构化报告出——全程真实、可溯源，每一步都为「不编造」服务。
          </p>

          <div className="mt-9 grid gap-4 md:grid-cols-2 lg:grid-cols-5">
            {PIPE.map((p, i) => (
              <div key={p.t} className="relative flex flex-col rounded-2xl border border-ink-200 bg-surface p-5">
                <div className="flex items-center justify-between">
                  <div className="grid h-11 w-11 place-items-center rounded-xl bg-blue-50 text-[20px] text-blue-500"><p.I /></div>
                  <span className="font-mono text-[12px] font-600 text-ink-400">0{i + 1}</span>
                </div>
                <div className="mt-4 font-display text-[15px] font-700 leading-snug text-ink-900">{p.t}</div>
                <p className="mt-1.5 flex-1 text-[13px] leading-relaxed text-ink-500">{p.d}</p>
                <div className="mt-3 rounded-lg bg-ink-50 px-2.5 py-1.5 font-mono text-[10.5px] leading-snug text-blue-600">{p.meta}</div>
                {i < PIPE.length - 1 && (
                  <IconArrowRight className="absolute -right-3 top-9 z-10 hidden -translate-y-1/2 text-ink-400 lg:block" />
                )}
              </div>
            ))}
          </div>
        </section>

        {/* ── 自研数据治理机制 ── */}
        <section className="mt-20 rounded-[28px] border border-ink-200 bg-surface p-8 sm:p-10">
          <Eyebrow>Our Core</Eyebrow>
          <h2 className="mt-3 font-display text-[26px] font-800 tracking-tight text-ink-900 sm:text-[30px]">自研数据治理机制</h2>
          <p className="mt-3 max-w-2xl text-[14px] leading-relaxed text-ink-500">
            真实数据要变成可信人设，要过三道工序。与凭空生成画像的做法不同——我们不捏，而是逐层提炼。
          </p>
          <div className="mt-8 grid gap-px overflow-hidden rounded-2xl border border-ink-200 bg-ink-200 md:grid-cols-3">
            {GOVERN.map((g) => (
              <div key={g.t} className="bg-surface p-6">
                <div className="flex items-center gap-3">
                  <div className="grid h-10 w-10 place-items-center rounded-xl bg-blue-50 text-[19px] text-blue-500"><g.I /></div>
                  <span className="font-display text-[26px] font-800 text-ink-400">{g.n}</span>
                </div>
                <div className="mt-4 font-display text-[16px] font-700 text-ink-900">{g.t}</div>
                <p className="mt-2 text-[13.5px] leading-relaxed text-ink-500">{g.d}</p>
              </div>
            ))}
          </div>
        </section>

        {/* ── 可靠性护城河 ── */}
        <section className="mt-20">
          <Eyebrow>Why It's Trustworthy</Eyebrow>
          <h2 className="mt-3 font-display text-[26px] font-800 tracking-tight text-ink-900 sm:text-[30px]">为什么我们的数据敢说真</h2>
          <p className="mt-3 max-w-2xl text-[14px] leading-relaxed text-ink-500">
            真实与可信不是一句口号，而是写进系统的硬约束。每一道，都是别人凭空捏造时跳过的步骤。
          </p>
          <div className="mt-8 grid gap-4 sm:grid-cols-2">
            {MOAT.map((m) => (
              <div key={m.t} className="flex items-start gap-4 rounded-2xl border border-ink-200 bg-surface p-6">
                <div className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-blue-500 text-[20px] text-white"><m.I /></div>
                <div>
                  <div className="font-display text-[16px] font-700 text-ink-900">{m.t}</div>
                  <p className="mt-1.5 text-[13.5px] leading-relaxed text-ink-500">{m.d}</p>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* ── CTA ── */}
        <div className="mt-16 flex flex-wrap items-center gap-3">
          <button
            onClick={() => navigate('/research')}
            className="inline-flex items-center gap-2 rounded-full bg-blue-500 px-6 py-3.5 text-[15px] font-600 text-white transition-transform hover:-translate-y-0.5"
          >
            看它如何运转 <IconArrowRight />
          </button>
          <button
            onClick={() => navigate('/solutions')}
            className="inline-flex items-center gap-2 rounded-full border border-ink-300 bg-surface px-6 py-3.5 text-[15px] font-600 text-ink-700 transition-colors hover:border-blue-300 hover:text-blue-600"
          >
            查看适用场景
          </button>
        </div>
      </div>
    </div>
  )
}
