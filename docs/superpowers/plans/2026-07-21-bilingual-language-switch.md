# Market Pilot Bilingual Language Switch Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship one shared English/Chinese Market Pilot experience, including bilingual public SSG/SEO and safe, cached report localization without rerunning research.

**Architecture:** Add a `LocaleProvider` that resolves and persists the active locale through a small same-origin API, with the account preference authoritative for signed-in users. Keep one component tree and move all UI/content strings into locale-aware content modules; public Chinese pages use the existing tree under `/zh`. Add a versioned backend localization boundary that exports only a sanitized DTO and verifies translated output before caching it separately from `report_json`.

**Tech Stack:** React 18, React Router 6, vite-react-ssg, react-helmet-async, FastAPI, SQLite, Python unittest, Node assert tests.

## Global Constraints

- Work only in `D:\market pilot\bilingual.local` on `codex/bilingual-language-switch`; never alter the parent worktree, push, deploy, merge, rebase, or use `git add -A`.
- Keep public English URLs unprefixed and generate their Chinese counterparts beneath `/zh`; private routes have no language prefix.
- Anonymous manual selection is the only writer of the `mp_locale` cookie; automatic language detection never creates it.
- Signed-in `preferred_locale` wins over a legacy browser cookie; a null account preference may adopt that cookie once.
- Never trust client `X-Forwarded-For`; country fallback accepts only an internally overwritten `X-MP-Country` after production proxy verification.
- No report-localization request/log may contain full `report_json`, full `process`, IP, raw nickname, cookie, token, email, or any non-whitelisted property.
- Preserve report numbers, IDs, URLs, order, array sizes, NA/limitations, evidence relations, and research execution; language switching never crawls or reruns research.
- Reuse verified Chinese source text by file-level extraction only; do not merge or copy the legacy Chinese branch/worktree as code.

---

### Task 1: Establish locale contracts and backend preference persistence

**Files:**
- Create: `collector/api/locale.py`, `collector/test_locale.py`
- Modify: `collector/api/models.py`, `collector/api/db.py`, `collector/api/auth.py`, `collector/api/app.py`, `collector/test_auth.py`

**Interfaces:**
- Produces `resolve_locale(request, user) -> {locale, source}`, `GET /api/locale/resolve`, `PUT /api/auth/locale`, and `app_users.preferred_locale` constrained to `en | zh-CN | NULL`.
- Consumes trusted `X-MP-Country` only; all missing/invalid/timeout cases return `en`.

- [x] Write failing unit tests for account-over-cookie precedence, cookie adoption only when account preference is null, browser-over-country precedence, rejection of client forwarding headers, and `Cache-Control: private, no-store`.
- [x] Run the focused locale/auth tests and confirm failures name the missing resolver/API.
- [x] Implement the migration-safe SQLite column addition, strict locale parser, resolver route, and authenticated preference update route; include preferred locale in `/api/auth/me`.
- [x] Rerun the focused tests and commit only these backend locale files: `feat(locale): resolve and persist user language`.

### Task 2: Add client locale state, manual selection, and pre-paint public redirect

**Files:**
- Create: `src/i18n/locale.js`, `src/i18n/LocaleContext.jsx`, `src/i18n/LocaleSwitch.jsx`, `src/i18n/locale.test.mjs`
- Modify: `src/main.jsx`, `src/App.jsx`, `src/auth/AuthContext.jsx`, `src/auth/api.js`, `src/components/NavBar.jsx`, `src/components/AuthShell.jsx`

**Interfaces:**
- `normalizeLocale(value) -> 'en' | 'zh-CN'`, `publicPathForLocale(pathname, locale) -> string`, and `LocaleProvider` exposes `{ locale, setLocale, saveState }`.
- `setLocale` applies immediately, writes `mp_locale` only for explicit interaction, and calls `PUT /api/auth/locale` for an authenticated user without blocking the UI.

- [x] Write Node tests that prove `/blog/x` maps to `/zh/blog/x`, `/zh/blog/x` maps to `/blog/x`, private paths are never prefixed, and automatic resolution does not write a cookie.
- [x] Run `node src/i18n/locale.test.mjs` and confirm RED.
- [x] Implement pre-mount resolver with a bounded timeout and neutral loading state; redirect an unprefixed public URL to its Chinese equivalent before React paints when the resolver chooses Chinese.
- [x] Add accessible desktop/mobile/AuthShell language controls with preserved form/input state, then rerun tests and commit: `feat(locale): add client language state and switcher`.

