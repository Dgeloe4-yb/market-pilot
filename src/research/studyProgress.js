const CANCELLABLE = new Set([
  'queued', 'collecting', 'screening', 'building_panel', 'answering', 'synthesizing',
])
const TERMINAL = new Set(['report_ready', 'cancelled', 'failed'])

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
