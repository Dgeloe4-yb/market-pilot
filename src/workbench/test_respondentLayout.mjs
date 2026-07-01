import { chunkRows } from './respondentLayout.js'

function check(name, got, want) {
  const ok = JSON.stringify(got) === JSON.stringify(want)
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}`)
  if (!ok) {
    console.log('      got :', got)
    console.log('      want:', want)
  }
  return ok
}

const items = ['P001', 'P002', 'P003', 'P004', 'P005', 'P006', 'P007']
const checks = [
  check('chunks rows by three columns', chunkRows(items, 3), [['P001', 'P002', 'P003'], ['P004', 'P005', 'P006'], ['P007']]),
  check('chunks rows by two columns', chunkRows(items, 2), [['P001', 'P002'], ['P003', 'P004'], ['P005', 'P006'], ['P007']]),
  check('invalid columns falls back to one', chunkRows(items.slice(0, 2), 0), [['P001'], ['P002']]),
]

process.exit(checks.every(Boolean) ? 0 : 1)
