import { memo, useEffect, useRef } from 'react'
import { isFrameDue, readAnimationProfile } from '../performance/animationPolicy.js'

const TWO_PI = Math.PI * 2

const DotField = memo(({
  dotRadius = 1.5,
  dotSpacing = 14,
  cursorRadius = 500,
  cursorForce = 0.1,
  bulgeOnly = true,
  bulgeStrength = 67,
  glowRadius = 90,
  sparkle = false,
  waveAmplitude = 0,
  gradientFrom = 'rgba(140, 148, 235, 0.50)',
  gradientTo = 'rgba(94, 106, 210, 0.26)',
  style,
  className,
}) => {
  const canvasRef = useRef(null)
  const glowRef = useRef(null)
  const dotsRef = useRef([])
  const mouseRef = useRef({ x: -9999, y: -9999, speed: 0, prevTime: 0 })
  const rafRef = useRef(null)
  const sizeRef = useRef({ w: 0, h: 0, offsetX: 0, offsetY: 0 })
  const glowOpacity = useRef(0)
  const engagement = useRef(0)
  const propsRef = useRef({})
  propsRef.current = {
    dotRadius,
    dotSpacing,
    cursorRadius,
    cursorForce,
    bulgeOnly,
    bulgeStrength,
    sparkle,
    waveAmplitude,
    gradientFrom,
    gradientTo,
  }
  const rebuildRef = useRef(null)

  useEffect(() => {
    const canvas = canvasRef.current
    const glowEl = glowRef.current
    if (!canvas) return undefined

    const ctx = canvas.getContext('2d', { alpha: true })
    if (!ctx) return undefined

    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    let resizeTimer
    let disposed = false
    let frameCount = 0
    let lastFrame = 0
    let profile = readAnimationProfile(window)
    let pointerListening = false

    function scheduleFrame() {
      if (disposed || rafRef.current != null || document.visibilityState === 'hidden') return
      rafRef.current = requestAnimationFrame(tick)
    }

    function syncPointerListener() {
      const shouldListen = profile.mode === 'animated'
      if (shouldListen && !pointerListening) {
        window.addEventListener('mousemove', onMouseMove, { passive: true })
        pointerListening = true
      } else if (!shouldListen && pointerListening) {
        window.removeEventListener('mousemove', onMouseMove)
        pointerListening = false
      }
    }

    function updateProfile() {
      const previousMode = profile.mode
      profile = readAnimationProfile(window)
      syncPointerListener()

      if (previousMode !== 'static' && profile.mode === 'static') {
        const mouse = mouseRef.current
        mouse.speed = 0
        engagement.current = 0
        glowOpacity.current = 0
        dotsRef.current.forEach((dot) => {
          dot.sx = dot.ax
          dot.sy = dot.ay
          dot.vx = 0
          dot.vy = 0
        })
      }
    }

    function resize() {
      clearTimeout(resizeTimer)
      resizeTimer = setTimeout(doResize, 100)
    }

    function doResize() {
      const parent = canvas.parentElement
      if (!parent) return

      updateProfile()
      const rect = parent.getBoundingClientRect()
      const w = rect.width
      const h = rect.height

      canvas.width = w * dpr
      canvas.height = h * dpr
      canvas.style.width = `${w}px`
      canvas.style.height = `${h}px`
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

      sizeRef.current = { w, h, offsetX: rect.left, offsetY: rect.top }
      buildDots(w, h)
      lastFrame = 0
      scheduleFrame()
    }

    function buildDots(w, h) {
      const props = propsRef.current
      const step = props.dotRadius + props.dotSpacing
      const cols = Math.floor(w / step)
      const rows = Math.floor(h / step)
      const padX = (w % step) / 2
      const padY = (h % step) / 2
      const dots = new Array(rows * cols)
      let index = 0

      for (let row = 0; row < rows; row += 1) {
        for (let col = 0; col < cols; col += 1) {
          const ax = padX + col * step + step / 2
          const ay = padY + row * step + step / 2
          dots[index] = { ax, ay, sx: ax, sy: ay, vx: 0, vy: 0, x: ax, y: ay }
          index += 1
        }
      }
      dotsRef.current = dots
    }

    function onMouseMove(event) {
      if (event.target instanceof Element && event.target.closest('.ln-navbar')) return

      const size = sizeRef.current
      const mouse = mouseRef.current
      const x = event.clientX - size.offsetX
      const y = event.clientY - size.offsetY
      const now = Number.isFinite(event.timeStamp) ? event.timeStamp : performance.now()

      if (mouse.prevTime > 0 && mouse.x > -9000) {
        const elapsed = Math.max(8, now - mouse.prevTime)
        const distance = Math.hypot(x - mouse.x, y - mouse.y)
        const pixelsPerFrame = distance / (elapsed / (1000 / 60))
        mouse.speed += (pixelsPerFrame - mouse.speed) * 0.5
      }

      mouse.x = x
      mouse.y = y
      mouse.prevTime = now
      scheduleFrame()
    }

    function tick(now) {
      rafRef.current = null
      if (disposed || document.visibilityState === 'hidden') return

      if (profile.mode === 'animated' && lastFrame > 0 && !isFrameDue(now, lastFrame, profile.maxFps)) {
        scheduleFrame()
        return
      }

      lastFrame = now
      frameCount += 1

      const dots = dotsRef.current
      const mouse = mouseRef.current
      const { w, h } = sizeRef.current
      const props = propsRef.current
      const time = frameCount * 0.02

      if (profile.mode === 'animated') {
        mouse.speed *= 0.82
        if (mouse.speed < 0.01) mouse.speed = 0
      } else {
        mouse.speed = 0
      }

      const targetEngagement = Math.min(mouse.speed / 5, 1)
      engagement.current += (targetEngagement - engagement.current) * 0.06
      if (engagement.current < 0.001) engagement.current = 0
      const activeEngagement = engagement.current

      glowOpacity.current += (activeEngagement - glowOpacity.current) * 0.08
      if (glowOpacity.current < 0.001) glowOpacity.current = 0

      if (glowEl) {
        glowEl.setAttribute('cx', mouse.x)
        glowEl.setAttribute('cy', mouse.y)
        glowEl.style.opacity = glowOpacity.current
      }

      ctx.clearRect(0, 0, w, h)
      const gradient = ctx.createLinearGradient(0, 0, w, h)
      gradient.addColorStop(0, props.gradientFrom)
      gradient.addColorStop(1, props.gradientTo)
      ctx.fillStyle = gradient

      const cursorRadiusSquared = props.cursorRadius * props.cursorRadius
      const radius = props.dotRadius / 2
      let fieldIsMoving = false

      ctx.beginPath()

      for (let index = 0; index < dots.length; index += 1) {
        const dot = dots[index]
        const dx = mouse.x - dot.ax
        const dy = mouse.y - dot.ay
        const distanceSquared = dx * dx + dy * dy

        if (distanceSquared < cursorRadiusSquared && activeEngagement > 0.01) {
          const distance = Math.sqrt(distanceSquared)
          if (props.bulgeOnly) {
            const falloff = 1 - distance / props.cursorRadius
            const push = falloff * falloff * props.bulgeStrength * activeEngagement
            const angle = Math.atan2(dy, dx)
            dot.sx += (dot.ax - Math.cos(angle) * push - dot.sx) * 0.15
            dot.sy += (dot.ay - Math.sin(angle) * push - dot.sy) * 0.15
          } else {
            const angle = Math.atan2(dy, dx)
            const move = (500 / Math.max(distance, 1)) * (mouse.speed * props.cursorForce)
            dot.vx += Math.cos(angle) * -move
            dot.vy += Math.sin(angle) * -move
          }
        } else if (props.bulgeOnly) {
          dot.sx += (dot.ax - dot.sx) * 0.1
          dot.sy += (dot.ay - dot.sy) * 0.1
        }

        if (!props.bulgeOnly) {
          dot.vx *= 0.9
          dot.vy *= 0.9
          dot.x = dot.ax + dot.vx
          dot.y = dot.ay + dot.vy
          dot.sx += (dot.x - dot.sx) * 0.1
          dot.sy += (dot.y - dot.sy) * 0.1
        }

        if (
          Math.abs(dot.sx - dot.ax) > 0.02
          || Math.abs(dot.sy - dot.ay) > 0.02
          || Math.abs(dot.vx) > 0.02
          || Math.abs(dot.vy) > 0.02
        ) {
          fieldIsMoving = true
        }

        let drawX = dot.sx
        let drawY = dot.sy
        if (props.waveAmplitude > 0) {
          drawY += Math.sin(dot.ax * 0.03 + time) * props.waveAmplitude
          drawX += Math.cos(dot.ay * 0.03 + time * 0.7) * props.waveAmplitude * 0.5
        }

        if (props.sparkle) {
          const hash = ((index * 2654435761) ^ (frameCount >> 3)) >>> 0
          const sparkleRadius = (hash % 100) < 3 ? radius * 1.8 : radius
          ctx.moveTo(drawX + sparkleRadius, drawY)
          ctx.arc(drawX, drawY, sparkleRadius, 0, TWO_PI)
        } else {
          ctx.moveTo(drawX + radius, drawY)
          ctx.arc(drawX, drawY, radius, 0, TWO_PI)
        }
      }

      ctx.fill()

      const keepAnimating = profile.mode === 'animated' && (
        mouse.speed > 0
        || engagement.current > 0.001
        || glowOpacity.current > 0.001
        || fieldIsMoving
        || props.sparkle
        || props.waveAmplitude > 0
      )
      if (keepAnimating) scheduleFrame()
    }

    function handleVisibilityChange() {
      if (document.visibilityState === 'hidden') {
        if (rafRef.current != null) cancelAnimationFrame(rafRef.current)
        rafRef.current = null
        return
      }
      lastFrame = 0
      scheduleFrame()
    }

    function handlePolicyChange() {
      updateProfile()
      lastFrame = 0
      scheduleFrame()
    }

    const reducedMotionQuery = window.matchMedia?.('(prefers-reduced-motion: reduce)')
    const coarsePointerQuery = window.matchMedia?.('(pointer: coarse)')
    const connection = window.navigator?.connection

    doResize()
    window.addEventListener('resize', resize)
    document.addEventListener('visibilitychange', handleVisibilityChange)
    reducedMotionQuery?.addEventListener?.('change', handlePolicyChange)
    coarsePointerQuery?.addEventListener?.('change', handlePolicyChange)
    connection?.addEventListener?.('change', handlePolicyChange)

    rebuildRef.current = () => {
      const { w, h } = sizeRef.current
      if (w > 0 && h > 0) {
        buildDots(w, h)
        lastFrame = 0
        scheduleFrame()
      }
    }

    return () => {
      disposed = true
      if (rafRef.current != null) cancelAnimationFrame(rafRef.current)
      rafRef.current = null
      clearTimeout(resizeTimer)
      window.removeEventListener('resize', resize)
      if (pointerListening) window.removeEventListener('mousemove', onMouseMove)
      document.removeEventListener('visibilitychange', handleVisibilityChange)
      reducedMotionQuery?.removeEventListener?.('change', handlePolicyChange)
      coarsePointerQuery?.removeEventListener?.('change', handlePolicyChange)
      connection?.removeEventListener?.('change', handlePolicyChange)
      rebuildRef.current = null
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    rebuildRef.current?.()
  }, [dotRadius, dotSpacing])

  return (
    <div
      className={className}
      style={{
        position: 'absolute',
        inset: 0,
        width: '100%',
        height: '100%',
        pointerEvents: 'none',
        ...style,
      }}
    >
      <canvas
        ref={canvasRef}
        style={{
          position: 'absolute',
          inset: 0,
          width: '100%',
          height: '100%',
        }}
      />
      <svg
        style={{
          position: 'absolute',
          inset: 0,
          width: '100%',
          height: '100%',
          pointerEvents: 'none',
        }}
      >
        <defs>
          <radialGradient id="dot-field-glow">
            <stop offset="0%" stopColor="#5e6ad2" stopOpacity="0.18" />
            <stop offset="100%" stopColor="#5e6ad2" stopOpacity="0" />
          </radialGradient>
        </defs>
        <circle
          ref={glowRef}
          cx="-9999"
          cy="-9999"
          r={glowRadius}
          fill="url(#dot-field-glow)"
          style={{ opacity: 0, willChange: 'opacity' }}
        />
      </svg>
    </div>
  )
})

DotField.displayName = 'DotField'

export default DotField
