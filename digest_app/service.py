from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import date as _date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .ai_study import (
    extract_jp_cooldown_words,
    extract_recent_jp_history,
    extract_recent_jp_phonetics_history,
    extract_recent_jp_qr_history,
    extract_recent_jp_reading_history,
    extract_recent_jp_vocab_history,
    fallback_study_pack,
    generate_daily_study_pack,
)
from .audio_gen import (
    stage_english_toefl_audio,
    stage_japanese_audio,
    stage_primary_listening_audio,
    stage_speaking_interview_audio,
)
from .collector import collect_all
from .config import AppConfig
from .learning import (
    fetch_learning_snapshot,
    fetch_live_site_meta,
    fetch_live_weak_profile,
    learning_history_items,
)
from .deploy import publish_cloudflare_pages
from .local_site import write_local_site
from .market import fetch_market_snapshot
from .network import wait_until_available
from .storage import Storage
from .translation import (
    Translator,
    cap_articles_per_category,
    curate_and_translate_articles_with_gemini,
    dedupe_articles_by_category,
    prepare_articles,
)


LOGGER = logging.getLogger(__name__)
_DAILY_AUDIO_CACHE_DIRNAME = "today_audio_cache"
_JP_DRILL_CACHE_DIRNAME = "jp_drill_audio_cache"


