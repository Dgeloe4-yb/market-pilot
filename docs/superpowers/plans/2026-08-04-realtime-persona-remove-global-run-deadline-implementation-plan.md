# Realtime Persona Remove Global Run Deadline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to execute this plan in the current Session, and use `superpowers:test-driven-development` for every runtime change. After focused regression, request an independent read-only review before the milestone commit.

**Goal:** Remove the 30-minute whole-Run deadline without weakening finite work, provider request timeouts, retry limits, budget limits, idempotency, or the 200-Persona target, so a valid long-running study can continue through Step 3 and deterministically enter Steps 4–8.

**Architecture:** Keep the current v3 realtime pipeline and its typed collection dispositions. Remove elapsed wall-clock time only from provider admission and the collector non-call guard. Preserve `time_limit_seconds` as an inert compatibility field, bump the immutable v3 `config_version`, and prove the complete collecting → screening → building_panel → answering → synthesizing → report_ready transition under fake clocks beyond 30 minutes. Preserve legacy public projection for historical Runs that already contain `time_limit`; new Runs must never emit it.

**Tech Stack:** Python 3, `unittest`, FastAPI, SQLite, React/Vite, Node test runner, PowerShell, Git.

## Global Constraints

- Work only in `D:\market pilot\realtime-pipeline.local` on branch `codex/realtime-persona-profile-contract-fix`.
- The locked known-good executable baseline is the union of:
  - executable anchor: `b5d3c694a06576b73905d0aaab35a9507ed36345`
  - tracked diff blob: `30bdb2b05e8383b95a247bd932da57fae72dd04a`
  - cached diff blob: `e69de29bb2d1d6434b8b29ae775ad8c2e48c5391`
  - untracked `collector/integration/local_v5_runtime.py` SHA-256 `E298D6F2ADC972113B0D23DCF5FC228F6300B1ABE25D78A3DDE1E15D7C65228D`
  - untracked `collector/test_local_v5_runtime.py` SHA-256 `E9A9EEA3310EAEF85A96A46800FAFB51727B67214373772AD2A11395AE5A7401`
- The current documentation HEAD is `0acf172f5ca7e2642e5c2ca1f5d4a866d43b79a8`; it adds the confirmed sub-SPEC and does not replace the executable baseline above.
- Known-good evidence is Run `7d9efb83-cad9-434e-9699-48e131519077`, `report_ready`, in `collector/.local/manual-live/study.db`. The database and all `.local` files are evidence only and must never be staged or edited during zero-cost implementation.
- Do not reset, clean, overwrite, reformat unrelated files, use `git add -A`, or silently absorb additional dirty files.
- Preserve provider request-level timeout, bounded retry/backoff, circuit breaker, hard call/token budgets, `call_key`, provider ledger/cache, checkpoint/CAS, maximum five directions, unique work identities, source exhaustion, and the target of 200 accepted Personas.
- Preserve schema v3. `collection.time_limit_seconds` remains parseable for immutable old plans but becomes inert for new runtime control flow.
- Do not migrate to v5, redesign Query Planner, change Persona acceptance policy, or change the Panel/response/report product contract in this milestone.
- New runtime code must not produce `time_limit`, `time_limit_reached`, `hard run time limit is exhausted`, or convert elapsed wall-clock time into `hard_budget`/`internal_failure`.
- Historical Runs that already persisted `time_limit` remain readable; `collector/research/progress.py` keeps its legacy projection mapping unless a focused test proves removal is necessary.
- Every behavior change follows RED → GREEN → focused regression. Do not edit production code before observing the intended failing test.

---

## Task 1: Freeze the proven executable baseline as a separate checkpoint commit

**Files:**

- Stage exactly the existing 23 modified files and 2 untracked files listed below; do not edit them in this task.
- Do not stage `collector/.local/**`, `*.db`, logs, screenshots, keys, or the implementation plan.

**Step 1: Reconfirm branch, HEAD, and the complete dirty-file set**

Run:

```powershell
Set-Location 'D:\market pilot\realtime-pipeline.local'
git branch --show-current
git rev-parse HEAD
git status --short --untracked-files=all
```

Expected:

