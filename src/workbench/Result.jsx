import { useState } from 'react'
import { motion } from 'framer-motion'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'
import EvidenceDrawer from '../research/EvidenceDrawer.jsx'
import ResponsesPanel from '../research/ResponsesPanel.jsx'
import { actualSegments, confidenceLabel, evidenceStatusLabel, findingAudience, simulatedResponseLabel } from '../research/reportStats.js'

function Section({ id, title, children }) {
  return (
    <section id={id} className="mt-4 scroll-mt-12 rounded-2xl border border-ink-200 bg-surface p-4">
      <div className="mb-2.5 text-[12px] font-700 text-ink-600">{title}</div>
      {children}
    </section>
  )
}

function SimulatedResponse({ response, zh }) {
  const text = response.response_text || response.表态 || response.quote || String(response)
  const confidence = response.confidence || response.置信
  return (
    <article className="rounded-xl border border-ink-100 bg-ink-50/50 p-3">
      <div className="flex flex-wrap items-center gap-2 text-[10.5px] text-ink-400">
        <span className="font-700 text-blue-700">{zh ? '人设模拟回答' : 'Persona-simulated response'}</span>
        {response.persona_type_label && <span>· {response.persona_type_label}</span>}
        {confidence && <span>· {zh ? '置信度' : 'Confidence'}: {confidenceLabel(confidence, zh ? 'zh-CN' : 'en')}</span>}
      </div>
      <p className="mt-1.5 text-[13px] leading-relaxed text-ink-700">“{text}”</p>
      {response.uncertainty && <p className="mt-1 text-[11.5px] text-ink-400">{zh ? '不确定性' : 'Uncertainty'}: {response.uncertainty}</p>}
    </article>
  )
}

function M3Report({ data, report, locale }) {
  const zh = isZh(locale)
  const [selectedFinding, setSelectedFinding] = useState(null)
  const [evidenceId, setEvidenceId] = useState(null)
  const stats = report.viewpoint_stats || { denominator: 0, groups: [] }
  const groups = actualSegments(stats.groups || [], stats.denominator || 0)
  const studyRunId = data.study_run_id || null

  return (
    <div className="relative flex h-full flex-col overflow-y-auto pr-1">
      <div className="rounded-3xl border-2 border-blue-200 bg-surface p-5 shadow-[0_0_0_4px_rgba(0,0,0,0.04)]">
        <div className="text-[11px] font-700 uppercase tracking-[0.18em] text-blue-500">{zh ? '研究洞察 · 核心判断' : 'Research insight · Core judgment'}</div>
        <p className="mt-2 text-[15px] leading-[1.75] text-ink-800">{report.core_judgment}</p>
      </div>

      <Section title={zh ? `实际回答分布 · 分母 ${stats.denominator}` : `Actual response distribution · denominator ${stats.denominator}`}>
        <div className="space-y-2">
          {groups.map((group) => (
            <div key={group.tag} className="grid grid-cols-[1fr_auto] gap-3 text-[13px]">
              <span className="text-ink-700">{group.tag}</span>
              <span className="font-mono text-ink-500">{group.count} / {stats.denominator} · {group.percentage}%</span>
            </div>
          ))}
          {groups.length === 0 && <p className="text-[12.5px] text-ink-400">{zh ? '没有可展示的成功回答分组。' : 'No successful-response group is available.'}</p>}
        </div>
      </Section>

      <Section title={zh ? `研究发现 · ${report.findings?.length || 0}` : `Findings · ${report.findings?.length || 0}`}>
        <div className="space-y-2.5">
          {(report.findings || []).map((finding, index) => {
            const audience = findingAudience(finding.persona_type_breakdown, locale)
            const active = selectedFinding === index
            return (
              <article key={finding.finding_id || index} className="rounded-xl border border-ink-100 bg-ink-50/50 p-3">
                <button type="button" onClick={() => { setSelectedFinding(active ? null : index); setEvidenceId(null) }} className="w-full text-left">
                  <div className="flex flex-wrap items-center gap-2 text-[10.5px]">
                    <span className={`rounded-full px-2 py-0.5 font-700 ${audience.kind === 'custom' ? 'bg-ink-200 text-ink-600' : 'bg-blue-100 text-blue-700'}`}>{audience.label}</span>
                    <span className="text-ink-400">{evidenceStatusLabel(finding.evidence_status, locale)}</span>
                  </div>
                  <p className="mt-2 text-[13.5px] font-600 leading-relaxed text-ink-800">{finding.statement}</p>
                  <p className="mt-1 text-[12.5px] leading-relaxed text-ink-600">{finding.business_implication}</p>
                  <div className="mt-2 flex flex-wrap gap-3 text-[11px] text-ink-400">
                    <span>{zh ? '真实人设' : 'Real Personas'}: {finding.persona_type_breakdown?.real ?? 0}</span>
                    <span>{zh ? '自建人设' : 'Custom Personas'}: {finding.persona_type_breakdown?.custom ?? 0}</span>
                    <span>{active ? (zh ? '收起下钻' : 'Collapse drill-down') : (zh ? '查看回答与证据' : 'View responses and evidence')}</span>
                  </div>
                </button>
                {active && (
                  <div className="mt-3 border-t border-ink-100 pt-3">
                    {finding.scope_text && <p className="mb-3 text-[11.5px] text-ink-500">{zh ? '适用边界' : 'Scope'}: {finding.scope_text}</p>}
                    {finding.evidence_ids?.length > 0 && (
                      <div className="mb-3 flex flex-wrap gap-2">
                        {finding.evidence_ids.map((id, evidenceIndex) => (
                          <button key={id} type="button" onClick={() => setEvidenceId(id)} className="text-[11px] text-blue-600 hover:underline">
                            {zh ? `查看来源证据 ${evidenceIndex + 1}` : `View source evidence ${evidenceIndex + 1}`}
                          </button>
                        ))}
                      </div>
                    )}
                    <ResponsesPanel studyRunId={studyRunId} finding={finding} locale={locale} />
                    <EvidenceDrawer studyRunId={studyRunId} evidenceId={evidenceId} locale={locale} onClose={() => setEvidenceId(null)} />
                  </div>
                )}
              </article>
            )
          })}
        </div>
      </Section>

      {report.representative_simulated_responses?.length > 0 && (
        <Section title={simulatedResponseLabel(locale)}>
          <div className="space-y-2">{report.representative_simulated_responses.map((response, index) => <SimulatedResponse key={response.panel_member_id || index} response={response} zh={zh} />)}</div>
        </Section>
      )}

      {report.recommended_actions?.length > 0 && (
        <Section title={zh ? '行动建议' : 'Recommended actions'}>
          <ol className="space-y-2">{report.recommended_actions.map((action, index) => <li key={index} className="flex gap-2.5 text-[13px] leading-relaxed text-ink-700"><span className="font-700 text-blue-500">{index + 1}.</span>{action}</li>)}</ol>
        </Section>
      )}
      {report.research_boundaries?.length > 0 && (
        <Section title={zh ? '研究边界' : 'Research boundaries'}>
          <ul className="space-y-1.5">{report.research_boundaries.map((boundary, index) => <li key={index} className="text-[12.5px] leading-relaxed text-ink-500">{boundary}</li>)}</ul>
        </Section>
      )}
    </div>
  )
}

