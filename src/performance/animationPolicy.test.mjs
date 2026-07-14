import assert from 'node:assert/strict'
import {
  canRunAnimation,
  getAnimationProfile,
  isFrameDue,
} from './animationPolicy.js'

const high = getAnimationProfile({ width: 1440, deviceMemory: 8 })
assert.deepEqual(
  {
    mode: high.mode,
    quality: high.quality,
    maxFps: high.maxFps,
    primaryParticles: high.primaryParticles,
    featureParticles: high.featureParticles,
    particleDpr: high.particleDpr,
    galleryDpr: high.galleryDpr,
    galleryAntialias: high.galleryAntialias,
  },
  {
    mode: 'animated',
    quality: 'high',
    maxFps: 60,
    primaryParticles: 140_000,
    featureParticles: 5_200,
    particleDpr: 2,
    galleryDpr: 1.8,
    galleryAntialias: true,
  },
)

const balanced = getAnimationProfile({ width: 1440 })
assert.equal(balanced.mode, 'animated')
assert.equal(balanced.quality, 'balanced')
assert.equal(balanced.maxFps, 45)
assert.equal(balanced.primaryParticles, 62_000)

for (const input of [
  { width: 1440, deviceMemory: 4 },
  { width: 1440, saveData: true, deviceMemory: 8 },
  { width: 768, deviceMemory: 8 },
]) {
  const low = getAnimationProfile(input)
  assert.equal(low.mode, 'animated')
  assert.equal(low.quality, 'low')
  assert.equal(low.maxFps, 30)
  assert.equal(low.primaryParticles, 28_000)
  assert.equal(low.featureParticles, 1_600)
}

assert.equal(
  getAnimationProfile({ width: 1440, deviceMemory: 8, coarsePointer: true }).quality,
  'high',
)

const reduced = getAnimationProfile({
  width: 1440,
  deviceMemory: 8,
  reducedMotion: true,
})
assert.equal(reduced.mode, 'static')
assert.equal(reduced.quality, 'static')
assert.equal(reduced.maxFps, 0)

assert.equal(canRunAnimation(high), true)
assert.equal(canRunAnimation(high, { inViewport: false }), false)
assert.equal(canRunAnimation(reduced), false)

assert.equal(isFrameDue(34, 0, 30), true)
assert.equal(isFrameDue(34, 20, 30), false)
assert.equal(isFrameDue(34, 20, 0), false)

console.log('Adaptive animation policy assertions passed')
