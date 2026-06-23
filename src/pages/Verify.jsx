import { useEffect, useState } from 'react'
import { useSearchParams, Link } from 'react-router-dom'
import { authApi } from '../auth/api.js'

export default function Verify() {
  const [params] = useSearchParams()
  const [state, setState] = useState('verifying')  // verifying | ok | fail
  const [msg, setMsg] = useState('')

  useEffect(() => {
    const token = params.get('token')
    if (!token) { setState('fail'); setMsg('链接无效'); return }
    authApi.verify(token)
      .then(r => { setState('ok'); setMsg(r.message) })
      .catch(e => { setState('fail'); setMsg(e.message) })
  }, [params])

  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 text-center">
      {state === 'verifying' && <p className="text-ink-500">验证中…</p>}
      {state === 'ok' && <><p className="text-[18px] font-700 text-ink-900">{msg}</p><Link to="/login" className="rounded-xl bg-blue-500 px-6 py-3 text-white">去登录</Link></>}
      {state === 'fail' && <><p className="text-[18px] font-700 text-red-600">{msg}</p><Link to="/register" className="text-blue-600 hover:underline">重新注册</Link></>}
    </div>
  )
}
