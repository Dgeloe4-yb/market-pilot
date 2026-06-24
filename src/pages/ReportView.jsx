import { useEffect, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import { authApi } from '../auth/api.js'
import Research from './Research.jsx'

// /report/:id —— 历史报告 1:1 回放：按 id 读已存的完整 result，喂给 Research 的回放模式
export default function ReportView() {
  const { id } = useParams()
  const [detail, setDetail] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let alive = true
    setLoading(true); setError(''); setDetail(null)
    authApi.report(id)
      .then((d) => { if (alive) setDetail(d) })
      .catch((e) => { if (alive) setError(e.message || '报告不存在或无权访问') })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [id])

  if (loading) return <div className="flex min-h-screen items-center justify-center text-ink-400">加载报告中…</div>
  if (error || !detail?.report) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 text-center">
        <p className="text-[15px] text-ink-600">{error || '报告不存在或无权访问'}</p>
        <Link to="/account" className="text-blue-600 hover:underline">返回历史记录</Link>
      </div>
    )
  }
  return <Research replay={detail.report} />
}
