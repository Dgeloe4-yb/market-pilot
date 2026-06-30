import Reveal from './Reveal.jsx'
import ParticlePipeline from './ParticlePipeline.jsx'

/* 招牌屏:「克制地用 AI」——节点流程图 + 声音粒子流过(SVG/SMIL)+ 蓝图描边。
   颗粒度对齐 atypica:命名概念 + 价值话术,不报文件名/温度。
   多数节点=确定性工序(靛蓝),少数=用 AI 判断(琥珀)。 */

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
        <div className="mt-14 overflow-hidden rounded-[28px] border border-white/15 bg-gradient-to-b from-white/[0.08] to-white/[0.02] p-4 shadow-[inset_0_1px_0_rgba(255,255,255,0.14),0_30px_80px_-40px_rgba(0,0,0,0.8)] backdrop-blur-2xl backdrop-saturate-150 sm:p-6">
          <ParticlePipeline />
          {/* 图例 */}
          <div className="mt-4 flex flex-wrap items-center justify-center gap-6 text-[13px]">
            <span className="inline-flex items-center gap-2 text-ink-600"><span className="h-2.5 w-2.5 rounded-full" style={{ background: '#7882e6' }} />确定性工序(可控)</span>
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
