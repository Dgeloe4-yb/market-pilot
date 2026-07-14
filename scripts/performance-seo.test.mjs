import assert from 'node:assert/strict'
import {
  existsSync,
  readdirSync,
  readFileSync,
  statSync,
} from 'node:fs'
import { dirname, join } from 'node:path'
import { pathToFileURL, fileURLToPath } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const failures = []

function check(condition, message) {
  if (!condition) failures.push(message)
}

function read(relativePath) {
  return readFileSync(join(root, relativePath), 'utf8')
}

const policyPath = join(root, 'src', 'performance', 'animationPolicy.js')
if (!existsSync(policyPath)) {
  failures.push('animation policy: src/performance/animationPolicy.js is missing')
} else {
  try {
    const policy = await import(`${pathToFileURL(policyPath).href}?test=${Date.now()}`)
    const {
      ANIMATION_FPS,
      PARTICLE_BUDGET,
      getAnimationProfile,
      canRunAnimation,
      isFrameDue,
    } = policy

    check(ANIMATION_FPS === 30, `animation policy: expected 30 FPS, found ${ANIMATION_FPS}`)
    check(PARTICLE_BUDGET?.primary <= 28_000, `particle budget: primary exceeds 28,000 (${PARTICLE_BUDGET?.primary})`)
    check(PARTICLE_BUDGET?.feature <= 1_600, `particle budget: feature exceeds 1,600 (${PARTICLE_BUDGET?.feature})`)

    const cases = [
      ['desktop', { width: 1440 }, 'animated'],
      ['mobile', { width: 390 }, 'static'],
      ['reduced motion', { width: 1440, reducedMotion: true }, 'static'],
      ['coarse pointer', { width: 1440, coarsePointer: true }, 'static'],
      ['save data', { width: 1440, saveData: true }, 'static'],
      ['low memory', { width: 1440, deviceMemory: 4 }, 'static'],
      ['unknown memory', { width: 1440, deviceMemory: undefined }, 'animated'],
      ['capable memory', { width: 1440, deviceMemory: 8 }, 'animated'],
    ]

    for (const [name, input, expected] of cases) {
      const actual = getAnimationProfile?.(input)
      check(actual?.mode === expected, `animation policy: ${name} expected ${expected}, found ${actual?.mode}`)
      check(actual?.maxFps === (expected === 'animated' ? 30 : 0), `animation policy: ${name} has the wrong frame budget`)
    }

    const desktop = getAnimationProfile?.({ width: 1440 })
    check(canRunAnimation?.(desktop, { inViewport: true, documentVisible: true }) === true, 'runtime policy: visible desktop animation should run')
    check(canRunAnimation?.(desktop, { inViewport: false, documentVisible: true }) === false, 'runtime policy: offscreen animation should stop')
    check(canRunAnimation?.(desktop, { inViewport: true, documentVisible: false }) === false, 'runtime policy: hidden-document animation should stop')
    check(isFrameDue?.(34, 0, 30) === true, 'frame policy: 34 ms should be due at 30 FPS')
    check(isFrameDue?.(16, 0, 30) === false, 'frame policy: 16 ms should not be due at 30 FPS')
  } catch (error) {
    failures.push(`animation policy: could not import or validate (${error.message})`)
  }
}

const componentChecks = [
  ['DotField', 'src/components/DotField.jsx'],
  ['ParticleHead', 'src/components/ParticleHead.jsx'],
  ['HeroGallery', 'src/solutions/HeroGallery.jsx'],
]

for (const [name, relativePath] of componentChecks) {
  const source = read(relativePath)
  check(/performance\/animationPolicy\.js/.test(source), `${name}: shared animation policy is not imported`)
}

