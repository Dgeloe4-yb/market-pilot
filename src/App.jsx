import { useLocation, Outlet } from 'react-router-dom'
import { useEffect } from 'react'
import { AuthProvider } from './auth/AuthContext.jsx'
import { LocaleProvider } from './i18n/LocaleContext.jsx'
import NavBar from './components/NavBar.jsx'
import Footer from './components/Footer.jsx'
import Home from './pages/Home.jsx'
import Login from './pages/Login.jsx'
import Register from './pages/Register.jsx'
import Forgot from './pages/Forgot.jsx'
import Faq from './pages/Faq.jsx'
import NotFound from './pages/NotFound.jsx'
import Privacy from './pages/Privacy.jsx'
import Terms from './pages/Terms.jsx'
import Blog from './pages/Blog.jsx'
import BlogPost from './pages/BlogPost.jsx'
import RequireAuth from './components/RequireAuth.jsx'
import DotField from './components/DotField.jsx'
import ContactFloat from './components/ContactFloat.jsx'
import Seo from './components/Seo.jsx'
import { getAllSlugs, getArticles } from './content/blog/index.js'
import { getFaqs } from './content/faq.js'

function SiteLayout({ children }) {
  return (
    <div className="relative flex min-h-full flex-col">
      {/* 全站统一点阵背景(1:1 复刻 React Bits DotField,Digital Blue) */}
      <div className="pointer-events-none fixed inset-0 z-0">
        <DotField className="h-full w-full" />
      </div>
      <div className="relative z-10 flex min-h-full flex-col">
        <NavBar />
        <main className="flex-1">{children}</main>
        <Footer />
      </div>
      <ContactFloat />
    </div>
  )
}

function ScrollTop() {
  const { pathname } = useLocation()
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [pathname])
  return null
}

const SITE_URL = 'https://marketpilot.worldon.ai'

const BREADCRUMB_NAMES = {
  '/solutions': 'Solutions',
  '/tech': 'How It Works',
  '/faq': 'FAQ',
}
const BREADCRUMB_NAMES_ZH = { '/solutions': '使用场景', '/tech': '技术原理', '/faq': '常见问题', '/blog': '博客', '/privacy': '隐私政策', '/terms': '服务条款' }

function buildBreadcrumbSchema(pathname, locale = 'en') {
  if (pathname === '/') return null
  const zh = locale === 'zh-CN'
  const names = zh ? BREADCRUMB_NAMES_ZH : BREADCRUMB_NAMES
  const prefix = zh ? '/zh' : ''
  const parts = pathname.split('/').filter(Boolean)
  const items = [
    { '@type': 'ListItem', position: 1, name: zh ? '首页' : 'Home', item: SITE_URL + (zh ? '/zh' : '/') },
  ]
  let path = ''
  parts.forEach((part, i) => {
    path += '/' + part
    items.push({
      '@type': 'ListItem',
      position: i + 2,
      name: names[path] || part.charAt(0).toUpperCase() + part.slice(1),
      item: SITE_URL + prefix + path,
    })
  })
  return { '@type': 'BreadcrumbList', itemListElement: items }
}

function buildHomeSchema(conf, locale = 'en') {
  const zh = locale === 'zh-CN'
  const homeUrl = `${SITE_URL}${zh ? '/zh' : '/'}`
  const organizationId = `${SITE_URL}/#organization`
  const websiteId = `${SITE_URL}/#website`

  return {
    '@context': 'https://schema.org',
    '@graph': [
      {
        '@type': 'Organization',
        '@id': organizationId,
        name: 'Market Pilot',
        url: homeUrl,
        logo: `${SITE_URL}/market-pilot-logo.svg`,
        contactPoint: {
          '@type': 'ContactPoint',
          email: 'contact@renlab.ai',
          contactType: 'customer support',
          availableLanguage: ['English', 'Chinese'],
        },
        sameAs: ['https://github.com/Dgeloe4-yb'],
      },
      {
        '@type': 'WebSite',
        '@id': websiteId,
        name: 'Market Pilot',
        url: homeUrl,
        publisher: { '@id': organizationId },
        inLanguage: locale,
      },
      {
        '@type': 'WebPage',
        '@id': `${homeUrl}#webpage`,
        name: conf.title,
        description: conf.description,
        url: homeUrl,
        isPartOf: { '@id': websiteId },
        about: { '@id': organizationId },
        inLanguage: conf.lang || 'en',
      },
    ],
  }
}

