import { useEffect, useRef, useState } from 'react'
import LogoLoop from './LogoLoop.jsx'
import { IconCheck, IconChevronRight, IconUsers } from './Icons.jsx'

/* 三路并发 pinned 章节区(软 pin)——单轴滚动驱动:
   左=Apple 风章节数字;中=该章真实可交互内容;右=章节名清单(当前高亮)。
   用 CSS sticky 软 pin(中间内容照常可点击),不锁成 scrub。 */

const LOGOS = [
  { slug: 'reddit', name: 'Reddit' }, { slug: 'tiktok', name: 'TikTok' },
  { slug: 'youtube', name: 'YouTube' }, { slug: 'instagram', name: 'Instagram' },
  { slug: 'x', name: 'X' }, { slug: 'xiaohongshu', name: 'REDnote' },
  { slug: 'wechat', name: 'WeChat' }, { slug: 'discord', name: 'Discord' },
  { slug: 'telegram', name: 'Telegram' }, { slug: 'bilibili', name: 'Bilibili' },
  { slug: 'zhihu', name: 'Zhihu' }, { slug: 'quora', name: 'Quora' },
]

/* —— 中栏内容 —— */
const PIPE = [
  { t: '真实语料采集', meta: '34 帖 · 612 评论', d: '从 Reddit + TikTok 实时抓取真实声音' },
  { t: '去噪清洗', meta: '保留 571', d: '剔除占位 / 纯符号 / 零信息复读' },
  { t: '命中相关人群', meta: '87 人', d: '312 人设中筛出有相关信号者' },
  { t: '多智能体作答', meta: '87 / 87', d: '逐人推演态度,必引原话为证' },
]

function ChapterPipeline() {
  const [open, setOpen] = useState(0)
  return (
    <div className="w-full max-w-md space-y-2">
      {PIPE.map((s, i) => {
        const isOpen = i === open
        return (
          <div key={s.t} className="rounded-xl border border-white/[0.07] bg-white/[0.03]">
            <button onClick={() => setOpen(isOpen ? -1 : i)} className="flex w-full items-center gap-3 px-3.5 py-2.5 text-left">
              <span className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-blue-500 text-white"><IconCheck className="text-[11px]" /></span>
              <span className="flex-1 text-[13px] font-700 text-ink-800">{s.t}</span>
              <span className="font-mono text-[10.5px] text-blue-300">{s.meta}</span>
              <IconChevronRight className={`text-[12px] text-ink-400 transition-transform ${isOpen ? 'rotate-90' : ''}`} />
            </button>
            <div style={{ maxHeight: isOpen ? 80 : 0, opacity: isOpen ? 1 : 0, overflow: 'hidden', transition: 'max-height .3s ease, opacity .3s ease' }}>
              <div className="px-3.5 pb-3 text-[12px] leading-relaxed text-ink-500">{s.d}</div>
            </div>
          </div>
        )
      })}
    </div>
  )
}

function ChapterCompare() {
  return (
    <div className="grid w-full max-w-md grid-cols-2 gap-3">
      <div className="rounded-xl border border-dashed border-ink-300 bg-white/[0.015] p-4 opacity-80">
        <div className="font-mono text-[11px] uppercase tracking-[0.16em] text-ink-400">其他</div>
        <div className="mt-3 flex items-center gap-2 text-[12.5px] text-ink-500"><span className="grid h-7 w-7 place-items-center rounded-lg bg-ink-200 text-ink-400"><IconUsers /></span>凭空编</div>
        <div className="mt-3 text-[12px] text-ink-400">证据：无 · 查无此人</div>
      </div>
      <div className="rounded-xl border border-blue-400/25 bg-blue-500/[0.06] p-4">
        <div className="font-mono text-[11px] uppercase tracking-[0.16em] text-blue-400">Market Pilot</div>
        <div className="mt-3 flex items-center gap-2 text-[12.5px] text-ink-800"><span className="grid h-7 w-7 place-items-center rounded-lg bg-blue-500/15 text-blue-300"><IconUsers /></span>真实提炼</div>
        <div className="mt-3 text-[12px] text-blue-300">原话 · 置信度 0.92</div>
      </div>
    </div>
  )
}

