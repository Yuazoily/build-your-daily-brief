from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class ConfigError(RuntimeError):
    pass


def _parse_enabled_sources(raw_items: Any) -> tuple[dict[str, Any], ...]:
    return tuple(
        source
        for source in (raw_items or ())
        if isinstance(source, dict)
        and source.get("enabled", True)
        and str(source.get("url", "")).strip()
    )


@dataclass(frozen=True)
class AppConfig:
    project_dir: Path
    max_article_age_hours: int
    max_items_per_category: int
    request_timeout_seconds: int
    translation_enabled: bool
    translation_timeout_seconds: int
    translation_max_chars: int
    translation_use_gemini_batch: bool
    network_wait_seconds: int
    network_probe_url: str
    learning_enabled: bool
    learning_toefl_listening_enabled: bool
    learning_daily_minutes: int
    learning_japanese_level: str
    learning_japanese_week: int
    learning_ai_enabled: bool
    learning_ai_provider: str
    learning_deepseek_model: str
    learning_ai_model: str
    learning_ai_fallback_model: str
    learning_ai_timeout_seconds: int
    live_site_url: str
    learning_listening_limit: int
    learning_reading_limit: int
    learning_external_tasks: dict[str, dict[str, str]]
    learning_listening_sources: tuple[dict[str, Any], ...]
    learning_reading_sources: tuple[dict[str, Any], ...]
    local_site_enabled: bool
    local_site_directory: str
    local_site_port: int
    cloudflare_pages_enabled: bool
    cloudflare_pages_project: str
    cloudflare_pages_branch: str
    cloudflare_pages_command: str
    user_agent: str
    sources: tuple[dict[str, Any], ...]

    @property
    def learning_ielts_listening_enabled(self) -> bool:
        """# legacy alias, internal callers use TOEFL naming"""
        return self.learning_toefl_listening_enabled

    @classmethod
    def load(cls, project_dir: Path) -> "AppConfig":
        config_path = project_dir / "config.json"
        if not config_path.exists():
            raise ConfigError(f"Missing configuration file: {config_path}")

        try:
            raw = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ConfigError(f"Cannot read configuration file: {exc}") from exc

        sources = _parse_enabled_sources(raw.get("sources", []))
        if not sources:
            raise ConfigError("At least one enabled source is required.")

        translation = raw.get("translation") or {}
        network = raw.get("network") or {}
        learning = raw.get("learning") or {}
        local_site = raw.get("local_site") or {}
        cloudflare_pages = raw.get("cloudflare_pages") or {}

        return cls(
            project_dir=project_dir,
            max_article_age_hours=max(
                1, int(raw.get("max_article_age_hours", 72))
            ),
            max_items_per_category=max(
                1, int(raw.get("max_items_per_category", 6))
            ),
            request_timeout_seconds=max(
                3, int(raw.get("request_timeout_seconds", 12))
            ),
            translation_enabled=bool(translation.get("enabled", True)),
            translation_timeout_seconds=max(
                5, int(translation.get("timeout_seconds", 20))
            ),
            translation_max_chars=max(
                80, int(translation.get("max_summary_chars", 180))
            ),
            translation_use_gemini_batch=bool(
                translation.get("use_gemini_batch", True)
            ),
            network_wait_seconds=max(
                0, int(network.get("wait_seconds", 180))
            ),
            network_probe_url=str(
                network.get("probe_url", "https://www.baidu.com")
            ).strip(),
            learning_enabled=bool(learning.get("enabled", True)),
            learning_toefl_listening_enabled=bool(
                learning.get(
                    "toefl_listening_enabled",
                    learning.get("ielts_listening_enabled", True),
                )
            ),
            learning_daily_minutes=max(
                10, int(learning.get("daily_minutes", 25))
            ),
            learning_japanese_level=str(
                learning.get("japanese_level", "N5-starter")
            ).strip()
            or "N5-starter",
            learning_japanese_week=min(
                4,
                max(1, int(learning.get("japanese_week", 1) or 1)),
            ),
            learning_ai_enabled=bool(learning.get("ai_enabled", True)),
            learning_ai_provider=str(
                learning.get("ai_provider", "deepseek")
            )
            .strip()
            .lower()
            or "deepseek",
            learning_deepseek_model=str(
                learning.get("deepseek_model", "deepseek-flash")
            ).strip()
            or "deepseek-flash",
            learning_ai_model=str(
                learning.get("ai_model", "gemini-4-hydrogen")
            ).strip()
            or "gemini-4-hydrogen",
            learning_ai_fallback_model=str(
                learning.get("ai_fallback_model", "gemini-3.8-flash")
            ).strip()
            or "gemini-3.8-flash",
            learning_ai_timeout_seconds=max(
                15, int(learning.get("ai_timeout_seconds", 60))
            ),
            live_site_url=(
                os.environ.get("LIVE_SITE_URL", "").strip()
                or str(learning.get("live_site_url", "")).strip()
            ).rstrip("/"),
            learning_listening_limit=max(
                1, int(learning.get("max_listening_options", 4))
            ),
            learning_reading_limit=max(
                1, int(learning.get("max_reading_options", 4))
            ),
            learning_external_tasks={
                str(k).strip(): {
                    "label": str(v.get("label", "")).strip(),
                    "title": str(v.get("title", "")).strip(),
                    "desc": str(v.get("desc", "")).strip(),
                }
                for k, v in (learning.get("external_tasks") or {}).items()
                if isinstance(v, dict) and str(k).strip()
            }
            if isinstance(learning.get("external_tasks"), dict)
            else {},
            learning_listening_sources=_parse_enabled_sources(
                learning.get("listening_sources", [])
            ),
            learning_reading_sources=_parse_enabled_sources(
                learning.get("reading_sources", [])
            ),
            local_site_enabled=bool(local_site.get("enabled", True)),
            local_site_directory=str(
                local_site.get("directory", "site")
            ).strip(),
            local_site_port=max(1024, int(local_site.get("port", 8090))),
            cloudflare_pages_enabled=bool(
                cloudflare_pages.get("enabled", False)
            ),
            cloudflare_pages_project=(
                os.environ.get("CLOUDFLARE_PAGES_PROJECT", "").strip()
                or str(cloudflare_pages.get("project_name", "")).strip()
            ),
            cloudflare_pages_branch=str(
                cloudflare_pages.get("branch", "main")
            ).strip(),
            cloudflare_pages_command=str(
                cloudflare_pages.get("command", "npx.cmd")
            ).strip(),
            user_agent=str(
                raw.get(
                    "user_agent",
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36",
                )
            ),
            sources=sources,
        )
