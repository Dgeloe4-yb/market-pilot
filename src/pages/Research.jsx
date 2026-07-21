import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import Logo from '../components/Logo.jsx'
import Result from '../workbench/Result.jsx'
import PersonaCluster from '../workbench/PersonaCluster.jsx'
import { resolveRightPaneView } from '../workbench/rightPaneView.js'
import { IconCheck, IconSparkle, IconChevronRight } from '../components/Icons.jsx'
import LocaleSwitch from '../i18n/LocaleSwitch.jsx'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { useLocalizedReport } from '../workbench/useLocalizedReport.js'
import { localizationCopy } from '../workbench/reportLocale.js'

const API = ''
const RANK = { start: 0, corpus: 1, denoise: 2, match: 3, answer: 4, aggregate: 5, done: 6 }
const STEP_TITLES = ['Collect sources', 'Clean signal', 'Match respondents', 'Analyze responses']
const STEP_DESC = [
  () => 'Reviewing 27 Tesla posts and 271 comments',
  () => 'Filtering low-signal records and keeping 269 usable comments',
  (p, r) => `205 respondent profiles loaded, ${p.relevant ?? r?.provenance?.relevant ?? '...'} show relevant signals`,
  (p, r) => `${p.done ?? r?.provenance?.answered ?? 0} / ${p.total ?? p.answered_total ?? r?.provenance?.answered ?? '...'} respondents have answered`,
]
const ZH_STEP_TITLES = ['采集来源', '清洗信号', '匹配受访者', '分析回答']
const ZH_STEP_DESC = [
  () => '正在检查 27 篇特斯拉帖子和 271 条评论', () => '正在过滤低信号记录，保留 269 条可用评论',
  (p, r) => `已加载 205 个受访者画像，其中 ${p.relevant ?? r?.provenance?.relevant ?? '...'} 个显示相关信号`,
  (p, r) => `${p.done ?? r?.provenance?.answered ?? 0} / ${p.total ?? p.answered_total ?? r?.provenance?.answered ?? '...'} 位受访者已回答`,
]

function Dots() {
  return <span className="inline-flex gap-1">{[0, 1, 2].map((i) => <span key={i} className="dot-pulse h-1.5 w-1.5 rounded-full bg-blue-500" style={{ animationDelay: `${i * 0.16}s` }} />)}</span>
}

function Sub({ n, children, extra }) {
  return (
    <motion.div initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: n * 0.14 }} className="relative pl-4">
      <span className="absolute left-0 top-1.5 h-1.5 w-1.5 rounded-full bg-blue-300" />
      <div className="text-[12.5px] leading-relaxed text-ink-600">{children}</div>
      {extra}
    </motion.div>
  )
}

