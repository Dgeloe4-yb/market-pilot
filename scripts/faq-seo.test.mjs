import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { FAQS } from '../src/content/faq.js'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const html = readFileSync(join(root, 'dist', 'faq.html'), 'utf8')
const failures = []

function decodeHtml(value) {
  return value
    .replace(/&quot;/g, '"')
    .replace(/&#x27;|&#39;|&apos;/g, "'")
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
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

const staticText = decodeHtml(
  html
    .replace(/<script\b[\s\S]*?<\/script>/gi, ' ')
    .replace(/<style\b[\s\S]*?<\/style>/gi, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/\s+/g, ' '),
)

FAQS.forEach((faq, index) => {
  if (!staticText.includes(faq.q)) {
    failures.push(`FAQ ${index + 1}: question is missing from static page text`)
  }
  if (!staticText.includes(faq.a)) {
    failures.push(`FAQ ${index + 1}: answer is missing from static page text`)
  }

  const requiredAttributes = [
    `id="faq-question-${index}"`,
    `aria-controls="faq-answer-${index}"`,
    `id="faq-answer-${index}"`,
    `aria-labelledby="faq-question-${index}"`,
  ]
  requiredAttributes.forEach(attribute => {
    if (!html.includes(attribute)) {
      failures.push(`FAQ ${index + 1}: missing ${attribute}`)
    }
  })
})

const collapsedButtonCount = (html.match(/aria-expanded="false"/g) || []).length
const answerRegionCount = (html.match(/role="region"/g) || []).length
if (collapsedButtonCount !== FAQS.length) {
  failures.push(`faq.html: expected ${FAQS.length} collapsed FAQ buttons, found ${collapsedButtonCount}`)
}
if (answerRegionCount !== FAQS.length) {
  failures.push(`faq.html: expected ${FAQS.length} FAQ answer regions, found ${answerRegionCount}`)
}

const schemaNodes = []
const jsonLdScripts = [
  ...html.matchAll(
    /<script\b(?=[^>]*\btype\s*=\s*["']application\/ld\+json["'])[^>]*>([\s\S]*?)<\/script>/gi,
  ),
]

for (const script of jsonLdScripts) {
  try {
    visitSchema(JSON.parse(script[1]), node => schemaNodes.push(node))
  } catch {
    failures.push('faq.html: invalid JSON-LD')
  }
}

const faqPages = schemaNodes.filter(node => {
  const types = Array.isArray(node['@type']) ? node['@type'] : [node['@type']]
  return types.includes('FAQPage')
})

if (faqPages.length !== 1) {
  failures.push(`faq.html: expected one FAQPage schema, found ${faqPages.length}`)
} else {
  const faqPage = faqPages[0]
  const expectedEntities = FAQS.map(faq => ({
    '@type': 'Question',
    name: faq.q,
    acceptedAnswer: {
      '@type': 'Answer',
      text: faq.a,
    },
  }))

  if (faqPage.inLanguage !== 'en') {
    failures.push(`faq.html: expected FAQPage inLanguage=en, found ${faqPage.inLanguage}`)
  }
  try {
    assert.deepEqual(faqPage.mainEntity, expectedEntities)
  } catch {
    failures.push('faq.html: FAQPage mainEntity does not match the rendered FAQ records')
  }
}

assert.equal(failures.length, 0, failures.join('\n'))
console.log(`FAQ static SEO assertions passed (${FAQS.length} questions and answers)`)
