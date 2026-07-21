import { useEffect, useState } from 'react'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { isZh } from '../i18n/copy.js'

export default function CodeInput({ value, onChange, onResend, onError, cooldown = 60 }) {
  const { locale } = useLocale()
  const zh = isZh(locale)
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
        inputMode="numeric" maxLength={6} required placeholder={zh ? '6 位验证码' : '6-digit code'} value={value}
        onChange={(e) => onChange(e.target.value.replace(/\D/g, '').slice(0, 6))}
        className="w-full rounded-xl border border-ink-200 px-4 py-3 text-[14px] tracking-[0.4em] outline-none focus:border-blue-300 focus:ring-4 focus:ring-blue-50" />
      <button type="button" onClick={resend} disabled={left > 0 || sending}
        className="text-[13px] text-blue-600 hover:underline disabled:text-ink-400 disabled:no-underline">
        {left > 0 ? (zh ? `${left} 秒后可重发` : `Resend in ${left}s`) : (sending ? (zh ? '发送中…' : 'Sending...') : (zh ? '重新发送验证码' : 'Resend code'))}
      </button>
    </div>
  )
}
