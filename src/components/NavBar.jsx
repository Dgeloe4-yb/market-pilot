import { useState } from 'react'
import { Link, NavLink } from 'react-router-dom'
import Logo from './Logo.jsx'
import LocaleSwitch from '../i18n/LocaleSwitch.jsx'
import { IconMenu } from './Icons.jsx'
import { useAuth } from '../auth/AuthContext.jsx'
import UserMenu from './UserMenu.jsx'

const NAV = [
  { to: '/tech', label: 'How it works' },
  { to: '/solutions', label: 'Use cases' },
  { to: '/blog', label: 'Blog' },
  { to: '/faq', label: 'FAQ' },
]

export default function NavBar() {
  const { user, loading } = useAuth()
  const [mobileOpen, setMobileOpen] = useState(false)

  return (
    <header className="sticky top-0 z-40 border-b border-ink-200/70 bg-canvas/80 backdrop-blur-xl">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-5 sm:px-8">
        <div className="flex items-center gap-9">
          <Logo />
          <nav className="hidden items-center gap-1 md:flex">
            {NAV.map((n) => (
              <NavLink
                key={n.to}
                to={n.to}
                className={({ isActive }) =>
                  `inline-flex items-center gap-1 rounded-full px-3.5 py-2 text-[14px] font-500 transition-colors ${
                    isActive ? 'text-blue-600' : 'text-ink-600 hover:text-ink-900'
                  }`
                }
              >
                {n.label}
              </NavLink>
            ))}
          </nav>
        </div>

        <div className="flex items-center gap-2">
          <LocaleSwitch className="inline-flex items-center rounded-full px-3 py-2 text-[14px] font-600 text-ink-700 hover:text-ink-900" />
          {!loading && !user && (
            <Link
              to="/login"
              className="hidden items-center gap-1 rounded-full px-3.5 py-2 text-[14px] font-600 text-ink-700 transition-colors hover:text-ink-900 sm:inline-flex"
            >
              <span aria-hidden>→]</span> Sign in
            </Link>
          )}
          {!loading && user && <UserMenu />}
          <button
            onClick={() => setMobileOpen(v => !v)}
            className="grid h-9 w-9 place-items-center rounded-full text-ink-600 hover:bg-ink-100 md:hidden"
            aria-label={mobileOpen ? 'Close menu' : 'Open menu'}
          >
            {mobileOpen ? (
              <svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                <path d="M4 4l10 10M14 4L4 14" />
              </svg>
            ) : (
              <IconMenu />
            )}
          </button>
        </div>
      </div>

      {/* Mobile menu dropdown */}
      {mobileOpen && (
        <nav className="border-t border-ink-200 bg-canvas px-5 pb-4 pt-2 md:hidden">
          <LocaleSwitch className="mb-2 block w-full rounded-xl px-4 py-3 text-left text-[15px] font-600 text-ink-700 hover:bg-ink-100" />
          {NAV.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `block rounded-xl px-4 py-3 text-[15px] font-500 transition-colors ${
                  isActive ? 'bg-blue-500/10 text-blue-600' : 'text-ink-600 hover:bg-ink-100'
                }`
              }
            >
              {n.label}
            </NavLink>
          ))}
          {!loading && !user && (
            <Link
              to="/login"
              onClick={() => setMobileOpen(false)}
              className="mt-2 block rounded-xl bg-blue-500 px-4 py-3 text-center text-[15px] font-600 text-white"
            >
              Sign in
            </Link>
          )}
        </nav>
      )}
    </header>
  )
}
