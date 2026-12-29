from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import yaml

from .presets import (
    EnglishPreset,
    JapanesePreset,
    PresetError,
    load_english_preset,
    load_japanese_preset,
)

ALLOWED_THEMES = frozenset({"paper-ink", "warm-study", "midnight", "sakura-zen"})
ALLOWED_LLM_PROVIDERS = frozenset({"openai_compatible", "deepseek", "gemini"})
ALLOWED_DEPLOY_TARGETS = frozenset({"github_pages", "cloudflare_pages"})


class ConfigError(RuntimeError):
    """Raised when brief.config.yaml is missing, invalid, or inconsistent."""


@dataclass(frozen=True)
class SiteConfig:
    title: str
    tagline: str
    theme: str
    locale: str


@dataclass(frozen=True)
class ExternalVocabConfig:
    label: str
    title: str
    desc: str


@dataclass(frozen=True)
class EnglishSubModules:
    reading: bool = True
    word_completion: bool = True
    listening: bool = True
    sentence_builder: bool = True
    writing: bool = True
    speaking: bool = True
    external_vocab: bool = True

    def to_dict(self) -> dict[str, bool]:
        return {
            "reading": self.reading,
            "word_completion": self.word_completion,
            "listening": self.listening,
            "sentence_builder": self.sentence_builder,
            "writing": self.writing,
            "speaking": self.speaking,
            "external_vocab": self.external_vocab,
        }


@dataclass(frozen=True)
class EnglishTrackConfig:
    enabled: bool
    preset: str
    daily_minutes: int
    modules: EnglishSubModules
    external_vocab: ExternalVocabConfig
    listening_sources: tuple[dict[str, Any], ...]
    reading_sources: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class JapaneseSubModules:
    vocab_reading: bool = True
    grammar_builder: bool = True
    drill_translation: bool = True
    listening_phonetics: bool = True
    external_vocab: bool = True

    def to_dict(self) -> dict[str, bool]:
        return {
            "vocab_reading": self.vocab_reading,
            "grammar_builder": self.grammar_builder,
            "drill_translation": self.drill_translation,
            "listening_phonetics": self.listening_phonetics,
            "external_vocab": self.external_vocab,
        }


@dataclass(frozen=True)
class JapaneseTrackConfig:
    enabled: bool
    preset: str
    week: int
    modules: JapaneseSubModules
    external_vocab: ExternalVocabConfig


@dataclass(frozen=True)
class ReviewTrackConfig:
    enabled: bool


@dataclass(frozen=True)
class NewsCategoryConfig:
    id: str
    label: str
    label_en: str

    def to_dict(self) -> dict[str, str]:
        return {
            "id": self.id,
            "label": self.label,
            "label_en": self.label_en,
        }


@dataclass(frozen=True)
class FeedSourceConfig:
    name: str
    url: str
    category: str
    limit: int = 15
    enabled: bool = True
    include_keywords: tuple[str, ...] = ()
    exclude_keywords: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": self.name,
            "url": self.url,
            "category": self.category,
            "limit": self.limit,
            "enabled": self.enabled,
        }
        if self.include_keywords:
            payload["include_keywords"] = list(self.include_keywords)
        if self.exclude_keywords:
            payload["exclude_keywords"] = list(self.exclude_keywords)
        return payload


@dataclass(frozen=True)
class NewsTrackConfig:
    enabled: bool
    max_article_age_hours: int
    max_items_per_category: int
    market_ticker: bool
    categories: tuple[NewsCategoryConfig, ...]
    sources: tuple[FeedSourceConfig, ...]


@dataclass(frozen=True)
class LLMFallbackConfig:
    provider: str
    model: str
    base_url: str
    api_key_env: str


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    model: str
    base_url: str
    api_key_env: str
    timeout_seconds: int
    fallback: LLMFallbackConfig | None


@dataclass(frozen=True)
class AudioConfig:
    enabled: bool
    max_concurrency: int


@dataclass(frozen=True)
class DeployConfig:
    target: str
    timezone: str
    refresh_hour: int
    cloudflare_pages_project: str
    live_site_url: str


@dataclass(frozen=True)
class NetworkConfig:
    request_timeout_seconds: int
    wait_seconds: int
    probe_url: str