function buildBlogSchema(locale = 'en') {
  const zh = locale === 'zh-CN'
  const prefix = zh ? '/zh' : ''
  const articles = getArticles(locale)
  const breadcrumb = {
    '@type': 'BreadcrumbList',
    itemListElement: [
      { '@type': 'ListItem', position: 1, name: zh ? '首页' : 'Home', item: SITE_URL + (zh ? '/zh' : '/') },
      { '@type': 'ListItem', position: 2, name: zh ? '博客' : 'Blog', item: SITE_URL + prefix + '/blog' },
    ],
  }
  const blog = {
    '@type': 'Blog',
    name: zh ? 'Market Pilot 研究博客' : 'Market Pilot Blog',
    description: zh ? '关于合成受访者、社交聆听与证据驱动市场研究的深入文章。' : 'In-depth guides, comparisons, and analysis on AI-powered market research — synthetic respondents, social listening, and evidence-based consumer research.',
    url: SITE_URL + prefix + '/blog',
    inLanguage: locale,
    blogPost: articles.map(a => ({
      '@type': 'BlogPosting',
      headline: a.title,
      description: a.description,
      datePublished: a.date,
      dateModified: a.dateModified,
      url: SITE_URL + prefix + '/blog/' + a.slug,
      inLanguage: locale,
      image: SITE_URL + a.ogImage,
      author: { '@type': 'Organization', name: a.author.name, url: a.author.url },
    })),
  }
  const webPage = {
    '@type': 'WebPage',
    name: zh ? 'Market Pilot 博客 | AI 市场研究洞察' : 'Market Pilot Blog | AI Market Research Insights',
    url: SITE_URL + prefix + '/blog',
    inLanguage: locale,
  }
  return {
    '@context': 'https://schema.org',
    '@graph': [breadcrumb, blog, webPage],
  }
}

function buildFaqSchema(conf, locale = 'en') {
  const zh = locale === 'zh-CN'
  return {
    '@context': 'https://schema.org',
    '@graph': [
      buildBreadcrumbSchema('/faq', locale),
      {
        '@type': 'FAQPage',
        name: conf.title,
        description: conf.description,
        url: SITE_URL + (zh ? '/zh' : '') + '/faq',
        inLanguage: locale,
        mainEntity: getFaqs(locale).map(faq => ({
          '@type': 'Question',
          name: faq.q,
          acceptedAnswer: {
            '@type': 'Answer',
            text: faq.a,
          },
        })),
      },
    ],
  }
}

const ROUTE_SEO = {
  '/': {
    title: 'Market Pilot | Evidence-Traceable AI Market Research',
    description: 'Build respondent panels from real social media data and use AI to answer market research questions. Every insight links back to source evidence; unsupported claims are marked NA.',
    keywords: 'AI market research, evidence-traceable research, social media analysis, consumer insights, synthetic respondents, market research platform',
  },
  '/solutions': {
    title: 'AI Market Research Use Cases | Market Pilot',
    description: 'Explore how Market Pilot supports brand perception, product feedback, purchase intent, pricing, and other research using public data from 20+ social platforms.',
    keywords: 'market research use cases, brand perception analysis, product feedback research, purchase intent, AI consumer insights, social media research',
  },
  '/tech': {
    title: 'How Market Pilot Works | Evidence-Traceable AI Research',
    description: 'See how Market Pilot turns real social data into respondent panels with evidence ledgers, governed pipelines, privacy controls, and strict NA discipline.',
    keywords: 'evidence-traceable AI, synthetic respondents, AI research methodology, social data analysis, research evidence ledger, trustworthy AI research',
  },
  '/faq': {
    title: 'Market Pilot FAQ | AI Market Research Questions',
    description: 'Find answers about Market Pilot data sources, AI accuracy, privacy, pricing, supported research questions, and evidence traceability.',
    keywords: 'Market Pilot FAQ, AI market research questions, research data privacy, AI research accuracy, evidence traceability',
  },
  '/blog': {
    title: 'Market Pilot Blog | AI Market Research Insights',
    description: 'Read in-depth guides, tool comparisons, and analysis on synthetic respondents, social listening, and evidence-traceable AI market research.',
    lang: 'en',
  },
  '/login': { title: 'Sign in | Market Pilot', noindex: true },
  '/register': { title: 'Create account | Market Pilot', noindex: true },
  '/forgot': { title: 'Reset password | Market Pilot', noindex: true },
  '/research': { title: 'Research workspace | Market Pilot', noindex: true },
  '/account': { title: 'Account | Market Pilot', noindex: true },
  '/settings': { title: 'Settings | Market Pilot', noindex: true },
}

