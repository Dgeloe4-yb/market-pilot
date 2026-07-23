import { useMemo, useState } from 'react'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'
import {
  libraryCardModel,
  toggleRequiredPersona,
} from './personaLibraryState.js'

const EMPTY_CUSTOM = { name: '', description: '', facts: '', traits: '' }
const EMPTY_MEMBERSHIP = { tags: '', note: '', group: '' }

function splitLines(value) {
  return String(value || '').split(/[,，\n]/).map((item) => item.trim()).filter(Boolean)
}

function Field({ label, as = 'input', ...props }) {
  const Component = as
  return (
    <label className="block">
      <span className="mb-1.5 block text-[11px] font-700 uppercase tracking-[0.14em] text-ink-400">{label}</span>
      <Component
        {...props}
        className="w-full rounded-xl border border-ink-200 bg-canvas/70 px-3 py-2.5 text-[13px] leading-relaxed text-ink-800 outline-none transition focus:border-blue-300 focus:ring-2 focus:ring-blue-200/30"
      />
    </label>
  )
}

function ActionButton({ children, tone = 'neutral', ...props }) {
  const styles = tone === 'primary'
    ? 'border-blue-300 bg-blue-500 text-white hover:bg-blue-400'
    : tone === 'danger'
      ? 'border-red-300/50 bg-red-50/20 text-red-300 hover:border-red-300'
      : 'border-ink-200 bg-canvas/50 text-ink-600 hover:border-blue-200 hover:text-blue-500'
  return (
    <button
      type="button"
      {...props}
      className={`rounded-full border px-3 py-1.5 text-[11.5px] font-700 transition disabled:cursor-not-allowed disabled:opacity-40 ${styles}`}
    >
      {children}
    </button>
  )
}

function MembershipEditor({ initialValue, zh, onCancel, onSave, busy }) {
  const [form, setForm] = useState(() => ({
    tags: (initialValue?.tags || []).join(', '),
    note: initialValue?.note || '',
    group: initialValue?.group || '',
  }))
  return (
    <div className="mt-4 grid gap-3 rounded-2xl border border-ink-200 bg-canvas/45 p-4 sm:grid-cols-2">
      <Field label={zh ? '私有标签' : 'Private tags'} value={form.tags} onChange={(event) => setForm({ ...form, tags: event.target.value })} />
      <Field label={zh ? '私有分组' : 'Private group'} value={form.group} onChange={(event) => setForm({ ...form, group: event.target.value })} />
      <div className="sm:col-span-2">
        <Field as="textarea" rows={3} label={zh ? '私有备注' : 'Private note'} value={form.note} onChange={(event) => setForm({ ...form, note: event.target.value })} />
      </div>
      <div className="flex gap-2 sm:col-span-2">
        <ActionButton tone="primary" disabled={busy} onClick={() => onSave({ tags: splitLines(form.tags), note: form.note, group: form.group })}>{zh ? '保存档案信息' : 'Save library details'}</ActionButton>
        <ActionButton disabled={busy} onClick={onCancel}>{zh ? '取消' : 'Cancel'}</ActionButton>
      </div>
    </div>
  )
}

function CustomEditor({ profile, zh, onCancel, onSave, busy }) {
  const [form, setForm] = useState(() => ({
    name: profile?.name || '',
    description: profile?.description || '',
    facts: (profile?.facts || []).join('\n'),
    traits: (profile?.traits || []).join(', '),
  }))
  return (
    <div className="mt-4 grid gap-3 rounded-2xl border border-blue-200/60 bg-blue-50/20 p-4 sm:grid-cols-2">
      <Field label={zh ? '名称' : 'Name'} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} />
      <Field label={zh ? '特征' : 'Traits'} value={form.traits} onChange={(event) => setForm({ ...form, traits: event.target.value })} />
      <div className="sm:col-span-2"><Field as="textarea" rows={3} label={zh ? '描述' : 'Description'} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></div>
      <div className="sm:col-span-2"><Field as="textarea" rows={3} label={zh ? '已知事实' : 'Provided facts'} value={form.facts} onChange={(event) => setForm({ ...form, facts: event.target.value })} /></div>
      <div className="flex gap-2 sm:col-span-2">
        <ActionButton tone="primary" disabled={busy || !form.name.trim() || !form.description.trim()} onClick={() => onSave({ name: form.name, description: form.description, facts: splitLines(form.facts), traits: splitLines(form.traits) })}>{zh ? '保存新版本' : 'Save new version'}</ActionButton>
        <ActionButton disabled={busy} onClick={onCancel}>{zh ? '取消' : 'Cancel'}</ActionButton>
      </div>
    </div>
  )
}

