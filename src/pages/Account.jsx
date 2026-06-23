import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { authApi } from '../auth/api.js'
import { useAuth } from '../auth/AuthContext.jsx'
import Result from '../workbench/Result.jsx'
import { IconChart } from '../components/Icons.jsx'

function fmtTime(ts) {
  if (!ts) return ''
  const d = new Date(ts)
  if (isNaN(d)) return ts
  return d.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export default function Account() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  const [reports, setReports] = useState([])
  const [loading, setLoading] = useState(true)
  const [listError, setListError] = useState('')

  const [selectedId, setSelectedId] = useState(null)
  const [detail, setDetail] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState('')

  useEffect(() => {
    let alive = true
    authApi.reports()
      .then((res) => { if (alive) setReports(Array.isArray(res?.reports) ? res.reports : []) })
      .catch((e) => { if (alive) setListError(e.message || '加载失败') })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [])

  async function openReport(id) {
    setSelectedId(id)
    setDetail(null)
    setDetailError('')
    setDetailLoading(true)
    try {
      setDetail(await authApi.report(id))
    } catch (e) {
      setDetailError(e.message || '加载失败')
    } finally {
      setDetailLoading(false)
    }
  }

  async function handleLogout() {
    await logout()
    navigate('/login')
  }

  return (
    <div className="mx-auto max-w-6xl px-5 py-12 sm:px-8">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="font-display text-[28px] font-800 tracking-tight text-ink-900">账户中心</h1>
          <p className="mt-1 text-[14px] text-ink-500">{user?.email}</p>
        </div>
        <button
          onClick={handleLogout}
          className="rounded-full border border-ink-200 px-5 py-2.5 text-[13.5px] font-600 text-ink-700 transition-colors hover:bg-ink-100"
        >
          登出
        </button>
      </div>

      <div className="mt-8 overflow-hidden rounded-3xl border border-ink-200 bg-surface">
        <div className="flex items-center gap-2 border-b border-ink-100 px-5 py-4 text-[14px] font-700 text-ink-800">
          <IconChart className="text-blue-500" /> 我的历史报告
        </div>

        {loading ? (
          <div className="px-5 py-10 text-center text-[13px] text-ink-400">加载中…</div>
        ) : listError ? (
          <div className="px-5 py-10 text-center text-[13px] text-ink-500">出错：{listError}</div>
        ) : reports.length === 0 ? (
          <div className="px-5 py-12 text-center">
            <p className="text-[14px] text-ink-500">还没有历史报告，去工作台发起一次研究</p>
            <Link
              to="/research"
              className="mt-4 inline-block rounded-full bg-blue-500 px-5 py-2.5 text-[13.5px] font-600 text-white transition-colors hover:bg-blue-400"
            >
              前往工作台
            </Link>
          </div>
        ) : (
          <ul className="divide-y divide-ink-50">
            {reports.map((r) => (
              <li key={r.id}>
                <button
                  onClick={() => openReport(r.id)}
                  className={`flex w-full items-center justify-between gap-4 px-5 py-4 text-left transition-colors ${
                    selectedId === r.id ? 'bg-blue-50' : 'hover:bg-ink-50'
                  }`}
                >
                  <span className="truncate text-[14px] font-600 text-ink-800">{r.query}</span>
                  <span className="shrink-0 font-mono text-[12px] text-ink-400">{fmtTime(r.created_at)}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {selectedId && (
        <div className="mt-6">
          {detailLoading ? (
            <div className="rounded-3xl border border-ink-200 bg-surface px-5 py-10 text-center text-[13px] text-ink-400">加载报告中…</div>
          ) : detailError ? (
            <div className="rounded-3xl border border-ink-200 bg-surface px-5 py-10 text-center text-[13px] text-ink-500">出错：{detailError}</div>
          ) : detail?.report ? (
            <Result data={detail.report} />
          ) : null}
        </div>
      )}
    </div>
  )
}
