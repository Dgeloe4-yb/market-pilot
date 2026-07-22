# Market Pilot 3.0 实时爬取与 Persona Pipeline 总实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement the milestone plans in order. Do not dispatch subagents unless the user separately authorizes delegation. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在最新双语基线上交付 REDnote 实时发现、证据与 Persona 版本化、最多 200 人不可变面板、一人一回答、动态报告、持久任务与可恢复 Worker 的完整 3.0 链路。

**Architecture:** 使用模块化单体、同一个 SQLite 业务库和独立 Python Worker。FastAPI 只负责鉴权、研究草稿/确认、任务查询、取消、Persona 库和报告读取；Worker 通过租约领取持久任务，依次运行 Query Planner、REDnote Client、Evidence/Persona、Panel、Response 和 Report 服务。前端复用现有 `LocaleProvider` 与报告本地化缓存，不建设第二套 locale 基础设施。

**Tech Stack:** Python 3.11 标准库、FastAPI、Pydantic、httpx、SQLite 3.45/FTS5 trigram、React 18、Vite、现有双语与报告本地化模块、Node 内置断言测试。

## Global Constraints

- 子 SPEC `docs/superpowers/specs/2026-07-22-realtime-crawling-pipeline-design.md` 在实时爬取与 Persona Pipeline 范围内优先于总 SPEC。
- 生产默认 `real_only`；不足 200 时使用实际有效 Persona，禁止自动 Mock、`dev_seed` 或人数缩放。
- 首期只处理供应商结构化字段与可直接取得的文本；禁止多模态、OCR、视频/音频理解和字幕抽取。
- 首期 Persona 检索只用关系字段、确定性规则、SQLite FTS5/关键词和必要的 LLM 判断；禁止 Embedding、向量数据库和混合检索。
- `target_size=200`、REDnote 来源确认、真实/自建 Persona 边界、真实成功回答分母和被排除能力都是已冻结产品要求。超时、重试、并发、分页/扩张轮次、软硬预算、缓存/候选保留期、质量阈值、模糊候选上限和代表回答数量属于测试校准参数：先提交版本化 candidate 值，再由获批真实 run 按 M5 的确定性算法生成 calibrated 值；它们不是待定产品决策。
- 不提供暂停按钮或 `paused` 状态；只提供取消、自动重试和进程重启恢复。
- 真实 Persona 核心档案不可由用户编辑；私人标签、备注、分组与核心档案分离；自建 Persona 可编辑且不得进入平台真实库。
- 真实来源原文、人设模拟回答和 Finding 必须是不同类型；模拟回答不得称为原话，也不得写回真实 Persona 核心档案。
- 用户输出不得包含来源账号 ID、真实昵称、单人 IP 属地、主页或原帖直达链接；金额与价格证据必须保留。
- 所有 TikHub 与 DeepSeek 调用必须经过统一客户端，并记录结构化错误和内部用量；普通用户看不到供应商、搜索词、调用次数或内部成本。
- 当前 `collector/data/`、任何 `*.db`、图片、日志、密钥和真实用户内容不得进入 Git。
- 实施以 `origin/main` 的双语基线为起点；不得在当前分叉且脏的 `market-pilot-eng` checkout 直接修改源码。
- 不运行 `git reset --hard`、`git clean` 或 `git add -A`；每次只 stage 本里程碑明确列出的文件。
- 计划中的 commit 步骤只有在用户明确批准“按里程碑 commit”后才执行；push、部署、生产配置和真实 API 成本另有独立确认门。

---

## 1. 执行基线与工作树结论

- 当前父工作树：`D:\market pilot`，分支 `market-pilot-eng`，HEAD `2dc2a64031c2a11b0bbf98343351003c65228934`。
- 当前父工作树有 1 个 tracked 修改：`AGENTS.md`；另有 106 个完全展开的 untracked 文件。它们全部视为其他 Session/用户资产。
- 双语工作树：`D:\market pilot\bilingual.local`，分支 `codex/bilingual-language-switch`，HEAD `e687203b577cef5649cdbb59aa0dc82ff66397f7`，也是当前 `origin/main`。
- 当前父分支相对 `origin/main` 为 18 个仅父分支提交、47 个仅远端提交；不能通过在父工作树直接切分支解决。
- 推荐在用户确认后使用 `superpowers:using-git-worktrees`，从 `origin/main` 创建：
  - 路径：`D:\market pilot\realtime-pipeline.local`
  - 分支：`codex/realtime-persona-pipeline`
