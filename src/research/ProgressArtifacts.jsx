import { useLocale } from '../i18n/LocaleContext.jsx'
import { studyCopy } from './copy.js'

function Stat({ label, value, tone = 'default' }) {
  return (
    <div className={`rounded-2xl border p-4 ${
      tone === 'warning'
        ? 'border-amber-500/25 bg-amber-500/[0.05]'
        : 'border-ink-200 bg-ink-50/40'
    }`}>
      <div className="text-[10px] font-700 uppercase tracking-[0.1em] text-ink-400">{label}</div>
      <div className="mt-2 text-[24px] font-700 tabular-nums text-ink-900">{value}</div>
    </div>
  )
}

export default function ProgressArtifacts({ progress, onOpenEvidence }) {
  const { locale } = useLocale()
  if (!progress) return null
  const { metrics, sample } = progress
  return (
    <div className="space-y-5 p-4 sm:p-6">
      <section>
        <div className="text-[11px] font-700 uppercase tracking-[0.16em] text-blue-500">
          {studyCopy(locale, 'artifacts.overview')}
        </div>
        <h2 className="mt-1 text-[20px] font-700 text-ink-900">
          {studyCopy(locale, 'artifacts.title')}
        </h2>
        <div className="mt-4 grid grid-cols-2 gap-3 xl:grid-cols-4">
          <Stat label={studyCopy(locale, 'process.metrics.content_count')} value={metrics.content_count} />
          <Stat label={studyCopy(locale, 'process.metrics.comment_page_count')} value={metrics.comment_page_count} />
          <Stat label={studyCopy(locale, 'process.metrics.candidate_count')} value={metrics.candidate_count} />
          <Stat
            label={studyCopy(locale, 'process.metrics.usable_candidate_count')}
            value={metrics.usable_candidate_count}
            tone={sample.target_met ? 'default' : 'warning'}
          />
        </div>
        <div className="mt-3 grid grid-cols-2 gap-3 xl:grid-cols-4">
          <Stat label={studyCopy(locale, 'process.metrics.probed_direction_count')} value={metrics.probed_direction_count} />
          <Stat label={studyCopy(locale, 'process.metrics.panel_actual')} value={metrics.panel_actual} />
          <Stat label={studyCopy(locale, 'process.metrics.source_call_count')} value={metrics.source_call_count} />
          <Stat label={studyCopy(locale, 'process.metrics.model_call_count')} value={metrics.model_call_count} />
        </div>
      </section>

      <section className="rounded-2xl border border-ink-200 bg-surface p-4">
        <div className="text-[12px] font-700 text-ink-800">
          {studyCopy(locale, 'artifacts.coverageTitle')}
        </div>
        <div className="mt-3 flex flex-wrap gap-2 text-[11px] text-ink-600">
          <span className="rounded-full border border-ink-200 bg-ink-50 px-2.5 py-1">
            {studyCopy(locale, progress.coverage.image_posts_only ? 'artifacts.imageOnly' : 'artifacts.mediaUnknown')}
          </span>
          <span className="rounded-full border border-ink-200 bg-ink-50 px-2.5 py-1">
            {studyCopy(locale, progress.coverage.comment_sort === 'like_count' ? 'artifacts.commentsByLikes' : 'artifacts.commentSortUnknown')}
          </span>
          <span className="rounded-full border border-ink-200 bg-ink-50 px-2.5 py-1">
            {studyCopy(locale, progress.coverage.independent_reply_pagination ? 'artifacts.replyPaginationUsed' : 'artifacts.replyPaginationNotUsed')}
          </span>
        </div>
      </section>

      <section className="rounded-2xl border border-ink-200 bg-surface p-4">
        <div className="flex items-center justify-between gap-4">
          <div>
            <div className="text-[12px] font-700 text-ink-800">
              {studyCopy(locale, 'artifacts.sampleTitle')}
            </div>
            <p className="mt-1 text-[11px] leading-5 text-ink-500">
              {studyCopy(locale, sample.target_met ? 'artifacts.targetMet' : 'artifacts.targetNotMet')}
            </p>
          </div>
          <span className={`rounded-full px-3 py-1 text-[10px] font-700 ${
            sample.target_met ? 'bg-emerald-500/10 text-emerald-700' : 'bg-amber-500/10 text-amber-700'
          }`}>
            {studyCopy(locale, sample.target_met ? 'artifacts.met' : 'artifacts.notMet')}
          </span>
        </div>
        <div className="mt-4 grid grid-cols-3 divide-x divide-ink-200 rounded-xl bg-ink-50/60 py-3 text-center">
          {[
            ['artifacts.productTarget', sample.product_target],
            ['artifacts.runTarget', sample.run_target],
            ['artifacts.actual', sample.actual],
          ].map(([key, value]) => (
            <div key={key}>
              <div className="text-[10px] text-ink-400">{studyCopy(locale, key)}</div>
              <div className="mt-1 text-[18px] font-700 tabular-nums text-ink-800">{value}</div>
            </div>
          ))}
        </div>
      </section>

      {progress.collection_stop_reason && (
        <section className="rounded-2xl border border-amber-500/25 bg-amber-500/[0.05] p-4">
          <div className="text-[12px] font-700 text-amber-800">
            {studyCopy(locale, 'artifacts.limitTitle')}
          </div>
          <p className="mt-1.5 text-[11.5px] leading-5 text-amber-700">
            {studyCopy(locale, `process.reasons.${progress.collection_stop_reason}`)}
          </p>
        </section>
      )}

      <section>
        <div className="text-[12px] font-700 text-ink-800">
          {studyCopy(locale, 'artifacts.recent')}
        </div>
        <p className="mt-1 text-[11px] text-ink-400">
          {studyCopy(locale, 'artifacts.recentHint')}
        </p>
        <div className="mt-3 space-y-2">
          {progress.recent_items.length === 0 && (
            <div className="rounded-2xl border border-dashed border-ink-200 p-5 text-center text-[11px] text-ink-400">
              {studyCopy(locale, 'artifacts.empty')}
            </div>
          )}
          {progress.recent_items.map((item) => (
            <button
              key={`${item.stable_label}-${item.evidence_id}`}
              type="button"
              onClick={() => onOpenEvidence?.(item.evidence_id)}
              className="w-full rounded-2xl border border-ink-200 bg-ink-50/30 p-3 text-left hover:border-blue-300 hover:bg-blue-50/30"
            >
              <div className="flex items-center justify-between gap-3 text-[10px] text-ink-400">
                <span className="font-700 text-blue-600">{item.stable_label}</span>
                <span>{studyCopy(locale, `artifacts.sourceType.${item.source_type}`)}</span>
              </div>
              <p className="mt-1.5 line-clamp-3 text-[12px] leading-5 text-ink-700">{item.excerpt}</p>
              <span className="mt-2 inline-block text-[10px] font-700 text-blue-600">
                {studyCopy(locale, 'artifacts.viewEvidence')}
              </span>
            </button>
          ))}
        </div>
      </section>
    </div>
  )
}
