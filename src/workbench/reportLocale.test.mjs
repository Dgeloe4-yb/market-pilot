import assert from 'node:assert/strict'
import { getLocalizationAction, localizationCopy } from './reportLocale.js'

assert.equal(getLocalizationAction({ source_locale: 'en', localization: { status: 'original' } }, 'en'), 'use-source')
assert.equal(getLocalizationAction({ source_locale: 'en', localization: { status: 'missing' } }, 'zh-CN'), 'request')
assert.equal(getLocalizationAction({ source_locale: 'en', localization: { status: 'pending' } }, 'zh-CN'), 'poll')
assert.equal(getLocalizationAction({ source_locale: 'en', display_locale: 'zh-CN', localization: { status: 'ready' } }, 'zh-CN'), 'use-localized')
assert.equal(getLocalizationAction({ source_locale: 'en', localization: { status: 'failed' } }, 'zh-CN'), 'retry')
assert.equal(localizationCopy('pending', 'zh-CN'), '正在准备中文版，当前继续显示原始报告。')
assert.equal(localizationCopy('failed', 'en'), 'English version could not be prepared. The original report remains available.')
assert.ok(!['request', 'poll', 'retry'].includes('run'))
console.log('report locale state assertions passed')
