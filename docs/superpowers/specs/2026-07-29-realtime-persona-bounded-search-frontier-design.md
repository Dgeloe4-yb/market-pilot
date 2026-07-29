# Realtime Persona 有界搜索前沿与交替采集修复设计

**日期：** 2026-07-29
**状态：** 用户已于 2026-07-29 书面确认
**适用范围：** `codex/realtime-persona-pipeline` 分支的 REDnote realtime Persona collecting checkpoint v4、Scheduler、Collector 与公开进度
**真实失败 Run：** `174aa0cc-d84e-44ff-9fd4-bf2388274bb5`

## 1. 目的

本子 SPEC 修复 checkpoint v4 在真实 Run 中暴露的搜索前沿失控问题：Scheduler 连续执行
`search_posts`，把搜索页中的所有图文摘要一次性转成待处理帖子，并在任何 `fetch_post` 或
`fetch_comments` 发生前把公开帖子计数推高到数百。

本设计恢复并固化以下产品行为：

> 搜索只负责按需发现下一篇图文帖子。每篇帖子必须先完成详情、第一页评论和 Candidate 判断闭环，
> 调度器才可以切换方向、选择下一篇帖子或请求下一搜索页。

本次是对既有理想态的实现修复，不重新设计 Persona、Panel、Provider 韧性或报告产品。

## 2. 与既有 SPEC 的关系

本设计补充并在搜索前沿和工作选择顺序上收窄：

- `2026-07-22-realtime-crawling-pipeline-design.md`；
- `2026-07-28-realtime-persona-funnel-scheduler-design.md`；
- `2026-07-28-realtime-persona-resilient-collection-state-machine-design.md`；
- `2026-07-28-realtime-persona-state-machine-closure-repair-design.md`；
- `2026-07-29-realtime-persona-state-machine-final-closure-design.md`。

继续有效的边界：

- REDnote 是唯一 realtime 真实证据源；
- 只处理图文帖子；
- TikHub 只接收 Planner 生成的短 Tag 级关键词；
- 同时最多 5 个活跃方向，方向历史总数不限制为 5；
- 不恢复普通路径 `fetch_account`；
- 不调用独立二级评论 API；
- Candidate 使用动态维度和 Token 自适应微批画像；
- provisional Persona 与正式 Panel 严格分离；
- 正式 Panel 目标为 200；
- 达到 200 后立即停止新的采集与候选画像调用；
- 1–199 人只有在严格证明 evidence exhausted 后才能冻结实际 Panel 并生成受限报告；
- Provider 暂时故障、全局外部故障、内部故障和取消都不是 evidence exhausted；
- 不使用 Mock、历史 Persona 自动补位或模型生成身份凑人数；
- checkpoint、Provider ledger、retry cycle、熔断和恢复继续可审计、幂等并 fail closed。

本设计不恢复早期的硬终止语义。`30` 篇、`30` 分钟、每帖 `5` 页和每帖 `10` Persona
继续是软调度阈值，不是研究成功结束条件。显式 hard budget 如被启用，只能进入安全停止或
`action_required`，不得伪装成 evidence exhausted 或有限样本研究结论。

## 3. 真实 Run 证据

失败 Run 的停止前只读快照：

- `status=collecting`；
- DeepSeek `query_plan` 成功 1 次；
- TikHub `search_posts` 成功 41 次、技术失败 2 次；
- `fetch_post=0`；
- `fetch_comments=0`；
- checkpoint 中 `post:ready=724`；
- `processed_post_count=724`；
- `comment_page_count=0`；
- provisional Persona 为 0；
- Worker 已由用户明确要求停止，失败 Run 不得恢复。

这些事实证明问题不在前端轮询，也不在某个宠物主题 Prompt。无论用户输入什么主题，当前通用
调度顺序都会优先耗尽 ready search work。

## 4. 根因

### 4.1 工作类型绝对优先级错误

checkpoint v4 的 `_work_sort_key()` 将 `search` 排在 `post` 和 `comments` 之前。每个成功
搜索页又立即创建下一页 ready search work，因此只要 Provider 继续返回 `has_more=true`，
搜索永远压过已经发现的帖子和评论工作。

