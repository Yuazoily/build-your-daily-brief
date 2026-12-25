#!/usr/bin/env python3
"""Template hygiene & privacy gate for build-your-daily-brief (public repo)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from digest_app.config import AppConfig

SCAN_EXTS = {".py", ".js", ".mjs", ".css", ".html", ".json", ".md", ".yml", ".yaml", ".sql"}
SKIP_DIRS = {".git", "__pycache__", "node_modules", "dist_pages", "site", "data", "logs"}

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Google/Gemini API key", re.compile(r"AIza[0-9A-Za-z_-]{30,}")),
    ("OpenAI/DeepSeek-style API key", re.compile(r"\bsk-[0-9A-Za-z]{20,}")),
)
PAGES_DEV_RE = re.compile(r"https?://([a-z0-9-]+)\.pages\.dev\b", re.IGNORECASE)
ALLOWED_PAGES_SUBDOMAINS = {"my-daily-brief", "my-daily-brief-abc", "your-project", "example", "demo"}
INLINE_EVENT_RE = re.compile(r"\bon[a-z]+\s*=", re.IGNORECASE)
NODE_IMPORT_RE = re.compile(r"""(?:from|require\()\s*['"]node:""")


def check_hygiene(root: Path = PROJECT_DIR) -> list[str]:
    errors: list[str] = []

    # 1. Forbidden root files
    if (root / ".env").exists():
        errors.append("Forbidden file present: .env (never commit secrets).")
    if (root / "wrangler.toml").exists():
        errors.append("Forbidden file present: wrangler.toml (may overwrite Dashboard bindings).")

    # 2. Walk tracked-like source/config/doc files
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel_parts = set(p.relative_to(root).parts)
        if rel_parts & SKIP_DIRS:
            continue
        rel = p.relative_to(root).as_posix()
        if p.suffix not in SCAN_EXTS:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue

        # Secret patterns
        for label, pat in SECRET_PATTERNS:
            if pat.search(text):
                errors.append(f"{rel}: matched potential secret pattern ({label}).")

        # Hardcoded real .pages.dev URLs (ignore documentation placeholders)
        for m in PAGES_DEV_RE.finditer(text):
            sub = m.group(1).lower()
            if sub not in ALLOWED_PAGES_SUBDOMAINS:
                errors.append(f"{rel}: hardcoded non-placeholder pages.dev URL '{m.group(0)}'.")

        # Zero node:* imports in Cloudflare Pages Functions
        if rel.startswith("functions/") and p.suffix in {".js", ".mjs"}:
            if NODE_IMPORT_RE.search(text):
                errors.append(f"{rel}: forbidden node:* import in Cloudflare Pages Function.")

    # 3. Strict CSP check on wizard HTML
    wizard_html = root / "docs" / "wizard" / "index.html"
    if wizard_html.is_file():
        w_text = wizard_html.read_text(encoding="utf-8")
        if INLINE_EVENT_RE.search(w_text):
            errors.append("docs/wizard/index.html: contains inline on*= event handler.")

    # 4. Placeholder config.json contract
    try:
        cfg = AppConfig.load(root)
        if cfg.live_site_url != "":
            errors.append(f"config.json: live_site_url must be empty placeholder, got {cfg.live_site_url!r}.")
        if cfg.cloudflare_pages_project != "my-daily-brief":
            errors.append(
                f"config.json: cloudflare_pages_project must be 'my-daily-brief', got {cfg.cloudflare_pages_project!r}."
            )
    except Exception as exc:
        errors.append(f"config.json: AppConfig.load failed: {exc}")

    return errors


def main() -> int:
    errors = check_hygiene(PROJECT_DIR)
    if errors:
        print("TEMPLATE HYGIENE CHECK FAILED:")
        for err in errors:
            print(f"  [FAIL] {err}")
        return 1
    print("OK: Template hygiene check passed (no secrets, no wrangler.toml, zero node:* imports, valid placeholder config).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
