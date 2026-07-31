export const OUTPUT_TABS = Object.freeze(['progress', 'panel', 'report'])

export function answeredCountForPanel(panel, report) {
  if (Number.isInteger(panel?.answered_count) && panel.answered_count >= 0) {
    return panel.answered_count
  }
  const reportCount = report?.report?.viewpoint_stats?.denominator
  return Number.isInteger(reportCount) && reportCount >= 0 ? reportCount : 0
}

export function shouldRefreshPanelForPhase(phase) {
  return ['answering', 'synthesizing', 'report_ready', 'failed', 'cancelled'].includes(phase)
}

function enabled(progress, tab) {
  return tab === 'progress' || progress?.tabs?.[tab] === true
}

export function defaultOutputTab(progress, history = false) {
  if (!progress) return 'progress'
  if ((history || progress.current_step_id === 'generate_report') && enabled(progress, 'report')) {
    return 'report'
  }
  if (
    ['collect_viewpoints', 'generate_report'].includes(progress.current_step_id)
    && enabled(progress, 'panel')
  ) {
    return 'panel'
  }
  return 'progress'
}

export function nextOutputTab({ requested, progress, userNavigated, history = false }) {
  if (userNavigated && OUTPUT_TABS.includes(requested) && enabled(progress, requested)) {
    return requested
  }
  return defaultOutputTab(progress, history)
}
