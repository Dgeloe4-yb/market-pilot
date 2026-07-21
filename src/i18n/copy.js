const COPY = {
  nav: {
    tech: ['How it works', '技术原理'], solutions: ['Use cases', '适用场景'], blog: ['Blog', '博客'], faq: ['FAQ', '常见问题'],
    signIn: ['Sign in', '登录'], openMenu: ['Open menu', '打开菜单'], closeMenu: ['Close menu', '关闭菜单'],
  },
  home: {
    badge: ['Stop trusting perfect fake research', '拒绝完美的假调研'],
    title: ['Ask the market', '对话即洞察'],
    subtitle: ['Build respondent panels from real social voices, then turn them into research you can trace.', '用真实数据构造智能体 · 每个结论都能溯源对应的真实声音'],
    start: ['Start a research run', '开始您的研究'],
    placeholder: ['Example: What do REDnote users really think about Tesla?', '例如：我想看看小红书上，大家对特斯拉的真实反响……'],
    research: ['Research', '研究'], empty: ['Enter a research question first.', '请先输入你想研究的问题'],
    checking: ['Checking your sign-in status. One moment.', '正在确认登录状态，请稍候'],
    shortcut: ['to start. Sign-in is required for full runs.', '开始 · 完整研究需要登录'],
    try: ['Try a Tesla research brief', '试试这些调研主题（特斯拉）'], sources: ['Data sources', '数据来源'],
    pipeline: ['This run will use the real pipeline', '将经过以下真实流水线'],
    tech: ['See how it works', '深入了解技术原理'], useCases: ['Explore use cases', '探索适用场景'],
  },
  solutions: {
    crumb: ['Use cases', '适用场景'], title: ['The fastest way to understand it is to run one.', '看不如试，开始你的第一次调研吧！'],
    start: ['Start a research run', '开始你的研究'], tech: ['See how it stays grounded', '怎么做到可信？看技术原理'],
  },
  footer: {
    tagline: ['Build respondent panels from real social signals. Trace every insight back to evidence.', '从真实社交信号构建受访者面板，让每项洞察都能回到证据。'],
    product: ['Product', '产品'], useCases: ['Use Cases', '适用场景'], company: ['Company', '公司'],
    workspace: ['Research workspace', '研究工作台'], tech: ['How it works', '技术原理'], faq: ['FAQ', '常见问题'], blog: ['Blog', '博客'],
    campaign: ['Campaign testing', '营销活动测试'], consumer: ['Consumer insight', '消费者洞察'], concept: ['Concept testing', '概念测试'], pricing: ['Pricing research', '定价研究'],
    about: ['About', '关于'], security: ['Security', '安全'], contact: ['Contact', '联系'], soon: ['Soon', '即将推出'],
    copyright: ['© 2026 Market Pilot Lab. Real signals. Clear insight.', '© 2026 Market Pilot Lab. 真实信号，清晰洞察。'],
    privacy: ['Privacy', '隐私政策'], terms: ['Terms', '服务条款'], readiness: ['SOC 2 readiness in progress', 'SOC 2 准备工作进行中'],
  },
}

export function t(locale, key) {
  const value = key.split('.').reduce((node, part) => node?.[part], COPY)
  if (!Array.isArray(value)) throw new Error(`Missing translation: ${key}`)
  return String(locale).toLowerCase().startsWith('zh') ? value[1] : value[0]
}

export function isZh(locale) {
  return String(locale).toLowerCase().startsWith('zh')
}
