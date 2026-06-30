import { useEffect, useRef } from 'react'
import faceGuideUrl from '../assets/particle-face-guide-mask.png'
import headModelUrl from '../assets/particle-face-head-model.glb?url'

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

  let cx = 0
  let cy = 0
  let cz = 0
  for (let i = 0; i < count; i++) {
    const k = i * 3
    cx += positions[k]
    cy += positions[k + 1]
    cz += positions[k + 2]
  }
  cx /= count
  cy /= count
  cz /= count
  for (let i = 0; i < count; i++) {
    const k = i * 3
    positions[k] -= cx
    positions[k + 1] -= cy
    positions[k + 2] -= cz
  }

  return { positions, colors, seeds }
}

function smoothstep(edge0, edge1, value) {
  const x = Math.min(1, Math.max(0, (value - edge0) / (edge1 - edge0)))
  return x * x * (3 - 2 * x)
}

function loadFaceMap(url, isMobile) {
  return new Promise((resolve) => {
    const image = new Image()
    image.onload = () => {
      const size = 220
      const canvas = document.createElement('canvas')
      const context = canvas.getContext('2d', { willReadFrequently: true })
      canvas.width = size
      canvas.height = size
      context.drawImage(image, 0, 0, size, size)
      const { data } = context.getImageData(0, 0, size, size)
      const rawPoints = []

      for (let y = 5; y < size - 5; y += 1) {
        for (let x = 5; x < size - 5; x += 1) {
          const index = (y * size + x) * 4
          const brightness = ((data[index] + data[index + 1] + data[index + 2]) / 765) * (data[index + 3] / 255)
          if (brightness < 0.2) continue
          const keep = brightness > 0.42 || ((x + y * 7) % 4 === 0 && brightness > 0.28)
          if (!keep) continue
          rawPoints.push([x / size - 0.5, 0.5 - y / size, brightness])
        }
      }

      if (rawPoints.length < 800) {
        resolve(null)
        return
      }

      let minX = Infinity
      let maxX = -Infinity
      let minY = Infinity
      let maxY = -Infinity
      rawPoints.forEach(([x, y, brightness]) => {
        if (brightness < 0.14) return
        minX = Math.min(minX, x)
        maxX = Math.max(maxX, x)
        minY = Math.min(minY, y)
        maxY = Math.max(maxY, y)
      })

      const centerX = (minX + maxX) / 2
      const centerY = (minY + maxY) / 2
      const height = Math.max(0.1, maxY - minY)
      const scale = (isMobile ? 3.42 : 4.02) / height
      const points = rawPoints.map(([x, y, brightness]) => {
        const px = (x - centerX) * scale
        const py = (y - centerY) * scale - (isMobile ? 0.04 : 0.02)
        const centerFalloff = Math.max(0, 1 - Math.hypot(px / 1.8, py / 2.1))
        return [px, py, 0.18 + centerFalloff * 0.56 + brightness * 0.18, brightness]
      })

      resolve(points.length > 800 ? points : null)
    }
    image.onerror = () => resolve(null)
    image.src = url
  })
}

function pickTriangle(cumulativeAreas, totalArea, rnd) {
  const target = rnd() * totalArea
  let lo = 0
  let hi = cumulativeAreas.length - 1
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (cumulativeAreas[mid] < target) lo = mid + 1
    else hi = mid
  }
  return lo
}

