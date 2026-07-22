# Market Pilot 3.0 实时 Persona Pipeline M3：面板、回答与报告实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement this plan task-by-task. Do not dispatch subagents unless the user separately authorizes delegation. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 交付用户个人库和自建 Persona、纯文本候选检索、最多 200 人不可变面板、一人一模型调用、部分失败恢复、动态观点/Finding、真实统计、脱敏证据链和可本地化报告。

**Architecture:** M2 的平台真实 Persona 与本次实时发现构成候选池，个人库必选项先占名额；Panel Builder 使用硬条件、FTS5、证据质量和确定性覆盖重排冻结 `StudyPanelSnapshot`。Response Service 为每个面板成员写独立状态；Report Composer 只消费成功回答与已验证证据，保存 Finding/links/report version；User Projection 在 API 边界做 Python 字段裁剪和脱敏。

**Tech Stack:** Python、SQLite FTS5 trigram、M1/M2 Repository/ModelClient、FastAPI、既有 `report_localization.py`、现有 `display_i18n.py`。

## Global Constraints

- 面板总数不得超过 200；硬条件优先；不足 200 不 Mock、不 contextual fill、不展示缺口警告。
- `persona_id` 稳定随机；`persona_version_id` 固定版本；`panel_member_id` 为本次 `P001` 编号。
- “不知道/不相关/没有相关经验”可作为成功回答内容；解析失败、超时、限流耗尽是技术失败。
- 技术失败不进入统计分母；有效不确定回答进入分母。
- 自建 Persona 只能由创建者编辑，不能进入平台库；其 Finding 不能描述为真实用户发现。
- 报告生成失败不得创建统计兜底报告或伪造结论。
- commit 步骤仅在用户批准里程碑 commit 后执行。

---

### Task 1: 增加面板、回答、Finding 和报告 migration 003

**Files:**
- Modify: `collector/research/schema.py`
- Create: `collector/test_panel_report_schema.py`

**Database migration:** migration 003；创建个人 Persona 库、自建 Persona 草稿/版本、面板快照/成员、回答、动态观点、Finding、报告版本和证据关联表。

**Interfaces:**
- Migration version: 3
- Tables: `persona_library_memberships`、`custom_persona_drafts`、`study_panel_snapshots`、`study_panel_members`、`persona_responses`、`findings`、`finding_links`、`report_versions`

- [ ] **Step 1: 写 schema RED 测试**

```python
check("versions", migration_versions(con), [1, 2, 3])
check("personal library", table_names(con) >= {"persona_library_memberships", "custom_persona_drafts"}, True)
check("panel unique", unique_columns(con, "study_panel_members"), {("panel_snapshot_id","persona_id"), ("panel_snapshot_id","panel_member_id")})
check("response unique", unique_columns(con, "persona_responses"), {("study_run_id","panel_member_id")})
```

- [ ] **Step 2: 实现 migration 003**

