# Bilingual Research Pipeline Locale Correction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make a research run produce every user-visible research artifact in the locale frozen at run start, while preserving one research pipeline and cached no-rerun report switching.

**Architecture:** `/api/run` normalizes `en` or `zh-CN` once and passes it through the existing `gov3_run` pipeline. Deterministic source/display fields use locale-aware projection functions; generated answers, dimensions, persona titles and reports use locale-specific prompts with stable JSON keys. Historical reports whose declared locale conflicts with their actual whitelisted text use dominant detected content language.

**Tech Stack:** Python 3.13, FastAPI, SQLite, DeepSeek JSON chat completions, React/Vite frontend, Python `unittest`, Node regression scripts.

## Global Constraints

- Work only in `D:\market pilot\bilingual.local` on `codex/bilingual-language-switch`.
- Do not modify, clean, reset, checkout or stage files in `D:\market pilot` or `D:\market pilot chinese`.
- Keep one `/api/run`; language switching must not re-crawl, re-match or re-run research.
- Do not send full `report_json`, full `process`, IP, raw nickname, Cookie, token, email or non-whitelisted fields to translation.
- Real SQLite data stays ignored and is never committed.
- Do not add dependencies or unrelated Market Pilot 3.0 work.
- Use `npm.cmd`; stage only intentional files and make a small commit after each task.

---

### Task 1: Restore the real Chinese local research database

**Files:**
- Read only: `D:\market pilot chinese\collector\data\tesla\tesla.db`
- Back up: `D:\market pilot\bilingual.local\.local\research-db-backups\tesla-before-locale-correction.db`
- Replace ignored local data: `D:\market pilot\bilingual.local\collector\data\tesla\tesla.db`

**Interfaces:**
- Consumes: the user-approved old Chinese research database.
- Produces: a local ignored `tesla.db` with the real `gov_agents` and 269 Chinese kept comments.

- [ ] **Step 1: Verify exact source and target paths**

```powershell
$source = [IO.Path]::GetFullPath('D:\market pilot chinese\collector\data\tesla\tesla.db')
$target = [IO.Path]::GetFullPath('D:\market pilot\bilingual.local\collector\data\tesla\tesla.db')
Get-Item -LiteralPath $source, $target | Select-Object FullName,Length,LastWriteTime
```

Expected: both paths are files; source is outside the worktree and target is inside `bilingual.local\collector\data\tesla`.

- [ ] **Step 2: Back up the current local placeholder database**

```powershell
$backupDir = 'D:\market pilot\bilingual.local\.local\research-db-backups'
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
Copy-Item -LiteralPath $target -Destination (Join-Path $backupDir 'tesla-before-locale-correction.db')
```

Expected: backup exists and its SHA-256 equals the pre-replacement target SHA-256.

- [ ] **Step 3: Copy the approved Chinese database to the local ignored target**

```powershell
Copy-Item -LiteralPath $source -Destination $target -Force
```

Expected: target SHA-256 equals source SHA-256; source SHA-256 and LastWriteTime remain unchanged.

- [ ] **Step 4: Verify source-language counts without printing source text**

```powershell
Set-Location 'D:\market pilot\bilingual.local\collector'
python -c "import re,sqlite3; c=sqlite3.connect('data/tesla/tesla.db'); xs=[r[0] for r in c.execute(\"select text from gov_comments where status='kept' and text!=''\")]; print(len(xs),sum(bool(re.search(r'[\\u3400-\\u9fff]',x or '')) for x in xs)); c.close()"
git status --short
```

Expected: `269 269`; Git status remains clean because databases are ignored.

### Task 2: Add locale-aware deterministic research display projection

**Files:**
- Modify: `collector/display_i18n.py`
- Modify: `collector/mask.py`
- Create: `collector/test_research_display_locale.py`

**Interfaces:**
- Produces: `normalize_locale(locale)`, `field_label(key, locale='en')`, `display_value(value, locale='en')`, `display_values(values, locale='en')`, `confidence_label(value, locale='en')`.
- Changes: `mask_agent(agent, locale='en')` and `deident_label(ip, decision_stage, is_practitioner, locale='en')`.
- Preserves: existing `translate_value()` and `translate_values()` as English-compatible wrappers.

