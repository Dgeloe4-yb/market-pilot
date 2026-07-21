import { useEffect, useRef, useState } from 'react'
import BlurText from '../components/BlurText.jsx'
import ShinyText from '../components/ShinyText.jsx'
import {
  canRunAnimation,
  isFrameDue,
  readAnimationProfile,
} from '../performance/animationPolicy.js'
import { getGalleryImages, getIndustries } from './data.js'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'

const CONFIG = {
  count: 34,
  imageWidth: 1.28,
  imageHeight: 1.9,
  curveRadius: 2.7,
  curveArc: 0.46,
  curveSegments: 18,
  helixRadius: 4.15,
  angleStep: 0.39,
  yStep: 0.36,
  autoSpeed: 0.0027,
  scrollStrength: 1.65,
  parallaxStrength: 0.2,
}

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value))
}

function lerp(current, target, ease) {
  return current + (target - current) * ease
}

function createCurvedGeometry(THREE, width, height, radius, arc, segments) {
  const positions = []
  const uvs = []
  const indices = []

  for (let row = 0; row <= 1; row += 1) {
    const y = row === 0 ? height / 2 : -height / 2
    for (let col = 0; col <= segments; col += 1) {
      const progress = col / segments
      const theta = (progress - 0.5) * arc
      positions.push(
        Math.sin(theta) * radius,
        y,
        Math.cos(theta) * radius - radius,
      )
      uvs.push(progress, row === 0 ? 1 : 0)
    }
  }

  for (let col = 0; col < segments; col += 1) {
    const topLeft = col
    const topRight = col + 1
    const bottomLeft = col + segments + 1
    const bottomRight = bottomLeft + 1
    indices.push(topLeft, bottomLeft, topRight, topRight, bottomLeft, bottomRight)
  }

  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2))
  geometry.setIndex(indices)
  geometry.computeVertexNormals()
  return geometry
}

function fitTexture(texture, targetAspect) {
  const image = texture.image
  if (!image?.width || !image?.height) return

  const imageAspect = image.width / image.height
  texture.repeat.set(1, 1)
  texture.offset.set(0, 0)

  if (imageAspect > targetAspect) {
    texture.repeat.x = targetAspect / imageAspect
    texture.offset.x = (1 - texture.repeat.x) / 2
  } else {
    texture.repeat.y = imageAspect / targetAspect
    texture.offset.y = (1 - texture.repeat.y) / 2
  }
}

function StaticFilm({ images, hidden, zh }) {
  return (
    <div
      className={`sol-static-film${hidden ? ' is-webgl-ready' : ''}`}
      aria-label={zh ? '精选市场研究品类' : 'Featured market research categories'}
      aria-hidden={hidden ? 'true' : undefined}
    >
      {images.slice(0, 3).map((item, index) => (
        <figure className="sol-static-frame" key={item.src}>
          <picture>
            <source srcSet={item.src} type="image/webp" />
            <img
              src={item.fallback}
              alt={zh ? `${item.label}受众研究` : `${item.label} audience research`}
              width="450"
              height="563"
              loading={index === 0 ? 'eager' : 'lazy'}
              decoding="async"
            />
          </picture>
          <figcaption>
            <span>{String(index + 1).padStart(2, '0')}</span>
            {item.label}
          </figcaption>
        </figure>
      ))}
    </div>
  )
}

