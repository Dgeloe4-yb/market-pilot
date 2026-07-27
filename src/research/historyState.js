const STATUS_LABELS = {
  queued: { en: 'Queued', 'zh-CN': '已排队' },
  collecting: { en: 'Collecting sources', 'zh-CN': '正在采集来源' },
  screening: { en: 'Screening evidence', 'zh-CN': '正在筛选证据' },
  building_panel: { en: 'Building panel', 'zh-CN': '正在构建面板' },
  answering: { en: 'Generating responses', 'zh-CN': '正在生成回答' },
  synthesizing: { en: 'Generating report', 'zh-CN': '正在生成报告' },
  report_ready: { en: 'Report ready', 'zh-CN': '报告已就绪' },
  cancel_requested: { en: 'Cancelling', 'zh-CN': '正在取消' },
  cancelled: { en: 'Cancelled', 'zh-CN': '已取消' },
  failed: { en: 'Failed', 'zh-CN': '失败' },
}

function localeKey(locale) {
  return locale === 'zh-CN' ? 'zh-CN' : 'en'
}

export function historyEntry(run, locale = 'en') {
  const status = STATUS_LABELS[run?.status] ? run.status : 'failed'
  const terminalWithoutReport = status === 'failed' || status === 'cancelled'
  const href = status === 'report_ready' && run?.report_id != null
    ? `/report/${run.report_id}`
    : terminalWithoutReport
      ? null
      : `/research?run=${encodeURIComponent(run?.id || '')}`
  return {
    ...run,
    key: `run:${run?.id}`,
    status,
    statusLabel: STATUS_LABELS[status][localeKey(locale)],
    href,
  }
}

export function mergeHistory(studies, reports, locale = 'en') {
  const safeStudies = Array.isArray(studies) ? studies : []
  const safeReports = Array.isArray(reports) ? reports : []
  const reportsById = new Map(safeReports.map((report) => [String(report.id), report]))
  const versionedReportIds = new Set()
  const rows = safeStudies.map((run) => {
    const report = run.report_id == null ? null : reportsById.get(String(run.report_id))
    if (report) versionedReportIds.add(String(report.id))
    return historyEntry({ ...run, query: report?.query || run.query || '' }, locale)
  })

  for (const report of safeReports) {
    if (versionedReportIds.has(String(report.id))) continue
    rows.push({
      ...report,
      key: `report:${report.id}`,
      status: 'report_ready',
      statusLabel: STATUS_LABELS.report_ready[localeKey(locale)],
      href: `/report/${report.id}`,
    })
  }
  return rows.sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')))
}

export function reportReplay(detail, studies) {
  const report = detail?.report
  const isVersioned = report
    && typeof report === 'object'
    && typeof report.core_judgment === 'string'
    && Array.isArray(report.findings)
    && report.viewpoint_stats
  if (!isVersioned) return report
  const run = (Array.isArray(studies) ? studies : []).find(
    (item) => String(item.report_id) === String(detail.id),
  )
  const studyRunId = detail?.study_run_id || run?.id || null
  return {
    query: detail.query || '',
    report,
    report_id: detail.id,
    ...(studyRunId ? { study_run_id: studyRunId } : {}),
  }
}

export function progressRunId({ replay, liveRunId }) {
  const replayRunId = replay?.study_run_id
  return typeof replayRunId === 'string' && replayRunId.trim()
    ? replayRunId.trim()
    : (typeof liveRunId === 'string' && liveRunId.trim() ? liveRunId.trim() : null)
}
