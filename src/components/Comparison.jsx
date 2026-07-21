import SpotlightCard from './SpotlightCard.jsx'
import { IconUsers, IconCheck } from './Icons.jsx'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'

function Flow({ steps, tone }) {
  const color = tone === 'real' ? 'text-blue-300' : 'text-ink-400'
  const sep = tone === 'real' ? 'text-blue-400/60' : 'text-ink-300'
  return <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1 font-mono text-[11.5px]">{steps.map((step, index) => (
    <span key={step} className="flex items-center gap-1.5"><span className={color}>{step}</span>{index < steps.length - 1 && <span className={sep}>→</span>}</span>
  ))}</div>
}

export default function Comparison() {
  const { locale } = useLocale()
  const zh = isZh(locale)
  const fakeFlow = zh ? ['一个问题', 'LLM 编造', '一个 Persona'] : ['one query', 'LLM invents', 'a persona']
  const realFlow = zh ? ['问题 + 平台', '真实声音', '分析流水线', '可追溯受访者'] : ['query + platform', 'real voices', 'analysis workflow', 'traceable respondents']
  return (
    <section className="relative mx-auto mt-28 max-w-5xl px-5 sm:px-8">
      <div className="text-center">
        <div className="font-mono text-[12px] font-600 uppercase tracking-[0.32em] text-blue-500">{zh ? '差异所在' : 'The difference'}</div>
        <h2 className="mx-auto mt-4 max-w-2xl font-display text-[32px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[44px]">{zh ? <>别人编 Persona。<br />我们寻找受访者。</> : <>Others invent personas.<br />We find respondents.</>}</h2>
        <p className="mx-auto mt-4 max-w-xl text-[15px] leading-relaxed text-ink-500">{zh ? '受访者不该只是一种写作风格，而应从一个真实的人开始。' : 'A respondent should not be a writing style. It should start from someone real.'}</p>
      </div>
      <div className="mt-12 grid items-stretch gap-4 md:grid-cols-[1fr_auto_1fr]">
        <div className="rounded-[24px] border border-dashed border-ink-300 bg-white/[0.015] p-6">
          <div className="font-mono text-[11.5px] font-700 uppercase tracking-[0.18em] text-ink-400">{zh ? '其他工具 · 编造' : 'Other tools · invented'}</div>
          <div className="mt-4"><Flow steps={fakeFlow} tone="fake" /></div>
          <div className="mt-6 rounded-2xl border border-dashed border-ink-300 bg-white/[0.02] p-4 opacity-80">
            <div className="flex items-center gap-2 text-[12.5px]"><span className="grid h-7 w-7 place-items-center rounded-lg bg-ink-200 text-ink-400"><IconUsers /></span><span className="font-700 text-ink-500">{zh ? 'Persona · 想象' : 'Persona · imagined'}</span></div>
            <div className="mt-3 space-y-1.5 text-[12px] text-ink-400">
              <div className="flex justify-between"><span>{zh ? '偏好' : 'Preference'}</span><span className="italic">{zh ? '听起来合理' : 'Sounds plausible'}</span></div>
              <div className="flex justify-between"><span>{zh ? '证据' : 'Evidence'}</span><span className="rounded bg-ink-200 px-1.5 text-[10.5px]">{zh ? '无' : 'none'}</span></div>
              <div className="flex justify-between"><span>{zh ? '追溯' : 'Trace'}</span><span className="text-ink-400">{zh ? '没有来源' : 'no source'}</span></div>
            </div>
          </div>
          <p className="mt-4 text-[12.5px] leading-relaxed text-ink-400">{zh ? '流畅、整齐，却没有支撑。完美答案往往最没有用。' : 'Fluent, tidy, and unsupported. Perfect answers are often the least useful ones.'}</p>
        </div>
        <div className="flex items-center justify-center"><span className="grid h-11 w-11 place-items-center rounded-full border border-white/10 bg-surface font-display text-[15px] font-800 text-ink-500">VS</span></div>
        <SpotlightCard className="rounded-[24px] border border-blue-400/25 bg-blue-500/[0.05] p-6 backdrop-blur-xl">
          <div className="font-mono text-[11.5px] font-700 uppercase tracking-[0.18em] text-blue-400">Market Pilot · {zh ? '证据驱动' : 'evidence-led'}</div>
          <div className="mt-4"><Flow steps={realFlow} tone="real" /></div>
          <div className="mt-6 rounded-2xl border border-blue-400/25 bg-canvas/40 p-4">
            <div className="flex items-center gap-2 text-[12.5px]"><span className="grid h-7 w-7 place-items-center rounded-lg bg-blue-500/15 text-blue-300"><IconUsers /></span><span className="font-700 text-ink-800">{zh ? '真实受访者' : 'Real respondent'}</span><span className="ml-auto rounded-full bg-white/[0.05] px-1.5 py-0.5 font-mono text-[10px] text-ink-400">Reddit</span></div>
            <div className="mt-3 space-y-1.5 text-[12px] text-ink-600">
              <div className="flex justify-between"><span>{zh ? '偏好' : 'Preference'}</span><span className="font-600 text-ink-800">{zh ? '成分透明' : 'Ingredient transparency'}</span></div>
              <div className="flex justify-between"><span>{zh ? '证据' : 'Evidence'}</span><span className="rounded bg-blue-500/15 px-1.5 text-[10.5px] text-blue-300">{zh ? '来源原话' : 'source quote'} · 0.92</span></div>
              <div className="flex justify-between"><span>{zh ? '追溯' : 'Trace'}</span><span className="inline-flex items-center gap-1 text-blue-300"><IconCheck className="text-[11px]" />{zh ? '返回来源' : 'back to source'}</span></div>
            </div>
          </div>
          <p className="mt-4 text-[12.5px] leading-relaxed text-ink-500">{zh ? '每项主张都带有值、置信度与证据；信号缺失时，我们会明确说明。' : 'Every claim carries a value, confidence, and evidence. If the signal is missing, we say so.'}</p>
        </SpotlightCard>
      </div>
    </section>
  )
}