### 4.2 搜索发现与帖子处理混为一体

v4 搜索执行器把整页所有合法图文摘要同时：

- 加入 `processed_post_ids`；
- 增加 `processed_post_count`；
- 创建 `post:ready` work。

因此搜索摘要被错误表达成已处理帖子，方向探测数、公开进度和调度上限失去真实语义。

### 4.3 旧正确语义没有迁入 v4

旧 `select_next_work()` 已经按“已处理帖子更少”进行方向广度轮转；旧 `_open_next_post()`
也只从一页结果选择一篇合法图文帖并立即进入详情处理。引入 v4 的正确目标是增加持久工作、
retry cycle、熔断和动态方向，不是改变这些已确认的采集语义。

## 5. 方案选择

### 5.1 方案 A：只调整工作类型优先级

把 `post/comments` 排在 `search` 前。

该方案不能解决整页帖子一次性入队、processed 计数污染和恢复后的前沿边界，因此拒绝。

### 5.2 方案 B：有界搜索前沿

每个方向持久保存当前搜索页的有界前沿；一次只释放一篇合法图文帖。当前帖子完成最小闭环后，
Scheduler 才选择下一工作。现有 v4 retry、熔断、动态方向和 Candidate 结算继续复用。

该方案恢复旧的正确采集语义，同时保留新状态机能力，作为本设计的选择。

### 5.3 方案 C：独立任务队列重构

把每个搜索页、帖子和评论页拆成独立数据库任务。长期扩展性更强，但当前修复不需要多 Worker
或全量任务队列迁移，因此拒绝。

## 6. 有界搜索前沿

### 6.1 前沿职责

每个方向只允许存在一个当前搜索前沿。前沿至少能够持久表达：

- 当前搜索页和下一页 cursor；
- 本页按 Provider 原始顺序返回的合法图文摘要；
- 哪些摘要已经尝试、成功处理、内容失败或跳过；
- 当前可释放的下一篇图文帖；
- 本页是否已经耗尽；
- 是否需要请求下一搜索页。

具体字段名由实施计划根据 checkpoint v4 现有结构选择；本 SPEC 锁定状态语义，不要求为了命名
重新设计整份 checkpoint。

### 6.2 搜索页结果处理

一次 `search_posts` 成功后：

1. 标准化并安全持久化搜索摘要；
2. 跳过视频、重复和结构非法结果；
3. 保持 Provider 原始排序；
4. 只释放第一篇尚未尝试的合法图文帖；
5. 其余合法摘要留在当前方向前沿，不立即创建成一批 ready post work；
6. 当前页仍有合法未尝试帖子时，不请求下一搜索页；
7. 当前页耗尽且 Provider `has_more=true` 时，下一次需要新帖才允许搜索下一页；
8. 当前页耗尽且 `has_more=false` 时，方向搜索源可以进入 exhausted 判定。

不得增加独立 DeepSeek 帖子排名调用。选帖只使用 Provider 原始顺序和确定性图文、重复及结构
校验。

### 6.3 帖子状态语义

实现必须分开以下事实，即使最终采用的内部集合名称不同：

- 已发现：搜索摘要中见过，用于跨方向去重；
- 待处理：当前前沿仍可尝试；
- 已尝试：已经授权或结算过 `fetch_post`，恢复不得重复调用；
- 已成功处理：详情可用、确认是图文、帖子和作者归属一致，可以进入评论与画像；
- 内容失败或跳过：保留审计和成本，不计为成功方向探测。

方向的“两篇首轮探测”和公开“已处理图文帖子”只统计已成功处理帖子。失败 `fetch_post` 仍计入
TikHub 成本和方向 ROI 分母，并保留已尝试状态以防重复调用。

## 7. 首轮严格轮转

### 7.1 顺序

首轮使用确定性严格轮转：

```text
d01/post-1
→ d02/post-1
→ d03/post-1
→ d04/post-1
→ d05/post-1
→ d01/post-2
→ d02/post-2
→ ...
```

