import { useState } from 'react'
import { motion } from 'framer-motion'

const ATT = {
  正面: { bar: 'bg-blue-500', chip: 'bg-blue-50 text-blue-700' },
  中性: { bar: 'bg-ink-300', chip: 'bg-ink-100 text-ink-600' },
  负面: { bar: 'bg-ink-600', chip: 'bg-ink-200 text-ink-800' },
  无相关经验: { bar: 'bg-ink-100', chip: 'bg-ink-50 text-ink-400' },
}

function Bar({ t }) {
  const total = Object.values(t).reduce((a, b) => a + b, 0) || 1
  const segs = ['正面', '中性', '负面', '无相关经验']
  return (
    <div>
      <div className="flex h-3.5 overflow-hidden rounded-full bg-ink-100">
        {segs.map((k) => t[k] ? <span key={k} className={ATT[k].bar} style={{ width: `${(t[k] / total) * 100}%` }} title={`${k} ${t[k]}`} /> : null)}
      </div>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-ink-500">
        {segs.map((k) => <span key={k} className="inline-flex items-center gap-1.5"><span className={`h-2 w-2 rounded-full ${ATT[k].bar}`} /> {k} <b className="text-ink-700">{t[k]}</b></span>)}
      </div>
    </div>
  )
}

function Section({ id, title, children }) {
  return (
    <div id={id} className="mt-4 scroll-mt-2 rounded-2xl border border-ink-200 bg-surface p-4">
      <div className="mb-2.5 text-[12px] font-700 text-ink-600">{title}</div>
      {children}
    </div>
  )
}

function MiniPN({ pn }) {
  if (!pn) return null
  const tot = (pn.正 || 0) + (pn.负 || 0) + (pn.中 || 0) || 1
  const seg = [['正', pn.正 || 0, 'bg-blue-500'], ['中', pn.中 || 0, 'bg-ink-300'], ['负', pn.负 || 0, 'bg-ink-600']]
  return (
    <span className="ml-2 inline-flex items-center gap-1 align-middle">
      <span className="inline-flex h-2 w-16 overflow-hidden rounded-full bg-ink-100">{seg.map(([k, v, c]) => v ? <span key={k} className={c} style={{ width: `${v / tot * 100}%` }} /> : null)}</span>
      <span className="text-[11px] text-ink-400">正{pn.正 ?? 0}/中{pn.中 ?? 0}/负{pn.负 ?? 0}</span>
    </span>
  )
}

function Voice({ v }) {
  const att = ATT[v.态度] || ATT.无相关经验
  return (
    <div className="rounded-2xl border border-ink-200 bg-surface p-3.5">
      <div className="flex flex-wrap items-center gap-2">
        <span className={`rounded-full px-2 py-0.5 text-[11px] font-700 ${att.chip}`}>{v.态度}</span>
        {v.is_practitioner && <span className="rounded-full bg-blue-100 px-2 py-0.5 text-[11px] font-700 text-blue-700">从业者</span>}
        <b className="text-[13.5px] text-ink-800">{v.label}</b>
        <span className="font-mono text-[11.5px] text-ink-400">{v.masked_nick}</span>
        <span className="text-[11.5px] text-ink-400">· {v.置信}</span>
      </div>
      {v.表态 && <p className="mt-2 text-[13.5px] leading-relaxed text-ink-700">{v.表态}</p>}
      {v.证据 && <p className="mt-1.5 text-[12px] leading-relaxed text-ink-400">证据：{v.证据}</p>}
    </div>
  )
}

const TOC = [
  ['s-sum', '执行摘要'], ['s-find', '关键发现'], ['s-sent', '倾向/关注点'], ['s-dim', '分维度深挖'],
  ['s-seg', '分群解读'], ['s-cons', '共识/争议'], ['s-or', '机会与风险'], ['s-quote', '金句墙'],
  ['s-voice', '代表声音'], ['s-adv', '行动建议'], ['s-lim', '局限'],
]

