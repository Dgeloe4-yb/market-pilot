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
import { getAllSlugs, default as articles } from './content/blog/index.js'
import { FAQS } from './content/faq.js'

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

function buildBreadcrumbSchema(pathname) {
  if (pathname === '/') return null
  const parts = pathname.split('/').filter(Boolean)
  const items = [
    { '@type': 'ListItem', position: 1, name: 'Home', item: SITE_URL + '/' },
  ]
  let path = ''
  parts.forEach((part, i) => {
    path += '/' + part
    items.push({
      '@type': 'ListItem',
      position: i + 2,
      name: BREADCRUMB_NAMES[path] || part.charAt(0).toUpperCase() + part.slice(1),
      item: SITE_URL + path,
    })
  })
  return { '@type': 'BreadcrumbList', itemListElement: items }
}

function buildHomeSchema(conf) {
  const organizationId = `${SITE_URL}/#organization`
  const websiteId = `${SITE_URL}/#website`

  return {
    '@context': 'https://schema.org',
    '@graph': [
      {
        '@type': 'Organization',
        '@id': organizationId,
        name: 'Market Pilot',
        url: `${SITE_URL}/`,
        logo: `${SITE_URL}/market-pilot-logo.svg`,
        contactPoint: {
          '@type': 'ContactPoint',
          email: 'contact@renlab.ai',
          contactType: 'customer support',
          availableLanguage: ['English', 'Chinese'],
        },
        sameAs: ['https://github.com/renlab'],
      },
      {
        '@type': 'WebSite',
        '@id': websiteId,
        name: 'Market Pilot',
        url: `${SITE_URL}/`,
        publisher: { '@id': organizationId },
        inLanguage: 'en',
      },
      {
        '@type': 'WebPage',
        '@id': `${SITE_URL}/#webpage`,
        name: conf.title,
        description: conf.description,
        url: `${SITE_URL}/`,
        isPartOf: { '@id': websiteId },
        about: { '@id': organizationId },
        inLanguage: conf.lang || 'en',
      },
    ],
  }
}

function buildBlogSchema() {
  const breadcrumb = {
    '@type': 'BreadcrumbList',
    itemListElement: [
      { '@type': 'ListItem', position: 1, name: 'Home', item: SITE_URL + '/' },
      { '@type': 'ListItem', position: 2, name: 'Blog', item: SITE_URL + '/blog' },
    ],
  }
  const blog = {
    '@type': 'Blog',
    name: 'Market Pilot Blog',
    description: 'In-depth guides, comparisons, and analysis on AI-powered market research — synthetic respondents, social listening, and evidence-based consumer research.',
    url: SITE_URL + '/blog',
    inLanguage: 'en',
    blogPost: articles.map(a => ({
      '@type': 'BlogPosting',
      headline: a.title,
      description: a.description,
      datePublished: a.date,
      dateModified: a.dateModified,
      url: SITE_URL + '/blog/' + a.slug,
      inLanguage: 'en',
      image: SITE_URL + a.ogImage,
      author: { '@type': 'Organization', name: a.author.name, url: a.author.url },
    })),
  }
  const webPage = {
    '@type': 'WebPage',
    name: 'Market Pilot Blog | AI Market Research Insights',
    url: SITE_URL + '/blog',
    inLanguage: 'en',
  }
  return {
    '@context': 'https://schema.org',
    '@graph': [breadcrumb, blog, webPage],
  }
}

function buildFaqSchema(conf) {
  return {
    '@context': 'https://schema.org',
    '@graph': [
      buildBreadcrumbSchema('/faq'),
      {
        '@type': 'FAQPage',
        name: conf.title,
        description: conf.description,
        url: SITE_URL + '/faq',
        inLanguage: conf.lang || 'en',
        mainEntity: FAQS.map(faq => ({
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

function RouteSeo() {
  const { pathname } = useLocation()
  if (pathname.startsWith('/report/')) {
    return <Seo title="Research report | Market Pilot" noindex />
  }
  const conf = ROUTE_SEO[pathname]
  if (!conf) return null

  let schema
  if (pathname === '/') {
    schema = buildHomeSchema(conf)
  } else if (pathname === '/faq') {
    schema = buildFaqSchema(conf)
  } else if (pathname === '/blog') {
    schema = buildBlogSchema()
  } else {
    const breadcrumb = buildBreadcrumbSchema(pathname)
    schema = breadcrumb ? {
      '@context': 'https://schema.org',
      '@graph': [
        breadcrumb,
        { '@type': 'WebPage', name: conf.title, url: SITE_URL + pathname, inLanguage: conf.lang || 'en' },
      ],
    } : undefined
  }
  return <Seo {...conf} schema={schema} canonical={SITE_URL + pathname} rss={pathname === '/blog' ? `${SITE_URL}/blog/rss.xml` : undefined} />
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
      // unknown paths (incl. removed /pricing) → 404 page
      { path: '404', element: <SiteLayout><NotFound /></SiteLayout> },
      { path: '*', element: <SiteLayout><NotFound /></SiteLayout> },
    ],
  },
]
