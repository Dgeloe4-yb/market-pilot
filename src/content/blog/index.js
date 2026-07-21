import AiMarketResearchGuide from './articles/ai-market-research-guide.jsx'
import AiMarketResearchTools from './articles/ai-research-tools-compared.jsx'
import SyntheticPersonasGuide from './articles/synthetic-personas-guide.jsx'
import SocialListeningGuide from './articles/social-listening-guide.jsx'
import AiHallucinationResearch from './articles/ai-hallucination-research.jsx'
import blogReadingTimes from 'virtual:blog-reading-times'
import { ZH_ARTICLES } from './zh.js'

export const BLOG_AUTHOR = {
  name: 'Market Pilot Editorial Team',
  url: 'https://marketpilot.worldon.ai/',
}

const articles = [
  {
    slug: 'ai-market-research-guide',
    title: 'How AI Market Research Works in 2026',
    description: 'See how AI market research combines social listening, respondent-model experiments, and evidence-backed analysis—and where human validation still matters.',
    seoTitle: 'How AI Market Research Works in 2026 | Market Pilot',
    seoDescription: 'See how AI market research uses social listening, respondent models, and evidence-backed analysis, including where human validation still matters.',
    date: '2026-06-15',
    dateModified: '2026-07-14',
    readTime: blogReadingTimes['ai-market-research-guide'],
    author: BLOG_AUTHOR,
    category: 'AI Market Research',
    keywords: 'AI market research, artificial intelligence market research, AI consumer insights, generative AI research, market research tools 2026',
    image: '/og-image.png',
    ogImage: '/blog-og/ai-market-research-guide.png',
    sources: [
      {
        title: 'Response rates in telephone surveys have resumed their decline',
        publisher: 'Pew Research Center',
        url: 'https://www.pewresearch.org/short-reads/2019/02/27/response-rates-in-telephone-surveys-have-resumed-their-decline/',
      },
      {
        title: 'Artificial Intelligence Risk Management Framework: Generative Artificial Intelligence Profile',
        publisher: 'NIST',
        url: 'https://www.nist.gov/publications/artificial-intelligence-risk-management-framework-generative-artificial-intelligence',
      },
      {
        title: 'Responsible AI Integration in Survey Research',
        publisher: 'AAPOR',
        url: 'https://aapor.org/wp-content/uploads/2026/05/Responsible-AI-Integration-In-Survey-Research.pdf',
      },
      {
        title: 'When Can Digital Personas Reliably Approximate Human Survey Findings?',
        publisher: 'arXiv',
        url: 'https://arxiv.org/abs/2605.10659',
      },
    ],
    component: AiMarketResearchGuide,
  },
  {
    slug: 'ai-research-tools-compared',
    title: 'How to Choose an AI Market Research Tool in 2026',
    description: 'Compare the core use cases of Brandwatch, quantilope, GWI, Sprinklr, and emerging alternatives to choose a tool for your research workflow.',
    seoTitle: 'How to Choose an AI Market Research Tool | Market Pilot',
    seoDescription: 'Compare AI market research tools by use case, evidence model, workflow, and validation needs to narrow your shortlist in 2026.',
    date: '2026-06-20',
    dateModified: '2026-07-14',
    readTime: blogReadingTimes['ai-research-tools-compared'],
    author: BLOG_AUTHOR,
    category: 'AI Market Research',
    keywords: 'AI market research tools, Brandwatch alternatives, market research software comparison, AI social listening tools, consumer intelligence platforms',
    image: '/og-image.png',
    ogImage: '/blog-og/ai-research-tools-compared.png',
    sources: [
      {
        title: 'Consumer Research',
        publisher: 'Brandwatch',
        url: 'https://www.brandwatch.com/products/consumer-research/',
      },
      {
        title: 'Consumer Intelligence Platform',
        publisher: 'quantilope',
        url: 'https://www.quantilope.com/',
      },
      {
        title: 'GWI Core',
        publisher: 'GWI',
        url: 'https://www.gwi.com/core',
      },
      {
        title: 'AI-Powered Social Listening',
        publisher: 'Sprinklr',
        url: 'https://www.sprinklr.com/products/consumer-intelligence/social-listening/',
      },
    ],
    component: AiMarketResearchTools,
  },
  {
    slug: 'synthetic-personas-guide',
    title: 'Synthetic Personas in Research: Uses, Limits, and Validation',
    description: 'Learn where synthetic personas can support research, why performance varies by task, and when human validation remains essential.',
    seoTitle: 'Synthetic Personas for Research | Market Pilot',
    seoDescription: 'See how synthetic personas simulate research respondents, where they help, and when human validation still matters for focus-group work.',
    date: '2026-06-25',
    dateModified: '2026-07-14',
    readTime: blogReadingTimes['synthetic-personas-guide'],
    author: BLOG_AUTHOR,
    category: 'Synthetic Respondents',
    keywords: 'synthetic personas, AI focus groups, digital twins consumer research, synthetic respondents, virtual focus group alternative, AI simulated respondents',
    image: '/og-image.png',
    ogImage: '/blog-og/synthetic-personas-guide.png',
    sources: [
      {
        title: 'Responsible AI Integration in Survey Research',
        publisher: 'AAPOR',
        url: 'https://aapor.org/wp-content/uploads/2026/05/Responsible-AI-Integration-In-Survey-Research.pdf',
      },
      {
        title: 'When Can Digital Personas Reliably Approximate Human Survey Findings?',
        publisher: 'arXiv',
        url: 'https://arxiv.org/abs/2605.10659',
      },
      {
        title: 'Stochastic Parrots or Singing in Harmony?',
        publisher: 'arXiv',
        url: 'https://arxiv.org/abs/2603.00059',
      },
      {
        title: 'The potential existential threat of large language models to online survey research',
        publisher: 'PNAS',
        url: 'https://doi.org/10.1073/pnas.2518075122',
      },
    ],
    component: SyntheticPersonasGuide,
  },
  {
    slug: 'social-listening-guide',
    title: 'Social Media Listening for Market Research: Key Uses',
    description: 'See how market researchers use social listening to track themes, sentiment, and audience language across platforms—and where deeper validation is needed.',
    seoTitle: 'Social Media Listening for Market Research | Market Pilot',
    seoDescription: 'See how market researchers use social listening to track themes, sentiment, and audience language—and where deeper validation is needed.',
    date: '2026-07-01',
    dateModified: '2026-07-14',
    readTime: blogReadingTimes['social-listening-guide'],
    author: BLOG_AUTHOR,
    category: 'Social Listening',
    keywords: 'social media listening, social listening tools, social media sentiment analysis, Reddit market research, social media analytics, brand monitoring',
    image: '/og-image.png',
    ogImage: '/blog-og/social-listening-guide.png',
    sources: [
      {
        title: 'Consumer Research',
        publisher: 'Brandwatch',
        url: 'https://www.brandwatch.com/products/consumer-research/',
      },
      {
        title: 'AI-Powered Social Listening',
        publisher: 'Sprinklr',
        url: 'https://www.sprinklr.com/products/consumer-intelligence/social-listening/',
      },
      {
        title: 'GWI Core',
        publisher: 'GWI',
        url: 'https://www.gwi.com/core',
      },
    ],
    component: SocialListeningGuide,
  },
  {
    slug: 'ai-hallucination-research',
    title: 'AI Hallucination in Research: Why Traceability Matters',
    description: 'AI can generate confident-sounding research — but how much of it is real? Learn why evidence traceability is the key to trustworthy AI-powered market research and how to avoid hallucination risks.',
    seoTitle: 'AI Hallucination in Research | Market Pilot',
    seoDescription: 'Learn why traceable evidence matters in AI research and how to reduce hallucination risk in market insights.',
    date: '2026-07-05',
    dateModified: '2026-07-14',
    readTime: blogReadingTimes['ai-hallucination-research'],
    author: BLOG_AUTHOR,
    category: 'Research Quality',
    keywords: 'AI hallucination research, AI research reliability, evidence-based market research, data traceability, AI research accuracy, trustworthy AI insights',
    image: '/og-image.png',
    ogImage: '/blog-og/ai-hallucination-research.png',
    sources: [
      {
        title: 'Artificial Intelligence Risk Management Framework: Generative Artificial Intelligence Profile',
        publisher: 'NIST',
        url: 'https://www.nist.gov/publications/artificial-intelligence-risk-management-framework-generative-artificial-intelligence',
      },
      {
        title: 'Responsible AI Integration in Survey Research',
        publisher: 'AAPOR',
        url: 'https://aapor.org/wp-content/uploads/2026/05/Responsible-AI-Integration-In-Survey-Research.pdf',
      },
    ],
    component: AiHallucinationResearch,
  },
]

export default articles

export function getArticles(locale = 'en') {
  if (locale !== 'zh-CN') return articles
  return ZH_ARTICLES.map(zh => {
    const source = articles.find(article => article.slug === zh.slug)
    return { ...source, ...zh, readTime: `${source?.readTime || ''}`.replace(/min read/i, '分钟阅读') }
  })
}

export function getArticle(slug, locale = 'en') {
  return getArticles(locale).find(a => a.slug === slug)
}

export function getAllSlugs() {
  return articles.map(a => a.slug)
}