const TRIPLE_ORDER = ['Age', 'Life stage', 'Occupation', 'Decision stage', 'Core focus', 'Intent', 'Latent need']
const TRIPLE_LABELS = {
  Age: 'Age',
  'Life stage': 'Life stage',
  Occupation: 'Occupation',
  'Decision stage': 'Decision stage',
  'Core focus': 'Core focus',
  Intent: 'Intent',
  'Latent need': 'Latent need',
}
function ConfBadge({ c }) {
  const m = { high: 'bg-blue-500 text-white', mid: 'bg-ink-400 text-white', low: 'bg-ink-300 text-white' }
  return <span className={`ml-1 rounded-full px-1.5 text-[10px] font-700 ${m[(c || '').toLowerCase()] || 'bg-ink-200 text-ink-500'}`}>{c || 'NA'}</span>
}
function Triples({ stance, zh }) {
  const keys = TRIPLE_ORDER.filter((k) => stance?.[k])
  if (!keys.length) return null
  return (
    <div className="mt-1.5 divide-y divide-ink-100 rounded-lg border border-ink-100 bg-surface">
      {keys.map((k) => {
        const c = stance[k]; let v = c.value ?? c['值']; if (Array.isArray(v)) v = v.join(', ')
        const confidence = c.confidence ?? c['置信度']
        const evidence = c.evidence ?? c['证据']
        return (
          <div key={k} className="grid grid-cols-[60px_1fr] gap-2 px-2.5 py-1.5 text-[12px]">
            <div className="text-ink-400">{zh ? ({ Age: '年龄', 'Life stage': '人生阶段', Occupation: '职业', 'Decision stage': '决策阶段', 'Core focus': '核心关注', Intent: '意向', 'Latent need': '潜在需求' }[k] || k) : (TRIPLE_LABELS[k] || k)}</div>
            <div>
              <span className="font-600 text-ink-800">{v}</span><ConfBadge c={confidence} />
              {evidence && <div className="mt-0.5 text-[11px] leading-snug text-ink-400">{zh ? '证据' : 'Evidence'}: {evidence}</div>}
            </div>
          </div>
        )
      })}
    </div>
  )
}
function MatchedCard({ u, zh }) {
  return (
    <div className="rounded-xl border border-ink-200 bg-ink-50/60 p-2.5">
      <div className="flex flex-wrap items-center gap-1.5 text-[12.5px]">
        {u.is_practitioner && <span className="rounded-full bg-blue-100 px-1.5 text-[10.5px] font-700 text-blue-700">{zh ? '从业者' : 'Practitioner'}</span>}
        <span className="text-ink-400">· {u.role}</span>
        <span className="font-mono text-[11px] text-ink-400">{u.masked_nick}</span>
      </div>
      <Triples stance={u.stance} zh={zh} />
      {u.grounding && (
        <details className="mt-1.5">
          <summary className="cursor-pointer text-[11.5px] text-blue-500">{zh ? '匹配原因' : 'Why this matched'}</summary>
          <pre className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap rounded-lg bg-surface p-2 text-[11px] leading-relaxed text-ink-500">{u.grounding}</pre>
        </details>
      )}
    </div>
  )
}

