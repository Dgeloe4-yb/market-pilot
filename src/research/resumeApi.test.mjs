import assert from 'node:assert/strict'
import { researchApi } from './api.js'

const originalFetch = globalThis.fetch
const requests = []
globalThis.fetch = async (path, options = {}) => {
  requests.push({ path, options })
  return {
    ok: true,
    status: 202,
    json: async () => ({ id: 'run / one', status: 'collecting' }),
  }
}

try {
  const result = await researchApi.resume('run / one')
  assert.equal(result.id, 'run / one')
  assert.deepEqual(requests, [{
    path: '/api/studies/run%20%2F%20one/resume',
    options: {
      method: 'POST',
      body: '{}',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
    },
  }])
} finally {
  globalThis.fetch = originalFetch
}

console.log('research resume API tests passed')