```sql
CREATE TABLE persona_library_memberships(
  owner_user_id INTEGER NOT NULL,
  persona_id TEXT NOT NULL,
  private_tags_json TEXT NOT NULL DEFAULT '[]',
  private_note TEXT NOT NULL DEFAULT '',
  private_group TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY(owner_user_id,persona_id),
  FOREIGN KEY(owner_user_id) REFERENCES app_users(id),
  FOREIGN KEY(persona_id) REFERENCES personas(id)
);
CREATE TABLE custom_persona_drafts(
  id TEXT PRIMARY KEY,
  owner_user_id INTEGER NOT NULL,
  source_prompt TEXT NOT NULL,
  provided_facts_json TEXT NOT NULL,
  structured_profile_json TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('draft','confirmed','discarded')),
  confirmed_persona_id TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  FOREIGN KEY(owner_user_id) REFERENCES app_users(id),
  FOREIGN KEY(confirmed_persona_id) REFERENCES personas(id)
);
CREATE TABLE study_panel_snapshots(
  id TEXT PRIMARY KEY,
  study_run_id TEXT NOT NULL UNIQUE,
  target_size INTEGER NOT NULL CHECK(target_size=200),
  actual_size INTEGER NOT NULL CHECK(actual_size BETWEEN 0 AND 200),
  config_version TEXT NOT NULL,
  frozen_at TEXT NOT NULL,
  FOREIGN KEY(study_run_id) REFERENCES study_runs(id)
);
CREATE TABLE study_panel_members(
  id TEXT PRIMARY KEY,
  panel_snapshot_id TEXT NOT NULL,
  panel_member_id TEXT NOT NULL,
  persona_id TEXT NOT NULL,
  persona_version_id TEXT NOT NULL,
  persona_type TEXT NOT NULL CHECK(persona_type IN ('real','custom')),
  source_origin TEXT NOT NULL,
  selection_reason TEXT NOT NULL,
  rank_json TEXT NOT NULL,
  UNIQUE(panel_snapshot_id,panel_member_id),
  UNIQUE(panel_snapshot_id,persona_id),
  FOREIGN KEY(panel_snapshot_id) REFERENCES study_panel_snapshots(id),
  FOREIGN KEY(persona_id) REFERENCES personas(id),
  FOREIGN KEY(persona_version_id) REFERENCES persona_versions(id)
);
CREATE TABLE persona_responses(
  id TEXT PRIMARY KEY,
  study_run_id TEXT NOT NULL,
  panel_snapshot_id TEXT NOT NULL,
  panel_member_id TEXT NOT NULL,
  persona_id TEXT NOT NULL,
  persona_version_id TEXT NOT NULL,
  persona_type TEXT NOT NULL,
  response_status TEXT NOT NULL CHECK(response_status IN ('pending','retry_wait','success','technical_failure')),
  response_text TEXT,
  confidence TEXT,
  evidence_refs_json TEXT NOT NULL DEFAULT '[]',
  uncertainty TEXT,
  dynamic_viewpoint_tags_json TEXT NOT NULL DEFAULT '[]',
  attempt_count INTEGER NOT NULL DEFAULT 0,
  error_code TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(study_run_id,panel_member_id),
  FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
  FOREIGN KEY(panel_snapshot_id,panel_member_id)
    REFERENCES study_panel_members(panel_snapshot_id,panel_member_id),
  FOREIGN KEY(persona_id) REFERENCES personas(id),
  FOREIGN KEY(persona_version_id) REFERENCES persona_versions(id)
);
CREATE TABLE findings(
  id TEXT PRIMARY KEY,
  study_run_id TEXT NOT NULL,
  statement TEXT NOT NULL,
  business_implication TEXT NOT NULL,
  evidence_status TEXT NOT NULL,
  scope_text TEXT NOT NULL,
  persona_type_breakdown_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  FOREIGN KEY(study_run_id) REFERENCES study_runs(id)
);
CREATE TABLE finding_links(
  id TEXT PRIMARY KEY,
  finding_id TEXT NOT NULL,
  link_type TEXT NOT NULL CHECK(link_type IN ('supports','contradicts','qualifies')),
  response_id TEXT,
  evidence_id TEXT,
  CHECK(response_id IS NOT NULL OR evidence_id IS NOT NULL),
  FOREIGN KEY(finding_id) REFERENCES findings(id),
  FOREIGN KEY(response_id) REFERENCES persona_responses(id),
  FOREIGN KEY(evidence_id) REFERENCES evidence_items(id)
);
CREATE UNIQUE INDEX finding_links_identity
ON finding_links(
  finding_id,
  link_type,
  COALESCE(response_id,''),
  COALESCE(evidence_id,'')
);
CREATE TABLE report_versions(
  id TEXT PRIMARY KEY,
  report_id INTEGER NOT NULL,
  version_no INTEGER NOT NULL,
  study_run_id TEXT NOT NULL,
  panel_snapshot_id TEXT NOT NULL,
  source_locale TEXT NOT NULL,
  content_json TEXT NOT NULL,
  source_hash TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE(report_id,version_no),
  UNIQUE(study_run_id),
  FOREIGN KEY(report_id) REFERENCES user_reports(id),
  FOREIGN KEY(study_run_id) REFERENCES study_runs(id),
  FOREIGN KEY(panel_snapshot_id) REFERENCES study_panel_snapshots(id)
);
```

- [ ] **Step 3: 验证迁移幂等**

