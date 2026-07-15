import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const read = relativePath => readFileSync(join(root, relativePath), 'utf8')

const app = read('src/App.jsx')
const gitignore = read('.gitignore')
const nginxPath = join(root, 'deploy', 'nginx-marketpilot.conf')

assert.doesNotMatch(app, /useEffect\(\(\)\s*=>\s*window\.scrollTo\(/)
assert.match(
  app,
  /useEffect\(\(\)\s*=>\s*\{\s*window\.scrollTo\(0,\s*0\)\s*\},\s*\[pathname\]\)/s,
)

for (const protectedPath of [
  'collector/data/',
  '*.db',
  'collector/deepseek_key.txt',
  'collector/resend_key.txt',
  '.env',
  '.env.*',
]) {
  assert.match(gitignore, new RegExp(`^${protectedPath.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}$`, 'm'))
}

if (existsSync(nginxPath)) {
  const nginx = readFileSync(nginxPath, 'utf8').replace(/^# ?/gm, '')
  const count = value => nginx.split(value).length - 1

  assert.equal(count('try_files $uri.html $uri $uri/ =404;'), 2)
  assert.equal(count('location ^~ /api/ {'), 2)
  assert.equal(count('proxy_pass http://127.0.0.1:8001;'), 2)
  assert.equal(count('location ~ ^(?<canonical_path>.+)/$ {'), 2)
  assert.equal(count('return 301 $canonical_path$is_args$args;'), 2)
  assert.equal(count('add_header X-Robots-Tag "noindex, nofollow" always;'), 4)
  assert.equal(count('try_files $uri $uri/ /index.html;'), 0)
}

console.log('Animation restoration boundary assertions passed')
