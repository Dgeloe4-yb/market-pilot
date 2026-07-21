import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { authApi } from '../auth/api.js'
import { IconChart } from '../components/Icons.jsx'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'
import { localizeError } from '../i18n/errors.js'

function fmtTime(ts, locale) {
  if (!ts) return ''
  const d = new Date(ts)
  if (isNaN(d)) return ts
  return d.toLocaleString(locale === 'zh-CN' ? 'zh-CN' : 'en-US', { year: 'numeric', month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export default function Account() {
  const { locale } = useLocale()
  const zh = isZh(locale)
  const navigate = useNavigate()
  const [reports, setReports] = useState([])
  const [loading, setLoading] = useState(true)
  const [listError, setListError] = useState('')

  useEffect(() => {
    let alive = true
    authApi.reports()
      .then((res) => { if (alive) setReports(Array.isArray(res?.reports) ? res.reports : []) })
      .catch((e) => { if (alive) setListError(localizeError(e.message || 'Failed to load reports', locale)) })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [locale])

  return (
    <div className="mx-auto max-w-6xl px-5 py-12 sm:px-8">
      <div>
        <h1 className="font-display text-[28px] font-800 tracking-tight text-ink-900">{zh ? '历史报告' : 'History'}</h1>
        <p className="mt-1 text-[14px] text-ink-500">{zh ? '你创建过的研究报告。' : 'Research reports you have created.'}</p>
      </div>

      <div className="mt-8 overflow-hidden rounded-3xl border border-ink-200 bg-surface">
        <div className="flex items-center gap-2 border-b border-ink-100 px-5 py-4 text-[14px] font-700 text-ink-800">
          <IconChart className="text-blue-500" /> {zh ? '我的报告' : 'My reports'}
        </div>

        {loading ? (
          <div className="px-5 py-10 text-center text-[13px] text-ink-400">{zh ? '加载中…' : 'Loading...'}</div>
        ) : listError ? (
          <div className="px-5 py-10 text-center text-[13px] text-ink-500">{zh ? '错误' : 'Error'}: {listError}</div>
        ) : reports.length === 0 ? (
          <div className="px-5 py-12 text-center">
            <p className="text-[14px] text-ink-500">{zh ? '还没有报告，开始第一次研究吧。' : 'No reports yet. Start your first research run.'}</p>
            <Link
              to="/research"
              className="mt-4 inline-block rounded-full bg-blue-500 px-5 py-2.5 text-[13.5px] font-600 text-white transition-colors hover:bg-blue-400"
            >
              {zh ? '前往研究工作台' : 'Go to workspace'}
            </Link>
          </div>
        ) : (
          <ul className="divide-y divide-ink-50">
            {reports.map((r) => (
              <li key={r.id}>
                <button
                  onClick={() => navigate('/report/' + r.id)}
                  className="flex w-full items-center justify-between gap-4 px-5 py-4 text-left transition-colors hover:bg-ink-50"
                >
                  <span className="truncate text-[14px] font-600 text-ink-800">{r.query}</span>
                  <span className="shrink-0 font-mono text-[12px] text-ink-400">{fmtTime(r.created_at, locale)}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}
