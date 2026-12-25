from __future__ import annotations

import argparse
import json
import logging
import os
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from .config import AppConfig, ConfigError
from .deploy import publish_cloudflare_pages
from .learning import fetch_learning_snapshot
from .logging_setup import configure_logging
from .market import fetch_market_snapshot
from .runtime import AlreadyRunningError, ProcessLock
from .service import run_auto, run_collect, run_refresh
from .storage import Storage
from .translation import Translator


LOGGER = logging.getLogger(__name__)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Collect daily news, market data, and language-learning "
            "materials, then publish the web dashboard."
        )
    )
    parser.add_argument(
        "mode",
        choices=(
            "auto",
            "refresh",
            "collect",
            "market",
            "learning",
            "publish",
            "preview",
            "status",
        ),
        help=(
            "auto: refresh once on the first connected sign-in each day; "
            "refresh: collect and publish now; collect: collect only; "
            "publish: upload the current site; preview: refresh and publish; "
            "status: show local status."
        ),
    )
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument(
        "--reuse-today",
        action="store_true",
        help="Rebuild site from today's cached snapshot and audio when available.",
    )
    parser.add_argument(
        "--local-only",
        action="store_true",
        help="Build the local site without deploying to Cloudflare Pages.",
    )
    return parser


def _print_status(config: AppConfig, storage: Storage) -> None:
    stats = storage.stats()
    print("Schedule: first connected sign-in each day")
    print(f"Enabled sources: {len(config.sources)}")
    print(f"Stored articles: {stats['article_count']}")
    print("Recent site refreshes:")
    if not stats["latest_runs"]:
        print("  None")
    for row in stats["latest_runs"]:
        published = "published" if row["published"] else "local-only"
        print(
            f"  {row['run_date']} | {row['status']} | "
            f"{row['article_count']} articles | {published} | "
            f"{row['refreshed_at']}"
        )
        if row["error"]:
            print(f"    Error: {row['error']}")


def _load_dotenv(env_path: Path) -> None:
    """Load simple KEY=VALUE pairs from .env without overriding existing environment variables."""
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
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        os.environ.setdefault(key, value)


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    project_dir = Path(__file__).resolve().parent.parent
    _load_dotenv(project_dir / ".env")
    configure_logging(project_dir / "logs", args.verbose)

    try:
        config = AppConfig.load(project_dir)
        if args.local_only:
            config = replace(config, cloudflare_pages_enabled=False)
        with Storage(project_dir / "data" / "daily_brief.db") as storage:
            if args.mode == "status":
                _print_status(config, storage)
                return 0

            if args.mode == "market":
                snapshot = fetch_market_snapshot(config)
                market_path = project_dir / "data" / "market_snapshot.json"
                market_path.parent.mkdir(parents=True, exist_ok=True)
                market_path.write_text(
                    json.dumps(snapshot, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                print(f"Market snapshot: {market_path}")
                return 0

            if args.mode == "learning":
                translator = Translator(
                    config.translation_timeout_seconds,
                    config.user_agent,
                )
                snapshot = fetch_learning_snapshot(
                    config,
                    storage,
                    translator,
                )
                learning_path = (
                    project_dir / "data" / "learning_snapshot.json"
                )
                learning_path.parent.mkdir(parents=True, exist_ok=True)
                learning_path.write_text(
                    json.dumps(snapshot, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                print(f"Learning snapshot: {learning_path}")
                return 0

            if args.mode == "publish":
                published = publish_cloudflare_pages(
                    project_dir,
                    config.local_site_directory,
                    config.cloudflare_pages_command,
                    config.cloudflare_pages_project,
                    config.cloudflare_pages_branch,
                )
                if not published:
                    raise ConfigError("Cloudflare Pages publish failed.")
                run_date = datetime.now().astimezone().strftime("%Y-%m-%d")
                storage.mark_site_published(run_date)
                print("Cloudflare Pages publish complete.")
                return 0

            with ProcessLock(project_dir / "data" / "runtime.lock"):
                if args.mode == "collect":
                    result = run_collect(config, storage)
                elif args.mode == "refresh" or args.mode == "preview":
                    result = run_refresh(config, storage, reuse_today=args.reuse_today)
                else:
                    result = run_auto(config, storage)
                return 0 if result.completed or args.mode == "collect" else 1
    except AlreadyRunningError as exc:
        LOGGER.warning("%s", exc)
        return 0
    except ConfigError as exc:
        LOGGER.error("%s", exc)
        return 2
    except Exception:
        LOGGER.exception("Unhandled error")
        return 3
