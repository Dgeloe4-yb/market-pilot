import { useState } from 'react'
import SpotlightCard from './SpotlightCard.jsx'
import { IconCheck, IconCompass, IconDoc, IconSparkle, IconChevronRight } from './Icons.jsx'

/* 营销页用的「真产品缩小 mock」—— 1:1 复刻 /research 的视觉语汇。
   案例为演示假数据(美妆·抗老·35-45 成分怀疑党 · Reddit+TikTok),全程标「演示·已脱敏」。
   流水线每一步可展开(同真面板),外层卡尺寸固定,内部独立滚动。 */

const QUERY = '35-45 岁的成分党，对「抗老精华」到底买不买账？最在意什么、又在防什么坑？'

/* —— 面板一:数据治理流水线(每步可展开) —— */
const STEPS = [
  {
    t: '真实语料采集', d: '从 Reddit r/SkincareAddiction + TikTok #antiaging 采集', meta: '34 帖 · 612 条评论',
    detail: {
      kind: 'corpus',
      rows: [
        { text: '40+ 才开始用 A 醇，后悔没早点，但一定要看清浓度标注。', likes: 212, src: 'Reddit' },
        { text: 'TikTok 上吹的抗老神器，成分表一看就是概念添加。', likes: 188, src: 'TikTok' },
        { text: '预算有限，与其买贵妇面霜不如买对浓度的精华。', likes: 156, src: 'Reddit' },
        { text: '35 岁后皮肤试错成本太高，宁可慢也不乱试。', likes: 121, src: 'Reddit' },
      ],
    },
  },
  {
    t: '去噪清洗', d: '剔除占位 / 纯符号 / 零信息复读', meta: '命中噪声 41 → 保留 571',
    detail: {
      kind: 'denoise',
      rows: [
        { text: '。。。。。。', reason: '纯符号' },
        { text: '+1', reason: '零信息复读' },
        { text: '@某某 快看这个', reason: '纯 @ / 无观点' },
      ],
    },
  },
  {
    t: '命中相关人群', d: '312 个真实人设中筛出有相关信号者', meta: '命中 87 人',
    detail: {
      kind: 'personas',
      rows: [
        {
          label: '人设 #1042', tag: '成分怀疑党', src: 'Reddit',
          triples: [
            { k: '年龄', v: '35-45', c: '高' },
            { k: '核心关注点', v: '成分功效 / 性价比', c: '高' },
            { k: '在防的坑', v: '概念添加 · 智商税', c: '中' },
          ],
          evidence: '“宣传抗老主打 A 醇，结果浓度低到可以忽略，纯纯交概念税。”',
        },
        {
          label: '人设 #0788', tag: '性价比党', src: 'TikTok',
          triples: [
            { k: '年龄', v: '30-40', c: '高' },
            { k: '决策阶段', v: '比价 / 等实测', c: '高' },
            { k: '核心关注点', v: '第三方测评 > 广告', c: '中' },
          ],
          evidence: '“等博主第三方实测出来再下单，广告词一律不信。”',
        },
      ],
    },
  },
  {
    t: '真实作答 + 聚合', d: '逐人推演态度，必引原话为证', meta: '87 / 87 已作答',
    detail: {
      kind: 'voices',
      rows: [
        { label: '成分怀疑党 · 都市女性', att: '谨慎看好', conf: '高', say: '浓度写清楚我就买，否则再便宜也不碰。', dot: 'bg-blue-500' },
        { label: '性价比党 · 二线妈妈', att: '观望待证', conf: '中', say: '想等第三方实测出来再决定。', dot: 'bg-ink-400' },
        { label: '极简党 · 职场男', att: '不买账', conf: '高', say: '护肤步骤越少越好，抗老精华对我是伪需求。', dot: 'bg-ink-600' },
      ],
    },
  },
]

