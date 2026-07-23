const SOURCE_TEXT_TYPES = new Set(['post', 'comment', 'reply'])

function normalizedLocale(locale) {
  return locale === 'zh-CN' ? 'zh-CN' : 'en'
}

export function actualSegments(items, denominator) {
  if (!Array.isArray(items)) throw new TypeError('segments must be an array')
  if (!Number.isInteger(denominator) || denominator < 0) {
    throw new TypeError('denominator must be a non-negative integer')
  }

  let total = 0
  const rows = items.map((item) => {
    if (!item || typeof item !== 'object') throw new TypeError('segment must be an object')
    const count = item.count
    if (!Number.isInteger(count) || count < 0) {
      throw new TypeError('segment count must be a non-negative integer')
    }
    total += count
    const percentage = denominator === 0 ? 0 : Math.round((count * 100 / denominator) * 1e6) / 1e6
    if (
      item.percentage != null
      && (!Number.isFinite(item.percentage) || Math.abs(item.percentage - percentage) > 1e-6)
    ) {
      throw new RangeError('segment percentage does not match denominator')
    }
    return { ...item, count, percentage }
  })

  if (total !== denominator) {
    throw new RangeError('segment counts do not match denominator')
  }
  return rows
}

export function simulatedResponseLabel(locale) {
  return normalizedLocale(locale) === 'zh-CN'
    ? '代表性人设模拟回答'
    : 'Representative simulated responses'
}

export function personaTypeLabel(personaType, locale) {
  const zh = normalizedLocale(locale) === 'zh-CN'
  return personaType === 'custom'
    ? (zh ? '自建人设' : 'Custom persona')
    : (zh ? '真实人设' : 'Real persona')
}

export function confidenceLabel(confidence, locale) {
  const zh = normalizedLocale(locale) === 'zh-CN'
  const labels = {
    high: zh ? '高' : 'High',
    medium: zh ? '中' : 'Medium',
    low: zh ? '低' : 'Low',
  }
  return labels[confidence] || (zh ? '未知' : 'Unknown')
}

export function evidenceContentTypeLabel(contentType, locale) {
  const zh = normalizedLocale(locale) === 'zh-CN'
  const labels = {
    account: zh ? '账号' : 'Account',
    post: zh ? '帖子' : 'Post',
    comment: zh ? '评论' : 'Comment',
    reply: zh ? '回复' : 'Reply',
    person_expression: zh ? '个人表达' : 'Personal expression',
    account_metadata: zh ? '账号元数据' : 'Account metadata',
  }
  return labels[contentType] || (zh ? '证据类型未知' : 'Unknown evidence type')
}

export function evidenceExcerptLabel(contentType, locale) {
  if (!SOURCE_TEXT_TYPES.has(contentType)) return ''
  return normalizedLocale(locale) === 'zh-CN'
    ? '来源原文（已脱敏）'
    : 'Source excerpt (masked)'
}

export function evidenceStatusLabel(status, locale) {
  const zh = normalizedLocale(locale) === 'zh-CN'
  const labels = {
    supported: zh ? '证据充分' : 'Supported evidence',
    contested: zh ? '证据存在争议' : 'Contested evidence',
    limited: zh ? '证据有限' : 'Limited evidence',
  }
  return labels[status] || (zh ? '证据状态未知' : 'Evidence status unknown')
}

export function findingAudience(breakdown, locale = 'zh-CN') {
  const real = Number.isInteger(breakdown?.real) && breakdown.real >= 0 ? breakdown.real : 0
  const custom = Number.isInteger(breakdown?.custom) && breakdown.custom >= 0 ? breakdown.custom : 0
  const zh = normalizedLocale(locale) === 'zh-CN'
  if (real === 0 && custom > 0) {
    return {
      kind: 'custom',
      label: zh ? '基于用户设定的人设信号' : 'User-defined Persona signal',
    }
  }
  if (real > 0 && custom > 0) {
    return {
      kind: 'mixed',
      label: zh ? '真实人设与用户设定人设的混合信号' : 'Mixed real and user-defined Persona signal',
    }
  }
  return {
    kind: 'real',
    label: zh ? '真实人设信号' : 'Real Persona signal',
  }
}

export function responsesForFinding(responses, finding) {
  const rows = Array.isArray(responses) ? responses : []
  if (!finding) return rows
  if (typeof finding.finding_id === 'string' && finding.finding_id) {
    return rows.filter((response) => (
      Array.isArray(response?.finding_ids)
      && response.finding_ids.includes(finding.finding_id)
    ))
  }
  const evidenceIds = new Set(Array.isArray(finding.evidence_ids) ? finding.evidence_ids : [])
  const audience = findingAudience(finding.persona_type_breakdown)
  return rows.filter((response) => {
    if (audience.kind === 'custom') return response?.persona_type === 'custom'
    if (response?.persona_type === 'custom') return audience.kind === 'mixed'
    const refs = Array.isArray(response?.evidence_ids) ? response.evidence_ids : []
    return evidenceIds.size > 0 && refs.some((id) => evidenceIds.has(id))
  })
}
