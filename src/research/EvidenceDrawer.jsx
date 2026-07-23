import { useEffect, useState } from 'react'
import { authApi } from '../auth/api.js'
import { evidenceContentTypeLabel, evidenceExcerptLabel } from './reportStats.js'

export default function EvidenceDrawer({ studyRunId, evidenceId, locale = 'en', onClose }) {
  const zh = locale === 'zh-CN'
  const [evidence, setEvidence] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(Boolean(evidenceId))

  useEffect(() => {
    let alive = true
    if (!studyRunId || !evidenceId) {
      setEvidence(null)
      setError('')
      setLoading(false)
      return () => { alive = false }
    }
    setEvidence(null)
    setError('')
    setLoading(true)
    authApi.studyEvidence(studyRunId, evidenceId)
      .then((value) => { if (alive) setEvidence(value) })
      .catch((reason) => { if (alive) setError(reason?.message || 'evidence_load_failed') })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [studyRunId, evidenceId])

  if (!evidenceId) return null
  const sourceLabel = evidenceExcerptLabel(evidence?.content_type, locale)
  return (
    <aside className="mt-3 rounded-2xl border border-blue-200 bg-blue-50/30 p-4" aria-live="polite">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-[12px] font-700 text-blue-700">
            {sourceLabel || (zh ? '证据摘要（已脱敏）' : 'Evidence summary (masked)')}
          </div>
          {evidence?.content_type && <div className="mt-0.5 text-[10.5px] text-ink-400">{evidenceContentTypeLabel(evidence.content_type, locale)}</div>}
        </div>
        <button type="button" onClick={onClose} className="text-[12px] text-ink-500 hover:text-ink-800">
          {zh ? '关闭' : 'Close'}
        </button>
      </div>
      {loading && <p className="mt-3 text-[12.5px] text-ink-400">{zh ? '正在加载证据…' : 'Loading evidence...'}</p>}
      {error && <p className="mt-3 text-[12.5px] text-ink-500">{zh ? '证据暂时不可用，请稍后重试。' : 'Evidence is temporarily unavailable. Please try again later.'}</p>}
      {evidence && (
        <>
          <p className="mt-3 text-[13px] leading-relaxed text-ink-700">{evidence.excerpt_masked || '—'}</p>
          <dl className="mt-3 grid grid-cols-1 gap-1 text-[11px] text-ink-400 sm:grid-cols-2">
            <div>{zh ? '发布时间' : 'Published'}: {evidence.published_at || 'NA'}</div>
            <div>{zh ? '采集时间' : 'Fetched'}: {evidence.fetched_at || 'NA'}</div>
          </dl>
          {evidence.source_unavailable && (
            <p className="mt-2 text-[11.5px] text-ink-500">{zh ? '原来源当前不可用，此处为冻结的脱敏证据。' : 'The original source is unavailable; this is the frozen masked evidence.'}</p>
          )}
        </>
      )}
    </aside>
  )
}
