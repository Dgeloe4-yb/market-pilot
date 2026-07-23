import assert from 'node:assert/strict'
import {
  actualSegments,
  confidenceLabel,
  evidenceContentTypeLabel,
  evidenceExcerptLabel,
  evidenceStatusLabel,
  findingAudience,
  personaTypeLabel,
  responsesForFinding,
  simulatedResponseLabel,
} from './reportStats.js'

const rows = actualSegments([
  { name: 'A', count: 7 },
  { name: 'B', count: 3 },
], 10)
assert.deepEqual(rows.map((row) => row.count), [7, 3])
assert.deepEqual(rows.map((row) => row.percentage), [70, 30])
assert.throws(
  () => actualSegments([{ name: 'A', count: 8 }], 10),
  /denominator/,
)
assert.throws(
  () => actualSegments([{ name: 'A', count: 10, percentage: 99 }], 10),
  /percentage/,
)

assert.equal(simulatedResponseLabel('zh-CN'), '代表性人设模拟回答')
assert.equal(simulatedResponseLabel('en'), 'Representative simulated responses')
assert.equal(evidenceExcerptLabel('comment', 'zh-CN'), '来源原文（已脱敏）')
assert.equal(evidenceExcerptLabel('reply', 'en'), 'Source excerpt (masked)')
assert.equal(evidenceExcerptLabel('profile', 'en'), '')
assert.equal(evidenceStatusLabel('supported', 'zh-CN'), '证据充分')
assert.equal(evidenceStatusLabel('contested', 'en'), 'Contested evidence')
assert.equal(evidenceStatusLabel('limited', 'zh-CN'), '证据有限')
assert.equal(confidenceLabel('high', 'zh-CN'), '高')
assert.equal(confidenceLabel('medium', 'en'), 'Medium')
assert.equal(confidenceLabel('unexpected', 'zh-CN'), '未知')
assert.equal(evidenceContentTypeLabel('account_metadata', 'zh-CN'), '账号元数据')
assert.equal(evidenceContentTypeLabel('person_expression', 'en'), 'Personal expression')
assert.equal(personaTypeLabel('real', 'zh-CN'), '真实人设')
assert.equal(personaTypeLabel('custom', 'en'), 'Custom persona')
assert.deepEqual(findingAudience({ real: 0, custom: 3 }), {
  kind: 'custom',
  label: '基于用户设定的人设信号',
})
assert.deepEqual(findingAudience({ real: 2, custom: 1 }, 'en'), {
  kind: 'mixed',
  label: 'Mixed real and user-defined Persona signal',
})

const responses = [
  { panel_member_id: 'real-a', persona_type: 'real', evidence_ids: ['ev-a'], finding_ids: ['finding-a'] },
  { panel_member_id: 'real-b', persona_type: 'real', evidence_ids: ['ev-b'], finding_ids: ['finding-b'] },
  { panel_member_id: 'custom-a', persona_type: 'custom', evidence_ids: [] },
]
assert.deepEqual(
  responsesForFinding(responses, {
    finding_id: 'finding-b',
    persona_type_breakdown: { real: 1, custom: 0 },
    evidence_ids: ['ev-a', 'ev-b'],
  }).map((response) => response.panel_member_id),
  ['real-b'],
)
assert.deepEqual(
  responsesForFinding(responses, {
    persona_type_breakdown: { real: 1, custom: 0 },
    evidence_ids: ['ev-b'],
  }).map((response) => response.panel_member_id),
  ['real-b'],
)
assert.deepEqual(
  responsesForFinding(responses, {
    persona_type_breakdown: { real: 0, custom: 1 },
    evidence_ids: [],
  }).map((response) => response.panel_member_id),
  ['custom-a'],
)

console.log('report stats assertions passed')
