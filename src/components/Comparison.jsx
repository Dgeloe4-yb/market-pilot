import SpotlightCard from './SpotlightCard.jsx'
import { IconUsers, IconCheck } from './Icons.jsx'

const FAKE_FLOW = ['one query', 'LLM invents', 'a persona']
const REAL_FLOW = ['query + platform', 'real voices', 'analysis workflow', 'traceable respondents']

function Flow({ steps, tone }) {
  const color = tone === 'real' ? 'text-blue-300' : 'text-ink-400'
  const sep = tone === 'real' ? 'text-blue-400/60' : 'text-ink-300'
  return (
    <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1 font-mono text-[11.5px]">
      {steps.map((s, i) => (
        <span key={s} className="flex items-center gap-1.5">
          <span className={color}>{s}</span>
          {i < steps.length - 1 && <span className={sep}>→</span>}
        </span>
      ))}
    </div>
  )
}

export default function Comparison() {
  return (
    <section className="relative mx-auto mt-28 max-w-5xl px-5 sm:px-8">
      <div className="text-center">
        <div className="font-mono text-[12px] font-600 uppercase tracking-[0.32em] text-blue-500">
          The difference
        </div>
        <h2 className="mx-auto mt-4 max-w-2xl font-display text-[32px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[44px]">
          Others invent personas.<br />We find respondents.
        </h2>
        <p className="mx-auto mt-4 max-w-xl text-[15px] leading-relaxed text-ink-500">
          A respondent should not be a writing style. It should start from someone real.
        </p>
      </div>

      <div className="mt-12 grid items-stretch gap-4 md:grid-cols-[1fr_auto_1fr]">
        <div className="rounded-[24px] border border-dashed border-ink-300 bg-white/[0.015] p-6">
          <div className="font-mono text-[11.5px] font-700 uppercase tracking-[0.18em] text-ink-400">Other tools · invented</div>
          <div className="mt-4"><Flow steps={FAKE_FLOW} tone="fake" /></div>

          <div className="mt-6 rounded-2xl border border-dashed border-ink-300 bg-white/[0.02] p-4 opacity-80">
            <div className="flex items-center gap-2 text-[12.5px]">
              <span className="grid h-7 w-7 place-items-center rounded-lg bg-ink-200 text-ink-400"><IconUsers /></span>
              <span className="font-700 text-ink-500">Persona · imagined</span>
            </div>
            <div className="mt-3 space-y-1.5 text-[12px] text-ink-400">
              <div className="flex justify-between"><span>Preference</span><span className="italic">Sounds plausible</span></div>
              <div className="flex justify-between"><span>Evidence</span><span className="rounded bg-ink-200 px-1.5 text-[10.5px]">none</span></div>
              <div className="flex justify-between"><span>Trace</span><span className="text-ink-400">no source</span></div>
            </div>
          </div>
          <p className="mt-4 text-[12.5px] leading-relaxed text-ink-400">
            Fluent, tidy, and unsupported. Perfect answers are often the least useful ones.
          </p>
        </div>

        <div className="flex items-center justify-center">
          <span className="grid h-11 w-11 place-items-center rounded-full border border-white/10 bg-surface font-display text-[15px] font-800 text-ink-500">VS</span>
        </div>

        <SpotlightCard className="rounded-[24px] border border-blue-400/25 bg-blue-500/[0.05] p-6 backdrop-blur-xl">
          <div className="font-mono text-[11.5px] font-700 uppercase tracking-[0.18em] text-blue-400">Market Pilot · evidence-led</div>
          <div className="mt-4"><Flow steps={REAL_FLOW} tone="real" /></div>

          <div className="mt-6 rounded-2xl border border-blue-400/25 bg-canvas/40 p-4">
            <div className="flex items-center gap-2 text-[12.5px]">
              <span className="grid h-7 w-7 place-items-center rounded-lg bg-blue-500/15 text-blue-300"><IconUsers /></span>
              <span className="font-700 text-ink-800">Real respondent</span>
              <span className="ml-auto rounded-full bg-white/[0.05] px-1.5 py-0.5 font-mono text-[10px] text-ink-400">Reddit</span>
            </div>
            <div className="mt-3 space-y-1.5 text-[12px] text-ink-600">
              <div className="flex justify-between"><span>Preference</span><span className="font-600 text-ink-800">Ingredient transparency</span></div>
              <div className="flex justify-between"><span>Evidence</span><span className="rounded bg-blue-500/15 px-1.5 text-[10.5px] text-blue-300">source quote · 0.92</span></div>
              <div className="flex justify-between"><span>Trace</span><span className="inline-flex items-center gap-1 text-blue-300"><IconCheck className="text-[11px]" />back to source</span></div>
            </div>
          </div>
          <p className="mt-4 text-[12.5px] leading-relaxed text-ink-500">
            Every claim carries a value, confidence, and evidence. If the signal is missing, we say so.
          </p>
        </SpotlightCard>
      </div>
    </section>
  )
}
