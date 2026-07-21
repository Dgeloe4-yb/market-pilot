export const LOCALES = { en: 'en', zh: 'zh-CN' }
const PRIVATE_PREFIXES = ['/login', '/register', '/forgot', '/account', '/settings', '/research', '/report/']

export function normalizeLocale(value) {
  const normalized = String(value || '').toLowerCase()
  if (normalized.startsWith('zh')) return LOCALES.zh
  return LOCALES.en
}

export function publicPathForLocale(pathname, locale) {
  const clean = pathname.startsWith('/zh/') ? pathname.slice(3) : pathname === '/zh' ? '/' : pathname
  if (PRIVATE_PREFIXES.some(prefix => clean === prefix || clean.startsWith(prefix))) return clean
  return normalizeLocale(locale) === LOCALES.zh ? (clean === '/' ? '/zh' : `/zh${clean}`) : clean
}

export function isChinesePublicPath(pathname) {
  return pathname === '/zh' || pathname.startsWith('/zh/')
}

export function isPublicPath(pathname) {
  const clean = isChinesePublicPath(pathname) ? (pathname === '/zh' ? '/' : pathname.slice(3)) : pathname
  return !PRIVATE_PREFIXES.some(prefix => clean === prefix || clean.startsWith(prefix))
}

export function readLocaleCookie() {
  if (typeof document === 'undefined') return null
  return document.cookie.split('; ').find(item => item.startsWith('mp_locale='))?.split('=')[1]
}

export function writeLocaleCookie(locale) {
  if (typeof document === 'undefined') return
  document.cookie = `mp_locale=${normalizeLocale(locale)}; Path=/; Max-Age=31536000; SameSite=Lax`
}
