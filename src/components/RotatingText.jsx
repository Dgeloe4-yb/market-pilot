import { useEffect, useState } from 'react'
import { motion } from 'framer-motion'

/* React Bits · RotatingText —— 词条轮播。每次切换重挂载当前词,模糊上滑入场。
   刻意不用 AnimatePresence(本项目 framer exit 回调不触发,会堆叠)。 */
export default function RotatingText({
  words = [],
  interval = 2400,
  className = '',
}) {
  const [i, setI] = useState(0)
  useEffect(() => {
    if (words.length <= 1) return
    const t = setInterval(() => setI((p) => (p + 1) % words.length), interval)
    return () => clearInterval(t)
  }, [words.length, interval])

  return (
    <span className="relative inline-block overflow-hidden align-bottom">
      <motion.span
        key={i}
        className={className}
        style={{ display: 'inline-block', whiteSpace: 'nowrap' }}
        initial={{ y: '0.9em', opacity: 0, filter: 'blur(5px)' }}
        animate={{ y: 0, opacity: 1, filter: 'blur(0px)' }}
        transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }}
      >
        {words[i]}
      </motion.span>
    </span>
  )
}
