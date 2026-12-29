from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


class PresetError(ValueError):
    """Raised when a preset file is missing or malformed."""


@dataclass(frozen=True)
class ScoreScale:
    enabled: bool
    label: str
    min: float
    max: float
    target: str

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "label": self.label,
            "min": self.min,
            "max": self.max,
            "target": self.target,
        }


@dataclass(frozen=True)
class EnglishPreset:
    id: str
    name: str
    name_zh: str
    level: str
    score_scale: ScoreScale
    learner_persona: str
    reading: dict[str, str]
    listening: dict[str, Any]
    writing: dict[str, Any]
    speaking: dict[str, Any]
    task_labels: dict[str, str]

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "name_zh": self.name_zh,
            "level": self.level,
            "score_scale": self.score_scale.to_public_dict(),
            "writing_rubric_label": str(self.writing.get("rubric_label", "")),
            "task_labels": dict(self.task_labels),
        }


@dataclass(frozen=True)
class JapanesePreset:
    id: str
    tier: str
    legacy_level: str
    name: str
    name_zh: str
    supports_weeks: bool
    learner_persona: str
    reading_char_range: str
    task_labels: dict[str, str]

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "tier": self.tier,
            "legacy_level": self.legacy_level,
            "name": self.name,
            "name_zh": self.name_zh,
            "supports_weeks": self.supports_weeks,
            "reading_char_range": self.reading_char_range,
            "task_labels": dict(self.task_labels),
        }


@dataclass(frozen=True)
class StarterPreset:
    id: str
    name: str
    name_zh: str
    description: str
    description_zh: str
    daily_minutes: int
    patch: dict[str, Any]

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "name_zh": self.name_zh,
            "description": self.description,
            "description_zh": self.description_zh,
            "daily_minutes": self.daily_minutes,
        }


def _read_yaml_dict(path: Path) -> dict[str, Any]:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise PresetError(f"Cannot read preset {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise PresetError(f"Preset {path} must be a YAML mapping.")
    return raw


def _available_ids(folder: Path) -> list[str]:
    if not folder.is_dir():
        return []
    return sorted(p.stem for p in folder.glob("*.yaml") if p.is_file())


def _parse_english_preset(raw: dict[str, Any], path: Path) -> EnglishPreset:
    pid = str(raw.get("id") or path.stem).strip()
    scale_raw = raw.get("score_scale") or {}
    if not isinstance(scale_raw, dict):
        raise PresetError(f"English preset {pid}: score_scale must be a mapping.")
    scale = ScoreScale(
        enabled=bool(scale_raw.get("enabled", True)),
        label=str(scale_raw.get("label", "")).strip(),
        min=float(scale_raw.get("min", 0.0)),
        max=float(scale_raw.get("max", 100.0)),
        target=str(scale_raw.get("target", "")).strip(),
    )
    labels_raw = raw.get("task_labels") or {}
    if not isinstance(labels_raw, dict):
        raise PresetError(f"English preset {pid}: task_labels must be a mapping.")
    return EnglishPreset(
        id=pid,
        name=str(raw.get("name", pid)).strip(),
        name_zh=str(raw.get("name_zh", raw.get("name", pid))).strip(),
        level=str(raw.get("level", "B2")).strip(),
        score_scale=scale,
        learner_persona=str(raw.get("learner_persona", "")).strip(),
        reading={str(k): str(v) for k, v in (raw.get("reading") or {}).items()},
        listening=dict(raw.get("listening") or {}),
        writing=dict(raw.get("writing") or {}),
        speaking=dict(raw.get("speaking") or {}),
        task_labels={str(k): str(v) for k, v in labels_raw.items()},
    )


def _parse_japanese_preset(raw: dict[str, Any], path: Path) -> JapanesePreset:
    pid = str(raw.get("id") or path.stem).strip()
    tier = str(raw.get("tier", "N5")).strip().upper()
    if tier not in {"N5", "N4", "N3"}:
        raise PresetError(f"Japanese preset {pid}: tier must be N5, N4, or N3.")
    labels_raw = raw.get("task_labels") or {}
    if not isinstance(labels_raw, dict):
        raise PresetError(f"Japanese preset {pid}: task_labels must be a mapping.")
    return JapanesePreset(
        id=pid,
        tier=tier,
        legacy_level=str(raw.get("legacy_level", "N5-starter")).strip(),
        name=str(raw.get("name", pid)).strip(),
        name_zh=str(raw.get("name_zh", raw.get("name", pid))).strip(),
        supports_weeks=bool(raw.get("supports_weeks", tier == "N5")),
        learner_persona=str(raw.get("learner_persona", "")).strip(),
        reading_char_range=str(raw.get("reading_char_range", "80-140")).strip(),
        task_labels={str(k): str(v) for k, v in labels_raw.items()},
    )


def _parse_starter_preset(raw: dict[str, Any], path: Path) -> StarterPreset:
    pid = str(raw.get("id") or path.stem).strip()
    patch = raw.get("patch") or {}
    if not isinstance(patch, dict):
        raise PresetError(f"Starter preset {pid}: patch must be a mapping.")
    return StarterPreset(
        id=pid,
        name=str(raw.get("name", pid)).strip(),
        name_zh=str(raw.get("name_zh", raw.get("name", pid))).strip(),
        description=str(raw.get("description", "")).strip(),
        description_zh=str(raw.get("description_zh", "")).strip(),
        daily_minutes=max(5, int(raw.get("daily_minutes", 20))),
        patch=dict(patch),
    )


def load_english_preset(project_dir: Path, preset_id: str) -> EnglishPreset:
    folder = project_dir / "presets" / "english"
    target = folder / f"{preset_id}.yaml"
    if not target.is_file():
        avail = ", ".join(_available_ids(folder)) or "(none)"
        raise PresetError(f"Unknown English preset {preset_id!r}. Available: {avail}")
    return _parse_english_preset(_read_yaml_dict(target), target)


def load_japanese_preset(project_dir: Path, preset_id: str) -> JapanesePreset:
    folder = project_dir / "presets" / "japanese"
    target = folder / f"{preset_id}.yaml"
    if not target.is_file():
        avail = ", ".join(_available_ids(folder)) or "(none)"
        raise PresetError(f"Unknown Japanese preset {preset_id!r}. Available: {avail}")
    return _parse_japanese_preset(_read_yaml_dict(target), target)


def list_english_presets(project_dir: Path) -> list[EnglishPreset]:
    folder = project_dir / "presets" / "english"
    if not folder.is_dir():
        return []
    return [_parse_english_preset(_read_yaml_dict(p), p) for p in sorted(folder.glob("*.yaml"))]


def list_japanese_presets(project_dir: Path) -> list[JapanesePreset]:
    folder = project_dir / "presets" / "japanese"
    if not folder.is_dir():
        return []
    return [_parse_japanese_preset(_read_yaml_dict(p), p) for p in sorted(folder.glob("*.yaml"))]


def list_starter_presets(project_dir: Path) -> list[StarterPreset]:
    folder = project_dir / "presets" / "starters"
    if not folder.is_dir():
        return []
    return [_parse_starter_preset(_read_yaml_dict(p), p) for p in sorted(folder.glob("*.yaml"))]
