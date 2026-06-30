import { useEffect, useRef } from 'react'
import BlurText from '../components/BlurText.jsx'
import ShinyText from '../components/ShinyText.jsx'
import { GALLERY_IMAGES, INDUSTRIES } from './data.js'

/* 招牌区 —— 编辑式开场 + Three.js 弯曲胶片廊。
   参考视频里的核心机制：图片切成 segments 生成弧面 BufferGeometry，再编组成一条旋转 spiral。
   图片素材只走 GALLERY_IMAGES，后续替换照片不需要动渲染逻辑。 */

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

function FilmSpiral({ images }) {
  const hostRef = useRef(null)

  useEffect(() => {
    const host = hostRef.current
    if (!host) return undefined

    let cleanup = null
    let cancelled = false

    import('three').then((THREE) => {
      if (cancelled || !host.isConnected) return

      const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
      const scene = new THREE.Scene()
      const camera = new THREE.PerspectiveCamera(34, 1, 0.1, 100)
      camera.position.set(0, 0.2, 10.4)

      const renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: 'high-performance',
      })
      renderer.setClearColor(0x000000, 0)
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.8))
      renderer.outputColorSpace = THREE.SRGBColorSpace
      host.appendChild(renderer.domElement)

      const spiral = new THREE.Group()
      spiral.rotation.x = -0.08
      scene.add(spiral)

      const loader = new THREE.TextureLoader()
      const geometry = createCurvedGeometry(
        THREE,
        CONFIG.imageWidth,
        CONFIG.imageHeight,
        CONFIG.curveRadius,
        CONFIG.curveArc,
        CONFIG.curveSegments,
      )
      const targetAspect = CONFIG.imageWidth / CONFIG.imageHeight
      const materials = []
      const tileGroups = []
      const centerOffset = ((CONFIG.count - 1) * CONFIG.yStep) / 2

      for (let i = 0; i < CONFIG.count; i += 1) {
        const item = images[i % images.length]
        const texture = loader.load(item.src, (loadedTexture) => {
          loadedTexture.colorSpace = THREE.SRGBColorSpace
          loadedTexture.anisotropy = renderer.capabilities.getMaxAnisotropy()
          fitTexture(loadedTexture, targetAspect)
          loadedTexture.needsUpdate = true
        })
        texture.colorSpace = THREE.SRGBColorSpace

        const material = new THREE.MeshBasicMaterial({
          map: texture,
          color: 0xd8dcff,
          transparent: true,
          opacity: 0.96,
          side: THREE.DoubleSide,
        })
        materials.push(material)

        const mesh = new THREE.Mesh(geometry, material)
        mesh.position.z = CONFIG.helixRadius

        const tile = new THREE.Group()
        tile.rotation.y = i * CONFIG.angleStep
        tile.position.y = i * CONFIG.yStep - centerOffset
        tile.add(mesh)
        spiral.add(tile)
        tileGroups.push(tile)
      }

      let width = 0
      let scrollProgress = 0
      let spin = 0
      let smoothX = 0
      let smoothY = 0
      const pointer = { x: 0, y: 0 }

      function resize() {
        const box = host.getBoundingClientRect()
        width = Math.max(1, box.width)
        const height = Math.max(1, box.height)
        renderer.setSize(width, height, false)
        camera.aspect = width / height
        camera.position.z = width < 640 ? 12.2 : 10.4
        camera.fov = width < 640 ? 42 : 35
        camera.updateProjectionMatrix()
      }

      function updateScrollProgress() {
        const box = host.getBoundingClientRect()
        const viewport = window.innerHeight || 1
        scrollProgress = clamp((viewport - box.top) / (viewport + box.height), 0, 1)
      }

      function handlePointerMove(event) {
        const box = host.getBoundingClientRect()
        pointer.x = ((event.clientX - box.left) / box.width - 0.5) * 2
        pointer.y = ((event.clientY - box.top) / box.height - 0.5) * 2
      }

      function handlePointerLeave() {
        pointer.x = 0
        pointer.y = 0
      }

      const observer = new ResizeObserver(resize)
      observer.observe(host)
      window.addEventListener('scroll', updateScrollProgress, { passive: true })
      window.addEventListener('resize', resize)
      host.addEventListener('pointermove', handlePointerMove)
      host.addEventListener('pointerleave', handlePointerLeave)
      resize()
      updateScrollProgress()

      let frameId = 0
      function animate() {
        smoothX = lerp(smoothX, pointer.x, 0.06)
        smoothY = lerp(smoothY, pointer.y, 0.06)

        if (!reducedMotion) spin += CONFIG.autoSpeed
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
        frameId = window.requestAnimationFrame(animate)
      }
      animate()

      cleanup = () => {
        window.cancelAnimationFrame(frameId)
        observer.disconnect()
        window.removeEventListener('scroll', updateScrollProgress)
        window.removeEventListener('resize', resize)
        host.removeEventListener('pointermove', handlePointerMove)
        host.removeEventListener('pointerleave', handlePointerLeave)
        geometry.dispose()
        materials.forEach((material) => {
          material.map?.dispose()
          material.dispose()
        })
        renderer.dispose()
        renderer.domElement.remove()
      }
    })

    return () => {
      cancelled = true
      cleanup?.()
    }
  }, [images])

  return <div ref={hostRef} className="sol-webgl-stage" aria-hidden="true" />
}

