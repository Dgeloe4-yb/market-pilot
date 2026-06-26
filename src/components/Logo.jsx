import { Link } from 'react-router-dom'

export default function Logo({ className = '', mark = true }) {
  return (
    <Link to="/" className={`group inline-flex items-center gap-2.5 ${className}`}>
      {mark && (
        <img src="/market-pilot-logo.svg" alt="" className="h-8 w-8 transition-transform group-hover:-translate-y-0.5" />
      )}
      <span className="font-display text-[17px] font-700 tracking-tight text-ink-900">
        Market<span className="text-blue-500"> Pilot</span>
      </span>
    </Link>
  )
}
