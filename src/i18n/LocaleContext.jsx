import { createContext, useContext, useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { isChinesePublicPath, isPublicPath, normalizeLocale, publicPathForLocale, readLocaleCookie, writeLocaleCookie } from './locale.js'

const LocaleContext = createContext(null)
const LOCALE_SYNC_KEY = 'mp_locale_sync'

export function LocaleProvider({ children }) {
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const explicitChinese = isChinesePublicPath(pathname)
  const [locale, setLocaleState] = useState(() => explicitChinese ? 'zh-CN' : normalizeLocale((typeof window !== 'undefined' ? window.__MP_RESOLVED_LOCALE__ : null) || readLocaleCookie() || (typeof navigator !== 'undefined' ? navigator.language : 'en')))
  const [saveState, setSaveState] = useState('idle')
  const renderedLocale = import.meta.env.SSR && isPublicPath(pathname)
    ? (explicitChinese ? 'zh-CN' : 'en')
    : (explicitChinese ? 'zh-CN' : locale)

  useEffect(() => {
    if (typeof document === 'undefined') return undefined
    const applyDocumentLocale = () => { document.documentElement.lang = renderedLocale }
    applyDocumentLocale()
    const frame = requestAnimationFrame(applyDocumentLocale)
    return () => cancelAnimationFrame(frame)
  }, [renderedLocale])

  useEffect(() => {
    if (explicitChinese) {
      setLocaleState('zh-CN')
      return
    }
    if (typeof window !== 'undefined' && window.__MP_RESOLVED_LOCALE__) {
      setLocaleState(normalizeLocale(window.__MP_RESOLVED_LOCALE__))
      requestAnimationFrame(() => delete document.documentElement.dataset.localeResolving)
      return
    }
    const controller = new AbortController()
    const timeout = setTimeout(() => controller.abort(), 700)
    fetch('/api/locale/resolve', { credentials: 'include', signal: controller.signal })
      .then(response => response.ok ? response.json() : null)
      .then(result => {
        if (!result?.locale) return
        const resolved = normalizeLocale(result.locale)
        setLocaleState(resolved)
        if (resolved === 'zh-CN' && isPublicPath(pathname)) {
          navigate(publicPathForLocale(pathname, resolved), { replace: true })
        }
      })
      .catch(() => {})
      .finally(() => {
        clearTimeout(timeout)
        if (typeof document !== 'undefined') requestAnimationFrame(() => delete document.documentElement.dataset.localeResolving)
      })
    return () => { controller.abort(); clearTimeout(timeout) }
  }, [explicitChinese, navigate, pathname])

  useEffect(() => {
    if (typeof window === 'undefined') return undefined
    const synchronizeLocale = (event) => {
      if (event.key !== LOCALE_SYNC_KEY || !event.newValue) return
      const synchronizedLocale = normalizeLocale(event.newValue)
      window.__MP_RESOLVED_LOCALE__ = synchronizedLocale
      setLocaleState(synchronizedLocale)
      writeLocaleCookie(synchronizedLocale)
      document.documentElement.lang = synchronizedLocale
      if (isPublicPath(pathname)) {
        const destination = publicPathForLocale(pathname, synchronizedLocale)
        if (destination !== pathname) navigate(destination, { replace: true })
      }
    }
    window.addEventListener('storage', synchronizeLocale)
    return () => window.removeEventListener('storage', synchronizeLocale)
  }, [navigate, pathname])

  async function setLocale(next) {
    const normalized = normalizeLocale(next)
    setLocaleState(normalized)
    if (typeof window !== 'undefined') window.__MP_RESOLVED_LOCALE__ = normalized
    if (typeof document !== 'undefined') document.documentElement.lang = normalized
    writeLocaleCookie(normalized)
    if (typeof window !== 'undefined') {
      try {
        window.localStorage.setItem(LOCALE_SYNC_KEY, normalized)
        window.localStorage.removeItem(LOCALE_SYNC_KEY)
      } catch {
        // Cookie remains the source of truth if storage is unavailable.
      }
    }
    if (isPublicPath(pathname)) {
      const destination = publicPathForLocale(pathname, normalized)
      if (destination !== pathname) navigate(destination)
    }
    setSaveState('saving')
    try {
      const response = await fetch('/api/auth/locale', { method: 'PUT', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ locale: normalized }) })
      setSaveState(response.status === 401 ? 'local' : response.ok ? 'saved' : 'local')
    } catch {
      setSaveState('local')
    }
  }
  return <LocaleContext.Provider value={{ locale: renderedLocale, setLocale, saveState }}>{children}</LocaleContext.Provider>
}

export function useLocale() {
  const value = useContext(LocaleContext)
  if (!value) throw new Error('useLocale must be used inside LocaleProvider')
  return value
}
