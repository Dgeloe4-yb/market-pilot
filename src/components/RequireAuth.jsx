import { Navigate, useLocation } from 'react-router-dom'
import { useEffect } from 'react'
import { useAuth } from '../auth/AuthContext.jsx'
import { saveResearchPrompt } from '../auth/researchIntent.js'

export default function RequireAuth({ children }) {
  const location = useLocation()
  const { user, loading } = useAuth()
  useEffect(() => {
    if (!user && location.pathname === '/research' && location.state?.prompt) {
      saveResearchPrompt(location.state.prompt)
    }
  }, [location.pathname, location.state, user])
  if (loading) return <div className="flex min-h-screen items-center justify-center text-ink-400">加载中…</div>
  if (!user) return <Navigate to="/login" replace state={{ from: { pathname: location.pathname, state: location.state } }} />
  return children
}
