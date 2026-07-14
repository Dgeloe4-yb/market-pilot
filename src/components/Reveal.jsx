import { useEffect, useLayoutEffect, useRef, useState } from 'react'

const useClientLayoutEffect = (import.meta.env.SSR || typeof window === 'undefined') ? useEffect : useLayoutEffect

/* Static HTML stays visible for crawlers and no-JS clients. The browser only
   hides offscreen items after hydration when it can safely reveal them later. */
export default function Reveal({ children, className = '', delay = 0, y = 18, as: Tag = 'div' }) {
  const ref = useRef(null)
  const [shown, setShown] = useState(true)
  const [armed, setArmed] = useState(false)

  useClientLayoutEffect(() => {
    const el = ref.current
    if (!el || typeof window === 'undefined') return undefined

    const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches === true
    if (reducedMotion || typeof window.IntersectionObserver === 'undefined') return undefined

    const viewportHeight = window.innerHeight || document.documentElement.clientHeight || 0
    const rect = el.getBoundingClientRect()
    const startsInView = rect.top < viewportHeight * 0.92 && rect.bottom > 0
    let observer = null
    let settled = false
    let timeoutId = 0
    let armFrame = 0
    let revealFrame = 0

    function reveal() {
      if (settled) return
      settled = true
      setShown(true)
      observer?.disconnect()
      window.clearTimeout(timeoutId)
    }

    setShown(false)
    armFrame = window.requestAnimationFrame(() => {
      setArmed(true)
      if (startsInView) revealFrame = window.requestAnimationFrame(reveal)
    })

    if (!startsInView) {
      observer = new window.IntersectionObserver(
        (entries) => entries.forEach((entry) => { if (entry.isIntersecting) reveal() }),
        { threshold: 0.15, rootMargin: '0px 0px -8% 0px' },
      )
      observer.observe(el)
      timeoutId = window.setTimeout(reveal, 2000)
    }

    return () => {
      settled = true
      observer?.disconnect()
      window.clearTimeout(timeoutId)
      window.cancelAnimationFrame(armFrame)
      window.cancelAnimationFrame(revealFrame)
    }
  }, [])

  return (
    <Tag
      ref={ref}
      className={className}
      style={{
        opacity: shown ? 1 : 0,
        transform: shown ? 'none' : `translateY(${y}px)`,
        transition: armed
          ? `opacity 0.6s cubic-bezier(0.22,1,0.36,1) ${delay}s, transform 0.6s cubic-bezier(0.22,1,0.36,1) ${delay}s`
          : 'none',
      }}
    >
      {children}
    </Tag>
  )
}
