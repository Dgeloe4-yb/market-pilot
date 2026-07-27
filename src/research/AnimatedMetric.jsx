import { useEffect, useRef, useState } from 'react'

export default function AnimatedMetric({
  value,
  previousValue,
  reducedMotion = false,
  refinedLabel = null,
}) {
  const start = Number.isInteger(previousValue) ? previousValue : value
  const end = Number.isInteger(value) ? value : start
  const [display, setDisplay] = useState(end)
  const latestRef = useRef(end)

  useEffect(() => {
    const from = Number.isInteger(latestRef.current) ? latestRef.current : start
    latestRef.current = end
    if (reducedMotion || from === end) {
      setDisplay(end)
      return undefined
    }
    const duration = 360
    const startedAt = performance.now()
    let frame = null
    const tick = (now) => {
      const progress = Math.min(1, (now - startedAt) / duration)
      setDisplay(Math.round(from + ((end - from) * progress)))
      if (progress < 1) frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => {
      if (frame) cancelAnimationFrame(frame)
    }
  }, [end, reducedMotion, start])

  return (
    <span>
      <span className="tabular-nums">{display}</span>
      {end < start && refinedLabel && (
        <span className="ml-1 text-[10px] font-600 text-amber-600">
          {refinedLabel}
        </span>
      )}
    </span>
  )
}
