# Build Your Daily Brief

**A free-tier, daily auto-updating bilingual study & news PWA you can clone and reshape into your own with any AI in 10 minutes.**

[简体中文](./README.md) | **English**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Stack: Zero-Build PWA](https://img.shields.io/badge/Frontend-Zero--Build%20ES6-111318.svg)](#what-works-out-of-the-box)
[![Hosting: Free Tier](https://img.shields.io/badge/Cost-Free--Tier%20Friendly-15803d.svg)](./DEPLOY_GUIDE.md)
[![GitHub Stars](https://img.shields.io/github/stars/Yuazoily/build-your-daily-brief?style=flat&color=1d4ed8)](https://github.com/Yuazoily/build-your-daily-brief/stargazers)
[![Last Commit](https://img.shields.io/github/last-commit/Yuazoily/build-your-daily-brief?color=15803d)](https://github.com/Yuazoily/build-your-daily-brief/commits/main)
[![CI](https://github.com/Yuazoily/build-your-daily-brief/actions/workflows/ci.yml/badge.svg)](https://github.com/Yuazoily/build-your-daily-brief/actions/workflows/ci.yml)

**🚀 [Try the Live Interactive Demo](https://yuazoily.github.io/build-your-daily-brief/) · 🎛️ [Visual Configurator (No JSON Editing)](https://yuazoily.github.io/build-your-daily-brief/wizard/)**

> **Privacy Guarantee**: This template contains zero author domains, account IDs, API keys, database IDs, local caches, or personal study history. All secret placeholders are intentionally empty.
>
> **Tested Scope**: All built-in prompts, anti-hallucination guardrails, static fallback banks, and TTS audio flows are battle-tested specifically for **English (TOEFL / IELTS / Kaoyan / CET-6) + Japanese (JLPT N5–N4, plus light N3 preview) + EN/JP/ZH bilingual news**. Other languages have not been pedagogically validated — adapting to another language is experimental.

---

## Preview

| Today Checklist | Academic English |
| :---: | :---: |
| ![Desktop Today view](./docs/screenshots/desktop-today.png) | ![Desktop English study view](./docs/screenshots/desktop-english.png) |
| **Japanese (JLPT)** | **Bilingual News** |
| ![Desktop Japanese study view](./docs/screenshots/desktop-japanese.png) | ![Desktop bilingual news view](./docs/screenshots/desktop-news.png) |

<p align="center">
  <img src="./docs/screenshots/mobile-view.png" alt="Mobile fixed bottom navigation view" width="280" />
  <br />
  <sub>Mobile PWA with fixed bottom navigation — install straight to your home screen</sub>
</p>

---

## How It Works

```mermaid
flowchart LR
  A["GitHub Actions<br/>Daily 07:00 CST cron"] --> B["AI study pack + free TTS<br/>+ 17 free bilingual RSS feeds"]
  B --> C["Cloudflare Pages<br/>Free global static CDN"]
  C --> D["Desktop & Mobile PWA<br/>+ optional D1 cloud sync"]
```

---

## What Works Out of the Box

This is a real, battle-tested daily system — not a mock shell:

- **Real Daily AI Content + Anti-Repetition**: Academic English (listening, reading, cloze, sentence builder, writing, speaking) + progressive Japanese (N5–N4: JLPT `___ ___ ★ ___` star ordering, particle cloze, kanji reading, short passages / info retrieval, quick response / dialogues, long-vowel/geminate minimal pairs), backed by 2D theme × grammar rotation, 30-day cooldown words, one-shot repair, and static fallback banks.
- **Free Neural TTS (`edge-tts`)**: Zero-cost daily MP3 generation with concurrency caps, exponential backoff, backup voices, and CI audio caching.
- **4-Category Free Bilingual News Briefing**: 17 curated free, non-paywalled RSS/Atom feeds with cross-category & cross-day deduplication, natural bilingual curation, takeaways, and key terms.
- **Anti-Inflation AI Writing & Speaking Grader**: Hard word-count/error caps, hallucinated-defect filtering, and strict separation between sentence-level checks and full-essay bands.
- **Spaced Repetition + Optional Cloud Sync**: `[1, 3, 7, 14, 30]`-day review queue with optional free Cloudflare D1 bidirectional sync (conflict-safe merges, tombstones, `reset_at` guards).
- **Clean Dual-Device PWA**: Sticky desktop topbar, mobile bottom navigation, strict CSP (`script-src 'self'`), and content-hashed immutable assets.

---

## Who Is This For?

Pick the profile that fits you best — this template adapts cleanly to any of them:

| Persona | Best Setup | Daily Time |
| :--- | :--- | :--- |
| **EN / JP Exam Prep** (TOEFL / IELTS / Kaoyan / CET-6 / JLPT N5–N4, plus light N3 preview) | Full listening–reading–builder–writing loop, free neural audio, spaced-repetition review, strict anti-inflation grading, zero ads | 20–45 min |
| **Working Pros / Developers / PMs** | AI engineering & macro bilingual briefing, key terms, and light daily English listening/reading to stay sharp without noisy feeds | 10–15 min |
| **Japanese Self-Learners** (JLPT N5–N4, plus light N3 preview) | One blind listening drill, one short reading, particle/word-order practice, and two output sentences on your home screen | 15–25 min |
| **News-Only Readers (Zero Quizzes)** | Turn off study tabs and keep 3–4 curated topics delivered at 07:00 with dedupe, translation, 3-minute takeaways, and "why it matters" | 3–5 min |
| **Builders Launching a First Real AI App** | Zero server cost, zero bundler, complete free-tier cloud pipeline you can re-theme and ship as your own live site | Flexible |

---

## 3-Step Quickstart

### Step 1: Copy This Template to Your Own Private Repo
Click **[`Use this template` → `Create a new repository`](https://github.com/Yuazoily/build-your-daily-brief/generate)** (choose **`Private`** so your study data and workflow stay yours).

### Step 2: Fill This 6-Line Card and Paste It to Any AI

> **Tip**: Or use the **[Visual Configurator](https://yuazoily.github.io/build-your-daily-brief/wizard/)** to pick tracks, feeds, theme colors, and timezone with a live mini preview — then copy your AI prompt or download `config.json`.

Skip this step if you already like the default **Academic English + JLPT N5 + 4-Category News** setup.

Otherwise, paste the card below to Cursor, Claude Code, Codex, DeepSeek Harness, Antigravity, or any coding AI:

```text
Read CUSTOMIZE_WITH_AI.md first, then customize this real Daily Brief template in place without removing existing guardrails or adding heavy frameworks:

1. Study track(s) & daily time: [e.g. IELTS + 25 min/day; or English + JLPT N4; or News only]
2. Current level & goal: [e.g. B1 aiming for IELTS 7.0 in 6 months]
3. News categories (up to 4): [e.g. AI Engineering / Macro & Policy / Design / Japan Watch]
4. Visual theme & accent: [e.g. warm paper + deep teal / keep minimal neutral]
5. Preferred AI provider: [DeepSeek / Gemini / both]
6. Optional cloud sync: [Yes (Cloudflare D1 free tier) / Local static only]

Run all verification checks listed in CUSTOMIZE_WITH_AI.md and reply in plain language with what changed and my exact next deployment steps from DEPLOY_GUIDE.md.
```

<details>
<summary><strong>Not sure what to write? Copy one of 3 ready-made cards</strong></summary>

**Preset A: Single-Language Exam Prep (IELTS / Academic English, 30 min/day)**
```text
Read CUSTOMIZE_WITH_AI.md first, then customize this real Daily Brief template in place without removing existing guardrails or adding heavy frameworks:

1. Study track(s) & daily time: English exam prep only (remove Japanese tab and JP tasks), 30 min/day
2. Current level & goal: B1–B2 aiming for IELTS 7.0, focusing on reading paraphrases and strict writing feedback
3. News categories (up to 4): World & Economy / Science / AI & Engineering
4. Visual theme & accent: warm paper + deep forest green
5. Preferred AI provider: DeepSeek
6. Optional cloud sync: Yes (Cloudflare D1 free tier)

Run all verification checks listed in CUSTOMIZE_WITH_AI.md and reply in plain language with what changed and my exact next deployment steps from DEPLOY_GUIDE.md.
```

**Preset B: Commuter Tech & Bilingual Briefing (15 min/day)**
```text
Read CUSTOMIZE_WITH_AI.md first, then customize this real Daily Brief template in place without removing existing guardrails or adding heavy frameworks:

1. Study track(s) & daily time: Light English listening + short reading only (disable heavy essays and Japanese), 15 min/day
2. Current level & goal: B1–B2 maintaining crisp work and technical reading fluency
3. News categories (up to 4): AI & Engineering / Business & Product / Open Source / World
4. Visual theme & accent: keep minimal neutral
5. Preferred AI provider: DeepSeek primary + Gemini fallback
6. Optional cloud sync: Yes (Cloudflare D1 free tier)

Run all verification checks listed in CUSTOMIZE_WITH_AI.md and reply in plain language with what changed and my exact next deployment steps from DEPLOY_GUIDE.md.
```

**Preset C: Pure Bilingual News Digest (Zero Quizzes)**
```text
Read CUSTOMIZE_WITH_AI.md first, then customize this real Daily Brief template in place without removing existing guardrails or adding heavy frameworks:

1. Study track(s) & daily time: News only — remove study and review quiz modules, keep 3-minute takeaways, bookmarks, and unread filter
2. Current level & goal: No exam target; fast scanning of high-signal bilingual news with domain terms
3. News categories (up to 4): AI & Engineering / World & Economy / Science / Japan Watch
4. Visual theme & accent: clean light neutral canvas + cobalt accent
5. Preferred AI provider: Gemini (or DeepSeek)
6. Optional cloud sync: Local static only

Run all verification checks listed in CUSTOMIZE_WITH_AI.md and reply in plain language with what changed and my exact next deployment steps from DEPLOY_GUIDE.md.
```

</details>

### Step 3: Deploy Free in 5 Minutes (or Preview Locally)
- **Automated daily refresh**: Follow [DEPLOY_GUIDE.md](./DEPLOY_GUIDE.md) (step-by-step clicks for GitHub Actions + Cloudflare Pages + optional D1). Default schedule runs at `07:00 CST` (`23:00 UTC`); change `TZ` and `cron` in `.github/workflows/daily-refresh.yml` for your own timezone.
- **Quick local preview**:
  ```bash
  cp .env.example .env   # PowerShell: Copy-Item .env.example .env (falls back offline if keys left empty)
  python -m pip install -r requirements.txt
  python daily_brief.py refresh --local-only --verbose
  python -m http.server 8090 -d site
  ```
  Open `http://127.0.0.1:8090`.

---

## Documentation Map

- [CUSTOMIZE_WITH_AI.md](./CUSTOMIZE_WITH_AI.md) — Surgical architecture map, customization playbooks, guardrails, and test gates for AI coding assistants.
- [docs/wizard/](./docs/wizard/) — Zero-build Visual Configurator with live palette preview, `config.json` export, and ZH/EN AI prompt builder.
- [scripts/build_demo.py](./scripts/build_demo.py) — Builds the pure-static interactive GitHub Pages demo bundle.
- [DEPLOY_GUIDE.md](./DEPLOY_GUIDE.md) — Beginner-friendly free deployment walkthrough (GitHub Actions, Cloudflare Pages, optional D1).
- [SKILL.md](./SKILL.md) — Thin Agent Skill wrapper pointing straight to `CUSTOMIZE_WITH_AI.md`.
- [.env.example](./.env.example) — Empty local environment variable template.

## Questions & Support

- **Questions, bugs, or setup help**: Open an **[Issue](https://github.com/Yuazoily/build-your-daily-brief/issues)** or start a **[Discussion](https://github.com/Yuazoily/build-your-daily-brief/discussions)** right in this repository so others hitting the same step can benefit from the answer too.
- **Enjoying this template?**
  - Giving the repo a **Star** helps more learners find it!
  - Optional tip jar: **[Afdian](https://afdian.com/a/dailybrief)** (WeChat Pay / Alipay, completely voluntary).

---

## License

Released under the [MIT License](./LICENSE).
