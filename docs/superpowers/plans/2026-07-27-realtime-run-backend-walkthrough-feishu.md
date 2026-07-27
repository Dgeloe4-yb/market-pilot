# Realtime Run Backend Walkthrough Feishu Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create and verify a Feishu document that reconstructs Run `32536744-c15c-4495-b8d7-377004fd2b15` from the submitted Query through the traceable report using real code, prompts, TikHub payload mappings, database evidence, counts, flowcharts, and a mind map.

**Architecture:** Keep all sensitive intermediate artifacts inside the ignored worktree path `collector/.local/run-walkthrough-32536744/`. Build one read-only evidence manifest from SQLite, one source-trace manifest from the current checkout, six Mermaid diagrams, and sequential XML chapter payloads. Create the Feishu document skeleton once, append chapters in order, then fetch the completed document and query every whiteboard for visual verification.

**Tech Stack:** Python 3.13, SQLite in URI read-only mode, PowerShell, `rg`, `lark-cli 1.0.66`, Feishu Docx XML, Mermaid whiteboards.

## Global Constraints

- Work only in `D:\market pilot\realtime-pipeline.local`.
- Do not call TikHub or DeepSeek; all provider evidence comes from the existing SQLite database.
- Do not print or persist API keys, tokens, authorization headers, or ignored configuration values.
- Real public REDnote user content may be written to this personal Feishu document as explicitly authorized by the user.
- Add a document warning that the document contains real public user data and must not be shared.
- Do not commit SQLite data, scraped content, user images, provider payloads, generated XML, Mermaid sources, or Feishu command responses.
- Do not modify existing source files or the pre-existing dirty worktree.
- Use only exact-path staging; never use `git add -A`.
- Report `report_ready` separately from the local target of 10 and product target of 200.
- Mark code paths absent from this Run as `本次 NOT RUN`.
- Use actual Prompt strings from source; do not reconstruct or paraphrase them as if verbatim.
- Treat TikHub request units as the only verified cost unit; do not invent a dollar cost.

---

## File Structure

**Committed files**

- Create: `docs/superpowers/plans/2026-07-27-realtime-run-backend-walkthrough-feishu.md` — this execution plan only.

**Ignored local artifacts**

- Create: `collector/.local/run-walkthrough-32536744/extract_evidence.py` — read-only SQLite extractor.
- Create: `collector/.local/run-walkthrough-32536744/evidence.json` — counts, timestamps, state, real examples, and relationship IDs.
- Create: `collector/.local/run-walkthrough-32536744/source_trace.md` — source path/function/Prompt/API/table mapping.
- Create: `collector/.local/run-walkthrough-32536744/document-skeleton.xml` — title, warning, executive summary, and chapter headings.
- Create: `collector/.local/run-walkthrough-32536744/chapters/01.xml` through `22.xml` — ordered chapter payloads.
- Create: `collector/.local/run-walkthrough-32536744/diagrams/01-lifecycle.mmd`.
- Create: `collector/.local/run-walkthrough-32536744/diagrams/02-sequence.mmd`.
- Create: `collector/.local/run-walkthrough-32536744/diagrams/03-tikhub-collection.mmd`.
- Create: `collector/.local/run-walkthrough-32536744/diagrams/04-data-lineage.mmd`.
- Create: `collector/.local/run-walkthrough-32536744/diagrams/05-candidate-funnel.mmd`.
- Create: `collector/.local/run-walkthrough-32536744/diagrams/06-kernel-mindmap.mmd`.
- Create: `collector/.local/run-walkthrough-32536744/create-result.json` — Feishu creation result without credentials.
- Create: `collector/.local/run-walkthrough-32536744/fetch-result.json` — final Feishu read-back.
- Create: `collector/.local/run-walkthrough-32536744/verification.json` — final validation results.

### Task 1: Freeze the Read-Only Evidence Manifest

**Files:**

