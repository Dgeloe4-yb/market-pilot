import Reveal from '../components/Reveal.jsx'
import { INDUSTRIES } from './data.js'

/* 03 · 能仿真谁 —— 14 行业光栅。单色瓦片 hover 点亮配色 + 冒示例人群；
   Tier1（英文 UGC 最肥、买家最清晰）默认高亮，方便访客对号入座。 */

export default function IndustryGrid() {
  return (
    <section id="ch-industries" className="relative mx-auto max-w-6xl px-5 py-20 sm:px-8">
      <Reveal className="mx-auto max-w-2xl text-center">
        <div className="font-mono text-[12px] font-600 tracking-[0.28em] text-blue-400">14 行业</div>
        <h2 className="mt-3 font-display text-[30px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[38px]">
          能仿真谁
        </h2>
        <p className="mt-3 text-[14.5px] leading-relaxed text-ink-500">
          找到你的行业 —— 高亮的是英文 UGC 最肥、买家最清晰的优先品类。悬停看典型人群。
        </p>
      </Reveal>

      <Reveal className="mt-10 grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-7">
        {INDUSTRIES.map((ind) => (
          <div
            key={ind.name}
            className={`group relative overflow-hidden rounded-2xl border p-4 text-left transition-all duration-300 ${
              ind.tier1
                ? 'border-blue-200 bg-blue-50/60 hover:border-blue-300'
                : 'border-ink-200 bg-surface hover:border-blue-200 hover:bg-blue-50/40'
            }`}
          >
            <div className={`text-[13px] font-700 ${ind.tier1 ? 'text-blue-400' : 'text-ink-600 group-hover:text-ink-900'}`}>
              {ind.name}
            </div>
            <div className="mt-1 max-h-0 overflow-hidden text-[11px] leading-snug text-ink-500 opacity-0 transition-all duration-300 group-hover:max-h-12 group-hover:opacity-100">
              {ind.persona}
            </div>
            {ind.tier1 && (
              <span className="absolute right-2.5 top-2.5 h-1.5 w-1.5 rounded-full bg-blue-500" />
            )}
          </div>
        ))}
      </Reveal>
    </section>
  )
}
