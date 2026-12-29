from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from engine.collector import parse_feed
from engine.config import FeedSourceConfig, load_config
from engine.news import curate_and_translate_news, dedupe_articles_by_category
from engine.storage import Storage

PROJECT_DIR = Path(__file__).resolve().parents[1]


class TestNewsAndStorage(unittest.TestCase):
    def test_collector_preserves_custom_category_and_filters(self) -> None:
        xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item>
            <title>New Cardiac Biomarker Discovery</title>
            <link>https://example.com/med1?utm_source=rss</link>
            <description>Clinical study reports promising early detection.</description>
            <pubDate>Tue, 29 Dec 2026 02:00:00 GMT</pubDate>
          </item>
          <item>
            <title>Black Friday Sale Discount Promo</title>
            <link>https://example.com/deal</link>
            <description>Save big today.</description>
            <pubDate>Tue, 29 Dec 2026 02:00:00 GMT</pubDate>
          </item>
        </channel></rss>"""
        src = FeedSourceConfig(
            name="Med News",
            url="https://example.com/rss.xml",
            category="medicine",
            exclude_keywords=("sale", "discount"),
        )
        now = datetime(2026, 12, 29, 3, 0, tzinfo=timezone.utc)
        articles = parse_feed(xml, src, now, max_article_age_hours=72)
        self.assertEqual(len(articles), 1)
        self.assertEqual(articles[0]["category"], "medicine")
        self.assertNotIn("utm_source", articles[0]["url"])

    def test_cross_category_dedupe_keeps_unique_events(self) -> None:
        arts = [
            {"title": "OpenAI Releases Compact Speech Model for Developers", "category": "ai-eng", "source": "A", "summary": "Short"},
            {"title": "OpenAI Releases Compact Speech Model for Developers Today", "category": "world-econ", "source": "B", "summary": "Much longer summary with extra details about release."},
            {"title": "Tokyo University Expands Semiconductor Research Lab", "category": "japan", "source": "C", "summary": "Lab expands."},
        ]
        deduped = dedupe_articles_by_category(arts, max_per_category=5, category_order=("ai-eng", "world-econ", "japan"))
        self.assertEqual(len(deduped), 2)
        cats = {a["category"] for a in deduped}
        self.assertEqual(cats, {"ai-eng", "japan"})

    def test_storage_orders_by_dynamic_categories(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "test.db"
            now = datetime.now(timezone.utc)
            cutoff = now - timedelta(hours=72)
            with Storage(db) as store:
                store.store_articles([
                    {"url_key": "k1", "title_key": "t1", "title": "Design System", "url": "https://e.com/1", "summary": "s1", "source": "S", "category": "design", "published_at": now.isoformat()},
                    {"url_key": "k2", "title_key": "t2", "title": "Clinical Trial", "url": "https://e.com/2", "summary": "s2", "source": "S", "category": "medicine", "published_at": now.isoformat()},
                    {"url_key": "k3", "title_key": "t3", "title": "Other Topic", "url": "https://e.com/3", "summary": "s3", "source": "S", "category": "ignored", "published_at": now.isoformat()},
                ])
                rows = store.latest_articles(cutoff, 5, categories=("medicine", "design"))
                self.assertEqual([r["category"] for r in rows], ["medicine", "design"])

    def test_curate_news_works_with_and_without_llm(self) -> None:
        cfg = load_config(PROJECT_DIR)
        raw = [
            {"id": 1, "url_key": "u1", "title_key": "t1", "category": "ai-eng", "source": "HN", "url": "https://e.com/1", "title": "Zero Build Web Tools", "summary": "Fast static tools."},
        ]
        # No LLM fallback
        out_fb, tw_fb = curate_and_translate_news(cfg, raw, _llm_caller=lambda *_a, **_kw: (None, ""))
        self.assertEqual(len(out_fb), 1)
        self.assertGreaterEqual(len(tw_fb), 1)

        # Mocked LLM
        def fake_llm(*_a, **_kw):
            return {
                "takeaways": ["要点 1", "要点 2", "要点 3"],
                "selected": [
                    {
                        "id": "0",
                        "category": "ai-eng",
                        "translated_title": "零构建工具回归",
                        "translated_summary": "静态网页依然高效。",
                        "why_it_matters": "降低维护成本",
                        "key_terms": ["zero-build · 零构建"],
                    }
                ],
            }, "mock-model"

        out_ai, tw_ai = curate_and_translate_news(cfg, raw, _llm_caller=fake_llm)
        self.assertEqual(len(tw_ai), 3)
        self.assertEqual(out_ai[0]["display_title"], "零构建工具回归")
        self.assertEqual(out_ai[0]["key_terms"], ["zero-build · 零构建"])


if __name__ == "__main__":
    unittest.main()
