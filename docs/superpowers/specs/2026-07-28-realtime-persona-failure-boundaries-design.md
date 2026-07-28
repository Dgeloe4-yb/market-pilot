# Realtime Persona Failure Boundaries And Run-Scoped Panel Design

**日期：** 2026-07-28
**状态：** 已由用户确认设计方向，待书面审阅
**适用范围：** Market Pilot 3.0 REDnote realtime Persona pipeline v2
**真实回归 Run：** `6252ffc2-7ecb-4288-869a-5d08187b4b8a`

## 1. 目的

本子 SPEC 补充 realtime Persona pipeline 的两条正确性边界：

1. 单个搜索方向、帖子或评论页的内容级失败，不得自动升级成整个 Run 的技术失败；
2. v2 正式 Panel 不得在本 Run 没有有效 Persona 时从全局 Persona 库自动补位。

目标不是让失败消失，而是让失败发生在正确的边界，并确保公开进度、正式 Panel、
Persona Response 和证据链表达同一个真实状态。

## 2. 与现有 SPEC 的关系

本设计是以下文档的收窄补充：

- `2026-07-22-realtime-crawling-pipeline-design.md`
- `2026-07-28-realtime-persona-funnel-scheduler-design.md`

现有上位边界继续有效：

- REDnote-only 真实证据源；
- 不使用 Mock、自建 Persona 或模型生成身份补足人数；
- 真实 Persona 必须有可归属的公开表达；
- Panel 目标仍为 200；
- 不足 200 时保留实际人数；
- Provider 调用必须持久化、可审计、可恢复和幂等；
- `report_ready` 不代表达到 200 人；
- 旧 Config Version Run 不得被新语义恢复执行。

对 2026-07-22 子 SPEC 中“实时采集异常但已有平台库有效 Persona 时允许降级继续”的旧条款，
本补充作出明确收窄：v2 realtime Run 的普通自动 Panel 成员不得使用该降级路径。只有用户显式
指定的 Persona 才继续服从既有 `required_persona_ids` / Custom Persona 契约，且不得被自动补位
逻辑冒充。

本补充不改变产品目标、搜索调度公式、候选画像 Schema 或回答 Prompt。

## 3. 真实 Run 证据

Run `6252ffc2-7ecb-4288-869a-5d08187b4b8a` 的真实状态：

- Query Planner 成功；
- 生成 5 个合法短关键词；
- `target_constraints=[]`；
- 第一个 `search_posts` 返回 `invalid_response`；
- Source Observation 为 0；
- Candidate 为 0；
- Study Persona Profile 为 0；
- screening `persona_count=0`；
- collection `stop_reason=technical_failure`；
- building_panel 却冻结了 12 人；
- 12 人全部来自 `platform_library_reuse`；
- 12 人与本 Run 的 Study Persona Profile 匹配数为 0；
- building_panel 产生 12 次 `panel_relevance` 调用；
- answering 在任何 `persona_response` 调用之前失败；
- 对外错误被降级为 `unknown`。

因此，本次 Run 同时证明了三个断点：

1. `search_posts` 的内容级错误被错误提升为 Run 级终止；
2. v2 PanelBuilder 在 discovered set 为空时进入了旧的全局库补位路径；
3. Panel 冻结时没有验证 real member 与同 Run Study Persona Profile 的闭环。

## 4. 方案比较

### 4.1 方案 A：工作单元局部恢复 + Run-scoped Panel allowlist

在 `search_posts`、`fetch_post`、`fetch_comments` 各自边界处理内容级错误；
PanelBuilder 对 v2 正式 Run 只接受同 Run 已发现、已接受、已画像的 Persona。

优点：

- 错误边界与调度工作单元一致；
- 能继续其他方向或帖子；
- 不会把历史 Persona 冒充成本次采集结果；
- 与 2026-07-28 funnel scheduler SPEC 一致；
- 每条规则都能用确定性单元测试覆盖。

缺点：

- 需要为三个 Provider operation 分别定义状态转移；
- PanelBuilder 需要显式区分 v2 realtime 与旧检索模式。

### 4.2 方案 B：保留顶层 `ProviderError`，增加统一重试

所有 Provider 错误仍由 Collector 顶层捕获，只增加更多重试。

优点：

- 改动较少。

缺点：

- 重试耗尽后仍无法区分当前工作单元和整个 Run；
- 一个坏帖子仍会终止其他方向；
- 无法解决全局 Persona 库补位；
- 容易放大 Provider 调用。

### 4.3 方案 C：只修改公开错误文案

保留现有执行语义，只把 `unknown` 改为更具体的提示。

优点：

- UI 改动最小。

缺点：

- 不修复零采集、错误补位和无效 DeepSeek 调用；
- 公开信息更清楚，但业务结果仍然错误。

### 4.4 选择

采用方案 A。方案 B 和方案 C 只能缓解表象，不能恢复证据链闭环。

## 5. Provider 错误分类

### 5.1 内容级、工作单元可恢复错误

以下错误表示当前 Provider 响应不能安全解释，但不证明其他方向、帖子或分页也不可用：

- `invalid_response`
- `content_unavailable`

