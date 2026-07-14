import assert from 'node:assert/strict'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { dirname, join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const failures = []
const hanCharacter = /\p{Script=Han}/u
const languageSchemaTypes = new Set(['WebSite', 'WebPage', 'Blog', 'BlogPosting', 'Article'])

function collectHtmlFiles(dir, files = []) {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry)
    if (statSync(full).isDirectory()) collectHtmlFiles(full, files)
    else if (entry.endsWith('.html')) files.push(full)
  }
  return files
}

function visitSchema(value, visitor) {
  if (Array.isArray(value)) {
    value.forEach(item => visitSchema(item, visitor))
    return
  }
  if (!value || typeof value !== 'object') return

  visitor(value)
  Object.values(value).forEach(item => visitSchema(item, visitor))
}

for (const file of collectHtmlFiles(join(root, 'dist'))) {
  const name = relative(root, file)
  const html = readFileSync(file, 'utf8')
  const htmlTag = html.match(/<html\b[^>]*>/i)?.[0] || ''
  const languages = [...htmlTag.matchAll(/\slang\s*=\s*["']([^"']+)["']/gi)].map(match => match[1])
  const locales = [...html.matchAll(/<meta\b(?=[^>]*\bproperty\s*=\s*["']og:locale["'])(?=[^>]*\bcontent\s*=\s*["']([^"']+)["'])[^>]*>/gi)].map(match => match[1])
  const title = html.match(/<title[^>]*>([\s\S]*?)<\/title>/i)?.[1] || ''
  const descriptions = [...html.matchAll(/<meta\b(?=[^>]*\bname\s*=\s*["']description["'])(?=[^>]*\bcontent\s*=\s*["']([^"']*)["'])[^>]*>/gi)].map(match => match[1])
  const schemaLanguages = [...html.matchAll(/["']inLanguage["']\s*:\s*["']([^"']+)["']/gi)].map(match => match[1])
  const jsonLdScripts = [...html.matchAll(/<script\b(?=[^>]*\btype\s*=\s*["']application\/ld\+json["'])[^>]*>([\s\S]*?)<\/script>/gi)]

  if (languages.length !== 1 || languages[0] !== 'en') {
    failures.push(`${name}: expected one lang=en, found ${JSON.stringify(languages)}`)
  }
  if (locales.length !== 1 || locales[0] !== 'en_US') {
    failures.push(`${name}: expected one og:locale=en_US, found ${JSON.stringify(locales)}`)
  }
  if (hanCharacter.test(title)) failures.push(`${name}: title contains Chinese characters`)
  if (descriptions.some(description => hanCharacter.test(description))) {
    failures.push(`${name}: description contains Chinese characters`)
  }
  if (schemaLanguages.some(language => language !== 'en')) {
    failures.push(`${name}: non-English inLanguage found ${JSON.stringify(schemaLanguages)}`)
  }
  for (const script of jsonLdScripts) {
    try {
      visitSchema(JSON.parse(script[1]), node => {
        const types = Array.isArray(node['@type']) ? node['@type'] : [node['@type']]
        if (types.some(type => languageSchemaTypes.has(type)) && node.inLanguage !== 'en') {
          failures.push(`${name}: ${types.join('/')} schema is missing inLanguage=en`)
        }
      })
    } catch {
      failures.push(`${name}: invalid JSON-LD`)
    }
  }
  if (/<link\b[^>]*\bhreflang\s*=/i.test(html)) {
    failures.push(`${name}: unexpected hreflang without localized URLs`)
  }
}

const template = readFileSync(join(root, 'index.html'), 'utf8')
if (!/<html\s+lang=["']en["']>/i.test(template)) {
  failures.push('index.html: English fallback lang is missing')
}
if (/<meta\b[^>]*\bproperty\s*=\s*["']og:locale["']/i.test(template)) {
  failures.push('index.html: og:locale must be route-owned')
}

assert.equal(failures.length, 0, failures.join('\n'))
console.log('English language SEO assertions passed')