const ROUTE_SEO_ZH = {
  '/': { title: 'Market Pilot | 证据可追溯的 AI 市场研究', description: '基于真实公开社交数据构建受访者面板，让每项洞察回到来源证据；证据不足时明确标记 NA。', keywords: 'AI市场研究,可追溯研究,消费者洞察,合成受访者' },
  '/solutions': { title: 'AI 市场研究使用场景 | Market Pilot', description: '探索品牌认知、产品反馈、购买意向、定价和营销活动研究场景。', keywords: '市场研究场景,品牌认知,产品反馈,购买意向' },
  '/tech': { title: 'Market Pilot 如何工作 | 证据可追溯 AI 研究', description: '了解真实社交数据如何经过治理、脱敏、受访者匹配与证据聚合生成研究报告。', keywords: '可追溯AI,合成受访者,研究证据链' },
  '/faq': { title: 'Market Pilot 常见问题 | AI 市场研究', description: '了解数据来源、准确度、隐私、研究范围和证据追溯。', keywords: 'Market Pilot常见问题,AI研究准确度,数据隐私' },
  '/blog': { title: 'Market Pilot 博客 | AI 市场研究洞察', description: '阅读合成受访者、社交聆听和证据驱动 AI 市场研究文章。' },
}

function RouteSeo() {
  const { pathname } = useLocation()
  if (pathname.startsWith('/report/')) {
    return <Seo title="Research report | Market Pilot" noindex />
  }
  const zh = pathname === '/zh' || pathname.startsWith('/zh/')
  const routePath = zh ? (pathname === '/zh' ? '/' : pathname.slice(3)) : pathname
  const locale = zh ? 'zh-CN' : 'en'
  const conf = (zh ? ROUTE_SEO_ZH : ROUTE_SEO)[routePath]
  if (!conf) return null

  let schema
  if (routePath === '/') {
    schema = buildHomeSchema({ ...conf, lang: locale }, locale)
  } else if (routePath === '/faq') {
    schema = buildFaqSchema({ ...conf, lang: locale }, locale)
  } else if (routePath === '/blog') {
    schema = buildBlogSchema(locale)
  } else {
    const breadcrumb = buildBreadcrumbSchema(routePath, locale)
    schema = breadcrumb ? {
      '@context': 'https://schema.org',
      '@graph': [
        breadcrumb,
        { '@type': 'WebPage', name: conf.title, url: SITE_URL + pathname, inLanguage: locale },
      ],
    } : undefined
  }
  return <Seo {...conf} lang={locale} schema={schema} canonical={SITE_URL + pathname} rss={routePath === '/blog' ? `${SITE_URL}${zh ? '/zh' : ''}/blog/rss.xml` : undefined} />
}

/**
 * 根布局 — 包裹全局 Provider（AuthProvider）和
 * 全局副作用组件（ScrollTop + RouteSeo）。
 * 在 SSG 模式下由 vite-react-ssg 的数据路由渲染，子路由通过 <Outlet /> 呈现。
 */
function RootLayout() {
  return (
    <AuthProvider><LocaleProvider>
      <ScrollTop />
      <RouteSeo />
      <Outlet />
    </LocaleProvider></AuthProvider>
  )
}

