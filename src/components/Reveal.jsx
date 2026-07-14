import { useEffect, useRef, useState } from 'react'

/* Static HTML stays visible for crawlers and no-JS clients. The browser only
   hides offscreen items after hydration when it can safely reveal them later. */
export default function Reveal({ children, className = '', delay = 0, y = 18, as: Tag = 'div' }) {
  const ref = useRef(null)
  const [shown, setShown] = useState(true)

  useEffect(() => {
    const el = ref.current
    if (!el || typeof window === 'undefined') return undefined

    const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches === true
    if (reducedMotion || typeof window.IntersectionObserver === 'undefined') return undefined

    const viewportHeight = window.innerHeight || document.documentElement.clientHeight || 0
    const rect = el.getBoundingClientRect()
    const startsInView = rect.top < viewportHeight * 0.92 && rect.bottom > 0
    if (startsInView) return undefined

    let observer = null
    let settled = false
    let timeoutId = 0

    function reveal() {
      if (settled) return
      settled = true
      setShown(true)
      observer?.disconnect()
      window.clearTimeout(timeoutId)
    }

    setShown(false)
    observer = new window.IntersectionObserver(
      (entries) => entries.forEach((entry) => { if (entry.isIntersecting) reveal() }),
      { threshold: 0.15, rootMargin: '0px 0px -8% 0px' },
    )
    observer.observe(el)
    timeoutId = window.setTimeout(reveal, 2000)

    return () => {
      settled = true
      observer?.disconnect()
      window.clearTimeout(timeoutId)
    }
  }, [])

  return (
    <Tag
      ref={ref}
      className={className}
      style={{
        opacity: shown ? 1 : 0,
        transform: shown ? 'none' : `translateY(${y}px)`,
        transition: `opacity 0.6s cubic-bezier(0.22,1,0.36,1) ${delay}s, transform 0.6s cubic-bezier(0.22,1,0.36,1) ${delay}s`,
      }}
    >
      {children}
    </Tag>
  )
}
