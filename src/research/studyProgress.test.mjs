import assert from 'node:assert/strict'
import {
  canCancel,
  canCancelProgress,
  canPause,
  canResumeProgress,
  createSingleFlight,
  initialStudyRunId,
  PROCESS_STEP_IDS,
  restoreStudyRunId,
  resumePresentation,
  shouldAutoOpenStep,
  shouldCreateStudy,
  shouldPollStudy,
  stepTone,
  studyUrl,
  visibleStages,
} from './studyProgress.js'

assert.deepEqual(PROCESS_STEP_IDS, [
  'understand_query',
  'plan_research',
  'discover_content',
  'organize_evidence',
  'verify_respondents',
  'build_panel',
  'collect_viewpoints',
  'generate_report',
])
assert.equal(stepTone('limited'), 'warning')
assert.equal(stepTone('completed'), 'complete')
assert.equal(stepTone('waiting'), 'muted')
assert.equal(canCancelProgress({ operational_state: 'retry_wait' }), true)
assert.equal(canCancelProgress({ operational_state: 'action_required' }), true)
assert.equal(canResumeProgress({ operational_state: 'action_required' }), true)
assert.equal(canResumeProgress({ operational_state: 'retry_wait' }), false)
assert.deepEqual(
  resumePresentation({
    operational_state: 'action_required',
    action_required_code: 'provider_payment_required',
  }),
  {
    messageKey: 'process.reasons.provider_payment_required',
    canResume: true,
  },
)
assert.deepEqual(
  resumePresentation({
    operational_state: 'retry_wait',
    next_retry_at: '2026-07-27T03:01:00+00:00',
  }),
  {
    messageKey: 'process.retryWait',
    canResume: false,
  },
)
assert.equal(
  shouldAutoOpenStep('discover_content', 'organize_evidence', new Set()),
  'organize_evidence',
)
assert.equal(
  shouldAutoOpenStep('discover_content', 'organize_evidence', new Set(['organize_evidence'])),
  null,
)

assert.deepEqual(visibleStages({ status: 'collecting' }), ['collecting'])
assert.deepEqual(visibleStages({ status: 'report_ready' }), ['report_ready'])
assert.equal(canCancel({ status: 'answering' }), true)
assert.equal(canCancel({ status: 'cancel_requested' }), false)
assert.equal(canCancel({ status: 'report_ready' }), false)
assert.equal(canPause({ status: 'collecting' }), false)
assert.equal(shouldPollStudy({ status: 'queued' }), true)
assert.equal(shouldPollStudy({ status: 'failed' }), false)

assert.equal(restoreStudyRunId('?run=run_url', 'run_session'), 'run_url')
assert.equal(restoreStudyRunId('', 'run_session'), 'run_session')
assert.equal(restoreStudyRunId('?run=', 'run_session'), 'run_session')
assert.equal(restoreStudyRunId('?run=run%20one', null), 'run one')
assert.equal(initialStudyRunId({ search: '', sessionRunId: 'old-run', prompt: 'New study' }), null)
assert.equal(initialStudyRunId({ search: '?run=url-run', sessionRunId: 'old-run', prompt: 'New study' }), null)
assert.equal(initialStudyRunId({ search: '', sessionRunId: 'old-run', prompt: '', replay: null }), 'old-run')
assert.equal(initialStudyRunId({ search: '?run=url-run', sessionRunId: null, prompt: '', replay: null }), 'url-run')
assert.equal(initialStudyRunId({ search: '', sessionRunId: 'old-run', prompt: '', replay: {} }), null)
assert.equal(studyUrl('run / one'), '/research?run=run%20%2F%20one')

assert.equal(shouldCreateStudy({ prompt: 'A study', runId: null, replay: null }), true)
assert.equal(shouldCreateStudy({ prompt: 'A study', runId: 'run_1', replay: null }), false)
assert.equal(shouldCreateStudy({ prompt: 'A study', runId: null, replay: {} }), false)

let factoryCalls = 0
const singleFlight = createSingleFlight()
const firstFlight = singleFlight.run(async () => { factoryCalls += 1; return 'draft_1' })
const secondFlight = singleFlight.run(async () => { factoryCalls += 1; return 'draft_2' })
assert.equal(firstFlight, secondFlight)
assert.equal(await secondFlight, 'draft_1')
assert.equal(factoryCalls, 1)

console.log('studyProgress tests passed')
