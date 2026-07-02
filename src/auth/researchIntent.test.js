import assert from 'node:assert/strict'
import { redirectAfterSignup } from './researchIntent.js'

function createSessionStorage() {
  const values = new Map()
  return {
    getItem: (key) => values.get(key) || null,
    setItem: (key, value) => values.set(key, String(value)),
    removeItem: (key) => values.delete(key),
  }
}

const store = createSessionStorage()
globalThis.window = { sessionStorage: store }
store.setItem('mp_pending_research_prompt', 'tesla color feedback')

const calls = []
redirectAfterSignup((path, options) => calls.push({ path, options }))

assert.deepEqual(calls, [{ path: '/', options: { replace: true } }])
assert.equal(store.getItem('mp_pending_research_prompt'), null)