function FilmSpiral({ images, zh }) {
  const hostRef = useRef(null)
  const [ready, setReady] = useState(false)

  useEffect(() => {
    const host = hostRef.current
    if (!host) return undefined

    const profile = readAnimationProfile(window)
    setReady(false)
    if (profile.mode === 'static') return undefined

    let cancelled = false
    let sceneReady = false
    let sceneDisposed = false
    let initializationStarted = false
    let initializationScheduled = false
    let idleHandle = null
    let idleKind = null
    let nearViewport = typeof window.IntersectionObserver !== 'function'
    let inViewport = typeof window.IntersectionObserver !== 'function'
    let documentVisible = document.visibilityState !== 'hidden'
    let preloadObserver = null
    let visibilityObserver = null
    let resizeObserver = null
    let renderer = null
    let geometry = null
    let frameId = 0
    let lastFrame = 0
    let listenersAttached = false
    let contextLossListenerAttached = false
    const textures = new Map()
    const materials = new Map()

    function stopAnimation() {
      if (frameId) cancelAnimationFrame(frameId)
      frameId = 0
      lastFrame = 0
    }

    function startAnimation(animate) {
      if (frameId || !sceneReady || !canRunAnimation(profile, { inViewport, documentVisible })) return
      frameId = requestAnimationFrame(animate)
    }

    function cancelScheduledInitialization() {
      if (idleHandle == null) return
      if (idleKind === 'idle') window.cancelIdleCallback?.(idleHandle)
      else window.clearTimeout(idleHandle)
      idleHandle = null
      idleKind = null
      initializationScheduled = false
    }

    let animateScene = () => {}

    function syncRuntime() {
      if (cancelled) return
      if (nearViewport && documentVisible) scheduleInitialization()
      if (sceneReady && canRunAnimation(profile, { inViewport, documentVisible })) {
        startAnimation(animateScene)
      } else {
        stopAnimation()
      }
    }

    function scheduleInitialization() {
      if (cancelled || initializationStarted || initializationScheduled || !nearViewport || !documentVisible) return
      initializationScheduled = true

      const run = () => {
        idleHandle = null
        idleKind = null
        initializationScheduled = false
        if (!cancelled && nearViewport && documentVisible) initialize()
      }

      if (typeof window.requestIdleCallback === 'function') {
        idleKind = 'idle'
        idleHandle = window.requestIdleCallback(run, { timeout: 1200 })
      } else {
        idleKind = 'timeout'
        idleHandle = window.setTimeout(run, 32)
      }
    }

    function handleVisibilityChange() {
      documentVisible = document.visibilityState !== 'hidden'
      if (!documentVisible) cancelScheduledInitialization()
      syncRuntime()
    }

    function disposeScene() {
      sceneDisposed = true
      sceneReady = false
      stopAnimation()
      resizeObserver?.disconnect()
      resizeObserver = null

      if (listenersAttached) {
        window.removeEventListener('scroll', handleScroll)
        window.removeEventListener('resize', handleResize)
        host.removeEventListener('pointermove', handlePointerMove)
        host.removeEventListener('pointerleave', handlePointerLeave)
        listenersAttached = false
      }

      if (contextLossListenerAttached) {
        renderer?.domElement?.removeEventListener('webglcontextlost', handleContextLost)
        contextLossListenerAttached = false
      }

      geometry?.dispose()
      geometry = null
      materials.forEach((material) => material.dispose())
      textures.forEach((texture) => texture.dispose())
      materials.clear()
      textures.clear()
      renderer?.renderLists?.dispose()
      renderer?.dispose()
      renderer?.domElement?.remove()
      renderer = null
    }

    let resizeScene = () => {}
    let markScrollDirty = () => {}
    let updatePointer = () => {}
    let resetPointer = () => {}

    function handleResize() {
      resizeScene()
    }

    function handleScroll() {
      markScrollDirty()
    }

    function handlePointerMove(event) {
      updatePointer(event)
    }

    function handlePointerLeave() {
      resetPointer()
    }

    function handleContextLost(event) {
      event.preventDefault()
      disposeScene()
      if (!cancelled) setReady(false)
    }

    function initialize() {
      if (initializationStarted) return
      initializationStarted = true

      import('three').then((THREE) => {
        if (cancelled || !host.isConnected) return
        sceneDisposed = false

        try {
          const scene = new THREE.Scene()
          const camera = new THREE.PerspectiveCamera(34, 1, 0.1, 100)
          camera.position.set(0, 0.2, 10.4)

          renderer = new THREE.WebGLRenderer({
            antialias: profile.galleryAntialias,
            alpha: true,
            powerPreference: 'high-performance',
          })
          renderer.setClearColor(0x000000, 0)
          renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, profile.galleryDpr))
          renderer.outputColorSpace = THREE.SRGBColorSpace
          host.appendChild(renderer.domElement)
          renderer.domElement.addEventListener('webglcontextlost', handleContextLost, false)
          contextLossListenerAttached = true

          const spiral = new THREE.Group()
          spiral.rotation.x = -0.08
          scene.add(spiral)

          const loader = new THREE.TextureLoader()
          geometry = createCurvedGeometry(
            THREE,
            CONFIG.imageWidth,
            CONFIG.imageHeight,
            CONFIG.curveRadius,
            CONFIG.curveArc,
            CONFIG.curveSegments,
          )
          const targetAspect = CONFIG.imageWidth / CONFIG.imageHeight
          const tileGroups = []
          const centerOffset = ((CONFIG.count - 1) * CONFIG.yStep) / 2

          for (let index = 0; index < CONFIG.count; index += 1) {
            const item = images[index % images.length]
            let material = materials.get(item.src)

            if (!material) {
              const texture = loader.load(item.src, (loadedTexture) => {
                if (cancelled || sceneDisposed) {
                  loadedTexture.dispose()
                  return
                }
                loadedTexture.colorSpace = THREE.SRGBColorSpace
                loadedTexture.anisotropy = Math.min(renderer?.capabilities.getMaxAnisotropy() || 1, 4)
                fitTexture(loadedTexture, targetAspect)
                loadedTexture.needsUpdate = true
              })
              texture.colorSpace = THREE.SRGBColorSpace
              textures.set(item.src, texture)

              material = new THREE.MeshBasicMaterial({
                map: texture,
                color: 0xd8dcff,
                transparent: true,
                opacity: 0.96,
                side: THREE.DoubleSide,
              })
              materials.set(item.src, material)
            }

            const mesh = new THREE.Mesh(geometry, material)
            mesh.position.z = CONFIG.helixRadius

            const tile = new THREE.Group()
            tile.rotation.y = index * CONFIG.angleStep
            tile.position.y = index * CONFIG.yStep - centerOffset
            tile.add(mesh)
            spiral.add(tile)
            tileGroups.push(tile)
          }

          let width = 0
          let scrollProgress = 0
          let scrollDirty = true
          let spin = 0
          let smoothX = 0
          let smoothY = 0
          let revealed = false
          const pointer = { x: 0, y: 0 }

          resizeScene = () => {
            const box = host.getBoundingClientRect()
            width = Math.max(1, box.width)
            const height = Math.max(1, box.height)
            renderer.setSize(width, height, false)
            camera.aspect = width / height
            camera.position.z = width < 640 ? 12.2 : 10.4
            camera.fov = width < 640 ? 42 : 35
            camera.updateProjectionMatrix()
            scrollDirty = true
          }

          markScrollDirty = () => {
            scrollDirty = true
          }

          updatePointer = (event) => {
            const box = host.getBoundingClientRect()
            pointer.x = ((event.clientX - box.left) / Math.max(box.width, 1) - 0.5) * 2
            pointer.y = ((event.clientY - box.top) / Math.max(box.height, 1) - 0.5) * 2
          }

          resetPointer = () => {
            pointer.x = 0
            pointer.y = 0
          }

          function updateScrollProgress() {
            const box = host.getBoundingClientRect()
            const viewport = window.innerHeight || 1
            scrollProgress = clamp((viewport - box.top) / (viewport + box.height), 0, 1)
            scrollDirty = false
          }

          animateScene = (now) => {
            frameId = 0
            if (cancelled || !canRunAnimation(profile, { inViewport, documentVisible })) return
            if (lastFrame > 0 && !isFrameDue(now, lastFrame, profile.maxFps)) {
              frameId = requestAnimationFrame(animateScene)
              return
            }

            const elapsed = lastFrame > 0 ? now - lastFrame : 1000 / profile.maxFps
            lastFrame = now
            if (scrollDirty) updateScrollProgress()

            smoothX = lerp(smoothX, pointer.x, 0.06)
            smoothY = lerp(smoothY, pointer.y, 0.06)
            spin += CONFIG.autoSpeed * Math.min(2.5, elapsed / (1000 / 60))

            const scrollRotation = (scrollProgress - 0.5) * CONFIG.scrollStrength
            spiral.rotation.y = lerp(
              spiral.rotation.y,
              spin + scrollRotation + smoothX * CONFIG.parallaxStrength,
              0.075,
            )
            spiral.rotation.x = lerp(spiral.rotation.x, -0.08 + smoothY * 0.08, 0.075)

            tileGroups.forEach((tile, index) => {
              const pulse = Math.sin(spin * 2.2 + index * 0.55) * 0.018
              tile.position.y = index * CONFIG.yStep - centerOffset + pulse
            })

            renderer.render(scene, camera)
            if (!revealed) {
              revealed = true
              if (!cancelled) setReady(true)
            }
            frameId = requestAnimationFrame(animateScene)
          }

          if (typeof window.ResizeObserver === 'function') {
            resizeObserver = new window.ResizeObserver(resizeScene)
            resizeObserver.observe(host)
          }
          window.addEventListener('scroll', handleScroll, { passive: true })
          window.addEventListener('resize', handleResize)
          host.addEventListener('pointermove', handlePointerMove, { passive: true })
          host.addEventListener('pointerleave', handlePointerLeave)
          listenersAttached = true

          resizeScene()
          sceneReady = true
          syncRuntime()
        } catch {
          disposeScene()
          if (!cancelled) setReady(false)
        }
      }).catch(() => {
        if (!cancelled) setReady(false)
      })
    }

    if (typeof window.IntersectionObserver === 'function') {
      preloadObserver = new window.IntersectionObserver(([entry]) => {
        nearViewport = entry?.isIntersecting === true
        syncRuntime()
      }, { rootMargin: '240px 0px', threshold: 0 })
      visibilityObserver = new window.IntersectionObserver(([entry]) => {
        inViewport = entry?.isIntersecting === true
        syncRuntime()
      }, { threshold: 0.01 })
      preloadObserver.observe(host)
      visibilityObserver.observe(host)
    }

    document.addEventListener('visibilitychange', handleVisibilityChange)
    syncRuntime()

    return () => {
      cancelled = true
      cancelScheduledInitialization()
      preloadObserver?.disconnect()
      visibilityObserver?.disconnect()
      document.removeEventListener('visibilitychange', handleVisibilityChange)
      disposeScene()
    }
  }, [images])

  return (
    <>
      <StaticFilm images={images} hidden={ready} zh={zh} />
      <div
        ref={hostRef}
        className={`sol-webgl-stage${ready ? ' is-ready' : ''}`}
        aria-hidden="true"
      />
    </>
  )
}

