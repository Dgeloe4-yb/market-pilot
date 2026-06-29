import Reveal from '../components/Reveal.jsx'
import { CLOSED_LOOP as L } from './data.js'

/* 04 · 一个完整小闭环 —— 抗老护肤 × 广告钩子（文档 2.0.1 锚点）。
   一张静态"成品预览"，只给看一个场景跑完长什么样；清楚标"演示成品"，不让你操作。 */

const toneText = { pos: 'text-blue-400', neu: 'text-ink-400', neg: 'text-ink-500' }
const toneBar = { pos: 'bg-blue-500', neu: 'bg-ink-400', neg: 'bg-ink-300' }

export default function ClosedLoopDemo() {
  return (
    <section id="ch-loop" className="relative mx-auto max-w-4xl px-5 py-20 sm:px-8">
      <Reveal className="mx-auto max-w-2xl text-center">
        <div className="font-mono text-[12px] font-600 tracking-[0.28em] text-blue-400">一个完整小闭环</div>
        <h2 className="mt-3 font-display text-[30px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[38px]">
          跑完长什么样
        </h2>
      </Reveal>

      <Reveal className="mt-10">
        <div className="overflow-hidden rounded-3xl border border-ink-200 bg-surface">
          {/* header */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-ink-100 px-6 py-4">
            <div className="flex flex-wrap items-center gap-2 text-[12.5px] text-ink-500">
              <span className="rounded-md bg-blue-50 px-2 py-1 font-600 text-blue-400">{L.audience}</span>
              <span className="text-ink-300">×</span>
              <span className="rounded-md bg-ink-100 px-2 py-1 font-600 text-ink-700">{L.scenario}</span>
              <span className="font-mono text-[11px] text-ink-400">{L.platforms}</span>
            </div>
            <span className="rounded-full border border-ink-200 px-2.5 py-1 font-mono text-[10.5px] text-ink-400">演示成品 · 已脱敏</span>
          </div>

          <div className="px-6 py-6">
            <div className="text-[12px] font-600 text-ink-400">研究问题</div>
            <div className="mt-1 text-[17px] font-700 leading-snug text-ink-900">{L.question}</div>
            <div className="mt-1.5 font-mono text-[11.5px] text-ink-400">{L.answeredBy} 个仿真用户已作答 · 胜出：<span className="text-blue-400">{L.winner}</span></div>

            {/* findings */}
            <div className="mt-6 space-y-3">
              {L.findings.map((f, i) => (
                <div key={i} className="flex items-center gap-3">
                  <span className={`w-14 shrink-0 text-[13px] font-700 ${toneText[f.tone]}`}>{f.label}</span>
                  <div className="h-2 flex-1 overflow-hidden rounded-full bg-ink-100">
                    <span className={`block h-full rounded-full ${toneBar[f.tone]}`} style={{ width: `${f.pct}%` }} />
                  </div>
                  <span className="w-44 shrink-0 text-[12px] leading-snug text-ink-500">{f.desc}</span>
                </div>
              ))}
            </div>

            {/* voices */}
            <div className="mt-6 grid gap-2.5 sm:grid-cols-2">
              {L.voices.map((v, i) => (
                <div key={i} className="rounded-2xl border border-ink-100 bg-canvas/40 px-4 py-3">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="font-600 text-ink-600">{v.who}</span>
                    <span className="font-mono text-ink-400">{v.plat}</span>
                  </div>
                  <div className="mt-1 text-[12.5px] italic leading-relaxed text-ink-500">{v.say}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </Reveal>
    </section>
  )
}
