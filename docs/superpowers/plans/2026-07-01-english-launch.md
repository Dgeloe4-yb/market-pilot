# English Launch Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Convert the Market Pilot launch branch into a polished English product while preserving the Chinese MVP tag and original Chinese source data.

**Architecture:** Static product copy is translated in React components and data modules. Runtime research output is generated in English through backend prompts and response shaping, while original Chinese source data remains untouched. English evidence is user-facing only; raw Chinese evidence stays available in the backend data lineage.

**Tech Stack:** Vite, React, Tailwind v4, FastAPI, SQLite, DeepSeek-compatible chat calls.

## Global Constraints

- Current branch is `market-pilot-eng`; Chinese baseline is tagged `market-pilot-chinese-final`.
- Do not overwrite original Chinese database tables or source evidence.
- User-facing English evidence only; Chinese evidence remains backend/developer lineage.
- Use Inter as the SF-Pro-like web font; do not embed Apple SF Pro.
- Use REDnote as the public platform name.
- Tone: concise, Apple-like clarity for prosumers: creators, indie founders, solo marketers, and small brand operators.
- Commit after each meaningful module.

---

### Task 1: Typography And Copy Inventory

**Files:**
- Modify: `src/index.css`
- Inspect: `src/**/*.jsx`, `src/**/*.js`, `collector/**/*.py`

**Deliverable:** English typography defaults and a list of high-priority Chinese copy surfaces.

- [ ] Scan user-facing Chinese strings.
- [ ] Tune English font stacks, line-height, and display/body defaults without redesigning the visual system.
- [ ] Run `npm.cmd run build`.
- [ ] Commit as `style(en): tune typography for english launch`.

### Task 2: Public Site English Copy

**Files:**
- Modify: `src/pages/Home.jsx`
- Modify: `src/pages/Solutions.jsx`
- Modify: `src/pages/Tech.jsx`
- Modify: `src/components/*.jsx` where public copy appears
- Modify: `src/solutions/*.jsx`, `src/solutions/data.js`

**Deliverable:** Public marketing pages are fully English and prosumer-oriented.

- [ ] Translate and rewrite public copy in English.
- [ ] Replace Xiaohongshu references with REDnote.
- [ ] Keep layout compact and avoid awkward English wraps.
- [ ] Run `npm.cmd run build`.
- [ ] Commit as `copy(en): localize public site`.

### Task 3: Auth, Account, And Email English Copy

**Files:**
- Modify: `src/pages/Login.jsx`, `src/pages/Register.jsx`, `src/pages/Forgot.jsx`
- Modify: `src/pages/Account.jsx`, `src/pages/Settings.jsx`
- Modify: `src/components/AuthShell.jsx`, `src/components/CodeInput.jsx`, `src/components/UserMenu.jsx`, `src/components/NavBar.jsx`, `src/components/Footer.jsx`
- Modify: `collector/api/auth.py`, `collector/api/deps.py`, `collector/api/mailer.py`, `src/auth/api.js`

**Deliverable:** Auth, account, server errors, and emails are English.

- [ ] Translate visible auth/account UI.
- [ ] Translate backend auth errors and Resend email subjects/body.
- [ ] Run `python test_auth.py`.
- [ ] Run `npm.cmd run build`.
- [ ] Commit as `copy(en): localize auth and account flows`.

### Task 4: Research Workspace English UI

**Files:**
- Modify: `src/pages/Research.jsx`
- Modify: `src/workbench/PersonaCluster.jsx`
- Modify: `src/workbench/Result.jsx`

**Deliverable:** Workbench, respondent cluster, report UI, and empty/error states are English.

- [ ] Translate step labels, summaries, respondent view, report sections, and source disclaimers.
- [ ] Keep English evidence display user-facing only.
- [ ] Run workbench JS tests.
- [ ] Run `npm.cmd run build`.
- [ ] Commit as `copy(en): localize research workspace`.

### Task 5: Backend English Runtime Outputs

**Files:**
- Modify: `collector/answer.py`
- Modify: `collector/aggregate.py`
- Modify: `collector/induce.py`
- Modify: `collector/persona_titles.py`
- Modify: `collector/gov3_run.py`
- Modify: related focused tests

**Deliverable:** Runtime LLM output is English: respondent titles, tags where derived, answers, evidence, report sections, limitations, and suggestions.

- [ ] Update prompts to require English user-facing output.
- [ ] Preserve original Chinese source fields internally where existing lineage requires them.
- [ ] Add/adjust tests for English prompt requirements.
- [ ] Run focused Python tests.
- [ ] Commit as `feat(en): generate english research outputs`.

### Task 6: Final Verification

**Deliverable:** English launch branch is ready for manual review.

- [ ] Run full frontend build.
- [ ] Run auth and research focused tests.
- [ ] Scan remaining Chinese characters and classify intentional backend/internal vs user-facing blockers.
- [ ] Push branch after user review.
