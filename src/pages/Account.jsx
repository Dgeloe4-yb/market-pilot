import { useState } from 'react'
import { ACCOUNT } from '../data.js'
import { IconCoin, IconChart, IconArrowUpRight } from '../components/Icons.jsx'

const MENU = ['账户首页', '个人资料', '点数历史', '支付历史', '功能设置', 'API Keys']

export default function Account() {
  const [active, setActive] = useState('点数历史')
  return (
    <div className="mx-auto max-w-6xl px-5 py-12 sm:px-8">
      <h1 className="font-display text-[28px] font-800 tracking-tight text-ink-900">账户中心</h1>
      <p className="mt-1 text-[14px] text-ink-500">{ACCOUNT.email} · Pro 套餐</p>

      <div className="mt-8 grid gap-6 md:grid-cols-[200px_1fr]">
        {/* sidebar */}
        <nav className="space-y-1">
          {MENU.map((m) => (
            <button
              key={m}
              onClick={() => setActive(m)}
              className={`block w-full rounded-xl px-4 py-2.5 text-left text-[14px] font-600 transition-colors ${
                active === m ? 'bg-blue-50 text-blue-600' : 'text-ink-600 hover:bg-ink-100'
              }`}
            >
              {m}
            </button>
          ))}
        </nav>

        {/* main */}
        <div>
          {/* balance */}
          <div className="relative overflow-hidden rounded-3xl bg-ink-900 p-7">
            <div className="pointer-events-none absolute -right-12 -top-12 h-48 w-48 rounded-full bg-blue-500/30 blur-3xl" />
            <div className="relative">
              <div className="flex items-center gap-2 text-[13px] text-ink-300">
                <IconCoin className="text-blue-300" /> 当前 Token 余额
              </div>
              <div className="mt-2 font-display text-[44px] font-800 leading-none text-white">
                {ACCOUNT.balance.toLocaleString()}
              </div>
              <div className="mt-5 flex gap-3">
                <button className="rounded-full bg-blue-500 px-5 py-2.5 text-[13.5px] font-600 text-white hover:bg-blue-400">充值 Token</button>
                <button className="rounded-full border border-white/20 px-5 py-2.5 text-[13.5px] font-600 text-white hover:bg-white/10">升级套餐</button>
              </div>
            </div>
          </div>

          {/* history */}
          <div className="mt-6 overflow-hidden rounded-3xl border border-ink-200 bg-surface">
            <div className="flex items-center gap-2 border-b border-ink-100 px-5 py-4 text-[14px] font-700 text-ink-800">
              <IconChart className="text-blue-500" /> 点数历史
            </div>
            <table className="w-full text-left text-[13.5px]">
              <thead>
                <tr className="border-b border-ink-100 text-[12px] text-ink-400">
                  <th className="px-5 py-3 font-600">类型</th>
                  <th className="px-5 py-3 font-600">说明</th>
                  <th className="px-5 py-3 font-600">时间</th>
                  <th className="px-5 py-3 text-right font-600">变动</th>
                </tr>
              </thead>
              <tbody>
                {ACCOUNT.history.map((h, i) => (
                  <tr key={i} className="border-b border-ink-50 last:border-0">
                    <td className="px-5 py-3.5 font-600 text-ink-700">{h.type}</td>
                    <td className="px-5 py-3.5 text-ink-500">{h.detail}</td>
                    <td className="px-5 py-3.5 font-mono text-[12px] text-ink-400">{h.time}</td>
                    <td className={`px-5 py-3.5 text-right font-mono font-600 ${h.amount < 0 ? 'text-rose-500' : 'text-emerald-600'}`}>
                      {h.amount > 0 ? '+' : ''}{h.amount.toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="flex items-center justify-center gap-1 border-t border-ink-100 py-3 text-[13px] font-600 text-blue-500 hover:underline">
              查看全部记录 <IconArrowUpRight className="text-[13px]" />
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
