import assert from 'node:assert/strict'
import { isChinesePublicPath, isPublicPath, normalizeLocale, publicPathForLocale } from './locale.js'

assert.equal(normalizeLocale('zh-TW'), 'zh-CN')
assert.equal(normalizeLocale('en-US'), 'en')
assert.equal(publicPathForLocale('/blog/post', 'zh-CN'), '/zh/blog/post')
assert.equal(publicPathForLocale('/zh/blog/post', 'en'), '/blog/post')
assert.equal(publicPathForLocale('/research', 'zh-CN'), '/research')
assert.equal(isChinesePublicPath('/zh/blog/post'), true)
assert.equal(isChinesePublicPath('/blog/post'), false)
assert.equal(isPublicPath('/zh/privacy'), true)
assert.equal(isPublicPath('/account'), false)
console.log('locale routing assertions passed')
