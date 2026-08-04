const PHASE_BY_STATUS = Object.freeze({
  queued: 'queued',
  collecting: 'collecting',
  screening: 'screening',
  building_panel: 'building_panel',
  answering: 'answering',
  synthesizing: 'synthesizing',
  report_ready: 'report_ready',
  cancel_requested: 'cancel_requested',
  cancelled: 'cancelled',
  failed: 'failed',
})

const STATUS_RANK = Object.freeze({
  queued: 0,
  collecting: 1,
  screening: 2,
  building_panel: 3,
  answering: 4,
  synthesizing: 5,
  cancel_requested: 6,
  report_ready: 7,
  cancelled: 7,
  failed: 7,
})

const TERMINAL = new Set(['report_ready', 'cancelled', 'failed'])
const KNOWN_FAILURES = new Set([
  'invalid_response',
  'network_error',
  'no_valid_persona',
  'no_successful_response',
])

function failureDetailKey(errorCode) {
  return `error.${KNOWN_FAILURES.has(errorCode) ? errorCode : 'default'}`
}

function presentationFor(phase, errorCode = null) {
  if (phase === 'plan_ready') {
    return { titleKey: 'preflight.ready', detailKey: 'preflight.readyHint' }
  }
  if (phase === 'source_confirmation') {
    return { titleKey: 'source.waiting', detailKey: 'source.waitingHint' }
  }
  if (phase === 'source_declined') {
    return { titleKey: 'source.declinedStatus', detailKey: 'source.declined' }
  }
  if (phase === 'idle' || phase === 'preflight') {
    return { titleKey: 'preflight.loading', detailKey: 'preflight.loadingHint' }
  }
  if (phase === 'loading_run') {
    return { titleKey: 'status.queued', detailKey: 'progress.persistent' }
  }
  if (phase === 'error') {
    return { titleKey: 'error.title', detailKey: failureDetailKey(errorCode) }
  }
  if (phase === 'failed') {
    return { titleKey: 'status.failed', detailKey: failureDetailKey(errorCode) }
  }
  if (PHASE_BY_STATUS[phase]) {
    return { titleKey: `status.${phase}`, detailKey: 'progress.persistent' }
  }
  return { titleKey: 'error.title', detailKey: 'error.default' }
}

export function initialStudyState(locale = 'en') {
  return {
    locale,
    phase: 'idle',
    draftId: null,
    draft: null,
    plan: null,
    runId: null,
    study: null,
    reportId: null,
    errorCode: null,
    presentation: presentationFor('idle'),
  }
}

export function researchQuestionForStudy(state, prompt = '') {
  return state?.plan?.research_question || state?.study?.research_question || prompt
}

function draftState(state, draft) {
  const phases = {
    source_confirmation_required: 'source_confirmation',
    plan_ready: 'plan_ready',
    declined: 'source_declined',
  }
  const phase = phases[draft?.status] || 'error'
  const errorCode = phases[draft?.status]
    ? null
    : (draft?.code || 'invalid_preflight_state')
  return {
    ...state,
    phase,
    draftId: draft?.draft_id || state.draftId,
    draft,
    plan: draft?.plan || null,
    errorCode,
    presentation: presentationFor(phase, errorCode),
  }
}

function statusState(state, payload) {
  const nextStatus = payload?.status
  if (!PHASE_BY_STATUS[nextStatus]) return state
  const currentStatus = state.study?.status
  if (currentStatus === nextStatus) return state
  if (TERMINAL.has(currentStatus)) return state
  if (currentStatus && STATUS_RANK[nextStatus] < STATUS_RANK[currentStatus]) return state
  const phase = PHASE_BY_STATUS[nextStatus]
  const errorCode = nextStatus === 'failed'
    ? (payload.error_code || 'study_failed')
    : null
  return {
    ...state,
    phase,
    runId: payload.id || state.runId,
    study: { ...state.study, ...payload },
    reportId: payload.report_id || state.reportId,
    errorCode,
    presentation: presentationFor(phase, errorCode),
  }
}

export function studyReducer(state, event) {
  switch (event?.type) {
    case 'PREFLIGHT_STARTED':
      return {
        ...state,
        phase: 'preflight',
        errorCode: null,
        presentation: presentationFor('preflight'),
      }
    case 'PREFLIGHT_READY':
    case 'SOURCE_DECIDED':
      return draftState(state, event.draft)
    case 'RUN_CREATED':
    case 'STATUS':
      return statusState(state, event.run || event.payload)
    case 'RUN_RESTORED':
      return {
        ...state,
        phase: 'loading_run',
        runId: event.runId,
        study: null,
        reportId: null,
        errorCode: null,
        presentation: presentationFor('loading_run'),
      }
    case 'LOCALE_CHANGED':
      return event.locale === state.locale ? state : { ...state, locale: event.locale }
    case 'ERROR':
      return {
        ...state,
        phase: 'error',
        errorCode: event.code || 'request_failed',
        presentation: presentationFor('error', event.code || 'request_failed'),
      }
    default:
      return state
  }
}
