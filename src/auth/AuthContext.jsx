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

  // 返回后端响应 r。r.needCode=true 表示账号未激活(尚未建立会话),
  // 调用方需据此进入"输验证码"流程;只有非 needCode 时才 refresh() 拉取登录态。
  async function login(email, password, locale = 'en') {
    const r = await authApi.login(email, password, locale)
    if (!r.needCode) await refresh()   // needCode=未激活,尚未登录,交给页面处理
    return r
  }
  async function logout() {
    await authApi.logout()
    setUser(null)
  }

  return <Ctx.Provider value={{ user, loading, login, logout, refresh }}>{children}</Ctx.Provider>
}

export const useAuth = () => useContext(Ctx)
