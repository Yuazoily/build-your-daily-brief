from __future__ import annotations

import copy
import logging
from pathlib import Path
from typing import Any

from .audio import (
    stage_english_toefl_audio,
    stage_japanese_audio,
    stage_speaking_interview_audio,
)
from .config import BriefConfig
from .llm import resolve_provider_targets
from .llm_adapter import build_study_config_shim
from .presets import EnglishPreset, JapanesePreset
from .study import (
    extract_jp_cooldown_words,
    extract_recent_jp_history,
    extract_recent_jp_phonetics_history,
    extract_recent_jp_qr_history,
    extract_recent_jp_reading_history,
    extract_recent_jp_vocab_history,
    fallback_study_pack,
    generate_daily_study_pack,
)

LOGGER = logging.getLogger(__name__)


def pack_to_v2_english(
    pack: dict[str, Any],
    config: BriefConfig,
    *,
    extensive_listening: list[dict[str, Any]] | None = None,
    extensive_reading: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Convert raw study pack fields into the clean v2 english schema gated by enabled sub-modules."""
    mods = config.english.modules
    out: dict[str, Any] = {}
    if mods.reading:
        out["reading_passage"] = pack.get("reading_passage") or {}
        out["reading_quiz"] = pack.get("reading_quiz") or []
        out["writing_blocks"] = pack.get("writing_blocks") or []
    if mods.word_completion:
        out["reading_word_completion"] = pack.get("reading_word_completion") or {}
    if mods.listening:
        listening = copy.deepcopy(pack.get("toefl_listening") or {})
        out["listening"] = listening
        out["listening_quiz"] = pack.get("listening_quiz") or []
        out["listening_collocations"] = pack.get("listening_collocations") or []
    if mods.sentence_builder:
        out["sentence_builder"] = pack.get("en_sentence_builder") or []
    if mods.writing:
        out["writing"] = pack.get("en_translation") or {}
    if mods.speaking:
        out["speaking_interview"] = pack.get("speaking_interview") or {}
        out["speaking_repeat"] = pack.get("speaking_repeat") or []
    if extensive_listening:
        out["extensive_listening"] = list(extensive_listening)
    if extensive_reading:
        out["extensive_reading"] = list(extensive_reading)
    return out


def pack_to_v2_japanese(pack: dict[str, Any], config: BriefConfig) -> dict[str, Any]:
    """Convert raw study pack fields into the clean v2 japanese schema gated by enabled sub-modules."""
    mods = config.japanese.modules
    out: dict[str, Any] = {
        "stage": pack.get("jp_stage") or {},
        "listening_mode": str(pack.get("jp_listening_mode") or "dialogue"),
    }
    if mods.vocab_reading:
        out["vocab"] = pack.get("jp_vocab") or []
        out["reading"] = pack.get("jp_reading") or {}
    if mods.grammar_builder:
        out["builder"] = pack.get("jp_builder") or []
        out["particle_cloze"] = pack.get("jp_particle_cloze") or []
    if mods.drill_translation:
        out["translation"] = pack.get("jp_translation") or []
    if mods.listening_phonetics:
        out["dialogue"] = pack.get("jp_dialogue") or {}
        out["phonetics"] = pack.get("jp_phonetics") or []
        out["quick_response"] = pack.get("jp_quick_response") or []
    return out


def stage_audio_for_pack(
    output_dir: Path,
    pack: dict[str, Any],
    run_date: str,
    config: BriefConfig,
) -> dict[str, Any]:
    """Synthesize neural edge-tts audio ONLY for enabled tracks & sub-modules."""
    if not config.audio.enabled:
        return pack
    staged = copy.deepcopy(pack)
    output_dir.mkdir(parents=True, exist_ok=True)
    if config.english.enabled:
        if config.english.modules.listening and staged.get("toefl_listening"):
            try:
                staged, synthetic = stage_english_toefl_audio(output_dir, staged, run_date)
                if isinstance(synthetic, dict) and synthetic.get("audio_path"):
                    staged["toefl_listening"]["audio_path"] = synthetic["audio_path"]
            except Exception as exc:
                LOGGER.warning("Skipping English listening audio: %s", exc)
        if config.english.modules.speaking:
            try:
                staged = stage_speaking_interview_audio(output_dir, staged, run_date)
            except Exception as exc:
                LOGGER.warning("Skipping English speaking audio: %s", exc)
    if config.japanese.enabled:
        try:
            drill_cache = config.project_dir / "data" / "jp_drill_audio_cache"
            staged = stage_japanese_audio(output_dir, staged, cache_dir=drill_cache)
        except Exception as exc:
            LOGGER.warning("Skipping Japanese audio: %s", exc)
    return staged


def build_study_pack_for_config(
    run_date: str,
    config: BriefConfig,
    english_preset: EnglishPreset | None,
    japanese_preset: JapanesePreset | None,
    *,
    recent_packs: list[dict[str, Any]] | None = None,
    force_fallback: bool = False,
) -> tuple[dict[str, Any], str]:
    """Generate today's validated study pack via configured LLM (or offline verified banks)."""
    if not (config.english.enabled or config.japanese.enabled):
        return {}, "none"

    history = recent_packs or []
    jp_level = japanese_preset.legacy_level if japanese_preset is not None else "N5-starter"
    jp_week = config.japanese.week
    recent_jp_history = extract_recent_jp_history(history)
    recent_phon_history = extract_recent_jp_phonetics_history(history)
    recent_vocab_history = extract_recent_jp_vocab_history(history)
    recent_reading_history = extract_recent_jp_reading_history(history)
    recent_qr_history = extract_recent_jp_qr_history(history)
    jp_cooldown = extract_jp_cooldown_words(history)

    has_llm = (not force_fallback) and bool(resolve_provider_targets(config.llm))
    if has_llm:
        shim = build_study_config_shim(config, english_preset, japanese_preset)
        try:
            pack = generate_daily_study_pack(
                shim,
                run_date,
                None,
                recent_jp_history=recent_jp_history,
                recent_phonetics_history=recent_phon_history,
                recent_jp_vocab_history=recent_vocab_history,
                recent_jp_reading_history=recent_reading_history,
                recent_jp_qr_history=recent_qr_history,
                jp_cooldown_words=jp_cooldown,
            )
            if isinstance(pack, dict):
                return pack, str(pack.get("source") or "ai")
        except Exception as exc:
            LOGGER.warning("AI study generation failed, using verified fallback banks: %s", exc)

    fb = fallback_study_pack(
        run_date,
        japanese_level=jp_level,
        japanese_week=jp_week,
        recent_jp_history=recent_jp_history,
        recent_phonetics_history=recent_phon_history,
        recent_jp_vocab_history=recent_vocab_history,
        recent_jp_reading_history=recent_reading_history,
        recent_jp_qr_history=recent_qr_history,
        jp_cooldown_words=jp_cooldown,
    )
    return fb, "fallback"
