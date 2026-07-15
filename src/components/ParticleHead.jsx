import { useEffect, useRef, useState } from 'react'
import faceGuideUrl from '../assets/particle-face-target.webp'
import {
  canRunAnimation,
  isFrameDue,
  readAnimationProfile,
} from '../performance/animationPolicy.js'

const FEATURE_GUIDE_STROKE = 'rgba(125, 143, 255, 0.95)'
const FEATURE_GUIDE_FILL = 'rgba(125, 143, 255, 0.12)'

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
    image.crossOrigin = 'anonymous'
    image.onload = () => {
      const size = 520
      const canvas = document.createElement('canvas')
      const context = canvas.getContext('2d', { willReadFrequently: true })
      canvas.width = size
      canvas.height = size
      context.fillStyle = '#000'
      context.fillRect(0, 0, size, size)
      const imageScale = Math.min(size / image.width, size / image.height)
      const drawWidth = image.width * imageScale
      const drawHeight = image.height * imageScale
      context.drawImage(image, (size - drawWidth) / 2, (size - drawHeight) / 2, drawWidth, drawHeight)
      const { data } = context.getImageData(0, 0, size, size)
      const rawPoints = []

      for (let y = 5; y < size - 5; y += 1) {
        for (let x = 5; x < size - 5; x += 1) {
          const index = (y * size + x) * 4
          const brightness = ((data[index] + data[index + 1] + data[index + 2]) / 765) * (data[index + 3] / 255)
          if (brightness < 0.032) continue
          const keep = brightness > 0.075 || ((x * 5 + y * 11) % 4 === 0 && brightness > 0.045)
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
        if (brightness < 0.2) return
        if (Math.hypot(x / 0.42, y / 0.47) > 1.28) return
        minX = Math.min(minX, x)
        maxX = Math.max(maxX, x)
        minY = Math.min(minY, y)
        maxY = Math.max(maxY, y)
      })

      if (!Number.isFinite(minX) || !Number.isFinite(minY)) {
        rawPoints.forEach(([x, y]) => {
          minX = Math.min(minX, x)
          maxX = Math.max(maxX, x)
          minY = Math.min(minY, y)
          maxY = Math.max(maxY, y)
        })
      }

      const centerX = (minX + maxX) / 2
      const centerY = (minY + maxY) / 2
      const height = Math.max(0.1, maxY - minY)
      const scale = (isMobile ? 3.12 : 3.76) / height
      const yShift = isMobile ? 0.1 : 0.14
      const points = rawPoints.map(([x, y, brightness]) => {
        const px = (x - centerX) * scale
        const py = (y - centerY) * scale + yShift
        const centerFalloff = Math.max(0, 1 - Math.hypot(px / 1.75, py / 2.15))
        const depth = 0.08 + centerFalloff * 0.5 + brightness * 0.22
        return [px, py, depth, brightness]
      })
      points.texturePlane = {
        x: -centerX * scale,
        y: -centerY * scale + yShift,
        size: scale,
      }

      resolve(points.length > 800 ? points : null)
    }
    image.onerror = () => resolve(null)
    image.src = url
  })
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

    if (faceMap) {
      const source = faceMap[Math.floor(rnd() * faceMap.length)]
      const scatter = Math.pow(rnd(), 2.35) * (source[3] > 0.62 ? 0.006 : 0.018)
      point = [
        source[0] + (rnd() - 0.5) * scatter,
        source[1] + (rnd() - 0.5) * scatter,
        source[2] + (rnd() - 0.5) * 0.035,
      ]
      glow = 0.08 + Math.pow(source[3], 0.72) * 0.95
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

    if (!faceMap) {
      const eyeShadow = eyeSocketMask(point[0], point[1])
      const pupilShadow = pupilMask(point[0], point[1])
      const noseLight = noseHighlightMask(point[0], point[1])
      const nostrilShadow = nostrilMask(point[0], point[1])
      glow *= 1 - eyeShadow * 0.46
      glow *= 1 - pupilShadow * 0.86
      glow = Math.min(1, glow + noseLight * 0.18)
      glow *= 1 - nostrilShadow * 0.9
      point[2] += noseLight * 0.08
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

function cubicPoint(t, p0, p1, p2, p3) {
  const u = 1 - t
  const tt = t * t
  const uu = u * u
  return [
    uu * u * p0[0] + 3 * uu * t * p1[0] + 3 * u * tt * p2[0] + tt * t * p3[0],
    uu * u * p0[1] + 3 * uu * t * p1[1] + 3 * u * tt * p2[1] + tt * t * p3[1],
    uu * u * p0[2] + 3 * uu * t * p1[2] + 3 * u * tt * p2[2] + tt * t * p3[2],
  ]
}

function eyeSocketMask(x, y) {
  let mask = 0
  ;[-1, 1].forEach((side) => {
    const dx = (x - side * 0.64) / 0.5
    const dy = (y - 0.43) / 0.25
    mask = Math.max(mask, Math.max(0, 1 - dx * dx - dy * dy))
  })
  return Math.min(1, mask)
}

function pupilMask(x, y) {
  let mask = 0
  ;[-1, 1].forEach((side) => {
    const dx = (x - side * 0.64) / 0.12
    const dy = (y - 0.43) / 0.095
    mask = Math.max(mask, Math.max(0, 1 - dx * dx - dy * dy))
  })
  return Math.min(1, mask)
}

function noseHighlightMask(x, y) {
  const bridgeDx = x / 0.14
  const bridgeDy = (y + 0.28) / 0.9
  const tipDx = x / 0.32
  const tipDy = (y + 0.9) / 0.2
  const bridge = Math.max(0, 1 - bridgeDx * bridgeDx - bridgeDy * bridgeDy)
  const tip = Math.max(0, 1 - tipDx * tipDx - tipDy * tipDy)
  return Math.min(1, bridge * 0.85 + tip * 0.75)
}

function nostrilMask(x, y) {
  let mask = 0
  ;[-1, 1].forEach((side) => {
    const dx = (x - side * 0.2) / 0.12
    const dy = (y + 0.99) / 0.065
    mask = Math.max(mask, Math.max(0, 1 - dx * dx - dy * dy))
  })
  return Math.min(1, mask)
}

function eyeLidPoint(side, t, upper) {
  const x = side * 0.64 + (t - 0.5) * (upper ? 0.86 : 0.8)
  const arch = Math.sin(t * Math.PI)
  const cornerTaper = Math.abs(t - 0.5) * 2
  const y = upper
    ? 0.43 + arch * 0.155 - cornerTaper * 0.026
    : 0.405 - arch * 0.078 + cornerTaper * 0.018
  return [x, y, upper ? 0.88 + arch * 0.025 : 0.85]
}

function browStrokePoint(side, strokeIndex, t) {
  const count = 10
  const u = strokeIndex / Math.max(1, count - 1)
  const anchorX = side * (0.28 + u * 0.78)
  const anchorY = 0.69 + Math.sin(u * Math.PI) * 0.14 + u * 0.035
  const length = 0.18 + (1 - Math.abs(u - 0.55)) * 0.12
  const lift = 0.04 + Math.sin(u * Math.PI) * 0.035
  const sweep = side * length
  const p0 = [anchorX - sweep * 0.5, anchorY - lift * 0.26, 0.79]
  const p1 = [anchorX - sweep * 0.18, anchorY + lift * 0.82, 0.82]
  const p2 = [anchorX + sweep * 0.2, anchorY + lift * 0.92, 0.83]
  const p3 = [anchorX + sweep * 0.5, anchorY + lift * 0.05, 0.8]
  return cubicPoint(t, p0, p1, p2, p3)
}

function noseBridgePoint(t) {
  return cubicPoint(t, [0, 0.24, 0.94], [-0.045, -0.08, 1.02], [-0.035, -0.55, 0.99], [0, -0.88, 0.94])
}

function featureCurveDefinitions() {
  const curves = []

  ;[-1, 1].forEach((side) => {
    curves.push({
      key: `eye-${side}-upper`,
      weight: 1.9,
      points: curvePoints(86, (t) => eyeLidPoint(side, t, true)),
    })
    curves.push({
      key: `eye-${side}-crease`,
      weight: 0.7,
      points: curvePoints(58, (t) => {
        const x = side * 0.64 + (t - 0.5) * 0.76
        const arch = Math.sin(t * Math.PI)
        const cornerFade = Math.abs(t - 0.5) * 2
        return [x, 0.56 + arch * 0.085 - cornerFade * 0.018, 0.84]
      }),
    })
    curves.push({
      key: `eye-${side}-lower`,
      weight: 1.15,
      points: curvePoints(70, (t) => eyeLidPoint(side, t, false)),
    })
    curves.push({
      key: `eye-${side}-iris`,
      weight: 0.75,
      points: curvePoints(64, (t) => {
        const angle = t * Math.PI * 2
        return [side * 0.64 + Math.cos(angle) * 0.118, 0.43 + Math.sin(angle) * 0.088, 0.91]
      }),
    })
    curves.push({
      key: `eye-${side}-inner-corner`,
      weight: 0.35,
      points: curvePoints(24, (t) => {
        const angle = -Math.PI * 0.58 + t * Math.PI * 1.16
        return [side * 0.24 + Math.cos(angle) * 0.055 * side, 0.425 + Math.sin(angle) * 0.045, 0.87]
      }),
    })
    curves.push({
      key: `eye-${side}-outer-corner`,
      weight: 0.35,
      points: curvePoints(24, (t) => {
        const angle = Math.PI * 0.42 + t * Math.PI * 1.16
        return [side * 1.04 + Math.cos(angle) * 0.06 * side, 0.43 + Math.sin(angle) * 0.04, 0.86]
      }),
    })
    for (let i = 0; i < 10; i++) {
      curves.push({
        key: `brow-${side}-${i}`,
        weight: 0.22,
        points: curvePoints(18, (t) => browStrokePoint(side, i, t)),
      })
    }
  })

  curves.push({
    key: 'nose-bridge',
    weight: 1.05,
    points: curvePoints(72, (t) => noseBridgePoint(t)),
  })
  curves.push({
    key: 'nose-tip',
    weight: 0.8,
    points: curvePoints(44, (t) => {
      const angle = t * Math.PI * 2
      return [Math.cos(angle) * 0.16, -0.9 + Math.sin(angle) * 0.095, 0.97]
    }),
  })
  ;[-1, 1].forEach((side) => {
    curves.push({
      key: `nose-wing-${side}`,
      weight: 0.55,
      points: curvePoints(36, (t) => cubicPoint(t, [side * 0.36, -0.78, 0.84], [side * 0.3, -0.92, 0.91], [side * 0.18, -1.03, 0.93], [side * 0.04, -0.99, 0.92])),
    })
    curves.push({
      key: `nostril-rim-${side}`,
      weight: 0.38,
      points: curvePoints(32, (t) => {
        const angle = Math.PI * 0.12 + t * Math.PI * 1.76
        return [side * 0.2 + Math.cos(angle) * 0.1, -0.99 + Math.sin(angle) * 0.047, 0.93]
      }),
    })
  })

  return curves
}

function buildFeatureLayers(count) {
  const rnd = rand(5489)
  const curves = featureCurveDefinitions()
  const targets = new Float32Array(count * 3)
  const colors = new Float32Array(count * 3)
  const weights = curves.map((curve) => curve.weight)
  const totalWeight = weights.reduce((sum, weight) => sum + weight, 0)

  for (let i = 0; i < count; i++) {
    let pick = rnd() * totalWeight
    let curve = curves[0]
    for (let j = 0; j < curves.length; j++) {
      pick -= weights[j]
      if (pick <= 0) {
        curve = curves[j]
        break
      }
    }

    const point = curve.points[Math.floor(rnd() * curve.points.length)]
    const jitter = curve.key.includes('brow') ? 0.034 : curve.key.includes('mouth') ? 0.022 : 0.018
    const k = i * 3
    const glow = curve.key.includes('eye') ? 0.98 : curve.key.includes('nose') ? 0.9 : 0.84
    targets[k] = point[0] + (rnd() - 0.5) * jitter
    targets[k + 1] = point[1] + (rnd() - 0.5) * jitter
    targets[k + 2] = point[2] + (rnd() - 0.5) * 0.04
    colors[k] = glow
    colors[k + 1] = glow
    colors[k + 2] = Math.min(1, glow + 0.06)
  }

  const segments = []
  curves.forEach((curve) => {
    for (let i = 1; i < curve.points.length; i += 2) {
      segments.push(curve.points[i - 1], curve.points[i])
    }
  })

  const lines = new Float32Array(segments.length * 3)
  segments.forEach((point, index) => {
    const k = index * 3
    lines[k] = point[0]
    lines[k + 1] = point[1]
    lines[k + 2] = point[2]
  })

  return { count, targets, colors, lines }
}

function buildPortraitLines(isMobile, faceMap) {
  const rnd = rand(2659)
  if (faceMap) {
    const segments = []
    for (let i = 0; i < 1800; i++) {
      const point = faceMap[Math.floor(rnd() * faceMap.length)]
      if (point[3] < 0.34 && rnd() < 0.65) continue
      let nearest = null
      let best = 999
      for (let tries = 0; tries < 24; tries++) {
        const other = faceMap[Math.floor(rnd() * faceMap.length)]
        const distance = Math.hypot(point[0] - other[0], point[1] - other[1])
        if (distance > 0.02 && distance < best && distance < 0.16) {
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

function FeatureGuides() {
  const lineClass = 'fill-none stroke-[0.018] drop-shadow-[0_0_8px_rgba(125,143,255,0.55)]'
  const fineLineClass = 'fill-none stroke-[0.012] opacity-90'
  const pointClass = 'stroke-[0.012]'

  return (
    <svg
      className="pointer-events-none absolute inset-0 z-10 h-full w-full"
      viewBox="-3.7 -3.9 7.4 7.8"
      preserveAspectRatio="xMidYMid meet"
      aria-hidden="true"
    >
      <g
        style={{
          stroke: FEATURE_GUIDE_STROKE,
          fill: FEATURE_GUIDE_FILL,
        }}
      >
        <ellipse className={lineClass} cx="-0.64" cy="-0.42" rx="0.42" ry="0.145" />
        <ellipse className={lineClass} cx="0.64" cy="-0.42" rx="0.42" ry="0.145" />
        <circle className={pointClass} cx="-0.64" cy="-0.42" r="0.045" />
        <circle className={pointClass} cx="0.64" cy="-0.42" r="0.045" />

        <path className={lineClass} d="M -1.1 -0.74 C -0.88 -0.9, -0.52 -0.95, -0.2 -0.76" />
        <path className={lineClass} d="M 0.2 -0.76 C 0.52 -0.95, 0.88 -0.9, 1.1 -0.74" />

        <path className={lineClass} d="M 0 -0.18 C -0.035 0.22, -0.035 0.54, 0 0.83" />
        <circle className={pointClass} cx="0" cy="0.88" r="0.065" />
        <ellipse className={pointClass} cx="-0.2" cy="0.98" rx="0.085" ry="0.04" />
        <ellipse className={pointClass} cx="0.2" cy="0.98" rx="0.085" ry="0.04" />
        <path className={fineLineClass} d="M -0.36 0.8 C -0.28 0.92, -0.18 0.99, -0.04 0.99" />
        <path className={fineLineClass} d="M 0.36 0.8 C 0.28 0.92, 0.18 0.99, 0.04 0.99" />

        <path className={lineClass} d="M -0.5 1.48 C -0.28 1.36, -0.12 1.32, 0 1.36 C 0.12 1.32, 0.28 1.36, 0.5 1.48" />
        <path className={lineClass} d="M -0.44 1.66 C -0.16 1.82, 0.16 1.82, 0.44 1.66" />
        <path className={fineLineClass} d="M -0.54 1.55 C -0.24 1.57, 0.24 1.57, 0.54 1.55" />
      </g>
      <g className="font-mono text-[0.1px] uppercase tracking-[0.04em]" fill="rgba(125,143,255,0.85)">
        <text x="-1.34" y="-0.48">eye.L</text>
        <text x="0.9" y="-0.48">eye.R</text>
        <text x="0.14" y="0.42">nose</text>
        <text x="0.62" y="1.58">mouth</text>
      </g>
    </svg>
  )
}

export default function ParticleHead({ className = '', debugFeatureGuides = false }) {
  const hostRef = useRef(null)
  const [ready, setReady] = useState(false)

  useEffect(() => {
    const host = hostRef.current
    if (!host) return undefined

    const profile = readAnimationProfile(window)
    setReady(false)
    if (profile.mode === 'static') return undefined

    let mounted = true
    let cleanup = () => {}
    let startAnimation = () => {}
    let stopAnimation = () => {}
    let nearViewport = typeof window.IntersectionObserver !== 'function'
    let inViewport = typeof window.IntersectionObserver !== 'function'
    let documentVisible = document.visibilityState !== 'hidden'
    let sceneReady = false
    let initializationStarted = false
    let initializationScheduled = false
    let idleHandle = null
    let idleKind = null
    let preloadObserver = null
    let visibilityObserver = null

    function cancelScheduledInitialization() {
      if (idleHandle == null) return
      if (idleKind === 'idle') window.cancelIdleCallback?.(idleHandle)
      else window.clearTimeout(idleHandle)
      idleHandle = null
      idleKind = null
      initializationScheduled = false
    }

    function scheduleInitialization() {
      if (!mounted || initializationStarted || initializationScheduled || !nearViewport || !documentVisible) return
      initializationScheduled = true

      const run = () => {
        idleHandle = null
        idleKind = null
        initializationScheduled = false
        if (mounted && nearViewport && documentVisible) initialize()
      }

      if (typeof window.requestIdleCallback === 'function') {
        idleKind = 'idle'
        idleHandle = window.requestIdleCallback(run, { timeout: 1200 })
      } else {
        idleKind = 'timeout'
        idleHandle = window.setTimeout(run, 32)
      }
    }

    function syncRuntime() {
      if (!mounted) return
      if (nearViewport && documentVisible) scheduleInitialization()
      if (sceneReady && canRunAnimation(profile, { inViewport, documentVisible })) startAnimation()
      else stopAnimation()
    }

    function handleVisibilityChange() {
      documentVisible = document.visibilityState !== 'hidden'
      if (!documentVisible) cancelScheduledInitialization()
      syncRuntime()
    }

    function initialize() {
      if (initializationStarted) return
      initializationStarted = true

      import('three').then(async (THREE) => {
      if (!mounted || !hostRef.current) return

      const isMobile = window.matchMedia('(max-width: 640px)').matches
      const count = profile.primaryParticles
      const faceMap = await loadFaceMap(faceGuideUrl, isMobile)
      if (!mounted || !hostRef.current) return

      let renderer = null
      let geometry = null
      let material = null
      let featureGeometry = null
      let featureMaterial = null
      let lineGeometry = null
      let lineMaterial = null
      let featureLineGeometry = null
      let featureLineMaterial = null
      let targetPlaneGeometry = null
      let targetPlaneMaterial = null
      let targetPlaneTexture = null
      let onPointer = null
      let resize = null
      let onContextLost = null
      let pointerListenerAttached = false
      let resizeListenerAttached = false
      let contextLossListenerAttached = false
      let cleanupComplete = false

      cleanup = () => {
        if (cleanupComplete) return
        cleanupComplete = true
        sceneReady = false
        stopAnimation()
        if (pointerListenerAttached && onPointer) {
          host.removeEventListener('pointermove', onPointer)
          pointerListenerAttached = false
        }
        if (resizeListenerAttached && resize) {
          window.removeEventListener('resize', resize)
          resizeListenerAttached = false
        }
        if (contextLossListenerAttached && onContextLost) {
          renderer?.domElement?.removeEventListener('webglcontextlost', onContextLost)
          contextLossListenerAttached = false
        }
        try { geometry?.dispose() } catch {}
        try { material?.dispose() } catch {}
        try { featureGeometry?.dispose() } catch {}
        try { featureMaterial?.dispose() } catch {}
        try { lineGeometry?.dispose() } catch {}
        try { lineMaterial?.dispose() } catch {}
        try { featureLineGeometry?.dispose() } catch {}
        try { featureLineMaterial?.dispose() } catch {}
        try { targetPlaneGeometry?.dispose() } catch {}
        try { targetPlaneMaterial?.dispose() } catch {}
        try { targetPlaneTexture?.dispose() } catch {}
        try { renderer?.dispose() } catch {}
        try { renderer?.domElement?.remove() } catch {}
      }

      const scene = new THREE.Scene()
      const camera = new THREE.PerspectiveCamera(46, 1, 0.1, 100)
      camera.position.set(0, 0, isMobile ? 8.2 : 8.8)

      renderer = new THREE.WebGLRenderer({ antialias: false, alpha: true, powerPreference: 'high-performance' })
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, profile.particleDpr))
      renderer.setClearColor(0x000000, 0)
      renderer.domElement.style.display = 'block'
      renderer.domElement.style.width = '100%'
      renderer.domElement.style.height = '100%'
      host.appendChild(renderer.domElement)
      onContextLost = (event) => {
        event.preventDefault()
        if (mounted) setReady(false)
        cleanup()
      }
      renderer.domElement.addEventListener('webglcontextlost', onContextLost, false)
      contextLossListenerAttached = true

      const field = buildHourglass(count, isMobile)
      const portrait = buildPortraitTarget(count, isMobile, faceMap)
      const features = buildFeatureLayers(profile.featureParticles)
      const featureField = buildHourglass(features.count, isMobile)
      const current = new Float32Array(field.positions.length)
      const currentColors = new Float32Array(field.colors.length)
      const featureCurrent = new Float32Array(featureField.positions.length)
      const featureCurrentColors = new Float32Array(featureField.colors.length)
      current.set(field.positions)
      currentColors.set(field.colors)
      featureCurrent.set(featureField.positions)
      featureCurrentColors.set(featureField.colors)

      geometry = new THREE.BufferGeometry()
      geometry.setAttribute('position', new THREE.BufferAttribute(current, 3))
      geometry.setAttribute('color', new THREE.BufferAttribute(currentColors, 3))

      material = new THREE.PointsMaterial({
        size: isMobile ? 0.018 : 0.011,
        sizeAttenuation: true,
        vertexColors: true,
        transparent: true,
        opacity: 0.72,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })

      const group = new THREE.Group()
      if (faceMap?.texturePlane) {
        targetPlaneTexture = new THREE.TextureLoader().load(faceGuideUrl)
        targetPlaneTexture.colorSpace = THREE.SRGBColorSpace
        targetPlaneGeometry = new THREE.PlaneGeometry(faceMap.texturePlane.size, faceMap.texturePlane.size)
        targetPlaneMaterial = new THREE.MeshBasicMaterial({
          map: targetPlaneTexture,
          color: 0xffffff,
          transparent: true,
          opacity: 0,
          blending: THREE.AdditiveBlending,
          depthTest: false,
          depthWrite: false,
        })
        const targetPlane = new THREE.Mesh(targetPlaneGeometry, targetPlaneMaterial)
        targetPlane.position.set(faceMap.texturePlane.x, faceMap.texturePlane.y, 0.02)
        targetPlane.renderOrder = 0
        group.add(targetPlane)
      }

      const points = new THREE.Points(geometry, material)
      points.renderOrder = 2
      group.add(points)

      featureGeometry = new THREE.BufferGeometry()
      featureGeometry.setAttribute('position', new THREE.BufferAttribute(featureCurrent, 3))
      featureGeometry.setAttribute('color', new THREE.BufferAttribute(featureCurrentColors, 3))
      featureMaterial = new THREE.PointsMaterial({
        size: isMobile ? 0.012 : 0.008,
        sizeAttenuation: true,
        vertexColors: true,
        transparent: true,
        opacity: 0,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
      const featurePoints = new THREE.Points(featureGeometry, featureMaterial)
      featurePoints.renderOrder = 3
      group.add(featurePoints)

      lineGeometry = new THREE.BufferGeometry()
      lineGeometry.setAttribute('position', new THREE.BufferAttribute(portrait.lines || buildPortraitLines(isMobile, faceMap), 3))
      lineMaterial = new THREE.LineBasicMaterial({
        color: 0xdfe7ff,
        transparent: true,
        opacity: 0,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
      const lines = new THREE.LineSegments(lineGeometry, lineMaterial)
      lines.renderOrder = 4
      group.add(lines)

      featureLineGeometry = new THREE.BufferGeometry()
      featureLineGeometry.setAttribute('position', new THREE.BufferAttribute(features.lines, 3))
      featureLineMaterial = new THREE.LineBasicMaterial({
        color: 0xffffff,
        transparent: true,
        opacity: 0,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
      const featureLines = new THREE.LineSegments(featureLineGeometry, featureLineMaterial)
      featureLines.renderOrder = 5
      group.add(featureLines)

      group.rotation.z = 0
      scene.add(group)

      const pointer = { x: 0, y: 0 }
      onPointer = (event) => {
        const rect = host.getBoundingClientRect()
        pointer.x = ((event.clientX - rect.left) / rect.width - 0.5) * 0.55
        pointer.y = ((event.clientY - rect.top) / rect.height - 0.5) * 0.34
      }

      resize = () => {
        const rect = host.getBoundingClientRect()
        renderer.setSize(rect.width, rect.height, false)
        renderer.domElement.style.width = '100%'
        renderer.domElement.style.height = '100%'
        camera.aspect = rect.width / Math.max(rect.height, 1)
        camera.updateProjectionMatrix()
      }

      let raf = 0
      let lastFrame = 0
      let lastActiveFrame = null
      let activeElapsedMs = 0
      let revealed = false
      const animate = (now = performance.now()) => {
        raf = 0
        if (!mounted || !canRunAnimation(profile, { inViewport, documentVisible })) return
        if (lastFrame > 0 && !isFrameDue(now, lastFrame, profile.maxFps)) {
          raf = requestAnimationFrame(animate)
          return
        }
        lastFrame = now
        if (lastActiveFrame !== null) activeElapsedMs += now - lastActiveFrame
        lastActiveFrame = now

        const t = activeElapsedMs / 1000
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

        for (let i = 0; i < features.count; i++) {
          const k = i * 3
          const s = i * 4
          const baseY = featureField.seeds[s]
          const radius = featureField.seeds[s + 1]
          const baseAngle = featureField.seeds[s + 2]
          const phase = featureField.seeds[s + 3]
          const twist = t * (0.14 + phase * 0.07) + baseY * 0.36
          const angle = baseAngle + twist
          const shell = 0.64 + phase * 0.4
          const flight = Math.sin(morph * Math.PI) * (0.24 + phase * 0.18)
          const faceBreath = Math.sin(t * 0.82 + phase * 7.6) * 0.01
          const hx = Math.cos(angle) * radius * shell
          const hy = baseY * 0.46 + Math.sin(t * 0.42 + phase * 8.7) * 0.026
          const hz = Math.sin(angle) * radius * shell + Math.cos(t * 0.24 + phase * 8.1) * 0.12
          const px = features.targets[k] + Math.sin(t * 0.76 + phase * 10.2) * faceBreath
          const py = features.targets[k + 1] + Math.cos(t * 0.72 + phase * 9.4) * faceBreath
          const pz = features.targets[k + 2] + Math.sin(t * 0.7 + phase * 6.8) * faceBreath

          featureCurrent[k] = hx * (1 - morph) + px * morph + Math.cos(angle + t * 0.28) * flight
          featureCurrent[k + 1] = hy * (1 - morph) + py * morph
          featureCurrent[k + 2] = hz * (1 - morph) + pz * morph + Math.sin(angle + t * 0.28) * flight
          featureCurrentColors[k] = featureField.colors[k] * (1 - morph) + features.colors[k] * morph
          featureCurrentColors[k + 1] = featureField.colors[k + 1] * (1 - morph) + features.colors[k + 1] * morph
          featureCurrentColors[k + 2] = featureField.colors[k + 2] * (1 - morph) + features.colors[k + 2] * morph
        }

        featureGeometry.attributes.position.needsUpdate = true
        featureGeometry.attributes.color.needsUpdate = true
        const interaction = 1 - smoothstep(0.45, 0.88, morph)
        const targetY = pointer.x * interaction + Math.sin(t * 0.12) * (0.12 - morph * 0.11)
        const targetX = -pointer.y * interaction + Math.sin(t * 0.16) * (0.05 - morph * 0.04)
        group.rotation.y += (targetY - group.rotation.y) * 0.035
        group.rotation.x += (targetX - group.rotation.x) * 0.03
        group.rotation.z = Math.sin(t * 0.1) * 0.006
        lineMaterial.opacity = smoothstep(0.72, 1, morph) * (isMobile ? 0.08 : 0.12)
        featureMaterial.opacity = smoothstep(0.78, 1, morph) * 0.08
        featureLineMaterial.opacity = smoothstep(0.86, 1, morph) * (isMobile ? 0.02 : 0.025)
        if (targetPlaneMaterial) {
          targetPlaneMaterial.opacity = smoothstep(0.82, 1, morph) * 0.52
        }
        renderer.render(scene, camera)
        if (!revealed) {
          revealed = true
          if (mounted) setReady(true)
        }
        raf = requestAnimationFrame(animate)
      }

      resize()
      host.addEventListener('pointermove', onPointer, { passive: true })
      pointerListenerAttached = true
      window.addEventListener('resize', resize)
      resizeListenerAttached = true
      sceneReady = true
      startAnimation = () => {
        if (raf || !canRunAnimation(profile, { inViewport, documentVisible })) return
        raf = requestAnimationFrame(animate)
      }
      stopAnimation = () => {
        if (raf) cancelAnimationFrame(raf)
        raf = 0
        lastFrame = 0
        lastActiveFrame = null
      }
      syncRuntime()

      }).catch(() => {
        sceneReady = false
        cleanup()
        if (mounted) setReady(false)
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
      mounted = false
      cancelScheduledInitialization()
      preloadObserver?.disconnect()
      visibilityObserver?.disconnect()
      document.removeEventListener('visibilitychange', handleVisibilityChange)
      cleanup()
    }
  }, [])

  return (
    <div className={`relative overflow-visible ${className}`}>
      <img
        src={faceGuideUrl}
        alt=""
        aria-hidden="true"
        crossOrigin="anonymous"
        width="768"
        height="768"
        decoding="async"
        className={`pointer-events-none absolute inset-0 z-0 h-full w-full object-contain transition-opacity duration-500 ${ready ? 'opacity-0' : 'opacity-70'}`}
      />
      <div
        ref={hostRef}
        className={`relative z-10 h-[680px] w-full transition-opacity duration-500 sm:h-[820px] ${ready ? 'opacity-100' : 'opacity-0'}`}
        aria-hidden="true"
      />
      {debugFeatureGuides ? <FeatureGuides /> : null}
    </div>
  )
}
