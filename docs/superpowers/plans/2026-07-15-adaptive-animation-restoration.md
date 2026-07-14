# Adaptive Animation Restoration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restore public-page animation on 4 GiB, touch, save-data, and narrow devices while adapting render quality and preserving reduced-motion fallbacks and the Edge route fix.

**Architecture:** `animationPolicy.js` becomes the single pure capability-to-profile boundary. ParticleHead, Film Gallery, DotField, and Scenario Catalog consume that profile for mount eligibility and quality; static fallbacks remain visible for reduced motion or WebGL failure. The second teammate ZIP supplies the visual restoration changes, but only animation-scoped hunks are integrated into the current GitLab main.

**Tech Stack:** React 18, Vite 5, vite-react-ssg, Three.js, Node `assert`, Playwright/Edge.

## Global Constraints

- Preserve the braced `ScrollTop` effect in `src/App.jsx`.
- Do not replace `.gitignore`, backend files, `deploy/nginx-marketpilot.conf`, or commit `dist`.
- `prefers-reduced-motion: reduce` selects static visible fallbacks.
- Coarse pointer alone never disables or lowers animation.
- 4 GiB, save-data, and width at or below 768px select low quality but remain animated.
- Missing memory selects balanced quality; high requires width above 1024px and at least 8 GiB reported memory.
- No backend, authentication, SEO copy, legal copy, product content, or Nginx behavior changes.

---

### Task 1: Pure adaptive animation policy

**Files:**
- Create: `src/performance/animationPolicy.test.mjs`
- Modify: `src/performance/animationPolicy.js`
- Modify: `package.json`

**Interfaces:**
- Produces: `getAnimationProfile(input): AnimationProfile`, `readAnimationProfile(win): AnimationProfile`, `canRunAnimation(profile, state): boolean`, and `isFrameDue(now, lastFrame, maxFps): boolean`.
- `AnimationProfile` fields: `mode`, `quality`, `maxFps`, `primaryParticles`, `featureParticles`, `particleDpr`, `galleryDpr`, and `galleryAntialias`.

- [ ] **Step 1: Write the failing policy test**

Create `src/performance/animationPolicy.test.mjs` with real imports and assertions for high desktop, balanced unknown memory, low 4 GiB, low save-data, low narrow viewport, coarse-pointer neutrality, reduced-motion static mode, and frame scheduling:

```js
import assert from 'node:assert/strict'
import { getAnimationProfile, isFrameDue } from './animationPolicy.js'

const high = getAnimationProfile({ width: 1440, deviceMemory: 8 })
assert.deepEqual(
  { mode: high.mode, quality: high.quality, maxFps: high.maxFps, primary: high.primaryParticles },
  { mode: 'animated', quality: 'high', maxFps: 60, primary: 140000 },
)
assert.equal(getAnimationProfile({ width: 1440 }).quality, 'balanced')
assert.equal(getAnimationProfile({ width: 1440, deviceMemory: 4 }).quality, 'low')
assert.equal(getAnimationProfile({ width: 1440, saveData: true, deviceMemory: 8 }).quality, 'low')
assert.equal(getAnimationProfile({ width: 768, deviceMemory: 8 }).quality, 'low')
assert.equal(getAnimationProfile({ width: 1440, deviceMemory: 8, coarsePointer: true }).quality, 'high')
assert.equal(getAnimationProfile({ width: 1440, deviceMemory: 8, reducedMotion: true }).mode, 'static')
assert.equal(isFrameDue(34, 0, 30), true)
assert.equal(isFrameDue(34, 20, 30), false)
console.log('Adaptive animation policy assertions passed')
```

- [ ] **Step 2: Run the test and verify RED**

Run: `node src/performance/animationPolicy.test.mjs`

Expected: FAIL because production returns `static` for 4 GiB/coarse environments and does not expose quality fields.

- [ ] **Step 3: Implement the policy**

Define immutable tier settings and return a merged profile:

```js
const QUALITY = Object.freeze({
  high: { maxFps: 60, primaryParticles: 140_000, featureParticles: 5_200, particleDpr: 2, galleryDpr: 1.8, galleryAntialias: true },
  balanced: { maxFps: 45, primaryParticles: 62_000, featureParticles: 3_000, particleDpr: 1.5, galleryDpr: 1.5, galleryAntialias: false },
  low: { maxFps: 30, primaryParticles: 28_000, featureParticles: 1_600, particleDpr: 1.25, galleryDpr: 1.25, galleryAntialias: false },
})

export function getAnimationProfile({ width = Infinity, reducedMotion = false, saveData = false, deviceMemory } = {}) {
  if (reducedMotion) return { mode: 'static', quality: 'static', maxFps: 0 }
  const memory = Number(deviceMemory)
  const hasMemory = deviceMemory != null && Number.isFinite(memory)
  const quality = width <= 768 || saveData || (hasMemory && memory <= 4)
    ? 'low'
    : width > 1024 && hasMemory && memory >= 8
      ? 'high'
      : 'balanced'
  return { mode: 'animated', quality, ...QUALITY[quality] }
}
```

