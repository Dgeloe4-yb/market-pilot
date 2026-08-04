import assert from 'node:assert/strict'
import {
  mergeProgress,
  metricDelta,
  normalizeProgress,
  progressFreshness,
} from './progressState.js'

const STEP_IDS = [
  'understand_query',
  'plan_research',
  'discover_content',
  'organize_evidence',
  'verify_respondents',
  'build_panel',
  'collect_viewpoints',
  'generate_report',
]

function progressFixture({
  revision = 4,
  mode = 'live',
  accepted = 1,
  verifyStatus = 'running',
  recentItems = [],
} = {}) {
  const metrics = {
    content_count: 32,
    comment_page_count: 21,
    provisional_persona_count: 4,
    panel_actual: accepted,
  }
  return {
    study_run_id: 'run-progress',
    revision,
    mode,
    current_step_id: 'verify_respondents',
    updated_at: '2026-07-27T03:00:00+00:00',
    operational_state: 'running',
    next_retry_at: null,
    action_required_code: null,
    steps: STEP_IDS.map((id) => ({
      id,
      status: id === 'verify_respondents' ? verifyStatus : 'completed',
      metrics: id === 'discover_content'
        ? { content_count: 32, comment_page_count: 21 }
        : id === 'build_panel'
          ? { panel_actual: accepted }
          : {},
      reason_code: id === 'verify_respondents' && verifyStatus === 'limited'
        ? 'collection_limit_reached'
        : null,
    })),
    tabs: { progress: true, panel: accepted > 0, report: mode === 'history' },
    sample: {
      product_target: 200,
      run_target: 10,
      actual: accepted,
      target_met: accepted >= 10,
    },
    metrics,
    coverage: {
      image_posts_only: true,
      comment_sort: 'like_count',
      independent_reply_pagination: false,
    },
    collection_stop_reason: verifyStatus === 'limited'
      ? 'collection_limit_reached'
      : null,
    recent_items: recentItems,
  }
}

const first = normalizeProgress(progressFixture({ revision: 4, accepted: 1 }))
const stale = mergeProgress(first, progressFixture({ revision: 3, accepted: 0 }))
assert.deepEqual(stale, first)

const next = mergeProgress(first, progressFixture({ revision: 5, accepted: 2 }))
assert.equal(next.revision, 5)
assert.equal(metricDelta(first, next, 'panel_actual'), 1)

const history = normalizeProgress(progressFixture({
  revision: 6,
  mode: 'history',
  accepted: 1,
  verifyStatus: 'limited',
}))
assert.equal(history.steps[4].status, 'limited')
assert.equal(history.collection_stop_reason, 'collection_limit_reached')
assert.deepEqual(
  mergeProgress(history, progressFixture({ revision: 7, mode: 'live', accepted: 2 })),
  history,
)

const duplicate = progressFixture()
duplicate.steps[7].id = 'understand_query'
assert.throws(() => normalizeProgress(duplicate), /steps/)

const unknown = progressFixture()
unknown.steps[3].status = 'secret_internal_status'
assert.throws(() => normalizeProgress(unknown), /status/)

const negative = progressFixture()
negative.metrics.content_count = -1
assert.throws(() => normalizeProgress(negative), /metric/)

const missingCoverage = progressFixture()
delete missingCoverage.coverage.comment_sort
assert.throws(() => normalizeProgress(missingCoverage), /coverage/)

const missingMetric = progressFixture()
delete missingMetric.metrics.panel_actual
assert.throws(() => normalizeProgress(missingMetric), /metric/)

const privateMetric = progressFixture()
privateMetric.metrics.candidate_count = 421
assert.throws(() => normalizeProgress(privateMetric), /metric/)

const privateAudit = progressFixture()
privateAudit.scheduler_audit = { selected_direction: 'secret' }
assert.throws(() => normalizeProgress(privateAudit), /unknown fields/)

const retryWait = progressFixture()
retryWait.operational_state = 'retry_wait'
retryWait.next_retry_at = '2026-07-27T03:01:00+00:00'
assert.doesNotThrow(() => normalizeProgress(retryWait))

const actionRequired = progressFixture()
actionRequired.operational_state = 'action_required'
actionRequired.action_required_code = 'service_recovery_required'
assert.doesNotThrow(() => normalizeProgress(actionRequired))

const inconsistentAction = progressFixture()
inconsistentAction.operational_state = 'action_required'
assert.throws(() => normalizeProgress(inconsistentAction), /action required/)

assert.throws(
  () => normalizeProgress(progressFixture({ revision: 1.5 })),
  /revision/,
)
assert.throws(
  () => normalizeProgress(progressFixture({
    recentItems: Array.from({ length: 6 }, (_, index) => ({
      stable_label: `#A0${index}`,
      source_platform: 'rednote',
      source_type: 'post',
      excerpt: '匿名内容',
      evidence_id: `evidence-${index}`,
      fetched_at: '2026-07-27T03:00:00+00:00',
    })),
  })),
  /recent/,
)
const unicodeExcerpt = `${'🙂'.repeat(4)}${'a'.repeat(156)}`
assert.equal(Array.from(unicodeExcerpt).length, 160)
assert.doesNotThrow(
  () => normalizeProgress(progressFixture({
    recentItems: [{
      stable_label: '#A01',
      source_platform: 'rednote',
      source_type: 'post',
      excerpt: unicodeExcerpt,
      evidence_id: 'evidence-unicode-boundary',
      fetched_at: '2026-07-28T07:48:58+00:00',
    }],
  })),
)
assert.equal(
  progressFreshness('2026-07-27T03:00:00Z', Date.parse('2026-07-27T03:00:29Z'), 'live'),
  'current',
)
assert.equal(
  progressFreshness('2026-07-27T03:00:00Z', Date.parse('2026-07-27T03:00:31Z'), 'live'),
  'still_processing',
)
assert.equal(
  progressFreshness('2026-07-27T03:00:00Z', Date.parse('2026-07-27T03:01:31Z'), 'live'),
  'taking_longer',
)
assert.equal(
  progressFreshness('2026-07-27T03:00:00Z', Date.parse('2026-07-27T05:00:01Z'), 'live'),
  'taking_longer',
)
assert.equal(
  progressFreshness('2026-07-27T03:00:00Z', Date.parse('2026-07-28T03:00:00Z'), 'history'),
  'current',
)

console.log('research progress state tests passed')