如果初始活跃方向少于 5，只在实际方向之间轮转。动态新增方向按其持久化初始优先级加入尚未完成
首轮探测的集合。

### 7.2 一次成功帖子探测的最小闭环

一篇帖子只有完成以下流程，才算该方向的一次成功首轮探测：

```text
fetch_post
→ 校验图文类型、post_id 和 author 归属
→ 作者 Evidence Packet
→ fetch_comments 第一页，sort_strategy=like_count
→ 评论者与随页回复者 Evidence Packet
→ 本地无效过滤和账号去重
→ candidate_profile 微批全部结算
→ 更新 provisional Persona 与方向真实收益
```

完成该闭环前，同一 Run 不得执行另一页 `search_posts`。内容失败可以在同一已有搜索前沿中选择
下一篇帖子，但不能越过当前页去预抓新的搜索页。

### 7.3 方向首轮结束

- 每个方向最多完成 2 篇成功图文帖首轮探测；
- 两篇完成后新增唯一 usable Persona 为 0：方向进入低产出淘汰并释放活跃槽位；
- 至少新增 1 个唯一 usable Persona：方向保留并进入自适应 ROI 调度；
- 搜索结果全部耗尽且找不到合法图文帖：方向进入 source exhausted；
- 帖子详情失败、视频漂移或归属错误不占用两篇成功探测名额；
- 释放槽位后 Planner 一次补齐当前空缺，活跃方向始终不超过 5。

## 8. 评论页与 Candidate 结算

### 8.1 首次一页

每篇新帖子首次只抓一页一级评论及随页回复。第一页完成 Candidate 画像和收益结算后，调度器先
轮转其他首轮方向，不为同帖连续预取多页。

### 8.2 一页一个原子调度闭环

每次后续评论调度也只抓一页。该页所有 Candidate 未进入终态前：

- 不创建或执行下一评论页；
- 不把入队 Candidate 数当作收益；
- 不根据尚未结算的 `last_page_gain` 决定停帖或续爬；
- direction 保持 active 或正确的 cooling/action-required 状态。

只有实际新增到本 Run provisional eligible pool 的唯一 usable Persona 计入页收益。rejected、
ambiguous、重复账号、技术失败和帖子作者都不增加评论页收益。

## 9. 自适应阶段

所有活跃方向完成首轮广度探测后，每完成一个原子工作重新计算方向 ROI：

```text
新增唯一 usable Persona
÷
该方向已结算 TikHub 工作调用
```

选择 ROI 最高方向后：

1. 优先给上一页有新增 Persona、仍有 cursor 且尚未 soft pause 的帖子续抓 1 页；
2. 没有可续抓帖子时，从该方向当前搜索前沿选择下一篇图文帖；
3. 当前搜索前沿没有合法未处理帖子时，才请求下一搜索页；
4. 每完成一页评论和 Candidate 结算后重新计算 ROI；
5. 不一次预分配多个帖子、搜索页或评论页。

累计 10 个有效 Persona 或累计 5 页时，帖子进入 soft pause，让新方向和新帖子优先。它们是软
优先级，不是永久上限；广度工作耗尽且 Panel 仍不足 200 时，可以每次恢复一页历史有增益帖子。

## 10. 正式结果与终止权

### 10.1 正常成功结果

collecting 只有两种业务成功结束：

1. provisional eligible Persona 达到 200；
2. 严格证明 evidence exhausted。

达到 200 后不发送新的 TikHub、candidate profile 或 Planner 调用，安全持久化已返回数据，按
稳定发现顺序冻结精确 200 人 Panel。

### 10.2 受限结果

严格 evidence exhausted 且实际有 1–199 人时：

- 冻结实际人数 Panel；
- `sample_target_met=false`；
- 使用实际成功回答生成受限报告；
- UI 和报告明确显示 `N/200` 与证据耗尽；
- 不补造 Persona。

evidence exhausted 继续要求：没有 ready、cooling、action-required 或可恢复 soft-paused 工作；
所有历史方向真正耗尽；成功合法 Planner 扩展明确返回没有新方向。

