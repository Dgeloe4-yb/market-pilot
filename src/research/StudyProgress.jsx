import { useEffect, useRef, useState } from 'react'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { studyCopy } from './copy.js'
import AnimatedMetric from './AnimatedMetric.jsx'
import { researchApi } from './api.js'
import {
  canResumeProgress,
  canCancel,
  resumePresentation,
  shouldAutoOpenStep,
  stepTone,
  visibleStages,
} from './studyProgress.js'

const TONE_CLASS = {
  complete: 'border-emerald-500/20 bg-emerald-500/[0.04]',
  active: 'border-blue-500/35 bg-blue-500/[0.07]',
  warning: 'border-amber-500/35 bg-amber-500/[0.07]',
  critical: 'border-red-500/30 bg-red-500/[0.05]',
  muted: 'border-ink-200 bg-ink-50/40',
}

const DOT_CLASS = {
  complete: 'bg-emerald-500',
  active: 'bg-blue-500',
  warning: 'bg-amber-500',
  critical: 'bg-red-500',
  muted: 'bg-ink-300',
}

const METRIC_KEYS = new Set([
  'content_count',
  'comment_page_count',
  'provisional_persona_count',
  'panel_actual',
])

function LegacyProgress({ study, presentation, onCancel, onResearchAgain }) {
  const { locale } = useLocale()
  const [stage] = visibleStages(study)
  if (!stage) return null
  return (
    <section aria-live="polite" className="rounded-2xl border border-ink-200 bg-surface p-5">
      <h2 className="text-[18px] font-700 text-ink-800">
        {studyCopy(locale, presentation?.titleKey || `status.${stage}`)}
      </h2>
      <p className="mt-2 text-[12.5px] leading-6 text-ink-500">
        {studyCopy(locale, presentation?.detailKey || 'progress.persistent')}
      </p>
      {canCancel(study) && (
        <button type="button" onClick={onCancel} className="mt-4 rounded-xl border border-ink-200 px-4 py-2 text-[13px] font-700">
          {studyCopy(locale, 'action.cancel')}
        </button>
      )}
      {stage === 'failed' && onResearchAgain && (
        <button type="button" onClick={onResearchAgain} className="mt-4 rounded-xl bg-blue-500 px-4 py-2 text-[13px] font-700 text-white">
          {studyCopy(locale, 'action.researchAgain')}
        </button>
      )}
    </section>
  )
}

