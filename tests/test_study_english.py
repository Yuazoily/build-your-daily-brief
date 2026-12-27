from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch


PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from digest_app.ai_study import (
    READING_REQUIRED_TAGS,
    TOEFL_LISTENING_SPECS,
    _build_japanese_prompt,
    _build_stage1_listening_prompt,
    _build_stage1_reading_prompt,
    _build_stage2_listening_quiz_prompt,
    _build_stage2_reading_quiz_prompt,
    _build_stage2_writing_prompt,
    _call_gemini_with_fallback,
    _coerce_quiz_candidates,
    _expected_reading_tags,
    _extract_valid_jp_builders,
    _extract_valid_jp_clozes,
    _infer_replay_indices_from_quote,
    _is_valid_phonetic_pair,
    _jp_dialogue_uses_unspoken_name,
    _normalize_en_sentence_builder,
    _normalize_en_translation,
    _normalize_ielts_listening,
    _normalize_japanese_pack,
    _normalize_reading_passage,
    _normalize_speaking_interview,
    _normalize_toefl_listening,
    _reading_passage_to_numbered_text,
    _ReadingOverlapIndex,
    _sanitize_listening_question_stem,
    _validate_and_repair_quiz,
    build_word_completion_drill,
    fallback_study_pack,
    generate_daily_study_pack,
    select_en_reading_task_type,
    select_en_writing_task_type,
    select_ielts_listening_part,
    select_toefl_listening_type,
    shuffle_mcq_batch_balanced,
    shuffle_mcq_options,
    validate_toefl_questions,
)
from digest_app.fallback_banks import _READING_PASSAGE_ACADEMIC_FALLBACK
from digest_app.llm_client import call_deepseek_json, call_gemini_json, call_gemini_with_fallback, call_llm_with_fallback
from digest_app.audio_gen import (
    ENGLISH_ACCENT_POOL,
    _mp3_duration_seconds,
    assign_ielts_voices,
    assign_toefl_voices,
    build_silent_mp3_frame,
    extract_jp_drill_texts,
    extract_mp3_frames,
    ielts_tts_rate,
    jp_drill_audio_filename,
    parse_mp3_frame_header,
    stage_english_ielts_audio,
    stage_english_toefl_audio,
    stage_japanese_audio,
    stage_primary_listening_audio,
    stage_speaking_interview_audio,
    stitch_ielts_mp3_segments,
    stitch_toefl_mp3_segments,
    toefl_tts_rate,
)
from digest_app.collector import classify_category, parse_feed
from digest_app.config import AppConfig
from digest_app.deploy import (
    _wrangler_env,
    cloudflare_auth_token_command,
    cloudflare_pages_command,
)
from digest_app.fallback_banks import (
    JAPANESE_WEEK_CURRICULUM,
    JP_ADJ_BANK,
    JP_VERB_BANK,
    _ENGLISH_FALLBACK_BANK,
    _JAPANESE_FALLBACK_BANK,
)
from digest_app.feed_utils import atom_link, child_text, descendant_text, parse_published
from digest_app.learning import (
    extract_article_body,
    extract_keywords,
    extract_transcript_from_html,
    fetch_learning_snapshot,
    fetch_live_site_meta,
    learning_history_items,
    parse_learning_feed,
    select_primary_listening_item,
)
from digest_app.local_site import _market_html, _news_html, _today_panel_html, load_app_script, write_local_site
from digest_app.market import (
    MACRO_SPECS,
    _parse_sina_lines,
    fetch_market_snapshot,
)
from digest_app.network import probe_target
from digest_app.storage import Storage
from digest_app.translation import (
    Translator,
    _split_translation,
    contains_chinese,
    curate_and_translate_articles_with_gemini,
    dedupe_articles_by_category,
    one_sentence_summary,
)
from digest_app.util import canonicalize_url, normalize_title


