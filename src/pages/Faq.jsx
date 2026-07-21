import { useState } from 'react'
import Reveal from '../components/Reveal.jsx'
import Breadcrumb from '../components/Breadcrumb.jsx'
import { getFaqs } from '../content/faq.js'
import { useLocale } from '../i18n/LocaleContext.jsx'

export default function Faq() {
  const [open, setOpen] = useState(null)
  const { locale } = useLocale()
  const faqs = getFaqs(locale)
  const zh = locale === 'zh-CN'

  return (
    <div className="relative overflow-hidden">
      <Breadcrumb items={[{ label: 'FAQ' }]} />
      <section className="relative mx-auto max-w-3xl px-5 pt-8 pb-24 sm:px-8 sm:pt-10">
        <Reveal>
          <div className="text-center">
            <div className="font-mono text-[12px] font-600 uppercase tracking-[0.32em] text-blue-500">
              {zh ? '常见问题' : 'Frequently Asked Questions'}
            </div>
            <h1 className="mt-5 font-display text-[36px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[48px]">
              {zh ? '关于 Market Pilot 的常见问题' : 'Answers to common questions'}
            </h1>
            <p className="mx-auto mt-4 max-w-lg text-[15px] leading-relaxed text-ink-500">
              {zh ? '了解 Market Pilot 如何工作、数据来自哪里，以及为什么证据可追溯很重要。' : 'Everything you need to know about how Market Pilot works, where the data comes from, and why traceability matters.'}
            </p>
          </div>
        </Reveal>

        <div className="mt-12 space-y-3">
          {faqs.map((faq, i) => {
            const isOpen = open === i
            return (
              <Reveal key={faq.q} delay={i * 0.04}>
                <div className="rounded-2xl border border-ink-200 bg-surface transition-colors">
                  <button
                    id={`faq-question-${i}`}
                    type="button"
                    aria-expanded={isOpen}
                    aria-controls={`faq-answer-${i}`}
                    onClick={() => setOpen(isOpen ? null : i)}
                    className="flex w-full items-center justify-between gap-4 px-6 py-5 text-left"
                  >
                    <span className="text-[15px] font-600 text-ink-800">{faq.q}</span>
                    <span
                      aria-hidden="true"
                      className={`grid h-7 w-7 shrink-0 place-items-center rounded-full border border-ink-200 text-[14px] text-ink-400 transition-transform duration-200 ${
                        isOpen ? 'rotate-45' : ''
                      }`}
                    >
                      +
                    </span>
                  </button>
                  <div
                    id={`faq-answer-${i}`}
                    role="region"
                    aria-labelledby={`faq-question-${i}`}
                    aria-hidden={!isOpen}
                    className={`grid transition-[grid-template-rows,opacity] duration-200 ease-out ${
                      isOpen ? 'grid-rows-[1fr] opacity-100' : 'grid-rows-[0fr] opacity-0'
                    }`}
                  >
                    <div className="min-h-0 overflow-hidden">
                      <p className="px-6 pb-5 text-[14px] leading-relaxed text-ink-500">{faq.a}</p>
                    </div>
                  </div>
                </div>
              </Reveal>
            )
          })}
        </div>
      </section>
    </div>
  )
}
