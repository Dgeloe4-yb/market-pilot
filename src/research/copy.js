import { t } from '../i18n/copy.js'

export function studyCopy(locale, key, vars = {}) {
  const template = t(locale, `research.${key}`)
  return template.replace(/\{([a-zA-Z0-9_]+)\}/g, (match, name) => (
    Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : match
  ))
}
