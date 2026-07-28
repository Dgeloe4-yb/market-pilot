export const PROGRESS_STEP_IDS = Object.freeze([
  'understand_query',
  'plan_research',
  'discover_content',
  'organize_evidence',
  'verify_respondents',
  'build_panel',
  'collect_viewpoints',
  'generate_report',
])

const STEP_STATUSES = new Set([
  'waiting',
  'running',
  'completed',
  'limited',
  'failed',
  'cancelled',
])
const REQUIRED_METRICS = Object.freeze([
  'content_count',
  'comment_page_count',
  'provisional_persona_count',
  'panel_actual',
])
const PUBLIC_METRICS = new Set(REQUIRED_METRICS)
const PROGRESS_KEYS = new Set([
  'study_run_id',
  'revision',
  'mode',
  'current_step_id',
  'updated_at',
  'operational_state',
  'next_retry_at',
  'action_required_code',
  'steps',
  'tabs',
  'sample',
  'metrics',
  'coverage',
  'collection_stop_reason',
  'recent_items',
])

function object(value, label) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    throw new TypeError(`${label} must be an object`)
  }
  return value
}

function nonNegativeInteger(value, label) {
  if (!Number.isInteger(value) || value < 0) {
    throw new TypeError(`${label} must be a non-negative integer`)
  }
  return value
}

function metrics(value, label) {
  object(value, label)
  for (const [key, metric] of Object.entries(value)) {
    if (!PUBLIC_METRICS.has(key) || !Number.isInteger(metric) || metric < 0) {
      throw new TypeError(`${label} metric is invalid`)
    }
  }
}

