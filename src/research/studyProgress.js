const CANCELLABLE = new Set([
  'queued', 'collecting', 'screening', 'building_panel', 'answering', 'synthesizing',
])
const TERMINAL = new Set(['report_ready', 'cancelled', 'failed'])

export const PROCESS_STEP_IDS = Object.freeze([
  'understand_query',
  'plan_research',
  'discover_content',
  'organize_evidence',
  'verify_respondents',
  'build_panel',
  'collect_viewpoints',
  'generate_report',
])

export const STUDY_SESSION_KEY = 'marketpilot.activeStudyRun'

export function createSingleFlight() {
  let current = null
  return {
    run(factory) {
      if (!current) current = Promise.resolve(factory())
      return current
    },
  }
}

export function visibleStages(study) {
  return study?.status ? [study.status] : []
}

export function canCancel(study) {
  return CANCELLABLE.has(study?.status)
}

export function canPause() {
  return false
}

export function stepTone(status) {
  if (status === 'completed') return 'complete'
  if (status === 'running') return 'active'
  if (status === 'limited') return 'warning'
  if (status === 'failed' || status === 'cancelled') return 'critical'
  return 'muted'
}

export function resumePresentation(progress) {
  if (progress?.operational_state === 'action_required') {
    return {
      messageKey: `process.reasons.${progress.action_required_code}`,
      canResume: true,
    }
  }
  if (progress?.operational_state === 'retry_wait') {
    return {
      messageKey: 'process.retryWait',
      canResume: false,
    }
  }
  return null
}

export function canCancelProgress(progress) {
  return ['running', 'retry_wait', 'action_required'].includes(
    progress?.operational_state,
  )
}

export function canResumeProgress(progress) {
  return progress?.operational_state === 'action_required'
}

export function shouldAutoOpenStep(previousId, nextId, manuallyOpened) {
  if (!nextId || previousId === nextId || manuallyOpened?.has(nextId)) return null
  return nextId
}

export function shouldPollStudy(study) {
  return Boolean(study?.status) && !TERMINAL.has(study.status)
}

export function restoreStudyRunId(search, sessionRunId) {
  const fromUrl = new URLSearchParams(search || '').get('run')?.trim()
  return fromUrl || (typeof sessionRunId === 'string' && sessionRunId.trim() ? sessionRunId.trim() : null)
}

export function initialStudyRunId({ search, sessionRunId, prompt, replay }) {
  if (replay || (typeof prompt === 'string' && prompt.trim())) return null
  return restoreStudyRunId(search, sessionRunId)
}

export function studyUrl(runId) {
  return `/research?run=${encodeURIComponent(runId)}`
}

export function shouldCreateStudy({ prompt, runId, replay }) {
  return Boolean(typeof prompt === 'string' && prompt.trim() && !runId && !replay)
}
