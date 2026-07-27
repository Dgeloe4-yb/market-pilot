import assert from 'node:assert/strict'
import {
  defaultOutputTab,
  nextOutputTab,
  OUTPUT_TABS,
} from './progressArtifactsState.js'

function progressAt(currentStepId, tabs = { progress: true, panel: true, report: true }) {
  return {
    study_run_id: 'run-tabs',
    revision: 4,
    current_step_id: currentStepId,
    mode: 'live',
    tabs,
  }
}

assert.deepEqual(OUTPUT_TABS, ['progress', 'panel', 'report'])
assert.equal(defaultOutputTab(progressAt('verify_respondents'), false), 'progress')
assert.equal(defaultOutputTab(progressAt('collect_viewpoints'), false), 'panel')
assert.equal(defaultOutputTab(progressAt('generate_report'), false), 'report')
assert.equal(defaultOutputTab(progressAt('generate_report'), true), 'report')
assert.equal(
  defaultOutputTab(
    progressAt('generate_report', { progress: true, panel: true, report: false }),
    false,
  ),
  'panel',
)

assert.equal(nextOutputTab({
  requested: 'panel',
  progress: progressAt('generate_report'),
  userNavigated: true,
}), 'panel')
assert.equal(nextOutputTab({
  requested: 'panel',
  progress: progressAt('generate_report'),
  userNavigated: false,
}), 'report')
assert.equal(nextOutputTab({
  requested: 'report',
  progress: progressAt(
    'verify_respondents',
    { progress: true, panel: false, report: false },
  ),
  userNavigated: true,
}), 'progress')

console.log('research progress artifacts state tests passed')
