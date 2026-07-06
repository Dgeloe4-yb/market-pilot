import assert from 'node:assert/strict'
import { isContactFloatVisible } from './contactFloatVisibility.js'

const publicPaths = ['/', '/solutions', '/tech']

for (const pathname of publicPaths) {
  assert.equal(
    isContactFloatVisible({ pathname, footerInView: false }),
    true,
    `${pathname} should show the contact float before the footer`,
  )
}

for (const pathname of publicPaths) {
  assert.equal(
    isContactFloatVisible({ pathname, footerInView: true }),
    false,
    `${pathname} should hide the contact float when the footer enters view`,
  )
}

for (const pathname of ['/account', '/settings', '/research', '/login']) {
  assert.equal(
    isContactFloatVisible({ pathname, footerInView: false }),
    false,
    `${pathname} should not show the public marketing contact float`,
  )
}