export function normalizeProgress(value) {
  const progress = object(value, 'progress')
  if (
    Object.keys(progress).length !== PROGRESS_KEYS.size
    || Object.keys(progress).some((key) => !PROGRESS_KEYS.has(key))
  ) {
    throw new TypeError('progress contains unknown fields')
  }
  if (typeof progress.study_run_id !== 'string' || !progress.study_run_id) {
    throw new TypeError('study_run_id must be a non-empty string')
  }
  nonNegativeInteger(progress.revision, 'revision')
  if (progress.mode !== 'live' && progress.mode !== 'history') {
    throw new TypeError('mode must be live or history')
  }
  if (
    progress.current_step_id !== null
    && !PROGRESS_STEP_IDS.includes(progress.current_step_id)
  ) {
    throw new TypeError('current step is invalid')
  }
  if (typeof progress.updated_at !== 'string' || !progress.updated_at) {
    throw new TypeError('updated_at must be a non-empty string')
  }
  if (![
    'running',
    'retry_wait',
    'action_required',
    'complete',
    'cancelled',
    'failed',
  ].includes(progress.operational_state)) {
    throw new TypeError('operational state is invalid')
  }
  if (progress.next_retry_at !== null && typeof progress.next_retry_at !== 'string') {
    throw new TypeError('next retry must be a string or null')
  }
  if (![
    null,
    'provider_authorization_required',
    'provider_payment_required',
    'hard_budget_required',
  ].includes(progress.action_required_code)) {
    throw new TypeError('action required code is invalid')
  }
  if (
    progress.operational_state === 'retry_wait'
    && (progress.next_retry_at === null || progress.action_required_code !== null)
  ) {
    throw new TypeError('retry wait fields are inconsistent')
  }
  if (
    progress.operational_state === 'action_required'
    && (progress.action_required_code === null || progress.next_retry_at !== null)
  ) {
    throw new TypeError('action required fields are inconsistent')
  }
  if (
    !['retry_wait', 'action_required'].includes(progress.operational_state)
    && (progress.next_retry_at !== null || progress.action_required_code !== null)
  ) {
    throw new TypeError('operational pause fields are inconsistent')
  }

  if (!Array.isArray(progress.steps) || progress.steps.length !== PROGRESS_STEP_IDS.length) {
    throw new TypeError('steps must contain all eight stages')
  }
  const ids = progress.steps.map((step) => object(step, 'step').id)
  if (
    ids.some((id, index) => id !== PROGRESS_STEP_IDS[index])
    || new Set(ids).size !== PROGRESS_STEP_IDS.length
  ) {
    throw new TypeError('steps are missing, duplicated, or unordered')
  }
  for (const step of progress.steps) {
    if (!STEP_STATUSES.has(step.status)) {
      throw new TypeError('step status is invalid')
    }
    if (step.reason_code !== null && typeof step.reason_code !== 'string') {
      throw new TypeError('step reason must be a string or null')
    }
    metrics(step.metrics, `step ${step.id}`)
  }

  metrics(progress.metrics, 'progress')
  for (const key of REQUIRED_METRICS) {
    if (!Object.hasOwn(progress.metrics, key)) {
      throw new TypeError(`progress metric ${key} is required`)
    }
  }
  const coverage = object(progress.coverage, 'coverage')
  if (
    Object.keys(coverage).length !== 3
    || typeof coverage.image_posts_only !== 'boolean'
    || !['like_count', 'unknown'].includes(coverage.comment_sort)
    || typeof coverage.independent_reply_pagination !== 'boolean'
  ) {
    throw new TypeError('coverage is invalid')
  }
  const sample = object(progress.sample, 'sample')
  for (const key of ['product_target', 'run_target', 'actual']) {
    nonNegativeInteger(sample[key], `sample.${key}`)
  }
  if (typeof sample.target_met !== 'boolean') {
    throw new TypeError('sample.target_met must be boolean')
  }

  const tabs = object(progress.tabs, 'tabs')
  for (const key of ['progress', 'panel', 'report']) {
    if (typeof tabs[key] !== 'boolean') {
      throw new TypeError(`tabs.${key} must be boolean`)
    }
  }

  if (!Array.isArray(progress.recent_items) || progress.recent_items.length > 5) {
    throw new TypeError('recent items must contain at most five entries')
  }
  for (const itemValue of progress.recent_items) {
    const item = object(itemValue, 'recent item')
    if (
      typeof item.stable_label !== 'string'
      || !item.stable_label.startsWith('#A')
      || item.source_platform !== 'rednote'
      || !['post', 'comment', 'reply'].includes(item.source_type)
      || typeof item.excerpt !== 'string'
      || !item.excerpt
      || Array.from(item.excerpt).length > 160
      || typeof item.evidence_id !== 'string'
      || !item.evidence_id
      || typeof item.fetched_at !== 'string'
      || !item.fetched_at
    ) {
      throw new TypeError('recent item is invalid')
    }
  }
  if (
    progress.collection_stop_reason !== null
    && typeof progress.collection_stop_reason !== 'string'
  ) {
    throw new TypeError('collection stop reason must be a string or null')
  }

  return JSON.parse(JSON.stringify(progress))
}

export function mergeProgress(previous, nextValue) {
  const next = normalizeProgress(nextValue)
  if (!previous) return next
  if (next.study_run_id !== previous.study_run_id) return next
  if (next.revision <= previous.revision) return previous
  if (previous.mode === 'history' && next.mode !== 'history') return previous
  return next
}

export function metricDelta(previous, next, key) {
  const before = previous?.metrics?.[key]
  const after = next?.metrics?.[key]
  if (!Number.isInteger(before) || !Number.isInteger(after)) return 0
  return after - before
}

export function progressFreshness(updatedAt, now = Date.now(), mode = 'live') {
  if (mode === 'history') return 'current'
  const updated = Date.parse(updatedAt)
  if (!Number.isFinite(updated) || !Number.isFinite(now)) return 'current'
  const age = Math.max(0, now - updated)
  if (age > 90_000) return 'taking_longer'
  if (age > 30_000) return 'still_processing'
  return 'current'
}
