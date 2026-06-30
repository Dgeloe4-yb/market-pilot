import { useRef } from 'react'

/* React Bits · SpotlightCard —— 光标跟随的径向光晕(Linear 招牌玻璃卡)。
   样式见 index.css 的 .spotlight-card。 */
export default function SpotlightCard({
  children,
  className = '',
  spotlightColor = 'rgba(94, 106, 210, 0.22)',
}) {
  const ref = useRef(null)
  const onMove = (e) => {
    const el = ref.current
    if (!el) return
    const r = el.getBoundingClientRect()
    el.style.setProperty('--mx', `${e.clientX - r.left}px`)
    el.style.setProperty('--my', `${e.clientY - r.top}px`)
  }
  return (
    <div
      ref={ref}
      onMouseMove={onMove}
      className={`spotlight-card ${className}`}
      style={{ '--spot': spotlightColor }}
    >
      {children}
    </div>
  )
}
