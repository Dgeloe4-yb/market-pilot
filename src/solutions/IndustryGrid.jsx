import Reveal from '../components/Reveal.jsx'
import { getIndustries } from './data.js'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'

export default function IndustryGrid() {
  const { locale } = useLocale()
  const zh = isZh(locale)
  const industries = getIndustries(locale)
  return (
    <section id="ch-industries" className="relative mx-auto max-w-6xl px-5 py-20 sm:px-8">
      <Reveal className="mx-auto max-w-2xl text-center">
        <div className="font-mono text-[12px] font-600 uppercase tracking-[0.28em] text-blue-400">{zh ? '14 个行业' : '14 industries'}</div>
        <h2 className="mt-3 font-display text-[30px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[38px]">
          {zh ? '你可以模拟谁？' : 'Who can you simulate?'}
        </h2>
        <p className="mt-3 text-[14.5px] leading-relaxed text-ink-500">
          {zh ? '找到你的品类。高亮行业拥有更丰富的公开讨论和更清晰的购买信号。' : 'Find your category. Highlighted tiles have especially rich English UGC and clear buyer signals.'}
        </p>
      </Reveal>

      <Reveal className="mt-10 grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-7">
        {industries.map((ind) => (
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
