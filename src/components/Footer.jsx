import { Link } from 'react-router-dom'
import Logo from './Logo.jsx'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { publicPathForLocale } from '../i18n/locale.js'
import { t } from '../i18n/copy.js'

const linkStyle = 'text-[14px] text-ink-500 transition-colors hover:text-blue-600'
const soonStyle = 'text-[14px] text-ink-300 cursor-default'
const COLS = [
  { h: 'footer.product', items: [
    { key: 'footer.workspace', to: '/research', private: true }, { key: 'footer.tech', to: '/tech' }, { key: 'footer.faq', to: '/faq' }, { key: 'footer.blog', to: '/blog' }, { label: 'API', soon: true },
  ] },
  { h: 'footer.useCases', items: [
    { key: 'footer.campaign', to: '/solutions' }, { key: 'footer.consumer', to: '/solutions' }, { key: 'footer.concept', to: '/solutions' }, { key: 'footer.pricing', to: '/solutions' },
  ] },
  { h: 'footer.company', items: [
    { key: 'footer.about', soon: true }, { key: 'footer.security', soon: true }, { key: 'footer.contact', mail: 'contact@renlab.ai' },
  ] },
]

export default function Footer() {
  const { locale } = useLocale()
  return (
    <footer data-contact-float-boundary className="border-t border-ink-200 bg-surface">
      <div className="mx-auto max-w-7xl px-5 py-14 sm:px-8">
        <div className="grid gap-10 md:grid-cols-[1.4fr_1fr_1fr_1fr]">
          <div>
            <Logo />
            <p className="mt-4 max-w-xs text-[14px] leading-relaxed text-ink-500">{t(locale, 'footer.tagline')}</p>
          </div>
          {COLS.map(column => (
            <div key={column.h}>
              <div className="text-[13px] font-700 text-ink-800">{t(locale, column.h)}</div>
              <ul className="mt-4 space-y-3">
                {column.items.map(item => (
                  <li key={item.key || item.label}>
                    {item.soon ? (
                      <span className={soonStyle}>{item.key ? t(locale, item.key) : item.label} <span className="text-ink-200">· {t(locale, 'footer.soon')}</span></span>
                    ) : item.mail ? (
                      <a href={`mailto:${item.mail}`} className={linkStyle}>{t(locale, item.key)} — {item.mail}</a>
                    ) : (
                      <Link to={item.private ? item.to : publicPathForLocale(item.to, locale)} className={linkStyle}>{t(locale, item.key)}</Link>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <div className="mt-12 flex flex-col items-start justify-between gap-3 border-t border-ink-100 pt-6 text-[12px] text-ink-400 sm:flex-row sm:items-center">
          <span>{t(locale, 'footer.copyright')}</span>
          <span className="flex gap-5">
            <Link to={publicPathForLocale('/privacy', locale)} className={linkStyle}>{t(locale, 'footer.privacy')}</Link>
            <Link to={publicPathForLocale('/terms', locale)} className={linkStyle}>{t(locale, 'footer.terms')}</Link>
            <span>{t(locale, 'footer.readiness')}</span>
          </span>
        </div>
      </div>
    </footer>
  )
}
