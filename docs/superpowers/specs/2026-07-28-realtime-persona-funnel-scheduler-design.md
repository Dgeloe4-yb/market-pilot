# Market Pilot 3.0 实时 Persona 采集漏斗与调度设计

日期：2026-07-28
状态：设计与实施计划已确认；TDD 实施与聚焦回归已完成；待里程碑提交与独立审查
实施 Worktree：`D:\market pilot\realtime-pipeline.local`
实施分支：`codex/realtime-persona-pipeline`

## 1. 文档目的

本子 SPEC 定义 Market Pilot 3.0 实时 Persona 采集漏斗与调度架构的下一版设计，解决真实 Run
`32536744-c15c-4495-b8d7-377004fd2b15` 暴露出的四类问题：

1. 小红书搜索关键词被完整原始问题污染，不再是搜索引擎可用的短关键词；
2. 采集按方向深挖，前两个方向消耗全部预算，其余方向未获得探测机会；
3. 评论者在有效性判断前被强制补全账号资料，绝大多数 TikHub 调用花在 `fetch_account`；
4. “真实表达是否可用”“是否证明硬人群条件”“是否进入 Panel”被错误地合并为一个严格淘汰判断。

本设计把系统目标改为：

> 用尽可能少的 TikHub 调用，从相关图文帖子中获得最多的、可归属到真人的、带上下文证据的唯一
> Persona；达到 200 人后立即停止外部采集。

## 2. 与已有 SPEC 的关系

### 2.1 继续保持的上位边界

除本节列出的明确修订外，
`2026-07-22-realtime-crawling-pipeline-design.md` 继续作为上位子 SPEC，尤其保留：

- REDnote-only / 小红书单一真实证据源边界；
- 真实 Persona 必须有可归属的公开表达；
- 来源快照、Evidence、Persona Version、Panel Snapshot、Response、Finding 的可追溯关系；
- `panel.target_size=200`；
- 不得用模型编造数据补足 Panel；
- 技术失败、证据不足与真实业务结论必须分开；
- 外部调用必须可恢复、可审计并受幂等与预算保护；
- `report_ready` 只表示报告生成成功，不表示已经达到 200 人。

### 2.2 本子 SPEC 明确修订的采集机制

本子 SPEC 只修订以下可校准和已由用户重新确认的机制：

- Query Planner 最多生成 5 个方向，而不是 8 个；
- API 搜索关键词与完整原始 Query 严格分离；
- Query Planner 同时生成 Study 级动态 Persona 维度 Schema；
- 只搜索图文帖子；
- `fetch_account` 从强制前置步骤改为默认关闭、条件式后置补充；
- 候选准入改为宽松的“有效表达”判断；
- 方向调度改为广度探测后按单位 TikHub 调用的唯一 Persona 产出调度；
- 单帖按可用唯一 Persona 数而不是固定原始评论数停止；
- 不调用独立二级评论接口；
- 候选画像采用 Token 自适应微批；
- 候选画像与 Persona 模拟回答分为两个 DeepSeek 阶段；
- Panel 达到 200 后立即停止外部采集，不再增加稳定窗口。

任何未在上述清单中明确修订的冲突，仍以上位 2026-07-22 子 SPEC 为准。

## 3. 真实 Run 审计基线

冻结数据库：

`collector\.local\frozen-runs\32536744-c15c-4495-b8d7-377004fd2b15\study.frozen.db`

活跃数据库：

`collector\.local\local-ten-persona\study.db`

两份数据库对目标 Run 的逻辑事实一致。冻结库 `integrity_check=ok`，冻结 SHA256 为：

`545F6D28EEBAECB11B586827AB0E89F23379C77F2A8BDA0334C373B3A6157990`

目标 Run 的真实结果：

- `status=report_ready`
- 总耗时约 14 分 33 秒
- `collection.stop_reason=soft_budget`
- TikHub 调用 480 次，其中成功 478 次、技术失败 2 次
- DeepSeek 调用 68 次
- Source Snapshot 954 个
- Candidate 421 个
- Accepted Persona 1 个
- Panel `actual_size=1`
- Persona Response 1 个
- Report 1 个

