const MARKETING_PATHS = new Set(['/', '/solutions', '/tech'])

export function isContactFloatVisible({ pathname, footerInView }) {
  return MARKETING_PATHS.has(pathname) && !footerInView
}
