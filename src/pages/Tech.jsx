import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  IconUsers, IconLayers, IconTarget, IconArrowRight, IconMic, IconCompass,
  IconDoc, IconCheck, IconShare, IconGrid, IconSparkle, IconList,
} from '../components/Icons.jsx'
import Reveal from '../components/Reveal.jsx'
import ScrollRails from '../components/ScrollRails.jsx'
import SpotlightCard from '../components/SpotlightCard.jsx'
import CountUp from '../components/CountUp.jsx'
import LogoLoop from '../components/LogoLoop.jsx'

/* ───────── 内容(半技术粒度:讲清工序与机制,不暴露技术栈) ───────── */

const CHAPTERS = [
  { id: 't-stance', name: '立场' },
  { id: 't-data', name: '数据基座' },
  { id: 't-pipeline', name: '核心流水线' },
  { id: 't-govern', name: '数据治理' },
  { id: 't-moat', name: '可信护城河' },
  { id: 't-proof', name: '可溯源' },
]

const CREEDS = [
  { n: '01', t: '真实', d: '源自真实平台的公开行为,而非凭空设定的受众。' },
  { n: '02', t: '可溯源', d: '每一个标签,都能点回一条真实评论原文。' },
  { n: '03', t: '不编造', d: '没有证据的维度一律标 NA,宁可不答也不杜撰。' },
]

const SOURCES = [
  { I: IconUsers, t: '公开社媒', d: '从主流社交平台的公开讨论中蒸馏可对话的真实人设,覆盖广泛人群画像。' },
  { I: IconMic, t: '深度访谈', d: '基于真实深度访谈构建,表达更细腻、动机更立体。' },
  { I: IconGrid, t: '私有自建', d: '上传你的第一方用户数据,共建专属、可复用的私有 Panel。' },
]

const PIPE = [
  { I: IconTarget, t: '意图澄清与路由', d: '解析研究目标与样本边界,先判断问题是否在可回答范围内。', meta: '双层范围闸 · 正则秒判 + 模型兜底' },
  { I: IconCompass, t: '动态数据采集', d: '按你的具体问题,决定从哪些平台、抓取哪些真实声音。', meta: '多平台 · query 驱动 · 信噪比闸门' },
  { I: IconLayers, t: '数据治理', d: '去噪、抽取、构建可信人设——我们自研的核心工序。', meta: '去噪 → 三元组画像 → 人设底座' },
  { I: IconUsers, t: '多智能体作答', d: '数百个真实人设各自表态,并引用自己的原话为证。', meta: '逐人推演态度 · 必引原话' },
  { I: IconDoc, t: '报告与脱敏交付', d: '聚合为结构化报告,敏感信息定向脱敏后交付。', meta: '11 节结构化 · 金句墙 · 定向脱敏' },
]

const GOVERN = [
  { n: '01', I: IconList, t: '去噪治理', d: '剔除占位、空洞、纯符号的无效声音,只留有信息量的真实表达。每条增删都留痕、可审计。' },
  { n: '02', I: IconSparkle, t: '三元组画像', d: '每一个判断 = 推断值 + 置信度 + 原话证据。缺乏原话支撑的维度,强制标注 NA。' },
  { n: '03', I: IconUsers, t: '人设底座', d: '硬性剔除零信号的空画像,只保留有真实表达的人。每个虚拟用户都锚定真实背景。' },
]

const MOAT = [
  { I: IconTarget, t: '两道闸', d: '范围闸只答领域内的问题,能力闸只在数据足够时回答;数据不够,我们诚实地说「不知道」。' },
  { I: IconCheck, t: 'NA 纪律', d: '任何缺乏证据的维度一律标 NA。宁可信息少,也不要虚假的丰满。' },
  { I: IconUsers, t: '作答三原则', d: '只推演态度立场,绝不编造没说过的事实,每条结论必须引用人设自己的真实原话。' },
  { I: IconShare, t: '定向脱敏', d: '内部可溯源、对外经脱敏。手机号、金额、联系方式精准掩码,公开规格不误伤。' },
]