Run: `python test_panel_report_schema.py`

Expected: 全部 PASS；旧 `user_reports` 与 `report_localizations` 保持可读。

---

### Task 2: 实现个人库、真实 Persona 收藏与自建 Persona

**Files:**
- Modify: `collector/research/personas.py`
- Create: `collector/api/personas.py`
- Modify: `collector/api/models.py`
- Modify: `collector/api/app.py`
- Create: `collector/test_persona_library.py`

**Database migration:** 无；服务使用 migration 002–003 的 Persona、个人库和自建 Persona 表。

**Interfaces:**
- `POST /api/personas/{persona_id}/favorite`
- `PATCH /api/personas/{persona_id}/membership` edits private tags/note/group only
- `DELETE /api/personas/{persona_id}/favorite`
- `POST /api/personas/custom/draft`
- `POST /api/personas/custom`
- `PATCH /api/personas/custom/{persona_id}`
- `DELETE /api/personas/custom/{persona_id}`
- `GET /api/personas/library`

- [ ] **Step 1: 写所有权和不可编辑 RED 测试**

```python
r = client.patch(f"/api/personas/{real_id}", json={"profile":{"age":"31-40"}})
check("real profile not editable", r.status_code, 405)
r = client.patch(f"/api/personas/{real_id}/membership", json={"tags":["核心用户"],"note":"复访","group":"价格敏感"})
check("membership editable", r.status_code, 200)
check("core version unchanged", repo.latest_version_id(real_id), original_version_id)
```

第二用户不可读/改第一用户自建 Persona；自建 Persona 不产生 platform membership；删除只影响所有者且历史面板版本仍可读取。

- [ ] **Step 2: 写自建草稿真实性 RED 测试**

假模型尝试补写收入/家庭事实，Python validator 必须丢弃不在用户输入 `provided_facts` 中的具体事实：

```python
draft = service.structure_custom("预算谨慎的学生", provided_facts=["在校学生"], model=fake)
check("keeps provided", draft.facts, ["在校学生"])
check("drops invented income", "月收入" in json.dumps(draft.to_dict(), ensure_ascii=False), False)
```

- [ ] **Step 3: 实现服务与 API**

自建 Persona 保存 `source_origin="custom"`、`owner_user_id` 和新 `persona_version`；每次用户明确 PATCH 创建新版本。收藏真实 Persona 只保存稳定引用和私人 membership 元数据。

- [ ] **Step 4: 运行 GREEN**

Run: `python test_persona_library.py`

Expected: 收藏、私人元数据、自建版本、删除、所有权和真实性测试全部 PASS。

---

### Task 3: 实现纯文本召回、硬过滤和确定性面板冻结

**Files:**
- Create: `collector/research/panel.py`
- Create: `collector/test_panel_builder.py`

**Database migration:** 无；面板构建读取 migration 002 的平台库并冻结到 migration 003 的面板快照表。

**Interfaces:**
- Produces: `PanelBuilder.build(run_id, plan, discovered_persona_ids) -> StudyPanelSnapshot`
- Consumes: platform Persona、当前用户 personal membership、required Persona ids、M2 FTS5 index
- Produces: immutable members with stable persona/version and sequential panel member ids

- [ ] **Step 1: 写硬条件 RED 测试**

```python
panel = builder.build(plan=plan(age="31-40"), candidates=[with_age, age_na, wrong_age])
check("only evidence-backed match", [m.persona_id for m in panel.members], [with_age.id])
check("actual size", panel.actual_size, 1)
check("no mock", any(m.source_origin in ("mock","dev_seed") for m in panel.members), False)
```

`NA`、模型无依据推断和不符合值不能通过硬条件；0 人时创建 actual_size=0 快照并让 run 失败为 `no_valid_persona`，不生成报告。

- [ ] **Step 2: 写上限、必选和稳定排序 RED 测试**

覆盖 37、200、205 个候选；required personal persona 先占位；required > 200 返回 `required_persona_limit_exceeded`；相同输入与 config 输出相同顺序；不同 source account 不因昵称相似永久合并。

- [ ] **Step 3: 实现召回与评分**

FTS 查询仅使用安全双引号 phrase：

