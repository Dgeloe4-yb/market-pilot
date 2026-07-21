import { useCallback, useEffect, useRef, useState } from 'react'
import { authApi } from '../auth/api.js'
import { getLocalizationAction } from './reportLocale.js'

export function useLocalizedReport(reportId, targetLocale) {
  const [detail, setDetail] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(Boolean(reportId))
  const generation = useRef(0)

  const load = useCallback(async ({ requestMissing = true, retryFailed = false } = {}) => {
    if (!reportId) return null
    const current = ++generation.current
    try {
      const next = await authApi.report(reportId, targetLocale)
      if (current !== generation.current) return null
      setDetail(next); setError(''); setLoading(false)
      const action = getLocalizationAction(next, targetLocale)
      if ((action === 'request' && requestMissing) || (action === 'retry' && retryFailed)) {
        await authApi.localizeReport(reportId, targetLocale)
        if (current !== generation.current) return null
        const pending = await authApi.report(reportId, targetLocale)
        if (current === generation.current) setDetail(pending)
      }
      return next
    } catch (err) {
      if (current === generation.current) {
        setError(err.message || 'report_load_failed'); setLoading(false)
      }
      return null
    }
  }, [reportId, targetLocale])

  useEffect(() => {
    if (!reportId) { setDetail(null); setLoading(false); return }
    setLoading(true)
    load({ requestMissing: true })
    return () => { generation.current += 1 }
  }, [reportId, targetLocale, load])

  useEffect(() => {
    if (detail?.localization?.status !== 'pending') return
    const timer = setInterval(() => load({ requestMissing: false }), 1200)
    return () => clearInterval(timer)
  }, [detail?.localization?.status, detail?.localization?.version, load])

  const retry = useCallback(() => load({ requestMissing: false, retryFailed: true }), [load])
  return { detail, error, loading, retry }
}
