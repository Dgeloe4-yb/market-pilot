import Reveal from './Reveal.jsx'
import ParticlePipeline from './ParticlePipeline.jsx'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'

export default function TechSignature() {
  const { locale } = useLocale()
  const zh = isZh(locale)
  return (
    <section id="t-pipeline" className="relative mx-auto max-w-5xl px-5 py-24 sm:px-8">
      <Reveal>
        <div className="text-center">
          <div className="font-mono text-[12px] font-600 uppercase tracking-[0.32em] text-blue-500">03 · {zh ? '克制' : 'Restraint'}</div>
          <h2 className="mx-auto mt-4 max-w-2xl font-display text-[30px] font-800 tracking-tight text-ink-900 sm:text-[44px]">{zh ? '克制地使用 AI' : 'Use AI with restraint'}</h2>
          <p className="mx-auto mt-4 max-w-xl text-[15px] leading-relaxed text-ink-500">
            {zh ? '系统的大部分步骤都是确定性的，只在需要判断时使用 AI，让输出始终可追溯。' : 'Most of the system is deterministic. AI is used only where judgment is needed, so the output stays traceable.'}
          </p>
        </div>
      </Reveal>

      <Reveal delay={0.08}>
        <div className="mt-14 overflow-hidden rounded-[28px] border border-white/15 bg-gradient-to-b from-white/[0.08] to-white/[0.02] p-4 shadow-[inset_0_1px_0_rgba(255,255,255,0.14),0_30px_80px_-40px_rgba(0,0,0,0.8)] backdrop-blur-2xl backdrop-saturate-150 sm:p-6">
          <ParticlePipeline />
          {/* 图例 */}
          <div className="mt-4 flex flex-wrap items-center justify-center gap-6 text-[13px]">
            <span className="inline-flex items-center gap-2 text-ink-600"><span className="h-2.5 w-2.5 rounded-full" style={{ background: '#7882e6' }} />{zh ? '确定性步骤' : 'Deterministic steps'}</span>
            <span className="inline-flex items-center gap-2 text-ink-600"><span className="h-2.5 w-2.5 rounded-full" style={{ background: '#e0a44d' }} />{zh ? 'AI 判断' : 'AI judgment'}</span>
          </div>
        </div>
      </Reveal>

      <Reveal delay={0.12}>
        <p className="mx-auto mt-8 max-w-xl text-center text-[14px] leading-relaxed text-ink-400">
          {zh ? '多样性来自许多有真实依据的受访者，而不是调高模型随机性。' : 'Diversity comes from many grounded respondents, not from turning up model randomness.'}
        </p>
      </Reveal>
    </section>
  )
}
