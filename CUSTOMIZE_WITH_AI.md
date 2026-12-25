# CUSTOMIZE_WITH_AI — Surgical Customization Manual (For AI Assistants)

> This guide is written for the AI assistant helping a user reshape this template into their own personalized Daily Brief. **Modify the real working codebase cleanly in place** — do NOT gut features into mock demos, do NOT introduce React/Vue/Next/Vite/Tailwind unless explicitly requested, and do NOT delete any existing safety/quality guardrail.

---

## 1. Repository Map

| Path | Responsibility |
| :--- | :--- |
| `config.json` | News categories & RSS `sources`, `learning` settings (`japanese_level`, `japanese_week`, `ai_provider`, `deepseek_model`, `ai_model`), `cloudflare_pages.project_name`, `live_site_url` |
| `digest_app/config.py` | Loads `config.json` with optional env overrides (`CLOUDFLARE_PAGES_PROJECT`, `LIVE_SITE_URL`) |
| `digest_app/study/` (`common.py`, `english.py`, `japanese.py`, `orchestrator.py`) + `digest_app/ai_study.py` | Daily prompt builders, 2D orthogonal rotation matrices, 30-day cooldown words, 1-shot targeted repair, balanced MCQ shuffling, single-pass explanation letter remapping (quote-protected), verbatim evidence validation (`ai_study.py` is a thin re-export facade) |
| `digest_app/banks/` (`en_banks.py`, `jp_banks.py`) + `digest_app/fallback_banks.py` | Verified static fallback banks for offline/degraded resilience + JP verb/adj drill banks (`fallback_banks.py` is a thin re-export facade) |
| `digest_app/audio_gen.py` | `edge-tts` synthesis (concurrency capped `<=3`, retries, backup voice, MP3 stitching, persistent drill audio cache) |
| `digest_app/collector.py` | RSS/Atom fetching, keyword filtering, category classification |
| `digest_app/translation.py` | Cross-category dedupe, bilingual news curation, takeaways, `why_it_matters`, `key_terms` |
| `digest_app/learning.py` | External listening/reading feed harvesting, weak-profile fetching (`SITE_ACCESS_TOKEN` optional Bearer) |
| `digest_app/storage.py` | Local SQLite state, `daily_snapshots`, retention pruning |
| `digest_app/service.py` | Main pipeline orchestration, parallel stages, `--reuse-today` snapshot & recursive audio cache reuse (SHA-256 config signature) |
| `digest_app/render/` (`helpers.py`, `today_review.py`, `english_panel.py`, `japanese_panel.py`, `news_market.py`) + `digest_app/local_site.py` | Zero-build static HTML section renderers (`render/`) & site assembler (`local_site.py`), content-hashed `site/assets/*`, `_headers` strict CSP, `manifest.json` |
| `digest_app/web_assets/modules/` (`00_boot_nav.js`..`60_news_init.js`) | Native ES6 frontend modules concatenated at build time into one strict IIFE (`app.<hash>.js`), reading `#daily-brief-config` JSON tag + `window.__JP_BANKS__` |
| `digest_app/web_assets/style.css` | Minimal neutral design tokens, sticky desktop topbar, mobile fixed bottom nav |
| `digest_app/llm_client.py` | DeepSeek & Gemini JSON API clients (explicitly skips `thought: true` reasoning parts) |
| `digest_app/deploy.py` | Wrangler/npx Cloudflare Pages deploy helper |
| `functions/_lib/ai_common.js` | Shared LLM endpoints, `GEMINI_RESTRICTED_COLOS`, `stripJsonFences`, `extractGeminiJson` |
| `functions/_lib/security.js` | `isAllowedOrigin(request, env)` (`ALLOWED_ORIGINS` env allowlist), `constantTimeEqual`, `checkSiteAccessToken`, `readJsonWithLimit` |
| `functions/_lib/sync_merge.js` | Conflict-safe merge rules (`reset_at` guards, bookmark tombstones, payload caps) |
| `functions/api/sync.js` | `GET`/`POST /api/sync` (Cloudflare D1, standalone `PRAGMA` outside `db.batch()`, `>45d` ephemeral pruning) |
| `functions/api/grade.js` | `POST /api/grade` (anti-inflation rubric, bug hallucination filters, single-sentence vs essay split) |
| `functions/api/pronunciation.js` | `POST /api/pronunciation` (weighted Needleman–Wunsch DP word alignment, Gemini / Workers AI Whisper fallback) |
| `schema.sql` | Cloudflare D1 schema + composite indexes |
| `scripts/build_demo.py` | Pure-static GitHub Pages interactive demo bundle builder (`asset_base="./"`, `demo_mode=True`) |
| `scripts/check_template_hygiene.py` | Automated secret, `wrangler.toml`, `node:*` import, CSP, and placeholder config gate |
| `tests/e2e/` (`run_e2e.py`, `test_e2e_playwright.py`) | Playwright real-browser 3-viewport E2E suite & `--update-screenshots` demo screenshot generator |
| `docs/wizard/` | Zero-build Visual Configurator (`wizard_core.js`, `index.html`, `wizard.css`, `wizard.js`) |
| `.github/workflows/ci.yml` | Push/PR CI running Python/Node tests, syntax checks, hygiene gate, and demo smoke build |
| `.github/workflows/deploy-demo.yml` | GitHub Pages deployment workflow for the interactive demo and visual configurator |
| `.github/workflows/daily-refresh.yml` | Daily cron (`23:00 UTC` = `07:00 CST`), push `--reuse-today` fast path, audio/DB caches |

