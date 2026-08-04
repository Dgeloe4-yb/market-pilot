# 真实 TikHub + DeepSeek 验证

本目录有两条用途和成本完全不同的真实验证链路。两者使用不同的授权命名空间，不能互相放行。

## 1. Tiny smoke（最多 1–3 个 Persona）

串行执行：

```powershell
python -m unittest integration.test_real_rednote_client integration.test_real_model_client integration.test_real_pipeline_smoke -v
```

真实调用需要同时设置：

- `MP_RUN_REAL_INTEGRATION=1`
- `MP_REAL_TEST_APPROVAL_ID=<本次 tiny smoke 的批准标识>`

默认关闭时，3 个 live case 会以 `NOT RUN: real API approval gate is closed` 跳过；离线合同测试仍会运行。Tiny smoke 的成本范围由该测试自己的 `SCOPE_LIMITS` 控制，不能用于批准下面的 200 人 Runner。

## 2. Target-200 正式 Runner

入口：

```powershell
python integration/run_real_study.py `
  --query-file .local/real-study/approved-query.txt `
  --target 200 `
  --approval-id <本次批准标识> `
  --output-locale zh-CN
```

正式 Runner 必须使用独立环境变量：

- `MP_RUN_TARGET_200_REAL_STUDY=1`
- `MP_TARGET_200_REAL_STUDY_APPROVAL_ID=<本次批准标识>`
- `MP_TARGET_200_REAL_STUDY_APPROVAL_MANIFEST=<单行 JSON>`

批准清单必须精确绑定：

- `purpose=market-pilot-target-200-real-study`
- 原始 Query 的 SHA-256
- `target=200`
- TikHub 最多 600 次
- DeepSeek 最多 260 次
- DeepSeek 输入 Token 最多 3,000,000
- DeepSeek 输出 Token 最多 1,500,000
- 全 Run 不设置累计墙钟 deadline；停止条件仅来自显式取消、Provider/预算边界、证据耗尽或真实终态
- `config/realtime_pipeline.v3.json` 的 SHA-256
- 当次 TikHub/DeepSeek 价格快照、批准有效期和随机 32 位十六进制 `run_nonce`

Runner 会在读取 Query、创建输出目录、打开数据库、加载凭据或构造 Provider 客户端之前，先检查独立开关、批准标识、用途、静态硬上限和有效期。随后才读取 Query 与 v3 配置并核对摘要。批准标识及其哈希不会写入文件名、SQLite 或 checkpoint；持久化恢复使用非秘密 `run_nonce`、Query 摘要、授权范围摘要和配置摘要。

## 正式链路与硬停止

```text
PreflightService
  -> confirm_draft(execution_mode="integration")
  -> ResearchWorker
  -> collecting -> screening -> building_panel -> answering -> synthesizing
  -> report_ready
```

- 数据库必须严格包含 migrations 001–010。
- 仅允许 REDnote 图文帖子；客户端使用图文搜索/详情契约，并对视频结果再次拒绝。
- 正式 DeepSeek operation 白名单只有 `query_plan`、`query_plan_expand`、`candidate_profile_batch`、`persona_response`、`report_compose`，每项 `max_tokens` 必须与已批准 v3 配置完全一致。
- 每次 DeepSeek HTTP 前，在同一 SQLite reservation 事务中保守预留输入 Token 和该请求的最大输出 Token；当前用量加预留量超过硬上限时，不发送 HTTP。
- 批准清单必须显式声明 `global_run_deadline=false`。Run 的累计墙钟时间不再阻止 Provider reservation、Worker 恢复或阶段推进；单次 Provider 请求仍使用独立超时与有限重试。
- Provider 鉴权、余额/配额、全局故障、硬预算、结构错误或用户取消仍会形成可解释的停止或恢复状态；不自动回退 Mock。

## 隔离、恢复与验收

- Query、SQLite、checkpoint 和回执只能写入 Git 已忽略的 `collector/.local/real-study/`。
- 每个批准清单的 `run_nonce` 对应一个 staging DB；创建 Run 后原子移动到 `<run_id>/study.sqlite`。
- 相同清单只恢复同一 Run；Provider `call_key`、`provider_calls`、`usage_ledger` 和 cache 共同防止恢复后重复逻辑付费。
- `report_ready` 只有在真实 Panel、成功 Persona response、报告分母、Finding 链接和证据归属全部通过数据库审计后才算成功；未达到 200 必须明确标为 incomplete，不能用 Mock 补齐。
- 任何 live-provider 运行前都要重新向用户展示本次 Query、价格快照、全部硬上限和停止条件，并取得当次明确批准。

## 离线验证

以下命令不会打开真实 Provider 闸门：

```powershell
python test_real_study_runner.py
python -m unittest integration.test_real_rednote_client integration.test_real_model_client integration.test_real_pipeline_smoke -v
```

离线验证必须覆盖授权先行、连续运行授权契约、历史截止快照兼容、配置摘要、operation 白名单、原子预算预留、独立数据库、进程重启、幂等 replay 和失败回执。