- branch `codex/realtime-persona-profile-contract-fix`
- HEAD `0acf172f5ca7e2642e5c2ca1f5d4a866d43b79a8`
- exactly 23 tracked modified files and 2 untracked files, with no unexpected path

**Step 2: Reconfirm the locked dirty identity**

Run:

```powershell
git diff | git hash-object --stdin
git diff --cached | git hash-object --stdin
Get-FileHash -Algorithm SHA256 -LiteralPath 'collector\integration\local_v5_runtime.py'
Get-FileHash -Algorithm SHA256 -LiteralPath 'collector\test_local_v5_runtime.py'
```

Expected: all four hashes match `Global Constraints` exactly.

**Step 3: Run the known-good zero-cost baseline checks**

Run:

```powershell
Set-Location 'D:\market pilot\realtime-pipeline.local\collector'
python test_candidate_profiles.py
python test_query_planner.py
python test_realtime_collector_v2.py
python test_research_m2_e2e.py
python test_research_m3_e2e.py
python test_research_worker.py
python test_response_service.py
python test_study_api.py
python test_study_creation_saga.py
python test_user_projection.py
Set-Location 'D:\market pilot\realtime-pipeline.local'
node --test src/research/studyState.test.mjs
git diff --check
```

Expected: every command exits `0`; no TikHub or DeepSeek call is made.

**Step 4: Stage the baseline explicitly**

Run one explicit `git add --` command containing only:

```text
collector/api/studies.py
collector/research/budget_authority.py
collector/research/candidate_profiles.py
collector/research/collector_service.py
collector/research/handlers.py
collector/research/projection.py
collector/research/query_planner.py
collector/research/repository.py
collector/research/responses.py
collector/research/worker.py
collector/test_candidate_profiles.py
collector/test_query_planner.py
collector/test_realtime_collector_v2.py
collector/test_research_m2_e2e.py
collector/test_research_m3_e2e.py
collector/test_research_worker.py
collector/test_response_service.py
collector/test_study_api.py
collector/test_study_creation_saga.py
collector/test_user_projection.py
src/pages/Research.jsx
src/research/studyState.js
src/research/studyState.test.mjs
collector/integration/local_v5_runtime.py
collector/test_local_v5_runtime.py
```

Then run:

```powershell
git diff --cached --name-status
git status --short --untracked-files=all
```

Expected: only those 25 paths are staged; `.local`, databases, secrets, logs, screenshots, the sub-SPEC, and this plan are not staged.

**Step 5: Commit the baseline checkpoint**

Run:

```powershell
git commit -m "chore(research): checkpoint proven realtime persona baseline"
```

Expected: one checkpoint commit whose parent is `0acf172`; worktree contains only this implementation-plan file as an intentional documentation change. This checkpoint is not the deadline-removal milestone.

---

## Task 2: Make provider admission ignore total Run age

**Files:**

- Modify: `collector/test_provider_clients.py:1328-1386`
- Modify: `collector/research/repository.py:42`
- Modify: `collector/research/repository.py:3958-3991`

**Step 1: Replace the old deadline-rejection test with long-runtime RED tests**

In `collector/test_provider_clients.py`, remove the assertion that a collecting-stage request at `created_at + time_limit_seconds + 1` raises `ProviderBudgetExceeded`. Add parameterized/subtest coverage for elapsed `31`, `60`, and `120` minutes:

```python
for elapsed_minutes in (31, 60, 120):
    with self.subTest(elapsed_minutes=elapsed_minutes):
        # Seed a collecting Run created elapsed_minutes ago.
        # Reserve and execute one TikHub request with a fake HTTP transport.
        # Reserve and execute one DeepSeek request with a fake model transport.
        # Both requests must reach the fake transport and persist one ledger result.
```

Assert for each provider:

- no `ProviderBudgetExceeded` caused by Run age
- fake transport call count is exactly one
- provider call row reaches its normal terminal result
- hard call/token budgets are still enforced by the existing neighboring tests

**Step 2: Run the focused RED test**

Run:

```powershell
Set-Location 'D:\market pilot\realtime-pipeline.local\collector'
python -m unittest test_provider_clients.ProviderClientTests.test_collecting_provider_reservation_ignores_total_run_age
```

Expected RED: current code raises `ProviderBudgetExceeded: hard run time limit is exhausted` before the fake transport.

**Step 3: Remove only the wall-clock admission rule**