TikHub 调用构成：

| Operation | 成功 | 失败 |
| --- | ---: | ---: |
| `search_posts` | 2 | 0 |
| `fetch_post` | 33 | 0 |
| `fetch_comments` | 52 | 2 |
| `fetch_account` | 391 | 0 |

DeepSeek 调用构成：

| Operation | 次数 |
| --- | ---: |
| `query_plan` | 1 |
| `relevance_filter` | 65 |
| `persona_response` | 1 |
| `report_compose` | 1 |

方向消耗：

- 方向 1：293 次 TikHub 调用；
- 方向 2：187 次 TikHub 调用；
- 方向 3–8：未运行；
- 方向 2 结束时触发 480 次软预算。

已经证明不存在外部重复付费调用：

- 391 次成功 `fetch_account` 对应 391 个唯一账号；
- 33 次成功 `fetch_post` 对应 33 个唯一帖子；
- 52 次成功 `fetch_comments` 对应 52 个唯一 `post_id + cursor`；
- `call_key`、`provider_calls` 和 `provider_cache` 已提供外部调用幂等保护。

但调度层仍有无效路径：

- 391 个评论/回复账号产生 406 次账号观察；
- 15 个账号被重复观察和持久化；
- 这不是重复付费，但会制造难以解释的指标和重复代码路径。

账号资料的实际价值有限：

- 391 次 `fetch_account` 占 TikHub 调用的 81.5%；
- 其中只有 219 个账号返回非空简介；
- 唯一 Accepted Persona 的表达证据是一条评论；
- 该 Persona 的硬约束证据也来自评论，而不是账号资料。

评论回复完整性：

- 一级评论 369 条；
- 一级响应声明存在二级回复 238 条；
- 一级响应实际附带二级回复 104 条；
- 40 个父评论的声明回复数大于附带数；
- 当前实现没有调用独立二级评论接口。

这些事实是本设计的校准基线，不得被解释为未来所有主题的固定产出率。

## 4. 设计原则

### 4.1 搜索计划与 API 关键词分离

完整原始问题、方向理由和预期证据只用于 DeepSeek 规划、候选解释与回答。

调用 TikHub `search_notes` 时只允许发送单独的短 `keyword`。禁止附加：

- 完整原始问题；
- `冻结原题` 或同类标记；
- 研究目标说明；
- 预期信号说明；
- 方向内部理由。

### 4.2 表达优先，不把账号档案当作 Persona 前置条件

一个研究级 Persona 观点的最小基础是：

- 稳定来源账号 ID；
- 可归属到该账号的公开表达；
- 解释表达所需的来源上下文。

账号粉丝数、关注数、IP 位置和简介不是普通研究的必需前置条件。

### 4.3 大多数真实表达进入候选池

候选准入不是严格人群资格考试。明确无效内容才淘汰；信息量和硬人群证明影响画像内容与 Panel
资格，不轻易抹掉真实表达。

### 4.4 采集以 Persona 产出为停止单位

方向收益、单帖深度和 Run 停止都以“可用且唯一 Persona”衡量，而不是：

- 原始评论条数；
- Source Snapshot 条数；
- 固定帖子数；
- 模型调用次数；
- 抓完所有方向或所有评论。

### 4.5 达到 200 立即停

当正式 Panel 达到 200 人时，不再发送任何新的 TikHub 或候选画像 DeepSeek 请求。已经付费返回的数据仍要完成安全持久化，但不启动下一次外部调用。

## 5. 术语与状态

### 5.1 Evidence Packet

提供给候选画像模型的最小上下文包。

作者：

```text
作者帖子原文
```

评论者：

```text
评论原文
+ 同篇帖子原文
```

回复者：

```text
回复原文
+ 父评论原文
+ 同篇帖子原文
```

### 5.2 Candidate Validity

候选表达有效性：

