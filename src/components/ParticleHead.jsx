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

          current[k] = Math.cos(angle) * radius * shell * pulse + drift
          current[k + 1] = baseY * 0.46 + Math.sin(t * 0.45 + phase * 9.1) * 0.035
          current[k + 2] = Math.sin(angle) * radius * shell * pulse + Math.cos(t * 0.27 + phase * 8.4) * 0.16
        }

        geometry.attributes.position.needsUpdate = true
        points.rotation.y += (pointer.x + Math.sin(t * 0.12) * 0.12 - points.rotation.y) * 0.035
        points.rotation.x += (-pointer.y + Math.sin(t * 0.16) * 0.05 - points.rotation.x) * 0.03
        points.rotation.z = -0.09 + Math.sin(t * 0.1) * 0.035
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
    <div className={`relative overflow-hidden rounded-[32px] border border-white/10 bg-black shadow-[0_35px_120px_-70px_rgba(94,106,210,0.9)] ${className}`}>
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_49%_50%,rgba(244,245,247,0.16),transparent_18%),radial-gradient(circle_at_48%_50%,rgba(120,130,230,0.22),transparent_36%)]" />
      <div className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-blue-300/45 to-transparent" />
      <div ref={hostRef} className="relative h-[520px] w-full sm:h-[640px]" aria-label="Three.js particle vortex field" />
    </div>
  )
}
