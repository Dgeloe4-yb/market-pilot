import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const source = readFileSync(join(root, 'src', 'solutions', 'ScenarioCatalog.jsx'), 'utf8')
const failures = []

function check(condition, message) {
  if (!condition) failures.push(message)
}

check(
  /performance\/animationPolicy\.js/.test(source)
    && /readAnimationProfile/.test(source)
    && /canRunAnimation/.test(source),
  'ScenarioCatalog: shared animation policy is not used',
)

check(
  /IntersectionObserver/.test(source)
    && /\.observe\(\s*el\s*\)/.test(source)
    && /\.disconnect\(\)/.test(source),
  'ScenarioCatalog: viewport observer is missing',
)

check(
  /visibilitychange/.test(source)
    && /document\.visibilityState\s*!==\s*['"]hidden['"]/.test(source),
  'ScenarioCatalog: document visibility handling is missing',
)

check(
  !/matchMedia\?\.\(\s*['"]\(min-width:\s*1024px\)['"]\s*\)/.test(source)
    && /classList\.toggle\(\s*['"]is-auto-scrolling['"]/.test(source),
  'ScenarioCatalog: mobile-capable auto-scroll lifecycle is missing',
)

check(
  /function\s+stopAnimation\s*\(\)/.test(source)
    && /cancelAnimationFrame\(\s*frameId\s*\)/.test(source)
    && /frameId\s*=\s*0/.test(source),
  'ScenarioCatalog: RAF stop helper is missing',
)

check(
  /function\s+shouldRun\s*\(\)/.test(source)
    && /canRunAnimation\(\s*profile,\s*\{\s*inViewport,\s*documentVisible\s*\}\s*\)/.test(source),
  'ScenarioCatalog: RAF runtime gate is missing',
)

check(
  /if\s*\(\s*!shouldRun\(\)\s*\)/.test(source),
  'ScenarioCatalog: tick loop does not stop when runtime conditions fail',
)

assert.equal(failures.length, 0, failures.join('\n'))
console.log('ScenarioCatalog animation lifecycle assertions passed')