- `usable`
- `invalid`

### 5.3 Evidence Depth

有效候选的信息深度：

- `low`
- `medium`
- `high`

该分级不决定候选是否保留，也不参与方向 ROI 公式。

### 5.4 Cohort Eligibility

针对用户明确硬人群约束的证据状态：

- `evidenced`
- `unknown`
- `contradicted`

### 5.5 Provisional Panel

采集过程中的持久化 Panel 状态。有效候选完成画像并满足 Panel 条件后立即加入，直到 200 人。

### 5.6 Direction Next Probe Priority

决定下一次采集资源分配给哪个方向的内部优先级。它不是候选质量分、Panel 排名或报告置信度。

## 6. 基于 DeepSeek 的 Query Planner

### 6.1 组件定义

Query Planner 不是独立模型或外部服务。它由以下部分组成：

```text
Python Query Planner
+ 一次 DeepSeek query_plan 调用
+ 严格结构校验与持久化
```

DeepSeek 提供规划智能；Python 负责：

- 组装 Prompt；
- 调用 DeepSeek；
- 校验结果；
- 拒绝污染关键词或不安全 Schema；
- 持久化 Query Plan；
- 使恢复执行使用相同计划。

### 6.2 Planner 输入

Prompt 必须明确包含：

- 完整用户原始 Query；
- 输出语言；
- 证据源仅为小红书；
- 只搜索图文帖子；
- 作者的帖子原文是作者表达；
- 评论者的评论必须与同篇帖子一起解释；
- 一级响应附带的回复必须与父评论、帖子一起解释；
- 目标是用最多 5 个方向提高可用唯一 Persona 产出；
- 同时为本 Study 设计动态 Persona 维度；
- 不得把完整原始 Query 复制到 API `keyword`。

### 6.3 Planner 输出

Query Plan 顶层至少包含：

```json
{
  "research_question": "完整原始问题",
  "requested_sources": [
    {"platform": "rednote", "is_evidence_source": true}
  ],
  "target_constraints": [],
  "persona_dimension_schema": [],
  "search_directions": []
}
```

每个方向：

```json
{
  "direction_id": "direction_1",
  "keyword": "猫咪软便 零食",
  "intent_internal": "寻找肠胃敏感相关的真实使用情境",
  "expected_signal_internal": "作者经历或评论者的具体反应",
  "initial_priority": 1
}
```

只有 `keyword` 可进入 TikHub `search_notes.keyword`。

### 6.4 Keyword 硬校验

每个 `keyword` 必须满足：

- 非空中文关键词；
- 最多 20 个 Unicode 字符；
- 最多 4 个以空格分隔的词组；
- 不含换行；
- 不含句号、问号、感叹号或分号；
- 不含 `冻结原题` 等内部标记；
- 不等于完整原始 Query；
- 不包含完整原始 Query；
- 规范化后不能与另一方向重复。

任一方向不合法时，整份新计划不得进入采集。禁止使用“把原始 Query 追加到关键词”的 Python 回退。

### 6.5 方向数量

- 最少 1 个；
- 最多 5 个；
- 不要求为了凑满 5 个而生成低价值重复方向。

## 7. Study 级动态 Persona 维度

### 7.1 Schema 数量与生命周期

- DeepSeek Planner 动态生成；
- 最多 8 个；
- 不设置强制最低数量；
- 不使用猫咪、汽车、B2B 或其他行业固定字段；
- Query Plan 持久化成功后固化；
- 同一 Run 恢复时不得改变；
- 不直接写入全局 Persona 的永久字段。

### 7.2 维度定义

```json
{
  "key": "feeding_context",
  "label": "喂养情境",
  "description": "猫咪在什么情况下食用或需要该类零食",
  "value_type": "short_text",
  "evidence_rule": "只能依据本人帖子、评论或回复中的明确表达",
  "allow_na": true
}
```

要求：

