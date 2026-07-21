import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext.jsx'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'

export default function UserMenu() {
  const { locale } = useLocale()
  const zh = isZh(locale)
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
        aria-label="Account menu"
      >
        {initial}
      </button>

      {open && (
        <div className="absolute right-0 top-full w-56 pt-2">
          <div className="overflow-hidden rounded-2xl border border-ink-200 bg-surface shadow-lg">
            <div className="px-4 py-3 text-[13px] text-ink-500 break-all border-b border-ink-100">{user.email}</div>
            <button onClick={() => { setOpen(false); navigate('/account') }} className="block w-full px-4 py-2.5 text-left text-[14px] text-ink-700 hover:bg-ink-50">{zh ? '历史报告' : 'History'}</button>
            <button onClick={() => { setOpen(false); navigate('/settings') }} className="block w-full px-4 py-2.5 text-left text-[14px] text-ink-700 hover:bg-ink-50">{zh ? '设置' : 'Settings'}</button>
            <button onClick={handleLogout} className="block w-full border-t border-ink-100 px-4 py-2.5 text-left text-[14px] text-ink-700 hover:bg-ink-50">{zh ? '退出登录' : 'Sign out'}</button>
          </div>
        </div>
      )}
    </div>
  )
}
