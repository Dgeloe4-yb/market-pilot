import assert from 'node:assert/strict'
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { dirname, join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const failures = []
const expectedLastBuildDate = 'Tue, 14 Jul 2026 00:00:00 GMT'
const expectedCoreLastmod = '2026-07-21'
const coreSitemapUrls = new Set([
  'https://marketpilot.worldon.ai/',
  'https://marketpilot.worldon.ai/solutions',
  'https://marketpilot.worldon.ai/tech',
  'https://marketpilot.worldon.ai/blog',
  'https://marketpilot.worldon.ai/faq',
])
const weekdays = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

function read(relativePath) {
  return readFileSync(join(root, relativePath), 'utf8')
}

function check(condition, message) {
  if (!condition) failures.push(message)
}

function collectHtmlFiles(dir, files = []) {
  if (!existsSync(dir)) return files

  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry)
    if (statSync(full).isDirectory()) collectHtmlFiles(full, files)
    else if (entry.endsWith('.html')) files.push(full)
  }

  return files
}

function visitJson(value, visitor) {
  if (Array.isArray(value)) {
    for (const item of value) visitJson(item, visitor)
    return
  }

  if (!value || typeof value !== 'object') return

  visitor(value)
  for (const item of Object.values(value)) visitJson(item, visitor)
}

function getTagContent(xml, tagName, context) {
  const match = xml.match(new RegExp(`<${tagName}>([\\s\\S]*?)<\\/${tagName}>`, 'i'))
  check(Boolean(match), `${context}: missing <${tagName}>`)
  return match?.[1].trim() || ''
}

function decodeXmlText(value) {
  return value
    .replaceAll('&amp;', '&')
    .replaceAll('&lt;', '<')
    .replaceAll('&gt;', '>')
    .replaceAll('&quot;', '"')
    .replaceAll('&apos;', "'")
}