const TECH_LOGOS = [
  { slug: 'reddit', name: 'Reddit' }, { slug: 'tiktok', name: 'TikTok' },
  { slug: 'youtube', name: 'YouTube' }, { slug: 'instagram', name: 'Instagram' },
  { slug: 'x', name: 'X' }, { slug: 'xiaohongshu', name: 'REDnote' },
  { slug: 'wechat', name: 'WeChat' }, { slug: 'discord', name: 'Discord' },
  { slug: 'telegram', name: 'Telegram' }, { slug: 'bilibili', name: 'Bilibili' },
  { slug: 'zhihu', name: 'Zhihu' }, { slug: 'quora', name: 'Quora' },
]

const PROOF_EVIDENCE = [
  { id: '01', platform: '小红书', stance: '降价 · 强负面', conf: 0.92, quote: '提车三个月就降了 2 万多,真的破防……早知道再等等。客服电话 138****6021 也没用。' },
  { id: '02', platform: '小红书', stance: '续航 · 观望', conf: 0.84, quote: '续航和做工都能接受,就是冬天打折太狠,长途还是有点慌。' },
  { id: '03', platform: '小红书', stance: '智驾 · 正面', conf: 0.88, quote: 'FSD 在市区跟车是真省心,堵车那段几乎不用接管。' },
]

function Eyebrow({ children }) {
  return <div className="font-mono text-[12px] font-600 uppercase tracking-[0.32em] text-blue-500">{children}</div>
}

/* ───────── 03 核心流水线:sticky 滚动驱动逐阶段点亮 ───────── */
function PipelineScroller() {
  const ref = useRef(null)
  const [act, setAct] = useState(0)
  const N = PIPE.length

  useEffect(() => {
    const onScroll = () => {
      const el = ref.current
      if (!el) return
      const total = el.offsetHeight - window.innerHeight
      const passed = Math.min(Math.max(-el.getBoundingClientRect().top, 0), total)
      const p = total > 0 ? passed / total : 0
      const idx = Math.min(N - 1, Math.floor(p * N + 0.0001))
      setAct((a) => (a === idx ? a : idx))
    }
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('resize', onScroll)
    return () => { window.removeEventListener('scroll', onScroll); window.removeEventListener('resize', onScroll) }
  }, [N])

  const s = PIPE[act]
  const Icon = s.I

  return (
    <div ref={ref} style={{ height: `${N * 60}vh` }} className="relative">
      <div className="sticky top-0 flex h-screen items-center overflow-hidden">
        <div className="mx-auto grid w-full max-w-5xl grid-cols-[200px_1fr] items-center gap-10 px-6 sm:px-10">
          {/* 左:阶段清单(竖向进度) */}
          <div className="flex flex-col gap-3">
            {PIPE.map((p, i) => {
              const on = i === act
              return (
                <div key={p.t} className="flex items-center gap-3">
                  <span className={`font-mono text-[12px] transition-colors ${on ? 'text-blue-300' : 'text-ink-400'}`}>0{i + 1}</span>
                  <span className={`h-px transition-all duration-300 ${on ? 'w-7 bg-blue-400' : 'w-3 bg-ink-300'}`} />
                  <span className={`text-[13px] transition-all duration-300 ${on ? 'font-700 text-ink-900' : 'font-500 text-ink-400 opacity-50'}`}>{p.t}</span>
                </div>
              )
            })}
          </div>

          {/* 右:当前阶段大卡 */}
          <SpotlightCard key={act} className="chap-num rounded-[28px] border border-white/10 bg-white/[0.04] p-8 backdrop-blur-2xl sm:p-10">
            <div className="flex items-center justify-between">
              <div className="grid h-14 w-14 place-items-center rounded-2xl bg-blue-500/15 text-[26px] text-blue-300"><Icon /></div>
              <span className="font-mono text-[40px] font-800 leading-none text-ink-200">0{act + 1}</span>
            </div>
            <h3 className="mt-6 font-display text-[26px] font-800 tracking-tight text-ink-900 sm:text-[32px]">{s.t}</h3>
            <p className="mt-3 max-w-xl text-[15px] leading-relaxed text-ink-500">{s.d}</p>
            <div className="mt-6 inline-flex rounded-xl bg-canvas/50 px-3.5 py-2 font-mono text-[12px] text-blue-300">{s.meta}</div>
          </SpotlightCard>
        </div>
      </div>
    </div>
  )
}

