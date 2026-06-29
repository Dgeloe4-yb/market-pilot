import { motion } from 'framer-motion'
import SpotlightCard from './SpotlightCard.jsx'
import { IconCheck, IconCompass, IconDoc, IconSparkle } from './Icons.jsx'

/* 营销页用的「真产品缩小 mock」—— 1:1 复刻 /research 的视觉语汇。
   案例为演示假数据(美妆·抗老·35-45 成分怀疑党 · Reddit+TikTok),全程标「演示·已脱敏」。 */

const QUERY = '35-45 岁的成分党，对「抗老精华」到底买不买账？最在意什么、又在防什么坑？'

/* —— 面板一:数据治理流水线 —— */
const STEPS = [
  { t: '真实语料采集', d: '从 Reddit r/SkincareAddiction + TikTok #antiaging 采集', meta: '34 帖 · 612 条评论' },
  { t: '去噪清洗', d: '剔除占位 / 纯符号 / 零信息复读', meta: '命中噪声 41 → 保留 571' },
  { t: '命中相关人群', d: '312 个真实人设中筛出有相关信号者', meta: '命中 87 人' },
  { t: '真实作答 + 聚合', d: '逐人推演态度，必引原话为证', meta: '87 / 87 已作答' },
]

/* 三元组画像样例(值 + 置信度 + 证据) */
const PERSONA = {
  label: '人设 #1042', tag: '成分怀疑党', source: 'Reddit',
  triples: [
    { k: '年龄', v: '35-45', c: '高' },
    { k: '核心关注点', v: '成分功效 / 性价比', c: '高' },
    { k: '在防的坑', v: '概念添加 · 智商税', c: '中' },
  ],
  evidence: '“宣传抗老主打 A 醇，结果浓度低到可以忽略，纯纯交概念税。”',
}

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

function CardFrame({ label, icon: Icon, children }) {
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
      <div className="p-3.5">{children}</div>
    </div>
  )
}

