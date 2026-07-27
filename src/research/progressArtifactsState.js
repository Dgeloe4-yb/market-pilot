export const OUTPUT_TABS = Object.freeze(['progress', 'panel', 'report'])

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
