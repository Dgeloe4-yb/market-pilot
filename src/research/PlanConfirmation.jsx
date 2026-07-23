import { useLocale } from '../i18n/LocaleContext.jsx'
import { studyCopy } from './copy.js'
import { publicPlan } from './preflightView.js'

function PlanRow({ label, children }) {
  return (
    <div className="grid gap-1 border-t border-ink-100 py-3 first:border-t-0 sm:grid-cols-[190px_1fr] sm:gap-5">
      <dt className="text-[12px] font-700 uppercase tracking-[0.08em] text-ink-400">{label}</dt>
      <dd className="text-[14px] leading-6 text-ink-700">{children}</dd>
    </div>
  )
}

export default function PlanConfirmation({
  plan,
  onConfirm,
  busy = false,
  requiredPersonaIds = null,
}) {
  const { locale } = useLocale()
  const view = publicPlan(plan)
  const selectedPersonaIds = Array.isArray(requiredPersonaIds)
    ? requiredPersonaIds
    : view.requiredPersonas
  const language = view.outputLocale === 'zh-CN' ? '简体中文' : 'English'

  return (
    <section className="rounded-2xl border border-ink-200 bg-surface p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-[12px] font-700 uppercase tracking-[0.14em] text-blue-500">Plan</div>
          <h2 className="mt-1 text-[20px] font-700 text-ink-800">{studyCopy(locale, 'plan.title')}</h2>
        </div>
        {view.sourceAdjusted && (
          <span className="rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-[11px] font-700 text-blue-700">
            {studyCopy(locale, 'source.adjusted')}
          </span>
        )}
      </div>
      <dl className="mt-5">
        <PlanRow label={studyCopy(locale, 'plan.question')}>{view.question}</PlanRow>
        <PlanRow label={studyCopy(locale, 'plan.audience')}>{studyCopy(locale, 'plan.audienceValue')}</PlanRow>
        <PlanRow label={studyCopy(locale, 'plan.source')}>{view.source}</PlanRow>
        <PlanRow label={studyCopy(locale, 'plan.personas')}>
          {selectedPersonaIds.length
            ? studyCopy(locale, 'plan.selectedCount', { count: selectedPersonaIds.length })
            : studyCopy(locale, 'plan.none')}
        </PlanRow>
        <PlanRow label={studyCopy(locale, 'plan.language')}>{language}</PlanRow>
      </dl>
      <button
        type="button"
        disabled={busy}
        onClick={() => onConfirm(selectedPersonaIds)}
        className="mt-5 rounded-xl bg-blue-500 px-5 py-3 text-[13px] font-700 text-white hover:bg-blue-600 disabled:cursor-wait disabled:opacity-60"
      >
        {studyCopy(locale, busy ? 'plan.confirming' : 'plan.confirm')}
      </button>
    </section>
  )
}
