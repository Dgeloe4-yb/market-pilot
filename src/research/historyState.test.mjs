import assert from 'node:assert/strict'
import {
  historyEntry,
  mergeHistory,
  progressRunId,
  reportReplay,
} from './historyState.js'

const activeStatuses = [
  'queued', 'collecting', 'screening', 'building_panel',
  'answering', 'synthesizing', 'cancel_requested',
]
for (const status of activeStatuses) {
  const zh = historyEntry({ id: `run-${status}`, status }, 'zh-CN')
  const en = historyEntry({ id: `run-${status}`, status }, 'en')
  assert.ok(zh.statusLabel)
  assert.ok(en.statusLabel)
  assert.equal(zh.href, `/research?run=run-${status}`)
  assert.equal(en.href, `/research?run=run-${status}`)
}

const ready = historyEntry({ id: 'run-ready', report_id: 42, status: 'report_ready' }, 'en')
assert.equal(ready.statusLabel, 'Report ready')
assert.equal(ready.href, '/report/42')

for (const status of ['failed', 'cancelled']) {
  const item = historyEntry({ id: `run-${status}`, report_id: 99, status }, 'en')
  assert.ok(item.statusLabel)
  assert.equal(item.href, null)
}

const merged = mergeHistory(
  [
    { id: 'run-ready', report_id: 42, status: 'report_ready', created_at: '2026-07-24T10:00:00Z' },
    { id: 'run-active', report_id: null, status: 'answering', created_at: '2026-07-24T11:00:00Z' },
  ],
  [
    { id: 42, query: 'versioned', created_at: '2026-07-24T10:00:00Z' },
    { id: 7, query: 'legacy', created_at: '2026-07-20T10:00:00Z' },
  ],
  'zh-CN',
)
assert.deepEqual(merged.map((item) => item.key), ['run:run-active', 'run:run-ready', 'report:7'])
assert.equal(merged[1].query, 'versioned')
assert.equal(merged[2].href, '/report/7')
assert.equal(merged[2].statusLabel, '报告已就绪')

const m3Report = { core_judgment: 'Keep the same conclusion', findings: [], viewpoint_stats: { denominator: 0, groups: [] } }
assert.deepEqual(
  reportReplay(
    { id: 42, query: 'direct versioned', report: m3Report, study_run_id: 'run-direct' },
    [],
  ),
  { query: 'direct versioned', report: m3Report, report_id: 42, study_run_id: 'run-direct' },
)
assert.deepEqual(
  reportReplay(
    { id: 42, query: 'versioned', report: m3Report },
    [{ id: 'run-ready', report_id: 42, status: 'report_ready' }],
  ),
  { query: 'versioned', report: m3Report, report_id: 42, study_run_id: 'run-ready' },
)
assert.equal(
  progressRunId({
    replay: { study_run_id: 'run-direct' },
    liveRunId: 'run-live',
  }),
  'run-direct',
)
assert.equal(progressRunId({ replay: null, liveRunId: 'run-live' }), 'run-live')
const legacy = { query: 'legacy', report: { 执行摘要: 'legacy' } }
assert.equal(reportReplay({ id: 7, report: legacy }, []), legacy)

console.log('history state assertions passed')
