import CountUp from './CountUp.jsx'

const STATS = [
  { end: 200, suffix: '+', label: 'respondents / run', sub: 'Each one grounded in real context' },
  { end: 20, suffix: '+', label: 'source platforms', sub: 'Reddit · TikTok · YouTube · REDnote' },
  { end: 100, suffix: '%', label: 'traceable claims', sub: 'Every insight links back to evidence' },
  { end: 0, suffix: '', label: 'fabrication', sub: 'No signal means NA' },
]

export default function StatContrast() {
  return (
    <section className="relative mx-auto mt-28 max-w-5xl px-5 sm:px-8">
      <div className="text-center">
        <div className="font-mono text-[12px] font-600 uppercase tracking-[0.32em] text-blue-500">
          By the numbers
        </div>
        <h2 className="mx-auto mt-4 max-w-3xl font-display text-[28px] font-800 leading-tight tracking-tight text-ink-900 sm:whitespace-nowrap sm:text-[44px]">
          One voice is an opinion. Two hundred reveal a pattern.
        </h2>
      </div>

      {/* 1 vs 上百 的反差 */}
      <div className="mx-auto mt-12 flex max-w-3xl flex-col items-center gap-4 sm:flex-row sm:justify-center sm:gap-8">
        <div className="rounded-2xl border border-dashed border-ink-300 bg-white/[0.015] px-6 py-5 text-center">
          <div className="font-display text-[40px] font-800 leading-none text-ink-400">1</div>
          <div className="mt-2 text-[12.5px] text-ink-400">One model inventing endless personas</div>
        </div>
        <span className="font-mono text-[13px] text-ink-500">versus</span>
        <div className="rounded-2xl border border-blue-400/30 bg-blue-500/[0.07] px-6 py-5 text-center shadow-[0_0_40px_-12px_rgba(94,106,210,0.6)]">
          <CountUp end={200} suffix="+" className="font-display text-[40px] font-800 leading-none text-blue-300" />
          <div className="mt-2 text-[12.5px] font-600 text-ink-700">Two hundred people-like respondents, each with evidence</div>
        </div>
      </div>

      {/* 四格指标 */}
      <div className="mt-10 grid grid-cols-2 gap-px overflow-hidden rounded-3xl border border-white/10 bg-white/[0.06] sm:grid-cols-4">
        {STATS.map((s) => (
          <div key={s.label} className="bg-canvas/60 px-5 py-7 text-center">
            <CountUp end={s.end} suffix={s.suffix} className="font-display text-[34px] font-800 text-ink-900 sm:text-[40px]" />
            <div className="mt-2 text-[13px] font-700 text-ink-800">{s.label}</div>
            <div className="mt-1 text-[11.5px] leading-snug text-ink-400">{s.sub}</div>
          </div>
        ))}
      </div>
    </section>
  )
}
