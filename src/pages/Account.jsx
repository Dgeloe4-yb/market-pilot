import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { authApi } from '../auth/api.js'
import { IconChart } from '../components/Icons.jsx'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'
import { localizeError } from '../i18n/errors.js'
import { mergeHistory } from '../research/historyState.js'

function fmtTime(ts, locale) {
  if (!ts) return ''
  const date = new Date(ts)
  if (isNaN(date)) return ts
  return date.toLocaleString(locale === 'zh-CN' ? 'zh-CN' : 'en-US', {
    year: 'numeric', month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit',
  })
}

export default function Account() {
  const { locale } = useLocale()
  const zh = isZh(locale)
  const navigate = useNavigate()
  const [reports, setReports] = useState([])
  const [studies, setStudies] = useState([])
  const [loading, setLoading] = useState(true)
  const [listError, setListError] = useState('')

  useEffect(() => {
    let alive = true
    setLoading(true)
    setListError('')
    Promise.all([authApi.reports(), authApi.studies()])
      .then(([reportResult, studyResult]) => {
        if (!alive) return
        setReports(Array.isArray(reportResult?.reports) ? reportResult.reports : [])
        setStudies(Array.isArray(studyResult?.studies) ? studyResult.studies : [])
      })
      .catch((error) => { if (alive) setListError(localizeError(error.message || 'Failed to load history', locale)) })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [locale])

  const history = useMemo(() => mergeHistory(studies, reports, locale), [studies, reports, locale])

  return (
    <div className="mx-auto max-w-6xl px-5 py-12 sm:px-8">
      <div>
        <h1 className="font-display text-[28px] font-800 tracking-tight text-ink-900">{zh ? '研究历史' : 'Research history'}</h1>
        <p className="mt-1 text-[14px] text-ink-500">{zh ? '查看正在运行、已取消、失败和已生成报告的研究。' : 'Review running, cancelled, failed, and report-ready studies.'}</p>
      </div>

      <div className="mt-8 overflow-hidden rounded-3xl border border-ink-200 bg-surface">
        <div className="flex items-center gap-2 border-b border-ink-100 px-5 py-4 text-[14px] font-700 text-ink-800">
          <IconChart className="text-blue-500" /> {zh ? '我的研究' : 'My studies'}
        </div>

        {loading ? (
          <div className="px-5 py-10 text-center text-[13px] text-ink-400">{zh ? '加载中…' : 'Loading...'}</div>
        ) : listError ? (
          <div className="px-5 py-10 text-center text-[13px] text-ink-500">{zh ? '错误' : 'Error'}: {listError}</div>
        ) : history.length === 0 ? (
          <div className="px-5 py-12 text-center">
            <p className="text-[14px] text-ink-500">{zh ? '还没有研究记录。' : 'No research history yet.'}</p>
            <Link to="/research" className="mt-4 inline-block rounded-full bg-blue-500 px-5 py-2.5 text-[13.5px] font-600 text-white transition-colors hover:bg-blue-400">
              {zh ? '开始研究' : 'Start research'}
            </Link>
          </div>
        ) : (
          <ul className="divide-y divide-ink-50">
            {history.map((item) => {
              const title = item.query || (zh ? `研究运行 ${String(item.id || '').slice(0, 8)}` : `Research run ${String(item.id || '').slice(0, 8)}`)
              const content = (
                <>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[14px] font-600 text-ink-800">{title}</span>
                    <span className="mt-1 block text-[11.5px] text-ink-400">{item.statusLabel}</span>
                  </span>
                  <span className="shrink-0 font-mono text-[12px] text-ink-400">{fmtTime(item.created_at, locale)}</span>
                </>
              )
              return (
                <li key={item.key}>
                  {item.href ? (
                    <button type="button" onClick={() => navigate(item.href)} className="flex w-full items-center justify-between gap-4 px-5 py-4 text-left transition-colors hover:bg-ink-50">{content}</button>
                  ) : (
                    <div className="flex w-full items-center justify-between gap-4 px-5 py-4 text-left">{content}</div>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </div>
  )
}
