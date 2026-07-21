import { useState } from 'react'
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
import Breadcrumb from '../components/Breadcrumb.jsx'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'
import { publicPathForLocale } from '../i18n/locale.js'

const CHAPTERS = [
  { id: 't-stance', name: 'Evidence ledger' },
  { id: 't-data', name: 'Data foundation' },
  { id: 't-pipeline', name: 'Two loops' },
  { id: 't-govern', name: 'Governance' },
  { id: 't-moat', name: 'Trust moat' },
  { id: 't-proof', name: 'Traceback' },
]

const SOURCES = [
  { I: IconUsers, t: 'Public social data', d: 'Turn public conversations from major platforms into evidence-rich respondent profiles.' },
  { I: IconMic, t: 'Depth interviews', d: 'Use interview material when motivation, language, and nuance matter more than volume.' },
  { I: IconGrid, t: 'Private panels', d: 'Bring first-party data to build a reusable respondent base for your own category.' },
]

const GOVERN = [
  { n: '01', I: IconList, t: 'Noise control', d: 'Remove placeholders, empty reactions, and symbol-only replies, while keeping an auditable trail of what was filtered.' },
  { n: '02', I: IconSparkle, t: 'Evidence triples', d: 'Every profile field is stored as a value, confidence level, and source evidence. Unsupported fields stay NA.' },
  { n: '03', I: IconUsers, t: 'Respondent base', d: 'Zero-signal profiles are excluded. Every retained respondent is anchored in actual language and context.' },
]

const MOAT = [
  { I: IconTarget, t: 'Two gates', d: 'A scope gate checks whether the question is answerable; a capability gate checks whether there is enough evidence.' },
  { I: IconCheck, t: 'NA discipline', d: 'Missing evidence is marked as NA. A thinner answer is better than a confident hallucination.' },
  { I: IconUsers, t: 'Respondent rules', d: 'Agents infer attitudes only from profile context, and every answer must stay tied to evidence.' },
  { I: IconShare, t: 'Targeted masking', d: 'Traceable inside the system, privacy-safe in the product. Phone numbers, handles, and sensitive details are masked with intent.' },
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
  {
    id: '01',
    platform: 'REDnote',
    stance: 'Price drop · strongly negative',
    conf: 0.92,
    quote: 'I picked up the car three months ago and it dropped by over 20k. I should have waited. Calling 138****6021 did not help.',
  },
  {
    id: '02',
    platform: 'REDnote',
    stance: 'Range · waiting',
    conf: 0.84,
    quote: 'The range and build are acceptable, but winter discounting is brutal. I still worry about long trips.',
  },
  {
    id: '03',
    platform: 'REDnote',
    stance: 'FSD · positive',
    conf: 0.88,
    quote: 'FSD makes city traffic much easier. In congestion, I barely needed to take over.',
  },
]

const OFFLINE_LOOP = [
  { t: 'Collect', d: 'Public voices, author context, and comment evidence', kind: 'code' },
  { t: 'Clean', d: 'Deterministic local rules, reversible and auditable', kind: 'code' },
  { t: 'Extract profiles', d: 'LLM inference only when evidence exists', kind: 'llm' },
  { t: 'Package agents', d: 'Remove empty profiles and assemble the respondent base', kind: 'code' },
]

const REALTIME_LOOP = [
  { t: 'Scope gate', d: 'Check whether the question can be answered', kind: 'code' },
  { t: 'Evidence gate', d: 'Check whether the sample is strong enough', kind: 'code' },
  { t: 'Respond one by one', d: 'Tie each answer to profile evidence', kind: 'llm' },
  { t: 'Aggregate and mask', d: 'Mask sensitive details before delivery', kind: 'llm' },
]

