export const LEGAL_CONTENT = {
  en: {
    privacy: {
      title: 'Privacy Policy', intro: 'Market Pilot is committed to protecting your privacy. This policy explains how we handle your data.', updated: 'Last updated: July 2026',
      sections: [
        { title: 'Data we collect', items: ['Research questions and prompts, stored to generate your reports.', 'Account information, including your email address and authentication details.', 'Anonymized product usage analytics used to improve the service.'] },
        { title: 'What we do NOT collect', items: ['Private messages, closed groups, or paywalled social content.', 'Unmasked personal identifiers from social posts.', 'Your reports are never used to train models and are accessible only to your account.'] },
        { title: 'Data retention and deletion', body: 'You can request deletion of your account and associated data. After a valid deletion request, research data and reports are permanently removed within 30 days.' },
        { title: 'Contact', body: 'For privacy inquiries, contact contact@renlab.ai.' },
      ],
    },
    terms: {
      title: 'Terms of Service', intro: 'By using Market Pilot, you agree to these terms. Please read them carefully.', updated: 'Last updated: July 2026',
      sections: [
        { title: 'Acceptable use', body: 'Use Market Pilot only for legitimate research. Do not use it for harassment, surveillance, unlawful activity, or activity that violates platform terms.' },
        { title: 'Research output', body: 'Reports are AI-assisted outputs based on public social data. Claims are designed to remain traceable, but important decisions should still be independently validated.' },
        { title: 'Intellectual property', body: 'You retain ownership of your questions and generated reports. Market Pilot retains ownership of the platform, algorithms, and respondent-panel infrastructure.' },
        { title: 'Limitation of liability', body: 'The service is provided as available. Market Pilot is not liable for decisions made from research outputs, service interruptions, or data loss to the extent permitted by law.' },
        { title: 'Changes to terms', body: 'We may update these terms. Continued use after an update constitutes acceptance. Questions can be sent to contact@renlab.ai.' },
      ],
    },
    notFound: { title: 'Page not found', description: 'The page may have been moved, renamed, or does not exist.', home: 'Back to home', blog: 'Read the blog' },
  },
  'zh-CN': {
    privacy: {
      title: '隐私政策', intro: 'Market Pilot 重视并保护您的隐私。本政策说明我们收集哪些数据、如何使用，以及如何保护这些数据。', updated: '最后更新：2026 年 7 月',
      sections: [
        { title: '我们收集的数据', items: ['研究问题和提示词：用于生成并保存您的研究报告。', '账户信息：包括邮箱地址和必要的身份验证信息。', '匿名化使用数据：用于了解产品运行情况并改进服务。'] },
        { title: '我们不会收集的数据', items: ['社交平台的私信、封闭群组或付费墙后的内容。', '报告不会保留未遮盖的社交账号、电话号码等个人标识。', '您的研究报告仅对您的账户可见，也不会用于训练模型。'] },
        { title: '数据保留与删除', body: '您可以申请删除账户及其关联数据。有效删除请求确认后，研究数据和报告会在 30 天内永久移除。' },
        { title: '联系我们', body: '如有隐私相关问题，请联系 contact@renlab.ai。' },
      ],
    },
    terms: {
      title: '服务条款', intro: '使用 Market Pilot 即表示您同意以下条款，请在使用前仔细阅读。', updated: '最后更新：2026 年 7 月',
      sections: [
        { title: '可接受的使用方式', body: 'Market Pilot 仅用于合法、正当的市场研究。不得用于骚扰、监控、违法活动，或违反相关平台服务条款的行为。' },
        { title: '研究输出', body: '报告是基于公开社交数据生成的 AI 辅助研究结果。系统尽力保留主张与证据的可追溯关系，但涉及重要业务决策时仍应进行独立验证。' },
        { title: '知识产权', body: '您保留研究问题及生成报告的权利；Market Pilot 保留平台、算法和受访者面板基础设施的相关权利。' },
        { title: '责任限制', body: '服务按可用状态提供。在法律允许的范围内，Market Pilot 不对基于研究输出作出的业务决策、服务中断或数据损失承担责任。' },
        { title: '条款变更', body: '我们可能不时更新本条款。更新后继续使用服务即视为接受新条款。如有疑问，请联系 contact@renlab.ai。' },
      ],
    },
    notFound: { title: '页面不存在', description: '您访问的页面可能已移动、改名，或从未存在。', home: '返回首页', blog: '阅读博客' },
  },
}