export default function ProductShowcase() {
  return (
    <section className="relative mx-auto mt-28 max-w-6xl px-5 sm:px-8">
      {/* 标题 */}
      <motion.div
        initial={{ opacity: 0, y: 18 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true, margin: '-80px' }}
        transition={{ duration: 0.6 }}
        className="text-center"
      >
        <div className="font-mono text-[12px] font-600 uppercase tracking-[0.32em] text-blue-500">
          Inside the product · 真实流水线
        </div>
        <h2 className="mx-auto mt-4 max-w-2xl font-display text-[32px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[44px]">
          把「怎么得出的」<br className="sm:hidden" />摊开给你看
        </h2>
        <p className="mx-auto mt-4 max-w-xl text-[15px] leading-relaxed text-ink-500">
          不是 LLM 凭空编一个用户。每个结论，背后是一条可追溯的真实声音。
        </p>
      </motion.div>

      {/* 研究问题条 */}
      <motion.div
        initial={{ opacity: 0, y: 16 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true, margin: '-60px' }}
        transition={{ duration: 0.55, delay: 0.06 }}
        className="mx-auto mt-9 flex max-w-3xl items-start gap-3 rounded-2xl border border-white/10 bg-white/[0.04] px-5 py-4 backdrop-blur-xl"
      >
        <span className="mt-0.5 shrink-0 rounded-lg bg-blue-500/15 px-2 py-0.5 font-mono text-[11px] font-700 text-blue-300">Q</span>
        <p className="text-left text-[15px] font-600 leading-relaxed text-ink-800">{QUERY}</p>
      </motion.div>

      {/* 两张 mock 面板 */}
      <div className="mt-6 grid items-start gap-5 lg:grid-cols-2">
        {/* 面板一:流水线 */}
        <motion.div
          initial={{ opacity: 0, y: 26 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, margin: '-60px' }}
          transition={{ duration: 0.65 }}
        >
          <SpotlightCard className="rounded-[24px] border border-white/10 bg-white/[0.035] p-3 backdrop-blur-2xl">
            <div className="mb-2.5 flex items-center justify-between px-1">
              <span className="font-mono text-[11.5px] font-700 uppercase tracking-[0.18em] text-ink-500">01 · Pipeline</span>
              <span className="rounded-full border border-white/10 bg-white/[0.04] px-2 py-0.5 font-mono text-[10px] text-ink-400">演示 · 已脱敏</span>
            </div>
            <CardFrame label="market-pilot / pipeline" icon={IconCompass}>
              <div className="space-y-2">
                {STEPS.map((s, i) => (
                  <motion.div
                    key={s.t}
                    initial={{ opacity: 0, x: -8 }}
                    whileInView={{ opacity: 1, x: 0 }}
                    viewport={{ once: true }}
                    transition={{ duration: 0.4, delay: i * 0.1 }}
                    className="flex items-start gap-2.5 rounded-xl border border-white/[0.06] bg-white/[0.02] px-3 py-2.5"
                  >
                    <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full bg-blue-500 text-white">
                      <IconCheck className="text-[11px]" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[13px] font-700 text-ink-800">{s.t}</span>
                        <span className="shrink-0 font-mono text-[10.5px] text-blue-300">{s.meta}</span>
                      </div>
                      <div className="mt-0.5 text-[11.5px] leading-snug text-ink-500">{s.d}</div>
                    </div>
                  </motion.div>
                ))}
              </div>

              {/* 命中人设 · 三元组画像 */}
              <div className="mt-2.5 rounded-xl border border-blue-400/20 bg-blue-500/[0.06] p-3">
                <div className="flex items-center gap-1.5 text-[12px]">
                  <span className="font-700 text-ink-800">{PERSONA.label}</span>
                  <span className="rounded-full bg-blue-500/15 px-1.5 py-0.5 text-[10px] font-700 text-blue-300">{PERSONA.tag}</span>
                  <span className="ml-auto rounded-full bg-white/[0.05] px-1.5 py-0.5 font-mono text-[10px] text-ink-400">{PERSONA.source}</span>
                </div>
                <div className="mt-2 divide-y divide-white/[0.05] rounded-lg border border-white/[0.06]">
                  {PERSONA.triples.map((t) => (
                    <div key={t.k} className="grid grid-cols-[68px_1fr_auto] items-center gap-2 px-2.5 py-1.5 text-[11.5px]">
                      <span className="text-ink-400">{t.k}</span>
                      <span className="font-600 text-ink-700">{t.v}</span>
                      <span className={`rounded-full px-1.5 py-0.5 text-[9.5px] font-700 ${t.c === '高' ? 'bg-blue-500 text-white' : 'bg-ink-300 text-ink-50'}`}>{t.c}</span>
                    </div>
                  ))}
                </div>
                <p className="mt-2 border-l-2 border-blue-400/50 pl-2 text-[11.5px] leading-relaxed text-ink-500">
                  证据：{PERSONA.evidence}
                </p>
              </div>
            </CardFrame>
          </SpotlightCard>
        </motion.div>

        {/* 面板二:可溯源报告 */}
        <motion.div
          initial={{ opacity: 0, y: 26 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, margin: '-60px' }}
          transition={{ duration: 0.65, delay: 0.1 }}
        >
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
                        <motion.div
                          initial={{ width: 0 }}
                          whileInView={{ width: `${d.pct}%` }}
                          viewport={{ once: true }}
                          transition={{ duration: 0.7, delay: 0.15 + i * 0.1, ease: 'easeOut' }}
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
        </motion.div>
      </div>

      {/* 脚注:诚实标注 */}
      <p className="mt-5 text-center text-[12px] text-ink-400">
        以上为演示样例 · 数据与人设均已脱敏 · 真实运行中每条结论可逐句溯源
      </p>
    </section>
  )
}
