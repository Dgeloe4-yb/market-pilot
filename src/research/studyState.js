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
  }
}

function draftState(state, draft) {
  const phases = {
    source_confirmation_required: 'source_confirmation',
    plan_ready: 'plan_ready',
    declined: 'source_declined',
  }
  return {
    ...state,
    phase: phases[draft?.status] || 'error',
    draftId: draft?.draft_id || state.draftId,
    draft,
    plan: draft?.plan || null,
    errorCode: phases[draft?.status] ? null : (draft?.code || 'invalid_preflight_state'),
  }
}

function statusState(state, payload) {
  const nextStatus = payload?.status
  if (!PHASE_BY_STATUS[nextStatus]) return state
  const currentStatus = state.study?.status
  if (currentStatus === nextStatus) return state
  if (TERMINAL.has(currentStatus)) return state
  if (currentStatus && STATUS_RANK[nextStatus] < STATUS_RANK[currentStatus]) return state
  return {
    ...state,
    phase: PHASE_BY_STATUS[nextStatus],
    runId: payload.id || state.runId,
    study: { ...state.study, ...payload },
    reportId: payload.report_id || state.reportId,
    errorCode: nextStatus === 'failed' ? (payload.error_code || 'study_failed') : null,
  }
}

export function studyReducer(state, event) {
  switch (event?.type) {
    case 'PREFLIGHT_STARTED':
      return { ...state, phase: 'preflight', errorCode: null }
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
      }
    case 'LOCALE_CHANGED':
      return event.locale === state.locale ? state : { ...state, locale: event.locale }
    case 'ERROR':
      return { ...state, phase: 'error', errorCode: event.code || 'request_failed' }
    default:
      return state
  }
}