function ChapterStats() {
  return (
    <div className="flex w-full max-w-md items-center justify-center gap-6">
      <div className="text-center">
        <div className="font-display text-[40px] font-800 leading-none text-ink-400">1</div>
        <div className="mt-2 text-[12px] text-ink-400">LLM 编的无数个「人设」</div>
      </div>
      <span className="font-mono text-[12px] text-ink-500">而我们</span>
      <div className="rounded-2xl border border-blue-400/30 bg-blue-500/[0.07] px-6 py-4 text-center shadow-[0_0_40px_-12px_rgba(94,106,210,0.6)]">
        <div className="font-display text-[40px] font-800 leading-none text-blue-300">200+</div>
        <div className="mt-2 text-[12px] font-600 text-ink-700">真实的人,各自表态</div>
      </div>
    </div>
  )
}

function ChapterSources() {
  return <div className="w-full"><LogoLoop logos={LOGOS} rows={3} size={22} /></div>
}

const CHAPTERS = [
  { name: '真实流水线', eyebrow: 'Pipeline', render: () => <ChapterPipeline /> },
  { name: '编 vs 找', eyebrow: 'The difference', render: () => <ChapterCompare /> },
  { name: '量变到质变', eyebrow: 'By the numbers', render: () => <ChapterStats /> },
  { name: '数据来源', eyebrow: 'Sources', render: () => <ChapterSources /> },
]

export default function PinnedChapters() {
  const ref = useRef(null)
  const [active, setActive] = useState(0)
  const N = CHAPTERS.length

  useEffect(() => {
    const onScroll = () => {
      const el = ref.current
      if (!el) return
      const rect = el.getBoundingClientRect()
      const total = el.offsetHeight - window.innerHeight
      const passed = Math.min(Math.max(-rect.top, 0), total)
      const p = total > 0 ? passed / total : 0
      const idx = Math.min(N - 1, Math.floor(p * N + 0.0001))
      setActive((a) => (a === idx ? a : idx))
    }
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('resize', onScroll)
    return () => {
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', onScroll)
    }
  }, [N])

  const chap = CHAPTERS[active]

  return (
    <section ref={ref} style={{ height: `${N * 90}vh` }} className="relative">
      <div className="sticky top-0 flex h-screen items-center overflow-hidden">
        <div className="mx-auto grid w-full max-w-6xl grid-cols-[auto_1fr_auto] items-center gap-8 px-6 sm:px-10">
          {/* 左:Apple 风章节数字 */}
          <div className="select-none">
            <div key={active} className="chap-num font-display text-[88px] font-800 leading-none tracking-tight text-ink-900 sm:text-[120px]">
              {String(active + 1).padStart(2, '0')}
            </div>
            <div className="mt-2 font-mono text-[12px] tracking-[0.2em] text-ink-400">／ {String(N).padStart(2, '0')}</div>
          </div>

          {/* 中:该章真实可交互内容 */}
          <div className="flex min-h-[260px] items-center justify-center">
            <div key={active} className="chap-in flex w-full justify-center">
              {chap.render()}
            </div>
          </div>

          {/* 右:章节名清单 */}
          <div className="flex flex-col items-end gap-3 text-right">
            {CHAPTERS.map((c, i) => {
              const on = i === active
              return (
                <button
                  key={c.name}
                  onClick={() => {
                    const el = ref.current
                    if (!el) return
                    const total = el.offsetHeight - window.innerHeight
                    const y = el.offsetTop + (total * (i + 0.5)) / N
                    window.scrollTo({ top: y, behavior: 'smooth' })
                  }}
                  className={`font-display transition-all duration-300 ${on ? 'text-[20px] font-800 text-ink-900 sm:text-[24px]' : 'text-[15px] font-600 text-ink-400 opacity-50 hover:opacity-100'}`}
                >
                  {c.name}
                </button>
              )
            })}
          </div>
        </div>
      </div>
    </section>
  )
}
