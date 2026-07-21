export function getLocalizationAction(detail, targetLocale) {
  if (!detail) return 'load'
  if (detail.source_locale === targetLocale && detail.localization?.status === 'original') return 'use-source'
  if (detail.display_locale === targetLocale && detail.localization?.status === 'ready') return 'use-localized'
  const status = detail.localization?.status
  if (status === 'missing') return 'request'
  if (status === 'pending') return 'poll'
  if (status === 'failed') return 'retry'
  return 'use-source'
}

export function localizationCopy(status, targetLocale) {
  if (status === 'pending') {
    return targetLocale === 'zh-CN'
      ? '正在准备中文版，当前继续显示原始报告。'
      : 'Preparing the English version. The original report remains available.'
  }
  if (status === 'failed') {
    return targetLocale === 'zh-CN'
      ? '中文版暂时无法生成，原始报告仍可阅读。'
      : 'English version could not be prepared. The original report remains available.'
  }
  return ''
}
