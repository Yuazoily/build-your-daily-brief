---
name: daily-brief-customizer
description: Customize the real Daily Brief open-source template repository in place for any exam, language(s), news topics, or visual theme while preserving all quality, audio, sync, and security guardrails.
---

# Daily Brief Customizer

Thin Agent Skill wrapper for this template repository. Do not duplicate rules here — treat [`CUSTOMIZE_WITH_AI.md`](./CUSTOMIZE_WITH_AI.md) as the single source of truth.

## Workflow

1. Read [`CUSTOMIZE_WITH_AI.md`](./CUSTOMIZE_WITH_AI.md) completely before editing any file.
2. Gather the user's preferences (target language(s)/exam, level/goal, daily minutes, 3–4 news categories, visual theme/accent, AI provider, and optional cloud sync). If the user already filled the 6-line personalization card from [`README.md`](./README.md), proceed directly.
3. Apply surgical **in-place** changes strictly following the playbooks and guardrails in `CUSTOMIZE_WITH_AI.md`. Verify every new RSS feed returns HTTP `200` valid RSS/Atom XML before writing it into `config.json`. Never create `wrangler.toml`, never commit `.env` or API keys, and never introduce heavy frontend frameworks unless explicitly requested.
4. Run every check in the **Mandatory Verification Gate** in `CUSTOMIZE_WITH_AI.md` (Python tests with `-W error::SyntaxWarning`, `node --check` on frontend and all edge functions, zero `node:*` scan in `functions/`, Node unit tests, and secret-leak scan).
5. Reply to the user in plain, everyday language summarizing what changed and pointing them to [`DEPLOY_GUIDE.md`](./DEPLOY_GUIDE.md) for deployment.
