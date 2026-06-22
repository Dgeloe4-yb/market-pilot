// All demo content lives here. Theme: 广告营销场景 (advertising / marketing).

export const BRAND = {
  name: 'Market Pilot',
  zh: '市场领航',
  tagline: '商业研究多智能体',
}

// Homepage scenario chips — colored dots like the reference.
export const SCENARIOS = [
  { key: 'creative', label: '广告创意测试', dot: '#0066ff', prompt: '帮我测试三版「国潮气泡水」短视频广告创意，看 Z 世代更买单哪一版，以及为什么。' },
  { key: 'audience', label: '受众洞察', dot: '#3385ff', prompt: '分析一线城市 25-30 岁白领女性对轻食外卖品牌的真实诉求与痛点。' },
  { key: 'concept', label: '概念测试', dot: '#00a3a3', prompt: '验证「订阅制宠物零食盒子」这个新品概念在年轻养宠人群中的接受度。' },
  { key: 'panel', label: '构建 Panel', dot: '#7a5cff', prompt: '帮我构建一个「下沉市场短视频重度用户」的研究 Panel。' },
  { key: 'focus', label: '焦点小组', dot: '#ff8a3d', prompt: '围绕新能源车主对车机广告的容忍度，组织一场焦点小组。' },
  { key: 'interview', label: '深度访谈', dot: '#ff5c8a', prompt: '对 10 位咖啡日饮用户做深度访谈，挖掘他们换品牌的真实触发点。' },
  { key: 'plan', label: '研究规划', dot: '#1fa971', prompt: '我要给一个美妆新品牌做上市前的消费者研究，帮我规划完整方案。' },
  { key: 'pricing', label: '定价与归因', dot: '#0066ff', prompt: '测试我的会员订阅在 ¥19 / ¥29 / ¥39 三档下的价格敏感度。' },
  { key: 'forecast', label: '投放预测', dot: '#3385ff', prompt: '预测我这波双十一信息流广告投放在不同人群的转化倾向。' },
  { key: 'social', label: '社交探察', dot: '#00a3a3', prompt: '扫描社媒上关于「无糖」食品的真实情绪与争议点。' },
  { key: 'academic', label: '品牌研究', dot: '#7a5cff', prompt: '研究我的品牌在年轻人心智中的真实联想与差异化机会。' },
  { key: 'podcast', label: '洞察播客', dot: '#ff8a3d', prompt: '把这次广告创意研究的发现做成一期 10 分钟的洞察播客。' },
]

export const SCENARIOS_SOON = [
  { key: 'voc', label: '体验 & VOC' },
  { key: 'sales', label: '销售赋能' },
]

// Tools shown under "将使用以下工具" after picking a scenario.
export const TOOLS = [
  { name: '人设检索', fn: 'searchPersonas', desc: '从 30 万真实社媒人设库中匹配目标受众' },
  { name: '深度访谈', fn: 'interviewChat', desc: '多智能体一对一访谈，还原真实表达' },
  { name: '洞察提炼', fn: 'generateReport', desc: '按 JTBD 框架整合访谈、产出研究报告' },
]

