import { useNavigate } from 'react-router-dom'
import { IconArrowRight, IconArrowUpRight } from '../components/Icons.jsx'
import HeroGallery from '../solutions/HeroGallery.jsx'
import ScenarioCatalog from '../solutions/ScenarioCatalog.jsx'

/* 适用场景页 ·「场景图鉴」—— 介绍/showcase（非交互控制台，刻意区隔 Home）。
   设计文档：docs/superpowers/specs/2026-06-29-solutions-page-design.md
   装配：招牌 3D 画廊 + 行业字幕轨 → 7+ 大场景类 → CTA。 */

export default function Solutions() {
  const navigate = useNavigate()
  return (
    <div className="relative overflow-hidden">
      <HeroGallery />
      <ScenarioCatalog />

      {/* CTA + 回环 —— 把人送去 Home 真用，技术原理一句带过 */}
      <section className="relative mx-auto max-w-3xl px-5 pb-24 pt-6 text-center sm:px-8">
        <h2 className="font-display text-[26px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[32px]">
          看不如试，开始你的第一次调研吧！
        </h2>
        <div className="mt-7 flex flex-wrap items-center justify-center gap-3">
          <button
            onClick={() => navigate('/research')}
            className="inline-flex items-center gap-2 rounded-full bg-blue-500 px-6 py-3 text-[14.5px] font-600 text-white transition-all hover:bg-blue-600 active:scale-[0.98]"
          >
            开始你的研究 <IconArrowRight />
          </button>
          <button
            onClick={() => navigate('/tech')}
            className="inline-flex items-center gap-1.5 rounded-full border border-ink-300 bg-surface px-6 py-3 text-[14.5px] font-600 text-ink-700 transition-colors hover:border-blue-300 hover:text-blue-600"
          >
            怎么做到可信？看技术原理 <IconArrowUpRight />
          </button>
        </div>
      </section>
    </div>
  )
}
