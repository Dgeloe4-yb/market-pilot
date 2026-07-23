import { useEffect, useMemo, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import Research from './Research.jsx'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { useLocalizedReport } from '../workbench/useLocalizedReport.js'
import { authApi } from '../auth/api.js'
import { reportReplay } from '../research/historyState.js'

export default function ReportView() {
  const { id } = useParams()
  const { locale } = useLocale()
  const zh = locale === 'zh-CN'
  const { detail, error, loading, retry } = useLocalizedReport(id, locale)
  const [studies, setStudies] = useState([])

  useEffect(() => {
    let alive = true
    authApi.studies()
      .then((result) => { if (alive) setStudies(Array.isArray(result?.studies) ? result.studies : []) })
      .catch(() => { if (alive) setStudies([]) })
    return () => { alive = false }
  }, [id])

  const replay = useMemo(() => reportReplay(detail, studies), [detail, studies])

  if (loading) return <div className="flex min-h-screen items-center justify-center text-ink-400">{zh ? '正在加载报告…' : 'Loading report...'}</div>
  if (error || !detail?.report) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 text-center">
        <p className="text-[15px] text-ink-600">{error || (zh ? '报告不存在或无权访问' : 'Report not found or access denied')}</p>
        <Link to="/account" className="text-blue-600 hover:underline">{zh ? '返回历史报告' : 'Back to history'}</Link>
      </div>
    )
  }
  return <Research replay={replay} localization={detail.localization} onRetryLocalization={retry} />
}
