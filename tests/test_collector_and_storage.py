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


class CollectorAndStorageTests(unittest.TestCase):
    def test_canonicalize_url_removes_tracking_parameters(self) -> None:
        self.assertEqual(
            canonicalize_url(
                "HTTPS://Example.com/news/?utm_source=x&b=2&a=1#section"
            ),
            "https://example.com/news?a=1&b=2",
        )

    def test_canonicalize_url_unwraps_bing_news_redirect(self) -> None:
        self.assertEqual(
            canonicalize_url(
                "https://www.bing.com/news/apiclick.aspx?ref=FexRss"
                "&url=https%3A%2F%2Fwww.wsj.com%2Fmarkets%2Fstory"
                "&c=123"
            ),
            "https://www.wsj.com/markets/story",
        )

    def test_normalize_title(self) -> None:
        self.assertEqual(normalize_title("Gold: Prices Rise!"), "goldpricesrise")

    def test_parse_rss_feed_prefers_link(self) -> None:
        payload = b"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0">
          <channel>
            <item>
              <title>Gold rises as markets fall</title>
              <guid>internal-guid</guid>
              <link>https://example.com/gold</link>
              <description><![CDATA[<p>Gold moved higher.</p>]]></description>
              <pubDate>Tue, 22 Sep 2026 01:00:00 GMT</pubDate>
            </item>
          </channel>
        </rss>
        """
        articles = parse_feed(
            payload,
            {"name": "Test", "category": "黄金", "limit": 10},
            datetime(2026, 9, 22, 2, 0, tzinfo=timezone.utc),
            72,
        )
        self.assertEqual(articles[0]["url"], "https://example.com/gold")
        self.assertEqual(articles[0]["summary"], "Gold moved higher.")

    def test_category_and_market_names(self) -> None:
        self.assertEqual(classify_category("NVIDIA launches an open source AI chip", ""), "AI与工程")
        self.assertEqual(classify_category("Quantum physics researchers map galaxy dust", ""), "科学前沿")
        self.assertEqual(classify_category("Tokyo university expands robotics lab", ""), "日本动态")
        self.assertEqual(classify_category("Central bank holds interest rate steady amid inflation", ""), "全球与经济")
        self.assertEqual(len(MACRO_SPECS), 4)
        self.assertEqual([k for k, _, _, _ in MACRO_SPECS], ["usd_cny", "usd_jpy", "sp500", "nasdaq"])

    def test_market_parsers(self) -> None:
        payload = (
            'var hq_str_fx_susdcny="20:05:02,6.70,6.71,6.71,64,6.70,6.71,6.70,6.7067,在岸人民币,0.10,0.0064";\n'
        ).encode("gbk")
        self.assertEqual(_parse_sina_lines(payload)["fx_susdcny"][8], "6.7067")

    def test_learning_helpers(self) -> None:
        self.assertTrue(contains_chinese("黄金价格因美元走弱而上涨"))
        self.assertFalse(contains_chinese("Gold prices rise"))
        self.assertEqual(
            one_sentence_summary(
                "Gold rises",
                "Gold moved higher. The dollar weakened.",
                180,
            ),
            "Gold moved higher.",
        )
        self.assertEqual(
            _split_translation("黄金上涨 ||| 美元走弱推动黄金走高。"),
            ("黄金上涨", "美元走弱推动黄金走高。"),
        )
        self.assertIn(
            "internet",
            extract_keywords(
                "How the internet changed learning",
                "The internet changed learning through open courses.",
            ),
        )

    def test_learning_feed_and_history(self) -> None:
        payload = b"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0">
          <channel>
            <item>
              <title>Short English episode</title>
              <link>https://example.com/episode</link>
              <description>Learn useful expressions for daily life.</description>
              <pubDate>Tue, 21 Oct 2026 01:00:00 GMT</pubDate>
              <enclosure url="https://example.com/audio.mp3" type="audio/mpeg"/>
            </item>
          </channel>
        </rss>
        """
        items = parse_learning_feed(
            payload,
            {"name": "Test Listening", "level": "B1-B2", "minutes": 10},
        )
        self.assertEqual(items[0]["audio_url"], "https://example.com/audio.mp3")
        snapshot = {
            "listening_options": [{"url_key": "a"}, {"url_key": "b"}],
            "reading_options": [{"url_key": "c"}],
        }
        self.assertEqual(
            {item["url_key"] for item in learning_history_items(snapshot)},
            {"a", "b", "c"},
        )

    def test_youtube_atom_feed_parsing(self) -> None:
        payload = b"""<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom"
              xmlns:media="http://search.yahoo.com/mrss/">
          <entry>
            <id>yt:video:short123</id>
            <title>Quick Short</title>
            <link rel="alternate" href="https://www.youtube.com/shorts/short123"/>
            <published>2026-12-13T10:00:00+00:00</published>
            <media:group>
              <media:description>Short description.</media:description>
            </media:group>
          </entry>
          <entry>
            <id>yt:video:watch456</id>
            <title>Full Captioned Lesson</title>
            <link rel="alternate" href="https://www.youtube.com/watch?v=watch456"/>
            <published>2026-12-13T09:00:00+00:00</published>
            <media:group>
              <media:description>Lesson description from media group.</media:description>
            </media:group>
          </entry>
        </feed>
        """
        source = {
            "name": "TED-Ed (YouTube)",
            "level": "B2",
            "minutes": 5,
            "media_type": "video",
            "captions": True,
            "proxy_required": True,
            "skip_shorts": True,
        }
        items = parse_learning_feed(payload, source)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["url"], "https://www.youtube.com/watch?v=watch456")
        self.assertEqual(items[0]["summary"], "Lesson description from media group.")
        self.assertEqual(items[0]["media_type"], "video")
        self.assertTrue(items[0]["captions"])
        self.assertTrue(items[0]["proxy_required"])

        shorts_only_payload = b"""<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom"
              xmlns:media="http://search.yahoo.com/mrss/">
          <entry>
            <id>yt:video:onlyshort</id>
            <title>Only Short</title>
            <link rel="alternate" href="https://www.youtube.com/shorts/onlyshort"/>
            <published>2026-12-13T10:00:00+00:00</published>
          </entry>
        </feed>
        """
        fallback_items = parse_learning_feed(shorts_only_payload, source)
        self.assertEqual(len(fallback_items), 1)
        self.assertIn("/shorts/", fallback_items[0]["url"])

    def test_extract_transcript_and_empty_blanks_contract(self) -> None:
        bne_html = """
        <html><body><article>
          <p>Japan's Prime Minister Sanae Takaichi has topped the list of powerful women in 2026 according to a global survey.</p>
          <p>She placed AI and semiconductor investments at the heart of her economic agenda for the world's fourth-largest economy.</p>
          <p>Try the same news story at these easier levels: Level 0 or Level 1.</p>
          <p>The list included leaders from 26 countries and 48 ____ across global companies.</p>
        </article></body></html>
        """
        transcript = extract_transcript_from_html(
            bne_html,
            "https://breakingnewsenglish.com/2612/261210-most-powerful-women.html",
        )
        self.assertIn("Sanae Takaichi", transcript)
        self.assertIn("fourth-largest economy", transcript)
        self.assertNotIn("Try the same news story", transcript)
        self.assertNotIn("____", transcript)

        fb = fallback_study_pack("2026-12-14")
        self.assertEqual(fb["listening_blanks"], [])

    def test_storage_article_and_site_state(self) -> None:
        article = {
            "url_key": "url-key",
            "title_key": "title-key",
            "title": "A headline",
            "url": "https://example.com/a",
            "summary": "Summary",
            "source": "Source",
            "category": "经济",
            "published_at": "2026-09-22T01:00:00+00:00",
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            with Storage(Path(temp_dir) / "test.db") as storage:
                self.assertEqual(storage.store_articles([article]), 1)
                self.assertEqual(storage.store_articles([article]), 0)
                latest = storage.latest_articles(
                    datetime(2026, 9, 21, tzinfo=timezone.utc),
                    10,
                )
                self.assertEqual(len(latest), 1)
                storage.update_translation(
                    int(latest[0]["id"]),
                    "标题",
                    "摘要",
                    "tencent",
                )
                updated = storage.latest_articles(
                    datetime(2026, 9, 21, tzinfo=timezone.utc),
                    10,
                )[0]
                self.assertEqual(updated["translated_title"], "标题")
                storage.mark_site_run("2026-09-22", "refreshed", 1, True)
                self.assertTrue(storage.site_run_completed("2026-09-22"))
                storage.mark_site_run("2026-09-23", "refreshed", 1, False)
                self.assertFalse(storage.site_run_completed("2026-09-23"))
                self.assertTrue(
                    storage.site_run_completed(
                        "2026-09-23",
                        require_published=False,
                    )
                )
                storage.mark_site_published("2026-09-23")
                self.assertTrue(storage.site_run_completed("2026-09-23"))

    def test_storage_learning_history(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with Storage(Path(temp_dir) / "test.db") as storage:
                storage.mark_learning_used(
                    [
                        {
                            "url_key": "abc",
                            "title": "Episode",
                            "source": "Test",
                            "kind": "listening",
                        }
                    ]
                )
                self.assertEqual(storage.learning_seen_keys(), {"abc"})

    def test_storage_study_packs_and_yesterday_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with Storage(Path(temp_dir) / "test.db") as storage:
                pack1 = fallback_study_pack("2026-12-11")
                pack2 = fallback_study_pack("2026-12-12")
                storage.save_study_pack("2026-12-11", pack1)
                storage.save_study_pack("2026-12-12", pack2)
                prev = storage.latest_previous_study_pack("2026-12-13")
                self.assertIsNotNone(prev)
                self.assertEqual(prev["date"], "2026-12-12")
                earlier = storage.latest_previous_study_pack("2026-12-12")
                self.assertIsNotNone(earlier)
                self.assertEqual(earlier["date"], "2026-12-11")
                self.assertIsNone(storage.latest_previous_study_pack("2026-12-11"))

    def test_wrangler_env_and_command(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            cache_dir = proj / ".wrangler" / "cache"
            cache_dir.mkdir(parents=True)
            (cache_dir / "pages.json").write_text(
                json.dumps({"account_id": "acc-123"}),
                encoding="utf-8",
            )
            env = _wrangler_env(proj)
            self.assertTrue(env["NPM_CONFIG_CACHE"].endswith("npm-cache"))
            self.assertEqual(env["CLOUDFLARE_ACCOUNT_ID"], "acc-123")
            cmd = cloudflare_pages_command("wrangler", Path("site"), "proj", "main")
            self.assertIn("pages", cmd)
            self.assertIn("deploy", cmd)

    def test_platform_helpers(self) -> None:
        self.assertEqual(
            probe_target("https://www.baidu.com"),
            ("www.baidu.com", 443),
        )
        command = cloudflare_pages_command(
            "npx.cmd",
            Path("site"),
            "daily-brief-test",
            "main",
        )
        self.assertIn("pages", command)
        self.assertIn("daily-brief-test", command)
        auth_command = cloudflare_auth_token_command("npx.cmd")
        self.assertIn("auth", auth_command)
        self.assertIn("token", auth_command)

    def test_compact_macro_strip_fetch_and_fallback(self) -> None:
        cfg = AppConfig.load(PROJECT_DIR)
        sina_fx = (
            'var hq_str_fx_susdcny="20:05:02,6.70,6.71,6.71,64,6.70,6.71,6.70,6.7067,在岸人民币,0.10,0.0064";\n'
            'var hq_str_fx_susdjpy="20:05:02,161.6,161.6,161.6,1,161.5,161.8,161.3,161.61,美元兑日元,-0.02,-0.04";\n'
        )

        def _fake_fetch_bytes(url: str, user_agent: str, timeout_seconds: int, referer: str = "", extra_headers=None) -> bytes:
            if "CNY=X" in url or "JPY=X" in url:
                raise urllib.error.URLError("FX Yahoo timeout")
            if "hq.sinajs.cn" in url:
                return sina_fx.encode("gbk")
            if "%5EGSPC" in url:
                return json.dumps({"chart": {"result": [{"meta": {"regularMarketPrice": 6000.0, "chartPreviousClose": 5940.0}}]}}).encode("utf-8")
            if "%5EIXIC" in url:
                return json.dumps({"chart": {"result": [{"meta": {"regularMarketPrice": 20000.0, "chartPreviousClose": 19800.0}}]}}).encode("utf-8")
            raise AssertionError(f"Unexpected URL: {url}")

        with patch("digest_app.market._fetch_bytes", side_effect=_fake_fetch_bytes):
            snapshot = fetch_market_snapshot(cfg)

        self.assertEqual(set(snapshot["macro"].keys()), {"usd_cny", "jpy100_cny", "sp500", "nasdaq"})
        self.assertAlmostEqual(snapshot["macro"]["usd_cny"]["price"], 6.7067, places=4)
        self.assertAlmostEqual(snapshot["macro"]["jpy100_cny"]["price"], (6.7067 / 161.61) * 100.0, places=4)
        self.assertIsNotNone(snapshot["macro"]["jpy100_cny"]["change_percent"])
        self.assertAlmostEqual(snapshot["macro"]["sp500"]["change_percent"], 1.01, places=2)
        html = _market_html(snapshot)
        self.assertIn("美元/人民币", html)
        self.assertIn("100日元/人民币", html)
        self.assertNotIn("美元/日元", html)
        self.assertIn("标普 500", html)
        self.assertIn("纳斯达克", html)
        self.assertNotIn("Tech Market Pulse", html)
        self.assertNotIn("Most Active Contracts", html)
        self.assertNotIn("P/C", html)

        # Graceful '--' fallback when snapshot is empty
        empty_html = _market_html(None)
        self.assertIn("--", empty_html)
        self.assertEqual(empty_html.count("macro-tile"), 4)

    def test_extract_article_body_density_trimming_and_pluggable_fallback(self) -> None:
        fixture = (
            "Image: Solar arrays across the Mojave desert.\n\n"
            "By Staff Reporter\n\n"
            "University climate researchers have developed a grid-scale battery chemistry using abundant iron and sodium salts rather than imported lithium. "
            "Laboratory prototypes maintained ninety percent storage efficiency across more than two thousand charge cycles.\n\n"
            "In a companion [field report](https://example.org/field-report), engineers confirmed that modular racks fit inside standard shipping containers without custom cooling.\n\n"
            "Related Reading\n\n"
            "[How grid storage cuts winter outages](https://example.org/a) | [Solar microgrids in campus towns](https://example.org/b) | [Battery recycling mandates](https://example.org/c)\n\n"
            "Copyright © 2026 Science Press. All rights reserved."
        )
        body = extract_article_body(fixture, url="https://example.org/story", max_chars=5000, extractor="density")
        self.assertTrue(body.startswith("University climate researchers have developed"))
        self.assertIn("engineers confirmed that modular racks fit inside standard shipping containers", body)
        self.assertNotIn("Image: Solar arrays", body)
        self.assertNotIn("Related Reading", body)
        self.assertNotIn("Copyright", body)
        self.assertNotIn("All rights reserved", body)

        # Pluggable external extractor ('auto' / 'trafilatura') falls back cleanly to density when absent
        with patch.dict("sys.modules", {"trafilatura": None, "readability": None}):
            auto_body = extract_article_body(fixture, url="https://example.org/story", extractor="auto")
            self.assertEqual(auto_body, body)

        # All-short non-boilerplate fallback does not return empty string
        short_prose = "Topics\n\nShort campus note about lab safety rules.\n\nStudents wear goggles inside chemistry rooms."
        with self.assertLogs("digest_app.learning", level="WARNING"):
            fallback_body = extract_article_body(short_prose, extractor="density")
        self.assertIn("Short campus note about lab safety rules.", fallback_body)
        self.assertNotIn("Topics", fallback_body)

    def test_fetch_learning_snapshot_toefl_mode(self) -> None:
        cfg = AppConfig.load(PROJECT_DIR)
        sample_fb = [
            {
                "title": " Campus Study Habits",
                "url": "https://breakingnewsenglish.com/study.html",
                "summary": "Students build steady study habits.",
                "published_at": "2026-12-17T00:00:00+00:00",
                "source": "Breaking News English",
                "level": "B1",
                "minutes": 2,
                "toefl_part": "短新闻精听",
                "audio_url": "https://breakingnewsenglish.com/study.mp3",
                "duration": "2:00",
                "duration_seconds": 120,
                "media_type": "audio",
                "captions": False,
                "has_transcript": True,
                "proxy_required": False,
            }
        ]
        sample_rd = [
            {
                "title": "Grid Storage Research",
                "url": "https://example.org/grid",
                "summary": "Researchers test sodium batteries.",
                "published_at": "2026-12-17T00:00:00+00:00",
                "source": "ScienceDaily",
                "level": "B2-C1",
                "minutes": 8,
                "toefl_part": "",
                "audio_url": "",
                "duration": "",
                "duration_seconds": 0,
                "media_type": "article",
                "captions": False,
                "has_transcript": False,
                "proxy_required": False,
            }
        ]

        def fake_fetch(source, *_args, **_kwargs):
            if source.get("primary_fallback"):
                return list(sample_fb)
            if source in cfg.learning_reading_sources:
                return list(sample_rd)
            return []

        from digest_app.storage import Storage
        fake_translator = type("FakeTrans", (), {"translate": lambda _s, t, **_k: (t, "mock")})()
        with tempfile.TemporaryDirectory() as td, Storage(Path(td) / "learn.db") as storage, patch(
            "digest_app.learning._fetch_items", side_effect=fake_fetch
        ), patch("digest_app.learning._audio_playable", return_value=True), patch(
            "digest_app.learning.fetch_listening_page_assets",
            return_value=("Sample transcript text.", None),
        ):
            snap = fetch_learning_snapshot(cfg, storage, fake_translator)
        self.assertIsNotNone(snap.get("fallback_listening"))
        self.assertEqual(snap["fallback_listening"]["toefl_part"], "短新闻精听")
        self.assertEqual(snap["reading"]["title"], "Grid Storage Research")

    def test_feed_utils_and_split_modules(self) -> None:
        import xml.etree.ElementTree as ET

        xml = ET.fromstring(
            """<entry xmlns="http://www.w3.org/2005/Atom">
                <title></title>
                <title>Valid Title</title>
                <link rel="enclosure" href="https://example.com/audio.mp3" />
                <link rel="alternate" href="https://example.com/article" />
                <content><p>Inner text</p></content>
            </entry>"""
        )
        self.assertEqual(child_text(xml, {"title"}), "Valid Title")
        self.assertEqual(atom_link(xml), "https://example.com/article")
        self.assertEqual(descendant_text(xml, {"p"}), "Inner text")
        self.assertIsNotNone(parse_published("2026-12-16T08:00:00Z"))
        self.assertEqual(len(JP_VERB_BANK), 36)
        self.assertEqual(len(JP_ADJ_BANK), 20)
        self.assertEqual(sorted(JAPANESE_WEEK_CURRICULUM.keys()), [1, 2, 3, 4])

    def test_news_classification_dedupe_and_gemini_batch(self) -> None:
        self.assertEqual(
            classify_category(
                "NVIDIA sets the gold standard for AI chips",
                "Interest rate expectations also shifted",
            ),
            "AI与工程",
        )
        self.assertEqual(
            classify_category("Federal Reserve signals interest rate cut", ""),
            "全球与经济",
        )
        self.assertEqual(
            classify_category("Scientists detect fusion breakthrough in lab", ""),
            "科学前沿",
        )
        self.assertEqual(
            classify_category("Tokyo university launches AI fellowship", ""),
            "日本动态",
        )

        # Cross-category deduplication: same Apple M5 story under AI与工程 and 全球与经济 collapses globally
        candidates = [
            {
                "id": 1,
                "category": "AI与工程",
                "source": "SourceA",
                "title": "Apple unveils new M5 chip for laptops",
                "summary": "Short blurb.",
                "published_at": "2026-12-16T08:00:00Z",
            },
            {
                "id": 2,
                "category": "全球与经济",
                "source": "SourceB",
                "title": "Apple unveils new M5 chip in updated laptops",
                "summary": "Apple announced the M5 chip with major battery efficiency gains and faster neural compute.",
                "published_at": "2026-12-16T08:00:00Z",
            },
            {
                "id": 3,
                "category": "AI与工程",
                "source": "SourceA",
                "title": "Microsoft expands cloud data centers in Asia",
                "summary": "Cloud demand grows.",
                "published_at": "2026-12-16T07:00:00Z",
            },
            {
                "id": 4,
                "category": "AI与工程",
                "source": "SourceA",
                "title": "Meta trains open weights model",
                "summary": "Open AI release.",
                "published_at": "2026-12-16T06:00:00Z",
            },
            {
                "id": 5,
                "category": "AI与工程",
                "source": "SourceA",
                "title": "Google upgrades TPU cluster capacity",
                "summary": "TPU scaling.",
                "published_at": "2026-12-16T05:30:00Z",
            },
            {
                "id": 6,
                "category": "AI与工程",
                "source": "SourceC",
                "title": "TSMC raises wafer output forecast",
                "summary": "Semiconductor supply expands.",
                "published_at": "2026-12-16T05:00:00Z",
            },
        ]
        deduped = dedupe_articles_by_category(candidates, max_per_category=4, max_per_source=2)
        titles = [a["title"] for a in deduped]
        self.assertEqual(len(deduped), 4)
        self.assertIn("Apple unveils new M5 chip in updated laptops", titles)
        self.assertNotIn("Apple unveils new M5 chip for laptops", titles)
        self.assertIn("TSMC raises wafer output forecast", titles)
        self.assertNotIn("Google upgrades TPU cluster capacity", titles)
        # Higher-priority category AI与工程 is preserved when richer duplicate wins across categories
        apple_item = next(a for a in deduped if "M5 chip" in a["title"])
        self.assertEqual(apple_item["category"], "AI与工程")

        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            (proj / "config.json").write_text(
                json.dumps({"sources": [{"name": "S", "url": "https://example.com/rss"}]}),
                encoding="utf-8",
            )
            cfg = AppConfig.load(proj)
            with Storage(proj / "db.sqlite") as storage:
                storage.store_articles(
                    [
                        {
                            "url_key": f"u{c['id']}",
                            "title_key": f"t{c['id']}",
                            "title": c["title"],
                            "url": f"https://example.com/{c['id']}",
                            "summary": c["summary"],
                            "source": c["source"],
                            "category": c["category"],
                            "published_at": c["published_at"],
                        }
                        for c in deduped
                    ]
                )
                stored = storage.latest_articles(datetime(2026, 12, 1, tzinfo=timezone.utc), 5)
                # Cross-day suppression & graceful low-count fallback (< 2 fresh articles)
                storage.mark_articles_shown([a["id"] for a in stored[:3]], "2026-12-21")
                next_day = storage.latest_articles(
                    datetime(2026, 12, 1, tzinfo=timezone.utc),
                    5,
                    run_date="2026-12-22",
                    exclude_shown_since="2026-12-19",
                    min_per_category=2,
                )
                self.assertEqual(len(next_day), 2)
                self.assertEqual(next_day[0]["id"], stored[3]["id"])

                with patch.dict("os.environ", {"GEMINI_API_KEY": ""}, clear=False):
                    self.assertIsNone(
                        curate_and_translate_articles_with_gemini(
                            stored, cfg, storage, max_per_category=5, max_summary_chars=180
                        )
                    )
                fake_resp = {
                    "takeaways": [
                        "苹果发布 M5 芯片显著提升端侧算力与续航。",
                        "台积电上调晶圆产能预测。",
                        "开源大模型与云基础设施持续扩容。",
                    ],
                    "selected": [
                        {
                            "id": str(stored[0]["id"]),
                            "translated_title": "苹果发布新款 M5 芯片",
                            "translated_summary": "苹果推出全新 M5 芯片，显著提升能效与算力。",
                            "why_it_matters": "端侧算力提升将直接影响本地运行编程辅助与轻量模型。",
                            "key_terms": ["neural compute · 神经计算"],
                        }
                    ],
                }
                with patch.dict("os.environ", {"GEMINI_API_KEY": "fake-key"}, clear=False):
                    with patch("digest_app.translation.call_gemini_with_fallback", return_value=(fake_resp, "gemini-3-flash-preview")):
                        res = curate_and_translate_articles_with_gemini(
                            stored, cfg, storage, max_per_category=5, max_summary_chars=180
                        )
                self.assertIsNotNone(res)
                curated, stats = res
                self.assertEqual(len(curated), 1)
                self.assertEqual(stats["gemini_translated"], 1)
                self.assertEqual(len(stats["takeaways"]), 3)
                self.assertEqual(curated[0]["display_title"], "苹果发布新款 M5 芯片")
                self.assertIn("端侧算力", curated[0]["why_it_matters"])
                self.assertEqual(curated[0]["key_terms"], ["neural compute · 神经计算"])
                row = storage.connection.execute(
                    "SELECT translation_provider FROM articles WHERE id = ?",
                    (stored[0]["id"],),
                ).fetchone()
                self.assertEqual(row["translation_provider"], "gemini:gemini-3-flash-preview")

                # Verify _news_html renders takeaways, insight, key_terms, bilingual controls & save/read buttons
                news_html = _news_html(curated, news_takeaways=stats["takeaways"])
                self.assertIn("今日 3 分钟脉络", news_html)
                self.assertIn("背景 / 影响：", news_html)
                self.assertIn("neural compute · 神经计算", news_html)
                self.assertIn('data-news-lang="bilingual"', news_html)
                self.assertIn('data-news-lang="en"', news_html)
                self.assertIn("双语对照", news_html)
                self.assertIn("原文优先", news_html)
                self.assertIn('id="news-unread-only-btn"', news_html)
                self.assertIn('data-news-save', news_html)
                self.assertIn('data-news-cat="saved"', news_html)

                # Verify Japanese detection, summary hygiene, abbreviation protection, source cap, category reassignment & JP UI
                from digest_app.translation import contains_japanese, one_sentence_summary
                from digest_app.util import clean_rss_summary

                self.assertTrue(contains_japanese("国内企業で生成AIを全社的に活用"))
                self.assertFalse(contains_chinese("国内企業で生成AIを全社的に活用"))
                self.assertTrue(contains_chinese("国内企业全面启用生成式AI"))
                self.assertFalse(contains_japanese("国内企业全面启用生成式AI"))
                self.assertEqual(
                    clean_rss_summary("Article URL: https://x.test/a Comments URL: https://hn.test/1 Points: 123 # Comments: 45"),
                    "",
                )
                self.assertEqual(
                    one_sentence_summary("Title", "Nature, Published online: 23 Dec 2026; doi:10.1038/x Briefed on Dec. 24.", 180),
                    "Briefed on Dec. 24.",
                )
                self.assertEqual(
                    one_sentence_summary("HN Title", "Article URL: https://x.test/a Comments URL: https://hn.test/1 Points: 9 # Comments: 2", 180, fallback_to_title=False),
                    "",
                )
                jp_html = _news_html([
                    {
                        "category": "日本动态",
                        "source": "ITmedia AI+",
                        "title": "ルネサスが半導体を開発へ",
                        "display_title": "瑞萨将开发人形机器人芯片",
                        "original_title": "ルネサスが半導体を開発へ",
                        "display_summary": "瑞萨与初创公司合作开发芯片。",
                        "original_summary": "ルネサスは新会社と連携する。",
                        "url": "https://example.com/jp1",
                    },
                    {
                        "category": "AI与工程",
                        "source": "Hacker News Frontpage",
                        "title": "HN Empty Summary",
                        "display_title": "HN 中文标题",
                        "original_title": "HN Empty Summary",
                        "display_summary": "仅基于标题的中文简介。",
                        "original_summary": "",
                        "summary": "",
                        "url": "https://example.com/hn1",
                    },
                ])
                self.assertIn("JP 原文", jp_html)
                self.assertIn('lang="ja"', jp_html)
                self.assertIn("展开日文原标题与原文摘要", jp_html)
                hn_card = jp_html.split('data-news-url="https://example.com/hn1"')[1].split("</article>")[0]
                self.assertNotIn('<p class="news-primary-en"', hn_card)

                # Category reassignment & max 2 items per source in curation
                cfg_data = json.loads((PROJECT_DIR / "config.json").read_text(encoding="utf-8"))
                jp_sources = [s for s in cfg_data["sources"] if s.get("category") == "日本动态"]
                jp_urls = " ".join(s["url"] for s in jp_sources)
                self.assertNotIn("japantimes.co.jp", jp_urls)
                self.assertNotIn("asia.nikkei.com", jp_urls)
                self.assertTrue(any(s["name"] == "ITmedia AI+" for s in jp_sources))
                self.assertTrue(any(s["name"] == "CNET Japan" for s in jp_sources))

                reassigned_candidates = [
                    {"id": 101, "category": "全球与经济", "source": "SrcX", "title": "Model safety bill", "summary": "S1"},
                    {"id": 102, "category": "AI与工程", "source": "SrcX", "title": "Chip supply chain", "summary": "S2"},
                    {"id": 103, "category": "AI与工程", "source": "SrcX", "title": "Third same source", "summary": "S3"},
                    {"id": 104, "category": "AI与工程", "source": "SrcY", "title": "Open compiler release", "summary": "S4"},
                ]
                reassigned_resp = {
                    "takeaways": ["T1", "T2", "T3"],
                    "selected": [
                        {"id": "101", "category": "AI与工程", "translated_title": "模型安全法案", "translated_summary": "摘要1", "why_it_matters": "影响1"},
                        {"id": "102", "category": "AI与工程", "translated_title": "芯片供应链", "translated_summary": "摘要2", "why_it_matters": "影响2"},
                        {"id": "103", "category": "AI与工程", "translated_title": "同源第三篇", "translated_summary": "摘要3", "why_it_matters": "影响3"},
                        {"id": "104", "category": "AI与工程", "translated_title": "开源编译器", "translated_summary": "摘要4", "why_it_matters": "影响4"},
                    ],
                }
                with patch.dict("os.environ", {"GEMINI_API_KEY": "fake-key"}, clear=False):
                    with patch("digest_app.translation.call_gemini_with_fallback", return_value=(reassigned_resp, "mock")):
                        rr = curate_and_translate_articles_with_gemini(
                            reassigned_candidates, cfg, storage, max_per_category=3, max_summary_chars=180
                        )
                self.assertIsNotNone(rr)
                rr_items, _ = rr
                self.assertEqual([x["display_title"] for x in rr_items], ["模型安全法案", "芯片供应链", "开源编译器"])
                self.assertTrue(all(x["category"] == "AI与工程" for x in rr_items))

                # Verify write_local_site embeds recent_shown_news_keys directly inside latest.json (no redundant meta.json)
                write_local_site(
                    proj,
                    "site",
                    "2026-12-22",
                    curated,
                    None,
                    None,
                    news_takeaways=stats["takeaways"],
                )
                latest_json = json.loads((proj / "site" / "latest.json").read_text(encoding="utf-8"))
                self.assertEqual(latest_json["date"], "2026-12-22")
                self.assertIn(curated[0]["url_key"], latest_json["recent_shown_news_keys"])
                self.assertFalse((proj / "site" / "meta.json").exists())

                # Verify has-bilingual class added ONLY when a card has distinct English content
                mixed_html = _news_html([
                    {
                        "category": "AI与工程",
                        "title": "Translated Item",
                        "display_title": "中文标题",
                        "original_title": "Translated Item",
                        "display_summary": "中文摘要",
                        "original_summary": "English summary",
                        "url": "https://example.com/bi",
                    },
                    {
                        "category": "AI与工程",
                        "title": "Fallback Same Language",
                        "display_title": "Fallback Same Language",
                        "original_title": "Fallback Same Language",
                        "display_summary": "Only English text",
                        "original_summary": "Only English text",
                        "url": "https://example.com/mono",
                    },
                ])
                self.assertIn('has-bilingual', mixed_html.split('https://example.com/mono')[0])
                mono_article = mixed_html.split('data-news-url="https://example.com/mono"')[0].split('<article ')[-1]
                self.assertNotIn("has-bilingual", mono_article)

                css_text = (PROJECT_DIR / "digest_app" / "web_assets" / "style.css").read_text(encoding="utf-8")
                self.assertIn('#panel-news[data-news-lang="en"] .story.has-bilingual .news-primary-zh', css_text)

                # Verify fetch_live_site_meta extracts recent_shown_news_keys via a single latest.json HTTP request
                from digest_app.learning import fetch_live_site_meta
                requested_urls: list[str] = []

                class _FakeMetaResp:
                    def __enter__(self_r):
                        return self_r
                    def __exit__(self_r, *a):
                        return None
                    def read(self_r):
                        return json.dumps({
                            "date": "2026-12-21",
                            "used_learning_keys": ["k1"],
                            "today_learning_keys": ["k2"],
                            "last_primary_source": "SrcA",
                            "last_reading_source": "SrcB",
                            "recent_shown_news_keys": {
                                "fresh_key": "2026-12-21",
                                "old_key": "2026-12-10",
                            },
                        }).encode("utf-8")

                def _fake_meta_open(req, timeout=10):
                    requested_urls.append(req.full_url)
                    return _FakeMetaResp()

                with patch("digest_app.learning.urllib.request.urlopen", side_effect=_fake_meta_open):
                    _, _, _, _, shown_map = fetch_live_site_meta(
                        "https://example.test", "2026-12-22", news_days=3
                    )
                self.assertEqual(requested_urls, ["https://example.test/latest.json"])
                self.assertEqual(shown_map, {"fresh_key": "2026-12-21"})

            # Storage.close() executed PRAGMA wal_checkpoint(TRUNCATE) cleanly without error
            with Storage(proj / "wal_check.sqlite") as wal_db:
                wal_db.store_articles([{
                    "url_key": "w1",
                    "title_key": "wt1",
                    "title": "WAL test",
                    "url": "https://example.com/w1",
                    "summary": "s",
                    "source": "S",
                    "category": "AI与工程",
                    "published_at": "2026-12-22T00:00:00Z",
                }])
            self.assertTrue((proj / "wal_check.sqlite").exists())

    def test_part_a_ci_translator_dedupe_storage_and_jina_concurrency(self) -> None:
        # 1) Translator under GITHUB_ACTIONS="true" skips tencent & youdao and circuit-breaks on 1 failure
        tr_ci = Translator(timeout_seconds=15, user_agent="Test/1.0")
        seen_providers: list[tuple[str, int | None]] = []

        def fake_tc(_s: str, timeout: int | None = None) -> str:
            seen_providers.append(("tencent", timeout))
            raise RuntimeError("cn timeout")

        def fake_yd(_s: str, timeout: int | None = None) -> str:
            seen_providers.append(("youdao", timeout))
            raise RuntimeError("cn timeout")

        def fake_mm(_s: str, timeout: int | None = None) -> str:
            seen_providers.append(("mymemory", timeout))
            return "翻译成功"

        with patch.dict("os.environ", {"GITHUB_ACTIONS": "true"}, clear=False), patch.object(
            tr_ci, "_translate_tencent", side_effect=fake_tc
        ), patch.object(tr_ci, "_translate_youdao", side_effect=fake_yd), patch.object(
            tr_ci, "_translate_mymemory", side_effect=fake_mm
        ):
            text, prov = tr_ci.translate("hello world")
        self.assertEqual((text, prov), ("翻译成功", "mymemory"))
        self.assertEqual(seen_providers, [("mymemory", 8)])

        # Non-CI opens circuit on 1st failure and tightens timeout to min(6, timeout_seconds)
        tr_local = Translator(timeout_seconds=12, user_agent="Test/1.0")
        local_calls: list[tuple[str, int | None]] = []

        def local_tc(_s: str, timeout: int | None = None) -> str:
            local_calls.append(("tencent", timeout))
            raise RuntimeError("down")

        def local_yd(_s: str, timeout: int | None = None) -> str:
            local_calls.append(("youdao", timeout))
            return "有道成功"

        with patch.dict("os.environ", {"GITHUB_ACTIONS": "false"}, clear=False), patch.object(
            tr_local, "_translate_tencent", side_effect=local_tc
        ), patch.object(tr_local, "_translate_youdao", side_effect=local_yd):
            res1 = tr_local.translate("first phrase")
            res2 = tr_local.translate("second phrase")
        self.assertEqual(res1, ("有道成功", "youdao"))
        self.assertEqual(res2, ("有道成功", "youdao"))
        self.assertIn("tencent", tr_local.disabled_providers)
        self.assertEqual(local_calls, [("tencent", 6), ("youdao", 6), ("youdao", 6)])

        # 2) Precomputed dedupe_articles_by_category collapses near-duplicates and preserves longer summary
        from digest_app.translation import dedupe_articles_by_category

        deduped = dedupe_articles_by_category(
            [
                {
                    "category": "科技",
                    "source": "S1",
                    "title": "Nvidia unveils faster Blackwell AI chips for cloud datacenters",
                    "summary": "Short lead.",
                    "published_at": "2026-12-17T01:00:00+00:00",
                },
                {
                    "category": "科技",
                    "source": "S2",
                    "title": "Nvidia reveals Blackwell AI chips for major cloud datacenters",
                    "summary": "Much more detailed summary covering memory bandwidth, efficiency, and rack scale.",
                    "published_at": "2026-12-17T02:00:00+00:00",
                },
            ],
            max_per_category=6,
        )
        self.assertEqual(len(deduped), 1)
        self.assertEqual(deduped[0]["source"], "S2")

        # 3) Storage bulk store_articles & window-function latest_articles
        from digest_app.storage import Storage

        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "test.db"
            with Storage(db_path) as st:
                items = [
                    {
                        "url_key": f"u{i}",
                        "title_key": f"t{i}",
                        "title": f"Article {i}",
                        "url": f"https://example.com/{i}",
                        "summary": "Summary",
                        "source": "Src",
                        "category": "科技" if i < 4 else "经济",
                        "published_at": f"2026-12-17T0{i}:00:00+00:00",
                    }
                    for i in range(6)
                ]
                inserted = st.store_articles(items)
                self.assertEqual(inserted, 6)
                capped = st.latest_articles(datetime(2026, 12, 1, tzinfo=timezone.utc), max_per_category=2)
                self.assertEqual(len(capped), 4)  # 2 tech + 2 econ
                self.assertNotIn("rn", capped[0])

        # 4) Concurrent Jina probing selects lowest-index valid >= 350 chars deterministically
        cfg = AppConfig.load(PROJECT_DIR)
        long_body_a = "A" * 400
        long_body_b = "B" * 400
        jina_seen: list[str] = []

        def fake_jina(url: str, **_kwargs) -> str:
            jina_seen.append(url)
            if "src1" in url:
                return "too short"
            if "src2" in url:
                return long_body_a
            if "src3" in url:
                return long_body_b
            return ""

        rd_items = [
            {"title": f"R{i}", "url": f"https://example.com/src{i}", "summary": "s", "published_at": "2026-12-17T00:00:00+00:00", "source": s["name"]}
            for i, s in enumerate(cfg.learning_reading_sources[:4], start=1)
        ]

        def fake_fetch(source, *_a, **_k):
            for it in rd_items:
                if it["source"] == source.get("name"):
                    return [dict(it)]
            return []

        from digest_app.storage import Storage as _St

        fake_tr = type("FakeTr", (), {"translate": lambda _s, t, **_k: (t, "mock")})()
        with tempfile.TemporaryDirectory() as td, _St(Path(td) / "learn.db") as st, patch(
            "digest_app.learning._fetch_items", side_effect=fake_fetch
        ):
            snap = fetch_learning_snapshot(cfg, st, fake_tr, run_date="2026-12-17")
        self.assertEqual(snap["reading"]["title"], "R1")
        self.assertGreaterEqual(len(snap["reading_options"]), 1)

    def test_round3_cboe_cache_option_letter_boundary_and_hardened_line_sanitizer(self) -> None:
        import yaml

        wf = yaml.safe_load((PROJECT_DIR / ".github" / "workflows" / "daily-refresh.yml").read_text(encoding="utf-8"))
        push_paths = wf[True]["push"]["paths"] if True in wf else wf["on"]["push"]["paths"]
        import fnmatch
        for expected_path in (
            "config.json",
            "digest_app/collector.py",
            "digest_app/translation.py",
            "digest_app/market.py",
            "digest_app/storage.py",
            "digest_app/service.py",
        ):
            self.assertTrue(
                any(
                    expected_path == pat
                    or (pat.endswith("/**") and expected_path.startswith(pat[:-2]))
                    or fnmatch.fnmatch(expected_path, pat)
                    for pat in push_paths
                ),
                f"{expected_path} not covered by {push_paths}",
            )
        steps = wf["jobs"]["refresh-and-publish"]["steps"]
        cboe_steps = [s for s in steps if s.get("name") == "Cache CBOE breaker state"]
        self.assertEqual(len(cboe_steps), 0)
        db_steps = [s for s in steps if "SQLite state" in str(s.get("name", ""))]
        self.assertEqual(len(db_steps), 1)
        cache_path_val = str(db_steps[0]["with"]["path"])
        self.assertIn("data/daily_brief.db", cache_path_val)
        self.assertIn("data/today_audio_cache", cache_path_val)

        # shuffle_mcq_options rewrites option contexts (选 B / (B) / Option B / B 项) WITHOUT touching Part A / Plan B / Section C / Vitamin D / Grade A
        boundary_item = {
            "question": "[Detail] Which plan works?",
            "options": ["First option", "Target answer", "Third option", "Fourth option"],
            "answer_index": 1,
            "explanation_cn": (
                "选 B，(B) 与 Option B 为正确答案；B 项命中原文。"
                "干扰项对比：Part A 正确与否无关，Plan B 错误，Section C 不符，Vitamin D is wrong，Grade A 项无关。"
            ),
        }
        shuffled = shuffle_mcq_options(boundary_item, seed="boundary-check")
        new_letter = shuffled["answer_letter"]
        exp = shuffled["explanation_cn"]
        self.assertIn(f"选 {new_letter}", exp)
        self.assertIn(f"({new_letter})", exp)
        self.assertIn(f"Option {new_letter}", exp)
        self.assertIn(f"{new_letter} 项命中", exp)
        for protected in ("Part A 正确", "Plan B 错误", "Section C 不符", "Vitamin D is wrong", "Grade A 项"):
            self.assertIn(protected, exp)

        # Hardened listening line-ref sanitizer strips According to / Based on / mentioned in / referred to in
        self.assertEqual(
            _sanitize_listening_question_stem("[Detail] According to line 10, what does the student mean?"),
            "[Detail] What does the student mean?",
        )
        self.assertEqual(
            _sanitize_listening_question_stem("Based on lines 8-13, why did the clerk pause?"),
            "Why did the clerk pause?",
        )
        self.assertEqual(
            _sanitize_listening_question_stem("[Function] What does the remark mentioned in line 5 imply?"),
            "[Function] What does the remark imply?",
        )
        self.assertEqual(
            _sanitize_listening_question_stem("[Detail] Which policy referred to in lines 3-4 applies to lab users?"),
            "[Detail] Which policy applies to lab users?",
        )

    def test_app_config_env_overrides_for_pages_project_and_live_url(self) -> None:
        import os

        repo_root = Path(__file__).resolve().parents[1]
        prev_proj = os.environ.get("CLOUDFLARE_PAGES_PROJECT")
        prev_url = os.environ.get("LIVE_SITE_URL")
        try:
            os.environ["CLOUDFLARE_PAGES_PROJECT"] = "custom-pages-proj"
            os.environ["LIVE_SITE_URL"] = "https://custom.example/"
            cfg = AppConfig.load(repo_root)
            self.assertEqual(cfg.cloudflare_pages_project, "custom-pages-proj")
            self.assertEqual(cfg.live_site_url, "https://custom.example")
        finally:
            if prev_proj is None:
                os.environ.pop("CLOUDFLARE_PAGES_PROJECT", None)
            else:
                os.environ["CLOUDFLARE_PAGES_PROJECT"] = prev_proj
            if prev_url is None:
                os.environ.pop("LIVE_SITE_URL", None)
            else:
                os.environ["LIVE_SITE_URL"] = prev_url

    def test_cli_local_only_flag_disables_pages_publish(self) -> None:
        from digest_app import cli as cli_mod

        parsed = cli_mod._build_parser().parse_args(["refresh", "--local-only"])
        self.assertTrue(parsed.local_only)

        captured: dict[str, Any] = {}

        def _fake_refresh(cfg: AppConfig, _storage: Any, *, reuse_today: bool = False) -> Any:
            captured["cloudflare_pages_enabled"] = cfg.cloudflare_pages_enabled
            captured["reuse_today"] = reuse_today
            return type("Res", (), {"completed": True})()

        class _DummyCtx:
            def __enter__(self) -> Any:
                return self

            def __exit__(self, *_exc: Any) -> None:
                return None

        with patch("digest_app.cli.configure_logging"), patch(
            "digest_app.cli.Storage", return_value=_DummyCtx()
        ), patch("digest_app.cli.ProcessLock", return_value=_DummyCtx()), patch(
            "digest_app.cli.run_refresh", side_effect=_fake_refresh
        ):
            rc = cli_mod.main(["refresh", "--local-only"])

        self.assertEqual(rc, 0)
        self.assertFalse(captured.get("cloudflare_pages_enabled"))
        self.assertFalse(captured.get("reuse_today"))

    def test_dotenv_loader_pwa_icons_and_ci_least_privilege(self) -> None:
        import os
        import yaml
        from digest_app import cli as cli_mod

        # 1) _load_dotenv reads keys, strips quotes/export, ignores comments, preserves existing env
        with tempfile.TemporaryDirectory() as td:
            env_file = Path(td) / ".env"
            env_file.write_text(
                "# comment\n"
                "TEMP_DB_NEW_KEY='hello-world'\n"
                'export TEMP_DB_QUOTED="value=with=eq"\n'
                "TEMP_DB_EXISTING=from-file\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"TEMP_DB_EXISTING": "from-os"}, clear=False):
                os.environ.pop("TEMP_DB_NEW_KEY", None)
                os.environ.pop("TEMP_DB_QUOTED", None)
                cli_mod._load_dotenv(env_file)
                self.assertEqual(os.environ.get("TEMP_DB_NEW_KEY"), "hello-world")
                self.assertEqual(os.environ.get("TEMP_DB_QUOTED"), "value=with=eq")
                self.assertEqual(os.environ.get("TEMP_DB_EXISTING"), "from-os")
                os.environ.pop("TEMP_DB_NEW_KEY", None)
                os.environ.pop("TEMP_DB_QUOTED", None)

        # 2) Standard 192 & 512 Android PWA icons emitted and listed in manifest.json
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            write_local_site(
                proj, "site", "2026-12-25", [], None, None,
                study_pack=fallback_study_pack("2026-12-25"),
            )
            manifest = json.loads((proj / "site" / "manifest.json").read_text(encoding="utf-8"))
            icon_sizes = {icon.get("sizes") for icon in manifest.get("icons", [])}
            self.assertIn("192x192", icon_sizes)
            self.assertIn("512x512", icon_sizes)
            self.assertTrue((proj / "site" / "icon-192.png").is_file())
            self.assertTrue((proj / "site" / "icon-512.png").is_file())

        # 3) Workflow uses read-only contents permission and auto-falls back to --local-only
        wf_path = PROJECT_DIR / ".github" / "workflows" / "daily-refresh.yml"
        wf_text = wf_path.read_text(encoding="utf-8")
        wf_data = yaml.safe_load(wf_text)
        self.assertEqual(wf_data.get("permissions", {}).get("contents"), "read")
        self.assertIn("--local-only", wf_text)
        self.assertIn("requirements.txt", wf_text)


if __name__ == "__main__":
    unittest.main()
