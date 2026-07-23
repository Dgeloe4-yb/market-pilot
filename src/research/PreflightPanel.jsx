import { useLocale } from '../i18n/LocaleContext.jsx'
import { studyCopy } from './copy.js'
import { resolvePreflightView } from './preflightView.js'

export default function PreflightPanel({ state, onSourceDecision }) {
  const { locale } = useLocale()
  const view = resolvePreflightView(state)

  if (view === 'loading') {
    return (
      <section aria-live="polite" className="rounded-2xl border border-ink-200 bg-surface p-5">
        <div className="text-[12px] font-700 uppercase tracking-[0.14em] text-ink-400">Preflight</div>
        <p className="mt-2 text-[14px] text-ink-700">{studyCopy(locale, 'preflight.loading')}</p>
      </section>
    )
  }

  if (view === 'source_confirmation') {
    const unclear = state?.draft?.code === 'source_decision_unclear'
    return (
      <section className="rounded-2xl border border-blue-200 bg-blue-50/40 p-5">
        <div className="text-[12px] font-700 uppercase tracking-[0.14em] text-blue-500">
          {studyCopy(locale, 'source.title')}
        </div>
        <p className="mt-3 max-w-2xl text-[15px] leading-7 text-ink-800">
          {studyCopy(locale, unclear ? 'source.unclear' : 'source.confirm')}
        </p>
        <div className="mt-5 flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => onSourceDecision('accept_rednote')}
            className="rounded-xl bg-blue-500 px-4 py-2.5 text-[13px] font-700 text-white hover:bg-blue-600"
          >
            {studyCopy(locale, 'source.accept')}
          </button>
          <button
            type="button"
            onClick={() => onSourceDecision('decline')}
            className="rounded-xl border border-ink-200 bg-surface px-4 py-2.5 text-[13px] font-700 text-ink-600 hover:border-ink-300"
          >
            {studyCopy(locale, 'source.decline')}
          </button>
        </div>
      </section>
    )
  }

  if (view === 'source_declined') {
    return (
      <section className="rounded-2xl border border-ink-200 bg-surface p-5">
        <p className="text-[15px] leading-7 text-ink-700">{studyCopy(locale, 'source.declined')}</p>
      </section>
    )
  }

  if (view === 'error') {
    return (
      <section role="alert" className="rounded-2xl border border-ink-200 bg-surface p-5">
        <p className="text-[14px] text-ink-700">{studyCopy(locale, 'preflight.error')}</p>
      </section>
    )
  }

  return null
}