`readAnimationProfile` reads width, reduced motion, save-data, and approximate memory but does not use pointer accuracy as a performance signal. `isFrameDue` returns false for non-positive FPS and otherwise compares elapsed milliseconds to `1000 / maxFps`.

- [ ] **Step 4: Run the policy test and verify GREEN**

Run: `node src/performance/animationPolicy.test.mjs`

Expected: `Adaptive animation policy assertions passed`.

- [ ] **Step 5: Add the policy test to `npm test` and commit**

Stage only the three task files and commit `feat: add adaptive animation quality policy`.

---

### Task 2: Restore animation components with adaptive quality

**Files:**
- Create: `scripts/adaptive-animation-components.test.mjs`
- Modify: `src/components/ParticleHead.jsx`
- Modify: `src/components/DotField.jsx`
- Modify: `src/components/Reveal.jsx`
- Modify: `src/solutions/HeroGallery.jsx`
- Modify: `src/solutions/ScenarioCatalog.jsx`
- Modify: `src/index.css`
- Modify: `src/pages/Home.jsx`

**Interfaces:**
- Consumes: the `AnimationProfile` fields from Task 1.
- Produces: visible Three.js canvas on every animated tier, visible fallbacks in static/error mode, and mobile-capable Scenario Catalog auto-scroll.

- [ ] **Step 1: Write the failing component contract test**

Create a Node source-contract test that asserts:

```js
assert.match(particleHead, /profile\.primaryParticles/)
assert.match(particleHead, /profile\.featureParticles/)
assert.match(particleHead, /profile\.particleDpr/)
assert.match(particleHead, /isFrameDue\(now, lastFrame, profile\.maxFps\)/)
assert.match(heroGallery, /antialias:\s*profile\.galleryAntialias/)
assert.match(heroGallery, /renderer\.setPixelRatio\(Math\.min\(window\.devicePixelRatio\s*\|\|\s*1,\s*profile\.galleryDpr\)\)/)
assert.doesNotMatch(scenarioCatalog, /\(min-width:\s*1024px\)/)
assert.match(scenarioCatalog, /is-auto-scrolling/)
assert.match(reveal, /useClientLayoutEffect/)
assert.match(particleHead, /webglcontextlost/)
assert.match(heroGallery, /webglcontextlost/)
```

Also assert that `ParticleHead` installs cleanup before renderer creation and that its import/renderer failure path calls cleanup while retaining `setReady(false)`.

- [ ] **Step 2: Run the contract test and verify RED**

Run: `node scripts/adaptive-animation-components.test.mjs`

Expected: FAIL because current components use the old global budget/static policy and desktop-only Scenario Catalog.

- [ ] **Step 3: Integrate the second ZIP's animation restoration hunks**

Use the second ZIP as the reference and make only these structural changes: install ParticleHead cleanup before renderer creation; make cleanup null-safe and idempotent; preserve active-only morph timing; restore Film Gallery antialias/DPR hooks and continuous time-based rotation; make Scenario Catalog use one film-strip layout at every viewport; restore hydration-safe `Reveal`; restore mobile film CSS; and restore DotField's continuous animated scheduling. Do not copy `src/App.jsx`, `.gitignore`, `dist`, or `docs/nginx.conf`.

- [ ] **Step 4: Adapt the restored components to Task 1's profile**

Use these exact call-site rules:

```js
const count = profile.primaryParticles
const features = buildFeatureLayers(profile.featureParticles)
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, profile.particleDpr))
```

For Film Gallery:

```js
renderer = new THREE.WebGLRenderer({ antialias: profile.galleryAntialias, alpha: true, powerPreference: 'high-performance' })
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, profile.galleryDpr))
```

Both render loops use `isFrameDue(now, lastFrame, profile.maxFps)` while keeping motion time-based. Reduced-motion mode returns before WebGL initialization, leaving ParticleHead's image and Film Gallery's static film visible.

