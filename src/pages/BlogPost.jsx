import { useParams, Link } from 'react-router-dom'
import { getArticle, getAllSlugs } from '../content/blog/index.js'
import Seo from '../components/Seo.jsx'
import Breadcrumb from '../components/Breadcrumb.jsx'
import { useLocale } from '../i18n/LocaleContext.jsx'
import ChineseArticle from '../content/blog/ChineseArticle.jsx'

export function getStaticPaths() {
  return getAllSlugs().map(s => 'blog/' + s)
}

export default function BlogPost() {
  const { slug } = useParams()
  const { locale } = useLocale()
  const zh = locale === 'zh-CN'
  const article = getArticle(slug, locale)

  if (!article) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center">
        <div className="text-center">
          <h1 className="font-display text-[24px] font-800 text-ink-900">{zh ? '文章不存在' : 'Article not found'}</h1>
          <p className="mt-2 text-ink-500">{zh ? '您查找的文章不存在。' : 'The article you are looking for does not exist.'}</p>
          <Link to={zh ? '/zh/blog' : '/blog'} className="mt-4 inline-block text-blue-500 hover:text-blue-400">{zh ? '返回博客' : 'Back to blog'}</Link>
        </div>
      </div>
    )
  }

  const ArticleComponent = zh ? ChineseArticle : article.component
  const seoTitle = article.seoTitle || article.title
  const seoDescription = article.seoDescription || article.description
  const schema = {
    '@context': 'https://schema.org',
    '@type': 'BlogPosting',
    inLanguage: locale,
    headline: article.title,
    description: seoDescription,
    datePublished: article.date,
    dateModified: article.dateModified,
    author: { '@type': 'Organization', name: article.author.name, url: article.author.url },
    publisher: { '@type': 'Organization', name: 'Market Pilot', url: 'https://marketpilot.worldon.ai/', logo: { '@type': 'ImageObject', url: 'https://marketpilot.worldon.ai/market-pilot-logo.svg' } },
    image: `https://marketpilot.worldon.ai${article.ogImage}`,
    mainEntityOfPage: `https://marketpilot.worldon.ai${zh ? '/zh' : ''}/blog/${article.slug}`,
    citation: article.sources.map(source => source.url),
  }

  return (
    <div className="relative overflow-hidden">
      <Seo
        title={seoTitle}
        description={seoDescription}
        keywords={article.keywords}
        canonical={`https://marketpilot.worldon.ai${zh ? '/zh' : ''}/blog/${article.slug}`}
        ogType="article"
        ogImage={`https://marketpilot.worldon.ai${article.ogImage}`}
        lang={locale}
        schema={{ '@context': 'https://schema.org', '@graph': [schema, { '@type': 'BreadcrumbList', itemListElement: [{ '@type': 'ListItem', position: 1, name: 'Home', item: 'https://marketpilot.worldon.ai/' }, { '@type': 'ListItem', position: 2, name: 'Blog', item: 'https://marketpilot.worldon.ai/blog' }, { '@type': 'ListItem', position: 3, name: article.title }] }] }}
      />
      <Breadcrumb items={[{ label: 'Blog', to: zh ? '/zh/blog' : '/blog' }, { label: article.title }]} />
      <div className="mx-auto max-w-3xl px-5 pt-8 pb-24 sm:px-8 sm:pt-10">
        <ArticleComponent article={article} />
        <aside className="mt-12 border-t border-ink-200 pt-8" aria-labelledby="article-sources">
          <h2 id="article-sources" className="font-display text-[22px] font-700 text-ink-900">{zh ? '参考来源' : 'Sources'}</h2>
          <p className="mt-2 text-[13px] leading-relaxed text-ink-400">
            {zh ? '本文事实与研究方法所依据的主要权威来源。' : 'Primary and authoritative references used for factual and methodological claims in this article.'}
          </p>
          <ol className="mt-4 space-y-3 pl-5 text-[14px] leading-relaxed text-ink-500">
            {article.sources.map(source => (
              <li key={source.url}>
                <a
                  href={source.url}
                  data-article-source="true"
                  className="text-blue-500 underline decoration-blue-400/35 underline-offset-4 hover:text-blue-400"
                >
                  {source.title}
                </a>
                <span className="text-ink-400"> — {source.publisher}</span>
              </li>
            ))}
          </ol>
        </aside>
      </div>
    </div>
  )
}
