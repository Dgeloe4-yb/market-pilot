import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext.jsx'

export default function UserMenu() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const ref = useRef(null)

  useEffect(() => {
    function onDocClick(e) {
      if (ref.current && !ref.current.contains(e.target)) setOpen(false)
    }
    document.addEventListener('click', onDocClick)
    return () => document.removeEventListener('click', onDocClick)
  }, [])

  if (!user) return null
  const initial = (user.email?.[0] || '?').toUpperCase()

  async function handleLogout() {
    setOpen(false)
    await logout()
    navigate('/')
  }

  return (
    <div
      ref={ref}
      className="relative"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      <button
        onClick={() => setOpen((v) => !v)}
        className="grid h-9 w-9 place-items-center rounded-full bg-blue-500 text-[14px] font-700 text-white"
        aria-label="账户菜单"
      >
        {initial}
      </button>

      {open && (
        // top-full 紧贴按钮底部 + pt-2 透明桥接：把视觉间距留在悬停区内，
        // 鼠标从头像滑到菜单全程连续，不会触发 mouseleave 提前关闭。
        <div className="absolute right-0 top-full w-56 pt-2">
          <div className="overflow-hidden rounded-2xl border border-ink-200 bg-surface shadow-lg">
            <div className="px-4 py-3 text-[13px] text-ink-500 break-all border-b border-ink-100">{user.email}</div>
            <button onClick={() => { setOpen(false); navigate('/account') }} className="block w-full px-4 py-2.5 text-left text-[14px] text-ink-700 hover:bg-ink-50">历史记录</button>
            <button onClick={() => { setOpen(false); navigate('/settings') }} className="block w-full px-4 py-2.5 text-left text-[14px] text-ink-700 hover:bg-ink-50">设置</button>
            <button onClick={handleLogout} className="block w-full border-t border-ink-100 px-4 py-2.5 text-left text-[14px] text-ink-700 hover:bg-ink-50">退出登录</button>
          </div>
        </div>
      )}
    </div>
  )
}
