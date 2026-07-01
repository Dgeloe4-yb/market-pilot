import { useEffect, useState } from 'react'

/* 左右固定指示轨 —— 中间 Home 内容原样滚动,两侧显示「当前在第几章 + 章节名」。
   左=Apple 风章节数字;右=章节名清单(当前高亮,可点跳转)。
   纯滚动监听(无 framer / 无 pin),不动任何内容。lg 以下隐藏。 */

const HOME_CHAPTERS = [
  { id: 'ch-hero', name: 'Conversational insight' },
  { id: 'ch-sources', name: 'Data sources' },
  { id: 'ch-pipeline', name: 'Real pipeline' },
  { id: 'ch-diff', name: 'Invented vs found' },
  { id: 'ch-stats', name: 'Pattern scale' },
]

export default function ScrollRails({ chapters = HOME_CHAPTERS }) {
  const CHAPTERS = chapters
  const [active, setActive] = useState(0)

  useEffect(() => {
    const onScroll = () => {
      const mid = window.innerHeight / 2
      let best = 0
      let bestDist = Infinity
      CHAPTERS.forEach((c, i) => {
        const el = document.getElementById(c.id)
        if (!el) return
        const r = el.getBoundingClientRect()
        const center = r.top + r.height / 2
        const d = Math.abs(center - mid)
        if (d < bestDist) {
          bestDist = d
          best = i
        }
      })
      setActive((a) => (a === best ? a : best))
    }
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('resize', onScroll)
    return () => {
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', onScroll)
    }
  }, [])

  const go = (id) => {
    const el = document.getElementById(id)
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }

  const N = CHAPTERS.length

  return (
    <>
      {/* 左:Apple 风章节数字(SF Pro 系统栈 · Mac/iOS 渲染真 SF,Win 回落) */}
      <div
        className="pointer-events-none fixed left-8 top-1/2 z-30 hidden -translate-y-1/2 select-none lg:block"
        style={{ fontFamily: '-apple-system, BlinkMacSystemFont, "SF Pro Display", "Helvetica Neue", Inter, Arial, sans-serif' }}
      >
        <div
          key={active}
          className="chap-num text-[40px] font-600 leading-none tracking-tight text-ink-700"
          style={{ fontVariantNumeric: 'tabular-nums' }}
        >
          {String(active + 1).padStart(2, '0')}
        </div>
        <div className="mt-1 text-[12px] font-500 tracking-[0.16em] text-ink-400" style={{ fontVariantNumeric: 'tabular-nums' }}>
          ／ {String(N).padStart(2, '0')}
        </div>
      </div>

      {/* 右:章节名清单 */}
      <div className="fixed right-8 top-1/2 z-30 hidden -translate-y-1/2 flex-col items-end gap-3 text-right lg:flex">
        {CHAPTERS.map((c, i) => {
          const on = i === active
          return (
            <button
              key={c.id}
              onClick={() => go(c.id)}
              className="group flex items-center gap-2.5"
            >
              <span
                className={`font-display transition-all duration-300 ${
                  on
                    ? 'text-[15px] font-700 text-ink-900'
                    : 'text-[13px] font-600 text-ink-400 opacity-45 group-hover:opacity-90'
                }`}
              >
                {c.name}
              </span>
              <span
                className={`h-px transition-all duration-300 ${
                  on ? 'w-6 bg-blue-400' : 'w-3 bg-ink-400/50'
                }`}
              />
            </button>
          )
        })}
      </div>
    </>
  )
}