export default function StudyProgress({
  progress,
  connection = 'connected',
  freshness = 'current',
  study,
  presentation,
  onCancel,
  onResearchAgain,
  history = false,
}) {
  const { locale } = useLocale()
  const manuallyOpened = useRef(new Set())
  const resumeFlight = useRef(null)
  const previousStepId = useRef(progress?.current_step_id || null)
  const previousProgress = useRef(null)
  const initialOpen = progress?.current_step_id
    || progress?.steps?.find((step) => step.status === 'limited')?.id
    || null
  const [openStepId, setOpenStepId] = useState(initialOpen)

  useEffect(() => {
    if (!progress) return
    const next = shouldAutoOpenStep(
      previousStepId.current,
      progress.current_step_id,
      manuallyOpened.current,
    )
    if (next) setOpenStepId(next)
    previousStepId.current = progress.current_step_id
  }, [progress])

  useEffect(() => {
    previousProgress.current = progress
  }, [progress])

  if (!progress) {
    return (
      <LegacyProgress
        study={study}
        presentation={presentation}
        onCancel={onCancel}
        onResearchAgain={onResearchAgain}
      />
    )
  }

  const toggleStep = (stepId) => {
    manuallyOpened.current.add(stepId)
    setOpenStepId((current) => current === stepId ? null : stepId)
  }
  const updated = new Date(progress.updated_at)
  const updatedLabel = Number.isNaN(updated.getTime())
    ? ''
    : updated.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' })
  const resume = resumePresentation(progress)
  const handleResume = () => {
    if (!resumeFlight.current) {
      resumeFlight.current = researchApi
        .resume(progress.study_run_id)
        .finally(() => {
          resumeFlight.current = null
        })
    }
    return resumeFlight.current
  }

  return (
    <section aria-live="polite" className="min-h-full bg-surface px-4 py-5 sm:px-6">
      <div className="mb-5 flex items-start justify-between gap-4">
        <div>
          <div className="text-[11px] font-700 uppercase tracking-[0.16em] text-blue-500">
            {studyCopy(locale, 'process.eyebrow')}
          </div>
          <h2 className="mt-1 text-[20px] font-700 text-ink-800">
            {studyCopy(locale, 'process.title')}
          </h2>
          <p className="mt-1 text-[12px] leading-5 text-ink-500">
            {studyCopy(locale, history ? 'process.historyHint' : 'process.liveHint')}
          </p>
        </div>
        <span className={`rounded-full border px-2.5 py-1 text-[10px] font-700 ${
          connection === 'connected'
            ? 'border-emerald-500/20 text-emerald-600'
            : 'border-amber-500/25 text-amber-600'
        }`}>
          {studyCopy(
            locale,
            `process.connection.${
              connection === 'stale' ? freshness : connection
            }`,
          )}
        </span>
      </div>

      {resume && (
        <div className="mb-4 rounded-2xl border border-amber-500/30 bg-amber-500/[0.07] p-4">
          <p className="text-[11.5px] leading-5 text-amber-700">
            {studyCopy(locale, resume.messageKey)}
          </p>
          {resume.canResume && canResumeProgress(progress) && (
            <button
              type="button"
              onClick={() => { void handleResume().catch(() => undefined) }}
              className="mt-3 rounded-xl border border-amber-500/30 px-3 py-2 text-[11px] font-700 text-amber-700"
            >
              {studyCopy(locale, 'action.resume')}
            </button>
          )}
        </div>
      )}

      <div className="space-y-2.5">
        {progress.steps.map((step, index) => {
          const tone = stepTone(step.status)
          const expanded = openStepId === step.id
          const priorStep = previousProgress.current?.steps?.find((item) => item.id === step.id)
          const entries = Object.entries(step.metrics)
            .filter(([key]) => METRIC_KEYS.has(key))
          return (
            <article key={step.id} className={`rounded-2xl border transition-colors ${TONE_CLASS[tone]}`}>
              <button
                type="button"
                aria-expanded={expanded}
                onClick={() => toggleStep(step.id)}
                className="flex w-full items-center gap-3 px-4 py-3.5 text-left"
              >
                <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${DOT_CLASS[tone]}`} />
                <span className="min-w-0 flex-1">
                  <span className="block text-[12px] font-700 text-ink-800">
                    {index + 1}. {studyCopy(locale, `process.steps.${step.id}.title`)}
                  </span>
                  <span className="mt-0.5 block truncate text-[11px] text-ink-500">
                    {studyCopy(locale, `process.steps.${step.id}.summary`)}
                  </span>
                </span>
                <span className="text-[10px] font-700 uppercase tracking-[0.08em] text-ink-500">
                  {studyCopy(locale, `process.status.${step.status}`)}
                </span>
                <span aria-hidden="true" className="text-ink-400">{expanded ? '−' : '+'}</span>
              </button>

              <div className={`grid transition-[grid-template-rows] duration-300 ${expanded ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'}`}>
                <div className="overflow-hidden">
                  <div className="border-t border-ink-200/70 px-4 pb-4 pt-3">
                    {entries.length > 0 && (
                      <div className="grid grid-cols-2 gap-2">
                        {entries.map(([key, value]) => (
                          <div key={key} className="rounded-xl bg-surface/70 px-3 py-2">
                            <div className="text-[10px] text-ink-400">
                              {studyCopy(locale, `process.metrics.${key}`)}
                            </div>
                            <div className="mt-1 text-[17px] font-700 text-ink-800">
                              <AnimatedMetric
                                value={value}
                                previousValue={priorStep?.metrics?.[key]}
                                refinedLabel={studyCopy(locale, 'process.refined')}
                              />
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                    {step.reason_code && (
                      <p className="mt-3 rounded-xl bg-amber-500/[0.08] px-3 py-2 text-[11px] leading-5 text-amber-700">
                        {studyCopy(locale, `process.reasons.${step.reason_code}`)}
                      </p>
                    )}
                    {updatedLabel && (
                      <p className="mt-3 text-[10px] text-ink-400">
                        {studyCopy(locale, 'process.updated', { time: updatedLabel })}
                      </p>
                    )}
                  </div>
                </div>
              </div>
            </article>
          )
        })}
      </div>

      {!history && onCancel && (
        <button type="button" onClick={onCancel} className="mt-5 w-full rounded-xl border border-ink-200 px-4 py-2.5 text-[12px] font-700 text-ink-600 hover:border-ink-300">
          {studyCopy(locale, 'action.cancel')}
        </button>
      )}
    </section>
  )
}
