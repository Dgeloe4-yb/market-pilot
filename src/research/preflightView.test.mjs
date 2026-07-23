import assert from 'node:assert/strict'
import { publicPlan, resolvePreflightView } from './preflightView.js'

assert.equal(resolvePreflightView({ phase: 'preflight' }), 'loading')
assert.equal(resolvePreflightView({
  phase: 'source_confirmation',
  draft: { status: 'source_confirmation_required', code: 'rednote_preview_confirmation' },
}), 'source_confirmation')
assert.equal(resolvePreflightView({
  phase: 'source_confirmation',
  draft: { status: 'source_confirmation_required', code: 'source_decision_unclear' },
}), 'source_confirmation')
assert.equal(resolvePreflightView({ phase: 'source_declined' }), 'source_declined')
assert.equal(resolvePreflightView({ phase: 'plan_ready' }), 'plan')
assert.equal(resolvePreflightView({ phase: 'error' }), 'error')

const view = publicPlan({
  config_version: 'must-not-reach-browser-view',
  research_question: 'Compare owner concerns',
  requested_sources: ['rednote'],
  output_locale: 'zh-CN',
  source_boundary: { evidence_source: 'rednote', confirmation: 'accepted_rednote' },
  target_boundary: { constraint_policy: 'explicit_query_only' },
  required_persona_ids: ['persona_1'],
  search_directions: ['hidden'],
  threshold: 0.9,
  cost_budget: 99,
})
assert.deepEqual(view, {
  question: 'Compare owner concerns',
  audiencePolicy: 'explicit_query_only',
  source: 'REDnote',
  requiredPersonas: ['persona_1'],
  outputLocale: 'zh-CN',
  sourceAdjusted: true,
})
assert.doesNotMatch(JSON.stringify(view), /config|search|threshold|cost|budget/i)

console.log('preflightView tests passed')
