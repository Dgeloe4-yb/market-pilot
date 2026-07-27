# Realtime Research Progress Workbench Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the nearly static Market Pilot 3.0 research screen with a truthful, persistent `44 / 56` process workbench whose eight business stages update from real backend data and remain available in History.

**Architecture:** Add a safe public progress projection backed by a per-Run persisted snapshot and revision. The Worker refreshes that projection at real collection checkpoints and terminal transitions; FastAPI exposes an ownership-checked progress endpoint; React polls it at the existing roughly 1.1-second cadence and renders a stable two-pane workbench without exposing providers, models, APIs, prompts, internal operation names, or source account identities.

**Tech Stack:** Python 3.13, FastAPI, SQLite, React 18, React Router, Vite 5, Tailwind v4, Node assertion tests.

## Global Constraints

- Work only in `D:\market pilot\realtime-pipeline.local` on `codex/realtime-persona-pipeline`.
- Preserve the existing 45 tracked modifications and 18 untracked files; never use `git add -A`, `reset`, `clean`, broad formatting, or unrelated refactoring.
- Treat the approved design at `docs/superpowers/specs/2026-07-27-realtime-research-progress-workbench-design.md` as authoritative.
- Use existing locale infrastructure; do not create a second i18n system.
- The desktop layout is stable `44 / 56`; under approximately 1024px use Process / Output view switching.
- Show only real persisted counts. Animate changes between real values; never fabricate total percentages or count growth.
- Keep REDnote source provenance and evidence access, but hide TikHub, DeepSeek, providers, models, APIs, prompts, internal operations, database names, technical stack traces, account IDs, full nicknames, and avatars.
- `report_ready` and sample sufficiency are independent. Support `limited` as a public terminal step state.
- Product target, Run target, actual size, stop reason, and `target_met` must be explicit.
- History shows a final snapshot and does not auto-replay a historical timeline.
- Use polling, not SSE, WebSocket, Redis, Embedding, multimodal processing, or hybrid retrieval.
- All changes follow RED → minimal implementation → GREEN → focused regression.
- Do not run real TikHub or DeepSeek calls without a new explicit cost confirmation.
- Do not commit real scraped data, the SQLite database, local logs, screenshots containing user content, or ignored configuration.

---

## File Structure

### Backend

- Create `collector/research/progress.py`: public eight-stage contract, validation, projection, redaction, and old-Run reconstruction.
- Modify `collector/research/schema.py`: migration 006 for frozen `run_target_size` and `study_progress_snapshots`.
- Modify `collector/research/repository.py`: atomic progress revision persistence, Run target freezing, and progress retrieval.
- Modify `collector/research/collector_service.py`: bounded in-flight collection checkpoints after real batches.
- Modify `collector/research/handlers.py`: refresh public progress at each step boundary.
- Modify `collector/research/worker.py`: refresh terminal, retry, cancel, and failure progress.
- Modify `collector/api/studies.py`: ownership-checked `GET /api/studies/{run_id}/progress`.
- Create `collector/test_research_progress.py`: projection and redaction tests.
- Create `collector/test_research_progress_api.py`: endpoint, ownership, reconstruction, and public-contract tests.
- Modify `collector/test_research_schema.py`: migration and column coverage.
- Modify `collector/test_realtime_collection.py`: mid-collection checkpoint cadence.
- Modify `collector/test_research_m2_e2e.py`: full progress lifecycle.

### Frontend

- Create `src/research/progressState.js`: normalization, revision merge, tab-follow, freshness, and count-delta logic.
- Create `src/research/progressState.test.mjs`: pure state tests.
- Create `src/research/useStudyProgress.js`: live/history progress polling and reconnect behavior.
- Create `src/research/AnimatedMetric.jsx`: animate between real numeric values only.
- Create `src/research/ProgressArtifacts.jsx`: safe current-progress cards and anonymous recent evidence.
- Modify `src/research/api.js`: public progress request.
- Modify `src/research/studyProgress.js`: eight-stage ordering and process/output view helpers.
- Modify `src/research/studyProgress.test.mjs`: stage, tab, and responsive mode tests.
- Modify `src/research/StudyProgress.jsx`: eight-stage timeline.
- Modify `src/research/useStudyRun.js`: share live Run identity with progress polling without creating a second Run.
- Modify `src/research/studyState.js`: retain progress connection and terminal semantics.
- Modify `src/research/studyState.test.mjs`: revision and terminal-state regression coverage.
- Modify `src/pages/Research.jsx`: stable `44 / 56` layout, three output tabs, manual-navigation guard, and mobile switcher.
- Modify `src/pages/ReportView.jsx`: load final progress snapshot for History.
- Modify `src/research/historyState.js`: preserve `study_run_id` for report replay.
- Modify `src/research/historyState.test.mjs`: History progress identity tests.
- Modify `src/i18n/copy.js`: bilingual process, limitation, freshness, and reconnect copy.
- Modify `src/research/copy.test.mjs`: locale coverage.

