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


class SiteRenderingTests(unittest.TestCase):
    def test_local_site_options(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            yesterday = fallback_study_pack("2026-10-20")
            path = write_local_site(
                Path(temp_dir),
                "site",
                "2026-10-21",
                [
                    {
                        "category": "AI与工程",
                        "display_title": "Test News",
                        "display_summary": "Test summary",
                        "original_title": "Original Tech Headline",
                        "original_summary": "Original English paragraph preserved.",
                        "url": "https://example.com/news",
                    }
                ],
                None,
                {
                    "listening_options": [
                        {
                            "title": "Listening A",
                            "url": "https://breakingnewsenglish.com/2612/261210-test.html",
                            "audio_url": "https://breakingnewsenglish.com/2612/261210-test.mp3",
                            "local_audio_path": "audio/today.mp3",
                            "transcript": "Full transcript paragraph one for blind listening review.",
                            "source": "Breaking News English",
                            "level": "B1",
                            "summary_cn": "听力摘要 A",
                            "summary_en": "Listening A",
                            "keywords": ["listen"],
                        },
                        {
                            "title": "The Economist Video",
                            "url": "https://www.youtube.com/watch?v=econ1234567",
                            "source": "The Economist (YouTube)",
                            "level": "B2-C1",
                            "media_type": "video",
                            "captions": True,
                            "proxy_required": True,
                            "summary_cn": "视频摘要 B",
                            "summary_en": "Video B",
                            "keywords": ["economy"],
                        },
                        {
                            "title": "TED-Ed Video",
                            "url": "https://www.youtube.com/watch?v=test1234567",
                            "source": "TED-Ed (YouTube)",
                            "level": "B2",
                            "media_type": "video",
                            "captions": True,
                            "proxy_required": True,
                            "summary_cn": "视频摘要 C",
                            "summary_en": "Video C",
                            "keywords": ["video"],
                        },
                    ],
                    "reading_options": [
                        {
                            "title": "Article A",
                            "url": "https://example.com/article-a",
                            "source": "Read A",
                            "level": "B1",
                            "summary_cn": "文章摘要 A",
                            "summary_en": "Article A",
                            "keywords": ["read"],
                        },
                        {
                            "title": "Article B",
                            "url": "https://example.com/article-b",
                            "source": "Read B",
                            "level": "B2",
                            "summary_cn": "文章摘要 B",
                            "summary_en": "Article B",
                            "keywords": ["story"],
                        },
                    ],
                },
                yesterday_pack=yesterday,
            )
            html = path.read_text(encoding="utf-8")
            self.assertIn("Daily Brief", html)
            self.assertIn("noindex", html)
            self.assertIn("The Economist (YouTube)", html)
            self.assertIn("TED-Ed (YouTube)", html)
            self.assertIn("逐字稿 / 多语速精听原页", html)
            self.assertIn("含完整分级逐字稿 + 多语速", html)
            self.assertIn("打开原视频 (开启 CC 字幕) ↗", html)
            self.assertIn("原视频 · 带 CC 英文字幕", html)
            self.assertIn("需代理打开", html)
            self.assertNotIn("<iframe", html.lower())
            self.assertNotIn("ytimg.com", html.lower())
            self.assertIn("Read B", html)
            self.assertIn(">Today<", html)
            self.assertIn(">Review<", html)
            self.assertIn(">English<", html)
            self.assertIn(">Japanese<", html)
            self.assertIn(">News<", html)
            self.assertNotIn("昨日回译验收", html)
            self.assertIn('id="panel-review"', html)
            self.assertIn('id="review-empty-state"', html)
            app_js = next((Path(temp_dir) / "site" / "assets").glob("app.*.js")).read_text(encoding="utf-8")
            self.assertIn("db_study_history_v1", app_js)
            self.assertIn('preload="none"', html)
            self.assertIn('src="audio/today.mp3"', html)
            self.assertNotIn("https://blocked.example/audio-b.mp3", html)
            self.assertIn("https://www.youtube.com/watch?v=econ1234567", html)
            self.assertIn('id="en-step-warmup"', html)
            self.assertIn('id="en-start-blind"', html)
            self.assertIn('id="jp-step-warmup"', html)
            self.assertIn('id="jp-start-blind"', html)
            self.assertIn('dataset.locked = "1"', app_js)
            self.assertIn("el.disabled = true", app_js)
            self.assertIn("data-news-cat=", html)
            self.assertIn("Original Tech Headline", html)
            self.assertIn("Original English paragraph preserved.", html)
            self.assertIn("data-quiz-id=\"en_listen\"", html)
            self.assertIn("data-quiz-id=\"en_read\"", html)
            self.assertIn("toefl-quiz-gate", html)
            self.assertNotIn("id=\"blanks-score\"", html)
            self.assertIn('id="grade-en-btn"', html)
            self.assertIn('id="en-grade-result"', html)
            self.assertIn('data-jp-grade-idx="0"', html)
            self.assertIn('"/api/grade"', app_js)
            self.assertIn("renderGradeResult", app_js)
            self.assertIn("cursorDate = addDays(cursorDate, -1)", app_js)
            self.assertIn("pruneEphemeralStorage", app_js)
            self.assertIn('id="export-study-data"', html)
            self.assertIn('id="export-anki-tsv"', html)
            self.assertIn('id="import-study-file"', html)
            self.assertNotIn("T00:00:00", app_js)
            self.assertIn("blind-check-box", html)
            self.assertIn("Full transcript paragraph one for blind listening review.", html)
            for leak in ("已锁定", "选后锁定", "首次计分", "锁定防改", "已真实录入", "不自动冒出"):
                self.assertNotIn(leak, html)
            self.assertIn("data-phon-card=\"0\"", html)
            self.assertIn("toggle-ruby", html)
            latest_json = json.loads(
                (Path(temp_dir) / "site" / "latest.json").read_text(encoding="utf-8")
            )
            self.assertIn("today_prompts", latest_json)
            self.assertEqual(latest_json["today_prompts"]["date"], "2026-10-21")
            study_pack_json = json.loads(
                (Path(temp_dir) / "site" / "study_pack.json").read_text(encoding="utf-8")
            )
            self.assertEqual(study_pack_json["date"], "2026-10-21")
            for key in (
                "en_translation",
                "jp_translation",
                "listening_collocations",
                "writing_blocks",
                "jp_dialogue",
                "jp_phonetics",
            ):
                self.assertIn(key, study_pack_json)
            snapshot_json = json.loads(
                (Path(temp_dir) / "site" / "learning_snapshot.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(len(snapshot_json["listening_options"]), 3)
            self.assertEqual(len(snapshot_json["reading_options"]), 2)

    def test_live_seen_learning_keys_and_headers(self) -> None:
        class _FakeJsonResp:
            def __init__(self, obj: dict) -> None:
                self._raw = json.dumps(obj).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self) -> "_FakeJsonResp":
                return self

            def __exit__(self, *args: object) -> None:
                return None

        # Case 1: New day merges used_learning_keys + today_learning_keys
        with patch(
            "digest_app.learning.urllib.request.urlopen",
            return_value=_FakeJsonResp(
                {
                    "date": "2026-12-14",
                    "used_learning_keys": ["old-1"],
                    "today_learning_keys": ["day1-a", "day1-b"],
                    "last_primary_source": "BBC 6 Minute English",
                }
            ),
        ):
            prior, seen, last_src, _, _ = fetch_live_site_meta(
                "https://daily-brief.test", "2026-12-15"
            )
        self.assertEqual(prior, ["old-1", "day1-a", "day1-b"])
        self.assertEqual(seen, {"old-1", "day1-a", "day1-b"})
        self.assertEqual(last_src, "BBC 6 Minute English")

        # Case 2: Same-day rerun keeps prior used_learning_keys without excluding today's items
        with patch(
            "digest_app.learning.urllib.request.urlopen",
            return_value=_FakeJsonResp(
                {
                    "date": "2026-12-15",
                    "used_learning_keys": ["old-1"],
                    "today_learning_keys": ["today-x"],
                    "last_primary_source": "BBC Real Easy English",
                    "prev_primary_source": "BBC 6 Minute English",
                }
            ),
        ):
            prior_same, seen_same, last_same, _, _ = fetch_live_site_meta(
                "https://daily-brief.test", "2026-12-15"
            )
        self.assertEqual(prior_same, ["old-1"])
        self.assertEqual(seen_same, {"old-1"})
        self.assertEqual(last_same, "BBC 6 Minute English")

        # Case 3: Migration when live latest.json has no keys -> falls back to learning_snapshot.json
        def _fake_urlopen(req, timeout=10):  # type: ignore[no-untyped-def]
            if req.full_url.endswith("/latest.json"):
                return _FakeJsonResp({"date": "2026-12-14"})
            return _FakeJsonResp(
                {"listening_options": [{"url_key": "migrated-listen"}], "reading_options": [{"url_key": "migrated-read"}]}
            )

        with patch("digest_app.learning.urllib.request.urlopen", side_effect=_fake_urlopen):
            prior_mig, seen_mig, _, _, _ = fetch_live_site_meta(
                "https://daily-brief.test", "2026-12-15"
            )
        self.assertEqual(seen_mig, {"migrated-listen", "migrated-read"})
        self.assertEqual(prior_mig, ["migrated-listen", "migrated-read"])

    def test_pwa_assets_and_cloud_sync_hooks(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            index_path = write_local_site(
                proj,
                "site",
                "2026-12-15",
                [],
                None,
                None,
            )
            site_dir = index_path.parent
            manifest_path = site_dir / "manifest.json"
            svg_path = site_dir / "icon.svg"
            png_path = site_dir / "apple-touch-icon.png"
            self.assertTrue(manifest_path.exists())
            self.assertTrue(svg_path.exists())
            self.assertTrue(png_path.exists())

            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest.get("display"), "standalone")
            png_bytes = png_path.read_bytes()
            self.assertTrue(png_bytes.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertEqual(png_bytes[12:16], b"IHDR")
            width = int.from_bytes(png_bytes[16:20], "big")
            height = int.from_bytes(png_bytes[20:24], "big")
            self.assertEqual((width, height), (180, 180))

            html = index_path.read_text(encoding="utf-8")
            self.assertIn("manifest.json", html)
            self.assertIn("apple-mobile-web-app-capable", html)
            self.assertIn("apple-touch-icon.png", html)
            self.assertIn("cloud-sync-pill", html)
            app_js = next((Path(temp_dir) / "site" / "assets").glob("app.*.js")).read_text(encoding="utf-8")
            self.assertIn("/api/sync", app_js)

    def test_english_panel_renders_toefl_labels_and_blind_listen_gate(self) -> None:
        pack = fallback_study_pack("2026-12-17", "N5-starter")
        with tempfile.TemporaryDirectory() as temp_dir:
            html = write_local_site(
                Path(temp_dir),
                "site",
                "2026-12-17",
                [],
                None,
                None,
                study_pack=pack,
            ).read_text(encoding="utf-8")
        self.assertIn("托福", html)
        self.assertIn("toefl-flow-tip", html)
        self.assertIn('<details class="reveal-box toefl-quiz-gate">', html)
        self.assertIn("盲听并记笔记完成后，点击展开 4 道托福听力题", html)
        self.assertIn("英语核心词汇 15 新词", html)
        self.assertNotIn('id="blanks-score"', html)
        self.assertNotIn('class="blank-card"', html)
        self.assertNotIn("雅思", html)
        js = load_app_script()
        self.assertIn("details.toefl-quiz-gate", js)
        self.assertIn("if (enl.blankTotal > 0)", js)

    def test_today_panel_renders_task_sub_progress_holders(self) -> None:
        pack = fallback_study_pack("2026-12-17", "N5-starter")
        html = _today_panel_html("2026-12-17", pack)
        for key in ("en_reading", "en_listen", "en_output", "en_speaking", "jp_read", "jp_grammar", "jp_output", "jp_listen"):
            self.assertIn(f'data-task-progress="{key}"', html)

    def test_app_js_checkin_rules_no_premature_completion(self) -> None:
        js = load_app_script()
        self.assertIn("function getEnReadingProgress()", js)
        self.assertIn("function getEnListenProgress()", js)
        self.assertIn("function getEnOutputProgress()", js)
        self.assertIn("function getJpReadProgress()", js)
        self.assertIn("function getJpGrammarProgress()", js)
        self.assertIn("function getJpOutputProgress()", js)
        self.assertIn("function getJpListenProgress()", js)
        self.assertIn("function updateSubtabNextCtas(", js)
        self.assertIn("function renderTaskSubProgress()", js)
        self.assertIn("rounds_completed", js)
        self.assertIn("isJpSentencesSubmittedToday", js)
        self.assertIn("commitTranslationDecision", js)
        self.assertNotIn("dailyChecks.length || 9", js)
        self.assertNotIn(
            'if (allowAutoComplete && quizId === "en_listen" && cards.length > 0 && locked === cards.length) {\n        markTaskCompleted("en_input");',
            js,
        )
        self.assertNotIn(
            'if (fromDrillDone) {\n        markTaskCompleted("jp_grammar");',
            js,
        )
        self.assertIn('else if (quizId === "en_read")', js)
        self.assertIn("maybeCompleteEnListen(allowAutoComplete)", js)
        self.assertIn("maybeCompleteEnReading(allowAutoComplete)", js)
        self.assertIn("maybeCompleteJpRead(allowAutoComplete)", js)
        self.assertIn("maybeCompleteJpListen(allowAutoComplete)", js)

    def test_workflow_push_paths_and_build_version_linkage(self) -> None:
        import yaml

        wf_path = PROJECT_DIR / ".github" / "workflows" / "daily-refresh.yml"
        workflow = yaml.safe_load(wf_path.read_text(encoding="utf-8"))
        # PyYAML parses YAML 1.1 unquoted `on:` as boolean True unless quoted
        triggers = workflow.get("on") or workflow.get(True) or {}
        self.assertIn("schedule", triggers)
        self.assertIn("workflow_dispatch", triggers)
        self.assertIn("push", triggers)
        push_cfg = triggers["push"]
        self.assertIn("main", push_cfg.get("branches", []))
        push_paths = push_cfg.get("paths", [])
        import fnmatch
        for critical in (
            "digest_app/local_site.py",
            "digest_app/web_assets/modules/00_boot_nav.js",
            "digest_app/ai_study.py",
            "functions/api/sync.js",
        ):
            self.assertTrue(
                any(
                    critical == pat
                    or (pat.endswith("/**") and critical.startswith(pat[:-2]))
                    or fnmatch.fnmatch(critical, pat)
                    for pat in push_paths
                ),
                f"{critical} not covered by {push_paths}",
            )
        # Markdown docs must NOT trigger heavy rebuilds
        for p in push_paths:
            self.assertFalse(p.endswith(".md"))

        env_cfg = workflow["jobs"]["refresh-and-publish"]["env"]
        self.assertEqual(env_cfg.get("BUILD_SHA"), "${{ github.sha }}")
        self.assertEqual(env_cfg.get("GEMINI_API_KEY"), "${{ secrets.GEMINI_API_KEY }}")

        with tempfile.TemporaryDirectory() as temp_dir, patch.dict(
            "os.environ", {"BUILD_SHA": "abc1234567890"}
        ):
            proj = Path(temp_dir)
            index_path = write_local_site(
                proj,
                "site",
                "2026-12-17",
                [],
                None,
                None,
                study_pack=fallback_study_pack("2026-12-17"),
            )
            html = index_path.read_text(encoding="utf-8")
            self.assertIn('<meta name="build-version" content="abc123456789">', html)
            self.assertIn('/manifest.json?v=abc123456789', html)
            self.assertIn('/icon.svg?v=abc123456789', html)
            self.assertIn('/apple-touch-icon.png?v=abc123456789', html)
            for asset in ("manifest.json", "icon.svg", "apple-touch-icon.png"):
                self.assertTrue((proj / "site" / asset).exists())
            latest = json.loads((proj / "site" / "latest.json").read_text(encoding="utf-8"))
            self.assertEqual(latest["build_version"], "abc123456789")

    def test_reading_paragraph_anchors_and_clickable_jump_badges(self) -> None:
        pack = fallback_study_pack("2026-12-16", "N5-starter")
        pack["reading_passage"] = {
            "task_type": "academic_passage",
            "title": "Anchored Passage",
            "topic_cn": "锚点测试",
            "paragraphs": ["First para text here.", "Second para target text here."],
        }
        pack["reading_quiz"][0]["paragraph_ref"] = "P2"
        with tempfile.TemporaryDirectory() as td:
            snap = {
                "reading_options": [],
                "listening_options": [],
            }
            html = write_local_site(
                Path(td), "site", "2026-12-16", [], None, snap, study_pack=pack
            ).read_text(encoding="utf-8")
        self.assertIn('<p id="reading-para-1" data-para-index="1"><span class="para-num">P1</span> First para text here.</p>', html)
        self.assertIn('<p id="reading-para-2" data-para-index="2"><span class="para-num">P2</span> Second para target text here.</p>', html)
        jump_btn = '<button type="button" class="para-ref-badge" data-jump-para="2">定位: P2</button>'
        self.assertIn(jump_btn, html)
        # Paragraph ref badge must live inside hidden .quiz-feedback (revealed only after answering)
        q0_start = html.index('data-quiz-card="en_read-0"')
        q0_opts = html.index('<div class="quiz-options">', q0_start)
        q0_fb = html.index('<div class="quiz-feedback" hidden>', q0_start)
        q0_jump = html.index(jump_btn, q0_start)
        self.assertGreater(q0_jump, q0_fb)
        self.assertNotIn("定位: P", html[q0_start:q0_opts])

        # Part B: Verify external hashed sync_merge precedes app.js, config JSON is present, & IIFE executes in Node
        import re

        sync_match = re.search(r'<script src="(/assets/sync_merge\.[0-9a-f]+\.js)" defer></script>', html)
        jp_banks_match = re.search(r'<script src="(/assets/jp_banks\.[0-9a-f]+\.js)" defer></script>', html)
        app_match = re.search(r'<script src="(/assets/app\.[0-9a-f]+\.js)" defer></script>', html)
        self.assertIsNotNone(sync_match)
        self.assertIsNotNone(jp_banks_match)
        self.assertIsNotNone(app_match)
        self.assertLess(sync_match.start(), app_match.start())
        self.assertLess(jp_banks_match.start(), app_match.start())
        self.assertIn('<script id="daily-brief-config" type="application/json">', html)
        self.assertEqual(re.findall(r"<script>(.*?)</script>", html, re.S), [])
        from digest_app.local_site import SYNC_MERGE_IIFE_JS

        iife_script = SYNC_MERGE_IIFE_JS
        verify_script = (
            iife_script
            + '\nconst assert = require("node:assert/strict");'
            + '\nassert.equal(typeof globalThis.__SYNC_MERGE__.mergeDailyProgress, "function");'
            + '\nassert.equal(typeof globalThis.__SYNC_MERGE__.previewFsrsIntervals, "function");'
            + '\nassert.equal(typeof globalThis.__SYNC_MERGE__.scheduleFsrsCard, "function");'
            + '\nassert.equal(typeof globalThis.__SYNC_MERGE__.compareReviewCards, "function");'
            + '\nassert.equal(typeof globalThis.__SYNC_MERGE__.buildAnkiTsv, "function");'
            + '\nconst res = globalThis.__SYNC_MERGE__.computeEnInputProgress({listenDone: 4, listenTotal: 4, blankDone: 0, listeningBlanks: [], readDone: 4, readTotal: 4});'
            + '\nassert.equal(res.allDone, true);'
        )
        node_check = subprocess.run(
            ["node", "-"],
            input=verify_script,
            cwd=PROJECT_DIR,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(node_check.returncode, 0, msg=node_check.stderr or node_check.stdout)

    def test_round3_today_eight_tasks_and_reading_quiz_count_unified(self) -> None:
        from digest_app.local_site import DAILY_TASKS, TASK_JUMP_TARGETS
        from digest_app.render.helpers import CANONICAL_EXAM_FLOW

        total = len(DAILY_TASKS)
        task_keys = [k for k, _ in DAILY_TASKS]
        self.assertEqual(
            task_keys,
            [
                "en_reading", "en_listen", "en_output", "en_speaking", "en_vocab",
                "jp_read", "jp_grammar", "jp_output", "jp_listen", "jp_vocab",
            ],
        )
        for group, flow in CANONICAL_EXAM_FLOW.items():
            for subtab_key, task_key, _ in flow:
                self.assertEqual(TASK_JUMP_TARGETS[task_key][0], group)
                self.assertEqual(TASK_JUMP_TARGETS[task_key][1], subtab_key)

        pack = fallback_study_pack("2026-12-16", "N5-starter", japanese_week=1)
        self.assertEqual(_expected_reading_tags("2026-12-16"), READING_REQUIRED_TAGS)
        self.assertEqual(len(_expected_reading_tags("2026-12-16")), 4)
        self.assertEqual(len(_expected_reading_tags("2026-12-17")), 4)

        rq_prompt_acad = _build_stage2_reading_quiz_prompt("2026-12-16", "Title", "[P1] Academic prose.")
        self.assertIn("Generate EXACTLY 4 4-option MCQs", rq_prompt_acad)
        self.assertIn("[Negative Factual]", rq_prompt_acad)
        self.assertNotIn("[Rhetorical Purpose]", rq_prompt_acad)

        for bundle in _READING_PASSAGE_ACADEMIC_FALLBACK:
            self.assertEqual(len(bundle["reading_quiz"]), 4)
            passage = _reading_passage_to_numbered_text(bundle["reading_passage"])
            issues = validate_toefl_questions(
                bundle["reading_quiz"],
                quiz_kind="reading",
                source_text=passage,
                expected_tags=READING_REQUIRED_TAGS,
            )
            self.assertEqual(issues, [], f"Academic fallback validation issues: {issues}")

        with tempfile.TemporaryDirectory() as td:
            html = write_local_site(Path(td), "site", "2026-12-16", [], None, None, study_pack=pack).read_text(encoding="utf-8")
        self.assertIn(f"今日 {total} 项核心打卡", html)
        self.assertIn(f"今日进度 0 / {total}", html)
        self.assertIn('data-task-key="en_speaking"', html)
        self.assertNotIn('data-tab="speaking"', html)

    def test_phase1_review_filter_quote_bookmark_and_config_external_tasks(self) -> None:
        from digest_app.render.today_review import build_daily_tasks, _review_panel_html

        pack = fallback_study_pack("2026-12-27", "N5-starter", japanese_week=1)
        custom_ext = {
            "en_vocab": {
                "label": "Custom Vocab 30",
                "title": "Custom Vocab 30",
                "desc": "Finish custom vocab deck.",
            },
            "jp_vocab": {
                "label": "Custom JP 10",
                "title": "Custom JP 10",
                "desc": "Finish custom JP deck.",
            },
        }
        with tempfile.TemporaryDirectory() as td:
            html = write_local_site(
                Path(td),
                "site",
                "2026-12-27",
                [],
                None,
                None,
                study_pack=pack,
                external_tasks=custom_ext,
            ).read_text(encoding="utf-8")
        self.assertIn("Custom Vocab 30", html)
        self.assertIn("Custom JP 10", html)
        self.assertIn("Finish custom vocab deck.", html)
        self.assertIn("+ 收藏定位句到复习", html)
        review_html = _review_panel_html("2026-12-27")
        for fkey in ("all", "writing", "en_atomic", "jp_atomic"):
            self.assertIn(f'data-review-filter="{fkey}"', review_html)
        self.assertNotIn('id="review-dedupe-banner"', review_html)
        self.assertNotIn('id="check-review-duplicates"', review_html)
        self.assertIn("导出 / 导入学习备份与 Anki 卡片", review_html)
        schema_sql = (Path(__file__).resolve().parents[1] / "schema.sql").read_text(encoding="utf-8")
        sync_js = (Path(__file__).resolve().parents[1] / "functions" / "api" / "sync.js").read_text(encoding="utf-8")
        self.assertIn("card_payload TEXT", schema_sql)
        self.assertIn("card_payload TEXT", sync_js)
        self.assertIn("近 14 天做题数据汇总", html)
        self.assertNotIn("每 14 天自动清理", review_html)
        self.assertNotIn("免 Azure", html)
        self.assertNotIn("拆骨批改", html)
        self.assertNotIn("2026 新制", html)

        # Clean task titles without redundant parenthetical counts
        empty_tasks = dict(build_daily_tasks({}, external_tasks=custom_ext))
        self.assertEqual(empty_tasks["en_listen"], "英语听力精练")
        self.assertEqual(empty_tasks["jp_grammar"], "日语语法·拼句")
        full_tasks = dict(build_daily_tasks(pack, external_tasks=custom_ext))
        self.assertEqual(full_tasks["en_listen"], "英语听力精练")
        self.assertEqual(full_tasks["jp_grammar"], "日语语法·拼句")
        self.assertIn("Japanese 日语精练", html)
        self.assertNotIn("Japanese 日语辨音造句", html)
        # Anti-spoiler & cleaned English panel copy
        self.assertNotIn("audio-tag", html)
        self.assertNotIn("纯人声托福精听", html)
        self.assertNotIn("完整精读正文", html)
        self.assertNotIn("编译报错", html)
        self.assertNotIn("编译自检", html)
        self.assertIn("高频动宾 / 介词词块", html)
        self.assertIn("拓展 (", html)
        self.assertNotIn("泛听泛读拓展 (", html)
        self.assertIn("秒答掌握 · 仅打卡", html)
        self.assertIn("想巩固 · 4天后复习", html)
        self.assertNotIn('id="complete-en-output"', html)
        self.assertNotIn('id="complete-jp-output"', html)
        self.assertLess(html.index('id="toefl-audio-done-hint"'), html.index('class="reveal-box toefl-quiz-gate"'))
        # Blind-first JP dialogue: quiz renders before collapsed #jp-dialogue-reveal
        self.assertIn('id="jp-dialogue-reveal"', html)
        self.assertLess(html.index('data-quiz-card="jp_dlg-0"'), html.index('id="jp-dialogue-reveal"'))
        self.assertIn("帰る(かえる)・走る(はしる)・入る(はいる)・切る(きる)・知る(しる)・要る(いる)・滑る(すべる)", html)
        self.assertIn("ある → ない", html)
        self.assertIn("有名(ゆうめい)", html)
        self.assertIn('class="jp-cheat-list"', html)
        self.assertIn("刷满 1 轮（10 题）即完成今日打卡", html)
        # N4 cheat drawer title & N4 drill filter buttons
        from digest_app.render.japanese_panel import _japanese_panel_html
        n4_pack = fallback_study_pack("2026-12-27", "N4", japanese_week=1)
        n4_html = _japanese_panel_html("2026-12-27", n4_pack)
        self.assertIn("N4 助词意象 &amp; 动词变形速查抽屉", n4_html)
        self.assertIn('data-drill-week="n4_pot_vol"', n4_html)
        self.assertIn('data-drill-week="n4_ba"', n4_html)
        self.assertIn('data-drill-week="n4_pass_caus"', n4_html)
        self.assertIn('data-drill-week="n4_mix"', n4_html)
        # Synthetic listening card merges part & duration cleanly without studio/level/2026 prefix
        from digest_app.render.english_panel import _learning_item_html
        syn_listen_html = _learning_item_html(
            {
                "title": "Micro Lecture",
                "source": "TOEFL Studio (Pure Voice)",
                "level": "TOEFL 100+",
                "duration": "1:24",
                "toefl_part": "2026 TOEFL · 微型学术讲座（科技与 AI）",
                "is_synthetic_toefl": True,
                "scenario_cn": "SECRET_SCENARIO_SPOILER_XYZ",
                "local_audio_path": "audio/test.mp3",
            },
            "listening",
            allow_audio_player=True,
        )
        self.assertIn("微型学术讲座（科技与 AI） · 1:24", syn_listen_html)
        self.assertNotIn("TOEFL Studio (Pure Voice)", syn_listen_html)
        self.assertNotIn("TOEFL 100+", syn_listen_html)
        self.assertNotIn("2026 TOEFL · ", syn_listen_html)
        self.assertLess(syn_listen_html.index('class="reveal-box blind-check-box"'), syn_listen_html.index("SECRET_SCENARIO_SPOILER_XYZ"))
        self.assertNotIn('id="panel-speaking"', html)
        self.assertIn('data-subtab-group="english" data-subtab-key="speaking"', html)
        self.assertEqual(html.count('class="nav-button'), 5)
        self.assertIn("托福阅读自测（共 4 题）", html)

        # Canonical sub-tab pill order matches Reading->Listening->Writing->Speaking and JP exam order
        import re

        en_strip = re.findall(
            r'class="option-button[^"]*"[^>]*data-subtab-group="english" data-subtab-key="([^"]+)"',
            html,
        )
        jp_strip = re.findall(
            r'class="option-button[^"]*"[^>]*data-subtab-group="japanese" data-subtab-key="([^"]+)"',
            html,
        )
        self.assertEqual(en_strip, ["reading", "listen", "en_output", "speaking", "extensive"])
        self.assertEqual(jp_strip, ["jp_read", "jp_grammar", "jp_output", "jp_listen"])

        # Every rendered EN & JP sub-tab includes exactly one unified bottom next-CTA button
        for group, keys in (("english", en_strip), ("japanese", jp_strip)):
            for key in keys:
                token = f'data-subtab-cta-for="{group}:{key}"'
                self.assertEqual(html.count(token), 1, f"Missing or duplicate CTA for {group}:{key}")
        self.assertNotIn("onclick=", html.lower())

    def test_security_headers_cw_independence_segment_voices_and_workflow_hardening(self) -> None:
        import yaml
        from digest_app.audio_gen import (
            _segment_cue_label,
            assign_segment_voices,
            stitch_toefl_mp3_segments,
        )
        from digest_app.local_site import sanitize_url

        # 1) Independent Complete the Words: never reuses reading_passage paragraphs & keeps prefix >= 3
        reading_text = (
            "Engineers deployed sodium-ion batteries across northern microgrids during prolonged winter storms. "
            "Field measurements demonstrated consistent discharge performance without expensive external heating assemblies throughout subzero evenings. "
            "Municipal operators consequently lowered emergency diesel consumption while maintaining steady residential electricity supplies across remote towns. "
            "Further longitudinal trials are now evaluating recycling pathways for retired cathode modules across regional utility depots."
        )
        cw = build_word_completion_drill(reading_text, "2026-12-19", reading_text=reading_text)
        cw_full = "".join(
            seg["text"] if seg["type"] == "text" else seg["full_word"]
            for seg in cw["segments"]
        )
        self.assertFalse(_ReadingOverlapIndex(reading_text).overlaps(cw_full))
        self.assertGreaterEqual(cw["total_blanks"], 6)
        for seg in cw["segments"]:
            if seg["type"] == "blank":
                self.assertGreaterEqual(len(seg["prefix"]), 3)
                self.assertEqual(seg["prefix"] + seg["answer"], seg["full_word"])

        # 2) _sanitize_listening_question_stem handles punctuation cleanup and en-dash lines
        self.assertEqual(
            _sanitize_listening_question_stem("What does the clerk's response in line 10 ?"),
            "What does the clerk's response?",
        )
        self.assertEqual(
            _sanitize_listening_question_stem("According to line 8, what did the advisor suggest?"),
            "What did the advisor suggest?",
        )
        self.assertEqual(
            _sanitize_listening_question_stem("Based on lines 4–6, why did the lab close?"),
            "Why did the lab close?",
        )
        self.assertEqual(
            _sanitize_listening_question_stem("Why did the student pause (L8–L13)?"),
            "Why did the student pause?",
        )

        # 3) Multi-segment listening voices differ across segments & topic pause >= 2.0s + cue shifts timestamp
        seg_voices = assign_segment_voices(
            [{"id": "A", "role": "Staff", "gender": "female"}, {"id": "B", "role": "Student", "gender": "male"}],
            "2026-12-19",
            2,
        )
        v0 = {s["voice"] for s in seg_voices[0]}
        v1 = {s["voice"] for s in seg_voices[1]}
        self.assertTrue(v0.isdisjoint(v1), f"Expected disjoint segment voices, got {v0} vs {v1}")
        self.assertEqual(seg_voices[0][0]["gender"], "female")
        self.assertEqual(seg_voices[0][1]["gender"], "male")
        self.assertEqual(_segment_cue_label("Short Conversation", 1), "Conversation 2.")
        self.assertEqual(_segment_cue_label("Campus Announcement", 1), "Announcement 2.")
        self.assertEqual(_segment_cue_label("Choose a Response", 2), "Question 3.")

        v2_frame = bytes((0xFF, 0xF3, 0x64, 0xC0)) + b"\x22" * (144 - 4)
        sample_mp3 = v2_frame * 20
        no_cue = stitch_toefl_mp3_segments(
            [
                {"speaker": "A", "pause_after": "topic", "payload": sample_mp3},
                {"speaker": "B", "pause_after": "normal", "payload": sample_mp3},
            ]
        )
        with_cue = stitch_toefl_mp3_segments(
            [
                {"speaker": "A", "pause_after": "topic", "payload": sample_mp3},
                {
                    "speaker": "B",
                    "pause_after": "normal",
                    "payload": sample_mp3,
                    "cue_payload": v2_frame * 10,
                    "cue_pause_sec": 0.55,
                },
            ]
        )
        self.assertIsNotNone(no_cue)
        self.assertIsNotNone(with_cue)
        gap_no_cue = no_cue[1][1]["start_sec"] - no_cue[1][0]["end_sec"]
        gap_with_cue = with_cue[1][1]["start_sec"] - with_cue[1][0]["end_sec"]
        self.assertGreaterEqual(gap_no_cue, 2.0)
        self.assertGreater(gap_with_cue, gap_no_cue + 0.5)

        # 4) URL sanitization + _headers (allows microphone!) + robots.txt + rel="noopener noreferrer"
        self.assertEqual(sanitize_url("javascript:alert(1)"), "")
        self.assertEqual(sanitize_url("vbscript:msgbox(1)"), "")
        self.assertEqual(sanitize_url("data:text/html,<script>alert(1)</script>"), "")
        self.assertEqual(sanitize_url("https://demo.example/path"), "https://demo.example/path")
        self.assertEqual(sanitize_url("blob:https://demo.example/uuid", allow_blob=True), "blob:https://demo.example/uuid")
        self.assertEqual(sanitize_url("blob:https://demo.example/uuid", allow_blob=False), "")

        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            assets_dir = proj / "site" / "assets"
            assets_dir.mkdir(parents=True, exist_ok=True)
            stale_css = assets_dir / "style.deadbeef00.css"
            stale_app = assets_dir / "app.deadbeef00.js"
            stale_css.write_text("/* stale */", encoding="utf-8")
            stale_app.write_text("// stale", encoding="utf-8")

            html_path = write_local_site(
                proj,
                "site",
                "2026-12-19",
                [{"category": "AI", "title": "Safe", "url": "javascript:alert(1)", "summary": "x", "source": "Test"}],
                None,
                None,
                study_pack=fallback_study_pack("2026-12-19", "N5-starter"),
            )
            html = html_path.read_text(encoding="utf-8")
            self.assertNotIn('href="javascript:', html)
            self.assertNotIn('rel="noopener">', html)
            self.assertIn('name="robots" content="noindex,nofollow"', html)
            self.assertIn('class="tool-toggle pron-eval-btn"', html)
            self.assertIn('<script id="daily-brief-config" type="application/json">', html)
            # Stale hashed assets pruned; current 4 hashed assets emitted and all JS pass node --check
            self.assertFalse(stale_css.exists())
            self.assertFalse(stale_app.exists())
            for pat in ("style.*.css", "sync_merge.*.js", "jp_banks.*.js", "app.*.js"):
                self.assertEqual(len(list(assets_dir.glob(pat))), 1, f"Expected 1 file matching {pat}")
            for js_file in assets_dir.glob("*.js"):
                chk = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True, check=False)
                self.assertEqual(chk.returncode, 0, msg=f"node --check failed on {js_file.name}: {chk.stderr}")
            headers_txt = (proj / "site" / "_headers").read_text(encoding="utf-8")
            self.assertIn("X-Content-Type-Options: nosniff", headers_txt)
            self.assertIn("X-Frame-Options: DENY", headers_txt)
            self.assertIn("Referrer-Policy: no-referrer", headers_txt)
            self.assertIn("X-Robots-Tag: noindex, nofollow", headers_txt)
            self.assertIn("Permissions-Policy: camera=(), geolocation=(), payment=(), usb=()", headers_txt)
            self.assertNotIn("microphone=()", headers_txt)
            self.assertIn("Content-Security-Policy:", headers_txt)
            self.assertNotIn("Content-Security-Policy-Report-Only:", headers_txt)
            self.assertIn("script-src 'self' https://static.cloudflareinsights.com;", headers_txt)
            self.assertIn("connect-src 'self' https://cloudflareinsights.com;", headers_txt)
            self.assertNotIn("script-src 'self' 'unsafe-inline'", headers_txt)
            self.assertIn("/assets/*\n  Cache-Control: public, max-age=31536000, immutable", headers_txt)
            robots_txt = (proj / "site" / "robots.txt").read_text(encoding="utf-8")
            self.assertIn("Disallow: /", robots_txt)
            not_found_html = proj / "site" / "404.html"
            self.assertTrue(not_found_html.is_file(), "404.html must exist to disable Cloudflare Pages SPA fallback")
            self.assertIn("<h1>404</h1>", not_found_html.read_text(encoding="utf-8"))

        # 5) GitHub Actions workflow hardening
        wf = yaml.safe_load((PROJECT_DIR / ".github" / "workflows" / "daily-refresh.yml").read_text(encoding="utf-8"))
        self.assertEqual(wf.get("permissions"), {"contents": "read"})
        job = wf["jobs"]["refresh-and-publish"]
        self.assertEqual(job.get("timeout-minutes"), 20)
        hb_steps = [s for s in job["steps"] if "heartbeat" in str(s.get("name", "")).lower()]
        self.assertEqual(len(hb_steps), 1)
        self.assertIn("HEARTBEAT_URL", hb_steps[0].get("env", {}))

    def test_demo_mode_relative_asset_base_and_ribbon(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            write_local_site(
                proj, "demo_site", "2026-12-25", [], None, None,
                study_pack=fallback_study_pack("2026-12-25"),
                asset_base="./",
                demo_mode=True,
                demo_wizard_url="./wizard/",
            )
            html = (proj / "demo_site" / "index.html").read_text(encoding="utf-8")
            self.assertIn('id="demo-ribbon"', html)
            self.assertIn('href="./wizard/"', html)
            self.assertIn('"demo_mode": true', html)
            self.assertIn('content="index,follow"', html)
            self.assertIn('href="./manifest.json?v=', html)
            self.assertIn('href="./assets/style.', html)
            self.assertNotIn('href="/assets/', html)
            self.assertNotIn('src="/assets/', html)
            manifest = json.loads((proj / "demo_site" / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest.get("start_url"), "./?source=pwa")
            self.assertEqual(manifest.get("scope"), "./")
            self.assertTrue(all(not str(ic.get("src", "")).startswith("/") for ic in manifest.get("icons", [])))
            robots = (proj / "demo_site" / "robots.txt").read_text(encoding="utf-8")
            self.assertIn("Allow: /", robots)

    def test_load_app_script_and_style_concatenate_and_raise_when_missing(self) -> None:
        from digest_app.local_site import APP_SCRIPT_MODULES, APP_STYLE_FILES, load_app_script, load_app_style

        self.assertIn("20_today.js", APP_SCRIPT_MODULES)
        self.assertIn("25_review.js", APP_SCRIPT_MODULES)
        self.assertNotIn("20_today_review.js", APP_SCRIPT_MODULES)
        self.assertLess(APP_SCRIPT_MODULES.index("20_today.js"), APP_SCRIPT_MODULES.index("25_review.js"))
        bundle = load_app_script()
        self.assertTrue(bundle.startswith('(() => {\n"use strict";\n'))
        self.assertTrue(bundle.endswith("\n})();\n"))
        css_bundle = load_app_style()
        self.assertIn(":root", css_bundle)
        self.assertIn("#panel-japanese", css_bundle)
        self.assertEqual(len(APP_STYLE_FILES), 5)
        with tempfile.TemporaryDirectory() as td:
            empty_dir = Path(td) / "no_modules"
            empty_dir.mkdir()
            with self.assertRaises(FileNotFoundError):
                load_app_script(empty_dir)
            with self.assertRaises(FileNotFoundError):
                load_app_style(empty_dir)

    def test_palette_tokens_and_no_hardcoded_residues(self) -> None:
        import re

        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            write_local_site(
                proj, "site", "2026-12-28", [], None, None,
                study_pack=fallback_study_pack("2026-12-28"),
            )
            html = (proj / "site" / "index.html").read_text(encoding="utf-8")
            manifest = json.loads((proj / "site" / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest.get("theme_color"), "#ffffff")
            self.assertIn('<meta name="theme-color" content="#ffffff"', html)

            svg = (proj / "site" / "icon.svg").read_text(encoding="utf-8").lower()
            self.assertIn("#c2d9ff", svg)
            self.assertIn("#f8cedc", svg)
            for legacy in ("#3d63d2", "#185c52", "#e7b963", "#f5f1e8"):
                self.assertNotIn(legacy, svg)

        from digest_app.local_site import load_app_style
        css = load_app_style()
        # Strip :root { ... } and [data-theme="dark"] { ... } token blocks before scanning for hex colors.
        stripped = re.sub(r":root\s*\{[^}]*\}", "", css, flags=re.S)
        stripped = re.sub(r'\[data-theme="dark"\]\s*\{[^}]*\}', "", stripped, flags=re.S)
        hex_literals = re.findall(r"#[0-9a-fA-F]{3,8}\b", stripped)
        self.assertEqual(hex_literals, [], f"Unexpected hardcoded hex colors outside token blocks: {hex_literals}")

        css_lower = css.lower()
        for legacy in ("#3d63d2", "#c44672", "#b42318", "#15803d", "#1f222e", "#f5f2f4", "#e6dfe3", "#d97706", "#b45309"):
            self.assertNotIn(legacy, css_lower)

        dashed_borders = re.findall(r"border[^;]*dashed", css, flags=re.I)
        self.assertEqual(dashed_borders, [], f"Unexpected dashed borders remaining: {dashed_borders}")

        en_scope = re.search(r"#panel-english\s*\{([^}]*)\}", css, flags=re.S)
        self.assertIsNotNone(en_scope)
        assert en_scope is not None
        self.assertIn("--btn-primary-bg: var(--en-btn-bg);", en_scope.group(1))

        jp_scope = re.search(r"#panel-japanese\s*\{([^}]*)\}", css, flags=re.S)
        self.assertIsNotNone(jp_scope)
        assert jp_scope is not None
        self.assertIn("--accent: var(--jp);", jp_scope.group(1))
        self.assertIn("--btn-primary-bg: var(--jp-btn-bg);", jp_scope.group(1))
        self.assertIn("--btn-primary-border: var(--jp-btn-border);", jp_scope.group(1))
        self.assertIn("--btn-primary-shadow: var(--jp-btn-shadow);", jp_scope.group(1))

        # No corner dots on stepper pills
        stepper_dots = re.findall(r"\.q-stepper-pill[^\n{]*::after", css)
        self.assertEqual(stepper_dots, [], f"Unexpected stepper pill ::after dots: {stepper_dots}")

        # No pink/red box on wrong sentence-builder slots and no blue border on placed chips
        wrong_slots = re.search(r"\.builder-slots\.is-wrong\s*\{([^}]*)\}", css, flags=re.S)
        self.assertIsNotNone(wrong_slots)
        assert wrong_slots is not None
        self.assertNotIn("--err-bg", wrong_slots.group(1))
        self.assertNotIn("--err-border", wrong_slots.group(1))

        in_slot_chip = re.search(r"\.en-builder-card\s+\.builder-chip\.in-slot\s*\{([^}]*)\}", css, flags=re.S)
        self.assertIsNotNone(in_slot_chip)
        assert in_slot_chip is not None
        self.assertNotIn("--en-border", in_slot_chip.group(1))

        atomic_jp = re.search(r"\.atomic-badge\.is-jp\s*\{([^}]*)\}", css, flags=re.S)
        self.assertIsNotNone(atomic_jp)
        assert atomic_jp is not None
        self.assertIn("var(--jp-soft)", atomic_jp.group(1))
        self.assertIn("var(--jp-ink)", atomic_jp.group(1))
        self.assertNotIn("--ok-bg", atomic_jp.group(1))

        nav_badge = re.search(r"\.nav-badge\s*\{([^}]*)\}", css, flags=re.S)
        self.assertIsNotNone(nav_badge)
        assert nav_badge is not None
        self.assertIn("background: var(--surface-2);", nav_badge.group(1))
        self.assertIn("color: var(--muted);", nav_badge.group(1))
        self.assertNotIn("--positive", nav_badge.group(1))


if __name__ == "__main__":
    unittest.main()
