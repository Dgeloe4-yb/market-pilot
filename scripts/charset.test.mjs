import assert from 'node:assert/strict'
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const failures = []

function collectHtmlFiles(dir, files = []) {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry)
    if (statSync(full).isDirectory()) collectHtmlFiles(full, files)
    else if (entry.endsWith('.html')) files.push(full)
  }
  return files
}

const charsetPattern = /<meta\b[^>]*\bcharset\s*=\s*["']?utf-8["']?[^>]*>/gi

for (const file of collectHtmlFiles(join(root, 'dist'))) {
  const html = readFileSync(file, 'utf8')
  const matches = [...html.matchAll(charsetPattern)]

  if (matches.length !== 1) {
    failures.push(`${file}: expected one charset, found ${matches.length}`)
  }

  if (matches.length === 1) {
    const start = Buffer.byteLength(html.slice(0, matches[0].index), 'utf8')
    const end = start + Buffer.byteLength(matches[0][0], 'utf8')
    if (end > 1024) failures.push(`${file}: charset ends at byte ${end}`)
  }

  if (!/<head[^>]*>\s*<meta charset="UTF-8">/i.test(html)) {
    failures.push(`${file}: charset is not the first head element`)
  }
}

const nginxPath = join(root, 'deploy', 'nginx-marketpilot.conf')
if (existsSync(nginxPath)) {
  const nginx = readFileSync(nginxPath, 'utf8').replace(/^# ?/gm, '')
  const directives = nginx.match(/^\s*charset\s+utf-8;\s*$/gim) || []
  if (directives.length !== 2) {
    failures.push(`nginx: expected two charset directives, found ${directives.length}`)
  }
}

assert.deepEqual(failures, [])
console.log('UTF-8 charset assertions passed')
