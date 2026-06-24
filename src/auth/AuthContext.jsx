import { createContext, useContext, useEffect, useState } from 'react'
import { authApi } from './api.js'

const Ctx = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)

  async function refresh() {
    try { setUser(await authApi.me()) } catch { setUser(null) }
    setLoading(false)
  }
  useEffect(() => { refresh() }, [])

  async function login(email, password) {
    await authApi.login(email, password)
    await refresh()
  }
  async function logout() {
    await authApi.logout()
    setUser(null)
  }

  return <Ctx.Provider value={{ user, loading, login, logout, refresh }}>{children}</Ctx.Provider>
}

export const useAuth = () => useContext(Ctx)
