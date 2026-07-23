import { useLocale } from '../i18n/LocaleContext.jsx'
import { studyCopy } from './copy.js'
import { canCancel, visibleStages } from './studyProgress.js'

export default function StudyProgress({ study, onCancel }) {
  const { locale } = useLocale()
  const [stage] = visibleStages(study)
  if (!stage) return null

  return (
    <section aria-live="polite" className="rounded-2xl border border-ink-200 bg-surface p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="text-[12px] font-700 uppercase tracking-[0.14em] text-blue-500">StudyRun</div>
          <h2 className="mt-1 text-[20px] font-700 text-ink-800">{studyCopy(locale, `status.${stage}`)}</h2>
          <p className="mt-2 text-[12.5px] leading-6 text-ink-500">{studyCopy(locale, 'progress.persistent')}</p>
        </div>
        <span className="rounded-full border border-ink-200 bg-ink-50 px-3 py-1 font-mono text-[11px] text-ink-500">
          {study.id}
        </span>
      </div>
      <div className="mt-5 h-1.5 overflow-hidden rounded-full bg-ink-100">
        <div className={`h-full rounded-full ${stage === 'failed' || stage === 'cancelled' ? 'w-full bg-ink-300' : stage === 'report_ready' ? 'w-full bg-blue-500' : 'w-2/3 bg-blue-400'}`} />
      </div>
      {canCancel(study) && (
        <button
          type="button"
          onClick={onCancel}
          className="mt-5 rounded-xl border border-ink-200 px-4 py-2.5 text-[13px] font-700 text-ink-600 hover:border-ink-300 hover:text-ink-800"
        >
          {studyCopy(locale, 'action.cancel')}
        </button>
      )}
    </section>
  )
}
