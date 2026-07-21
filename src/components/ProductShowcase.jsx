import { useState } from 'react'
import SpotlightCard from './SpotlightCard.jsx'
import { IconCheck, IconCompass, IconDoc, IconSparkle, IconChevronRight } from './Icons.jsx'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'

const QUERY = 'Do ingredient-conscious shoppers aged 35-45 actually trust anti-aging serums, and what makes them hesitate?'

const STEPS = [
  {
    t: 'Real corpus retrieval', d: 'Collected from Reddit r/SkincareAddiction and TikTok #antiaging', meta: '34 posts · 612 comments',
    detail: {
      kind: 'corpus',
      rows: [
        { text: 'Started retinol after 40. Wish I began earlier, but concentration labels matter.', likes: 212, src: 'Reddit' },
        { text: 'TikTok keeps hyping anti-aging miracles, but the ingredient list looks like marketing dust.', likes: 188, src: 'TikTok' },
        { text: 'With a limited budget, I would rather buy the right serum than a luxury cream.', likes: 156, src: 'Reddit' },
        { text: 'After 35, experimenting with skin care gets expensive. I would rather go slow.', likes: 121, src: 'Reddit' },
      ],
    },
  },
  {
    t: 'Noise cleanup', d: 'Remove placeholders, symbols, and zero-signal replies', meta: '41 removed · 571 kept',
    detail: {
      kind: 'denoise',
      rows: [
        { text: '......', reason: 'symbols only' },
        { text: '+1', reason: 'no signal' },
        { text: '@friend look at this', reason: 'mention only' },
      ],
    },
  },
  {
    t: 'Matched respondents', d: 'Find respondents with relevant signals from 312 grounded profiles', meta: '87 matched',
    detail: {
      kind: 'personas',
      rows: [
        {
          label: 'Respondent #1042', tag: 'Ingredient skeptic', src: 'Reddit',
          triples: [
            { k: 'Age', v: '35-45', c: 'high' },
            { k: 'Focus', v: 'Efficacy / value', c: 'high' },
            { k: 'Avoids', v: 'Concept ingredients', c: 'mid' },
          ],
          evidence: '"They market retinol as the hero, but the concentration is too low to matter."',
        },
        {
          label: 'Respondent #0788', tag: 'Value seeker', src: 'TikTok',
          triples: [
            { k: 'Age', v: '30-40', c: 'high' },
            { k: 'Stage', v: 'Comparing / waiting', c: 'high' },
            { k: 'Focus', v: 'Third-party tests', c: 'mid' },
          ],
          evidence: '"I wait for independent tests. I do not trust ad copy."',
        },
      ],
    },
  },
  {
    t: 'Responses and synthesis', d: 'Infer each response and cite evidence', meta: '87 / 87 answered',
    detail: {
      kind: 'voices',
      rows: [
        { label: 'Ingredient skeptic', att: 'cautiously positive', conf: 'high', say: 'If the concentration is clear, I would buy. If not, price does not matter.', dot: 'bg-blue-500' },
        { label: 'Value seeker', att: 'waiting for proof', conf: 'mid', say: 'I want to see independent tests before deciding.', dot: 'bg-ink-400' },
        { label: 'Minimalist buyer', att: 'not convinced', conf: 'high', say: 'I want fewer skin-care steps. Anti-aging serum feels unnecessary.', dot: 'bg-ink-600' },
      ],
    },
  },
]

const FINDINGS = [
  'Ingredient transparency is the first trust gate, often stronger than price.',
  'People will pay more for clear concentration labels and independent testing.',
  'After 35, trial-and-error tolerance drops. Expensive no longer means effective.',
]
const DIST = [
  { label: 'Cautiously positive', pct: 52, dot: 'bg-blue-500' },
  { label: 'Waiting for proof', pct: 33, dot: 'bg-ink-400' },
  { label: 'Not convinced', pct: 15, dot: 'bg-ink-600' },
]
const QUOTES = [
  { t: 'If the retinol concentration is unclear, I pass. The ingredient list tells me more than the ad.', s: 'Reddit · r/Skincare**' },
  { t: 'After 35, I cannot keep experimenting. Ingredients first, budget second.', s: 'TikTok · @sk****fan' },
]

