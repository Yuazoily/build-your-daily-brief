from __future__ import annotations

import json
import logging
import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .collector import collect_all
from .config import BriefConfig
from .fallback_banks import build_jp_banks_payload
from .learning import fetch_extensive_options
from .market import fetch_market_snapshot
from .news import curate_and_translate_news
from .presets import load_english_preset, load_japanese_preset
from .schema import build_empty_brief_envelope, validate_brief_payload
from .storage import Storage
from .study_service import (
    build_study_pack_for_config,
    pack_to_v2_english,
    pack_to_v2_japanese,
    stage_audio_for_pack,
)

LOGGER = logging.getLogger(__name__)
_DAILY_AUDIO_CACHE_DIR = "today_audio_cache"
_JP_DRILL_CACHE_DIR = "jp_drill_audio_cache"


@dataclass(frozen=True)
class PipelineResult:
    run_date: str
    output_dir: Path
    brief_path: Path
    news_count: int
    study_source: str
    reused_snapshot: bool


def _write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _collect_audio_names(node: Any) -> tuple[set[str], set[str]]:
    daily: set[str] = set()
    drill: set[str] = set()

    def _walk(val: Any) -> None:
        if isinstance(val, dict):
            for v in val.values():
                _walk(v)
        elif isinstance(val, list):
            for item in val:
                _walk(item)
        elif isinstance(val, str):
            s = val.strip().replace("\\", "/").lstrip("/")
            if s.startswith("audio/") and s.endswith(".mp3"):
                name = Path(s).name
                (drill if name.startswith("jp_drill_") else daily).add(name)

    _walk(node)
    return daily, drill


def _cache_today_audio(output_dir: Path, cache_root: Path, run_date: str) -> None:
    audio_dir = output_dir / "audio"
    if not audio_dir.is_dir():
        return
    day_dir = cache_root / run_date
    day_dir.mkdir(parents=True, exist_ok=True)
    for mp3 in audio_dir.glob("*.mp3"):
        if mp3.name.startswith("jp_drill_") or mp3.stat().st_size == 0:
            continue
        shutil.copy2(mp3, day_dir / mp3.name)
    for child in cache_root.iterdir():
        if child.is_dir() and child.name != run_date:
            shutil.rmtree(child, ignore_errors=True)


def _restore_today_audio(output_dir: Path, cache_root: Path, drill_cache: Path, run_date: str, brief: dict[str, Any]) -> bool:
    daily_names, drill_names = _collect_audio_names(brief)
    day_dir = cache_root / run_date
    for name in daily_names:
        if not (day_dir / name).is_file():
            return False
    for name in drill_names:
        if not (drill_cache / name).is_file():
            return False
    audio_dir = output_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    for name in daily_names:
        shutil.copy2(day_dir / name, audio_dir / name)
    for name in drill_names:
        shutil.copy2(drill_cache / name, audio_dir / name)
    return True


