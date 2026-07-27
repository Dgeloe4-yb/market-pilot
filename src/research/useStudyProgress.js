import { useEffect, useState } from 'react'
import { researchApi } from './api.js'
import { mergeProgress, progressFreshness } from './progressState.js'

const POLL_DELAY_MS = 1100

export function useStudyProgress({ runId, mode = 'live' }) {
  const [progress, setProgress] = useState(null)
  const [loading, setLoading] = useState(Boolean(runId))
  const [connection, setConnection] = useState('connected')
  const [error, setError] = useState(null)

  useEffect(() => {
    let disposed = false
    let timer = null

    setProgress(null)
    setLoading(Boolean(runId))
    setConnection('connected')
    setError(null)
    if (!runId) return undefined

    const poll = async () => {
      try {
        const next = await researchApi.progress(runId)
        if (disposed) return
        setProgress((previous) => mergeProgress(previous, next))
        setConnection('connected')
        setError(null)
        setLoading(false)
        if (mode === 'history' || next.mode === 'history') return
      } catch (nextError) {
        if (disposed) return
        setConnection('reconnecting')
        setError(nextError)
        setLoading(false)
        if (mode === 'history') return
      }
      timer = setTimeout(poll, POLL_DELAY_MS)
    }

    poll()
    return () => {
      disposed = true
      if (timer) clearTimeout(timer)
    }
  }, [mode, runId])

  const freshness = progressFreshness(progress?.updated_at, Date.now(), mode)
  const effectiveConnection = connection === 'reconnecting'
    ? connection
    : (freshness === 'current' ? 'connected' : 'stale')
  return {
    progress,
    loading,
    connection: effectiveConnection,
    freshness,
    error,
  }
}
