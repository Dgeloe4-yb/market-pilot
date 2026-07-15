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
      {units.map((unit, index) => (
        <span
          key={index}
          aria-hidden="true"
          className="blur-text-unit"
          style={{
            '--blur-delay': `${startDelay + index * stagger}s`,
            '--blur-duration': `${duration}s`,
          }}
        >
          {animateBy === 'words' ? unit + (index < units.length - 1 ? ' ' : '') : unit}
        </span>
      ))}
    </span>
  )
}
