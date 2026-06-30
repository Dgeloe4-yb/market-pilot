import { useEffect, useRef } from 'react'

const COUNT = 30000

function rand(seed) {
  let t = seed + 0x6d2b79f5
  return () => {
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function put(a, i, x, y, z) {
  const k = i * 3
  a[k] = x
  a[k + 1] = y
  a[k + 2] = z
}

function kochSegments(iter = 4) {
  let segs = [
    [-1.7, -0.95, 1.7, -0.95],
    [1.7, -0.95, 0, 1.72],
    [0, 1.72, -1.7, -0.95],
  ]
  for (let n = 0; n < iter; n++) {
    const next = []
    for (const [x1, y1, x2, y2] of segs) {
      const dx = (x2 - x1) / 3
      const dy = (y2 - y1) / 3
      const ax = x1 + dx
      const ay = y1 + dy
      const bx = x1 + dx * 2
      const by = y1 + dy * 2
      const px = ax + dx * 0.5 - dy * 0.866
      const py = ay + dy * 0.5 + dx * 0.866
      next.push([x1, y1, ax, ay], [ax, ay, px, py], [px, py, bx, by], [bx, by, x2, y2])
    }
    segs = next
  }
  return segs
}

function buildStages() {
  const rnd = rand(42)
  const stages = {
    galaxy: new Float32Array(COUNT * 3),
    koch: new Float32Array(COUNT * 3),
    heart: new Float32Array(COUNT * 3),
    butterfly: new Float32Array(COUNT * 3),
    spiral: new Float32Array(COUNT * 3),
    catenary: new Float32Array(COUNT * 3),
    lemniscate: new Float32Array(COUNT * 3),
    rose: new Float32Array(COUNT * 3),
    head: new Float32Array(COUNT * 3),
    colors: new Float32Array(COUNT * 3),
  }
  const koch = kochSegments()

  for (let i = 0; i < COUNT; i++) {
    const r0 = rnd()
    const r1 = rnd()
    const r2 = rnd()
    const r3 = rnd()
    const r4 = rnd()

    const gr = Math.sqrt(r0) * 3.25
    const ga = r1 * Math.PI * 14 + gr * 1.45
    put(stages.galaxy, i, Math.cos(ga) * gr, (r2 - 0.5) * 0.95, Math.sin(ga) * gr)

    const s = koch[Math.floor(r0 * koch.length) % koch.length]
    const kt = r1
    put(stages.koch, i, s[0] + (s[2] - s[0]) * kt, s[1] + (s[3] - s[1]) * kt, (r2 - 0.5) * 1.2)

    const ht = r0 * Math.PI * 2
    const hx = (16 * Math.sin(ht) ** 3) / 8.8
    const hy = (13 * Math.cos(ht) - 5 * Math.cos(2 * ht) - 2 * Math.cos(3 * ht) - Math.cos(4 * ht)) / 9.2
    put(stages.heart, i, hx, hy - 0.2, (r1 - 0.5) * 0.9)

    const bt = r0 * Math.PI * 18
    const br = Math.exp(Math.sin(bt)) - 2 * Math.cos(4 * bt) + Math.sin((2 * bt - Math.PI) / 24) ** 5
    put(stages.butterfly, i, Math.sin(bt) * br * 0.58, Math.cos(bt) * br * 0.58, (r1 - 0.5) * 1.35)

    const st = r0 * Math.PI * 18
    const sr = 0.08 * st
    put(stages.spiral, i, Math.cos(st) * sr, (r1 - 0.5) * 1.6, Math.sin(st) * sr)

    const cx = (r0 - 0.5) * 3.8
    const cy = (Math.cosh(cx * 0.95) - 1.9) * 0.62
    put(stages.catenary, i, cx, cy + (r1 - 0.5) * 0.35, (r2 - 0.5) * 1.75)

    const lt = r0 * Math.PI * 2
    const denom = 1 + Math.sin(lt) ** 2
    put(stages.lemniscate, i, (1.95 * Math.cos(lt)) / denom, (1.95 * Math.sin(lt) * Math.cos(lt)) / denom, (r1 - 0.5) * 1.1)

    const rt = r0 * Math.PI * 10
    const rr = 1.75 * Math.cos(3 * rt)
    put(stages.rose, i, Math.cos(rt) * rr, Math.sin(rt) * rr, (r1 - 0.5) * 1.2)

    let x
    let y
    let z
    const feature = i % 12
    if (feature === 0 || feature === 1) {
      const side = feature === 0 ? -1 : 1
      const a = r0 * Math.PI * 2
      x = side * 0.42 + Math.cos(a) * 0.18 * Math.sqrt(r1)
      y = 0.24 + Math.sin(a) * 0.075 * Math.sqrt(r1)
      z = 0.76 + (r2 - 0.5) * 0.045
    } else if (feature === 2) {
      const t = r0
      x = (r1 - 0.5) * 0.08
      y = 0.18 - t * 0.48
      z = 0.84 - Math.abs(t - 0.52) * 0.22
    } else if (feature === 3) {
      const t = (r0 - 0.5) * 1.15
      x = t * 0.58
      y = -0.48 - Math.abs(t) * 0.08
      z = 0.74 + (r1 - 0.5) * 0.05
    } else {
      const u = r0 * Math.PI * 2
      const v = Math.acos(2 * r1 - 1)
      const sx = Math.sin(v) * Math.cos(u)
      const sy = Math.cos(v)
      const sz = Math.sin(v) * Math.sin(u)
      const jaw = Math.max(0, -sy)
      x = sx * (0.88 - jaw * 0.24)
      y = sy * 1.28 - jaw * 0.18
      z = sz * 0.64 + 0.18
      if (z < -0.44) z *= 0.72
    }
    put(stages.head, i, x * 1.05, y, z)

    const featureGlow = feature < 4
    stages.colors[i * 3] = featureGlow ? 0.72 + r3 * 0.12 : 0.22 + r3 * 0.08
    stages.colors[i * 3 + 1] = featureGlow ? 0.82 + r4 * 0.1 : 0.3 + r4 * 0.08
    stages.colors[i * 3 + 2] = featureGlow ? 1 : 0.88
  }

  return stages
}

function smooth(t) {
  return t * t * (3 - 2 * t)
}

export default function ParticleHead({ className = '' }) {
  const hostRef = useRef(null)

  useEffect(() => {
    let mounted = true
    let cleanup = () => {}

    import('three').then((THREE) => {
      if (!mounted || !hostRef.current) return

      const host = hostRef.current
      const scene = new THREE.Scene()
      const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100)
      camera.position.set(0, 0.04, 4.25)

      const renderer = new THREE.WebGLRenderer({ antialias: false, alpha: true, powerPreference: 'high-performance' })
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
      renderer.setClearColor(0x000000, 0)
      host.appendChild(renderer.domElement)

      const stages = buildStages()
      const names = ['galaxy', 'koch', 'heart', 'butterfly', 'spiral', 'catenary', 'lemniscate', 'rose', 'head']
      const current = new Float32Array(COUNT * 3)
      current.set(stages.head)

      const geometry = new THREE.BufferGeometry()
      geometry.setAttribute('position', new THREE.BufferAttribute(current, 3))
      geometry.setAttribute('color', new THREE.BufferAttribute(stages.colors, 3))

      const material = new THREE.PointsMaterial({
        size: 0.038,
        sizeAttenuation: true,
        vertexColors: true,
        transparent: true,
        opacity: 0.92,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
      const points = new THREE.Points(geometry, material)
      scene.add(points)

      const halo = new THREE.PointLight(0x7882e6, 1.2, 7)
      halo.position.set(0, 1.2, 3)
      scene.add(halo)

      const pointer = { x: 0, y: 0 }
      const onPointer = (event) => {
        const rect = host.getBoundingClientRect()
        pointer.x = ((event.clientX - rect.left) / rect.width - 0.5) * 0.42
        pointer.y = ((event.clientY - rect.top) / rect.height - 0.5) * 0.24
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
        const time = (now - started) / 1000
        const stageTime = 3.8
        const cycle = names.length * stageTime + 8
        const local = time % cycle
        const last = local >= names.length * stageTime
        const idx = last ? names.length - 1 : Math.min(Math.floor(local / stageTime), names.length - 1)
        const next = Math.min(idx + 1, names.length - 1)
        const t = last ? 1 : smooth((local % stageTime) / stageTime)
        const headBias = Math.min(0.92 + time * 0.01, 0.98)
        const a = stages[names[idx]] || stages.head
        const b = stages[names[next]] || stages.head
        const h = stages.head

        for (let i = 0; i < current.length; i += 3) {
          const x = a[i] + (b[i] - a[i]) * t
          const y = a[i + 1] + (b[i + 1] - a[i + 1]) * t
          const z = a[i + 2] + (b[i + 2] - a[i + 2]) * t
          current[i] = x + (h[i] - x) * headBias
          current[i + 1] = y + (h[i + 1] - y) * headBias
          current[i + 2] = z + (h[i + 2] - z) * headBias
        }

        geometry.attributes.position.needsUpdate = true
        points.rotation.y += (pointer.x + Math.sin(time * 0.18) * 0.18 - points.rotation.y) * 0.035
        points.rotation.x += (-pointer.y + Math.sin(time * 0.13) * 0.08 - points.rotation.x) * 0.035
        points.rotation.z = Math.sin(time * 0.11) * 0.04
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
    <div className={`relative overflow-hidden rounded-[32px] border border-white/12 bg-white/[0.035] shadow-[0_35px_120px_-70px_rgba(94,106,210,0.9)] ${className}`}>
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_50%_42%,rgba(120,130,230,0.22),transparent_36%),radial-gradient(circle_at_50%_70%,rgba(255,255,255,0.08),transparent_30%)]" />
      <div className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-blue-300/55 to-transparent" />
      <div ref={hostRef} className="relative h-[520px] w-full sm:h-[640px]" aria-label="Three.js 30000 particle morphing human head" />
    </div>
  )
}
