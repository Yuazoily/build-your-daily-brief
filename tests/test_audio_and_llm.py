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


class AudioAndLlmTests(unittest.TestCase):
    def test_listening_duration_freshness_selection_and_prune(self) -> None:
        now = datetime(2026, 12, 15, 7, 0, tzinfo=timezone.utc)
        sources = [
            {
                "name": "Source A",
                "primary_eligible": True,
                "min_duration_seconds": 180,
                "max_duration_seconds": 510,
            },
            {
                "name": "Source B",
                "primary_eligible": True,
                "min_duration_seconds": 180,
                "max_duration_seconds": 510,
            },
        ]
        items_by_source = {
            "Source A": [
                {
                    "title": "Omnibus 40 min special",
                    "url": "https://example.com/a-long",
                    "published_at": "2026-12-15T01:00:00+00:00",
                    "duration_seconds": 2400,
                    "source": "Source A",
                    "audio_url": "https://a.mp3",
                },
                {
                    "title": "Normal 6 min episode",
                    "url": "https://example.com/a-ok",
                    "published_at": "2026-12-14T10:00:00+00:00",
                    "duration_seconds": 400,
                    "source": "Source A",
                    "audio_url": "https://b.mp3",
                },
            ],
            "Source B": [
                {
                    "title": "Fresh Dialogue",
                    "url": "https://example.com/b-ok",
                    "published_at": "2026-12-14T09:00:00+00:00",
                    "duration_seconds": 420,
                    "source": "Source B",
                    "audio_url": "https://c.mp3",
                },
            ],
        }
        chosen, src = select_primary_listening_item(
            items_by_source,
            sources,
            seen=set(),
            last_primary_source="Source A",
            now=now,
        )
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen["title"], "Fresh Dialogue")
        self.assertEqual(src["name"], "Source B")

        with tempfile.TemporaryDirectory() as temp_dir:
            with Storage(Path(temp_dir) / "prune.db") as storage:
                storage.store_articles(
                    [
                        {
                            "url_key": "old-k",
                            "title_key": "old-t",
                            "title": "Old",
                            "url": "https://e.com/old",
                            "summary": "",
                            "source": "S",
                            "category": "科技",
                            "published_at": "2026-11-01T00:00:00+00:00",
                        },
                        {
                            "url_key": "new-k",
                            "title_key": "new-t",
                            "title": "New",
                            "url": "https://e.com/new",
                            "summary": "",
                            "source": "S",
                            "category": "科技",
                            "published_at": "2026-12-14T00:00:00+00:00",
                        },
                    ]
                )
                removed = storage.prune_old_articles(
                    datetime(2026, 12, 1, tzinfo=timezone.utc)
                )
                self.assertEqual(removed, 1)
                self.assertEqual(storage.stats()["article_count"], 1)

        with tempfile.TemporaryDirectory() as temp_dir:
            write_local_site(
                Path(temp_dir),
                "site",
                "2026-12-15",
                [],
                None,
                {"listening_options": [{"url_key": "k-new", "title": "T", "url": "https://e.com", "source": "S"}]},
                used_learning_keys=["k-old"],
            )
            latest = json.loads(
                (Path(temp_dir) / "site" / "latest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(latest["used_learning_keys"], ["k-old"])
            self.assertEqual(latest["today_learning_keys"], ["k-new"])
            headers_txt = (Path(temp_dir) / "site" / "_headers").read_text(encoding="utf-8")
            self.assertIn("/audio/*", headers_txt)
            self.assertIn("Cache-Control: no-cache", headers_txt)

    def test_stage_primary_listening_audio(self) -> None:
        class _FakeResp:
            def __init__(self, payload: bytes, ctype: str = "audio/mpeg") -> None:
                self._payload = payload
                self._offset = 0
                self.headers = {"Content-Type": ctype}

            def read(self, size: int = -1) -> bytes:
                if self._offset >= len(self._payload):
                    return b""
                chunk = self._payload[self._offset : self._offset + size]
                self._offset += len(chunk)
                return chunk

            def __enter__(self) -> "_FakeResp":
                return self

            def __exit__(self, *args: object) -> None:
                return None

        with tempfile.TemporaryDirectory() as temp_dir:
            out_dir = Path(temp_dir) / "site"
            snap = {
                "listening_options": [
                    {"audio_url": "https://example.com/today.mp3"}
                ]
            }
            with patch(
                "digest_app.audio_gen.urllib.request.urlopen",
                return_value=_FakeResp(b"ID3" + b"\x00" * 32),
            ):
                rel = stage_primary_listening_audio(out_dir, snap, "Agent/1.0")
            self.assertEqual(rel, "audio/today.mp3")
            self.assertTrue((out_dir / "audio" / "today.mp3").exists())

            with patch(
                "digest_app.audio_gen.urllib.request.urlopen",
                return_value=_FakeResp(b"<html>error</html>", ctype="text/html"),
            ):
                rel_html = stage_primary_listening_audio(
                    out_dir, snap, "Agent/1.0"
                )
            self.assertIsNone(rel_html)

    def test_stage_japanese_audio_and_jp_romaji_guard(self) -> None:
        calls: list[tuple[str, str]] = []

        class _FakeCommunicate:
            def __init__(self, text: str, voice: str) -> None:
                calls.append((text, voice))

            async def save(self, out_path: str) -> None:
                Path(out_path).write_bytes(b"ID3" + b"\x00" * 512)

        pack = fallback_study_pack("2026-12-14", "N5-starter")
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            out_dir = temp_path / "site"
            fake_mod = type("EdgeTtsMod", (), {"Communicate": _FakeCommunicate})
            with patch.dict("sys.modules", {"edge_tts": fake_mod}):
                staged = stage_japanese_audio(out_dir, pack)
            self.assertTrue((out_dir / "audio" / "jp_dlg_0.mp3").exists())
            self.assertTrue((out_dir / "audio" / "jp_phon_word_0.mp3").exists())
            self.assertTrue((out_dir / "audio" / "jp_phon_sent_0.mp3").exists())
            self.assertTrue((out_dir / "audio" / "jp_trans_0.mp3").exists())
            voices_used = {voice for _, voice in calls}
            self.assertIn("ja-JP-NanamiNeural", voices_used)
            self.assertIn("ja-JP-KeitaNeural", voices_used)
            self.assertEqual(staged["jp_dialogue"]["lines"][0]["audio_path"], "audio/jp_dlg_0.mp3")
            self.assertEqual(staged["jp_phonetics"][0]["word_audio_path"], "audio/jp_phon_word_0.mp3")
            html = write_local_site(temp_path, "site", "2026-12-14", [], None, None, study_pack=staged).read_text(encoding="utf-8")
            self.assertIn('data-audio-src="audio/jp_dlg_0.mp3"', html)
            self.assertIn("data-audio-playlist=", html)
            self.assertIn('data-audio-src="audio/jp_phon_word_0.mp3"', html)
            self.assertTrue((out_dir / "audio" / "jp_builder_0.mp3").exists())
            self.assertTrue((out_dir / "audio" / "jp_cloze_0.mp3").exists())
            self.assertIn('data-audio-src="audio/jp_builder_0.mp3"', html)
            self.assertIn('data-audio-src="audio/jp_cloze_0.mp3"', html)
            drill_texts = extract_jp_drill_texts()
            self.assertGreater(len(drill_texts), 200)
            sample_drill = drill_texts[0]
            sample_fname = jp_drill_audio_filename(sample_drill)
            self.assertTrue((out_dir / "audio" / sample_fname).exists())
            self.assertTrue((temp_path / "data" / "jp_drill_audio_cache" / sample_fname).exists())
            self.assertEqual(staged["jp_drill_audio_map"][sample_drill], f"audio/{sample_fname}")
            self.assertIn('"jp_drill_audio_map"', html)
            self.assertIn(f"audio/{sample_fname}", html)

            # Second run should reuse cached jp_drill_*.mp3 without re-synthesizing drill items
            calls.clear()
            with patch.dict("sys.modules", {"edge_tts": fake_mod}):
                staged2 = stage_japanese_audio(out_dir, pack)
            self.assertEqual(len(staged2["jp_drill_audio_map"]), len(drill_texts))
            self.assertTrue((out_dir / "audio" / sample_fname).exists())
            # Only dynamic pack items (dlg + phonetics + trans + builder + cloze) should synthesize
            self.assertLess(len(calls), 30)

        romaji_raw = {
            "jp_dialogue": {
                "title": "テスト",
                "scene_cn": "测试",
                "lines": [
                    {
                        "speaker": "A",
                        "jp_plain": "penを借ります。",
                        "segments": [{"text": "penを借ります。", "ruby": ""}],
                        "cn": "借笔。",
                    },
                    {
                        "speaker": "B",
                        "jp_plain": "はい、どうぞ。",
                        "segments": [{"text": "はい、どうぞ。", "ruby": ""}],
                        "cn": "好的，请。",
                    },
                ],
            }
        }
        guarded = _normalize_japanese_pack(romaji_raw, pack, "N5-starter")
        self.assertEqual(guarded["jp_dialogue"]["title"], pack["jp_dialogue"]["title"])

    def test_mp3_frame_parser_mpeg1_mpeg2_and_stitcher(self) -> None:
        # MPEG-1 Layer III: ver=3, layer=1, 128kbps (br_idx=9), 44100Hz (sr_idx=0), no pad, stereo
        # Frame len = 144 * 128000 // 44100 = 417 bytes; frame duration = 1152 / 44100
        hdr_v1 = bytes((0xFF, 0xFB, 0x90, 0x00))
        parsed_v1 = parse_mp3_frame_header(hdr_v1, 0)
        self.assertIsNotNone(parsed_v1)
        self.assertEqual(parsed_v1["ver"], 3)
        self.assertEqual(parsed_v1["frame_len"], 417)
        self.assertEqual(parsed_v1["samples_per_frame"], 1152)
        v1_frame = hdr_v1 + b"\x11" * (417 - 4)
        # 200 frames -> ~5.224 seconds (>= 5.0s threshold for _mp3_duration_seconds)
        self.assertEqual(_mp3_duration_seconds(v1_frame * 200), 5)

        # MPEG-2 Layer III (edge-tts 24kHz 48kbps mono): ver=2, layer=1, 48kbps (br_idx=6), 24000Hz (sr_idx=1), mono (mode=3)
        # b1 = 111 10 01 1 = 0xF3, b2 = 0110 01 0 0 = 0x64, b3 = 11 000000 = 0xC0
        # Frame len = 72 * 48000 // 24000 = 144 bytes; frame duration = 576 / 24000 = 0.024s
        hdr_v2 = bytes((0xFF, 0xF3, 0x64, 0xC0))
        parsed_v2 = parse_mp3_frame_header(hdr_v2, 0)
        self.assertIsNotNone(parsed_v2)
        self.assertEqual(parsed_v2["ver"], 2)
        self.assertEqual(parsed_v2["sample_rate"], 24000)
        self.assertEqual(parsed_v2["bitrate_kbps"], 48)
        self.assertEqual(parsed_v2["frame_len"], 144)
        self.assertEqual(parsed_v2["samples_per_frame"], 576)

        v2_audio_frame = hdr_v2 + b"\x22" * (144 - 4)
        # Build a fake Xing VBR header frame (9 bytes side info for MPEG-2 mono -> offset 13)
        xing_frame = bytearray(hdr_v2 + b"\x00" * (144 - 4))
        xing_frame[13:17] = b"Xing"
        # Build ID3v2 header (10 bytes + 6 bytes payload) + Xing frame + 250 audio frames (250 * 0.024s = 6.0s)
        id3_tag = b"ID3\x03\x00\x00\x00\x00\x00\x06" + b"\x00" * 6
        payload_with_tags = id3_tag + bytes(xing_frame) + (v2_audio_frame * 250) + b"TAG" + b"\x00" * 125
        frames, dur = extract_mp3_frames(payload_with_tags, strip_vbr_header=True)
        self.assertEqual(len(frames), 250)
        self.assertAlmostEqual(dur, 6.0, places=3)
        self.assertEqual(_mp3_duration_seconds(payload_with_tags), 6)

        # Silent frame builder produces valid 144-byte frame with 0.024s duration
        silent = build_silent_mp3_frame(v2_audio_frame)
        self.assertIsNotNone(silent)
        self.assertEqual(len(silent[0]), 144)
        self.assertAlmostEqual(silent[1], 0.024, places=4)

        # Stitch 5 clips testing short/normal (0.08s = 3f), speaker switch (0.22s = 9f), topic (2.40s = 100f)
        stitched = stitch_toefl_mp3_segments(
            [
                {"speaker": "A", "pause_after": "short", "payload": bytes(xing_frame) + v2_audio_frame * 50},
                {"speaker": "A", "pause_after": "normal", "payload": v2_audio_frame * 50},
                {"speaker": "A", "pause_after": "normal", "payload": v2_audio_frame * 50},
                {"speaker": "B", "pause_after": "topic", "payload": v2_audio_frame * 50},
                {"speaker": "B", "pause_after": "normal", "payload": v2_audio_frame * 50},
            ]
        )
        self.assertIsNotNone(stitched)
        merged_bytes, ts = stitched
        self.assertEqual(len(ts), 5)
        self.assertEqual(ts[0]["start_sec"], 0.0)
        self.assertAlmostEqual(ts[0]["end_sec"], 1.2, places=2)
        p_short = ts[1]["start_sec"] - ts[0]["end_sec"]
        p_normal = ts[2]["start_sec"] - ts[1]["end_sec"]
        p_switch = ts[3]["start_sec"] - ts[2]["end_sec"]
        p_topic = ts[4]["start_sec"] - ts[3]["end_sec"]
        self.assertAlmostEqual(p_short, 3 * 0.024, places=2)
        self.assertAlmostEqual(p_normal, 3 * 0.024, places=2)
        self.assertAlmostEqual(p_switch, 9 * 0.024, places=2)
        self.assertGreaterEqual(p_topic, 2.0)
        self.assertAlmostEqual(p_topic, 100 * 0.024, places=2)
        self.assertLess(p_normal, p_switch)
        self.assertLess(p_switch, p_topic)
        merged_frames, _ = extract_mp3_frames(merged_bytes, strip_vbr_header=False)
        self.assertEqual(len(merged_frames), 50 * 5 + 3 + 3 + 9 + 100)

        # Verify balanced TOEFL 2026 multi-accent pool (NA / UK / AU) and natural rates
        all_pool_voices = {v for _, _, vs in ENGLISH_ACCENT_POOL for v, _ in vs}
        self.assertNotIn("en-GB-LibbyNeural", all_pool_voices)
        self.assertNotIn("en-GB-SoniaNeural", all_pool_voices)
        na_weight = sum(w for name, w, _ in ENGLISH_ACCENT_POOL if name in {"美音", "加音"})
        uk_weight = sum(w for name, w, _ in ENGLISH_ACCENT_POOL if name == "英音")
        au_weight = sum(w for name, w, _ in ENGLISH_ACCENT_POOL if name == "澳音")
        self.assertGreaterEqual(na_weight, 0.35)
        self.assertGreaterEqual(uk_weight, 0.20)
        self.assertGreaterEqual(au_weight, 0.20)
        self.assertEqual(toefl_tts_rate("Conversation"), "+0%")
        self.assertEqual(toefl_tts_rate("Campus Conversation · 校园事务对话"), "+0%")
        self.assertEqual(toefl_tts_rate("Lecture A"), "+4%")
        self.assertEqual(toefl_tts_rate("Lecture B"), "+4%")
        self.assertIs(assign_ielts_voices, assign_toefl_voices)
        self.assertIs(ielts_tts_rate, toefl_tts_rate)
        self.assertIs(stitch_ielts_mp3_segments, stitch_toefl_mp3_segments)
        self.assertIs(stage_english_ielts_audio, stage_english_toefl_audio)

    def test_stage_english_toefl_audio_and_ui_rendering(self) -> None:
        hdr_v2 = bytes((0xFF, 0xF3, 0x64, 0xC0))
        v2_frame = hdr_v2 + b"\x33" * (144 - 4)
        calls: list[tuple[str, str, str]] = []

        class _FakeCommunicate:
            def __init__(self, text: str, voice: str, rate: str = "+0%") -> None:
                calls.append((text, voice, rate))

            async def save(self, out_path: str) -> None:
                Path(out_path).write_bytes(v2_frame * 40)

        pack = fallback_study_pack("2026-12-16", "N5-starter")
        pack["toefl_listening"] = {
            "part": "Conversation",
            "part_label": "Campus Conversation · 校园办公对话",
            "title": "Research Lab Registration",
            "scenario_cn": "新生在教务办公室询问实验课注册流程",
            "speakers": [
                {"id": "A", "role": "Advisor", "gender": "female"},
                {"id": "B", "role": "Student", "gender": "male"},
            ],
            "lines": [
                {"speaker": "A", "text": "Good morning, how can I help you with your fall course schedule?"},
                {"speaker": "B", "text": "Hi, I'd like to ask about registering for the introductory lab section."},
                {"speaker": "A", "text": "Sure, you'll need the department override form before Friday afternoon."},
                {"speaker": "B", "text": "Got it, where should I submit the signed form?"},
            ],
            "summary_en": "A student checks lab registration procedures with an advisor.",
            "summary_cn": "学生向顾问咨询实验课注册流程。",
            "keywords": ["registration", "override"],
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            out_dir = proj / "site"
            fake_mod = type("EdgeTtsMod", (), {"Communicate": _FakeCommunicate})
            with patch.dict("sys.modules", {"edge_tts": fake_mod}):
                staged_pack, primary_item = stage_english_toefl_audio(
                    out_dir, pack, "2026-12-16"
                )
            self.assertIsNotNone(primary_item)
            self.assertTrue((out_dir / "audio" / "today.mp3").exists())
            self.assertEqual(primary_item["source"], "TOEFL Studio (Pure Voice)")
            self.assertEqual(primary_item["local_audio_path"], "audio/today.mp3")
            self.assertEqual(len({v for _, v, _ in calls}), 2)
            self.assertEqual({r for _, _, r in calls}, {"+0%"})
            lines = staged_pack["toefl_listening"]["lines"]
            self.assertEqual(lines[0]["start_sec"], 0.0)
            for idx in range(1, len(lines)):
                self.assertGreater(lines[idx]["start_sec"], lines[idx - 1]["end_sec"])

            # Verify interactive transcript rendering in HTML
            snap = {
                "listening": primary_item,
                "listening_options": [
                    primary_item,
                    {
                        "title": "The Economist Video",
                        "url": "https://www.youtube.com/watch?v=econ123",
                        "source": "The Economist (YouTube)",
                        "level": "B2-C1",
                        "media_type": "video",
                        "captions": True,
                        "proxy_required": True,
                        "summary_en": "Global economy.",
                        "summary_cn": "全球经济。",
                    },
                ],
                "reading_options": [],
            }
            html = write_local_site(
                proj, "site", "2026-12-16", [], None, snap, study_pack=staged_pack
            ).read_text(encoding="utf-8")
            self.assertIn('id="primary-listening-audio"', html)
            self.assertIn('id="toefl-transcript-list"', html)
            self.assertIn('class="toefl-repeat-btn"', html)
            self.assertIn("Campus Conversation · 校园办公对话", html)
            self.assertNotIn("纯人声托福精听", html)
            self.assertNotIn("BBC 6 Minute English", html)

            # Fallback when edge_tts is unavailable
            with patch.dict("sys.modules", {"edge_tts": None}):
                _, failed_primary = stage_english_toefl_audio(
                    out_dir, pack, "2026-12-16"
                )
            self.assertIsNone(failed_primary)

    def test_stage_primary_listening_audio_fallback(self) -> None:
        class _Resp:
            def __init__(self, ctype: str, data: bytes) -> None:
                self.headers = {"Content-Type": ctype}
                self._data = data
                self._offset = 0

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, n: int = -1) -> bytes:
                if self._offset >= len(self._data):
                    return b""
                end = len(self._data) if n < 0 else self._offset + n
                chunk = self._data[self._offset : end]
                self._offset = end
                return chunk

        def _fake_urlopen(req, timeout=25):
            if "primary_bad.mp3" in req.full_url:
                return _Resp("text/html; charset=utf-8", b"<html>404</html>")
            return _Resp("audio/mpeg", b"ID3" + b"\x00" * 32)

        with tempfile.TemporaryDirectory() as temp_dir:
            snapshot = {
                "listening_options": [
                    {
                        "audio_url": "https://example.com/primary_bad.mp3",
                        "podcast_audio_url": "https://example.com/fallback_ok.mp3",
                    }
                ]
            }
            with patch("digest_app.audio_gen.urllib.request.urlopen", side_effect=_fake_urlopen):
                rel = stage_primary_listening_audio(Path(temp_dir), snapshot, "DailyBrief/1.0")
            self.assertEqual(rel, "audio/today.mp3")
            self.assertTrue((Path(temp_dir) / "audio" / "today.mp3").exists())

    def test_gemini_429_and_timeout_backoff_retry_and_oral_contractions(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            (proj / "config.json").write_text(
                json.dumps(
                    {
                        "sources": [{"name": "S", "url": "https://example.com/rss"}],
                        "learning": {
                            "ai_provider": "gemini",
                            "ai_model": "gemini-primary",
                            "ai_fallback_model": "gemini-secondary",
                            "ai_timeout_seconds": 90,
                        },
                    }
                ),
                encoding="utf-8",
            )
            cfg = AppConfig.load(proj)
            self.assertEqual(cfg.learning_ai_timeout_seconds, 90)

            attempts: list[str] = []
            sleeps: list[float] = []

            def _fake_call(api_key: str, model: str, prompt: str, timeout: int):
                attempts.append(model)
                if model == "gemini-primary" and len(attempts) == 1:
                    raise urllib.error.HTTPError(
                        "https://example.com", 429, "Too Many Requests", {}, None
                    )
                if model == "gemini-primary" and len(attempts) == 2:
                    raise TimeoutError("timed out")
                return {"ok": True}

            with patch.dict("os.environ", {"DEEPSEEK_API_KEY": ""}, clear=False):
                with patch("digest_app.ai_study._call_gemini_json", side_effect=_fake_call):
                    with patch("digest_app.ai_study.time.sleep", side_effect=lambda s: sleeps.append(s)):
                        data, used_model = _call_gemini_with_fallback(cfg, "fake-key", "prompt")

            self.assertEqual(used_model, "gemini-secondary")
            self.assertEqual(data, {"ok": True})
            self.assertEqual(attempts, ["gemini-primary", "gemini-primary", "gemini-secondary"])
            self.assertEqual(sleeps, [2])

        prompt = _build_stage1_listening_prompt("2026-12-16")
        self.assertIn("CONTRACTIONS", prompt)
        self.assertIn("I'm", prompt)

    def test_llm_client_request_config_and_single_shuffle(self) -> None:
        captured_bodies: list[dict] = []

        class _FakeResp:
            def __init__(self, payload: dict) -> None:
                self._raw = json.dumps(payload).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

            def read(self) -> bytes:
                return self._raw

        def fake_urlopen(req, timeout=0):
            captured_bodies.append(json.loads(req.data.decode("utf-8")))
            return _FakeResp(
                {"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]}
            )

        schema = {"type": "OBJECT", "properties": {"ok": {"type": "BOOLEAN"}}, "required": ["ok"]}
        with patch("digest_app.llm_client.urllib.request.urlopen", side_effect=fake_urlopen):
            res1 = call_gemini_json(
                "k", "gemini-2.5-flash", "hi", 10, temperature=0.25, response_schema=schema, thinking_budget=0
            )
            res2 = call_gemini_json(
                "k", "gemini-4-hydrogen", "hi", 10, temperature=0.65, response_schema=schema, thinking_budget=0
            )
            res3 = call_gemini_json(
                "k", "gemini-3.8-flash", "hi", 10, temperature=0.25, response_schema=schema, thinking_level="low", thinking_budget=128
            )
        self.assertEqual(res1, {"ok": True})
        self.assertEqual(res2, {"ok": True})
        self.assertEqual(res3, {"ok": True})
        cfg_25 = captured_bodies[0]["generationConfig"]
        cfg_40 = captured_bodies[1]["generationConfig"]
        cfg_38 = captured_bodies[2]["generationConfig"]
        self.assertEqual(cfg_25["temperature"], 0.25)
        self.assertEqual(cfg_25["responseSchema"], schema)
        self.assertEqual(cfg_25["thinkingConfig"], {"thinkingBudget": 0})
        self.assertEqual(cfg_40["temperature"], 0.65)
        self.assertEqual(cfg_40["thinkingConfig"], {"thinkingLevel": "medium"})
        self.assertNotIn("thinkingBudget", cfg_40["thinkingConfig"])
        self.assertEqual(cfg_38["thinkingConfig"], {"thinkingLevel": "low"})
        self.assertNotIn("thinkingBudget", cfg_38["thinkingConfig"])

        # Verify call_deepseek_json request format & code-fence stripping
        ds_bodies: list[dict] = []

        def fake_ds_urlopen(req, timeout=0):
            ds_bodies.append(json.loads(req.data.decode("utf-8")))
            return _FakeResp(
                {"choices": [{"message": {"content": '```json\n{"ok": true}\n```'}}]}
            )

        with patch("digest_app.llm_client.urllib.request.urlopen", side_effect=fake_ds_urlopen):
            ds_res = call_deepseek_json("ds-k", "deepseek-flash", "prompt", 15, temperature=0.25)
        self.assertEqual(ds_res, {"ok": True})
        self.assertEqual(ds_bodies[0]["model"], "deepseek-flash")
        self.assertEqual(ds_bodies[0]["response_format"], {"type": "json_object"})
        self.assertEqual(ds_bodies[0]["temperature"], 0.25)

        # Verify _coerce_quiz_candidates preserves raw order (no pre-validation double shuffle)
        raw = [
            {"question": "[Factual] Q1", "options": ["Opt0", "Opt1", "Opt2", "Opt3"], "answer_index": 0},
            {"question": "[Negative Factual] Q2", "options": ["Opt0", "Opt1", "Opt2", "Opt3"], "answer_index": 0},
            {"question": "[Inference] Q3", "options": ["Opt0", "Opt1", "Opt2", "Opt3"], "answer_index": 0},
            {"question": "[Vocabulary] Q4", "options": ["Opt0", "Opt1", "Opt2", "Opt3"], "answer_index": 0},
        ]
        norm = _coerce_quiz_candidates(raw, 4, quiz_kind="reading", filter_tfng=True)
        self.assertEqual([item["answer_index"] for item in norm], [0, 0, 0, 0])
        # Verify TOEFL Lecture word range aligned cleanly with 2026 compact talk format
        self.assertIn("170 to 250", TOEFL_LISTENING_SPECS["Lecture A"]["word_range"])

    def test_deepseek_primary_and_gemini4_fallback_fast_failover(self) -> None:
        self.assertIs(call_llm_with_fallback, call_gemini_with_fallback)
        cfg = AppConfig.load(PROJECT_DIR)
        self.assertEqual(cfg.learning_ai_provider, "deepseek")
        self.assertEqual(cfg.learning_deepseek_model, "deepseek-flash")
        self.assertEqual(cfg.learning_ai_model, "gemini-4-hydrogen")
        self.assertEqual(cfg.learning_ai_fallback_model, "gemini-3.8-flash")

        # 1) Default deepseek provider + DEEPSEEK_API_KEY uses deepseek-flash first
        ds_models: list[str] = []
        gm_models: list[str] = []

        def fake_ds(_k: str, m: str, _p: str, _t: int, **_kw):
            ds_models.append(m)
            return {"primary": "deepseek"}

        def fake_gm(_k: str, m: str, _p: str, _t: int, **_kw):
            gm_models.append(m)
            return {"primary": "gemini"}

        with patch.dict("os.environ", {"DEEPSEEK_API_KEY": "ds-test-key"}, clear=False):
            out, used = call_gemini_with_fallback(
                cfg, "gem-test-key", "hi", _deepseek_caller=fake_ds, _json_caller=fake_gm, _sleep_fn=lambda _: None
            )
        self.assertEqual(out, {"primary": "deepseek"})
        self.assertEqual(used, "deepseek-flash")
        self.assertEqual(ds_models, ["deepseek-flash"])
        self.assertEqual(gm_models, [])

        # 2) Unset DEEPSEEK_API_KEY silently falls back to gemini-4-hydrogen
        ds_models.clear()
        with patch.dict("os.environ", {"DEEPSEEK_API_KEY": ""}, clear=False):
            out2, used2 = call_gemini_with_fallback(
                cfg, "gem-test-key", "hi", _deepseek_caller=fake_ds, _json_caller=fake_gm, _sleep_fn=lambda _: None
            )
        self.assertEqual(out2, {"primary": "gemini"})
        self.assertEqual(used2, "gemini-4-hydrogen")
        self.assertEqual(ds_models, [])

        # 3) HTTP 503 retries max 1 time per model before fast switching to next fallback model
        seq: list[str] = []

        def failing_503(_k: str, m: str, _p: str, _t: int, **_kw):
            seq.append(m)
            if m in {"deepseek-flash", "gemini-4-hydrogen"}:
                raise urllib.error.HTTPError("https://example.com", 503, "Service Unavailable", {}, None)
            return {"recovered": m}

        sleeps: list[float] = []
        with patch.dict("os.environ", {"DEEPSEEK_API_KEY": "ds-test-key"}, clear=False):
            out3, used3 = call_gemini_with_fallback(
                cfg,
                "gem-test-key",
                "hi",
                _deepseek_caller=failing_503,
                _json_caller=failing_503,
                _sleep_fn=lambda s: sleeps.append(s),
            )
        self.assertEqual(out3, {"recovered": "gemini-3.8-flash"})
        self.assertEqual(used3, "gemini-3.8-flash")
        self.assertEqual(seq, ["deepseek-flash", "deepseek-flash", "gemini-4-hydrogen", "gemini-4-hydrogen", "gemini-3.8-flash"])
        self.assertEqual(sleeps, [2, 2])

    def test_listening_per_question_audio_and_standalone_speaking_panel(self) -> None:
        v2_frame = bytes((0xFF, 0xF3, 0x64, 0xC0)) + b"\x33" * (144 - 4)

        class _FakeTtsComm:
            def __init__(self, text: str, voice: str, rate: str = "+0%") -> None:
                self.text = text
                self.voice = voice

            async def save(self, out_path: str) -> None:
                Path(out_path).write_bytes(v2_frame * 15)

        pack = fallback_study_pack("2026-12-19", "N5-starter", japanese_week=1)
        pack["toefl_listening"] = {
            "part": "Short Conversation",
            "part_label": "Campus Conv",
            "title": "Lab & Library",
            "scenario_cn": "两段校园对话",
            "speakers": [
                {"id": "A", "role": "Staff", "gender": "female"},
                {"id": "B", "role": "Student", "gender": "male"},
            ],
            "lines": [
                {"speaker": "A", "text": "Line zero about lab checkout.", "pause_after": "normal"},
                {"speaker": "B", "text": "Line one confirming checkout.", "pause_after": "topic"},
                {"speaker": "A", "text": "Line two about library hours.", "pause_after": "normal"},
            ],
        }
        pack["listening_quiz"] = [
            {
                "question": "[Gist] Question one?",
                "options": ["A", "B", "C", "D"],
                "answer_index": 0,
                "explanation_cn": "解释 1",
                "replay_line_indices": [0],
            },
            {
                "question": "[Detail] Question two?",
                "options": ["A", "B", "C", "D"],
                "answer_index": 1,
                "explanation_cn": "解释 2",
                "replay_line_indices": [1],
            },
            {
                "question": "[Function] Question three?",
                "options": ["A", "B", "C", "D"],
                "answer_index": 2,
                "explanation_cn": "解释 3",
                "replay_line_indices": [2],
            },
        ]
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            fake_mod = type("EdgeTtsMod", (), {"Communicate": _FakeTtsComm})
            with patch.dict("sys.modules", {"edge_tts": fake_mod}):
                staged, _ = stage_english_toefl_audio(proj / "site", pack, "2026-12-19")
            lq = staged["listening_quiz"]
            self.assertEqual([q["audio_url"] for q in lq], [
                "audio/listening_q1.mp3",
                "audio/listening_q2.mp3",
                "audio/listening_q3.mp3",
            ])
            for idx in range(1, 4):
                self.assertTrue((proj / "site" / "audio" / f"listening_q{idx}.mp3").exists())
            self.assertEqual([ln["text"] for ln in lq[0]["transcript_lines"]], ["Line zero about lab checkout."])
            self.assertEqual([ln["text"] for ln in lq[2]["transcript_lines"]], ["Line two about library hours."])

            html = write_local_site(proj, "site", "2026-12-19", [], None, None, study_pack=staged).read_text(encoding="utf-8")
            self.assertIn('src="audio/listening_q1.mp3"', html)
            self.assertIn('src="audio/listening_q2.mp3"', html)
            self.assertIn('src="audio/listening_q3.mp3"', html)
            self.assertIn("展开本题原文", html)
            en_start = html.index('id="panel-english"')
            jp_start = html.index('id="panel-japanese"')
            en_html = html[en_start:jp_start]
            read_start = en_html.index('data-subtab-panel="english" data-subtab-key="reading"')
            listen_start = en_html.index('data-subtab-panel="english" data-subtab-key="listen"')
            out_start = en_html.index('data-subtab-panel="english" data-subtab-key="en_output"')
            sp_start = en_html.index('data-subtab-panel="english" data-subtab-key="speaking"')
            ext_start = en_html.index('data-subtab-panel="english" data-subtab-key="extensive"')
            self.assertLess(read_start, listen_start)
            self.assertLess(listen_start, out_start)
            self.assertLess(out_start, sp_start)
            self.assertLess(sp_start, ext_start)
            listen_html = en_html[listen_start:out_start]
            sp_html = en_html[sp_start:ext_start]
            self.assertNotIn('id="panel-speaking"', html)
            self.assertNotIn('data-tab="speaking"', html)
            self.assertNotIn('id="en-repeat-drawer"', listen_html)
            self.assertNotIn('id="en-interview-drawer"', listen_html)
            self.assertIn('id="en-repeat-drawer"', sp_html)
            self.assertIn('id="en-interview-drawer"', sp_html)
            self.assertIn('id="speaking-mark-done-btn"', sp_html)

            legacy_pack = fallback_study_pack("2026-12-19", "N5-starter", japanese_week=1)
            legacy_pack["listening_quiz"][0].pop("audio_url", None)
            legacy_pack["listening_quiz"][0]["replay_start_sec"] = 0.0
            legacy_pack["listening_quiz"][0]["replay_end_sec"] = 4.2
            legacy_html = write_local_site(proj, "legacy_site", "2026-12-19", [], None, None, study_pack=legacy_pack).read_text(encoding="utf-8")
            self.assertIn("重听整段片段", legacy_html)

    def test_backend_hardening_thought_filter_auth_snapshot_reuse_and_pruning(self) -> None:
        from dataclasses import replace
        from datetime import timedelta
        from digest_app.llm_client import _extract_json_text
        from digest_app.learning import fetch_live_weak_profile
        from digest_app.service import (
            _build_snapshot_config_sig,
            _save_today_audio_cache,
            run_refresh,
        )

        # 1) _extract_json_text ignores thinking-model thought parts
        payload = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"thought": True, "text": "Let me think carefully {bad json}"},
                            {"text": '{"ok": true, "score": 5}'},
                        ]
                    }
                }
            ]
        }
        self.assertEqual(json.loads(_extract_json_text(payload)), {"ok": True, "score": 5})

        # 2) fetch_live_weak_profile sends Authorization Bearer header when SITE_ACCESS_TOKEN is set
        captured_headers: dict[str, str] = {}

        class _FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self) -> bytes:
                return json.dumps({"recent_en_metrics": []}).encode("utf-8")

        def _fake_urlopen(req, timeout=8):
            for k, v in req.header_items():
                captured_headers[k.lower()] = v
            return _FakeResp()

        with patch.dict("os.environ", {"SITE_ACCESS_TOKEN": "tok-xyz"}), patch(
            "digest_app.learning.urllib.request.urlopen", side_effect=_fake_urlopen
        ):
            fetch_live_weak_profile("https://example.test", "2026-12-24")
        self.assertEqual(captured_headers.get("authorization"), "Bearer tok-xyz")

        # 3) Storage snapshot round-trip + pruning + run_refresh(reuse_today=True)
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            cfg = AppConfig.load(Path(__file__).resolve().parents[1])
            cfg = replace(
                cfg,
                project_dir=proj,
                cloudflare_pages_enabled=False,
                local_site_directory="site",
            )
            today = datetime.now().astimezone().strftime("%Y-%m-%d")
            db_path = proj / "data" / "daily_brief.db"
            with Storage(db_path) as st:
                # Seed old & recent rows for pruning checks
                st.save_study_pack("2026-10-01", {"date": "2026-10-01"})
                st.save_study_pack("2026-12-20", {"date": "2026-12-20"})
                st.save_daily_snapshot("2026-12-01", {"run_date": "2026-12-01"})
                self.assertEqual(st.prune_old_study_packs("2026-11-09"), 1)
                self.assertEqual(st.prune_old_daily_snapshots("2026-12-17"), 1)
                self.assertIsNone(st.load_daily_snapshot("2026-12-01"))

                # Seed learning_history pruning
                with st.connection:
                    st.connection.execute(
                        "INSERT INTO learning_history (url_key, title, source, kind, selected_at) VALUES (?, ?, ?, ?, ?)",
                        ("old_k", "Old", "Src", "reading", "2025-01-01T00:00:00Z"),
                    )
                    st.connection.execute(
                        "INSERT INTO learning_history (url_key, title, source, kind, selected_at) VALUES (?, ?, ?, ?, ?)",
                        ("new_k", "New", "Src", "reading", datetime.now(timezone.utc).isoformat()),
                    )
                self.assertEqual(
                    st.prune_old_learning_history(datetime.now(timezone.utc) - timedelta(days=180)),
                    1,
                )
                self.assertEqual(st.learning_seen_keys(), {"new_k"})

                # Seed today's valid snapshot + daily & drill audio caches
                pack = fallback_study_pack(
                    today, cfg.learning_japanese_level, japanese_week=cfg.learning_japanese_week
                )
                pack["jp_translation"][0]["audio_path"] = "audio/jp_trans_0.mp3"
                pack["jp_quick_response"] = [
                    {
                        "prompt_jp": "いま何時ですか。",
                        "prompt_audio_path": "audio/jp_qr_0_prompt.mp3",
                        "options": ["三時です。", "学校です。"],
                        "option_audio_paths": [
                            "audio/jp_qr_0_opt_0.mp3",
                            "audio/jp_qr_0_opt_1.mp3",
                        ],
                        "answer_index": 0,
                    }
                ]
                pack["jp_drill_audio_map"] = {"たべます": "audio/jp_drill_abc123.mp3"}
                audio_dir = proj / "site" / "audio"
                audio_dir.mkdir(parents=True, exist_ok=True)
                for fname in (
                    "jp_trans_0.mp3",
                    "jp_qr_0_prompt.mp3",
                    "jp_qr_0_opt_0.mp3",
                    "jp_qr_0_opt_1.mp3",
                ):
                    (audio_dir / fname).write_bytes(b"MP3DATA" * 40)
                _save_today_audio_cache(proj / "site", proj / "data" / "today_audio_cache", today)
                drill_cache = proj / "data" / "jp_drill_audio_cache"
                drill_cache.mkdir(parents=True, exist_ok=True)
                (drill_cache / "jp_drill_abc123.mp3").write_bytes(b"DRILLMP3" * 40)
                for fname in (
                    "jp_trans_0.mp3",
                    "jp_qr_0_prompt.mp3",
                    "jp_qr_0_opt_0.mp3",
                    "jp_qr_0_opt_1.mp3",
                ):
                    (audio_dir / fname).unlink()

                st.save_daily_snapshot(
                    today,
                    {
                        "run_date": today,
                        "config_sig": _build_snapshot_config_sig(cfg),
                        "articles": [],
                        "market_snapshot": None,
                        "learning_snapshot": None,
                        "study_pack": pack,
                        "used_learning_keys": [],
                        "prev_primary_source": "",
                        "prev_reading_source": "",
                        "news_takeaways": [],
                        "recent_shown_news_keys": {},
                    },
                )

                with patch("digest_app.service._collect") as mock_collect, patch(
                    "digest_app.service.generate_daily_study_pack"
                ) as mock_gen:
                    res = run_refresh(cfg, st, reuse_today=True)
                self.assertTrue(res.completed)
                self.assertTrue(res.site_written)
                mock_collect.assert_not_called()
                mock_gen.assert_not_called()
                for fname in (
                    "jp_trans_0.mp3",
                    "jp_qr_0_prompt.mp3",
                    "jp_qr_0_opt_0.mp3",
                    "jp_qr_0_opt_1.mp3",
                    "jp_drill_abc123.mp3",
                ):
                    self.assertTrue((audio_dir / fname).is_file(), fname)

                # Config mismatch (learning week OR news feed change) falls back to full build
                mismatched_cfg = replace(cfg, learning_japanese_week=cfg.learning_japanese_week + 1)
                with patch("digest_app.service._collect") as mock_collect, patch(
                    "digest_app.service._build_site"
                ) as mock_build:
                    run_refresh(mismatched_cfg, st, reuse_today=True)
                mock_collect.assert_called_once()
                mock_build.assert_called_once()

                news_changed_cfg = replace(
                    cfg,
                    sources=(
                        *cfg.sources,
                        {"name": "New Feed", "url": "https://example.test/rss.xml", "category": "AI与工程"},
                    ),
                )
                with patch("digest_app.service._collect") as mock_collect, patch(
                    "digest_app.service._build_site"
                ) as mock_build:
                    run_refresh(news_changed_cfg, st, reuse_today=True)
                mock_collect.assert_called_once()
                mock_build.assert_called_once()

                # Missing cached QR option audio falls back to full build
                (proj / "data" / "today_audio_cache" / today / "jp_qr_0_opt_1.mp3").unlink()
                with patch("digest_app.service._collect") as mock_collect, patch(
                    "digest_app.service._build_site"
                ) as mock_build:
                    run_refresh(cfg, st, reuse_today=True)
                mock_collect.assert_called_once()
                mock_build.assert_called_once()


if __name__ == "__main__":
    unittest.main()