In `collector/research/repository.py`:

- delete `RUN_DEADLINE_STAGES`
- remove `stage` and `attempt_started_at` only from the private deadline logic if they are unused after deletion; retain them if required by the stable provider ledger interface
- delete the query/branch comparing `attempt_started_at` with `run.created_at + config.collection.time_limit_seconds`
- retain all TikHub/DeepSeek call-count and token-budget assertions immediately following that block
- remove `timedelta` import only if `rg -n "timedelta" collector/research/repository.py` shows no remaining use

The resulting budget assertion must have this shape:

```python
def _assert_provider_budget_in_connection(...):
    if provider == "tikhub":
        self._assert_tikhub_budget_in_connection(...)
        return
    if provider == "deepseek":
        self._assert_deepseek_budget_in_connection(...)
        return
```

No elapsed-time branch may precede these provider-specific limits.

**Step 4: Run GREEN and budget regressions**

Run:

```powershell
python -m unittest test_provider_clients.ProviderClientTests.test_collecting_provider_reservation_ignores_total_run_age
python test_provider_clients.py
```

Expected: both commands exit `0`; existing hard call/token budget tests remain green.

---

## Task 3: Remove `time_limit` from collector control flow while retaining cancellation and finite work

**Files:**

- Modify: `collector/test_realtime_collection.py:1542-1549`
- Modify: `collector/test_realtime_collection.py:1260-1280`
- Modify: `collector/research/collector_service.py:55-79`
- Modify: `collector/research/collector_service.py:3280-3289`

**Step 1: Rewrite the injected-clock test to describe the new contract**

Replace `test_time_limit_uses_injected_clock_and_run_start` with a test that advances the fake clock to 31, 60, and 120 minutes and proves the legacy collector keeps processing until a real typed stop condition:

```python
for elapsed_minutes in (31, 60, 120):
    checkpoint = collector.collect(context_with_clock(elapsed_minutes))
    self.assertNotEqual(checkpoint.stop_reason, "time_limit")
    self.assertIn(checkpoint.stop_reason, {"target_reached", "evidence_exhausted"})
```

Also change any expected stop-reason enumeration containing `time_limit` so that new collector results cannot select it.

**Step 2: Run the focused RED test**

Run:

```powershell
python -m unittest test_realtime_collection.RealtimeCollectorTests.test_elapsed_wall_clock_does_not_stop_collection
```

Expected RED: current `_guard_non_call` raises `_StopCollection("time_limit")`.

**Step 3: Make `_guard_non_call` cancellation-only**

In `collector/research/collector_service.py`:

- remove `"time_limit"` from `StopReason`
- remove the duplicated `"time_limit"` entry from the declared stop-reason set
- keep the cancellation check in `_guard_non_call`
- delete the `clock() - run_started_at >= time_limit_seconds` branch completely
- do not alter `_guard_external`, provider error typing, checkpoint persistence, scheduler limits, retry counters, or source exhaustion

The method becomes:

```python
def _guard_non_call(self, ctx, state):
    ctx.cancel_check()
```

If the existing v4 early return becomes unreachable after the elapsed check is removed, delete only that now-redundant branch.

**Step 4: Run GREEN and collector regressions**

Run:

```powershell
python -m unittest test_realtime_collection.RealtimeCollectorTests.test_elapsed_wall_clock_does_not_stop_collection
python test_realtime_collection.py
python test_realtime_collector_v2.py
```

Expected: all commands exit `0`; collection still terminates through target/source exhaustion/retry/action-required rather than time.

---

## Task 4: Prove the 199/200/>200 boundary and the Step 3 handoff are closed

**Files:**

- Modify: `collector/test_realtime_collector_v2.py:807-839`
- Modify: `collector/test_realtime_collector_v2.py:943-992`
- Modify: `collector/test_research_m2_e2e.py:687-830`
- Modify: `collector/test_research_repository.py:1150-1173`
- Modify: `collector/test_research_worker.py:970-1022`
- Production changes only if a newly failing invariant identifies a real gap in:
  - `collector/research/collector_service.py:896-981`
  - `collector/research/handlers.py:489-615`
  - `collector/research/repository.py` step-completion CAS
  - `collector/research/worker.py:240-334`

