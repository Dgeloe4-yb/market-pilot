export function resolveRightPaneView({ requestedView, hasReport, hasPersonas }) {
  if (requestedView === 'report' && hasReport) return 'report'
  if (requestedView === 'personas' && hasPersonas) return 'personas'
  if (hasReport) return 'report'
  if (hasPersonas) return 'personas'
  return 'empty'
}