function assertNoUnimplementedSearchAction(relativePath) {
  const html = read(relativePath)
  const scripts = [...html.matchAll(/<script\b(?=[^>]*\btype\s*=\s*["']application\/ld\+json["'])[^>]*>([\s\S]*?)<\/script>/gi)]

  for (const script of scripts) {
    try {
      visitJson(JSON.parse(script[1]), node => {
        if (node['@type'] === 'SearchAction') {
          failures.push(`${relativePath}: JSON-LD must not declare SearchAction for unimplemented /?q= search`)
        }
        if (
          node.potentialAction &&
          (node.potentialAction['@type'] === 'SearchAction' ||
            (Array.isArray(node.potentialAction) && node.potentialAction.some(action => action?.['@type'] === 'SearchAction')))
        ) {
          failures.push(`${relativePath}: WebSite schema must not declare SearchAction potentialAction`)
        }
      })
    } catch {
      failures.push(`${relativePath}: invalid JSON-LD`)
    }
  }
}

function collectSchemaTypes(relativePath) {
  const html = read(relativePath)
  const scripts = [...html.matchAll(/<script\b(?=[^>]*\btype\s*=\s*["']application\/ld\+json["'])[^>]*>([\s\S]*?)<\/script>/gi)]
  const types = []

  for (const script of scripts) {
    try {
      visitJson(JSON.parse(script[1]), node => {
        const nodeTypes = Array.isArray(node['@type']) ? node['@type'] : [node['@type']]
        types.push(...nodeTypes.filter(Boolean))
      })
    } catch {
      failures.push(`${relativePath}: invalid JSON-LD`)
    }
  }

  return { scriptCount: scripts.length, types }
}

function assertNoSoftwareApplication(relativePath) {
  const { types } = collectSchemaTypes(relativePath)
  check(
    !types.includes('SoftwareApplication'),
    `${relativePath}: SoftwareApplication must not appear without a qualifying, page-relevant rating or review`,
  )
}

function assertHomeSchemaScope(relativePath) {
  const { types } = collectSchemaTypes(relativePath)

  for (const type of ['Organization', 'WebSite', 'WebPage']) {
    const count = types.filter(candidate => candidate === type).length
    check(count === 1, `${relativePath}: expected one ${type} schema, found ${count}`)
  }
}

function assertNoJsonLd(relativePath) {
  const { scriptCount } = collectSchemaTypes(relativePath)
  check(scriptCount === 0, `${relativePath}: expected no page-irrelevant JSON-LD, found ${scriptCount} script(s)`)
}

function assertValidRssDates(relativePath) {
  if (!existsSync(join(root, relativePath))) return

  const rss = read(relativePath)
  const lastBuildDate = getTagContent(rss, 'lastBuildDate', relativePath)
  check(
    lastBuildDate === expectedLastBuildDate,
    `${relativePath}: expected lastBuildDate ${expectedLastBuildDate}, found ${lastBuildDate}`,
  )

  for (const match of rss.matchAll(/<pubDate>([\s\S]*?)<\/pubDate>/gi)) {
    const pubDate = match[1].trim()
    const dateMatch = pubDate.match(/^([A-Z][a-z]{2}),\s+(.+\sGMT)$/)

    if (!dateMatch) {
      failures.push(`${relativePath}: invalid RFC 822 pubDate format ${pubDate}`)
      continue
    }

    const [, actualWeekday, datePart] = dateMatch
    const parsedDate = new Date(datePart)

    if (Number.isNaN(parsedDate.valueOf())) {
      failures.push(`${relativePath}: unparseable pubDate ${pubDate}`)
      continue
    }

    const expectedWeekday = weekdays[parsedDate.getUTCDay()]
    check(
      actualWeekday === expectedWeekday,
      `${relativePath}: pubDate ${pubDate} has weekday ${actualWeekday}, expected ${expectedWeekday}`,
    )
  }
}

function assertSitemapCoreLastmod(relativePath) {
  if (!existsSync(join(root, relativePath))) return

  const sitemap = read(relativePath)
  const urlBlocks = [...sitemap.matchAll(/<url>([\s\S]*?)<\/url>/gi)]

  for (const block of urlBlocks) {
    const loc = decodeXmlText(getTagContent(block[1], 'loc', relativePath))
    if (!coreSitemapUrls.has(loc)) continue

    const lastmod = getTagContent(block[1], 'lastmod', `${relativePath} ${loc}`)
    check(
      lastmod === expectedCoreLastmod,
      `${relativePath}: expected ${loc} lastmod ${expectedCoreLastmod}, found ${lastmod}`,
    )
  }

  for (const loc of coreSitemapUrls) {
    check(
      urlBlocks.some(block => decodeXmlText(getTagContent(block[1], 'loc', relativePath)) === loc),
      `${relativePath}: missing core URL ${loc}`,
    )
  }
}

function assertQualifiedComplianceStatus(relativePath) {
  const footer = `${read(relativePath)}\n${read('src/i18n/copy.js')}`

  check(
    footer.includes('SOC 2 readiness in progress'),
    `${relativePath}: SOC 2 status must be described as readiness in progress`,
  )
  check(
    !footer.includes('SOC2 · AWS Marketplace'),
    `${relativePath}: unverified SOC 2 and AWS Marketplace endorsement is still present`,
  )
  check(
    !/rounded-full\s+bg-blue-500[^>]*>[\s\S]*?SOC\s*2/i.test(footer),
    `${relativePath}: SOC 2 readiness must not use a certification-style status dot`,
  )
}

assertNoUnimplementedSearchAction('index.html')
check(
  !/<script\b(?=[^>]*\btype\s*=\s*["']application\/ld\+json["'])/i.test(read('index.html')),
  'index.html: static JSON-LD is copied to every SSG route and must be removed',
)
assertNoSoftwareApplication('index.html')

for (const htmlPath of collectHtmlFiles(join(root, 'dist'))) {
  const relativePath = relative(root, htmlPath)
  assertNoUnimplementedSearchAction(relativePath)
  assertNoSoftwareApplication(relativePath)
}

assertHomeSchemaScope('dist/index.html')
assertNoJsonLd('dist/privacy.html')
assertNoJsonLd('dist/terms.html')
assertNoJsonLd('dist/404.html')

assertValidRssDates('public/blog/rss.xml')
assertValidRssDates('dist/blog/rss.xml')

assertSitemapCoreLastmod('public/sitemap.xml')
assertSitemapCoreLastmod('dist/sitemap.xml')

assertQualifiedComplianceStatus('src/components/Footer.jsx')

assert.equal(failures.length, 0, failures.join('\n'))
console.log('SEO metadata assertions passed')
