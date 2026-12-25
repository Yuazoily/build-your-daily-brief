#!/usr/bin/env python3
"""Standalone CLI runner for Daily Brief Playwright E2E tests and screenshot updates.

Usage:
  python tests/e2e/run_e2e.py
  python tests/e2e/run_e2e.py --repo-root E:\\build-your-daily-brief
  python tests/e2e/run_e2e.py --update-screenshots [--screenshots-dir PATH]
"""

from __future__ import annotations

import argparse
import os
import sys
import unittest
from pathlib import Path


def _default_screenshots_dir(repo_root: Path) -> Path:
    docs_dir = repo_root / "docs"
    if docs_dir.is_dir():
        return docs_dir / "screenshots"
    return repo_root.parent / "build-your-daily-brief" / "docs" / "screenshots"


def main(argv: list[str] | None = None) -> int:
    default_repo = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description="Run Daily Brief Playwright E2E suite.")
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=default_repo,
        help="Repository root to build & test (default: current repository).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="Local HTTP server port (default: 0 for ephemeral free port).",
    )
    parser.add_argument(
        "--update-screenshots",
        action="store_true",
        help="Capture and overwrite the 5 sanitized showcase PNGs after E2E passes.",
    )
    parser.add_argument(
        "--screenshots-dir",
        type=Path,
        default=None,
        help="Target directory for --update-screenshots (default: docs/screenshots/).",
    )
    args = parser.parse_args(argv)

    repo_root = args.repo_root.resolve()
    os.environ["REQUIRE_E2E"] = "1"
    os.environ["DAILY_BRIEF_E2E_ROOT"] = str(repo_root)
    if args.port:
        os.environ["DAILY_BRIEF_E2E_PORT"] = str(args.port)
    else:
        os.environ.pop("DAILY_BRIEF_E2E_PORT", None)

    e2e_dir = Path(__file__).resolve().parent
    tests_root = e2e_dir.parent
    if str(tests_root.parent) not in sys.path:
        sys.path.insert(0, str(tests_root.parent))

    from tests.e2e import test_e2e_playwright

    suite = unittest.defaultTestLoader.loadTestsFromModule(test_e2e_playwright)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        return 1

    if args.update_screenshots:
        target_dir = (args.screenshots_dir or _default_screenshots_dir(repo_root)).resolve()
        written = test_e2e_playwright.capture_screenshots(
            repo_root,
            target_dir,
            port=args.port,
        )
        print(f"Updated {len(written)} screenshot(s) in {target_dir}:")
        for p in written:
            print(f"  - {p.name} ({p.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
