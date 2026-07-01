import { Link, NavLink } from 'react-router-dom'
import Logo from './Logo.jsx'
import { IconMenu } from './Icons.jsx'
import { useAuth } from '../auth/AuthContext.jsx'
import UserMenu from './UserMenu.jsx'

const NAV = [
  { to: '/tech', label: 'How it works' },
  { to: '/solutions', label: 'Use cases' },
]

export default function NavBar() {
  const { user, loading } = useAuth()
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
          {!loading && !user && (
            <Link
              to="/login"
              className="hidden items-center gap-1 rounded-full px-3.5 py-2 text-[14px] font-600 text-ink-700 transition-colors hover:text-ink-900 sm:inline-flex"
            >
              <span aria-hidden>→]</span> Sign in
            </Link>
          )}
          {!loading && user && <UserMenu />}
          <button className="grid h-9 w-9 place-items-center rounded-full text-ink-600 hover:bg-ink-100 md:hidden">
            <IconMenu />
          </button>
        </div>
      </div>
    </header>
  )
}
