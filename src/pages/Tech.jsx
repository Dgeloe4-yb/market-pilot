import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  IconUsers, IconLayers, IconTarget, IconArrowRight, IconMic, IconCompass,
  IconDoc, IconCheck, IconShare, IconGrid, IconSparkle, IconList, IconBolt,
} from '../components/Icons.jsx'
import Reveal from '../components/Reveal.jsx'
import ScrollRails from '../components/ScrollRails.jsx'
import SpotlightCard from '../components/SpotlightCard.jsx'
import CountUp from '../components/CountUp.jsx'
import LogoLoop from '../components/LogoLoop.jsx'
import ParticleHead from '../components/ParticleHead.jsx'

const TECH_CENTER_DEBUG_BUILD = 'tech-center-debug-2026-07-01-02'

/* ───────── 内容(半技术粒度:讲清工序与机制,不暴露技术栈) ───────── */

const CHAPTERS = [
  { id: 't-stance', name: '证据账本' },
  { id: 't-data', name: '数据基座' },
  { id: 't-pipeline', name: '双闭环' },
  { id: 't-govern', name: '数据治理' },
  { id: 't-moat', name: '可信护城河' },
  { id: 't-proof', name: '可溯源' },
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

const OFFLINE_LOOP = [
  { t: '采集', d: '公开声音 + 作者/评论者资料', kind: 'code' },
  { t: '去噪', d: '纯本地规则,可回滚', kind: 'code' },
  { t: '抽画像', d: 'LLM 只做有证据推断', kind: 'llm' },
  { t: '建底座', d: '剔除空画像,打包 agent', kind: 'code' },
]

const REALTIME_LOOP = [
  { t: '范围闸', d: '先判断能不能答', kind: 'code' },
  { t: '能力闸', d: '再判断样本够不够', kind: 'code' },
  { t: '逐人作答', d: '代入真实画像和原话', kind: 'llm' },
  { t: '聚合脱敏', d: '报告输出前统一脱敏', kind: 'llm' },
]

function Eyebrow({ children }) {
  return <div className="font-mono text-[12px] font-600 uppercase tracking-[0.32em] text-blue-500">{children}</div>
}

function isTechCenterDebugEnabled() {
  if (typeof window === 'undefined') return false
  const params = new URLSearchParams(window.location.search)
  return params.has('debugCenter') || params.has('stage-check')
}

function rectMetrics(rect) {
  if (!rect) return null
  const viewportCenterX = window.innerWidth / 2
  const viewportCenterY = window.innerHeight / 2
  const cx = rect.left + rect.width / 2
  const cy = rect.top + rect.height / 2
  return {
    x: Math.round(rect.left),
    y: Math.round(rect.top),
    w: Math.round(rect.width),
    h: Math.round(rect.height),
    cx: Math.round(cx),
    cy: Math.round(cy),
    dx: Math.round(cx - viewportCenterX),
    dy: Math.round(cy - viewportCenterY),
  }
}

function TechCenterDebugOverlay({ buildId }) {
  const [metrics, setMetrics] = useState(null)

  useEffect(() => {
    let raf = 0
    const measure = () => {
      const stage = document.querySelector('[data-tech-particle-stage]')
      const canvas = document.querySelector('#t-stance canvas')
      const hero = document.querySelector('#t-stance')
      const title = document.querySelector('#t-stance h1')
      setMetrics({
        viewport: {
          w: window.innerWidth,
          h: window.innerHeight,
          cx: Math.round(window.innerWidth / 2),
          cy: Math.round(window.innerHeight / 2),
          scrollY: Math.round(window.scrollY),
          dpr: window.devicePixelRatio,
        },
        hero: rectMetrics(hero?.getBoundingClientRect()),
        stage: rectMetrics(stage?.getBoundingClientRect()),
        canvas: rectMetrics(canvas?.getBoundingClientRect()),
        title: rectMetrics(title?.getBoundingClientRect()),
      })
      raf = requestAnimationFrame(measure)
    }
    measure()
    return () => cancelAnimationFrame(raf)
  }, [])

  const rows = [
    ['build', buildId],
    ['viewport', metrics ? `${metrics.viewport.w}x${metrics.viewport.h} center ${metrics.viewport.cx},${metrics.viewport.cy}` : 'measuring'],
    ['scrollY / dpr', metrics ? `${metrics.viewport.scrollY} / ${metrics.viewport.dpr}` : 'measuring'],
    ['stage', metrics?.stage ? `${metrics.stage.cx},${metrics.stage.cy} dx ${metrics.stage.dx} dy ${metrics.stage.dy} · ${metrics.stage.w}x${metrics.stage.h}` : 'missing'],
    ['canvas', metrics?.canvas ? `${metrics.canvas.cx},${metrics.canvas.cy} dx ${metrics.canvas.dx} dy ${metrics.canvas.dy} · ${metrics.canvas.w}x${metrics.canvas.h}` : 'missing'],
    ['hero', metrics?.hero ? `${metrics.hero.x},${metrics.hero.y} · ${metrics.hero.w}x${metrics.hero.h}` : 'missing'],
    ['title', metrics?.title ? `${metrics.title.cx},${metrics.title.cy} dx ${metrics.title.dx} dy ${metrics.title.dy}` : 'missing'],
  ]

  return (
    <div className="pointer-events-none fixed inset-0 z-[9999] font-mono text-[11px] text-white">
      <div className="absolute left-1/2 top-0 h-full w-px -translate-x-1/2 bg-red-500/80" />
      <div className="absolute left-0 top-1/2 h-px w-full -translate-y-1/2 bg-red-500/80" />
      <div className="absolute left-1/2 top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full border border-red-300 bg-red-500/60" />
      <div className="absolute right-4 top-24 w-[360px] rounded-xl border border-red-400/40 bg-black/75 p-3 text-left shadow-2xl backdrop-blur">
        <div className="mb-2 text-[12px] font-700 uppercase tracking-[0.18em] text-red-300">center debug</div>
        {rows.map(([label, value]) => (
          <div key={label} className="grid grid-cols-[92px_1fr] gap-2 border-t border-white/10 py-1.5">
            <span className="text-white/45">{label}</span>
            <span className="text-white/85">{value}</span>
          </div>
        ))}
        <div className="mt-2 text-[10px] leading-relaxed text-white/45">
          red = viewport center, cyan = particle stage center.
        </div>
      </div>
    </div>
  )
}

function EvidenceHero() {
  const showCenterDebug = isTechCenterDebugEnabled()
  return (
    <section id="t-stance" data-tech-center-build={TECH_CENTER_DEBUG_BUILD} className="relative mx-auto max-w-7xl overflow-visible px-5 pb-10 pt-0 sm:px-8">
      {showCenterDebug ? <TechCenterDebugOverlay buildId={TECH_CENTER_DEBUG_BUILD} /> : null}
      <div className="relative mx-auto min-h-[760px] max-w-6xl sm:min-h-[calc(100vh-64px)]">
        <div className="relative z-20 mx-auto pt-3 text-center sm:pt-4">
          <Eyebrow>01 · Evidence ledger</Eyebrow>
          <h1 className="mx-auto mt-5 max-w-5xl font-display text-[32px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[58px]">
          每一个Agent，都源自的人。
          </h1>
        </div>

        <div
          data-tech-particle-stage
          className={`pointer-events-none absolute z-10 grid place-items-center ${showCenterDebug ? 'outline outline-1 outline-cyan-300/70' : ''}`}
          style={{ left: '50%', top: '-65px', width: '100vw', height: '100vh', transform: 'translateX(-50%)' }}
        >
          {showCenterDebug ? (
            <div className="absolute inset-0 z-20">
              <div className="absolute left-1/2 top-0 h-full w-px -translate-x-1/2 bg-cyan-300/80" />
              <div className="absolute left-0 top-1/2 h-px w-full -translate-y-1/2 bg-cyan-300/80" />
              <div className="absolute left-1/2 top-1/2 -translate-x-1/2 translate-y-2 rounded bg-cyan-300 px-1.5 py-0.5 font-mono text-[10px] text-black">
                stage / webgl origin
              </div>
            </div>
          ) : null}
          <ParticleHead className="w-screen max-w-none" />
        </div>
      </div>
    </section>
  )
}

function LoopNode({ item, index }) {
  const isLLM = item.kind === 'llm'
  return (
    <div className="relative rounded-2xl border border-white/[0.08] bg-white/[0.035] p-4">
      <div className="flex items-start gap-3">
        <div className={`grid h-9 w-9 shrink-0 place-items-center rounded-xl ${isLLM ? 'bg-amber-400/14 text-amber-300' : 'bg-blue-500/14 text-blue-300'}`}>
          {isLLM ? <IconBolt /> : <IconCheck />}
        </div>
        <div>
          <div className="font-mono text-[10px] uppercase tracking-[0.18em] text-ink-400">step {String(index + 1).padStart(2, '0')}</div>
          <div className="mt-1 font-display text-[16px] font-700 text-ink-900">{item.t}</div>
          <p className="mt-1 text-[12.5px] leading-relaxed text-ink-500">{item.d}</p>
        </div>
      </div>
    </div>
  )
}

function TechLoopMap() {
  return (
    <section id="t-pipeline" className="relative mx-auto max-w-6xl px-5 py-24 sm:px-8">
      <Reveal>
        <div className="mx-auto max-w-2xl text-center">
          <Eyebrow>03 · Two loops</Eyebrow>
          <h2 className="mt-4 font-display text-[31px] font-800 tracking-tight text-ink-900 sm:text-[44px]">一套底座,两层闭环</h2>
          <p className="mt-4 text-[15px] leading-relaxed text-ink-500">
            离线阶段把真实声音炼成 agent 池;实时阶段复用这个池子回答每个问题。蓝色是确定性工序,琥珀色才是少数 LLM 判断。
          </p>
        </div>
      </Reveal>

      <Reveal delay={0.08}>
        <div className="mt-12 grid gap-5 lg:grid-cols-[1fr_280px_1fr]">
          <div className="rounded-[28px] border border-white/10 bg-white/[0.04] p-5">
            <div className="flex items-center justify-between gap-3">
              <div>
                <div className="font-mono text-[11px] uppercase tracking-[0.24em] text-blue-300">offline</div>
                <h3 className="mt-2 font-display text-[22px] font-800 text-ink-900">建底座</h3>
              </div>
              <span className="rounded-full border border-white/10 px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.16em] text-ink-400">run once</span>
            </div>
            <div className="mt-5 grid gap-3">
              {OFFLINE_LOOP.map((item, index) => <LoopNode key={item.t} item={item} index={index} />)}
            </div>
          </div>

          <div className="relative grid min-h-[260px] place-items-center rounded-[28px] border border-blue-300/18 bg-blue-500/[0.055] p-6 text-center">
            <div className="absolute inset-5 rounded-full border border-blue-300/20" />
            <div className="absolute inset-10 rounded-full border border-dashed border-blue-300/20" />
            <div className="relative">
              <div className="mx-auto grid h-16 w-16 place-items-center rounded-3xl bg-blue-500 text-[26px] text-white shadow-[0_18px_50px_-24px_rgba(94,106,210,1)]">
                <IconUsers />
              </div>
              <div className="mt-4 font-display text-[34px] font-800 text-ink-900">205</div>
              <div className="mt-1 text-[13px] text-ink-500">真人 agent 池</div>
              <p className="mx-auto mt-4 max-w-[210px] text-[12.5px] leading-relaxed text-ink-500">
                每个 agent 都带真实原话、置信度和 NA 边界。
              </p>
            </div>
          </div>

          <div className="rounded-[28px] border border-white/10 bg-white/[0.04] p-5">
            <div className="flex items-center justify-between gap-3">
              <div>
                <div className="font-mono text-[11px] uppercase tracking-[0.24em] text-amber-300">realtime</div>
                <h3 className="mt-2 font-display text-[22px] font-800 text-ink-900">每次提问</h3>
              </div>
              <span className="rounded-full border border-white/10 px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.16em] text-ink-400">reuse pool</span>
            </div>
            <div className="mt-5 grid gap-3">
              {REALTIME_LOOP.map((item, index) => <LoopNode key={item.t} item={item} index={index} />)}
            </div>
          </div>
        </div>

        <div className="mt-5 flex flex-wrap items-center justify-center gap-4 text-[12.5px] text-ink-500">
          <span className="inline-flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full bg-blue-400" />确定性代码</span>
          <span className="inline-flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full bg-amber-300" />LLM 判断</span>
          <span className="inline-flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full bg-ink-400" />无证据则 NA</span>
        </div>
      </Reveal>
    </section>
  )
}

/* ───────── 06 可溯源:结论 → 真实原话 ───────── */
function ProofEvidence() {
  const [open, setOpen] = useState('01')
  const active = PROOF_EVIDENCE.find((e) => e.id === open)
  return (
    <SpotlightCard className="mx-auto mt-10 max-w-5xl rounded-[32px] border border-white/10 bg-white/[0.04] p-2 backdrop-blur-2xl">
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 pb-3 pt-4">
        <span className="font-mono text-[12px] text-ink-400">market-pilot / traceback</span>
        <span className="rounded-full border border-white/10 bg-white/[0.04] px-2.5 py-1 font-mono text-[10.5px] text-ink-400">demo · sanitized · evidence-linked</span>
      </div>

      <div className="grid gap-2 p-1.5 lg:grid-cols-[0.95fr_1.1fr]">
        <div className="rounded-[28px] border border-white/[0.07] bg-canvas/45 p-6">
          <div className="font-mono text-[11px] uppercase tracking-[0.24em] text-blue-300">report sentence</div>
          <p className="mt-4 font-display text-[24px] font-800 leading-tight text-ink-900 sm:text-[30px]">
            降价焦虑是当前负面情绪里最重的一条线索。
          </p>
          <p className="mt-4 text-[14px] leading-relaxed text-ink-500">
            这句话不是模型凭感觉写的。它必须能往回点:从报告句子,回到聚合统计,再回到 agent 态度和真实原话。
          </p>

          <div className="mt-6 grid gap-2">
            {['聚合结论', 'agent 态度', '真实原话', '用户面脱敏'].map((item, index) => (
              <div key={item} className="flex items-center gap-3 rounded-2xl border border-white/[0.07] bg-white/[0.025] px-3.5 py-3">
                <span className="grid h-7 w-7 place-items-center rounded-full bg-blue-500/12 font-mono text-[11px] text-blue-300">{index + 1}</span>
                <span className="text-[13.5px] font-600 text-ink-700">{item}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-[28px] border border-white/[0.07] bg-canvas/45 p-4">
          <div className="grid gap-2 sm:grid-cols-3">
            {PROOF_EVIDENCE.map((e) => {
              const on = e.id === open
              return (
                <button
                  key={e.id}
                  onClick={() => setOpen(e.id)}
                  className={`rounded-2xl border p-3 text-left transition-all ${
                    on
                      ? 'border-blue-400/45 bg-blue-500/10 shadow-[0_0_30px_-12px_rgba(94,106,210,0.75)]'
                      : 'border-white/[0.07] bg-white/[0.02] hover:border-white/15'
                  }`}
                >
                  <div className="flex items-center justify-between gap-3">
                    <span className={`font-mono text-[12px] font-700 ${on ? 'text-blue-300' : 'text-ink-400'}`}>{e.id}</span>
                    <span className="rounded-full bg-white/[0.05] px-2 py-0.5 font-mono text-[10px] text-ink-400">{e.platform}</span>
                  </div>
                  <div className="mt-3 text-[13px] font-700 text-ink-800">{e.stance}</div>
                  <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-white/[0.06]">
                    <div style={{ width: `${e.conf * 100}%` }} className="h-full rounded-full bg-blue-400" />
                  </div>
                </button>
              )
            })}
          </div>

          <div className="mt-3 rounded-[24px] border border-white/[0.07] bg-black/[0.14] p-5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-full border border-blue-300/25 bg-blue-500/10 px-3 py-1 font-mono text-[10.5px] uppercase tracking-[0.16em] text-blue-300">
                evidence {active.id}
              </span>
              <span className="rounded-full border border-white/10 px-3 py-1 font-mono text-[10.5px] text-ink-400">
                confidence {active.conf.toFixed(2)}
              </span>
              <span className="rounded-full border border-white/10 px-3 py-1 font-mono text-[10.5px] text-ink-400">
                masked
              </span>
            </div>

            <p key={active.id} className="mt-5 border-l-2 border-blue-400/55 pl-4 text-[15px] leading-relaxed text-ink-800">
              {active.quote}
            </p>

            <div className="mt-5 grid gap-3 sm:grid-cols-2">
              <div className="rounded-2xl border border-white/[0.07] bg-white/[0.025] p-4">
                <div className="font-mono text-[10px] uppercase tracking-[0.18em] text-ink-400">allowed inference</div>
                <p className="mt-2 text-[13px] leading-relaxed text-ink-600">可推演态度:对降价产生负面情绪。</p>
              </div>
              <div className="rounded-2xl border border-white/[0.07] bg-white/[0.025] p-4">
                <div className="font-mono text-[10px] uppercase tracking-[0.18em] text-ink-400">blocked inference</div>
                <p className="mt-2 text-[13px] leading-relaxed text-ink-600">不可编造收入、家庭、购买预算;无证据字段标 NA。</p>
              </div>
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

      {/* ───────── 01 证据账本 ───────── */}
      <EvidenceHero />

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

      {/* ───────── 03 双闭环 ───────── */}
      <TechLoopMap />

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
          <h2 className="mt-4 max-w-2xl font-display text-[30px] font-800 tracking-tight text-ink-900 sm:text-[40px]">从报告句子,点回真实原话</h2>
          <p className="mt-4 max-w-xl text-[15px] leading-relaxed text-ink-500">可溯源不是一句承诺,而是产品里的 traceback:结论、态度、证据、脱敏边界都能对上。</p>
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
