import assert from 'node:assert/strict'
import {
  existsSync,
  readdirSync,
  readFileSync,
  statSync,
} from 'node:fs'
import { dirname, join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const failures = []

function check(condition, message) {
  if (!condition) failures.push(message)
}

function read(relativePath) {
  return readFileSync(join(root, relativePath), 'utf8')
}

function listHtmlFiles(directory) {
  const results = []
  for (const name of readdirSync(directory)) {
    const fullPath = join(directory, name)
    const stats = statSync(fullPath)
    if (stats.isDirectory()) results.push(...listHtmlFiles(fullPath))
    else if (name.endsWith('.html')) results.push(fullPath)
  }
  return results
}

const indexTemplate = read('index.html')
const templateFontPreloads = [...indexTemplate.matchAll(/<link\b[^>]*>/gi)]
  .map(match => match[0])
  .filter(tag => /\brel=["']preload["']/i.test(tag) && /\bas=["']font["']/i.test(tag))

for (const tag of templateFontPreloads) {
  check(!/Noto(?:Sans|Serif)SC/i.test(tag), `index.html: CJK font preload should not be present (${tag})`)
}

const distDir = join(root, 'dist')
if (!existsSync(distDir)) {
  failures.push('dist: build output is missing; run npm run build before SEO checks')
} else {
  for (const htmlPath of listHtmlFiles(distDir)) {
    const html = readFileSync(htmlPath, 'utf8')
    const relativePath = relative(root, htmlPath).replaceAll('\\', '/')
    const fontPreloads = [...html.matchAll(/<link\b[^>]*>/gi)]
      .map(match => match[0])
      .filter(tag => /\brel=["']preload["']/i.test(tag) && /\bas=["']font["']/i.test(tag))

    for (const tag of fontPreloads) {
      check(!/Noto(?:Sans|Serif)SC/i.test(tag), `${relativePath}: CJK font preload should not be present (${tag})`)
    }
  }

  const hiddenRevealPattern = /style=["']opacity:0;transform:translateY\([^"']+\);transition:opacity 0\.6s cubic-bezier\(0\.22,1,0\.36,1\)/g
  for (const relativePath of ['dist/blog.html', 'dist/faq.html']) {
    const html = read(relativePath)
    const matches = html.match(hiddenRevealPattern) || []
    check(matches.length === 0, `${relativePath}: Reveal content is statically hidden ${matches.length} time(s)`)
  }
}

const css = read('src/index.css')
const notoFontFaces = [...css.matchAll(/@font-face\s*\{[\s\S]*?\}/g)]
  .map(match => match[0])
  .filter(block => /Noto(?:Sans|Serif)SC/i.test(block))

check(notoFontFaces.length >= 1, 'src/index.css: no Noto SC font-face declarations found')
for (const block of notoFontFaces) {
  check(/unicode-range\s*:/i.test(block), 'src/index.css: Noto SC font-face is missing unicode-range')
  check(/U\+4E00-9FFF/i.test(block), 'src/index.css: Noto SC unicode-range must include CJK unified ideographs')
}

assert.equal(failures.length, 0, failures.join('\n'))
console.log('Static render SEO assertions passed')