def _copy_file_atomic(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    shutil.copy2(src, tmp)
    os.replace(tmp, dst)


def _collect_pack_audio_relpaths(
    study_pack: dict[str, Any] | None,
    learning_snapshot: dict[str, Any] | None,
) -> tuple[set[str], set[str]]:
    daily_names: set[str] = set()
    drill_names: set[str] = set()

    def _record(raw_path: Any) -> None:
        s = str(raw_path or "").strip().replace("\\", "/").lstrip("/")
        if not s.startswith("audio/"):
            return
        name = Path(s).name
        if not name or not name.endswith(".mp3"):
            return
        if name.startswith("jp_drill_"):
            drill_names.add(name)
        else:
            daily_names.add(name)

    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            for v in node.values():
                _walk(v)
        elif isinstance(node, list):
            for item in node:
                _walk(item)
        elif isinstance(node, str):
            _record(node)

    _walk(study_pack)
    _walk(learning_snapshot)
    return daily_names, drill_names


def _build_snapshot_config_sig(config: AppConfig) -> dict[str, Any]:
    content_payload = {
        "sources": config.sources,
        "learning_listening_sources": config.learning_listening_sources,
        "learning_reading_sources": config.learning_reading_sources,
        "max_article_age_hours": int(config.max_article_age_hours),
        "max_items_per_category": int(config.max_items_per_category),
        "translation_enabled": bool(config.translation_enabled),
        "translation_max_chars": int(config.translation_max_chars),
        "translation_use_gemini_batch": bool(
            getattr(config, "translation_use_gemini_batch", True)
        ),
        "learning_enabled": bool(config.learning_enabled),
        "learning_toefl_listening_enabled": bool(
            getattr(
                config,
                "learning_toefl_listening_enabled",
                getattr(config, "learning_ielts_listening_enabled", True),
            )
        ),
        "learning_japanese_level": str(config.learning_japanese_level),
        "learning_japanese_week": int(getattr(config, "learning_japanese_week", 1)),
        "learning_ai_enabled": bool(getattr(config, "learning_ai_enabled", True)),
        "learning_ai_provider": str(getattr(config, "learning_ai_provider", "deepseek")),
    }
    digest = hashlib.sha256(
        json.dumps(content_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return {
        "japanese_level": str(config.learning_japanese_level),
        "japanese_week": int(getattr(config, "learning_japanese_week", 1)),
        "max_items_per_category": int(config.max_items_per_category),
        "toefl_listening_enabled": content_payload["learning_toefl_listening_enabled"],
        "content_hash": digest,
    }


def _save_today_audio_cache(site_dir: Path, cache_root: Path, run_date: str) -> None:
    audio_dir = site_dir / "audio"
    if not audio_dir.is_dir():
        return
    day_dir = cache_root / run_date
    day_dir.mkdir(parents=True, exist_ok=True)
    for mp3 in audio_dir.glob("*.mp3"):
        if mp3.name.startswith("jp_drill_"):
            continue
        try:
            if mp3.stat().st_size > 0:
                _copy_file_atomic(mp3, day_dir / mp3.name)
        except OSError as exc:
            LOGGER.warning("Failed caching daily audio %s: %s", mp3.name, exc)
    # Prune stale previous-day audio subdirectories so CI cache stays lean.
    for child in cache_root.iterdir():
        if child.is_dir() and child.name != run_date:
            shutil.rmtree(child, ignore_errors=True)


def _restore_today_audio_cache(
    site_dir: Path,
    cache_root: Path,
    drill_cache_dir: Path,
    run_date: str,
    study_pack: dict[str, Any] | None,
    learning_snapshot: dict[str, Any] | None,
) -> bool:
    daily_names, drill_names = _collect_pack_audio_relpaths(study_pack, learning_snapshot)
    day_dir = cache_root / run_date
    missing_daily = [
        name for name in sorted(daily_names)
        if not (day_dir / name).is_file() or (day_dir / name).stat().st_size == 0
    ]
    missing_drill = [
        name for name in sorted(drill_names)
        if not (drill_cache_dir / name).is_file() or (drill_cache_dir / name).stat().st_size == 0
    ]
    if missing_daily or missing_drill:
        LOGGER.info(
            "Today audio cache incomplete for %s (missing daily=%d, drill=%d); running full build.",
            run_date,
            len(missing_daily),
            len(missing_drill),
        )
        return False

    audio_dir = site_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    for name in daily_names:
        _copy_file_atomic(day_dir / name, audio_dir / name)
    for name in drill_names:
        _copy_file_atomic(drill_cache_dir / name, audio_dir / name)
    return True


def _try_rebuild_from_today_snapshot(
    config: AppConfig,
    storage: Storage,
    result: ServiceResult,
    run_date: str,
) -> bool:
    snap = storage.load_daily_snapshot(run_date)
    if not isinstance(snap, dict):
        return False
    expected_cfg = _build_snapshot_config_sig(config)
    snap_cfg = snap.get("config_sig")
    if not isinstance(snap_cfg, dict) or any(
        snap_cfg.get(k) != v for k, v in expected_cfg.items()
    ):
        LOGGER.info("Today snapshot config mismatch for %s; running full build.", run_date)
        return False

    articles = snap.get("articles")
    study_pack = snap.get("study_pack")
    if not isinstance(articles, list) or not isinstance(study_pack, dict):
        return False

    learning_snapshot = snap.get("learning_snapshot")
    site_dir = config.project_dir / config.local_site_directory
    data_dir = config.project_dir / "data"
    if not _restore_today_audio_cache(
        site_dir,
        data_dir / _DAILY_AUDIO_CACHE_DIRNAME,
        data_dir / _JP_DRILL_CACHE_DIRNAME,
        run_date,
        study_pack,
        learning_snapshot if isinstance(learning_snapshot, dict) else None,
    ):
        return False

    pack_path = data_dir / "study_pack.json"
    pack_path.parent.mkdir(parents=True, exist_ok=True)
    pack_path.write_text(
        json.dumps(study_pack, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    site_path = write_local_site(
        config.project_dir,
        config.local_site_directory,
        run_date,
        articles,
        snap.get("market_snapshot") if isinstance(snap.get("market_snapshot"), dict) else None,
        learning_snapshot if isinstance(learning_snapshot, dict) else None,
        study_pack=study_pack,
        used_learning_keys=list(snap.get("used_learning_keys") or []),
        prev_primary_source=str(snap.get("prev_primary_source") or ""),
        prev_reading_source=str(snap.get("prev_reading_source") or ""),
        news_takeaways=list(snap.get("news_takeaways") or []),
        recent_shown_news_keys=(
            dict(snap.get("recent_shown_news_keys"))
            if isinstance(snap.get("recent_shown_news_keys"), dict)
            else None
        ),
        external_tasks=config.learning_external_tasks,
    )
    result.site_written = True
    LOGGER.info("Local site rebuilt from today's snapshot (%s): %s", run_date, site_path)

    if config.cloudflare_pages_enabled:
        result.site_published = publish_cloudflare_pages(
            config.project_dir,
            config.local_site_directory,
            config.cloudflare_pages_command,
            config.cloudflare_pages_project,
            config.cloudflare_pages_branch,
        )
    site_complete = not config.cloudflare_pages_enabled or result.site_published
    storage.mark_site_run(
        run_date,
        "refreshed" if site_complete else "publish-failed",
        article_count=len(articles),
        published=result.site_published,
    )
    result.completed = site_complete
    return True


class ServiceResult:
    def __init__(self) -> None:
        self.collected_sources = 0
        self.failed_sources = 0
        self.inserted_articles = 0
        self.site_written = False
        self.site_published = False
        self.completed = False


def _collect(
    config: AppConfig,
    storage: Storage,
    result: ServiceResult,
    wait_for_network: bool = False,
) -> None:
    if wait_for_network:
        if not wait_until_available(
            config.network_probe_url,
            config.user_agent,
            config.network_wait_seconds,
        ):
            raise RuntimeError(
                "Network is unavailable; the daily refresh will retry at "
                "the next sign-in."
            )
    feed_results = collect_all(config)
    articles = []
    for feed_result in feed_results:
        if feed_result.error:
            result.failed_sources += 1
        else:
            result.collected_sources += 1
        articles.extend(feed_result.articles)

    result.inserted_articles = storage.store_articles(articles)
    pruned_articles = storage.prune_old_articles(
        datetime.now(timezone.utc) - timedelta(days=14)
    )
    LOGGER.info(
        "Collection complete: %s sources succeeded, %s failed, "
        "%s new articles stored, %s expired articles pruned.",
        result.collected_sources,
        result.failed_sources,
        result.inserted_articles,
        pruned_articles,
    )
    if result.collected_sources == 0:
        if storage.stats()["article_count"] == 0:
            raise RuntimeError("All news sources failed; site was not refreshed.")
        LOGGER.warning(
            "All news sources failed; continuing with stored articles so "
            "daily study refresh is not blocked."
        )


def _build_site(
    config: AppConfig,
    storage: Storage,
    result: ServiceResult,
    run_date: str,
) -> None:
    cutoff = datetime.now(timezone.utc) - timedelta(
        hours=config.max_article_age_hours
    )
    (
        prior_used_keys,
        remote_seen_keys,
        last_primary_source,
        last_reading_source,
        remote_shown_news_map,
    ) = fetch_live_site_meta(
        config.live_site_url,
        run_date,
        config.user_agent,
        news_days=3,
    )
    try:
        exclude_since = (_date.fromisoformat(run_date[:10]) - timedelta(days=3)).isoformat()
    except ValueError:
        exclude_since = ""
    recent_excluded_url_keys = {
        uk for uk, dt in remote_shown_news_map.items() if dt and dt != run_date and dt >= exclude_since
    }
    raw_articles = storage.latest_articles(
        cutoff,
        config.max_items_per_category * 2,
        run_date=run_date,
        exclude_shown_since=exclude_since,
        extra_excluded_url_keys=recent_excluded_url_keys,
        min_per_category=2,
    )
    deduped_candidates = dedupe_articles_by_category(
        raw_articles,
        max_per_category=config.max_items_per_category * 2,
        max_per_source=2,
    )
    translator = Translator(
        config.translation_timeout_seconds,
        config.user_agent,
    )
    all_seen_keys = storage.learning_seen_keys() | remote_seen_keys
    learning_translator = Translator(
        config.translation_timeout_seconds,
        config.user_agent,
    )
    curated_result = None
    news_takeaways: list[str] = []
    with ThreadPoolExecutor(max_workers=3) as fetch_exec:
        f_market = fetch_exec.submit(fetch_market_snapshot, config)
        f_weak = fetch_exec.submit(
            fetch_live_weak_profile,
            config.live_site_url,
            run_date,
            config.user_agent,
        )
        f_learning = fetch_exec.submit(
            fetch_learning_snapshot,
            config,
            None,
            learning_translator,
            extra_seen_keys=all_seen_keys,
            last_primary_source=last_primary_source,
            last_reading_source=last_reading_source,
            run_date=run_date,
        )
        if config.translation_enabled and getattr(config, "translation_use_gemini_batch", True):
            curated_result = curate_and_translate_articles_with_gemini(
                deduped_candidates,
                config,
                storage,
                max_per_category=config.max_items_per_category,
                max_summary_chars=config.translation_max_chars,
                translator=translator,
            )
        if curated_result is not None:
            articles, news_stats = curated_result
            news_takeaways = list(news_stats.get("takeaways") or [])
            LOGGER.info(
                "News curation & Gemini batch translation: %s raw -> %s deduped -> %s curated (%s Gemini-translated, %s takeaways).",
                len(raw_articles),
                len(deduped_candidates),
                news_stats["curated"],
                news_stats["gemini_translated"],
                len(news_takeaways),
            )
        else:
            capped = cap_articles_per_category(
                deduped_candidates,
                config.max_items_per_category,
            )
            articles = prepare_articles(
                capped,
                translator,
                storage,
                config.translation_enabled,
                config.translation_max_chars,
            )
            LOGGER.info(
                "News curation (fallback Translator): %s raw -> %s deduped -> %s prepared.",
                len(raw_articles),
                len(deduped_candidates),
                len(articles),
            )
        market_snapshot = f_market.result()
        weak_profile = f_weak.result()
        learning_snapshot = f_learning.result()

    recent_packs_30d = storage.recent_study_packs(run_date, days=30)
    recent_jp_history = extract_recent_jp_history(recent_packs_30d[:14])
    recent_phonetics_history = extract_recent_jp_phonetics_history(recent_packs_30d[:14])
    recent_jp_vocab_history = extract_recent_jp_vocab_history(recent_packs_30d[:14])
    recent_jp_reading_history = extract_recent_jp_reading_history(recent_packs_30d[:14])
    recent_jp_qr_history = extract_recent_jp_qr_history(recent_packs_30d[:14])
    jp_cooldown_words = extract_jp_cooldown_words(recent_packs_30d, top_k=18)
    study_pack = generate_daily_study_pack(
        config,
        run_date,
        learning_snapshot,
        recent_jp_history=recent_jp_history,
        recent_phonetics_history=recent_phonetics_history,
        recent_jp_vocab_history=recent_jp_vocab_history,
        recent_jp_reading_history=recent_jp_reading_history,
        recent_jp_qr_history=recent_jp_qr_history,
        jp_cooldown_words=jp_cooldown_words,
        weak_profile=weak_profile,
    )

    site_dir = config.project_dir / config.local_site_directory
    if isinstance(learning_snapshot, dict):
        learning_snapshot = dict(learning_snapshot)
    fallback_listening = (
        learning_snapshot.pop("fallback_listening", None)
        if isinstance(learning_snapshot, dict)
        else None
    )
    extensive_options = list(
        (learning_snapshot or {}).get("listening_options") or []
    )
    toefl_enabled = bool(
        getattr(
            config,
            "learning_toefl_listening_enabled",
            getattr(config, "learning_ielts_listening_enabled", True),
        )
    )
    had_toefl_script = isinstance(
        (study_pack.get("toefl_listening") or study_pack.get("ielts_listening"))
        if isinstance(study_pack, dict)
        else None,
        dict,
    )
    synthetic_primary: dict[str, Any] | None = None
    with ThreadPoolExecutor(max_workers=3) as audio_exec:
        f_en_audio = (
            audio_exec.submit(stage_english_toefl_audio, site_dir, study_pack, run_date)
            if (toefl_enabled and had_toefl_script)
            else None
        )
        f_sp_audio = audio_exec.submit(stage_speaking_interview_audio, site_dir, study_pack, run_date)
        f_jp_audio = audio_exec.submit(stage_japanese_audio, site_dir, study_pack)

        if f_en_audio is not None:
            study_pack, synthetic_primary = f_en_audio.result()
        sp_pack = f_sp_audio.result()
        jp_pack = f_jp_audio.result()

    if isinstance(study_pack, dict):
        if isinstance(sp_pack, dict):
            for key in ("speaking_interview", "speaking_repeat"):
                if key in sp_pack:
                    study_pack[key] = sp_pack[key]
            if sp_pack.get("validation_status") == "degraded":
                study_pack["validation_status"] = "degraded"
        if isinstance(jp_pack, dict):
            for key in (
                "jp_dialogue",
                "jp_quick_response",
                "jp_phonetics",
                "jp_translation",
                "jp_builder",
                "jp_particle_cloze",
                "jp_drill_audio_map",
            ):
                if key in jp_pack:
                    study_pack[key] = jp_pack[key]
            if jp_pack.get("validation_status") == "degraded":
                study_pack["validation_status"] = "degraded"

    if synthetic_primary is not None:
        if isinstance(learning_snapshot, dict):
            learning_snapshot["listening"] = synthetic_primary
            learning_snapshot["listening_options"] = [
                synthetic_primary,
                *extensive_options,
            ]
            sec = int(synthetic_primary.get("duration_seconds") or 180)
            l_mins = max(1, int(round(sec / 60)))
            learning_snapshot["listening_minutes"] = l_mins
            learning_snapshot["reading_minutes"] = max(
                8, config.learning_daily_minutes - l_mins
            )
    else:
        if toefl_enabled:
            LOGGER.warning(
                "TOEFL synthetic English listening unavailable; falling back to Breaking News English."
            )
            if isinstance(study_pack, dict):
                study_pack.pop("toefl_listening", None)
                study_pack.pop("ielts_listening", None)
                if had_toefl_script:
                    fb = fallback_study_pack(
                        run_date,
                        config.learning_japanese_level,
                        japanese_week=getattr(config, "learning_japanese_week", 1),
                    )
                    study_pack["listening_quiz"] = fb["listening_quiz"]
                    study_pack["listening_blanks"] = fb.get("listening_blanks", [])
                    study_pack["listening_collocations"] = fb["listening_collocations"]
            if isinstance(learning_snapshot, dict) and fallback_listening:
                learning_snapshot["listening"] = fallback_listening
                learning_snapshot["listening_options"] = [
                    fallback_listening,
                    *extensive_options,
                ]
        local_audio_path = stage_primary_listening_audio(
            site_dir,
            learning_snapshot,
            config.user_agent,
        )
        if local_audio_path and isinstance(learning_snapshot, dict):
            if isinstance(learning_snapshot.get("listening"), dict):
                learning_snapshot["listening"] = {
                    **learning_snapshot["listening"],
                    "local_audio_path": local_audio_path,
                }
            options = list(learning_snapshot.get("listening_options") or [])
            if options and isinstance(options[0], dict):
                options[0] = {**options[0], "local_audio_path": local_audio_path}
                learning_snapshot["listening_options"] = options

    storage.save_study_pack(run_date, study_pack)
    pack_path = config.project_dir / "data" / "study_pack.json"
    pack_path.parent.mkdir(parents=True, exist_ok=True)
    pack_path.write_text(
        json.dumps(study_pack, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    updated_shown_news_map = {
        k: v
        for k, v in remote_shown_news_map.items()
        if not exclude_since or v >= exclude_since
    }
    for art in articles:
        uk = str(art.get("url_key") or "").strip()
        if uk:
            updated_shown_news_map[uk] = run_date

    storage.save_daily_snapshot(
        run_date,
        {
            "run_date": run_date,
            "config_sig": _build_snapshot_config_sig(config),
            "articles": articles,
            "market_snapshot": market_snapshot,
            "learning_snapshot": learning_snapshot,
            "study_pack": study_pack,
            "used_learning_keys": prior_used_keys,
            "prev_primary_source": last_primary_source,
            "prev_reading_source": last_reading_source,
            "news_takeaways": news_takeaways,
            "recent_shown_news_keys": updated_shown_news_map,
        },
    )
    _save_today_audio_cache(
        site_dir,
        config.project_dir / "data" / _DAILY_AUDIO_CACHE_DIRNAME,
        run_date,
    )
    try:
        ref_day = _date.fromisoformat(run_date[:10])
        storage.prune_old_study_packs((ref_day - timedelta(days=45)).isoformat())
        storage.prune_old_daily_snapshots((ref_day - timedelta(days=7)).isoformat())
    except ValueError:
        pass
    storage.prune_old_learning_history(datetime.now(timezone.utc) - timedelta(days=180))

    site_path = write_local_site(
        config.project_dir,
        config.local_site_directory,
        run_date,
        articles,
        market_snapshot,
        learning_snapshot,
        study_pack=study_pack,
        used_learning_keys=prior_used_keys,
        prev_primary_source=last_primary_source,
        prev_reading_source=last_reading_source,
        news_takeaways=news_takeaways,
        recent_shown_news_keys=updated_shown_news_map,
        external_tasks=config.learning_external_tasks,
    )
    result.site_written = True
    storage.mark_articles_shown(
        [int(a["id"]) for a in articles if a.get("id") is not None],
        run_date,
    )
    LOGGER.info("Local site updated: %s", site_path)

    if config.cloudflare_pages_enabled:
        result.site_published = publish_cloudflare_pages(
            config.project_dir,
            config.local_site_directory,
            config.cloudflare_pages_command,
            config.cloudflare_pages_project,
            config.cloudflare_pages_branch,
        )
    site_complete = (
        not config.cloudflare_pages_enabled or result.site_published
    )
    if site_complete:
        storage.mark_learning_used(
            learning_history_items(learning_snapshot)
        )
    storage.mark_site_run(
        run_date,
        "refreshed" if site_complete else "publish-failed",
        article_count=len(articles),
        published=result.site_published,
    )
    result.completed = site_complete


def run_refresh(
    config: AppConfig,
    storage: Storage,
    *,
    reuse_today: bool = False,
) -> ServiceResult:
    result = ServiceResult()
    run_date = datetime.now().astimezone().strftime("%Y-%m-%d")
    if reuse_today and _try_rebuild_from_today_snapshot(config, storage, result, run_date):
        return result
    _collect(config, storage, result)
    _build_site(config, storage, result, run_date)
    return result


def run_auto(config: AppConfig, storage: Storage) -> ServiceResult:
    result = ServiceResult()
    if not wait_until_available(
        config.network_probe_url,
        config.user_agent,
        config.network_wait_seconds,
    ):
        raise RuntimeError(
            "Network is unavailable; the daily refresh will retry at the "
            "next sign-in."
        )
    run_date = datetime.now().astimezone().strftime("%Y-%m-%d")
    if storage.site_run_completed(
        run_date,
        require_published=config.cloudflare_pages_enabled,
    ):
        LOGGER.info("Today's site refresh is already complete.")
        result.completed = True
        return result
    _collect(config, storage, result)
    _build_site(config, storage, result, run_date)
    return result


def run_collect(config: AppConfig, storage: Storage) -> ServiceResult:
    result = ServiceResult()
    _collect(config, storage, result)
    return result
