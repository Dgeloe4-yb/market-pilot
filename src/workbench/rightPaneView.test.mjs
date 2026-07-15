import { resolveRightPaneView } from './rightPaneView.js'

function check(name, got, want) {
  const ok = got === want
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}`)
  if (!ok) console.log(`      got : ${got}\n      want: ${want}`)
  return ok
}

const checks = [
  check('requested report wins when report exists', resolveRightPaneView({ requestedView: 'report', hasReport: true, hasPersonas: true }), 'report'),
  check('requested personas wins when personas exist', resolveRightPaneView({ requestedView: 'personas', hasReport: true, hasPersonas: true }), 'personas'),
  check('report falls back before personas when request invalid', resolveRightPaneView({ requestedView: 'empty', hasReport: true, hasPersonas: true }), 'report'),
  check('personas before report is ready', resolveRightPaneView({ requestedView: 'report', hasReport: false, hasPersonas: true }), 'personas'),
  check('empty when nothing exists', resolveRightPaneView({ requestedView: 'personas', hasReport: false, hasPersonas: false }), 'empty'),
]

process.exit(checks.every(Boolean) ? 0 : 1)
