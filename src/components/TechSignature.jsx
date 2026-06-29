import Reveal from './Reveal.jsx'

/* 招牌屏:「克制地用 AI」——节点流程图 + 声音粒子流过(SVG/SMIL)+ 蓝图描边。
   颗粒度对齐 atypica:命名概念 + 价值话术,不报文件名/温度。
   多数节点=确定性工序(靛蓝),少数=用 AI 判断(琥珀)。 */

const NODES = [
  { x: 90, label: '采集', ai: false },
  { x: 270, label: '去噪', ai: false },
  { x: 450, label: '提炼画像', ai: true },
  { x: 630, label: '真人作答', ai: true },
  { x: 810, label: '聚合成稿', ai: true },
  { x: 950, label: '脱敏交付', ai: false },
]

export default function TechSignature() {
  return (
    <section id="t-pipeline" className="relative mx-auto max-w-5xl px-5 py-24 sm:px-8">
      <Reveal>
        <div className="text-center">
          <div className="font-mono text-[12px] font-600 uppercase tracking-[0.32em] text-blue-500">03 · Restraint</div>
          <h2 className="mx-auto mt-4 max-w-2xl font-display text-[30px] font-800 tracking-tight text-ink-900 sm:text-[44px]">克制地用 AI</h2>
          <p className="mx-auto mt-4 max-w-xl text-[15px] leading-relaxed text-ink-500">
            同行把一切丢给大模型;我们大部分是确定性工序,只在该判断的地方才交给 AI——所以它不乱编、可追溯。
          </p>
        </div>
      </Reveal>

      <Reveal delay={0.08}>
        <div className="mt-14 rounded-[28px] border border-white/10 bg-white/[0.03] p-6 backdrop-blur-xl sm:p-10">
          <svg viewBox="0 0 1040 220" className="w-full" role="img" aria-label="数据流水线:多数确定性工序,少数用 AI">
            <defs>
              <linearGradient id="rail" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stopColor="#5e6ad2" stopOpacity="0.15" />
                <stop offset="50%" stopColor="#7882e6" stopOpacity="0.5" />
                <stop offset="100%" stopColor="#5e6ad2" stopOpacity="0.15" />
              </linearGradient>
              <filter id="glow" x="-50%" y="-50%" width="200%" height="200%">
                <feGaussianBlur stdDeviation="4" result="b" />
                <feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
              </filter>
            </defs>

            {/* 轨道(蓝图描边自绘) */}
            <line x1="60" y1="110" x2="980" y2="110" stroke="url(#rail)" strokeWidth="2"
              strokeDasharray="920" strokeDashoffset="920" className="tech-draw" />

            {/* 声音粒子流过 */}
            {[0, 1, 2, 3, 4, 5].map((i) => (
              <circle key={i} r="3.5" cy="110" fill="#9aa1ee">
                <animate attributeName="cx" from="60" to="980" dur="3.4s" begin={`${i * 0.55}s`} repeatCount="indefinite" />
                <animate attributeName="opacity" values="0;1;1;0" dur="3.4s" begin={`${i * 0.55}s`} repeatCount="indefinite" />
              </circle>
            ))}

            {/* 节点 */}
            {NODES.map((n) => (
              <g key={n.label}>
                <circle cx={n.x} cy="110" r="11"
                  fill={n.ai ? '#1f1a12' : '#16171a'}
                  stroke={n.ai ? '#e0a44d' : '#5e6ad2'} strokeWidth="2"
                  filter={n.ai ? 'url(#glow)' : undefined} />
                <circle cx={n.x} cy="110" r="3.5" fill={n.ai ? '#e0a44d' : '#7882e6'} />
                <text x={n.x} y="150" textAnchor="middle" className="font-sans" fontSize="13" fontWeight="600"
                  fill={n.ai ? '#e0c08a' : '#a8aab1'}>{n.label}</text>
                {n.ai && <text x={n.x} y="80" textAnchor="middle" fontSize="10" fontWeight="700" fill="#e0a44d" letterSpacing="1">AI</text>}
              </g>
            ))}
          </svg>

          {/* 图例 */}
          <div className="mt-6 flex flex-wrap items-center justify-center gap-6 text-[13px]">
            <span className="inline-flex items-center gap-2 text-ink-600"><span className="h-2.5 w-2.5 rounded-full" style={{ background: '#5e6ad2' }} />确定性工序(可控)</span>
            <span className="inline-flex items-center gap-2 text-ink-600"><span className="h-2.5 w-2.5 rounded-full" style={{ background: '#e0a44d' }} />用 AI 判断(少数关键节点)</span>
          </div>
        </div>
      </Reveal>

      <Reveal delay={0.12}>
        <p className="mx-auto mt-8 max-w-xl text-center text-[14px] leading-relaxed text-ink-400">
          多样性来自上百个真实的人各自表态,而不是把模型「调高随机性」瞎编。
        </p>
      </Reveal>
    </section>
  )
}
