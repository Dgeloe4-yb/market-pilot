export const ANIMATION_FPS = 30

export const PARTICLE_BUDGET = Object.freeze({
  primary: 28_000,
  feature: 1_600,
})

export function getAnimationProfile({
  width = Number.POSITIVE_INFINITY,
  reducedMotion = false,
  coarsePointer = false,
  saveData = false,
  deviceMemory,
} = {}) {
  const reportedMemory = Number(deviceMemory)
  const lowMemory = deviceMemory != null
    && Number.isFinite(reportedMemory)
    && reportedMemory <= 4
  const constrained = width <= 768
    || reducedMotion
    || coarsePointer
    || saveData
    || lowMemory

  return {
    mode: constrained ? 'static' : 'animated',
    maxFps: constrained ? 0 : ANIMATION_FPS,
  }
}

export function readAnimationProfile(win = globalThis.window) {
  if (!win) return getAnimationProfile()

  const matches = (query) => {
    try {
      return win.matchMedia?.(query).matches === true
    } catch {
      return false
    }
  }

  return getAnimationProfile({
    width: win.innerWidth,
    reducedMotion: matches('(prefers-reduced-motion: reduce)'),
    coarsePointer: matches('(pointer: coarse)'),
    saveData: win.navigator?.connection?.saveData === true,
    deviceMemory: win.navigator?.deviceMemory,
  })
}

export function canRunAnimation(
  profile,
  { inViewport = true, documentVisible = true } = {},
) {
  return profile?.mode === 'animated' && inViewport && documentVisible
}

export function isFrameDue(now, lastFrame, maxFps) {
  if (!Number.isFinite(maxFps) || maxFps <= 0) return false
  return now - lastFrame >= 1000 / maxFps
}