**Step 1: Add RED boundary tests**

Add tests that establish:

```text
199 accepted + source exhausted -> evidence_exhausted, final checkpoint saved, no fake 200th Persona
199 accepted + one valid candidate -> exactly 200 accepted, target_reached
200 accepted at entry -> no new provider/scheduler work, target_reached
201 durable candidates before reconciliation -> deterministically select/freeze 200, no 201-member Panel
```

For already-dispatched work at the target boundary, assert it is settled/persisted exactly once and never scheduled again.

**Step 2: Run the boundary tests**

Run:

```powershell
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2Tests.test_199_exhausted_finishes_with_evidence_exhausted
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2Tests.test_199_plus_one_finishes_at_exact_target
python -m unittest test_realtime_collector_v2.RealtimeCollectorV2Tests.test_at_or_above_target_dispatches_no_new_work
```

Expected: any failure must be explained by a concrete boundary invariant; do not broaden production changes.

**Step 3: Add crash-window transition tests**

Add repository/handler/worker integration cases for these exact windows:

1. crash after provider result persistence but before final `CollectionCheckpoint`
2. crash after final `CollectionCheckpoint` but before `complete_step`
3. duplicate delivery of collecting completion after screening is already active

For each case, restart the Worker and assert:

- no duplicate provider HTTP/model call
- final checkpoint is reused or reconciled
- collecting completes once through CAS
- screening is activated once
- no `internal_failure`, `time_limit`, or orphaned active step

**Step 4: Add a long-runtime cross-stage test**

Using a fake clock at 31, 60, and 120 minutes, execute the real handler/Worker path:

```text
collecting -> screening -> building_panel -> answering -> synthesizing -> report_ready
```

Use fake providers and the real repository. Assert every step has one terminal record and the final Run has `current_step IS NULL`, `status='report_ready'`, and a report ID.

**Step 5: Run the transition suite**

Run:

```powershell
python test_realtime_collector_v2.py
python test_research_repository.py
python test_research_m2_e2e.py
python test_research_worker.py
python test_research_m3_e2e.py
```

Expected: all commands exit `0`. If a RED test exposes a production gap, make the smallest TDD change in the four listed production anchors, rerun that single test, then rerun this full task suite.

---

## Task 5: Bump the immutable v3 config identity while keeping old plans readable

**Files:**

- Modify: `collector/config/realtime_pipeline.v3.json:3,11`
- Modify: `collector/test_research_config.py:180-190`
- Modify: `collector/test_research_m2_e2e.py:63`
- Verify only: `collector/research/config.py:47-91`
- Verify only: `collector/research/progress.py:85-98`

**Step 1: Add the new config expectation**

In `collector/test_research_config.py`, change the v3 expected value to:

```python
"realtime-pipeline-v3-continuous-run-1"
```

Keep the assertion that `collection.time_limit_seconds == 1800`, and rename its message to state that the field is retained for immutable-plan compatibility and is not a runtime deadline.

Update the v3 fixture constant in `collector/test_research_m2_e2e.py` to the same exact version string.

**Step 2: Run RED**

Run:

```powershell
python test_research_config.py
python test_research_m2_e2e.py
```

Expected RED: runtime JSON still reports `realtime-pipeline-v3-bounded-frontier-1`.

**Step 3: Update only the v3 identity**

In `collector/config/realtime_pipeline.v3.json`:

```json
"config_version": "realtime-pipeline-v3-continuous-run-1"
```

Keep:

```json
"collection": {"time_limit_seconds": 1800, "valid_persona_limit": 200}
```

Do not alter schema number, provider budgets, retry limits, direction limits, or the v5 file.

**Step 4: Run GREEN and historical projection checks**

Run:

```powershell
python test_research_config.py
python test_research_m2_e2e.py
python test_research_progress.py
python test_research_progress_api.py
```

Expected: new runs use the new config version; old plans remain parseable; historical `time_limit` display compatibility remains green.

---

## Task 6: Prove public/API/frontend behavior does not falsely show a 30-minute failure

**Files:**

- Modify tests only unless a concrete failure requires otherwise:
  - `collector/test_study_api.py`
  - `collector/test_research_progress_api.py`
  - `src/research/studyState.test.mjs`
