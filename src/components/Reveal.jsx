import { useEffect, useRef, useState } from 'react'

/* 滚动入场 —— 进入视口时淡入上移。IntersectionObserver 触发(真实浏览器);
   不支持 IO 的环境直接显示,绝不把内容卡成隐藏。 */
export default function Reveal({ children, className = '', delay = 0, y = 18, as: Tag = 'div' }) {
  const ref = useRef(null)
  const [shown, setShown] = useState(false)

  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') { setShown(true); return }
    const el = ref.current
    if (!el) return
    const io = new IntersectionObserver(
      (entries) => entries.forEach((e) => { if (e.isIntersecting) { setShown(true); io.disconnect() } }),
      { threshold: 0.15, rootMargin: '0px 0px -8% 0px' }
    )
    io.observe(el)
    // 兜底:IO 在某些环境(隐藏标签页等)不触发时,2s 后强制显示,绝不卡成隐藏
    const t = setTimeout(() => setShown(true), 2000)
    return () => { io.disconnect(); clearTimeout(t) }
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
