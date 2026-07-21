import { useEffect, useMemo, useRef, useState } from 'react'
import { motion } from 'framer-motion'
import { chunkRows } from './respondentLayout.js'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'

function getCardStatus(card, index, answeredCount) {
  if (card?.answered) return 'Answered'
  if (index < answeredCount) return 'Answered'
  return 'Profile ready'
}

function PersonaCard({ card, index, answeredCount, active, onSelect, zh }) {
  const rawStatus = getCardStatus(card, index, answeredCount)
  const answered = rawStatus === 'Answered'
  const status = zh ? (answered ? '已回答' : '画像就绪') : rawStatus
  return (
    <button
      type="button"
      onClick={() => onSelect(card)}
      className={`group flex min-h-[104px] w-full items-start gap-3 rounded-2xl border p-3 text-left transition ${
        active
          ? 'border-blue-300 bg-blue-50/70 shadow-[0_0_0_3px_rgba(94,106,210,0.18)]'
          : answered
            ? 'border-blue-200 bg-blue-50/35 hover:border-blue-300'
            : 'border-ink-200 bg-surface hover:border-ink-300'
      }`}
    >
      <div className="relative grid h-12 w-12 shrink-0 place-items-center overflow-hidden rounded-2xl border border-ink-200 bg-ink-50">
        <img src={card.avatar} alt="" className="h-10 w-10 object-contain opacity-90 invert" />
        <span className={`absolute right-1.5 top-1.5 h-2 w-2 rounded-full ${answered ? 'bg-blue-500' : 'bg-ink-400'}`} />
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="truncate text-[13px] font-700 text-ink-800">{card.title}</div>
            <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-ink-400">
              <span>{card.persona_id}</span>
              {card.masked_nick && <span className="truncate font-mono">{card.masked_nick}</span>}
            </div>
          </div>
          <span className={`shrink-0 rounded-full px-2 py-0.5 text-[10.5px] font-700 ${answered ? 'bg-blue-100 text-blue-700' : 'bg-ink-100 text-ink-500'}`}>{status}</span>
        </div>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {(card.tags || []).slice(0, 5).map((tag, i) => (
            <span key={`${tag}-${i}`} className="max-w-full truncate rounded-full border border-ink-200 bg-ink-50 px-2 py-0.5 text-[11px] text-ink-600">
              {tag}
            </span>
          ))}
        </div>
      </div>
    </button>
  )
}

function Detail({ card, onClose, zh }) {
  if (!card) return null
  const stance = card.stance || {}
  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: -4, height: 0 }}
      animate={{ opacity: 1, y: 0, height: 'auto' }}
      exit={{ opacity: 0, y: -4, height: 0 }}
      className="overflow-hidden rounded-2xl border border-blue-200 bg-blue-50/35 p-4"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-[13px] font-800 text-ink-800">{card.title}</div>
          <div className="mt-0.5 text-[11.5px] text-ink-400">{card.persona_id} · {card.masked_nick || (zh ? '匿名' : 'anonymous')}</div>
        </div>
        <button onClick={onClose} className="rounded-full border border-ink-200 px-2 py-0.5 text-[11px] text-ink-500 hover:border-blue-200 hover:text-blue-600">{zh ? '收起' : 'Collapse'}</button>
      </div>
      <div className="mt-3 grid gap-2 sm:grid-cols-2">
        {Object.entries(stance).slice(0, 6).map(([key, cell]) => {
          const rawValue = cell?.value ?? cell?.值
          const value = Array.isArray(rawValue) ? rawValue.join(', ') : rawValue
          if (!value || value === 'NA') return null
          return (
            <div key={key} className="rounded-xl border border-ink-200 bg-surface px-3 py-2">
              <div className="text-[11px] text-ink-400">{key}</div>
              <div className="mt-0.5 text-[12.5px] font-700 text-ink-700">{value}</div>
            </div>
          )
        })}
      </div>
      {card.grounding && <div className="mt-3 rounded-xl bg-surface px-3 py-2 text-[12px] leading-relaxed text-ink-500">{zh ? '证据' : 'Evidence'}: {card.grounding}</div>}
    </motion.div>
  )
}

function useResponsiveColumns() {
  const ref = useRef(null)
  const [columns, setColumns] = useState(1)

  useEffect(() => {
    const node = ref.current
    if (!node) return
    const update = () => {
      const width = node.clientWidth
      setColumns(width >= 920 ? 3 : width >= 620 ? 2 : 1)
    }
    update()
    const ro = new ResizeObserver(update)
    ro.observe(node)
    window.addEventListener('resize', update)
    return () => {
      ro.disconnect()
      window.removeEventListener('resize', update)
    }
  }, [])

  return [ref, columns]
}

export default function PersonaCluster({ cards = [], answeredCount = 0, compact = false }) {
  const { locale } = useLocale()
  const zh = isZh(locale)
  const [selectedId, setSelectedId] = useState(null)
  const [gridRef, columns] = useResponsiveColumns()
  const visible = useMemo(() => cards.slice(0, compact ? 12 : 200), [cards, compact])
  const rows = useMemo(() => chunkRows(visible, columns), [visible, columns])

  if (!cards.length) return null

  return (
    <div className="flex h-full min-h-0 flex-col rounded-3xl border border-ink-200 bg-canvas/40">
      <div className="shrink-0 border-b border-ink-200 px-4 py-3">
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="text-[13px] font-800 text-ink-800">{zh ? `${cards.length} 位受访者已就绪` : `${cards.length} respondents ready`}</div>
            <div className="mt-0.5 text-[12px] text-ink-400">{zh ? '匹配后显示画像；分析过程中实时更新回答状态。' : 'Profiles appear after matching; response status updates during analysis.'}</div>
          </div>
          <div className="rounded-full border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] font-700 text-blue-700">{Math.min(answeredCount, cards.length)} / {cards.length}</div>
        </div>
      </div>

      <div ref={gridRef} className="min-h-0 flex-1 overflow-y-auto p-4">
        <motion.div layout className="space-y-3">
          {rows.map((row, rowIndex) => (
            <div key={row.map((card) => card.persona_id).join('-')} className="space-y-3">
              <motion.div layout className="grid gap-3" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}>
                {row.map((card, colIndex) => {
                  const index = rowIndex * columns + colIndex
                  return (
                    <PersonaCard
                      key={card.persona_id || index}
                      card={card}
                      index={index}
                      answeredCount={answeredCount}
                      active={card.persona_id === selectedId}
                      onSelect={(next) => setSelectedId((old) => old === next.persona_id ? null : next.persona_id)}
                      zh={zh}
                    />
                  )
                })}
              </motion.div>
              {row.some((card) => card.persona_id === selectedId) && (
                <Detail card={row.find((card) => card.persona_id === selectedId)} onClose={() => setSelectedId(null)} zh={zh} />
              )}
            </div>
          ))}
        </motion.div>
      </div>
    </div>
  )
}
