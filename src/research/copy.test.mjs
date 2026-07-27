import assert from 'node:assert/strict'
import { studyCopy } from './copy.js'

assert.equal(
  studyCopy('zh-CN', 'source.confirm'),
  '目前体验版只支持小红书平台，想要试试吗？',
)
assert.equal(
  studyCopy('en', 'source.confirm'),
  'The current preview only supports REDnote. Would you like to try it?',
)
assert.equal(
  studyCopy('zh-CN', 'source.declined'),
  '想要更多，欢迎联系我们 — contact@renlab.ai',
)
assert.equal(
  studyCopy('en', 'source.declined'),
  'Want more? Contact us — contact@renlab.ai',
)

const statuses = [
  'queued', 'collecting', 'screening', 'building_panel', 'answering',
  'synthesizing', 'report_ready', 'cancel_requested', 'cancelled', 'failed',
]
for (const status of statuses) {
  assert.ok(studyCopy('en', `status.${status}`).trim(), `missing English ${status}`)
  assert.ok(studyCopy('zh-CN', `status.${status}`).trim(), `missing Chinese ${status}`)
}

const processSteps = [
  'understand_query',
  'plan_research',
  'discover_content',
  'organize_evidence',
  'verify_respondents',
  'build_panel',
  'collect_viewpoints',
  'generate_report',
]
for (const step of processSteps) {
  assert.ok(studyCopy('en', `process.steps.${step}.title`).trim())
  assert.ok(studyCopy('zh-CN', `process.steps.${step}.title`).trim())
  assert.ok(studyCopy('en', `process.steps.${step}.summary`).trim())
  assert.ok(studyCopy('zh-CN', `process.steps.${step}.summary`).trim())
}
for (const status of ['waiting', 'running', 'completed', 'limited', 'failed', 'cancelled']) {
  assert.ok(studyCopy('en', `process.status.${status}`).trim())
  assert.ok(studyCopy('zh-CN', `process.status.${status}`).trim())
}
assert.equal(
  studyCopy('zh-CN', 'process.reasons.report_ready_sample_below_target'),
  '报告已完成，但有效样本仍低于本次运行目标。',
)
for (const reason of [
  'coverage_limited',
  'evidence_limited',
  'qualified_sample_below_run_target',
  'panel_below_run_target',
  'responses_incomplete',
]) {
  assert.ok(studyCopy('en', `process.reasons.${reason}`).trim(), `missing English ${reason}`)
  assert.ok(studyCopy('zh-CN', `process.reasons.${reason}`).trim(), `missing Chinese ${reason}`)
}

const publicCopy = statuses.flatMap((status) => [
  studyCopy('en', `status.${status}`),
  studyCopy('zh-CN', `status.${status}`),
]).concat(processSteps.flatMap((step) => [
  studyCopy('en', `process.steps.${step}.title`),
  studyCopy('zh-CN', `process.steps.${step}.title`),
  studyCopy('en', `process.steps.${step}.summary`),
  studyCopy('zh-CN', `process.steps.${step}.summary`),
])).join(' ')
assert.doesNotMatch(
  publicCopy,
  /tikhub|deepseek|api|prompt|fetch_account|relevance_filter|供应商|接口|提示词/i,
)

assert.equal(
  studyCopy('en', 'progress.answering', { count: 34 }),
  '34 simulated responses are ready for synthesis.',
)
assert.equal(
  studyCopy('zh-CN', 'progress.answering', { count: 34 }),
  '已有 34 份人设模拟回答进入汇总。',
)
assert.equal(studyCopy('en', 'plan.selectedCount', { count: 2 }), '2 selected')
assert.equal(studyCopy('zh-CN', 'plan.selectedCount', { count: 2 }), '已选择 2 个')
assert.throws(() => studyCopy('en', 'not.a.real.key'), /Missing translation/)

console.log('studyCopy tests passed')
