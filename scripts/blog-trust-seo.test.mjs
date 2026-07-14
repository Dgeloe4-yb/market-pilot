import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const siteUrl = 'https://marketpilot.worldon.ai'
const slugs = [
  'ai-market-research-guide',
  'ai-research-tools-compared',
  'synthetic-personas-guide',
  'social-listening-guide',
  'ai-hallucination-research',
]
const failures = []
const imageHashes = new Map()

function check(condition, message) {
  if (!condition) failures.push(message)
}

function read(relativePath, encoding = 'utf8') {
  return readFileSync(join(root, relativePath), encoding)
}

function getMetaContent(html, attribute, value) {
  const pattern = new RegExp(
    `<meta\\b(?=[^>]*\\b${attribute}\\s*=\\s*["']${value}["'])(?=[^>]*\\bcontent\\s*=\\s*["']([^"']*)["'])[^>]*>`,
    'i',
  )
  return html.match(pattern)?.[1] || ''
}

function collectJsonLd(html, relativePath) {
  const records = []
  for (const match of html.matchAll(/<script\b(?=[^>]*\btype\s*=\s*["']application\/ld\+json["'])[^>]*>([\s\S]*?)<\/script>/gi)) {
    try {
      records.push(JSON.parse(match[1]))
    } catch {
      failures.push(`${relativePath}: invalid JSON-LD`)
    }
  }
  return records
}

function visitJson(value, visitor) {
  if (Array.isArray(value)) {
    value.forEach(item => visitJson(item, visitor))
    return
  }
  if (!value || typeof value !== 'object') return
  visitor(value)
  Object.values(value).forEach(item => visitJson(item, visitor))
}

function findBlogPostingSchema(records) {
  let article = null
  records.forEach(record => visitJson(record, node => {
    if (!article && node['@type'] === 'BlogPosting') article = node
  }))
  return article
}

function sitemapLastmodByUrl() {
  const sitemap = read('dist/sitemap.xml')
  const values = new Map()
  for (const match of sitemap.matchAll(/<url>([\s\S]*?)<\/url>/gi)) {
    const loc = match[1].match(/<loc>([\s\S]*?)<\/loc>/i)?.[1].trim()
    const lastmod = match[1].match(/<lastmod>([\s\S]*?)<\/lastmod>/i)?.[1].trim()
    if (loc) values.set(loc, lastmod)
  }
  return values
}

check(existsSync(join(root, 'dist', 'sitemap.xml')), 'dist/sitemap.xml: missing fresh build output')
const sitemap = existsSync(join(root, 'dist', 'sitemap.xml')) ? sitemapLastmodByUrl() : new Map()

for (const slug of slugs) {
  const relativePath = `dist/blog/${slug}.html`
  const pageUrl = `${siteUrl}/blog/${slug}`
  check(existsSync(join(root, relativePath)), `${relativePath}: missing generated page`)
  if (!existsSync(join(root, relativePath))) continue

  const html = read(relativePath)
  const visibleText = html
    .replace(/<script\b[\s\S]*?<\/script>/gi, ' ')
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/<[^>]+>/g, ' ')
    .replace(/\s+/g, ' ')
  const title = html.match(/<title[^>]*>([\s\S]*?)<\/title>/i)?.[1].trim() || ''
  const description = getMetaContent(html, 'name', 'description')
  const canonical = html.match(/<link\b(?=[^>]*\brel\s*=\s*["']canonical["'])(?=[^>]*\bhref\s*=\s*["']([^"']+)["'])[^>]*>/i)?.[1] || ''
  const ogImage = getMetaContent(html, 'property', 'og:image')

  check(title.length >= 30 && title.length <= 60, `${relativePath}: title length ${title.length} is outside 30–60`)
  check(description.length >= 90 && description.length <= 160, `${relativePath}: description length ${description.length} is outside 90–160`)
  check(canonical === pageUrl, `${relativePath}: canonical mismatch (${canonical})`)
  check(/By\s+Market Pilot Editorial Team/i.test(visibleText), `${relativePath}: visible editorial byline is missing`)

  const schemas = collectJsonLd(html, relativePath)
  const article = findBlogPostingSchema(schemas)
  check(Boolean(article), `${relativePath}: BlogPosting JSON-LD is missing`)
  if (!article) continue

  check(/^\d{4}-\d{2}-\d{2}$/.test(article.datePublished || ''), `${relativePath}: invalid datePublished`)
  check(/^\d{4}-\d{2}-\d{2}$/.test(article.dateModified || ''), `${relativePath}: invalid dateModified`)
  check(
    !article.datePublished || !article.dateModified || article.dateModified >= article.datePublished,
    `${relativePath}: dateModified precedes datePublished`,
  )
  check(article.author?.name === 'Market Pilot Editorial Team', `${relativePath}: BlogPosting author name mismatch`)
  check(article.author?.url === `${siteUrl}/`, `${relativePath}: BlogPosting author URL mismatch`)
  check(article.publisher?.url === `${siteUrl}/`, `${relativePath}: BlogPosting publisher URL mismatch`)
  check(article.mainEntityOfPage === pageUrl, `${relativePath}: mainEntityOfPage mismatch`)
  check(article.image === ogImage, `${relativePath}: BlogPosting image and og:image differ`)

  const escapedDate = String(article.datePublished || '').replaceAll('-', '\\-')
  check(
    new RegExp(`<time\\b[^>]*\\bdatetime=["']${escapedDate}["']`, 'i').test(html),
    `${relativePath}: semantic publication time is missing`,
  )

  check(/<h2\b[^>]*id=["']article-sources["'][^>]*>\s*Sources\s*<\/h2>/i.test(html), `${relativePath}: visible Sources heading is missing`)
  const sourceLinks = [...html.matchAll(/<a\b(?=[^>]*\bdata-article-source=["']true["'])(?=[^>]*\bhref=["'](https:\/\/[^"']+)["'])[^>]*>/gi)]
  check(sourceLinks.length >= 2, `${relativePath}: expected at least 2 external source links, found ${sourceLinks.length}`)

  check(sitemap.get(pageUrl) === article.dateModified, `${relativePath}: sitemap lastmod does not match dateModified`)

  const imagePath = ogImage.startsWith(siteUrl) ? ogImage.slice(siteUrl.length) : ''
  const localImage = imagePath ? join(root, 'public', imagePath.replace(/^\//, '')) : ''
  check(Boolean(localImage) && existsSync(localImage), `${relativePath}: local OG image is missing (${ogImage})`)
  if (!localImage || !existsSync(localImage)) continue

  const bytes = readFileSync(localImage)
  check(bytes.subarray(1, 4).toString('ascii') === 'PNG', `${relativePath}: OG image is not PNG`)
  check(bytes.readUInt32BE(16) === 1200 && bytes.readUInt32BE(20) === 630, `${relativePath}: OG image must be 1200×630`)
  imageHashes.set(slug, createHash('sha256').update(bytes).digest('hex'))
}

check(new Set(imageHashes.values()).size === slugs.length, 'Blog OG images must be unique across all five posts')

if (existsSync(join(root, 'dist', 'blog.html'))) {
  const blogIndex = read('dist/blog.html')
  const semanticDates = [...blogIndex.matchAll(/<time\b[^>]*\bdatetime=["']\d{4}-\d{2}-\d{2}["'][^>]*>/gi)]
  check(semanticDates.length === slugs.length, `dist/blog.html: expected ${slugs.length} semantic dates, found ${semanticDates.length}`)
}

assert.equal(failures.length, 0, failures.join('\n'))
console.log('Blog trust SEO assertions passed')