- `key` 是本 Study 内唯一的安全标识符；
- `label` 是用户可见名称；
- `description` 解释维度语义；
- `evidence_rule` 说明什么证据可以填写该维度；
- `allow_na` 必须为 `true`。

允许的 `value_type`：

- `single_label`
- `multi_label`
- `short_text`

### 7.3 Persona 维度值

有证据：

```json
{
  "dimension_key": "feeding_context",
  "value": "猫咪软便时寻找低刺激零食",
  "status": "evidenced",
  "confidence": "medium",
  "evidence_refs": ["comment_123", "post_456"]
}
```

无证据：

```json
{
  "dimension_key": "feeding_context",
  "value": null,
  "status": "NA",
  "confidence": "low",
  "evidence_refs": []
}
```

约束：

- `dimension_key` 必须来自本 Run 固化 Schema；
- 非 `NA` 值必须至少引用一个属于该 Persona Evidence Packet 的 Evidence；
- `NA` 不得带伪造引用；
- 模型不得根据其他候选的文本填值；
- 一次研究的动态结论不得冒充 Persona 的永久人格事实。

## 8. REDnote Provider 策略

### 8.1 图文帖子

`search_notes` 必须使用：

```text
note_type=普通笔记
```

系统不得：

- 请求视频帖子；
- 调用视频详情端点；
- 把视频结果当作图文结果继续处理。

搜索摘要仍需做本地 media 类型防御校验；发现视频结果时跳过并记录 Provider 合约偏差。

### 8.2 一级评论排序

只使用：

```text
sort_strategy=like_count
```

不执行：

- `latest_v2` 双排序；
- `default` 排序；
- 为同一帖子重复抓两套排序结果。

该选择的目标是以更少调用优先获得信息量较高的评论。它不代表点赞排序等于统计学随机抽样。

### 8.3 二级回复

- 使用一级评论响应免费附带的二级回复；
- 不调用独立 `get_note_sub_comments`；
- 不声称已获得完整二级回复线程；
- 进度与报告应标记回复覆盖为“不完整 / 未展开独立分页”。

## 9. `fetch_account` 策略

### 9.1 普通路径

普通候选创建与画像判断不得调用 `fetch_account`。

评论/回复响应中的：

- `userid`
- `nickname`

足以作为稳定身份、账号去重和基础机构判断输入。

### 9.2 条件式后置补充

只有同时满足以下条件才允许调用：

1. 用户原始 Query 明确包含地区、职业、身份等硬人群约束；
2. 候选表达已经通过 `usable` 判断；
3. 现有帖子、评论或回复证据不能把该约束从 `unknown` 变为 `evidenced` 或 `contradicted`；
4. 账号资料理论上能提供该约束所需的公开证据；
5. Panel 尚未达到 200；
6. 调用预算仍允许。

账号资料补充仍不得推断缺失属性。补充后仍为 `unknown` 时，保留候选，不伪造资格。

### 9.3 全局 Persona 核心

全局 Persona 保存：

- `source_platform`
- `source_account_id`
- 基础展示身份；
- 真实来源表达；
- Evidence 链；
- Append-only Persona Version。

Study 动态维度保存在 Study 级画像层，不把本次态度写成永久稳定字段。

## 10. 候选准入

### 10.1 `usable`

只要表达：

- 可归属到稳定来源账号；
- 不是明确非真人或机构表达；
- 具备可解释语义；
- 与帖子上下文或研究问题存在关系；

就进入候选池。

以下薄信号也可以为 `usable`：

- `同问`
- `蹲`
- `在哪里买`
- 简短购买兴趣或疑问

它们可以产生大量 `NA`，但不因信息薄而被删除。

### 10.2 `invalid`

只在以下情况下判无效：

- 空文本；
- 纯空白、纯标点或纯表情且没有可解释语义；
- 解析失败；
- 无法归属账号；
- 明确机器广告、机构号或非真人账号；
- 与帖子及研究问题都完全无关。

### 10.3 去重

