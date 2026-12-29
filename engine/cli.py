from __future__ import annotations

import argparse
import os
from pathlib import Path

from .config import ConfigError, load_config
from .demo import build_demo_data
from .deploy import publish_cloudflare_pages
from .llm import inspect_llm_env_status
from .logging_setup import configure_logging
from .pipeline import run_refresh
from .presets import (
    list_english_presets,
    list_japanese_presets,
    list_starter_presets,
    load_english_preset,
    load_japanese_preset,
)
from .runtime import AlreadyRunningError, ProcessLock
from .schema import build_daily_tasks


def _load_dotenv(env_path: Path) -> None:
    if not env_path.is_file():
        return
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        os.environ.setdefault(key, val)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="brief.py",
        description="Daily Brief v2 headless content, study, and neural-audio engine.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Validate brief.config.yaml, presets, and LLM env.")
    p_val.add_argument("--config", type=Path, default=None)

    sub.add_parser("presets", help="List built-in English, Japanese, and starter presets.")

    p_status = sub.add_parser("status", help="Show current configuration summary.")
    p_status.add_argument("--config", type=Path, default=None)

    p_ref = sub.add_parser("refresh", help="Fetch news, generate daily study pack + audio, write brief.json.")
    p_ref.add_argument("--config", type=Path, default=None)
    p_ref.add_argument("--out", type=Path, default=None, help="Output public directory (default: web/public).")
    p_ref.add_argument("--date", default=None, help="Override run date (YYYY-MM-DD).")
    p_ref.add_argument("--reuse-today", action="store_true", help="Reuse cached snapshot & audio when config signature matches.")
    p_ref.add_argument("--local-only", action="store_true", help="Skip optional deploy step.")
    p_ref.add_argument("--verbose", action="store_true")

    p_demo = sub.add_parser("demo", help="Generate offline-safe demo brief.json, jp_banks.json, presets.json, and audio.")
    p_demo.add_argument("--config", type=Path, default=None)
    p_demo.add_argument("--out", type=Path, default=None, help="Output public directory (default: web/public).")
    p_demo.add_argument("--date", default="2026-12-29")
    p_demo.add_argument("--skip-audio", action="store_true")
    p_demo.add_argument("--verbose", action="store_true")

    p_pub = sub.add_parser("publish", help="Optionally deploy built web/dist to Cloudflare Pages via Wrangler.")
    p_pub.add_argument("--config", type=Path, default=None)
    p_pub.add_argument("--dist", type=Path, default=None)
    return parser


def _cmd_validate(project_dir: Path, config_path: Path | None) -> int:
    cfg = load_config(project_dir, config_path=config_path)
    en_preset = load_english_preset(project_dir, cfg.english.preset) if cfg.english.enabled else None
    jp_preset = load_japanese_preset(project_dir, cfg.japanese.preset) if cfg.japanese.enabled else None
    tasks = build_daily_tasks(cfg, en_preset, jp_preset)
    enabled_sources = sum(1 for s in cfg.news.sources if s.enabled)

    print("Daily Brief v2 config: VALID")
    print(f"  Site: {cfg.site.title} (theme={cfg.site.theme}, locale={cfg.site.locale})")
    print(
        f"  English: {'ON' if cfg.english.enabled else 'OFF'}"
        + (f" (preset={cfg.english.preset}, {cfg.english.daily_minutes} min)" if cfg.english.enabled else "")
    )
    print(
        f"  Japanese: {'ON' if cfg.japanese.enabled else 'OFF'}"
        + (f" (preset={cfg.japanese.preset}, week={cfg.japanese.week})" if cfg.japanese.enabled else "")
    )
    print(f"  Review (FSRS): {'ON' if cfg.review.enabled else 'OFF'}")
    print(
        f"  News: {'ON' if cfg.news.enabled else 'OFF'}"
        + (f" ({len(cfg.news.categories)} categories, {enabled_sources} enabled feeds)" if cfg.news.enabled else "")
    )
    print(f"  Daily tasks: {len(tasks)}")
    print(f"  Deploy target: {cfg.deploy.target} ({cfg.deploy.timezone} @ {cfg.deploy.refresh_hour:02d}:00)")
    print("  LLM providers:")
    for item in inspect_llm_env_status(cfg.llm):
        state = "configured" if item["configured"] else "missing"
        print(f"    [{item['role']}] {item['provider']} / {item['model']} (env={item['api_key_env']}: {state})")
    print(f"  Content signature: {cfg.content_signature()[:12]}")
    return 0


def _cmd_presets(project_dir: Path) -> int:
    print("English presets:")
    for p in list_english_presets(project_dir):
        print(f"  - {p.id:12s} | {p.name_zh} ({p.name}, {p.level})")
    print("\nJapanese presets:")
    for p in list_japanese_presets(project_dir):
        wk = "weeks 1-4" if p.supports_weeks else "single tier"
        print(f"  - {p.id:12s} | {p.name_zh} ({p.name}, {wk})")
    print("\nStarter overlays:")
    for s in list_starter_presets(project_dir):
        print(f"  - {s.id:16s} | {s.name_zh} (~{s.daily_minutes} min)")
    return 0


def main(argv: list[str] | None = None) -> int:
    project_dir = Path(__file__).resolve().parent.parent
    _load_dotenv(project_dir / ".env")
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command in {"validate", "status"}:
            return _cmd_validate(project_dir, args.config)
        if args.command == "presets":
            return _cmd_presets(project_dir)
        if args.command == "demo":
            configure_logging(project_dir / "logs", verbose=args.verbose)
            out_dir = args.out or (project_dir / "web" / "public")
            path = build_demo_data(
                project_dir,
                out_dir,
                config_path=args.config,
                demo_date=args.date,
                skip_audio=args.skip_audio,
            )
            print(f"Demo generated: {path}")
            return 0
        if args.command == "refresh":
            configure_logging(project_dir / "logs", verbose=args.verbose)
            cfg = load_config(project_dir, config_path=args.config)
            with ProcessLock(project_dir / "data" / "runtime.lock"):
                res = run_refresh(
                    cfg,
                    output_dir=args.out or (project_dir / "web" / "public"),
                    reuse_today=args.reuse_today,
                    run_date=args.date,
                    build_sha=os.environ.get("BUILD_SHA", "").strip(),
                )
            print(
                f"Refresh complete: date={res.run_date}, news={res.news_count}, "
                f"study_source={res.study_source}, reused={res.reused_snapshot}"
            )
            return 0
        if args.command == "publish":
            cfg = load_config(project_dir, config_path=args.config)
            dist_dir = (args.dist or (project_dir / "web" / "dist")).resolve()
            ok = publish_cloudflare_pages(
                project_dir,
                dist_dir,
                cfg.deploy.cloudflare_pages_project,
            )
            return 0 if ok else 1
        return 2
    except AlreadyRunningError as exc:
        print(f"SKIPPED: {exc}")
        return 0
    except ConfigError as exc:
        print(f"CONFIG ERROR: {exc}")
        return 2
