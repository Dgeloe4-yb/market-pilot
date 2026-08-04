import assert from 'node:assert/strict'
import {
  researchApi,
  ResearchApiError,
  resolveResearchExecutionMode,
} from './api.js'
import {
  initialStudyState,
  researchQuestionForStudy,
  studyReducer,
} from './studyState.js'

const READY_PLAN = {
  research_question: 'How do REDnote users evaluate an EV?',
  requested_sources: ['rednote'],
  output_locale: 'en',
  source_boundary: { evidence_source: 'rednote', confirmation: 'not_required' },
  target_boundary: { constraint_policy: 'explicit_query_only' },
}

let state = initialStudyState('zh-CN')
assert.equal(state.phase, 'idle')

const restored = studyReducer(state, { type: 'RUN_RESTORED', runId: 'run_existing' })
assert.equal(restored.phase, 'loading_run')
assert.equal(restored.runId, 'run_existing')
const restoredWithQuestion = studyReducer(restored, {
  type: 'STATUS',
  payload: {
    id: 'run_existing',
    status: 'collecting',
    research_question: 'What do people need from sleep treatment?',
  },
})
assert.equal(
  researchQuestionForStudy(restoredWithQuestion, ''),
  'What do people need from sleep treatment?',
)

state = studyReducer(state, {
  type: 'PREFLIGHT_READY',
  draft: { draft_id: 'draft_1', status: 'plan_ready', code: null, plan: READY_PLAN },
})
assert.equal(state.phase, 'plan_ready')
assert.equal(state.draftId, 'draft_1')
assert.deepEqual(state.plan, READY_PLAN)
assert.deepEqual(state.presentation, {
  titleKey: 'preflight.ready',
  detailKey: 'preflight.readyHint',
})

state = studyReducer(state, {
  type: 'RUN_CREATED',
  run: { id: 'run_1', status: 'queued', report_id: null },
})
assert.equal(state.runId, 'run_1')
assert.equal(state.phase, 'queued')

state = studyReducer(state, { type: 'STATUS', payload: { id: 'run_1', status: 'answering' } })
assert.equal(state.phase, 'answering')
const duplicate = studyReducer(state, { type: 'STATUS', payload: { id: 'run_1', status: 'answering' } })
assert.deepEqual(duplicate, state)

const noRegression = studyReducer(state, { type: 'STATUS', payload: { id: 'run_1', status: 'collecting' } })
assert.deepEqual(noRegression, state)

state = studyReducer(state, { type: 'LOCALE_CHANGED', locale: 'en' })
assert.equal(state.locale, 'en')
assert.equal(state.runId, 'run_1')
assert.equal(state.phase, 'answering')

state = studyReducer(state, {
  type: 'STATUS',
  payload: { id: 'run_1', status: 'report_ready', report_id: 'report_1' },
})
assert.equal(state.phase, 'report_ready')
assert.equal(state.reportId, 'report_1')

const terminalNoRegression = studyReducer(state, {
  type: 'STATUS', payload: { id: 'run_1', status: 'synthesizing' },
})
assert.deepEqual(terminalNoRegression, state)

let confirmation = initialStudyState('en')
confirmation = studyReducer(confirmation, {
  type: 'PREFLIGHT_READY',
  draft: {
    draft_id: 'draft_2', status: 'source_confirmation_required',
    code: 'rednote_preview_confirmation', plan: null,
  },
})
assert.equal(confirmation.phase, 'source_confirmation')
confirmation = studyReducer(confirmation, {
  type: 'SOURCE_DECIDED',
  draft: {
    draft_id: 'draft_2', status: 'source_confirmation_required',
    code: 'source_decision_unclear', plan: null,
  },
})
assert.equal(confirmation.phase, 'source_confirmation')
assert.equal(confirmation.draft.code, 'source_decision_unclear')

const declined = studyReducer(confirmation, {
  type: 'SOURCE_DECIDED',
  draft: { draft_id: 'draft_2', status: 'declined', code: 'contact_more_sources', plan: null },
})
assert.equal(declined.phase, 'source_declined')

const cancelled = studyReducer(studyReducer(initialStudyState('en'), {
  type: 'RUN_CREATED', run: { id: 'run_cancel', status: 'queued' },
}), { type: 'STATUS', payload: { id: 'run_cancel', status: 'cancelled' } })
assert.equal(cancelled.phase, 'cancelled')

const failed = studyReducer(studyReducer(initialStudyState('en'), {
  type: 'RUN_CREATED', run: { id: 'run_fail', status: 'queued' },
}), {
  type: 'STATUS',
  payload: { id: 'run_fail', status: 'failed', error_code: 'no_valid_persona' },
})
assert.equal(failed.phase, 'failed')
assert.equal(failed.errorCode, 'no_valid_persona')
assert.deepEqual(failed.presentation, {
  titleKey: 'status.failed',
  detailKey: 'error.no_valid_persona',
})

