---
name: daily-brief-customizer
description: Customize Build Your Daily Brief v2 via brief.config.yaml, presets/, engine/, web/, and optional Cloudflare functions/ while preserving all click-to-study, anti-hallucination, and security guardrails.
---

# Daily Brief v2 Customizer

Treat [`CUSTOMIZE_WITH_AI.md`](./CUSTOMIZE_WITH_AI.md) as the single source of truth.

1. Read `CUSTOMIZE_WITH_AI.md` before modifying files.
2. Prefer editing `brief.config.yaml` and `presets/` first (module switches, exam presets, free news categories, LLM provider, theme, refresh timezone) before changing core code.
3. Verify any newly added RSS feed returns valid HTTP 200 RSS/Atom XML. Never create `wrangler.toml` or commit `.env`.
4. Run every command in the Mandatory Verification Gate of `CUSTOMIZE_WITH_AI.md`.
5. Reply to the user in concise plain everyday language summarizing changes and pointing to [`DEPLOY_GUIDE.md`](./DEPLOY_GUIDE.md).
