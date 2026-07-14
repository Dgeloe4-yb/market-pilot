import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const read = relativePath => readFileSync(join(root, relativePath), 'utf8')

const particleHead = read('src/components/ParticleHead.jsx')
const heroGallery = read('src/solutions/HeroGallery.jsx')
const scenarioCatalog = read('src/solutions/ScenarioCatalog.jsx')
const reveal = read('src/components/Reveal.jsx')
const dotField = read('src/components/DotField.jsx')

assert.match(particleHead, /const\s+count\s*=\s*profile\.primaryParticles/)
assert.match(particleHead, /buildFeatureLayers\(profile\.featureParticles\)/)
assert.match(
  particleHead,
  /renderer\.setPixelRatio\(Math\.min\(window\.devicePixelRatio\s*\|\|\s*1,\s*profile\.particleDpr\)\)/,
)
assert.match(particleHead, /isFrameDue\(now,\s*lastFrame,\s*profile\.maxFps\)/)
assert.match(particleHead, /webglcontextlost/)

const particleInitializeIndex = particleHead.indexOf('function initialize()')
const particleCleanupIndex = particleHead.indexOf('cleanup = () => {', particleInitializeIndex)
const particleRendererIndex = particleHead.indexOf('new THREE.WebGLRenderer', particleInitializeIndex)
assert.ok(particleInitializeIndex >= 0)
assert.ok(particleCleanupIndex > particleInitializeIndex)
assert.ok(particleCleanupIndex < particleRendererIndex)
assert.match(particleHead.slice(particleCleanupIndex), /renderer\?\.dispose\(\)/)
assert.match(particleHead, /\.catch\(\(\)\s*=>\s*\{[\s\S]*?cleanup\(\)[\s\S]*?setReady\(false\)/)

assert.match(heroGallery, /antialias:\s*profile\.galleryAntialias/)
assert.match(
  heroGallery,
  /renderer\.setPixelRatio\(Math\.min\(window\.devicePixelRatio\s*\|\|\s*1,\s*profile\.galleryDpr\)\)/,
)
assert.match(heroGallery, /isFrameDue\(now,\s*lastFrame,\s*profile\.maxFps\)/)
assert.match(heroGallery, /webglcontextlost/)

assert.doesNotMatch(scenarioCatalog, /\(min-width:\s*1024px\)/)
assert.match(scenarioCatalog, /classList\.toggle\('is-auto-scrolling'/)
assert.match(scenarioCatalog, /autoScrollLeft/)
assert.doesNotMatch(scenarioCatalog, /className="mt-10 hidden lg:block"/)

assert.match(reveal, /useClientLayoutEffect/)
assert.match(reveal, /useLayoutEffect/)
assert.match(reveal, /const\s+\[armed,\s*setArmed\]\s*=\s*useState\(false\)/)

assert.match(dotField, /isFrameDue\(now,\s*lastFrame,\s*profile\.maxFps\)/)
assert.match(dotField, /if\s*\(profile\.mode\s*===\s*'animated'\)\s*scheduleFrame\(\)/)

console.log('Adaptive animation component assertions passed')