- 同一 `source_account_id` 是同一真实 Persona；
- 同一账号多条表达合并到一个 Evidence Packet；
- 同一来源对象和内容哈希不重复创建 Evidence；
- 同一账号跨帖子或方向再次出现时不增加“新增唯一 Persona”计数；
- 去重必须在调度层显式执行，同时保留 Provider 层幂等保护。

### 10.4 硬人群条件

如果研究没有明确硬人群条件，`usable` 候选默认具备 Panel 资格。

如果研究存在明确硬条件：

- `evidenced`：可进入 Panel；
- `unknown`：保留候选，但不冒充已证明的目标人群；
- `contradicted`：保留审计事实，不进入该目标 Panel。

账号补充只能尝试解决 `unknown`，不能替代真实证据规则。

## 11. 候选画像微批

### 11.1 两阶段模型边界

阶段 A：`candidate_profile_batch`

- 判断候选是否 `usable`；
- 填写动态维度；
- 输出 Evidence Depth；
- 输出 Cohort Eligibility；
- 不生成最终 Persona 回答。

阶段 B：`persona_response`

- 只在正式 Panel 冻结后运行；
- 每个 Panel Persona 独立调用；
- 不与其他 Persona 共用证据；
- 生成对完整研究问题的模拟回答。

### 11.2 Token 自适应组批

- 每批最多 8 个候选；
- 按估算输入 Token 装箱；
- 不超过模型调用的配置输入预算；
- 特别长的候选单独成批；
- 批次满、调度需要画像结果或采集即将停止时立即 flush；
- 不等待整个 Run 收集完再画像。

### 11.3 输出隔离

每个输出对象必须包含 `candidate_id`。Python 必须验证：

```text
output.evidence_refs
⊆
input[candidate_id].allowed_evidence_refs
```

某候选输出非法时：

- 其他候选的合法结果照常持久化；
- 只重试非法候选；
- 重试时可减小批次；
- 最终可降级为单候选调用；
- 不因单个候选失败重跑整个合法批次。

## 12. 单帖采集漏斗

### 12.1 首轮目标

```text
post_probe_target = 10 个可用且唯一 Persona
```

计数包括：

- 有效作者；
- 一级评论者；
- 一级响应免费附带的回复者。

同一账号只计一次。

### 12.2 首轮流程

```text
图文帖子详情
→ 作者 Evidence Packet
→ 一级评论页
→ 评论/附带回复 Evidence Packet
→ 本地无效过滤与去重
→ 候选画像微批
→ 合格者立即进入 Panel
→ 检查单帖目标与全局 200 人目标
```

### 12.3 首轮分页停止条件

首轮最多 3 页。任一条件满足即暂停该帖子：

- 该帖子已贡献至少 10 个可用唯一 Persona；
- Provider 返回 `has_more=false`；
- 最近一页没有新增可用唯一 Persona；
- Panel 达到 200；
- Run 触发更高优先级停止条件。

10 是停止触发线，不是结果截断线。一次已付费响应使单帖从 7 人增加到 15 人时，15 人全部保存。

### 12.4 后续续爬

满足以下条件的帖子可保留 Cursor：

- 未达到 10 人；
- 最近一页至少产生 1 个新增可用唯一 Persona；
- 仍有下一页；
- 累计评论页数少于 5；
- Panel 未达到 200。

在自适应阶段，选中某方向后：

1. 优先给该方向中满足续爬条件的帖子追加 1 页；
2. 没有可续爬帖子时，再打开该方向的 1 篇新图文帖子。

单帖整个 Run 暂以 5 页为校准上限。

## 13. 方向调度

### 13.1 首轮广度探测

```text
initial_posts_per_direction = 2
```

在 Panel 未达到 200 的前提下，每个方向先探测最多 2 篇唯一图文帖子。

如果方向不足 2 篇可用图文结果，则标记来源耗尽，不用视频或重复帖子补齐。

Panel 达到 200 是更高优先级停止条件；达到目标时不为完成剩余方向探测继续付费。

### 13.2 简化 ROI

首轮之后：

