const BASE = import.meta.env?.VITE_API_BASE || ''

export function resolveResearchExecutionMode(value) {
  if (value == null || value === '' || value === 'production') return 'production'
  if (value === 'integration') return 'integration'
  throw new Error('invalid research execution mode')
}

const RESEARCH_EXECUTION_MODE = resolveResearchExecutionMode(
  import.meta.env?.VITE_RESEARCH_EXECUTION_MODE,
)

export class ResearchApiError extends Error {
  constructor(code, status = 0) {
    super(code)
    this.name = 'ResearchApiError'
    this.code = code
    this.status = status
  }
}

function publicErrorCode(data, status) {
  if (status >= 500) return 'service_unavailable'
  const detail = data?.detail
  if (typeof detail === 'string' && /^[a-z][a-z0-9_]{1,63}$/.test(detail)) return detail
  if (status === 401) return 'not_authenticated'
  if (status === 403) return 'forbidden'
  if (status === 404) return 'not_found'
  return 'invalid_request'
}

async function request(path, options = {}) {
  let response
  try {
    response = await fetch(BASE + path, {
      credentials: 'include',
      ...options,
      headers: options.body ? { 'Content-Type': 'application/json', ...options.headers } : options.headers,
    })
  } catch {
    throw new ResearchApiError('network_error')
  }
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new ResearchApiError(publicErrorCode(data, response.status), response.status)
  return data
}

function segment(value) {
  return encodeURIComponent(value)
}

function post(path, body) {
  return request(path, { method: 'POST', body: JSON.stringify(body) })
}

function patch(path, body) {
  return request(path, { method: 'PATCH', body: JSON.stringify(body) })
}

function remove(path) {
  return request(path, { method: 'DELETE' })
}

export const researchApi = {
  preflight: (query, outputLocale) => post('/api/studies/preflight', {
    query, output_locale: outputLocale,
  }),
  decideSource: (draftId, decision) => post(
    `/api/studies/preflight/${segment(draftId)}/source-decision`,
    { decision },
  ),
  confirm: (
    draftId,
    idempotencyKey = globalThis.crypto.randomUUID(),
    requiredPersonaIds = [],
    executionMode = RESEARCH_EXECUTION_MODE,
  ) => post(`/api/studies/${segment(draftId)}/confirm`, {
    idempotency_key: idempotencyKey,
    execution_mode: resolveResearchExecutionMode(executionMode),
    required_persona_ids: [...requiredPersonaIds],
  }),
  study: (id) => request(`/api/studies/${segment(id)}`),
  progress: (id) => request(`/api/studies/${segment(id)}/progress`),
  cancel: (id) => post(`/api/studies/${segment(id)}/cancel`, {}),
  listStudies: () => request('/api/studies'),
  panel: (id) => request(`/api/studies/${segment(id)}/panel`),
  favoritePanelMember: (id, panelMemberId) => post(
    `/api/studies/${segment(id)}/panel/${segment(panelMemberId)}/favorite`,
    {},
  ),
  responses: (id, cursor = null) => request(
    `/api/studies/${segment(id)}/responses${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ''}`,
  ),
  report: (id, locale) => request(
    `/api/studies/${segment(id)}/report?locale=${encodeURIComponent(locale)}`,
  ),
  evidence: (id, evidenceId) => request(
    `/api/studies/${segment(id)}/evidence/${segment(evidenceId)}`,
  ),
  personaLibrary: () => request('/api/personas/library'),
  draftCustomPersona: (input) => post('/api/personas/custom/draft', input),
  confirmCustomPersona: (draftId) => post('/api/personas/custom', { draft_id: draftId }),
  updateCustomPersona: (personaId, input) => patch(
    `/api/personas/custom/${segment(personaId)}`,
    input,
  ),
  deleteCustomPersona: (personaId) => remove(`/api/personas/custom/${segment(personaId)}`),
  favoritePersona: (personaId) => post(`/api/personas/${segment(personaId)}/favorite`, {}),
  unfavoritePersona: (personaId) => remove(`/api/personas/${segment(personaId)}/favorite`),
  updatePersonaMembership: (personaId, input) => patch(
    `/api/personas/${segment(personaId)}/membership`,
    input,
  ),
}
