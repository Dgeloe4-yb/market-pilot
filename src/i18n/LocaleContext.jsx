import { createContext, useContext, useEffect, useState } from 'react'
import { normalizeLocale, readLocaleCookie, writeLocaleCookie } from './locale.js'

const LocaleContext = createContext(null)

export function LocaleProvider({ children }) {
  const [locale, setLocaleState] = useState(() => normalizeLocale(readLocaleCookie() || navigator.language))
  const [saveState, setSaveState] = useState('idle')

  useEffect(() => {
    const controller = new AbortController()
    const timeout = setTimeout(() => controller.abort(), 700)
    fetch('/api/locale/resolve', { credentials: 'include', signal: controller.signal })
      .then(response => response.ok ? response.json() : null)
      .then(result => result?.locale && setLocaleState(normalizeLocale(result.locale)))
      .catch(() => {})
      .finally(() => clearTimeout(timeout))
    return () => { controller.abort(); clearTimeout(timeout) }
  }, [])

  async function setLocale(next) {
    const normalized = normalizeLocale(next)
    setLocaleState(normalized)
    writeLocaleCookie(normalized)
    setSaveState('saving')
    try {
      const response = await fetch('/api/auth/locale', { method: 'PUT', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ locale: normalized }) })
      setSaveState(response.status === 401 ? 'local' : response.ok ? 'saved' : 'local')
    } catch {
      setSaveState('local')
    }
  }
  return <LocaleContext.Provider value={{ locale, setLocale, saveState }}>{children}</LocaleContext.Provider>
}

export function useLocale() {
  const value = useContext(LocaleContext)
  if (!value) throw new Error('useLocale must be used inside LocaleProvider')
  return value
}