// The persona panel for this study.
export const PANEL = {
  title: 'Z世代国潮饮料尝鲜人群',
  count: 10,
  desc: '一线及新一线城市、热衷国货、社媒重度活跃的 18-26 岁尝鲜消费者',
  members: [
    { name: '林小满', emoji: '🧋', tag: '大学生 · 测评博主', city: '成都', quote: '包装我先拍照发小红书，好不好喝第二位。' },
    { name: '陈一鸣', emoji: '🛹', tag: '潮流买手 · 滑板', city: '上海', quote: '国潮可以，但别土，联名要有梗。' },
    { name: '吴桐', emoji: '🎮', tag: '游戏主播', city: '杭州', quote: '直播间口播过的我才会冲一箱。' },
    { name: '赵清欢', emoji: '📷', tag: '自由摄影师', city: '广州', quote: '气泡感和颜值,我愿意为氛围买单。' },
    { name: '孙乐', emoji: '🎧', tag: '广告公司实习', city: '北京', quote: '广告好笑我就转发,顺便买。' },
    { name: '周南', emoji: '🏀', tag: '健身爱好者', city: '深圳', quote: '0糖0卡是底线,口感不能像药。' },
    { name: '郑可', emoji: '🍰', tag: '甜品店主', city: '苏州', quote: '我看配料表,也看品牌故事。' },
    { name: '黄屿', emoji: '🚲', tag: '骑行 up 主', city: '武汉', quote: '便利店随手一拿那种,要够眼熟。' },
    { name: '钱多多', emoji: '💅', tag: '美妆达人', city: '重庆', quote: '联名款限定款我必囤。' },
    { name: '冯野', emoji: '🎬', tag: '短视频导演', city: '南京', quote: '前三秒抓不住我,广告就白做。' },
  ],
}

// The scripted research flow — drives the workbench.
// Each step pushes a log entry (left) and may set the console (right).
export const FLOW = [
  {
    id: 'interaction',
    exec: 'requestInteraction',
    title: '正在确认研究目标',
    console: 'clarify',
  },
  {
    id: 'plan',
    exec: 'makeStudyPlan',
    title: '正在制定研究计划',
    console: 'plan',
  },
  {
    id: 'design',
    exec: 'designStudy',
    args: 'studyType: adCreativeTest',
    title: '正在设计研究方案',
    console: 'design',
  },
  {
    id: 'search',
    exec: 'searchPersonas',
    args: 'query: Z世代 · 国潮饮料 · 社媒活跃',
    title: '正在检索 AI 人设',
    console: 'personas',
  },
  {
    id: 'panel',
    exec: 'createPanel',
    args: 'size: 10',
    title: '正在构建 Panel',
    console: 'panel',
  },
  {
    id: 'interview',
    exec: 'interviewChat',
    args: 'rounds: 10 · 1v1',
    title: '正在进行深度访谈',
    console: 'interview',
  },
  {
    id: 'report',
    exec: 'generateReport',
    args: 'reportStyle: insights',
    title: '正在生成研究报告',
    console: 'report',
  },
  {
    id: 'podcast',
    exec: 'generatePodcast',
    args: 'podcastKind: opinionOriented',
    title: '正在生成洞察播客',
    console: 'podcast',
  },
]

// Clarification tabs (反问) — matches the tabbed question card.
export const CLARIFY = {
  tabs: ['研究背景', '行业聚焦', '样本偏好', '核心关切', '确认'],
  question: '为了让这次广告创意测试更贴近你的目标，我想先确认几点：',
  options: [
    '我是品牌方市场部，准备双十一前定稿创意',
    '我是代理商,需要给客户提案做依据',
    '我在做内容,想验证脚本方向',
  ],
}

// Study plan todo list (进度 popup + plan card).
export const TODOS = [
  { title: '收集国潮饮料赛道与人群背景', tool: 'tavily_search', desc: '检索 Z 世代国货消费趋势、竞品广告打法与社媒讨论。', done: true },
  { title: '检索并筛选目标人设(第一批)', tool: 'searchPersonas', desc: '锁定 18-26 岁、社媒活跃、有国潮消费记录的尝鲜人群。', done: true },
  { title: '一对一深度访谈(5 人 · 每人 8-10 分钟)', tool: 'interviewChat', desc: '围绕三版创意逐一访谈,记录第一反应与购买意向。', done: true },
  { title: '补充人设并扩样(第二批)', tool: 'searchPersonas', desc: '基于首轮发现调整画像,补足多样性。', done: true },
  { title: '第二轮访谈(5 人 · 8-10 分钟)', tool: 'interviewChat', desc: '延续核心问题,验证首轮假设。', done: true },
  { title: '整合分析与洞察提炼', tool: 'text_editor', desc: '按 JTBD 框架梳理 10 份访谈,绘制创意偏好图谱。', done: true },
  { title: '撰写广告创意洞察报告', tool: 'generateReport', desc: '输出三版创意对比、人群偏好与投放建议。', done: false },
]