export default function Result({ data }) {
  const [expanded, setExpanded] = useState(false)
  const dim = data.dimensions || {}
  const voices = data.voices || []
  const all = data.all_voices || []
  const rep = data.report || {}
  const jump = (id) => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })

  return (
    <div className="relative flex h-full flex-col overflow-y-auto pr-1">
      {/* 小节锚点 TOC */}
      <div className="sticky top-0 z-10 -mx-1 mb-1 flex flex-wrap gap-1.5 bg-canvas/90 px-1 py-2 backdrop-blur">
        {TOC.map(([id, t]) => <button key={id} onClick={() => jump(id)} className="rounded-full border border-ink-200 bg-surface px-2.5 py-1 text-[11.5px] text-ink-500 hover:border-blue-200 hover:text-blue-600">{t}</button>)}
      </div>

      {/* 执行摘要 */}
      <div id="s-sum" className="scroll-mt-12 rounded-3xl border-2 border-blue-200 bg-surface p-5 shadow-[0_0_0_4px_rgba(0,102,255,0.04)]">
        <div className="text-[11px] font-700 uppercase tracking-[0.18em] text-blue-500">研究洞察 · 执行摘要</div>
        <p className="mt-2 text-[15px] leading-[1.75] text-ink-800">{rep.执行摘要 || data.summary}</p>
        {data.practitioner_note && <div className="mt-3 rounded-xl border border-blue-100 bg-blue-50/60 px-3.5 py-2.5 text-[12.5px] text-blue-700">{data.practitioner_note}</div>}
      </div>

      {/* 关键发现 */}
      {rep.关键发现?.length > 0 && (
        <Section id="s-find" title="关键发现">
          <ul className="space-y-1.5">
            {rep.关键发现.map((f, i) => (
              <li key={i} className="flex gap-2 text-[13.5px] leading-relaxed text-ink-700"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-blue-500" />{f}</li>
            ))}
          </ul>
        </Section>
      )}

      {/* 倾向 + 关注点 */}
      <div id="s-sent" className="mt-4 grid scroll-mt-12 grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="rounded-2xl border border-ink-200 bg-surface p-4">
          <div className="mb-3 text-[12px] font-700 text-ink-600">整体倾向</div><Bar t={dim.倾向 || {}} />
        </div>
        <div className="rounded-2xl border border-ink-200 bg-surface p-4">
          <div className="mb-2.5 text-[12px] font-700 text-ink-600">核心关注点</div>
          <div className="flex flex-wrap gap-1.5">{(dim.关注点 || []).slice(0, 8).map((d, i) => <span key={i} className="rounded-full border border-blue-100 bg-blue-50 px-2.5 py-0.5 text-[12px] text-blue-700">{d.name} <b>{d.count}</b></span>)}</div>
          {data.aspects_uncovered && <div className="mt-2.5 rounded-lg border border-blue-200 bg-blue-50/60 px-2.5 py-2 text-[11.5px] leading-snug text-blue-700">{data.aspects_uncovered}</div>}
        </div>
      </div>

      {/* 分维度深挖 */}
      {rep.维度深挖?.length > 0 && (
        <Section id="s-dim" title="分维度深挖">
          <div className="space-y-3">
            {rep.维度深挖.map((d, i) => (
              <div key={i} className="rounded-xl border border-ink-100 bg-ink-50/50 p-3">
                <div className="text-[13px] font-700 text-ink-800">{d.维度}<MiniPN pn={d.正负} /></div>
                <p className="mt-1 text-[13px] leading-relaxed text-ink-600">{d.解读}</p>
                {d.代表原话?.length > 0 && <div className="mt-2 space-y-1">{d.代表原话.slice(0, 4).map((q, k) => <div key={k} className="rounded-lg bg-surface px-2.5 py-1.5 text-[12px] text-ink-500">“{q}”</div>)}</div>}
              </div>
            ))}
          </div>
        </Section>
      )}

      {/* 分群解读 */}
      {rep.分群解读?.length > 0 && (
        <Section id="s-seg" title="分群解读（按决策阶段）">
          <div className="space-y-2">
            {rep.分群解读.map((g, i) => (
              <div key={i} className="flex gap-3 text-[13px]"><span className="shrink-0 rounded-full bg-blue-50 px-2.5 py-0.5 font-700 text-blue-700">{g.群体}{g.n != null && <span className="font-500"> · {g.n}人</span>}</span><span className="leading-relaxed text-ink-600">{g.解读}</span></div>
            ))}
          </div>
        </Section>
      )}

      {/* 共识 vs 争议 */}
      {(rep.共识与争议?.共识 || rep.共识与争议?.争议) && (
        <div id="s-cons" className="mt-4 grid scroll-mt-12 grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="rounded-2xl border border-blue-100 bg-blue-50/40 p-4"><div className="mb-1.5 text-[12px] font-700 text-blue-700">共识点</div><p className="text-[13px] leading-relaxed text-ink-700">{rep.共识与争议.共识 || '—'}</p></div>
          <div className="rounded-2xl border border-ink-200 bg-surface p-4"><div className="mb-1.5 text-[12px] font-700 text-ink-600">争议点</div><p className="text-[13px] leading-relaxed text-ink-700">{rep.共识与争议.争议 || '—'}</p></div>
        </div>
      )}

      {/* 机会与风险 */}
      {(rep.机会与风险?.机会?.length > 0 || rep.机会与风险?.风险?.length > 0) && (
        <div id="s-or" className="mt-4 grid scroll-mt-12 grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="rounded-2xl border border-blue-100 bg-surface p-4">
            <div className="mb-2 text-[12px] font-700 text-blue-700">商业机会</div>
            <ul className="space-y-1.5">{(rep.机会与风险.机会 || []).map((s, i) => <li key={i} className="flex gap-2 text-[13px] leading-relaxed text-ink-700"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-blue-500" />{s}</li>)}</ul>
          </div>
          <div className="rounded-2xl border border-ink-200 bg-surface p-4">
            <div className="mb-2 text-[12px] font-700 text-ink-600">潜在风险</div>
            <ul className="space-y-1.5">{(rep.机会与风险.风险 || []).map((s, i) => <li key={i} className="flex gap-2 text-[13px] leading-relaxed text-ink-700"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-ink-400" />{s}</li>)}</ul>
          </div>
        </div>
      )}

      {/* 金句墙 */}
      {rep.金句墙?.length > 0 && (
        <Section id="s-quote" title="金句墙 · 真实原话集锦（已脱敏）">
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {rep.金句墙.map((q, i) => (
              <div key={i} className="rounded-xl border border-ink-100 bg-ink-50/50 p-3">
                <span className={`rounded-full px-1.5 text-[10.5px] font-700 ${(ATT[q.att] || ATT.中性).chip}`}>{q.att}</span>
                <p className="mt-1.5 text-[13px] leading-relaxed text-ink-700">“{q.quote}”</p>
                <div className="mt-1 text-[11px] text-ink-400">— {q.label}</div>
              </div>
            ))}
          </div>
        </Section>
      )}

      {/* 代表性声音 */}
      <Section id="s-voice" title={<span>代表性声音 · 已脱敏 <span className="font-500 text-ink-400">· 镜像真实倾向分布</span></span>}>
        <div className="space-y-2.5">{voices.map((v, i) => <Voice key={i} v={v} />)}</div>
        {all.length > voices.length && <button onClick={() => setExpanded((e) => !e)} className="mt-3 w-full rounded-xl border border-blue-200 bg-blue-50/50 py-2.5 text-[13px] font-600 text-blue-600 hover:bg-blue-50">{expanded ? '收起' : `展开全部 ${all.length} 位虚拟用户作答（脱敏）`}</button>}
        {expanded && <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="mt-3 space-y-2.5">{all.map((v, i) => <Voice key={i} v={v} />)}</motion.div>}
      </Section>

      {/* 行动建议 */}
      {rep.建议?.length > 0 && (
        <Section id="s-adv" title="行动建议">
          <ol className="space-y-2">{rep.建议.map((s, i) => <li key={i} className="flex gap-2.5 text-[13px] leading-relaxed text-ink-700"><span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full bg-blue-500 text-[11px] font-700 text-white">{i + 1}</span><span>{s}</span></li>)}</ol>
        </Section>
      )}

      {/* 局限 */}
      {(rep.局限 || data.honesty) && (
        <div id="s-lim" className="mt-4 mb-2 scroll-mt-12 rounded-2xl border border-dashed border-ink-200 bg-ink-50/40 p-4 text-[12.5px] leading-relaxed text-ink-500">
          <span className="font-700 text-ink-600">局限与诚实边界：</span>{rep.局限}{data.honesty ? `（${data.honesty}）` : ''}
        </div>
      )}
    </div>
  )
}