- Create: `collector/.local/run-walkthrough-32536744/extract_evidence.py`
- Create: `collector/.local/run-walkthrough-32536744/evidence.json`

**Interfaces:**

- Consumes: `collector/.local/local-ten-persona/study.db`, Run ID `32536744-c15c-4495-b8d7-377004fd2b15`.
- Produces: UTF-8 JSON with top-level keys `run`, `steps`, `provider_calls`, `usage`, `sources`, `candidates`, `panel`, `responses`, `report`, `examples`.

- [ ] **Step 1: Create the ignored artifact directory**

Run:

```powershell
New-Item -ItemType Directory -Force `
  "collector\.local\run-walkthrough-32536744\chapters", `
  "collector\.local\run-walkthrough-32536744\diagrams" | Out-Null
```

Verify:

```powershell
git check-ignore -v "collector/.local/run-walkthrough-32536744/evidence.json"
```

Expected: a matching ignore rule; stop if the path is not ignored.

- [ ] **Step 2: Write the extractor with an enforced read-only connection**

The extractor must connect with:

```python
sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
```

It must set `row_factory = sqlite3.Row`, execute `PRAGMA query_only = ON`, and reject any SQL verb outside `SELECT`, `WITH`, or `PRAGMA`.

- [ ] **Step 3: Extract run and step state**

Query `study_runs` and `study_steps` for the target Run. Include status, current step, timestamps, config version, mode, checkpoint JSON, error code, step attempts, leases, and completed checkpoints.

- [ ] **Step 4: Extract provider and usage ledgers**

Group `provider_calls` by `provider`, `stage`, `operation`, and `status`; include row count and `SUM(attempt_count)`. Extract `usage_ledger` by provider/operation with request units and token totals. Do not extract authentication data.

- [ ] **Step 5: Extract source and candidate funnels**

Count and relate:

```text
provider_cache
source_snapshots
study_source_observations
study_candidates
personas
persona_versions
persona_version_evidence
```

Include source type, operation, distinct object IDs, distinct author account IDs, candidate role combinations, filter status/reason, audit stage, account category, target constraint verification, and relevance call coverage.

- [ ] **Step 6: Extract panel, response, and report facts**

Include the frozen panel target/actual sizes, stop reason, successful/failed responses, report version count, finding count, and finding-link types.

- [ ] **Step 7: Extract bounded real examples**

Include:

- the original Query and frozen Query Plan;
- one search-summary/full-post pair for the same `source_object_id`, with both exact lengths and full stored text;
- representative real comment and reply records;
- the accepted Persona, its account snapshot, qualification evidence, response, findings, and links;
- representative rejected and ambiguous candidates grouped by reason.

Do not include unrelated users or every raw provider response.

- [ ] **Step 8: Run the extractor and validate invariants**

Run:

```powershell
python "collector\.local\run-walkthrough-32536744\extract_evidence.py"
```

Required assertions:

```text
TikHub provider_call rows = 480
TikHub succeeded = 478
TikHub technical_failure = 2
study_candidates = 421
accepted candidates = 1
panel actual_size = 1
panel target_size = 200
report status = report_ready
```

If a current read differs, update the document to the current verified value and record the discrepancy; do not force old expected values.

### Task 2: Trace the Actual Code, Prompts, APIs, and Schemas

**Files:**

- Create: `collector/.local/run-walkthrough-32536744/source_trace.md`

**Interfaces:**

- Consumes: the current checkout at commit `bf084fc` plus its pre-existing uncommitted implementation.
- Produces: a source-backed trace organized by the 22 approved chapters.

- [ ] **Step 1: Trace API and state boundaries**

Read and cite exact functions in:

```text
collector/api/studies.py
collector/research/preflight.py
collector/research/handlers.py
collector/research/worker.py
collector/research/repository.py
```

Cover `/preflight`, `/preflight/{draft_id}/source-decision`, `/{draft_id}/confirm`, Run polling, panel, responses, report, and evidence reads.

- [ ] **Step 2: Extract exact Query Planner prompts**