- [ ] **Step 1: Write failing deterministic projection tests**

```python
class ResearchDisplayLocaleTests(unittest.TestCase):
    def test_chinese_projection_keeps_grounded_chinese_values(self):
        self.assertEqual(display_i18n.field_label('决策阶段', 'zh-CN'), '决策阶段')
        self.assertEqual(display_i18n.display_value('观望', 'zh-CN'), '观望')
        self.assertEqual(display_i18n.confidence_label('low', 'zh-CN'), '低')

    def test_english_projection_keeps_current_launch_copy(self):
        self.assertEqual(display_i18n.field_label('决策阶段', 'en'), 'Decision stage')
        self.assertEqual(display_i18n.display_value('观望', 'en'), 'Wait-and-see')

    def test_mask_agent_projects_without_exposing_raw_identity(self):
        card = mask.mask_agent(FIXTURE_AGENT, locale='zh-CN')
        self.assertEqual(card['decision_stage'], '观望')
        self.assertNotIn(FIXTURE_AGENT['nickname'], json.dumps(card, ensure_ascii=False))
```

- [ ] **Step 2: Run the test and verify RED**

Run: `python -m unittest test_research_display_locale -v` from `collector`.

Expected: FAIL because locale-aware functions/signatures do not exist.

- [ ] **Step 3: Implement the minimal locale adapter**

```python
def normalize_locale(locale):
    return 'zh-CN' if locale == 'zh-CN' else 'en'

def field_label(key, locale='en'):
    return str(key) if normalize_locale(locale) == 'zh-CN' else FIELD_LABELS.get(key, translate_value(key))

def display_value(value, locale='en'):
    if normalize_locale(locale) == 'zh-CN':
        if isinstance(value, list):
            return [display_value(item, locale) for item in value]
        return ZH_VALUE_MAP.get(str(value).strip(), value) if value is not None else value
    return translate_value(value)
```

Update `mask_agent()` to call these functions for field labels, values, evidence summaries and deidentified labels. Do not change masking regexes or add raw fields.

- [ ] **Step 4: Run tests and verify GREEN**

Run: `python -m unittest test_research_display_locale test_mask -v`.

Expected: all tests pass.

- [ ] **Step 5: Commit**

```powershell
git add -- collector/display_i18n.py collector/mask.py collector/test_research_display_locale.py
git commit -m "feat(i18n): project research evidence by locale"
```

### Task 3: Make all model prompt builders locale-aware

**Files:**
- Modify: `collector/answer.py`
- Modify: `collector/induce.py`
- Modify: `collector/aggregate.py`
- Modify: `collector/persona_titles.py`
- Create: `collector/test_research_prompt_locale.py`

**Interfaces:**
- Changes: `answer.build_messages(agent, query, output_locale='en')`, `answer.answer_one(..., output_locale='en')`, `answer.answer_all(..., output_locale='en')`.
- Changes: `induce.build_messages(query, voiced, output_locale='en')`, `induce.induce_aspects(..., output_locale='en')`.
- Changes: `aggregate.build_summary_prompt(..., output_locale='en')`, `aggregate.build_report_prompt(..., output_locale='en')`, `aggregate.generate_report(..., output_locale='en')`.
- Changes: `persona_titles.rule_title(material, locale='en')`, `_messages(materials, locale='en')`, `normalize_titles(..., locale='en')`.
- Stable contract: JSON keys such as `态度`, `表态`, `执行摘要` and `维度深挖` remain unchanged.

- [ ] **Step 1: Write failing prompt contract tests**

```python
def test_chinese_answer_prompt_requires_chinese_values(self):
    messages = answer.build_messages(AGENT, '用户如何评价 FSD？', 'zh-CN')
    prompt = '\n'.join(item['content'] for item in messages)
    self.assertIn('使用自然中文', prompt)
    self.assertNotIn('Never output Chinese characters', prompt)

def test_chinese_report_prompt_preserves_json_keys(self):
    messages = aggregate.build_report_prompt('问题', TALLY, DIMS, ANSWERS, 'zh-CN')
    self.assertIn('"执行摘要"', messages[0]['content'])
    self.assertIn('所有值使用中文', messages[0]['content'])

def test_english_prompt_contract_is_unchanged(self):
    messages = answer.build_messages(AGENT, 'question', 'en')
    self.assertIn('Never output Chinese characters', messages[0]['content'])
```