function IndustryTickerRail() {
  const repeated = [...INDUSTRIES, ...INDUSTRIES]

  return (
    <div className="mx-auto mt-7 max-w-5xl overflow-hidden">
      <div className="flex items-center justify-center gap-4 text-center">
        <span className="h-px w-16 bg-white/10" />
        <div className="font-mono text-[11px] uppercase tracking-[0.24em] text-blue-300">
          14 industries
        </div>
        <span className="h-px w-16 bg-white/10" />
      </div>

      <div className="sol-industry-ticker mt-4">
        <div className="sol-industry-track">
          {repeated.map((industry, idx) => (
            <button
              key={`${industry.name}-${idx}`}
              type="button"
              className="sol-industry-chip"
              style={{ '--wave-y': `${Math.sin(idx * 0.82) * 10}px` }}
            >
              <span>{industry.name}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}

export default function HeroGallery() {
  return (
    <section id="ch-hero" className="relative mx-auto max-w-6xl overflow-hidden px-5 pb-10 pt-20 text-center sm:px-8 sm:pt-24">
      <div className="pointer-events-none absolute left-1/2 top-20 -z-0 h-[260px] w-[620px] max-w-[92vw] -translate-x-1/2 rounded-full bg-blue-500/15 blur-[130px]" />

      <ShinyText
        text="USE CASES · 适用场景"
        speed={7}
        className="font-mono text-[12px] font-600 tracking-[0.34em]"
      />
      <h1 className="mx-auto mt-5 font-display text-[44px] font-800 leading-[1.06] tracking-tight text-ink-900 sm:text-[64px]">
        <BlurText text="先问真实的人" stagger={0.09} startDelay={0.1} />
      </h1>
      <p className="mx-auto mt-6 max-w-2xl text-[15px] leading-relaxed text-ink-500">
        从美妆到汽车 —— <span className="text-ink-300">14 个行业、7 类研究目的</span>，
        每一群真实人群，都能成为你的仿真受众。
      </p>

      <div className="sol-gallery-shell mx-auto mt-10">
        <div className="pointer-events-none absolute inset-x-0 top-0 z-10 h-24 bg-gradient-to-b from-canvas/80 to-transparent" />
        <div className="pointer-events-none absolute inset-x-0 bottom-0 z-10 h-28 bg-gradient-to-t from-canvas/80 to-transparent" />
        <div className="pointer-events-none absolute left-5 top-5 z-20 hidden text-left font-mono text-[10px] uppercase tracking-[0.22em] text-ink-400 sm:block">
          scroll driven<br />curved film
        </div>
        <div className="pointer-events-none absolute bottom-5 right-5 z-20 hidden text-right font-mono text-[10px] uppercase tracking-[0.22em] text-ink-400 sm:block">
          demo images<br />replace anytime
        </div>
        <FilmSpiral images={GALLERY_IMAGES} />
      </div>

      <div className="mt-3 text-[12px] text-ink-400">
        3D 场景画廊 · 演示图示，可替换为你的正式行业照片
      </div>

      <IndustryTickerRail />
    </section>
  )
}