---

### Task 1: Define the Safe Public Progress Contract

**Files:**
- Create: `collector/research/progress.py`
- Create: `collector/test_research_progress.py`

**Interfaces:**
- Consumes: SQLite rows from `study_runs`, `study_drafts`, `study_steps`, `source_snapshots`, `study_source_observations`, `study_candidates`, `study_panel_snapshots`, `persona_responses`, `findings`, and `finding_links`.
- Produces:
  - `PUBLIC_STEP_IDS: tuple[str, ...]`
  - `PUBLIC_STEP_STATUSES: frozenset[str]`
  - `project_public_progress(con, run_id, now, *, runtime_target_size=None) -> dict`
  - `validate_public_progress(snapshot) -> dict`
  - `public_progress_json(snapshot) -> str`

- [ ] **Step 1: Write the failing contract test**

```python
def test_public_progress_projects_eight_business_steps():
    snapshot = project_public_progress(
        con,
        run_id,
        "2026-07-27T02:21:31.792567Z",
        runtime_target_size=10,
    )
    assert [step["id"] for step in snapshot["steps"]] == [
        "understand_query",
        "plan_research",
        "discover_content",
        "organize_evidence",
        "verify_respondents",
        "build_panel",
        "collect_viewpoints",
        "generate_report",
    ]
    assert snapshot["sample"] == {
        "product_target": 200,
        "run_target": 10,
        "actual": 1,
        "target_met": False,
    }
    assert snapshot["steps"][4]["status"] == "limited"
    assert snapshot["steps"][5]["status"] == "limited"
    assert snapshot["steps"][7]["status"] == "limited"
```

- [ ] **Step 2: Run the contract test to verify RED**

Run:

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python test_research_progress.py
```

Expected: FAIL because `research.progress` does not exist.

- [ ] **Step 3: Add public constants, validation, and canonical JSON**

```python
PUBLIC_STEP_IDS = (
    "understand_query",
    "plan_research",
    "discover_content",
    "organize_evidence",
    "verify_respondents",
    "build_panel",
    "collect_viewpoints",
    "generate_report",
)
PUBLIC_STEP_STATUSES = frozenset(
    {"waiting", "running", "completed", "limited", "failed", "cancelled"}
)