def run_refresh(
    config: BriefConfig,
    *,
    output_dir: Path | None = None,
    reuse_today: bool = False,
    run_date: str | None = None,
    build_sha: str = "",
) -> PipelineResult:
    """Run the headless Daily Brief v2 pipeline and emit brief.json (+ optional jp_banks.json & audio)."""
    out_dir = (output_dir or (config.project_dir / "web" / "public")).resolve()
    data_dir = out_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    eff_date = run_date or datetime.now().astimezone().strftime("%Y-%m-%d")
    cfg_sig = config.content_signature()
    db_path = config.project_dir / "data" / "daily_brief.db"
    daily_cache = config.project_dir / "data" / _DAILY_AUDIO_CACHE_DIR
    drill_cache = config.project_dir / "data" / _JP_DRILL_CACHE_DIR

    en_preset = load_english_preset(config.project_dir, config.english.preset) if config.english.enabled else None
    jp_preset = load_japanese_preset(config.project_dir, config.japanese.preset) if config.japanese.enabled else None

    with Storage(db_path) as storage:
        if reuse_today:
            snap = storage.load_daily_snapshot(eff_date)
            if isinstance(snap, dict) and snap.get("content_signature") == cfg_sig:
                cached_brief = snap.get("brief")
                if isinstance(cached_brief, dict) and _restore_today_audio(out_dir, daily_cache, drill_cache, eff_date, cached_brief):
                    errors = validate_brief_payload(cached_brief)
                    if not errors:
                        brief_path = data_dir / "brief.json"
                        _write_json_atomic(brief_path, cached_brief)
                        if config.japanese.enabled:
                            _write_json_atomic(data_dir / "jp_banks.json", build_jp_banks_payload())
                        LOGGER.info("Reused cached snapshot for %s (sig=%s)", eff_date, cfg_sig[:12])
                        return PipelineResult(
                            run_date=eff_date,
                            output_dir=out_dir,
                            brief_path=brief_path,
                            news_count=len((cached_brief.get("news") or {}).get("articles") or []),
                            study_source=str((cached_brief.get("meta") or {}).get("study_source") or "cached"),
                            reused_snapshot=True,
                        )

        recent_packs = storage.recent_study_packs(eff_date, days=30)

        def _do_news() -> tuple[list[dict[str, Any]], list[str]]:
            if not config.news.enabled:
                return [], []
            fetch_results = collect_all(config)
            collected = [a for r in fetch_results for a in r.articles]
            if collected:
                storage.store_articles(collected)
            cutoff = datetime.now(timezone.utc) - timedelta(hours=config.news.max_article_age_hours)
            exclude_since = (date.fromisoformat(eff_date) - timedelta(days=3)).isoformat()
            cat_ids = [c.id for c in config.news.categories]
            candidates = storage.latest_articles(
                cutoff,
                max(config.news.max_items_per_category + 2, 7),
                categories=cat_ids,
                run_date=eff_date,
                exclude_shown_since=exclude_since,
            )
            curated, takeaways = curate_and_translate_news(config, candidates)
            storage.mark_articles_shown([int(a["id"]) for a in curated if a.get("id")], eff_date)
            return curated, takeaways

        def _do_market() -> dict[str, Any] | None:
            if not (config.news.enabled and config.news.market_ticker):
                return None
            return fetch_market_snapshot(config)

        def _do_study() -> tuple[dict[str, Any], str]:
            return build_study_pack_for_config(
                eff_date,
                config,
                en_preset,
                jp_preset,
                recent_packs=recent_packs,
            )

        def _do_extensive() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
            return fetch_extensive_options(config)

        with ThreadPoolExecutor(max_workers=4) as executor:
            f_news = executor.submit(_do_news)
            f_market = executor.submit(_do_market)
            f_study = executor.submit(_do_study)
            f_ext = executor.submit(_do_extensive)
            articles, takeaways = f_news.result()
            market_snap = f_market.result()
            raw_pack, study_source = f_study.result()
            ext_listen, ext_read = f_ext.result()

        staged_pack = stage_audio_for_pack(out_dir, raw_pack, eff_date, config) if raw_pack else {}
        if staged_pack:
            storage.save_study_pack(eff_date, staged_pack)
        if config.audio.enabled:
            _cache_today_audio(out_dir, daily_cache, eff_date)

        brief = build_empty_brief_envelope(
            config,
            en_preset,
            jp_preset,
            run_date=eff_date,
            mode="live" if study_source == "ai" else ("fallback" if study_source == "fallback" else "live"),
            build_sha=build_sha,
        )
        brief["meta"]["study_source"] = study_source
        brief["today"]["takeaways"] = takeaways
        if config.english.enabled:
            brief["english"] = pack_to_v2_english(
                staged_pack,
                config,
                extensive_listening=ext_listen,
                extensive_reading=ext_read,
            )
        if config.japanese.enabled:
            brief["japanese"] = pack_to_v2_japanese(staged_pack, config)
        if config.news.enabled:
            brief["news"] = {
                "categories": [c.to_dict() for c in config.news.categories],
                "articles": articles,
                "market": market_snap,
            }

        errors = validate_brief_payload(brief)
        if errors:
            raise ValueError(f"Generated brief.json failed schema validation: {errors}")

        brief_path = data_dir / "brief.json"
        _write_json_atomic(brief_path, brief)
        if config.japanese.enabled:
            _write_json_atomic(data_dir / "jp_banks.json", build_jp_banks_payload())
        _write_json_atomic(
            data_dir / "latest.json",
            {
                "date": eff_date,
                "updated_at": brief["generated_at"],
                "news_count": len(articles),
                "study_source": study_source,
                "content_signature": cfg_sig,
            },
        )
        storage.save_daily_snapshot(eff_date, {"content_signature": cfg_sig, "brief": brief})
        storage.mark_site_run(eff_date, "refreshed", article_count=len(articles), published=False)

        # Gentle retention pruning
        prune_before = (date.fromisoformat(eff_date) - timedelta(days=45)).isoformat()
        storage.prune_old_study_packs(prune_before)
        storage.prune_old_daily_snapshots(prune_before)

        return PipelineResult(
            run_date=eff_date,
            output_dir=out_dir,
            brief_path=brief_path,
            news_count=len(articles),
            study_source=study_source,
            reused_snapshot=False,
        )