- [ ] **Step 2: Run and verify RED**

Run: `python -m unittest test_research_prompt_locale -v`.

Expected: FAIL because the builders ignore or reject the locale argument.

- [ ] **Step 3: Implement locale-selected prompt templates and fallbacks**

```python
def build_messages(agent, query, output_locale='en'):
    locale = display_i18n.normalize_locale(output_locale)
    template = PERSONA_SYS_ZH if locale == 'zh-CN' else PERSONA_SYS_EN
    system = template.format(card=_render_card(agent), grounding=(agent.get('grounding') or '(none)')[:1200])
    return [{'role': 'system', 'content': system}, {'role': 'user', 'content': user_prompt(query, locale)}]
```

Add equivalent locale template selection for induced subtopics, report generation and persona titles. Localize deterministic fallback topic names, uncovered text, honesty text and report failure text. Keep `_call_ds` request shapes and model settings unchanged.

- [ ] **Step 4: Run focused suites and verify GREEN**

Run: `python -m unittest test_research_prompt_locale test_answer test_induce test_persona_titles test_aggregate_provider_error -v`.

Expected: all unittest modules pass. Run the standalone legacy scripts only if they are part of the documented gate; do not rewrite unrelated expectations.

- [ ] **Step 5: Commit**

```powershell
git add -- collector/answer.py collector/induce.py collector/aggregate.py collector/persona_titles.py collector/test_research_prompt_locale.py
git commit -m "feat(i18n): generate research artifacts in run locale"
```

### Task 4: Thread the frozen locale through the single research pipeline

**Files:**
- Modify: `collector/gov3_run.py`
- Modify: `collector/api/product.py`
- Create: `collector/test_research_pipeline_locale.py`
- Modify: `collector/test_report_persistence.py`

**Interfaces:**
- Changes: `gov3_run.run_with_progress(..., output_locale='en')`.
- Changes internal helpers: `_dims`, `_prac_note`, `_persona_tags`, `_persona_title`, `persona_cards`, `_mask_one`, `_voices`, `_all_voices`, `_process_detail` accept locale.
- API contract: `GET /api/run?q=...&locale=zh-CN` calls the same pipeline once with `output_locale='zh-CN'` and saves `source_locale='zh-CN'`.

- [ ] **Step 1: Write failing pipeline tests**

```python
def test_api_passes_frozen_locale_to_existing_pipeline(self):
    captured = {}
    def fake_run(query, progress=None, output_locale='en'):
        captured['locale'] = output_locale
        return RESULT
    # invoke product.run with locale='zh-CN', wait for worker
    self.assertEqual(captured['locale'], 'zh-CN')

def test_chinese_process_uses_masked_real_source_and_chinese_projection(self):
    detail = gov3_run._process_detail('FSD', PANEL, TEMP_DB, output_locale='zh-CN')
    self.assertTrue(any(display_i18n.has_cjk(item['text']) for item in detail['corpus']))
    self.assertNotIn(RAW_NICKNAME, json.dumps(detail, ensure_ascii=False))
```

- [ ] **Step 2: Run and verify RED**

Run: `python -m unittest test_research_pipeline_locale test_report_persistence -v`.

Expected: FAIL because locale stops at `product.run()`.

- [ ] **Step 3: Pass locale through every existing stage**

```python
res = gov3_run.run_with_progress(
    q,
    progress=prog,
    output_locale=source_locale,
)
```

In `run_with_progress`, pass the normalized locale to deterministic projections and all prompt builders. For Chinese corpus detail, use `mask.mask_text(c['text'])`; for English retain the existing non-CJK source label. Do not call a localization endpoint during research.

- [ ] **Step 4: Verify the five user-reported surfaces**

Run: `python -m unittest test_research_pipeline_locale test_report_persistence test_research_display_locale test_research_prompt_locale -v`.

Expected: Chinese fixtures assert Chinese final report values, persona cards, answer text, matched detail and source detail; English fixtures remain English.

- [ ] **Step 5: Commit**

```powershell
git add -- collector/gov3_run.py collector/api/product.py collector/test_research_pipeline_locale.py collector/test_report_persistence.py
git commit -m "fix(i18n): carry locale through research pipeline"
```