async function loadModelPortrait(THREE, count, isMobile, guideMap) {
  const { GLTFLoader } = await import('three/examples/jsm/loaders/GLTFLoader.js')
  const loader = new GLTFLoader()
  const gltf = await loader.loadAsync(headModelUrl)
  const triangles = []
  const cumulativeAreas = []
  const bounds = new THREE.Box3()
  const a = new THREE.Vector3()
  const b = new THREE.Vector3()
  const c = new THREE.Vector3()
  const ab = new THREE.Vector3()
  const ac = new THREE.Vector3()
  const normal = new THREE.Vector3()
  let totalArea = 0

  gltf.scene.updateMatrixWorld(true)
  gltf.scene.traverse((object) => {
    if (!object.isMesh || !object.geometry?.attributes?.position) return
    const geometry = object.geometry
    const position = geometry.attributes.position
    const index = geometry.index
    const triangleCount = index ? index.count / 3 : position.count / 3

    for (let i = 0; i < triangleCount; i++) {
      const ia = index ? index.getX(i * 3) : i * 3
      const ib = index ? index.getX(i * 3 + 1) : i * 3 + 1
      const ic = index ? index.getX(i * 3 + 2) : i * 3 + 2
      a.fromBufferAttribute(position, ia).applyMatrix4(object.matrixWorld)
      b.fromBufferAttribute(position, ib).applyMatrix4(object.matrixWorld)
      c.fromBufferAttribute(position, ic).applyMatrix4(object.matrixWorld)
      ab.subVectors(b, a)
      ac.subVectors(c, a)
      const area = normal.crossVectors(ab, ac).length() * 0.5
      if (!Number.isFinite(area) || area <= 0.000001) continue
      bounds.expandByPoint(a)
      bounds.expandByPoint(b)
      bounds.expandByPoint(c)
      totalArea += area
      cumulativeAreas.push(totalArea)
      triangles.push({
        a: a.clone(),
        b: b.clone(),
        c: c.clone(),
        normal: normal.clone().normalize(),
      })
    }
  })

  if (!triangles.length || !Number.isFinite(totalArea)) return null

  const rnd = rand(3917)
  const center = bounds.getCenter(new THREE.Vector3())
  const size = bounds.getSize(new THREE.Vector3())
  const modelHeight = Math.max(size.y, 0.001)
  const scale = (isMobile ? 3.45 : 4.05) / modelHeight
  const targets = new Float32Array(count * 3)
  const colors = new Float32Array(count * 3)
  const sampled = []
  const point = new THREE.Vector3()
  let cx = 0
  let cy = 0
  let cz = 0

  for (let i = 0; i < count; i++) {
    const k = i * 3
    const guide = guideMap && rnd() < 0.08 ? guideMap[Math.floor(rnd() * guideMap.length)] : null
    let x
    let y
    let z
    let glow

    if (guide) {
      x = guide[0] + (rnd() - 0.5) * 0.018
      y = guide[1] + (rnd() - 0.5) * 0.018
      z = 0.72 + guide[3] * 0.28 + (rnd() - 0.5) * 0.08
      glow = 0.42 + guide[3] * 0.36 + rnd() * 0.05
    } else {
      const triangle = triangles[pickTriangle(cumulativeAreas, totalArea, rnd)]
      let u = rnd()
      let v = rnd()
      if (u + v > 1) {
        u = 1 - u
        v = 1 - v
      }
      point
        .copy(triangle.a)
        .addScaledVector(ab.subVectors(triangle.b, triangle.a), u)
        .addScaledVector(ac.subVectors(triangle.c, triangle.a), v)
        .sub(center)
        .multiplyScalar(scale)

      x = point.x
      y = point.y - (isMobile ? 0.02 : 0.04)
      z = point.z * 0.82
      const front = Math.max(0, triangle.normal.z * 0.5 + 0.5)
      const rim = Math.min(1, Math.abs(x) / 1.25)
      glow = 0.32 + front * 0.3 + rim * 0.16 + rnd() * 0.08
    }

    targets[k] = x
    targets[k + 1] = y
    targets[k + 2] = z
    cx += x
    cy += y
    cz += z
    colors[k] = glow
    colors[k + 1] = Math.min(1, glow + 0.03)
    colors[k + 2] = Math.min(1, glow + 0.09)

    if (i % 18 === 0) sampled.push([x, y, z, glow])
  }

  cx /= count
  cy /= count
  cz /= count
  for (let i = 0; i < count; i++) {
    const k = i * 3
    targets[k] -= cx
    targets[k + 1] -= cy
    targets[k + 2] -= cz
  }
  sampled.forEach((sample) => {
    sample[0] -= cx
    sample[1] -= cy
    sample[2] -= cz
  })

  const lineSegments = []
  for (let i = 0; i < 1600; i++) {
    const source = sampled[Math.floor(rnd() * sampled.length)]
    let nearest = null
    let best = Infinity
    for (let tries = 0; tries < 24; tries++) {
      const other = sampled[Math.floor(rnd() * sampled.length)]
      const distance = Math.hypot(source[0] - other[0], source[1] - other[1], (source[2] - other[2]) * 0.35)
      if (distance > 0.045 && distance < best && distance < 0.22) {
        nearest = other
        best = distance
      }
    }
    if (nearest) {
      lineSegments.push(source, nearest)
    }
  }

  const lines = new Float32Array(lineSegments.length * 3)
  lineSegments.forEach((segment, index) => {
    lines[index * 3] = segment[0]
    lines[index * 3 + 1] = segment[1]
    lines[index * 3 + 2] = segment[2]
  })

  return { targets, colors, lines }
}

