import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('..', import.meta.url))
const slugs = ['ai-market-research-guide', 'ai-research-tools-compared', 'synthetic-personas-guide', 'social-listening-guide', 'ai-hallucination-research']
const publicPaths = ['/', '/solutions', '/tech', '/faq', '/blog', ...slugs.map(slug => `/blog/${slug}`), '/privacy', '/terms', '/404']
const indexedPaths = publicPaths.filter(path => path !== '/404')
const failures = []

function htmlFile(path) {
  if (path === '/') return join(root, 'dist', 'index.html')
  return join(root, 'dist', `${path.slice(1)}.html`)
}

function tags(html, rel, attr = 'href') {
  return [...html.matchAll(new RegExp(`<link\\b(?=[^>]*\\brel=["']${rel}["'])(?=[^>]*\\b${attr}=["']([^"']+)["'])[^>]*>`, 'gi'))].map(match => match[1])
}

for (const englishPath of publicPaths) {
  for (const locale of ['en', 'zh-CN']) {
    const path = locale === 'zh-CN' ? (englishPath === '/' ? '/zh' : `/zh${englishPath}`) : englishPath
    let html
    try { html = readFileSync(htmlFile(path), 'utf8') } catch { failures.push(`${path}: static HTML missing`); continue }
    const expectedCanonical = `https://marketpilot.worldon.ai${path === '/' ? '/' : path}`
    const englishUrl = `https://marketpilot.worldon.ai${englishPath === '/' ? '/' : englishPath}`
    const chineseUrl = `https://marketpilot.worldon.ai${englishPath === '/' ? '/zh' : `/zh${englishPath}`}`
    const lang = html.match(/<html\b[^>]*\blang=["']([^"']+)["']/i)?.[1]
    const canonical = tags(html, 'canonical')
    const alternateTags = [...html.matchAll(/<link\b(?=[^>]*\brel=["']alternate["'])(?=[^>]*\bhreflang=["']([^"']+)["'])(?=[^>]*\bhref=["']([^"']+)["'])[^>]*>/gi)]
    const alternates = Object.fromEntries(alternateTags.map(match => [match[1], match[2]]))
    const title = html.match(/<title[^>]*>([\s\S]*?)<\/title>/i)?.[1] || ''
    const description = html.match(/<meta\b(?=[^>]*\bname=["']description["'])(?=[^>]*\bcontent=["']([^"']*)["'])[^>]*>/i)?.[1] || ''
    if (lang !== locale) failures.push(`${path}: expected lang=${locale}, got ${lang}`)
    if (canonical.length !== 1 || canonical[0] !== expectedCanonical) failures.push(`${path}: wrong canonical ${JSON.stringify(canonical)}`)
    if (alternates.en !== englishUrl || alternates['zh-CN'] !== chineseUrl || alternates['x-default'] !== englishUrl) failures.push(`${path}: incomplete hreflang set ${JSON.stringify(alternates)}`)
    if (locale === 'zh-CN' && !/[\u3400-\u9fff]/u.test(`${title} ${description}`)) failures.push(`${path}: Chinese title/description missing`)
    if (locale === 'en' && /[\u3400-\u9fff]/u.test(`${title} ${description}`)) failures.push(`${path}: English metadata contains Chinese text`)
    const ogLocale = html.match(/<meta\b(?=[^>]*\bproperty=["']og:locale["'])(?=[^>]*\bcontent=["']([^"']+)["'])[^>]*>/i)?.[1]
    if (ogLocale !== (locale === 'zh-CN' ? 'zh_CN' : 'en_US')) failures.push(`${path}: wrong og:locale ${ogLocale}`)
  }
}

assert.equal(failures.length, 0, failures.join('\n'))

const sitemap = readFileSync(join(root, 'public', 'sitemap.xml'), 'utf8')
assert.match(sitemap, /xmlns:xhtml="http:\/\/www\.w3\.org\/1999\/xhtml"/)
for (const englishPath of indexedPaths) {
  const englishUrl = `https://marketpilot.worldon.ai${englishPath}`
  const chineseUrl = `https://marketpilot.worldon.ai${englishPath === '/' ? '/zh' : `/zh${englishPath}`}`
  assert.match(sitemap, new RegExp(`<loc>${englishUrl.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}</loc>`))
  assert.match(sitemap, new RegExp(`<loc>${chineseUrl.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}</loc>`))
  assert.ok(sitemap.includes(`hreflang="en" href="${englishUrl}"`))
  assert.ok(sitemap.includes(`hreflang="zh-CN" href="${chineseUrl}"`))
}

for (const [path, language, prefix] of [['public/blog/rss.xml', 'en', '/blog/'], ['public/zh/blog/rss.xml', 'zh-CN', '/zh/blog/']]) {
  const rss = readFileSync(join(root, ...path.split('/')), 'utf8')
  assert.match(rss, new RegExp(`<language>${language}</language>`))
  assert.equal((rss.match(/<item>/g) || []).length, 5)
  for (const slug of slugs) assert.ok(rss.includes(`https://marketpilot.worldon.ai${prefix}${slug}`))
}

const localizedBodyChecks = [
  ['/zh', ['对话即洞察', '产品内部', '技术原理']],
  ['/zh/solutions', ['先问真实的人', 'Market Pilot 能回答什么', '开始你的研究']],
  ['/zh/tech', ['每位受访者，都从真实声音开始', '证据不足', '证据回溯']],
]
for (const [path, phrases] of localizedBodyChecks) {
  const html = readFileSync(htmlFile(path), 'utf8')
  for (const phrase of phrases) assert.ok(html.includes(phrase), `${path}: missing localized body phrase ${phrase}`)
}
console.log('Bilingual language and SEO assertions passed for 26 static pages')