- 本文及五份里程碑计划中的路径均为仓库路径；执行时将它们逐一放在推荐 worktree 根目录 `D:\market pilot\realtime-pipeline.local` 下。

## 2. 现状审计摘要

| 链路 | 当前事实 | 3.0 缺口 |
|---|---|---|
| Git/协作 | 父工作树分叉且脏；双语实现已进入 `origin/main` | 必须从最新双语基线创建隔离 worktree |
| 应用库 | `app.db` 只有认证、验证码、session、140 条整包历史报告；`journal_mode=delete`，`foreign_keys=off` | 缺 StudyRun、步骤、租约、证据、Persona、面板、回答、Finding、用量和迁移记录；需 WAL、busy timeout、外键 |
| 旧研究库 | `tesla.db` 有 27 notes、271 comments、293 profiles、205 agents | 只读 legacy 来源；不得整库直接升级平台 Persona |
| 任务 | `collector/api/product.py` 使用 GET `/api/run`、内存 `JOBS` 和 daemon thread | 改为确认后 POST、提交幂等、持久状态、独立 Worker、取消和恢复 |
| Query | `gate.py` 使用 Tesla/平台/竞品词表和失败即拒绝 | 静态范围闸退出正式路径；仅明确指定非 REDnote 来源时一次确认 |
| 采集 | `xhs_pipeline.py` 直接调用供应商，固定关键词、30 帖/80 候选、Top10 评论和 Tesla 过滤 | 统一客户端/DTO；按有效 Persona、预算、时间、低产出和取消停止 |
| 来源存储 | notes/users 使用 `INSERT OR REPLACE`；缓存和证据混在一起 | 缓存、不可变快照、研究观察和正式证据分层 |
| Persona | `gov3_personas.py` 以 richness 非空生成 205 人并硬断言；`user_id` 直接充当身份 | 随机稳定 `persona_id`、来源复合唯一键、证据版本、个人库、自建 Persona、审核迁移 |
| 面板 | `gov3_run.build_panel()` 会从不相关账号 contextual fill 到 200 | 硬条件优先；只用有效相关 Persona；不足 200 不补假、不替换冻结身份 |
| 回答 | contextual prompt 禁止回答“不知道”；坏 JSON 被转成“无相关经验” | 通用回答契约；不确定性是内容，解析/供应商错误是技术状态 |
| 报告 | 固定情绪框架、模拟回答“金句墙”、坏 JSON 生成统计兜底 | 动态观点；Finding/Response/Source 分层；报告失败不得伪造结论 |
| 统计 | `segmentCounts.js` 把分群缩放到 200 | 删除缩放；分母只用实际成功回答数 |
| 脱敏 | 金额被 `XXX`；`mask_agent()` 仍返回原始 `ip` 字段 | 保留金额；用户投影删除账号 ID、昵称、IP 和直达 URL |
| Mock | `load_agents()` 缺库时自动 `dev_seed.ensure_research_db()` | 正式链路显式 `real_only`；Mock 只用于注入式测试/演示 |
| 双语 | 最新基线已有 `LocaleProvider`、冻结运行 locale、报告翻译缓存 | 新 UI/DTO 接入现有机制；不重复建设 locale 状态 |

当前无成本基线：`test_gate.py` 22/22、`test_capability.py` 12/12、`test_answer.py` 10/10、`test_mask.py` 26/26、`test_run.py` 22/22、`test_segmentCounts.mjs` 通过；`test_aggregate.py` 为 24/29；`npm.cmd run build` 通过并有既有大 chunk 警告。上述通过项验证的是旧契约，不代表 3.0 合格。真实 TikHub/DeepSeek 为 `NOT RUN`。

## 3. 五个独立验收计划

