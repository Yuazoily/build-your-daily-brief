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
    is_direct_wrangler = Path(executable).stem.lower() == "wrangler"
    return executable, is_direct_wrangler


def cloudflare_pages_command(
    command: str,
    site_directory: Path,
    project_name: str,
    branch: str,
) -> list[str]:
    executable, is_direct = _resolve_cli_runner(command)
    prefix = [executable] if is_direct else [executable, "--yes", "wrangler@latest"]
    return [
        *prefix,
        "pages",
        "deploy",
        str(site_directory),
        "--project-name",
        project_name,
        "--branch",
        branch,
    ]


def cloudflare_auth_token_command(command: str) -> list[str]:
    executable, is_direct = _resolve_cli_runner(command)
    prefix = [executable] if is_direct else [executable, "--yes", "wrangler@latest"]
    return [
        *prefix,
        "auth",
        "token",
        "--json",
    ]


def _wrangler_env(project_dir: Path) -> dict[str, str]:
    environment = os.environ.copy()
    isolated_cache = project_dir / ".wrangler" / "npm-cache"
    isolated_cache.mkdir(parents=True, exist_ok=True)
    environment["NPM_CONFIG_CACHE"] = str(isolated_cache)
    environment["npm_config_cache"] = str(isolated_cache)
    if not environment.get("CLOUDFLARE_ACCOUNT_ID", "").strip():
        pages_cache = project_dir / ".wrangler" / "cache" / "pages.json"
        if pages_cache.exists():
            try:
                cached = json.loads(pages_cache.read_text(encoding="utf-8"))
                account_id = str(cached.get("account_id", "")).strip()
                if account_id:
                    environment["CLOUDFLARE_ACCOUNT_ID"] = account_id
            except (OSError, json.JSONDecodeError):
                pass
    return environment


def _resolve_cloudflare_api_token(
    command: str,
    project_dir: Path,
    environment: dict[str, str] | None = None,
) -> str | None:
    env = environment if environment is not None else _wrangler_env(project_dir)
    configured_token = env.get("CLOUDFLARE_API_TOKEN", "").strip()
    if configured_token:
        return configured_token

    try:
        result = subprocess.run(
            cloudflare_auth_token_command(command),
            cwd=project_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
            check=False,
            env=env,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        LOGGER.warning("Cloudflare login lookup failed: %s", exc)
        return None

    if result.returncode != 0:
        LOGGER.warning(
            "Cloudflare login lookup failed: %s",
            (result.stderr or "").strip()[-1000:],
        )
        return None
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        LOGGER.warning("Cloudflare login lookup returned invalid JSON.")
        return None
    token = str(payload.get("token", "")).strip()
    if not token:
        LOGGER.warning("Cloudflare login lookup returned no token.")
        return None
    return token


def publish_cloudflare_pages(
    project_dir: Path,
    directory: str,
    command: str,
    project_name: str,
    branch: str,
) -> bool:
    if not project_name:
        LOGGER.warning("Cloudflare Pages project name is missing.")
        return False
    site_directory = project_dir / directory
    if not (site_directory / "index.html").exists():
        LOGGER.warning("Local site does not exist; Pages publish skipped.")
        return False
    arguments = cloudflare_pages_command(
        command,
        site_directory,
        project_name,
        branch,
    )
    environment = _wrangler_env(project_dir)
    api_token = _resolve_cloudflare_api_token(command, project_dir, environment)
    if not api_token:
        LOGGER.warning(
            "Cloudflare Pages publish skipped: no CLOUDFLARE_API_TOKEN or active wrangler OAuth session found."
        )
        return False
    environment["CLOUDFLARE_API_TOKEN"] = api_token
    try:
        result = subprocess.run(
            arguments,
            cwd=project_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
            env=environment,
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
    LOGGER.info(
        "Cloudflare Pages deployment complete: %s",
        project_name,
    )
    return True