def public_progress_json(snapshot):
    validated = validate_public_progress(snapshot)
    return json.dumps(
        validated,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
```

Validation must reject missing steps, duplicate step IDs, non-integer metrics, negative metrics, unknown statuses, raw account IDs, provider names, API paths, prompt fields, internal operations, and non-finite JSON values.

- [ ] **Step 4: Implement the minimal projector**

The projector must return this top-level shape:

```python
{
    "study_run_id": run_id,
    "revision": 0,
    "mode": "history" if run["status"] in TERMINAL_STATUSES else "live",
    "current_step_id": current_step_id,
    "updated_at": canonical_time,
    "steps": eight_steps,
    "tabs": {
        "progress": True,
        "panel": panel_available,
        "report": report_available,
    },
    "sample": {
        "product_target": product_target,
        "run_target": run_target,
        "actual": actual_size,
        "target_met": target_met,
    },
    "recent_items": recent_items[:5],
}
```

Recent items may contain only:

```python
{
    "stable_label": stable_public_label(first_seen_sequence),
    "source_platform": "rednote",
    "source_type": "post",
    "excerpt": normalized_excerpt[:160],
    "evidence_id": evidence_id,
    "fetched_at": fetched_at,
}
```

`first_seen_sequence` is the stable row number of the account's earliest observed source within the Run, ordered by durable observation time and row ID. `stable_public_label` formats that number as `#A31`; it must not hash, encode, expose, or be reversible to the source account ID.

- [ ] **Step 5: Add the real Case fixture assertions**

The sanitized fixture must assert:

```python
assert metrics["content_count"] == 32
assert metrics["evidence_count"] == 954
assert metrics["candidate_count"] == 421
assert metrics["accepted_count"] == 1
assert metrics["ambiguous_count"] == 333
assert metrics["response_success_count"] == 1
assert metrics["finding_count"] == 2
assert metrics["finding_link_count"] == 4
```

The fixture contains counts and sanitized excerpts only; it must not contain real scraped payloads.

- [ ] **Step 6: Run the focused tests to verify GREEN**

```powershell
python test_research_progress.py
```

Expected: PASS with no network calls.

- [ ] **Step 7: Commit Task 1**

```powershell
git add -- collector/research/progress.py collector/test_research_progress.py
git commit -m "feat(research): define public progress projection"
```

---

### Task 2: Persist Progress Revisions and Freeze the Run Target

**Files:**
- Modify: `collector/research/schema.py`
- Modify: `collector/research/repository.py`
- Modify: `collector/api/studies.py`
- Modify: `collector/test_research_schema.py`
- Modify: `collector/test_research_progress.py`
- Modify: `collector/test_study_api.py`

**Interfaces:**
- Consumes: `project_public_progress`, `validate_public_progress`, and the runtime `PipelineConfig`.
- Produces:
  - `study_runs.run_target_size`
  - `study_progress_snapshots(study_run_id, revision, snapshot_json, updated_at)`
  - `StudyRepository.get_progress_snapshot(run_id) -> dict | None`
  - `StudyRepository.refresh_progress_snapshot(run_id, now, *, runtime_target_size=None) -> dict`
  - `StudyRepository.confirm_draft(user_id, draft_id, plan, idempotency_key, execution_mode, now, required_persona_ids=(), required_persona_limit=None, run_target_size=None) -> dict`

- [ ] **Step 1: Write failing migration tests**

Add expectations:

```python
assert "run_target_size" in EXPECTED_COLUMNS["study_runs"]
assert EXPECTED_COLUMNS["study_progress_snapshots"] == [
    "study_run_id", "revision", "snapshot_json", "updated_at",
]
assert "study_progress_snapshots" in EXPECTED_TABLES
assert "study_progress_snapshots" in RESEARCH_TABLES
```

Add a migration test that starts from migration 005, applies migration 006, and proves existing Run rows remain intact with `run_target_size IS NULL`.

- [ ] **Step 2: Run schema tests to verify RED**

```powershell
python test_research_schema.py
```

Expected: FAIL because migration 006 and the new table do not exist.

- [ ] **Step 3: Add migration 006 without altering migration 005**

Append migration 006 after the existing uncommitted migration 005:

```sql
ALTER TABLE study_runs ADD COLUMN run_target_size INTEGER
  CHECK(run_target_size IS NULL OR run_target_size > 0);

CREATE TABLE study_progress_snapshots(
  study_run_id TEXT PRIMARY KEY,
  revision INTEGER NOT NULL CHECK(revision >= 1),
  snapshot_json TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  FOREIGN KEY(study_run_id) REFERENCES study_runs(id)
);
```

Do not reformat, reorder, or stage the pre-existing migration 005 work beyond the exact overlapping hunk required to append migration 006.

- [ ] **Step 4: Write failing repository revision tests**

```python
first = repo.refresh_progress_snapshot(run_id, T1, runtime_target_size=10)
unchanged = repo.refresh_progress_snapshot(run_id, T2, runtime_target_size=10)
insert_sanitized_candidate(con, run_id, status="ambiguous")
second = repo.refresh_progress_snapshot(run_id, T3, runtime_target_size=10)
assert first["revision"] == 1
assert unchanged["revision"] == 1
assert second["revision"] == 2
assert repo.get_progress_snapshot(run_id) == second
```

Also prove idempotent Run confirmation freezes:

```python
created = repo.confirm_draft(
    user_id, draft_id, plan, key, "integration", T1, (), 200, 10
)
replayed = repo.confirm_draft(
    user_id, draft_id, plan, key, "integration", T2, (), 200, 10
)
assert created["run_target_size"] == 10
assert replayed["id"] == created["id"]
```

Use explicit signature names in the implementation:

```python
def confirm_draft(
    self,
    user_id,
    draft_id,
    plan,
    idempotency_key,
    execution_mode,
    now,
    required_persona_ids=(),
    required_persona_limit=None,
    run_target_size=None,
):
```

- [ ] **Step 5: Implement atomic revision persistence**

Inside `BEGIN IMMEDIATE`:

1. Read the owned Run.
2. Resolve `run_target_size` from the frozen column.
3. Only for an old Run whose frozen column is null, accept `runtime_target_size` when the runtime `config_version` exactly equals the Run `config_version`.
4. Project and validate the snapshot.
5. Canonically serialize the projected payload without `revision` and `updated_at`.
6. If that payload equals the persisted payload, return the existing snapshot without changing `revision` or `updated_at`.
7. Otherwise set `revision = existing_revision + 1`, serialize, and upsert.
8. Commit.

Do not parse a target from a config-version string and do not hard-code a Run ID.

- [ ] **Step 6: Freeze `valid_persona_limit` at confirmation**

Update `confirm_study` to pass both limits:

```python
run = repo.confirm_draft(
    user["id"],
    draft_id,
    plan,
    body.idempotency_key,
    body.execution_mode,
    _now(),
    list(body.required_persona_ids),
    int(config.panel.target_size),
    int(config.valid_persona_limit),
)
```

Update every internal idempotent replay call to compare the same frozen target.

- [ ] **Step 7: Run focused schema and repository tests**

```powershell
python test_research_schema.py
python test_research_progress.py
python test_study_api.py
```

Expected: all PASS.

- [ ] **Step 8: Commit Task 2 with only confirmed overlapping files**

Before staging, inspect:

```powershell
git diff -- collector/research/schema.py collector/research/repository.py collector/api/studies.py
```

Stage only Task 2 hunks and tests. If a file contains inseparable pre-existing edits in the same hunk, stop and reconcile ownership instead of staging the whole file blindly.

```powershell
git commit -m "feat(research): persist public progress revisions"
```

---

### Task 3: Emit Truthful Progress During Worker Execution

**Files:**
- Modify: `collector/research/collector_service.py`
- Modify: `collector/research/handlers.py`
- Modify: `collector/research/worker.py`
- Modify: `collector/research/repository.py`
- Modify: `collector/test_realtime_collection.py`
- Modify: `collector/test_research_m2_e2e.py`
- Modify: `collector/test_research_progress.py`

**Interfaces:**
- Consumes: repository checkpoint writes and public progress refresh.
- Produces:
  - `RealtimeCollector._maybe_save_progress(ctx, state, *, force=False)`
  - progress refresh at Run creation, batch checkpoints, step completion, retry wait, cancel, failure, and report-ready.

- [ ] **Step 1: Write the failing mid-collection test**

Use a fake repository that records checkpoint calls:

```python
collector.collect(context)
assert recorded_public_revisions[0]["candidate_count"] < recorded_public_revisions[-1]["candidate_count"]
assert recorded_public_revisions[-1]["candidate_count"] == expected_candidates
assert all(
    left["revision"] < right["revision"]
    for left, right in pairwise(recorded_public_revisions)
)
```

The test must prove at least one public revision is written before the collecting step finishes.

- [ ] **Step 2: Run collection tests to verify RED**

```powershell
python test_realtime_collection.py
```

Expected: FAIL because collection only saves a durable checkpoint at round boundaries.

- [ ] **Step 3: Add bounded progress checkpointing**

Add a monotonic, injected-clock-based guard:

```python
def _maybe_save_progress(self, ctx, state, *, force=False):
    now = self.clock.now()
    previous = state.get("_public_progress_saved_at")
    if not force and previous is not None:
        if (now - previous).total_seconds() < 1:
            return None
    state["_public_progress_saved_at"] = now
    return self._save_checkpoint(ctx, state, None)
```

Call it:

- after a search page is persisted;
- after a post candidate bundle is completed;
- after every tenth candidate decision;
- after a new Persona is accepted;
- after expansion adds search directions;
- with `force=True` before returning a stop reason.

Exclude `_public_progress_saved_at` from `CollectionCheckpoint.to_dict()`.

- [ ] **Step 4: Refresh projection in repository transactions**

After the underlying durable state changes, refresh the progress snapshot in the same transaction where practical:

```python
self._refresh_progress_snapshot_in_transaction(
    con,
    run_id,
    now,
    runtime_target_size=None,
)
```

Required boundaries:

- `save_step_checkpoint`;
- `complete_step`;
- retry scheduling;
- cancel request and final cancellation;
- terminal failure;
- report-ready.

An old lease owner must fail before it can write a new progress revision.

- [ ] **Step 5: Map technical outcomes to public states**

The projector maps:

```python
PUBLIC_LIMIT_REASONS = {
    "soft_budget": "collection_limit_reached",
    "hard_budget": "collection_limit_reached",
    "low_yield": "available_evidence_exhausted",
    "provider_unavailable": "some_sources_unavailable",
    "no_valid_persona": "no_verified_respondents",
    "no_successful_response": "no_completed_viewpoints",
}
```

These values are stable product keys. Provider names and operation codes must not enter `snapshot_json`.

- [ ] **Step 6: Run focused Worker tests**

```powershell
python test_realtime_collection.py
python test_research_m2_e2e.py
python test_research_progress.py
```

Expected: all PASS and no network calls.

- [ ] **Step 7: Commit Task 3**

Stage only verified Task 3 hunks:

```powershell
git commit -m "feat(research): publish live worker progress"
```

---

### Task 4: Expose an Ownership-Checked Progress API

**Files:**
- Modify: `collector/api/studies.py`
- Create: `collector/test_research_progress_api.py`
- Modify: `collector/test_research_read_api.py`

**Interfaces:**
- Consumes: `StudyRepository.get_progress_snapshot` and `refresh_progress_snapshot`.
- Produces: `GET /api/studies/{study_run_id}/progress`.

- [ ] **Step 1: Write failing API tests**

```python
response = client.get(
    f"/api/studies/{run_id}/progress",
    cookies=owner_cookie,
)
assert response.status_code == 200
body = response.json()
assert body["study_run_id"] == run_id
assert len(body["steps"]) == 8
assert body["sample"]["run_target"] == 10
```

Ownership tests:

```python
assert client.get(url).status_code == 401
assert client.get(url, cookies=other_cookie).status_code == 404
```

Leak test:

```python
serialized = json.dumps(body, ensure_ascii=False).lower()
for forbidden in (
    "tikhub",
    "deepseek",
    "/api/v1/",
    "fetch_account",
    "relevance_filter",
    "provider_calls",
    "prompt",
    source_account_id.lower(),
):
    assert forbidden not in serialized
```

- [ ] **Step 2: Run API tests to verify RED**

```powershell
python test_research_progress_api.py
```

Expected: FAIL with 404 because the endpoint does not exist.

- [ ] **Step 3: Implement the endpoint**

```python
@router.get("/{study_run_id}/progress")
def study_progress(study_run_id: str, user=Depends(current_user)):
    repo = _repository()
    run = repo.get_run_for_user(user["id"], study_run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="study_not_found")
    snapshot = repo.get_progress_snapshot(study_run_id)
    if snapshot is None:
        config = PipelineConfig.load_runtime()
        runtime_target = (
            int(config.valid_persona_limit)
            if config.config_version == run["config_version"]
            else None
        )
        snapshot = repo.refresh_progress_snapshot(
            study_run_id,
            _now(),
            runtime_target_size=runtime_target,
        )
    return snapshot
```

The endpoint is read-only when a snapshot exists. Live snapshots are refreshed by the Worker, not by frontend polling. For terminal History, return the persisted final snapshot unless it is missing. A missing old snapshot is reconstructed once and persisted.

- [ ] **Step 4: Add response size and recent-item limits**

Tests must assert:

```python
assert len(body["recent_items"]) <= 5
assert len(response.content) < 100_000
```

The endpoint returns no raw provider response or full account profile.

- [ ] **Step 5: Run focused API tests**

```powershell
python test_research_progress_api.py
python test_research_read_api.py
python test_study_api.py
```

Expected: all PASS.

- [ ] **Step 6: Commit Task 4**

```powershell
git add -- collector/test_research_progress_api.py collector/test_research_read_api.py
git commit -m "feat(api): expose safe study progress"
```

Add `collector/api/studies.py` to the commit only after inspecting and selecting the Task 4 hunk around the new endpoint.

---

### Task 5: Add Frontend Progress State and Polling

**Files:**
- Create: `src/research/progressState.js`
- Create: `src/research/progressState.test.mjs`
- Create: `src/research/useStudyProgress.js`
- Modify: `src/research/api.js`
- Modify: `src/research/useStudyRun.js`
- Modify: `src/research/studyState.js`
- Modify: `src/research/studyState.test.mjs`
- Modify: `package.json`

**Interfaces:**
- Consumes: `GET /api/studies/{run_id}/progress`.
- Produces:
  - `researchApi.progress(runId)`
  - `normalizeProgress(value)`
  - `mergeProgress(previous, next)`
  - `metricDelta(previous, next, key)`
  - `useStudyProgress({ runId, mode })`

- [ ] **Step 1: Write failing pure-state tests**

```javascript
const first = normalizeProgress(progressFixture({ revision: 4, accepted: 1 }))
const stale = mergeProgress(first, progressFixture({ revision: 3, accepted: 0 }))
assert.deepEqual(stale, first)

const next = mergeProgress(first, progressFixture({ revision: 5, accepted: 2 }))
assert.equal(next.revision, 5)
assert.equal(metricDelta(first, next, 'accepted_count'), 1)
```

Also assert terminal snapshots cannot regress to live and that `limited` remains `limited`.

- [ ] **Step 2: Add the test script and verify RED**

Add:

```json
"test:research-progress": "node src/research/progressState.test.mjs"
```

Also insert `node src/research/progressState.test.mjs` into the existing main `test` command so `npm.cmd test` cannot skip this regression file.

Run:

```powershell
npm.cmd run test:research-progress
```

Expected: FAIL because `progressState.js` does not exist.

- [ ] **Step 3: Implement normalization and revision merge**

```javascript
export function mergeProgress(previous, nextValue) {
  const next = normalizeProgress(nextValue)
  if (!previous) return next
  if (next.revision <= previous.revision) return previous
  if (previous.mode === 'history' && next.mode !== 'history') return previous
  return next
}
```

Reject unknown step IDs, duplicate steps, invalid status, negative metrics, non-integer revision, and more than five recent items.

- [ ] **Step 4: Add the API method**

```javascript
progress: (id) => request(`/api/studies/${segment(id)}/progress`),
```

Extend the existing API request-path assertion without rewriting its current execution-mode changes.

- [ ] **Step 5: Implement `useStudyProgress`**

The hook returns:

```javascript
{
  progress,
  loading,
  connection: 'connected' | 'reconnecting' | 'stale',
  error,
}
```

Behavior:

- poll immediately, then after 1100ms while mode is live;
- stop after a history snapshot;
- network failure sets `reconnecting` and retains the last snapshot;
- successful recovery replaces the snapshot by revision;
- unmount clears the timer;
- no call occurs without `runId`.

- [ ] **Step 6: Keep Run creation single-flight**

`useStudyRun` remains the only owner of preflight, confirmation, cancellation, and Run creation. `useStudyProgress` is read-only and consumes `state.runId`; it must never call confirm or create a Run.

- [ ] **Step 7: Run focused frontend state tests**

```powershell
npm.cmd run test:research-progress
node src/research/studyState.test.mjs
```

Expected: PASS.

- [ ] **Step 8: Commit Task 5**

```powershell
git commit -m "feat(research): poll persistent study progress"
```

Stage only the new files and verified Task 5 hunks in existing dirty files.

---

### Task 6: Build the Eight-Stage Process Timeline

**Files:**
- Create: `src/research/AnimatedMetric.jsx`
- Modify: `src/research/studyProgress.js`
- Modify: `src/research/studyProgress.test.mjs`
- Modify: `src/research/StudyProgress.jsx`
- Modify: `src/i18n/copy.js`
- Modify: `src/research/copy.test.mjs`

**Interfaces:**
- Consumes: normalized public progress from `useStudyProgress`.
- Produces:
  - `PROCESS_STEP_IDS`
  - `stepTone(status)`
  - `shouldAutoOpenStep(previous, next, manuallyOpened)`
  - `AnimatedMetric({ value, previousValue, reducedMotion })`
  - `StudyProgress({ progress, connection, onCancel, history })`

- [ ] **Step 1: Write failing timeline helper tests**

```javascript
assert.deepEqual(PROCESS_STEP_IDS, [
  'understand_query',
  'plan_research',
  'discover_content',
  'organize_evidence',
  'verify_respondents',
  'build_panel',
  'collect_viewpoints',
  'generate_report',
])
assert.equal(stepTone('limited'), 'warning')
assert.equal(stepTone('completed'), 'complete')
assert.equal(
  shouldAutoOpenStep('discover_content', 'organize_evidence', new Set()),
  'organize_evidence',
)
```

- [ ] **Step 2: Run the timeline tests to verify RED**

```powershell
node src/research/studyProgress.test.mjs
```

Expected: FAIL because the eight-stage helpers do not exist.

- [ ] **Step 3: Implement real-value animation**

`AnimatedMetric` rules:

```javascript
const start = Number.isInteger(previousValue) ? previousValue : value
const end = Number.isInteger(value) ? value : start
```

- first render shows `end` immediately;
- reduced-motion shows `end` immediately;
- later changes animate for 300–500ms;
- downward corrections animate and show a localized “data refined” label;
- no timer runs when `start === end`.

- [ ] **Step 4: Replace the single status card with the timeline**

Render all eight steps in order. Each card has:

- status icon;
- localized title;
- one-line summary;
- current metrics;
- delta badges;
- last updated time;
- expand/collapse button.

Only the current stage auto-opens. Completed stages default closed. `limited` opens once and uses an amber treatment. Future stages remain visible but muted.

- [ ] **Step 5: Add bilingual copy through the existing locale tree**

Add keys under the current research namespace for:

- eight titles and summaries;
- statuses;
- limitation reasons;
- “recently updated”;
- “still processing”;
- “taking longer than usual”;
- “data refined”;
- “view evidence”;
- “research continues in the background”.

Do not embed a second translation object in the component.

- [ ] **Step 6: Run focused timeline and copy tests**

```powershell
node src/research/studyProgress.test.mjs
node src/research/copy.test.mjs
```

Expected: PASS.

- [ ] **Step 7: Commit Task 6**

```powershell
git commit -m "feat(research): render eight-stage study timeline"
```

---

### Task 7: Build the `44 / 56` Output Workbench

**Files:**
- Create: `src/research/ProgressArtifacts.jsx`
- Create: `src/research/progressArtifactsState.js`
- Create: `src/research/progressArtifactsState.test.mjs`
- Modify: `src/pages/Research.jsx`
- Modify: `src/research/PersonaLibrary.jsx` only if an existing prop boundary is required; otherwise leave it untouched.
- Modify: `package.json`

**Interfaces:**
- Consumes: public progress, existing `PersonaCluster`, existing `Result`, and existing evidence access.
- Produces:
  - `OUTPUT_TABS = ('progress', 'panel', 'report')`
  - `defaultOutputTab(progress, history) -> string`
  - `nextOutputTab({ requested, progress, userNavigated }) -> string`
  - `ProgressArtifacts({ progress, onOpenEvidence })`

- [ ] **Step 1: Write failing tab-follow tests**

```javascript
assert.equal(defaultOutputTab(progressAt('verify_respondents'), false), 'progress')
assert.equal(defaultOutputTab(progressAt('collect_viewpoints'), false), 'panel')
assert.equal(defaultOutputTab(progressAt('generate_report'), false), 'report')
assert.equal(defaultOutputTab(reportReadyProgress(), true), 'report')

assert.equal(nextOutputTab({
  requested: 'panel',
  progress: reportReadyProgress(),
  userNavigated: true,
}), 'panel')
```

- [ ] **Step 2: Add and run the focused test script**

```json
"test:research-artifacts": "node src/research/progressArtifactsState.test.mjs"
```

Also insert `node src/research/progressArtifactsState.test.mjs` into the existing main `test` command.

```powershell
npm.cmd run test:research-artifacts
```

Expected: FAIL because the state module does not exist.

- [ ] **Step 3: Implement the three-tab state**

Tabs:

- `progress` is always enabled;
- `panel` enables when the backend says `tabs.panel`;
- `report` enables when the backend says `tabs.report`;
- new content sets a badge;
- a manual tab choice sets `userNavigated=true`;
- automatic following resumes only for a new Run.

- [ ] **Step 4: Build safe current-progress artifacts**

`ProgressArtifacts` renders:

- source count cards;
- evidence distribution;
- respondent funnel;
- sample target card;
- recent anonymous excerpts;
- limitation explanations.

It must render only fields in the public progress contract. It must not accept raw provider responses or source account IDs as props.

- [ ] **Step 5: Refactor `Research.jsx` into the stable workbench**

Desktop:

```jsx
<main className="grid h-[calc(100vh-3.5rem)] grid-cols-[44%_56%] overflow-hidden">
  <aside className="min-h-0 overflow-y-auto border-r border-ink-200">
    <StudyProgress />
  </aside>
  <section className="min-h-0 overflow-hidden">
    <OutputTabs />
  </section>
</main>
```

Under `lg`, render a sticky Process / Output switch and only one visible pane at a time. Preserve each pane’s `scrollTop` in refs.

Do not rewrite `Result` or `PersonaCluster`; embed them in the new tab shell.

- [ ] **Step 6: Add manual-navigation protection**

User actions that set `userNavigated=true`:

- switching tabs;
- scrolling the right pane beyond a small threshold;
- opening evidence;
- expanding a report section.

When a different tab receives a newer revision, add a “new content” badge without moving the user.

- [ ] **Step 7: Run focused tests and build**

```powershell
npm.cmd run test:research-artifacts
node src/research/studyProgress.test.mjs
npm.cmd run build
```

Expected: PASS and successful SSG build.

- [ ] **Step 8: Commit Task 7**

```powershell
git commit -m "feat(research): restore two-pane process workbench"
```

---

### Task 8: Complete History, Reconnect, Evidence, and Regression Coverage

**Files:**
- Modify: `src/pages/ReportView.jsx`
- Modify: `src/research/historyState.js`
- Modify: `src/research/historyState.test.mjs`
- Modify: `src/research/useStudyProgress.js`
- Modify: `src/research/ProgressArtifacts.jsx`
- Modify: `src/pages/Research.jsx`
- Modify: `src/i18n/copy.js`
- Modify: `collector/test_research_progress_api.py`
- Modify: `collector/test_research_m3_e2e.py`

**Interfaces:**
- Consumes: the completed backend and frontend progress contract.
- Produces: final History snapshot mode, reconnect UX, safe evidence drawer access, and full acceptance proof.

- [ ] **Step 1: Write failing History identity tests**

```javascript
const replay = reportReplay(
  { id: 7, study_run_id: 'run_325', report: versionedReport },
  [],
)
assert.equal(replay.study_run_id, 'run_325')
assert.equal(progressRunId({ replay, liveRunId: null }), 'run_325')
```

History must never start live polling after receiving `mode: 'history'`.

- [ ] **Step 2: Run History tests to verify RED**

```powershell
node src/research/historyState.test.mjs
```

Expected: FAIL until History progress identity is wired through the workbench.

- [ ] **Step 3: Wire terminal History snapshots**

`ReportView` passes the report’s `study_run_id` into `Research`. `Research` calls `useStudyProgress` with:

```javascript
{
  runId: replay?.study_run_id || state.runId,
  mode: replay ? 'history' : 'live',
}
```

History behavior:

- final eight-stage snapshot;
- report tab selected;
- no running pulse;
- no auto-replay;
- completed and limited steps remain expandable.

- [ ] **Step 4: Implement reconnect and stale states**

Use these thresholds:

- one failed request: `reconnecting`;
- successful response: `connected`;
- progress `updated_at` older than 30 seconds while live: show “still processing”;
- older than 90 seconds while live: show “taking longer than usual”;
- only Run status `failed` renders research failure.

Do not clear the last valid snapshot on a network error.

- [ ] **Step 5: Connect anonymous evidence to the existing drawer**

Clicking an item with `evidence_id` calls:

```javascript
researchApi.evidence(runId, evidenceId)
```

Open the existing Evidence Drawer with full text and source link. Do not add account ID, full nickname, avatar, or batch profile data to the progress contract.

- [ ] **Step 6: Add the end-to-end limited Case**

The sanitized M3 fixture must prove:

```python
assert progress["mode"] == "history"
assert progress["sample"] == {
    "product_target": 200,
    "run_target": 10,
    "actual": 1,
    "target_met": False,
}
assert step(progress, "verify_respondents")["status"] == "limited"
assert step(progress, "build_panel")["status"] == "limited"
assert step(progress, "generate_report")["status"] == "limited"
assert progress["tabs"] == {
    "progress": True,
    "panel": True,
    "report": True,
}
```

- [ ] **Step 7: Run the complete relevant backend suite**

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local\collector"
python test_research_schema.py
python test_research_progress.py
python test_research_progress_api.py
python test_realtime_collection.py
python test_research_read_api.py
python test_research_m2_e2e.py
python test_research_m3_e2e.py
python test_study_api.py
```

Expected: every command exits 0. No real provider call is allowed.

- [ ] **Step 8: Run the full frontend suite and build**

```powershell
Set-Location "D:\market pilot\realtime-pipeline.local"
npm.cmd test
npm.cmd run build
```

Expected: tests and build exit 0.

- [ ] **Step 9: Verify the local real History page without starting a new Run**

Start API with:

```powershell
$env:APP_DB="D:\market pilot\realtime-pipeline.local\collector\.local\local-ten-persona\study.db"
$env:MP_RESEARCH_CONFIG_PATH="D:\market pilot\realtime-pipeline.local\collector\.local\config\realtime_pipeline.local-10.json"
python -m uvicorn api.app:app --host 127.0.0.1 --port 8001
```

Open the existing History Case only:

```text
Run 32536744-c15c-4495-b8d7-377004fd2b15
```

Verify:

- no new TikHub or DeepSeek provider calls;
- `44 / 56` desktop layout;
- eight final steps;
- product 200 / Run 10 / actual 1;
- limited warnings remain visible with `report_ready`;
- report tab defaults open;
- process steps expand;
- evidence opens on demand;
- no provider, model, API, prompt, account ID, nickname, or avatar leakage;
- small viewport uses Process / Output switching.

- [ ] **Step 10: Inspect Git isolation**

```powershell
git status --short --untracked-files=all
git diff --check
git log --oneline -12
```

Confirm:

- no database, real payload, log, screenshot, secret, or ignored local artifact is staged;
- the pre-existing dirty files remain preserved;
- every milestone commit contains only reviewed task files or explicitly selected overlapping hunks.

- [ ] **Step 11: Commit Task 8**

```powershell
git commit -m "test(research): verify realtime progress workbench"
```

Do not push, deploy, delete data, or modify production configuration.