### Task 3: Create curated bilingual content modules and migrate legacy Chinese copy

**Files:**
- Create: `src/i18n/copy.js`, `src/content/blog/zh.js`, `src/content/faq.zh.js`, `src/content/legal.zh.js`, `src/content/content.test.mjs`
- Modify: `src/content/blog/index.js`, `src/content/faq.js`, `docs/features/bilingual-language-switch/handoff.md`

**Interfaces:**
- `t(locale, key)` returns a reviewed string, and `getArticle(locale, slug)`/`getFaqs(locale)` return complete locale-specific data.
- Chinese Blog, FAQ, Privacy and Terms have exactly five article records and eighteen FAQ records with no silent English fallback.

- [x] Write tests for both content catalogs, five matching article slugs, eighteen localized FAQ pairs, and required Chinese legal metadata.
- [x] Run the content test and confirm it fails because the Chinese catalog is absent.
- [x] Extract matching legacy UI/process/report wording from `market-pilot-chinese-final` and `D:\market pilot chinese` into the new content modules; author only pages absent there (Blog, FAQ, legal, 404, SEO).
- [ ] Obtain independent human editorial/legal approval for Blog, FAQ, Privacy, Terms, 404, and Chinese SEO copy before production publication.
- [x] Rerun the content tests, update the handoff mapping/progress, and commit the Chinese content catalogs. Publication remains gated on independent human editorial/legal review.

### Task 4: Localize public routes, metadata, and SSG artifacts

**Files:**
- Modify: `src/App.jsx`, `src/components/Seo.jsx`, `src/pages/Home.jsx`, `src/pages/Solutions.jsx`, `src/pages/Tech.jsx`, `src/pages/Faq.jsx`, `src/pages/Blog.jsx`, `src/pages/BlogPost.jsx`, `src/pages/Privacy.jsx`, `src/pages/Terms.jsx`, `src/pages/NotFound.jsx`, `src/components/Footer.jsx`, `src/components/Breadcrumb.jsx`, `src/components/ContactFloat.jsx`, `scripts/ssg-build.mjs`, `scripts/language-seo.test.mjs`, `scripts/faq-seo.test.mjs`, `scripts/blog-trust-seo.test.mjs`, `public/sitemap.xml`, `public/blog/rss.xml`, `deploy/nginx-marketpilot.conf`

**Interfaces:**
- Public route records are emitted for all English and `/zh` public routes; `RouteSeo` emits locale-specific canonical, `hreflang=en`, `hreflang=zh-CN`, and `x-default` links.
- Build emits 26 public pages including `dist/404.html` and `dist/zh/404.html`; RSS/sitemap carry both language variants.

- [x] Rewrite the existing English-only SEO assertions into failing bilingual route, canonical, hreflang, JSON-LD, RSS, sitemap, and Chinese 404 assertions.
- [x] Run `node scripts/language-seo.test.mjs` after build and confirm the expected bilingual assertions fail.
- [x] Implement locale-aware routing/content and SSG metadata while retaining every English URL and the existing semantic schema types.
- [x] Update the Nginx configuration documentation for `/zh/*` 404 routing but do not claim the production proxy behavior is locally verified.
- [x] Run all relevant SEO tests plus `npm.cmd run build`, commit: `feat(ssg): publish bilingual public pages and SEO`.

### Task 5: Localize auth, account, settings, and research workbench chrome

**Files:**
- Modify: `src/pages/Login.jsx`, `src/pages/Register.jsx`, `src/pages/Forgot.jsx`, `src/components/CodeInput.jsx`, `src/pages/Account.jsx`, `src/pages/Settings.jsx`, `src/pages/Research.jsx`, `src/pages/ReportView.jsx`, `src/workbench/PersonaCluster.jsx`, `src/workbench/Result.jsx`, `collector/api/mailer.py`, `collector/api/auth.py`, `collector/api/models.py`, `collector/test_auth.py`

**Interfaces:**
- Auth requests include optional validated `locale`; mail functions are `send_verify(to, code, locale)` and `send_reset(to, code, locale)`.
- Research launch binds `locale` to that job; UI locale changes while a job runs cannot mutate the bound source locale.

