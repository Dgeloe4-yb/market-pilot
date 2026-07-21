import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { isContactFloatVisible } from './contactFloatVisibility.js'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'

export default function ContactFloat() {
  const { pathname } = useLocation()
  const { locale } = useLocale()
  const zh = isZh(locale)
  const [footerInView, setFooterInView] = useState(false)

  useEffect(() => {
    setFooterInView(false)
    const footer = document.querySelector('[data-contact-float-boundary]')
    if (!footer) return undefined
    const observer = new IntersectionObserver(([entry]) => setFooterInView(entry.isIntersecting), { threshold: 0 })
    observer.observe(footer)
    return () => observer.disconnect()
  }, [pathname])

  const visible = isContactFloatVisible({ pathname, footerInView })
  return (
    <a
      href="mailto:contact@renlab.ai"
      aria-label={zh ? '通过 contact@renlab.ai 联系 Market Pilot' : 'Contact Market Pilot at contact@renlab.ai'}
      className={`fixed bottom-5 right-5 z-30 inline-flex max-w-[calc(100vw-2.5rem)] items-center gap-2 rounded-2xl border border-white/[0.12] bg-white/[0.075] px-4 py-3 text-[13px] font-600 text-ink-800 shadow-[0_18px_56px_-24px_rgba(0,0,0,0.9),inset_0_1px_0_rgba(255,255,255,0.12)] backdrop-blur-2xl transition-all duration-200 sm:bottom-7 sm:right-7 sm:px-[18px] ${visible ? 'translate-y-0 opacity-100' : 'pointer-events-none translate-y-3 opacity-0'}`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-blue-400 shadow-[0_0_18px_rgba(120,130,230,0.65)]" />
      <span className="whitespace-nowrap text-ink-700">{zh ? '联系' : 'Contact'} <span className="text-ink-400">—</span> <span className="text-ink-900">contact@renlab.ai</span></span>
    </a>
  )
}
