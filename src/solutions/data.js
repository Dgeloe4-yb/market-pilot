export const SCENARIO_CATEGORIES = [
  {
    key: 'creative', icon: 'sparkle', title: 'Creative and messaging', kicker: 'What to say, and how to say it',
    items: [
      { q: 'Which of these five ad hooks wins attention in the first three seconds?', deliver: 'Rank hooks by thumb-stop power, with the reason each one lands or fails.' },
      { q: 'Which benefits are true selling points, and which are just noise?', deliver: 'Separate real claims from weak claims, backed by respondent language.' },
      { q: 'Which landing-page headline feels more credible and clickable?', deliver: 'A/B credibility read, plus sharper rewrite directions.' },
    ],
  },
  {
    key: 'pricing', icon: 'coin', title: 'Pricing and value', kicker: 'What feels worth it',
    items: [
      { q: 'At $39, $49, and $59, where does value turn into resistance?', deliver: 'A pricing sweet spot and the point where buyers start to walk away.' },
      { q: 'If we raise price by 20%, what message keeps people from churning?', deliver: 'Tolerable price-increase framing, with risk segments called out.' },
      { q: 'What exactly makes this audience resist subscriptions?', deliver: 'A subscription-versus-one-time-purchase friction map.' },
    ],
  },
  {
    key: 'audience', icon: 'users', title: 'Audience and positioning', kicker: 'Who it is really for',
    items: [
      { q: 'Who actually cares about this product, and how do they cluster?', deliver: 'Audience segments, each with its core buying trigger.' },
      { q: 'Is anti-aging or barrier repair the stronger positioning angle?', deliver: 'Positioning acceptance comparison with evidence-backed rationale.' },
      { q: 'Why are they not buying? What are the top five objections?', deliver: 'A purchase-barrier map, grounded in respondent quotes.' },
    ],
  },
  {
    key: 'concept', icon: 'bolt', title: 'Concept and product validation', kicker: 'What is worth building',
    items: [
      { q: 'Would anyone pay for this new product concept, and who?', deliver: 'Concept-fit segments and the reasons they would buy.' },
      { q: 'Is this a real pain point or an invented need?', deliver: 'Demand-quality judgment with supporting evidence.' },
      { q: 'Which five features are must-haves, and which are gimmicks?', deliver: 'A feature priority stack for product and launch planning.' },
    ],
  },
  {
    key: 'competition', icon: 'compass', title: 'Competition and switching', kicker: 'How to win the switch',
    items: [
      { q: 'What would make people switch from a competitor to us?', deliver: 'Switch triggers ranked by intensity and credibility.' },
      { q: 'Why do former users quit after trying the product?', deliver: 'Churn and abandonment reasons, split by audience type.' },
      { q: 'What are people complaining about that nobody solves well?', deliver: 'White-space opportunities hiding inside crowded categories.' },
    ],
  },
  {
    key: 'growth', icon: 'chart', title: 'Channels and growth', kicker: 'Where trust is built',
    items: [
      { q: 'Where does this audience discover products, and whose opinion matters?', deliver: 'Channel preferences and trust sources for launch planning.' },
      { q: 'Which creator archetype is most persuasive for this audience?', deliver: 'Creator and KOL fit, based on how the audience evaluates trust.' },
      { q: 'What is the sentiment baseline, and which words should we avoid?', deliver: 'A sentiment baseline with language risks and taboo phrases.' },
    ],
  },
  {
    key: 'agency', icon: 'doc', title: 'Agency and consultant workflows', kicker: 'Proof for pitches and delivery',
    items: [
      { q: 'The night before a pitch, can we prove we understand the client’s customer?', deliver: 'A one-page audience insight deck for fast pre-sales work.' },
      { q: 'Which assumptions in the client brief are already weak?', deliver: 'Rapid assumption checks before the team commits to a direction.' },
      { q: 'Can each creative route come with evidence for why buyers would care?', deliver: 'Audience-backed rationale for creative recommendations.' },
    ],
  },
]

