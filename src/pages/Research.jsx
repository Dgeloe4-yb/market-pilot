import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import Logo from '../components/Logo.jsx'
import Result from '../workbench/Result.jsx'
import PersonaCluster from '../workbench/PersonaCluster.jsx'
import { resolveRightPaneView } from '../workbench/rightPaneView.js'
import { IconCheck, IconSparkle, IconChevronRight, IconChevronDown } from '../components/Icons.jsx'

// 同源相对请求：调用 `${API}/api/run` → `/api/run`。
// 本地经 Vite 代理转发到 :8001，线上经 nginx 转发到后端。不写死地址，两边都对。
const API = ''
const RANK = { start: 0, corpus: 1, denoise: 2, match: 3, answer: 4, aggregate: 5, done: 6 }
const STEP_TITLES = ['真实语料检索', '去噪清洗', '命中相关用户', '真实作答 + 聚合']
const STEP_DESC = [
  (p, r) => `从 27 篇真实特斯拉帖文、271 条评论中检索`,
  (p, r) => `清洗噪声，保留 269 条有效语料`,
  (p, r) => `205 个真实虚拟用户中，${p.relevant ?? r?.provenance?.relevant ?? '…'} 个画像有相关信号`,
  (p, r) => `${p.done ?? r?.provenance?.answered ?? 0} / ${p.total ?? p.answered_total ?? r?.provenance?.answered ?? '…'} 位真实虚拟用户已作答`,
]

function Dots() {
  return <span className="inline-flex gap-1">{[0, 1, 2].map((i) => <span key={i} className="dot-pulse h-1.5 w-1.5 rounded-full bg-blue-500" style={{ animationDelay: `${i * 0.16}s` }} />)}</span>
}

// 一个内核小步（带左侧竖线，逐条冒出）
function Sub({ n, children, extra }) {
  return (
    <motion.div initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: n * 0.14 }} className="relative pl-4">
      <span className="absolute left-0 top-1.5 h-1.5 w-1.5 rounded-full bg-blue-300" />
      <div className="text-[12.5px] leading-relaxed text-ink-600">{children}</div>
      {extra}
    </motion.div>
  )
}

const TRIPLE_ORDER = ['年龄', '人生阶段', '职业', '决策阶段', '核心关注点', '具体意图', '潜在需求']
function ConfBadge({ c }) {
  const m = { high: 'bg-blue-500 text-white', mid: 'bg-ink-400 text-white', low: 'bg-ink-300 text-white' }
  return <span className={`ml-1 rounded-full px-1.5 text-[10px] font-700 ${m[(c || '').toLowerCase()] || 'bg-ink-200 text-ink-500'}`}>{c || 'NA'}</span>
}
function Triples({ stance }) {
  const keys = TRIPLE_ORDER.filter((k) => stance?.[k])
  if (!keys.length) return null
  return (
    <div className="mt-1.5 divide-y divide-ink-100 rounded-lg border border-ink-100 bg-surface">
      {keys.map((k) => {
        const c = stance[k]; let v = c['值']; if (Array.isArray(v)) v = v.join('、')
        return (
          <div key={k} className="grid grid-cols-[60px_1fr] gap-2 px-2.5 py-1.5 text-[12px]">
            <div className="text-ink-400">{k}</div>
            <div>
              <span className="font-600 text-ink-800">{v}</span><ConfBadge c={c['置信度']} />
              {c['证据'] && <div className="mt-0.5 text-[11px] leading-snug text-ink-400">证据：{c['证据']}</div>}
            </div>
          </div>
        )
      })}
    </div>
  )
}
function MatchedCard({ u }) {
  return (
    <div className="rounded-xl border border-ink-200 bg-ink-50/60 p-2.5">
      <div className="flex flex-wrap items-center gap-1.5 text-[12.5px]">
        {u.is_practitioner && <span className="rounded-full bg-blue-100 px-1.5 text-[10.5px] font-700 text-blue-700">从业者</span>}
        <span className="text-ink-400">· {u.role}</span>
        <span className="font-mono text-[11px] text-ink-400">{u.masked_nick}</span>
      </div>
      <Triples stance={u.stance} />
      {u.grounding && (
        <details className="mt-1.5">
          <summary className="cursor-pointer text-[11.5px] text-blue-500">真实原话（证据来源）</summary>
          <pre className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap rounded-lg bg-surface p-2 text-[11px] leading-relaxed text-ink-500">{u.grounding}</pre>
        </details>
      )}
    </div>
  )
}

