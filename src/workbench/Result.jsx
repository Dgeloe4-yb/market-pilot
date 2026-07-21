import { useState } from 'react'
import { motion } from 'framer-motion'
import { normalizeCounts } from './segmentCounts.js'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'

function Section({ id, title, children }) {
  return (
    <div id={id} className="mt-4 scroll-mt-2 rounded-2xl border border-ink-200 bg-surface p-4">
      <div className="mb-2.5 text-[12px] font-700 text-ink-600">{title}</div>
      {children}
    </div>
  )
}

function Voice({ v, zh }) {
  return (
    <div className="rounded-2xl border border-ink-200 bg-surface p-3.5">
      <div className="flex items-start gap-2.5">
        {v.avatar && <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl border border-ink-200 bg-ink-50"><img src={v.avatar} alt="" className="h-7 w-7 object-contain opacity-90 invert" /></div>}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            {v.is_practitioner && <span className="rounded-full bg-blue-100 px-2 py-0.5 text-[11px] font-700 text-blue-700">{zh ? '从业者' : 'Practitioner'}</span>}
            {v.persona_id && <span className="rounded-full bg-ink-100 px-2 py-0.5 text-[11px] font-700 text-ink-500">{v.persona_id}</span>}
            <span className="font-mono text-[11.5px] text-ink-400">{v.masked_nick}</span>
            <span className="text-[11.5px] text-ink-400">· {v.置信}</span>
          </div>
          {v.表态 && <p className="mt-2 text-[13.5px] leading-relaxed text-ink-700">{v.表态}</p>}
          {v.证据 && <p className="mt-1.5 text-[12px] leading-relaxed text-ink-400">{zh ? '依据' : 'Basis'}: {v.证据}</p>}
        </div>
      </div>
    </div>
  )
}

const TOC = [
  ['s-sum', 'Executive summary'], ['s-find', 'Key findings'], ['s-sent', 'Core concerns'], ['s-dim', 'Dimension deep dive'],
  ['s-seg', 'Segments'], ['s-cons', 'Consensus / tension'], ['s-or', 'Opportunities / risks'], ['s-quote', 'Selected quotes'],
  ['s-voice', 'Representative voices'], ['s-adv', 'Actions'], ['s-lim', 'Limits'],
]
const ZH_TOC = [['s-sum', '执行摘要'], ['s-find', '关键发现'], ['s-sent', '核心关注'], ['s-dim', '维度深挖'], ['s-seg', '人群分层'], ['s-cons', '共识与争议'], ['s-or', '机会与风险'], ['s-quote', '精选原话'], ['s-voice', '代表性声音'], ['s-adv', '行动建议'], ['s-lim', '局限']]

export default function Result({ data }) {
  const { locale } = useLocale()
  const zh = isZh(locale)
  const toc = zh ? ZH_TOC : TOC
  const [expanded, setExpanded] = useState(false)
  const dim = data.dimensions || {}
  const voices = data.voices || []
  const all = data.all_voices || []
  const rep = data.report || {}
  const segments = normalizeCounts(rep.分群解读 || [], 200)
  const jump = (id) => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })

  return (
    <div className="relative flex h-full flex-col overflow-y-auto pr-1">
      {/* 小节锚点 TOC */}
      <div className="sticky top-0 z-10 -mx-1 mb-1 flex flex-wrap gap-1.5 bg-canvas/90 px-1 py-2 backdrop-blur">
        {toc.map(([id, t]) => <button key={id} onClick={() => jump(id)} className="rounded-full border border-ink-200 bg-surface px-2.5 py-1 text-[11.5px] text-ink-500 hover:border-blue-200 hover:text-blue-600">{t}</button>)}
      </div>

      {/* 执行摘要 */}
      <div id="s-sum" className="scroll-mt-12 rounded-3xl border-2 border-blue-200 bg-surface p-5 shadow-[0_0_0_4px_rgba(0, 0, 0,0.04)]">
        <div className="text-[11px] font-700 uppercase tracking-[0.18em] text-blue-500">{zh ? '研究洞察 · 执行摘要' : 'Research insight · Executive summary'}</div>
        <p className="mt-2 text-[15px] leading-[1.75] text-ink-800">{rep.executive_summary || rep.执行摘要 || data.summary}</p>
        {data.practitioner_note && <div className="mt-3 rounded-xl border border-blue-100 bg-blue-50/60 px-3.5 py-2.5 text-[12.5px] text-blue-700">{data.practitioner_note}</div>}
      </div>

      {/* 关键发现 */}
      {rep.关键发现?.length > 0 && (
        <Section id="s-find" title={zh ? '关键发现' : 'Key findings'}>
          <ul className="space-y-1.5">
            {rep.关键发现.map((f, i) => (
              <li key={i} className="flex gap-2 text-[13.5px] leading-relaxed text-ink-700"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-blue-500" />{f}</li>
            ))}
          </ul>
        </Section>
      )}

      {/* 核心关注点 */}
      <div id="s-sent" className="mt-4 scroll-mt-12 rounded-2xl border border-ink-200 bg-surface p-4">
        <div className="mb-2.5 text-[12px] font-700 text-ink-600">{zh ? '核心关注' : 'Core concerns'}</div>
        <div className="flex flex-wrap gap-1.5">{(dim.关注点 || []).slice(0, 8).map((d, i) => <span key={i} className="rounded-full border border-blue-100 bg-blue-50 px-2.5 py-0.5 text-[12px] text-blue-700">{d.name} <b>{d.count}</b></span>)}</div>
        {data.aspects_uncovered && <div className="mt-2.5 rounded-lg border border-blue-200 bg-blue-50/60 px-2.5 py-2 text-[11.5px] leading-snug text-blue-700">{data.aspects_uncovered}</div>}
      </div>

      {/* 分维度深挖 */}
      {rep.维度深挖?.length > 0 && (
        <Section id="s-dim" title={zh ? '维度深挖' : 'Dimension deep dive'}>
          <div className="space-y-3">
            {rep.维度深挖.map((d, i) => (
              <div key={i} className="rounded-xl border border-ink-100 bg-ink-50/50 p-3">
                <div className="text-[13px] font-700 text-ink-800">{d.维度}</div>
                <p className="mt-1 text-[13px] leading-relaxed text-ink-600">{d.解读}</p>
                {d.代表原话?.length > 0 && <div className="mt-2 space-y-1">{d.代表原话.slice(0, 4).map((q, k) => <div key={k} className="rounded-lg bg-surface px-2.5 py-1.5 text-[12px] text-ink-500">“{q}”</div>)}</div>}
              </div>
            ))}
          </div>
        </Section>
      )}

      {/* 分群解读 */}
      {segments.length > 0 && (
        <Section id="s-seg" title={zh ? '按决策阶段解读人群' : 'Segment reading by decision stage'}>
          <div className="space-y-2">
            {segments.map((g, i) => (
              <div key={i} className="flex gap-3 text-[13px]"><span className="shrink-0 rounded-full bg-blue-50 px-2.5 py-0.5 font-700 text-blue-700">{g.群体}{g.displayN != null && <span className="font-500"> · {g.displayN} {zh ? '人' : 'people'}</span>}</span><span className="leading-relaxed text-ink-600">{g.解读}</span></div>
            ))}
          </div>
        </Section>
      )}

      {/* 共识 vs 争议 */}
      {(rep.共识与争议?.共识 || rep.共识与争议?.争议) && (
        <div id="s-cons" className="mt-4 grid scroll-mt-12 grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="rounded-2xl border border-blue-100 bg-blue-50/40 p-4"><div className="mb-1.5 text-[12px] font-700 text-blue-700">{zh ? '共识' : 'Consensus'}</div><p className="text-[13px] leading-relaxed text-ink-700">{rep.共识与争议.共识 || '—'}</p></div>
          <div className="rounded-2xl border border-ink-200 bg-surface p-4"><div className="mb-1.5 text-[12px] font-700 text-ink-600">{zh ? '争议' : 'Tension'}</div><p className="text-[13px] leading-relaxed text-ink-700">{rep.共识与争议.争议 || '—'}</p></div>
        </div>
      )}

      {/* 机会与风险 */}
      {(rep.机会与风险?.机会?.length > 0 || rep.机会与风险?.风险?.length > 0) && (
        <div id="s-or" className="mt-4 grid scroll-mt-12 grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="rounded-2xl border border-blue-100 bg-surface p-4">
            <div className="mb-2 text-[12px] font-700 text-blue-700">{zh ? '机会' : 'Opportunities'}</div>
            <ul className="space-y-1.5">{(rep.机会与风险.机会 || []).map((s, i) => <li key={i} className="flex gap-2 text-[13px] leading-relaxed text-ink-700"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-blue-500" />{s}</li>)}</ul>
          </div>
          <div className="rounded-2xl border border-ink-200 bg-surface p-4">
            <div className="mb-2 text-[12px] font-700 text-ink-600">{zh ? '风险' : 'Risks'}</div>
            <ul className="space-y-1.5">{(rep.机会与风险.风险 || []).map((s, i) => <li key={i} className="flex gap-2 text-[13px] leading-relaxed text-ink-700"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-ink-400" />{s}</li>)}</ul>
          </div>
        </div>
      )}

      {/* 金句墙 */}
      {rep.金句墙?.length > 0 && (
        <Section id="s-quote" title={zh ? '精选受访者原话' : 'Selected respondent quotes'}>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {rep.金句墙.map((q, i) => (
              <div key={i} className="rounded-xl border border-ink-100 bg-ink-50/50 p-3">
                <p className="mt-1.5 text-[13px] leading-relaxed text-ink-700">“{q.quote}”</p>
              </div>
            ))}
          </div>
        </Section>
      )}

      {/* 代表性声音 */}
      <Section id="s-voice" title={<span>{zh ? '代表性声音' : 'Representative voices'} <span className="font-500 text-ink-400">· {zh ? '平衡呈现整体模式' : 'balanced to reflect the overall pattern'}</span></span>}>
        <div className="space-y-2.5">{voices.map((v, i) => <Voice key={i} v={v} zh={zh} />)}</div>
        {all.length > voices.length && <button onClick={() => setExpanded((e) => !e)} className="mt-3 w-full rounded-xl border border-blue-200 bg-blue-50/50 py-2.5 text-[13px] font-600 text-blue-600 hover:bg-blue-50">{expanded ? (zh ? '收起' : 'Collapse') : (zh ? `查看全部 ${all.length} 位受访者回答` : `Show all ${all.length} respondent answers`)}</button>}
        {expanded && <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="mt-3 space-y-2.5">{all.map((v, i) => <Voice key={i} v={v} zh={zh} />)}</motion.div>}
      </Section>

      {/* 行动建议 */}
      {rep.建议?.length > 0 && (
        <Section id="s-adv" title={zh ? '行动建议' : 'Recommended actions'}>
          <ol className="space-y-2">{rep.建议.map((s, i) => <li key={i} className="flex gap-2.5 text-[13px] leading-relaxed text-ink-700"><span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full bg-blue-500 text-[11px] font-700 text-white">{i + 1}</span><span>{s}</span></li>)}</ol>
        </Section>
      )}

      {/* 局限 */}
      {(rep.局限 || data.honesty) && (
        <div id="s-lim" className="mt-4 mb-2 scroll-mt-12 rounded-2xl border border-dashed border-ink-200 bg-ink-50/40 p-4 text-[12.5px] leading-relaxed text-ink-500">
          <span className="font-700 text-ink-600">{zh ? '局限：' : 'Limits: '}</span>{rep.局限}{data.honesty ? ` (${data.honesty})` : ''}
        </div>
      )}
    </div>
  )
}
