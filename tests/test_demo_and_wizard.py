from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from digest_app.config import AppConfig


def _load_module(name: str, rel_path: str):
    path = PROJECT_DIR / rel_path
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class DemoAndWizardTests(unittest.TestCase):
    def test_build_demo_skip_audio_bundle(self) -> None:
        mod = _load_module("build_demo", "scripts/build_demo.py")
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "dist_pages"
            index_path = mod.build_demo(out_dir, demo_date="2026-12-25", skip_audio=True)
            self.assertTrue(index_path.is_file())
            self.assertTrue((out_dir / ".nojekyll").is_file())
            self.assertTrue((out_dir / "wizard" / "index.html").is_file())
            self.assertTrue((out_dir / "wizard" / "wizard_core.js").is_file())
            self.assertTrue((out_dir / "manifest.json").is_file())

            html = index_path.read_text(encoding="utf-8")
            self.assertIn('id="demo-ribbon"', html)
            self.assertIn('"demo_mode": true', html)
            self.assertNotIn('href="/assets/', html)
            self.assertNotIn('src="/assets/', html)
            for cat in ("AI与工程", "全球与经济", "科学前沿", "日本动态"):
                self.assertIn(cat, html)

    def test_wizard_generated_config_loads_via_app_config(self) -> None:
        js = (
            "const w = require('./docs/wizard/wizard_core.js');"
            "const s = { ...w.createDefaultState(), ...w.PRESETS.dual_exam.patch };"
            "console.log(JSON.stringify(w.buildConfigJson(s)));"
        )
        raw = subprocess.check_output(["node", "-e", js], cwd=str(PROJECT_DIR), text=True)
        cfg_dict = json.loads(raw)
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            (tmp / "config.json").write_text(json.dumps(cfg_dict, ensure_ascii=False, indent=2), encoding="utf-8")
            loaded = AppConfig.load(tmp)
            self.assertEqual(loaded.cloudflare_pages_project, "my-daily-brief")
            self.assertEqual(len(loaded.sources), 17)
            self.assertTrue(loaded.learning_enabled)

    def test_template_hygiene_passes(self) -> None:
        mod = _load_module("check_template_hygiene", "scripts/check_template_hygiene.py")
        self.assertEqual(mod.check_hygiene(PROJECT_DIR), [])


if __name__ == "__main__":
    unittest.main()
