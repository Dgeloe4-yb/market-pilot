import { useEffect, useState } from 'react'

// 6 位验证码输入 + 60s 倒计时重发。受控:value/onChange;onResend 返回 Promise。
export default function CodeInput({ value, onChange, onResend, onError, cooldown = 60 }) {
  const [left, setLeft] = useState(cooldown)
  const [sending, setSending] = useState(false)

  useEffect(() => {
    if (left <= 0) return
    const t = setTimeout(() => setLeft((s) => s - 1), 1000)
    return () => clearTimeout(t)
  }, [left])

  async function resend() {
    if (left > 0 || sending) return
    setSending(true)
    try { await onResend(); setLeft(cooldown) }
    catch (e) { if (onError) onError(e.message) }
    finally { setSending(false) }
  }

  return (
    <div className="space-y-2">
      <input
        inputMode="numeric" maxLength={6} required placeholder="6 位验证码" value={value}
        onChange={(e) => onChange(e.target.value.replace(/\D/g, '').slice(0, 6))}
        className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] tracking-[0.4em] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
      <button type="button" onClick={resend} disabled={left > 0 || sending}
        className="text-[13px] text-blue-600 hover:underline disabled:text-ink-400 disabled:no-underline">
        {left > 0 ? `${left}s 后可重发` : (sending ? '发送中…' : '重新发送验证码')}
      </button>
    </div>
  )
}
