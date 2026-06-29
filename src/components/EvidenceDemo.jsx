import { useState } from 'react'
import { motion } from 'framer-motion'
import SpotlightCard from './SpotlightCard.jsx'
import RotatingText from './RotatingText.jsx'
import { IconCompass, IconArrowRight } from './Icons.jsx'

/* 演示数据 —— 一个「结论 → 真实原话」的可溯源样例(脱敏后)。
   命根子:每条结论都能点回一条真实评论,缺证据标 NA,敏感信息掩码。 */
const TOPICS = ['特斯拉的真实口碑', 'FSD 智驾评价', '频繁降价的态度', '车主最大的槽点']

const CONCLUSION = {
  pre: '在小红书的真实讨论里，',
  claim: '「降价焦虑」是车主负面情绪的最大来源',
  post: '——超过对续航与做工的担忧。',
}

const EVIDENCE = [
  {
    id: '01', platform: '小红书', stance: '降价 · 强负面', confidence: 0.92,
    quote: '提车刚三个月就降了 2 万多，真的破防……早知道再等等。打客服 138****6021 也只说是市场行为。',
  },
  {
    id: '02', platform: '小红书', stance: '降价 · 观望', confidence: 0.88,
    quote: '车是真不错，就是价格跟过山车一样，今天订明天慌。身边好几个朋友都在等下一波。',
  },
  {
    id: '03', platform: '小红书', stance: '保值率 · 中性', confidence: 0.81,
    quote: '续航和做工我都能接受，唯一难受的是保值率，落地就打折。',
  },
]