@dataclass(frozen=True)
class BriefConfig:
    project_dir: Path
    version: int
    site: SiteConfig
    english: EnglishTrackConfig
    japanese: JapaneseTrackConfig
    review: ReviewTrackConfig
    news: NewsTrackConfig
    llm: LLMConfig
    audio: AudioConfig
    deploy: DeployConfig
    network: NetworkConfig

    def to_public_dict(
        self,
        english_preset: EnglishPreset | None = None,
        japanese_preset: JapanesePreset | None = None,
    ) -> dict[str, Any]:
        """Return a sanitized config payload safe to embed in public brief.json."""
        return {
            "version": self.version,
            "site": {
                "title": self.site.title,
                "tagline": self.site.tagline,
                "theme": self.site.theme,
                "locale": self.site.locale,
            },
            "tracks": {
                "english": {
                    "enabled": self.english.enabled,
                    "preset": self.english.preset,
                    "daily_minutes": self.english.daily_minutes,
                    "modules": self.english.modules.to_dict(),
                    "external_vocab": {
                        "label": self.english.external_vocab.label,
                        "title": self.english.external_vocab.title,
                        "desc": self.english.external_vocab.desc,
                    },
                    "preset_meta": (
                        english_preset.to_public_dict()
                        if english_preset is not None and self.english.enabled
                        else None
                    ),
                },
                "japanese": {
                    "enabled": self.japanese.enabled,
                    "preset": self.japanese.preset,
                    "week": self.japanese.week,
                    "modules": self.japanese.modules.to_dict(),
                    "external_vocab": {
                        "label": self.japanese.external_vocab.label,
                        "title": self.japanese.external_vocab.title,
                        "desc": self.japanese.external_vocab.desc,
                    },
                    "preset_meta": (
                        japanese_preset.to_public_dict()
                        if japanese_preset is not None and self.japanese.enabled
                        else None
                    ),
                },
                "review": {
                    "enabled": self.review.enabled,
                },
                "news": {
                    "enabled": self.news.enabled,
                    "max_items_per_category": self.news.max_items_per_category,
                    "market_ticker": self.news.market_ticker,
                    "categories": [c.to_dict() for c in self.news.categories],
                },
            },
            "audio": {
                "enabled": self.audio.enabled,
            },
            "deploy": {
                "target": self.deploy.target,
                "timezone": self.deploy.timezone,
            },
        }

    def content_signature(self) -> str:
        """SHA-256 signature of all fields that change generated content or audio."""
        sig_payload = {
            "version": self.version,
            "english": {
                "enabled": self.english.enabled,
                "preset": self.english.preset,
                "modules": self.english.modules.to_dict(),
                "listening_sources": list(self.english.listening_sources),
                "reading_sources": list(self.english.reading_sources),
            },
            "japanese": {
                "enabled": self.japanese.enabled,
                "preset": self.japanese.preset,
                "week": self.japanese.week,
                "modules": self.japanese.modules.to_dict(),
            },
            "news": {
                "enabled": self.news.enabled,
                "max_article_age_hours": self.news.max_article_age_hours,
                "max_items_per_category": self.news.max_items_per_category,
                "categories": [c.to_dict() for c in self.news.categories],
                "sources": [s.to_dict() for s in self.news.sources if s.enabled],
            },
            "llm": {
                "provider": self.llm.provider,
                "model": self.llm.model,
            },
            "audio_enabled": self.audio.enabled,
        }
        raw = json.dumps(sig_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()


def _as_dict(value: Any, name: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"Config section {name!r} must be a mapping.")
    return value


def _parse_external_vocab(raw: Any, default_label: str, default_desc: str) -> ExternalVocabConfig:
    data = _as_dict(raw, "external_vocab")
    label = str(data.get("label") or default_label).strip()
    title = str(data.get("title") or label).strip()
    desc = str(data.get("desc") or default_desc).strip()
    return ExternalVocabConfig(label=label, title=title, desc=desc)


def _parse_source_list(raw_items: Any) -> tuple[dict[str, Any], ...]:
    if not raw_items:
        return ()
    if not isinstance(raw_items, list):
        raise ConfigError("Source list must be a YAML sequence.")
    return tuple(
        dict(item)
        for item in raw_items
        if isinstance(item, dict)
        and item.get("enabled", True)
        and str(item.get("url", "")).strip()
    )


def _parse_str_tuple(raw: Any) -> tuple[str, ...]:
    if not raw:
        return ()
    if not isinstance(raw, list):
        raise ConfigError("Keyword list must be a YAML sequence.")
    return tuple(str(x).strip() for x in raw if str(x).strip())


def load_config(
    project_dir: Path,
    config_path: Path | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> BriefConfig:
    environ = os.environ if env is None else env
    path = config_path if config_path is not None else (project_dir / "brief.config.yaml")
    if not path.is_file():
        raise ConfigError(f"Missing configuration file: {path}")

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"Cannot parse configuration file {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"Configuration file {path} must have a YAML mapping root.")

    version = int(raw.get("version", 2))
    if version != 2:
        raise ConfigError(f"Unsupported config version {version!r}; expected 2.")

    site_raw = _as_dict(raw.get("site"), "site")
    theme = str(site_raw.get("theme", "paper-ink")).strip()
    if theme not in ALLOWED_THEMES:
        avail = ", ".join(sorted(ALLOWED_THEMES))
        raise ConfigError(f"Unknown site.theme {theme!r}. Allowed: {avail}")
    site = SiteConfig(
        title=str(site_raw.get("title", "Daily Brief")).strip() or "Daily Brief",
        tagline=str(site_raw.get("tagline", "")).strip(),
        theme=theme,
        locale=str(site_raw.get("locale", "zh-CN")).strip() or "zh-CN",
    )

    tracks_raw = _as_dict(raw.get("tracks"), "tracks")

    # English track
    en_raw = _as_dict(tracks_raw.get("english"), "tracks.english")
    en_enabled = bool(en_raw.get("enabled", True))
    en_preset_id = str(en_raw.get("preset", "toefl-2026")).strip() or "toefl-2026"
    en_mods_raw = _as_dict(en_raw.get("modules"), "tracks.english.modules")
    en_mods = EnglishSubModules(
        reading=bool(en_mods_raw.get("reading", True)),
        word_completion=bool(en_mods_raw.get("word_completion", True)),
        listening=bool(en_mods_raw.get("listening", True)),
        sentence_builder=bool(en_mods_raw.get("sentence_builder", True)),
        writing=bool(en_mods_raw.get("writing", True)),
        speaking=bool(en_mods_raw.get("speaking", True)),
        external_vocab=bool(en_mods_raw.get("external_vocab", True)),
    )
    en_track = EnglishTrackConfig(
        enabled=en_enabled,
        preset=en_preset_id,
        daily_minutes=max(5, int(en_raw.get("daily_minutes", 25))),
        modules=en_mods,
        external_vocab=_parse_external_vocab(
            en_raw.get("external_vocab"),
            "英语核心词汇 15 新词",
            "完成每日核心词库背诵打卡后勾选此项。",
        ),
        listening_sources=_parse_source_list(en_raw.get("listening_sources")),
        reading_sources=_parse_source_list(en_raw.get("reading_sources")),
    )

    # Japanese track
    jp_raw = _as_dict(tracks_raw.get("japanese"), "tracks.japanese")
    jp_enabled = bool(jp_raw.get("enabled", True))
    jp_preset_id = str(jp_raw.get("preset", "jlpt-n5")).strip() or "jlpt-n5"
    jp_week = int(jp_raw.get("week", 1))
    if jp_week < 1 or jp_week > 4:
        raise ConfigError(f"tracks.japanese.week must be between 1 and 4, got {jp_week}.")
    jp_mods_raw = _as_dict(jp_raw.get("modules"), "tracks.japanese.modules")
    jp_mods = JapaneseSubModules(
        vocab_reading=bool(jp_mods_raw.get("vocab_reading", True)),
        grammar_builder=bool(jp_mods_raw.get("grammar_builder", True)),
        drill_translation=bool(jp_mods_raw.get("drill_translation", True)),
        listening_phonetics=bool(jp_mods_raw.get("listening_phonetics", True)),
        external_vocab=bool(jp_mods_raw.get("external_vocab", True)),
    )
    jp_track = JapaneseTrackConfig(
        enabled=jp_enabled,
        preset=jp_preset_id,
        week=jp_week,
        modules=jp_mods,
        external_vocab=_parse_external_vocab(
            jp_raw.get("external_vocab"),
            "日语核心词汇 + 汉字巩固",
            "完成每日日语基础词汇与汉字巩固后勾选此项。",
        ),
    )

    # Review track
    review_raw = _as_dict(tracks_raw.get("review"), "tracks.review")
    review_track = ReviewTrackConfig(enabled=bool(review_raw.get("enabled", True)))

    # News track
    news_raw = _as_dict(tracks_raw.get("news"), "tracks.news")
    news_enabled = bool(news_raw.get("enabled", True))
    cats_raw = news_raw.get("categories") or []
    if not isinstance(cats_raw, list):
        raise ConfigError("tracks.news.categories must be a YAML sequence.")
    categories: list[NewsCategoryConfig] = []
    seen_cat_ids: set[str] = set()
    for idx, item in enumerate(cats_raw):
        c = _as_dict(item, f"tracks.news.categories[{idx}]")
        cid = str(c.get("id", "")).strip()
        label = str(c.get("label", cid)).strip()
        if not cid:
            raise ConfigError(f"tracks.news.categories[{idx}].id is required.")
        if cid in seen_cat_ids:
            raise ConfigError(f"Duplicate news category id: {cid!r}.")
        seen_cat_ids.add(cid)
        categories.append(
            NewsCategoryConfig(
                id=cid,
                label=label or cid,
                label_en=str(c.get("label_en", label or cid)).strip() or label or cid,
            )
        )

    sources_raw = news_raw.get("sources") or []
    if not isinstance(sources_raw, list):
        raise ConfigError("tracks.news.sources must be a YAML sequence.")
    sources: list[FeedSourceConfig] = []
    for idx, item in enumerate(sources_raw):
        s = _as_dict(item, f"tracks.news.sources[{idx}]")
        url = str(s.get("url", "")).strip()
        name = str(s.get("name", "")).strip() or url
        cat_id = str(s.get("category", "")).strip()
        enabled = bool(s.get("enabled", True))
        if not url:
            if enabled:
                raise ConfigError(f"tracks.news.sources[{idx}].url is required.")
            continue
        sources.append(
            FeedSourceConfig(
                name=name,
                url=url,
                category=cat_id,
                limit=max(1, int(s.get("limit", 15))),
                enabled=enabled,
                include_keywords=_parse_str_tuple(s.get("include_keywords")),
                exclude_keywords=_parse_str_tuple(s.get("exclude_keywords")),
            )
        )

    if news_enabled:
        if not categories:
            raise ConfigError("tracks.news.enabled is true but no categories are defined.")
        enabled_sources = [s for s in sources if s.enabled]
        if not enabled_sources:
            raise ConfigError("tracks.news.enabled is true but no enabled feed sources exist.")
        valid_ids = ", ".join(c.id for c in categories)
        for s in enabled_sources:
            if s.category not in seen_cat_ids:
                raise ConfigError(
                    f"Feed source {s.name!r} references unknown category {s.category!r}. "
                    f"Valid category IDs: {valid_ids}"
                )

    news_track = NewsTrackConfig(
        enabled=news_enabled,
        max_article_age_hours=max(1, int(news_raw.get("max_article_age_hours", 72))),
        max_items_per_category=max(1, int(news_raw.get("max_items_per_category", 5))),
        market_ticker=bool(news_raw.get("market_ticker", True)),
        categories=tuple(categories),
        sources=tuple(sources),
    )

    if not (en_track.enabled or jp_track.enabled or news_track.enabled):
        raise ConfigError("At least one track (english, japanese, or news) must be enabled.")

    # Validate presets when tracks are enabled
    try:
        if en_track.enabled:
            load_english_preset(project_dir, en_track.preset)
        if jp_track.enabled:
            load_japanese_preset(project_dir, jp_track.preset)
    except PresetError as exc:
        raise ConfigError(str(exc)) from exc

    # LLM config
    llm_raw = _as_dict(raw.get("llm"), "llm")
    provider = (environ.get("LLM_PROVIDER", "").strip() or str(llm_raw.get("provider", "deepseek")).strip()).lower()
    if provider not in ALLOWED_LLM_PROVIDERS:
        avail = ", ".join(sorted(ALLOWED_LLM_PROVIDERS))
        raise ConfigError(f"Unsupported llm.provider {provider!r}. Allowed: {avail}")
    base_url = environ.get("LLM_BASE_URL", "").strip() or str(llm_raw.get("base_url", "")).strip()
    model = environ.get("LLM_MODEL", "").strip() or str(llm_raw.get("model", "deepseek-chat")).strip() or "deepseek-chat"
    api_key_env = str(llm_raw.get("api_key_env", "")).strip()

    fallback_cfg: LLMFallbackConfig | None = None
    fb_raw = llm_raw.get("fallback")
    if isinstance(fb_raw, dict):
        fb_provider = str(fb_raw.get("provider", "")).strip().lower()
        if fb_provider:
            if fb_provider not in ALLOWED_LLM_PROVIDERS:
                avail = ", ".join(sorted(ALLOWED_LLM_PROVIDERS))
                raise ConfigError(f"Unsupported llm.fallback.provider {fb_provider!r}. Allowed: {avail}")
            fallback_cfg = LLMFallbackConfig(
                provider=fb_provider,
                model=str(fb_raw.get("model", "")).strip(),
                base_url=str(fb_raw.get("base_url", "")).strip(),
                api_key_env=str(fb_raw.get("api_key_env", "")).strip(),
            )
    llm_cfg = LLMConfig(
        provider=provider,
        model=model,
        base_url=base_url,
        api_key_env=api_key_env,
        timeout_seconds=max(5, int(llm_raw.get("timeout_seconds", 90))),
        fallback=fallback_cfg,
    )

    # Audio config
    audio_raw = _as_dict(raw.get("audio"), "audio")
    audio_cfg = AudioConfig(
        enabled=bool(audio_raw.get("enabled", True)),
        max_concurrency=max(1, min(6, int(audio_raw.get("max_concurrency", 3)))),
    )

    # Deploy config
    deploy_raw = _as_dict(raw.get("deploy"), "deploy")
    target = str(deploy_raw.get("target", "github_pages")).strip().lower()
    if target not in ALLOWED_DEPLOY_TARGETS:
        avail = ", ".join(sorted(ALLOWED_DEPLOY_TARGETS))
        raise ConfigError(f"Unsupported deploy.target {target!r}. Allowed: {avail}")
    refresh_hour = int(deploy_raw.get("refresh_hour", 7))
    if refresh_hour < 0 or refresh_hour > 23:
        raise ConfigError(f"deploy.refresh_hour must be 0..23, got {refresh_hour}.")
    deploy_cfg = DeployConfig(
        target=target,
        timezone=str(deploy_raw.get("timezone", "Asia/Shanghai")).strip() or "Asia/Shanghai",
        refresh_hour=refresh_hour,
        cloudflare_pages_project=(
            environ.get("CLOUDFLARE_PAGES_PROJECT", "").strip()
            or str(deploy_raw.get("cloudflare_pages_project", "my-daily-brief")).strip()
        ),
        live_site_url=(
            environ.get("LIVE_SITE_URL", "").strip()
            or str(deploy_raw.get("live_site_url", "")).strip()
        ).rstrip("/"),
    )

    # Network config
    net_raw = _as_dict(raw.get("network"), "network")
    net_cfg = NetworkConfig(
        request_timeout_seconds=max(3, int(net_raw.get("request_timeout_seconds", 15))),
        wait_seconds=max(0, int(net_raw.get("wait_seconds", 0))),
        probe_url=str(net_raw.get("probe_url", "https://example.com")).strip(),
    )

    return BriefConfig(
        project_dir=project_dir,
        version=version,
        site=site,
        english=en_track,
        japanese=jp_track,
        review=review_track,
        news=news_track,
        llm=llm_cfg,
        audio=audio_cfg,
        deploy=deploy_cfg,
        network=net_cfg,
    )
