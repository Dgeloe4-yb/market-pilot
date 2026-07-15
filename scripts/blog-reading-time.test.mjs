import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const failures = []

const expectedTitles = {
  'ai-market-research-guide': 'How AI Market Research Works in 2026',
  'ai-research-tools-compared': 'How to Choose an AI Market Research Tool in 2026',
  'synthetic-personas-guide': 'Synthetic Personas in Research: Uses, Limits, and Validation',
  'social-listening-guide': 'Social Media Listening for Market Research: Key Uses',
  'ai-hallucination-research': 'AI Hallucination in Research: Why Traceability Matters',
}

const expectedReadTimes = {
  'ai-market-research-guide': '4 min read',
  'ai-research-tools-compared': '2 min read',
  'synthetic-personas-guide': '2 min read',
  'social-listening-guide': '2 min read',
  'ai-hallucination-research': '2 min read',
}

const supersededTitles = [
  'What Is AI Market Research? A Complete Guide for 2026',
  'AI Market Research Tools Compared: 2026 Edition',
  'Social Media Listening: The Ultimate Guide for 2026',
]

function check(condition, message) {
  if (!condition) failures.push(message)
}

function read(relativePath) {
  return readFileSync(join(root, relativePath), 'utf8')
}

const helperPath = join(root, 'scripts', 'blog-reading-time.mjs')
let readingTime
if (existsSync(helperPath)) {
  try {
    readingTime = await import(`${pathToFileURL(helperPath).href}?test=${Date.now()}`)
  } catch (error) {
    failures.push(`reading-time helper could not be imported: ${error.message}`)
  }
} else {
  failures.push('scripts/blog-reading-time.mjs: reading-time helper is missing')
}

if (readingTime) {
  const {
    buildBlogReadingTimes,
    calculateReadingMinutes,
    countWords,
    extractArticleText,
    formatReadingTime,
  } = readingTime

  check(countWords?.("don't re-enter 2026") === 3, 'word counter must support contractions and hyphenated words')
  check(calculateReadingMinutes?.('') === 1, 'empty content must use the one-minute minimum')
  check(calculateReadingMinutes?.(Array(200).fill('word').join(' ')) === 1, '200 words must read as one minute')
  check(calculateReadingMinutes?.(Array(201).fill('word').join(' ')) === 2, '201 words must round up to two minutes')
  check(formatReadingTime?.(2) === '2 min read', 'reading-time label format is incorrect')

  const extracted = extractArticleText?.(`
    const ignored = 'outside article'
    <article><h1>{article.title}</h1><p>Hello <strong>brave</strong> world.</p></article>
    <footer>ignored too</footer>
  `)
  check(extracted === 'Hello brave world.', `article text extraction is incorrect (${extracted})`)

  const actualReadTimes = buildBlogReadingTimes?.(join(root, 'src', 'content', 'blog', 'articles')) || {}
  for (const [slug, expected] of Object.entries(expectedReadTimes)) {
    check(actualReadTimes[slug] === expected, `${slug}: expected ${expected}, found ${actualReadTimes[slug]}`)
  }
}

const indexSource = read('src/content/blog/index.js')
check(/from\s+['"]virtual:blog-reading-times['"]/.test(indexSource), 'blog index must import build-time reading times')
check(!/\breadTime\s*:\s*['"]\d+\s+min\s+read['"]/.test(indexSource), 'blog index still contains hand-written reading times')

const titleSurfaces = [
  indexSource,
  read('public/blog/rss.xml'),
  read('public/sitemap-images.xml'),
  ...Object.keys(expectedTitles).map(slug => read(`src/content/blog/articles/${slug}.jsx`)),
].join('\n')

for (const [slug, title] of Object.entries(expectedTitles)) {
  check(titleSurfaces.includes(title), `${slug}: approved title is missing from public title surfaces`)
}
for (const title of supersededTitles) {
  check(!titleSurfaces.includes(title), `superseded title is still present: ${title}`)
}

for (const slug of Object.keys(expectedTitles)) {
  const articleSource = read(`src/content/blog/articles/${slug}.jsx`)
  check(/<h1\b[^>]*>\s*\{article\.title\}\s*<\/h1>/s.test(articleSource), `${slug}: H1 must use article.title as its single source`)
}

assert.equal(failures.length, 0, failures.join('\n'))
console.log('Blog title and automatic reading-time assertions passed')
