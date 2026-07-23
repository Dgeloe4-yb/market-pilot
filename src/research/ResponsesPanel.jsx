import { useEffect, useMemo, useState } from 'react'
import { authApi } from '../auth/api.js'
import EvidenceDrawer from './EvidenceDrawer.jsx'
import { confidenceLabel, findingAudience, personaTypeLabel, responsesForFinding, simulatedResponseLabel } from './reportStats.js'

export default function ResponsesPanel({ studyRunId, finding = null, locale = 'en' }) {
  const zh = locale === 'zh-CN'
  const [responses, setResponses] = useState([])
  const [nextCursor, setNextCursor] = useState(null)
  const [hasMore, setHasMore] = useState(false)
  const [loading, setLoading] = useState(Boolean(studyRunId))
  const [error, setError] = useState('')
  const [evidenceId, setEvidenceId] = useState(null)

  const load = async (cursor = null, replace = false) => {
    if (!studyRunId) return
    setLoading(true)
    setError('')
    try {
      const page = await authApi.studyResponses(studyRunId, cursor)
      const rows = Array.isArray(page?.responses) ? page.responses : []
      setResponses((current) => replace ? rows : [...current, ...rows])
      setNextCursor(page?.next_cursor || null)
      setHasMore(page?.has_more === true)
    } catch (reason) {
      setError(reason?.message || 'responses_load_failed')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    let alive = true
    if (!studyRunId) {
      setResponses([])
      setNextCursor(null)
      setHasMore(false)
      setLoading(false)
      return () => { alive = false }
    }
    setResponses([])
    setEvidenceId(null)
    setLoading(true)
    setError('')
    authApi.studyResponses(studyRunId)
      .then((page) => {
        if (!alive) return
        setResponses(Array.isArray(page?.responses) ? page.responses : [])
        setNextCursor(page?.next_cursor || null)
        setHasMore(page?.has_more === true)
      })
      .catch((reason) => { if (alive) setError(reason?.message || 'responses_load_failed') })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [studyRunId])

  const visible = useMemo(() => responsesForFinding(responses, finding), [responses, finding])
  const audience = finding ? findingAudience(finding.persona_type_breakdown, locale) : null

  if (!studyRunId) {
    return <p className="text-[12.5px] text-ink-400">{zh ? '历史兼容报告没有可下钻的运行记录。' : 'This legacy report has no run record available for drill-down.'}</p>
  }

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-[12px] font-700 text-ink-700">{simulatedResponseLabel(locale)}</div>
          {audience && <div className="mt-0.5 text-[11px] text-ink-400">{audience.label}</div>}
        </div>
        <div className="text-[11px] text-ink-400">{visible.length} / {responses.length}</div>
      </div>
      {error && <p className="mt-3 text-[12px] text-ink-500">{zh ? '回答暂时无法加载，请稍后重试。' : 'Responses are temporarily unavailable. Please try again later.'}</p>}
      {!loading && !error && visible.length === 0 && (
        <p className="mt-3 text-[12.5px] text-ink-400">{zh ? '当前已加载页中没有匹配的回答。' : 'No matching response is present in the pages loaded so far.'}</p>
      )}
      <div className="mt-3 space-y-2">
        {visible.map((response) => (
          <article key={response.panel_member_id} className="rounded-xl border border-ink-100 bg-ink-50/50 p-3">
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-ink-400">
              <span>{personaTypeLabel(response.persona_type, locale)}</span>
              <span>·</span>
              <span>{zh ? '置信度' : 'Confidence'}: {confidenceLabel(response.confidence, locale)}</span>
            </div>
            <p className="mt-1.5 text-[13px] leading-relaxed text-ink-700">{response.response_text}</p>
            {response.uncertainty && <p className="mt-1 text-[11.5px] text-ink-400">{zh ? '不确定性' : 'Uncertainty'}: {response.uncertainty}</p>}
            {response.dynamic_viewpoint_tags?.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1">
                {response.dynamic_viewpoint_tags.map((tag) => <span key={tag} className="rounded-full bg-blue-50 px-2 py-0.5 text-[10.5px] text-blue-700">{tag}</span>)}
              </div>
            )}
            {response.evidence_ids?.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {response.evidence_ids.map((id, index) => (
                  <button key={id} type="button" onClick={() => setEvidenceId(id)} className="text-[11px] text-blue-600 hover:underline">
                    {zh ? `查看证据 ${index + 1}` : `View evidence ${index + 1}`}
                  </button>
                ))}
              </div>
            )}
          </article>
        ))}
      </div>
      {loading && <p className="mt-3 text-[12px] text-ink-400">{zh ? '正在加载模拟回答…' : 'Loading simulated responses...'}</p>}
      {hasMore && !loading && (
        <button type="button" onClick={() => load(nextCursor)} className="mt-3 w-full rounded-xl border border-blue-200 py-2 text-[12px] font-600 text-blue-600 hover:bg-blue-50">
          {zh ? '加载更多回答' : 'Load more responses'}
        </button>
      )}
      <EvidenceDrawer studyRunId={studyRunId} evidenceId={evidenceId} locale={locale} onClose={() => setEvidenceId(null)} />
    </div>
  )
}
