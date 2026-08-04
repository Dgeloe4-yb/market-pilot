import { useCallback, useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import Logo from '../components/Logo.jsx'
import LocaleSwitch from '../i18n/LocaleSwitch.jsx'
import { useLocale } from '../i18n/LocaleContext.jsx'
import Result from '../workbench/Result.jsx'
import PersonaCluster from '../workbench/PersonaCluster.jsx'
import { useLocalizedReport } from '../workbench/useLocalizedReport.js'
import { localizationCopy } from '../workbench/reportLocale.js'
import PlanConfirmation from '../research/PlanConfirmation.jsx'
import PersonaLibrary from '../research/PersonaLibrary.jsx'
import PreflightPanel from '../research/PreflightPanel.jsx'
import ProgressArtifacts from '../research/ProgressArtifacts.jsx'
import StudyProgress from '../research/StudyProgress.jsx'
import EvidenceDrawer from '../research/EvidenceDrawer.jsx'
import { researchApi } from '../research/api.js'
import { studyCopy } from '../research/copy.js'
import { progressRunId as resolveProgressRunId, reportReplay } from '../research/historyState.js'
import {
  answeredCountForPanel,
  nextOutputTab,
  OUTPUT_TABS,
  shouldRefreshPanelForPhase,
} from '../research/progressArtifactsState.js'
import { useStudyProgress } from '../research/useStudyProgress.js'
import { useStudyRun } from '../research/useStudyRun.js'
import { researchQuestionForStudy } from '../research/studyState.js'

const KNOWN_ERRORS = new Set(['invalid_response', 'network_error', 'no_valid_persona', 'no_successful_response'])

function errorMessage(locale, code) {
  return studyCopy(locale, `error.${KNOWN_ERRORS.has(code) ? code : 'default'}`)
}

export default function Research({ replay = null, localization = null, onRetryLocalization = null }) {
  const navigate = useNavigate()
  const location = useLocation()
  const { locale } = useLocale()
  const prompt = replay?.query || location.state?.prompt || ''
  const lifecycle = useStudyRun({ prompt, replay, locale })
  const { state } = lifecycle
  const progressRunId = resolveProgressRunId({ replay, liveRunId: state.runId })
  const progressState = useStudyProgress({
    runId: progressRunId,
    mode: replay ? 'history' : 'live',
  })
  const progress = progressState.progress
  const liveReportId = replay ? null : state.reportId
  const localized = useLocalizedReport(liveReportId, locale)
  const displayReport = replay || reportReplay(
    localized.detail,
    state.runId && liveReportId
      ? [{ id: state.runId, report_id: liveReportId }]
      : [],
  ) || null
  const localizationState = replay ? localization : localized.detail?.localization
  const retryLocalization = replay ? onRetryLocalization : localized.retry
  const localizationMessage = localizationCopy(localizationState?.status, locale)
  const planQuestion = researchQuestionForStudy(state, prompt)
  const isPlanning = ['idle', 'preflight', 'source_confirmation', 'source_declined', 'plan_ready'].includes(state.phase)
  const [personas, setPersonas] = useState([])
  const [libraryLoading, setLibraryLoading] = useState(false)
  const [libraryError, setLibraryError] = useState('')
  const [requiredPersonaIds, setRequiredPersonaIds] = useState([])
  const [panel, setPanel] = useState(null)
  const [outputTab, setOutputTab] = useState('progress')
  const [mobilePane, setMobilePane] = useState('process')
  const [evidenceId, setEvidenceId] = useState(null)
  const userNavigatedOutput = useRef(false)
  const outputRunId = useRef(progressRunId)

  useEffect(() => {
    if (outputRunId.current !== progressRunId) {
      outputRunId.current = progressRunId
      userNavigatedOutput.current = false
      setOutputTab('progress')
      setEvidenceId(null)
    }
  }, [progressRunId])

  useEffect(() => {
    if (!progress) return
    setOutputTab((current) => nextOutputTab({
      requested: current,
      progress,
      history: Boolean(replay),
      userNavigated: userNavigatedOutput.current,
    }))
  }, [progress, replay])

  const chooseOutputTab = (tab) => {
    if (tab !== 'progress' && !progress?.tabs?.[tab]) return
    userNavigatedOutput.current = true
    setOutputTab(tab)
    setMobilePane('output')
  }

  const refreshLibrary = useCallback(async () => {
    setLibraryLoading(true)
    setLibraryError('')
    try {
      const result = await researchApi.personaLibrary()
      const next = Array.isArray(result?.personas) ? result.personas : []
      setPersonas(next)
      const selectable = new Set(
        next
          .filter((persona) => persona?.availability_status === 'active')
          .map((persona) => persona.persona_id),
      )
      setRequiredPersonaIds((current) => current.filter((id) => selectable.has(id)))
      return next
    } catch (error) {
      setLibraryError(errorMessage(locale, error?.code))
      return null
    } finally {
      setLibraryLoading(false)
    }
  }, [locale])

  useEffect(() => {
    if (!replay && state.phase === 'plan_ready') refreshLibrary()
  }, [refreshLibrary, replay, state.phase])

  const refreshPanel = useCallback(async () => {
    if (!state.runId) return null
    try {
      const next = await researchApi.panel(state.runId)
      setPanel(next)
      return next
    } catch {
      return null
    }
  }, [state.runId])

  useEffect(() => {
    if (replay || !shouldRefreshPanelForPhase(state.phase)) return
    refreshPanel()
  }, [refreshPanel, replay, state.phase])

  const favoritePanelMember = useCallback(async (panelMemberId) => {
    if (!state.runId) return null
    const result = await researchApi.favoritePanelMember(state.runId, panelMemberId)
    await refreshPanel()
    return result
  }, [refreshPanel, state.runId])

  const replacePersona = useCallback((persona) => {
    if (!persona?.persona_id) return persona
    setPersonas((current) => [
      persona,
      ...current.filter((item) => item.persona_id !== persona.persona_id),
    ])
    return persona
  }, [])

  const favoritePersona = useCallback(async (id) => (
    replacePersona(await researchApi.favoritePersona(id))
  ), [replacePersona])

  const unfavoritePersona = useCallback(async (id) => {
    await researchApi.unfavoritePersona(id)
    setPersonas((current) => current.filter((persona) => persona.persona_id !== id))
    setRequiredPersonaIds((current) => current.filter((personaId) => personaId !== id))
    return true
  }, [])

  const updateMembership = useCallback(async (id, value) => (
    replacePersona(await researchApi.updatePersonaMembership(id, value))
  ), [replacePersona])

  const confirmCustom = useCallback(async (draftId) => (
    replacePersona(await researchApi.confirmCustomPersona(draftId))
  ), [replacePersona])

  const editCustom = useCallback(async (id, value) => (
    replacePersona(await researchApi.updateCustomPersona(id, value))
  ), [replacePersona])

  const deleteCustom = useCallback(async (id) => {
    await researchApi.deleteCustomPersona(id)
    setPersonas((current) => current.filter((persona) => persona.persona_id !== id))
    setRequiredPersonaIds((current) => current.filter((personaId) => personaId !== id))
    return true
  }, [])

  useEffect(() => {
    if (replay || state.runId || prompt || state.phase !== 'idle') return
    navigate(locale === 'zh-CN' ? '/zh' : '/', { replace: true })
  }, [locale, navigate, prompt, replay, state.phase, state.runId])

  return (
    <div className="flex min-h-screen flex-col bg-canvas text-ink-800">
      <header className="sticky top-0 z-20 flex h-14 items-center justify-between border-b border-ink-200 bg-surface/90 px-4 backdrop-blur-xl sm:px-6">
        <Logo />
        <div className="flex items-center gap-2">
          <LocaleSwitch className="rounded-full border border-ink-200 px-3 py-1.5 text-[13px] font-600 text-ink-700 hover:border-blue-200 hover:text-blue-600" />
          <button
            type="button"
            onClick={() => navigate(locale === 'zh-CN' ? '/zh' : '/')}
            className="rounded-full border border-ink-200 px-3 py-1.5 text-[13px] font-600 text-ink-700 hover:border-blue-200 hover:text-blue-600"
          >
            {studyCopy(locale, 'workspace.back')}
          </button>
        </div>
      </header>

      {localizationMessage && (
        <div className="flex items-center justify-center gap-3 border-b border-blue-100 bg-blue-50 px-4 py-2 text-[12.5px] text-blue-700">
          <span>{localizationMessage}</span>
          {localizationState?.status === 'failed' && retryLocalization && (
            <button type="button" onClick={retryLocalization} className="font-700 underline underline-offset-2">
              {studyCopy(locale, 'action.retry')}
            </button>
          )}
        </div>
      )}

      {progress && (
        <div className="sticky top-14 z-10 grid grid-cols-2 border-b border-ink-200 bg-surface p-1 lg:hidden">
          {['process', 'output'].map((pane) => (
            <button
              key={pane}
              type="button"
              onClick={() => setMobilePane(pane)}
              className={`rounded-lg px-3 py-2 text-[12px] font-700 ${
                mobilePane === pane ? 'bg-ink-100 text-ink-800' : 'text-ink-400'
              }`}
            >
              {studyCopy(locale, `artifacts.mobile.${pane}`)}
            </button>
          ))}
        </div>
      )}

      <main className={`grid w-full flex-1 lg:h-[calc(100vh-3.5rem)] lg:grid-cols-[44%_56%] lg:overflow-hidden ${
        progress ? 'gap-0' : 'mx-auto max-w-[1440px] gap-5 px-4 py-6 sm:px-6 lg:py-8'
      }`}>
        <div className={`min-w-0 space-y-5 overflow-y-auto ${
          progress ? `p-4 sm:p-6 lg:border-r lg:border-ink-200 ${mobilePane === 'output' ? 'hidden lg:block' : ''}` : ''
        }`}>
          <section className="rounded-2xl border border-ink-200 bg-ink-50/40 p-5 sm:p-6">
            <div className="text-[11px] font-700 uppercase tracking-[0.16em] text-ink-400">
              {studyCopy(locale, 'workspace.title')}
            </div>
            <h1 className="mt-2 text-[22px] font-700 tracking-[-0.02em] text-ink-900">
              {planQuestion || studyCopy(locale, 'workspace.subtitle')}
            </h1>
            {planQuestion && (
              <p className="mt-3 text-[12.5px] leading-6 text-ink-500">{studyCopy(locale, 'workspace.subtitle')}</p>
            )}
          </section>

          {!replay && isPlanning && state.phase !== 'plan_ready' && (
            <PreflightPanel state={state} onSourceDecision={lifecycle.decideSource} />
          )}

          {!replay && state.phase === 'plan_ready' && (
            <>
              <PersonaLibrary
                personas={personas}
                loading={libraryLoading}
                error={libraryError}
                requiredPersonaIds={requiredPersonaIds}
                onRequiredChange={setRequiredPersonaIds}
                onFavorite={favoritePersona}
                onUnfavorite={unfavoritePersona}
                onMembershipChange={updateMembership}
                onDraftCustom={researchApi.draftCustomPersona}
                onConfirmCustom={confirmCustom}
                onEditCustom={editCustom}
                onDeleteCustom={deleteCustom}
              />
              <PlanConfirmation
                plan={state.plan}
                onConfirm={lifecycle.confirm}
                busy={lifecycle.confirming}
                requiredPersonaIds={requiredPersonaIds}
              />
            </>
          )}

          {(progress || (!replay && state.study)) && (
            <StudyProgress
              progress={progress}
              connection={progressState.connection}
              freshness={progressState.freshness}
              history={Boolean(replay)}
              study={state.study}
              presentation={state.presentation}
              onCancel={lifecycle.cancel}
            />
          )}

          {!replay && state.phase === 'loading_run' && (
            <section aria-live="polite" className="rounded-2xl border border-ink-200 bg-surface p-5 text-[14px] text-ink-600">
              {studyCopy(locale, 'status.queued')}
            </section>
          )}

          {!replay && state.phase === 'error' && (
            <section role="alert" className="rounded-2xl border border-ink-200 bg-surface p-5">
              <div className="text-[14px] font-700 text-ink-800">
                {studyCopy(locale, state.presentation.titleKey)}
              </div>
              <p className="mt-2 text-[13px] leading-6 text-ink-500">
                {studyCopy(locale, state.presentation.detailKey)}
              </p>
            </section>
          )}
        </div>

        <section className={`min-h-[420px] min-w-0 overflow-hidden bg-surface ${
          progress
            ? `${mobilePane === 'process' ? 'hidden lg:flex' : 'flex'} flex-col`
            : 'rounded-3xl border border-ink-200'
        }`}>
          {progress ? (
            <>
              <div className="flex shrink-0 items-center gap-1 border-b border-ink-200 px-4 py-3 sm:px-6">
                {OUTPUT_TABS.map((tab) => {
                  const enabled = tab === 'progress' || progress.tabs[tab]
                  return (
                    <button
                      key={tab}
                      type="button"
                      disabled={!enabled}
                      onClick={() => chooseOutputTab(tab)}
                      className={`rounded-full px-3.5 py-2 text-[11px] font-700 transition ${
                        outputTab === tab
                          ? 'bg-blue-500 text-white'
                          : enabled
                            ? 'text-ink-500 hover:bg-ink-100 hover:text-ink-800'
                            : 'cursor-not-allowed text-ink-300'
                      }`}
                    >
                      {studyCopy(locale, `artifacts.tabs.${tab}`)}
                    </button>
                  )
                })}
              </div>
              <div
                className="min-h-0 flex-1 overflow-y-auto"
                onScroll={(event) => {
                  if (event.currentTarget.scrollTop > 24) userNavigatedOutput.current = true
                }}
              >
                {outputTab === 'progress' && (
                  <ProgressArtifacts
                    progress={progress}
                    onOpenEvidence={(id) => {
                      userNavigatedOutput.current = true
                      setEvidenceId(id)
                    }}
                  />
                )}
                {outputTab === 'panel' && panel?.members?.length > 0 && (
                  <div className="min-h-[420px] p-4 sm:p-6">
                    <PersonaCluster
                      cards={panel.members}
                      dimensionSchema={panel.persona_dimension_schema || []}
                      answeredCount={answeredCountForPanel(panel, displayReport)}
                      onFavorite={favoritePanelMember}
                    />
                  </div>
                )}
                {outputTab === 'report' && displayReport && <Result data={displayReport} />}
                {((outputTab === 'panel' && !panel?.members?.length)
                  || (outputTab === 'report' && !displayReport)) && (
                  <div className="flex min-h-[420px] items-center justify-center px-8 text-center text-[12px] text-ink-400">
                    {studyCopy(locale, 'artifacts.unavailable')}
                  </div>
                )}
              </div>
              <EvidenceDrawer
                studyRunId={progressRunId}
                evidenceId={evidenceId}
                locale={locale}
                onClose={() => setEvidenceId(null)}
              />
            </>
          ) : displayReport ? (
            <Result data={displayReport} />
          ) : (
            <div aria-live="polite" className="flex h-full min-h-[420px] flex-col items-center justify-center px-8 text-center">
              <div className={`h-2 w-2 rounded-full ${state.phase === 'failed' || state.phase === 'cancelled' ? 'bg-ink-400' : 'bg-blue-400'}`} />
              <p className="mt-4 text-[14px] font-700 text-ink-700">
                {studyCopy(locale, state.presentation.titleKey)}
              </p>
              <p className="mt-2 max-w-md text-[12.5px] leading-6 text-ink-400">
                {studyCopy(locale, state.presentation.detailKey)}
              </p>
            </div>
          )}
        </section>
      </main>
    </div>
  )
}