### Task 5: Correct historical declared-language mismatches

**Files:**
- Modify: `collector/api/report_localization.py`
- Modify: `collector/api/product.py`
- Modify: `collector/test_report_localization.py`

**Interfaces:**
- Produces: `detect_dominant_report_locale(report) -> 'en' | 'zh-CN' | 'unknown'` using only whitelisted DTO text leaves.
- Changes: `_effective_source_locale(row, report)` overrides a declared `en`/`zh-CN` only when the dominant actual language is the opposite language.
- Preserves: `detect_report_locale()` mixed/unknown semantics for legacy callers.

- [ ] **Step 1: Write failing mismatch tests**

```python
def test_declared_chinese_english_content_uses_detected_english(self):
    row = {'source_locale': 'zh-CN', 'source_hash': 'x', 'localization_schema': 'report-localization-v1'}
    self.assertEqual(product._effective_source_locale(row, ENGLISH_RESULT), 'en')

def test_chinese_with_fsd_terms_remains_chinese(self):
    self.assertEqual(localization.detect_dominant_report_locale(CHINESE_FSD_RESULT), 'zh-CN')
```

- [ ] **Step 2: Run and verify RED**

Run: `python -m unittest test_report_localization -v`.

Expected: declared `zh-CN` wins incorrectly before the fix.

- [ ] **Step 3: Implement dominant whitelisted-leaf detection**

```python
def detect_dominant_report_locale(report):
    dto = build_localization_dto(report, 'en')
    counts = {'en': 0, 'zh-CN': 0}
    for item in dto['items']:
        text = item['text']
        if _HAN.search(text):
            counts['zh-CN'] += 1
        elif _LATIN.search(text):
            counts['en'] += 1
    if not any(counts.values()):
        return 'unknown'
    return max(counts, key=counts.get)
```

Use this only to correct clear declared-language contradictions; do not rewrite stored rows or report JSON.

- [ ] **Step 4: Run localization and persistence tests**

Run: `python -m unittest test_report_localization test_report_persistence -v`.

Expected: all tests pass, including DTO safety and no-rerun cache behavior.

- [ ] **Step 5: Commit**

```powershell
git add -- collector/api/report_localization.py collector/api/product.py collector/test_report_localization.py
git commit -m "fix(reports): detect mislabeled historical language"
```

### Task 6: Full verification, live local restart and handoff closeout

**Files:**
- Modify: `docs/features/bilingual-language-switch/handoff.md`

**Interfaces:**
- Consumes: all prior task commits.
- Produces: verified local bilingual research behavior and exact remaining external blockers.

- [ ] **Step 1: Run complete backend gates**

```powershell
Set-Location 'D:\market pilot\bilingual.local\collector'
python -m unittest test_locale test_report_localization test_report_persistence test_aggregate_provider_error test_research_display_locale test_research_prompt_locale test_research_pipeline_locale -v
python test_auth.py
```

Expected: all unittest tests pass; auth reports `68/68 passed` or the new exact count if tests were intentionally added.

- [ ] **Step 2: Run complete frontend and build gates**

```powershell
Set-Location 'D:\market pilot\bilingual.local'
npm.cmd test
npm.cmd run build
git diff --check
```

Expected: exit 0; 26 static pages; only the existing large-chunk warning is allowed.

- [ ] **Step 3: Restart only the verified local FastAPI listener**

Resolve port 8001, verify the command line is `uvicorn api.app:app --port 8001`, terminate that process normally, and start from `D:\market pilot\bilingual.local\collector` with logs under `.local`. Verify `GET /api/health` returns HTTP 200 and `{"ok":true}`.

- [ ] **Step 4: Run one Chinese case and inspect language structure without logging sensitive text**

Verify the saved report declares `zh-CN`; count whitelisted Chinese versus English leaves for report, personas, answers and process. Confirm a language switch requests cached localization and does not create another `/api/run` job.

- [ ] **Step 5: Update handoff and commit**

```powershell
git add -- docs/features/bilingual-language-switch/handoff.md
git commit -m "docs(i18n): close research locale correction"
```

Record exact test counts, local database provenance, live service status, remaining DeepSeek/CDN/editorial blockers, and the prohibition on push/MR/deploy.