它们必须保留原始 Provider Call 审计记录，但不得直接让 Collector 顶层结束整个 Run。

### 5.2 Run 级错误

以下错误代表当前 Run 无法继续安全调用 Provider：

- `authentication_failed`
- `payment_or_quota_exhausted`
- 重试策略耗尽后的 `rate_limited`
- 重试策略耗尽后的 `provider_unavailable`
- 无法安全分类的 `unknown`

它们继续传播到 Collector 顶层，并持久化为技术失败。

### 5.3 取消

`cancelled` 继续使用既有取消状态机，不得转换成内容级跳过或普通技术失败。

### 5.4 Timeout

单次 `timeout` 先服从 Provider Client 的既有重试策略。重试耗尽后按
`provider_unavailable` 的 Run 级语义处理，避免在 Provider 整体不可用时连续消耗所有方向。

## 6. Operation 级状态转移

### 6.1 `search_posts`

当某方向的一个搜索页发生内容级可恢复错误：

- 该 Provider Call 保持 `technical_failure` 审计状态；
- 当前方向标记为不可继续搜索；
- 不创建 Source Snapshot、Observation、Candidate 或 Persona；
- 持久化 checkpoint；
- 调度器选择下一个仍可探测方向；
- 不得用完整原始 Query 或另一个关键词隐式替代失败关键词。

如果其他方向仍可运行，Run 继续。

### 6.2 `fetch_post`

当帖子详情发生内容级可恢复错误：

- 当前 `post_id` 标记为已尝试，防止恢复后重复选择；
- 不持久化不完整或归属不一致的帖子 Evidence；
- 不创建作者 Persona；
- 调度器继续同方向其他帖子或其他方向。

### 6.3 `fetch_comments`

当评论页发生内容级可恢复错误：

- 当前帖子评论分页标记为不可继续；
- 不增加成功评论页计数；
- 已经安全持久化的帖子作者和先前评论 Persona 保留；
- 调度器继续其他帖子或方向。

### 6.4 全部工作单元失败

如果所有方向都因内容级错误或 Run 级 Provider 错误而无法产生任何安全 Source Observation，
最终停止原因必须是 `technical_failure`，不能伪装成真实的 `sources_exhausted` 或
`low_yield`。

如果 Run 已经获得部分安全数据，后续单元失败不回滚已持久化资产；最终报告必须保留实际人数和
采集覆盖限制。

## 7. v2 Panel 来源闭环

### 7.1 普通成员 allowlist

对 production/integration v2 realtime Run，普通 Panel 成员必须同时满足：

1. Persona ID 出现在本 Run screening 的 `persona_ids`；
2. 本 Run `study_candidates.filter_status='accepted'`；
3. Candidate 的 `accepted_persona_id` 与 Persona ID 一致；
4. 存在同 Run、同 Persona ID、同 Persona Version 的 `study_persona_profiles`；
5. `cohort_eligibility` 不为 `contradicted`；
6. 存在本 Persona 自己的可归属 Evidence；
7. 若存在明确硬人群条件，`cohort_eligibility='evidenced'`。

不满足任一条件时，不得进入正式 Panel。

### 7.2 禁止自动全局库补位

v2 realtime Run 的普通 Panel 不得使用以下来源补足人数：

- 全局 Persona FTS 检索结果；
- `platform_library_reuse`；
- 历史 Run 的 Persona；
- 与本 Run 无 Study Persona Profile 的 real Persona；
- 模型相关性评分选出的旧 Persona。

因此 discovered set 为空时：

- 不调用 `panel_relevance`；
- 冻结 `actual_size=0` 的 Panel Snapshot；
- building_panel 以 `no_valid_persona` 失败；
- 不进入 answering。

### 7.3 用户显式要求的 Persona

既有 `required_persona_ids` 不得被普通自动补位逻辑替代。

用户显式要求的 real Persona 如果没有本 Run Study Persona Profile，则以
`required_persona_unavailable` 失败；本补充不新增自动画像或跨 Run 证据迁移。

Custom Persona 继续服从既有显式选择与 NA 规则，但不得在用户未要求时自动加入。

## 8. 冻结前防御性校验

Panel Snapshot 写入同一事务前，必须验证每个将冻结的 real member：

- `persona_id` 与 `persona_version_id` 存在；
- 属于允许的本 Run Candidate；
- 具备同 Run Study Persona Profile；
- `dimension_values_json` 是合法数组；
- `allowed_evidence_refs_json` 是合法字符串数组；
- Evidence refs 不跨 Persona、不跨 Run；
- member 数量等于将写入的 `actual_size`。

任何一项失败：

- 普通 allowlist 过滤后为 0 人时，提交 `actual_size=0` 的空快照并使用
  `no_valid_persona`；
- 已选成员在事务内出现 Persona Version、Study Profile 或 Evidence 边界不一致时，
  回滚非空快照并使用内部 `panel_configuration_mismatch`；
- `panel_configuration_mismatch` 对公开进度统一映射为 `research_step_failed`，不得伪装成
  “没有目标人群”这一业务结论；
- 不调用 `persona_response`；
- 不把 building_panel 标记为 completed。

