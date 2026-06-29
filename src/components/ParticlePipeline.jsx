import { useEffect, useRef } from 'react'

/* 招牌粒子流水线(Canvas)——「声音 → 真实的人 → 洞察」
   ① 几百个粒子顺曲线流过;去噪处噪声粒子抖落坠散;中段汇聚成点阵真人,再散开继续。
   ② 曲线路径 + 拖尾(半透明清屏)+ 节点涟漪。
   克制:靛蓝单色 + 少量琥珀(用 AI 的节点),深色底,不喧宾夺主。 */

const NODES = [
  { fx: 0.06, label: '采集', ai: false },
  { fx: 0.26, label: '去噪', ai: false },
  { fx: 0.5, label: '真实的人', ai: true },
  { fx: 0.74, label: '作答', ai: true },
  { fx: 0.94, label: '成稿', ai: true },
]

const BG = '11,12,14' // var(--color-canvas) 近似,用于拖尾淡出
const INDIGO = '122,130,230'
const INDIGO_HI = '154,161,238'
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
    let W = 0, H = 0, raf = 0, frame = 0
    let particles = []
    let portrait = []
    const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches

    // 点阵真人(头 + 肩)目标点
    function buildPortrait(cx, cy) {
      const pts = []
      const step = 7
      const headR = Math.min(46, H * 0.16)
      const headCy = cy - headR * 0.7
      for (let y = headCy - headR; y < cy + headR * 1.7; y += step) {
        for (let x = cx - headR * 1.7; x < cx + headR * 1.7; x += step) {
          const dxh = x - cx, dyh = y - headCy
          const inHead = (dxh * dxh) / (headR * headR) + (dyh * dyh) / (headR * headR * 1.15) <= 1
          // 肩部:从 headCy+headR 起向下外扩的圆角梯形
          const shTop = headCy + headR * 0.95
          const t = (y - shTop) / (headR * 1.5)
          const halfW = headR * (1.1 + t * 1.1)
          const inSh = y >= shTop && y < shTop + headR * 1.5 && Math.abs(x - cx) <= halfW
          if (inHead || inSh) pts.push({ x: x + (Math.random() - 0.5) * 2, y: y + (Math.random() - 0.5) * 2 })
        }
      }
      return pts
    }

    function init() {
      const rect = canvas.parentElement.getBoundingClientRect()
      W = rect.width; H = 360
      canvas.width = W * dpr; canvas.height = H * dpr
      canvas.style.width = W + 'px'; canvas.style.height = H + 'px'
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

      const cy = H * 0.42
      portrait = buildPortrait(W * 0.5, cy)

      const N = Math.max(120, Math.min(260, Math.floor(W / 6)))
      particles = new Array(N).fill(0).map((_, i) => {
        const noise = Math.random() < 0.22
        return {
          offset: Math.random(),
          speed: 0.0014 + Math.random() * 0.0008,
          noise,
          lane: (Math.random() - 0.5) * 26,
          target: portrait.length ? portrait[i % portrait.length] : { x: W * 0.5, y: cy },
          r: 1.2 + Math.random() * 1.4,
          fall: 30 + Math.random() * 60,
        }
      })
    }

    const cyOf = () => H * 0.42
    const waveY = (x) => Math.sin(x * 0.012 + frame * 0.01) * 10

    function pos(p, ph) {
      const cy = cyOf()
      const inX = W * 0.06, dnX = W * 0.26, prX = W * 0.5, anX = W * 0.74, outX = W * 0.98
      if (ph < 0.2) { // 采集 → 去噪
        const t = ph / 0.2, x = inX + (dnX - inX) * t
        return { x, y: cy + p.lane + waveY(x), a: t < 0.1 ? t / 0.1 : 1 }
      }
      if (p.noise) { // 噪声抖落
        const t = Math.min((ph - 0.2) / 0.18, 1)
        return { x: dnX + 18 * t, y: cy + p.lane + p.fall * ease(t), a: 1 - t, dead: t >= 1 }
      }
      if (ph < 0.46) { // 去噪 → 汇聚成人
        const t = ease((ph - 0.2) / 0.26)
        return { x: dnX + (p.target.x - dnX) * t, y: (cy + p.lane) + (p.target.y - (cy + p.lane)) * t, a: 1, hi: t > 0.7 }
      }
      if (ph < 0.62) { // 定格成人像
        return { x: p.target.x + (Math.random() - 0.5), y: p.target.y + (Math.random() - 0.5), a: 1, hi: true }
      }
      if (ph < 0.86) { // 散开 → 作答
        const t = ease((ph - 0.62) / 0.24), x = p.target.x + (anX - p.target.x) * t
        return { x, y: p.target.y + ((cy + p.lane + waveY(anX)) - p.target.y) * t, a: 1 }
      }
      // 作答 → 成稿(淡出)
      const t = (ph - 0.86) / 0.14, x = anX + (outX - anX) * t
      return { x, y: cy + p.lane + waveY(x), a: 1 - t }
    }

    function drawNodes() {
      const cy = cyOf()
      for (const n of NODES) {
        const x = W * n.fx
        const col = n.ai ? AMBER : INDIGO
        // 涟漪
        const rip = (frame * 0.6) % 60
        ctx.beginPath(); ctx.arc(x, cy, 11 + rip * 0.5, 0, Math.PI * 2)
        ctx.strokeStyle = `rgba(${col},${Math.max(0, 0.25 - rip / 240)})`; ctx.lineWidth = 1; ctx.stroke()
        // 节点
        ctx.beginPath(); ctx.arc(x, cy, 9, 0, Math.PI * 2)
        ctx.fillStyle = `rgba(${BG},1)`; ctx.fill()
        ctx.strokeStyle = `rgba(${col},0.9)`; ctx.lineWidth = 2; ctx.stroke()
        ctx.beginPath(); ctx.arc(x, cy, 3, 0, Math.PI * 2); ctx.fillStyle = `rgba(${col},1)`; ctx.fill()
        // 标签
        ctx.font = '600 13px Inter, sans-serif'; ctx.textAlign = 'center'
        ctx.fillStyle = n.ai ? 'rgba(224,192,138,0.9)' : 'rgba(168,170,177,0.9)'
        ctx.fillText(n.label, x, cy + 42)
      }
    }

    function tick() {
      frame++
      // 拖尾:半透明铺底
      ctx.fillStyle = `rgba(${BG},${reduce ? 1 : 0.22})`
      ctx.fillRect(0, 0, W, H)

      for (const p of particles) {
        const ph = (frame * p.speed + p.offset) % 1
        const s = pos(p, ph)
        if (s.dead) continue
        const col = p.noise ? NOISE : (s.hi ? INDIGO_HI : INDIGO)
        ctx.beginPath()
        ctx.arc(s.x, s.y, s.hi ? p.r * 1.3 : p.r, 0, Math.PI * 2)
        ctx.fillStyle = `rgba(${col},${s.a})`
        ctx.fill()
      }
      drawNodes()
      if (!reduce) raf = requestAnimationFrame(tick)
    }

    init()
    // 先画一帧(预览/暂停环境也有静态画面)
    ctx.fillStyle = `rgba(${BG},1)`; ctx.fillRect(0, 0, W, H); drawNodes()
    raf = requestAnimationFrame(tick)

    const onResize = () => { cancelAnimationFrame(raf); init(); raf = requestAnimationFrame(tick) }
    window.addEventListener('resize', onResize)
    return () => { cancelAnimationFrame(raf); window.removeEventListener('resize', onResize) }
  }, [])

  return <div className="w-full" style={{ height: 360 }}><canvas ref={canvasRef} className="block" /></div>
}