---

## 2. Surgical Customization Playbooks

### Audience-to-Architecture Quick Mapping

| User Persona | Keep / Adjust | Remove / Simplify Cleanly |
| :--- | :--- | :--- |
| **Dual-Language Exam Prep** (default) | All 5 tabs (`Today`, `Review`, primary EN, secondary JP, `News`); tune `japanese_level` / `japanese_week` and exam prompts | Adjust persona labels & RSS topics only |
| **Single-Language Exam Prep** (e.g. IELTS / Kaoyan / CET-6) | Primary track + `Review` + `Today` + `News`; align `grade.js` rubric & `digest_app/banks/` | Hide secondary language tab/nav & drop its keys from `DAILY_TASKS` denominator and `service.py` AI/audio steps so check-in still reaches 100% |
| **Commuter Tech Briefing** (10–15 min) | Short listening + short reading + `News` takeaways + `key_terms`; keep `edge-tts` audio light | Disable essay/speaking/builder cards & drop removed items from `DAILY_TASKS` / `digest_app/web_assets/modules/20_today_review.js` check-in calculations |
| **Japanese Self-Learner** (JLPT N5–N4, plus light N3 preview) | Keep the Japanese track (adjust `japanese_level` / `japanese_week`), furigana anti-spoiler rules, and CJK line-breaking | Optionally disable English or narrow to quick daily drills and drop removed keys from `DAILY_TASKS` |
| **News-Only Digest** (zero quizzes) | Keep `collector.py`, `translation.py`, `market.py` (optional), `News` tab, bookmarks/read filter, and `digest_app/render/` (`local_site.py`) | Remove study/review tabs, skip `digest_app/study/` & `audio_gen.py` calls in `service.py`, set `Today` as `News` takeaways landing view |

### A. Change Target Exam, Level, or Language Scope
- **Tested scope warning**: All built-in prompts, anti-hallucination validators, fallback banks, and audio flows are battle-tested only for **English + Japanese (JLPT N5–N4, plus light N3 preview)**. If a user explicitly asks for another language (e.g., an untested third language), **warn them upfront** that it has not been pedagogically validated and will be an experimental adaptation.
- Update learner persona, rubric targets, and prompt templates **in place** in:
  - `digest_app/study/` (`english.py`, `japanese.py`, `orchestrator.py` — listening, reading, builder, writing, secondary language prompts & rotation targets)
  - `digest_app/banks/` (`en_banks.py`, `jp_banks.py` — keep fallback banks aligned with the new exam/language; verify unique cloze answers & short chunk lengths)
  - `functions/api/grade.js` (update rubric system prompt & score framing to match the new exam while preserving anti-inflation caps and bug filtering)
  - `functions/api/pronunciation.js` (if keeping speaking; update interviewer prompt)
  - `digest_app/render/today_review.py` (`DAILY_TASKS` display labels — keep internal task keys stable unless migrating D1/localStorage) & `digest_app/web_assets/modules/20_today_review.js` (`NEXT_ACTION_META` labels)
- If the user wants **single-language** or **news-only**, hide/omit the unwanted track cleanly from nav, daily check-in denominator, and `service.py` generation rather than leaving broken empty tabs.

### B. Swap News Categories & Free RSS Feeds
1. Update `sources` in `config.json` (recommended: 3–4 categories, 3–4 free non-paywalled feeds per category, `include_keywords`/`exclude_keywords` to cut noise).
2. **Verify every new RSS URL** with a quick Python fetch returning HTTP `200` and valid RSS/Atom XML with fresh entries before committing.
3. Update category constants & fallback labels in sync:
   - `digest_app/collector.py` (keyword classification rules)
   - `digest_app/render/helpers.py` (`CATEGORY_ORDER`, `CATEGORY_LABELS`)
   - `digest_app/translation.py` (editor persona, allowed category names, default fallback category)
   - `digest_app/storage.py` (`latest_articles` SQL ordering if category names changed)

### C. Customize Visual Theme & Layout
- Edit CSS custom properties at the top of `digest_app/web_assets/style.css` (canvas, surface, border, text, single accent color — keep green/red strictly for right/wrong answer feedback).
- Keep these layout invariants intact:
  - `overflow-x: clip` (NEVER `overflow-x: hidden`) on `html, body` so desktop `position: sticky` header keeps working.
  - Compact topbar band for `769px–960px` so no nav item or status pill clips.
  - NO `transform`, `filter`, or `backdrop-filter` on `.site-header` or any ancestor of the mobile fixed bottom nav (`<=768px`), and keep `>=100px` bottom padding clearance.
  - Mobile touch targets `>=36–38px`, `[hidden] { display: none !important; }`, CJK `line-break: strict; word-break: normal;`.
  - Keep `manifest.json` theme colors aligned in `digest_app/local_site.py`.

