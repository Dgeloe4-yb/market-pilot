import BlurText from '../components/BlurText.jsx'
import ShinyText from '../components/ShinyText.jsx'
import { GALLERY_CARDS } from './data.js'

/* 招牌区 —— 编辑式开场 + 3D 螺旋画廊（场景成品卡绕圆柱自转，hover 暂停）。
   纯 CSS 3D（perspective + rotateY/translateZ），零重依赖；卡片暗化单色守基调。
   这是「看」不是「用」——与 Home 的提问入口刻意区隔。 */

const RADIUS = 330
const dotColor = { pos: 'bg-blue-500', neu: 'bg-ink-400', neg: 'bg-ink-600' }

function DistBar({ dist }) {
  const [p, n, g] = dist
  return (
    <div className="mt-3 flex h-1.5 overflow-hidden rounded-full bg-ink-100">
      <span className="bg-blue-500" style={{ width: `${p}%` }} />
      <span className="bg-ink-400" style={{ width: `${n}%` }} />
      <span className="bg-ink-300" style={{ width: `${g}%` }} />
    </div>
  )
}

function OutcomeCard({ c }) {
  return (
    <div className="flex h-full flex-col rounded-2xl border border-ink-200 bg-surface/90 p-4 shadow-[0_24px_60px_-30px_rgba(0,0,0,0.8)] backdrop-blur-sm">
      <div className="flex items-center justify-between">
        <span className="rounded-md bg-blue-50 px-2 py-0.5 text-[10.5px] font-600 text-blue-400">{c.cat}</span>
        <span className="font-mono text-[10px] text-ink-400">{c.platform}</span>
      </div>
      <div className="mt-3 text-[14.5px] font-700 leading-snug text-ink-900">{c.headline}</div>
      <div className="mt-2 text-[12px] italic leading-relaxed text-ink-500">{c.quote}</div>
      <div className="mt-auto pt-3">
        <DistBar dist={c.dist} />
        <div className="mt-2 flex items-center justify-between text-[9.5px] text-ink-400">
          <span className="font-mono">演示 · 已脱敏</span>
          <span>正 {c.dist[0]}% · 负 {c.dist[2]}%</span>
        </div>
      </div>
    </div>
  )
}

export default function HeroGallery() {
  const n = GALLERY_CARDS.length
  return (
    <section id="ch-hero" className="relative mx-auto max-w-5xl px-5 pt-20 pb-6 text-center sm:px-8 sm:pt-24">
      {/* 靛蓝辉光 */}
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
        从创意到定价、从受众到竞品 —— <span className="text-ink-300">7 类研究目的、14 个行业</span>，
        每个营销决策都能先问一群真实仿真用户。下面这些，是它跑出来的样子。
      </p>

      {/* 3D 螺旋画廊 */}
      <div className="sol-stage mx-auto mt-12" style={{ height: 420 }}>
        <div className="sol-ring mx-auto" style={{ position: 'absolute', left: '50%', top: '50%', width: 0, height: 0 }}>
          {GALLERY_CARDS.map((c, i) => {
            const angle = (360 / n) * i
            return (
              <div
                key={i}
                className="sol-ring-card group"
                style={{
                  width: 210,
                  height: 250,
                  marginLeft: -105,
                  marginTop: -125,
                  transform: `rotateY(${angle}deg) translateZ(${RADIUS}px)`,
                }}
              >
                <OutcomeCard c={c} />
              </div>
            )
          })}
        </div>
      </div>
      <div className="mt-4 text-[12px] text-ink-400">悬停可暂停 · 每张都是一个场景跑出的洞察预览（演示·已脱敏）</div>
    </section>
  )
}
