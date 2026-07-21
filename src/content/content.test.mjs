import assert from 'node:assert/strict'
import { ZH_ARTICLES } from './blog/zh.js'
import { FAQS, getFaqs } from './faq.js'
import { LEGAL_CONTENT } from './legal.js'

const expectedSlugs = ['ai-market-research-guide', 'ai-research-tools-compared', 'synthetic-personas-guide', 'social-listening-guide', 'ai-hallucination-research']
const zhArticles = ZH_ARTICLES
assert.equal(zhArticles.length, 5)
assert.deepEqual(zhArticles.map(article => article.slug), expectedSlugs)
assert.ok(zhArticles.every(article => /[\u3400-\u9fff]/u.test(article.title)))
assert.ok(zhArticles.every(article => article.content?.length >= 4 && article.seoTitle && article.seoDescription))

const zhFaqs = getFaqs('zh-CN')
assert.equal(FAQS.length, 18)
assert.equal(zhFaqs.length, 18)
assert.ok(zhFaqs.every(item => /[\u3400-\u9fff]/u.test(item.q) && /[\u3400-\u9fff]/u.test(item.a)))

for (const page of ['privacy', 'terms', 'notFound']) {
  assert.ok(LEGAL_CONTENT.en[page])
  assert.ok(LEGAL_CONTENT['zh-CN'][page])
  assert.ok(/[\u3400-\u9fff]/u.test(JSON.stringify(LEGAL_CONTENT['zh-CN'][page])))
}

console.log('bilingual content catalog assertions passed')