function LegacyReport({ data, report, locale }) {
  const zh = isZh(locale)
  const [expanded, setExpanded] = useState(false)
  const dimensions = data.dimensions || {}
  const voices = data.voices || []
  const allVoices = data.all_voices || []
  const rawSegments = report.分群解读 || []
  const denominator = rawSegments.reduce((sum, group) => sum + (Number.isInteger(group.n) ? group.n : 0), 0)
  const segments = actualSegments(rawSegments.map((group) => ({ ...group, count: Number.isInteger(group.n) ? group.n : 0 })), denominator)
  const opportunities = report.机会与风险?.机会 || []
  const risks = report.机会与风险?.风险 || []

  return (
    <div className="relative flex h-full flex-col overflow-y-auto pr-1">
      <div className="rounded-3xl border-2 border-blue-200 bg-surface p-5 shadow-[0_0_0_4px_rgba(0,0,0,0.04)]">
        <div className="text-[11px] font-700 uppercase tracking-[0.18em] text-blue-500">{zh ? '研究洞察 · 执行摘要' : 'Research insight · Executive summary'}</div>
        <p className="mt-2 text-[15px] leading-[1.75] text-ink-800">{report.executive_summary || report.执行摘要 || data.summary}</p>
        {data.practitioner_note && <p className="mt-3 rounded-xl border border-ink-200 bg-ink-50 px-3 py-2 text-[11.5px] leading-relaxed text-ink-500">{data.practitioner_note}</p>}
      </div>

      {report.关键发现?.length > 0 && <Section title={zh ? '关键发现' : 'Key findings'}><ul className="space-y-1.5">{report.关键发现.map((finding, index) => <li key={index} className="flex gap-2 text-[13.5px] leading-relaxed text-ink-700"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-blue-500" />{finding}</li>)}</ul></Section>}

      {(dimensions.关注点?.length > 0 || data.aspects_uncovered) && <Section title={zh ? '核心关注' : 'Core concerns'}><div className="flex flex-wrap gap-1.5">{(dimensions.关注点 || []).slice(0, 8).map((dimension, index) => <span key={index} className="rounded-full border border-blue-100 bg-blue-50 px-2.5 py-0.5 text-[12px] text-blue-700">{dimension.name} <b>{dimension.count}</b></span>)}</div>{data.aspects_uncovered && <div className="mt-3 rounded-xl border border-blue-200 bg-blue-50 px-3 py-2 text-[12px] leading-relaxed text-blue-700">{data.aspects_uncovered}</div>}</Section>}

      {report.维度深挖?.length > 0 && <Section title={zh ? '维度深挖' : 'Dimension deep dive'}><div className="space-y-3">{report.维度深挖.map((dimension, index) => <div key={index} className="rounded-xl border border-ink-100 bg-ink-50/50 p-3"><div className="text-[13px] font-700 text-ink-800">{dimension.维度}</div><p className="mt-1 text-[13px] leading-relaxed text-ink-600">{dimension.解读}</p>{dimension.代表原话?.length > 0 && <div className="mt-2"><div className="mb-1 text-[10.5px] font-700 text-blue-700">{simulatedResponseLabel(locale)}</div><div className="space-y-1">{dimension.代表原话.slice(0, 4).map((text, quoteIndex) => <SimulatedResponse key={quoteIndex} response={text} zh={zh} />)}</div></div>}</div>)}</div></Section>}

      {segments.length > 0 && <Section title={zh ? `实际人群分布 · 分母 ${denominator}` : `Actual segment distribution · denominator ${denominator}`}><div className="space-y-2">{segments.map((group, index) => <div key={index} className="flex gap-3 text-[13px]"><span className="shrink-0 rounded-full bg-blue-50 px-2.5 py-0.5 font-700 text-blue-700">{group.群体} · {group.count} {zh ? '人' : 'people'} · {group.percentage}%</span><span className="leading-relaxed text-ink-600">{group.解读}</span></div>)}</div></Section>}

      {report.共识与争议 && <Section title={zh ? '共识与争议' : 'Consensus and tension'}><div className="grid gap-3 sm:grid-cols-2"><p className="text-[13px] leading-relaxed text-ink-700">{report.共识与争议.共识 || '—'}</p><p className="text-[13px] leading-relaxed text-ink-700">{report.共识与争议.争议 || '—'}</p></div></Section>}

      {(opportunities.length > 0 || risks.length > 0) && <Section title={zh ? '机会与风险' : 'Opportunities and risks'}><div className="grid gap-3 sm:grid-cols-2"><div><div className="mb-1.5 text-[11px] font-700 text-blue-700">{zh ? '机会' : 'Opportunities'}</div><ul className="space-y-1.5">{opportunities.map((item, index) => <li key={index} className="text-[13px] leading-relaxed text-ink-700">{item}</li>)}</ul></div><div><div className="mb-1.5 text-[11px] font-700 text-ink-600">{zh ? '风险' : 'Risks'}</div><ul className="space-y-1.5">{risks.map((item, index) => <li key={index} className="text-[13px] leading-relaxed text-ink-700">{item}</li>)}</ul></div></div></Section>}

      {report.金句墙?.length > 0 && <Section title={simulatedResponseLabel(locale)}><div className="grid gap-2 sm:grid-cols-2">{report.金句墙.map((response, index) => <SimulatedResponse key={index} response={response} zh={zh} />)}</div></Section>}

      {(voices.length > 0 || allVoices.length > 0) && <Section title={simulatedResponseLabel(locale)}><div className="space-y-2">{voices.map((response, index) => <SimulatedResponse key={index} response={response} zh={zh} />)}</div>{allVoices.length > voices.length && <button type="button" onClick={() => setExpanded((value) => !value)} className="mt-3 w-full rounded-xl border border-blue-200 bg-blue-50/50 py-2.5 text-[13px] font-600 text-blue-600">{expanded ? (zh ? '收起' : 'Collapse') : (zh ? `查看全部 ${allVoices.length} 条模拟回答` : `Show all ${allVoices.length} simulated responses`)}</button>}{expanded && <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="mt-3 space-y-2">{allVoices.map((response, index) => <SimulatedResponse key={index} response={response} zh={zh} />)}</motion.div>}</Section>}

      {report.建议?.length > 0 && <Section title={zh ? '行动建议' : 'Recommended actions'}><ol className="space-y-2">{report.建议.map((action, index) => <li key={index} className="flex gap-2 text-[13px] leading-relaxed text-ink-700"><span className="font-700 text-blue-500">{index + 1}.</span>{action}</li>)}</ol></Section>}
      {(report.局限 || data.honesty) && <Section title={zh ? '局限' : 'Limits'}><p className="text-[12.5px] leading-relaxed text-ink-500">{report.局限}{data.honesty ? ` (${data.honesty})` : ''}</p></Section>}
    </div>
  )
}

export default function Result({ data }) {
  const { locale } = useLocale()
  const report = data?.report || data || {}
  const isM3 = typeof report.core_judgment === 'string' && Array.isArray(report.findings) && report.viewpoint_stats
  return isM3
    ? <M3Report data={data || {}} report={report} locale={locale} />
    : <LegacyReport data={data || {}} report={report} locale={locale} />
}
