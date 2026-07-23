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

const publicCopy = statuses.flatMap((status) => [
  studyCopy('en', `status.${status}`),
  studyCopy('zh-CN', `status.${status}`),
]).join(' ')
assert.doesNotMatch(
  publicCopy,
  /provider|search term|candidate|threshold|cost|供应商|搜索词|候选数|阈值|成本/i,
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
