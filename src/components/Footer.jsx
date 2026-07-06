import Logo from './Logo.jsx'

const COLS = [
  { h: 'Product', items: ['Research workspace', 'How it works', 'API'] },
  { h: 'Use Cases', items: ['Campaign testing', 'Consumer insight', 'Concept testing', 'Pricing research'] },
  { h: 'Company', items: ['About', 'Security', { label: 'Contact — contact@renlab.ai', mail: 'contact@renlab.ai' }] },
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
                {c.items.map((raw) => {
                  const item = typeof raw === 'string' ? { label: raw } : raw
                  return (
                    <li key={item.label}>
                      {item.mail ? (
                        <a href={`mailto:${item.mail}`} className="text-[14px] text-ink-500 transition-colors hover:text-blue-600">
                          {item.label}
                        </a>
                      ) : (
                        <span className="cursor-default text-[14px] text-ink-500">{item.label}</span>
                      )}
                    </li>
                  )
                })}
              </ul>
            </div>
          ))}
        </div>
        <div className="mt-12 flex flex-col items-start justify-between gap-3 border-t border-ink-100 pt-6 text-[12px] text-ink-400 sm:flex-row sm:items-center">
          <span>© 2026 Market Pilot Lab. Real signals. Clear insight.</span>
          <span className="flex gap-5">
            <span className="cursor-default">Privacy</span>
            <span className="cursor-default">Terms</span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-1.5 w-1.5 rounded-full bg-blue-500" /> SOC2 · AWS Marketplace
            </span>
          </span>
        </div>
      </div>
    </footer>
  )
}
