import { normalizeCounts } from './segmentCounts.js'

function check(name, got, want) {
  const ok = JSON.stringify(got) === JSON.stringify(want)
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}`)
  if (!ok) {
    console.log('      got :', got)
    console.log('      want:', want)
  }
  return ok
}

const sample = [
  { 群体: '已购', n: 52 },
  { 群体: '准买纠结', n: 28 },
  { 群体: '观望', n: 10 },
  { 群体: '种草', n: 9 },
  { 群体: '关注/了解中', n: 1 },
]

const normalized = normalizeCounts(sample, 200)
const counts = normalized.map((g) => g.displayN)
const checks = [
  check('normalizes segment counts to 200', counts.reduce((a, b) => a + b, 0), 200),
  check('keeps proportional split', counts, [104, 56, 20, 18, 2]),
  check('keeps original order and fields', normalized.map((g) => g.群体), sample.map((g) => g.群体)),
]

process.exit(all(checks) ? 0 : 1)

function all(values) {
  return values.every(Boolean)
}
