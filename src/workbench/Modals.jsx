import { motion, AnimatePresence } from 'framer-motion'
import { NERD_STATS, TODOS, PANEL } from '../data.js'
import { IconClose, IconCheck, IconClock, IconUsers, IconChart, IconMic, IconDoc, IconArrowUpRight } from '../components/Icons.jsx'

function Shell({ open, onClose, children, width = 'max-w-md', align = 'center' }) {
  return (
    <AnimatePresence>
      {open && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={onClose}
          className={`fixed inset-0 z-50 flex bg-ink-900/30 backdrop-blur-sm ${
            align === 'center' ? 'items-center justify-center p-5' : 'items-end justify-start p-4 sm:items-center sm:p-6'
          }`}
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.96, y: 10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.97, y: 8 }}
            transition={{ type: 'spring', stiffness: 340, damping: 28 }}
            onClick={(e) => e.stopPropagation()}
            className={`w-full ${width} overflow-hidden rounded-3xl border border-ink-200 bg-surface shadow-[0_40px_90px_-30px_rgba(13,38,76,0.5)]`}
          >
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}

function Head({ title, sub, onClose }) {
  return (
    <div className="flex items-start justify-between border-b border-ink-100 px-5 py-4">
      <div>
        <div className="font-display text-[16px] font-700 text-ink-900">{title}</div>
        {sub && <div className="mt-0.5 text-[12px] text-ink-400">{sub}</div>}
      </div>
      <button onClick={onClose} className="grid h-8 w-8 place-items-center rounded-full text-ink-400 hover:bg-ink-100 hover:text-ink-700">
        <IconClose />
      </button>
    </div>
  )
}

export function NerdStats({ open, onClose }) {
  const items = [
    { I: IconClock, k: '耗时', v: NERD_STATS.time },
    { I: IconChart, k: '步骤', v: NERD_STATS.steps },
    { I: IconUsers, k: '智能体', v: NERD_STATS.agents },
    { I: IconChart, k: 'Tokens', v: NERD_STATS.tokens },
  ]
  return (
    <Shell open={open} onClose={onClose} width="max-w-sm">
      <Head title="Market Pilot" sub="creative reasoning · α" onClose={onClose} />
      <div className="grid grid-cols-2 gap-px bg-ink-100">
        {items.map((it) => (
          <div key={it.k} className="bg-surface px-5 py-5">
            <div className="flex items-center gap-1.5 text-[12px] text-ink-400">
              <it.I className="text-blue-500" /> {it.k}
            </div>
            <div className="mt-1 font-display text-[24px] font-800 text-ink-900">{it.v}</div>
          </div>
        ))}
      </div>
      <div className="px-5 py-3 text-center font-mono text-[11px] text-ink-400">{NERD_STATS.lab}</div>
    </Shell>
  )
}

export function Outputs({ open, onClose, ready }) {
  return (
    <Shell open={open} onClose={onClose} width="max-w-md">
      <Head title="研究产出" sub="本次研究生成的全部成果" onClose={onClose} />
      <div className="space-y-3 p-5">
        {[
          { I: IconDoc, t: '广告创意洞察报告', s: ready ? 'HTML 报告 · 已生成' : '报告生成中…', on: ready },
          { I: IconMic, t: '洞察播客 EP.01', s: ready ? '10:04 · 已生成' : '暂无播客', on: ready },
        ].map((o) => (
          <div key={o.t} className="flex items-center gap-3 rounded-2xl border border-ink-200 p-4">
            <span className={`grid h-10 w-10 place-items-center rounded-xl ${o.on ? 'bg-blue-50 text-blue-500' : 'bg-ink-100 text-ink-400'}`}>
              <o.I className="text-[20px]" />
            </span>
            <div className="flex-1">
              <div className="text-[14px] font-700 text-ink-800">{o.t}</div>
              <div className="text-[12px] text-ink-400">{o.s}</div>
            </div>
            {o.on && <IconArrowUpRight className="text-ink-400" />}
          </div>
        ))}
      </div>
    </Shell>
  )
}

export function PanelModal({ open, onClose }) {
  return (
    <Shell open={open} onClose={onClose} width="max-w-lg">
      <Head title={`Panel ${PANEL.count} · ${PANEL.title}`} sub={`${PANEL.count} 位参与者已就绪`} onClose={onClose} />
      <div className="p-5">
        <p className="text-[13px] leading-relaxed text-ink-500">{PANEL.desc}</p>
        <div className="mt-4 grid max-h-[44vh] grid-cols-2 gap-2.5 overflow-y-auto pr-1 sm:grid-cols-2">
          {PANEL.members.map((m) => (
            <div key={m.name} className="rounded-2xl border border-ink-200 p-3">
              <div className="flex items-center gap-2">
                <span className="grid h-9 w-9 place-items-center rounded-xl bg-blue-50 text-[18px]">{m.emoji}</span>
                <div className="min-w-0">
                  <div className="truncate text-[13px] font-700 text-ink-800">{m.name}</div>
                  <div className="truncate text-[11px] text-ink-400">{m.tag}</div>
                </div>
              </div>
              <p className="mt-2 line-clamp-2 text-[11.5px] italic leading-snug text-ink-500">“{m.quote}”</p>
            </div>
          ))}
        </div>
        <button className="mt-4 w-full rounded-xl bg-blue-500 py-3 text-[14px] font-600 text-white hover:bg-blue-600">
          使用该 Panel 启动研究
        </button>
      </div>
    </Shell>
  )
}

export function Progress({ open, onClose, current }) {
  return (
    <Shell open={open} onClose={onClose} width="max-w-md" align="left">
      <Head title="研究进度" sub={`${Math.min(current, TODOS.length)} / ${TODOS.length} 已完成`} onClose={onClose} />
      <div className="max-h-[60vh] space-y-3 overflow-y-auto p-5">
        {TODOS.map((t, i) => {
          const done = i < current
          const active = i === current
          return (
            <div key={i} className="flex gap-3">
              <span className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full text-[11px] ${
                done ? 'bg-blue-500 text-white' : active ? 'border-2 border-blue-400 text-blue-500' : 'border border-dashed border-ink-300 text-ink-400'
              }`}>
                {done ? <IconCheck className="text-[12px]" /> : i + 1}
              </span>
              <div>
                <div className={`text-[13.5px] font-600 ${done || active ? 'text-ink-800' : 'text-ink-400'}`}>{t.title}</div>
                <div className="mt-0.5 text-[12px] leading-snug text-ink-500">
                  <span className="font-mono text-blue-500">{t.tool}</span> · {t.desc}
                </div>
              </div>
            </div>
          )
        })}
      </div>
    </Shell>
  )
}

export function StopTask({ open, onClose, onConfirm }) {
  return (
    <Shell open={open} onClose={onClose} width="max-w-sm">
      <div className="p-6">
        <div className="font-display text-[17px] font-800 text-ink-900">停止后台任务?</div>
        <p className="mt-2 text-[13.5px] leading-relaxed text-ink-500">
          这将停止当前正在执行的后台任务,结果可能不完整。若要稍后继续,请在对话框中输入「继续」。
        </p>
        <div className="mt-5 flex justify-end gap-2">
          <button onClick={onClose} className="rounded-xl border border-ink-200 px-4 py-2.5 text-[13px] font-600 text-ink-600 hover:bg-ink-50">
            取消
          </button>
          <button onClick={onConfirm} className="rounded-xl bg-rose-500 px-4 py-2.5 text-[13px] font-600 text-white hover:bg-rose-600">
            停止任务
          </button>
        </div>
      </div>
    </Shell>
  )
}