function faceWidthAt(y, headRx, headRy, centerY) {
  const yn = (y - centerY) / headRy
  const dome = Math.pow(Math.max(0, 1 - yn * yn), 0.42)
  const chinNarrowing = 0.62 + smoothstep(-0.72, 0.24, yn) * 0.38
  const templeNarrowing = 1 - smoothstep(0.62, 1, yn) * 0.18
  return headRx * dome * chinNarrowing * templeNarrowing
}

function surfacePoint(rnd, headRx, headRy, centerY) {
  const y = centerY - headRy * 0.88 + rnd() * headRy * 1.78
  const width = faceWidthAt(y, headRx, headRy, centerY)
  const x = (rnd() * 2 - 1) * width * Math.pow(rnd(), 0.18)
  const nx = width > 0 ? x / width : 0
  const yn = (y - centerY) / headRy
  const dome = Math.sqrt(Math.max(0, 1 - nx * nx * 0.82 - yn * yn * 0.72))
  const cheek = Math.max(0, 1 - Math.abs(y - (centerY - 0.35)) / 0.9) * (1 - Math.abs(nx))
  return [x, y, dome * 0.62 + cheek * 0.12 + (rnd() - 0.5) * 0.12]
}

function contourPoint(rnd, headRx, headRy, centerY) {
  const theta = rnd() * Math.PI * 2
  const y = centerY + Math.cos(theta) * headRy * (theta > Math.PI * 0.82 && theta < Math.PI * 1.18 ? 0.9 : 1)
  const side = Math.sin(theta) < 0 ? -1 : 1
  const width = faceWidthAt(y, headRx, headRy, centerY)
  const jaw = Math.max(0, -Math.cos(theta))
  const x = side * width * (0.96 + rnd() * 0.08) + (rnd() - 0.5) * 0.035
  return [x, y - jaw * 0.1 + (rnd() - 0.5) * 0.035, 0.16 + rnd() * 0.18]
}