- Verify only:
  - `collector/api/studies.py:65-78`
  - `src/research/studyState.js:55-60,107-126`
  - `src/pages/Research.jsx:282-309,384-392`

**Step 1: Add API contract tests**

Create a Run older than 30 minutes in `collecting` with a nonterminal checkpoint. Assert the public progress endpoint returns:

```json
{
  "status": "running",
  "current_step": "collecting"
}
```

and does not emit `time_limit_reached`, `hard_budget`, or `internal_failure` solely from age.

Also retain one historical fixture with persisted `time_limit` and assert it remains safely readable and localized.

**Step 2: Add frontend state tests**

In `src/research/studyState.test.mjs`, add an older-than-30-minutes running payload and assert:

- Step 3 remains `active`
- no red terminal failure is synthesized from timestamps
- polling/recovery copy remains available

Do not add a client-side timer that invents a failure.

**Step 3: Run the public/UI tests**

Run:

```powershell
Set-Location 'D:\market pilot\realtime-pipeline.local\collector'
python test_study_api.py
python test_research_progress_api.py
Set-Location 'D:\market pilot\realtime-pipeline.local'
node --test src/research/studyState.test.mjs
```

Expected: all commands exit `0`. If already GREEN, make no production frontend/API change.

---

## Task 7: Focused regression and static verification

**Files:** all files changed in Tasks 2–6.

**Step 1: Run all deadline and transition-focused Python suites**

```powershell
Set-Location 'D:\market pilot\realtime-pipeline.local\collector'
python test_provider_clients.py
python test_realtime_collection.py
python test_realtime_collector_v2.py
python test_research_repository.py
python test_research_config.py
python test_research_m2_e2e.py
python test_research_m3_e2e.py
python test_research_worker.py
python test_research_progress.py
python test_research_progress_api.py
python test_study_api.py
```

Expected: all exit `0`.

**Step 2: Run frontend state tests and production build**

```powershell
Set-Location 'D:\market pilot\realtime-pipeline.local'
node --test src/research/studyState.test.mjs
npm.cmd test -- --runInBand
npm.cmd run build
```

Expected: tests exit `0`; Vite production build completes. If the repository test script does not accept `--runInBand`, rerun the unmodified `npm.cmd test` and record the exact command used.

**Step 3: Run syntax and diff hygiene checks**

```powershell
Set-Location 'D:\market pilot\realtime-pipeline.local\collector'
python -m compileall research api
Set-Location 'D:\market pilot\realtime-pipeline.local'
git diff --check
git status --short --untracked-files=all
git diff --name-only HEAD
```

Expected:

- compile succeeds
- `git diff --check` is silent
- only the implementation-plan file and Task 2–6 files differ from the baseline checkpoint
- no `.local`, database, key, log, or screenshot path appears

**Step 4: Scan for active deadline code**

```powershell
rg -n "RUN_DEADLINE_STAGES|hard run time limit is exhausted|_StopCollection\(\"time_limit\"\)" collector/research collector/api src
```

Expected: no active runtime match. A legacy projection string in `progress.py` may remain only for historical persisted Runs.

---

## Task 8: Run one isolated real-provider acceptance case

**Files/Data:**

- Use a new ignored database under `collector/.local/`.
- Do not read from or modify the frozen baseline Run database.
- Do not commit any Run output or public respondent text.

**Step 1: Present the live-call gate before starting**

Report to the user:

- selected query
- exact new database path
- purpose: prove Step 3 continues past 30 minutes and reaches a truthful terminal state
- stop conditions: target 200, genuine source exhaustion, user cancellation, unrecoverable authentication/authorization failure, or finite retry/circuit-breaker action-required
- configured TikHub/DeepSeek call and token ceilings from the versioned plan
- no artificial 30-minute whole-Run stop

Wait for explicit final confirmation before the first external call.

**Step 2: Start API and exactly one Worker against the same absolute DB**

Before starting, verify the ports and process command lines. Set the same absolute `APP_DB` for API and Worker. Do not start a second Worker while one Run is active.

Expected: API health returns `200`; Worker claims the new Run once.

**Step 3: Monitor transitions and durable evidence**

At least every 60 seconds, report:

- Run status/current step
- elapsed time
- related posts, comment pages, candidate Personas, accepted Panel size, responses
- provider success/technical/content failure counts
- current typed disposition/retry/action-required state