const ZH_CHAPTERS = [{ id: 't-stance', name: '证据账本' }, { id: 't-data', name: '数据基础' }, { id: 't-pipeline', name: '双循环' }, { id: 't-govern', name: '数据治理' }, { id: 't-moat', name: '可信护城河' }, { id: 't-proof', name: '证据回溯' }]
const ZH_SOURCES = [
  { I: IconUsers, t: '公开社交数据', d: '把主流平台的公开讨论转化为证据丰富的受访者画像。' }, { I: IconMic, t: '深度访谈', d: '当动机、语言和细节比数量更重要时，引入访谈材料。' }, { I: IconGrid, t: '私域面板', d: '使用第一方数据，为自己的品类建立可复用受访者基础。' },
]
const ZH_GOVERN = [
  { n: '01', I: IconList, t: '噪声控制', d: '移除占位符、空反应和纯符号回复，同时保留可审计的过滤记录。' }, { n: '02', I: IconSparkle, t: '证据三元组', d: '每个画像字段都保存值、置信度与来源证据；没有支持的字段保持 NA。' }, { n: '03', I: IconUsers, t: '受访者基础', d: '排除零信号画像；每位保留的受访者都锚定真实语言与语境。' },
]
const ZH_MOAT = [
  { I: IconTarget, t: '双重门控', d: '范围门判断问题能否回答，能力门判断证据是否足够。' }, { I: IconCheck, t: 'NA 纪律', d: '缺少证据就标记 NA；较薄的答案胜过自信的幻觉。' }, { I: IconUsers, t: '受访者规则', d: '智能体只从画像语境推断态度，每个回答都必须关联证据。' }, { I: IconShare, t: '定向脱敏', d: '系统内可追溯，产品中保护隐私；手机号、昵称和敏感细节按规则脱敏。' },
]
const ZH_OFFLINE_LOOP = [{ t: '采集', d: '公开声音、作者语境与评论证据', kind: 'code' }, { t: '清洗', d: '确定性本地规则，可逆且可审计', kind: 'code' }, { t: '提取画像', d: '只有证据存在时才由 LLM 推断', kind: 'llm' }, { t: '组装智能体', d: '移除空画像并构建受访者基础', kind: 'code' }]
const ZH_REALTIME_LOOP = [{ t: '范围门控', d: '检查问题是否可以回答', kind: 'code' }, { t: '证据门控', d: '检查样本是否足够强', kind: 'code' }, { t: '逐人作答', d: '让每个回答关联画像证据', kind: 'llm' }, { t: '聚合与脱敏', d: '交付前掩码敏感细节', kind: 'llm' }]
const ZH_PROOF_EVIDENCE = PROOF_EVIDENCE.map((item, index) => ({ ...item, stance: ['降价 · 强烈负面', '续航 · 观望', 'FSD · 积极'][index], quote: ['提车三个月就降了两万多，早知道就等了。打 138****6021 也没解决。', '续航和做工可以接受，但冬季降价太狠，我还是担心长途。', 'FSD 让城市通勤轻松很多，拥堵时几乎不用接管。'][index] }))

function Eyebrow({ children }) {
  return <div className="font-mono text-[12px] font-600 uppercase tracking-[0.32em] text-blue-500">{children}</div>
}

function EvidenceHero() {
  const { locale } = useLocale()
  const zh = isZh(locale)
  return (
    <section id="t-stance" className="relative mx-auto max-w-7xl overflow-visible px-5 pb-10 pt-0 sm:px-8">
      <div className="relative mx-auto min-h-[760px] max-w-6xl sm:min-h-[calc(100vh-64px)]">
        <div className="relative z-20 mx-auto pt-3 text-center sm:pt-4">
          <Eyebrow>01 · {zh ? '证据账本' : 'Evidence ledger'}</Eyebrow>
          <h1 className="mx-auto mt-5 max-w-5xl font-display text-[32px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[58px]">
            {zh ? '每位受访者，都从真实声音开始。' : 'Every respondent starts with a real voice.'}
          </h1>
        </div>

        <div
          className="pointer-events-none absolute z-10 grid place-items-center"
          style={{ left: '50%', top: '-65px', width: '100vw', height: '100vh', transform: 'translateX(-50%)' }}
        >
          <ParticleHead className="w-screen max-w-none" />
        </div>
      </div>
    </section>
  )
}