### 10.3 非研究结论

- transient Provider failure：cooling、继续其他工作或 RetryLater；
- global external failure 或显式 hard budget：action-required 或安全停止；
- internal invariant failure：internal failure；
- cancelled：取消；
- 上述状态均不冻结有限 Panel，不生成受限报告，不冒充 evidence exhausted。

## 11. 公开进度与指标

公开进度只显示：

- 已成功处理图文帖子数；
- 已成功抓取并结算的一级评论页数；
- 当前有效或暂定入选 Persona 数；
- 第 6 阶段完成后的正式 Panel actual size；
- target 200、sample target met 和安全停止/限制状态。

搜索摘要发现数、当前前沿大小、待处理帖子数、Candidate Funnel、关键词、方向、Provider 调用和
成本只进入内部审计。公开“相关帖子”或“已处理帖子”不得读取 Source Snapshot 数、搜索摘要数、
ready post work 数或提前增加的 processed 计数。

collecting 期间 provisional 数不能显示为正式 Panel 人数。`report_ready` 与
`sample_target_met` 保持独立。

## 12. 恢复、幂等与版本

- 保留 outer collecting envelope v3 和 inner CollectionCheckpoint v4；
- 优先在现有 v4 结构内增加严格、有默认拒绝语义的搜索前沿状态；
- 新 Run 使用新的不可变 Config Version；
- 旧 Config Version 和本次失败 Run 不得被新语义恢复；
- search、post、comments、candidate-profile 和 direction-expansion 继续使用 canonical work key；
- 同一 Provider retry cycle 保持稳定 call key；
- 已成功或已结算失败的 Provider 调用恢复时不得重复付费；
- 搜索前沿、帖子尝试状态、评论页 pending Candidate 和方向收益必须 checkpoint round-trip；
- 损坏、重复或互相矛盾的前沿引用在外部调用前 fail closed；
- 本修复不得降低现有熔断、action-required、CAS 恢复或 Candidate 页结算不变量。

## 13. 实现复用边界

应复用：

- 旧 `select_next_work()` 的广度轮转、ROI 和续评论优先语义；
- 旧 `_open_next_post()` 的一页选择一篇帖子语义；
- v4 的 durable work、retry cycle、Provider circuit、动态方向和 recovery；
- 当前 Candidate Profile 微批、页级真实收益结算和 canonical work validation；
- 当前 Provider call ledger、cache 和 Evidence/Persona 幂等写入。

不得：

- 回退整个状态机；
- 使用 `git reset`、`checkout` 覆盖或恢复旧文件；
- 复制旧版硬终止的 30 帖、3 页或 5 页语义；
- 新建第二套 Provider Client、Collector 或 Scheduler；
- 顺手重构无关模块。

## 14. TDD 验收矩阵

### 14.1 搜索前沿

- 一页返回 20 篇合法图文时，只释放 1 篇，不创建 20 个 ready post work；
- 当前页仍有未尝试图文时，不调用下一搜索页；
- 视频、重复和结构非法摘要被跳过；
- 当前页耗尽后才允许使用下一 cursor；
- checkpoint round-trip 后继续同一前沿，不重复搜索或帖子详情调用；
- 前沿引用损坏时外部调用数为 0。

### 14.2 调用顺序

- 一个方向首个搜索成功后，下一个 TikHub 工作是该页帖子的 `fetch_post`，不是下一搜索页；
- 帖子详情成功后，在任何下一搜索页之前执行该帖第一页 `fetch_comments`；
- 第一页 Candidate 未全部结算时，不切换搜索页或评论页；
- 前十个 TikHub 工作不能全部为 `search_posts`；
- 一次真实形态模拟中能够观察到 `search_posts → fetch_post → fetch_comments` 的闭环。

### 14.3 严格轮转

- 五个方向按 d01/post-1 至 d05/post-1，再进入第二轮；
- 某方向帖子内容失败时从已有前沿选下一篇，不抢占其他方向的新搜索页；
- 每方向最多 2 篇成功首轮探测；
- 两篇零 Persona 释放方向槽位；
- 有产出方向保留；
- 多个空槽只调用一次 Planner 补齐；
- 同时 active 方向不超过 5。

