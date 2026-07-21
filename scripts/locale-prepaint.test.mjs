import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const html = readFileSync(join(root, 'index.html'), 'utf8')

assert.match(html, /data-locale-resolving/)
assert.match(html, /fetch\(['"]\/api\/locale\/resolve['"]/)
assert.match(html, /credentials:\s*['"]include['"]/)
assert.match(html, /window\.location\.replace/)
assert.match(html, /setTimeout\([^,]+,\s*700\)/)
assert.match(html, /['"]\/login['"]/)
assert.match(html, /pathname\s*===\s*['"]\/zh['"]/)
assert.match(html, /__MP_RESOLVED_LOCALE__/)
assert.match(html, /document\.documentElement\.lang\s*=\s*resolvedLocale/)
assert.match(html, /if\s*\(isChinese\)\s*\{[\s\S]*document\.documentElement\.lang\s*=\s*['"]zh-CN['"]/)
assert.match(html, /!isPrivate\s*&&\s*resolvedLocale/)
assert.doesNotMatch(html, /document\.cookie\s*=/)

console.log('Pre-paint locale resolver assertions passed')