```python
def quote_fts_phrase(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'
```

排序 tuple 固定为：硬条件通过 → required → realtime relevance → FTS relevance → evidence quality → source breadth gain → practitioner/account-category penalty → stable persona id。模糊候选最多取 config 的 100 个调用 LLM relevance；无 Embedding 路径。

- [ ] **Step 4: 冻结不可变 snapshot**

一次短事务插入 snapshot 和 members。若相同 run 重试，返回现有 snapshot；技术失败不得替换成员。`selection_reason` 与 `source_origin` 分开保存。

- [ ] **Step 5: 运行 GREEN**

Run: `python test_panel_builder.py`

Expected: 0/37/200/205、required、硬条件、去重和确定性测试全部 PASS。

---

### Task 4: 将 answer.py 升级为通用回答契约和持久 Response Service

**Files:**
- Create: `collector/research/responses.py`
- Modify: `collector/answer.py`
- Replace: `collector/test_answer.py`
- Create: `collector/test_response_service.py`

**Database migration:** 无；回答写入 migration 003 的 `persona_responses`，用量仍写 migration 001 的账本。

**Interfaces:**
- Produces: `build_response_messages(persona_version, evidence, query, persona_type, output_locale) -> list[dict]`
- Produces: `parse_response(payload) -> PersonaResponseResult`
- Produces: `ResponseService.answer_panel(ctx, panel_snapshot_id) -> ResponseSummary`
- Retains: old `answer_one/answer_all` only behind explicit legacy/demo adapter

- [ ] **Step 1: 写通用契约 RED 测试**

```python
parsed = parse_response({
  "response_status":"success", "response_text":"I do not know enough to judge.",
  "confidence":"low", "evidence_refs":["ev_1"], "uncertainty":"insufficient direct experience",
  "dynamic_viewpoint_tags":["needs more evidence"], "persona_type":"real"
})
check("unknown is success", parsed.response_status, "success")
```

坏 JSON/未知 evidence ref/错误 persona_type 返回技术失败，不得改写成“无相关经验”。模型 prompt 禁止创造收入、家庭、使用史、预算等具体事实；自建 Persona prompt 明确“基于用户设定”。

- [ ] **Step 2: 写部分失败和恢复 RED 测试**

10 个成员：7 success、1 success+uncertainty、2 technical failure。断言 8 个成功进入 summary，失败独立保存；Worker 重启后只重试 pending/retry_wait，已 success 不重复模型调用。

- [ ] **Step 3: 实现最小 Response Service**

并发仅由 `ModelClient` 配置控制。每个调用 key 固定为 `run_id:response:panel_member_id:persona_version_id`；写入前校验 panel member/version 未变。最大重试耗尽后 status=`technical_failure`、error_code 结构化。

- [ ] **Step 4: 运行 GREEN**

Run:

```powershell
python test_answer.py
python test_response_service.py
```

Expected: 契约、双语 prompt、部分失败、恢复幂等、自建边界全部 PASS。

---

### Task 5: 实现动态观点、Finding 链接和真实统计

**Files:**
- Create: `collector/research/reporting.py`
- Modify: `collector/induce.py`
- Modify: `collector/aggregate.py`
- Create: `collector/test_report_composer.py`
- Replace: `collector/test_aggregate.py`

**Database migration:** 无；归纳结果写入 migration 003 的 viewpoint、Finding、报告版本及关联表。

**Interfaces:**
- Produces: `ReportComposer.compose(ctx, successful_responses) -> ReportDraft`
- Produces: `validate_report_draft(draft, responses, evidence) -> ValidatedReport`
- Produces: `persist_report_version(...) -> tuple[report_id, report_version_id]`

- [ ] **Step 1: 写真实分母 RED 测试**

```python
stats = compute_viewpoint_stats(success=[r1, r2, unknown], failed=[f1, f2])
check("denominator", stats.denominator, 3)
check("failed excluded", sum(x.count for x in stats.groups), 3)
check("recalculable", all(round(x.count / 3 * 100, 6) == x.percentage for x in stats.groups), True)
```

- [ ] **Step 2: 写 Finding 完整性 RED 测试**

