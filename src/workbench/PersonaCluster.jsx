import { useEffect, useMemo, useRef, useState } from 'react'
import { motion } from 'framer-motion'
import { chunkRows } from './respondentLayout.js'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'
import { panelMemberModel } from '../research/personaLibraryState.js'

function getCardStatus(card, index, answeredCount) {
  if (card?.answered) return 'answered'
  if (index < answeredCount) return 'answered'
  return 'ready'
}

function normalizeMember(card, locale, dimensionSchema) {
  return panelMemberModel(card, locale, dimensionSchema)
}

function PersonaCard({ card, index, answeredCount, active, onSelect, onFavorite, locale, dimensionSchema }) {
  const zh = isZh(locale)
  const member = normalizeMember(card, locale, dimensionSchema)
  const answered = getCardStatus(card, index, answeredCount) === 'answered'
  return (
    <article className={`group flex min-h-[112px] w-full items-start gap-3 rounded-2xl border p-3.5 text-left transition ${active ? 'border-blue-300 bg-blue-50/35 shadow-[0_0_0_3px_rgba(94,106,210,0.14)]' : answered ? 'border-blue-200 bg-blue-50/20 hover:border-blue-300' : 'border-ink-200 bg-surface hover:border-ink-300'}`}>
      <div className={`grid h-11 w-11 shrink-0 place-items-center rounded-2xl border font-mono text-[11px] font-800 ${member.personaType === 'real' ? 'border-blue-200 bg-blue-50/50 text-blue-500' : 'border-ink-200 bg-ink-50 text-ink-600'}`}>
        {member.personaType === 'real' ? 'R' : 'C'}
      </div>
      <div className="min-w-0 flex-1">
        <button type="button" onClick={() => onSelect(member.panelMemberId)} className="block w-full text-left">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="truncate text-[13px] font-800 text-ink-800">{member.title}</div>
            <div className="mt-0.5 truncate font-mono text-[10.5px] text-ink-400">{member.panelMemberLabel}</div>
          </div>
          <span className={`shrink-0 rounded-full px-2 py-0.5 text-[10.5px] font-700 ${answered ? 'bg-blue-100 text-blue-700' : 'bg-ink-100 text-ink-500'}`}>{answered ? (zh ? '已回答' : 'Answered') : (zh ? '画像就绪' : 'Profile ready')}</span>
        </div>
        <div className="mt-2 flex flex-wrap gap-1.5">
          <span className="rounded-full border border-ink-200 bg-ink-50 px-2 py-0.5 text-[10.5px] font-700 text-ink-500">{member.typeLabel}</span>
          {(member.dimensions.length ? member.dimensionChips : member.signals).slice(0, 4).map((signal) => <span key={signal} className="max-w-full truncate rounded-full border border-ink-200 bg-ink-50 px-2 py-0.5 text-[11px] text-ink-600">{signal}</span>)}
        </div>
        </button>
        {member.canFavorite && onFavorite && (
          <button type="button" onClick={() => onFavorite(member.panelMemberId)} className="mt-2 rounded-full border border-blue-200 px-2.5 py-1 text-[10.5px] font-700 text-blue-600 hover:bg-blue-50">
            {zh ? '收藏到 Persona 库' : 'Save to Persona library'}
          </button>
        )}
      </div>
    </article>
  )
}

