from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from .config import BriefConfig
from .presets import EnglishPreset, JapanesePreset

BRIEF_SCHEMA_VERSION = 2
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ALLOWED_MODES = frozenset({"live", "demo", "fallback"})


def build_daily_tasks(
    config: BriefConfig,
    english_preset: EnglishPreset | None = None,
    japanese_preset: JapanesePreset | None = None,
) -> list[dict[str, Any]]:
    """Build the ordered daily checklist dynamically from enabled tracks & sub-modules."""
    tasks: list[dict[str, Any]] = []

    if config.english.enabled:
        en_labels = english_preset.task_labels if english_preset is not None else {}
        mods = config.english.modules
        if mods.reading or mods.word_completion:
            tasks.append(
                {
                    "key": "en_reading",
                    "track": "english",
                    "label": en_labels.get("en_reading", "英语阅读 + 补全单词"),
                    "tab": "english",
                    "subtab": "reading",
                    "external": False,
                }
            )
        if mods.listening:
            tasks.append(
                {
                    "key": "en_listen",
                    "track": "english",
                    "label": en_labels.get("en_listen", "英语听力精练"),
                    "tab": "english",
                    "subtab": "listening",
                    "external": False,
                }
            )
        if mods.sentence_builder or mods.writing:
            tasks.append(
                {
                    "key": "en_output",
                    "track": "english",
                    "label": en_labels.get("en_output", "英语连词成句 + 写作输出"),
                    "tab": "english",
                    "subtab": "writing",
                    "external": False,
                }
            )
        if mods.speaking:
            tasks.append(
                {
                    "key": "en_speaking",
                    "track": "english",
                    "label": en_labels.get("en_speaking", "英语口语跟读 / 面试"),
                    "tab": "english",
                    "subtab": "speaking",
                    "external": False,
                }
            )
        if mods.external_vocab:
            tasks.append(
                {
                    "key": "en_vocab",
                    "track": "english",
                    "label": config.english.external_vocab.label,
                    "desc": config.english.external_vocab.desc,
                    "tab": "today",
                    "subtab": "",
                    "external": True,
                }
            )

    if config.japanese.enabled:
        jp_labels = japanese_preset.task_labels if japanese_preset is not None else {}
        mods = config.japanese.modules
        if mods.vocab_reading:
            tasks.append(
                {
                    "key": "jp_read",
                    "track": "japanese",
                    "label": jp_labels.get("jp_read", "日语词汇·读解"),
                    "tab": "japanese",
                    "subtab": "vocab",
                    "external": False,
                }
            )
        if mods.grammar_builder:
            tasks.append(
                {
                    "key": "jp_grammar",
                    "track": "japanese",
                    "label": jp_labels.get("jp_grammar", "日语语法·拼句"),
                    "tab": "japanese",
                    "subtab": "grammar",
                    "external": False,
                }
            )
        if mods.drill_translation:
            tasks.append(
                {
                    "key": "jp_output",
                    "track": "japanese",
                    "label": jp_labels.get("jp_output", "日语变形·造句"),
                    "tab": "japanese",
                    "subtab": "output",
                    "external": False,
                }
            )
        if mods.listening_phonetics:
            tasks.append(
                {
                    "key": "jp_listen",
                    "track": "japanese",
                    "label": jp_labels.get("jp_listen", "日语听解·辨音"),
                    "tab": "japanese",
                    "subtab": "listening",
                    "external": False,
                }
            )
        if mods.external_vocab:
            tasks.append(
                {
                    "key": "jp_vocab",
                    "track": "japanese",
                    "label": config.japanese.external_vocab.label,
                    "desc": config.japanese.external_vocab.desc,
                    "tab": "today",
                    "subtab": "",
                    "external": True,
                }
            )

    return tasks


def build_empty_brief_envelope(
    config: BriefConfig,
    english_preset: EnglishPreset | None = None,
    japanese_preset: JapanesePreset | None = None,
    *,
    run_date: str,
    mode: str = "live",
    build_sha: str = "",
) -> dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    tasks = build_daily_tasks(config, english_preset, japanese_preset)
    payload: dict[str, Any] = {
        "schema_version": BRIEF_SCHEMA_VERSION,
        "date": run_date,
        "generated_at": now_iso,
        "mode": mode,
        "config": config.to_public_dict(english_preset, japanese_preset),
        "meta": {
            "build_sha": build_sha,
            "content_signature": config.content_signature(),
            "study_source": mode,
            "validation_status": "ok",
        },
        "today": {
            "tasks": tasks,
            "takeaways": [],
        },
    }
    if config.english.enabled:
        payload["english"] = {}
    if config.japanese.enabled:
        payload["japanese"] = {}
    if config.news.enabled:
        payload["news"] = {
            "categories": [c.to_dict() for c in config.news.categories],
            "articles": [],
            "market": None,
        }
    return payload


def validate_brief_payload(payload: Any) -> list[str]:
    """Validate a brief.json v2 payload and return a list of human-readable errors."""
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["Payload root must be a JSON object."]

    if payload.get("schema_version") != BRIEF_SCHEMA_VERSION:
        errors.append(
            f"schema_version must be {BRIEF_SCHEMA_VERSION}, got {payload.get('schema_version')!r}."
        )

    run_date = str(payload.get("date", ""))
    if not _DATE_RE.match(run_date):
        errors.append(f"date must match YYYY-MM-DD, got {run_date!r}.")

    if not str(payload.get("generated_at", "")).strip():
        errors.append("generated_at must be a non-empty ISO timestamp string.")

    mode = str(payload.get("mode", ""))
    if mode not in _ALLOWED_MODES:
        errors.append(f"mode must be one of {sorted(_ALLOWED_MODES)}, got {mode!r}.")

    cfg = payload.get("config")
    if not isinstance(cfg, dict):
        errors.append("config must be an object.")
        tracks: dict[str, Any] = {}
    else:
        raw_tracks = cfg.get("tracks")
        if not isinstance(raw_tracks, dict):
            errors.append("config.tracks must be an object.")
            tracks = {}
        else:
            tracks = raw_tracks

    meta = payload.get("meta")
    if not isinstance(meta, dict):
        errors.append("meta must be an object.")

    today = payload.get("today")
    if not isinstance(today, dict):
        errors.append("today must be an object.")
    else:
        tasks = today.get("tasks")
        if not isinstance(tasks, list):
            errors.append("today.tasks must be a list.")
        else:
            for idx, item in enumerate(tasks):
                if not isinstance(item, dict):
                    errors.append(f"today.tasks[{idx}] must be an object.")
                    continue
                for req_key in ("key", "track", "label"):
                    if not isinstance(item.get(req_key), str) or not item[req_key].strip():
                        errors.append(f"today.tasks[{idx}].{req_key} must be a non-empty string.")
                if not isinstance(item.get("external"), bool):
                    errors.append(f"today.tasks[{idx}].external must be a boolean.")

    for track_name in ("english", "japanese", "news"):
        track_cfg = tracks.get(track_name)
        is_enabled = isinstance(track_cfg, dict) and bool(track_cfg.get("enabled", False))
        if is_enabled and not isinstance(payload.get(track_name), dict):
            errors.append(
                f"Track {track_name!r} is enabled in config.tracks, but top-level {track_name!r} object is missing."
            )

    if isinstance(tracks.get("news"), dict) and tracks["news"].get("enabled"):
        news_obj = payload.get("news")
        if isinstance(news_obj, dict):
            if not isinstance(news_obj.get("categories"), list):
                errors.append("news.categories must be a list.")
            if not isinstance(news_obj.get("articles"), list):
                errors.append("news.articles must be a list.")

    return errors
