const KEY = 'mp_pending_research_prompt'

function getStore() {
  try {
    return window.sessionStorage
  } catch {
    return null
  }
}

export function saveResearchPrompt(prompt) {
  const q = String(prompt || '').trim()
  const store = getStore()
  if (!q || !store) return
  store.setItem(KEY, q)
}

export function peekResearchPrompt() {
  const store = getStore()
  return store?.getItem(KEY) || ''
}

export function consumeResearchPrompt() {
  const store = getStore()
  if (!store) return ''
  const q = store.getItem(KEY) || ''
  store.removeItem(KEY)
  return q
}

export function clearResearchPrompt() {
  const store = getStore()
  store?.removeItem(KEY)
}

export function redirectAfterAuth(navigate, locationState) {
  const from = locationState?.from
  const prompt = from?.state?.prompt || consumeResearchPrompt()
  if (from?.pathname === '/research' && prompt) {
    navigate('/research', { replace: true, state: { prompt } })
    return
  }
  if (prompt) {
    navigate('/research', { replace: true, state: { prompt } })
    return
  }
  navigate(from?.pathname || '/', { replace: true, state: from?.state })
}

export function redirectAfterSignup(navigate) {
  clearResearchPrompt()
  navigate('/', { replace: true })
}