| 顺序 | 计划文件 | 可独立验收结果 |
|---:|---|---|
| 1 | `2026-07-22-realtime-persona-pipeline-m1-persistence-worker.md` | 研究草稿/任务/步骤/租约/取消/恢复/幂等和内部用量持久化；API 不再运行长任务 |
| 2 | `2026-07-22-realtime-persona-pipeline-m2-collection-persona.md` | 一次性来源确认、动态 Query Planner、统一 TikHub/DeepSeek 客户端、DTO、实时采集、证据和真实 Persona 版本 |
| 3 | `2026-07-22-realtime-persona-pipeline-m3-panel-response-report.md` | 个人库/自建 Persona、纯文本候选检索、不可变面板、一人一回答、动态 Finding/报告、真实统计和用户投影 |
| 4 | `2026-07-22-realtime-persona-pipeline-m4-bilingual-product-ui.md` | 基于既有 locale 的计划确认、后台状态、取消、历史、Persona 库、全部回答和证据下钻 UI |
| 5 | `2026-07-22-realtime-persona-pipeline-m5-migration-real-validation.md` | 审核迁移、保留清理、重启/幂等 E2E、真实集成与 200 目标研究、参数校准和最终验收报告 |

依赖顺序固定为 M1 → M2 → M3 → M4 → M5。每个里程碑完成聚焦测试后可单独评审；不得跨越尚未通过的前置里程碑。

## 4. SPEC 章节覆盖矩阵

| 子 SPEC 章节 | 当前代码落点 | 实施任务 | 验证 |
|---|---|---|---|
| 1 文档关系 | `AGENTS.md`、两份 SPEC | 总计划全局约束 | 计划自检与 diff review |
| 2 执行摘要 | `gov3_run.py` 旧固定链 | M1–M4 新主链 | fixture 全链路 E2E |
| 3 当前审计 | 本文 §2 | 全里程碑差距闭合 | M5 覆盖矩阵复核 |
| 4 目标/非目标 | 当前无集中配置 | M1 版本化配置和模式门 | 排除项依赖扫描 |
| 5 术语/真实性 | `answer.py`、`aggregate.py` 混用 | M3 类型化 Response/Source/Finding | 类型和投影测试 |
| 6 端到端流程 | GET + daemon thread | M1 Worker + M2/M3 步骤处理器 + M4 UI | 状态 E2E |
| 7 Query/来源确认 | `gate.py` 静态词表 | M2 Preflight/Query Planner | 中英文来源确认矩阵 |
| 8 实时采集 | `xhs_pipeline.py` | M2 Client/DTO/循环/停止/过滤 | fixture + gated real integration |
| 9 Persona 身份/版本 | `gov_profiles`、`gov_agents` | M2 Persona Service | 同账号新版本/不同账号不合并 |
| 10 平台库/个人库 | 当前不存在 | M2 平台库；M3 个人库/自建；M5 审核导入 | 所有权、不可编辑和迁移测试 |
| 11 研究面板 | `build_panel()` contextual fill | M3 FTS5/硬过滤/重排/冻结 | 0、少于 200、正好 200、必选超限 |
| 12 作答/归纳 | `answer.py` 固定四分类 | M3 Response Service/动态标签 | 部分失败、全失败、不确定性 |
| 13 报告/统计 | `aggregate.py`、`segmentCounts.js` | M3 Report Composer；M4 删除缩放 | 分母回算、Finding 链接 |
| 14 展示/脱敏 | `mask.py` | M3 User Projection；M4 证据 UI | 敏感字段矩阵、金额保留 |
| 15 架构 | FastAPI 内线程 | M1 模块化单体 + SQLite + Worker | API 进程不执行 pipeline |
| 16 状态/幂等/取消 | 内存状态 | M1 状态机、租约、检查点 | 双击、过期租约、取消无新调用 |
| 17 用量/预算 | 全局计数器 | M1 ledger；M2/M3 client enforcement | 软停、硬停、重复步骤不重复记账 |
| 18 错误/降级 | 多处吞异常/空串 | M1 错误类型；M2/M3 降级 | provider 错误与无经验分离 |
| 19 数据保留 | 覆盖写/无清理 | M2 不可变快照；M5 保留清理 | 被引用证据不删、候选到期删 |
| 20 Mock/旧路径 | 自动 `dev_seed` | M1 模式门；M5 legacy adapter | production 禁止自动 seed |
| 21 API | `/api/run`、`/api/job`、reports | M1/M2/M3 API；M4 client | 账号所有权与兼容入口 |
| 22 测试策略 | 独立脚本测试 | 各里程碑 TDD；M5 real gates | 聚焦、全量、真实三层结果 |
| 23 验收标准 | 当前未覆盖 | M5 验收脚本与人工审查包 | 逐条 PASS/FAIL/NOT RUN |
| 24 变更清单 | 旧模块 | M1–M4 文件迁移 | git diff 范围检查 |
| 25 冻结边界 | 当前代码违反三项 | M2 来源确认；M3 无向量；依赖扫描 | 禁止能力断言 |
| 26 校准项 | 魔法数字散落 | M1 candidate config；M5 实测生成 calibrated config | 配置版本/审计记录 |
| 27 状态/下一步 | 本计划 | M5 最终交付 | 用户确认与真实成本门 |