// Sample interview chat lines (访谈 console).
export const INTERVIEW_LINES = [
  { who: 'ai', name: 'Market Pilot', text: '看完这三版「国潮气泡水」广告,哪一版让你第一眼想买?为什么?' },
  { who: 'p', name: '林小满', emoji: '🧋', text: '第二版。它前三秒就甩了个梗,我会笑,笑完顺手就想试试,包装也好拍。' },
  { who: 'p', name: '陈一鸣', emoji: '🛹', text: '我选第三版的联名,但第一版太正经了像央视,没记忆点。' },
  { who: 'ai', name: 'Market Pilot', text: '如果价格比同类贵 2 块,会改变你的选择吗?' },
  { who: 'p', name: '吴桐', emoji: '🎮', text: '贵两块无所谓,只要直播间口播过、或者我喜欢的主播喝过。' },
]

// Report findings cards (report console).
export const REPORT = {
  cover: 'EARLY JOURNEY',
  coverZh: '国潮气泡水 · 广告创意洞察',
  philosophy: '克制的人文主义 × 杂志式叙事力',
  findings: [
    { tag: '创意偏好', text: '「先抛梗、再讲产品」的第二版在前 3 秒留存与购买意向上全面领先,10 人中 7 人主动提及「会笑」。' },
    { tag: '人群分层', text: '测评博主与潮流买手更看重「可拍性」与联名梗;健身与配料党则把「0 糖 0 卡」作为硬门槛。' },
    { tag: '价格弹性', text: '在「喜欢的主播口播」前提下,贵 2 元的价格敏感度被显著削弱,信任>价格。' },
    { tag: '投放建议', text: '主推第二版作为信息流主创意,第三版联名做小红书种草,第一版仅留作品牌背书。' },
  ],
}

// Account / token page data.
export const ACCOUNT = {
  email: 'demo@marketpilot.ai',
  balance: 663000,
  history: [
    { type: '研究消耗', detail: '国潮气泡水 · 广告创意洞察', amount: -337888, time: '2026-06-15 14:22' },
    { type: '研究消耗', detail: '轻食外卖受众洞察', amount: -129044, time: '2026-06-12 09:10' },
    { type: '套餐赠送', detail: 'Pro 月度续费赠送', amount: 1000000, time: '2026-06-01 00:00' },
    { type: '注册赠送', detail: '新用户礼包', amount: 1000000, time: '2026-05-20 18:30' },
  ],
}

export const PRICING = [
  {
    name: 'Pro', price: 129, unit: '/ 月', tokens: '120 万 Token / 月',
    highlight: false,
    features: ['每月约 8-10 次完整研究', '30 万社媒人设库', '研究报告 + 洞察播客', '标准多智能体访谈', '社区支持'],
  },
  {
    name: 'Max', price: 329, unit: '/ 月', tokens: '380 万 Token / 月',
    highlight: true,
    features: ['每月约 25-30 次完整研究', '深度访谈人设库(1 万)', '自定义私有人设', '优先算力 · 更快产出', 'Panel 复用与协作', '邮件优先支持'],
  },
  {
    name: 'Super', price: 1299, unit: '/ 月', tokens: '1800 万 Token / 月',
    highlight: false,
    features: ['不限研究次数(公允用量)', '全部人设库 + 私有共建', 'API 接入与团队席位', 'SOC2 合规 · 数据隔离', '专属研究顾问', '7×24 专属支持'],
  },
]

export const NERD_STATS = { time: '29s', steps: 2, agents: 3, tokens: '15,773', lab: 'Market Pilot Lab' }