const dotFieldSource = read('src/components/DotField.jsx')
check(!/setInterval\s*\(/.test(dotFieldSource), 'DotField: permanent speed interval is still present')
check(/scheduleFrame/.test(dotFieldSource), 'DotField: event-driven frame scheduler is missing')

const particleSource = read('src/components/ParticleHead.jsx')
check(!/\b(?:140000|62000)\b/.test(particleSource), 'ParticleHead: legacy six-figure particle budgets are still present')
check(/PARTICLE_BUDGET\.primary/.test(particleSource), 'ParticleHead: shared primary budget is not used')
check(/PARTICLE_BUDGET\.feature/.test(particleSource), 'ParticleHead: shared feature budget is not used')
check(/particle-face-target\.webp/.test(particleSource), 'ParticleHead: optimized WebP fallback is not used')
check(/crossOrigin=["']anonymous["']/.test(particleSource), 'ParticleHead: fallback does not match the anonymous preload request mode')

const particleFallbackPath = join(root, 'src', 'assets', 'particle-face-target.webp')
check(existsSync(particleFallbackPath), 'ParticleHead: particle-face-target.webp is missing')
if (existsSync(particleFallbackPath)) {
  check(statSync(particleFallbackPath).size <= 200_000, `ParticleHead: WebP fallback exceeds 200,000 bytes (${statSync(particleFallbackPath).size})`)
}

const gallerySource = read('src/solutions/HeroGallery.jsx')
check(/StaticFilm/.test(gallerySource), 'HeroGallery: static HTML fallback is missing')
check(/antialias:\s*false/.test(gallerySource), 'HeroGallery: WebGL antialiasing is not disabled')
check(/new Map\s*\(/.test(gallerySource), 'HeroGallery: unique texture/material reuse map is missing')

const appSource = read('src/App.jsx')
check(!/import\s+Solutions\s+from\s+['"]\.\/pages\/Solutions\.jsx['"]/.test(appSource), 'routes: Solutions is still statically imported')
check(!/import\s+Tech\s+from\s+['"]\.\/pages\/Tech\.jsx['"]/.test(appSource), 'routes: Tech is still statically imported')
check(/import\(['"]\.\/pages\/Solutions\.jsx['"]\)/.test(appSource), 'routes: direct lazy import for Solutions is missing')
check(/import\(['"]\.\/pages\/Tech\.jsx['"]\)/.test(appSource), 'routes: direct lazy import for Tech is missing')

const galleryData = read('src/solutions/data.js')
const webpRecords = [...galleryData.matchAll(/src:\s*['"]\/imgs\/solutions\/\d{2}\.webp['"]/g)]
const jpegFallbacks = [...galleryData.matchAll(/fallback:\s*['"]\/imgs\/solutions\/\d{2}\.jpg['"]/g)]
check(webpRecords.length === 16, `gallery data: expected 16 WebP sources, found ${webpRecords.length}`)
check(jpegFallbacks.length === 16, `gallery data: expected 16 JPEG fallbacks, found ${jpegFallbacks.length}`)

const assetDir = join(root, 'public', 'imgs', 'solutions')
const webpFiles = readdirSync(assetDir).filter(name => /^\d{2}\.webp$/.test(name)).sort()
const webpBytes = webpFiles.reduce((total, name) => total + statSync(join(assetDir, name)).size, 0)
check(webpFiles.length === 16, `gallery assets: expected 16 WebPs, found ${webpFiles.length}`)
check(webpBytes <= 512_000, `gallery assets: WebPs total ${(webpBytes / 1024).toFixed(1)} KiB, budget is 500 KiB`)

const manifestPath = join(root, 'dist', '.vite', 'manifest.json')
if (!existsSync(manifestPath)) {
  failures.push('build output: dist/.vite/manifest.json is missing')
} else {
  try {
    const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'))
    const entries = Object.entries(manifest)
    const entry = manifest['index.html']
    const techEntry = entries.find(([key, value]) => key.endsWith('/Tech.jsx') || value.src?.endsWith('/Tech.jsx'))
    const solutionsEntry = entries.find(([key, value]) => key.endsWith('/Solutions.jsx') || value.src?.endsWith('/Solutions.jsx'))
    const threeEntry = entries.find(([key, value]) => key.includes('/three.module.js') || value.name === 'three.module')

    check(techEntry?.[1]?.isDynamicEntry === true, 'manifest: Tech route is not a dynamic entry')
    check(solutionsEntry?.[1]?.isDynamicEntry === true, 'manifest: Solutions route is not a dynamic entry')
    check(threeEntry?.[1]?.isDynamicEntry === true, 'manifest: Three.js is not retained as a dynamic entry')
    check(!(entry?.imports || []).some(key => key.includes('three')), 'manifest: app entry statically imports Three.js')

    const threeFile = threeEntry?.[1]?.file
    for (const htmlPath of ['dist/index.html', 'dist/faq.html', 'dist/solutions.html', 'dist/tech.html']) {
      const html = read(htmlPath)
      const preloadsThree = threeFile && new RegExp(`<link\\b(?=[^>]*\\brel=["']modulepreload["'])(?=[^>]*\\bhref=["'][^"']*${threeFile.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}["'])[^>]*>`, 'i').test(html)
      check(!preloadsThree, `${htmlPath}: Three.js is module-preloaded`)
    }
  } catch (error) {
    failures.push(`build output: manifest validation failed (${error.message})`)
  }
}

for (const [relativePath, heading] of [
  ['dist/tech.html', 'Every respondent starts with a real voice.'],
  ['dist/solutions.html', 'Ask real audiences first.'],
]) {
  const fullPath = join(root, relativePath)
  if (!existsSync(fullPath)) {
    failures.push(`build output: ${relativePath} is missing`)
  } else {
    check(read(relativePath).includes(heading), `${relativePath}: crawler-visible heading is missing`)
  }
}

if (existsSync(join(root, 'dist', 'tech.html'))) {
  check(/particle-face-target-[^"']+\.webp/.test(read('dist/tech.html')), 'dist/tech.html: optimized particle WebP is missing')
}

assert.equal(failures.length, 0, failures.join('\n'))
console.log(`Performance SEO assertions passed (${webpFiles.length} WebPs, ${(webpBytes / 1024).toFixed(1)} KiB)`)
