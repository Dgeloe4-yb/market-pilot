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
    direction_count: 8,
    probed_direction_count: 5,
    active_direction_index: 5,
    content_count: 32,
    comment_page_count: 21,
    evidence_count: 954,
    candidate_count: 421,
    usable_candidate_count: accepted,
    accepted_count: accepted,
    ambiguous_count: 65,
    rejected_count: 355,
    panel_actual: accepted,
    response_count: accepted,
    response_success_count: accepted,
    response_failure_count: 0,
    finding_count: 2,
    finding_link_count: 4,
    source_call_count: 41,
    model_call_count: 7,
  }
  return {
    study_run_id: 'run-progress',
    revision,
    mode,
    current_step_id: 'verify_respondents',
    updated_at: '2026-07-27T03:00:00+00:00',
    steps: STEP_IDS.map((id) => ({
      id,
      status: id === 'verify_respondents' ? verifyStatus : 'completed',
      metrics: id === 'verify_respondents' ? { accepted_count: accepted } : {},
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
assert.equal(metricDelta(first, next, 'accepted_count'), 1)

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
negative.metrics.candidate_count = -1
assert.throws(() => normalizeProgress(negative), /metric/)

const missingCoverage = progressFixture()
delete missingCoverage.coverage.comment_sort
assert.throws(() => normalizeProgress(missingCoverage), /coverage/)

const missingMetric = progressFixture()
delete missingMetric.metrics.usable_candidate_count
assert.throws(() => normalizeProgress(missingMetric), /metric/)

const privateAudit = progressFixture()
privateAudit.scheduler_audit = { selected_direction: 'secret' }
assert.throws(() => normalizeProgress(privateAudit), /unknown fields/)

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
  progressFreshness('2026-07-27T03:00:00Z', Date.parse('2026-07-28T03:00:00Z'), 'history'),
  'current',
)

console.log('research progress state tests passed')