function StepBody({ i, p, r }) {
  if (i === 0) {
    const s = p.samples || r?.process?.corpus || []
    return (
      <div className="space-y-2">
        <Sub n={0}>载入 27 篇真实特斯拉笔记（图文 · 经 tier1+tier2 主题闸门）</Sub>
        <Sub n={1}>抽取每篇高赞 Top10 评论者 → 271 条评论入库</Sub>
        <Sub n={2} extra={s.length ? (
          <div className="mt-1.5 space-y-1">{s.slice(0, 5).map((c, k) => (
            <div key={k} className="rounded-lg bg-ink-50 px-2.5 py-1.5 text-[12px] text-ink-600">
              “{c.text}”<span className="ml-1 text-[11px] text-ink-400">· 赞{c.likes ?? 0}{c.rule ? ` · 命中:${c.rule}` : ''}</span>
            </div>
          ))}</div>
        ) : <Dots />}>按本次问题检索相关真实评论（含赞数 / 命中规则）</Sub>
      </div>
    )
  }
  if (i === 1) {
    const d = p.dropped ?? r?.process?.denoise?.dropped ?? 2
    const ex = r?.process?.denoise?.examples || []
    return (
      <div className="space-y-2">
        <Sub n={0} extra={
          <div className="mt-1 flex flex-wrap gap-1">{['占位符/空', '纯标点·纯符号', '纯@·纯表情', '零信息复读'].map((x, k) => <span key={k} className="rounded border border-ink-200 bg-surface px-1.5 text-[11px] text-ink-500">{x}</span>)}</div>
        }>正则去噪规则</Sub>
        <Sub n={1}>扫描 271 条 → 命中噪声 <b className="text-ink-700">{d}</b> 条 → 逻辑删除，保留 <b className="text-ink-700">269</b> 条（原表只读 · 血缘留痕）</Sub>
        {ex.length > 0 && (
          <Sub n={2} extra={
            <div className="mt-1.5 space-y-1">{ex.map((e, k) => (
              <div key={k} className="flex items-center gap-2 rounded-lg bg-ink-50 px-2.5 py-1.5 text-[12px] text-ink-500">
                <span className="truncate">“{e.text}”</span>
                <span className="ml-auto shrink-0 rounded-full bg-ink-200 px-1.5 text-[10.5px] text-ink-500">{e.reason}</span>
              </div>
            ))}</div>
          }>被剔除的真实记录（文本 + 判定原因）</Sub>
        )}
      </div>
    )
  }
  if (i === 2) {
    const m = p.matched || r?.process?.matched || []
    const asp = (p.aspects || r?.aspects || [])
    return (
      <div className="space-y-2">
        <Sub n={0}>载入 205 个虚拟用户底座（三元组画像：值 + 置信度 + 证据；已硬排除 88 个零信号空画像）</Sub>
        <Sub n={2} extra={m.length ? (
          <div className="mt-1.5 space-y-1.5">{m.slice(0, 6).map((u, k) => <MatchedCard key={k} u={u} />)}</div>
        ) : <Dots />}>命中 <b className="text-ink-700">{p.relevant ?? r?.provenance?.relevant ?? '…'}</b> 人 —— 每个都带完整真实画像与原话证据</Sub>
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
                {v.证据 && <div className="mt-0.5 text-[11px] text-ink-400">证据：{v.证据}</div>}
              </div>
            ))}
            {all.length > 10 && <div className="text-[11.5px] text-ink-400">…共 {all.length} 位，完整见右侧「展开全部」</div>}
          </div>
        ) : recent.length ? (
          <div className="mt-1.5 space-y-1">{recent.map((v, k) => (
            <div key={k} className="flex items-center gap-2 text-[12px] text-ink-500">
              <span className="text-ink-600">用户已作答</span>
              <IconCheck className="text-[11px] text-blue-400" />
            </div>
          ))}</div>
        ) : <Dots />
      }>{p.done ?? r?.provenance?.answered ?? 0} / {p.total ?? p.answered_total ?? r?.provenance?.answered ?? '…'} 位虚拟用户并行作答（flash 非思考 · 越克制越不编）</Sub>
      <Sub n={1}>三元组纪律：每条态度必引真实原话为证据；引不出 → 判「无相关经验」，绝不硬凑</Sub>
      <Sub n={2}>聚合 → 倾向分布 + 宏观综述（flash 思考 · 严格基于聚合，不编）</Sub>
    </div>
  )
}