export const INDUSTRIES = [
  { name: 'Beauty and personal care', tier1: true, persona: '35-45 ingredient skeptic' },
  { name: 'Health and wellness', tier1: true, persona: 'Gym-goer who reads labels' },
  { name: 'Food and beverage', tier1: true, persona: 'Gen Z sugar-conscious buyer' },
  { name: 'Pets', tier1: true, persona: 'Pet parent who checks formulas' },
  { name: 'Fitness and sport', persona: 'At-home routine starter' },
  { name: 'Baby and parenting', persona: 'Safety-first new parent' },
  { name: 'Home appliances', persona: 'Renter looking for value' },
  { name: 'Consumer electronics', persona: 'Commuter who compares specs' },
  { name: 'Fashion', persona: 'Gen Z style explorer' },
  { name: 'Travel and outdoors', persona: 'Beginner camping buyer' },
  { name: 'SaaS and AI', persona: 'Indie creator with subscription fatigue' },
  { name: 'Personal finance', persona: 'Millennial FIRE community follower' },
  { name: 'Education and upskilling', persona: 'Adult learner who wants proof' },
  { name: 'Automotive', persona: 'EV buyer with range anxiety' },
]

export const GALLERY_IMAGES = [
  { src: '/imgs/solutions/01.webp', fallback: '/imgs/solutions/01.jpg', label: 'Skincare' },
  { src: '/imgs/solutions/02.webp', fallback: '/imgs/solutions/02.jpg', label: 'Makeup' },
  { src: '/imgs/solutions/03.webp', fallback: '/imgs/solutions/03.jpg', label: 'Supplements' },
  { src: '/imgs/solutions/04.webp', fallback: '/imgs/solutions/04.jpg', label: 'Coffee' },
  { src: '/imgs/solutions/05.webp', fallback: '/imgs/solutions/05.jpg', label: 'Food' },
  { src: '/imgs/solutions/06.webp', fallback: '/imgs/solutions/06.jpg', label: 'Pet care' },
  { src: '/imgs/solutions/07.webp', fallback: '/imgs/solutions/07.jpg', label: 'Pets' },
  { src: '/imgs/solutions/08.webp', fallback: '/imgs/solutions/08.jpg', label: 'Fitness' },
  { src: '/imgs/solutions/09.webp', fallback: '/imgs/solutions/09.jpg', label: 'Parenting' },
  { src: '/imgs/solutions/10.webp', fallback: '/imgs/solutions/10.jpg', label: 'Home' },
  { src: '/imgs/solutions/11.webp', fallback: '/imgs/solutions/11.jpg', label: 'Devices' },
  { src: '/imgs/solutions/12.webp', fallback: '/imgs/solutions/12.jpg', label: 'Fashion' },
  { src: '/imgs/solutions/13.webp', fallback: '/imgs/solutions/13.jpg', label: 'Travel' },
  { src: '/imgs/solutions/14.webp', fallback: '/imgs/solutions/14.jpg', label: 'Software' },
  { src: '/imgs/solutions/15.webp', fallback: '/imgs/solutions/15.jpg', label: 'Finance' },
  { src: '/imgs/solutions/16.webp', fallback: '/imgs/solutions/16.jpg', label: 'Mobility' },
]

