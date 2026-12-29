from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import yaml

from engine.config import load_config
from engine.presets import load_english_preset, load_japanese_preset
from engine.schema import build_empty_brief_envelope, validate_brief_payload

PROJECT_DIR = Path(__file__).resolve().parents[1]


def _write_yaml(path: Path, data: dict) -> Path:
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path


class TestSchema(unittest.TestCase):
    def test_valid_envelopes_for_all_track_combinations(self) -> None:
        raw_base = yaml.safe_load((PROJECT_DIR / "brief.config.yaml").read_text(encoding="utf-8"))
        combos = [
            ("dual", True, True, True),
            ("en_only", True, False, True),
            ("jp_only", False, True, True),
            ("news_only", False, False, True),
            ("study_only", True, False, False),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            for name, en_on, jp_on, news_on in combos:
                raw = dict(raw_base)
                raw["tracks"] = {
                    **raw_base["tracks"],
                    "english": {**raw_base["tracks"]["english"], "enabled": en_on},
                    "japanese": {**raw_base["tracks"]["japanese"], "enabled": jp_on},
                    "news": {**raw_base["tracks"]["news"], "enabled": news_on},
                }
                cfg = load_config(PROJECT_DIR, config_path=_write_yaml(tmp_path / f"{name}.yaml", raw))
                en_p = load_english_preset(PROJECT_DIR, cfg.english.preset) if en_on else None
                jp_p = load_japanese_preset(PROJECT_DIR, cfg.japanese.preset) if jp_on else None
                env = build_empty_brief_envelope(cfg, en_p, jp_p, run_date="2026-12-29", mode="demo")
                errors = validate_brief_payload(env)
                self.assertEqual(errors, [], f"Unexpected errors for combo {name}: {errors}")

    def test_validator_catches_bad_fields(self) -> None:
        cfg = load_config(PROJECT_DIR)
        en_p = load_english_preset(PROJECT_DIR, cfg.english.preset)
        jp_p = load_japanese_preset(PROJECT_DIR, cfg.japanese.preset)
        env = build_empty_brief_envelope(cfg, en_p, jp_p, run_date="2026-12-29", mode="live")

        env["schema_version"] = 1
        env["date"] = "29-12-2026"
        env.pop("japanese")
        env["today"]["tasks"].append({"key": "", "track": "english", "label": "bad", "external": "no"})
        errors = validate_brief_payload(env)
        joined = "\n".join(errors)
        self.assertIn("schema_version", joined)
        self.assertIn("date", joined)
        self.assertIn("japanese", joined)
        self.assertIn("today.tasks", joined)


if __name__ == "__main__":
    unittest.main()
