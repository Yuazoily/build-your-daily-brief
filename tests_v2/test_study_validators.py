from __future__ import annotations

import unittest
from pathlib import Path

from engine.config import load_config
from engine.presets import load_english_preset, load_japanese_preset
from engine.study import (
    _rewrite_explanation_letters,
    build_word_completion_drill,
    shuffle_mcq_batch_balanced,
    validate_toefl_questions,
)
from engine.study_service import (
    build_study_pack_for_config,
    pack_to_v2_english,
    pack_to_v2_japanese,
)

PROJECT_DIR = Path(__file__).resolve().parents[1]


class TestStudyValidators(unittest.TestCase):
    def test_balanced_mcq_shuffle_avoids_three_in_a_row(self) -> None:
        batch = [
            {
                "question": f"[Factual] Q{i}",
                "options": ["opt alpha", "opt beta", "opt gamma", "opt delta"],
                "answer_index": 0,
                "explanation_cn": "A is correct because of the exact quote.",
            }
            for i in range(6)
        ]
        shuffled = shuffle_mcq_batch_balanced(batch, seed="2026-12-29-test")
        letters = [item["answer_letter"] for item in shuffled]
        self.assertEqual(len(letters), 6)
        for i in range(len(letters) - 2):
            self.assertFalse(
                letters[i] == letters[i + 1] == letters[i + 2],
                f"Three consecutive identical answer letters in {letters}",
            )

    def test_quote_protected_explanation_letter_remap(self) -> None:
        remapped = _rewrite_explanation_letters(
            '选A正确；B错在 "A student in B2 class"。',
            {"A": "C", "B": "A", "C": "D", "D": "B"},
        )
        self.assertIn('"A student in B2 class"', remapped)
        self.assertTrue(remapped.startswith("选C正确"))

    def test_word_completion_drill_generates_blanks(self) -> None:
        text = (
            "University students improve listening stamina when they practice short dialogues every morning. "
            "Focusing on verb-noun phrases reduces mental fatigue and strengthens long-term comprehension across academic lectures."
        )
        drill = build_word_completion_drill("", "2026-12-29", reading_text=text)
        self.assertGreaterEqual(drill["total_blanks"], 6)
        self.assertTrue(any(seg.get("type") == "blank" for seg in drill["segments"]))

    def test_fallback_pack_converts_cleanly_to_v2_english_and_japanese(self) -> None:
        cfg = load_config(PROJECT_DIR)
        en_p = load_english_preset(PROJECT_DIR, cfg.english.preset)
        jp_p = load_japanese_preset(PROJECT_DIR, cfg.japanese.preset)
        raw, src = build_study_pack_for_config(
            "2026-12-29", cfg, en_p, jp_p, force_fallback=True
        )
        self.assertEqual(src, "fallback")
        v2_en = pack_to_v2_english(raw, cfg)
        v2_jp = pack_to_v2_japanese(raw, cfg)

        self.assertIn("reading_passage", v2_en)
        self.assertEqual(len(v2_en["reading_quiz"]), 4)
        self.assertEqual(len(v2_en["listening_quiz"]), 4)
        self.assertEqual(len(v2_en["sentence_builder"]), 5)
        self.assertIn("speaking_interview", v2_en)
        self.assertGreaterEqual(len(v2_en["speaking_repeat"]), 5)

        self.assertGreaterEqual(len(v2_jp["vocab"]), 4)
        self.assertGreaterEqual(len(v2_jp["builder"]), 3)
        self.assertGreaterEqual(len(v2_jp["particle_cloze"]), 3)
        self.assertGreaterEqual(len(v2_jp["translation"]), 2)
        self.assertGreaterEqual(len(v2_jp["phonetics"]), 3)

    def test_evidence_validator_accepts_grounded_quote(self) -> None:
        src = "[P1] Active retrieval strengthens memory far better than passive rereading."
        q = [
            {
                "question_type": "[Factual]",
                "question": "[Factual] What strengthens memory?",
                "options": [
                    "Active retrieval practice",
                    "Highlighting every paragraph",
                    "Copying notes twice",
                    "Reading silently once",
                ],
                "answer_index": 0,
                "evidence_quote": "Active retrieval strengthens memory",
                "explanation_cn": "原文明确提到 active retrieval。",
            }
        ]
        issues = validate_toefl_questions(q, "reading", src, expected_tags=["[Factual]"])
        bad_evidence = [i for i in issues if "EVIDENCE" in i["code"]]
        self.assertEqual(bad_evidence, [])

    def test_live_openai_compatible_and_track_gating(self) -> None:
        import os
        from unittest import mock
        import yaml
        import tempfile
        from engine.llm import call_llm_json as real_call_llm_json

        raw_base = yaml.safe_load((PROJECT_DIR / "brief.config.yaml").read_text(encoding="utf-8"))
        en_only_raw = dict(raw_base)
        en_only_raw["tracks"] = {
            **raw_base["tracks"],
            "english": {**raw_base["tracks"]["english"], "enabled": True, "preset": "ielts"},
            "japanese": {**raw_base["tracks"]["japanese"], "enabled": False},
        }
        en_only_raw["llm"] = {
            "provider": "openai_compatible",
            "model": "gpt-4o-mini",
            "base_url": "https://relay.example/v1",
            "api_key_env": "OPENAI_API_KEY",
            "timeout_seconds": 15,
        }

        seen_prompts: list[str] = []

        def fake_call_llm(_cfg, prompt: str, **_kw):
            seen_prompts.append(prompt)
            return None, ""

        with tempfile.TemporaryDirectory() as tmp:
            p_yaml = Path(tmp) / "en_oa.yaml"
            p_yaml.write_text(yaml.safe_dump(en_only_raw, allow_unicode=True), encoding="utf-8")
            cfg = load_config(PROJECT_DIR, config_path=p_yaml, env={"OPENAI_API_KEY": "sk-test-oa"})
            en_p = load_english_preset(PROJECT_DIR, cfg.english.preset)
            with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-oa"}), mock.patch(
                "engine.llm_adapter.call_llm_json", side_effect=fake_call_llm
            ):
                pack, _src = build_study_pack_for_config("2026-12-29", cfg, en_p, None)
            self.assertIsInstance(pack, dict)
            self.assertGreater(len(seen_prompts), 0)
            self.assertTrue(any("IELTS Academic" in pr for pr in seen_prompts))
            self.assertFalse(any("JLPT item writer" in pr for pr in seen_prompts))
            self.assertIsNotNone(real_call_llm_json)


if __name__ == "__main__":
    unittest.main()