/* ───────── 06 可溯源:结论 → 真实原话 ───────── */
function ProofEvidence() {
  const [open, setOpen] = useState('01')
  const active = PROOF_EVIDENCE.find((e) => e.id === open)
  return (
    <SpotlightCard className="mx-auto mt-10 max-w-3xl rounded-[28px] border border-white/10 bg-white/[0.04] p-2 backdrop-blur-2xl">
      <div className="flex items-center justify-between px-5 pt-4 pb-3">
        <span className="font-mono text-[12px] text-ink-400">market-pilot / evidence</span>
        <span className="rounded-full border border-white/10 bg-white/[0.04] px-2.5 py-1 font-mono text-[10.5px] text-ink-400">演示 · 已脱敏</span>
      </div>
      <div className="grid gap-1.5 p-1.5 sm:grid-cols-[1fr_1fr]">
        <div className="rounded-3xl border border-white/[0.06] bg-canvas/40 p-6">
          <div className="text-[13px] font-600 text-ink-400">聚合结论</div>
          <p className="mt-2 font-display text-[18px] font-700 leading-relaxed text-ink-900">
            车主负面情绪里,<span className="text-blue-400">「降价焦虑」权重最高</span>,超过对续航与智驾的担忧。
          </p>
          <div className="mt-5 flex items-center gap-2 text-[12.5px] text-ink-400">
            <span className="h-1.5 w-1.5 rounded-full bg-blue-500" />点右侧任一引用,看它来自哪条真实评论
          </div>
        </div>
        <div className="rounded-3xl border border-white/[0.06] bg-canvas/40 p-4">
          <div className="space-y-2">
            {PROOF_EVIDENCE.map((e) => {
              const on = e.id === open
              return (
                <button key={e.id} onClick={() => setOpen(e.id)}
                  className={`flex w-full items-center gap-3 rounded-2xl border px-3.5 py-2.5 text-left transition-all ${on ? 'border-blue-400/40 bg-blue-500/10 shadow-[0_0_28px_-8px_rgba(94,106,210,0.55)]' : 'border-white/[0.07] bg-white/[0.02] hover:border-white/15'}`}>
                  <span className={`font-mono text-[13px] font-700 ${on ? 'text-blue-300' : 'text-ink-400'}`}>{e.id}</span>
                  <span className="flex-1 text-[13px] font-600 text-ink-700">{e.stance}</span>
                  <span className="rounded-full bg-white/[0.05] px-2 py-0.5 font-mono text-[10.5px] text-ink-400">{e.platform}</span>
                </button>
              )
            })}
          </div>
          <div className="mt-2.5 rounded-2xl border border-white/[0.06] bg-canvas/60 p-4">
            <p key={active.id} className="chap-num border-l-2 border-blue-400/50 pl-3 text-[13.5px] leading-relaxed text-ink-700">{active.quote}</p>
            <div className="mt-3 flex items-center gap-3">
              <span className="font-mono text-[11px] text-ink-400">置信度</span>
              <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/[0.06]">
                <div style={{ width: `${active.conf * 100}%`, transition: 'width .6s ease' }} className="h-full rounded-full bg-gradient-to-r from-blue-500 to-blue-400" />
              </div>
              <span className="font-mono text-[12px] font-700 text-blue-300">{active.conf.toFixed(2)}</span>
            </div>
          </div>
        </div>
      </div>
    </SpotlightCard>
  )
}