const ZH_QUERY = '35-45 岁关注成分的消费者真的信任抗老精华吗？是什么让他们犹豫？'
const ZH_STEPS = [
  { t: '真实语料检索', d: '采集自 Reddit r/SkincareAddiction 与 TikTok #antiaging', meta: '34 篇帖子 · 612 条评论', detail: { kind: 'corpus', rows: [
    { text: '40 岁后开始用视黄醇，希望更早开始，但浓度标注很重要。', likes: 212, src: 'Reddit' }, { text: 'TikTok 一直吹抗老奇迹，可成分表看起来只是营销粉尘。', likes: 188, src: 'TikTok' }, { text: '预算有限，我宁愿买对精华，也不买奢华面霜。', likes: 156, src: 'Reddit' }, { text: '35 岁后试错护肤越来越贵，我宁愿慢一点。', likes: 121, src: 'Reddit' },
  ] } },
  { t: '噪声清理', d: '移除占位符、纯符号与零信号回复', meta: '移除 41 条 · 保留 571 条', detail: { kind: 'denoise', rows: [
    { text: '......', reason: '仅符号' }, { text: '+1', reason: '无有效信号' }, { text: '@朋友 看这个', reason: '仅提及' },
  ] } },
  { t: '匹配受访者', d: '从 312 个有真实依据的画像中寻找相关受访者', meta: '匹配 87 人', detail: { kind: 'personas', rows: [
    { label: '受访者 #1042', tag: '成分怀疑者', src: 'Reddit', triples: [{ k: '年龄', v: '35-45', c: '高' }, { k: '关注', v: '功效 / 价值', c: '高' }, { k: '回避', v: '概念成分', c: '中' }], evidence: '“他们把视黄醇当主角宣传，但浓度低到没有意义。”' },
    { label: '受访者 #0788', tag: '价值追求者', src: 'TikTok', triples: [{ k: '年龄', v: '30-40', c: '高' }, { k: '阶段', v: '比较 / 等待', c: '高' }, { k: '关注', v: '第三方测试', c: '中' }], evidence: '“我会等独立测试，不信广告文案。”' },
  ] } },
  { t: '作答与聚合', d: '逐人推演回答并引用证据', meta: '87 / 87 已作答', detail: { kind: 'voices', rows: [
    { label: '成分怀疑者', att: '谨慎积极', conf: '高', say: '浓度清楚我会买，否则价格并不重要。', dot: 'bg-blue-500' }, { label: '价值追求者', att: '等待证据', conf: '中', say: '决定前我想看到独立测试。', dot: 'bg-ink-400' }, { label: '极简买家', att: '未被说服', conf: '高', say: '我想减少护肤步骤，抗老精华显得没有必要。', dot: 'bg-ink-600' },
  ] } },
]
const ZH_FINDINGS = ['成分透明是第一道信任门槛，影响往往强于价格。', '消费者愿意为清晰浓度标注和独立测试支付更多。', '35 岁后对试错的容忍度下降，昂贵不再等于有效。']
const ZH_DIST = [{ label: '谨慎积极', pct: 52, dot: 'bg-blue-500' }, { label: '等待证据', pct: 33, dot: 'bg-ink-400' }, { label: '未被说服', pct: 15, dot: 'bg-ink-600' }]
const ZH_QUOTES = [{ t: '视黄醇浓度不清楚，我就不会买。成分表比广告更有用。', s: 'Reddit · r/Skincare**' }, { t: '35 岁后不能一直试错。先看成分，再看预算。', s: 'TikTok · @sk****fan' }]

