# CUSTOMIZE_WITH_AI — v2 Architecture & Customization Guide

> Reference manual for AI coding assistants customizing `build-your-daily-brief` v2. Always prefer configuring `brief.config.yaml` and `presets/` before touching core code.

## 1. Repository Map (v2)

| Path | Responsibility |
| :--- | :--- |
| `brief.config.yaml` | Single source of truth: site theme, track switches, sub-module flags, exam presets, free news categories/RSS feeds, universal LLM config, audio & deploy target |
| `presets/english/*.yaml` | Exam preset packs (`toefl-2026`, `ielts`, `kaoyan`, `cet6`, `commuter`) |
| `presets/japanese/*.yaml` | JLPT preset packs (`jlpt-n5`, `jlpt-n4`, `jlpt-n3`) |
| `presets/starters/*.yaml` | 1-click starter scenario overlays (`dual-exam`, `english-only`, `japanese-only`, `kaoyan-sprint`, `commuter-brief`) |
| `brief.py` | Thin CLI entrypoint (`validate`, `presets`, `status`, `refresh`, `demo`, `publish`) |
| `engine/config.py` / `presets.py` / `schema.py` | Strict YAML config validation, preset loader, dynamic `today.tasks` builder, `brief.json` v2 schema validator |
| `engine/llm.py` / `llm_adapter.py` | Universal LLM client (`deepseek`, `openai_compatible`, `gemini`) with retry, fallback, thought-part filtering, and exam-preset framing |
| `engine/collector.py` / `news.py` / `storage.py` / `market.py` | Free-category RSS collector, global cross-category dedupe + LLM bilingual curation, SQLite state, macro ticker |
| `engine/study/` + `engine/banks/` + `engine/study_service.py` | Battle-tested EN/JP prompt builders, balanced MCQ shuffle, quote-protected letter remapping, verbatim evidence validation, offline fallback banks |
| `engine/audio.py` | `edge-tts` neural MP3 synthesis (`<=3` concurrency, retries, backup voices, frame-aware stitching, persistent drill cache) |
| `engine/pipeline.py` / `demo.py` | Headless daily refresh (`--reuse-today` cache) and offline-safe demo bundle generator (`brief.json`, `jp_banks.json`, `presets.json`) |
| `web/` | React 19 + TypeScript + Vite (`base: "./"`) + Tailwind CSS v4 click-to-study PWA + built-in Studio Configurator |
| `functions/` | Optional Tier 2 Cloudflare Pages Functions (`sync.js`, `grade.js`, `pronunciation.js`; **ZERO `node:*` imports!**) |
| `schema.sql` | Cloudflare D1 schema for optional Tier 2 cloud sync |
| `scripts/check_hygiene.py` | Automated secret, personal-token, `wrangler.toml`, `node:*`, CSP, and placeholder config gate |
| `.github/workflows/` | `daily-refresh.yml` (Tier 1 GH Pages default / Tier 2 CF Pages auto-switch), `deploy-demo.yml`, `ci.yml` |
| `tests_v2/` | Python unittest suite, Node edge-function tests, and Playwright E2E + screenshot generator |

## 2. Hard Guardrails (DO NOT BREAK)

1. **Zero `node:*` imports** in `functions/`.
2. **NEVER create `wrangler.toml`** or commit `.env` / real API keys.
3. **Standalone `PRAGMA`**: never run `PRAGMA table_info(...)` inside D1 `db.batch()`.
4. **Anti-spoiler & quiz integrity**: keep balanced MCQ shuffling, quote-protected letter remapping, verbatim `evidence_quote` validation, and furigana strictly scoped to reading passages (never on kanji quiz items).
5. **Dual-tier cloud automation**: keep `daily-refresh.yml` defaulting cleanly to GitHub Pages when `CLOUDFLARE_API_TOKEN` is absent, and auto-deploying to Cloudflare Pages when present.
6. **Layout invariants**: use `overflow-x: clip` (never `hidden`) on `html, body`, and keep mobile fixed bottom nav free of `transform`/`filter` ancestors.

## 3. Mandatory Verification Gate

```powershell
python brief.py validate
python brief.py presets
python -W error::SyntaxWarning -m unittest discover -s tests_v2 -v
node --test tests_v2/test_sync_merge.mjs tests_v2/test_security_and_pronunciation.mjs
Get-ChildItem functions -Recurse -Filter *.js | ForEach-Object { node --check $_.FullName }
npm --prefix web run test
npm --prefix web run typecheck
npm --prefix web run build
python scripts/check_hygiene.py
python tests_v2/test_e2e_v2.py
```