```text
direction_next_probe_priority
=
该方向新增可用唯一 Persona 数
/
该方向 TikHub 调用数
```

分子：

- 只统计 Run 内第一次出现的 `usable` 来源账号；
- 同一账号跨方向出现只给首次发现方向计 1；
- `invalid` 和重复账号计 0。

分母：

- `search_posts`
- `fetch_post`
- `fetch_comments`
- 该方向触发的条件式 `fetch_account`
- 成功与失败的实际 TikHub 调用

Provider Cache 命中的无外部调用恢复路径不重复计成本。

### 13.3 并列规则

ROI 相同或尚无足够数据时依次比较：

1. 已处理帖子更少的方向；
2. DeepSeek Planner 的 `initial_priority`；
3. `direction_id` 的稳定排序。

不得使用 LLM 临时决定下一方向。

### 13.4 Run 帖子上限

本地校准候选值：

```text
max_posts_per_run = 30
```

该值是安全上限，不是必须抓满的目标，也不是永久产品事实。

## 14. 流式 Panel

### 14.1 即时入选

候选画像完成后立即判断 Panel 条件。满足条件且 Panel 未满时立即加入，不等待全部帖子或方向完成。

### 14.2 目标与停止

```text
panel.target_size = 200
```

当 Panel 达到 200：

- 不再发送新的 TikHub 请求；
- 不再发送新的 `candidate_profile_batch` 请求；
- 完成已经返回或正在持久化的数据写入；
- 冻结正式 Panel Snapshot；
- 进入逐 Persona 回答阶段。

不设置额外稳定窗口。

### 14.3 越界批次

如果一个已经付费返回并完成画像的批次使合格人数超过 200：

- 所有候选与证据都持久化；
- 按来源 `discovered_sequence` 的稳定顺序补满剩余 Panel 席位；
- 超出的有效候选保留在候选池；
- 不再发起下一次外部调用。

### 14.4 未达到 200

以下任一上限先到时，以实际人数冻结有限 Panel：

- 30 篇帖子安全上限；
- Provider 预算；
- Model 预算；
- 时间上限；
- 所有方向来源耗尽；
- 所有方向都无法继续产生新 Persona；
- 用户取消。

不得用无效候选、自建 Persona 或模型编造补足 200。

## 15. 停止原因

采集必须持久化一个明确停止原因：

- `target_reached`
- `post_cap`
- `provider_budget`
- `model_budget`
- `time_limit`
- `sources_exhausted`
- `low_yield`
- `cancelled`
- `technical_failure`

`report_ready` 与上述停止原因是两个独立事实。

## 16. 回答与报告

### 16.1 Persona Response

正式 Panel 冻结后，每个 Persona 独立调用 DeepSeek，输入：

- 完整原始研究问题；
- 本 Study 动态维度及该 Persona 的值；
- 该 Persona 自己的 Evidence Packet；
- 输出语言；
- 不得编造缺失事实的约束。

回答输出仍需：

- `response_text`
- `confidence`
- `evidence_refs`
- `uncertainty`
- 动态观点标签
- Persona 类型

### 16.2 Report

报告只能聚合成功 Persona Response 和可追溯 Evidence。报告与用户进度必须展示：

- `panel.target_size=200`
- `panel.actual_size`
- 是否达到目标；
- 采集停止原因；
- 使用了多少方向、帖子和一级评论页；
- 未调用独立二级评论接口；
- 一级响应附带回复不是完整线程；
- `report_ready` 不代表样本目标达成。

## 17. 恢复、幂等与版本兼容

### 17.1 新 Run 配置版本

本设计必须通过新的不可变 Config Version 启用。旧 Run 不得在恢复时被新调度器重新解释。

### 17.2 恢复状态

Checkpoint 至少持久化：

- 固化 Query Plan 与动态维度 Schema 摘要；
- 每方向搜索 Cursor、已处理帖子和内部 TikHub 调用计数；
- 每帖评论 Cursor、页数、有效唯一 Persona 数；
- 已处理表达引用、同账号已合并表达引用与显式调度去重集合；
- 候选画像批次与逐候选状态；
- Provisional Panel 成员和 `discovered_sequence`；
- Run 帖子数；
- 停止原因。

