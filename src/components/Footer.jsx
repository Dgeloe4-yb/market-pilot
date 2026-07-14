import { Link } from 'react-router-dom'
import Logo from './Logo.jsx'

const linkStyle = 'text-[14px] text-ink-500 transition-colors hover:text-blue-600'
const soonStyle = 'text-[14px] text-ink-300 cursor-default'

const COLS = [
  {
    h: 'Product',
    items: [
      { label: 'Research workspace', to: '/research' },
      { label: 'How it works', to: '/tech' },
      { label: 'FAQ', to: '/faq' },
      { label: 'Blog', to: '/blog' },
      { label: 'API', soon: true },
    ],
  },
  {
    h: 'Use Cases',
    items: [
      { label: 'Campaign testing', to: '/solutions' },
      { label: 'Consumer insight', to: '/solutions' },
      { label: 'Concept testing', to: '/solutions' },
      { label: 'Pricing research', to: '/solutions' },
    ],
  },
  {
    h: 'Company',
    items: [
      { label: 'About', soon: true },
      { label: 'Security', soon: true },
      { label: 'Contact — contact@renlab.ai', mail: 'contact@renlab.ai' },
    ],
  },
]

export default function Footer() {
  return (
    <footer data-contact-float-boundary className="border-t border-ink-200 bg-surface">
      <div className="mx-auto max-w-7xl px-5 py-14 sm:px-8">
        <div className="grid gap-10 md:grid-cols-[1.4fr_1fr_1fr_1fr]">
          <div>
            <Logo />
            <p className="mt-4 max-w-xs text-[14px] leading-relaxed text-ink-500">
              Build respondent panels from real social signals.<br />Trace every insight back to evidence.
            </p>
          </div>
          {COLS.map((c) => (
            <div key={c.h}>
              <div className="text-[13px] font-700 text-ink-800">{c.h}</div>
              <ul className="mt-4 space-y-3">
                {c.items.map((item) => (
                  <li key={item.label}>
                    {item.soon ? (
                      <span className={soonStyle}>{item.label} <span className="text-ink-200">· Soon</span></span>
                    ) : item.mail ? (
                      <a href={`mailto:${item.mail}`} className={linkStyle}>
                        {item.label}
                      </a>
                    ) : (
                      <Link to={item.to} className={linkStyle}>
                        {item.label}
                      </Link>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <div className="mt-12 flex flex-col items-start justify-between gap-3 border-t border-ink-100 pt-6 text-[12px] text-ink-400 sm:flex-row sm:items-center">
          <span>© 2026 Market Pilot Lab. Real signals. Clear insight.</span>
          <span className="flex gap-5">
            <Link to="/privacy" className={linkStyle}>Privacy</Link>
            <Link to="/terms" className={linkStyle}>Terms</Link>
            <span>SOC 2 readiness in progress</span>
          </span>
        </div>
      </div>
    </footer>
  )
}
