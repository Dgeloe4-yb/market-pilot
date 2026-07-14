import { Link } from 'react-router-dom'
import Seo from '../components/Seo.jsx'

export default function NotFound() {
  return (
    <div className="relative flex min-h-[80vh] flex-col items-center justify-center px-5 text-center">
      <Seo
        title="Page not found · Market Pilot"
        description="The page you are looking for does not exist."
        noindex
        canonical="https://marketpilot.worldon.ai/404"
      />

      <div className="mb-6 font-mono text-[13px] font-600 uppercase tracking-[0.32em] text-blue-500">
        404
      </div>
      <h1 className="font-display text-[32px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[48px]">
        Page not found
      </h1>
      <p className="mt-4 max-w-md text-[15px] leading-relaxed text-ink-500">
        The page you are looking for might have been moved, renamed, or does not exist.
      </p>
      <div className="mt-8 flex flex-wrap items-center justify-center gap-4">
        <Link
          to="/"
          className="inline-flex h-11 items-center gap-2 rounded-full bg-blue-500 px-6 text-[14px] font-600 text-white shadow-[0_10px_24px_-10px_rgba(0,0,0,0.8)] transition-all hover:bg-blue-600 active:scale-[0.98]"
        >
          Back to home
        </Link>
        <Link
          to="/blog"
          className="inline-flex h-11 items-center gap-2 rounded-full border border-ink-300 bg-surface px-6 text-[14px] font-600 text-ink-700 transition-colors hover:border-blue-300 hover:text-blue-600"
        >
          Read the blog
        </Link>
      </div>
    </div>
  )
}