### 14.4 帖子状态与指标

- 搜索摘要只增加发现数，不增加成功处理帖子数；
- `fetch_post` 内容失败记录尝试和成本，但不增加成功处理数或两篇探测数；
- 成功图文详情且归属一致才增加成功处理数；
- 同一帖子跨方向或恢复不重复调用；
- 公开帖子数等于成功处理帖子数，不等于 Source Snapshot 或 ready work 数。

### 14.5 评论、画像与自适应

- 新帖子首次只抓一页评论；
- 本页 Candidate 全部结算后才允许下一个调度工作；
- 页收益只统计新增唯一 usable Persona；
- 首轮完成前不因单帖有收益而连续深挖；
- 首轮完成后选择 ROI 最高方向；
- 选中方向优先续一页有增益评论，没有可续页才开新帖子；
- 当前搜索前沿耗尽后才搜下一页；
- soft-paused 帖子只在广度工作不足时每次恢复一页。

### 14.6 终止与回归

- 达到 200 后新的 search/post/comments/profile/Planner 调用均为 0；
- 严格 evidence exhausted 的 1–199 人冻结实际 Panel 并显示 N/200；
- transient/global/internal/cancelled 不冒充 evidence exhausted；
- v4 retry、熔断、action-required、CAS、Candidate 结算和 Panel run-scoped 闭环不回归；
- 旧 Config Version 与失败 Run 不被新 Worker 领取或解释；
- 自动测试不调用真实 TikHub/DeepSeek，不读取或修改冻结数据库。

## 15. 人工真实验证门禁

修复完成后不得直接再次运行完整 200 人研究。必须依次满足：

1. 新失败测试观察 RED；
2. 最小实现转 GREEN；
3. Scheduler、Collector、Recovery、Panel、Worker 与公开进度聚焦回归通过；
4. 完整无外部调用回归通过；
5. `git diff --check` 通过；
6. 只显式暂存本里程碑文件并创建独立 commit；
7. 独立只读审查无 P1/P2；
8. 用户再次批准真实 Provider 调用；
9. 先运行严格受控的最小真实烟雾验证，证明出现
   `search_posts → fetch_post → fetch_comments` 且没有搜索队列膨胀；
10. 烟雾验证通过后，用户才从本地前端提交新的跨领域 Prompt 进行目标 200 人研究。

最小真实烟雾验证的调用范围、停止条件和最大成本必须在执行前单独向用户报告并确认。失败时立即
停止，不得把烟雾验证自动扩张为完整 Run。

## 16. 非目标

本修复不包含：

- 新增数据源或视频帖子；
- 独立二级评论分页；
- 恢复普通 `fetch_account`；
- 改变动态 Persona 维度；
- 修改 Panel 目标 200；
- 统计学代表性声明；
- 多 Worker 或独立数据库任务队列重构；
- 前端视觉重设计；
- 自动修改调度常量；
- 恢复、修改、删除或继续失败 Run；
- 未经批准的真实 TikHub/DeepSeek 调用；
- 清理、重置或覆盖现有 dirty worktree。

## 17. 完成定义

只有同时满足以下条件，本修复才算完成：

- 搜索前沿有界且 checkpoint 可恢复；
- 一页搜索不会批量制造 ready post 工作；
- 首轮方向严格轮转；
- 每篇帖子在新搜索前完成详情、第一页评论和 Candidate 判断；
- 搜索发现、帖子尝试、成功处理和公开计数语义分离；
- 自适应 ROI 与评论 soft pause 继续符合既有 SPEC；
- collecting 只以 target reached 或严格 evidence exhausted 成功结束；
- 聚焦和完整无外部调用回归通过；
- 独立审查无 P1/P2；
- 新 Config Version 服务只执行新 Run；
- 用户批准后的最小真实烟雾验证通过；
- 用户使用新的跨领域 Prompt 完成人工目标 200 真实验证，达到 200 或以可证明的 evidence exhausted 诚实结束。