/**
 * 路由配置 — vite-react-ssg 的 RouteRecord[] 格式。
 * 公开页面（/, /solutions, /tech, /faq）会被 SSG 预渲染为静态 HTML。
 * 私密页面（需登录）不预渲染，由客户端按需处理。
 */
export const routes = [
  {
    path: '/',
    element: <RootLayout />,
    children: [
      { index: true, element: <SiteLayout><Home /></SiteLayout> },
      {
        path: 'solutions',
        lazy: async () => {
          const { default: SolutionsPage } = await import('./pages/Solutions.jsx')
          return { element: <SiteLayout><SolutionsPage /></SiteLayout> }
        },
      },
      {
        path: 'tech',
        lazy: async () => {
          const { default: TechPage } = await import('./pages/Tech.jsx')
          return { element: <SiteLayout><TechPage /></SiteLayout> }
        },
      },
      { path: 'faq', element: <SiteLayout><Faq /></SiteLayout> },
      { path: 'blog', element: <SiteLayout><Blog /></SiteLayout> },
      { path: 'blog/:slug', element: <SiteLayout><BlogPost /></SiteLayout>, getStaticPaths: () => getAllSlugs().map(s => 'blog/' + s) },
      {
        path: 'account',
        lazy: async () => {
          const { default: AccountPage } = await import('./pages/Account.jsx')
          return { element: <RequireAuth><SiteLayout><AccountPage /></SiteLayout></RequireAuth> }
        },
      },
      {
        path: 'settings',
        lazy: async () => {
          const { default: SettingsPage } = await import('./pages/Settings.jsx')
          return { element: <RequireAuth><SiteLayout><SettingsPage /></SiteLayout></RequireAuth> }
        },
      },
      // Research workbench owns the whole viewport
      {
        path: 'research',
        lazy: async () => {
          const { default: ResearchPage } = await import('./pages/Research.jsx')
          return { element: <RequireAuth><ResearchPage /></RequireAuth> }
        },
      },
      // 历史报告 1:1 回放，复用 Research 的回放模式，同样占满视口
      {
        path: 'report/:id',
        lazy: async () => {
          const { default: ReportViewPage } = await import('./pages/ReportView.jsx')
          return { element: <RequireAuth><ReportViewPage /></RequireAuth> }
        },
      },
      { path: 'login', element: <Login /> },
      { path: 'register', element: <Register /> },
      { path: 'forgot', element: <Forgot /> },
      { path: 'privacy', element: <SiteLayout><Privacy /></SiteLayout> },
      { path: 'terms', element: <SiteLayout><Terms /></SiteLayout> },
      { path: 'zh', element: <SiteLayout><Home /></SiteLayout> },
      {
        path: 'zh/solutions',
        lazy: async () => {
          const { default: SolutionsPage } = await import('./pages/Solutions.jsx')
          return { element: <SiteLayout><SolutionsPage /></SiteLayout> }
        },
      },
      {
        path: 'zh/tech',
        lazy: async () => {
          const { default: TechPage } = await import('./pages/Tech.jsx')
          return { element: <SiteLayout><TechPage /></SiteLayout> }
        },
      },
      { path: 'zh/faq', element: <SiteLayout><Faq /></SiteLayout> },
      { path: 'zh/blog', element: <SiteLayout><Blog /></SiteLayout> },
      { path: 'zh/blog/:slug', element: <SiteLayout><BlogPost /></SiteLayout>, getStaticPaths: () => getAllSlugs().map(s => 'zh/blog/' + s) },
      { path: 'zh/privacy', element: <SiteLayout><Privacy /></SiteLayout> },
      { path: 'zh/terms', element: <SiteLayout><Terms /></SiteLayout> },
      { path: 'zh/404', element: <SiteLayout><NotFound /></SiteLayout> },
      // unknown paths (incl. removed /pricing) → 404 page
      { path: '404', element: <SiteLayout><NotFound /></SiteLayout> },
      { path: 'zh/*', element: <SiteLayout><NotFound /></SiteLayout> },
      { path: '*', element: <SiteLayout><NotFound /></SiteLayout> },
    ],
  },
]
