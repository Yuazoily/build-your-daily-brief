from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import yaml

from engine.demo import build_demo_data
from engine.schema import validate_brief_payload

PROJECT_DIR = Path(__file__).resolve().parents[1]


class TestDemoAndPipeline(unittest.TestCase):
    def test_demo_dual_track_emits_valid_brief_and_banks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "public"
            brief_path = build_demo_data(PROJECT_DIR, out, demo_date="2026-12-29", skip_audio=True)
            data = json.loads(brief_path.read_text(encoding="utf-8"))
            self.assertEqual(validate_brief_payload(data), [])
            self.assertEqual(data["mode"], "demo")
            self.assertIn("english", data)
            self.assertIn("japanese", data)
            self.assertIn("news", data)
            self.assertEqual(len(data["today"]["tasks"]), 10)
            self.assertTrue((out / "data" / "jp_banks.json").is_file())
            self.assertTrue((out / "data" / "presets.json").is_file())

    def test_demo_en_only_and_news_only_omit_disabled_tracks(self) -> None:
        raw_base = yaml.safe_load((PROJECT_DIR / "brief.config.yaml").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            # English-only
            en_cfg = dict(raw_base)
            en_cfg["tracks"] = {
                **raw_base["tracks"],
                "japanese": {**raw_base["tracks"]["japanese"], "enabled": False},
            }
            en_yaml = tmp_path / "en.yaml"
            en_yaml.write_text(yaml.safe_dump(en_cfg, allow_unicode=True), encoding="utf-8")
            en_out = tmp_path / "en_pub"
            p_en = build_demo_data(PROJECT_DIR, en_out, config_path=en_yaml, skip_audio=True)
            d_en = json.loads(p_en.read_text(encoding="utf-8"))
            self.assertEqual(validate_brief_payload(d_en), [])
            self.assertIn("english", d_en)
            self.assertNotIn("japanese", d_en)
            self.assertFalse((en_out / "data" / "jp_banks.json").exists())

            # News-only
            news_cfg = dict(raw_base)
            news_cfg["tracks"] = {
                **raw_base["tracks"],
                "english": {**raw_base["tracks"]["english"], "enabled": False},
                "japanese": {**raw_base["tracks"]["japanese"], "enabled": False},
                "review": {"enabled": False},
            }
            news_yaml = tmp_path / "news.yaml"
            news_yaml.write_text(yaml.safe_dump(news_cfg, allow_unicode=True), encoding="utf-8")
            news_out = tmp_path / "news_pub"
            p_news = build_demo_data(PROJECT_DIR, news_out, config_path=news_yaml, skip_audio=True)
            d_news = json.loads(p_news.read_text(encoding="utf-8"))
            self.assertEqual(validate_brief_payload(d_news), [])
            self.assertNotIn("english", d_news)
            self.assertNotIn("japanese", d_news)
            self.assertEqual(d_news["today"]["tasks"], [])


if __name__ == "__main__":
    unittest.main()