Copy the literal system/user message construction from:

```text
collector/research/query_planner.py:582
collector/research/query_planner.py:633
```

Label `QueryPlanner.plan` as actual when its `provider_calls` ledger row exists. Label `QueryPlanner.expand` as `本次 NOT RUN` when no `query_plan_expand` row exists.

- [ ] **Step 3: Trace all TikHub APIs and field mappings**

Read:

```text
collector/research/rednote_client.py
collector/research/dto.py
collector/research/evidence.py
collector/research/collector_service.py
```

Document these endpoint paths exactly:

```text
/api/v1/xiaohongshu/app_v2/search_notes
/api/v1/xiaohongshu/app_v2/get_image_note_detail
/api/v1/xiaohongshu/app_v2/get_video_note_detail
/api/v1/xiaohongshu/app_v2/get_note_comments
/api/v1/xiaohongshu/app_v2/get_user_info
```

Map request parameters and returned fields to DTO properties and these tables:

```text
provider_calls
provider_cache
source_snapshots
study_source_observations
study_candidates
```

- [ ] **Step 4: Extract exact filter and relevance prompts**

Read:

```text
collector/research/filters.py:98
collector/research/filters.py:386
collector/research/collector_service.py
```

Copy the literal `relevance_filter` messages and JSON schema. Trace deterministic rejection order, target-constraint evidence, literal acceptance, model invocation, and audit persistence.

- [ ] **Step 5: Extract exact response and report prompts**

Read:

```text
collector/research/response_prompt.py
collector/research/responses.py:167
collector/research/reporting.py:1123
collector/api/report_localization.py:511
```

Copy actual system/user messages and schemas for `persona_response` and `report_compose`. Use the provider ledger to decide whether localization was actually called.

- [ ] **Step 6: Trace persistence and table columns**

Read the actual `CREATE TABLE` statements in `collector/research/schema.py` and repository writes in `collector/research/repository.py`. Record only columns touched by this Run.

- [ ] **Step 7: Trace tests**

Map each stage to focused tests under:

```text
collector/test_research_preflight.py
collector/test_research_m2_e2e.py
collector/test_realtime_collection.py
collector/test_provider_clients.py
collector/test_response_service.py
collector/test_report_composer.py
collector/test_research_read_api.py
collector/test_realtime_pipeline_acceptance.py
```

- [ ] **Step 8: Secret-scan the trace**

Run:

```powershell
rg -n -i "api[_-]?key|authorization|bearer|tikhub_key|deepseek_key|access[_-]?token" `
  "collector\.local\run-walkthrough-32536744\source_trace.md"
