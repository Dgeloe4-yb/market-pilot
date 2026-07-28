# Realtime Persona Provider Classification Regression Design

**日期：** 2026-07-28
**状态：** 用户已确认
**适用范围：** Market Pilot 3.0 REDnote realtime Persona pipeline v2
**真实回归 Run：** `11b76bad-87a1-4d65-8675-010364ae6890`

## 1. 目的

本子 SPEC 修复真实 Run 暴露的两个窄缺口：

1. TikHub 单个资源请求的 `400/422` 以及网络协议异常不能继续被笼统记录为
   `unknown`；
2. Collector 已持久化 `technical_failure` checkpoint 后重新抛出的
   `ProviderError`，必须在 collecting Handler 边界转换为稳定的
   `collection_technical_failure`。

本设计补充
`2026-07-28-realtime-persona-failure-boundaries-design.md`，不改变已确认的采集漏斗、
动态 Persona Schema、Panel 目标或调度算法。

## 2. 真实证据

Run `11b76bad-87a1-4d65-8675-010364ae6890` 在 collecting 阶段失败：

- 已安全持久化 77 个相关帖子、18 个评论页和 93 个 accepted Candidate；
- TikHub 成功调用 38 次，最后一次 `fetch_comments` 失败；
- 最后调用被记录为非重试 `unknown`；
- Collector 将 `stop_reason=technical_failure` 持久化后重新抛出错误；
- collecting Handler 没有接住该路径，Worker 最终将公开错误继续记录为
  `unknown`；
- Run 没有进入 screening，也没有冻结 Panel。

现有持久记录只证明错误落入未分类路径，不能证明原始错误一定是某个具体 HTTP
状态或某一种 transport exception。因此实现必须覆盖两类已识别的分类盲区，但不得
把历史 Run 的具体根因过度断言为 `400` 或 `422`。

冻结副本位于：

`collector/.local/frozen-runs/11b76bad-87a1-4d65-8675-010364ae6890/study.frozen.db`

该副本只读，不恢复、不修改、不纳入 Git。

## 3. 错误分类

### 3.1 TikHub `400/422`

TikHub 返回 `400` 或 `422` 时，REDnote Client 将该次调用分类为：

- `code=invalid_response`
- `retryable=false`
- Provider Call 与 usage ledger 保留失败审计

Collector 已有的 operation-local 边界随后负责终结当前搜索页、帖子或评论分页，
并继续其他可运行工作单元。

该规则只应用于 TikHub/REDnote Client。DeepSeek 的 `400/422` 语义不在本补丁中
修改。

### 3.2 HTTP transport/protocol 异常

`httpx.TransportError` 家族中除 timeout 已有专门分类外的异常，统一分类为：

- `code=provider_unavailable`
- `retryable=true`

Client 按现有 `max_retries` 契约重试。重试成功则继续；重试耗尽后仍是 Run-level
`provider_unavailable`，不得降级为局部内容错误。

### 3.3 其他错误

以下现有语义保持不变：

- `401/403` → `authentication_failed`
- `402` → `payment_or_quota_exhausted`
- `408` / timeout → `timeout`
- `429` → `rate_limited`
- `5xx` → `provider_unavailable`
- JSON/DTO 结构不可解释 → `invalid_response`
- 无法安全分类的其他异常 → `unknown`
- `cancelled` 使用既有取消状态机

## 4. Handler 稳定失败边界

Collector 遇到 Run-level `ProviderError` 时，会先通过 `_EnvelopeRepository`
持久化最新 collection checkpoint，再重新抛出。

collecting Handler 必须：

1. 捕获 Collector 重新抛出的 `ProviderError`；
2. 从 Repository 重新读取刚持久化的 collecting envelope；
3. 使用 `_restore_envelope` 严格校验 Query Plan 与 CollectionCheckpoint；
4. 只有 checkpoint 的 `stop_reason` 确为 `technical_failure` 时，抛出
   `StepFailure("collection_technical_failure", durable_envelope)`；
5. 不创建 screening step，不用调用前的旧 checkpoint 覆盖新进度。

如果 durable checkpoint 缺失、格式损坏或没有
`stop_reason=technical_failure`，Handler 不得伪造稳定业务错误，应让不变量错误暴露。

## 5. 对抗性审查

### 5.1 会不会把系统性坏请求全部吞掉？

不会。每次 `400/422` 都保留失败调用和 ledger；Collector 只跳过当前工作单元。
如果所有方向都无法产生安全 Observation，既有规则最终仍以
`technical_failure` 结束，而不是伪装成正常低产出。

### 5.2 会不会增加 Provider 费用？

只有 transport/protocol 异常会按现有配置重试；`400/422` 不重试。补丁不提高
`max_retries`，也不增加新的 Provider operation。

### 5.3 为什么不直接把所有 `unknown` 都当作可恢复？

因为 `unknown` 可能代表尚未识别的系统性故障。只有能明确归类为 TikHub 请求内容
拒绝或网络传输失败的情况才能改变边界，其余 `unknown` 继续停止 Run。

### 5.4 能否恢复这次失败 Run？

不能。它已经按旧语义终止。新代码只验证新 Run；历史 Run 保持冻结审计。

## 6. 非目标

本补丁不包含：

- 修改前端把 Candidate 数显示为 Panel 数的问题；
- 优化 DeepSeek `candidate_profile_batch` 调用次数；
- 修改每帖评论数、方向优先级或 200 人停止条件；
- 恢复任何失败 Run；
- 自动发起真实 TikHub/DeepSeek 调用。

## 7. 验收标准

- TikHub `400/422` 均记录为非重试 `invalid_response`；
- `httpx` 协议/传输异常会重试，并能在下一次成功响应后完成调用；
- Collector 已保存技术失败 checkpoint 后重新抛错，Handler 对外稳定为
  `collection_technical_failure`；
- Handler 使用最新 durable checkpoint，且不进入 screening；
- 鉴权、配额、重试耗尽和未知错误的 Run-level 边界不回退；
- 聚焦测试与完整无外部调用回归通过；
- 代码作为独立里程碑 commit 提交；
- 服务重启后由用户发起一个全新真实 Run 验证。