const ZH_SCENARIO_CATEGORIES = [
  { key: 'creative', icon: 'sparkle', title: '创意与信息', kicker: '你说什么、怎么说', items: [
    { q: '这 5 版广告 hook，哪个 3 秒抓住人？', deliver: '按前三秒留存力给 hook 排序，并说清为什么' }, { q: '8 个卖点按打动力排序，哪几个其实是伪卖点？', deliver: '真卖点与伪卖点分档，附人群原话佐证' }, { q: '两版 landing headline，哪版更可信、更想点？', deliver: 'A/B 可信度对比与改写建议' },
  ] },
  { key: 'pricing', icon: 'coin', title: '定价与价值感', kicker: '值不值', items: [
    { q: '39、49、59 美元，哪个值？越界点在哪？', deliver: '心理价位甜点区与掉头的价格越界点' }, { q: '涨价 20%，用什么说法不掉头？', deliver: '可承受的涨价话术与风险人群提示' }, { q: '这群人对订阅制真实的抵触点在哪？', deliver: '订阅与一次性购买的真实顾虑清单' },
  ] },
  { key: 'audience', icon: 'users', title: '受众与定位', kicker: '卖给谁、怎么站位', items: [
    { q: '谁真的在乎这产品？分成哪几群？', deliver: '细分人群与每群的核心诉求' }, { q: '抗老与修护屏障，哪个定位更被接受？', deliver: '定位角度接受度对比' }, { q: '他们为什么不买？前五大顾虑是什么？', deliver: '带原话的购买障碍地图' },
  ] },
  { key: 'concept', icon: 'bolt', title: '概念与产品验证', kicker: '该做什么', items: [
    { q: '这个新品概念有人买单吗？谁？', deliver: '概念接受人群与买单理由' }, { q: '这是真痛点，还是伪需求？', deliver: '需求真伪判定与证据' }, { q: '五个功能，哪些是必须，哪些是噱头？', deliver: '功能优先级分档' },
  ] },
  { key: 'competition', icon: 'compass', title: '竞品与转换', kicker: '怎么抢', items: [
    { q: '什么会让他们从竞品切到你？', deliver: '转换触发点清单' }, { q: '用了又弃的人，为什么走？', deliver: '流失与弃购原因拆解' }, { q: '大家在抱怨、但没人满足的缺口在哪？', deliver: '红海中的机会缺口' },
  ] },
  { key: 'growth', icon: 'chart', title: '渠道与增长', kicker: '在哪打、信谁', items: [
    { q: '这群人在哪被种草？信谁的话？', deliver: '渠道偏好与信任源' }, { q: '哪一类达人对他们最有说服力？', deliver: 'KOL 与达人类型匹配' }, { q: '现有讨论的情绪底色、踩雷词是什么？', deliver: '舆情情绪基线与雷区词' },
  ] },
  { key: 'agency', icon: 'doc', title: '代理与顾问工作流', kicker: '提案与交付弹药', items: [
    { q: '竞标前一晚，能否证明我们已经懂客户的顾客？', deliver: '即时一页受众洞察' }, { q: '客户 brief 里的假设，哪些已经站不住脚？', deliver: '客户假设快速证伪' }, { q: '每条创意路线能否附上受众买账的证据？', deliver: '创意方向的受众证据链' },
  ] },
]

const ZH_INDUSTRIES = [
  ['美妆个护', true, '35-45 岁成分怀疑党'], ['健康保健', true, '健身房里看成分表的人'], ['食品饮料', true, 'Z 世代控糖消费者'], ['宠物', true, '把宠物当孩子养的配方党'],
  ['健身运动', false, '居家训练新手'], ['母婴', false, '安全第一的新手父母'], ['家居小电', false, '追求性价比的租房人'], ['3C 数码', false, '通勤参数控'], ['时尚穿搭', false, 'Z 世代风格探索者'], ['旅行户外', false, '新手露营消费者'], ['SaaS 与 AI', false, '订阅疲劳的独立创作者'], ['个人理财', false, '关注 FIRE 社区的千禧一代'], ['教育与自提升', false, '需要效果证据的成人学习者'], ['汽车出行', false, '有里程焦虑的电动车买家'],
].map(([name, tier1, persona]) => ({ name, tier1, persona }))

const ZH_GALLERY_LABELS = ['护肤', '彩妆', '保健', '咖啡', '食品', '宠物护理', '萌宠', '健身', '母婴', '家居', '数码', '时尚', '旅行', '软件', '理财', '出行']
const ZH_GALLERY_IMAGES = GALLERY_IMAGES.map((image, index) => ({ ...image, label: ZH_GALLERY_LABELS[index] }))

export function getScenarioCategories(locale) {
  return String(locale).toLowerCase().startsWith('zh') ? ZH_SCENARIO_CATEGORIES : SCENARIO_CATEGORIES
}

export function getIndustries(locale) {
  return String(locale).toLowerCase().startsWith('zh') ? ZH_INDUSTRIES : INDUSTRIES
}

export function getGalleryImages(locale) {
  if (!String(locale).toLowerCase().startsWith('zh')) return GALLERY_IMAGES
  return ZH_GALLERY_IMAGES
}
