import { Link, NavLink } from 'react-router-dom'
import Logo from './Logo.jsx'
import { IconHelp, IconMenu, IconChevronDown } from './Icons.jsx'

const NAV = [
  { to: '/tech', label: '技术原理' },
  { to: '/solutions', label: '解决方案', caret: true },
]

export default function NavBar() {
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
                {n.caret && <IconChevronDown className="text-ink-400" />}
              </NavLink>
            ))}
          </nav>
        </div>

        <div className="flex items-center gap-2">
          <button className="hidden h-9 w-9 place-items-center rounded-full text-ink-500 transition-colors hover:bg-ink-100 sm:grid">
            <IconHelp />
          </button>
          <Link
            to="/research"
            className="rounded-full bg-ink-900 px-4 py-2 text-[14px] font-600 text-white transition-transform hover:-translate-y-0.5"
          >
            开始研究
          </Link>
          <button className="grid h-9 w-9 place-items-center rounded-full text-ink-600 hover:bg-ink-100 md:hidden">
            <IconMenu />
          </button>
        </div>
      </div>
    </header>
  )
}