function featurePoint(rnd, headRx, headRy, centerY) {
  const r = rnd()
  if (r < 0.34) {
    const side = rnd() < 0.5 ? -1 : 1
    const a = rnd() * Math.PI
    const upper = rnd() < 0.62
    const iris = rnd() < 0.16
    return [
      side * 0.47 + (iris ? (rnd() - 0.5) * 0.08 : Math.cos(a) * 0.28),
      centerY + 0.4 + (iris ? (rnd() - 0.5) * 0.035 : Math.sin(a) * (upper ? 0.1 : -0.048)),
      0.78 + rnd() * 0.12,
    ]
  }
  if (r < 0.52) {
    const side = rnd() < 0.5 ? -1 : 1
    const t = rnd()
    return [
      side * (0.3 + t * 0.42),
      centerY + 0.62 + Math.sin(t * Math.PI) * 0.1 + (rnd() - 0.5) * 0.035,
      0.68 + rnd() * 0.13,
    ]
  }
  if (r < 0.75) {
    const t = rnd()
    const bridge = rnd() < 0.7
    const side = rnd() < 0.5 ? -1 : 1
    return [
      bridge ? side * (0.035 + Math.sin(t * Math.PI) * 0.055) + (rnd() - 0.5) * 0.025 : side * (0.11 + rnd() * 0.08),
      bridge ? centerY + 0.25 - t * 0.72 : centerY - 0.42 + (rnd() - 0.5) * 0.055,
      bridge ? 0.88 - t * 0.12 + rnd() * 0.06 : 0.8 + rnd() * 0.09,
    ]
  }
  const t = rnd() * Math.PI
  const upper = rnd() < 0.58
  return [
    Math.cos(t) * (upper ? 0.4 : 0.34) + (rnd() - 0.5) * 0.025,
    centerY - 0.78 + Math.sin(t) * (upper ? 0.065 : -0.045) + (rnd() - 0.5) * 0.025,
    0.74 + rnd() * 0.08,
  ]
}

function buildPortraitTarget(count, isMobile, faceMap) {
  const rnd = rand(1493)
  const targets = new Float32Array(count * 3)
  const colors = new Float32Array(count * 3)
  const headRx = isMobile ? 1.12 : 1.24
  const headRy = isMobile ? 1.9 : 2.08
  const centerY = isMobile ? -0.04 : -0.1

  for (let i = 0; i < count; i++) {
    const k = i * 3
    const r = rnd()
    let point
    let glow = 0.72

    if (faceMap && r < 0.96) {
      const source = faceMap[Math.floor(rnd() * faceMap.length)]
      const scatter = Math.pow(rnd(), 2.2) * (source[3] > 0.62 ? 0.018 : 0.035)
      point = [
        source[0] + (rnd() - 0.5) * scatter,
        source[1] + (rnd() - 0.5) * scatter,
        source[2] + (rnd() - 0.5) * 0.05,
      ]
      glow = 0.32 + source[3] * 0.72
    } else if (r < 0.2) {
      point = contourPoint(rnd, headRx, headRy, centerY)
      glow = 0.96
    } else if (r < 0.32) {
      const side = rnd() < 0.5 ? -1 : 1
      const t = rnd() * Math.PI * 2
      point = [
        side * (headRx * 0.88 + Math.cos(t) * 0.14) + (rnd() - 0.5) * 0.035,
        centerY + Math.sin(t) * 0.48 - 0.03,
        0.24 + rnd() * 0.18,
      ]
      glow = 0.9
    } else if (r < 0.48) {
      point = featurePoint(rnd, headRx, headRy, centerY)
      glow = 1
    } else if (r < 0.93) {
      point = surfacePoint(rnd, headRx, headRy, centerY)
      glow = 0.62 + rnd() * 0.16
    } else {
      const theta = rnd() * Math.PI * 2
      const radius = 1.05 + rnd() * 0.72
      point = [
        Math.cos(theta) * headRx * radius,
        centerY + Math.sin(theta) * headRy * radius * 0.92,
        (rnd() - 0.5) * 0.55,
      ]
      glow = 0.42 + rnd() * 0.2
    }

    targets[k] = point[0] + (rnd() - 0.5) * 0.018
    targets[k + 1] = point[1] + (rnd() - 0.5) * 0.018
    targets[k + 2] = point[2] + (rnd() - 0.5) * 0.055

    colors[k] = glow
    colors[k + 1] = glow
    colors[k + 2] = Math.min(1, glow + 0.04)
  }

  return { targets, colors }
}

function curvePoints(count, getPoint) {
  const points = []
  for (let i = 0; i < count; i++) {
    points.push(getPoint(i / Math.max(1, count - 1)))
  }
  return points
}

