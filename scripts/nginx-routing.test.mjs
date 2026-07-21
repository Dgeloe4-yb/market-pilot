import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const config = readFileSync(join(root, 'deploy', 'nginx-marketpilot.conf'), 'utf8')
const robots = readFileSync(join(root, 'public', 'robots.txt'), 'utf8')
const app = readFileSync(join(root, 'src', 'App.jsx'), 'utf8')
const normalized = config.replace(/^# ?/gm, '')

const count = (text) => normalized.split(text).length - 1
const indexesOf = (text) => {
  const indexes = []
  let cursor = 0

  while ((cursor = normalized.indexOf(text, cursor)) !== -1) {
    indexes.push(cursor)
    cursor += text.length
  }

  return indexes
}

assert.equal(count('try_files $uri.html $uri $uri/ =404;'), 4)
assert.equal(count('location ^~ /api/ {'), 2)
assert.equal(count('location ~ ^(?<canonical_path>.+)/$ {'), 2)
assert.equal(count('return 301 $canonical_path$is_args$args;'), 2)
assert.equal(count('location ~ ^/(account|settings|research|login|register|forgot)/?$ {'), 2)
assert.equal(count('location ^~ /report/ {'), 2)
assert.equal(count('add_header X-Robots-Tag "noindex, nofollow" always;'), 4)
assert.equal(count('location = /404 { return 404; }'), 2)
assert.equal(count('location = /404.html { internal; }'), 2)
assert.equal(count('location = /zh/404 {'), 2)
assert.equal(count('location = /zh/404.html { internal; }'), 2)
assert.equal(count('location ^~ /zh/ {'), 2)
assert.equal(count('error_page 404 /zh/404.html;'), 4)
assert.equal(count('proxy_set_header X-MP-Country     "";'), 2)
assert.equal(count('try_files $uri $uri/ /index.html;'), 0)
assert.equal(count('root /home/intern/marketpilot/web;'), 2)
assert.equal(count('proxy_pass http://127.0.0.1:8001;'), 2)
assert.equal(count('proxy_buffering off;'), 2)

assert.match(robots, /^Disallow:\s*\/api\/$/m)
for (const path of ['/login', '/register', '/forgot', '/research', '/account', '/settings', '/report/']) {
  assert.doesNotMatch(robots, new RegExp(`^Disallow:\\s*${path.replace('/', '\\/')}`, 'm'))
}

for (const path of ['/login', '/register', '/forgot', '/research', '/account', '/settings']) {
  const escapedPath = path.replace('/', '\\/')
  assert.match(app, new RegExp(`['"]${escapedPath}['"]:\\s*\\{[^}]*noindex:\\s*true`))
}
assert.match(app, /pathname\.startsWith\(['"]\/report\/['"]\)[\s\S]*?<Seo[^>]+noindex/)

const canonicalLocations = indexesOf('location ~ ^(?<canonical_path>.+)/$ {')
const spaLocations = indexesOf('location ~ ^/(account|settings|research|login|register|forgot)/?$ {')

for (let index = 0; index < canonicalLocations.length; index += 1) {
  assert.ok(
    canonicalLocations[index] < spaLocations[index],
    'Trailing-slash redirects must be declared before SPA regex locations',
  )
}

for (const page of [
  'index.html',
  'solutions.html',
  'tech.html',
  'faq.html',
  'blog.html',
  join('blog', 'ai-market-research-guide.html'),
  'zh.html',
  join('zh', 'solutions.html'),
  join('zh', 'tech.html'),
  join('zh', 'faq.html'),
  join('zh', 'blog.html'),
  join('zh', 'blog', 'ai-market-research-guide.html'),
  join('zh', 'privacy.html'),
  join('zh', 'terms.html'),
  join('zh', '404.html'),
  'privacy.html',
  'terms.html',
  '404.html',
]) {
  assert.ok(existsSync(join(root, 'dist', page)), `Missing SSG output: ${page}`)
}

console.log('Nginx SSG routing assertions passed')