每个 Finding 至少有一个 response link；真实 Persona 支持的 Finding 可进一步链接 source evidence；只有 custom responses 支持时 `finding_kind="user_defined_persona_signal"`，禁止 `real_user_finding`。

模型返回不存在的 response/evidence id、伪造百分比或模拟回答作为 source quote 时 validator 拒绝整份 draft。

- [ ] **Step 3: 实现动态报告领域模型**

```python
@dataclass(frozen=True)
class FindingDraft:
    finding_id: str
    statement: str
    business_implication: str
    evidence_status: Literal["supported","contested","limited"]
    response_links: tuple[tuple[str, Literal["supports","contradicts","qualifies"]], ...]
    evidence_links: tuple[tuple[str, Literal["supports","contradicts","qualifies"]], ...]
    persona_type_breakdown: dict[str, int]
    scope_text: str
```

动态观点只从本次成功回答归纳；不预设正/负/中、购买或决策阶段章节。代表性模拟回答在报告中命名为 `representative_simulated_responses`，不得命名 quote/source quote/金句。

- [ ] **Step 4: 删除伪造 fallback**

`aggregate.generate_report()` 作为 legacy wrapper：坏 JSON 抛出 `invalid_response`，不再返回“statistical fallback”。旧固定情绪函数只保留 demo compatibility，正式 `ReportComposer` 不调用。

- [ ] **Step 5: 持久化 report/user_reports/localization 关系**

同一事务插入 `user_reports`、`report_versions`，更新 `study_runs.report_id/status=report_ready`。`user_reports.report_json` 保存用户投影快照供既有本地化缓存和历史回放；`report_versions` 固定 run/panel/findings 版本关系。写入失败不得发布 report_ready。

- [ ] **Step 6: 运行 GREEN**

Run:

```powershell
python test_report_composer.py
python test_aggregate.py
python -m unittest test_report_localization test_report_persistence -v
```

Expected: 真实分母、Finding link、失败不伪造、自建边界和既有双语本地化全部 PASS。

---

### Task 6: 实现 Python User Projection 并修正金额脱敏

**Files:**
- Create: `collector/research/projection.py`
- Modify: `collector/mask.py`
- Replace: `collector/test_mask.py`
- Create: `collector/test_user_projection.py`

**Database migration:** 无；投影在 API 边界按已有证据/Persona 字段生成，不持久化新的敏感副本。

**Interfaces:**
- Produces: `project_persona(persona_version, membership, locale) -> dict`
- Produces: `project_response(response, locale) -> dict`
- Produces: `project_evidence(evidence, locale) -> dict`
- Produces: `project_report(validated_report, locale) -> dict`

- [ ] **Step 1: 写敏感字段矩阵 RED 测试**

```python
projected = project_evidence(raw_evidence_with_ids_urls_ip_nick_money, "zh-CN")
serialized = json.dumps(projected, ensure_ascii=False)
check("no source account", "account-fixture-001" in serialized, False)
check("no nickname", "测试昵称" in serialized, False)
check("no ip", "广东" in serialized, False)
check("no direct url", "xiaohongshu.com" in serialized, False)
check("money retained", "30多万" in serialized, True)
check("monthly payment retained", "月供2691" in serialized, True)
```

- [ ] **Step 2: 删除金额掩码**

从 `mask.py` 删除 `_MONEY_UNIT/_PRICE_EQ/_MONEY_LABEL/_MONEY_PROMO/_RANGE_HI` 及对应替换；保留手机号、联系方式、二维码、昵称/自称、账号 ID/REDnote ID/URL 的确定性掩码。`mask_agent()` 不得返回 `ip` 字段。

- [ ] **Step 3: 投影严格白名单**

用户 Evidence 只返回：`evidence_id`、`content_type`、`excerpt_masked`、`published_at`、`fetched_at`、`source_unavailable`。Response 返回 simulation 标识、persona type、panel member id、response text、confidence、uncertainty、dynamic tags、evidence ids。任何额外内部字段默认丢弃。

- [ ] **Step 4: 运行 GREEN**

Run:

```powershell
python test_mask.py
python test_user_projection.py
```

Expected: 账号/昵称/IP/URL/联系方式隐藏，金额保持原值，双语投影通过。

