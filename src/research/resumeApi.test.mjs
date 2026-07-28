import assert from 'node:assert/strict'
import { researchApi } from './api.js'

assert.equal(researchApi.resume, undefined)

console.log('research resume API tests passed')
