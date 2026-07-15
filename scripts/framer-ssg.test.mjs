import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const failures = []

function check(condition, message) {
  if (!condition) failures.push(message)
}

function read(relativePath) {
  return readFileSync(join(root, relativePath), 'utf8')
}

const publicSsgSources = [
  'src/pages/Home.jsx',
  'src/components/BlurText.jsx',
]

for (const relativePath of publicSsgSources) {
  const source = read(relativePath)
  check(!/from ['"]framer-motion['"]/.test(source), `${relativePath}: public SSG code should not import framer-motion`)
  check(!/<motion\./.test(source), `${relativePath}: public SSG code should not render motion.* components`)
}

const blurText = read('src/components/BlurText.jsx')
check(/aria-label=\{text\}/.test(blurText), 'BlurText: static text should remain accessible')
check(/blur-text-unit/.test(blurText), 'BlurText: CSS animation class is missing')

const css = read('src/index.css')
check(/@keyframes\s+blurTextEnter/.test(css), 'src/index.css: BlurText keyframes are missing')
check(/\.mp-enter\b/.test(css), 'src/index.css: public page CSS enter animation is missing')

const app = read('src/App.jsx')
for (const page of ['Research', 'Account', 'Settings', 'ReportView']) {
  check(!new RegExp(`import\\s+${page}\\s+from\\s+['"]\\.\\/pages\\/${page}\\.jsx['"]`).test(app), `src/App.jsx: ${page} should be lazy-loaded`)
}

for (const relativePath of ['dist/index.html', 'dist/solutions.html', 'dist/blog.html']) {
  if (!existsSync(join(root, relativePath))) continue
  const html = read(relativePath)
  check(!/framer-motion/i.test(html), `${relativePath}: public SSG HTML should not preload framer-motion`)
}

assert.equal(failures.length, 0, failures.join('\n'))
console.log('Framer SSG assertions passed')