- [x] Add failing frontend/API tests for translated validation/error strings, mail subject/body selection for verify/reset, and preserving auth/settings/research state on a locale change.
- [x] Run focused tests and confirm RED.
- [x] Implement locale-aware UI strings and bilingual email templates, passing the active locale through auth flows and research launch.
- [x] Rerun focused tests and commit: `feat(i18n): localize private workflow and email`.

### Task 6: Persist report source locale before publishing completed jobs

**Files:**
- Modify: `collector/api/db.py`, `collector/api/models.py`, `collector/api/product.py`, `collector/test_auth.py`
- Create: `collector/test_report_persistence.py`

**Interfaces:**
- `save_report(user_id, query, report_json, source_locale, created_at) -> report_id`; `GET /api/job` exposes `report_id` only after persistence succeeds.

- [x] Write failing tests that simulate save failure and success: failure must publish `error`, success must publish `done` with a valid report ID and source locale.
- [x] Run `python -m unittest test_report_persistence -v` and confirm RED.
- [x] Add schema migration and change the job sequence to persist first; preserve old-client fallback source locale `en`.
- [x] Rerun focused tests and commit: `fix(reports): persist report before job completion`.

### Task 7: Implement safe report-localization-v1 DTO, validator, and cache state machine

**Files:**
- Create: `collector/api/report_localization.py`, `collector/test_report_localization.py`
- Modify: `collector/api/db.py`, `collector/api/product.py`, `collector/api/models.py`, `collector/api/app.py`

**Interfaces:**
- `build_localization_dto(report) -> dict`, `assert_safe_payload(dto)`, `validate_localized_report(source, localized)`, and `request_localization(report_id, locale, user_id)`.
- SQLite cache is keyed by `(report_id, target_locale, source_hash, translator_version)` and has `pending | ready | failed`, atomic claim, stale pending recovery, and retry behavior.

- [x] Write failing tests with synthetic mixed/en/zh/unknown reports: the DTO excludes `process`, IP, emails, cookies, tokens and raw nicknames; invariant changes to numbers, IDs, URLs, order, array lengths, NA, or limits are rejected.
- [x] Add concurrent claim, stale pending, retry, ownership, and translator-version tests; run them and confirm RED.
- [x] Implement only the whitelist adapter and deterministic validator first; wire a translator adapter that accepts only the asserted DTO and returns a structured failure on unavailable/bad output.
- [x] Add cache persistence/single-flight endpoints and run `python -m unittest test_report_localization test_report_persistence -v`.
- [x] Commit: `feat(reports): cache validated bilingual localizations`.

### Task 8: Render localized live and historical reports without rerunning research

**Files:**
- Modify: `src/auth/api.js`, `src/pages/Research.jsx`, `src/pages/ReportView.jsx`, `src/workbench/Result.jsx`, `src/workbench/segmentCounts.js`, `src/workbench/segmentCounts.test.mjs`
- Create: `src/workbench/reportLocale.test.mjs`

**Interfaces:**
- Report GET accepts `locale`; client handles `ready`, `pending`, and `failed` localization states and retains the readable source report during pending/failed states.

- [x] Write failing tests that model source-locale mismatch, pending translation, retryable failure, and a completed cache hit; assert no research launch API is called during a switch.
- [x] Run the test and confirm RED.
- [x] Render localized text in place while preserving numeric charts, respondent counts, evidence identifiers and report layout; format dates only at presentation boundaries.
- [x] Rerun focused tests and commit: `feat(reports): switch report language in place`.

### Task 9: Full regression, documented deployment gate, and handoff closeout

**Files:**
- Modify: `docs/features/bilingual-language-switch/handoff.md`, `deploy/DEPLOY.md`

- [x] Run backend focused suites, `npm.cmd test`, `npm.cmd run build`, and `git diff --check`; inspect generated English and Chinese 404/SEO/RSS/sitemap files.
- [x] Record exact pass/fail commands and state the unresolved production-only gate: the controlled CDN/Nginx layer must overwrite and test `X-MP-Country`; local tests intentionally do not trust forwarded headers.
- [x] Update handoff progress, risks, next steps, and source mapping after each phase; stage only listed files and commit the final verification documentation.
