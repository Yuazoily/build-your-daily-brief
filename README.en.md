# Build Your Daily Brief v2

**Stop hunting for test papers, audio tracks, and scattered prep apps. Wake up to a fresh, cloud-generated click-to-study language workbench with neural voices—free to host and driven by a single YAML file.**

[简体中文](./README.md) | English

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Config: Single YAML](https://img.shields.io/badge/Config-Single%20YAML-0f172a.svg)](./brief.config.yaml)
[![Frontend: React + Vite + TS](https://img.shields.io/badge/Frontend-React%20%2B%20TS%20%2B%20Tailwind-1d4ed8.svg)](#what-makes-v2-different)
[![Hosting: 2-Tier Free Cloud](https://img.shields.io/badge/Cloud-GitHub%20Pages%20%2F%20Cloudflare-15803d.svg)](./DEPLOY_GUIDE.md)
[![CI](https://github.com/Yuazoily/build-your-daily-brief/actions/workflows/ci.yml/badge.svg)](https://github.com/Yuazoily/build-your-daily-brief/actions/workflows/ci.yml)

**🚀 [Live Interactive Demo (5 Live Scenarios + Built-in Studio Configurator)](https://yuazoily.github.io/build-your-daily-brief/)**

---

## Preview

| Today Dashboard | English Track |
| :---: | :---: |
| ![Today Dashboard](./docs/screenshots/desktop-today.png) | ![English Track](./docs/screenshots/desktop-english.png) |
| **Japanese JLPT Track** | **Bilingual News** |
| ![Japanese Track](./docs/screenshots/desktop-japanese.png) | ![Bilingual News](./docs/screenshots/desktop-news.png) |
| **Live Studio Configurator** | **Mobile Bottom Nav** |
| ![Studio Configurator](./docs/screenshots/desktop-studio.png) | <img src="./docs/screenshots/mobile-view.png" alt="Mobile View" width="240" /> |

---

## The Click-to-Study Loop (100% Preserved)

- **English Track** (presets: `toefl-2026`, `ielts`, `kaoyan`, `cet6`, `commuter`): Split-pane academic/daily-life reading with verbatim quote verification, word completion blanks, multi-accent `edge-tts` neural audio listening, tap-to-assemble sentence builder, two-stage writing with optional anti-inflation grading, and listen-and-repeat / mock-interview speaking recorder.
- **Japanese JLPT Track** (presets: `jlpt-n5` W1–W4, `jlpt-n4`, `jlpt-n3`): Anti-spoiler kanji/vocab quiz (furigana strictly scoped to reading passages), `___ ___ ★ ___` grammar builder, particle cloze, verb/adjective conjugation reflex drill, 2-sentence translation, blind dialogue & quick-response listening with shadowing playback, and long-vowel/geminate phonetics.
- **FSRS-5 Interactive Review**: Wrong answers, writing blocks, and news terms auto-collect as interactive flashcards scheduled by FSRS-5, with Anki `.tsv` and JSON backup export.
- **Free-Category Bilingual News**: 17 curated non-paywalled feeds with fully customizable categories, cross-day/cross-category deduplication, 3-minute takeaways, bilingual toggle, bookmarks, and Markdown export.

## What Makes v2 Different

1. **True single-file configuration (`brief.config.yaml`)**: Toggle tracks and sub-modules cleanly—navigation, daily checklist, AI calls, and audio generation automatically adapt with zero dead tabs.
2. **Decoupled headless engine + modern React PWA**: `engine/` (Python) outputs validated JSON + MP3; `web/` (React 19 + TypeScript + Vite + Tailwind v4) ships 4 editorial themes (`paper-ink`, `warm-study`, `midnight`, `sakura-zen`) and a live **Studio** YAML configurator.
3. **Universal LLM support**: Works natively with **DeepSeek**, **any OpenAI-compatible endpoint** (OpenAI, OpenRouter, SiliconFlow, OneAPI, local Ollama/vLLM), and **Google Gemini** with retry & fallback.
4. **Two-tier 100% cloud-automated deployment** (no local daily scripts!):
   - **Tier 1 (Default · 3 min · GitHub Pages only)**: GitHub Actions refreshes daily at 07:00 and deploys directly to GitHub Pages with just 1 AI API key.
   - **Tier 2 (Optional upgrade · Cloudflare Pages + D1)**: Adds cross-device cloud sync and live in-browser AI essay grading & pronunciation coaching.

See [**DEPLOY_GUIDE.md**](./DEPLOY_GUIDE.md) for **GitHub Student Developer Pack perks (free Pro + free domain)**, free AI API quotas, custom domain binding (Cloudflare Pages & GitHub Pages), mobile PWA installation, FAQ, and two-tier cloud launch. See [**CUSTOMIZE_WITH_AI.md**](./CUSTOMIZE_WITH_AI.md) for the v2 developer/AI guide.

## License

MIT — Legacy v1 remains archived on the `v1-legacy` git tag and branch.
