from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path

LOGGER = logging.getLogger(__name__)


def _resolve_cli_runner(command: str) -> tuple[str, bool]:
    cleaned = command.strip()
    if cleaned.lower() in {"", "auto", "wrangler"}:
        direct = shutil.which("wrangler")
        if direct:
            return direct, True
        cleaned = "npx.cmd" if os.name == "nt" else "npx"
    if os.name != "nt" and cleaned.lower() == "npx.cmd":
        cleaned = "npx"
    executable = shutil.which(cleaned) or cleaned
    return executable, Path(executable).stem.lower() == "wrangler"


def cloudflare_pages_command(
    command: str,
    dist_directory: Path,
    project_name: str,
    branch: str = "main",
) -> list[str]:
    executable, is_direct = _resolve_cli_runner(command)
    prefix = [executable] if is_direct else [executable, "--yes", "wrangler@latest"]
    return [
        *prefix,
        "pages",
        "deploy",
        str(dist_directory),
        "--project-name",
        project_name,
        "--branch",
        branch,
    ]


def publish_cloudflare_pages(
    project_dir: Path,
    dist_dir: Path,
    project_name: str,
    *,
    branch: str = "main",
    command: str = "auto",
) -> bool:
    if not project_name:
        LOGGER.warning("Cloudflare Pages project name is missing.")
        return False
    if not (dist_dir / "index.html").is_file():
        LOGGER.warning("Built site not found at %s; Pages publish skipped.", dist_dir)
        return False
    api_token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not api_token:
        LOGGER.warning("CLOUDFLARE_API_TOKEN not set; Pages publish skipped.")
        return False

    env = os.environ.copy()
    isolated_cache = project_dir / ".wrangler" / "npm-cache"
    isolated_cache.mkdir(parents=True, exist_ok=True)
    env["NPM_CONFIG_CACHE"] = str(isolated_cache)
    env["npm_config_cache"] = str(isolated_cache)
    args = cloudflare_pages_command(command, dist_dir, project_name, branch=branch)
    try:
        result = subprocess.run(
            args,
            cwd=project_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
            env=env,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        LOGGER.warning("Cloudflare Pages publish failed: %s", exc)
        return False
    if result.returncode != 0:
        LOGGER.warning(
            "Cloudflare Pages publish failed: %s",
            (result.stderr or result.stdout)[-1000:].strip(),
        )
        return False
    LOGGER.info("Cloudflare Pages deployment complete: %s", project_name)
    return True