function PersonaCard({ persona, locale, required, busy, onAction, onRequiredChange }) {
  const zh = isZh(locale)
  const card = libraryCardModel(persona, locale)
  const [editing, setEditing] = useState(null)
  const active = card.availabilityStatus === 'active'
  const has = (action) => card.actions.includes(action)
  const marker = card.personaType === 'real' ? 'R' : 'C'

  async function closeAfterSuccess(operation) {
    const result = await operation()
    if (result !== null) setEditing(null)
  }

  return (
    <article className="rounded-[22px] border border-ink-200 bg-surface p-5 shadow-[0_18px_48px_-42px_rgba(0,0,0,0.9)]">
      <div className="flex items-start gap-4">
        <div className={`grid h-11 w-11 shrink-0 place-items-center rounded-2xl border font-mono text-[12px] font-800 ${card.personaType === 'real' ? 'border-blue-300/60 bg-blue-50/40 text-blue-500' : 'border-ink-300 bg-ink-50 text-ink-600'}`}>{marker}</div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full border border-ink-200 bg-canvas/50 px-2 py-0.5 text-[10.5px] font-700 text-ink-500">{card.typeLabel}</span>
            <span className={`text-[10.5px] font-700 ${active ? 'text-blue-500' : 'text-ink-400'}`}>{card.availabilityLabel}</span>
          </div>
          <h3 className="mt-2 text-[15px] font-800 tracking-tight text-ink-900">{card.title}</h3>
          {card.summary && <p className="mt-1 text-[12.5px] leading-relaxed text-ink-500">{card.summary}</p>}
        </div>
        {has('require') && (
          <label className="flex shrink-0 cursor-pointer items-center gap-2 rounded-full border border-ink-200 bg-canvas/40 px-3 py-1.5 text-[11.5px] font-700 text-ink-600">
            <input
              type="checkbox"
              checked={required}
              onChange={onRequiredChange}
              className="accent-blue-500"
            />
            {zh ? '本次必选' : 'Require'}
          </label>
        )}
      </div>

      {card.signals.length > 0 && (
        <div className="mt-4 flex flex-wrap gap-1.5">
          {card.signals.slice(0, 8).map((signal) => <span key={signal} className="rounded-full border border-ink-200 bg-canvas/45 px-2.5 py-1 text-[11px] text-ink-600">{signal}</span>)}
        </div>
      )}

      {card.membership && (card.membership.tags.length > 0 || card.membership.group || card.membership.note) && (
        <div className="mt-4 grid gap-2 border-t border-ink-100 pt-4 text-[11.5px] text-ink-500 sm:grid-cols-2">
          {card.membership.group && <p><span className="font-700 text-ink-600">{zh ? '私有分组' : 'Private group'} · </span>{card.membership.group}</p>}
          {card.membership.tags.length > 0 && <p><span className="font-700 text-ink-600">{zh ? '私有标签' : 'Private tags'} · </span>{card.membership.tags.join(' / ')}</p>}
          {card.membership.note && <p className="sm:col-span-2"><span className="font-700 text-ink-600">{zh ? '私有备注' : 'Private note'} · </span>{card.membership.note}</p>}
        </div>
      )}

      <div className="mt-4 flex flex-wrap gap-2">
        {has('favorite') && !card.membership && onAction.favorite && <ActionButton disabled={busy} onClick={() => onAction.favorite(card.personaId)}>{zh ? '收藏到个人库' : 'Save to library'}</ActionButton>}
        {has('unfavorite') && onAction.unfavorite && <ActionButton disabled={busy} onClick={() => onAction.unfavorite(card.personaId)}>{zh ? '取消收藏' : 'Remove favorite'}</ActionButton>}
        {has('edit_membership') && onAction.membership && <ActionButton disabled={busy} onClick={() => setEditing(editing === 'membership' ? null : 'membership')}>{zh ? '整理私有信息' : 'Edit private details'}</ActionButton>}
        {has('edit') && onAction.edit && <ActionButton disabled={busy} onClick={() => setEditing(editing === 'custom' ? null : 'custom')}>{zh ? '编辑人设' : 'Edit persona'}</ActionButton>}
        {has('delete') && onAction.delete && <ActionButton tone="danger" disabled={busy} onClick={() => setEditing(editing === 'delete' ? null : 'delete')}>{zh ? '删除' : 'Delete'}</ActionButton>}
      </div>

      {editing === 'membership' && <MembershipEditor initialValue={card.membership || EMPTY_MEMBERSHIP} zh={zh} busy={busy} onCancel={() => setEditing(null)} onSave={(value) => closeAfterSuccess(() => onAction.membership(card.personaId, value))} />}
      {editing === 'custom' && <CustomEditor profile={persona.profile} zh={zh} busy={busy} onCancel={() => setEditing(null)} onSave={(profile) => closeAfterSuccess(() => onAction.edit(card.personaId, { base_version_id: persona.latest_version_id, profile }))} />}
      {editing === 'delete' && <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-red-300/40 bg-red-50/15 p-4"><p className="text-[12.5px] text-ink-600">{zh ? '确认删除这个自建人设？该操作不会影响已冻结的历史面板。' : 'Confirm delete? Frozen historical panels remain unchanged.'}</p><div className="flex gap-2"><ActionButton tone="danger" disabled={busy} onClick={() => closeAfterSuccess(() => onAction.delete(card.personaId))}>{zh ? '确认删除' : 'Confirm delete'}</ActionButton><ActionButton disabled={busy} onClick={() => setEditing(null)}>{zh ? '保留' : 'Keep'}</ActionButton></div></div>}
    </article>
  )
}

export default function PersonaLibrary({
  personas = [],
  loading = false,
  error = '',
  requiredPersonaIds = [],
  onRequiredChange,
  onFavorite,
  onUnfavorite,
  onMembershipChange,
  onDraftCustom,
  onConfirmCustom,
  onEditCustom,
  onDeleteCustom,
}) {
  const { locale } = useLocale()
  const zh = isZh(locale)
  const [creating, setCreating] = useState(false)
  const [customForm, setCustomForm] = useState(EMPTY_CUSTOM)
  const [draft, setDraft] = useState(null)
  const [busyKey, setBusyKey] = useState('')
  const [localError, setLocalError] = useState('')
  const requiredSet = useMemo(() => new Set(requiredPersonaIds), [requiredPersonaIds])

  async function run(key, operation) {
    setBusyKey(key)
    setLocalError('')
    try {
      return await operation()
    } catch (actionError) {
      setLocalError(actionError?.message || (zh ? '操作未完成，请重试。' : 'The action could not be completed.'))
      return null
    } finally {
      setBusyKey('')
    }
  }

  const actions = {
    favorite: onFavorite ? (id) => run(`favorite:${id}`, () => onFavorite(id)) : null,
    unfavorite: onUnfavorite ? (id) => run(`unfavorite:${id}`, () => onUnfavorite(id)) : null,
    membership: onMembershipChange ? (id, value) => run(`membership:${id}`, () => onMembershipChange(id, value)) : null,
    edit: onEditCustom ? (id, value) => run(`edit:${id}`, () => onEditCustom(id, value)) : null,
    delete: onDeleteCustom ? (id) => run(`delete:${id}`, () => onDeleteCustom(id)) : null,
  }

  async function createDraft() {
    if (!onDraftCustom) return
    const result = await run('draft', () => onDraftCustom({
      name: customForm.name,
      description: customForm.description,
      provided_facts: splitLines(customForm.facts),
    }))
    if (result) setDraft(result)
  }

  async function confirmDraft() {
    if (!draft?.draft_id || !onConfirmCustom) return
    const result = await run('confirm', () => onConfirmCustom(draft.draft_id, draft))
    if (result !== null) {
      setDraft(null)
      setCreating(false)
      setCustomForm(EMPTY_CUSTOM)
    }
  }

  const draftCard = draft ? libraryCardModel({ persona_type: 'custom', owned: true, availability_status: 'active', profile: draft.profile }, locale) : null

  return (
    <section aria-labelledby="persona-library-title" className="rounded-[28px] border border-ink-200 bg-canvas/35 p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-ink-200 pb-5">
        <div>
          <p className="font-mono text-[10.5px] font-700 uppercase tracking-[0.2em] text-blue-500">{zh ? 'Research archive' : 'Research archive'}</p>
          <h2 id="persona-library-title" className="mt-2 font-display text-[22px] font-800 tracking-tight text-ink-900">{zh ? 'Persona 个人库' : 'Persona library'}</h2>
          <p className="mt-1 max-w-2xl text-[13px] leading-relaxed text-ink-500">{zh ? '保存真实人设的私有研究标记，或创建由你定义并确认的人设。核心真实人设始终不可编辑。' : 'Keep private research notes for real personas, or create personas that you define and confirm. Core real-persona profiles stay immutable.'}</p>
        </div>
        {onDraftCustom && <ActionButton tone="primary" onClick={() => { setCreating((value) => !value); setDraft(null) }}>{creating ? (zh ? '收起创建区' : 'Close creator') : (zh ? '新建自建人设' : 'New custom persona')}</ActionButton>}
      </div>

      {(error || localError) && <div role="alert" className="mt-4 rounded-2xl border border-red-300/40 bg-red-50/15 px-4 py-3 text-[12.5px] text-red-300">{error || localError}</div>}

      {creating && (
        <div className="mt-5 rounded-[22px] border border-blue-200/60 bg-blue-50/20 p-5">
          {!draft ? (
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label={zh ? '人设名称' : 'Persona name'} value={customForm.name} onChange={(event) => setCustomForm({ ...customForm, name: event.target.value })} />
              <Field label={zh ? '已知事实' : 'Provided facts'} value={customForm.facts} onChange={(event) => setCustomForm({ ...customForm, facts: event.target.value })} />
              <div className="sm:col-span-2"><Field as="textarea" rows={4} label={zh ? '人设描述' : 'Persona description'} value={customForm.description} onChange={(event) => setCustomForm({ ...customForm, description: event.target.value })} /></div>
              <div className="sm:col-span-2"><ActionButton tone="primary" disabled={busyKey === 'draft' || !customForm.name.trim() || !customForm.description.trim()} onClick={createDraft}>{zh ? '生成待确认草稿' : 'Prepare confirmation draft'}</ActionButton></div>
            </div>
          ) : (
            <div>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="text-[11px] font-800 uppercase tracking-[0.15em] text-blue-500">{zh ? '尚未保存' : 'Not saved yet'}</p>
                  <h3 className="mt-1 text-[17px] font-800 text-ink-900">{draftCard.title}</h3>
                </div>
                <span className="rounded-full border border-blue-200 px-3 py-1 text-[11px] text-blue-500">{zh ? '需要你确认' : 'Your confirmation required'}</span>
              </div>
              <p className="mt-3 text-[13px] leading-relaxed text-ink-600">{draftCard.summary}</p>
              {draftCard.signals.length > 0 && <div className="mt-3 flex flex-wrap gap-1.5">{draftCard.signals.map((signal) => <span key={signal} className="rounded-full border border-ink-200 px-2.5 py-1 text-[11px] text-ink-500">{signal}</span>)}</div>}
              <p className="mt-4 text-[12px] leading-relaxed text-ink-500">{zh ? '确认后才会保存到个人库；自建人设不会被描述为真实用户。' : 'This is saved to your library only after confirmation. A custom persona is never presented as a real user.'}</p>
              <div className="mt-4 flex gap-2"><ActionButton tone="primary" disabled={busyKey === 'confirm'} onClick={confirmDraft}>{zh ? '确认并保存' : 'Confirm and save'}</ActionButton><ActionButton disabled={Boolean(busyKey)} onClick={() => setDraft(null)}>{zh ? '返回修改' : 'Back to edit'}</ActionButton></div>
            </div>
          )}
        </div>
      )}

      <div className="mt-5 grid gap-4 lg:grid-cols-2">
        {loading && <div className="rounded-[22px] border border-dashed border-ink-200 px-5 py-10 text-center text-[13px] text-ink-400">{zh ? '正在读取 Persona 个人库…' : 'Loading persona library…'}</div>}
        {!loading && personas.length === 0 && <div className="rounded-[22px] border border-dashed border-ink-200 px-5 py-10 text-center text-[13px] text-ink-400">{zh ? '个人库还是空的。' : 'Your persona library is empty.'}</div>}
        {!loading && personas.map((persona) => (
          <PersonaCard
            key={persona.persona_id}
            persona={persona}
            locale={locale}
            required={requiredSet.has(persona.persona_id)}
            busy={busyKey.endsWith(`:${persona.persona_id}`)}
            onAction={actions}
            onRequiredChange={() => toggleRequiredPersona(requiredPersonaIds, persona, onRequiredChange)}
          />
        ))}
      </div>
    </section>
  )
}
