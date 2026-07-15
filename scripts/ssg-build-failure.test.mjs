import assert from 'node:assert/strict'
import { chmodSync, existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { delimiter, dirname, join } from 'node:path'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const fixture = mkdtempSync(join(tmpdir(), 'marketpilot-ssg-build-'))
const fakeBin = join(fixture, 'bin')
const staleIndex = join(fixture, 'dist', 'index.html')

mkdirSync(fakeBin, { recursive: true })
mkdirSync(dirname(staleIndex), { recursive: true })
writeFileSync(staleIndex, '<html><head></head><body>stale</body></html>')

if (process.platform === 'win32') {
  writeFileSync(join(fakeBin, 'npx.cmd'), '@echo off\r\necho forced SSG failure 1>&2\r\nexit /b 23\r\n')
} else {
  const fakeNpx = join(fakeBin, 'npx')
  writeFileSync(fakeNpx, '#!/bin/sh\necho forced SSG failure >&2\nexit 23\n')
  chmodSync(fakeNpx, 0o755)
}

const pathKey = Object.keys(process.env).find(key => key.toLowerCase() === 'path') || 'PATH'
const result = spawnSync(
  process.execPath,
  [join(root, 'scripts', 'ssg-build.mjs')],
  {
    cwd: fixture,
    encoding: 'utf8',
    env: {
      ...process.env,
      [pathKey]: `${fakeBin}${delimiter}${process.env[pathKey] || ''}`,
    },
  },
)

try {
  assert.equal(result.error, undefined, result.error?.message)
  assert.equal(result.status, 23, `expected exit 23, received ${result.status}`)
  assert.equal(existsSync(staleIndex), false, 'stale dist/index.html survived the failed build')
  const output = `${result.stdout || ''}${result.stderr || ''}`
  assert.doesNotMatch(output, /\[build\] SUCCESS/)
  assert.match(output, /\[build\] FAILED: vite-react-ssg build exited with status 23/)
  console.log('SSG build failure assertions passed')
} finally {
  rmSync(fixture, { recursive: true, force: true })
}