class StudyEnglishTests(unittest.TestCase):
    def test_ai_study_fallback_and_normalization(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            (temp_path / "config.json").write_text(
                json.dumps(
                    {
                        "sources": [{"name": "Test", "url": "https://example.com/rss"}],
                        "learning": {"ai_enabled": False, "japanese_level": "N5-starter"},
                    }
                ),
                encoding="utf-8",
            )
            config = AppConfig.load(temp_path)
            pack = generate_daily_study_pack(config, "2026-12-13", {})
            self.assertEqual(pack["source"], "fallback")
            self.assertEqual(pack["japanese_level"], "N5-starter")
            self.assertEqual(len(pack["listening_quiz"]), 4)
            self.assertEqual(pack["listening_blanks"], [])
            # 2026-12-13 is Sunday -> academic_passage (unified 4 questions)
            self.assertEqual(len(pack["reading_quiz"]), 4)
            self.assertEqual(len(pack["jp_phonetics"]), 3)
            self.assertEqual(len(pack["jp_translation"]), 2)

            corrupted = {
                "jp_dialogue": {
                    "title": "テスト",
                    "scene_cn": "测试",
                    "lines": [
                        {
                            "speaker": "A",
                            "jp_plain": "はい、どうぞ。パソコンですか。",
                            "segments": [
                                {"text": "はい、", "ruby": ""},
                                {"text": "多", "ruby": "どう"},
                                {"text": "ぞ。", "ruby": ""},
                                {"text": "pasokon", "ruby": ""},
                            ],
                            "cn": "好的，请。是电脑吗？",
                        },
                        {
                            "speaker": "B",
                            "jp_plain": "はい、そうです。",
                            "segments": [{"text": "はい、そうです。", "ruby": ""}],
                            "cn": "是的。",
                        },
                    ],
                }
            }
            normalized = _normalize_japanese_pack(corrupted, pack, "N5-starter")
            self.assertEqual(
                normalized["jp_dialogue"]["lines"][0]["segments"],
                [{"text": "はい、どうぞ。パソコンですか。", "ruby": ""}],
            )

    def test_toefl_listening_type_rotation_and_script_validation(self) -> None:
        # 2026-12-14 is Monday (weekday=0) -> Sunday 2026-12-20 covers all 7 weekday slots & all 4 formats
        parts = [
            select_toefl_listening_type(f"2026-12-{day:02d}")[0]
            for day in range(14, 21)
        ]
        self.assertEqual(
            parts,
            [
                "Academic Talk A",
                "Campus Announcement",
                "Academic Talk B",
                "Short Conversation",
                "Academic Talk C",
                "Choose a Response",
                "Academic Talk D",
            ],
        )
        formats = {select_toefl_listening_type(f"2026-12-{day:02d}")[1]["format"] for day in range(14, 21)}
        self.assertEqual(formats, {"lecture", "announcement", "dialogue", "choose_response"})
        # Legacy alias still resolves identically
        self.assertEqual(
            select_ielts_listening_part("2026-12-16"),
            select_toefl_listening_type("2026-12-16"),
        )
        self.assertIs(_normalize_ielts_listening, _normalize_toefl_listening)
        # Historical compatibility keys still exist in TOEFL_LISTENING_SPECS
        for legacy_key in ("Lecture A", "Lecture B", "Lecture C", "Conversation"):
            self.assertIn(legacy_key, TOEFL_LISTENING_SPECS)

        # Short / invalid script fails validation and triggers fallback
        short_script = {
            "title": "Too Short",
            "lines": [{"speaker": "A", "text": "Hello [laughs] there."}],
        }
        self.assertIsNone(_normalize_toefl_listening(short_script, "Conversation"))

        fb = fallback_study_pack("2026-12-16")
        self.assertEqual(fb["listening_blanks"], [])
        bad_quiz, bad_status = _validate_and_repair_quiz(
            AppConfig.load(PROJECT_DIR),
            "",
            "listening",
            [{"question": "Stale question?", "options": ["A", "B", "C", "D"], "answer_index": 0}] * 4,
            fb["listening_quiz"],
            "Short transcript.",
            "2026-12-16",
            line_count=1,
            max_retries=0,
        )
        self.assertEqual(bad_status, "degraded")
        self.assertEqual(bad_quiz, fb["listening_quiz"])

        # Valid script strips stage directions and speaker prefixes
        long_sentence = (
            "Welcome to my office hours where we can review your research proposal "
            "and finalize the methodology before Friday morning at nine o'clock."
        )
        valid_script = {
            "title": "Research Proposal Office Hours",
            "scenario_cn": "学生在答疑时间向教授咨询研究计划",
            "speakers": [
                {"id": "A", "role": "Professor", "gender": "female"},
                {"id": "B", "role": "Student", "gender": "male"},
            ],
            "lines": [
                {"speaker": "A", "text": f"Professor: [smiles] {long_sentence}"},
                {"speaker": "B", "text": f"(clears throat) {long_sentence}"},
                {"speaker": "A", "text": f"{long_sentence}"},
                {"speaker": "B", "text": f"{long_sentence}"},
                {"speaker": "A", "text": f"{long_sentence}"},
                {"speaker": "B", "text": f"{long_sentence}"},
            ],
            "summary_en": "A student discusses a research proposal with a professor.",
            "summary_cn": "学生与教授讨论研究计划。",
            "keywords": ["proposal", "methodology"],
        }
        norm_script = _normalize_toefl_listening(valid_script, "Conversation")
        self.assertIsNotNone(norm_script)
        for line in norm_script["lines"]:
            self.assertNotIn("[smiles]", line["text"])
            self.assertNotIn("(clears throat)", line["text"])
            self.assertFalse(line["text"].startswith("Professor:"))

        # Normal 2-3 short-sentence line (<= 55 words, each sentence <= 30 words) stays intact as 1 line;
        # overlong line (> 55 words) auto-splits into natural chunks while preserving abbreviations.
        two_short_line = "Hello everyone, welcome to today's lecture. Dr. Smith will examine urban transit at 2 p.m. today."
        overlong_line = " ".join([
            "We upgraded all study rooms on the second floor last month.",
            "Each room now has quiet booths and faster Wi-Fi for group projects.",
            "Booking opens online at eight every morning for registered students.",
            "Please remember to tap your student card at the front desk first.",
            "Staff members are available nearby if any equipment needs quick checking.",
        ])
        grouped_script = {
            "title": "Urban Transit Lecture",
            "speakers": [{"id": "A", "role": "Professor", "gender": "female"}],
            "lines": [
                {"speaker": "A", "text": two_short_line, "pause_after": "topic"},
                {"speaker": "A", "text": overlong_line, "pause_after": "normal"},
                {"speaker": "A", "text": overlong_line, "pause_after": "normal"},
            ],
        }
        grouped_norm = _normalize_toefl_listening(grouped_script, "Lecture A")
        self.assertIsNotNone(grouped_norm)
        # Line 0 stayed intact as 1 group with pause_after="topic"
        self.assertEqual(grouped_norm["lines"][0]["text"], two_short_line)
        self.assertEqual(grouped_norm["lines"][0]["pause_after"], "topic")
        # Overlong lines (> 55 words) split into >1 chunk, intermediate chunk gets "short"
        self.assertGreater(len(grouped_norm["lines"]), 3)
        self.assertEqual(grouped_norm["lines"][1]["pause_after"], "short")

    def test_build_english_prompt_uses_toefl_specs(self) -> None:
        # 2026-12-16 (Wednesday) -> Academic Discussion; 2026-12-17 (Thursday) -> Write an Email
        lq_prompt = _build_stage2_listening_quiz_prompt(
            "2026-12-16", "[L0] A: Hello.\n[L1] B: Hi.", 2, "A=Student, B=Advisor"
        )
        rq_prompt = _build_stage2_reading_quiz_prompt("2026-12-16", "Title", "[P1] Academic prose.")
        w_disc = _build_stage2_writing_prompt("2026-12-16", "Title", "[P1] Academic prose.")
        w_email = _build_stage2_writing_prompt("2026-12-17", "Title", "[P1] Notice body.")
        self.assertIn("Academic Discussion", w_disc)
        self.assertIn("Write an Email", w_email)
        for token in ("[Gist]", "[Detail]", "[Function]"):
            self.assertIn(token, lq_prompt)
        for token in ("[Factual]", "[Negative Factual]", "[Inference]", "[Vocabulary]"):
            self.assertIn(token, rq_prompt)
        for p in (lq_prompt, rq_prompt, w_disc, w_email):
            for forbidden in (
                "taken VERBATIM",
                "[T/F/NG]",
                "Section 1/4",
                "NO MORE THAN TWO WORDS AND/OR A NUMBER",
                "IELTS",
            ):
                self.assertNotIn(forbidden, p)

    def test_normalize_reading_quiz_enforces_four_options_no_tfng(self) -> None:
        for entry in _ENGLISH_FALLBACK_BANK:
            self.assertEqual(len(entry["listening_quiz"]), 4)
            self.assertEqual(len(entry["reading_quiz"]), 4)
            for rq in entry["reading_quiz"]:
                self.assertEqual(len(rq["options"]), 4)
                self.assertNotIn("[T/F/NG]", rq["question"])

        raw_tfng = [
            {"question": "Q1", "options": ["A", "B", "C", "D"], "answer_index": 0},
            {"question": "Q2", "options": ["A", "B", "C", "D"], "answer_index": 1},
            {"question": "[T/F/NG] Claim", "options": ["TRUE", "FALSE", "NOT GIVEN"], "answer_index": 0},
            {"question": "Q4", "options": ["A", "B", "C", "D"], "answer_index": 2},
        ]
        coerced = _coerce_quiz_candidates(raw_tfng, 4, quiz_kind="reading", filter_tfng=True)
        self.assertEqual(len(coerced), 3)
        for item in coerced:
            self.assertEqual(len(item["options"]), 4)
            self.assertNotIn("[T/F/NG]", item["question"])

    def test_shuffle_mcq_options_debiasing_and_position_protection(self) -> None:
        base_item = {
            "question": "[Detail] What reason does the speaker give?",
            "options": [
                "A. First distractor",
                "B) Correct paraphrase of the target detail",
                "C. Second distractor",
                "D. Third distractor",
            ],
            "answer_index": 1,
            "explanation_cn": "选 B，因为 Option B 与原文同义替换。",
        }
        counts = {"A": 0, "B": 0, "C": 0, "D": 0}
        for i in range(100):
            shuffled = shuffle_mcq_options(base_item, seed=f"run-{i}")
            idx = shuffled["answer_index"]
            letter = shuffled["answer_letter"]
            self.assertEqual(letter, chr(65 + idx))
            counts[letter] += 1
            # Answer text must stay strictly identical after shuffle
            self.assertEqual(shuffled["options"][idx], "Correct paraphrase of the target detail")
            # Old A./B) prefixes must be stripped
            for opt in shuffled["options"]:
                self.assertFalse(opt.startswith(("A.", "B)", "C.", "D.")))
            # Rewritten explanation must reference the new answer letter cleanly
            self.assertIn(f"选 {letter}", shuffled["explanation_cn"])
            self.assertIn(f"Option {letter}", shuffled["explanation_cn"])
        for letter, hits in counts.items():
            self.assertGreaterEqual(hits, 10, f"Letter {letter} underrepresented: {counts}")

        # Reproducibility with same seed
        self.assertEqual(
            shuffle_mcq_options(base_item, seed="fixed-42"),
            shuffle_mcq_options(base_item, seed="fixed-42"),
        )

        # Position-dependent option ("Both A and B" / "All of the above") must NOT shuffle
        pos_item = {
            "question": "[Factual] Which factors are mentioned?",
            "options": [
                "Solar panels",
                "Battery storage",
                "Both A and B",
                "Nuclear fission",
            ],
            "answer_index": 2,
            "explanation_cn": "Both A and B are discussed.",
        }
        with self.assertLogs("digest_app.ai_study", level="WARNING"):
            kept = shuffle_mcq_options(pos_item, seed="should-skip")
        self.assertEqual(kept["options"], pos_item["options"])
        self.assertEqual(kept["answer_index"], 2)
        self.assertEqual(kept["answer_letter"], "C")

    def test_validate_toefl_questions_grounding_and_retry_fallback(self) -> None:
        passage = (
            "Engineers deployed resilient sodium-ion batteries across cold rural towns. "
            "Field trials confirmed stable output through subzero nights."
        )
        invalid_reading = [
            {
                "question": "[factual] What did engineers deploy?",
                "options": ["Sodium-ion batteries", "Coal plants", "Gas turbines", "Tidal dams"],
                "answer_index": 0,
                "paragraph_ref": "P1",
                "evidence_quote": "Engineers deployed resilient sodium-ion batteries",
            },
            {
                "question": "[Factual] Duplicate factual question instead of Negative Factual?",
                "options": ["Alpha", "Beta", "Gamma", "Delta"],
                "answer_index": 1,
                "paragraph_ref": "P1",
                "evidence_quote": "Engineers deployed resilient sodium-ion batteries",
            },
            {
                "question": "[Inference] Why were trials held in rural towns?",
                "options": ["To test cold resilience", "For winter tourism", "To cut fiber cost", "For coal mining"],
                "answer_index": 0,
                "paragraph_ref": "P1",
                "evidence_quote": "Field trials confirmed stable output through subzero nights.",
            },
            {
                "question": '[Vocabulary] The word "ephemeral" is closest in meaning to',
                "options": ["brief", "heavy", "noisy", "empty"],
                "answer_index": 0,
                "target_word": "ephemeral",
                "paragraph_ref": "P1",
                "evidence_quote": "confirmed stable output through subzero nights",
            },
        ]
        issues = validate_toefl_questions(invalid_reading, quiz_kind="reading", source_text=passage)
        codes = {item["code"] for item in issues}
        self.assertIn("MISSING_QUESTION_TYPE", codes)
        self.assertIn("VOCAB_NOT_IN_SOURCE", codes)

        repaired_reading = [
            invalid_reading[0],
            {
                "question": "[Negative Factual] Which is NOT true of the field trials?",
                "options": ["Failed in winter", "Ran in rural towns", "Used sodium units", "Kept stable output"],
                "answer_index": 0,
                "paragraph_ref": "P1",
                "evidence_quote": "Field trials confirmed stable output through subzero nights.",
            },
            invalid_reading[2],
            {
                "question": '[Vocabulary] The word "resilient" in the passage is closest in meaning to',
                "options": ["durable", "fragile", "costly", "secret"],
                "answer_index": 0,
                "target_word": "resilient",
                "paragraph_ref": "P1",
                "evidence_quote": "Engineers deployed resilient sodium-ion batteries",
            },
        ]
        self.assertEqual(
            validate_toefl_questions(repaired_reading, quiz_kind="reading", source_text=passage),
            [],
        )

        # End-to-end 2-stage concurrent generation + targeted partial repair succeeds via mocked Gemini
        cfg = AppConfig.load(PROJECT_DIR)
        long_line = (
            "Today we examine how sodium battery packs behave under freezing campus microgrid loads "
            "and why electrolyte stability prevents sudden voltage drop overnight."
        )
        valid_script = {
            "part": "Lecture A",
            "title": "Cold Weather Batteries",
            "speakers": [{"id": "A", "role": "Professor", "gender": "female"}],
            "lines": [
                {"index": idx, "speaker": "A", "text": long_line, "pause_after": "normal"}
                for idx in range(6)
            ],
            "summary_en": "Battery stability in cold weather.",
            "summary_cn": "低温电池稳定性。",
            "keywords": ["resilient", "battery"],
        }
        valid_listening_quiz = [
            {
                "question": "[Gist] What is the talk mainly about?",
                "options": ["Cold battery loads", "Campus solar panels", "Fiber cable routes", "Diesel fuel prices"],
                "answer_index": 0,
                "evidence_quote": "sodium battery packs behave under freezing campus microgrid loads",
            },
            {
                "question": "[Detail] What prevents voltage drops?",
                "options": ["Electrolyte stability", "Extra roof insulation", "Copper transformers", "Manual voltage switches"],
                "answer_index": 0,
                "evidence_quote": "why electrolyte stability prevents sudden voltage drop overnight",
            },
            {
                "question": "[Function] Why mention overnight loads?",
                "options": ["Show subzero risk", "Compare daytime fees", "Schedule maintenance checks", "Test backup generators"],
                "answer_index": 0,
                "replay_line_indices": [1, 2],
                "evidence_quote": "electrolyte stability prevents sudden voltage drop overnight",
            },
            {
                "question": "[Attitude/Inference] How does the speaker view sodium packs?",
                "options": ["Analytically promising", "Completely impractical", "Budget prohibitive", "Overly dangerous"],
                "answer_index": 0,
                "replay_line_indices": [4],
                "evidence_quote": "Today we examine how sodium battery packs behave",
            },
        ]
        writing_ok = {
            "writing_blocks": fallback_study_pack("2026-12-17")["writing_blocks"],
            "en_translation": fallback_study_pack("2026-12-17")["en_translation"],
            "en_sentence_builder": fallback_study_pack("2026-12-17")["en_sentence_builder"],
        }
        reading_stage1_ok = {
            "reading_passage": fallback_study_pack("2026-12-19")["reading_passage"],
        }
        interview_ok = {
            "speaking_interview": fallback_study_pack("2026-12-19")["speaking_interview"],
        }
        jp_ok = {
            "jp_dialogue": fallback_study_pack("2026-12-17")["jp_dialogue"],
            "jp_phonetics": fallback_study_pack("2026-12-17")["jp_phonetics"],
            "jp_translation": fallback_study_pack("2026-12-17")["jp_translation"],
            "jp_builder": fallback_study_pack("2026-12-17")["jp_builder"],
        }
        calls: list[str] = []

        def fake_gemini(_cfg, _key, prompt, **_kwargs):
            calls.append(prompt)
            if "Repair ONLY the failing item" in prompt:
                return {
                    "repaired_items": [
                        {"index": 1, **repaired_reading[1]},
                        {"index": 3, **repaired_reading[3]},
                    ]
                }, "gemini-mock"
            if "audio script author" in prompt:
                return {"toefl_listening": valid_script}, "gemini-mock"
            if "Reading author" in prompt:
                return reading_stage1_ok, "gemini-mock"
            if "Numbered Audio Transcript" in prompt:
                return {"listening_quiz": valid_listening_quiz, "listening_collocations": []}, "gemini-mock"
            if "Two Daily Texts" in prompt or "Numbered Passage" in prompt:
                return {"reading_quiz": invalid_reading}, "gemini-mock"
            if "Writing coach" in prompt:
                return writing_ok, "gemini-mock"
            if "Take an Interview" in prompt:
                return interview_ok, "gemini-mock"
            if "Japanese coach" in prompt:
                return jp_ok, "gemini-mock"
            if "JLPT item writer" in prompt:
                return {}, "gemini-mock"
            raise AssertionError(f"Unexpected prompt: {prompt[:120]}")

        with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key", "DEEPSEEK_API_KEY": ""}, clear=False), patch(
            "digest_app.ai_study._call_gemini_with_fallback", side_effect=fake_gemini
        ), patch("digest_app.ai_study._reading_passage_to_numbered_text", return_value=passage), patch(
            "digest_app.ai_study._expected_reading_tags",
            return_value=("[Factual]", "[Negative Factual]", "[Inference]", "[Vocabulary]"),
        ), patch(
            "digest_app.ai_study._expected_listening_tags",
            return_value=("[Gist]", "[Detail]", "[Function]", "[Attitude/Inference]"),
        ):
            pack = generate_daily_study_pack(
                cfg,
                "2026-12-19",
                {"reading": {"title": "Grid Batteries", "summary": passage}},
            )
        # 2 Stage-1 (listening + reading) + 6 Stage-2 concurrent (incl. f_jp_vr) + 1 partial reading repair = 9 calls
        self.assertEqual(len(calls), 9)
        self.assertEqual(pack["validation_status"], "ok")
        repair_calls = [p for p in calls if "Repair ONLY the failing item" in p]
        self.assertEqual(len(repair_calls), 1)
        self.assertIn("VOCAB_NOT_IN_SOURCE", repair_calls[0])
        self.assertIn("[1, 3]", repair_calls[0])

        # Persistent failure after 2 retries triggers degraded fallback safely
        def always_bad_reading(_cfg, _key, prompt, **_kwargs):
            calls.append(prompt)
            if "Repair ONLY the failing item" in prompt:
                return {"repaired_items": [{"index": 1, **invalid_reading[1]}, {"index": 3, **invalid_reading[3]}]}, "gemini-mock"
            if "audio script author" in prompt:
                return {"toefl_listening": valid_script}, "gemini-mock"
            if "Reading author" in prompt:
                return reading_stage1_ok, "gemini-mock"
            if "Numbered Audio Transcript" in prompt:
                return {"listening_quiz": valid_listening_quiz, "listening_collocations": []}, "gemini-mock"
            if "Two Daily Texts" in prompt or "Numbered Passage" in prompt:
                return {"reading_quiz": invalid_reading}, "gemini-mock"
            if "Writing coach" in prompt:
                return writing_ok, "gemini-mock"
            if "Take an Interview" in prompt:
                return interview_ok, "gemini-mock"
            if "Japanese coach" in prompt:
                return jp_ok, "gemini-mock"
            return {"reading_quiz": invalid_reading}, "gemini-mock"

        calls.clear()
        with self.assertLogs("digest_app.ai_study", level="WARNING"), patch.dict(
            "os.environ", {"GEMINI_API_KEY": "test-key", "DEEPSEEK_API_KEY": ""}, clear=False
        ), patch("digest_app.ai_study._call_gemini_with_fallback", side_effect=always_bad_reading), patch(
            "digest_app.ai_study._reading_passage_to_numbered_text", return_value=passage
        ), patch(
            "digest_app.ai_study._expected_reading_tags",
            return_value=("[Factual]", "[Negative Factual]", "[Inference]", "[Vocabulary]"),
        ), patch(
            "digest_app.ai_study._expected_listening_tags",
            return_value=("[Gist]", "[Detail]", "[Function]", "[Attitude/Inference]"),
        ):
            degraded_pack = generate_daily_study_pack(
                cfg,
                "2026-12-19",
                {"reading": {"title": "Grid Batteries", "summary": passage}},
            )
        self.assertEqual(degraded_pack["validation_status"], "degraded")
        # 2 Stage-1 + 6 Stage-2 (incl. f_jp_vr) + 2 reading repair retries = 10 calls total
        self.assertEqual(len(calls), 10)

    def test_reading_rotation_tfng_and_writing_alignment(self) -> None:
        # Verify TOEFL academic_passage unified 4-question 4-option normalization & fallback (no T/F/NG)
        fb = fallback_study_pack("2026-12-16", "N5-starter")["reading_quiz"]
        self.assertEqual(len(fb), 4)
        for q in fb:
            self.assertEqual(len(q["options"]), 4)
            self.assertNotIn("[T/F/NG]", q["question"])
        raw_rq = [
            {"question": "[Factual] Q1", "options": ["A", "B", "C", "D"], "answer_index": 1},
            {"question": "[Negative Factual] Q2", "options": ["A", "B", "C", "D"], "answer_index": 2},
            {"question": "[Inference] Q3", "options": ["A", "B", "C", "D"], "answer_index": 0},
            {"question": "[Vocabulary] Q4", "options": ["A", "B", "C", "D"], "answer_index": 3},
        ]
        coerced_rq = _coerce_quiz_candidates(raw_rq, 4, quiz_kind="reading", filter_tfng=True)
        self.assertEqual(len(coerced_rq), 4)
        self.assertEqual(len(coerced_rq[2]["options"]), 4)
        self.assertEqual(coerced_rq[3]["answer_index"], 3)
        self.assertEqual(len(_coerce_quiz_candidates(raw_rq[:2], 4, quiz_kind="reading", filter_tfng=True)), 2)

        # Verify Academic Discussion writing orientation via active stage-2 prompt builder
        cleaned = (
            "Modern software systems rely on clear boundaries between data and logic. "
            "Modular repositories experience fewer merge conflicts."
        )
        reading_item = {
            "title": "Sample Research",
            "source": "The Conversation",
            "summary": "Short summary",
            "full_text": cleaned,
        }
        p_writing = _build_stage2_writing_prompt("2026-12-14", "Sample Research", f"[P1] {cleaned}")
        self.assertIn("Academic Discussion", p_writing)

        # Verify 2026 short reading replaces 700-word box in reading tab & extensive reading moves to extensive tab
        with tempfile.TemporaryDirectory() as temp_dir:
            snap = {
                "reading": reading_item,
                "reading_options": [
                    reading_item,
                    {"title": "Extensive Read 2", "source": "ScienceDaily", "url": "https://www.sciencedaily.com/a", "summary_en": "Science summary"},
                ],
                "listening_options": [],
            }
            html = write_local_site(Path(temp_dir), "site", "2026-12-16", [], None, snap).read_text(encoding="utf-8")
            self.assertIn('id="reading-passage-box"', html)
            self.assertNotIn('class="reading-article-box"', html)
            self.assertNotIn('<details class="reveal-box reading-fulltext-box"', html)
            read_start = html.index('data-subtab-panel="english" data-subtab-key="reading"')
            listen_start = html.index('data-subtab-panel="english" data-subtab-key="listen"')
            ext_start = html.index('data-subtab-panel="english" data-subtab-key="extensive"')
            self.assertIn("扩展泛读推荐", html[ext_start:])
            self.assertNotIn("扩展泛读推荐", html[read_start:listen_start])
            self.assertIn("托福阅读自测", html)
            self.assertNotIn("T/F/NG", html)
            css = (PROJECT_DIR / "digest_app" / "web_assets" / "style.css").read_text(encoding="utf-8")
            self.assertNotIn("max-height: 460px", css)

    def test_psychometric_validation_new_error_codes_and_indices(self) -> None:
        passage = (
            "[P1] Urban planners tested porous pavement blocks along flooded transit corridors "
            "and observed rapid stormwater absorption during monsoon peaks.\n\n"
            "[P2] Sensor logs proved maintenance costs fell once sediment traps were installed."
        )
        reading_quiz = [
            {
                "question": "[Factual] Why did planners install porous blocks?",
                # LENGTH_BIAS: correct answer has 12 words vs distractors 2 words each
                "options": [
                    "To encourage rapid stormwater absorption during severe urban monsoon weather events today",
                    "Stop traffic",
                    "Paint roads",
                    "Build bridges",
                ],
                "answer_index": 0,
                "paragraph_ref": "P1",
                "evidence_quote": "observed rapid stormwater absorption during monsoon peaks",
            },
            {
                "question": "[Negative Factual] Which is NOT supported?",
                # ABSOLUTE_WORD_LEAK: >=2 distractors use extreme giveaway terms
                "options": [
                    "Roads were repaved hourly",
                    "Traps always cut sediment completely",
                    "Floods never reached platforms",
                    "Costs changed over time",
                ],
                "answer_index": 0,
                "paragraph_ref": "P2",
                # MISSING_EVIDENCE_QUOTE
            },
            {
                "question": "[Inference] What helped lower costs?",
                "options": ["Sediment traps", "Extra buses", "Higher fares", "Shorter routes"],
                "answer_index": 0,
                "paragraph_ref": "P2",
                "evidence_quote": "maintenance costs fell once sediment traps were installed",
            },
            {
                "question": '[Vocabulary] The word "rapid" is closest in meaning to',
                # VOCAB_OPTION_MISMATCH: option >5 words for single-word target
                "options": [
                    "moving forward at an unusually fast pace today",
                    "slow",
                    "steady",
                    "noisy",
                ],
                "answer_index": 0,
                "target_word": "rapid",
                "paragraph_ref": "P1",
                "evidence_quote": "observed rapid stormwater absorption during monsoon peaks",
            },
        ]
        issues = validate_toefl_questions(reading_quiz, quiz_kind="reading", source_text=passage)
        by_code = {item["code"]: item["index"] for item in issues}
        self.assertEqual(by_code.get("LENGTH_BIAS"), 0)
        self.assertEqual(by_code.get("MISSING_EVIDENCE_QUOTE"), 1)
        self.assertEqual(by_code.get("ABSOLUTE_WORD_LEAK"), 1)
        self.assertEqual(by_code.get("VOCAB_OPTION_MISMATCH"), 3)

        listening_quiz = [
            {
                "question": "[Gist] Main idea?",
                "options": ["Storm drains", "Bus routes", "Bridge cables", "Bike lanes"],
                "answer_index": 0,
                "evidence_quote": "porous pavement blocks along flooded transit corridors",
            },
            {
                "question": "[Detail] What lowered cost?",
                "options": ["Sediment traps", "Solar lamps", "Steel rails", "Paint coats"],
                "answer_index": 0,
                "evidence_quote": "maintenance costs fell once sediment traps were installed",
            },
            {
                "question": "[Function] Why mention monsoon peaks?",
                "options": ["Show stress test", "Promote travel", "Warn drivers", "Explain taxes"],
                "answer_index": 0,
                "replay_line_indices": [9],  # INVALID_REPLAY_INDICES when line_count=3
                "evidence_quote": "observed rapid stormwater absorption during monsoon peaks",
            },
            {
                "question": "[Attitude/Inference] Speaker view?",
                "options": ["Supportive", "Doubtful", "Hostile", "Indifferent"],
                "answer_index": 0,
                "replay_line_indices": [1],
                "evidence_quote": "maintenance costs fell once sediment traps were installed",
            },
        ]
        l_issues = validate_toefl_questions(
            listening_quiz, quiz_kind="listening", source_text=passage, line_count=3
        )
        self.assertTrue(
            any(i["code"] == "INVALID_REPLAY_INDICES" and i["index"] == 2 for i in l_issues)
        )

    def test_partial_repair_preserves_valid_items_and_partial_fallback(self) -> None:
        cfg = AppConfig.load(PROJECT_DIR)
        passage = (
            "[P1] Astronomers mapped faint methane plumes near icy moons using infrared arrays.\n\n"
            "[P2] Calibration eliminated stray thermal noise from the telescope mirrors."
        )
        fb = fallback_study_pack("2026-12-17", "N5-starter")["reading_quiz"]
        raw_quiz = [
            {
                "question": "[Factual] Unique valid item zero?",
                "options": ["Infrared arrays", "Radio dishes", "Sonar probes", "Optical prisms"],
                "answer_index": 0,
                "paragraph_ref": "P1",
                "evidence_quote": "mapped faint methane plumes near icy moons using infrared arrays",
            },
            {
                "question": "[Negative Factual] Broken missing quote item one?",
                "options": ["Solar flares", "Methane plumes", "Thermal noise", "Icy moons"],
                "answer_index": 0,
                "paragraph_ref": "P1",
            },
            {
                "question": "[Inference] Unique valid item two?",
                "options": ["Mirror calibration helped", "Mirrors cracked", "Methane boiled", "Arrays froze"],
                "answer_index": 0,
                "paragraph_ref": "P2",
                "evidence_quote": "Calibration eliminated stray thermal noise from the telescope mirrors",
            },
            {
                "question": '[Vocabulary] The word "faint" is closest in meaning to',
                "options": ["weak", "loud", "dense", "bright"],
                "answer_index": 0,
                "target_word": "faint",
                "paragraph_ref": "P1",
                "evidence_quote": "mapped faint methane plumes near icy moons",
            },
        ]

        # Partial repair: only index 1 should be requested and replaced; 0, 2, 3 remain untouched
        repaired_q1 = {
            "index": 1,
            "question": "[Negative Factual] Which was NOT measured on icy moons?",
            "options": ["Liquid magma", "Methane plumes", "Infrared signals", "Mirror heat"],
            "answer_index": 0,
            "paragraph_ref": "P1",
            "evidence_quote": "mapped faint methane plumes near icy moons using infrared arrays",
        }
        with patch(
            "digest_app.ai_study._call_gemini_with_fallback",
            return_value=({"repaired_items": [repaired_q1]}, "gemini-mock"),
        ) as mock_call:
            repaired, status = _validate_and_repair_quiz(
                cfg,
                "fake-key",
                "reading",
                raw_quiz,
                fb,
                passage,
                "2026-12-17",
            )
        self.assertEqual(status, "ok")
        self.assertEqual(mock_call.call_count, 1)
        self.assertIn("[1]", mock_call.call_args.args[2])
        self.assertIn("Unique valid item zero", repaired[0]["question"])
        self.assertIn("Which was NOT measured", repaired[1]["question"])
        self.assertIn("Unique valid item two", repaired[2]["question"])

        # Persistent failure on index 1 replaces ONLY index 1 with fallback[1] and preserves 0, 2, 3
        with self.assertLogs("digest_app.ai_study", level="WARNING"), patch(
            "digest_app.ai_study._call_gemini_with_fallback",
            return_value=(None, "failed"),
        ):
            degraded, d_status = _validate_and_repair_quiz(
                cfg,
                "fake-key",
                "reading",
                raw_quiz,
                fb,
                passage,
                "2026-12-17",
            )
        self.assertEqual(d_status, "degraded")
        self.assertIn("Unique valid item zero", degraded[0]["question"])
        self.assertIn("Unique valid item two", degraded[2]["question"])
        self.assertEqual(degraded[1]["question"], fb[1]["question"])

    def test_number_reading_paragraphs_replay_timing_and_discussion_ui(self) -> None:
        numbered = _reading_passage_to_numbered_text(
            {
                "task_type": "academic_passage",
                "paragraphs": ["First paragraph text.", "Second paragraph text.", "[P3] Already tagged."],
            }
        )
        self.assertIn("[P1] First paragraph text.", numbered)
        self.assertIn("[P2] Second paragraph text.", numbered)
        self.assertIn("[P3] Already tagged.", numbered)
        self.assertNotIn("[P3] [P3]", numbered)

        v2_frame = bytes((0xFF, 0xF3, 0x64, 0xC0)) + b"\x33" * (144 - 4)

        class _FakeCommunicate:
            def __init__(self, text: str, voice: str, rate: str = "+0%") -> None:
                pass

            async def save(self, out_path: str) -> None:
                Path(out_path).write_bytes(v2_frame * 45)

        pack = fallback_study_pack("2026-12-17", "N5-starter")
        pack["toefl_listening"] = {
            "part": "Lecture A",
            "part_label": "学术讲座（Lecture）",
            "title": "Urban Heat Mitigation",
            "scenario_cn": "城市热岛讨论",
            "speakers": [{"id": "A", "role": "Professor", "gender": "female", "accent_cn": "美音"}],
            "lines": [
                {"index": 0, "speaker": "A", "text": "Good morning everyone, today we look at urban heat islands.", "pause_after": "normal"},
                {"index": 1, "speaker": "A", "text": "Reflective roofs cut peak afternoon temperatures sharply.", "pause_after": "short"},
                {"index": 2, "speaker": "A", "text": "Wait, actually shaded street canopies matter just as much.", "pause_after": "normal"},
            ],
            "summary_en": "Urban heat mitigation.",
            "summary_cn": "城市热岛缓解。",
            "keywords": ["heat", "canopies"],
        }
        pack["listening_quiz"][2]["replay_line_indices"] = [1, 2]
        pack["reading_quiz"][0]["paragraph_ref"] = "P2"
        pack["en_translation"]["professor_question_en"] = "Should cities fund green roofs before street trees?"
        pack["en_translation"]["student_posts"] = [
            {"name": "Maya", "stance_en": "Street trees cool sidewalks faster at lower cost."},
            {"name": "Liam", "stance_en": "Reflective roofs work immediately on dense blocks."},
        ]

        fake_mod = type("EdgeTtsMod", (), {"Communicate": _FakeCommunicate})
        with tempfile.TemporaryDirectory() as td, patch.dict(
            "sys.modules", {"edge_tts": fake_mod}
        ):
            proj = Path(td)
            out_dir = proj / "site"
            updated, primary_item = stage_english_toefl_audio(out_dir, pack, "2026-12-17")
            self.assertIsNotNone(primary_item)
            self.assertEqual(primary_item["local_audio_path"], "audio/today.mp3")
            q2 = updated["listening_quiz"][2]
            self.assertIn("replay_start_sec", q2)
            self.assertIn("replay_end_sec", q2)
            self.assertGreater(q2["replay_end_sec"], q2["replay_start_sec"])

            snap = {
                "listening": primary_item,
                "listening_options": [primary_item],
                "reading": {
                    "title": "Urban Cooling",
                    "source": "MIT News",
                    "full_text": "Paragraph one discusses roofs.\n\nParagraph two focuses on shade canopies.",
                },
                "reading_options": [],
            }
            html = write_local_site(
                proj, "site", "2026-12-17", [], None, snap, study_pack=updated
            ).read_text(encoding="utf-8")
            self.assertIn("定位: P2", html)
            self.assertIn("quiz-item-audio", html)
            self.assertIn("audio/listening_q1.mp3", html)
            self.assertIn("展开本题原文", html)
            self.assertIn('data-replay-start="', html)
            self.assertIn("Should cities fund green roofs before street trees?", html)
            self.assertIn("Maya", html)
            self.assertIn("Liam", html)

    def test_question_type_auto_prefix_rotated_reading_and_replay_quote_fallback(self) -> None:
        passage = (
            "[P1] Botanists noticed alpine mosses retained moisture through harsh winds.\n\n"
            "[P2] Leaf ridges channeled dew droplets straight toward central rhizoids."
        )
        # Model omits [Tag] in 'question' but provides 'question_type' -> coerced cleanly with prefix
        items_no_prefix = [
            {
                "question_type": "[Factual]",
                "question": "What did alpine mosses retain through harsh winds?",
                "options": ["Ambient moisture", "Volcanic gravel", "Solar heat", "Pine resin"],
                "answer_index": 0,
                "paragraph_ref": "P1",
                "evidence_quote": "alpine mosses retained moisture through harsh winds",
            },
            {
                "question_type": "[Negative Factual]",
                "question": "Which is NOT true of the leaf ridges?",
                "options": ["Blocked all dew", "Channeled droplets", "Fed rhizoids", "Aided hydration"],
                "answer_index": 0,
                "paragraph_ref": "P2",
                "evidence_quote": "Leaf ridges channeled dew droplets straight toward central rhizoids",
            },
            {
                "question_type": "[Rhetorical Purpose]",
                "question": "Why does the author mention leaf ridges?",
                "options": ["Explain water collection", "Describe petal color", "Compare root depth", "Critique soil erosion"],
                "answer_index": 0,
                "paragraph_ref": "P2",
                "evidence_quote": "Leaf ridges channeled dew droplets straight toward central rhizoids",
            },
            {
                "question_type": "[Vocabulary]",
                "question": 'The word "harsh" is closest in meaning to',
                "options": ["severe", "gentle", "silent", "brief"],
                "answer_index": 0,
                "target_word": "harsh",
                "paragraph_ref": "P1",
                "evidence_quote": "retained moisture through harsh winds",
            },
        ]
        coerced = _coerce_quiz_candidates(items_no_prefix, 4, quiz_kind="reading", filter_tfng=True)
        self.assertTrue(coerced[0]["question"].startswith("[Factual] "))
        self.assertTrue(coerced[2]["question"].startswith("[Rhetorical Purpose] "))
        self.assertEqual(
            validate_toefl_questions(
                coerced,
                quiz_kind="reading",
                source_text=passage,
                expected_tags=("[Factual]", "[Negative Factual]", "[Rhetorical Purpose]", "[Vocabulary]"),
            ),
            [],
        )

        # Replay index recovery: 1-based shift AND out-of-bounds fallback via evidence_quote
        script_lines = [
            "Welcome to marine acoustics lab today.",
            "Whale clicks bounce off deep thermocline layers cleanly.",
            "Actually, surface vessels create background masking noise near harbors.",
        ]
        inferred = _infer_replay_indices_from_quote("surface vessels create background masking noise", script_lines)
        self.assertEqual(inferred, [2])

        l_raw = [
            {
                "question_type": "[Gist]",
                "question": "Main topic of lab talk?",
                "options": ["Marine acoustics", "Arctic glaciers", "Coral bleaching", "Ship welding"],
                "answer_index": 0,
                "evidence_quote": "Welcome to marine acoustics lab today",
            },
            {
                "question_type": "[Detail]",
                "question": "Where do whale clicks bounce?",
                "options": ["Deep thermocline layers", "Sandy coastal reefs", "Submarine steel hulls", "Surface ice floes"],
                "answer_index": 0,
                "evidence_quote": "Whale clicks bounce off deep thermocline layers cleanly",
            },
            {
                "question_type": "[Function]",
                "question": "Why mention harbor vessels?",
                "options": ["Illustrate noise masking", "Promote harbor cruises", "Train radar pilots", "Measure tide height"],
                "answer_index": 0,
                # Out-of-bounds line index [99] -> stripped -> inferred cleanly from evidence_quote ([2])!
                "replay_line_indices": [99],
                "evidence_quote": "surface vessels create background masking noise near harbors",
            },
            {
                "question_type": "[Attitude/Inference]",
                "question": "What does speaker imply about harbor noise?",
                "options": ["Complicates acoustic tracking", "Eliminates whale clicks", "Helps sonar range", "Ends deep currents"],
                "answer_index": 0,
                # 1-based [2, 3] with line_count=3 -> shifts cleanly to [1, 2]!
                "replay_line_indices": [2, 3],
                "evidence_quote": "background masking noise near harbors",
            },
        ]
        l_coerced = _coerce_quiz_candidates(
            l_raw, 4, quiz_kind="listening", line_count=3, script_lines=script_lines
        )
        self.assertEqual(l_coerced[2]["replay_line_indices"], [2])
        self.assertEqual(l_coerced[3]["replay_line_indices"], [1, 2])
        self.assertEqual(
            validate_toefl_questions(
                l_coerced, quiz_kind="listening", source_text="\n".join(script_lines), line_count=3
            ),
            [],
        )

    def test_en_translation_prompt_constraints_and_professor_prefix_sanitization(self) -> None:
        s2_prompt = _build_stage2_writing_prompt("2026-12-17", "Title: AI Labs", "[P1] Some reading.")
        self.assertIn("30–55 个中文字", s2_prompt)
        self.assertIn("22–42 English words", s2_prompt)
        self.assertIn("严禁复述教授提问", s2_prompt)

        fb_en = fallback_study_pack("2026-12-17", "N5-starter")["en_translation"]

        # Leading "教授提问：……？" should be stripped cleanly while preserving student stance
        stripped = _normalize_en_translation(
            {
                "topic": "Campus Laptops",
                "cn_prompt": "教授提问：大学课堂是否应禁用笔记本电脑？虽然平板很方便，但适度限制课堂用电脑能减少学生分心。",
                "reference_en": "Although laptops are convenient for note-taking, limiting classroom screen use helps students stay focused.",
                "hints": ["restrict", "distraction"],
                "lego_blocks": ["Although A, B helps C."],
                "pitfalls_cn": ["注意主谓一致"],
            },
            fb_en,
        )
        self.assertEqual(
            stripped["cn_prompt"],
            "虽然平板很方便，但适度限制课堂用电脑能减少学生分心。",
        )

        # Other variants (题目要求 / 讨论题目) stripped cleanly; no-tail falls back safely to original
        kept_only_prof = _normalize_en_translation(
            {
                "topic": "Campus Cafeteria",
                "cn_prompt": "教授提问：学校食堂是否应该延长夜间营业时间。",
                "reference_en": "Extending dining hall hours helps night-shift lab students eat well.",
            },
            fb_en,
        )
        self.assertEqual(
            kept_only_prof["cn_prompt"],
            "教授提问：学校食堂是否应该延长夜间营业时间。",
        )

        # Clean 1-2 sentence student prompt remains completely untouched
        normal_prompt = "虽然早期投入较高，但开放科研数据最终会加速校园实验室的整体突破。"
        untouched = _normalize_en_translation(
            {
                "topic": "Open Science",
                "cn_prompt": normal_prompt,
                "reference_en": "Although initial costs remain high, sharing research data accelerates campus breakthroughs.",
            },
            fb_en,
        )
        self.assertEqual(untouched["cn_prompt"], normal_prompt)

    def test_2026_toefl_listening_formats_word_completion_writing_and_rendering(self) -> None:
        # 1) Listening 2026 formats: Campus Announcement (~110 words) and Choose a Response (~65 words, 4 lines)
        ann_script = {
            "title": "Campus Library & Lab Notices",
            "speakers": [{"id": "A", "role": "Announcer", "gender": "female"}],
            "lines": [
                {"speaker": "A", "text": "Attention students, the main engineering library will close two hours early this Wednesday evening because crews are upgrading electrical panels on the third floor.", "pause_after": "normal"},
                {"speaker": "A", "text": "Quiet study carrels on the lower level will remain open until midnight, and all overdue reserve book fines are automatically waived for twenty-four hours.", "pause_after": "topic"},
                {"speaker": "A", "text": "Second campus reminder: all undergraduate robotics lab members must upload their updated electrical safety quiz certificates before five o'clock this Friday afternoon.", "pause_after": "normal"},
                {"speaker": "A", "text": "Anyone missing verification by that deadline will have campus card badge access to the prototyping workshop temporarily paused starting next Monday morning.", "pause_after": "normal"},
            ],
        }
        norm_ann = _normalize_toefl_listening(ann_script, "Campus Announcement")
        self.assertIsNotNone(norm_ann)
        self.assertEqual(norm_ann["part"], "Campus Announcement")
        self.assertEqual(len(norm_ann["speakers"]), 1)

        choose_script = {
            "title": "Campus Everyday Responses",
            "speakers": [
                {"id": "A", "role": "Student", "gender": "female"},
                {"id": "B", "role": "Advisor", "gender": "male"},
            ],
            "lines": [
                {"speaker": "A", "text": "Could you remind me which floor the chemistry tutoring center moved to this semester?", "pause_after": "topic"},
                {"speaker": "B", "text": "My laptop charger stopped working right before our afternoon data visualization lab session.", "pause_after": "topic"},
                {"speaker": "A", "text": "Why don't we test our code modules separately before merging them tonight?", "pause_after": "topic"},
                {"speaker": "B", "text": "Would you mind glancing at my internship cover letter after class wraps up?", "pause_after": "topic"},
            ],
        }
        norm_choose = _normalize_toefl_listening(choose_script, "Choose a Response")
        self.assertIsNotNone(norm_choose)
        self.assertEqual(len(norm_choose["lines"]), 4)
        self.assertEqual(
            validate_toefl_questions(
                [
                    {
                        "question_type": "[Choose a Response]",
                        "question": "[Choose a Response] Choose the most natural response to the speaker.",
                        "options": ["It moved to room 302.", "I prefer morning tea.", "The bus left early.", "Math exams are easy."],
                        "answer_index": 0,
                        "replay_line_indices": [0],
                        "evidence_quote": "which floor the chemistry tutoring center moved to this semester",
                    },
                    {
                        "question_type": "[Choose a Response]",
                        "question": "[Choose a Response] Choose the most natural response to the speaker.",
                        "options": ["Borrow a spare from the desk.", "Print five copies now.", "Take the north staircase.", "Meet outside the gym."],
                        "answer_index": 0,
                        "replay_line_indices": [1],
                        "evidence_quote": "laptop charger stopped working right before our afternoon",
                    },
                    {
                        "question_type": "[Choose a Response]",
                        "question": "[Choose a Response] Choose the most natural response to the speaker.",
                        "options": ["Sounds smart, let's do that.", "The café closes at five.", "Bring a warmer coat.", "Library seats are free."],
                        "answer_index": 0,
                        "replay_line_indices": [2],
                        "evidence_quote": "test our code modules separately before merging them tonight",
                    },
                    {
                        "question_type": "[Choose a Response]",
                        "question": "[Choose a Response] Choose the most natural response to the speaker.",
                        "options": ["Sure, happy to take a look.", "Chemistry class starts tomorrow.", "Tickets cost ten dollars.", "Try restarting your phone."],
                        "answer_index": 0,
                        "replay_line_indices": [3],
                        "evidence_quote": "glancing at my internship cover letter after class wraps up",
                    },
                ],
                quiz_kind="listening",
                source_text="\n".join(l["text"] for l in norm_choose["lines"]),
                line_count=len(norm_choose["lines"]),
                expected_tags=("[Choose a Response]",) * 4,
            ),
            [],
        )

        # 2) Complete the Words deterministic generator
        sample_passage = (
            "Engineers at coastal observatories monitor shifting ocean currents during summer storms. "
            "Accurate satellite sensors record subtle temperature anomalies across broad tropical basins without manual calibration delays. "
            "Regional forecasters combine thermal measurements with barometer readings to warn fragile harbor communities ahead of dangerous flooding. "
            "Automated buoys also transmit salinity profiles and wave height estimates directly to emergency dispatch centers throughout overnight coastal patrols."
        )
        cw = build_word_completion_drill(sample_passage, "2026-12-17", target_count=10)
        self.assertGreaterEqual(cw["total_blanks"], 6)
        self.assertLessEqual(cw["total_blanks"], 10)
        blanks = [seg for seg in cw["segments"] if seg["type"] == "blank"]
        # Anchor first sentence must remain untouched inside leading text segment
        self.assertIn("Engineers at coastal observatories monitor shifting ocean currents", cw["segments"][0]["text"])
        for b in blanks:
            self.assertEqual(b["prefix"] + b["answer"], b["full_word"])
            self.assertTrue(b["full_word"].islower() and b["full_word"].isalpha())
            self.assertGreaterEqual(len(b["prefix"]), 3)
            self.assertGreaterEqual(len(b["full_word"]), 5)
        cw_fb = build_word_completion_drill("", "2026-12-17", target_count=10)
        self.assertEqual(cw_fb["total_blanks"], 10)
        for seg in cw_fb["segments"]:
            if seg["type"] == "blank":
                self.assertGreaterEqual(len(seg["prefix"]), 3)
                self.assertEqual(seg["prefix"] + seg["answer"], seg["full_word"])

        # 3) Writing task_type weekly rotation (Mon=academic_discussion, Tue=write_email) & en_sentence_builder
        self.assertEqual(select_en_writing_task_type("2026-12-14"), "academic_discussion")
        self.assertEqual(select_en_writing_task_type("2026-12-15"), "write_email")
        self.assertEqual(select_en_writing_task_type("2026-12-16"), "academic_discussion")
        self.assertEqual(select_en_writing_task_type("2026-12-17"), "write_email")
        tue_pack = fallback_study_pack("2026-12-15")
        self.assertEqual(tue_pack["en_translation"]["task_type"], "write_email")
        self.assertIn("email_scenario", tue_pack["en_translation"])
        self.assertEqual(len(tue_pack["en_sentence_builder"]), 5)
        sb = _normalize_en_sentence_builder(
            [
                {
                    "context_cn": "询问作业提交方式",
                    "prompt_en": "Should we upload our code via Git?",
                    "chunks": ["Yes,", "please", "push", "your", "commits", "before", "midnight"],
                    "answer": "Yes, please push your commits before midnight.",
                    "explanation_cn": "please 后接动词原形。",
                }
            ],
            tue_pack["en_sentence_builder"],
            seed="2026-12-15",
        )
        self.assertEqual(len(sb), 5)
        # Shuffled chunks order must never match original sentence word sequence verbatim
        self.assertNotEqual(
            " ".join(sb[0]["chunks"]).rstrip("."),
            "Yes, please push your commits before midnight",
        )

        # 4) Full static HTML rendering preserves 5 tabs + P1..Pn jump + adds 4 new 2026 widgets + JP cheat sheet
        tue_pack["toefl_listening"] = {
            **norm_ann,
            "lines": [
                {**line, "start_sec": float(i * 3), "end_sec": float(i * 3 + 2.8)}
                for i, line in enumerate(norm_ann["lines"])
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            snap = {
                "reading": {
                    "title": "Ocean Observation",
                    "source": "MIT News",
                    "full_text": sample_passage + "\n\nSecond paragraph mentions tidal gauges.",
                },
                "reading_options": [],
                "listening_options": [],
            }
            html = write_local_site(
                Path(td), "site", "2026-12-15", [], None, snap, study_pack=tue_pack
            ).read_text(encoding="utf-8")
        for expected_marker in (
            "Complete the Words",
            "Build a Sentence",
            "en-repeat-drawer",
            "jp-cheat-sheet",
            "en-email-scenario",
            'data-para-index="1"',
            'id="panel-today"',
            'id="panel-review"',
            'id="panel-english"',
            'id="panel-japanese"',
            'id="panel-news"',
        ):
            self.assertIn(expected_marker, html)

    def test_decoupled_en_translation_skeletons_and_grounded_vocab_hints(self) -> None:
        fb_en = fallback_study_pack("2026-12-16", "N5-starter")["en_translation"]

        # 1) _normalize_en_translation strips ungrounded reading jargon & preserves grounded hints
        norm = _normalize_en_translation(
            {
                "task_type": "academic_discussion",
                "topic": "Peer Code Review",
                "cn_prompt": "虽然自动化检查很快，但同学之间互审代码更能暴露隐藏的逻辑漏洞并提升可读性。",
                "reference_en": (
                    "Although automated linters run fast, peer code reviews expose hidden logic flaws "
                    "and noticeably improve long-term readability."
                ),
                "vocab_hints": [
                    "annualized run rate — 年化营收运行率",  # unrelated business jargon -> drop!
                    "camera control — 相机控制",            # unrelated article noun -> drop!
                    {"en": "automated linters", "cn": "自动化代码检查器"},  # grounded dict -> keep!
                    "logic flaw — 逻辑漏洞",               # matches plural 'flaws' via stem -> keep!
                ],
                "skeleton_patterns": [
                    "[复用积木] Although [X] run fast, [Y] expose [issue] and improve [benefit].",
                    "Between [option A] and [option B], students gain more from [Y].",
                ],
            },
            fb_en,
        )
        self.assertEqual(
            norm["vocab_hints"],
            ["automated linters — 自动化代码检查器", "logic flaw — 逻辑漏洞"],
        )
        self.assertEqual(norm["hints"], norm["vocab_hints"])
        # Phantom 'Between ...' skeleton not present in reference_en must be dropped cleanly
        self.assertEqual(len(norm["skeleton_patterns"]), 1)
        self.assertTrue(all("[复用积木]" not in s for s in norm["skeleton_patterns"]))

        # When every supplied hint is ungrounded, extract words directly from reference_en (no jargon leaked)
        all_bad = _normalize_en_translation(
            {
                "topic": "Campus Study Rooms",
                "cn_prompt": "图书馆安静区应该保留纸质座位，这能减少设备噪音。",
                "reference_en": "Quiet zones inside the library reduce distracting noise during evening study.",
                "vocab_hints": ["annualized run rate", "camera control"],
                "skeleton_patterns": ["[Subject] reduces [issue] during [time]."],
            },
            fb_en,
        )
        self.assertNotIn("annualized run rate", " ".join(all_bad["vocab_hints"]))
        self.assertNotIn("camera control", " ".join(all_bad["vocab_hints"]))
        self.assertTrue(all_bad["vocab_hints"])
        for h in all_bad["vocab_hints"]:
            self.assertIn(h.lower(), all_bad["reference_en"].lower())

        # 2) write_local_site Step 1/2 uses en_translation.skeleton_patterns cleanly without writing_blocks bleed
        pack = fallback_study_pack("2026-12-16", "N5-starter")
        pack["writing_blocks"] = [
            {
                "pattern": "According to the CEO's annualized run rate forecast, ... ",
                "meaning_cn": "精读商业句型",
                "example": "Example reading sentence.",
            }
        ]
        pack["en_translation"] = {
            **norm,
            "professor_question_en": "Should intro CS classes require weekly peer code reviews?",
        }
        with tempfile.TemporaryDirectory() as td:
            html = write_local_site(
                Path(td), "site", "2026-12-16", [], None, {"reading_options": [], "listening_options": []}, study_pack=pack
            ).read_text(encoding="utf-8")
        # Step 1/2 warmup section only renders skeleton_patterns, not reading writing_blocks jargon
        warmup_start = html.index('id="en-step-warmup"')
        warmup_end = html.index('id="en-step-blind"')
        warmup_html = html[warmup_start:warmup_end]
        self.assertIn("expose [issue] and improve [benefit]", warmup_html)
        self.assertNotIn("annualized run rate", warmup_html)
        self.assertNotIn("[复用积木]", warmup_html)
        # Reading tab still displays top-level writing_blocks intact
        self.assertIn("According to the CEO&#x27;s annualized run rate forecast", html[:warmup_start])

        # 3) Standard hints/lego_blocks field names support 2-3 skeletons and stem-variant grounding,
        # and AI study prompts do not require en_translation to reuse writing_blocks
        legacy_norm = _normalize_en_translation(
            {
                "topic": "Organizing Thoughts",
                "cn_prompt": "手写笔记有助于在没有干扰的情况下理清思路。",
                "reference_en": "Handwriting notes helps students in organizing thoughts without distractions.",
                "hints": [
                    "annualized run rate — 年化营收",
                    "organize thoughts — 理清思路 (mind map)",
                    "without distractions — 无干扰",
                ],
                "lego_blocks": [
                    "Handwriting notes helps [sb] in [doing sth]",
                    "without [noun]",
                    "organize [thoughts]",
                ],
            },
            fb_en,
        )
        self.assertEqual(
            legacy_norm["hints"],
            ["organize thoughts — 理清思路 (mind map)", "without distractions — 无干扰"],
        )
        self.assertEqual(len(legacy_norm["lego_blocks"]), 3)

        s2_prompt = _build_stage2_writing_prompt("2026-12-16", "Title: Tech News", "[P1] Annualized run rate.")
        self.assertNotIn("[复用积木]", s2_prompt)
        self.assertNotIn("reusing >= 1 pattern from writing_blocks", s2_prompt)
        self.assertIn("NEVER borrow reading passage jargon or writing_blocks narratives", s2_prompt)
        self.assertIn("DECOUPLED from writing_blocks", s2_prompt)

    def test_toefl_2026_all_tasks_reading_rotation_builder_distractor_repeat_sort_and_interview(self) -> None:
        # 1) Reading task rotation: Mon/Wed/Fri/Sun = academic_passage (180-230w, 4 Qs), Tue/Thu/Sat = daily_life (2 texts, 4 Qs)
        self.assertEqual(select_en_reading_task_type("2026-12-14"), "academic_passage")  # Mon
        self.assertEqual(select_en_reading_task_type("2026-12-15"), "daily_life")        # Tue
        self.assertEqual(select_en_reading_task_type("2026-12-16"), "academic_passage")  # Wed
        self.assertEqual(select_en_reading_task_type("2026-12-17"), "daily_life")        # Thu

        acad_pack = fallback_study_pack("2026-12-16", "N5-starter")
        rp_acad = acad_pack["reading_passage"]
        self.assertEqual(rp_acad["task_type"], "academic_passage")
        self.assertGreaterEqual(len(rp_acad["paragraphs"]), 2)
        acad_wc = sum(len(p.split()) for p in rp_acad["paragraphs"])
        self.assertGreaterEqual(acad_wc, 180)
        self.assertLessEqual(acad_wc, 230)
        self.assertEqual(len(acad_pack["reading_quiz"]), 4)

        daily_pack = fallback_study_pack("2026-12-17", "N5-starter")
        rp_daily = daily_pack["reading_passage"]
        self.assertEqual(rp_daily["task_type"], "daily_life")
        self.assertEqual(len(rp_daily["texts"]), 2)
        for txt in rp_daily["texts"]:
            wc = len(txt["body"].split())
            self.assertGreaterEqual(wc, 50)
            self.assertLessEqual(wc, 130)
        self.assertEqual(len(daily_pack["reading_quiz"]), 4)
        self.assertEqual(daily_pack["reading_word_completion"]["total_blanks"], 10)

        # Normalization rejects wrong type or out-of-range word counts cleanly
        self.assertEqual(
            _normalize_reading_passage({"task_type": "academic_passage", "paragraphs": ["Too short."]}, rp_acad)["title"],
            rp_acad["title"],
        )

        # 2) Complete the Words alternate-word rule: anchor sentence untouched, 10 blanks, len>=6 preferred (min 5 fallback), min 3-char prefix
        sample_cw_para = (
            "Engineers at NASA labs monitor shifting coastal storms during summer seasons. "
            "Accurate thermal sensors record subtle ocean anomalies across broad tropical basins without manual calibration delays. "
            "Regional forecasters combine satellite measurements with barometer readings to warn fragile harbor towns ahead of dangerous coastal flooding. "
            "Automated marine stations also transmit reliable salinity profiles and tidal wave estimates directly toward emergency dispatch centers throughout overnight patrols."
        )
        cw = build_word_completion_drill(sample_cw_para, "2026-12-16", target_count=10)
        self.assertEqual(cw["total_blanks"], 10)
        self.assertIn("Engineers at NASA labs monitor shifting coastal storms", cw["segments"][0]["text"])
        for seg in cw["segments"]:
            if seg["type"] == "blank":
                self.assertEqual(seg["prefix"] + seg["answer"], seg["full_word"])
                self.assertGreaterEqual(len(seg["prefix"]), 3)
                self.assertGreaterEqual(len(seg["full_word"]), 6)
                self.assertTrue(seg["full_word"].islower() and seg["full_word"].isalpha())

        # When len>=6 words in sentences 2+ are < 10, Pass 3 falls back to len==5 while STILL enforcing len(prefix)>=3
        short_words_para = (
            "Campus library staff organize evening study workshops for first-year students each semester. "
            "Small study teams write clean notes, check basic logic, solve short tasks, build solid tools, "
            "share clear ideas, track daily goals, test simple ideas, learn quick rules, train focus habits, "
            "avoid noisy rooms, enjoy quiet desks, and finish early drafts before night closes. "
            "Steady classroom practice helps every student improve."
        )
        cw_short = build_word_completion_drill(short_words_para, "2026-12-16", target_count=10)
        self.assertEqual(cw_short["total_blanks"], 10)
        for seg in cw_short["segments"]:
            if seg["type"] == "blank":
                self.assertGreaterEqual(len(seg["prefix"]), 3)
                self.assertGreaterEqual(len(seg["full_word"]), 5)
                self.assertEqual(seg["prefix"] + seg["answer"], seg["full_word"])

        # Reading Stage-1 and Stage-2 prompts enforce Upper Module paraphrase + keyword-reusing logical distractors
        s1_acad = _build_stage1_reading_prompt("2026-12-16", {"title": "Grid Storage", "summary": "Sodium cells."})
        s1_daily = _build_stage1_reading_prompt("2026-12-17", {"title": "Lab Schedule", "summary": "Room changes."})
        self.assertIn("Upper Module B2+", s1_acad)
        self.assertIn("implicit condition or cross-sentence constraint", s1_daily)
        for d in ("2026-12-16", "2026-12-17"):
            rq_prompt = _build_stage2_reading_quiz_prompt(d, "Header", "[P1] Sample text.")
            self.assertIn("NO VERBATIM COPYING", rq_prompt)
            self.assertIn("NEVER copy more than 4 consecutive content words", rq_prompt)
            self.assertIn("HIGH-FIDELITY DISTRACTORS", rq_prompt)
            self.assertIn("reuse real keywords", rq_prompt)
            self.assertIn("reversed causality", rq_prompt)

        # 3) Build a Sentence: fixed_prefix/fixed_suffix + distractor in chunks & NOT in answer + legacy compatibility
        sb_items = _normalize_en_sentence_builder(
            [
                {
                    "context_en": "Did you find out when the report is due?",
                    "context_cn": "询问截止时间",
                    "fixed_prefix": "We asked",
                    "fixed_suffix": "Friday.",
                    "punctuation": ".",
                    "chunks": ["whether", "the", "report", "is", "due", "on", "did"],
                    "distractor": "did",
                    "answer": "We asked whether the report is due on Friday.",
                    "explanation_cn": "宾语从句陈述语序。",
                },
                {
                    "context_cn": "旧版无干扰词兼容",
                    "prompt_en": "Ready to submit?",
                    "chunks": ["We", "are", "ready", "now"],
                    "answer": "We are ready now.",
                    "explanation_cn": "主系表结构。",
                },
            ],
            daily_pack["en_sentence_builder"],
            seed="2026-12-17",
        )
        self.assertEqual(sb_items[0]["distractor"], "did")
        self.assertIn("did", sb_items[0]["chunks"])
        self.assertNotIn("did", sb_items[0]["answer"].lower().split())
        self.assertEqual(sb_items[0]["fixed_prefix"], "We asked")
        self.assertEqual(sb_items[0]["fixed_suffix"], "Friday.")
        self.assertEqual(sb_items[1]["distractor"], "")

        # 4) Listen & Repeat strictly sorted ascending by word count + Take an Interview 4 questions & TTS staging
        daily_pack["toefl_listening"] = {
            "part": "Academic Talk A",
            "part_label": "微型学术讲座",
            "title": "Memory Consolidation",
            "scenario_cn": "记忆巩固",
            "speakers": [{"id": "A", "role": "Professor", "gender": "female", "accent_cn": "英音"}],
            "lines": [
                {"index": 0, "speaker": "A", "text": "Brief retrieval sessions build remarkably durable recall across cumulative science and engineering courses.", "start_sec": 0.0, "end_sec": 4.0},
                {"index": 1, "speaker": "A", "text": "Memory needs active recall every single day.", "start_sec": 4.2, "end_sec": 6.5},
                {"index": 2, "speaker": "A", "text": "Short self tests beat passive rereading in classroom studies.", "start_sec": 6.7, "end_sec": 9.8},
            ],
        }
        self.assertEqual(len(daily_pack["speaking_interview"]["questions"]), 4)
        norm_iv = _normalize_speaking_interview(None, daily_pack["speaking_interview"])
        self.assertEqual(len(norm_iv["questions"]), 4)

        v2_frame = bytes((0xFF, 0xF3, 0x64, 0xC0)) + b"\x33" * (144 - 4)
        iv_calls: list[str] = []

        class _FakeIvComm:
            def __init__(self, text: str, voice: str, rate: str = "+0%") -> None:
                iv_calls.append(text)

            async def save(self, out_path: str) -> None:
                Path(out_path).write_bytes(v2_frame * 25)

        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            fake_mod = type("EdgeTtsMod", (), {"Communicate": _FakeIvComm})
            with patch.dict("sys.modules", {"edge_tts": fake_mod}):
                staged_iv = stage_speaking_interview_audio(proj / "site", daily_pack, "2026-12-17")
            self.assertEqual(len(iv_calls), 11)  # 4 interview prompts + 7 standalone Listen & Repeat sentences
            for idx in range(1, 5):
                self.assertTrue((proj / "site" / "audio" / f"interview_{idx}.mp3").exists())
                self.assertEqual(staged_iv["speaking_interview"]["questions"][idx - 1]["audio_path"], f"audio/interview_{idx}.mp3")
            for idx in range(1, 8):
                self.assertTrue((proj / "site" / "audio" / f"repeat_{idx}.mp3").exists())
                self.assertEqual(staged_iv["speaking_repeat"][idx - 1]["audio_path"], f"audio/repeat_{idx}.mp3")

            snap = {
                "reading_options": [{"title": "Ext Read", "url": "https://example.com/r", "source": "MIT News", "summary_en": "Summary"}],
                "listening_options": [],
            }
            html = write_local_site(proj, "site", "2026-12-17", [], None, snap, study_pack=staged_iv).read_text(encoding="utf-8")

        # Verify Listen & Repeat order is ascending by word count: 7w -> 9w -> 13w
        import re
        wcs = [int(m) for m in re.findall(r'data-repeat-wc="(\d+)"', html)]
        self.assertEqual(wcs, sorted(wcs))
        self.assertIn('data-repeat-timer="0"', html)
        self.assertIn('id="en-interview-drawer"', html)
        self.assertIn('data-interview-timer="0"', html)
        self.assertIn('audio/interview_1.mp3', html)
        self.assertIn('data-en-distractor="', html)
        self.assertIn('builder-fixed-prefix', html)
        # Extensive reading is in extensive subtab, NOT reading subtab
        read_pos = html.index('data-subtab-panel="english" data-subtab-key="reading"')
        listen_pos = html.index('data-subtab-panel="english" data-subtab-key="listen"')
        ext_pos = html.index('data-subtab-panel="english" data-subtab-key="extensive"')
        self.assertIn("扩展泛读推荐", html[ext_pos:])
        self.assertNotIn("扩展泛读推荐", html[read_pos:listen_pos])
        self.assertNotIn('class="reading-article-box"', html)

        # 5) Listening quiz normalization strips leaked line numbers from stems & prompt enforces role/gender alignment
        leaked_lq = [
            {
                "question_type": "[Detail]",
                "question": "What does the student's response in line 10 suggest?",
                "options": ["Option A", "Option B", "Option C", "Option D"],
                "answer_index": 0,
                "explanation_cn": "【考点定位】L10 提到；【同义替换】...",
                "evidence_quote": "sample quote",
            },
            {
                "question_type": "[Function]",
                "question": "Why does the clerk speak at lines 8-13?",
                "options": ["Option A", "Option B", "Option C", "Option D"],
                "answer_index": 1,
                "explanation_cn": "【考点定位】L8-L13；...",
                "evidence_quote": "sample quote two",
            },
        ]
        sanitized_lq = _coerce_quiz_candidates(leaked_lq, 4, quiz_kind="listening")
        self.assertEqual(sanitized_lq[0]["question"], "[Detail] What does the student's response suggest?")
        self.assertEqual(sanitized_lq[1]["question"], "[Function] Why does the clerk speak?")
        self.assertIn("L10", sanitized_lq[0]["explanation_cn"])

        lq_prompt = _build_stage2_listening_quiz_prompt(
            "2026-12-17", "[L0] (Student): Hi", 1, speaker_info="A=Student (male), B=Advisor (female)"
        )
        self.assertIn("NO LINE NUMBER LEAKS IN QUESTION STEMS", lq_prompt)
        self.assertIn("SPEAKER ROLES & GENDER CONSISTENCY", lq_prompt)
        self.assertIn("A=Student (male), B=Advisor (female)", lq_prompt)

    def test_optimization_regressions_fallback_word_completion_letters_and_cboe(self) -> None:
        from dataclasses import replace

        from digest_app.ai_study import _STAGE2_LISTENING_QUIZ_SCHEMA, _rewrite_explanation_letters
        from digest_app.fallback_banks import _EN_SENTENCE_BUILDER_FALLBACK
        from digest_app import market as market_mod

        # 1. All 6 _EN_SENTENCE_BUILDER_FALLBACK entries validate cleanly (incl. whiteboard item)
        self.assertEqual(len(_EN_SENTENCE_BUILDER_FALLBACK), 6)
        for idx in range(len(_EN_SENTENCE_BUILDER_FALLBACK)):
            entry = _EN_SENTENCE_BUILDER_FALLBACK[idx]
            norm = _normalize_en_sentence_builder([entry], _EN_SENTENCE_BUILDER_FALLBACK, seed=f"s-{idx}")
            self.assertEqual(norm[0]["answer"], entry["answer"])
        self.assertEqual(
            _EN_SENTENCE_BUILDER_FALLBACK[1]["answer"],
            "We booked a quiet room that has a whiteboard.",
        )
        self.assertEqual(
            _READING_PASSAGE_ACADEMIC_FALLBACK[1]["reading_quiz"][1]["paragraph_ref"],
            "P3",
        )

        # 2. build_word_completion_drill preserves hyphens and trailing apostrophes
        reading_sample = (
            "University research teams regularly publish detailed laboratory protocols before starting long field studies across regional stations. "
            "Modern labs maintain read-only logs for complete transparency, versioned archival tracking, and reproducible experimental records. "
            "Students' careful observations across multiple semesters dramatically improve statistical reliability, "
            "strengthen collaborative documentation habits, and prevent costly measurement errors during annual accreditation reviews "
            "conducted by independent faculty committees throughout the entire academic year in every participating department."
        )
        drill = build_word_completion_drill(reading_sample, "2026-12-20", reading_text="")
        reconstructed = "".join(
            seg["text"] if seg["type"] == "text" else seg["full_word"]
            for seg in drill["segments"]
        )
        self.assertGreaterEqual(drill["total_blanks"], 1)
        self.assertEqual(drill["title_cn"], "Complete the Words（补全单词）")
        self.assertNotIn("2026 新制", drill["title_cn"])
        self.assertIn("read-only", reconstructed)
        self.assertIn("Students'", reconstructed)

        # 3. _rewrite_explanation_letters handles slash-delimited lists like B/C/D
        rewritten = _rewrite_explanation_letters(
            "A正确，B/C/D均不符合原文。",
            {"A": "C", "B": "A", "C": "D", "D": "B"},
        )
        self.assertEqual(rewritten, "C正确，A/B/D均不符合原文。")

        # 4. Macro snapshot handles total network outage cleanly without raising
        cfg_m = AppConfig.load(PROJECT_DIR)
        with patch("digest_app.market._fetch_bytes", side_effect=urllib.error.URLError("offline")):
            snap_err = market_mod.fetch_market_snapshot(cfg_m)
        self.assertEqual(len(snap_err["macro"]), 4)
        self.assertTrue(all(v["price"] is None for v in snap_err["macro"].values()))

        # 5. generate_daily_study_pack skips Stage 2 listening quiz LLM call when Stage 1 listening fails
        cfg = replace(
            AppConfig.load(PROJECT_DIR),
            learning_ai_enabled=True,
            learning_toefl_listening_enabled=True,
        )
        recorded_schemas: list[object] = []

        def fake_invoke(*args, **kwargs):
            recorded_schemas.append(kwargs.get("response_schema"))
            return None, None

        with (
            patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}, clear=False),
            patch("digest_app.ai_study._invoke_gemini", side_effect=fake_invoke),
        ):
            pack = generate_daily_study_pack(
                cfg,
                "2026-12-20",
                {"listening": {"title": "Sample", "summary_en": "Test."}},
            )
        self.assertIsInstance(pack, dict)
        self.assertEqual(len(recorded_schemas), 7)
        self.assertNotIn(_STAGE2_LISTENING_QUIZ_SCHEMA, recorded_schemas)

    def test_toefl_2026_product_upgrade_repeat_adaptive_dashboard_and_exam_ui(self) -> None:
        from dataclasses import replace

        from digest_app.ai_study import (
            _build_stage2_interview_prompt,
            _build_stage2_reading_quiz_prompt,
            _normalize_speaking_repeat,
        )
        from digest_app.fallback_banks import _SPEAKING_REPEAT_FALLBACK_BANK

        # 1. Standalone speaking_repeat fallback bank: 4 sets x 7 ascending sentences
        self.assertEqual(len(_SPEAKING_REPEAT_FALLBACK_BANK), 4)
        for items in _SPEAKING_REPEAT_FALLBACK_BANK:
            norm = _normalize_speaking_repeat([], items)
            self.assertEqual(len(norm), 7)
            wcs = [row["wc"] for row in norm]
            self.assertEqual(wcs, sorted(wcs))

        # 2. Adaptive prompt focus injects weak_tags and red_words when supplied
        wp = {"wrong_tags": ["[Inference]", "[Negative Factual]"], "red_words": ["architecture"]}
        rd_prompt = _build_stage2_reading_quiz_prompt("2026-12-20", "Header", "[P1] Body", weak_profile=wp)
        sp_prompt = _build_stage2_interview_prompt("2026-12-20", "Campus", weak_profile=wp)
        self.assertIn("ADAPTIVE FOCUS", rd_prompt)
        self.assertIn("[Inference]", rd_prompt)
        self.assertIn("architecture", sp_prompt)

        # 3. stage_speaking_interview_audio stages repeat_1..7.mp3 alongside interview_1..4.mp3
        import types

        class _FakeCommunicate:
            def __init__(self, text: str, voice: str, rate: str = "+0%"):
                self.text = text
                self.voice = voice
                self.rate = rate

            async def save(self, path: str) -> None:
                v2_frame = bytes((0xFF, 0xF3, 0x64, 0xC0)) + b"\x33" * (144 - 4)
                Path(path).write_bytes(v2_frame * 25)

        fake_edge = types.SimpleNamespace(Communicate=_FakeCommunicate)
        pack = fallback_study_pack("2026-12-20", "N5-starter", japanese_week=1)
        pack["toefl_listening"] = {
            "part": "Choose a Response",
            "lines": [
                {"speaker": "A", "text": "Could you share your notes?", "start_sec": 0.0, "end_sec": 2.0},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            with patch.dict(sys.modules, {"edge_tts": fake_edge}):
                staged = stage_speaking_interview_audio(proj, pack, "2026-12-20")
            self.assertTrue((proj / "audio" / "repeat_1.mp3").exists())
            self.assertTrue((proj / "audio" / "repeat_7.mp3").exists())
            self.assertEqual(staged["speaking_repeat"][0]["audio_path"], "audio/repeat_1.mp3")

            # 4. local_site renders dashboard, exam mode toggle, dual writing essay pane, and clean Choose a Response
            html = write_local_site(proj, "site", "2026-12-20", [], None, None, study_pack=staged).read_text(encoding="utf-8")
            self.assertIn('id="toefl-profile-card"', html)
            self.assertIn('id="en-exam-mode-toggle"', html)
            self.assertIn('id="en-writing-essay-pane"', html)
            self.assertIn('id="grade-en-essay-btn"', html)
            self.assertIn('id="en-read-timer-bar"', html)
            self.assertIn('id="cw-timer-bar"', html)
            self.assertIn("听句选答（4 题语用反应）", html)
            self.assertIn("data-q-tag=", html)
            self.assertIn("data-repeat-audio-src=\"audio/repeat_1.mp3\"", html)

            # 5. generate_daily_study_pack accepts weak_profile and attaches speaking_repeat
            cfg = replace(
                AppConfig.load(PROJECT_DIR),
                learning_ai_enabled=True,
                learning_toefl_listening_enabled=False,
            )
            with (
                patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}, clear=False),
                patch("digest_app.ai_study._invoke_gemini", return_value=(None, None)),
            ):
                gen_pack = generate_daily_study_pack(cfg, "2026-12-20", None, weak_profile=wp)
            self.assertEqual(len(gen_pack.get("speaking_repeat") or []), 7)

    def test_build_a_sentence_no_pre_answer_cn_non_leaking_qa_and_prompt_guard(self) -> None:
        from collections import Counter

        from digest_app.ai_study import (
            _build_stage2_writing_prompt,
            _has_builder_context_leak,
            _normalize_builder_tokens,
        )
        from digest_app.fallback_banks import _EN_SENTENCE_BUILDER_FALLBACK

        # 1. All fallback entries must be non-leaking Q&A pairs with a real distractor in chunks & NOT in answer
        self.assertGreaterEqual(len(_EN_SENTENCE_BUILDER_FALLBACK), 5)
        for idx, entry in enumerate(_EN_SENTENCE_BUILDER_FALLBACK):
            self.assertFalse(
                _has_builder_context_leak(entry["context_en"], entry["answer"]),
                f"fallback[{idx}] leaked >=3 consecutive content words from answer into context_en",
            )
            distractor = str(entry.get("distractor", "")).strip()
            self.assertTrue(distractor, f"fallback[{idx}] missing distractor")
            chunks_low = [str(c).strip().lower() for c in entry["chunks"]]
            self.assertIn(distractor.lower(), chunks_low, f"fallback[{idx}] distractor not in chunks")
            ans_toks = Counter(_normalize_builder_tokens(entry["answer"]))
            prefix_toks = Counter(_normalize_builder_tokens(entry.get("fixed_prefix", "")))
            suffix_toks = Counter(_normalize_builder_tokens(entry.get("fixed_suffix", "")))
            core_toks = ans_toks - prefix_toks - suffix_toks
            remaining = list(chunks_low)
            remaining.remove(distractor.lower())
            self.assertEqual(
                Counter(_normalize_builder_tokens(" ".join(remaining))),
                core_toks,
                f"fallback[{idx}] chunks minus distractor must match answer core tokens",
            )
            norm = _normalize_en_sentence_builder([entry], _EN_SENTENCE_BUILDER_FALLBACK, seed=f"clean-{idx}")
            self.assertEqual(norm[0]["answer"], entry["answer"])

        # 2. Leaky AI item is rejected and replaced with clean fallback; legacy items stay compatible
        leaky_item = {
            "context_en": "Could you tell me when the new lab will open?",
            "fixed_prefix": "We asked",
            "fixed_suffix": "open.",
            "punctuation": ".",
            "chunks": ["when", "the", "new", "lab", "would", "will"],
            "distractor": "will",
            "answer": "We asked when the new lab would open.",
            "explanation_cn": "间接引语时态呼应。",
        }
        self.assertTrue(_has_builder_context_leak(leaky_item["context_en"], leaky_item["answer"]))
        filtered = _normalize_en_sentence_builder(
            [
                leaky_item,
                {
                    "prompt_en": "Ready to submit?",
                    "chunks": ["We", "are", "ready", "now"],
                    "answer": "We are ready now.",
                    "explanation_cn": "旧版无干扰词/无固定前缀兼容。",
                },
            ],
            _EN_SENTENCE_BUILDER_FALLBACK,
            seed="leak-check",
        )
        self.assertEqual(filtered[0]["answer"], "We are ready now.")
        self.assertEqual(filtered[0]["distractor"], "")
        self.assertEqual(filtered[0]["fixed_prefix"], "")
        self.assertEqual(filtered[0]["context_cn"], "")
        self.assertEqual(len(filtered), 5)
        for row in filtered:
            self.assertFalse(_has_builder_context_leak(row["context_en"], row["answer"]))

        # 3. Stage-2 writing prompt enforces natural Q&A, anti-leak, and authentic distractor rules
        wr_prompt = _build_stage2_writing_prompt("2026-12-21", "Header", "Body")
        self.assertIn("NATURAL Q&A PAIR", wr_prompt)
        self.assertIn("ZERO CLAUSE/WORD-ORDER LEAKAGE", wr_prompt)
        self.assertIn("AUTHENTIC GRAMMAR DISTRACTOR", wr_prompt)
        self.assertIn("3 or more consecutive content words", wr_prompt)

        # 4. Rendered HTML must NOT leak context_cn anywhere before answering
        secret_cn = "SECRET_PRE_ANSWER_CN_HINT_123"
        pack = fallback_study_pack("2026-12-21", "N5-starter", japanese_week=1)
        pack["en_sentence_builder"][0]["context_cn"] = secret_cn
        pack["en_sentence_builder"][0]["explanation_cn"] = "POST_ANSWER_EXPLANATION_456"
        with tempfile.TemporaryDirectory() as tmp:
            html = write_local_site(
                Path(tmp), "site", "2026-12-21", [], None, None, study_pack=pack
            ).read_text(encoding="utf-8")
        section_start = html.index('id="en-sentence-builder-section"')
        section_end = html.index("</section>", section_start)
        builder_html = html[section_start:section_end]
        self.assertNotIn(secret_cn, builder_html)
        self.assertIn(pack["en_sentence_builder"][0]["context_en"], builder_html)
        self.assertIn(pack["en_sentence_builder"][0]["fixed_prefix"], builder_html)
        self.assertIn(pack["en_sentence_builder"][0]["fixed_suffix"], builder_html)
        self.assertIn("POST_ANSWER_EXPLANATION_456", builder_html)
        self.assertIn('data-en-builder-feedback="0" hidden', builder_html)

    def test_explanation_letter_remapping_listening_q4_and_false_positives(self) -> None:
        from digest_app.ai_study import (
            _rewrite_explanation_letters,
            shuffle_mcq_options,
        )

        # 1) Exact live Listening Q4 scenario: old A/B/C distractors, old D correct -> new B correct, D/C/A distractors
        old_to_new = {"A": "D", "B": "C", "C": "A", "D": "B"}
        live_exp = (
            "【考点定位】L4 规定截止时间为1月7日；L6 说明错过者可参加1月9日的补修场次并缴费15美元。"
            "【同义替换】\"A make-up session ... fifteen-dollar fee\" → 选项D；"
            "【干扰项排除】A 与L7相反，还需携带学生证；B 原文的15美元与补修场次绑定；C 原文未提及更换授课教师。"
        )
        remapped = _rewrite_explanation_letters(live_exp, old_to_new)
        self.assertIn("选项B；", remapped)
        self.assertIn("【干扰项排除】D 与L7相反", remapped)
        self.assertIn("；C 原文的15美元", remapped)
        self.assertIn("；A 原文未提及更换授课教师", remapped)
        # New correct answer B must NOT appear in the distractor section
        distractor_part = remapped.split("【干扰项排除】", 1)[1]
        self.assertNotIn("B ", distractor_part)
        # English indefinite article "A make-up" must remain untouched
        self.assertIn('"A make-up session', remapped)

        # 2) All common Chinese/English enumeration & labelled formats (single-pass, no cascading swaps)
        mixed = (
            "排除A / B / C；列表A/B/C；顿号A、B、C；逗号A, B, C；"
            "并列A 和 B；选项A；选项 B；A项；B 项；选A；干扰项C；"
            "A: wrong; B：错；(A)；（C）；Option A；Choice B。"
            "\nA. 第一条；B. 第二条。"
        )
        out = _rewrite_explanation_letters(mixed, old_to_new)
        self.assertIn("排除A / C / D；", out)
        self.assertIn("列表A/C/D；", out)
        self.assertIn("顿号A、C、D；", out)
        self.assertIn("逗号A, C, D；", out)
        self.assertIn("并列D 和 C；", out)
        self.assertIn("选项D；", out)
        self.assertIn("选项 C；", out)
        self.assertIn("D项；", out)
        self.assertIn("C 项；", out)
        self.assertIn("选D；", out)
        self.assertIn("干扰项A；", out)
        self.assertIn("D: wrong;", out)
        self.assertIn("C：错；", out)
        self.assertIn("(D)；", out)
        self.assertIn("（A）；", out)
        self.assertIn("Option D；", out)
        self.assertIn("Choice C。", out)
        self.assertIn("\nD. 第一条；C. 第二条。", out)

        # 3) False-positive safety on English prose, acronyms, CEFR levels, and time markers
        safe_text = (
            "A student needs B2 level or C1 proficiency, reads DNA articles with AI tools at 8:00 AM and 6:00 PM. "
            "He got an A. Part A 与原文无关，Plan B 错误，Grade A 项无关。"
        )
        self.assertEqual(_rewrite_explanation_letters(safe_text, old_to_new), safe_text)

        # 4) Both explanation_cn and explanation fields are remapped in shuffle_mcq_options
        mcq = {
            "question": "[Inference] What happens?",
            "options": ["Lab entry", "Online fee", "Repeat module", "Make-up + $15"],
            "answer_index": 3,
            "explanation_cn": "【干扰项排除】A 与L7相反；B 因果错配；C 未提及。",
            "explanation": "Choose D; A: wrong; B: mismatch; C: unmentioned.",
        }
        shuf = shuffle_mcq_options(mcq, seed="q4-remap", forced_answer_index=1)
        self.assertEqual(shuf["answer_letter"], "B")
        d_cn = shuf["explanation_cn"].split("【干扰项排除】", 1)[1]
        self.assertNotIn("B ", d_cn)
        self.assertIn("Choose B;", shuf["explanation"])
        self.assertNotIn("B: ", shuf["explanation"])

        # 5) shuffle_mcq_batch_balanced remaps both Listening and Reading MCQs consistently
        sample_lq = [
            {
                "question": f"{tag} Q{i + 1}?",
                "options": ["Wrong 1", "Wrong 2", "Wrong 3", f"Right {i + 1}"],
                "answer_index": 3,
                "explanation_cn": f"【考点定位】L{i + 1}；【干扰项排除】A 与原文相反；B 因果错配；C 未提及。",
            }
            for i, tag in enumerate(["[Gist]", "[Detail]", "[Function]", "[Attitude/Inference]"])
        ]
        sample_rq = [
            {
                "question": f"{tag} R{i + 1}?",
                "options": ["Distract 1", "Distract 2", "Distract 3", f"Correct {i + 1}"],
                "answer_index": 3,
                "explanation_cn": f"【考点定位】P1；【干扰项排除】A 无中生有；B 过度推断；C 相反。选D。",
            }
            for i, tag in enumerate(["[Factual]", "[Negative Factual]", "[Inference]", "[Vocabulary]"])
        ]
        norm = {
            "listening_quiz": shuffle_mcq_batch_balanced(sample_lq, seed="2026-12-22-listening"),
            "reading_quiz": shuffle_mcq_batch_balanced(sample_rq, seed="2026-12-22-reading"),
        }
        for section in ("listening_quiz", "reading_quiz"):
            for q in norm[section]:
                ans_letter = q["answer_letter"]
                dist_text = q["explanation_cn"].split("【干扰项排除】", 1)[1].split("。选", 1)[0]
                self.assertNotRegex(dist_text, rf"(?:^|[；;\s】]){ans_letter}(?=\s*[\u4e00-\u9fff])")
                if section == "reading_quiz":
                    self.assertIn(f"。选{ans_letter}。", q["explanation_cn"])

    def test_reading_explanations_require_verbatim_quotes_and_protect_quoted_letters(self) -> None:
        from digest_app.ai_study import (
            _build_stage2_reading_quiz_prompt,
            _rewrite_explanation_letters,
        )
        from digest_app.fallback_banks import (
            _READING_PASSAGE_ACADEMIC_FALLBACK,
            _READING_PASSAGE_DAILY_LIFE_FALLBACK,
        )

        # 1) Both daily_life (Tue 2026-12-22) and academic_passage (Mon 2026-12-21) prompts require verbatim English quotes
        daily_prompt = _build_stage2_reading_quiz_prompt("2026-12-22", "Campus Notice", "[P1] Sample")
        acad_prompt = _build_stage2_reading_quiz_prompt("2026-12-21", "Urban Trees", "[P1] Sample")
        for pr in (daily_prompt, acad_prompt):
            self.assertIn("EVIDENCE QUOTE RULE", pr)
            self.assertIn("EXACT verbatim English substrings", pr)
            self.assertIn("NEVER translate quoted passage text into Chinese", pr)

        # 2) _rewrite_explanation_letters protects letters inside both straight and curly double-quoted English excerpts
        old_to_new = {"A": "D", "B": "C", "C": "A", "D": "B"}
        text = (
            '【考点定位】P1；原文："A key finding in Group B showed C/D patterns."；'
            '补充：“A、B、C should stay intact.”；'
            '选D；【干扰项排除】A 与原文不符；B 曲解 "A shift in B"；C 未提及。'
        )
        remapped = _rewrite_explanation_letters(text, old_to_new)
        self.assertIn('"A key finding in Group B showed C/D patterns."', remapped)
        self.assertIn('“A、B、C should stay intact.”', remapped)
        self.assertIn('"A shift in B"', remapped)
        self.assertIn("选B；", remapped)
        self.assertIn("【干扰项排除】D 与原文不符", remapped)
        self.assertIn('；C 曲解 "A shift in B"', remapped)
        self.assertIn("；A 未提及。", remapped)

        # 3) All static fallback reading MCQ explanations quote their verbatim English evidence_quote
        for pool in (_READING_PASSAGE_ACADEMIC_FALLBACK, _READING_PASSAGE_DAILY_LIFE_FALLBACK):
            for bundle in pool:
                for q in bundle["reading_quiz"]:
                    self.assertIn(f'"{q["evidence_quote"]}"', q["explanation_cn"])

    def test_full_codebase_mcq_anti_streak_and_phonetics_split(self) -> None:
        import math
        from datetime import date, timedelta
        from digest_app.local_site import jp_phonetics_target_slots

        # 1) Direct shuffle_mcq_batch_balanced stress test across 30 seeds (4Q, 5Q, 8Q, and mixed skip_indices)
        def _has_triple(seq: list[int]) -> bool:
            return any(seq[i] == seq[i + 1] == seq[i + 2] for i in range(len(seq) - 2))

        for n in (4, 5, 8):
            cap = 2 if n <= 5 else max(2, math.ceil(n / 3))
            distinct_4q = set()
            for s in range(30):
                batch = [
                    {"question": f"Q{i}", "options": ["A", "B", "C", "D"], "answer_index": 2}
                    for i in range(n)
                ]
                out = shuffle_mcq_batch_balanced(batch, seed=f"streak-{n}-{s}")
                idxs = [q["answer_index"] for q in out]
                self.assertFalse(_has_triple(idxs), f"3-in-a-row detected in {idxs} (n={n}, s={s})")
                for slot in range(4):
                    self.assertLessEqual(idxs.count(slot), cap, f"Skew detected in {idxs} (cap={cap})")
                if n == 4:
                    distinct_4q.add(len(set(idxs)))
            if n == 4:
                self.assertIn(3, distinct_4q, "Expected natural repeated letters (not rigid 1-of-each)")

        # Mixed skip_indices where items 0 and 2 are pre-locked at C (2): item 1 must NEVER become C
        mixed = [
            {"question": "Q0", "options": ["A", "B", "C", "D"], "answer_index": 2},
            {"question": "Q1", "options": ["A", "B", "C", "D"], "answer_index": 2},
            {"question": "Q2", "options": ["A", "B", "C", "D"], "answer_index": 2},
            {"question": "Q3", "options": ["A", "B", "C", "D"], "answer_index": 2},
        ]
        for s in range(20):
            out = shuffle_mcq_batch_balanced(mixed, seed=f"skip-{s}", skip_indices={0, 2})
            self.assertNotEqual(out[1]["answer_index"], 2)
            self.assertFalse(_has_triple([q["answer_index"] for q in out]))

        # 2) Across 28 consecutive dates, ALL fallback choice sections obey no-3-in-a-row + cap + 2+1 phonetics
        start = date(2026, 12, 1)
        for off in range(28):
            d = (start + timedelta(days=off)).isoformat()
            pack = fallback_study_pack(d, "N5-starter", japanese_week=(off % 4) + 1)
            for sec in ("listening_quiz", "reading_quiz", "jp_builder"):
                idxs = [int(item["answer_index"]) for item in pack[sec]]
                self.assertFalse(_has_triple(idxs), f"{d} {sec} triple streak: {idxs}")
                cap = 2 if len(idxs) <= 5 else max(2, math.ceil(len(idxs) / 3))
                for slot in range(4):
                    self.assertLessEqual(idxs.count(slot), cap, f"{d} {sec} skew: {idxs}")
            cloze_idxs = [
                int(b["answer_index"])
                for item in pack["jp_particle_cloze"]
                for b in item["blanks"]
            ]
            if len(cloze_idxs) >= 3:
                self.assertFalse(_has_triple(cloze_idxs), f"{d} jp_particle_cloze triple streak: {cloze_idxs}")
            phon_slots = jp_phonetics_target_slots(d, 3)
            self.assertEqual(len(phon_slots), 3)
            self.assertEqual(len(set(phon_slots)), 2, f"{d} jp_phonetics must be 2+1 split: {phon_slots}")

    def test_en_translation_1to1_fidelity_and_natural_clauses(self) -> None:
        from digest_app.fallback_banks import _EN_EMAIL_FALLBACK

        prompt = _build_stage2_writing_prompt("2026-12-23", "Title: Pricing", "[P1] Body.")
        self.assertIn("STRICT 1:1 INFORMATION PARITY", prompt)
        self.assertIn("NEVER invent extra details", prompt)
        self.assertIn("NO TEMPLATE-FIRST DISTORTION", prompt)
        self.assertIn(", because", prompt)
        self.assertIn("DERIVE FRAMES SECOND", prompt)

        for entry in [*_ENGLISH_FALLBACK_BANK]:
            ref = str(entry["en_translation"]["reference_en"])
            self.assertNotIn(", because", ref)
        self.assertNotIn(", because", str(_EN_EMAIL_FALLBACK["reference_en"]))
        self.assertNotIn("in a space", str(_ENGLISH_FALLBACK_BANK[0]["en_translation"]["reference_en"]))

    def test_phase3_pedagogical_and_quality_upgrades(self) -> None:
        from digest_app.ai_study import (
            CHOOSE_RESPONSE_REQUIRED_TAGS,
            CHOOSE_RESPONSE_TAG,
            _JP_TRANSLATION_POOL,
            _audit_quiz_tag_slots,
            _build_listening_quiz_schema,
            _build_stage2_listening_quiz_prompt,
            _extract_valid_jp_clozes,
            _ground_skeleton_patterns,
            _ground_vocab_hints,
            _is_jp_near_duplicate,
            _jp_section_text_triple,
            _normalize_en_sentence_builder,
            _normalize_en_translation,
            _normalize_toefl_listening,
            _pick_deduped_jp_translations,
            _reading_passage_to_numbered_text,
            build_word_completion_drill,
            validate_toefl_questions,
        )
        from digest_app.fallback_banks import (
            _EN_EMAIL_FALLBACK,
            _JP_BUILDER_FALLBACK_BY_WEEK,
            _JP_CLOZE_FALLBACK_BY_WEEK,
            _READING_PASSAGE_DAILY_LIFE_FALLBACK,
        )
        from digest_app.market import _fetch_sina_macro_fallback
        from digest_app.translation import _NEWS_CURATION_SCHEMA, _cap_curation_candidates

        # 1) Grounded skeleton patterns drop phantom 'yet' / 'not only' frames; vocab hints cap at 4 words
        ref = "Although electronic devices streamline notes, handwriting still holds practical value without distractions."
        grounded_skels = _ground_skeleton_patterns(
            [
                "Although [subject] streamline [noun], [subject] still holds practical value.",
                "Yet not only does [subject] save time, it also reduces stress.",
                "practical value without [noun]",
            ],
            ref,
        )
        self.assertEqual(len(grounded_skels), 2)
        self.assertFalse(any("Yet" in s for s in grounded_skels))
        hints = _ground_vocab_hints(
            [
                "electronic devices — 电子设备",
                "electronic devices streamline notes without distractions — 整句剧透",
                "practical value — 实用价值",
            ],
            ref,
        )
        self.assertEqual(hints, ["electronic devices — 电子设备", "practical value — 实用价值"])
        norm_trans = _normalize_en_translation(
            {
                "cn_prompt": "虽然设备方便，但手写仍有价值。",
                "reference_en": ref,
                "skeleton_patterns": ["Yet [subject] works.", "practical value without [noun]"],
                "vocab_hints": ["practical value — 实用价值"],
            },
            _EN_EMAIL_FALLBACK,
        )
        self.assertEqual(norm_trans["skeleton_patterns"], ["practical value without [noun]"])

        # 2) Writing prompt targets Band 5.5-6.0 register split by task
        self.assertIn("Band 5.5–6.0", _build_stage2_writing_prompt("2026-12-23", "Title", "Body"))
        self.assertIn("Band 5.5-6.0", _build_stage2_writing_prompt("2026-12-23", "Title", "Body"))
        self.assertIn("English frame with [placeholder]", _build_stage2_writing_prompt("2026-12-26", "Title", "Body"))

        # 2b) Skeleton grounding tolerates placeholders, slash alternatives, contractions, and CN prefixes
        pool_ref = (
            "I am writing to ask whether the pool's opening hours change during the winter break, "
            "and whether I need to book a swim lane in advance."
        )
        robust_skels = _ground_skeleton_patterns(
            [
                "礼貌询问：I'm writing to ask/inquire whether + statement",
                "whether + S + need to + V-base + in advance — 询问提前安排",
                "during the time period — 时间段",
                "Yet not only does it help.",
                "Between [option A] and [option B], students gain more.",
            ],
            pool_ref,
        )
        self.assertEqual(len(robust_skels), 3)
        self.assertFalse(any("Yet" in s or "Between" in s for s in robust_skels))
        modal_skels = _ground_skeleton_patterns(
            ["礼貌请求：Could/Would you let me know whether + statement"],
            "Could you let me know whether the pool is open tomorrow?",
        )
        self.assertEqual(len(modal_skels), 1)

        # 2c) _normalize_en_translation derives non-empty grounded skeletons when raw skeletons are dropped or empty
        pool_norm = _normalize_en_translation(
            {
                "task_type": "write_email",
                "topic": "Winter Break Pool Hours",
                "cn_prompt": "我想询问寒假期间泳池开放时间是否有变化，以及是否需要提前预约泳道。",
                "reference_en": pool_ref,
                "skeleton_patterns": ["Could you let me know whether + statement", "Yet [clause]"],
                "vocab_hints": ["opening hours — 开放时间", "winter break — 寒假"],
            },
            _EN_EMAIL_FALLBACK,
            expected_task_type="write_email",
        )
        self.assertGreaterEqual(len(pool_norm["skeleton_patterns"]), 2)
        self.assertTrue(any("I am writing to ask whether" in s for s in pool_norm["skeleton_patterns"]))
        self.assertEqual(
            len(_ground_skeleton_patterns(pool_norm["skeleton_patterns"], pool_ref)),
            len(pool_norm["skeleton_patterns"]),
        )

        # 2d) Render-time safety net fills blank Step 1/2 skeleton list from cached study_pack
        cached_pack = fallback_study_pack("2026-12-26", "N5-starter")
        cached_pack["en_translation"] = {
            **pool_norm,
            "skeleton_patterns": [],
            "lego_blocks": [],
        }
        with tempfile.TemporaryDirectory() as td:
            rendered = write_local_site(
                Path(td), "site", "2026-12-26", [], None, {"reading_options": [], "listening_options": []}, study_pack=cached_pack
            ).read_text(encoding="utf-8")
        w_start = rendered.index('id="en-step-warmup"')
        w_end = rendered.index('id="en-step-blind"')
        warmup_block = rendered[w_start:w_end]
        self.assertIn("<li>I am writing to ask whether [clause]", warmup_block)
        self.assertNotIn('<ul class="detail-list"></ul>', warmup_block)

        # 3) en_sentence_builder rejects AI chunks > 3 words
        fb_en_b = [{"context_en": "Q?", "fixed_prefix": "", "fixed_suffix": ".", "chunks": ["I", "like", "coffee"], "answer": "I like coffee."}]
        built = _normalize_en_sentence_builder(
            [{"context_en": "Why?", "fixed_prefix": "", "fixed_suffix": ".", "chunks": ["because the campus library", "is quiet", "today"], "answer": "because the campus library is quiet today."}],
            fb_en_b,
            seed="2026-12-23",
        )
        self.assertEqual(built[0]["answer"], "I like coffee.")

        # 4) Choose a Response uses dedicated [Choose a Response] tags cleanly
        # 2026-12-26 is Saturday -> Choose a Response
        cr_schema = _build_listening_quiz_schema("2026-12-26")
        self.assertEqual(
            cr_schema["properties"]["listening_quiz"]["items"]["properties"]["question_type"]["enum"],
            [CHOOSE_RESPONSE_TAG],
        )
        missing, dups, _ = _audit_quiz_tag_slots(
            [(i, CHOOSE_RESPONSE_TAG) for i in range(4)],
            "listening",
            expected_tags=CHOOSE_RESPONSE_REQUIRED_TAGS,
        )
        self.assertEqual((missing, dups), ([], []))
        cr_prompt = _build_stage2_listening_quiz_prompt("2026-12-26", "[L0] Are you coming?", 1)
        self.assertIn("[Choose a Response]", cr_prompt)

        # 5) 2-part announcement auto-inserts midpoint pause_after="topic"
        ann = _normalize_toefl_listening(
            {
                "speakers": [{"id": "A", "role": "Announcer", "gender": "female"}],
                "lines": [
                    {"speaker": "A", "text": "Attention all students, the main university library will close two hours early this Friday evening for scheduled electrical maintenance work across all upper reading floors and computer labs."},
                    {"speaker": "A", "text": "Please check out any reserved course textbooks before five o'clock and return all borrowed laptop computers to the front circulation desk before leaving the building."},
                    {"speaker": "A", "text": "In a separate campus announcement, online registration for the winter robotics design workshop opens tomorrow morning at nine o'clock sharp on the student activities portal."},
                    {"speaker": "A", "text": "Seating is strictly limited to thirty undergraduate students, and every registered participant should bring personal safety glasses together with a valid campus identification card."},
                ],
            },
            "Campus Announcement",
        )
        self.assertIsNotNone(ann)
        self.assertTrue(any(ln["pause_after"] == "topic" for ln in ann["lines"][:-1]))

        # 6) validate_toefl_questions flags VERBATIM_ANSWER_COPY & WEAK_DISTRACTORS, passes all 4 daily_life bundles
        src = "Research teams measure battery degradation across winter temperatures using automated thermal chambers inside campus engineering labs."
        bad_q = [
            {
                "question_type": "[Factual]",
                "question": "[Factual] What do teams measure?",
                "options": [
                    "Teams measure battery degradation across winter temperatures in automated chambers",
                    "Ancient Roman coins found underwater",
                    "Cooking pasta with garlic sauce",
                    "Flying gliders over desert cliffs",
                ],
                "answer_index": 0,
                "explanation_cn": "test",
                "evidence_quote": "measure battery degradation across winter temperatures",
            }
        ] * 4
        codes = {i["code"] for i in validate_toefl_questions(bad_q, quiz_kind="reading", source_text=src, expected_tags=("[Factual]",) * 4)}
        self.assertIn("VERBATIM_ANSWER_COPY", codes)
        self.assertIn("WEAK_DISTRACTORS", codes)
        self.assertEqual(len(_READING_PASSAGE_DAILY_LIFE_FALLBACK), 4)
        for bundle in _READING_PASSAGE_DAILY_LIFE_FALLBACK:
            b_src = _reading_passage_to_numbered_text(bundle["reading_passage"])
            self.assertEqual(
                validate_toefl_questions(
                    bundle["reading_quiz"],
                    quiz_kind="reading",
                    source_text=b_src,
                    expected_tags=("[Main Idea]", "[Factual]", "[Factual]", "[Inference]"),
                ),
                [],
            )

        # 7) Complete the Words prefers content words over function words
        cw_text = (
            "Anchor sentence introduces campus research methods. "
            "Students analyze experimental algorithms carefully through modern computing clusters because reliable evaluation requires balanced datasets between competing models without manual intervention."
        )
        cw_drill = build_word_completion_drill(cw_text, "2026-12-23", target_count=6)
        blanked_words = {s["full_word"] for s in cw_drill["segments"] if s["type"] == "blank"}
        self.assertFalse(blanked_words & {"through", "because", "between", "without"})

        # 8) JP Week-1 filtering, 0 collisions across 115+ pool, 4-option cloze, hidden cn_prompt + peek drawer, JLPT heading
        w1_items = _pick_deduped_jp_translations("2026-12-23", None, [], count=2, japanese_week=1)
        self.assertEqual(len(w1_items), 2)
        for it in w1_items:
            self.assertLessEqual(int(it.get("min_week", 1) or 1), 1)
        for b in _JAPANESE_FALLBACK_BANK:
            for q in b["jp_dialogue"]["questions"]:
                self.assertNotIn("Bさん", q["question"])
                self.assertNotIn("Aさん", q["question"])
        # Reject 3-option AI cloze
        acc_cl, blk_cl = _extract_valid_jp_clozes(
            [{"cn_prompt": "在图书馆学习。", "template_jp": "図書館___勉強します。", "blanks": [{"options": ["で", "に", "を"], "answer": "で", "image_tip_cn": "stage"}]}],
            [],
            1,
        )
        self.assertEqual((len(acc_cl), blk_cl), (0, 1))
        for w, items in _JP_CLOZE_FALLBACK_BY_WEEK.items():
            for it in items:
                for bl in it["blanks"]:
                    self.assertEqual(len(bl["options"]), 4)
                    self.assertEqual(len(set(bl["options"])), 4)
        all_jp = (
            [("t", *_jp_section_text_triple("jp_translation", it)) for _, it in _JP_TRANSLATION_POOL]
            + [(f"b{w}", *_jp_section_text_triple("jp_builder", it)) for w, items in _JP_BUILDER_FALLBACK_BY_WEEK.items() for it in items]
            + [(f"c{w}", *_jp_section_text_triple("jp_particle_cloze", it)) for w, items in _JP_CLOZE_FALLBACK_BY_WEEK.items() for it in items]
        )
        for i in range(len(all_jp)):
            for j in range(i + 1, len(all_jp)):
                a, b = all_jp[i], all_jp[j]
                self.assertFalse(
                    _is_jp_near_duplicate(a[1], a[2], b[1], b[2], cand_casual=a[3], other_casual=b[3]),
                    msg=f"JP fallback collision: {a} vs {b}",
                )
        pack = fallback_study_pack("2026-12-23", "N5-starter", japanese_week=1)
        articles = [
            {
                "category": "AI与工程",
                "title": "AI Headline",
                "display_title": "AI 标题",
                "display_summary": "摘要内容",
                "original_title": "AI Headline",
                "original_summary": "English summary.",
                "why_it_matters": "解释关键技术影响",
                "key_terms": ["latency · 延迟"],
                "url": "https://example.com/a",
                "source": "IEEE",
                "published_at": "2026-12-23T08:00:00Z",
            }
        ]
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            html = write_local_site(proj, "site", "2026-12-23", articles, None, None, study_pack=pack).read_text(encoding="utf-8")
            self.assertIn("JLPT 文の組み立て（___ ___ ★ ___", html)
            self.assertIn('data-news-why="解释关键技术影响"', html)
            self.assertIn("cloze-hint-peek", html)
            self.assertIn("卡壳时偷看中文提示", html)
            for idx, item in enumerate(pack["jp_particle_cloze"]):
                c_start = html.index(f'data-cloze-card="{idx}"')
                peek_start = html.index("cloze-hint-peek", c_start)
                fb_start = html.index(f'data-cloze-feedback="{idx}"', c_start)
                self.assertNotIn(item["cn_prompt"], html[c_start:peek_start])
                self.assertIn(item["cn_prompt"], html[fb_start : html.index("</div>", fb_start)])

        # 9) market.py Sina macro fallback parses both fx_* and gb_* lines
        sample_sina = (
            'var hq_str_fx_susdcny="09:00:00,7.2,7.2,7.21,0,7.2,7.2,7.2,7.2345,USD/CNY,0.12,0.0087";\n'
            'var hq_str_fx_susdjpy="09:00:00,155,155,155,0,155,155,155,156.10,USD/JPY,-0.25,-0.39";\n'
            'var hq_str_gb_inx="S&P500,6012.50,0.45,2026-12-23,26.90";\n'
            'var hq_str_gb_ixic="NASDAQ,19850.25,-0.30,2026-12-23,-59.80";\n'
        ).encode("gbk")
        with patch("digest_app.market._fetch_bytes", return_value=sample_sina):
            cfg = AppConfig.load(Path(__file__).resolve().parents[1])
            macro = _fetch_sina_macro_fallback(cfg)
        self.assertAlmostEqual(macro["usd_cny"]["price"], 7.2345)
        self.assertAlmostEqual(macro["usd_jpy"]["price"], 156.10)
        self.assertAlmostEqual(macro["sp500"]["price"], 6012.50)
        self.assertAlmostEqual(macro["sp500"]["change_percent"], 0.45)
        self.assertAlmostEqual(macro["sp500"]["change"], 26.90)
        self.assertAlmostEqual(macro["nasdaq"]["price"], 19850.25)

        # 10) translation.py caps candidates to <= 40 (max 10/category) and defines schema
        many_articles = [
            {"id": i, "category": cat, "title": f"{cat} {i}", "summary": "S"}
            for cat in ("AI与工程", "全球与经济", "科学前沿", "日本动态")
            for i in range(15)
        ]
        capped = _cap_curation_candidates(many_articles)
        self.assertEqual(len(capped), 40)
        self.assertIn("selected", _NEWS_CURATION_SCHEMA["properties"])
        self.assertIn("takeaways", _NEWS_CURATION_SCHEMA["properties"])

    def test_post_c9e12e1_qa_fixes_regressions(self) -> None:
        import sys
        import types
        from digest_app.ai_study import (
            _build_japanese_prompt,
            _is_jp_near_duplicate,
            _jp_section_text_triple,
            _maybe_swap_phonetic_pair,
            _normalize_en_sentence_builder,
            _phonetic_pair_key,
        )
        from digest_app.audio_gen import stage_speaking_interview_audio
        from digest_app.fallback_banks import (
            _JAPANESE_FALLBACK_BANK,
            _JP_BUILDER_FALLBACK_BY_WEEK,
            _JP_CLOZE_FALLBACK_BY_WEEK,
            _JP_PHONETICS_EXTRA_FALLBACK,
            _JP_TRANSLATION_EXTRA_FALLBACK,
        )
        from digest_app.local_site import _en_sentence_builder_html

        # 1) en_sentence_builder warning element is separate from hidden feedback (no premature leak)
        builder_html = _en_sentence_builder_html(
            [
                {
                    "context_en": "Pick chunks",
                    "fixed_prefix": "They",
                    "fixed_suffix": ".",
                    "punctuation": ".",
                    "chunks": ["said", "hello", "will"],
                    "distractor": "will",
                    "answer": "They said hello.",
                    "explanation_cn": "说明",
                }
            ]
        )
        warn_pos = builder_html.index('data-en-builder-warn="0"')
        fb_pos = builder_html.index('data-en-builder-feedback="0"')
        self.assertLess(warn_pos, fb_pos)

        # 2) _maybe_swap_phonetic_pair preserves sample_word even for conjugated verb sentences
        swapped = None
        for i in range(40):
            cand = _maybe_swap_phonetic_pair(
                {
                    "pair_type": "长音",
                    "target_word": "通る",
                    "target_kana": "とおる",
                    "target_meaning": "通过",
                    "distractor_word": "取る",
                    "distractor_kana": "とる",
                    "distractor_meaning": "拿",
                    "sample_sentence": "この道をとおります。",
                    "sample_cn": "经过这条路。",
                    "tip_cn": "长音",
                },
                f"seed-{i}",
            )
            if cand["target_word"] == "取る":
                swapped = cand
                break
        self.assertIsNotNone(swapped)
        self.assertEqual(swapped.get("sample_word"), "通る")

        # 3) _build_japanese_prompt enforces unique-answer particle rule
        jp_prompt = _build_japanese_prompt(
            "2026-12-24",
            "N5-starter",
            japanese_week=1,
            recent_jp_history=[],
        )
        self.assertIn("STRICT UNIQUE-ANSWER RULE", jp_prompt)

        # 4) _normalize_en_sentence_builder logs stats even when 5 valid items succeed after an invalid item
        raw_builders = [
            {"context_en": "Bad", "chunks": ["one two three four", "words"], "answer": "one two three four words."},
            {"context_en": "Q1", "chunks": ["is", "open", "today"], "fixed_prefix": "It", "answer": "It is open today."},
            {"context_en": "Q2", "chunks": ["was", "closed", "early"], "fixed_prefix": "It", "answer": "It was closed early."},
            {"context_en": "Q3", "chunks": ["will", "start", "soon"], "fixed_prefix": "It", "answer": "It will start soon."},
            {"context_en": "Q4", "chunks": ["might", "rain", "later"], "fixed_prefix": "It", "answer": "It might rain later."},
            {"context_en": "Q5", "chunks": ["seems", "very", "quiet"], "fixed_prefix": "It", "answer": "It seems very quiet."},
        ]
        with self.assertLogs("digest_app.ai_study", level="INFO") as cm:
            built_en = _normalize_en_sentence_builder(raw_builders, [], seed="log-test")
        self.assertEqual(len(built_en), 5)
        self.assertTrue(any("EN builder stats" in msg for msg in cm.output), cm.output)

        # 5) JP static pool: 0 collisions, 0 "干扰短音", 42 unique phonetics keys, Week 1 cloze free of て形
        all_jp: list[tuple[str, str, str]] = []
        for idx, b in enumerate(_JAPANESE_FALLBACK_BANK):
            for t in b["jp_translation"]:
                all_jp.append((f"bank[{idx}].tr", t["cn_prompt"], t["polite_jp"]))
        for idx, t in enumerate(_JP_TRANSLATION_EXTRA_FALLBACK):
            all_jp.append((f"extra[{idx}]", t["cn_prompt"], t["polite_jp"]))
        for w, arr in _JP_BUILDER_FALLBACK_BY_WEEK.items():
            for idx, it in enumerate(arr):
                cn, jp, _ = _jp_section_text_triple("jp_builder", it)
                all_jp.append((f"b.w{w}[{idx}]", cn, jp))
        for w, arr in _JP_CLOZE_FALLBACK_BY_WEEK.items():
            for idx, it in enumerate(arr):
                cn, jp, _ = _jp_section_text_triple("jp_particle_cloze", it)
                all_jp.append((f"c.w{w}[{idx}]", cn, jp))
                if w == 1:
                    self.assertNotIn("立っています", jp)
        self.assertEqual(len(all_jp), 123)
        for i in range(len(all_jp)):
            for j in range(i + 1, len(all_jp)):
                self.assertFalse(
                    _is_jp_near_duplicate(all_jp[i][2], all_jp[j][2], all_jp[i][1], all_jp[j][1]),
                    f"JP pool collision: {all_jp[i]} vs {all_jp[j]}",
                )
        phon_keys: set[tuple[str, str]] = set()
        for b in _JAPANESE_FALLBACK_BANK:
            for p in b["jp_phonetics"]:
                self.assertNotIn("干扰短音", str(p.get("distractor_meaning", "")))
                phon_keys.add(_phonetic_pair_key(p["target_kana"], p["distractor_kana"]))
        for p in _JP_PHONETICS_EXTRA_FALLBACK:
            self.assertNotIn("干扰短音", str(p.get("distractor_meaning", "")))
            phon_keys.add(_phonetic_pair_key(p["target_kana"], p["distractor_kana"]))
        self.assertEqual(len(phon_keys), 42)

        # 6) stage_speaking_interview_audio retries transient failures & flags degraded on persistent failure
        calls: dict[str, int] = {}

        async def fake_synth(edge_tts_mod, text, voice, tmp_path, rate="+0%", timeout_seconds=20, min_bytes=128):
            calls[text] = calls.get(text, 0) + 1
            if text == "Transient sentence.":
                if calls[text] < 2:
                    return None, RuntimeError("temp timeout")
                return b"x" * 256, None
            return None, RuntimeError("permanent fail")

        fake_mod = types.SimpleNamespace()
        with tempfile.TemporaryDirectory() as td, patch.dict(sys.modules, {"edge_tts": fake_mod}), patch(
            "digest_app.audio_gen._edge_tts_synth_bytes", side_effect=fake_synth
        ), patch("asyncio.sleep", return_value=None):
            pack = {
                "speaking_repeat": [
                    {"id": 1, "text": "Transient sentence."},
                    {"id": 2, "text": "Always failing sentence."},
                ],
                "validation_status": "ok",
            }
            out = stage_speaking_interview_audio(Path(td), pack, "2026-12-24")
        self.assertEqual(calls["Transient sentence."], 2)
        self.assertEqual(calls["Always failing sentence."], 3)
        self.assertEqual(out["speaking_repeat"][0].get("audio_path"), "audio/repeat_1.mp3")
        self.assertIsNone(out["speaking_repeat"][1].get("audio_path"))
        self.assertEqual(out["validation_status"], "degraded")


if __name__ == "__main__":
    unittest.main()
