import assert from 'node:assert/strict'
import { normalizeLocale, publicPathForLocale } from './locale.js'

assert.equal(normalizeLocale('zh-TW'), 'zh-CN')
assert.equal(normalizeLocale('en-US'), 'en')
assert.equal(publicPathForLocale('/blog/post', 'zh-CN'), '/zh/blog/post')
assert.equal(publicPathForLocale('/zh/blog/post', 'en'), '/blog/post')
assert.equal(publicPathForLocale('/research', 'zh-CN'), '/research')
console.log('locale routing assertions passed')
