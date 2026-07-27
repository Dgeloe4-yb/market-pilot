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
  research: {
    workspace: {
      title: ['Research workspace', '研究工作台'],
      subtitle: ['A persistent study built from traceable social evidence.', '基于可追溯社交证据的持久化研究。'],
      question: ['Research question', '研究问题'],
      back: ['Back to Home', '返回首页'],
    },
    preflight: {
      loading: ['Preparing a zero-cost research plan…', '正在准备零成本研究计划…'],
      error: ['The research plan could not be prepared.', '研究计划暂时无法准备。'],
      retry: ['Try again', '重试'],
    },
    source: {
      title: ['Confirm the evidence source', '确认研究来源'],
      confirm: ['The current preview only supports REDnote. Would you like to try it?', '目前体验版只支持小红书平台，想要试试吗？'],
      unclear: ['Please choose whether to continue with REDnote for this study.', '请确认本次研究是否继续使用小红书。'],
      accept: ['Continue with REDnote', '使用小红书继续'],
      decline: ['Not now', '暂不继续'],
      declined: ['Want more? Contact us — contact@renlab.ai', '想要更多，欢迎联系我们 — contact@renlab.ai'],
      adjusted: ['Adjusted to REDnote', '已调整为小红书'],
    },
    plan: {
      title: ['Confirm the research plan', '确认研究计划'],
      question: ['Core question', '核心问题'],
      audience: ['Target audience constraints', '目标人群硬条件'],
      audienceValue: ['Only constraints stated in the research question', '仅采用研究问题中明确写出的硬条件'],
      source: ['Evidence source', '研究来源'],
      personas: ['Required saved personas', '必须参与的个人库 Persona'],
      none: ['None selected', '未指定'],
      selectedCount: ['{count} selected', '已选择 {count} 个'],
      language: ['Report language', '报告语言'],
      confirm: ['Confirm and start', '确认并开始'],
      confirming: ['Starting the study…', '正在启动研究…'],
    },
    status: {
      queued: ['Study queued', '研究已排队'],
      collecting: ['Collecting source evidence', '正在采集来源证据'],
      screening: ['Screening usable signals', '正在筛选有效信号'],
      building_panel: ['Building the respondent panel', '正在构建受访者面板'],
      answering: ['Generating simulated persona responses', '正在生成人设模拟回答'],
      synthesizing: ['Synthesizing the report', '正在汇总研究报告'],
      report_ready: ['Report ready', '报告已完成'],
      cancel_requested: ['Cancellation requested', '已请求取消'],
      cancelled: ['Study cancelled', '研究已取消'],
      failed: ['Study could not be completed', '研究未能完成'],
    },
    progress: {
      answering: ['{count} simulated responses are ready for synthesis.', '已有 {count} 份人设模拟回答进入汇总。'],
      persistent: ['You can leave this page and return with this study link.', '你可以离开此页面，稍后通过当前研究链接继续查看。'],
    },
    process: {
      eyebrow: ['Live research', '实时研究'],
      title: ['Research process', '研究过程'],
      liveHint: ['Real progress is saved continuously. You can safely return later.', '真实进度会持续保存，你可以放心稍后返回。'],
      historyHint: ['This is the final process snapshot for this study.', '这是本次研究的最终过程快照。'],
      refined: ['data refined', '数据已校准'],
      updated: ['Updated {time}', '更新于 {time}'],
      connection: {
        connected: ['Live', '实时'],
        reconnecting: ['Reconnecting', '正在重连'],
        stale: ['Still processing', '仍在处理中'],
      },
      status: {
        waiting: ['Waiting', '等待中'],
        running: ['In progress', '进行中'],
        completed: ['Complete', '已完成'],
        limited: ['Limited', '数据有限'],
        failed: ['Stopped', '已停止'],
        cancelled: ['Cancelled', '已取消'],
      },
      steps: {
        understand_query: {
          title: ['Understand the question', '理解研究问题'],
          summary: ['Clarify the goal, audience, and evidence boundary.', '明确目标、人群与证据边界。'],
        },
        plan_research: {
          title: ['Plan the research', '制定研究计划'],
          summary: ['Translate the question into focused discovery directions.', '将问题拆解为聚焦的发现方向。'],
        },
        discover_content: {
          title: ['Discover relevant content', '发现相关内容'],
          summary: ['Find public discussions that may contain useful signals.', '寻找可能包含有效信号的公开讨论。'],
        },
        organize_evidence: {
          title: ['Organize evidence', '整理研究证据'],
          summary: ['Structure source material into traceable evidence.', '将来源内容整理为可追溯证据。'],
        },
        verify_respondents: {
          title: ['Verify respondents', '核验真实受访者'],
          summary: ['Keep only people supported by direct qualification evidence.', '仅保留有直接资格证据支持的人。'],
        },
        build_panel: {
          title: ['Build the panel', '构建受访者面板'],
          summary: ['Freeze the verified sample used by this study.', '冻结本次研究使用的已核验样本。'],
        },
        collect_viewpoints: {
          title: ['Collect viewpoints', '收集代表性观点'],
          summary: ['Generate evidence-grounded answers from the frozen panel.', '基于冻结面板生成有证据支撑的回答。'],
        },
        generate_report: {
          title: ['Generate the report', '生成研究报告'],
          summary: ['Synthesize findings, links, limitations, and actions.', '汇总发现、证据关联、局限与行动建议。'],
        },
      },
      metrics: {
        direction_count: ['Research directions', '研究方向'],
        content_count: ['Relevant posts', '相关帖子'],
        evidence_count: ['Evidence records', '证据记录'],
        candidate_count: ['People reviewed', '已审查人选'],
        accepted_count: ['Verified respondents', '有效受访者'],
        ambiguous_count: ['Needs more evidence', '证据待补充'],
        rejected_count: ['Not qualified', '未通过核验'],
        panel_actual: ['Panel members', '面板人数'],
        response_count: ['Viewpoints requested', '观点请求数'],
        response_success_count: ['Viewpoints completed', '已完成观点'],
        response_failure_count: ['Viewpoints unavailable', '未完成观点'],
        finding_count: ['Research findings', '研究发现'],
        finding_link_count: ['Evidence links', '证据关联'],
      },
      reasons: {
        target_reached: ['The sample target was reached.', '本次样本目标已达到。'],
        collection_limit_reached: ['Collection stopped at the configured run limit; the report uses the verified sample actually obtained.', '采集已到达本次运行上限；报告按实际获得的有效样本生成。'],
        time_limit_reached: ['Collection reached the allowed research time.', '采集已到达本次研究时限。'],
        available_evidence_exhausted: ['Available public evidence did not support more qualified respondents.', '现有公开证据不足以支持更多合格受访者。'],
        source_temporarily_unavailable: ['Some public sources were temporarily unavailable.', '部分公开来源暂时不可用。'],
        some_sources_unavailable: ['Some evidence could not be collected, so results may be limited.', '部分证据未能完成采集，因此结果可能有限。'],
        no_verified_respondents: ['No respondent had enough direct qualification evidence.', '没有受访者具备足够的直接资格证据。'],
        no_completed_viewpoints: ['No evidence-grounded viewpoint completed successfully.', '没有基于证据的观点成功完成。'],
        report_ready_sample_below_target: ['The report is complete, but the verified sample remains below the run target.', '报告已完成，但有效样本仍低于本次运行目标。'],
        research_step_failed: ['This research step could not be completed safely.', '该研究步骤未能安全完成。'],
        cancelled: ['The study was cancelled.', '本次研究已取消。'],
      },
    },
    action: {
      cancel: ['Cancel study', '取消研究'],
      viewReport: ['Open report', '打开报告'],
      retry: ['Try again', '重试'],
    },
    error: {
      title: ['Research unavailable', '研究暂不可用'],
      network_error: ['Check your connection and try again.', '请检查网络连接后重试。'],
      no_valid_persona: ['No valid personas matched this study.', '没有符合本次研究要求的有效 Persona。'],
      no_successful_response: ['No simulated responses completed successfully.', '本次研究没有成功完成的人设模拟回答。'],
      default: ['The study could not continue. Please try again.', '研究无法继续，请重试。'],
    },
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
