import { motion } from 'framer-motion'

/* React Bits · BlurText —— 逐字(或逐词)从模糊+下沉浮现为清晰。
   中文无空格,默认按字符切分;暗合「真实噪声 → 清晰洞察」。 */
export default function BlurText({
  text = '',
  className = '',
  animateBy = 'chars',
  stagger = 0.09,
  duration = 0.6,
  startDelay = 0,
}) {
  const units = animateBy === 'words' ? text.split(' ') : Array.from(text)
  return (
    <span className={className} aria-label={text} style={{ display: 'inline-block' }}>
      {units.map((u, i) => (
        <motion.span
          key={i}
          aria-hidden="true"
          style={{ display: 'inline-block', whiteSpace: 'pre' }}
          initial={{ opacity: 0, filter: 'blur(12px)', y: '0.3em' }}
          animate={{ opacity: 1, filter: 'blur(0px)', y: 0 }}
          transition={{
            duration,
            delay: startDelay + i * stagger,
            ease: [0.22, 1, 0.36, 1],
          }}
        >
          {animateBy === 'words' ? u + (i < units.length - 1 ? ' ' : '') : u}
        </motion.span>
      ))}
    </span>
  )
}
