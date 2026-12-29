#!/usr/bin/env python3
"""Repository hygiene & privacy gate for build-your-daily-brief v2."""

from __future__ import annotations

import re
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from engine.config import load_config

SCAN_EXTS = {".py", ".js", ".mjs", ".ts", ".tsx", ".css", ".html", ".json", ".yaml", ".yml", ".md", ".sql"}
SKIP_DIRS = {".git", "__pycache__", "node_modules", "dist", "dist_pages", "site", "data", "logs", "public"}

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Google/Gemini API key", re.compile(r"AIza[0-9A-Za-z_-]{30,}")),
    ("OpenAI/DeepSeek-style API key", re.compile(r"\bsk-[0-9A-Za-z]{20,}")),
)
FORBIDDEN_PERSONAL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("yuazo.me", re.compile(r"yuazo\.me", re.IGNORECASE)),
    ("9f3k7q2m", re.compile(r"9f3k7q2m", re.IGNORECASE)),
    ("shanbei", re.compile(r"\bshanbei\b", re.IGNORECASE)),
    ("扇贝", re.compile(r"扇贝")),
    ("识日", re.compile(r"识日")),
    ("Chinese CS freshman", re.compile(r"Chinese CS freshman", re.IGNORECASE)),
)
PAGES_DEV_RE = re.compile(r"https?://([a-z0-9-]+)\.pages\.dev\b", re.IGNORECASE)
ALLOWED_PAGES_SUBDOMAINS = {"my-daily-brief", "my-daily-brief-abc", "your-project", "example", "demo"}
INLINE_EVENT_RE = re.compile(r"\bon[a-z]+\s*=", re.IGNORECASE)
NODE_IMPORT_RE = re.compile(r"""(?:from|require\()\s*['"]node:""")


def check_hygiene(root: Path = PROJECT_DIR) -> list[str]:
    errors: list[str] = []

    if (root / ".env").exists():
        errors.append("Forbidden file present: .env (never commit secrets).")
    if (root / "wrangler.toml").exists():
        errors.append("Forbidden file present: wrangler.toml (may overwrite Dashboard bindings).")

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

        for label, pat in SECRET_PATTERNS:
            if pat.search(text):
                errors.append(f"{rel}: matched potential secret pattern ({label}).")

        if not rel.startswith("scripts/check_hygiene.py"):
            for label, pat in FORBIDDEN_PERSONAL_PATTERNS:
                if pat.search(text):
                    errors.append(f"{rel}: matched personal token ({label}).")

        for m in PAGES_DEV_RE.finditer(text):
            sub = m.group(1).lower()
            if sub not in ALLOWED_PAGES_SUBDOMAINS:
                errors.append(f"{rel}: hardcoded non-placeholder pages.dev URL '{m.group(0)}'.")

        if rel.startswith("functions/") and p.suffix in {".js", ".mjs"}:
            if NODE_IMPORT_RE.search(text):
                errors.append(f"{rel}: forbidden node:* import in Cloudflare Pages Function.")

    web_html = root / "web" / "index.html"
    if web_html.is_file() and INLINE_EVENT_RE.search(web_html.read_text(encoding="utf-8")):
        errors.append("web/index.html: contains inline on*= handler.")

    try:
        cfg = load_config(root)
        if cfg.deploy.live_site_url != "":
            errors.append(f"brief.config.yaml: live_site_url must be empty placeholder, got {cfg.deploy.live_site_url!r}.")
        if cfg.deploy.cloudflare_pages_project != "my-daily-brief":
            errors.append(
                f"brief.config.yaml: cloudflare_pages_project must be 'my-daily-brief', got {cfg.deploy.cloudflare_pages_project!r}."
            )
    except Exception as exc:
        errors.append(f"brief.config.yaml validation failed: {exc}")

    return errors


def main() -> int:
    errors = check_hygiene(PROJECT_DIR)
    if errors:
        print("HYGIENE CHECK FAILED:")
        for err in errors:
            print(f"  [FAIL] {err}")
        return 1
    print("OK: Hygiene check passed (zero secrets, zero personal tokens, no wrangler.toml, zero node:* imports, valid placeholder config).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