### D. Switch AI Providers / Models
- `config.json` supports `ai_provider`: `"deepseek"` (default) or `"gemini"`, plus `deepseek_model`, `ai_model`, `ai_fallback_model`.
- Both `digest_app/llm_client.py` and `functions/_lib/ai_common.js` already handle JSON fence stripping and skipping `thought: true` parts from reasoning models.
- Never hardcode API keys anywhere; always read from environment variables / GitHub Secrets / Cloudflare Pages Secrets.

---

## 3. Battle-Tested Guardrails (DO NOT BREAK)

1. **MCQ & Explanation Integrity**:
   - Balanced deterministic shuffle: cap per letter (`max 2` for 4–5Q batches), NEVER allow 3 consecutive identical letters (`C, C, C`).
   - Single-pass `re.sub` explanation letter remapping protecting quoted verbatim evidence spans (`"..."` / `“...”`) and prose abbreviations (`A student`, `B2`, `C1`, `AI`, `DNA`, `AM/PM`).
   - Reading/listening explanations cite **verbatim target-language quotes** rather than translated paraphrases.
2. **Anti-Spoiler & Fairness**:
   - Hide Chinese/native meanings before answering where tested; keep furigana toggle scoped strictly to reading passages (never leaking into kanji-reading quiz items).
   - Validate cloze unique answers and short sentence-builder chunk lengths; block incomplete locking.
   - Anti-inflation essay grading: hard word-count & hard-error caps; drop no-op, negated, and hallucinated bugs; never extrapolate single-sentence translation scores into full-essay exam bands.
3. **Audio & Pipeline Resilience**:
   - `edge-tts` concurrency `<=3`, retries with backoff, backup voice, persistent drill cache.
   - Frontend monotonic audio playback generation guard + immediate mutual exclusion across players.
   - Keep `--reuse-today` snapshot reuse walking ALL nested `"audio/*.mp3"` strings (including list-valued `option_audio_paths`) and hashing config fields into the snapshot signature.
   - Preserve offline fallback banks so a transient API outage never ships a blank site.
4. **Cloud Sync & Security**:
   - **ZERO `node:*` imports** in `functions/` (Cloudflare Pages runtime).
   - **Strict CSP**: `script-src 'self'` (zero `'unsafe-inline'`, zero inline `on*=` attributes); pass dynamic daily config via `<script id="daily-brief-config" type="application/json">`.
   - **Standalone `PRAGMA`**: NEVER place `PRAGMA table_info(...)` inside D1 `db.batch()` — run it standalone in `try/catch` with additive `ALTER TABLE` fallback checking `err.message`, `err.cause?.message`, and `String(err)`.
   - Keep conflict-safe merge (`reset_at`, bookmark tombstones, payload caps, background `>45d` ephemeral pruning).
   - **Origin allowlist**: configure cross-origin browser origins via `env.ALLOWED_ORIGINS` (comma-separated); never hardcode personal domains.
   - **NEVER create `wrangler.toml`** in the repository (prevents overwriting Dashboard D1/secret bindings).
   - Note on `SITE_ACCESS_TOKEN`: `digest_app/web_assets/modules/10_cloud_sync.js` does not attach Bearer auth headers by default; advise users to use **Cloudflare Access** for private site protection unless you also add frontend token-header UI.

---

## 4. Mandatory Verification Gate

Before reporting completion to the user, run ALL checks below:

```powershell
# 1. Python test suite (fail on SyntaxWarning)
python -W error::SyntaxWarning -m unittest discover -s tests

# 2. JS syntax check on frontend modules, concatenated bundle, & all edge functions
Get-ChildItem digest_app/web_assets/modules/*.js | ForEach-Object { node --check $_.FullName }
python -c "from digest_app.render.helpers import load_app_script; import subprocess, sys; sys.exit(subprocess.run(['node', '--check'], input=load_app_script(), text=True, encoding='utf-8').returncode)"
Get-ChildItem functions -Recurse -Filter *.js | ForEach-Object { node --check $_.FullName }

# 3. Verify zero node:* imports in functions/
Select-String -Path (Get-ChildItem functions -Recurse -Filter *.js).FullName -Pattern 'node:'

# 4. Node unit tests & template hygiene check
node --test tests/test_sync_merge.mjs tests/test_security_and_pronunciation.mjs tests/test_wizard.mjs
python scripts/check_template_hygiene.py
```

Also scan the repo to verify **zero leaked secrets, real API keys, `.env` files, or `wrangler.toml`**.

Finally, reply to the user in **plain everyday language**: summarize what was customized, confirm everything passed internal checks, and point them to `DEPLOY_GUIDE.md` for their exact next click-by-click steps.
