import { useLocale } from './LocaleContext.jsx'

export default function LocaleSwitch({ className = '' }) {
  const { locale, setLocale } = useLocale()
  const next = locale === 'en' ? 'zh-CN' : 'en'
  return <button type="button" className={className} onClick={() => setLocale(next)} aria-label={next === 'zh-CN' ? '切换为中文' : 'Switch to English'}>{locale === 'en' ? '中文' : 'EN'}</button>
}