Attach a cancelable `webglcontextlost` listener to each renderer canvas. The handler calls `preventDefault()`, switches `ready` to false, and invokes the component's idempotent disposal path so the static fallback becomes visible without an uncaught page error.

- [ ] **Step 5: Run focused tests and verify GREEN**

Run:

```powershell
node src/performance/animationPolicy.test.mjs
node scripts/adaptive-animation-components.test.mjs
node scripts/scenario-catalog-animation.test.mjs
```

Expected: all focused assertions pass.

- [ ] **Step 6: Commit**

Stage only the task files and commit `feat: restore adaptive public animations`.

---

### Task 3: Add regression coverage without reopening route bugs

**Files:**
- Create: `scripts/animation-boundary.test.mjs`
- Modify: `scripts/performance-seo.test.mjs`
- Modify: `scripts/scenario-catalog-animation.test.mjs`
- Modify: `package.json`
- Verify unchanged: `src/App.jsx`
- Verify unchanged: `deploy/nginx-marketpilot.conf`
- Verify unchanged: `.gitignore`

**Interfaces:**
- Consumes: the restored components and policy.
- Produces: complete regression coverage in `npm test` without replacing production routing or secret protections.

- [ ] **Step 1: Add scope and regression assertions**

Create `scripts/animation-boundary.test.mjs` to read `src/App.jsx`, `.gitignore`, and `deploy/nginx-marketpilot.conf`. Protect the deployed braced effect with:

```js
assert.match(app, /useEffect\(\(\)\s*=>\s*\{\s*window\.scrollTo\(0,\s*0\)\s*\}\s*,\s*\[pathname\]\)/s)
assert.doesNotMatch(app, /useEffect\(\(\)\s*=>\s*window\.scrollTo/)
```

Also assert `.gitignore` still excludes `collector/data/`, `*.db`, and key files, and that the deployed Nginx config still contains SSG `try_files`, `/api/` proxying, canonical redirects, and private-route `X-Robots-Tag`. Update `performance-seo.test.mjs` only for the restored WebP/animation asset expectations and update `scenario-catalog-animation.test.mjs` to require all-viewport auto-scroll with cleanup. Add the new focused tests to the existing `test` script while retaining `pretest: npm run build`; do not add the second ZIP's unused `ws` dependency.

- [ ] **Step 2: Run the full suite**

Run: `D:\node\npm.cmd test`

Expected: production SSG build generates 13 pages, policy/component/routing/SEO tests pass, and there are zero test failures.

- [ ] **Step 3: Verify protected files and diff scope**

Run:

```powershell
git diff origin/main -- src/App.jsx deploy/nginx-marketpilot.conf .gitignore
git diff --check
git status --short
```

Expected: no diff for the three protected files and no whitespace errors.

- [ ] **Step 4: Commit**

Stage only regression/package files and commit `test: cover adaptive animation restoration`.

---

### Task 4: Browser matrix, final verification, and GitLab MR

**Files:**
- Create temporarily outside repository: `%TEMP%\marketpilot-adaptive-animation-smoke.py`
- No production files modified by browser verification.

**Interfaces:**
- Consumes: production preview from the branch build.
- Produces: machine-readable evidence for canvas/fallback state, gallery motion, errors, and same-document routing.

- [ ] **Step 1: Run a production preview and Edge matrix**

Test profiles:

```text
desktop-high: 1440px, deviceMemory=8, fine pointer, no-preference
desktop-low: 1440px, deviceMemory=4, fine pointer, no-preference
touch-high: 1440px, deviceMemory=8, coarse pointer, no-preference
narrow-low: 390px, deviceMemory=8, coarse pointer, no-preference
reduced: 1440px, deviceMemory=8, prefers-reduced-motion=reduce
```

For `/tech` and `/solutions`, assert animated profiles create canvas, reduced mode retains visible fallbacks, Scenario Catalog advances when animated, and page errors are empty. From `/`, click `/tech`, `/solutions`, `/blog`, and `/faq`; assert a DOM marker survives, body content stays non-empty, and no `TypeError: n is not a function` occurs.

- [ ] **Step 2: Run final repository verification**

Run:

```powershell
D:\node\npm.cmd test
git diff --check origin/main
git status --short --branch
git log --oneline origin/main..HEAD
```

Expected: full test exit 0, browser matrix exit 0, clean worktree, and only planned commits ahead of main.

- [ ] **Step 3: Push and create a ready GitLab MR**

Push `codex/restore-adaptive-animations`, create a non-draft MR targeting `main`, include root cause, adaptive tiers, protected-file boundary, build/test evidence, and browser matrix evidence. Do not merge or deploy.