function LoopNode({ item, index, zh }) {
  const isLLM = item.kind === 'llm'
  return (
    <div className="relative rounded-2xl border border-white/[0.08] bg-white/[0.035] p-4">
      <div className="flex items-start gap-3">
        <div className={`grid h-9 w-9 shrink-0 place-items-center rounded-xl ${isLLM ? 'bg-amber-400/14 text-amber-300' : 'bg-blue-500/14 text-blue-300'}`}>
          {isLLM ? <IconBolt /> : <IconCheck />}
        </div>
        <div>
          <div className="font-mono text-[10px] uppercase tracking-[0.18em] text-ink-400">{zh ? '步骤' : 'step'} {String(index + 1).padStart(2, '0')}</div>
          <div className="mt-1 font-display text-[16px] font-700 text-ink-900">{item.t}</div>
          <p className="mt-1 text-[12.5px] leading-relaxed text-ink-500">{item.d}</p>
        </div>
      </div>
    </div>
  )
}

function TechLoopMap() {
  const { locale } = useLocale()
  const zh = isZh(locale)
  const offlineLoop = zh ? ZH_OFFLINE_LOOP : OFFLINE_LOOP
  const realtimeLoop = zh ? ZH_REALTIME_LOOP : REALTIME_LOOP
  return (
    <section id="t-pipeline" className="relative mx-auto max-w-6xl px-5 py-24 sm:px-8">
      <Reveal>
        <div className="mx-auto max-w-2xl text-center">
          <Eyebrow>03 · {zh ? '双循环' : 'Two loops'}</Eyebrow>
          <h2 className="mt-4 font-display text-[31px] font-800 tracking-tight text-ink-900 sm:text-[44px]">
            {zh ? '一个受访者基础，两套运行循环。' : 'One respondent base, two operating loops.'}
          </h2>
          <p className="mt-4 text-[15px] leading-relaxed text-ink-500">
            {zh ? '离线循环把源材料转为受访者池；实时循环针对每个研究问题复用该池，并在 LLM 判断前执行确定性检查。' : 'The offline loop turns source material into a respondent pool. The realtime loop reuses that pool for each research question, with deterministic checks before LLM judgment.'}
          </p>
        </div>
      </Reveal>

      <Reveal delay={0.08}>
        <div className="mt-12 grid gap-5 lg:grid-cols-[1fr_280px_1fr]">
          <div className="rounded-[28px] border border-white/10 bg-white/[0.04] p-5">
            <div className="flex items-center justify-between gap-3">
              <div>
                <div className="font-mono text-[11px] uppercase tracking-[0.24em] text-blue-300">{zh ? '离线' : 'offline'}</div>
                <h3 className="mt-2 font-display text-[22px] font-800 text-ink-900">{zh ? '数据侧' : 'Data side'}</h3>
              </div>
              <span className="rounded-full border border-white/10 px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.16em] text-ink-400">{zh ? '运行一次' : 'run once'}</span>
            </div>
            <div className="mt-5 grid gap-3">
              {offlineLoop.map((item, index) => <LoopNode key={item.t} item={item} index={index} zh={zh} />)}
            </div>
          </div>

          <div className="relative grid min-h-[260px] place-items-center rounded-[28px] border border-blue-300/18 bg-blue-500/[0.055] p-6 text-center">
            <div className="absolute inset-5 rounded-full border border-blue-300/20" />
            <div className="absolute inset-10 rounded-full border border-dashed border-blue-300/20" />
            <div className="relative">
              <div className="mx-auto grid h-16 w-16 place-items-center rounded-3xl bg-blue-500 text-[26px] text-white shadow-[0_18px_50px_-24px_rgba(94,106,210,1)]">
                <IconUsers />
              </div>
              <div className="mt-4 font-display text-[34px] font-800 text-ink-900">200+</div>
              <div className="mt-1 text-[13px] text-ink-500">{zh ? '受访者智能体' : 'respondent agents'}</div>
              <p className="mx-auto mt-4 max-w-[210px] text-[12.5px] leading-relaxed text-ink-500">
                {zh ? '每个智能体都保留来源证据、置信度和 NA 边界。' : 'Each agent keeps source evidence, confidence, and NA boundaries.'}
              </p>
            </div>
          </div>

          <div className="rounded-[28px] border border-white/10 bg-white/[0.04] p-5">
            <div className="flex items-center justify-between gap-3">
              <div>
                <div className="font-mono text-[11px] uppercase tracking-[0.24em] text-amber-300">{zh ? '实时' : 'realtime'}</div>
                <h3 className="mt-2 font-display text-[22px] font-800 text-ink-900">{zh ? '运行侧' : 'Run side'}</h3>
              </div>
              <span className="rounded-full border border-white/10 px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.16em] text-ink-400">{zh ? '复用受访者池' : 'reuse pool'}</span>
            </div>
            <div className="mt-5 grid gap-3">
              {realtimeLoop.map((item, index) => <LoopNode key={item.t} item={item} index={index} zh={zh} />)}
            </div>
          </div>
        </div>

        <div className="mt-5 flex flex-wrap items-center justify-center gap-4 text-[12.5px] text-ink-500">
          <span className="inline-flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full bg-blue-400" />{zh ? '确定性代码' : 'deterministic code'}</span>
          <span className="inline-flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full bg-amber-300" />{zh ? 'LLM 判断' : 'LLM judgment'}</span>
          <span className="inline-flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full bg-ink-400" />{zh ? '无支持时标 NA' : 'NA when unsupported'}</span>
        </div>
      </Reveal>
    </section>
  )
}