function buildPortraitLines(isMobile, faceMap) {
  const rnd = rand(2659)
  if (faceMap) {
    const segments = []
    for (let i = 0; i < 900; i++) {
      const point = faceMap[Math.floor(rnd() * faceMap.length)]
      if (point[3] < 0.34 && rnd() < 0.65) continue
      let nearest = null
      let best = 999
      for (let tries = 0; tries < 18; tries++) {
        const other = faceMap[Math.floor(rnd() * faceMap.length)]
        const distance = Math.hypot(point[0] - other[0], point[1] - other[1])
        if (distance > 0.035 && distance < best && distance < 0.22) {
          nearest = other
          best = distance
        }
      }
      if (nearest) {
        segments.push(point, nearest)
      }
    }

    const positions = new Float32Array(segments.length * 3)
    segments.forEach((point, index) => {
      positions[index * 3] = point[0]
      positions[index * 3 + 1] = point[1]
      positions[index * 3 + 2] = point[2]
    })
    return positions
  }

  const headRx = isMobile ? 1.12 : 1.24
  const headRy = isMobile ? 1.9 : 2.08
  const centerY = isMobile ? -0.04 : -0.1
  const curves = []

  curves.push(curvePoints(90, (t) => {
    const theta = t * Math.PI * 2
    const y = centerY + Math.cos(theta) * headRy * 0.96
    const x = Math.sin(theta) * faceWidthAt(y, headRx, headRy, centerY)
    return [x, y, 0.18]
  }))

  ;[-1, 1].forEach((side) => {
    curves.push(curvePoints(36, (t) => {
      const a = t * Math.PI
      return [side * 0.47 + Math.cos(a) * 0.28, centerY + 0.4 + Math.sin(a) * 0.1, 0.86]
    }))
    curves.push(curvePoints(28, (t) => [side * (0.3 + t * 0.42), centerY + 0.62 + Math.sin(t * Math.PI) * 0.1, 0.78]))
    curves.push(curvePoints(34, (t) => {
      const a = t * Math.PI * 2
      return [side * (headRx * 0.88 + Math.cos(a) * 0.14), centerY - 0.03 + Math.sin(a) * 0.48, 0.28]
    }))
  })

  curves.push(curvePoints(38, (t) => [Math.sin(t * Math.PI) * 0.055 * (t < 0.5 ? -1 : 1), centerY + 0.25 - t * 0.72, 0.92 - t * 0.12]))
  curves.push(curvePoints(36, (t) => [Math.cos(t * Math.PI) * 0.4, centerY - 0.78 + Math.sin(t * Math.PI) * 0.065, 0.82]))
  curves.push(curvePoints(30, (t) => [Math.cos(t * Math.PI) * 0.34, centerY - 0.78 - Math.sin(t * Math.PI) * 0.045, 0.78]))

  const segments = []
  curves.forEach((curve) => {
    for (let i = 1; i < curve.length; i++) {
      segments.push(curve[i - 1], curve[i])
    }
  })

  for (let i = 0; i < 360; i++) {
    const [x, y, z] = surfacePoint(rnd, headRx, headRy, centerY)
    const width = faceWidthAt(y, headRx, headRy, centerY)
    const nx = width > 0 ? x / width : 0
    const dy = (rnd() - 0.5) * 0.22
    const dx = (rnd() - 0.5) * 0.22 * (1 - Math.abs(nx) * 0.35)
    segments.push([x, y, z], [x + dx, y + dy, z + (rnd() - 0.5) * 0.08])
  }

  const positions = new Float32Array(segments.length * 3)
  segments.forEach((point, index) => {
    positions[index * 3] = point[0]
    positions[index * 3 + 1] = point[1]
    positions[index * 3 + 2] = point[2]
  })

  return positions
}

