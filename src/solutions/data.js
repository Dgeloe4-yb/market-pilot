/* 适用场景页 · 演示数据（已脱敏 · 仅供展示，正式数据由真实引擎产出）
   内容源：飞书文档「Market Pilot 适用场景」。中文文案，平台名英文。 */

// —— 7 大场景类（研究目的）→ 每类「研究问题 → 一句话交付物」——
export const SCENARIO_CATEGORIES = [
  {
    key: 'creative', icon: 'sparkle', title: '创意与信息', kicker: '你说什么、怎么说',
    items: [
      { q: '这 5 版广告 hook，哪个 3 秒抓住人？', deliver: '按"前 3 秒留存力"给 hook 排序，并说清为什么' },
      { q: '8 个卖点按打动力排序，哪几个其实是伪卖点？', deliver: '真卖点 / 伪卖点分档，附人群原话佐证' },
      { q: '两版 landing headline，哪版更可信、更想点？', deliver: 'A/B 可信度对比 + 改写建议' },
    ],
  },
  {
    key: 'pricing', icon: 'coin', title: '定价与价值感', kicker: '值不值',
    items: [
      { q: '39 / 49 / 59 美元，哪个值？越界点在哪？', deliver: '心理价位甜点区 + 掉头的价格越界点' },
      { q: '涨价 20%，用什么说法不掉头？', deliver: '可承受的涨价话术 + 风险人群提示' },
      { q: '这群人对订阅制真实的抵触点在哪？', deliver: '订阅 vs 一次性的真实顾虑清单' },
    ],
  },
  {
    key: 'audience', icon: 'users', title: '受众与定位', kicker: '卖给谁、怎么站位',
    items: [
      { q: '谁真的在乎这产品？分成哪几群？', deliver: '细分人群 + 每群的核心诉求' },
      { q: '抗老 vs 修护屏障，哪个定位更被接受？', deliver: '定位角度接受度对比' },
      { q: '他们为什么不买？前 5 大顾虑是什么？', deliver: '购买障碍/反对地图（带原话）' },
    ],
  },
  {
    key: 'concept', icon: 'bolt', title: '概念与产品验证', kicker: '该做什么',
    items: [
      { q: '这个新品概念有人买单吗？谁？', deliver: '概念接受人群 + 买单理由' },
      { q: '这是真痛点，还是伪需求？', deliver: '需求真伪判定 + 证据' },
      { q: '5 个功能，哪些是必须，哪些是噱头？', deliver: '功能优先级分档' },
    ],
  },
  {
    key: 'competition', icon: 'compass', title: '竞品与转换', kicker: '怎么抢',
    items: [
      { q: '什么会让他们从竞品切到你？', deliver: '转换触发点清单' },
      { q: '用了又弃的人，为什么走？', deliver: '流失/弃购原因拆解' },
      { q: '大家在抱怨、但没人满足的缺口在哪？', deliver: '红海空位 / 机会缺口' },
    ],
  },
  {
    key: 'growth', icon: 'chart', title: '渠道与增长', kicker: '在哪打、信谁',
    items: [
      { q: '这群人在哪被种草？信谁的话？', deliver: '渠道/平台偏好 + 信任源' },
      { q: '哪一类达人对他们最有说服力？', deliver: 'KOL/达人类型匹配' },
      { q: '现有讨论的情绪底色、踩雷词是什么？', deliver: '舆情情绪基线 + 雷区词' },
    ],
  },
  {
    key: 'agency', icon: 'doc', title: '代理 / 顾问专属', kicker: '提案与交付弹药',
    items: [
      { q: '竞标前一晚，要一页"我已经懂你的客户"', deliver: '即时受众洞察 deck' },
      { q: '客户 brief 里的假设，先压一遍真假', deliver: '客户假设快速证伪' },
      { q: '提报的创意，附"受众为什么买账"的证据链', deliver: '创意方向背书' },
    ],
  },
]