const invalidResponse = studyReducer(studyReducer(initialStudyState('zh-CN'), {
  type: 'RUN_CREATED', run: { id: 'run_invalid', status: 'queued' },
}), {
  type: 'STATUS',
  payload: { id: 'run_invalid', status: 'failed', error_code: 'invalid_response' },
})
assert.deepEqual(invalidResponse.presentation, {
  titleKey: 'status.failed',
  detailKey: 'error.invalid_response',
})

const requests = []
const originalFetch = globalThis.fetch

assert.equal(resolveResearchExecutionMode(undefined), 'production')
assert.equal(resolveResearchExecutionMode(''), 'production')
assert.equal(resolveResearchExecutionMode('production'), 'production')
assert.equal(resolveResearchExecutionMode('integration'), 'integration')
assert.throws(
  () => resolveResearchExecutionMode('fixture'),
  /execution mode/,
)

globalThis.fetch = async (path, options = {}) => {
  requests.push({ path, options })
  return {
    ok: true,
    status: 200,
    json: async () => ({ ok: true }),
  }
}

await researchApi.preflight('A focused research question', 'zh-CN')
await researchApi.decideSource('draft 1', 'accept_rednote')
await researchApi.confirm('draft 1', 'stable-idempotency-key', ['persona_1', 'persona_2'])
await researchApi.study('run 1')
await researchApi.progress('run 1')
await researchApi.cancel('run 1')
await researchApi.listStudies()
await researchApi.panel('run 1')
await researchApi.favoritePanelMember('run 1', 'P 1')
await researchApi.responses('run 1', 'cursor / 1')
await researchApi.report('run 1', 'zh-CN')
await researchApi.evidence('run 1', 'evidence / 1')
await researchApi.personaLibrary()
await researchApi.draftCustomPersona({
  name: 'Custom', description: 'Defined by the user', provided_facts: ['fact'],
})
await researchApi.confirmCustomPersona('draft / 1')
await researchApi.updateCustomPersona('persona / 1', {
  base_version_id: 'version_12345678', profile: { name: 'Updated' },
})
await researchApi.deleteCustomPersona('persona / 1')
await researchApi.favoritePersona('persona / 2')
await researchApi.unfavoritePersona('persona / 2')
await researchApi.updatePersonaMembership('persona / 2', {
  tags: ['priority'], note: 'Private', group: 'EV',
})

assert.deepEqual(requests.map(({ path }) => path), [
  '/api/studies/preflight',
  '/api/studies/preflight/draft%201/source-decision',
  '/api/studies/draft%201/confirm',
  '/api/studies/run%201',
  '/api/studies/run%201/progress',
  '/api/studies/run%201/cancel',
  '/api/studies',
  '/api/studies/run%201/panel',
  '/api/studies/run%201/panel/P%201/favorite',
  '/api/studies/run%201/responses?cursor=cursor%20%2F%201',
  '/api/studies/run%201/report?locale=zh-CN',
  '/api/studies/run%201/evidence/evidence%20%2F%201',
  '/api/personas/library',
  '/api/personas/custom/draft',
  '/api/personas/custom',
  '/api/personas/custom/persona%20%2F%201',
  '/api/personas/custom/persona%20%2F%201',
  '/api/personas/persona%20%2F%202/favorite',
  '/api/personas/persona%20%2F%202/favorite',
  '/api/personas/persona%20%2F%202/membership',
])
assert.ok(requests.every(({ options }) => options.credentials === 'include'))
assert.deepEqual(JSON.parse(requests[0].options.body), {
  query: 'A focused research question', output_locale: 'zh-CN',
})
assert.deepEqual(JSON.parse(requests[2].options.body), {
  idempotency_key: 'stable-idempotency-key',
  execution_mode: 'production',
  required_persona_ids: ['persona_1', 'persona_2'],
})
assert.deepEqual(JSON.parse(requests[14].options.body), { draft_id: 'draft / 1' })
assert.equal(requests[15].options.method, 'PATCH')
assert.equal(requests[16].options.method, 'DELETE')
assert.equal(requests[18].options.method, 'DELETE')

await researchApi.confirm('draft local', 'local-key', [], 'integration')
assert.equal(requests.at(-1).path, '/api/studies/draft%20local/confirm')
assert.deepEqual(JSON.parse(requests.at(-1).options.body), {
  idempotency_key: 'local-key',
  execution_mode: 'integration',
  required_persona_ids: [],
})

globalThis.fetch = async () => ({
  ok: false,
  status: 409,
  json: async () => ({ detail: 'study_plan_not_ready', internal_summary: 'must stay hidden' }),
})
await assert.rejects(
  researchApi.study('run_1'),
  (error) => error instanceof ResearchApiError
    && error.code === 'study_plan_not_ready'
    && !error.message.includes('internal_summary'),
)
globalThis.fetch = originalFetch

console.log('studyState tests passed')
