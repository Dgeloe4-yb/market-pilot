import { Link } from 'react-router-dom'
import { getArticles } from '../content/blog/index.js'
import Reveal from '../components/Reveal.jsx'
import Breadcrumb from '../components/Breadcrumb.jsx'
import { useLocale } from '../i18n/LocaleContext.jsx'

export default function Blog() {
  const { locale } = useLocale()
  const zh = locale === 'zh-CN'
  const sorted = [...getArticles(locale)].sort((a, b) => b.date.localeCompare(a.date))

  return (
    <div className="relative overflow-hidden">
      <Breadcrumb items={[{ label: 'Blog' }]} />
      <section className="relative mx-auto max-w-4xl px-5 pt-8 pb-24 sm:px-8 sm:pt-10">
        <Reveal>
          <div className="text-center">
            <div className="font-mono text-[12px] font-600 uppercase tracking-[0.32em] text-blue-500">
              {zh ? '研究博客' : 'Blog'}
            </div>
            <h1 className="mt-5 font-display text-[36px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[48px]">
              {zh ? '关于 AI 市场研究的判断与方法' : 'Insights on AI-powered market research'}
            </h1>
            <p className="mx-auto mt-4 max-w-lg text-[15px] leading-relaxed text-ink-500">
              {zh ? '深入理解合成受访者、社交聆听与证据驱动的消费者研究。' : 'In-depth guides, comparisons, and analysis on synthetic respondents, social listening, and evidence-based consumer research.'}
            </p>
          </div>
        </Reveal>

        <div className="mt-14 grid gap-6 sm:grid-cols-2">
          {sorted.map((article, i) => (
            <Reveal key={article.slug} delay={i * 0.06}>
              <Link
                to={`${zh ? '/zh' : ''}/blog/${article.slug}`}
                className="group block rounded-2xl border border-ink-200 bg-surface p-6 transition-colors hover:border-blue-300"
              >
                <div className="text-[11px] font-600 uppercase tracking-[0.16em] text-blue-500">
                  {article.category}
                </div>
                <h2 className="mt-2 font-display text-[18px] font-700 leading-snug text-ink-900 group-hover:text-blue-500">
                  {article.title}
                </h2>
                <p className="mt-2 text-[14px] leading-relaxed text-ink-500 line-clamp-2">
                  {article.description}
                </p>
                <div className="mt-4 text-[12px] text-ink-400">
                  <time dateTime={article.date}>{article.date}</time>
                </div>
              </Link>
            </Reveal>
          ))}
        </div>
      </section>
    </div>
  )
}