function IndustryTickerRail({ industries, zh }) {
  const repeated = [...industries, ...industries]

  return (
    <div className="mx-auto mt-7 max-w-5xl overflow-hidden">
      <div className="flex items-center justify-center gap-4 text-center">
        <span className="h-px w-16 bg-white/10" />
        <div className="font-mono text-[11px] uppercase tracking-[0.24em] text-blue-300">
          {zh ? '14+ 个行业' : '14+ industries'}
        </div>
        <span className="h-px w-16 bg-white/10" />
      </div>

      <div className="sol-industry-ticker mt-4">
        <div className="sol-industry-track">
          {repeated.map((industry, index) => (
            <span
              key={`${industry.name}-${index}`}
              className="sol-industry-chip"
              style={{ '--wave-y': `${Math.sin(index * 0.82) * 20}px` }}
            >
              <span>{industry.name}</span>
            </span>
          ))}
        </div>
      </div>
    </div>
  )
}

export default function HeroGallery() {
  const { locale } = useLocale()
  const zh = isZh(locale)
  const images = getGalleryImages(locale)
  const industries = getIndustries(locale)
  return (
    <section id="ch-hero" className="relative mx-auto max-w-6xl overflow-hidden px-5 pb-2 pt-20 text-center sm:px-8 sm:pt-24">
      <div className="pointer-events-none absolute left-1/2 top-20 -z-0 h-[260px] w-[620px] max-w-[92vw] -translate-x-1/2 rounded-full bg-blue-500/15 blur-[130px]" />

      <ShinyText
        text={zh ? '适用场景' : 'USE CASES'}
        speed={7}
        className="font-mono text-[12px] font-600 tracking-[0.34em]"
      />
      <h1 className="mx-auto mt-5 font-display text-[44px] font-800 leading-[1.06] tracking-tight text-ink-900 sm:text-[64px]">
        <BlurText text={zh ? '先问真实的人' : 'Ask real audiences first.'} stagger={0.09} startDelay={0.1} />
      </h1>
      <p className="mx-auto mt-6 max-w-2xl text-[15px] leading-relaxed text-ink-500">
        {zh ? <>将公开社交声音转化为有依据的受访者面板，覆盖 <span className="text-ink-300">14+ 个行业与 7+ 类研究目的</span>。</> : <>Turn public social voices into grounded respondent panels across <span className="text-ink-300">14+ industries and 7+ research motions</span>.</>}
      </p>

      <div className="sol-gallery-shell mx-auto mt-10">
        <div className="pointer-events-none absolute inset-x-0 top-0 z-10 h-24 bg-gradient-to-b from-canvas/80 to-transparent" />
        <div className="pointer-events-none absolute inset-x-0 bottom-0 z-10 h-28 bg-gradient-to-t from-canvas/80 to-transparent" />
        <FilmSpiral images={images} zh={zh} />
      </div>

      <IndustryTickerRail industries={industries} zh={zh} />
    </section>
  )
}
