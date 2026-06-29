import { useEffect, useRef, useState } from 'react'

/* 数字滚动 —— 挂载即从 0 滚到 end。
   兼容本项目预览坑:rAF 在隐藏标签页会被节流,故加 setTimeout 兜底,保证一定落到终值。 */
export default function CountUp({ end = 0, duration = 1400, prefix = '', suffix = '', className = '' }) {
  const [val, setVal] = useState(0)
  const ref = useRef({ raf: 0, to: 0 })

  useEffect(() => {
    let start = null
    const step = (ts) => {
      if (start === null) start = ts
      const p = Math.min((ts - start) / duration, 1)
      const eased = 1 - Math.pow(1 - p, 3)
      setVal(Math.round(end * eased))
      if (p < 1) ref.current.raf = requestAnimationFrame(step)
    }
    ref.current.raf = requestAnimationFrame(step)
    // 兜底:无论 rAF 是否被节流,duration 后强制落到终值
    ref.current.to = setTimeout(() => setVal(end), duration + 120)
    return () => {
      cancelAnimationFrame(ref.current.raf)
      clearTimeout(ref.current.to)
    }
  }, [end, duration])

  return (
    <span className={className}>
      {prefix}{val.toLocaleString()}{suffix}
    </span>
  )
}