Do not restart services merely because the browser is stale; first compare DB state, API payload, frontend URL/Run ID, and process command lines.

**Step 4: Verify the terminal contract**

Accept either:

1. `report_ready` after traversing Steps 3–8, with truthful Panel size and report evidence; or
2. a typed, explainable, resumable `action_required`/source-exhausted terminal state that does not claim success.

For the go-live acceptance requested by this milestone, the preferred pass is `report_ready`. Verify:

- elapsed time greater than 30 minutes is allowed if the Run naturally needs it
- no `time_limit`, `hard run time limit is exhausted`, or elapsed-time-derived `internal_failure`
- final checkpoint exists
- collecting completed and screening activated exactly once
- Panel actual size never exceeds 200
- paid Persona responses persist exactly once
- report/public projection loads through the API and frontend
- dynamic Persona values are natural-language values grounded in evidence; no blanket `NA` regression

**Step 5: Freeze the real-run evidence**

Copy the final DB to a new ignored `collector/.local/frozen-runs/<run-id>/study.frozen.db`, record hashes and counts in an ignored run note, and leave the active database intact. Never stage these files.

---

## Task 9: Independent review, corrections, and the milestone commit

**Files:** all Task 2–6 code/tests plus this plan and the confirmed sub-SPEC.

**Step 1: Request an independent read-only review**

Open one independent reviewer after all local and real-run evidence is available. Lock the review range to:

```text
BASE = baseline checkpoint commit from Task 1
HEAD = current uncommitted deadline-removal candidate
```

Ask the reviewer to inspect only:

- elapsed-time admission removal
- finite termination and provider-budget preservation
- 199/200/>200 boundary
- collecting final checkpoint and Step 4 handoff
- crash/restart idempotency
- public/API/frontend state
- real-run evidence and validation blind spots

Require exact P0/P1/P2 findings with file/line, trigger, impact, and reproduction. No code changes by the reviewer.

**Step 2: Resolve real findings with TDD**

For every P0/P1 and accepted P2:

1. add/reproduce a failing focused test
2. make the smallest production change
3. rerun the focused test
4. rerun Task 7 regression
5. ask the reviewer to recheck the changed range

Do not waive P0/P1 to meet schedule.

**Step 3: Verify the final diff is milestone-only**

Run:

```powershell
git diff --name-status HEAD
git diff --check
git status --short --untracked-files=all
```

Expected: the baseline checkpoint is cleanly separated; the remaining diff contains only the deadline-removal milestone, its tests, sub-SPEC, and implementation plan.

**Step 4: Stage only milestone files explicitly**

Use `git add --` with each final path named explicitly. Confirm with:

```powershell
git diff --cached --name-status
git diff --cached --check
```

Expected: no `.local`, database, key, log, screenshot, or unrelated file.

**Step 5: Create the independent milestone commit**

Run:

```powershell
git commit -m "fix(research): remove global run deadline"
```

Expected: one milestone commit on top of the proven baseline checkpoint. Do not push or create a Merge Request until the user explicitly asks.

---

## Completion Checklist

- [ ] The proven dirty runtime baseline was revalidated by hashes and committed separately.
- [ ] TikHub and DeepSeek provider admission works at 31/60/120 minutes.
- [ ] New runtime code contains no whole-Run elapsed-time stop.
- [ ] Hard provider call/token budgets and request-level timeouts still work.
- [ ] 199/source-exhausted, exact 200, and >200 reconciliation are deterministic.
- [ ] Already-dispatched work settles exactly once and no new work starts after target.
- [ ] Final collecting checkpoint precedes one atomic handoff to screening.
- [ ] Crash windows resume without duplicate paid calls or orphaned steps.
- [ ] A long-runtime fake-provider test reaches `report_ready` through Steps 3–8.
- [ ] Public/API/frontend state never synthesizes a 30-minute failure.
- [ ] Historical persisted `time_limit` Runs remain readable.
- [ ] Focused Python, frontend state, build, compile, and diff checks pass.
- [ ] One isolated real-provider case reaches a truthful terminal state, preferably `report_ready`.
- [ ] Independent review reports no unresolved P0/P1 blockers.
- [ ] Baseline and deadline-removal milestone are separate commits.