function CardFrame({ label, icon: Icon, children, bodyClassName = 'p-3.5' }) {
  return (
    <div className="overflow-hidden rounded-2xl border border-white/[0.07] bg-canvas/50">
      <div className="flex items-center justify-between border-b border-white/[0.06] px-4 py-2.5">
        <div className="flex items-center gap-2 font-mono text-[11.5px] text-ink-400">
          <Icon className="text-blue-500" />
          {label}
        </div>
        <div className="flex gap-1">
          {['bg-ink-300', 'bg-ink-300', 'bg-blue-500'].map((c, i) => (
            <span key={i} className={`h-2 w-2 rounded-full ${c}`} />
          ))}
        </div>
      </div>
      <div className={bodyClassName}>{children}</div>
    </div>
  )
}

/* 展开内容:每种步骤一套细节(同真面板的 StepBody) */
function StepDetail({ detail, zh }) {
  if (detail.kind === 'corpus') {
    return (
      <div className="space-y-1.5">
        {detail.rows.map((r, i) => (
          <div key={i} className="rounded-lg bg-white/[0.03] px-2.5 py-1.5 text-[11.5px] leading-relaxed text-ink-600">
            “{r.text}”
            <span className="ml-1 font-mono text-[10px] text-ink-400">· {r.src} · {r.likes} {zh ? '赞' : 'likes'}</span>
          </div>
        ))}
      </div>
    )
  }
  if (detail.kind === 'denoise') {
    return (
      <div className="space-y-1.5">
        {detail.rows.map((r, i) => (
          <div key={i} className="flex items-center gap-2 rounded-lg bg-white/[0.03] px-2.5 py-1.5 text-[11.5px] text-ink-500">
            <span className="truncate">“{r.text}”</span>
            <span className="ml-auto shrink-0 rounded-full bg-white/[0.06] px-1.5 py-0.5 text-[10px] text-ink-400">{r.reason}</span>
          </div>
        ))}
      </div>
    )
  }
  if (detail.kind === 'personas') {
    return (
      <div className="space-y-2">
        {detail.rows.map((p) => (
          <div key={p.label} className="rounded-xl border border-blue-400/20 bg-blue-500/[0.06] p-3">
            <div className="flex items-center gap-1.5 text-[12px]">
              <span className="font-700 text-ink-800">{p.label}</span>
              <span className="rounded-full bg-blue-500/15 px-1.5 py-0.5 text-[10px] font-700 text-blue-300">{p.tag}</span>
              <span className="ml-auto rounded-full bg-white/[0.05] px-1.5 py-0.5 font-mono text-[10px] text-ink-400">{p.src}</span>
            </div>
            <div className="mt-2 divide-y divide-white/[0.05] rounded-lg border border-white/[0.06]">
              {p.triples.map((t) => (
                <div key={t.k} className="grid grid-cols-[68px_1fr_auto] items-center gap-2 px-2.5 py-1.5 text-[11.5px]">
                  <span className="text-ink-400">{t.k}</span>
                  <span className="font-600 text-ink-700">{t.v}</span>
                  <span className={`rounded-full px-1.5 py-0.5 text-[9.5px] font-700 ${t.c === 'high' ? 'bg-blue-500 text-white' : 'bg-ink-300 text-ink-50'}`}>{t.c}</span>
                </div>
              ))}
            </div>
            <p className="mt-2 border-l-2 border-blue-400/50 pl-2 text-[11.5px] leading-relaxed text-ink-500">{zh ? '证据' : 'Evidence'}: {p.evidence}</p>
          </div>
        ))}
      </div>
    )
  }
  // voices
  return (
    <div className="space-y-1.5">
      {detail.rows.map((v, i) => (
        <div key={i} className="rounded-lg bg-white/[0.03] px-2.5 py-2 text-[11.5px]">
          <div className="flex items-center gap-2">
            <span className={`h-1.5 w-1.5 rounded-full ${v.dot}`} />
            <span className="font-600 text-ink-700">{v.label}</span>
            <span className="text-ink-400">· {v.att} · {v.conf}</span>
          </div>
          <div className="mt-1 border-l-2 border-blue-400/40 pl-2 text-ink-500">“{v.say}”</div>
        </div>
      ))}
    </div>
  )
}

