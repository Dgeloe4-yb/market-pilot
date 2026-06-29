import BlurText from '../components/BlurText.jsx'
import ShinyText from '../components/ShinyText.jsx'

/* 招牌区 —— 编辑式开场 + 3D 螺旋图片廊（行业图片瓦片绕竖轴盘绕成线圈，整体自转）。
   形态参照：「一条胶片绕着自身转圈」的 helix；纯 CSS 3D（rotateY+translateZ+translateY），
   零重依赖。图片暗化降饱和守深色靛蓝基调。这是「看」不是「用」，与 Home 刻意区隔。 */

// 16 张行业图（public/imgs/solutions/01..16.jpg）+ 标签；瓦片数 > 16 时循环复用，让线圈更密
const TILES = [
  '护肤', '彩妆', '保健', '咖啡', '食品', '宠物', '萌宠', '健身',
  '母婴', '家居', '数码', '时尚', '旅行', '软件', '理财', '出行',
]
const COUNT = 22          // 瓦片总数（>16 循环）
const RADIUS = 280        // 线圈半径
const ANGLE = 50          // 每片角度步进 → 22*50=1100° ≈ 3 圈盘绕
const YSTEP = 17          // 每片竖向步进 → 形成螺旋上升
const Y0 = ((COUNT - 1) * YSTEP) / 2

export default function HeroGallery() {
  return (
    <section id="ch-hero" className="relative mx-auto max-w-5xl px-5 pt-20 pb-8 text-center sm:px-8 sm:pt-24">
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

      {/* 3D 螺旋图片廊 —— 行业图片盘绕自转 */}
      <div className="sol-stage mx-auto mt-10" style={{ height: 460 }}>
        <div className="sol-ring mx-auto" style={{ position: 'absolute', left: '50%', top: '50%', width: 0, height: 0 }}>
          {Array.from({ length: COUNT }).map((_, i) => {
            const idx = i % TILES.length
            const img = `/imgs/solutions/${String(idx + 1).padStart(2, '0')}.jpg`
            return (
              <div
                key={i}
                className="sol-ring-card"
                style={{
                  width: 156,
                  height: 104,
                  marginLeft: -78,
                  marginTop: -52,
                  transform: `rotateY(${i * ANGLE}deg) translateZ(${RADIUS}px) translateY(${i * YSTEP - Y0}px)`,
                }}
              >
                <div className="relative h-full w-full overflow-hidden rounded-xl border border-ink-200 bg-ink-100">
                  <img
                    src={img}
                    alt={TILES[idx]}
                    className="h-full w-full object-cover"
                    style={{ filter: 'saturate(0.85) brightness(0.82) contrast(1.02)' }}
                    onError={(e) => { e.currentTarget.style.opacity = 0 }}
                  />
                  <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-canvas/75 via-transparent to-transparent" />
                  <span className="absolute bottom-1.5 left-2 text-[10.5px] font-700 text-ink-900 drop-shadow">{TILES[idx]}</span>
                </div>
              </div>
            )
          })}
        </div>
      </div>
      <div className="mt-2 text-[12px] text-ink-400">悬停可暂停 · 14 个行业的真实人群（演示图示）</div>
    </section>
  )
}
