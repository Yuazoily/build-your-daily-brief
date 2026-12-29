from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from .config import BriefConfig, LLMConfig
from .llm import call_llm_json
from .presets import EnglishPreset, JapanesePreset


@dataclass(frozen=True)
class LegacyStudyConfigShim:
    """Thin adapter exposing the attribute surface expected by engine.study.orchestrator."""

    llm: LLMConfig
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
    english_enabled: bool = True
    japanese_enabled: bool = True
    speaking_enabled: bool = True
    english_preset: EnglishPreset | None = None
    japanese_preset: JapanesePreset | None = None


def build_study_config_shim(
    config: BriefConfig,
    english_preset: EnglishPreset | None = None,
    japanese_preset: JapanesePreset | None = None,
) -> LegacyStudyConfigShim:
    jp_legacy_level = japanese_preset.legacy_level if japanese_preset is not None else "N5-starter"
    return LegacyStudyConfigShim(
        llm=config.llm,
        learning_enabled=bool(config.english.enabled or config.japanese.enabled),
        learning_toefl_listening_enabled=bool(config.english.enabled and config.english.modules.listening),
        learning_daily_minutes=config.english.daily_minutes,
        learning_japanese_level=jp_legacy_level,
        learning_japanese_week=config.japanese.week,
        learning_ai_enabled=bool(config.english.enabled or config.japanese.enabled),
        learning_ai_provider=config.llm.provider,
        learning_deepseek_model=config.llm.model,
        learning_ai_model=config.llm.model,
        learning_ai_fallback_model=(config.llm.fallback.model if config.llm.fallback else ""),
        learning_ai_timeout_seconds=config.llm.timeout_seconds,
        english_enabled=bool(config.english.enabled),
        japanese_enabled=bool(config.japanese.enabled),
        speaking_enabled=bool(config.english.enabled and config.english.modules.speaking),
        english_preset=english_preset,
        japanese_preset=japanese_preset,
    )


def _apply_english_preset_framing(prompt: str, preset: EnglishPreset | None) -> str:
    if preset is None or preset.id == "toefl-2026":
        return prompt
    if "JLPT" in prompt or "Japanese coach" in prompt or "jp_dialogue" in prompt:
        return prompt
    r_hint = preset.reading.get("style_hint", "")
    l_hint = preset.listening.get("style_hint", "")
    w_focus = preset.writing.get("rubric_focus", "")
    directive = (
        f"[EXAM PRESET OVERRIDE: Tailor the English content, tone, and difficulty to {preset.name} "
        f"({preset.level}) for {preset.learner_persona}. "
        f"Reading style: {r_hint}. Listening style: {l_hint}. Writing focus: {w_focus}. "
        "Keep the exact required JSON schema unchanged.]\n\n"
    )
    return directive + prompt


def call_gemini_with_fallback(
    config: Any,
    api_key: str,
    prompt: str,
    *,
    temperature: float = 0.7,
    response_schema: dict[str, Any] | None = None,
    thinking_budget: int | None = None,
    thinking_level: str | None = None,
    timeout_seconds: int | None = None,
    **_ignored: Any,
) -> tuple[dict[str, Any] | None, str]:
    """Route all study-engine LLM calls through universal engine.llm.call_llm_json."""
    llm_cfg = getattr(config, "llm", None)
    if not isinstance(llm_cfg, LLMConfig):
        return None, ""
    framed_prompt = _apply_english_preset_framing(prompt, getattr(config, "english_preset", None))
    env_override: dict[str, str] | None = None
    if api_key:
        env_override = dict(os.environ)
        if llm_cfg.provider == "gemini":
            env_override.setdefault("GEMINI_API_KEY", api_key)
    return call_llm_json(
        llm_cfg,
        framed_prompt,
        temperature=temperature,
        response_schema=response_schema,
        thinking_budget=thinking_budget,
        thinking_level=thinking_level,
        timeout_seconds=timeout_seconds,
        env=env_override,
    )
