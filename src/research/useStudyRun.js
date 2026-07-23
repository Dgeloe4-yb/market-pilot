import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { researchApi } from './api.js'
import { initialStudyState, studyReducer } from './studyState.js'
import {
  createSingleFlight,
  initialStudyRunId,
  shouldCreateStudy,
  shouldPollStudy,
  STUDY_SESSION_KEY,
  studyUrl,
} from './studyProgress.js'

function readSessionRunId() {
  if (typeof window === 'undefined') return null
  try { return window.sessionStorage.getItem(STUDY_SESSION_KEY) } catch { return null }
}

function storeSessionRunId(runId) {
  if (typeof window === 'undefined') return
  try {
    if (runId) window.sessionStorage.setItem(STUDY_SESSION_KEY, runId)
    else window.sessionStorage.removeItem(STUDY_SESSION_KEY)
  } catch {
    // The URL remains the durable recovery mechanism when storage is unavailable.
  }
}

export function useStudyRun({ prompt, replay, locale }) {
  const location = useLocation()
  const navigate = useNavigate()
  const initialRunIdRef = useRef(null)
  if (initialRunIdRef.current === null) {
    initialRunIdRef.current = initialStudyRunId({
      search: location.search,
      sessionRunId: readSessionRunId(),
      prompt,
      replay,
    }) || ''
  }
  const [state, dispatch] = useReducer(
    studyReducer,
    { locale, runId: initialRunIdRef.current || null },
    ({ locale: initialLocale, runId }) => (
      runId
        ? studyReducer(initialStudyState(initialLocale), { type: 'RUN_RESTORED', runId })
        : initialStudyState(initialLocale)
    ),
  )
  const [confirming, setConfirming] = useState(false)
  const runLocaleRef = useRef(locale)
  const preflightFlightRef = useRef(createSingleFlight())
  const confirmKeyRef = useRef(null)
  const confirmPersonaIdsRef = useRef(null)

  useEffect(() => {
    dispatch({ type: 'LOCALE_CHANGED', locale })
  }, [locale])

  useEffect(() => {
    if (!shouldCreateStudy({ prompt, runId: state.runId, replay })) return
    let disposed = false
    const pending = preflightFlightRef.current.run(() => {
      dispatch({ type: 'PREFLIGHT_STARTED' })
      return researchApi.preflight(prompt.trim(), runLocaleRef.current)
    })
    pending
      .then((draft) => { if (!disposed) dispatch({ type: 'PREFLIGHT_READY', draft }) })
      .catch((error) => { if (!disposed) dispatch({ type: 'ERROR', code: error.code }) })
    return () => { disposed = true }
  }, [prompt, replay, state.runId])

  useEffect(() => {
    if (!state.runId || replay) return undefined
    if (state.study && !shouldPollStudy(state.study)) return undefined
    let disposed = false
    let timer = null

    const poll = async () => {
      let next = null
      try {
        next = await researchApi.study(state.runId)
        if (disposed) return
        dispatch({ type: 'STATUS', payload: next })
        if (next.status === 'report_ready' || next.status === 'cancelled' || next.status === 'failed') {
          storeSessionRunId(null)
          return
        }
      } catch (error) {
        if (disposed) return
        if (error.code !== 'network_error' && error.code !== 'service_unavailable') {
          dispatch({ type: 'ERROR', code: error.code })
          return
        }
      }
      timer = setTimeout(poll, 1100)
    }

    poll()
    return () => {
      disposed = true
      if (timer) clearTimeout(timer)
    }
  }, [replay, state.runId, state.study?.status])

  const decideSource = useCallback(async (decision) => {
    if (!state.draftId) return null
    try {
      const draft = await researchApi.decideSource(state.draftId, decision)
      dispatch({ type: 'SOURCE_DECIDED', draft })
      return draft
    } catch (error) {
      dispatch({ type: 'ERROR', code: error.code })
      return null
    }
  }, [state.draftId])

  const confirm = useCallback(async (requiredPersonaIds = []) => {
    if (!state.draftId || confirming) return null
    if (!confirmKeyRef.current) confirmKeyRef.current = globalThis.crypto.randomUUID()
    if (!confirmPersonaIdsRef.current) confirmPersonaIdsRef.current = [...requiredPersonaIds]
    setConfirming(true)
    try {
      const run = await researchApi.confirm(
        state.draftId,
        confirmKeyRef.current,
        confirmPersonaIdsRef.current,
      )
      storeSessionRunId(run.id)
      dispatch({ type: 'RUN_CREATED', run })
      navigate(studyUrl(run.id), { replace: true })
      return run
    } catch (error) {
      dispatch({ type: 'ERROR', code: error.code })
      return null
    } finally {
      setConfirming(false)
    }
  }, [confirming, navigate, state.draftId])

  const cancel = useCallback(async () => {
    if (!state.runId) return null
    try {
      const run = await researchApi.cancel(state.runId)
      dispatch({ type: 'STATUS', payload: run })
      return run
    } catch (error) {
      dispatch({ type: 'ERROR', code: error.code })
      return null
    }
  }, [state.runId])

  return { state, decideSource, confirm, cancel, confirming, runLocaleRef }
}
