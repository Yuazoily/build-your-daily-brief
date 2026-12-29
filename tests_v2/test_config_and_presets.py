from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import yaml

from engine.config import ConfigError, load_config
from engine.presets import (
    list_english_presets,
    list_japanese_presets,
    list_starter_presets,
    load_english_preset,
    load_japanese_preset,
)
from engine.schema import build_daily_tasks

PROJECT_DIR = Path(__file__).resolve().parents[1]


def _write_yaml(path: Path, data: dict) -> Path:
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path


class TestConfigAndPresets(unittest.TestCase):
    def test_default_config_and_all_presets_load(self) -> None:
        cfg = load_config(PROJECT_DIR)
        self.assertEqual(cfg.version, 2)
        self.assertTrue(cfg.english.enabled)
        self.assertTrue(cfg.japanese.enabled)
        self.assertTrue(cfg.news.enabled)
        self.assertEqual(len(cfg.news.categories), 4)
        self.assertEqual(len([s for s in cfg.news.sources if s.enabled]), 17)

        en_presets = list_english_presets(PROJECT_DIR)
        jp_presets = list_japanese_presets(PROJECT_DIR)
        starters = list_starter_presets(PROJECT_DIR)
        self.assertEqual(
            {p.id for p in en_presets},
            {"toefl-2026", "ielts", "kaoyan", "cet6", "commuter"},
        )
        self.assertEqual(
            {p.id for p in jp_presets},
            {"jlpt-n5", "jlpt-n4", "jlpt-n3"},
        )
        self.assertEqual(
            {s.id for s in starters},
            {"dual-exam", "english-only", "japanese-only", "kaoyan-sprint", "commuter-brief"},
        )

    def test_dynamic_track_and_submodule_toggles(self) -> None:
        raw_base = yaml.safe_load((PROJECT_DIR / "brief.config.yaml").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            # English-only without speaking or external vocab
            en_only = dict(raw_base)
            en_only["tracks"] = {
                **raw_base["tracks"],
                "japanese": {**raw_base["tracks"]["japanese"], "enabled": False},
                "english": {
                    **raw_base["tracks"]["english"],
                    "enabled": True,
                    "preset": "kaoyan",
                    "modules": {
                        **raw_base["tracks"]["english"]["modules"],
                        "speaking": False,
                        "external_vocab": False,
                    },
                },
            }
            p_en = _write_yaml(tmp_path / "en.yaml", en_only)
            cfg_en = load_config(PROJECT_DIR, config_path=p_en)
            en_preset = load_english_preset(PROJECT_DIR, cfg_en.english.preset)
            tasks_en = build_daily_tasks(cfg_en, en_preset, None)
            keys_en = [t["key"] for t in tasks_en]
            self.assertEqual(keys_en, ["en_reading", "en_listen", "en_output"])
            self.assertTrue(all(t["track"] == "english" for t in tasks_en))

            # Japanese-only
            jp_only = dict(raw_base)
            jp_only["tracks"] = {
                **raw_base["tracks"],
                "english": {**raw_base["tracks"]["english"], "enabled": False},
                "japanese": {
                    **raw_base["tracks"]["japanese"],
                    "enabled": True,
                    "preset": "jlpt-n4",
                    "week": 1,
                },
            }
            p_jp = _write_yaml(tmp_path / "jp.yaml", jp_only)
            cfg_jp = load_config(PROJECT_DIR, config_path=p_jp)
            jp_preset = load_japanese_preset(PROJECT_DIR, cfg_jp.japanese.preset)
            tasks_jp = build_daily_tasks(cfg_jp, None, jp_preset)
            keys_jp = [t["key"] for t in tasks_jp]
            self.assertEqual(keys_jp, ["jp_read", "jp_grammar", "jp_output", "jp_listen", "jp_vocab"])
            self.assertTrue(all(t["track"] == "japanese" for t in tasks_jp))

            # News-only
            news_only = dict(raw_base)
            news_only["tracks"] = {
                **raw_base["tracks"],
                "english": {**raw_base["tracks"]["english"], "enabled": False},
                "japanese": {**raw_base["tracks"]["japanese"], "enabled": False},
                "review": {"enabled": False},
            }
            p_news = _write_yaml(tmp_path / "news.yaml", news_only)
            cfg_news = load_config(PROJECT_DIR, config_path=p_news)
            self.assertEqual(build_daily_tasks(cfg_news, None, None), [])

    def test_custom_news_categories_and_mismatch_error(self) -> None:
        raw_base = yaml.safe_load((PROJECT_DIR / "brief.config.yaml").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            # Free custom categories (medicine + design)
            custom = dict(raw_base)
            custom["tracks"] = {
                **raw_base["tracks"],
                "news": {
                    "enabled": True,
                    "max_article_age_hours": 48,
                    "max_items_per_category": 4,
                    "market_ticker": False,
                    "categories": [
                        {"id": "medicine", "label": "临床医学", "label_en": "Medicine"},
                        {"id": "design", "label": "设计交互", "label_en": "Design"},
                    ],
                    "sources": [
                        {"name": "Med Feed", "url": "https://example.com/med.xml", "category": "medicine"},
                        {"name": "UX Feed", "url": "https://example.com/ux.xml", "category": "design"},
                    ],
                },
            }
            cfg = load_config(PROJECT_DIR, config_path=_write_yaml(tmp_path / "custom.yaml", custom))
            self.assertEqual([c.id for c in cfg.news.categories], ["medicine", "design"])

            # Mismatched source category ID must raise ConfigError
            bad = dict(custom)
            bad["tracks"] = {
                **custom["tracks"],
                "news": {
                    **custom["tracks"]["news"],
                    "sources": [
                        {"name": "Broken Feed", "url": "https://example.com/bad.xml", "category": "nonexistent"},
                    ],
                },
            }
            with self.assertRaises(ConfigError) as ctx:
                load_config(PROJECT_DIR, config_path=_write_yaml(tmp_path / "bad.yaml", bad))
            self.assertIn("nonexistent", str(ctx.exception))
            self.assertIn("medicine", str(ctx.exception))

    def test_public_dict_leaks_zero_secrets_and_signature_changes(self) -> None:
        dummy_env = {
            "DEEPSEEK_API_KEY": "sk-dummy-secret-ds-9999",
            "OPENAI_API_KEY": "sk-dummy-secret-oa-8888",
            "GEMINI_API_KEY": "AIza-dummy-secret-gm-7777",
        }
        cfg1 = load_config(PROJECT_DIR, env=dummy_env)
        en_p = load_english_preset(PROJECT_DIR, cfg1.english.preset)
        jp_p = load_japanese_preset(PROJECT_DIR, cfg1.japanese.preset)
        pub_json = json.dumps(cfg1.to_public_dict(en_p, jp_p), ensure_ascii=False)
        for secret in dummy_env.values():
            self.assertNotIn(secret, pub_json)
        self.assertNotIn("api_key", pub_json.lower())

        raw_base = yaml.safe_load((PROJECT_DIR / "brief.config.yaml").read_text(encoding="utf-8"))
        modified = dict(raw_base)
        modified["tracks"] = {
            **raw_base["tracks"],
            "japanese": {**raw_base["tracks"]["japanese"], "week": 2},
        }
        with tempfile.TemporaryDirectory() as tmp:
            cfg2 = load_config(PROJECT_DIR, config_path=_write_yaml(Path(tmp) / "m.yaml", modified), env=dummy_env)
            self.assertNotEqual(cfg1.content_signature(), cfg2.content_signature())

    def test_invalid_config_rejections(self) -> None:
        raw_base = yaml.safe_load((PROJECT_DIR / "brief.config.yaml").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            # All tracks disabled
            none_on = dict(raw_base)
            none_on["tracks"] = {
                **raw_base["tracks"],
                "english": {**raw_base["tracks"]["english"], "enabled": False},
                "japanese": {**raw_base["tracks"]["japanese"], "enabled": False},
                "news": {**raw_base["tracks"]["news"], "enabled": False},
            }
            with self.assertRaises(ConfigError):
                load_config(PROJECT_DIR, config_path=_write_yaml(tmp_path / "none.yaml", none_on))

            # Unknown preset
            bad_preset = dict(raw_base)
            bad_preset["tracks"] = {
                **raw_base["tracks"],
                "english": {**raw_base["tracks"]["english"], "preset": "unknown-exam"},
            }
            with self.assertRaises(ConfigError):
                load_config(PROJECT_DIR, config_path=_write_yaml(tmp_path / "bad_preset.yaml", bad_preset))


if __name__ == "__main__":
    unittest.main()