function StepBody({ i, p, r, zh }) {
  if (i === 0) {
    const s = p.samples || r?.process?.corpus || []
    return (
      <div className="space-y-2">
        <Sub n={0}>{zh ? '已加载 27 篇符合研究范围的特斯拉帖子。' : 'Loaded 27 Tesla posts that match the research scope.'}</Sub>
        <Sub n={1}>{zh ? '从这些帖子收集高互动评论，共得到 271 条记录。' : 'Collected high-engagement comments from those posts, yielding 271 records.'}</Sub>
        <Sub n={2} extra={s.length ? (
          <div className="mt-1.5 space-y-1">{s.slice(0, 5).map((c, k) => (
            <div key={k} className="rounded-lg bg-ink-50 px-2.5 py-1.5 text-[12px] text-ink-600">
              “{c.text}”<span className="ml-1 text-[11px] text-ink-400">· {c.likes ?? 0} {zh ? '赞' : 'likes'}{c.rule ? ` · ${zh ? '匹配' : 'matched'}: ${c.rule}` : ''}</span>
            </div>
          ))}</div>
        ) : <Dots />}>{zh ? '筛选出对该问题有足够信号的评论。' : 'Selected comments with enough signal for this question.'}</Sub>
      </div>
    )
  }
  if (i === 1) {
    const d = p.dropped ?? r?.process?.denoise?.dropped ?? 2
    const ex = r?.process?.denoise?.examples || []
    return (
      <div className="space-y-2">
        <Sub n={0} extra={
          <div className="mt-1 flex flex-wrap gap-1">{(zh ? ['空占位符', '仅标点', '仅提及或 emoji', '零信号重复'] : ['empty placeholder', 'punctuation only', 'mention or emoji only', 'zero-signal repetition']).map((x, k) => <span key={k} className="rounded border border-ink-200 bg-surface px-1.5 text-[11px] text-ink-500">{x}</span>)}</div>
        }>{zh ? '清洗规则' : 'Cleanup rules'}</Sub>
        <Sub n={1}>{zh ? <>扫描 271 条记录，移除 <b className="text-ink-700">{d}</b> 条低信号记录，保留 <b className="text-ink-700">269</b> 条可用评论。</> : <>Scanned 271 records, removed <b className="text-ink-700">{d}</b> low-signal records, and kept <b className="text-ink-700">269</b> usable comments.</>}</Sub>
        {ex.length > 0 && (
          <Sub n={2} extra={
            <div className="mt-1.5 space-y-1">{ex.map((e, k) => (
              <div key={k} className="flex items-center gap-2 rounded-lg bg-ink-50 px-2.5 py-1.5 text-[12px] text-ink-500">
                <span className="truncate">“{e.text}”</span>
                <span className="ml-auto shrink-0 rounded-full bg-ink-200 px-1.5 text-[10.5px] text-ink-500">{e.reason}</span>
              </div>
            ))}</div>
          }>{zh ? '被移除记录及明确原因' : 'Removed records with clear reasons'}</Sub>
        )}
      </div>
    )
  }
  if (i === 2) {
    const m = p.matched || r?.process?.matched || []
    const asp = (p.aspects || r?.aspects || [])
    return (
      <div className="space-y-2">
        <Sub n={0}>{zh ? '已加载 205 个受访者画像，每个都带有信号、置信度和复核记录。' : 'Loaded 205 respondent profiles, each with signals, confidence, and review notes.'}</Sub>
        <Sub n={2} extra={m.length ? (
          <div className="mt-1.5 space-y-1.5">{m.slice(0, 6).map((u, k) => <MatchedCard key={k} u={u} zh={zh} />)}</div>
        ) : <Dots />}>{zh ? <>匹配到 <b className="text-ink-700">{p.relevant ?? r?.provenance?.relevant ?? '...'}</b> 位具有相关购买信号的受访者。</> : <>Matched <b className="text-ink-700">{p.relevant ?? r?.provenance?.relevant ?? '...'}</b> respondents with relevant buying signals.</>}</Sub>
      </div>
    )
  }
  // i === 3
  const recent = p.recent || []
  const all = r?.all_voices || []
  return (
    <div className="space-y-2">
      <Sub n={0} extra={
        all.length ? (
          <div className="mt-1.5 space-y-1.5">
            {all.slice(0, 10).map((v, k) => (
              <div key={k} className="rounded-lg bg-ink-50 px-2.5 py-1.5 text-[12px]">
                <div className="flex items-center gap-2">
                  <span className="text-ink-400">{v.置信}</span>
                </div>
                {v.表态 && <div className="mt-0.5 text-ink-600">{v.表态}</div>}
                {v.证据 && <div className="mt-0.5 text-[11px] text-ink-400">{zh ? '证据' : 'Evidence'}: {v.证据}</div>}
              </div>
            ))}
            {all.length > 10 && <div className="text-[11.5px] text-ink-400">{zh ? `共 ${all.length} 位受访者，完整集合见右侧面板。` : `...${all.length} respondents total. See the right pane for the full set.`}</div>}
          </div>
        ) : recent.length ? (
          <div className="mt-1.5 space-y-1">{recent.map((v, k) => (
            <div key={k} className="flex items-center gap-2 text-[12px] text-ink-500">
              <span className="text-ink-600">{zh ? '受访者已回答' : 'Respondent answered'}</span>
              <IconCheck className="text-[11px] text-blue-400" />
            </div>
          ))}</div>
        ) : <Dots />
      }>{p.done ?? r?.provenance?.answered ?? 0} / {p.total ?? p.answered_total ?? r?.provenance?.answered ?? '...'} {zh ? '位受访者已并行作答。' : 'respondents answered in parallel.'}</Sub>
      <Sub n={1}>{zh ? '逐项对照受访者画像检查每个回答。' : 'Each response is checked against the respondent profile.'}</Sub>
      <Sub n={2}>{zh ? '把回答模式汇总为最终报告。' : 'Summarize response patterns into the final report.'}</Sub>
    </div>
  )
}

