import { Helmet } from 'react-helmet-async'

const SITE_URL = 'https://marketpilot.worldon.ai'

const OG_LOCALE_BY_LANGUAGE = {
  en: 'en_US',
  'en-US': 'en_US',
  'zh-CN': 'zh_CN',
}

function getOgLocale(lang) {
  return OG_LOCALE_BY_LANGUAGE[lang] || lang.replace('-', '_')
}

function alternateUrls(canonical) {
  if (!canonical?.startsWith(SITE_URL)) return null
  const path = canonical.slice(SITE_URL.length) || '/'
  const englishPath = path === '/zh' ? '/' : path.startsWith('/zh/') ? path.slice(3) : path
  const chinesePath = englishPath === '/' ? '/zh' : `/zh${englishPath}`
  return { en: `${SITE_URL}${englishPath}`, zh: `${SITE_URL}${chinesePath}` }
}

/**
 * 路由级 SEO 组件。
 * - title: 覆盖 index.html 默认 <title>
 * - description: 覆盖默认 meta description（同步到 og:description）
 * - noindex: 私密页/功能页设为 true，输出 noindex,nofollow
 * - canonical: 自定义 canonical URL（默认根据 pathname 拼接）
 * - schema: 页面级 JSON-LD 结构化数据对象（不含 <script> 标签）
 * - ogImage: 自定义 OG 分享图
 * - ogType: OG 内容类型，默认 'website'，博客文章设为 'article'
 */
export default function Seo({
  title,
  description,
  noindex = false,
  canonical,
  schema,
  ogImage,
  keywords,
  ogType = 'website',
  lang = 'en',
  rss,
}) {
  const robots = noindex ? 'noindex, nofollow' : 'index, follow'
  const ogLocale = getOgLocale(lang)
  const alternates = alternateUrls(canonical)

  return (
    <Helmet htmlAttributes={{ lang }}>
      <title>{title}</title>
      {description && <meta name="description" content={description} />}
      {keywords && <meta name="keywords" content={keywords} />}
      <meta name="robots" content={robots} />

      {canonical && <link rel="canonical" href={canonical} />}
      {alternates && <link rel="alternate" hrefLang="en" href={alternates.en} />}
      {alternates && <link rel="alternate" hrefLang="zh-CN" href={alternates.zh} />}
      {alternates && <link rel="alternate" hrefLang="x-default" href={alternates.en} />}

      {rss && <link rel="alternate" type="application/rss+xml" title="Market Pilot Blog RSS" href={rss} />}

      <meta property="og:type" content={ogType} />
      <meta property="og:locale" content={ogLocale} />
      <meta property="og:title" content={title} />
      {description && <meta property="og:description" content={description} />}
      <meta property="og:image" content={ogImage || `${SITE_URL}/og-image.png`} />
      {canonical && <meta property="og:url" content={canonical} />}

      <meta name="twitter:card" content="summary_large_image" />
      <meta name="twitter:title" content={title} />
      {description && <meta name="twitter:description" content={description} />}
      <meta name="twitter:image" content={ogImage || `${SITE_URL}/og-image.png`} />

      {schema && (
        <script type="application/ld+json">
          {JSON.stringify(schema)}
        </script>
      )}
    </Helmet>
  )
}
