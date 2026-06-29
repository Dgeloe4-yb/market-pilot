# 适用场景页（Solutions / 场景图鉴）设计文档

> 日期：2026-06-29 · 分支：`feat/solutions-page`（从 `feat/ui-polish` 切）
> 经一轮 brainstorming + 3 个参照（aaru.com / atypica.ai/technology / 飞书文档「Market Pilot 适用场景」）对齐后定稿。

## 1. 定位与边界（第一性原理）

- **职能 = 介绍 / 图鉴**：让访客**浏览、对号入座**——"原来这么多场景我都能用"，建立"它能解决我的问题"的认知，**然后送去 Home 真用**。
- **不是**第二个提问控制台。"输入问题 → 真跑 → 看响应"是 **Home 页**的活；本页若再造一个交互控制台 = 重复 Home，明确避免。
- **与另两页错开**：Home = use-it 入口；技术原理页 = 机制 scrollytelling；本页 = 场景 showcase。
- **风格第一性原理**：与产品整体基调一致。深色 `#0b0c0e` + 靛蓝 `#5e6ad2`（index.css 既有 `@theme` token），单色克制，**零彩色 shader、零 AI 套路审美**。图片一律暗化/单色处理。
- **内容方向**：中文文案，讲**海外愿景**（Reddit / TikTok / Instagram / YouTube / X 平台、prosumer 受众、多品类）。平台名/专有名词用英文。
- **命根子**：所有预览/示例一律标 `演示 · 已脱敏 · 可溯源`，不让场景页自己破"真实 / 不编造"。

## 2. 内容源（飞书文档「Market Pilot 适用场景」）

- **7 大场景类**（研究目的）：①创意与信息 ②定价与价值感 ③受众与定位 ④概念与产品验证 ⑤竞品与转换 ⑥渠道与增长 ⑦代理/顾问专属。每类下有「研究问题 → 一句话交付物」。
- **14 行业受众树**（能仿真谁），Tier1（美妆个护 / 健康保健 / 食品饮料 / 宠物）优先高亮。
- **小闭环锚点**（文档 2.0.1）：抗老/平价护肤受众 × 广告钩子测试。

## 3. 页面结构（5 段）

| # | 区块 | 内容 | 动态 / 组件 |
|---|---|---|---|
| 01 | **编辑式开场 + 3D 螺旋画廊** | 一句立场标题 + 副文点出广度（7 类目的 · 14 行业）；中心是 3D 螺旋/环形画廊，转着一摞**场景成品卡**（每张 = 一个场景洞察预览：报告/金句/态度分布，角标小标平台），暗化单色。**看它转，不操作**。 | react-bits `CircularGallery` / `FlyingPosters` / `OrbitImages`（实现时择最合适且最轻者）；标题 `BlurText`/`ShinyText` |
| 02 | **7 大场景类·全菜单**（主体） | 逐类铺开，每类 3–4 条「研究问题 → 一句话交付物」，关键词高亮。浏览扫读为主。 | `Reveal`/`ScrollReveal` + `SpotlightCard`（既有） |
| 03 | **能仿真谁·14 行业** | 单色光栅，hover 点亮配色 + 冒示例人群；Tier1 默认高亮，对号入座。 | react-bits `ChromaGrid` |
| 04 | **一个完整小闭环** | 抗老护肤 × 广告钩子，一张**静态成品预览**（清楚标"演示成品"），只给看结果。 | `AnimatedContent` / framer-motion |
| 05 | **CTA + 回环** | 「去开始你的研究」→ `/research`（Home）· 「怎么做到可信 → 技术原理」→ `/tech` 一句带过。 | 既有按钮样式 |

## 4. 组件与依赖

- **复用既有**：`SpotlightCard`、`ShinyText`、`BlurText`、`Reveal`、`Icons`、`NavBar`/`Footer`（站壳）、index.css `@theme` token。
- **新增 react-bits**（registry `@react-bits` 已配在 components.json）：螺旋画廊（`CircularGallery`/`FlyingPosters`/`OrbitImages` 择一）、`ChromaGrid`、（`ScrollReveal` 视需要）。JS-TW 变体。
- **零新重依赖**：仅画廊可能带一点 WebGL（OGL，react-bits 自带）；其余纯 DOM + framer-motion（已用）。

## 5. 拆分（每段一个组件文件，便于独立理解/测试）

- `src/pages/Solutions.jsx` —— 装配 5 段 + 站壳。
- `src/solutions/HeroGallery.jsx` —— 01 编辑式开场 + 3D 螺旋画廊（含场景成品卡数据）。
- `src/solutions/ScenarioCatalog.jsx` —— 02 七大场景类全菜单。
- `src/solutions/IndustryGrid.jsx` —— 03 14 行业 ChromaGrid。
- `src/solutions/ClosedLoopDemo.jsx` —— 04 小闭环静态成品预览。
- 05 CTA 直接写在 Solutions.jsx 收尾。
- 场景/行业/成品卡的演示数据集中放 `src/solutions/data.js`（中文文案，平台名英文，已脱敏）。

## 6. 成功标准（可验证）

1. `/solutions` 路由渲染新页，构建无报错（`vite build` 通过）。
2. 五段齐全；招牌画廊能转、可 hover 聚焦某卡；ChromaGrid hover 点亮；scroll-reveal 生效。
3. 全程深色靛蓝、无彩色 shader、无输入框/提问控制台（不与 Home 重复）。
4. 所有示例标注"演示·已脱敏"。
5. dev server 起，截图核验真实动态效果。

## 7. 实现顺序（里程碑 commit）

1. 脚手架：`data.js` + 路由确认 + 空壳 5 段 → commit。
2. 加 react-bits 组件（画廊 + ChromaGrid）→ commit。
3. 逐段实现 HeroGallery → ScenarioCatalog → IndustryGrid → ClosedLoopDemo → CTA，每段 commit。
4. dev server 截图核验 + 微调 → commit。
5. 收尾：开 MR。
