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
from digest_app.local_site import _market_html, _news_html, _today_panel_html, write_local_site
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


class CoreTests(unittest.TestCase):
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
            self.assertIn("纯人声托福精听", html)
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

    def test_japanese_week_curriculum_and_ui_markers(self) -> None:
        cfg = AppConfig.load(PROJECT_DIR)
        self.assertIn(cfg.learning_japanese_week, {1, 2, 3, 4})

        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            (proj / "config.json").write_text(
                json.dumps(
                    {
                        "sources": [{"name": "S", "url": "https://example.com/rss"}],
                        "learning": {"japanese_week": 9},
                    }
                ),
                encoding="utf-8",
            )
            clamped = AppConfig.load(proj)
            self.assertEqual(clamped.learning_japanese_week, 4)

        for week in (1, 2, 3, 4):
            pack = fallback_study_pack("2026-12-15", "N5-starter", japanese_week=week)
            self.assertEqual(pack["japanese_week"], week)
            self.assertEqual(len(pack["jp_builder"]), 3)
            self.assertEqual(len(pack["jp_particle_cloze"]), 3)

        fb = fallback_study_pack("2026-12-15", "N5-starter", japanese_week=3)
        bad_raw = {
            "jp_builder": [
                {"cn_prompt": "错罗马音", "chunks": ["watashi wa", "gohan", "tabemasu"]},
            ],
            "jp_particle_cloze": [
                {
                    "cn_prompt": "数量不匹配",
                    "template_jp": "私は家___帰ります。",
                    "blanks": [],
                }
            ],
        }
        norm = _normalize_japanese_pack(bad_raw, fb, "N5-starter", japanese_week=3)
        self.assertEqual(norm["jp_builder"], fb["jp_builder"])
        self.assertEqual(norm["jp_particle_cloze"], fb["jp_particle_cloze"])

        with tempfile.TemporaryDirectory() as temp_dir:
            proj = Path(temp_dir)
            index_path = write_local_site(
                proj,
                "site",
                "2026-12-15",
                [],
                None,
                None,
                study_pack=fb,
            )
            html = index_path.read_text(encoding="utf-8")
            self.assertIn('data-task-key="jp_grammar"', html)
            self.assertIn("今日 9 项核心打卡", html)
            self.assertIn('id="jp-cheat-drawer"', html)
            self.assertIn('id="jp-conjugation-drill"', html)
            self.assertIn('data-builder-card="0"', html)
            self.assertIn('data-cloze-card="0"', html)
            app_js = next((index_path.parent / "assets").glob("app.*.js")).read_text(encoding="utf-8")
            style_css = next((index_path.parent / "assets").glob("style.*.css")).read_text(encoding="utf-8")
            self.assertIn('"japanese_week": 3', html)
            self.assertIn("4 项任务", html)
            self.assertIn("--correct: #15803d;", style_css)
            self.assertIn("--wrong: #b42318;", style_css)
            self.assertIn("function isJpDrillVisible()", app_js)
            self.assertIn("function stopDrillPaceBar(", app_js)
            self.assertNotIn("copy-en-draft", html)
            self.assertNotIn("copy-jp-draft", html)
            self.assertNotIn("function copyText(", app_js)
            latest = json.loads(
                (index_path.parent / "latest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(latest["japanese_week"], 3)

    def test_jp_builder_strict_order_and_accepted_orders(self) -> None:
        fb = fallback_study_pack("2026-12-16", "N5-starter", japanese_week=1)["jp_builder"]
        raw = [
            {
                "cn_prompt": "我昨天在食堂和朋友吃了拉面。",
                "prefix_jp": "私は",
                "chunks": ["きのう", "食堂で", "友達と", "ラーメンを"],
                "suffix_jp": "食べました。",
                "star_index": 2,
                "accepted_orders": [
                    ["きのう", "友達と", "食堂で", "ラーメンを"],
                    ["私は", "きのう", "食堂で", "友達と"],  # invalid: wrong chunk multiset
                    ["きのう", "食堂で", "友達と"],  # invalid: wrong length
                ],
            },
            fb[1],
            fb[2],
        ]
        norm, _ = _extract_valid_jp_builders(raw, [], 3)
        self.assertEqual(len(norm), 3)
        self.assertEqual(
            norm[0]["accepted_orders"],
            [["きのう", "友達と", "食堂で", "ラーメンを"]],
        )
        self.assertEqual(norm[0]["star_index"], 2)

        # Verify strict frontend grading logic rejects broken order even if last verb matches
        with tempfile.TemporaryDirectory() as temp_dir:
            site_root = Path(temp_dir)
            html = write_local_site(
                site_root,
                "site",
                "2026-12-16",
                [],
                None,
                None,
                study_pack=fallback_study_pack("2026-12-16", "N5-starter", japanese_week=1),
            ).read_text(encoding="utf-8")
            app_js_files = list((site_root / "site" / "assets").glob("app.*.js"))
            self.assertEqual(len(app_js_files), 1)
            app_js = app_js_files[0].read_text(encoding="utf-8")
        self.assertIn("data-accepted-orders=", html)
        self.assertNotIn("userChunks.slice(0, -1).every", app_js)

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

    def test_grade_js_dedupe_and_japanese_week_logic(self) -> None:
        node_script = """
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import assert from "node:assert/strict";
const src = readFileSync("functions/api/grade.js", "utf8");
assert.ok(src.includes("JP_WEEK_SPECS"));
assert.ok(src.includes("isDuplicateRetest"));
assert.ok(src.includes("calcBigramOverlap"));
const aiCommonSrc = readFileSync("functions/_lib/ai_common.js", "utf8");
assert.ok(aiCommonSrc.includes("deepseek-flash"));
assert.ok(src.includes("gemini-4-hydrogen"));
assert.ok(src.includes("gemini-3.8-flash"));
assert.ok(src.includes("thinkingLevel"));
assert.ok(!src.includes("deepseek-chat"));
assert.ok(!src.includes("gemini-2.5-flash"));
const mod = await import(pathToFileURL("functions/api/grade.js").href);
const helperCode = src.replace(/^import\\s+\\{[\\s\\S]*?\\}\\s+from\\s+["'][^"']+["'];\\s*/gm, "").split("async function callGemini")[0];
const helperUrl = "data:text/javascript;base64," + Buffer.from(
  helperCode + "\\nexport { DEEPSEEK_EN_SYSTEM, EN_SCHEMA, buildEnglishPrompt, buildJapanesePrompt, normalizeCompareText, calcBigramOverlap };",
  "utf8"
).toString("base64");
const helper = await import(helperUrl);
assert.ok(helper.EN_SCHEMA.properties.toefl_score_band);
assert.ok(helper.EN_SCHEMA.properties.rubric_cn);
assert.ok(helper.EN_SCHEMA.required.includes("toefl_score_band"));
assert.ok(helper.EN_SCHEMA.required.includes("rubric_cn"));
assert.ok(helper.DEEPSEEK_EN_SYSTEM.includes("toefl_score_band"));
assert.ok(helper.DEEPSEEK_EN_SYSTEM.includes("rubric_cn"));
const p3 = helper.buildJapanesePrompt({ promptCn: "测试", userDraft: "テスト", reference: "", isRetest: false, japaneseWeek: 3 });
assert.ok(p3.includes("Week 3"));
assert.ok(p3.includes("同骨架换词"));
assert.ok(p3.includes("10–26 个中文字"));
const p3Retest = helper.buildJapanesePrompt({ promptCn: "测试", userDraft: "テスト", reference: "", isRetest: true, japaneseWeek: 3 });
assert.ok(p3Retest.includes('retest_skeleton_cn 与 retest_cn 均必须返回空字符串 ""'));
assert.ok(p3Retest.includes("不再生成新的复测题"));
const enPrompt = helper.buildEnglishPrompt({ promptCn: "测试", userDraft: "test", reference: "", isRetest: false });
const enRetestPrompt = helper.buildEnglishPrompt({ promptCn: "测试", userDraft: "test", reference: "", isRetest: true });
const emailPrompt = helper.buildEnglishPrompt({ promptCn: "申请延期", userDraft: "Could you grant an extension?", reference: "", isRetest: false, taskType: "write_email" });
assert.ok(emailPrompt.includes("Write an Email"));
assert.ok(emailPrompt.includes("礼貌"));
assert.ok(enPrompt.includes("托福 100+"));
assert.ok(enPrompt.includes("Academic Discussion"));
assert.ok(!enPrompt.includes("雅思 7.0"));
assert.ok(enPrompt.includes("指定中文单句/双句的翻译或复测练习"));
assert.ok(enPrompt.includes("不是 120 词完整作文"));
assert.ok(enPrompt.includes("仅按句子级语言质量打分"));
assert.ok(enPrompt.includes("严禁以「篇幅短"));
assert.ok(enPrompt.includes("4.5–5.0"));
assert.ok(enPrompt.includes("同骨架换词"));
assert.ok(enPrompt.includes("12–30 个中文字"));
assert.ok(enRetestPrompt.includes('retest_skeleton_cn 与 retest_cn 均必须返回空字符串 ""'));
assert.ok(enRetestPrompt.includes("不再生成新的复测题"));
const normEn = helper.normalizeGradeResult({
  praise_cn: "不错",
  is_zero_bug: false,
  toefl_score_band: "4.0/5",
  rubric_cn: "切题清晰。",
  bugs: [],
  corrected_en: "Test response.",
  lego_blocks: ["A while B"],
  retest_cn: "新句子测试",
}, "en");
assert.equal(normEn.toefl_score_band, "4.0/5");
assert.equal(normEn.rubric_cn, "切题清晰。");
assert.ok(helper.isDuplicateRetest("我昨天在图书馆看书。", "我昨天在图书馆看书"));
assert.ok(helper.isDuplicateRetest("我昨天在食堂和朋友一起吃拉面。", "我昨天在食堂和朋友一起吃午饭。"));
assert.ok(!helper.isDuplicateRetest("我昨天在图书馆看书。", "明天早上我在咖啡馆喝咖啡。"));

// Runtime check: onRequestPost with is_retest=true clears retest_cn and skips duplicate retest retry
let fetchCalls = 0;
const origFetch = globalThis.fetch;
globalThis.fetch = async () => {
  fetchCalls += 1;
  return new Response(JSON.stringify({
    choices: [{
      message: {
        content: JSON.stringify({
          praise_cn: "主谓一致正确",
          is_zero_bug: false,
          toefl_score_band: "4.0/5",
          rubric_cn: "语义基本忠实。",
          bugs: [{ tag: "① 主谓一致", original: "have", fix: "has", reason_cn: "单数主语配 has" }],
          corrected_en: "The student has a book.",
          lego_blocks: ["S + has + O"],
          retest_cn: "那个学生有一本书。",
        }),
      },
    }],
  }), { status: 200, headers: { "Content-Type": "application/json" } });
};
try {
  const req = new Request("https://example.com/api/grade", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      mode: "en",
      prompt_cn: "那个学生有一本书。",
      user_draft: "The student have a book.",
      is_retest: true,
    }),
  });
  const res = await mod.onRequestPost({
    request: req,
    env: { DEEPSEEK_API_KEY: "test-key" },
  });
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.equal(body.result.retest_cn, "");
  assert.equal(fetchCalls, 1);
} finally {
  globalThis.fetch = origFetch;
}
"""
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", node_script],
            cwd=PROJECT_DIR,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)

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
        js = (PROJECT_DIR / "digest_app" / "web_assets" / "app.js").read_text(encoding="utf-8")
        self.assertIn("details.toefl-quiz-gate", js)
        self.assertIn("if (en.blankTotal > 0)", js)

    def test_today_panel_renders_task_sub_progress_holders(self) -> None:
        pack = fallback_study_pack("2026-12-17", "N5-starter")
        html = _today_panel_html("2026-12-17", pack)
        for key in ("en_input", "jp_grammar", "jp_input", "jp_output"):
            self.assertIn(f'data-task-progress="{key}"', html)

    def test_app_js_checkin_rules_no_premature_completion(self) -> None:
        js = (PROJECT_DIR / "digest_app" / "web_assets" / "app.js").read_text(encoding="utf-8")
        self.assertIn("function getEnInputProgress()", js)
        self.assertIn("function maybeCompleteEnInput(", js)
        self.assertIn("function getJpGrammarProgress()", js)
        self.assertIn("function renderTaskSubProgress()", js)
        self.assertIn("rounds_completed", js)
        self.assertIn("drafts.every(Boolean)", js)
        self.assertNotIn(
            'if (allowAutoComplete && quizId === "en_listen" && cards.length > 0 && locked === cards.length) {\n        markTaskCompleted("en_input");',
            js,
        )
        self.assertNotIn(
            'if (fromDrillDone) {\n        markTaskCompleted("jp_grammar");',
            js,
        )
        # Ensure updateQuizScore delegates both en_listen and en_read to maybeCompleteEnInput
        self.assertIn('quizId === "en_listen" || quizId === "en_read"', js)
        self.assertIn("maybeCompleteEnInput(allowAutoComplete)", js)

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
            "digest_app/web_assets/app.js",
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
            ext_start = html.index('data-subtab-panel="english" data-subtab-key="extensive"')
            read_start = html.index('data-subtab-panel="english" data-subtab-key="reading"')
            out_start = html.index('data-subtab-panel="english" data-subtab-key="en_output"')
            self.assertIn("扩展泛读推荐", html[ext_start:read_start])
            self.assertNotIn("扩展泛读推荐", html[read_start:out_start])
            self.assertIn("托福阅读自测", html)
            self.assertNotIn("T/F/NG", html)
            css = (PROJECT_DIR / "digest_app" / "web_assets" / "style.css").read_text(encoding="utf-8")
            self.assertNotIn("max-height: 460px", css)

    def test_japanese_phonetics_validator_week1_cleanup_and_kuru_drill(self) -> None:
        self.assertTrue(_is_valid_phonetic_pair("促音", "きって", "きて"))
        self.assertTrue(_is_valid_phonetic_pair("长音", "びーる", "びる"))
        self.assertTrue(_is_valid_phonetic_pair("长音", "とおり", "とり"))
        self.assertFalse(_is_valid_phonetic_pair("促音", "きっさてん", "きさ"))
        self.assertFalse(_is_valid_phonetic_pair("促音", "がっこう", "かこ"))
        self.assertFalse(_is_valid_phonetic_pair("促音", "さっか", "さこ"))

        for entry in _JAPANESE_FALLBACK_BANK:
            for phon in entry["jp_phonetics"]:
                self.assertTrue(
                    _is_valid_phonetic_pair(phon["pair_type"], phon["target_kana"], phon["distractor_kana"]),
                    msg=f"Invalid fallback phonetic pair: {phon}",
                )

        fb = fallback_study_pack("2026-12-16", "N5-starter", japanese_week=1)
        bad_phon_raw = {
            "jp_phonetics": [
                {
                    "pair_type": "促音",
                    "target_word": "喫茶店",
                    "target_kana": "きっさてん",
                    "distractor_word": "記者",
                    "distractor_kana": "きさ",
                }
            ]
        }
        guarded = _normalize_japanese_pack(bad_phon_raw, fb, "N5-starter", japanese_week=1)
        self.assertEqual(guarded["jp_phonetics"], fb["jp_phonetics"])

        # Verify app.js buildDrillChoices avoids 來て / 来て(きて) collision for 来る
        node_script = """
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
const js = readFileSync("digest_app/web_assets/app.js", "utf8");
const start = js.indexOf("function shuffleCopy(");
const end = js.indexOf("function updateDrillStatsUI(");
const fnCode = js.slice(start, end);
const kuru = { dict: "来る", kana: "くる", cn: "来", grp: "三类", masu: "来ます(きます)", masen: "来ません(きません)", mashita: "来ました(きました)", te: "来て(きて)", nai: "来ない(こない)", ta: "来た(きた)" };
const mod = await import("data:text/javascript;base64," + Buffer.from(
  "const JP_VERB_BANK = [" + JSON.stringify(kuru) + "];\\nconst JP_ADJ_BANK = [];\\nconst pickRand = (a) => a[0];\\n" + fnCode + "\\nexport { buildDrillChoices, stripReadingHint };",
  "utf8"
).toString("base64"));
const cTe = mod.buildDrillChoices(kuru.te, ["来て", "来って", "来んで", "来いて", kuru.ta, kuru.nai], [kuru.masu, kuru.masen, kuru.mashita]);
assert.equal(cTe.length, 4);
assert.equal(new Set(cTe.map(mod.stripReadingHint)).size, 4);
const cNai = mod.buildDrillChoices(kuru.nai, [kuru.masen, kuru.te, kuru.ta, "来ない"], [kuru.masu, kuru.masen, kuru.mashita]);
assert.equal(cNai.length, 4);
assert.equal(new Set(cNai.map(mod.stripReadingHint)).size, 4);
"""
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", node_script],
            cwd=PROJECT_DIR,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)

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
        node_check = subprocess.run(
            [
                "node",
                "-e",
                (
                    iife_script
                    + '\nconst assert = require("node:assert/strict");'
                    + '\nassert.equal(typeof globalThis.__SYNC_MERGE__.mergeDailyProgress, "function");'
                    + '\nconst res = globalThis.__SYNC_MERGE__.computeEnInputProgress({listenDone: 4, listenTotal: 4, blankDone: 0, listeningBlanks: [], readDone: 4, readTotal: 4});'
                    + '\nassert.equal(res.allDone, true);'
                ),
            ],
            cwd=PROJECT_DIR,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(node_check.returncode, 0, msg=node_check.stderr or node_check.stdout)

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
        ext_pos = html.index('data-subtab-panel="english" data-subtab-key="extensive"')
        read_pos = html.index('data-subtab-panel="english" data-subtab-key="reading"')
        out_pos = html.index('data-subtab-panel="english" data-subtab-key="en_output"')
        self.assertIn("扩展泛读推荐", html[ext_pos:read_pos])
        self.assertNotIn("扩展泛读推荐", html[read_pos:out_pos])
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

    def test_round3_jp_builder_swappable_groups(self) -> None:
        raw = [
            {
                "cn_prompt": "我昨天在食堂和朋友一起吃了拉面。",
                "prefix_jp": "私は",
                "chunks": ["きのう", "食堂で", "友達と", "ラーメンを"],
                "suffix_jp": "食べました。",
                "swappable_groups": [
                    ["きのう", "食堂で", "友達と"],
                    ["不存在", "きのう"],  # invalid: not in chunks
                    ["きのう", "きのう"],  # invalid: duplicate
                ],
                "accepted_orders": [],
            },
            {
                "cn_prompt": "助词分离防护",
                "prefix_jp": "私は",
                "chunks": ["食堂", "で", "本を", "読みます"],
                "suffix_jp": "。",
                "swappable_groups": [
                    ["食堂", "で"],  # invalid: contains bare particle + splits noun+particle
                ],
            },
            {
                "cn_prompt": "缺失swappable_groups兼容",
                "prefix_jp": "弟は",
                "chunks": ["駅で", "切符を", "買って", "電車に"],
                "suffix_jp": "乗ります。",
            },
        ]
        norm, _ = _extract_valid_jp_builders(raw, [], 3)
        self.assertEqual(norm[0]["swappable_groups"], [["きのう", "食堂で", "友達と"]])
        self.assertEqual(norm[1]["swappable_groups"], [])
        self.assertEqual(norm[2]["swappable_groups"], [])

        with tempfile.TemporaryDirectory() as td:
            html = write_local_site(
                Path(td),
                "site",
                "2026-12-16",
                [],
                None,
                None,
                study_pack=fallback_study_pack("2026-12-16", "N5-starter", japanese_week=1),
            ).read_text(encoding="utf-8")
        self.assertIn("data-swappable-groups=", html)

    def test_round3_jp_dialogue_blind_speaker_and_naturalness(self) -> None:
        fb_pack = fallback_study_pack("2026-12-16", "N5-starter", japanese_week=1)
        silent_lines = [
            {"speaker": "李", "jp_plain": "こんにちは、どこへ行きますか。", "cn": "你好，去哪里？"},
            {"speaker": "佐藤", "jp_plain": "一階の店でパンを買います。", "cn": "在一楼店里买面包。"},
        ]
        # 1) Unspoken name in question MUST be rejected
        bad_q = [
            {
                "question": "李さんは何をしますか。",
                "options": ["パンを買います", "家に帰ります", "図書館へ行きます", "電車に乗ります"],
                "answer_index": 0,
            },
            {
                "question": "店はどの階にありますか。",
                "options": ["一階", "二階", "三階", "四階"],
                "answer_index": 0,
            },
        ]
        self.assertTrue(_jp_dialogue_uses_unspoken_name(silent_lines, bad_q))
        with self.assertLogs("digest_app.ai_study", level="WARNING"):
            norm_rejected = _normalize_japanese_pack(
                {"jp_dialogue": {"title": "パン屋", "scene_cn": "买面包", "lines": silent_lines, "questions": bad_q}},
                fb_pack,
                "N5-starter",
            )
        self.assertNotIn("李さんは何をしますか。", [q["question"] for q in norm_rejected["jp_dialogue"]["questions"]])

        # 2) Using generic 男の人 / 女の人 without unspoken names MUST pass
        role_q = [
            {
                "question": "女の人は何を買いますか。",
                "options": ["パン", "お茶", "本", "切符"],
                "answer_index": 0,
            },
            {
                "question": "店はどこにありますか。",
                "options": ["一階", "二階", "駅前", "図書館"],
                "answer_index": 0,
            },
        ]
        self.assertFalse(_jp_dialogue_uses_unspoken_name(silent_lines, role_q))
        norm_role = _normalize_japanese_pack(
            {"jp_dialogue": {"title": "パン屋", "scene_cn": "买面包", "lines": silent_lines, "questions": role_q}},
            fb_pack,
            "N5-starter",
        )
        self.assertEqual(norm_role["jp_dialogue"]["questions"][0]["question"], "女の人は何を買いますか。")

        # 3) Explicitly self-introduced name in line 0 allows naming in question
        named_lines = [
            {"speaker": "李", "jp_plain": "こんにちは、李です。一階の店でパンを売っています。", "cn": "你好，我是小李。一楼店里在卖面包。"},
            {"speaker": "A", "jp_plain": "そうですか、ありがとうございます。", "cn": "这样啊，谢谢。"},
        ]
        self.assertFalse(_jp_dialogue_uses_unspoken_name(named_lines, bad_q))

        # 4) Prompt asserts blind-listening speaker rule & natural shop phrasing
        jp_prompt = _build_japanese_prompt("2026-12-16", "N5-starter", japanese_week=1)
        self.assertIn("男の人 / 女の人", jp_prompt)
        self.assertIn("パンを売っています", jp_prompt)
        self.assertIn("文の組み立て", jp_prompt)
        self.assertIn("star_index", jp_prompt)

        # 5) Audio voice assignment preserves distinct Nanami (female) / Keita (male) voices even when male speaks first
        recorded_voices: list[tuple[str, str]] = []
        v2_frame = bytes((0xFF, 0xF3, 0x64, 0xC0)) + b"\x33" * (144 - 4)

        class _FakeJpComm:
            def __init__(self, text: str, voice: str) -> None:
                recorded_voices.append((text, voice))

            async def save(self, out_path: str) -> None:
                Path(out_path).write_bytes(v2_frame * 15)

        gender_pack = {
            "jp_dialogue": {
                "title": "性别声线区分",
                "scene_cn": "校园对话",
                "lines": [
                    {"speaker": "男の人", "jp_plain": "すみません、この店はパンを売っていますか。", "segments": [{"text": "すみません、この店はパンを売っていますか。", "ruby": ""}], "cn": "请问这家店卖面包吗？"},
                    {"speaker": "女の人", "jp_plain": "はい、一階で買えますよ。", "segments": [{"text": "はい、一階で買えますよ。", "ruby": ""}], "cn": "是的，一楼就能买到哦。"},
                ],
                "questions": [],
                "particles": [],
            },
            "jp_phonetics": [],
            "jp_translation": [],
            "jp_builder": [],
            "jp_particle_cloze": [],
        }
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            fake_mod = type("EdgeTtsMod", (), {"Communicate": _FakeJpComm})
            with patch.dict("sys.modules", {"edge_tts": fake_mod}):
                stage_japanese_audio(proj / "site", gender_pack)
        self.assertEqual(recorded_voices[0][1], "ja-JP-KeitaNeural")
        self.assertEqual(recorded_voices[1][1], "ja-JP-NanamiNeural")

    def test_round3_today_eight_tasks_and_reading_quiz_count_unified(self) -> None:
        from digest_app.local_site import DAILY_TASKS, TASK_JUMP_TARGETS

        self.assertEqual(len(DAILY_TASKS), 9)
        self.assertEqual(DAILY_TASKS[2][0], "en_builder")
        self.assertEqual(DAILY_TASKS[4][0], "en_speaking")
        self.assertEqual(TASK_JUMP_TARGETS["en_speaking"][0], "english")
        self.assertEqual(TASK_JUMP_TARGETS["en_speaking"][1], "speaking")
        self.assertEqual(TASK_JUMP_TARGETS["en_builder"][1], "en_output")
        self.assertEqual(TASK_JUMP_TARGETS["en_builder"][3], "en-sentence-builder-section")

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
        self.assertIn("今日 9 项核心打卡", html)
        self.assertIn("今日进度 0 / 9", html)
        self.assertIn('data-task-key="en_speaking"', html)
        self.assertNotIn('data-tab="speaking"', html)
        self.assertNotIn('id="panel-speaking"', html)
        self.assertIn('data-subtab-group="english" data-subtab-key="speaking"', html)
        self.assertEqual(html.count('class="nav-button'), 5)
        self.assertIn('data-task-key="en_builder"', html)
        self.assertIn('data-jump-target="en-sentence-builder-section"', html)
        self.assertIn("托福阅读自测（共 4 题）", html)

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

        # 5) GitHub Actions workflow hardening
        wf = yaml.safe_load((PROJECT_DIR / ".github" / "workflows" / "daily-refresh.yml").read_text(encoding="utf-8"))
        self.assertEqual(wf.get("permissions"), {"contents": "read"})
        job = wf["jobs"]["refresh-and-publish"]
        self.assertEqual(job.get("timeout-minutes"), 20)
        hb_steps = [s for s in job["steps"] if "heartbeat" in str(s.get("name", "")).lower()]
        self.assertEqual(len(hb_steps), 1)
        self.assertIn("HEARTBEAT_URL", hb_steps[0].get("env", {}))

    def test_jp_translation_14d_dedupe_and_jp_drill_round_dedupe(self) -> None:
        from digest_app.ai_study import (
            _normalize_jp_prompt_key,
            extract_recent_jp_history,
        )

        # 1) Normalization treats trailing punctuation / 吗 / 呢 as equivalent near-duplicates
        self.assertEqual(
            _normalize_jp_prompt_key("我在大学学习日语。"),
            _normalize_jp_prompt_key(" 我在大学学习日语吗？ "),
        )
        recent_hist = extract_recent_jp_history(
            [
                {"jp_translation": [{"cn_prompt": "我在大学学习日语。"}, {"cn_prompt": "我在大学学习日语吗？"}]},
                {"jp_translation": [{"cn_prompt": "我每天早上在宿舍喝咖啡。"}]},
            ]
        )
        recent = [item["cn_prompt"] for item in recent_hist]
        self.assertEqual(len(recent), 2)

        # Prompt includes avoid list
        prompt = _build_japanese_prompt("2026-12-20", "N5-starter", japanese_week=1, recent_jp_prompts=recent)
        self.assertIn("DEDUPLICATION RULE (LAST 14 DAYS)", prompt)
        self.assertIn("我在大学学习日语。", prompt)

        # Fallback skips recent normalized prompts
        base_fb = fallback_study_pack("2026-12-20", "N5-starter", japanese_week=1)
        blocked_prompts = [item["cn_prompt"].rstrip("。") + "吗？" for item in base_fb["jp_translation"]]
        deduped_fb = fallback_study_pack(
            "2026-12-20",
            "N5-starter",
            japanese_week=1,
            recent_jp_prompts=blocked_prompts,
        )
        blocked_keys = {_normalize_jp_prompt_key(p) for p in blocked_prompts}
        for item in deduped_fb["jp_translation"]:
            self.assertNotIn(_normalize_jp_prompt_key(item["cn_prompt"]), blocked_keys)

        # Storage recent_study_packs respects before_date and days limit
        with tempfile.TemporaryDirectory() as td:
            st = Storage(Path(td) / "test.db")
            try:
                st.save_study_pack("2026-12-18", {"jp_translation": [{"cn_prompt": "旧句一。"}]})
                st.save_study_pack("2026-12-19", {"jp_translation": [{"cn_prompt": "旧句二。"}]})
                st.save_study_pack("2026-12-20", {"jp_translation": [{"cn_prompt": "今天。"}]})
                packs = st.recent_study_packs("2026-12-20", days=14)
                self.assertEqual(len(packs), 2)
                self.assertEqual([x["cn_prompt"] for x in extract_recent_jp_history(packs)], ["旧句二。", "旧句一。"])
            finally:
                st.close()

        # 2) Verify jp_drill without-replacement selection + 7-day seen avoidance + wrong-answer retry
        node_check = """
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
const src = readFileSync("digest_app/web_assets/app.js", "utf8");
assert.ok(src.includes("drillKey: `${v.dict}::${sp.target}`"));
assert.ok(src.includes("function buildDedupedDrillRound("));
assert.ok(src.includes("recordDrillOutcome(q.drillKey, isOk)"));
assert.ok(src.includes("db_jp_drill_history"));
assert.ok(!src.includes("Array.from({ length: 10 }, () => buildDrillQuestion(jpDrillWeek))"));
const m = src.match(/function buildDedupedDrillRound\\(weekMode, count = 10\\) \\{[\\s\\S]*?\\n    \\}/);
assert.ok(m, "buildDedupedDrillRound not found");
const pool = [
  { drillKey: "食べる::ます形", prompt: "食べる", target: "ます形" },
  { drillKey: "飲む::ます形", prompt: "飲む", target: "ます形" },
  { drillKey: "行く::ます形", prompt: "行く", target: "ます形" },
];
let idx = 0;
const fakeBuild = () => pool[idx++ % pool.length];
const hist = { seen: { "食べる::ます形": "2026-12-19", "飲む::ます形": "2026-12-19" }, wrong: { "飲む::ます形": true } };
const fn = new Function("loadDrillHistory", "buildDrillQuestion", m[0] + "; return buildDedupedDrillRound;")(
  () => hist,
  fakeBuild
);
const round = fn(1, 2);
assert.equal(round.length, 2);
assert.equal(new Set(round.map((q) => q.drillKey)).size, 2);
// 飲む was marked wrong so it MUST be preferred alongside unseen 行く before seen-correct 食べる
assert.deepEqual(new Set(round.map((q) => q.drillKey)), new Set(["飲む::ます形", "行く::ます形"]));
console.log("JP_DRILL_DEDUPE_OK");
"""
        proc = subprocess.run(["node", "--input-type=module", "-e", node_check], capture_output=True, text=True, check=True)
        self.assertIn("JP_DRILL_DEDUPE_OK", proc.stdout)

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
            listen_start = en_html.index('data-subtab-panel="english" data-subtab-key="listen"')
            sp_start = en_html.index('data-subtab-panel="english" data-subtab-key="speaking"')
            read_start = en_html.index('data-subtab-panel="english" data-subtab-key="reading"')
            listen_html = en_html[listen_start:sp_start]
            sp_html = en_html[sp_start:read_start]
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

    def test_jp_near_duplicate_detection_theme_rotation_and_14d_pool_diversity(self) -> None:
        from datetime import date, timedelta

        from digest_app.ai_study import (
            _JP_TRANSLATION_POOL,
            _is_jp_near_duplicate,
            _select_jp_daily_theme,
            extract_recent_jp_history,
        )

        # 1) Spaceless Japanese near-duplicates caught; unrelated polite sentences NOT false-positived
        self.assertTrue(
            _is_jp_near_duplicate(
                "我每天坐公交去公司。",
                "私は毎日バスで会社へ行きます。",
                "我每天坐电车去大学。",
                "私は毎日電車で大学へ行きます。",
            )
        )
        self.assertTrue(
            _is_jp_near_duplicate(
                "明天下午在图书馆和朋友一起学英语。",
                "明日の午後、図書館で友達と英語を勉強します。",
                "今天下午在教室和朋友一起学日语。",
                "今日の午後、教室で友達と日本語を勉強します。",
            )
        )
        # Chinese-side near-duplicate caught even with different Japanese phrasing
        self.assertTrue(
            _is_jp_near_duplicate(
                "我明天早上八点去医院看医生。",
                "あした朝八時に病院で診察を受けます。",
                "我明天早上八点去诊所看医生。",
                "翌朝八時ごろクリニックへ行きます。",
            )
        )
        # Unrelated sentences sharing only basic particles / polite endings pass cleanly
        self.assertFalse(
            _is_jp_near_duplicate(
                "我每天坐电车去大学。",
                "私は毎日電車で大学へ行きます。",
                "下午好像要下雨，出门最好带把折叠伞。",
                "午後は雨が降りそうなので、折りたたみ傘を持っていったほうがいいです。",
            )
        )
        self.assertFalse(
            _is_jp_near_duplicate(
                "晚饭用平底锅炒了卷心菜和胡萝卜。",
                "夕飯にフライパンでキャベツとニンジンを炒めました。",
                "美术馆的展厅里禁止开启闪光灯拍照。",
                "美術館の展示室ではフラッシュを使って撮影してはいけません。",
            )
        )

        # 2) Entire expanded fallback pool has >=30 items and ZERO pairwise near-duplicate collisions
        self.assertGreaterEqual(len(_JP_TRANSLATION_POOL), 30)
        for i in range(len(_JP_TRANSLATION_POOL)):
            for j in range(i + 1, len(_JP_TRANSLATION_POOL)):
                _, a = _JP_TRANSLATION_POOL[i]
                _, b = _JP_TRANSLATION_POOL[j]
                self.assertFalse(
                    _is_jp_near_duplicate(
                        a["cn_prompt"],
                        a["polite_jp"],
                        b["cn_prompt"],
                        b["polite_jp"],
                        cand_casual=a.get("casual_jp", ""),
                        other_casual=b.get("casual_jp", ""),
                    ),
                    f"JP fallback pool near-dup collision: {a['cn_prompt']} <> {b['cn_prompt']}",
                )

        # 3) 14-day consecutive fallback simulation yields 28 unique, non-near-duplicate items
        history_packs: list[dict] = []
        seen_items: list[dict] = []
        start_d = date(2026, 12, 1)
        for offset in range(14):
            d_str = (start_d + timedelta(days=offset)).isoformat()
            recent_hist = extract_recent_jp_history(list(reversed(history_packs)))
            pack = fallback_study_pack(
                d_str,
                "N5-starter",
                japanese_week=1,
                recent_jp_history=recent_hist,
            )
            self.assertEqual(len(pack["jp_translation"]), 2)
            for item in pack["jp_translation"]:
                for prev in seen_items:
                    self.assertFalse(
                        _is_jp_near_duplicate(
                            item["cn_prompt"],
                            item["polite_jp"],
                            prev["cn_prompt"],
                            prev["polite_jp"],
                        ),
                        f"14-day collision on {d_str}: {item['cn_prompt']} <> {prev['cn_prompt']}",
                    )
                seen_items.append(item)
            history_packs.append(pack)
        self.assertEqual(len(seen_items), 28)

        # 4) Prompt rotates daily themes across consecutive days and includes JP history avoid list
        t1 = _select_jp_daily_theme("2026-12-20")
        t2 = _select_jp_daily_theme("2026-12-21")
        self.assertNotEqual(t1["label"], t2["label"])
        recent_hist = extract_recent_jp_history(
            [
                {
                    "jp_translation": [
                        {
                            "cn_prompt": "我每天坐电车去大学。",
                            "polite_jp": "私は毎日電車で大学へ行きます。",
                            "casual_jp": "毎日電車で大学へ行く。",
                        }
                    ]
                }
            ]
        )
        jp_prompt = _build_japanese_prompt(
            "2026-12-21",
            "N5-starter",
            japanese_week=1,
            recent_jp_history=recent_hist,
        )
        self.assertIn("Active Daily Scene Rotation:", jp_prompt)
        self.assertIn(t2["label"], jp_prompt)
        self.assertIn("DEDUPLICATION RULE (LAST 14 DAYS)", jp_prompt)
        self.assertIn("私は毎日電車で大学へ行きます。", jp_prompt)
        self.assertIn("DO NOT default to overused clichés", jp_prompt)

        # 5) _normalize_japanese_pack filters AI near-dups (cross-day & intra-day) and tops up cleanly
        fb = fallback_study_pack("2026-12-21", "N5-starter", japanese_week=1)
        ai_raw = {
            "jp_translation": [
                {
                    # Near-duplicate of recent history (swapped 電車/大学 -> バス/会社)
                    "cn_prompt": "我每天坐公交去公司。",
                    "polite_jp": "私は毎日バスで会社へ行きます。",
                    "casual_jp": "毎日バスで会社へ行く。",
                    "hints": [],
                },
                {
                    # Valid fresh item
                    "cn_prompt": "我在邮局给京都的阿姨寄了一本相册。",
                    "polite_jp": "郵便局から京都の叔母にアルバムを一冊送りました。",
                    "casual_jp": "郵便局から京都の叔母にアルバムを送った。",
                    "hints": ["邮局 ゆうびんきょく"],
                },
                {
                    # Intra-day near-duplicate of the valid fresh item
                    "cn_prompt": "我在邮局给大阪的叔叔寄了一本书。",
                    "polite_jp": "郵便局から大阪の叔父に本を一冊送りました。",
                    "casual_jp": "郵便局から大阪の叔父に本を送った。",
                    "hints": [],
                },
            ],
            "jp_builder": [
                {
                    "cn_prompt": "昨天在食堂吃了拉面。",
                    "prefix_jp": "私は",
                    "chunks": ["きのう", "食堂で", "ラーメン", "を"],
                    "suffix_jp": "食べました。",
                },
                {
                    "cn_prompt": "我想在邮局买邮票寄明信片。",
                    "prefix_jp": "郵便局で",
                    "chunks": ["切手を", "買って", "手紙を", "送り"],
                    "suffix_jp": "ます。",
                },
                {
                    "cn_prompt": "明天去泳池游泳锻炼身体。",
                    "prefix_jp": "あした",
                    "chunks": ["プールで", "一時間", "楽しく", "泳ぎ"],
                    "suffix_jp": "ます。",
                },
            ],
        }
        builder_hist = extract_recent_jp_history(
            [
                {
                    "jp_builder": [
                        {
                            "cn_prompt": "我昨天在食堂和朋友一起吃了拉面。",
                            "prefix_jp": "私は",
                            "chunks": ["きのう", "食堂で", "友達と", "ラーメンを"],
                            "suffix_jp": "食べました。",
                        }
                    ]
                }
            ]
        )
        norm = _normalize_japanese_pack(
            ai_raw,
            fb,
            "N5-starter",
            japanese_week=1,
            run_date="2026-12-21",
            recent_jp_history=recent_hist,
            recent_builder_history=builder_hist,
        )
        self.assertEqual(len(norm["jp_translation"]), 2)
        self.assertEqual(norm["jp_translation"][0]["cn_prompt"], "我在邮局给京都的阿姨寄了一本相册。")
        # Second item topped up from pool must NOT be near-dup of either history or item 0
        self.assertFalse(
            _is_jp_near_duplicate(
                norm["jp_translation"][1]["cn_prompt"],
                norm["jp_translation"][1]["polite_jp"],
                recent_hist[0]["cn_prompt"],
                recent_hist[0]["polite_jp"],
            )
        )
        self.assertFalse(
            _is_jp_near_duplicate(
                norm["jp_translation"][1]["cn_prompt"],
                norm["jp_translation"][1]["polite_jp"],
                norm["jp_translation"][0]["cn_prompt"],
                norm["jp_translation"][0]["polite_jp"],
            )
        )
        # Near-duplicate builder item was skipped and replaced with a fallback item
        self.assertEqual(len(norm["jp_builder"]), 3)
        self.assertNotIn("昨天在食堂吃了拉面。", [b["cn_prompt"] for b in norm["jp_builder"]])

    def test_jp_cross_section_unified_dedupe_and_108_item_fallback_audit(self) -> None:
        from datetime import date, timedelta

        from digest_app.ai_study import (
            _JP_TRANSLATION_POOL,
            _is_jp_near_duplicate,
            _jp_section_text_triple,
            extract_recent_jp_history,
        )
        from digest_app.fallback_banks import (
            _JP_BUILDER_FALLBACK_BY_WEEK,
            _JP_CLOZE_FALLBACK_BY_WEEK,
        )

        # 1) Same-day cross-section chained dedupe: builder/cloze colliding with today's translation/builder
        fb = fallback_study_pack("2026-12-22", "N5-starter", japanese_week=1)
        ai_raw = {
            "jp_translation": [
                {
                    "cn_prompt": "我打算周末在阳台上种两盆薄荷。",
                    "polite_jp": "週末にベランダでミントを二鉢育てるつもりです。",
                    "casual_jp": "週末にベランダでミントを二鉢育てるつもり。",
                    "hints": [],
                },
                {
                    "cn_prompt": "昨晚的雷雨把窗台上的花盆吹倒了。",
                    "polite_jp": "昨夜の雷雨で窓辺の植木鉢が倒れてしまいました。",
                    "casual_jp": "昨夜の雷雨で窓辺の植木鉢が倒れちゃった。",
                    "hints": [],
                },
            ],
            "jp_builder": [
                {
                    # Collides with today's jp_translation[0]
                    "cn_prompt": "我打算周末在阳台种两盆薄荷。",
                    "prefix_jp": "週末に",
                    "chunks": ["ベランダで", "ミントを", "二鉢", "育て"],
                    "suffix_jp": "るつもりです。",
                },
                {
                    # Unique builder item
                    "cn_prompt": "哥哥在车库里修好了旧自行车。",
                    "prefix_jp": "兄は",
                    "chunks": ["車庫で", "古い", "自転車を", "直し"],
                    "suffix_jp": "ました。",
                },
                {
                    # Unique builder item
                    "cn_prompt": "阿姨给我寄了一箱新鲜蜜柑。",
                    "prefix_jp": "叔母が",
                    "chunks": ["新鮮な", "みかんを", "一箱", "送って"],
                    "suffix_jp": "くれました。",
                },
            ],
            "jp_particle_cloze": [
                {
                    # Collides with today's jp_translation[1]
                    "cn_prompt": "昨晚的雷雨把窗台上的花盆吹倒了。",
                    "template_jp": "昨夜の雷雨___窓辺の植木鉢___倒れてしまいました。",
                    "blanks": [
                        {"options": ["で", "に", "を"], "answer": "で"},
                        {"options": ["が", "を", "は"], "answer": "が"},
                    ],
                },
                {
                    # Collides with today's surviving jp_builder item
                    "cn_prompt": "哥哥在车库里修好了旧自行车。",
                    "template_jp": "兄はガレージ___古い自転車___直しました。",
                    "blanks": [
                        {"options": ["で", "に", "へ"], "answer": "で"},
                        {"options": ["を", "が", "に"], "answer": "を"},
                    ],
                },
                {
                    # Unique cloze item
                    "cn_prompt": "请在发票背面签上你的名字。",
                    "template_jp": "レシートの裏___名前___サインしてください。",
                    "blanks": [
                        {"options": ["に", "で", "を"], "answer": "に"},
                        {"options": ["を", "が", "に"], "answer": "を"},
                    ],
                },
            ],
        }
        norm = _normalize_japanese_pack(ai_raw, fb, "N5-starter", japanese_week=1, run_date="2026-12-22")
        today_all = (
            [_jp_section_text_triple("jp_translation", x) for x in norm["jp_translation"]]
            + [_jp_section_text_triple("jp_builder", x) for x in norm["jp_builder"]]
            + [_jp_section_text_triple("jp_particle_cloze", x) for x in norm["jp_particle_cloze"]]
        )
        self.assertEqual(len(today_all), 8)
        self.assertNotIn("我打算周末在阳台种两盆薄荷。", [b["cn_prompt"] for b in norm["jp_builder"]])
        self.assertNotIn("昨晚的雷雨把窗台上的花盆吹倒了。", [c["cn_prompt"] for c in norm["jp_particle_cloze"]])
        self.assertNotIn("哥哥在车库里修好了旧自行车。", [c["cn_prompt"] for c in norm["jp_particle_cloze"]])
        for i in range(len(today_all)):
            for j in range(i + 1, len(today_all)):
                self.assertFalse(
                    _is_jp_near_duplicate(
                        today_all[i][0], today_all[i][1], today_all[j][0], today_all[j][1],
                        cand_casual=today_all[i][2], other_casual=today_all[j][2],
                    ),
                    f"Same-day cross-section collision: {today_all[i]} <> {today_all[j]}",
                )

        # 2) Cross-day cross-section dedupe: history from jp_translation blocks jp_builder & jp_particle_cloze (and vice versa)
        hist_packs = [
            {
                "jp_translation": [
                    {
                        "cn_prompt": "我打算在周六把冬季大衣送到干洗店。",
                        "polite_jp": "土曜日に冬のコートをクリーニング店へ出すつもりです。",
                        "casual_jp": "土曜に冬のコートをクリーニングへ出すつもり。",
                    }
                ],
                "jp_builder": [
                    {
                        "cn_prompt": "妹妹在厨房里烤了一盘巧克力曲奇。",
                        "prefix_jp": "妹は",
                        "chunks": ["台所で", "チョコ", "クッキーを", "焼き"],
                        "suffix_jp": "ました。",
                    }
                ],
            }
        ]
        unified_hist = extract_recent_jp_history(hist_packs)
        prompt = _build_japanese_prompt("2026-12-23", "N5-starter", japanese_week=1, recent_jp_history=unified_hist)
        self.assertIn("CROSS-SECTION ZERO-REUSE RULE", prompt)
        self.assertIn("ALL JP SECTIONS", prompt)
        self.assertIn("クリーニング店へ出すつもりです", prompt)
        self.assertIn("チョコクッキーを焼きました", prompt)

        cross_day_raw = {
            "jp_translation": [
                {
                    # Collides with yesterday's jp_builder!
                    "cn_prompt": "妹妹在厨房里烤了一盘巧克力曲奇。",
                    "polite_jp": "妹は台所でチョコクッキーを一皿焼きました。",
                    "casual_jp": "妹は台所でチョコクッキーを焼いた。",
                    "hints": [],
                },
                {
                    "cn_prompt": "护士提醒我饭后按时测量体温。",
                    "polite_jp": "看護師に食後きちんと体温を測るよう言われました。",
                    "casual_jp": "看護師に食後体温を測ってと言われた。",
                    "hints": [],
                },
            ],
            "jp_builder": [
                {
                    # Collides with yesterday's jp_translation!
                    "cn_prompt": "我周六打算把冬天的外套拿去干洗店。",
                    "prefix_jp": "土曜日に",
                    "chunks": ["冬の", "コートを", "店へ", "出す"],
                    "suffix_jp": "つもりです。",
                },
                {
                    "cn_prompt": "爸爸在庭院修剪枯黄的玫瑰枝。",
                    "prefix_jp": "父は",
                    "chunks": ["庭で", "枯れた", "バラの枝を", "切り"],
                    "suffix_jp": "ました。",
                },
                {
                    "cn_prompt": "学生们在礼堂排练毕业合唱。",
                    "prefix_jp": "学生たちは",
                    "chunks": ["講堂で", "卒業の", "歌を", "練習"],
                    "suffix_jp": "しています。",
                },
            ],
            "jp_particle_cloze": [],
        }
        norm2 = _normalize_japanese_pack(
            cross_day_raw, fb, "N5-starter", japanese_week=1, run_date="2026-12-23", recent_jp_history=unified_hist
        )
        self.assertNotIn("妹妹在厨房里烤了一盘巧克力曲奇。", [t["cn_prompt"] for t in norm2["jp_translation"]])
        self.assertNotIn("我周六打算把冬天的外套拿去干洗店。", [b["cn_prompt"] for b in norm2["jp_builder"]])

        # 3) Full 108-item fallback pool audit (trans=36, builder=36, cloze=36) & cloze integrity
        all_pool = [("trans", _jp_section_text_triple("jp_translation", item)) for _, item in _JP_TRANSLATION_POOL]
        for w, items in _JP_BUILDER_FALLBACK_BY_WEEK.items():
            self.assertEqual(len(items), 9, f"builder W{w} should have 9 items")
            for item in items:
                all_pool.append((f"builder_W{w}", _jp_section_text_triple("jp_builder", item)))
        for w, items in _JP_CLOZE_FALLBACK_BY_WEEK.items():
            self.assertEqual(len(items), 9, f"cloze W{w} should have 9 items")
            for item in items:
                self.assertEqual(item["template_jp"].count("___"), len(item["blanks"]), f"cloze mismatch: {item}")
                for b in item["blanks"]:
                    self.assertIn(b["answer"], b["options"], f"cloze answer missing from options: {item}")
                all_pool.append((f"cloze_W{w}", _jp_section_text_triple("jp_particle_cloze", item)))
        self.assertGreaterEqual(len(all_pool), 108)
        for i in range(len(all_pool)):
            for j in range(i + 1, len(all_pool)):
                t1, a = all_pool[i]
                t2, b = all_pool[j]
                self.assertFalse(
                    _is_jp_near_duplicate(a[0], a[1], b[0], b[1], cand_casual=a[2], other_casual=b[2]),
                    f"Fallback cross-section collision [{t1}]<> [{t2}]: {a[0]} <> {b[0]}",
                )

        # 4) 3 consecutive days of fallback generation in the same week -> zero collisions across all 24 items
        consec_packs: list[dict] = []
        consec_all: list[tuple[str, str, str]] = []
        for off in range(3):
            d_str = (date(2026, 12, 10) + timedelta(days=off)).isoformat()
            hist = extract_recent_jp_history(list(reversed(consec_packs)))
            p = fallback_study_pack(d_str, "N5-starter", japanese_week=1, recent_jp_history=hist)
            consec_packs.append(p)
            consec_all.extend(_jp_section_text_triple("jp_translation", x) for x in p["jp_translation"])
            consec_all.extend(_jp_section_text_triple("jp_builder", x) for x in p["jp_builder"])
            consec_all.extend(_jp_section_text_triple("jp_particle_cloze", x) for x in p["jp_particle_cloze"])
        self.assertEqual(len(consec_all), 24)
        for i in range(len(consec_all)):
            for j in range(i + 1, len(consec_all)):
                self.assertFalse(
                    _is_jp_near_duplicate(
                        consec_all[i][0], consec_all[i][1], consec_all[j][0], consec_all[j][1],
                        cand_casual=consec_all[i][2], other_casual=consec_all[j][2],
                    ),
                    f"3-day fallback collision: {consec_all[i]} <> {consec_all[j]}",
                )

    def test_jp_2d_matrix_30d_cooldown_targeted_repair_and_observability(self) -> None:
        from datetime import date, timedelta

        from digest_app.ai_study import (
            _JP_GRAMMAR_TARGETS,
            _is_jp_near_duplicate,
            _select_jp_daily_theme,
            _select_jp_grammar_matrix,
            extract_jp_cooldown_words,
        )

        # 1) 2D Theme x Grammar matrix: 24 distinct targets, 8 strictly non-overlapping per day, orthogonal drift
        self.assertGreaterEqual(len(_JP_GRAMMAR_TARGETS), 24)
        m1 = _select_jp_grammar_matrix("2026-12-21")
        m2 = _select_jp_grammar_matrix("2026-12-22")
        flat1 = [g["pattern"] for sec in ("jp_translation", "jp_builder", "jp_particle_cloze") for g in m1[sec]]
        flat2 = [g["pattern"] for sec in ("jp_translation", "jp_builder", "jp_particle_cloze") for g in m2[sec]]
        self.assertEqual(len(flat1), 8)
        self.assertEqual(len(set(flat1)), 8, "Grammar targets within a day must not overlap")
        self.assertNotEqual(flat1, flat2)
        self.assertNotEqual(_select_jp_daily_theme("2026-12-21")["label"], _select_jp_daily_theme("2026-12-22")["label"])

        # 14-day theme x grammar combo pairs are all unique
        combos = set()
        for off in range(14):
            d_str = (date(2026, 12, 1) + timedelta(days=off)).isoformat()
            t = _select_jp_daily_theme(d_str)["label"]
            g = tuple(x["pattern"] for x in _select_jp_grammar_matrix(d_str)["jp_translation"])
            combos.add((t, g))
        self.assertEqual(len(combos), 14)

        # 2) 30-day cooldown word extraction & Prompt injection
        packs_30d = [
            {"jp_translation": [{"cn_prompt": "去图书馆喝咖啡", "polite_jp": "今日、私は図書館でコーヒーを飲みました。"}]},
            {"jp_builder": [{"cn_prompt": "去图书馆看书", "chunks": ["明日", "図書館で", "日本語の本を", "読みます。"]}]},
            {"jp_particle_cloze": [{"cn_prompt": "喜欢咖啡", "template_jp": "コーヒー___好きです。", "blanks": [{"answer": "が", "options": ["が", "を"]}]}]},
            {"jp_translation": [{"cn_prompt": "再喝咖啡", "polite_jp": "午後も図書館でコーヒーを飲みました。"}]},
        ]
        cooldown = extract_jp_cooldown_words(packs_30d, top_k=5)
        self.assertIn("図書館", cooldown)
        self.assertIn("コーヒー", cooldown)
        self.assertNotIn("今日", cooldown)
        self.assertNotIn("明日", cooldown)
        self.assertNotIn("日本語", cooldown)
        self.assertLessEqual(len(cooldown), 5)

        jp_prompt = _build_japanese_prompt(
            "2026-12-21",
            "N5-starter",
            japanese_week=1,
            jp_cooldown_words=cooldown,
        )
        self.assertIn("2D GRAMMAR TARGET MATRIX", jp_prompt)
        self.assertIn(m1["jp_translation"][0]["pattern"], jp_prompt)
        self.assertIn(m1["jp_builder"][0]["pattern"], jp_prompt)
        self.assertIn(m1["jp_particle_cloze"][0]["pattern"], jp_prompt)
        self.assertIn("COOLDOWN WORDS (LAST 30 DAYS)", jp_prompt)
        self.assertIn("図書館", jp_prompt)

        # 3) 1-shot targeted AI repair (success path -> called exactly once, replaces colliding slot without static fallback)
        fb = fallback_study_pack("2026-12-21", "N5-starter", japanese_week=1)
        hist = [
            {"cn_prompt": "我每天坐电车去大学。", "polite_jp": "私は毎日電車で大学へ行きます。", "casual_jp": ""},
        ]
        ai_raw = {
            "jp_translation": [
                # Collides with history
                {"cn_prompt": "我每天坐公交去公司。", "polite_jp": "私は毎日バスで会社へ行きます。", "casual_jp": "毎日バスで会社へ行く。", "hints": []},
                {"cn_prompt": "护士提醒我饭后记得测体温。", "polite_jp": "看護師に食後体温を測るよう注意されました。", "casual_jp": "食後体温を測るよう言われた。", "hints": []},
            ],
            "jp_builder": [
                {"cn_prompt": "妹妹在阳台浇茉莉花。", "prefix_jp": "妹は", "chunks": ["テラスで", "花に", "水を", "やって"], "suffix_jp": "います。"},
                {"cn_prompt": "哥哥在车库修好了旧自行车。", "prefix_jp": "兄は", "chunks": ["車庫で", "古い", "自転車を", "直し"], "suffix_jp": "ました。"},
                {"cn_prompt": "大家在礼堂排练合唱。", "prefix_jp": "みんなは", "chunks": ["講堂で", "合唱の", "歌を", "練習"], "suffix_jp": "しています。"},
            ],
            "jp_particle_cloze": [
                {"cn_prompt": "请在发票背面签名。", "template_jp": "レシートの裏___名前___書いてください。", "blanks": [{"options": ["に", "で"], "answer": "に"}, {"options": ["を", "が"], "answer": "を"}]},
                {"cn_prompt": "我比昨天早起了一小时。", "template_jp": "昨日___一時間早く起きました。", "blanks": [{"options": ["より", "から"], "answer": "より"}]},
                {"cn_prompt": "爸爸决定每周三去游泳。", "template_jp": "父は水曜日___泳ぐことにしました。", "blanks": [{"options": ["に", "で"], "answer": "に"}]},
            ],
        }
        repair_calls: list[str] = []

        def _fake_repair_ok(prompt: str):
            repair_calls.append(prompt)
            return (
                {
                    "jp_translation": [
                        {
                            "cn_prompt": "我打算提前在网上预订周六的展馆门票。",
                            "polite_jp": "土曜日の展示会チケットをネットで予約しておくつもりです。",
                            "casual_jp": "土曜のチケットを予約しておくつもり。",
                            "hints": ["展示会 てんじかい"],
                        }
                    ]
                },
                "mock-repair",
            )

        with self.assertLogs("digest_app.ai_study", level="INFO") as cm:
            norm_ok = _normalize_japanese_pack(
                ai_raw,
                fb,
                "N5-starter",
                japanese_week=1,
                run_date="2026-12-21",
                recent_jp_history=hist,
                jp_cooldown_words=cooldown,
                repair_fn=_fake_repair_ok,
            )
        self.assertEqual(len(repair_calls), 1, "Targeted repair must be called at most once")
        self.assertIn("jp_translation", repair_calls[0])
        self.assertIn("土曜日の展示会チケットをネットで予約しておくつもりです。", [x["polite_jp"] for x in norm_ok["jp_translation"]])
        joined_logs = "\n".join(cm.output)
        self.assertIn("JP dedupe stats (2026-12-21):", joined_logs)
        self.assertIn("translation(blocked=1,repaired=1,fb=0)", joined_logs)

        # 3b) Repair raising exception still degrades gracefully to static fallback pool (max 1 call)
        err_calls: list[int] = []

        def _fake_repair_fail(_prompt: str):
            err_calls.append(1)
            raise RuntimeError("repair timeout")

        with self.assertLogs("digest_app.ai_study", level="INFO") as cm2:
            norm_fb = _normalize_japanese_pack(
                ai_raw,
                fb,
                "N5-starter",
                japanese_week=1,
                run_date="2026-12-21",
                recent_jp_history=hist,
                repair_fn=_fake_repair_fail,
            )
        self.assertEqual(len(err_calls), 1)
        self.assertEqual(len(norm_fb["jp_translation"]), 2)
        self.assertIn("translation(blocked=1,repaired=0,fb=1)", "\n".join(cm2.output))

        # 4) Short-sentence false-positive protection & EN builder leak observability log
        self.assertFalse(
            _is_jp_near_duplicate(
                "早上七点去车站",
                "朝の七時に駅へ行きます。",
                "晚上八点去商店",
                "夜の八時に店へ行きます。",
            )
        )
        self.assertTrue(
            _is_jp_near_duplicate(
                "请把窗开小一点",
                "窓を少し開けてください。",
                "请把窗开大一点",
                "窓を大きく開けてください。",
            )
        )
        leaky_en = [
            {
                "context_en": "Could you tell me when the new lab will open?",
                "fixed_prefix": "We asked",
                "fixed_suffix": "open.",
                "punctuation": ".",
                "chunks": ["when", "the", "new", "lab", "would", "will"],
                "distractor": "will",
                "answer": "We asked when the new lab would open.",
                "explanation_cn": "test",
            }
        ]
        with self.assertLogs("digest_app.ai_study", level="INFO") as cm3:
            en_out = _normalize_en_sentence_builder(leaky_en, [], seed="obs-test")
        self.assertEqual(len(en_out), 5)
        self.assertIn("EN builder stats (obs-test): leak_blocked=1", "\n".join(cm3.output))

    def test_four_live_bug_fixes_noun_overlap_phonetics_rotation_and_balanced_mcq(self) -> None:
        from collections import Counter
        from datetime import date, timedelta

        from digest_app.ai_study import (
            _JP_PHONETICS_POOL,
            _has_same_day_noun_overlap,
            _phonetic_pair_key,
            _select_jp_scene_matrix,
            extract_recent_jp_phonetics_history,
            shuffle_mcq_batch_balanced,
        )

        # 1) Same-day JP scene matrix assigns 4 distinct scenes + shared-noun collision blocks 邮局/包裹
        scenes = _select_jp_scene_matrix("2026-12-22")
        scene_labels = [scenes[k]["label"] for k in ("jp_translation_0", "jp_translation_1", "jp_builder", "jp_particle_cloze")]
        self.assertEqual(len(set(scene_labels)), 4)

        self.assertTrue(
            _has_same_day_noun_overlap(
                "在邮局可以寄包裹。",
                "郵便局で荷物を送ることができます。",
                "周末有时整理包裹，有时去邮局。",
                "週末は荷物を整理したり、郵便局へ行ったりします。",
            )
        )
        self.assertFalse(
            _has_same_day_noun_overlap(
                "在邮局可以寄包裹。",
                "郵便局で荷物を送ることができます。",
                "晚饭用平底锅炒了卷心菜。",
                "夕飯にフライパンでキャベツを炒めました。",
            )
        )
        # Single 3-char word (e.g. 图书馆) must NOT count as 2 disjoint shared nouns
        self.assertFalse(
            _has_same_day_noun_overlap(
                "在图书馆读历史书。",
                "歴史の本を読みました。",
                "在图书馆听英语新闻。",
                "英語のニュースを聞きました。",
            )
        )
        fb = fallback_study_pack("2026-12-22", "N5-starter", japanese_week=4)
        noun_clash_raw = {
            "jp_translation": [
                {
                    "cn_prompt": "在邮局可以寄包裹。",
                    "polite_jp": "郵便局で荷物を送ることができます。",
                    "casual_jp": "郵便局で荷物を送れる。",
                    "hints": [],
                },
                {
                    "cn_prompt": "周末有时整理包裹，有时去邮局。",
                    "polite_jp": "週末は荷物を整理したり、郵便局へ行ったりします。",
                    "casual_jp": "週末は荷物を整理したり郵便局へ行ったりする。",
                    "hints": [],
                },
            ],
        }
        repaired_calls: list[int] = []

        def _repair_noun(_p: str):
            repaired_calls.append(1)
            return {
                "jp_translation": [
                    {
                        "cn_prompt": "晚饭后沿着河边散步了二十分钟。",
                        "polite_jp": "夕飯のあとで川沿いを二十分散歩しました。",
                        "casual_jp": "夕飯の後で川沿いを二十分散歩した。",
                        "hints": [],
                    }
                ]
            }, "mock"

        norm_noun = _normalize_japanese_pack(
            noun_clash_raw, fb, "N5-starter", japanese_week=4, run_date="2026-12-22", repair_fn=_repair_noun
        )
        self.assertEqual(len(repaired_calls), 1)
        self.assertNotIn("周末有时整理包裹，有时去邮局。", [x["cn_prompt"] for x in norm_noun["jp_translation"]])
        self.assertIn("晚饭后沿着河边散步了二十分钟。", [x["cn_prompt"] for x in norm_noun["jp_translation"]])

        # 2) Long/geminate listening pool >= 36 unique pairs & 14 consecutive days zero repetition
        self.assertGreaterEqual(len(_JP_PHONETICS_POOL), 36)
        pool_keys = [_phonetic_pair_key(p["target_kana"], p["distractor_kana"]) for p in _JP_PHONETICS_POOL]
        self.assertEqual(len(pool_keys), len(set(pool_keys)))
        for p in _JP_PHONETICS_POOL:
            self.assertTrue(_is_valid_phonetic_pair(p["pair_type"], p["target_kana"], p["distractor_kana"]))

        phon_packs: list[dict] = []
        seen_phon: set[tuple[str, str]] = set()
        for off in range(14):
            d_str = (date(2026, 12, 1) + timedelta(days=off)).isoformat()
            hist_p = extract_recent_jp_phonetics_history(list(reversed(phon_packs)))
            pk = fallback_study_pack(d_str, "N5-starter", japanese_week=1, recent_phonetics_history=hist_p)
            self.assertEqual(len(pk["jp_phonetics"]), 3)
            types = {x["pair_type"] for x in pk["jp_phonetics"]}
            self.assertEqual(types, {"长音", "促音"}, f"Expected both long and geminate pairs on {d_str}")
            for x in pk["jp_phonetics"]:
                k = _phonetic_pair_key(x["target_kana"], x["distractor_kana"])
                self.assertNotIn(k, seen_phon, f"Repeated phonetic pair {k} on {d_str}")
                seen_phon.add(k)
            phon_packs.append(pk)
        self.assertEqual(len(seen_phon), 42)

        # Prompt injects per-item scene matrix & phonetics avoid list
        pr = _build_japanese_prompt(
            "2026-12-22",
            "N5-starter",
            japanese_week=1,
            recent_phonetics_history=extract_recent_jp_phonetics_history(phon_packs[:1]),
        )
        self.assertIn("PER-ITEM SCENE MATRIX", pr)
        self.assertIn("PHONETICS AVOID LIST", pr)

        # 3) Capped natural English reading MCQ shuffling fixes all-A LLM bias without forcing 1-each
        all_a_qs = [
            {
                "question": f"Q{i + 1}?",
                "options": [f"A. Correct {i + 1}", f"B. Wrong {i + 1}a", f"C. Wrong {i + 1}b", f"D. Wrong {i + 1}c"],
                "answer_index": 0,
                "explanation_cn": f"选项A正确，排除B/C/D。",
            }
            for i in range(4)
        ]
        balanced = shuffle_mcq_batch_balanced(all_a_qs, seed="2026-12-22-read")
        dist = Counter(q["answer_index"] for q in balanced)
        self.assertLessEqual(max(dist.values()), 2)
        for i, q in enumerate(balanced):
            self.assertEqual(q["options"][q["answer_index"]], f"Correct {i + 1}")
            self.assertEqual(q["answer_letter"], chr(65 + q["answer_index"]))
            self.assertIn(f"选项{q['answer_letter']}正确", q["explanation_cn"])

        # Across 20 dates: never > 2 of any letter, and natural repeated-letter batches appear
        has_repeat_batch = False
        for day in range(1, 21):
            batch4 = shuffle_mcq_batch_balanced(all_a_qs, seed=f"2026-12-{day:02d}-read")
            counts4 = Counter(q["answer_index"] for q in batch4)
            self.assertLessEqual(max(counts4.values()), 2)
            if max(counts4.values()) == 2:
                has_repeat_batch = True
            for i, q in enumerate(batch4):
                self.assertEqual(q["options"][q["answer_index"]], f"Correct {i + 1}")
        self.assertTrue(has_repeat_batch, "Expected natural repeated-letter distributions across 20 seeds")

        # 5-question batch also caps any single letter at <= 2 across multiple seeds
        all_a_5 = all_a_qs + [{
            "question": "Q5?",
            "options": ["Correct 5", "Wrong 5a", "Wrong 5b", "Wrong 5c"],
            "answer_index": 0,
            "explanation_cn": "选项A正确。",
        }]
        for day in range(1, 21):
            bal5 = shuffle_mcq_batch_balanced(all_a_5, seed=f"2026-12-{day:02d}-read5")
            self.assertLessEqual(max(Counter(q["answer_index"] for q in bal5).values()), 2)

        # Positional option ("All of the above") is NOT shuffled
        pos_q = [{
            "question": "Which apply?",
            "options": ["First", "Second", "Third", "All of the above"],
            "answer_index": 3,
            "explanation_cn": "选D。",
        }]
        pos_out = shuffle_mcq_batch_balanced(pos_q, seed="pos-test")
        self.assertEqual(pos_out[0]["options"], ["First", "Second", "Third", "All of the above"])
        self.assertEqual(pos_out[0]["answer_index"], 3)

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

    def test_qa_remediation_week1_grammar_phonetics_cloze_and_en_builder(self) -> None:
        from digest_app.ai_study import (
            _JP_GRAMMAR_TARGETS,
            _normalize_en_sentence_builder,
            _select_deduped_jp_phonetics,
            _select_jp_grammar_matrix,
        )
        from digest_app.fallback_banks import (
            _JP_CLOZE_FALLBACK_BY_WEEK,
            _JP_PHONETICS_EXTRA_FALLBACK,
        )
        from digest_app.local_site import _en_sentence_builder_html, _japanese_panel_html, _jp_cloze_html

        # 1) Week 1 grammar matrix only selects min_week <= 1 targets (no て/ない/N4 leaks)
        self.assertTrue(all("min_week" in g for g in _JP_GRAMMAR_TARGETS))
        w1 = _select_jp_grammar_matrix("2026-12-22", japanese_week=1)
        flat_w1 = [g for sec in ("jp_translation", "jp_builder", "jp_particle_cloze") for g in w1[sec]]
        self.assertEqual(len(flat_w1), 8)
        self.assertEqual(len({g["pattern"] for g in flat_w1}), 8)
        self.assertTrue(all(g["min_week"] <= 1 for g in flat_w1))
        for p in ("〜て", "〜ながら", "〜ことができる", "〜なければならない"):
            self.assertFalse(any(p in g["pattern"] for g in flat_w1), f"Forbidden Week 1 target leaked: {p}")

        # 2) _JP_PHONETICS_EXTRA_FALLBACK sentence-to-target alignment (including 囚人 and マッチ)
        for item in _JP_PHONETICS_EXTRA_FALLBACK:
            sent = item["sample_sentence"]
            self.assertTrue(
                item["target_word"] in sent or item["target_kana"] in sent,
                f"Sample sentence mismatch for {item['target_word']}: {sent}",
            )
        by_word = {item["target_word"]: item for item in _JP_PHONETICS_EXTRA_FALLBACK}
        self.assertIn("囚人", by_word["囚人"]["sample_sentence"])
        self.assertIn("マッチ", by_word["マッチ"]["sample_sentence"])

        # 14-day phonetics selection mixes long/geminate and short/non-geminate targets
        long_or_gem = 0
        short_or_plain = 0
        history: list[tuple[str, str]] = []
        for day in range(1, 15):
            picked = _select_deduped_jp_phonetics(f"2026-12-{day:02d}", history, count=3)
            self.assertEqual(len(picked), 3)
            for p in picked:
                history.append((p["target_kana"], p["distractor_kana"]))
                is_lg = (
                    ("ー" in p["target_kana"] and "ー" not in p["distractor_kana"])
                    or ("っ" in p["target_kana"] and "っ" not in p["distractor_kana"])
                    or (len(p["target_kana"]) > len(p["distractor_kana"]))
                )
                if is_lg:
                    long_or_gem += 1
                else:
                    short_or_plain += 1
        self.assertGreater(long_or_gem, 10)
        self.assertGreater(short_or_plain, 10)

        # 3) jp_particle_cloze options are deterministically shuffled (not always index 0)
        fb_cloze = _JP_CLOZE_FALLBACK_BY_WEEK[1]
        from digest_app.ai_study import _balance_jp_cloze_blanks
        norm_cloze, _ = _extract_valid_jp_clozes(fb_cloze[:3], [], 3, seed="2026-12-22")
        norm_cloze = _balance_jp_cloze_blanks(norm_cloze, "2026-12-22")
        ans_positions = [
            b["options"].index(b["answer"])
            for item in norm_cloze
            for b in item["blanks"]
        ]
        self.assertTrue(any(pos > 0 for pos in ans_positions), "Expected cloze options to be shuffled off index 0")
        rendered_cloze = _jp_cloze_html(fb_cloze[:3], run_date="2026-12-22")
        self.assertIn("data-cloze-opt=", rendered_cloze)

        # Phonetics HTML renders post-answer A/B contrast buttons
        pack = fallback_study_pack("2026-12-22", "N5-starter", japanese_week=1)
        pack["jp_phonetics"][0]["word_audio_path"] = "audio/jp_phon_word_0.mp3"
        pack["jp_phonetics"][0]["distractor_audio_path"] = "audio/jp_phon_dist_0.mp3"
        jp_html = _japanese_panel_html("2026-12-22", pack)
        self.assertIn("听目标词:", jp_html)
        self.assertIn("听干扰词:", jp_html)
        self.assertIn('data-audio-src="audio/jp_phon_dist_0.mp3"', jp_html)

        # 4) en_builder normalization preserves accepted_orders & local_site emits data-en-accepted
        en_items = _normalize_en_sentence_builder(
            [{
                "context_en": "Did you submit the report?",
                "fixed_prefix": "I",
                "chunks": ["yesterday", "sent", "it", "will"],
                "distractor": "will",
                "answer": "I sent it yesterday.",
                "accepted_orders": ["Yesterday I sent it.", "I sent it yesterday."],
            }],
            [],
            seed="2026-12-22",
        )
        self.assertEqual(en_items[0]["accepted_orders"], ["Yesterday I sent it."])
        en_html = _en_sentence_builder_html(en_items[:1])
        self.assertIn("data-en-accepted=", en_html)
        self.assertIn("Yesterday I sent it.", en_html)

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

    def test_jlpt_jp_builder_granularity_hidden_prompt_and_csp(self) -> None:
        import re
        from digest_app.ai_study import _is_valid_jlpt_chunk
        from digest_app.fallback_banks import _JP_BUILDER_FALLBACK_BY_WEEK

        # 1) All 36 static JLPT fallback items have exact 4 short chunks & star_index=2
        total = 0
        for w, items in _JP_BUILDER_FALLBACK_BY_WEEK.items():
            for item in items:
                total += 1
                self.assertEqual(len(item["chunks"]), 4, f"W{w} not 4 chunks: {item}")
                self.assertEqual(item.get("star_index"), 2, f"W{w} star_index != 2: {item}")
                for ch in item["chunks"]:
                    self.assertTrue(_is_valid_jlpt_chunk(ch), f"W{w} invalid JLPT chunk '{ch}' in {item}")
        self.assertEqual(total, 36)

        # 2) Multi-bunsetsu blobs & non-4-chunk items are strictly rejected by _extract_valid_jp_builders
        bad_candidates = [
            {"cn_prompt": "过长块", "prefix_jp": "", "chunks": ["図書館で本を", "きのう", "借り", "ました"], "suffix_jp": "。"},
            {"cn_prompt": "五块", "prefix_jp": "", "chunks": ["私は", "きのう", "家で", "本を", "読んだ"], "suffix_jp": "。"},
            {"cn_prompt": "三块", "prefix_jp": "", "chunks": ["私は", "本を", "読む"], "suffix_jp": "。"},
        ]
        accepted, blocked = _extract_valid_jp_builders(bad_candidates, [], 3)
        self.assertEqual(accepted, [])
        self.assertEqual(blocked, 3)
        # Single 7-char katakana loanword IS allowed
        self.assertTrue(_is_valid_jlpt_chunk("プログラミング"))
        self.assertFalse(_is_valid_jlpt_chunk("図書館で本を"))

        # 3) Rendered HTML hides cn_prompt pre-answer, renders A-D options & ★ slot, and keeps zero inline JS
        pack = fallback_study_pack("2026-12-23", "N5-starter", japanese_week=1)
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            html_path = write_local_site(proj, "site", "2026-12-23", [], None, None, study_pack=pack)
            html = html_path.read_text(encoding="utf-8")
            self.assertIn("jlpt-builder-frame", html)
            self.assertIn("is-star", html)
            self.assertIn("★", html)
            # Pre-answer area of every card must NOT expose cn_prompt before data-builder-feedback
            for idx, item in enumerate(pack["jp_builder"]):
                c_start = html.index(f'data-builder-card="{idx}"')
                fb_start = html.index(f'data-builder-feedback="{idx}"', c_start)
                fb_end = html.index("</div>", fb_start)
                self.assertNotIn(item["cn_prompt"], html[c_start:fb_start])
                self.assertIn(item["cn_prompt"], html[fb_start:fb_end])
            # Zero inline event handlers & zero inline executable <script> tags
            self.assertIsNone(re.search(r'\bon(click|change|input|submit|load|error)\s*=', html, re.I))
            self.assertEqual(re.findall(r"<script>(.*?)</script>", html, re.S), [])
            for js_file in (proj / "site" / "assets").glob("*.js"):
                chk = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True, check=False)
                self.assertEqual(chk.returncode, 0, msg=chk.stderr)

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

    def test_jlpt_upgrade_ladder_vocab_reading_qr_and_isolation(self) -> None:
        import re
        import types
        import sys
        from digest_app.ai_study import (
            _is_jp_near_duplicate,
            _is_valid_jlpt_chunk,
            _jp_section_text_triple,
            _normalize_jp_quick_response,
            _sanitize_jp_ruby_segments,
            fallback_study_pack,
            select_jp_listening_mode,
            select_jp_reading_mode,
        )
        from digest_app.audio_gen import stage_japanese_audio
        from digest_app.fallback_banks import (
            _JP_N4_BUILDER_FALLBACK,
            _JP_N4_CLOZE_FALLBACK,
            _JP_N4_TRANSLATION_FALLBACK,
            _JP_QUICK_RESPONSE_FALLBACK_BY_TIER,
            _JP_READING_FALLBACK_BY_TIER,
            _JP_VOCAB_FALLBACK_BY_TIER,
            resolve_jp_stage,
        )
        from digest_app.local_site import write_local_site

        # 1) Level ladder & weekday rotations
        self.assertEqual(resolve_jp_stage("N5-starter", 1)["stage_key"], "N5-W1")
        self.assertEqual(resolve_jp_stage("N5-starter", 4)["next_stage_label"], "JLPT N4 · 基础进阶档")
        self.assertEqual(resolve_jp_stage("N4", 1)["tier"], "N4")
        self.assertEqual(resolve_jp_stage("N3-bridge", 1)["tier"], "N3")
        self.assertEqual(resolve_jp_stage("N3", 4)["next_stage_label"], "")
        # 2026-12-21 Mon -> dialogue/short_passage; 2026-12-22 Tue -> quick_response/info_retrieval
        self.assertEqual(select_jp_listening_mode("2026-12-21"), "dialogue")
        self.assertEqual(select_jp_reading_mode("2026-12-21"), "short_passage")
        self.assertEqual(select_jp_listening_mode("2026-12-22"), "quick_response")
        self.assertEqual(select_jp_reading_mode("2026-12-22"), "info_retrieval")

        # 2) Ruby sanitizer strips non-kanji ruby & falls back cleanly on malformed input
        sanitized = _sanitize_jp_ruby_segments(
            [{"text": "学校", "ruby": "がっこう"}, {"text": "へ", "ruby": "WRONG"}, {"text": "行く", "ruby": "い"}],
            "学校へ行く",
        )
        self.assertEqual(sanitized[0]["ruby"], "がっこう")
        self.assertEqual(sanitized[1]["ruby"], "")
        self.assertEqual(
            _sanitize_jp_ruby_segments([{"text": "違う", "ruby": "ちが"}], "学校へ行く"),
            [{"text": "学校へ行く", "ruby": ""}],
        )

        # 3) Fallback pools integrity (N5 + N4)
        for tier, lo, hi in (("N5", 80, 120), ("N4", 120, 180)):
            for rd in _JP_READING_FALLBACK_BY_TIER[tier]:
                self.assertEqual("".join(s["text"] for s in rd["segments"]), rd["body_jp"])
                self.assertTrue(lo <= len(rd["body_jp"]) <= hi)
                self.assertEqual(len(rd["questions"]), 2)
                for s in rd["segments"]:
                    if s["ruby"]:
                        self.assertTrue(re.search(r"[\u4e00-\u9fff]", s["text"]))
        for b in _JP_N4_BUILDER_FALLBACK:
            self.assertEqual(len(b["chunks"]), 4)
            self.assertTrue(all(_is_valid_jlpt_chunk(c) for c in b["chunks"]))
        for c in _JP_N4_CLOZE_FALLBACK:
            for bl in c["blanks"]:
                self.assertEqual(len(bl["options"]), 4)
                self.assertEqual(len(set(bl["options"])), 4)
        n4_all = [
            ("n4_tr", t["cn_prompt"], t["polite_jp"]) for t in _JP_N4_TRANSLATION_FALLBACK
        ] + [
            ("n4_bu", *_jp_section_text_triple("jp_builder", b)[:2]) for b in _JP_N4_BUILDER_FALLBACK
        ] + [
            ("n4_cl", *_jp_section_text_triple("jp_particle_cloze", c)[:2]) for c in _JP_N4_CLOZE_FALLBACK
        ]
        for i in range(len(n4_all)):
            for j in range(i + 1, len(n4_all)):
                self.assertFalse(_is_jp_near_duplicate(n4_all[i][2], n4_all[j][2], n4_all[i][1], n4_all[j][1]))

        # 4) Quick-response shuffle keeps options_kana synced & binds audio AFTER shuffle
        from digest_app.ai_study import (
            _JP_TRANSLATION_POOL,
            _rewrite_explanation_letters,
            _select_jp_grammar_matrix,
        )
        from digest_app.fallback_banks import (
            _JP_BUILDER_FALLBACK_BY_WEEK,
            _JP_CLOZE_FALLBACK_BY_WEEK,
        )

        # Verify Chinese ordinal remapping in single pass while protecting quoted spans & dates
        remapped_cn = _rewrite_explanation_letters(
            "第一项答对了；第二项答非所问，第三项无关，选项2也不对；「第二项保持不变」12月10日三階。",
            {"A": "B", "B": "A", "C": "C"},
        )
        self.assertEqual(
            remapped_cn,
            "第二项答对了；第一项答非所问，第三项无关，选项1也不对；「第二项保持不变」12月10日三階。",
        )

        # Verify no near-duplicate QR prompts slip through normalization
        dup_qr = _normalize_jp_quick_response(
            [
                {
                    "speaker_gender": "female",
                    "prompt_jp": "すみません、この近くに駅はありますか。",
                    "options": ["はい、あちらです。", "いいえ、違います。", "ありがとう。"],
                    "answer_index": 0,
                },
                {
                    "speaker_gender": "male",
                    "prompt_jp": "すみません、この席は空いていますか。",
                    "options": ["はい、空いています。", "いいえ、席ではありません。", "ごめんなさい。"],
                    "answer_index": 0,
                },
            ],
            _JP_QUICK_RESPONSE_FALLBACK_BY_TIER["N5"],
            "2026-12-24",
        )
        self.assertEqual(len(dup_qr), 3)
        self.assertFalse(
            _is_jp_near_duplicate("", dup_qr[0]["prompt_jp"], "", dup_qr[1]["prompt_jp"])
        )

        # Verify N4 grammar matrix never emits two passive targets on the same day
        from datetime import date, timedelta
        for d_off in range(365):
            dt_str = (date(2026, 1, 1) + timedelta(days=d_off)).isoformat()
            gm = _select_jp_grammar_matrix(dt_str, japanese_week=4, japanese_level="N4")
            pats = [t["pattern"] for sec in gm.values() for t in sec]
            passive_cnt = sum(1 for p in pats if "受身" in p or "受け身" in p)
            self.assertLessEqual(passive_cnt, 1, f"Duplicate passive on {dt_str}: {pats}")

        # Verify info_rows ruby integrity, N4 QR typo fix, and full 141-item JP pool zero collisions
        for tier in ("N5", "N4"):
            for rd in _JP_READING_FALLBACK_BY_TIER[tier]:
                for row in rd.get("info_rows") or []:
                    segs = row.get("segments") or []
                    self.assertEqual("".join(s["text"] for s in segs), row["value"])
                    for s in segs:
                        if s["text"] == "20日":
                            self.assertEqual(s["ruby"], "はつか")
                        if s["text"] == "10日":
                            self.assertEqual(s["ruby"], "とおか")
                        if s["text"] == "1人":
                            self.assertEqual(s["ruby"], "ひとり")
                        if s["text"] == "2人":
                            self.assertEqual(s["ruby"], "ふたり")
        self.assertIn("もらえませんか", _JP_QUICK_RESPONSE_FALLBACK_BY_TIER["N4"][5]["prompt_jp"])

        all_141: list[tuple[str, str, str]] = []
        for idx, (_, t) in enumerate(_JP_TRANSLATION_POOL):
            all_141.append((f"n5_tr_{idx}", t["cn_prompt"], t["polite_jp"]))
        for wk in (1, 2, 3, 4):
            for idx, b in enumerate(_JP_BUILDER_FALLBACK_BY_WEEK[wk]):
                all_141.append((f"n5_bu_w{wk}_{idx}", *_jp_section_text_triple("jp_builder", b)[:2]))
            for idx, c in enumerate(_JP_CLOZE_FALLBACK_BY_WEEK[wk]):
                all_141.append((f"n5_cl_w{wk}_{idx}", *_jp_section_text_triple("jp_particle_cloze", c)[:2]))
        for idx, t in enumerate(_JP_N4_TRANSLATION_FALLBACK):
            all_141.append((f"n4_tr_{idx}", t["cn_prompt"], t["polite_jp"]))
        for idx, b in enumerate(_JP_N4_BUILDER_FALLBACK):
            all_141.append((f"n4_bu_{idx}", *_jp_section_text_triple("jp_builder", b)[:2]))
        for idx, c in enumerate(_JP_N4_CLOZE_FALLBACK):
            all_141.append((f"n4_cl_{idx}", *_jp_section_text_triple("jp_particle_cloze", c)[:2]))
        self.assertEqual(len(all_141), 141)
        for i in range(len(all_141)):
            for j in range(i + 1, len(all_141)):
                self.assertFalse(
                    _is_jp_near_duplicate(all_141[i][1], all_141[i][2], all_141[j][1], all_141[j][2]),
                    f"JP pool collision: {all_141[i]} vs {all_141[j]}",
                )

        # Verify app.js playback guards, jp_qr 1/2/3 reveal, readiness 30-day cutoff & try/catch
        app_js = (PROJECT_DIR / "digest_app" / "web_assets" / "app.js").read_text(encoding="utf-8")
        for needle in (
            "let jpPlaybackSeq = 0;",
            "let jpActiveUtter = null;",
            "revealText",
            "correctIdx + 1",
            "addDays(RUN_DATE, -29)",
            "try { dismissed = localStorage.getItem(dismissKey) === \"1\"; } catch (_) {}",
            "hasNewerMetricsSection",
        ):
            self.assertIn(needle, app_js)

        qr_raw = _normalize_jp_quick_response(
            None, _JP_QUICK_RESPONSE_FALLBACK_BY_TIER["N5"], "2026-12-22"
        )
        self.assertEqual(len(qr_raw), 3)
        self.assertEqual(len(qr_raw[0]["options_kana"]), 3)
        pack_tue = fallback_study_pack("2026-12-22", "N5-starter", japanese_week=1)
        self.assertEqual(pack_tue["jp_listening_mode"], "quick_response")
        self.assertEqual(len(pack_tue["jp_vocab"]), 4)
        self.assertEqual(pack_tue["jp_reading"]["task_type"], "info_retrieval")

        calls: list[tuple[str, str]] = []

        class _FakeComm:
            def __init__(self, text: str, voice: str) -> None:
                calls.append((text, voice))

            async def save(self, out_path: str) -> None:
                Path(out_path).write_bytes(b"ID3" + b"\x00" * 512)

        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            out_dir = proj / "site"
            with patch.dict(sys.modules, {"edge_tts": types.SimpleNamespace(Communicate=_FakeComm)}):
                staged = stage_japanese_audio(out_dir, pack_tue)
            self.assertTrue((out_dir / "audio" / "jp_qr_0_prompt.mp3").exists())
            self.assertTrue((out_dir / "audio" / "jp_qr_0_opt_2.mp3").exists())
            self.assertEqual(len(staged["jp_quick_response"][0]["option_audio_paths"]), 3)
            # Verify prompt & option audio texts match the post-shuffle options exactly
            qr0 = staged["jp_quick_response"][0]
            self.assertIn("jp_qr_0_opt_0.mp3", qr0["option_audio_paths"][0])
            self.assertIn(qr0["options"][0], [t for t, _ in calls])
            # Verify no duplicate id="en-email-scenario" in rendered HTML
            html_out = write_local_site(
                proj, "site", "2026-12-22", [], None, {"items": []}, study_pack=staged
            ).read_text(encoding="utf-8")
            self.assertLessEqual(html_out.count('id="en-email-scenario"'), 1)
            self.assertIn("data-reveal-text=", html_out)

            html = write_local_site(proj, "site", "2026-12-22", [], None, None, study_pack=staged).read_text(encoding="utf-8")
            # kanji_reading cards must NEVER contain <ruby> tags!
            for idx, v in enumerate(staged["jp_vocab"]):
                if v["kind"] == "kanji_reading":
                    cs = html.index(f'data-quiz-card="jp_voca-{idx}"')
                    ce = html.index("</div>\n            \n            ", cs) if "</div>\n            \n            " in html[cs:] else cs + 1200
                    self.assertNotIn("<ruby>", html[cs:ce])
            self.assertIn('id="toggle-jp-read-ruby"', html)
            self.assertIn('class="jp-reading-box hide-ruby"', html)
            self.assertIn('data-qr-play-all="0"', html)
            self.assertIn('选项 1（盲听选择）', html)
            self.assertIn('"jp_listening_mode": "quick_response"', html)
            # Verify 4 new JP subtabs
            for key in ("jp_read", "jp_dlg", "jp_grammar", "jp_output"):
                self.assertIn(f'data-subtab-key="{key}"', html)

        # 5) N4 offline fallback uses N4 pools cleanly
        n4_pack = fallback_study_pack("2026-12-22", "N4", japanese_week=4)
        self.assertEqual(n4_pack["jp_stage"]["tier"], "N4")
        self.assertEqual(len(n4_pack["jp_vocab"]), 4)
        self.assertIn(n4_pack["jp_reading"]["body_jp"], [r["body_jp"] for r in _JP_READING_FALLBACK_BY_TIER["N4"]])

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

    def test_jp_shinjitai_sanitizer_and_lang_ja_markup(self) -> None:
        from digest_app.ai_study import _normalize_jp_shinjitai, _normalize_japanese_pack
        from digest_app.fallback_banks import _JP_READING_FALLBACK_BY_TIER, _JP_VOCAB_FALLBACK_BY_TIER
        from digest_app.local_site import _japanese_panel_html, _jp_reading_html, _jp_vocab_html

        # Compound + single-char SC -> JP Shinjitai while preserving legitimate JP kanji
        self.assertEqual(_normalize_jp_shinjitai("美术馆的展览"), "美術館的展覧")
        self.assertEqual(_normalize_jp_shinjitai("每周决定去图书馆换乘电车"), "毎週決定去図書館乗換電車")
        self.assertEqual(_normalize_jp_shinjitai("机の上に写真と映画の展示があります。"), "机の上に写真と映画の展示があります。")

        # Normalizer sanitizes JP fields while leaving Chinese prompts/explanations intact
        fb = fallback_study_pack("2026-12-25", "N5-starter", japanese_week=1)
        raw = {
            "jp_translation": [
                {
                    "cn_prompt": "我每周在美术馆看展览。",
                    "hints": ["美术馆 美術館", "展览 展覧"],
                    "polite_jp": "私は每周美术馆で展览を見ます。",
                    "polite_kana": "わたしは まいしゅう びじゅつかんで てんらんを みます。",
                    "casual_jp": "每周美术馆で展览を見る。",
                    "particle_breakdown_cn": "在美术馆看展览用で。",
                },
                {
                    "cn_prompt": "他今天下午坐电车去图书馆。",
                    "hints": ["电车 電車", "图书馆 図書館"],
                    "polite_jp": "彼は今日の午後、电车で图书馆へ行きます。",
                    "polite_kana": "かれは きょうの ごご、でんしゃで としょかんへ いきます。",
                    "casual_jp": "今日は电车で图书馆に行く。",
                    "particle_breakdown_cn": "坐电车用で，去图书馆用へ。",
                },
            ]
        }
        norm = _normalize_japanese_pack(raw, fb, "N5-starter", japanese_week=1, run_date="2026-12-25")
        self.assertEqual(norm["jp_translation"][0]["polite_jp"], "私は毎週美術館で展覧を見ます。")
        self.assertEqual(norm["jp_translation"][0]["casual_jp"], "毎週美術館で展覧を見る。")
        self.assertEqual(norm["jp_translation"][0]["cn_prompt"], "我每周在美术馆看展览。")
        self.assertEqual(norm["jp_translation"][1]["polite_jp"], "彼は今日の午後、電車で図書館へ行きます。")

        # Rendered HTML carries lang="ja" on Japanese surfaces
        panel_html = _japanese_panel_html("2026-12-25", fb)
        vocab_html = _jp_vocab_html(_JP_VOCAB_FALLBACK_BY_TIER["N5"][:2])
        read_html = _jp_reading_html(_JP_READING_FALLBACK_BY_TIER["N5"][0])
        self.assertIn('class="jp-text" lang="ja"', panel_html)
        self.assertIn('class="jlpt-builder-frame" lang="ja"', panel_html)
        self.assertIn('class="builder-pool jlpt-opt-pool" data-builder-pool="0" lang="ja"', panel_html)
        self.assertIn('class="cloze-inline" lang="ja"', panel_html)
        self.assertIn('class="phon-choices" lang="ja"', panel_html)
        self.assertIn('class="draft-box" lang="ja" data-draft-key="today_jp_0"', panel_html)
        self.assertIn('class="ref-text" lang="ja"', panel_html)
        self.assertIn('class="quiz-q jp-vocab-stem" lang="ja"', vocab_html)
        self.assertIn('class="quiz-options" lang="ja"', vocab_html)
        self.assertIn('id="jp-reading-box" class="jp-reading-box hide-ruby" lang="ja"', read_html)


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


if __name__ == "__main__":
    unittest.main()