新版本 Worker 领取任务时必须按冻结的 `config_version` 过滤；不得领取或重新解释旧版本排队 Run。

### 17.3 外部调用幂等

- `call_key` 必须由 Run、Operation、来源对象和分页位置稳定派生；
- 恢复不得重复已成功的外部付费调用；
- 显式调度去重必须在进入 Provider Client 前执行；
- Provider 层 `provider_calls` / `provider_cache` 继续作为最终幂等防线；
- 不得把显式调度去重收益误报为历史 Run 中的重复付费节省。

## 18. 错误处理

### 18.1 Query Planner

非法关键词、非法方向数、非法维度 Schema 或冻结边界变化：

- 不进入采集；
- 不使用完整原始 Query 作为搜索回退；
- 按 Provider 重试策略处理可重试技术错误；
- 结构持续非法时 Run 以明确技术失败结束。

### 18.2 TikHub

- 可恢复的单帖或单页内容错误可记录后跳过；
- 授权、支付、配额和不可恢复合约错误使 Run 停止；
- 失败调用计入真实 Provider 成本；
- 视频结果属于搜索合约偏差，跳过且不调用视频详情。

### 18.3 Candidate Profile Batch

- 每个候选独立校验；
- 合法候选结果不因同批其他候选失败回滚；
- 仅模型成功返回后的结构性非法候选允许缩批并降级单人定位；
- Provider 授权、配额、超时耗尽等技术失败必须原样传播，不得伪装成候选结构错误并递归放大调用；
- Panel 达到 200 后取消尚未发送的候选画像请求；
- 已发送请求的结果按安全持久化规则处理，但不得扩展正式 Panel 超过 200。

## 19. 公开进度

公开进度应能安全表达：

- 已处理图文帖子数；
- 已抓一级评论页数；
- Panel 当前人数与目标 200；
- 当前停止风险或已触发停止原因；
- 当前运行没有独立展开二级回复。

不得暴露：

- 搜索关键词、方向名称或方向数量；
- TikHub / DeepSeek 等 Provider / Model 名称、参数、调用计数或成本；
- Candidate Funnel 总量、阈值、通过/模糊/拒绝数量及拒绝原因；
- 原始 Provider Response；
- API Key、Token 或敏感请求参数；
- 未掩码身份详情；
- 内部 Prompt；
- 完整调度审计对象。

最近证据摘录、Persona 动态维度值以及任何模型生成文本，在进入普通用户 DTO 前都必须经过同一个确定性 Python 脱敏投影。模型自称已脱敏不能替代该出口规则。

## 20. TDD 验收要求

实施计划必须把以下行为先写成失败测试，再写实现：

### 20.1 Planner

- 完整原始 Query 永不进入 API `keyword`；
- `keyword` 违反长度、标点、重复或冻结标记规则时拒绝；
- 最多 5 个方向；
- 最多 8 个动态维度；
- 所有维度 `allow_na=true`；
- Query Plan 恢复保持同一 Schema。

### 20.2 Provider

- `note_type=普通笔记`；
- 视频搜索结果不触发视频详情；
- 评论只使用 `like_count`；
- 不调用独立二级评论接口；
- 普通候选路径不调用 `fetch_account`；
- 条件式 `fetch_account` 只能在硬约束规则满足时发生。

### 20.3 Evidence 与候选

- 作者、评论者、回复者 Evidence Packet 上下文正确；
- 帖子详情作者必须与搜索摘要作者一致，不一致时不得持久化 Persona Evidence；
- 同一账号跨表达合并，后续新表达不得因账号已出现而被永久跳过；
- 回复 Packet 同时包含父评论与所属帖子上下文；
- 显式调度去重在 Provider 调用前生效；
- 薄信号可以为 `usable` 且维度允许 `NA`；
- 明确无效内容被拒绝；
- Cohort Eligibility 不与 Candidate Validity 混淆。

