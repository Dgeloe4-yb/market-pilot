import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const app = readFileSync(join(root, 'src', 'App.jsx'), 'utf8')

assert.doesNotMatch(
  app,
  /useEffect\(\(\)\s*=>\s*window\.scrollTo\(/,
  'ScrollTop must not implicitly return Chromium scrollTo() cleanup values',
)
assert.match(
  app,
  /useEffect\(\(\)\s*=>\s*\{\s*window\.scrollTo\(0,\s*0\)\s*\},\s*\[pathname\]\)/s,
  'ScrollTop should call scrollTo inside a braced effect body',
)

console.log('Route scroll effect regression assertions passed')