export default function Tech() {
  const navigate = useNavigate()
  return (
    <div className="relative overflow-hidden">
      <ScrollRails chapters={CHAPTERS} />

      <div className="pointer-events-none absolute -right-32 top-10 h-96 w-96 rounded-full bg-blue-500/10 blur-[120px]" />
      <div className="pointer-events-none absolute -left-40 top-[680px] h-96 w-96 rounded-full bg-blue-500/[0.06] blur-[130px]" />

      {/* ───────── 01 立场 ───────── */}
      <section id="t-stance" className="relative mx-auto max-w-5xl px-5 pt-24 pb-16 sm:px-8">
        <Reveal>
          <Eyebrow>01 · Our stance</Eyebrow>
          <h1 className="mt-4 max-w-3xl font-display text-[40px] font-800 leading-[1.08] tracking-tight text-ink-900 sm:text-[60px]">
            我们不编用户,<br />我们找到真实的人
          </h1>
          <p className="mt-5 max-w-2xl text-[16px] leading-relaxed text-ink-500">
            别人的虚拟用户由大模型凭空生成;我们的,从真实平台的公开声音里逐层提炼。每个判断都有原文佐证——没有证据,就标注 NA。
          </p>
        </Reveal>

        <div className="mt-12 grid gap-4 sm:grid-cols-3">
          {CREEDS.map((c, i) => (
            <Reveal key={c.t} delay={i * 0.08}>
              <div className="h-full rounded-2xl border border-ink-200 bg-surface p-6">
                <span className="font-mono text-[26px] font-800 text-ink-300">{c.n}</span>
                <div className="mt-3 font-display text-[18px] font-700 text-ink-900">{c.t}</div>
                <p className="mt-2 text-[13.5px] leading-relaxed text-ink-500">{c.d}</p>
              </div>
            </Reveal>
          ))}
        </div>
      </section>

      {/* ───────── 02 数据基座 ───────── */}
      <section id="t-data" className="relative mx-auto max-w-5xl px-5 py-20 sm:px-8">
        <Reveal>
          <Eyebrow>02 · Data foundation</Eyebrow>
          <h2 className="mt-4 max-w-2xl font-display text-[30px] font-800 tracking-tight text-ink-900 sm:text-[40px]">真实数据,从真实的人来</h2>
          <p className="mt-4 max-w-2xl text-[15px] leading-relaxed text-ink-500">
            顺着你想研究的任意平台,实时抓取真实声音、为这个问题现做 Panel——而不是从货架挑一个预制人格。
          </p>
        </Reveal>

        <Reveal delay={0.05}>
          <div className="mt-9"><LogoLoop logos={TECH_LOGOS} rows={2} size={22} /></div>
        </Reveal>

        <div className="mt-8 grid gap-5 md:grid-cols-3">
          {SOURCES.map((s, i) => (
            <Reveal key={s.t} delay={i * 0.08}>
              <div className="h-full rounded-3xl border border-ink-200 bg-surface p-7">
                <div className="grid h-12 w-12 place-items-center rounded-2xl bg-blue-500/15 text-[22px] text-blue-300"><s.I /></div>
                <div className="mt-5 font-display text-[18px] font-700 text-ink-900">{s.t}</div>
                <p className="mt-2 text-[14px] leading-relaxed text-ink-500">{s.d}</p>
              </div>
            </Reveal>
          ))}
        </div>

        <Reveal delay={0.1}>
          <div className="mt-10 grid grid-cols-3 gap-px overflow-hidden rounded-3xl border border-white/10 bg-white/[0.06]">
            {[['20', '+', '主流平台'], ['200', '+', '真实人设 / 次'], ['100', '%', '结论可溯源']].map(([n, suf, l]) => (
              <div key={l} className="bg-canvas/60 px-5 py-7 text-center">
                <CountUp end={Number(n)} suffix={suf} className="font-display text-[34px] font-800 text-ink-900 sm:text-[40px]" />
                <div className="mt-1.5 text-[12.5px] text-ink-500">{l}</div>
              </div>
            ))}
          </div>
        </Reveal>
      </section>

      {/* ───────── 03 核心流水线(scrollytelling) ───────── */}
      <section id="t-pipeline" className="relative">
        <Reveal>
          <div className="mx-auto max-w-5xl px-5 pt-12 text-center sm:px-8">
            <Eyebrow>03 · Pipeline</Eyebrow>
            <h2 className="mx-auto mt-4 max-w-2xl font-display text-[30px] font-800 tracking-tight text-ink-900 sm:text-[40px]">一句提问,到一份可溯源报告</h2>
            <p className="mx-auto mt-4 max-w-xl text-[15px] leading-relaxed text-ink-500">向下滚动,看它一步步执行——每一步都为「不编造」服务。</p>
          </div>
        </Reveal>
        <PipelineScroller />
      </section>

      {/* ───────── 04 数据治理(分层) ───────── */}
      <section id="t-govern" className="relative mx-auto max-w-5xl px-5 py-20 sm:px-8">
        <Reveal>
          <Eyebrow>04 · Governance</Eyebrow>
          <h2 className="mt-4 max-w-2xl font-display text-[30px] font-800 tracking-tight text-ink-900 sm:text-[40px]">自研数据治理:逐层提炼</h2>
          <p className="mt-4 max-w-2xl text-[15px] leading-relaxed text-ink-500">真实数据要变成可信人设,要过三道工序。与凭空生成画像不同——我们不捏,而是逐层提炼。</p>
        </Reveal>

        <div className="mt-10 space-y-3">
          {GOVERN.map((g, i) => (
            <Reveal key={g.t} delay={i * 0.1} y={26}>
              <div className="flex items-start gap-5 rounded-3xl border border-white/10 bg-white/[0.03] p-6 sm:p-7" style={{ marginLeft: `${i * 28}px` }}>
                <span className="font-mono text-[30px] font-800 leading-none text-blue-300/70">{g.n}</span>
                <div className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-blue-500/15 text-[20px] text-blue-300"><g.I /></div>
                <div>
                  <div className="font-display text-[18px] font-700 text-ink-900">{g.t}</div>
                  <p className="mt-1.5 max-w-xl text-[14px] leading-relaxed text-ink-500">{g.d}</p>
                </div>
              </div>
            </Reveal>
          ))}
        </div>
      </section>

      {/* ───────── 05 可信护城河 ───────── */}
      <section id="t-moat" className="relative mx-auto max-w-5xl px-5 py-20 sm:px-8">
        <Reveal>
          <Eyebrow>05 · Trust moat</Eyebrow>
          <h2 className="mt-4 max-w-2xl font-display text-[30px] font-800 tracking-tight text-ink-900 sm:text-[40px]">为什么我们敢说真</h2>
        </Reveal>

        <Reveal delay={0.05}>
          <div className="mt-8 overflow-hidden rounded-[28px] border border-blue-400/20 bg-blue-500/[0.06] p-8 text-center sm:p-12">
            <div className="font-mono text-[12px] uppercase tracking-[0.3em] text-blue-300">NA discipline</div>
            <p className="mx-auto mt-4 max-w-2xl font-display text-[26px] font-800 leading-snug text-ink-900 sm:text-[34px]">
              同行永远有答案,<br className="sm:hidden" />我们敢说「不知道」
            </p>
          </div>
        </Reveal>

        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          {MOAT.map((m, i) => (
            <Reveal key={m.t} delay={i * 0.06}>
              <div className="flex h-full items-start gap-4 rounded-2xl border border-ink-200 bg-surface p-6">
                <div className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-blue-500 text-[20px] text-white"><m.I /></div>
                <div>
                  <div className="font-display text-[16px] font-700 text-ink-900">{m.t}</div>
                  <p className="mt-1.5 text-[13.5px] leading-relaxed text-ink-500">{m.d}</p>
                </div>
              </div>
            </Reveal>
          ))}
        </div>
      </section>

      {/* ───────── 06 可溯源证据 ───────── */}
      <section id="t-proof" className="relative mx-auto max-w-5xl px-5 py-20 sm:px-8">
        <Reveal>
          <Eyebrow>06 · Traceable</Eyebrow>
          <h2 className="mt-4 max-w-2xl font-display text-[30px] font-800 tracking-tight text-ink-900 sm:text-[40px]">每个结论,点回一条真实声音</h2>
          <p className="mt-4 max-w-xl text-[15px] leading-relaxed text-ink-500">这是别人凭空生成时拿不出来的东西——你可以当场验证。</p>
        </Reveal>
        <Reveal delay={0.05}><ProofEvidence /></Reveal>

        <Reveal delay={0.1}>
          <div className="mt-14 flex flex-wrap items-center gap-3">
            <button onClick={() => navigate('/research')} className="inline-flex h-11 items-center gap-2 rounded-full bg-blue-500 px-6 text-[15px] font-600 text-white transition-transform hover:-translate-y-0.5">
              看它如何运转 <IconArrowRight />
            </button>
            <button onClick={() => navigate('/solutions')} className="inline-flex h-11 items-center gap-2 rounded-full border border-ink-300 bg-surface px-6 text-[15px] font-600 text-ink-700 transition-colors hover:border-blue-300 hover:text-blue-600">
              查看应用场景
            </button>
          </div>
        </Reveal>
      </section>
    </div>
  )
}