### 20.4 微批

- Token 自适应组批且每批不超过 8 人；
- 候选不能引用其他候选 Evidence；
- 动态维度值必须至少引用该候选自己的表达 Evidence，不能只引用帖子上下文；
- 单候选非法不破坏同批合法结果；
- 结构性非法时缩批和单人降级可恢复，技术性 Provider 失败不递归缩批；
- 每个将要发送的微批都重新检查停止条件；Panel 达标后剩余未发送微批为零外部调用；
- 画像阶段不生成最终 Persona Response。

### 20.5 单帖与方向调度

- 每帖达到 10 个可用唯一 Persona 后停止继续翻页；
- 首轮最多 3 页；
- 单帖累计最多 5 页；
- 零新增页提前停止；
- 每方向首轮最多 2 篇；
- ROI 分子只统计 Run 内新增唯一 `usable` Persona；
- ROI 分母统计实际 TikHub 调用；
- 并列规则确定且可复现；
- Run 最多 30 篇。

### 20.6 Panel 与停止

- 候选画像完成后即时加入未满 Panel；
- 达到 200 后不发送新的外部调用；
- 越界批次只按稳定顺序补满 200；
- 上限先到时保留实际人数；
- `report_ready` 不隐含达到 200；
- 停止原因真实持久化并安全投影。

### 20.7 恢复与回归

- 恢复不重复成功 Provider 调用；
- 新 Worker 不领取旧 Config Version Run，旧 Run 不被新调度语义重新解释；
- 现有证据链、Panel Snapshot、Response 和 Report 不回归；
- API 测试使用实例级临时数据库与显式依赖路径，不得在模块 import 阶段修改全局 `APP_DB`；
- 公开进度与动态维度出口统一脱敏，公开 DTO 不包含调用量或 Candidate Funnel；
- local-10 运行目标仍与产品 200 人目标分开显示。

## 21. 本地校准候选值

以下数字已经由用户同意作为下一次 local-10 校准的候选配置，但不是永久产品真理：

| 配置 | 候选值 |
| --- | ---: |
| `max_directions` | 5 |
| `max_persona_dimensions` | 8 |
| `candidate_profile_batch_max_candidates` | 8 |
| `initial_posts_per_direction` | 2 |
| `post_probe_target` | 10 |
| `max_initial_comment_pages_per_post` | 3 |
| `max_comment_pages_per_post` | 5 |
| `max_posts_per_run` | 30 |
| `panel.target_size` | 200 |

校准报告必须同时给出：

- 实际帖子数、评论页数、候选数和 Panel 人数；
- 每方向 `新增可用唯一 Persona / TikHub 调用`；
- 单帖 Persona 产出分布；
- 候选画像批次大小与降级次数；
- `fetch_account` 条件式调用数；
- 停止原因；
- 是否达到 local-10 目标；
- 是否达到产品 200 人目标。

## 22. 非目标

本子 SPEC 不包含：

- 前端视觉重设计；
- 非小红书数据源；
- 视频帖子；
- 独立二级评论分页；
- 统计学随机抽样或总体代表性声明；
- 全局 Persona 永久动态字段本体；
- 自动学习并永久修改调度常量；
- 新的真实外部 Run；
- 生产发布；
- 对现有脏工作区的清理、重置或覆盖。

任何新的真实 TikHub 或 DeepSeek 调用必须在实施与本地测试完成后单独获得用户批准。

## 23. 实施门槛

在进入实现前必须依次完成：

1. 用户审阅并确认本子 SPEC；
2. 编写逐文件、逐测试的实施计划；
3. 用户确认实施计划；
4. 按 TDD 实施；
5. 运行聚焦回归；
6. 如需真实 local-10 校准，单独请求外部调用批准；
7. 完成后仅显式暂存本里程碑文件；
8. 创建独立里程碑 Commit。

在第 3 步完成前不得修改实现代码。
