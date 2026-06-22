import { Link } from 'react-router-dom'

export default function Logo({ className = '', mark = true }) {
  return (
    <Link to="/" className={`group inline-flex items-center gap-2.5 ${className}`}>
      {mark && (
        <span className="grid h-8 w-8 place-items-center rounded-[10px] bg-blue-500 shadow-[0_6px_16px_-6px_rgba(0,102,255,0.7)] transition-transform group-hover:-translate-y-0.5">
          <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="#fff" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M5 18V8l7 6 7-6v10" />
          </svg>
        </span>
      )}
      <span className="font-display text-[17px] font-700 tracking-tight text-ink-900">
        Market<span className="text-blue-500"> Pilot</span>
      </span>
    </Link>
  )
}