export default function ParticleHead({ className = '' }) {
  const hostRef = useRef(null)

  useEffect(() => {
    let mounted = true
    let cleanup = () => {}

    import('three').then(async (THREE) => {
      if (!mounted || !hostRef.current) return

      const host = hostRef.current
      const isMobile = window.matchMedia('(max-width: 640px)').matches
      const count = isMobile ? MOBILE_COUNT : DESKTOP_COUNT
      const faceMap = await loadFaceMap(faceGuideUrl, isMobile)
      const modelPortrait = await loadModelPortrait(THREE, count, isMobile, faceMap).catch(() => null)
      if (!mounted || !hostRef.current) return
      const scene = new THREE.Scene()
      const camera = new THREE.PerspectiveCamera(46, 1, 0.1, 100)
      camera.position.set(0, 0, isMobile ? 8.2 : 8.8)

      const renderer = new THREE.WebGLRenderer({ antialias: false, alpha: true, powerPreference: 'high-performance' })
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
      renderer.setClearColor(0x000000, 0)
      host.appendChild(renderer.domElement)

      const field = buildHourglass(count, isMobile)
      const portrait = modelPortrait || buildPortraitTarget(count, isMobile, faceMap)
      const current = new Float32Array(field.positions.length)
      const currentColors = new Float32Array(field.colors.length)
      current.set(field.positions)
      currentColors.set(field.colors)

      const geometry = new THREE.BufferGeometry()
      geometry.setAttribute('position', new THREE.BufferAttribute(current, 3))
      geometry.setAttribute('color', new THREE.BufferAttribute(currentColors, 3))

      const material = new THREE.PointsMaterial({
        size: isMobile ? 0.021 : 0.015,
        sizeAttenuation: true,
        vertexColors: true,
        transparent: true,
        opacity: 0.78,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })

      const group = new THREE.Group()
      const points = new THREE.Points(geometry, material)
      group.add(points)

      const lineGeometry = new THREE.BufferGeometry()
      lineGeometry.setAttribute('position', new THREE.BufferAttribute(portrait.lines || buildPortraitLines(isMobile, faceMap), 3))
      const lineMaterial = new THREE.LineBasicMaterial({
        color: 0xdfe7ff,
        transparent: true,
        opacity: 0,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
      const lines = new THREE.LineSegments(lineGeometry, lineMaterial)
      group.add(lines)
      group.rotation.z = -0.09
      scene.add(group)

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
          const px = portrait.targets[k] + Math.sin(t * 0.58 + phase * 12.4) * faceBreath
          const py = portrait.targets[k + 1] + Math.cos(t * 0.5 + phase * 10.6) * faceBreath
          const pz = portrait.targets[k + 2] + Math.sin(t * 0.66 + phase * 7.7) * faceBreath
          const spiralX = Math.cos(angle + t * 0.32) * flight * orbit
          const spiralZ = Math.sin(angle + t * 0.32) * flight * orbit

          current[k] = hx * (1 - morph) + px * morph + spiralX
          current[k + 1] = hy * (1 - morph) + py * morph + Math.sin(t * 0.4 + phase * 9.5) * flight * 0.16
          current[k + 2] = hz * (1 - morph) + pz * morph + spiralZ
          currentColors[k] = field.colors[k] * (1 - morph) + portrait.colors[k] * morph
          currentColors[k + 1] = field.colors[k + 1] * (1 - morph) + portrait.colors[k + 1] * morph
          currentColors[k + 2] = field.colors[k + 2] * (1 - morph) + portrait.colors[k + 2] * morph
        }

        geometry.attributes.position.needsUpdate = true
        geometry.attributes.color.needsUpdate = true
        const interaction = 1 - smoothstep(0.45, 0.88, morph)
        const targetY = pointer.x * interaction + Math.sin(t * 0.12) * (0.12 - morph * 0.11)
        const targetX = -pointer.y * interaction + Math.sin(t * 0.16) * (0.05 - morph * 0.04)
        group.rotation.y += (targetY - group.rotation.y) * 0.035
        group.rotation.x += (targetX - group.rotation.x) * 0.03
        group.rotation.z = -0.09 * (1 - morph) + Math.sin(t * 0.1) * 0.016
        lineMaterial.opacity = smoothstep(0.72, 1, morph) * (isMobile ? 0.18 : 0.28)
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
        lineGeometry.dispose()
        lineMaterial.dispose()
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
