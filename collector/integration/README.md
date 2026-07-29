# 真实 TikHub + DeepSeek smoke

这三个 `unittest` 模块共同描述一份共享、幂等的真实成本单元，不是三份独立 smoke。任一 live 模块先运行，都会复用同一个批准标识哈希目录、SQLite 和成功回执；成功后其余模块只验证各自切片，不会再次调用供应商。

## 成本门

运行前必须同时满足：

- `MP_RUN_REAL_INTEGRATION=1`
- `MP_REAL_TEST_APPROVAL_ID` 是用户在看到当次测试范围、停止条件、预计调用内容、当时有效的 TikHub/DeepSeek 单价，以及按本页硬上限计算的预计最大成本后给出的非空批准标识

批准只对展示价格时的单次范围有效；若供应商价格或调用上限变化，必须重新展示有效单价和预计最大成本，并取得新的批准标识，不能沿用旧批准。

任一变量缺失时，三个 live case 都只报告：

```text
NOT RUN: real API approval gate is closed
```

双门检查发生在凭据加载、输出目录、数据库和 HTTP 客户端初始化之前。门打开后仍会 fail closed 检查 `TIKHUB_KEY` 和现有 DeepSeek key loader；密钥不会打印，也不会写入数据库或回执。

## 正式链路

smoke 使用正式研究链路，而不是绕过 Worker 直接串接客户端：

```text
PreflightService
  -> confirm_draft(execution_mode="integration")
  -> ResearchWorker
  -> collecting -> screening -> building_panel -> answering -> synthesizing
  -> report_ready
```

候选配置明确允许 `integration`，仍拒绝未经校准的 `production`；`fixture` 不能写入正式实时 Persona。smoke 不伪造 `calibrated` 状态，也不修改产品配置文件。

本次研究的配置目标仍是 200 个 Persona；为控制真实 smoke 成本，受保护的 REDnote 客户端只投影最多 1 位作者和 2 位评论者，因此本次 `panel_actual` 必须在 1 至 3 之间。样本不足会明确反映在回执中，不会自动补 Mock。

## 单次批准的硬上限

- TikHub HTTP attempt：search 1、post detail 最多 2、comments page 最多 1、account 最多 5，总计最多 9。
- DeepSeek HTTP attempt：Query Planner 1、Persona response 最多 3、report 1，总计最多 5。
- candidate config overlay 将 provider/model `max_retries` 设为 0，并将并发收紧为 1。
- Persona batch 在首个 timeout 或 provider error 时立即抛出并停止；不会继续后续 Persona 的 reservation 或 HTTP。该 fail-fast 仅属于真实 smoke 的成本边界，不改变生产 `ResponseService` 的部分失败语义。
- 每次 HTTP 前，SQLite 计数器使用短 `BEGIN IMMEDIATE` 事务原子检查 provider、operation、call_key、请求指纹、分类上限和供应商总上限；不同逻辑调用可独立执行，同一逻辑调用不能重复付费。
- 只处理结构化字段和文本；不调用多模态、OCR、转写、Embedding、向量或混合检索，也不自动回退 Mock。

## 数据库核账回执

只有数据库中的 run 达到 `report_ready`，且以下核账全部通过，才会生成成功回执：

- `execution_mode=integration`，run 关联正式 report；
- 每个受保护 HTTP attempt 逐行 JOIN 到唯一的 `provider_calls` 和 `usage_ledger`，provider、operation、attempt_no、final_status 必须一致；
- 每次 TikHub `request_units` 必须精确为 1；每次 DeepSeek input/output tokens 必须与该次受保护 HTTP 响应和 provider call 精确一致；
- panel 目标为 200、实际 1 至 3，所有 panel response 均为成功；
- report version、finding、response/evidence link 完整；
- 每个 real Persona 的全部 PVE evidence 都必须闭合到该 Persona 的同一真实账号，要求 `invalid_count=0` 且 `total=valid`，并至少包含一项账号元数据和一项本人表达；
- screening checkpoint 明确 `used_mock=false`。

回执还固定批准、查询、候选配置、数据库 schema 和 smoke 实现的 SHA-256 摘要。复用已有成功回执时会从数据库重新计算并做精确比较；损坏或过期的回执会被拒绝，且不会因此加载密钥或重新付费。

失败时只写安全错误码、run 状态、attempt 与 usage 聚合，不写供应商响应、真实用户内容、密钥或异常原文。失败 lock 会保留，防止同一批准标识自动重跑；申请新批准前必须先报告已有 attempt 和成本。

## 模块职责

- `test_real_rednote_client.py`：验证 search/detail/comments/account attempt，以及真实 Persona 的账号—内容身份链。
- `test_real_model_client.py`：验证 Query Planner、1 至 3 个成功 Persona response、report 和 token 账本。
- `test_real_pipeline_smoke.py`：运行正式 Worker、migration 001–005、显式 operation guard、Persona batch fail-fast、逐行账本核对、全量 PVE 身份闭环、原子限额、幂等回执、取消零 HTTP 和安全失败锁；其中 8 个离线合同测试不需要真实门或凭据。

## 固定串行命令

必须从 `collector` 目录串行运行，不要并行执行，也不要拆成不同批准标识：

```powershell
python -m unittest integration.test_real_rednote_client integration.test_real_model_client integration.test_real_pipeline_smoke -v
```

默认关闭真实门时，预期共 11 项：8 个离线合同测试通过，3 个 live case 以上述完全相同的原因跳过。

输出只写入仓库内已忽略的 `.local/integration/<approval-id-sha256-prefix>/`。路径不包含原始批准标识；SQLite 可能包含真实公开响应，只能留在 ignored 本地输出中，不得提交 Git。

## 停止条件

任一超时、供应商错误、密钥错误、结构错误、限额耗尽、数据库核账不一致或用户取消都会停止，不自动 Mock，也不继续新的 HTTP。成功后同一批准标识只复用经数据库验证的回执；失败后必须报告实际 attempt/usage，再取得新的批准标识。
