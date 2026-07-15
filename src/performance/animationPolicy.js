const QUALITY_PROFILES = Object.freeze({
  high: Object.freeze({
    maxFps: 60,
    primaryParticles: 140_000,
    featureParticles: 5_200,
    particleDpr: 2,
    galleryDpr: 1.8,
    galleryAntialias: true,
  }),
  balanced: Object.freeze({
    maxFps: 45,
    primaryParticles: 62_000,
    featureParticles: 3_000,
    particleDpr: 1.5,
    galleryDpr: 1.5,
    galleryAntialias: false,
  }),
  low: Object.freeze({
    maxFps: 30,
    primaryParticles: 28_000,
    featureParticles: 1_600,
    particleDpr: 1.25,
    galleryDpr: 1.25,
    galleryAntialias: false,
  }),
})

export function getAnimationProfile({
  width = Number.POSITIVE_INFINITY,
  reducedMotion = false,
  saveData = false,
  deviceMemory,
} = {}) {
  if (reducedMotion) {
    return { mode: 'static', quality: 'static', maxFps: 0 }
  }

  const reportedMemory = Number(deviceMemory)
  const hasReportedMemory = deviceMemory != null && Number.isFinite(reportedMemory)
  const lowQuality = width <= 768
    || saveData
    || (hasReportedMemory && reportedMemory <= 4)
  const highQuality = width > 1024
    && hasReportedMemory
    && reportedMemory >= 8
  const quality = lowQuality ? 'low' : highQuality ? 'high' : 'balanced'

  return {
    mode: 'animated',
    quality,
    ...QUALITY_PROFILES[quality],
  }
}

export function readAnimationProfile(win = globalThis.window) {
  if (!win) return getAnimationProfile()

  let reducedMotion = false
  try {
    reducedMotion = win.matchMedia?.('(prefers-reduced-motion: reduce)').matches === true
  } catch {
    reducedMotion = false
  }

  return getAnimationProfile({
    width: win.innerWidth,
    reducedMotion,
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
  if (!Number.isFinite(lastFrame) || lastFrame <= 0) return true
  return now - lastFrame >= 1000 / maxFps
}