function ProofEvidence() {
  const { locale } = useLocale()
  const zh = isZh(locale)
  const proofEvidence = zh ? ZH_PROOF_EVIDENCE : PROOF_EVIDENCE
  const [open, setOpen] = useState('01')
  const active = proofEvidence.find((e) => e.id === open)
  return (
    <SpotlightCard className="mx-auto mt-10 max-w-5xl rounded-[32px] border border-white/10 bg-white/[0.04] p-2 backdrop-blur-2xl">
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 pb-3 pt-4">
        <span className="font-mono text-[12px] text-ink-400">market-pilot / traceback</span>
        <span className="rounded-full border border-white/10 bg-white/[0.04] px-2.5 py-1 font-mono text-[10.5px] text-ink-400">{zh ? '演示 · 隐私安全 · 证据可追溯' : 'demo · privacy-safe · evidence-linked'}</span>
      </div>

      <div className="grid gap-2 p-1.5 lg:grid-cols-[0.95fr_1.1fr]">
        <div className="rounded-[28px] border border-white/[0.07] bg-canvas/45 p-6">
          <div className="font-mono text-[11px] uppercase tracking-[0.24em] text-blue-300">{zh ? '报告主张' : 'report sentence'}</div>
          <p className="mt-4 font-display text-[24px] font-800 leading-tight text-ink-900 sm:text-[30px]">
            {zh ? '降价焦虑是该样本中最强烈的负面信号。' : 'Price-drop anxiety is the heaviest negative signal in this sample.'}
          </p>
          <p className="mt-4 text-[14px] leading-relaxed text-ink-500">
            {zh ? '这句话不是凭直觉写成的，必须从最终报告回溯到聚合态度，再回到受访者证据。' : 'This sentence is not written from intuition. It must trace back from the final report, to aggregated attitudes, to respondent evidence.'}
          </p>

          <div className="mt-6 grid gap-2">
            {(zh ? ['聚合主张', '受访者态度', '来源证据', '面向用户的脱敏'] : ['Aggregated claim', 'Respondent stance', 'Source evidence', 'User-facing masking']).map((item, index) => (
              <div key={item} className="flex items-center gap-3 rounded-2xl border border-white/[0.07] bg-white/[0.025] px-3.5 py-3">
                <span className="grid h-7 w-7 place-items-center rounded-full bg-blue-500/12 font-mono text-[11px] text-blue-300">{index + 1}</span>
                <span className="text-[13.5px] font-600 text-ink-700">{item}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-[28px] border border-white/[0.07] bg-canvas/45 p-4">
          <div className="grid gap-2 sm:grid-cols-3">
            {proofEvidence.map((e) => {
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
                {zh ? '证据' : 'evidence'} {active.id}
              </span>
              <span className="rounded-full border border-white/10 px-3 py-1 font-mono text-[10.5px] text-ink-400">
                {zh ? '置信度' : 'confidence'} {active.conf.toFixed(2)}
              </span>
              <span className="rounded-full border border-white/10 px-3 py-1 font-mono text-[10.5px] text-ink-400">
                {zh ? '已脱敏' : 'masked'}
              </span>
            </div>

            <p key={active.id} className="mt-5 border-l-2 border-blue-400/55 pl-4 text-[15px] leading-relaxed text-ink-800">
              {active.quote}
            </p>

            <div className="mt-5 grid gap-3 sm:grid-cols-2">
              <div className="rounded-2xl border border-white/[0.07] bg-white/[0.025] p-4">
                <div className="font-mono text-[10px] uppercase tracking-[0.18em] text-ink-400">{zh ? '允许的推断' : 'allowed inference'}</div>
                <p className="mt-2 text-[13px] leading-relaxed text-ink-600">{zh ? '从直接表达的不满中推断对降价的态度。' : 'Infer attitude toward price cuts from directly stated frustration.'}</p>
              </div>
              <div className="rounded-2xl border border-white/[0.07] bg-white/[0.025] p-4">
                <div className="font-mono text-[10px] uppercase tracking-[0.18em] text-ink-400">{zh ? '禁止的推断' : 'blocked inference'}</div>
                <p className="mt-2 text-[13px] leading-relaxed text-ink-600">{zh ? '不得编造收入、家庭状态或预算；没有支持的字段保持 NA。' : 'Do not invent income, household status, or budget. Unsupported fields remain NA.'}</p>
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
  const { locale } = useLocale()
  const zh = isZh(locale)
  const sources = zh ? ZH_SOURCES : SOURCES
  const govern = zh ? ZH_GOVERN : GOVERN
  const moat = zh ? ZH_MOAT : MOAT
  return (
    <div className="relative overflow-hidden">
      <Breadcrumb items={[{ label: zh ? '技术原理' : 'How it works' }]} />
      <ScrollRails chapters={zh ? ZH_CHAPTERS : CHAPTERS} />

      <div className="pointer-events-none absolute -right-32 top-10 h-96 w-96 rounded-full bg-blue-500/10 blur-[120px]" />
      <div className="pointer-events-none absolute -left-40 top-[680px] h-96 w-96 rounded-full bg-blue-500/[0.06] blur-[130px]" />

      <EvidenceHero />

      <section id="t-data" className="relative mx-auto max-w-5xl px-5 py-20 sm:px-8">
        <Reveal>
          <Eyebrow>02 · {zh ? '数据基础' : 'Data foundation'}</Eyebrow>
          <h2 className="mt-4 max-w-2xl font-display text-[30px] font-800 tracking-tight text-ink-900 sm:text-[40px]">
            {zh ? '把真实数据塑造成可用的受访者面板。' : 'Real data, shaped into a usable panel.'}
          </h2>
          <p className="mt-4 max-w-2xl text-[15px] leading-relaxed text-ink-500">
            {zh ? 'Market Pilot 根据问题寻找合适来源，为本次研究构建受访者面板，并始终保留证据链。' : 'Market Pilot follows the question to the right sources, builds a respondent panel for that run, and keeps the evidence trail attached.'}
          </p>
        </Reveal>

        <Reveal delay={0.05}>
          <div className="mt-9"><LogoLoop logos={TECH_LOGOS} rows={2} size={22} /></div>
        </Reveal>

        <div className="mt-8 grid gap-5 md:grid-cols-3">
          {sources.map((s, i) => (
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
            {(zh ? [['20', '+', '数据来源平台'], ['200', '+', '每次研究的受访者'], ['100', '%', '可追溯主张']] : [['20', '+', 'source platforms'], ['200', '+', 'respondents per run'], ['100', '%', 'traceable claims']]).map(([n, suf, l]) => (
              <div key={l} className="bg-canvas/60 px-5 py-7 text-center">
                <CountUp end={Number(n)} suffix={suf} className="font-display text-[34px] font-800 text-ink-900 sm:text-[40px]" />
                <div className="mt-1.5 text-[12.5px] text-ink-500">{l}</div>
              </div>
            ))}
          </div>
        </Reveal>
      </section>

      <TechLoopMap />

      <section id="t-govern" className="relative mx-auto max-w-5xl px-5 py-20 sm:px-8">
        <Reveal>
          <Eyebrow>04 · {zh ? '数据治理' : 'Governance'}</Eyebrow>
          <h2 className="mt-4 max-w-2xl font-display text-[30px] font-800 tracking-tight text-ink-900 sm:text-[40px]">
            {zh ? '受访者来自提取，而不是编造。' : 'A respondent is extracted, not invented.'}
          </h2>
          <p className="mt-4 max-w-2xl text-[15px] leading-relaxed text-ink-500">
            {zh ? '原始社交数据必须经过严格处理才能用于研究；生成任何回答前，数据会通过多层治理。' : 'Raw social data needs discipline before it can become research. We pass it through layered governance before any answer is generated.'}
          </p>
        </Reveal>

        <div className="mt-10 space-y-3">
          {govern.map((g, i) => (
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

      <section id="t-moat" className="relative mx-auto max-w-5xl px-5 py-20 sm:px-8">
        <Reveal>
          <Eyebrow>05 · {zh ? '可信护城河' : 'Trust moat'}</Eyebrow>
          <h2 className="mt-4 max-w-2xl font-display text-[30px] font-800 tracking-tight text-ink-900 sm:text-[40px]">
            {zh ? '系统为什么能够保持诚实。' : 'Why the system can stay honest.'}
          </h2>
        </Reveal>

        <Reveal delay={0.05}>
          <div className="mt-8 overflow-hidden rounded-[28px] border border-blue-400/20 bg-blue-500/[0.06] p-8 text-center sm:p-12">
            <div className="font-mono text-[12px] uppercase tracking-[0.3em] text-blue-300">{zh ? 'NA 纪律' : 'NA discipline'}</div>
            <p className="mx-auto mt-4 max-w-2xl font-display text-[26px] font-800 leading-snug text-ink-900 sm:text-[34px]">
              {zh ? '其他工具总会回答。Market Pilot 可以说：“证据不足。”' : 'Other tools always answer. Market Pilot can say, “not enough evidence.”'}
            </p>
          </div>
        </Reveal>

        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          {moat.map((m, i) => (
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

      <section id="t-proof" className="relative mx-auto max-w-5xl px-5 py-20 sm:px-8">
        <Reveal>
          <Eyebrow>06 · {zh ? '证据回溯' : 'Traceback'}</Eyebrow>
          <h2 className="mt-4 max-w-2xl font-display text-[30px] font-800 tracking-tight text-ink-900 sm:text-[40px]">
            {zh ? '从报告中的一句话，点回它的证据。' : 'Click from a report sentence back to the evidence.'}
          </h2>
          <p className="mt-4 max-w-xl text-[15px] leading-relaxed text-ink-500">
            {zh ? '可追溯性被写进工作流：最终主张、受访者态度、证据行和脱敏规则必须彼此一致。' : 'Traceability is built into the workflow: final claims, respondent attitudes, evidence lines, and masking rules have to line up.'}
          </p>
        </Reveal>
        <Reveal delay={0.05}><ProofEvidence /></Reveal>

        <Reveal delay={0.1}>
          <div className="mt-14 flex flex-wrap items-center gap-3">
            <button onClick={() => navigate('/research')} className="inline-flex h-11 items-center gap-2 rounded-full bg-blue-500 px-6 text-[15px] font-600 text-white transition-transform hover:-translate-y-0.5">
              {zh ? '开始一次研究' : 'See it run'} <IconArrowRight />
            </button>
            <button onClick={() => navigate(publicPathForLocale('/solutions', locale))} className="inline-flex h-11 items-center gap-2 rounded-full border border-ink-300 bg-surface px-6 text-[15px] font-600 text-ink-700 transition-colors hover:border-blue-300 hover:text-blue-600">
              {zh ? '探索适用场景' : 'Explore use cases'}
            </button>
          </div>
        </Reveal>
      </section>
    </div>
  )
}
