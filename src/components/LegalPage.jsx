import Seo from './Seo.jsx'
import Breadcrumb from './Breadcrumb.jsx'
import { useLocale } from '../i18n/LocaleContext.jsx'
import { LEGAL_CONTENT } from '../content/legal.js'

export default function LegalPage({ page }) {
  const { locale } = useLocale()
  const zh = locale === 'zh-CN'
  const content = LEGAL_CONTENT[locale][page]
  const path = page === 'privacy' ? 'privacy' : 'terms'
  const description = page === 'privacy'
    ? (zh ? 'Market Pilot 隐私政策：我们如何收集、使用和保护您的数据。' : 'Market Pilot privacy policy — how we collect, use, and protect your data.')
    : (zh ? 'Market Pilot 服务条款：使用 AI 市场研究平台时适用的规则。' : 'Market Pilot terms of service — rules for using our AI market research platform.')
  return (
    <div className="relative overflow-hidden">
      <Seo title={`${content.title} · Market Pilot`} description={description}
        canonical={`https://marketpilot.worldon.ai${zh ? '/zh' : ''}/${path}`} lang={locale} />
      <Breadcrumb items={[{ label: content.title }]} />
      <section className="mx-auto max-w-3xl px-5 pt-8 pb-24 sm:px-8 sm:pt-10">
        <h1 className="font-display text-[32px] font-800 tracking-tight text-ink-900 sm:text-[40px]">{content.title}</h1>
        <p className="mt-4 text-[15px] leading-relaxed text-ink-500">{content.intro}</p>
        {content.sections.map(section => (
          <section key={section.title}>
            <h2 className="mt-10 font-display text-[20px] font-700 text-ink-900">{section.title}</h2>
            {section.body && <p className="mt-3 text-[15px] leading-relaxed text-ink-500">{section.body}</p>}
            {section.items && <ul className="mt-3 space-y-2 pl-5 text-[15px] leading-relaxed text-ink-500">{section.items.map(item => <li key={item}>{item}</li>)}</ul>}
          </section>
        ))}
        <p className="mt-10 text-[13px] text-ink-400">{content.updated}</p>
      </section>
    </div>
  )
}