/* —— 面板二:可溯源报告 —— */
const FINDINGS = [
  '“成分表透明度”是买不买账的第一开关，权重高于价格本身。',
  '愿为「写清浓度 + 第三方实测」溢价，但厌恶模糊的概念营销。',
  '35+ 后试错意愿骤降：先看成分、再看预算，贵 ≠ 有效。',
]
const DIST = [
  { label: '谨慎看好', pct: 52, dot: 'bg-blue-500' },
  { label: '观望待证', pct: 33, dot: 'bg-ink-400' },
  { label: '不买账', pct: 15, dot: 'bg-ink-600' },
]
const QUOTES = [
  { t: 'A 醇浓度不写清楚的直接 pass，成分表比广告实在。', s: 'Reddit · r/Skincare**' },
  { t: '三十五以后真不敢乱试，先看成分再看预算。', s: 'TikTok · @sk****fan' },
]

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
function StepDetail({ detail }) {
  if (detail.kind === 'corpus') {
    return (
      <div className="space-y-1.5">
        {detail.rows.map((r, i) => (
          <div key={i} className="rounded-lg bg-white/[0.03] px-2.5 py-1.5 text-[11.5px] leading-relaxed text-ink-600">
            “{r.text}”
            <span className="ml-1 font-mono text-[10px] text-ink-400">· {r.src} · 赞{r.likes}</span>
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
                  <span className={`rounded-full px-1.5 py-0.5 text-[9.5px] font-700 ${t.c === '高' ? 'bg-blue-500 text-white' : 'bg-ink-300 text-ink-50'}`}>{t.c}</span>
                </div>
              ))}
            </div>
            <p className="mt-2 border-l-2 border-blue-400/50 pl-2 text-[11.5px] leading-relaxed text-ink-500">证据：{p.evidence}</p>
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

function PipelineStep({ s, defaultOpen }) {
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
      {/* 折叠:用 inline style 控 max-height(本项目 framer height / grid-fr / Tailwind 任意值均不生效) */}
      <div
        style={{
          maxHeight: open ? 600 : 0,
          opacity: open ? 1 : 0,
          overflow: 'hidden',
          transition: 'max-height 320ms ease, opacity 320ms ease',
        }}
      >
        <div className="px-3 pb-3">
          <StepDetail detail={s.detail} />
        </div>
      </div>
    </div>
  )
}

export default function ProductShowcase() {
  return (
    <section className="relative mx-auto mt-28 max-w-6xl px-5 sm:px-8">
      {/* 标题 */}
      <div className="text-center">
        <div className="font-mono text-[12px] font-600 uppercase tracking-[0.32em] text-blue-500">
          Inside the product · 真实流水线
        </div>
        <h2 className="mx-auto mt-4 max-w-2xl font-display text-[32px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[44px]">
          把「怎么得出的」<br className="sm:hidden" />摊开给你看
        </h2>
        <p className="mx-auto mt-4 max-w-xl text-[15px] leading-relaxed text-ink-500">
          不是 LLM 凭空编一个用户。每个结论，背后是一条可追溯的真实声音。
        </p>
      </div>

      {/* 研究问题条 */}
      <div className="mx-auto mt-9 flex max-w-3xl items-start gap-3 rounded-2xl border border-white/10 bg-white/[0.04] px-5 py-4 backdrop-blur-xl">
        <span className="mt-0.5 shrink-0 rounded-lg bg-blue-500/15 px-2 py-0.5 font-mono text-[11px] font-700 text-blue-300">Q</span>
        <p className="text-left text-[15px] font-600 leading-relaxed text-ink-800">{QUERY}</p>
      </div>

      {/* 两张 mock 面板 */}
      <div className="mt-6 grid items-start gap-5 lg:grid-cols-2">
        {/* 面板一:流水线(外层固定 · 内部滚动 · 每步可展开) */}
        <div>
          <SpotlightCard className="rounded-[24px] border border-white/10 bg-white/[0.035] p-3 backdrop-blur-2xl">
            <div className="mb-2.5 flex items-center justify-between px-1">
              <span className="font-mono text-[11.5px] font-700 uppercase tracking-[0.18em] text-ink-500">01 · Pipeline</span>
              <span className="rounded-full border border-white/10 bg-white/[0.04] px-2 py-0.5 font-mono text-[10px] text-ink-400">演示 · 已脱敏</span>
            </div>
            <CardFrame label="market-pilot / pipeline" icon={IconCompass} bodyClassName="p-2">
              {/* 固定高度 · 内部独立滚动框 */}
              <div className="ps-scroll max-h-[440px] space-y-2 overflow-y-auto p-1.5">
                {STEPS.map((s, i) => (
                  <PipelineStep key={s.t} s={s} defaultOpen={i === 0} />
                ))}
                <div className="pt-1 text-center font-mono text-[10px] text-ink-400">↑ 点任意步骤展开 · 框内可滚动 ↑</div>
              </div>
            </CardFrame>
          </SpotlightCard>
        </div>

        {/* 面板二:可溯源报告 */}
        <div>
          <SpotlightCard className="rounded-[24px] border border-white/10 bg-white/[0.035] p-3 backdrop-blur-2xl">
            <div className="mb-2.5 flex items-center justify-between px-1">
              <span className="font-mono text-[11.5px] font-700 uppercase tracking-[0.18em] text-ink-500">02 · Report</span>
              <span className="rounded-full border border-white/10 bg-white/[0.04] px-2 py-0.5 font-mono text-[10px] text-ink-400">可溯源 · 11 节</span>
            </div>
            <CardFrame label="market-pilot / report" icon={IconDoc}>
              {/* 执行摘要 */}
              <div className="rounded-xl border border-white/[0.06] bg-white/[0.02] p-3">
                <div className="font-mono text-[10.5px] uppercase tracking-[0.18em] text-blue-300">Executive Summary</div>
                <p className="mt-1.5 text-[12.5px] leading-relaxed text-ink-700">
                  这群人不是不买抗老，而是只为「看得懂的成分」买单——透明度一旦缺失，价格再低也劝退。
                </p>
              </div>

              {/* 关键发现 */}
              <div className="mt-2.5">
                <div className="mb-1 text-[11.5px] font-700 text-ink-500">关键发现</div>
                <ul className="space-y-1.5">
                  {FINDINGS.map((f, i) => (
                    <li key={i} className="flex gap-2 text-[12px] leading-relaxed text-ink-600">
                      <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-blue-500" />{f}
                    </li>
                  ))}
                </ul>
              </div>

              {/* 倾向分布 */}
              <div className="mt-3">
                <div className="mb-1.5 text-[11.5px] font-700 text-ink-500">倾向分布 · 87 位真实人设</div>
                <div className="space-y-1.5">
                  {DIST.map((d, i) => (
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

              {/* 金句墙 */}
              <div className="mt-3">
                <div className="mb-1.5 flex items-center gap-1.5 text-[11.5px] font-700 text-ink-500">
                  <IconSparkle className="text-[12px] text-blue-400" />金句墙 · 真实原话(脱敏)
                </div>
                <div className="grid gap-1.5 sm:grid-cols-2">
                  {QUOTES.map((q) => (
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

      {/* 脚注:诚实标注 */}
      <p className="mt-5 text-center text-[12px] text-ink-400">
        以上为演示样例 · 数据与人设均已脱敏 · 真实运行中每条结论可逐句溯源
      </p>
    </section>
  )
}