function Detail({ card, onClose, locale, dimensionSchema }) {
  if (!card) return null
  const zh = isZh(locale)
  const member = normalizeMember(card, locale, dimensionSchema)
  return (
    <motion.div layout initial={{ opacity: 0, y: -4, height: 0 }} animate={{ opacity: 1, y: 0, height: 'auto' }} exit={{ opacity: 0, y: -4, height: 0 }} className="overflow-hidden rounded-2xl border border-blue-200 bg-blue-50/25 p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2"><span className="text-[13px] font-800 text-ink-800">{member.title}</span><span className="rounded-full border border-ink-200 px-2 py-0.5 text-[10.5px] font-700 text-ink-500">{member.typeLabel}</span></div>
          <div className="mt-1 font-mono text-[10.5px] text-ink-400">{member.panelMemberLabel}</div>
        </div>
        <button type="button" onClick={onClose} className="rounded-full border border-ink-200 px-2.5 py-1 text-[11px] text-ink-500 hover:border-blue-200 hover:text-blue-600">{zh ? '收起' : 'Collapse'}</button>
      </div>
      {member.summary && <p className="mt-3 text-[12.5px] leading-relaxed text-ink-600">{member.summary}</p>}
      {member.dimensions.length > 0 && <div className="mt-3 grid gap-2 sm:grid-cols-2">{member.dimensions.map((dimension) => <div key={dimension.key} className="rounded-xl border border-ink-200 bg-surface px-3 py-2"><div className="text-[10.5px] font-700 text-ink-500">{dimension.label}</div><div className={`mt-1 text-[12px] leading-relaxed ${dimension.status === 'NA' ? 'text-ink-400' : 'text-ink-700'}`}>{dimension.displayValue}</div></div>)}</div>}
      {member.dimensions.length === 0 && member.signals.length > 0 && <div className="mt-3 grid gap-2 sm:grid-cols-2">{member.signals.slice(0, 8).map((signal) => <div key={signal} className="rounded-xl border border-ink-200 bg-surface px-3 py-2 text-[12px] leading-relaxed text-ink-600">{signal}</div>)}</div>}
      {member.membership && (member.membership.tags.length > 0 || member.membership.group || member.membership.note) && <div className="mt-3 rounded-xl border border-ink-200 bg-surface px-3 py-2 text-[11.5px] leading-relaxed text-ink-500"><span className="font-700 text-ink-600">{zh ? '个人库私有信息' : 'Private library details'}</span>{member.membership.group ? ` · ${member.membership.group}` : ''}{member.membership.tags.length ? ` · ${member.membership.tags.join(' / ')}` : ''}{member.membership.note ? ` · ${member.membership.note}` : ''}</div>}
    </motion.div>
  )
}

function useResponsiveColumns() {
  const ref = useRef(null)
  const [columns, setColumns] = useState(1)
  useEffect(() => {
    const node = ref.current
    if (!node) return undefined
    const update = () => setColumns(node.clientWidth >= 920 ? 3 : node.clientWidth >= 620 ? 2 : 1)
    update()
    const observer = new ResizeObserver(update)
    observer.observe(node)
    window.addEventListener('resize', update)
    return () => { observer.disconnect(); window.removeEventListener('resize', update) }
  }, [])
  return [ref, columns]
}

export default function PersonaCluster({ cards = [], dimensionSchema = [], answeredCount = 0, compact = false, onFavorite = null }) {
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
          <div><div className="text-[13px] font-800 text-ink-800">{zh ? `${cards.length} 位面板成员已冻结` : `${cards.length} panel members frozen`}</div><div className="mt-0.5 text-[12px] text-ink-400">{zh ? '编号只属于本次研究，不是稳定 Persona ID。' : 'Member numbers belong to this study only; they are not stable persona IDs.'}</div></div>
          <div className="rounded-full border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] font-700 text-blue-700">{Math.min(answeredCount, cards.length)} / {cards.length}</div>
        </div>
      </div>
      <div ref={gridRef} className="min-h-0 flex-1 overflow-y-auto p-4">
        <motion.div layout className="space-y-3">
          {rows.map((row, rowIndex) => {
            const rowKey = row.map((card, index) => card.panel_member_id || `member-${rowIndex}-${index}`).join('-')
            return (
              <div key={rowKey} className="space-y-3">
                <motion.div layout className="grid gap-3" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}>
                  {row.map((card, colIndex) => {
                    const index = rowIndex * columns + colIndex
                    const memberId = card.panel_member_id || ''
                    return <PersonaCard key={memberId || index} card={card} index={index} answeredCount={answeredCount} active={Boolean(memberId) && memberId === selectedId} onSelect={(next) => setSelectedId((old) => old === next ? null : next)} onFavorite={onFavorite} locale={locale} dimensionSchema={dimensionSchema} />
                  })}
                </motion.div>
                {row.some((card) => card.panel_member_id && card.panel_member_id === selectedId) && <Detail card={row.find((card) => card.panel_member_id === selectedId)} onClose={() => setSelectedId(null)} locale={locale} dimensionSchema={dimensionSchema} />}
              </div>
            )
          })}
        </motion.div>
      </div>
    </div>
  )
}