export default function EvidenceDemo() {
  const [open, setOpen] = useState('01')
  const active = EVIDENCE.find((e) => e.id === open)

  return (
    <section className="relative mx-auto mt-28 max-w-5xl px-5 sm:px-8">
      {/* 标题区 */}
      <motion.div
        initial={{ opacity: 0, y: 18 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true, margin: '-80px' }}
        transition={{ duration: 0.6 }}
        className="text-center"
      >
        <div className="font-mono text-[12px] font-600 uppercase tracking-[0.32em] text-blue-500">
          Evidence · 证据发光
        </div>
        <h2 className="mx-auto mt-4 max-w-2xl font-display text-[32px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[44px]">
          每个结论，<br className="sm:hidden" />都能点回一条真实的声音
        </h2>
        <p className="mx-auto mt-4 max-w-xl text-[15px] leading-relaxed text-ink-500">
          别人的虚拟用户是想象出来的；我们的，是从真实的人身上提炼出来的。
        </p>
      </motion.div>

      {/* 主交互卡 */}
      <motion.div
        initial={{ opacity: 0, y: 26 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true, margin: '-60px' }}
        transition={{ duration: 0.7, delay: 0.08 }}
        className="mt-12"
      >
        <SpotlightCard className="overflow-hidden rounded-[28px] border border-white/10 bg-white/[0.035] p-1.5 backdrop-blur-2xl">
          {/* 卡内顶栏 —— mono 标签 + 演示徽标 */}
          <div className="flex items-center justify-between px-5 pt-4 pb-3">
            <div className="flex items-center gap-2 font-mono text-[12px] text-ink-400">
              <IconCompass className="text-blue-500" />
              market-pilot / report
            </div>
            <span className="rounded-full border border-white/10 bg-white/[0.04] px-2.5 py-1 font-mono text-[10.5px] text-ink-400">
              演示样例 · 已脱敏
            </span>
          </div>

          <div className="grid gap-1.5 p-1.5 lg:grid-cols-[1.05fr_1fr]">
            {/* 左:问题 + 结论 */}
            <div className="rounded-3xl border border-white/[0.06] bg-canvas/40 p-6 sm:p-7">
              <div className="text-[13px] font-600 text-ink-400">研究问题</div>
              <div className="mt-2 flex flex-wrap items-baseline gap-x-1.5 text-[18px] font-700 leading-snug text-ink-800 sm:text-[20px]">
                <span>大家对</span>
                <RotatingText
                  words={TOPICS}
                  className="font-display font-800 text-blue-400"
                />
                <span>的真实态度？</span>
              </div>

              <div className="mt-7 text-[13px] font-600 text-ink-400">聚合结论</div>
              <p className="mt-2 font-display text-[19px] font-700 leading-relaxed text-ink-900 sm:text-[21px]">
                {CONCLUSION.pre}
                <span className="relative whitespace-normal text-blue-400">
                  {CONCLUSION.claim}
                  <span className="absolute -bottom-0.5 left-0 h-px w-full bg-blue-400/40" />
                </span>
                {CONCLUSION.post}
              </p>

              <div className="mt-6 flex items-center gap-2 text-[12.5px] text-ink-400">
                <span className="h-1.5 w-1.5 rounded-full bg-blue-500" />
                点右侧任一引用，看它来自哪条真实评论
              </div>
            </div>

            {/* 右:证据清单 + 收据 */}
            <div className="rounded-3xl border border-white/[0.06] bg-canvas/40 p-4 sm:p-5">
              <div className="px-1 pb-2 font-mono text-[11.5px] uppercase tracking-[0.18em] text-ink-400">
                Evidence · 3 条原话支撑
              </div>

              <div className="space-y-2">
                {EVIDENCE.map((e) => {
                  const isOpen = e.id === open
                  return (
                    <button
                      key={e.id}
                      onClick={() => setOpen(e.id)}
                      className={`flex w-full items-center gap-3 rounded-2xl border px-3.5 py-2.5 text-left transition-all ${
                        isOpen
                          ? 'border-blue-400/40 bg-blue-500/10 shadow-[0_0_28px_-8px_rgba(94,106,210,0.55)]'
                          : 'border-white/[0.07] bg-white/[0.02] hover:border-white/15'
                      }`}
                    >
                      <span className={`font-mono text-[13px] font-700 ${isOpen ? 'text-blue-300' : 'text-ink-400'}`}>
                        {e.id}
                      </span>
                      <span className="flex-1 text-[13px] font-600 text-ink-700">{e.stance}</span>
                      <span className="rounded-full bg-white/[0.05] px-2 py-0.5 font-mono text-[10.5px] text-ink-400">
                        {e.platform}
                      </span>
                    </button>
                  )
                })}
              </div>

              {/* 收据 —— 当前引用的真实原话 + 置信度(单面板,随选中重挂载切换) */}
              <div className="mt-2.5 rounded-2xl border border-white/[0.06] bg-canvas/60 p-4">
                <motion.div
                  key={active.id}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
                >
                  <p className="border-l-2 border-blue-400/50 pl-3 text-[13.5px] leading-relaxed text-ink-700">
                    {active.quote}
                  </p>
                  <div className="mt-3 flex items-center gap-3">
                    <span className="font-mono text-[11px] text-ink-400">置信度</span>
                    <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/[0.06]">
                      <motion.div
                        initial={{ width: 0 }}
                        animate={{ width: `${active.confidence * 100}%` }}
                        transition={{ duration: 0.6, ease: 'easeOut' }}
                        className="h-full rounded-full bg-gradient-to-r from-blue-500 to-blue-400"
                      />
                    </div>
                    <span className="font-mono text-[12px] font-700 text-blue-300">
                      {active.confidence.toFixed(2)}
                    </span>
                  </div>
                </motion.div>
              </div>

              {/* NA 纪律提示 */}
              <div className="mt-3 flex items-center gap-2 rounded-xl border border-dashed border-white/10 px-3 py-2 text-[11.5px] text-ink-400">
                <span className="font-mono font-700 text-ink-500">NA</span>
                没有原话支撑的维度，我们标 NA —— 绝不编造。
              </div>
            </div>
          </div>
        </SpotlightCard>
      </motion.div>
    </section>
  )
}