## 5. 跨里程碑稳定接口

以下名称在五份计划中保持一致，不得在后续任务改名：

```python
StudyStatus = Literal[
    "queued", "collecting", "screening", "building_panel",
    "answering", "synthesizing", "report_ready",
    "cancel_requested", "cancelled", "failed",
]

ProviderErrorCode = Literal[
    "timeout", "rate_limited", "authentication_failed",
    "payment_or_quota_exhausted", "provider_unavailable",
    "invalid_response", "content_unavailable", "cancelled", "unknown",
]

PersonaType = Literal["real", "custom"]
SourceOrigin = Literal["realtime", "historical_import", "custom", "mock", "dev_seed"]
SelectionReason = Literal["realtime_discovery", "platform_reuse", "user_required", "coverage_fill"]
ResponseStatus = Literal["pending", "retry_wait", "success", "technical_failure"]
```

```python
@dataclass(frozen=True)
class ConfirmedStudyPlan:
    query: str
    source_platform: Literal["rednote"]
    target_constraints: tuple[TargetConstraint, ...]
    required_persona_ids: tuple[str, ...]
    source_confirmation_id: str | None
    output_locale: Literal["en", "zh-CN"]
```

```python
@dataclass(frozen=True)
class PersonaResponseResult:
    response_status: ResponseStatus
    response_text: str
    confidence: Literal["high", "mid", "low", "NA"]
    evidence_refs: tuple[str, ...]
    uncertainty: str
    dynamic_viewpoint_tags: tuple[str, ...]
    persona_type: PersonaType
```

面板必须同时保存：稳定随机 `persona_id`、不可变 `persona_version_id` 和本次临时 `panel_member_id`。`P001` 只能是 `panel_member_id`，不得再被写入 `persona_id`。

## 6. 全局测试层级

1. 日常：固定 DTO fixture、假 TikHub、假模型、临时 SQLite、确定性时钟和错误注入。
2. 里程碑：对应计划列出的 Python/Node 聚焦命令；不访问真实供应商。
3. 完整本地：全部相关 Python 测试、`npm.cmd test`（最新双语基线）与 `npm.cmd run build`。
4. 真实模块集成：必须在用户批准成本后设置显式环境门运行；未运行写 `NOT RUN`。
5. 最终真实研究：目标 200 个有效 Persona，但接受真实限制下不足 200；必须人工审查质量，不能由自动测试代替。

## 7. 授权门

- 创建隔离 worktree/特性分支：等待本轮计划确认。
- 按 M1–M5 里程碑 commit：等待本轮计划确认；即使授权，也只 stage 每个计划列出的文件。
- 第一次真实 TikHub/DeepSeek 成本：M5 执行前另行给出候选 Query、最大请求/Token 上限、预计成本和停止条件，并等待明确确认。
- 修改 `deploy/` 模板、生产配置、push、部署：分别等待明确确认；计划通过本身不等于这些授权。