// —— 14 行业受众树（能仿真谁），tier1 = 英文 UGC 最肥、买家最清晰 ——
export const INDUSTRIES = [
  { name: '美妆个护', tier1: true, persona: '35-45 成分怀疑党' },
  { name: '健康保健', tier1: true, persona: '健身房看成分表' },
  { name: '食品饮料', tier1: true, persona: 'Z 世代控糖党' },
  { name: '宠物', tier1: true, persona: '养宠当娃看配方' },
  { name: '健身运动', persona: '居家三分钟热度' },
  { name: '母婴', persona: '0-1 岁焦虑重安全' },
  { name: '家居小电', persona: '租房党性价比' },
  { name: '3C 数码', persona: '通勤党参数控' },
  { name: '时尚穿搭', persona: 'Z 世代怕撞款' },
  { name: '旅行户外', persona: '新手露营装备焦虑' },
  { name: 'SaaS / AI', persona: '独立创作者订阅疲劳' },
  { name: '个人理财', persona: '千禧 FIRE 信社区' },
  { name: '教育自提升', persona: '成人自学要效果证据' },
  { name: '汽车出行', persona: '电动车里程焦虑党' },
]

// —— 招牌 3D 螺旋画廊：场景成品卡（每张 = 一个场景洞察预览）——
export const GALLERY_CARDS = [
  { cat: '创意与信息', platform: 'Reddit', headline: '第 3 版 hook 留存力最高', quote: '"前 3 秒先甩 28 天数据，我才停下手。"', dist: [62, 26, 12] },
  { cat: '定价与价值感', platform: 'YouTube', headline: '49 美元是多数人的越界点', quote: '"超过 49 我就去翻平替，没有例外。"', dist: [38, 33, 29] },
  { cat: '受众与定位', platform: 'TikTok', headline: '"修护屏障"比"抗老"更被接受', quote: '"先说温和不致敏，我才敢往下看。"', dist: [55, 30, 15] },
  { cat: '概念与产品验证', platform: 'Reddit', headline: '冷萃浓缩液：手冲党买单、尝鲜党观望', quote: '"概念有意思，但我要先看到萃取数据。"', dist: [48, 34, 18] },
  { cat: '竞品与转换', platform: 'Reddit', headline: '迁移成本是切换第一道坎', quote: '"切换太麻烦，除非你帮我搬数据。"', dist: [33, 40, 27] },
  { cat: '渠道与增长', platform: 'Instagram', headline: '他们信"素人长测"胜过大 KOL', quote: '"广告我跳过，真人用三个月的我看完。"', dist: [58, 28, 14] },
  { cat: '受众与定位', platform: 'YouTube', headline: '前 5 大购买障碍：致敏排第一', quote: '"成分表看不懂的，我直接放弃。"', dist: [22, 31, 47] },
  { cat: '代理 / 顾问专属', platform: 'Reddit', headline: '一页客户洞察 deck，竞标前一晚出', quote: '"这页比我们调了两周的还准。"', dist: [70, 20, 10] },
]

// —— 小闭环示例（文档 2.0.1 锚点）——
export const CLOSED_LOOP = {
  audience: '抗老 / 平价护肤受众',
  platforms: 'Reddit · TikTok · YouTube',
  scenario: '广告钩子测试',
  question: '这 5 版广告 hook，哪个最打动人、为什么？',
  answeredBy: 200,
  winner: '第 3 版 · 数据开场',
  findings: [
    { label: '第 3 版', desc: '"28 天数据"开场，留存力最高', tone: 'pos', pct: 62 },
    { label: '第 1 版', desc: '稳，但缺记忆点', tone: 'neu', pct: 26 },
    { label: '第 5 版', desc: '钩子过夸张，反而被划走', tone: 'neg', pct: 12 },
  ],
  voices: [
    { who: '成分怀疑党 · 38', plat: 'Reddit', say: '"前 3 秒先甩数据，我才停下手。"' },
    { who: '极简男士 · 31', plat: 'YouTube', say: '"没粉饰、直接讲效果那版我信。"' },
  ],
}