该校验是防御层，不替代候选筛选和 Panel allowlist。

## 9. 公开进度

公开进度必须反映真实业务状态：

- collection 内容级错误被局部跳过时，仍显示采集进行中；
- 0 个本 Run Persona 时，Panel 人数显示 0；
- building_panel 空面板失败时，阶段 6 显示失败或受限；
- 阶段 7 保持 waiting，不得显示为已经开始后失败；
- 不显示 Provider 名称、内部关键词、错误响应或全局 Persona 库细节；
- 公开原因使用既有安全映射，例如“没有符合证据要求的受访者”。

公开进度不得把 Candidate 数、全局库检索数或历史 Persona 数投影成 Panel 人数。

## 10. 恢复与幂等

- 失败 Provider Call 继续由 `provider_calls` 和 attempt ledger 审计；
- `search_posts` 内容级失败通过当前 direction 的
  `source_exhausted=true, search_cursor=null` 持久化；
- `fetch_post` 内容级失败通过当前 direction 的 `processed_post_ids` 持久化；
- `fetch_comments` 内容级失败通过当前 post 的
  `has_more=false, comment_cursor=null, last_page_gain=0` 持久化；
- Worker 重启后不得重复已终结的失败工作单元；
- 成功 Provider Call 的幂等与 Cache 行为保持不变；
- 已经失败或完成的历史 Run 不重新解释；
- 本次真实失败 Run 只作为回归基线，不恢复、不修改、不清理。

## 11. 验收测试

### 11.1 Provider 工作单元

- d01 `search_posts=invalid_response`，d02 成功：Run 必须继续 d02；
- 某 `fetch_post=content_unavailable`：跳过该帖并处理下一帖；
- 某 `fetch_comments=invalid_response`：保留作者，停止该帖分页并继续；
- `authentication_failed`：立即停止，不调用下一方向；
- `payment_or_quota_exhausted`：立即停止，不调用下一方向；
- 五个方向搜索均内容级失败且 0 Observation：最终 `technical_failure`；
- Worker 恢复后不重复失败工作单元。

### 11.2 Panel

- screening Persona 为 0：冻结空 Panel，0 次 `panel_relevance`，0 次 `persona_response`；
- 全局库存在相关 Persona 但本 Run 为 0：仍为空 Panel；
- accepted Candidate 缺少 Study Persona Profile：不得冻结为成员；
- Study Profile Persona Version 不匹配：不得冻结为成员；
- 同 Run 有 12 个合法 Profile：Panel `actual_size=12`；
- 明确硬条件下 `unknown/contradicted` 不进入；
- 无硬条件时 usable thin Persona 可以进入。

### 11.3 公开进度

- 空 Panel 不回退为 Candidate 数；
- building_panel 失败时 collect_viewpoints 保持 waiting；
- `no_valid_persona` 使用稳定安全文案；
- 公开 DTO 不包含 Provider、关键词、全局库补位或内部错误对象。

## 12. 对抗性审查

### 12.1 会不会因为跳过错误页而掩盖 Provider 整体故障？

不会。只有内容级 `invalid_response/content_unavailable` 局部跳过；鉴权、配额、
Provider 不可用和未知错误仍是 Run 级失败。所有失败调用仍在 ledger 中。

### 12.2 会不会因禁止全局库补位导致 Panel 更小？

会，但这是正确结果。Realtime Panel 声称来自本 Run 的实时证据，因此宁可为 0，也不能把历史
Persona 冒充成本次发现。

### 12.3 能否让全局库 Persona 重新画像后进入？

本补充不实现。该能力需要独立定义跨 Run Evidence 复用、Study Profile 生成和用户同意边界，
不能作为故障修复的隐式行为。

### 12.4 是否应该让 answering 容忍缺少 Study Profile？

不应该。容忍会丢失动态维度和 Evidence allowlist，并让模型在错误证据边界上回答。
正确做法是在 Panel 冻结前拒绝非法成员。

### 12.5 是否需要恢复本次失败 Run？

不需要。Run 已经冻结错误 Panel，恢复会混合旧 checkpoint 和新语义。新实现只用于新 Run；
旧 Run 保持可审计历史。

## 13. 非目标

本补充不包含：

- 调整 200 人目标；
- 调整 5 个方向、帖子上限或评论页上限；
- 新增 Provider；
- 新增独立二级评论接口；
- 修改动态 Persona 维度设计；
- 自动迁移历史 Persona 到新 Run；
- 恢复或删除任何失败 Run；
- 重新执行真实 TikHub/DeepSeek 调用。

## 14. 完成定义

只有同时满足以下条件，修复才算完成：

- 三个 Provider operation 的工作单元错误边界都有 RED→GREEN 测试；
- v2 Panel 只能冻结 Run-scoped 合法成员；
- 0 Persona 不产生 `panel_relevance` 或 `persona_response` 调用；
- Panel 冻结前闭环校验通过；
- 公开进度与正式状态一致；
- Worker 恢复测试通过；
- 相关后端、前端和构建回归通过；
- 使用新 Run 完成人工真实验证；
- 独立审查 Session 未发现 P1/P2 阻断项。