---

### Task 7: 增加 Panel/Responses/Report/Evidence API 和所有权校验

**Files:**
- Modify: `collector/api/studies.py`
- Modify: `collector/api/product.py`
- Modify: `collector/api/report_localization.py`
- Create: `collector/test_research_read_api.py`

**Database migration:** 无；只读 API 使用 migration 002–003 的版本化记录，并复用既有报告本地化机制。

**Interfaces:**
- `GET /api/studies/{run_id}/panel`
- `GET /api/studies/{run_id}/responses?cursor={last_seen_response_id}&limit=25`
- `GET /api/studies/{run_id}/report?locale=en|zh-CN`
- `GET /api/studies/{run_id}/evidence/{evidence_id}`
- Existing `GET /api/reports/{report_id}?locale=` remains supported

- [ ] **Step 1: 写 API RED 测试**

覆盖当前用户读取、第二用户统一 404、分页稳定、只返回 success responses、panel 版本固定、evidence 无敏感字段、locale 翻译只改变呈现不重跑研究。

- [ ] **Step 2: 扩展本地化白名单**

`report_localization.py` 只翻译 `core_judgment`、finding statement/implication/scope、recommended_actions、research_boundaries、representative simulated response text；不得翻译或暴露内部 ID、source account、URL、raw evidence、usage、search directions。

- [ ] **Step 3: 实现读取 API 并跑 GREEN**

Run:

```powershell
python test_research_read_api.py
python -m unittest test_report_localization test_report_persistence -v
```

Expected: 所有权、分页、投影、本地化缓存兼容全部 PASS。

---

### Task 8: 接通 M3 Worker 后端全链路

**Files:**
- Modify: `collector/research/handlers.py`
- Create: `collector/test_research_m3_e2e.py`

**Database migration:** 无；全链路验收从空临时库依次应用 migration 001–003。

**Interfaces:**
- `building_panel` handler freezes panel or fails `no_valid_persona`
- `answering` handler persists independent responses and advances if at least one success
- `synthesizing` handler validates/persists report or fails without fallback

- [ ] **Step 1: 写三条 E2E RED 测试**

1. 37 个有效 Persona、34 success、3 technical failure → report_ready，denominator=34，actual panel=37。
2. 0 个 Persona → failed/no_valid_persona，无 report。
3. 5 个 Persona、全部 technical failure → failed/no_successful_response，无 report。

- [ ] **Step 2: 实现 handler 并跑 GREEN**

Run: `python test_research_m3_e2e.py`

Expected: 三条 case 全部 PASS；无 Mock、无缩放、无伪造 fallback。

- [ ] **Step 3: 运行 M3 完整回归**

Run:

```powershell
python test_panel_report_schema.py
python test_persona_library.py
python test_panel_builder.py
python test_answer.py
python test_response_service.py
python test_report_composer.py
python test_aggregate.py
python test_mask.py
python test_user_projection.py
python test_research_read_api.py
python test_research_m3_e2e.py
python test_research_m2_e2e.py
python test_research_m1_e2e.py
```

Expected: 全部 PASS；真实 API 仍为 `NOT RUN`。

- [ ] **Step 4: 里程碑 commit 授权门**

仅在用户已批准里程碑 commit 时执行：

```powershell
git add -- collector/research/schema.py collector/research/personas.py collector/research/panel.py collector/research/responses.py collector/research/reporting.py collector/research/projection.py collector/research/handlers.py collector/api/personas.py collector/api/models.py collector/api/app.py collector/api/studies.py collector/api/product.py collector/api/report_localization.py collector/answer.py collector/induce.py collector/aggregate.py collector/mask.py collector/test_panel_report_schema.py collector/test_persona_library.py collector/test_panel_builder.py collector/test_answer.py collector/test_response_service.py collector/test_report_composer.py collector/test_aggregate.py collector/test_mask.py collector/test_user_projection.py collector/test_research_read_api.py collector/test_research_m3_e2e.py
git commit -m "feat(research): freeze panels and generate traceable reports"
```

Expected: 只包含 M3 文件，不包含数据库、真实报告、API 响应或其他 Session 文件。