function PipelineStep({ s, defaultOpen, zh }) {
  const [open, setOpen] = useState(defaultOpen)
  return (
    <div className="rounded-xl border border-white/[0.06] bg-white/[0.02]">
      <button
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-start gap-2.5 px-3 py-2.5 text-left"
      >
        <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full bg-blue-500 text-white">
          <IconCheck className="text-[11px]" />
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center justify-between gap-2">
            <span className="text-[13px] font-700 text-ink-800">{s.t}</span>
            <span className="shrink-0 font-mono text-[10.5px] text-blue-300">{s.meta}</span>
          </span>
          <span className="mt-0.5 block text-[11.5px] leading-snug text-ink-500">{s.d}</span>
        </span>
        <IconChevronRight className={`mt-0.5 shrink-0 text-[13px] text-ink-400 transition-transform ${open ? 'rotate-90' : ''}`} />
      </button>
      <div
        style={{
          maxHeight: open ? 600 : 0,
          opacity: open ? 1 : 0,
          overflow: 'hidden',
          transition: 'max-height 320ms ease, opacity 320ms ease',
        }}
      >
        <div className="px-3 pb-3">
          <StepDetail detail={s.detail} zh={zh} />
        </div>
      </div>
    </div>
  )
}

export default function ProductShowcase() {
  const { locale } = useLocale()
  const zh = isZh(locale)
  const steps = zh ? ZH_STEPS : STEPS
  const findings = zh ? ZH_FINDINGS : FINDINGS
  const distribution = zh ? ZH_DIST : DIST
  const quotes = zh ? ZH_QUOTES : QUOTES
  return (
    <section className="relative mx-auto mt-28 max-w-6xl px-5 sm:px-8">
      <div className="text-center">
        <div className="font-mono text-[12px] font-600 uppercase tracking-[0.32em] text-blue-500">
          {zh ? '产品内部' : 'Inside the product'}
        </div>
        <h2 className="mx-auto mt-4 max-w-2xl font-display text-[32px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[44px]">
          {zh ? '看看答案是如何构建的。' : 'See how the answer was built.'}
        </h2>
        <p className="mx-auto mt-4 max-w-xl text-[15px] leading-relaxed text-ink-500">
          {zh ? '不是凭空编造的 Persona。每项主张都关联一位受访者和可复核的信号。' : 'Not a persona invented from thin air. Every claim is tied to a respondent and a reviewable signal.'}
        </p>
      </div>

      <div className="mx-auto mt-9 flex max-w-3xl items-start gap-3 rounded-2xl border border-white/10 bg-white/[0.04] px-5 py-4 backdrop-blur-xl">
        <span className="mt-0.5 shrink-0 rounded-lg bg-blue-500/15 px-2 py-0.5 font-mono text-[11px] font-700 text-blue-300">Q</span>
        <p className="text-left text-[15px] font-600 leading-relaxed text-ink-800">{zh ? ZH_QUERY : QUERY}</p>
      </div>

      <div className="mt-6 grid items-start gap-5 lg:grid-cols-2">
        <div>
          <SpotlightCard className="rounded-[24px] border border-white/10 bg-white/[0.035] p-3 backdrop-blur-2xl">
            <div className="mb-2.5 flex items-center justify-between px-1">
              <span className="font-mono text-[11.5px] font-700 uppercase tracking-[0.18em] text-ink-500">01 · {zh ? '工作流' : 'Workflow'}</span>
              <span className="rounded-full border border-white/10 bg-white/[0.04] px-2 py-0.5 font-mono text-[10px] text-ink-400">{zh ? '演示 · 隐私安全' : 'demo · privacy-safe'}</span>
            </div>
            <CardFrame label="market-pilot / pipeline" icon={IconCompass} bodyClassName="p-2">
              <div className="ps-scroll max-h-[440px] space-y-2 overflow-y-auto p-1.5">
                {steps.map((s, i) => (
                  <PipelineStep key={s.t} s={s} defaultOpen={i === 0} zh={zh} />
                ))}
                <div className="pt-1 text-center font-mono text-[10px] text-ink-400">{zh ? '展开任一步骤 · 在面板内滚动' : 'Open any step · scroll inside the panel'}</div>
              </div>
            </CardFrame>
          </SpotlightCard>
        </div>

        <div>
          <SpotlightCard className="rounded-[24px] border border-white/10 bg-white/[0.035] p-3 backdrop-blur-2xl">
            <div className="mb-2.5 flex items-center justify-between px-1">
              <span className="font-mono text-[11.5px] font-700 uppercase tracking-[0.18em] text-ink-500">02 · {zh ? '报告' : 'Report'}</span>
              <span className="rounded-full border border-white/10 bg-white/[0.04] px-2 py-0.5 font-mono text-[10px] text-ink-400">{zh ? '可追溯 · 11 个章节' : 'traceable · 11 sections'}</span>
            </div>
            <CardFrame label="market-pilot / report" icon={IconDoc}>
              <div className="rounded-xl border border-white/[0.06] bg-white/[0.02] p-3">
                <div className="font-mono text-[10.5px] uppercase tracking-[0.18em] text-blue-300">{zh ? '执行摘要' : 'Executive Summary'}</div>
                <p className="mt-1.5 text-[12.5px] leading-relaxed text-ink-700">
                  {zh ? '这群人并不排斥抗老护理。成分信息清楚时会购买；浓度、证据或价值不明时会犹豫。' : 'This audience is not rejecting anti-aging care. They buy when the ingredient story is legible, and hesitate when concentration, proof, or value is unclear.'}
                </p>
              </div>

              <div className="mt-2.5">
                <div className="mb-1 text-[11.5px] font-700 text-ink-500">{zh ? '关键发现' : 'Key findings'}</div>
                <ul className="space-y-1.5">
                  {findings.map((f, i) => (
                    <li key={i} className="flex gap-2 text-[12px] leading-relaxed text-ink-600">
                      <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-blue-500" />{f}
                    </li>
                  ))}
                </ul>
              </div>

              <div className="mt-3">
                <div className="mb-1.5 text-[11.5px] font-700 text-ink-500">{zh ? '回答分布 · 87 位受访者' : 'Response distribution · 87 respondents'}</div>
                <div className="space-y-1.5">
                  {distribution.map((d) => (
                    <div key={d.label} className="flex items-center gap-2">
                      <span className={`h-1.5 w-1.5 rounded-full ${d.dot}`} />
                      <span className="w-16 shrink-0 text-[11.5px] text-ink-600">{d.label}</span>
                      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/[0.06]">
                        <div
                          style={{ width: `${d.pct}%`, transition: 'width 700ms ease' }}
                          className={`h-full rounded-full ${d.dot}`}
                        />
                      </div>
                      <span className="w-8 shrink-0 text-right font-mono text-[11px] text-ink-500">{d.pct}%</span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="mt-3">
                <div className="mb-1.5 flex items-center gap-1.5 text-[11.5px] font-700 text-ink-500">
                  <IconSparkle className="text-[12px] text-blue-400" />{zh ? '精选受访者原话' : 'Selected respondent quotes'}
                </div>
                <div className="grid gap-1.5 sm:grid-cols-2">
                  {quotes.map((q) => (
                    <div key={q.t} className="rounded-xl border border-white/[0.06] bg-white/[0.02] p-2.5">
                      <p className="text-[11.5px] leading-relaxed text-ink-700">“{q.t}”</p>
                      <div className="mt-1.5 font-mono text-[10px] text-ink-400">{q.s}</div>
                    </div>
                  ))}
                </div>
              </div>
            </CardFrame>
          </SpotlightCard>
        </div>
      </div>

      <p className="mt-5 text-center text-[12px] text-ink-400">
        {zh ? '仅为演示样本 · 个人细节已脱敏 · 生产报告中的每项主张都保留证据链。' : 'Demo sample only · personal details are masked · every production claim keeps its evidence trail.'}
      </p>
    </section>
  )
}
