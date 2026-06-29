import SpotlightCard from '../components/SpotlightCard.jsx'
import Reveal from '../components/Reveal.jsx'
import {
  IconSparkle, IconCoin, IconUsers, IconBolt, IconCompass, IconChart, IconDoc, IconArrowRight,
} from '../components/Icons.jsx'
import { SCENARIO_CATEGORIES } from './data.js'

/* 02 · 7 大场景类全菜单 —— 浏览/扫读为主：每类「研究问题 → 一句话交付物」。
   招牌区给"尝味"，这里给"全菜单"，让访客对号入座。 */

const ICONS = {
  sparkle: IconSparkle, coin: IconCoin, users: IconUsers, bolt: IconBolt,
  compass: IconCompass, chart: IconChart, doc: IconDoc,
}

export default function ScenarioCatalog() {
  return (
    <section id="ch-catalog" className="relative mx-auto max-w-6xl px-5 py-20 sm:px-8">
      <Reveal className="mx-auto max-w-2xl text-center">
        <div className="font-mono text-[12px] font-600 tracking-[0.28em] text-blue-400">7 大场景类</div>
        <h2 className="mt-3 font-display text-[30px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[38px]">
          你能拿它问什么
        </h2>
        <p className="mt-3 text-[14.5px] leading-relaxed text-ink-500">
          按研究目的分成 7 类。每一条都是真实可问的问题，右边是它给你的一句话交付物。
        </p>
      </Reveal>

      <div className="mt-12 grid gap-5 sm:grid-cols-2">
        {SCENARIO_CATEGORIES.map((cat, idx) => {
          const Icon = ICONS[cat.icon]
          return (
            <Reveal key={cat.key} delay={(idx % 2) * 0.06}>
              <SpotlightCard className="h-full rounded-3xl border border-ink-200 bg-surface p-6">
                <div className="flex items-center gap-3">
                  <span className="grid h-11 w-11 place-items-center rounded-2xl bg-blue-50 text-[20px] text-blue-400">
                    <Icon />
                  </span>
                  <div className="text-left">
                    <div className="font-display text-[18px] font-700 text-ink-900">{cat.title}</div>
                    <div className="text-[12px] text-ink-400">{cat.kicker}</div>
                  </div>
                </div>
                <ul className="mt-5 space-y-3">
                  {cat.items.map((it, i) => (
                    <li key={i} className="border-t border-ink-100 pt-3 first:border-t-0 first:pt-0">
                      <div className="text-[13.5px] font-600 leading-snug text-ink-800">{it.q}</div>
                      <div className="mt-1 flex items-start gap-1.5 text-[12.5px] leading-snug text-ink-500">
                        <IconArrowRight className="mt-0.5 shrink-0 text-blue-400" />
                        <span>{it.deliver}</span>
                      </div>
                    </li>
                  ))}
                </ul>
              </SpotlightCard>
            </Reveal>
          )
        })}
      </div>
    </section>
  )
}