function CompactReport({ rep, zh }) {
  return (
    <div className="space-y-3">
      <p className="text-[13.5px] leading-relaxed text-ink-700">{rep.executive_summary || rep.执行摘要}</p>
      {rep.关键发现?.length > 0 && (
        <div>
          <div className="mb-1 text-[12px] font-700 text-ink-600">{zh ? '关键发现' : 'Key findings'}</div>
          <ul className="space-y-1">{rep.关键发现.map((f, i) => <li key={i} className="flex gap-2 text-[12.5px] leading-relaxed text-ink-600"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-blue-500" />{f}</li>)}</ul>
        </div>
      )}
      {rep.维度深挖?.length > 0 && (
        <div>
          <div className="mb-1.5 text-[12px] font-700 text-ink-600">{zh ? '维度' : 'Dimensions'} ({rep.维度深挖.length})</div>
          <div className="flex flex-wrap gap-1.5">{rep.维度深挖.map((d, i) => (
            <span key={i} className="rounded-lg border border-ink-200 bg-ink-50 px-2 py-0.5 text-[11.5px] text-ink-600">{d.维度}</span>
          ))}</div>
        </div>
      )}
      {rep.建议?.length > 0 && (
        <div>
          <div className="mb-1 text-[12px] font-700 text-ink-600">{zh ? '行动建议' : 'Recommended actions'}</div>
          <ol className="space-y-1">{rep.建议.map((s, i) => <li key={i} className="flex gap-2 text-[12.5px] leading-relaxed text-ink-600"><span className="text-blue-500 font-700">{i + 1}.</span>{s}</li>)}</ol>
        </div>
      )}
      <div className="text-[11.5px] text-ink-400">{zh ? '包含人群、共识、机会、原话和局限的完整报告显示在右侧面板。' : 'Full report, including segments, consensus, opportunities, quotes, and limits, appears in the right pane.'}</div>
    </div>
  )
}

function RightPaneSwitcher({ value, onChange, hasPersonas, hasReport, zh }) {
  if (!hasPersonas && !hasReport) return null
  const itemClass = 'rounded-full px-3 py-1.5 text-[12.5px] font-700 transition'
  return (
    <div className="z-20 mb-3 inline-flex w-fit rounded-full border border-ink-200 bg-surface p-1 shadow-[0_10px_24px_-18px_rgba(0,0,0,0.9)]">
      <button
        type="button"
        disabled={!hasPersonas}
        onClick={() => hasPersonas && onChange('personas')}
        className={`${itemClass} ${value === 'personas' ? 'bg-blue-50 text-blue-700' : 'text-ink-500 hover:text-ink-800'} disabled:cursor-not-allowed disabled:opacity-40`}
      >
        {zh ? '受访者' : 'Respondents'}
      </button>
      <button
        type="button"
        disabled={!hasReport}
        onClick={() => hasReport && onChange('report')}
        className={`${itemClass} ${value === 'report' ? 'bg-blue-50 text-blue-700' : 'text-ink-500 hover:text-ink-800'} disabled:cursor-not-allowed disabled:opacity-40`}
      >
        {zh ? '最终报告' : 'Final report'}
      </button>
    </div>
  )
}

export default function Research({ replay, localization = null, onRetryLocalization = null }) {
  const navigate = useNavigate()
  const { state } = useLocation()
  const { locale } = useLocale()
  const zh = locale === 'zh-CN'
  const stepTitles = zh ? ZH_STEP_TITLES : STEP_TITLES
  const stepDesc = zh ? ZH_STEP_DESC : STEP_DESC
  const prompt = replay?.query || state?.prompt

  const [phase, setPhase] = useState(replay ? 'done' : 'running')
  const [progress, setProgress] = useState(replay?.provenance ? { stage: 'done', ...replay.provenance } : { stage: 'start' })
  const [result, setResult] = useState(replay || null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [active, setActive] = useState(replay ? stepTitles.length : 0)
  const [manual, setManual] = useState({})
  const [repOpen, setRepOpen] = useState(true)
  const [rightView, setRightView] = useState('report')
  const pollRef = useRef(null)
  const runLocaleRef = useRef(locale)
  const [liveReportId, setLiveReportId] = useState(null)
  const localized = useLocalizedReport(replay ? null : liveReportId, locale)

  useEffect(() => {
    if (replay) return
    if (!prompt) { navigate(zh ? '/zh' : '/'); return }
    let alive = true
    setPhase('running'); setProgress({ stage: 'start' }); setResult(null); setMessage(''); setError(''); setActive(0); setManual({})
    fetch(`${API}/api/run?q=${encodeURIComponent(prompt)}&locale=${encodeURIComponent(runLocaleRef.current)}`, { credentials: 'include' }).then((r) => r.json()).then((j) => {
      if (!alive) return
      if (j.kind === 'chat') { setMessage(j.message); setPhase('chat') }
      else if (j.kind === 'reject') { setMessage(j.message); setPhase('reject') }
      else if (j.kind === 'pass' && j.job_id) {
        pollRef.current = setInterval(() => {
          fetch(`${API}/api/job?id=${j.job_id}`, { credentials: 'include' }).then((r) => r.json()).then((job) => {
            if (!alive) return
            if (job.status === 'running') setProgress(job.progress || { stage: 'start' })
            else if (job.status === 'done') { clearInterval(pollRef.current); setResult(job.result); setLiveReportId(job.report_id || null); setProgress(job.result?.provenance ? { stage: 'done', ...job.result.provenance } : { stage: 'done' }); setPhase('done') }
            else if (job.status === 'error') { clearInterval(pollRef.current); setError(job.error || (zh ? '研究运行失败' : 'Run failed')); setPhase('error') }
          }).catch(() => {})
        }, 1100)
      } else { setError(zh ? '收到意外响应' : 'Unexpected response'); setPhase('error') }
    }).catch((e) => alive && (setError(String(e)), setPhase('error')))
    return () => { alive = false; clearInterval(pollRef.current) }
  }, [prompt])

  useEffect(() => {
    if (replay) return
    if (phase !== 'running' && phase !== 'done') return
    if (active >= 3) return
    const t = setTimeout(() => setActive((a) => Math.min(a + 1, 3)), 1900)
    return () => clearTimeout(t)
  }, [active, phase])

  useEffect(() => {
    if (phase === 'done' && result) {
      setRightView('report')
    }
  }, [phase, result])

  const displayResult = replay || localized.detail?.report || result
  const localizationState = replay ? localization : localized.detail?.localization
  const retryLocalization = replay ? onRetryLocalization : localized.retry
  const localizationMessage = localizationCopy(localizationState?.status, locale)
  const isPass = phase === 'running' || phase === 'done'
  const isOpen = (i) => (phase === 'done' ? !!manual[i] : i === active)
  const toggle = (i) => setManual((m) => ({ ...m, [i]: !m[i] }))
  const personaCards = progress?.persona_cards || displayResult?.persona_cards || []
  const answeredCount = phase === 'done'
    ? (displayResult?.all_voices?.length || displayResult?.provenance?.answered || 0)
    : (progress?.done || 0)
  const hasReport = phase === 'done' && !!displayResult?.report
  const hasPersonas = personaCards.length > 0
  const activeRightView = resolveRightPaneView({ requestedView: rightView, hasReport, hasPersonas })

  return (
    <div className="flex h-screen flex-col bg-canvas">
      <header className="flex h-14 items-center justify-between border-b border-ink-200 bg-surface/80 px-4 backdrop-blur-xl sm:px-6">
        <Logo />
        <div className="flex items-center gap-2">
          <LocaleSwitch className="rounded-full border border-ink-200 px-3 py-1.5 text-[13px] font-600 text-ink-700 hover:border-blue-200 hover:text-blue-600" />
          <button onClick={() => navigate(zh ? '/zh' : '/')} className="rounded-full border border-ink-200 px-3 py-1.5 text-[13px] font-600 text-ink-700 hover:border-blue-200 hover:text-blue-600">{zh ? '返回首页' : 'Back to Home'}</button>
        </div>
      </header>

      {localizationMessage && (
        <div className="flex items-center justify-center gap-3 border-b border-blue-100 bg-blue-50 px-4 py-2 text-[12.5px] text-blue-700">
          <span>{localizationMessage}</span>
          {localizationState?.status === 'failed' && retryLocalization && (
            <button type="button" onClick={retryLocalization} className="font-700 underline underline-offset-2">{zh ? '重试' : 'Retry'}</button>
          )}
        </div>
      )}

      <div className="grid flex-1 grid-cols-1 overflow-hidden lg:grid-cols-[minmax(0,0.92fr)_minmax(0,1.08fr)]">
        <div className="flex min-h-0 flex-col overflow-y-auto border-r border-ink-200 px-5 py-6 sm:px-7">
          <div className="flex justify-end">
            <div className="max-w-[80%] rounded-2xl rounded-tr-md bg-blue-500 px-4 py-3 text-[14px] leading-relaxed text-white shadow-[0_10px_24px_-12px_rgba(0, 0, 0,0.8)]">{prompt}</div>
          </div>
          <div className="mt-4 flex gap-3">
            <img src="/favicon.svg" alt="Market Pilot" className="h-8 w-8 shrink-0 rounded-xl ring-1 ring-ink-200" />
            <div className="rounded-2xl rounded-tl-md bg-surface px-4 py-3 text-[14px] leading-relaxed text-ink-700 ring-1 ring-ink-200">
              {phase === 'chat' ? (zh ? '你好。' : 'Hi.') : phase === 'reject' ? (zh ? '该问题超出当前研究范围。' : 'This question is outside the current research scope.') : (zh ? '收到。我会构建受访者面板、运行分析，并在完成后打开证据链。' : 'Got it. I’ll build the respondent panel, run the analysis, and open the evidence trail when it’s ready.')}
            </div>
          </div>

          {(phase === 'chat' || phase === 'reject') && (
            <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="mt-4 rounded-2xl border border-blue-200 bg-blue-50/60 px-4 py-4 text-[14px] leading-relaxed text-blue-700">{message}</motion.div>
          )}

          {isPass && (
            <div className="mt-5 space-y-3">
              {stepTitles.map((title, i) => {
                const done = phase === 'done' ? true : i < active
                const running = phase !== 'done' && i === active
                if (i > active && phase !== 'done') return null
                const opened = isOpen(i)
                return (
                  <motion.div key={i} layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                    className={`rounded-2xl border px-4 py-3 ${running ? 'border-blue-200 bg-blue-50/40' : 'border-ink-200 bg-surface'}`}>
                    <div className="flex items-start gap-3">
                      <span className={`mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-full text-[12px] ${done ? 'bg-blue-500 text-white' : running ? 'bg-blue-100 text-blue-600' : 'bg-ink-100 text-ink-400'}`}>
                        {done ? <IconCheck className="text-[13px]" /> : i + 1}
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between gap-2">
                          <div className="text-[13.5px] font-600 text-ink-800">{title}</div>
                          {phase === 'done' ? (
                            <button onClick={() => toggle(i)} className="inline-flex shrink-0 items-center gap-0.5 text-[12px] font-600 text-blue-500 hover:text-blue-600">
                              {opened ? (zh ? '收起' : 'Collapse') : (zh ? '查看过程' : 'View process')}<IconChevronRight className={`text-[12px] transition-transform ${opened ? 'rotate-90' : ''}`} />
                            </button>
                          ) : running && <span className="shrink-0"><Dots /></span>}
                        </div>
                        <div className="mt-0.5 text-[12.5px] leading-snug text-ink-500">{stepDesc[i](progress, displayResult)}</div>
                        <AnimatePresence>
                          {opened && (
                            <motion.div layout initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} className="mt-2.5 overflow-hidden">
                              <StepBody i={i} p={progress} r={displayResult} zh={zh} />
                            </motion.div>
                          )}
                        </AnimatePresence>
                      </div>
                    </div>
                  </motion.div>
                )
              })}
              {phase === 'done' && displayResult?.report && (
                <motion.div layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                  className="rounded-2xl border-2 border-blue-200 bg-blue-50/30 px-4 py-3 shadow-[0_0_0_4px_rgba(0, 0, 0,0.04)]">
                  <div className="flex items-start gap-3">
                    <span className="mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-full bg-blue-500 text-white"><IconSparkle className="text-[13px]" /></span>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <div className="text-[13.5px] font-700 text-ink-800">{zh ? '最终报告 · 摘要' : 'Final report · Summary'}</div>
                        <button onClick={() => setRepOpen((o) => !o)} className="inline-flex shrink-0 items-center gap-0.5 text-[12px] font-600 text-blue-500 hover:text-blue-600">
                          {repOpen ? (zh ? '收起' : 'Collapse') : (zh ? '展开' : 'Expand')}<IconChevronRight className={`text-[12px] transition-transform ${repOpen ? 'rotate-90' : ''}`} />
                        </button>
                      </div>
                      <AnimatePresence>
                        {repOpen && (
                          <motion.div layout initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} className="mt-2.5 overflow-hidden">
                            <CompactReport rep={displayResult.report} zh={zh} />
                          </motion.div>
                        )}
                      </AnimatePresence>
                    </div>
                  </div>
                </motion.div>
              )}
            </div>
          )}

          {phase === 'error' && <div className="mt-4 text-[13px] text-ink-500">{zh ? '错误' : 'Error'}: {error}. {zh ? '请确认采集服务正在 :8001 运行。' : 'Make sure the collector service is running on :8001.'}</div>}
          <div className="mt-auto pt-6 text-[11px] text-ink-400">{zh ? '来源：小红书特斯拉讨论 · 个人信息已脱敏 · AI 辅助研究输出' : 'Source: REDnote Tesla conversations · personal information masked · AI-assisted research output'}</div>
        </div>

        <div className="hidden min-h-0 p-4 lg:flex lg:flex-col">
          <RightPaneSwitcher
            value={activeRightView}
            onChange={setRightView}
            hasPersonas={hasPersonas}
            hasReport={hasReport}
            zh={zh}
          />
          <div className="min-h-0 flex-1">
            {hasReport && (
              <div className={`h-full ${activeRightView === 'report' ? 'block' : 'hidden'}`}>
                <Result data={displayResult} />
              </div>
            )}
            {hasPersonas && (
              <div className={`h-full ${activeRightView === 'personas' ? 'block' : 'hidden'}`}>
                <PersonaCluster cards={personaCards} answeredCount={answeredCount} />
              </div>
            )}
            {activeRightView === 'empty' && (
                <div key="e" className="flex h-full flex-col items-center justify-center rounded-3xl border-2 border-dashed border-ink-200 text-center">
                  <div className="grid h-14 w-14 place-items-center rounded-2xl bg-blue-50 text-blue-400"><IconSparkle className="text-[26px]" /></div>
                  <p className="mt-4 text-[14px] font-600 text-ink-600">{phase === 'reject' ? (zh ? '超出当前研究范围' : 'Outside the current research scope') : phase === 'chat' ? (zh ? '等待你的研究问题' : 'Waiting for your research question') : (zh ? '正在准备分析' : 'Preparing your analysis')}</p>
                  <p className="mt-1 text-[12.5px] text-ink-400">{phase === 'reject' ? (zh ? '请尝试与特斯拉和小红书相关的问题。' : 'Try a Tesla and REDnote question.') : phase === 'chat' ? (zh ? '问问小红书用户对特斯拉的真实看法。' : 'Ask what REDnote users really think about Tesla.') : (zh ? '正在准备受访者面板。' : 'The respondent panel is being prepared.')}</p>
                </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
