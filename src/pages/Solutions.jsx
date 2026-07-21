import { useNavigate } from 'react-router-dom'
import { IconArrowRight, IconArrowUpRight } from '../components/Icons.jsx'
import HeroGallery from '../solutions/HeroGallery.jsx'
import ScenarioCatalog from '../solutions/ScenarioCatalog.jsx'
import Breadcrumb from '../components/Breadcrumb.jsx'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { t } from '../i18n/copy.js'
import { publicPathForLocale } from '../i18n/locale.js'

export default function Solutions() {
  const navigate = useNavigate()
  const { locale } = useLocale()
  return (
    <div className="relative overflow-hidden">
      <Breadcrumb items={[{ label: t(locale, 'solutions.crumb') }]} />
      <HeroGallery />
      <ScenarioCatalog />

      <section className="relative mx-auto max-w-3xl px-5 pb-24 pt-6 text-center sm:px-8">
        <h2 className="font-display text-[26px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[32px]">
          {t(locale, 'solutions.title')}
        </h2>
        <div className="mt-7 flex flex-wrap items-center justify-center gap-3">
          <button
            onClick={() => navigate('/research')}
            className="inline-flex items-center gap-2 rounded-full bg-blue-500 px-6 py-3 text-[14.5px] font-600 text-white transition-all hover:bg-blue-600 active:scale-[0.98]"
          >
            {t(locale, 'solutions.start')} <IconArrowRight />
          </button>
          <button
            onClick={() => navigate(publicPathForLocale('/tech', locale))}
            className="inline-flex items-center gap-1.5 rounded-full border border-ink-300 bg-surface px-6 py-3 text-[14.5px] font-600 text-ink-700 transition-colors hover:border-blue-300 hover:text-blue-600"
          >
            {t(locale, 'solutions.tech')} <IconArrowUpRight />
          </button>
        </div>
      </section>
    </div>
  )
}
