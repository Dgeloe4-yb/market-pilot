import assert from 'node:assert/strict'
import { t } from './copy.js'

const keys = [
  'nav.tech', 'nav.solutions', 'nav.blog', 'nav.faq', 'nav.signIn',
  'home.badge', 'home.title', 'home.subtitle', 'home.start', 'home.research',
  'solutions.title', 'solutions.start', 'footer.tagline', 'footer.privacy', 'footer.terms',
]

for (const key of keys) {
  assert.ok(t('en', key), `missing English ${key}`)
  assert.match(t('zh-CN', key), /[\u3400-\u9fff]/u, `missing Chinese ${key}`)
}
assert.throws(() => t('zh-CN', 'missing.key'), /Missing translation/)

console.log('shared bilingual copy assertions passed')