function CompactReport({ rep }) {
  return (
    <div className="space-y-3">
      <p className="text-[13.5px] leading-relaxed text-ink-700">{rep.执行摘要}</p>
      {rep.关键发现?.length > 0 && (
        <div>
          <div className="mb-1 text-[12px] font-700 text-ink-600">关键发现</div>
          <ul className="space-y-1">{rep.关键发现.map((f, i) => <li key={i} className="flex gap-2 text-[12.5px] leading-relaxed text-ink-600"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-blue-500" />{f}</li>)}</ul>
        </div>
      )}
      {rep.维度深挖?.length > 0 && (
        <div>
          <div className="mb-1.5 text-[12px] font-700 text-ink-600">分维度（{rep.维度深挖.length}）</div>
          <div className="flex flex-wrap gap-1.5">{rep.维度深挖.map((d, i) => (
            <span key={i} className="rounded-lg border border-ink-200 bg-ink-50 px-2 py-0.5 text-[11.5px] text-ink-600">{d.维度}</span>
          ))}</div>
        </div>
      )}
      {rep.建议?.length > 0 && (
        <div>
          <div className="mb-1 text-[12px] font-700 text-ink-600">行动建议</div>
          <ol className="space-y-1">{rep.建议.map((s, i) => <li key={i} className="flex gap-2 text-[12.5px] leading-relaxed text-ink-600"><span className="text-blue-500 font-700">{i + 1}.</span>{s}</li>)}</ol>
        </div>
      )}
      <div className="text-[11.5px] text-ink-400">完整报告（分群 / 共识争议 / 机会风险 / 金句墙 / 局限）见右栏 →</div>
    </div>
  )
}

function RightPaneSwitcher({ value, onChange, hasPersonas, hasReport }) {
  const [open, setOpen] = useState(false)
  if (!hasPersonas && !hasReport) return null
  const current = value === 'personas' ? '受访者' : '最终报告页'
  const itemClass = 'flex w-full items-center justify-between rounded-xl px-3 py-2 text-left text-[12.5px] transition'
  return (
    <div className="relative z-20 mb-3 flex justify-start">
      <button
        type="button"
        onClick={() => setOpen((next) => !next)}
        className="inline-flex items-center gap-2 rounded-full border border-ink-200 bg-surface px-3 py-1.5 text-[12.5px] font-700 text-ink-700 shadow-[0_10px_24px_-18px_rgba(0,0,0,0.9)] hover:border-blue-200 hover:text-blue-600"
      >
        {current}
        <IconChevronDown className={`text-[13px] transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div className="absolute left-0 top-9 w-44 rounded-2xl border border-ink-200 bg-surface p-1.5 shadow-[0_18px_48px_-22px_rgba(0,0,0,0.95)]">
          <button
            type="button"
            disabled={!hasPersonas}
            onClick={() => { if (hasPersonas) { onChange('personas'); setOpen(false) } }}
            className={`${itemClass} ${value === 'personas' ? 'bg-blue-50 text-blue-700' : 'text-ink-600 hover:bg-ink-50'} disabled:cursor-not-allowed disabled:opacity-40`}
          >
            受访者
            {hasPersonas && <span className="h-1.5 w-1.5 rounded-full bg-blue-500" />}
          </button>
          <button
            type="button"
            disabled={!hasReport}
            onClick={() => { if (hasReport) { onChange('report'); setOpen(false) } }}
            className={`${itemClass} ${value === 'report' ? 'bg-blue-50 text-blue-700' : 'text-ink-600 hover:bg-ink-50'} disabled:cursor-not-allowed disabled:opacity-40`}
          >
            最终报告页
            {hasReport && <span className="h-1.5 w-1.5 rounded-full bg-blue-500" />}
          </button>
        </div>
      )}
    </div>
  )
}

export default function Research({ replay }) {
  // replay：传入已存的完整 result → 回放模式（1:1 还原跑完的样子，不重跑、不调接口）
  const navigate = useNavigate()
  const { state } = useLocation()
  const prompt = replay?.query || state?.prompt   // 回放取存好的提问；实时取首页带入的问题

  const [phase, setPhase] = useState(replay ? 'done' : 'running')
  const [progress, setProgress] = useState(replay?.provenance ? { stage: 'done', ...replay.provenance } : { stage: 'start' })
  const [result, setResult] = useState(replay || null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [active, setActive] = useState(replay ? STEP_TITLES.length : 0)   // 回放：所有步骤已完成
  const [manual, setManual] = useState({})       // 完成后手动展开
  const [repOpen, setRepOpen] = useState(true)    // 最终报告汇总卡展开
  const [rightView, setRightView] = useState('report')
  const pollRef = useRef(null)

  useEffect(() => {
    if (replay) return                       // 回放模式：不跑、不发任何请求
    if (!prompt) { navigate('/'); return }   // 没带研究问题 → 回首页发起，绝不自动跑写死的 case
    let alive = true
    setPhase('running'); setProgress({ stage: 'start' }); setResult(null); setMessage(''); setError(''); setActive(0); setManual({})
    fetch(`${API}/api/run?q=${encodeURIComponent(prompt)}`, { credentials: 'include' }).then((r) => r.json()).then((j) => {
      if (!alive) return
      if (j.kind === 'chat') { setMessage(j.message); setPhase('chat') }
      else if (j.kind === 'reject') { setMessage(j.message); setPhase('reject') }
      else if (j.kind === 'pass' && j.job_id) {
        pollRef.current = setInterval(() => {
          fetch(`${API}/api/job?id=${j.job_id}`, { credentials: 'include' }).then((r) => r.json()).then((job) => {
            if (!alive) return
            if (job.status === 'running') setProgress(job.progress || { stage: 'start' })
            else if (job.status === 'done') { clearInterval(pollRef.current); setResult(job.result); setProgress(job.result?.provenance ? { stage: 'done', ...job.result.provenance } : { stage: 'done' }); setPhase('done') }
            else if (job.status === 'error') { clearInterval(pollRef.current); setError(job.error || '运行失败'); setPhase('error') }
          }).catch(() => {})
        }, 1100)
      } else { setError('返回异常'); setPhase('error') }
    }).catch((e) => alive && (setError(String(e)), setPhase('error')))
    return () => { alive = false; clearInterval(pollRef.current) }
  }, [prompt])

  // 大步聚光：0→1→2 计时推进；到 3（作答）后停住，等后端真实完成
  useEffect(() => {
    if (replay) return                       // 回放模式：无步进动画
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

  const isPass = phase === 'running' || phase === 'done'
  const isOpen = (i) => (phase === 'done' ? !!manual[i] : i === active)
  const toggle = (i) => setManual((m) => ({ ...m, [i]: !m[i] }))
  const personaCards = progress?.persona_cards || result?.persona_cards || []
  const answeredCount = phase === 'done'
    ? (result?.all_voices?.length || result?.provenance?.answered || 0)
    : (progress?.done || 0)
  const hasReport = phase === 'done' && !!result
  const hasPersonas = personaCards.length > 0
  const activeRightView = resolveRightPaneView({ requestedView: rightView, hasReport, hasPersonas })

  return (
    <div className="flex h-screen flex-col bg-canvas">
      <header className="flex h-14 items-center justify-between border-b border-ink-200 bg-surface/80 px-4 backdrop-blur-xl sm:px-6">
        <Logo />
        <button onClick={() => navigate('/')} className="rounded-full border border-ink-200 px-3 py-1.5 text-[13px] font-600 text-ink-700 hover:border-blue-200 hover:text-blue-600">新研究</button>
      </header>

      <div className="grid flex-1 grid-cols-1 overflow-hidden lg:grid-cols-[minmax(0,0.92fr)_minmax(0,1.08fr)]">
        <div className="flex min-h-0 flex-col overflow-y-auto border-r border-ink-200 px-5 py-6 sm:px-7">
          <div className="flex justify-end">
            <div className="max-w-[80%] rounded-2xl rounded-tr-md bg-blue-500 px-4 py-3 text-[14px] leading-relaxed text-white shadow-[0_10px_24px_-12px_rgba(0, 0, 0,0.8)]">{prompt}</div>
          </div>
          <div className="mt-4 flex gap-3">
            <img src="/favicon.svg" alt="Market Pilot" className="h-8 w-8 shrink-0 rounded-xl ring-1 ring-ink-200" />
            <div className="rounded-2xl rounded-tl-md bg-surface px-4 py-3 text-[14px] leading-relaxed text-ink-700 ring-1 ring-ink-200">
              {phase === 'chat' ? '👋' : phase === 'reject' ? '这个问题超出了我目前的真实数据范围。' : '收到。下面是真实的数据治理流水线，逐步执行给你看——每一大步会展开内核处理，跑完自动收起，结束后可随时点开溯源。'}
            </div>
          </div>

          {(phase === 'chat' || phase === 'reject') && (
            <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="mt-4 rounded-2xl border border-blue-200 bg-blue-50/60 px-4 py-4 text-[14px] leading-relaxed text-blue-700">{message}</motion.div>
          )}

          {isPass && (
            <div className="mt-5 space-y-3">
              {STEP_TITLES.map((title, i) => {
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
                              {opened ? '收起' : '查看处理过程'}<IconChevronRight className={`text-[12px] transition-transform ${opened ? 'rotate-90' : ''}`} />
                            </button>
                          ) : running && <span className="shrink-0"><Dots /></span>}
                        </div>
                        <div className="mt-0.5 text-[12.5px] leading-snug text-ink-500">{STEP_DESC[i](progress, result)}</div>
                        <AnimatePresence>
                          {opened && (
                            <motion.div layout initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} className="mt-2.5 overflow-hidden">
                              <StepBody i={i} p={progress} r={result} />
                            </motion.div>
                          )}
                        </AnimatePresence>
                      </div>
                    </div>
                  </motion.div>
                )
              })}
              {/* 第5张卡：最终报告（汇总）—— 结果也落在左栏 */}
              {phase === 'done' && result?.report && (
                <motion.div layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                  className="rounded-2xl border-2 border-blue-200 bg-blue-50/30 px-4 py-3 shadow-[0_0_0_4px_rgba(0, 0, 0,0.04)]">
                  <div className="flex items-start gap-3">
                    <span className="mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-full bg-blue-500 text-white"><IconSparkle className="text-[13px]" /></span>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <div className="text-[13.5px] font-700 text-ink-800">最终报告 · 汇总</div>
                        <button onClick={() => setRepOpen((o) => !o)} className="inline-flex shrink-0 items-center gap-0.5 text-[12px] font-600 text-blue-500 hover:text-blue-600">
                          {repOpen ? '收起' : '展开'}<IconChevronRight className={`text-[12px] transition-transform ${repOpen ? 'rotate-90' : ''}`} />
                        </button>
                      </div>
                      <AnimatePresence>
                        {repOpen && (
                          <motion.div layout initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} className="mt-2.5 overflow-hidden">
                            <CompactReport rep={result.report} />
                          </motion.div>
                        )}
                      </AnimatePresence>
                    </div>
                  </div>
                </motion.div>
              )}
            </div>
          )}

          {phase === 'error' && <div className="mt-4 text-[13px] text-ink-500">出错：{error}（确认 collector 服务在 :8001 运行）</div>}
          <div className="mt-auto pt-6 text-[11px] text-ink-400">数据来源：真实爬取的小红书特斯拉语料 · 个人信息已脱敏 · 以上由 AI 生成</div>
        </div>

        <div className="hidden min-h-0 p-4 lg:flex lg:flex-col">
          <RightPaneSwitcher
            value={activeRightView}
            onChange={setRightView}
            hasPersonas={hasPersonas}
            hasReport={hasReport}
          />
          <div className="min-h-0 flex-1">
            <AnimatePresence mode="wait">
              {activeRightView === 'report' && result ? (
                <motion.div key="r" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="h-full"><Result data={result} /></motion.div>
              ) : activeRightView === 'personas' ? (
                <motion.div key="p" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="h-full">
                  <PersonaCluster cards={personaCards} answeredCount={answeredCount} />
                </motion.div>
              ) : (
                <div key="e" className="flex h-full flex-col items-center justify-center rounded-3xl border-2 border-dashed border-ink-200 text-center">
                  <div className="grid h-14 w-14 place-items-center rounded-2xl bg-blue-50 text-blue-400"><IconSparkle className="text-[26px]" /></div>
                  <p className="mt-4 text-[14px] font-600 text-ink-600">{phase === 'reject' ? '已超出真实数据范围' : phase === 'chat' ? '等你的研究问题' : '真实洞察正在生成'}</p>
                  <p className="mt-1 text-[12.5px] text-ink-400">{phase === 'reject' ? '可换一个特斯拉 × 小红书相关的问题' : phase === 'chat' ? '问我特斯拉在小红书的真实反响' : '真实数据治理流水线执行中…'}</p>
                </div>
              )}
            </AnimatePresence>
          </div>
        </div>
      </div>
    </div>
  )
}
