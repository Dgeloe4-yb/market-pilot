const ACTIVE = 'active'

function localeIsChinese(locale) {
  return locale === 'zh-CN' || String(locale || '').toLowerCase().startsWith('zh')
}

function safeText(value) {
  if (typeof value !== 'string') return ''
  return value
    .replace(/https?:\/\/\S+/gi, '')
    .replace(/\bwww\.\S+/gi, '')
    .trim()
}

function safeTexts(value) {
  if (!Array.isArray(value)) return []
  return [...new Set(value.map(safeText).filter(Boolean))]
}

function typeLabel(personaType, locale) {
  const zh = localeIsChinese(locale)
  if (personaType === 'custom') return zh ? '自建人设' : 'Custom persona'
  return zh ? '真实人设' : 'Real persona'
}

function availabilityLabel(status, locale) {
  const zh = localeIsChinese(locale)
  const labels = {
    active: zh ? '可用' : 'Available',
    source_unavailable: zh ? '来源暂不可用' : 'Source unavailable',
    withdrawn: zh ? '已撤回' : 'Withdrawn',
  }
  return labels[status] || (zh ? '状态未知' : 'Status unknown')
}

function isOwnedCustom(persona) {
  return persona?.persona_type === 'custom' && persona?.owned !== false
}

export function actionsFor(persona = {}) {
  const active = persona.availability_status === ACTIVE
  if (persona.persona_type === 'real') {
    const actions = []
    if (active && !persona.membership) actions.push('favorite')
    if (persona.membership) actions.push('unfavorite', 'edit_membership')
    if (active && persona.membership) actions.push('require')
    return actions
  }
  if (isOwnedCustom(persona)) {
    const actions = ['edit', 'delete']
    if (active) actions.push('require')
    return actions
  }
  return []
}

function safeMembership(value) {
  if (!value || typeof value !== 'object') return null
  return {
    tags: safeTexts(value.tags),
    note: safeText(value.note),
    group: safeText(value.group),
  }
}

function realSignals(profile) {
  if (!profile || typeof profile !== 'object') return []
  return safeTexts([
    ...(Array.isArray(profile.experience_signals) ? profile.experience_signals : []),
    ...(Array.isArray(profile.expression_style) ? profile.expression_style : []),
    ...(Array.isArray(profile.interest_signals) ? profile.interest_signals : []),
  ])
}

export function libraryCardModel(persona = {}, locale = 'en') {
  const custom = persona.persona_type === 'custom'
  const profile = persona.profile && typeof persona.profile === 'object' ? persona.profile : {}
  const signals = custom
    ? safeTexts([...(profile.facts || []), ...(profile.traits || [])])
    : realSignals(profile)
  return {
    personaId: typeof persona.persona_id === 'string' ? persona.persona_id : '',
    personaType: custom ? 'custom' : 'real',
    typeLabel: typeLabel(persona.persona_type, locale),
    availabilityStatus: persona.availability_status || '',
    availabilityLabel: availabilityLabel(persona.availability_status, locale),
    title: custom ? safeText(profile.name) : typeLabel('real', locale),
    summary: custom ? safeText(profile.description) : (signals[0] || ''),
    signals,
    membership: custom ? null : safeMembership(persona.membership),
    actions: actionsFor(persona),
  }
}

export function toggleRequiredPersona(requiredPersonaIds, persona, onChange) {
  if (!actionsFor(persona).includes('require')) {
    throw new Error('persona_not_available')
  }
  const personaId = typeof persona?.persona_id === 'string' ? persona.persona_id : ''
  if (!personaId) throw new Error('persona_id_required')
  const current = Array.isArray(requiredPersonaIds)
    ? [...new Set(requiredPersonaIds.filter((id) => typeof id === 'string' && id))]
    : []
  const next = current.includes(personaId)
    ? current.filter((id) => id !== personaId)
    : [...current, personaId]
  onChange?.(next)
  return next
}

function studyDimensions(studyProfile, schema) {
  if (!studyProfile || typeof studyProfile !== 'object' || !Array.isArray(schema)) {
    return []
  }
  const byKey = new Map(
    (Array.isArray(studyProfile.dimension_values)
      ? studyProfile.dimension_values
      : [])
      .filter((item) => item && typeof item === 'object')
      .map((item) => [safeText(item.dimension_key), item]),
  )
  return schema
    .filter((dimension) => dimension && typeof dimension === 'object')
    .map((dimension) => {
      const key = safeText(dimension.key)
      const value = byKey.get(key)
      const status = value?.status === 'evidenced' ? 'evidenced' : 'NA'
      const rawValue = value?.value
      const displayValue = status === 'NA'
        ? 'NA'
        : Array.isArray(rawValue)
          ? safeTexts(rawValue).join(' / ')
          : safeText(rawValue)
      return {
        key,
        label: safeText(dimension.label) || key,
        status: displayValue ? status : 'NA',
        displayValue: displayValue || 'NA',
        confidence: ['low', 'medium', 'high'].includes(value?.confidence)
          ? value.confidence
          : 'low',
      }
    })
    .filter((dimension) => dimension.key)
}

export function panelMemberModel(member = {}, locale = 'en', dimensionSchema = []) {
  const custom = member.persona_type === 'custom'
  const profile = member.profile && typeof member.profile === 'object' ? member.profile : {}
  const panelMemberId = safeText(member.panel_member_id)
  const displayName = safeText(member.display_name)
  const signals = custom
    ? safeTexts([...(profile.facts || []), ...(profile.traits || [])])
    : realSignals(profile)
  const dimensions = studyDimensions(member.study_profile, dimensionSchema)
  const dimensionChips = dimensions
    .filter((dimension) => dimension.status !== 'NA')
    .map((dimension) => `${dimension.label}: ${dimension.displayValue}`)
  return {
    panelMemberId,
    panelMemberLabel: localeIsChinese(locale)
      ? `本次面板编号 ${panelMemberId}`
      : `Panel member ${panelMemberId}`,
    personaType: custom ? 'custom' : 'real',
    typeLabel: typeLabel(member.persona_type, locale),
    title: custom
      ? (safeText(profile.name) || typeLabel('custom', locale))
      : (displayName || (panelMemberId
          ? (localeIsChinese(locale) ? `受访者 ${panelMemberId}` : `Respondent ${panelMemberId}`)
          : typeLabel('real', locale))),
    summary: custom ? safeText(profile.description) : (signals[0] || ''),
    signals,
    dimensions,
    dimensionChips,
    membership: custom ? null : safeMembership(member.membership),
    canFavorite: !custom
      && member.availability_status === ACTIVE
      && !member.membership,
  }
}