```

Expected: only explanatory field names, never credential values.

### Task 3: Compose and Validate the Six Diagrams

**Files:**

- Create: `collector/.local/run-walkthrough-32536744/diagrams/*.mmd`

**Interfaces:**

- Consumes: `evidence.json` and `source_trace.md`.
- Produces: six Mermaid sources that are later embedded as `<whiteboard type="mermaid">`.

- [ ] **Step 1: Create the lifecycle flowchart**

Use at most 12 short nodes and include actual quantities at the collection, candidate, panel, and report nodes.

- [ ] **Step 2: Create the backend sequence diagram**

Participants: `用户/前端`, `FastAPI`, `SQLite`, `Worker`, `DeepSeek`, `TikHub`. Show asynchronous worker progression and final polling reads.

- [ ] **Step 3: Create the TikHub collection flowchart**

Show `search_posts → fetch_post → fetch_comments → fetch_account`, with operation counts, cursor behavior, summary/full-text distinction, and storage boundaries.

- [ ] **Step 4: Create the data-lineage ER diagram**

Show the real ID relationships from `study_runs` through provider calls, cache, snapshots, observations, candidates, personas, evidence, panel, responses, findings, links, and report versions.

- [ ] **Step 5: Create the candidate funnel**

Show the exact role/dedup/filter/relevance/acceptance counts and the 391-account-call cost concentration.

- [ ] **Step 6: Create the kernel mind map**

Branches: intent, plan, collection, evidence, filtering, simulated response, report, governance.

- [ ] **Step 7: Syntax-check every Mermaid source**

Run the available Feishu whiteboard parser against each file. If `whiteboard-cli` remains unavailable, embed via `<whiteboard type="mermaid">` and validate each returned whiteboard through `lark-cli whiteboard +query --output_as code`.

### Task 4: Compose the Feishu XML in Approved Timeline Order

**Files:**

- Create: `collector/.local/run-walkthrough-32536744/document-skeleton.xml`
- Create: `collector/.local/run-walkthrough-32536744/chapters/01.xml` through `22.xml`

**Interfaces:**

- Consumes: `evidence.json`, `source_trace.md`, and six Mermaid files.
- Produces: valid Feishu Docx XML with no placeholders.

- [ ] **Step 1: Write the skeleton**

Include the approved title, one red warning callout, Run identity, and executive summary. Do not pre-create the 22 chapter headings because each chapter payload carries its own heading and is appended in timeline order.

- [ ] **Step 2: Write chapters 1–6**

Each chapter file must start with its approved numbered `<h1>` heading. Cover Run identity, lifecycle, Query, zero-cost Preflight, frozen Query Plan, and Worker state progression. Include the exact Query Planner Prompt.

- [ ] **Step 3: Write chapters 7–10**

Cover all TikHub APIs, parameters, field mappings, real counts, summary/full-post example, comments/replies, and account hydration.

- [ ] **Step 4: Write chapters 11–15**

Cover evidence lineage, candidate roles, deterministic filters, target-constraint proof, exact relevance Prompt, and the accepted Persona.

- [ ] **Step 5: Write chapters 16–19**

Cover Panel freeze, target semantics, exact Persona Response Prompt, exact Report Compose Prompt, findings/links, localization status, and frontend read boundaries.

- [ ] **Step 6: Write chapters 20–22 and appendices**

Cover the quantitative retrospective, confirmed implementation problems, kernel mental model, full Prompt index, API/field matrix, table/column matrix, code/test index, state/reason codes, and glossary.

- [ ] **Step 7: Embed all six diagrams**

Use:

```xml
<whiteboard type="mermaid">
MERMAID_SOURCE
</whiteboard>
```

Place each diagram in its relevant chapter, not in a detached gallery.

- [ ] **Step 8: Validate XML and placeholders**

Reject:

```text
TBD
TODO
待补
占位
示例 Prompt
推测 API
```

Escape text content according to the Feishu XML rules while leaving XML tags unescaped.

- [ ] **Step 9: Secret-scan all document payloads**

Search XML for credential-shaped strings and forbidden field names with assigned values. Human-readable mentions of “API Key 不进入文档” are allowed; values are not.

### Task 5: Create the Feishu Document Sequentially

**Files:**

- Create: `collector/.local/run-walkthrough-32536744/create-result.json`

**Interfaces:**

- Consumes: skeleton and ordered chapter XML files.
- Produces: one Feishu Docx URL owned by the authenticated user.

- [ ] **Step 1: Verify Feishu user identity**

Run:

```powershell
lark-cli auth status --json --verify
```

Require `verified=true` and user identity with document create/write scopes.

- [ ] **Step 2: Dry-run skeleton creation**

From the worktree root:

```powershell
lark-cli docs +create --as user `
  --content "@collector/.local/run-walkthrough-32536744/document-skeleton.xml" `
  --dry-run --json
```

Inspect for the expected title and no secret-bearing content.

- [ ] **Step 3: Create the document once**

Run the same command without `--dry-run` and save the JSON success envelope to `create-result.json`. Require `ok=true`; never retry creation blindly after an ambiguous response.

- [ ] **Step 4: Append chapters serially**

Load the actual document ID from the successful creation response:

```powershell
$createResult = Get-Content `
  "collector\.local\run-walkthrough-32536744\create-result.json" `
  -Raw | ConvertFrom-Json
$walkthroughDocId = $createResult.data.document.document_id
if (-not $walkthroughDocId) { throw "Feishu create result has no document_id" }
```

Then append `01.xml` through `22.xml` in lexical order:

```powershell
Get-ChildItem "collector\.local\run-walkthrough-32536744\chapters\*.xml" |
  Sort-Object Name |
  ForEach-Object {
    $relativePayload = $_.FullName.Substring(
      (Get-Location).Path.Length + 1
    ).Replace('\', '/')
    lark-cli docs +update --as user --doc $walkthroughDocId `
      --command append --content "@$relativePayload" --json
    if ($LASTEXITCODE -ne 0) {
      throw "Feishu chapter append failed: $($_.Name)"
    }
  }
```

Require `result=success` or a reviewed `partial_success` before continuing.

- [ ] **Step 5: Record all whiteboard tokens**

Collect `document.new_blocks[]` entries where `block_type=whiteboard`. There must be exactly six non-empty whiteboards.

### Task 6: Read Back and Verify the Finished Document

**Files:**

- Create: `collector/.local/run-walkthrough-32536744/fetch-result.json`
- Create: `collector/.local/run-walkthrough-32536744/verification.json`

**Interfaces:**

- Consumes: the created document URL and six whiteboard tokens.
- Produces: evidence that the delivered document is complete, readable, and internally consistent.

- [ ] **Step 1: Fetch the outline**

Load the actual document URL from `create-result.json`:

```powershell
$createResult = Get-Content `
  "collector\.local\run-walkthrough-32536744\create-result.json" `
  -Raw | ConvertFrom-Json
$walkthroughDocUrl = $createResult.data.document.url
if (-not $walkthroughDocUrl) { throw "Feishu create result has no URL" }
```

Run:

```powershell
lark-cli docs +fetch --as user --doc $walkthroughDocUrl `
  --scope outline --max-depth 3 --detail with-ids --json
```

Assert all 22 numbered chapters and appendices exist in the approved order.

- [ ] **Step 2: Fetch the complete document**

Run:

```powershell
lark-cli docs +fetch --as user --doc $walkthroughDocUrl `
  --detail simple --json
```

Save locally and verify required facts, exact Prompt anchors, API paths, table names, and the privacy warning.

- [ ] **Step 3: Query each whiteboard**

Read the six actual tokens collected from the create/update success envelopes into `$whiteboardTokens`, then run:

```powershell
foreach ($whiteboardToken in $whiteboardTokens) {
  lark-cli whiteboard +query --as user `
    --whiteboard-token $whiteboardToken --output_as code
  if ($LASTEXITCODE -ne 0) {
    throw "Whiteboard query failed for token index $(
      [array]::IndexOf($whiteboardTokens, $whiteboardToken)
    )"
  }
}
```

Require non-empty Mermaid code and the expected diagram type.

- [ ] **Step 4: Cross-check counts**

Compare every numeric claim in the execution summary and funnel against `evidence.json`. Explicitly verify:

```text
480 TikHub calls
478 succeeded
2 technical failures
421 candidates
1 accepted Persona
panel target 200
local calibration target 10
actual panel 1
stop reason soft_budget
```

- [ ] **Step 5: Run final secret and placeholder scans**

Scan the fetched XML for credential patterns and placeholder language. Do not echo matching sensitive values; report only rule name, count, and location.

- [ ] **Step 6: Confirm Git isolation**

Run:

```powershell
git status --short --untracked-files=all
git log -2 --oneline
```

Confirm no ignored run artifact is staged or committed and no pre-existing working-tree file changed.

- [ ] **Step 7: Deliver**

Return the Feishu URL, verified chapter/diagram counts, the evidence basis, and the explicit statement that no new TikHub/DeepSeek call, push, deployment, deletion, or production configuration change occurred.
