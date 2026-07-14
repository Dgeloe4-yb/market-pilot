import { useNavigate } from 'react-router-dom'
import { IconArrowRight, IconArrowUpRight } from '../components/Icons.jsx'
import HeroGallery from '../solutions/HeroGallery.jsx'
import ScenarioCatalog from '../solutions/ScenarioCatalog.jsx'
import Breadcrumb from '../components/Breadcrumb.jsx'

export default function Solutions() {
  const navigate = useNavigate()
  return (
    <div className="relative overflow-hidden">
      <Breadcrumb items={[{ label: 'Use cases' }]} />
      <HeroGallery />
      <ScenarioCatalog />

      <section className="relative mx-auto max-w-3xl px-5 pb-24 pt-6 text-center sm:px-8">
        <h2 className="font-display text-[26px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[32px]">
          The fastest way to understand it is to run one.
        </h2>
        <div className="mt-7 flex flex-wrap items-center justify-center gap-3">
          <button
            onClick={() => navigate('/research')}
            className="inline-flex items-center gap-2 rounded-full bg-blue-500 px-6 py-3 text-[14.5px] font-600 text-white transition-all hover:bg-blue-600 active:scale-[0.98]"
          >
            Start a research run <IconArrowRight />
          </button>
          <button
            onClick={() => navigate('/tech')}
            className="inline-flex items-center gap-1.5 rounded-full border border-ink-300 bg-surface px-6 py-3 text-[14.5px] font-600 text-ink-700 transition-colors hover:border-blue-300 hover:text-blue-600"
          >
            See how it stays grounded <IconArrowUpRight />
          </button>
        </div>
      </section>
    </div>
  )
}
