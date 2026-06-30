import { useEffect, useRef } from 'react'

const DESKTOP_COUNT = 70000
const MOBILE_COUNT = 36000

function rand(seed) {
  let t = seed + 0x6d2b79f5
  return () => {
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function buildHourglass(count, isMobile) {
  const rnd = rand(731)
  const positions = new Float32Array(count * 3)
  const colors = new Float32Array(count * 3)
  const seeds = new Float32Array(count * 4)
  const spreadX = isMobile ? 4.6 : 6.2
  const spreadY = isMobile ? 5.4 : 6.6

  for (let i = 0; i < count; i++) {
    const k = i * 3
    const s = i * 4
    const u = rnd()
    const v = rnd()
    const w = rnd()
    const q = rnd()
    const sign = u < 0.5 ? -1 : 1
    const waistBias = Math.pow(rnd(), 1.8)
    const y = sign * (0.16 + waistBias * spreadY)
    const radius = 0.14 + Math.abs(y) * (0.34 + rnd() * 0.16)
    const angle = v * Math.PI * 2 + y * 0.62
    const shell = Math.pow(w, 0.42)
    const turbulence = (rnd() - 0.5) * 0.85
    const x = Math.cos(angle) * radius * shell + turbulence
    const z = Math.sin(angle) * radius * shell + (rnd() - 0.5) * spreadX * 0.22

    positions[k] = x
    positions[k + 1] = y * 0.46
    positions[k + 2] = z

    seeds[s] = y
    seeds[s + 1] = radius
    seeds[s + 2] = angle
    seeds[s + 3] = q

    const core = Math.max(0, 1 - Math.abs(y) / spreadY)
    const white = 0.58 + core * 0.34 + rnd() * 0.12
    const blue = rnd() < 0.14
    colors[k] = blue ? 0.36 + core * 0.24 : white
    colors[k + 1] = blue ? 0.46 + core * 0.28 : white
    colors[k + 2] = blue ? 1 : Math.min(1, white + 0.08)
  }

  return { positions, colors, seeds }
}

function smoothstep(edge0, edge1, value) {
  const x = Math.min(1, Math.max(0, (value - edge0) / (edge1 - edge0)))
  return x * x * (3 - 2 * x)
}

function makeOvalPoint(rnd, cx, cy, rx, ry) {
  let x = 0
  let y = 0
  for (let tries = 0; tries < 12; tries++) {
    x = (rnd() * 2 - 1) * rx
    y = (rnd() * 2 - 1) * ry
    if ((x * x) / (rx * rx) + (y * y) / (ry * ry) <= 1) break
  }
  const nx = x / rx
  const ny = y / ry
  const z = Math.sqrt(Math.max(0, 1 - nx * nx - ny * ny)) * 0.6
  return [cx + x, cy + y, z]
}

function buildPortraitTarget(count, isMobile) {
  const rnd = rand(1493)
  const targets = new Float32Array(count * 3)
  const headRx = isMobile ? 1.28 : 1.42
  const headRy = isMobile ? 2.02 : 2.24
  const centerY = isMobile ? 0.1 : 0.06

  for (let i = 0; i < count; i++) {
    const k = i * 3
    const r = rnd()
    let x = 0
    let y = 0
    let z = 0

    if (r < 0.08) {
      const side = rnd() < 0.5 ? -1 : 1
      const t = (rnd() - 0.5) * Math.PI * 0.78
      x = side * (headRx * 0.98 + Math.cos(t) * 0.18 + rnd() * 0.09)
      y = centerY - 0.08 + Math.sin(t) * 0.62
      z = 0.08 + rnd() * 0.28
    } else if (r < 0.28) {
      const theta = rnd() * Math.PI * 2
      const jaw = Math.max(0, -Math.sin(theta))
      const rx = headRx * (0.84 + jaw * 0.18)
      const ry = headRy * (0.92 - jaw * 0.1)
      x = Math.cos(theta) * rx + (rnd() - 0.5) * 0.09
      y = centerY + Math.sin(theta) * ry - jaw * 0.12 + (rnd() - 0.5) * 0.08
      z = 0.04 + rnd() * 0.22
    } else if (r < 0.7) {
      ;[x, y, z] = makeOvalPoint(rnd, 0, centerY, headRx * 0.92, headRy * 0.9)
      const cheek = Math.max(0, 1 - Math.abs(y - centerY + 0.35) / 1.1)
      z += cheek * 0.18 + (rnd() - 0.5) * 0.18
    } else if (r < 0.79) {
      const side = rnd() < 0.5 ? -1 : 1
      const a = rnd() * Math.PI
      const top = rnd() < 0.58
      const lid = top ? Math.sin(a) * 0.09 : -Math.sin(a) * 0.045
      const iris = rnd() < 0.18
      x = side * 0.46 + (iris ? (rnd() - 0.5) * 0.09 : Math.cos(a) * 0.24)
      y = centerY + 0.43 + (iris ? (rnd() - 0.5) * 0.045 : lid)
      z = 0.68 + (top ? 0.08 : 0.02) + rnd() * 0.08
    } else if (r < 0.86) {
      const t = rnd()
      const side = rnd() < 0.5 ? -1 : 1
      const bridge = rnd() < 0.72
      x = bridge ? side * (0.035 + Math.sin(t * Math.PI) * 0.055) + (rnd() - 0.5) * 0.035 : side * (0.12 + rnd() * 0.06)
      y = bridge ? centerY + 0.24 - t * 0.74 : centerY - 0.46 + (rnd() - 0.5) * 0.055
      z = bridge ? 0.86 - t * 0.14 + rnd() * 0.07 : 0.78 + rnd() * 0.08
    } else if (r < 0.91) {
      const t = rnd() * Math.PI
      const upper = rnd() < 0.58
      x = Math.cos(t) * (upper ? 0.38 : 0.32) + (rnd() - 0.5) * 0.035
      y = centerY - 0.8 + Math.sin(t) * (upper ? 0.07 : -0.045) + (rnd() - 0.5) * 0.03
      z = 0.72 + rnd() * 0.09
    } else if (r < 0.96) {
      const side = rnd() < 0.5 ? -1 : 1
      const t = rnd()
      x = side * (0.31 + t * 0.39)
      y = centerY + 0.62 + Math.sin(t * Math.PI) * 0.08 + (rnd() - 0.5) * 0.04
      z = 0.64 + rnd() * 0.16
    } else {
      const theta = rnd() * Math.PI * 2
      const radius = 1 + rnd() * 0.72
      x = Math.cos(theta) * headRx * radius
      y = centerY + Math.sin(theta) * headRy * radius * 0.94
      z = (rnd() - 0.5) * 0.6
    }

    targets[k] = x + (rnd() - 0.5) * 0.035
    targets[k + 1] = y + (rnd() - 0.5) * 0.035
    targets[k + 2] = z + (rnd() - 0.5) * 0.09
  }

  return targets
}

export default function ParticleHead({ className = '' }) {
  const hostRef = useRef(null)

  useEffect(() => {
    let mounted = true
    let cleanup = () => {}

    import('three').then((THREE) => {
      if (!mounted || !hostRef.current) return

      const host = hostRef.current
      const isMobile = window.matchMedia('(max-width: 640px)').matches
      const count = isMobile ? MOBILE_COUNT : DESKTOP_COUNT
      const scene = new THREE.Scene()
      const camera = new THREE.PerspectiveCamera(46, 1, 0.1, 100)
      camera.position.set(0, 0, isMobile ? 8.2 : 8.8)

      const renderer = new THREE.WebGLRenderer({ antialias: false, alpha: true, powerPreference: 'high-performance' })
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
      renderer.setClearColor(0x000000, 0)
      host.appendChild(renderer.domElement)

      const field = buildHourglass(count, isMobile)
      const portrait = buildPortraitTarget(count, isMobile)
      const current = new Float32Array(field.positions.length)
      current.set(field.positions)

      const geometry = new THREE.BufferGeometry()
      geometry.setAttribute('position', new THREE.BufferAttribute(current, 3))
      geometry.setAttribute('color', new THREE.BufferAttribute(field.colors, 3))

      const material = new THREE.PointsMaterial({
        size: isMobile ? 0.028 : 0.022,
        sizeAttenuation: true,
        vertexColors: true,
        transparent: true,
        opacity: 0.9,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })

      const points = new THREE.Points(geometry, material)
      points.rotation.z = -0.09
      scene.add(points)

      const pointer = { x: 0, y: 0 }
      const onPointer = (event) => {
        const rect = host.getBoundingClientRect()
        pointer.x = ((event.clientX - rect.left) / rect.width - 0.5) * 0.55
        pointer.y = ((event.clientY - rect.top) / rect.height - 0.5) * 0.34
      }

      const resize = () => {
        const rect = host.getBoundingClientRect()
        renderer.setSize(rect.width, rect.height, false)
        camera.aspect = rect.width / Math.max(rect.height, 1)
        camera.updateProjectionMatrix()
      }

      let raf = 0
      const started = performance.now()
      const animate = (now = performance.now()) => {
        const t = (now - started) / 1000
        const morph = smoothstep(2.1, 8.8, t)
        const orbit = (1 - morph) * 1.15
        for (let i = 0; i < count; i++) {
          const k = i * 3
          const s = i * 4
          const baseY = field.seeds[s]
          const radius = field.seeds[s + 1]
          const baseAngle = field.seeds[s + 2]
          const phase = field.seeds[s + 3]
          const twist = t * (0.16 + phase * 0.08) + baseY * 0.38
          const pulse = 1 + Math.sin(t * 0.9 + phase * 6.28 + baseY * 0.7) * 0.035
          const angle = baseAngle + twist
          const shell = 0.72 + phase * 0.52
          const drift = Math.sin(t * 0.32 + phase * 11.7) * 0.12
          const flight = Math.sin(morph * Math.PI) * (0.42 + phase * 0.38)
          const faceBreath = Math.sin(t * 0.72 + phase * 8.2) * 0.018

          const hx = Math.cos(angle) * radius * shell * pulse + drift
          const hy = baseY * 0.46 + Math.sin(t * 0.45 + phase * 9.1) * 0.035
          const hz = Math.sin(angle) * radius * shell * pulse + Math.cos(t * 0.27 + phase * 8.4) * 0.16
          const px = portrait[k] + Math.sin(t * 0.58 + phase * 12.4) * faceBreath
          const py = portrait[k + 1] + Math.cos(t * 0.5 + phase * 10.6) * faceBreath
          const pz = portrait[k + 2] + Math.sin(t * 0.66 + phase * 7.7) * faceBreath
          const spiralX = Math.cos(angle + t * 0.32) * flight * orbit
          const spiralZ = Math.sin(angle + t * 0.32) * flight * orbit

          current[k] = hx * (1 - morph) + px * morph + spiralX
          current[k + 1] = hy * (1 - morph) + py * morph + Math.sin(t * 0.4 + phase * 9.5) * flight * 0.16
          current[k + 2] = hz * (1 - morph) + pz * morph + spiralZ
        }

        geometry.attributes.position.needsUpdate = true
        const targetY = pointer.x + Math.sin(t * 0.12) * (0.12 - morph * 0.07) - morph * 0.1
        const targetX = -pointer.y + Math.sin(t * 0.16) * (0.05 - morph * 0.025)
        points.rotation.y += (targetY - points.rotation.y) * 0.035
        points.rotation.x += (targetX - points.rotation.x) * 0.03
        points.rotation.z = -0.09 * (1 - morph) + Math.sin(t * 0.1) * 0.025
        renderer.render(scene, camera)
        raf = requestAnimationFrame(animate)
      }

      resize()
      host.addEventListener('pointermove', onPointer)
      window.addEventListener('resize', resize)
      raf = requestAnimationFrame(animate)

      cleanup = () => {
        cancelAnimationFrame(raf)
        host.removeEventListener('pointermove', onPointer)
        window.removeEventListener('resize', resize)
        geometry.dispose()
        material.dispose()
        renderer.dispose()
        renderer.domElement.remove()
      }
    })

    return () => {
      mounted = false
      cleanup()
    }
  }, [])

  return (
    <div
      className={`relative overflow-visible ${className}`}
      style={{
        WebkitMaskImage: 'radial-gradient(ellipse at center, #000 58%, rgba(0,0,0,0.86) 68%, transparent 86%)',
        maskImage: 'radial-gradient(ellipse at center, #000 58%, rgba(0,0,0,0.86) 68%, transparent 86%)',
      }}
    >
      <div ref={hostRef} className="relative h-[520px] w-full sm:h-[640px]" aria-label="Three.js particle vortex field" />
    </div>
  )
}
