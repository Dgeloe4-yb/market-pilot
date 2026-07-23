import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const read = path => readFileSync(join(root, ...path.split('/')), 'utf8')
const api = read('src/auth/api.js')
const research = read('src/pages/Research.jsx')
const studyRun = read('src/research/useStudyRun.js')
const studyCopy = read('src/i18n/copy.js')
const settings = read('src/pages/Settings.jsx')
const report = read('src/workbench/Result.jsx')
const reportStats = read('src/research/reportStats.js')
const localeContext = read('src/i18n/LocaleContext.jsx')

for (const operation of ['register', 'login', 'sendCode']) assert.match(api, new RegExp(`${operation}:[\\s\\S]*locale`))
assert.match(studyRun, /runLocaleRef\.current/)
assert.match(studyCopy, /报告已完成/)
assert.match(settings, /已保存到账户/)
assert.match(report + reportStats, /代表性人设模拟回答/)
assert.match(localeContext, /document\.documentElement\.lang\s*=\s*renderedLocale/)
assert.match(localeContext, /requestAnimationFrame\(applyDocumentLocale\)/)
assert.match(localeContext, /addEventListener\(['"]storage['"]/)
assert.match(localeContext, /mp_locale_sync/)
assert.match(localeContext, /publicPathForLocale\(pathname, synchronizedLocale\)/)
assert.match(localeContext, /__MP_RESOLVED_LOCALE__\s*=\s*normalized/)
assert.match(localeContext, /localStorage\.removeItem\(LOCALE_SYNC_KEY\)/)
for (const path of ['src/pages/Login.jsx', 'src/pages/Register.jsx', 'src/pages/Forgot.jsx', 'src/pages/Account.jsx', 'src/pages/Settings.jsx', 'src/pages/Research.jsx', 'src/pages/ReportView.jsx']) {
  assert.match(read(path), /useLocale/)
}

console.log('private workflow locale assertions passed')
