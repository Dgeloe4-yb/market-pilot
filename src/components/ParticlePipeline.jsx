import { useEffect, useRef } from 'react'

/* 招牌粒子流水线(Canvas)——声音河流过 + 去噪抖落 + 节点涟漪 + 拖尾。
   拖尾用 destination-out 透明淡出(不铺不透明底),让底层毛玻璃透得出来。
   克制:靛蓝单色 + 少量琥珀(用 AI 的节点),深色底。 */

const NODES = [
  { fx: 0.06, label: 'Collect', ai: false },
  { fx: 0.28, label: 'Clean', ai: false },
  { fx: 0.5, label: 'People', ai: true },
  { fx: 0.72, label: 'Answer', ai: true },
  { fx: 0.94, label: 'Report', ai: true },
]

const INDIGO = '122,130,230'
const NOISE = '120,122,132'
const AMBER = '224,164,77'

function ease(t) { return t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2 }

export default function ParticlePipeline() {
  const canvasRef = useRef(null)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    let W = 0, H = 0, raf = 0, frame = 0, particles = []
    const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches

    function init() {
      const rect = canvas.parentElement.getBoundingClientRect()
      W = rect.width; H = 300
      canvas.width = W * dpr; canvas.height = H * dpr
      canvas.style.width = W + 'px'; canvas.style.height = H + 'px'
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      const N = Math.max(110, Math.min(240, Math.floor(W / 6)))
      particles = new Array(N).fill(0).map(() => ({
        offset: Math.random(),
        speed: 0.0015 + Math.random() * 0.0009,
        noise: Math.random() < 0.22,
        lane: (Math.random() - 0.5) * 30,
        r: 1.2 + Math.random() * 1.5,
        fall: 30 + Math.random() * 70,
      }))
    }

    const cyOf = () => H * 0.42
    const waveY = (x) => Math.sin(x * 0.011 + frame * 0.01) * 11

    function pos(p, ph) {
      const cy = cyOf()
      const inX = W * 0.04, dnX = W * 0.28, outX = W * 0.98
      if (p.noise) {
        if (ph < 0.22) { const t = ph / 0.22, x = inX + (dnX - inX) * t; return { x, y: cy + p.lane + waveY(x), a: t < 0.1 ? t / 0.1 : 1 } }
        const t = Math.min((ph - 0.22) / 0.18, 1)
        return { x: dnX + 16 * t, y: cy + p.lane + p.fall * ease(t), a: 1 - t, dead: t >= 1 }
      }
      const x = inX + (outX - inX) * ph
      let a = 1
      if (ph < 0.06) a = ph / 0.06; else if (ph > 0.9) a = (1 - ph) / 0.1
      return { x, y: cy + p.lane + waveY(x), a }
    }

    function drawNodes() {
      const cy = cyOf()
      for (const n of NODES) {
        const x = W * n.fx
        const col = n.ai ? AMBER : INDIGO
        if (!reduce) {
          const rip = (frame * 0.6) % 64
          ctx.beginPath(); ctx.arc(x, cy, 11 + rip * 0.5, 0, Math.PI * 2)
          ctx.strokeStyle = `rgba(${col},${Math.max(0, 0.22 - rip / 260)})`; ctx.lineWidth = 1; ctx.stroke()
        }
        ctx.beginPath(); ctx.arc(x, cy, 9, 0, Math.PI * 2)
        ctx.fillStyle = 'rgba(22,23,26,0.85)'; ctx.fill()
        ctx.strokeStyle = `rgba(${col},0.9)`; ctx.lineWidth = 2; ctx.stroke()
        ctx.beginPath(); ctx.arc(x, cy, 3, 0, Math.PI * 2); ctx.fillStyle = `rgba(${col},1)`; ctx.fill()
        ctx.font = '600 13px Inter, sans-serif'; ctx.textAlign = 'center'
        ctx.fillStyle = n.ai ? 'rgba(224,192,138,0.92)' : 'rgba(168,170,177,0.92)'
        ctx.fillText(n.label, x, cy + 42)
      }
    }

    function tick() {
      frame++
      // 透明拖尾淡出(保留毛玻璃)
      ctx.globalCompositeOperation = 'destination-out'
      ctx.fillStyle = 'rgba(0,0,0,0.14)'
      ctx.fillRect(0, 0, W, H)
      ctx.globalCompositeOperation = 'source-over'

      for (const p of particles) {
        const ph = (frame * p.speed + p.offset) % 1
        const s = pos(p, ph)
        if (s.dead) continue
        ctx.beginPath(); ctx.arc(s.x, s.y, p.r, 0, Math.PI * 2)
        ctx.fillStyle = `rgba(${p.noise ? NOISE : INDIGO},${s.a})`
        ctx.fill()
      }
      drawNodes()
      if (!reduce) raf = requestAnimationFrame(tick)
    }

    init()
    ctx.clearRect(0, 0, W, H); drawNodes()
    raf = requestAnimationFrame(tick)
    const onResize = () => { cancelAnimationFrame(raf); init(); raf = requestAnimationFrame(tick) }
    window.addEventListener('resize', onResize)
    return () => { cancelAnimationFrame(raf); window.removeEventListener('resize', onResize) }
  }, [])

  return <div className="w-full" style={{ height: 300 }}><canvas ref={canvasRef} className="block" /></div>
}
