from __future__ import annotations

import functools
import gzip
import logging
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable

from .config import BriefConfig, FeedSourceConfig
from .feed_utils import atom_link, child_text, local_name, parse_published
from .util import canonicalize_url, clean_rss_summary, normalize_title, stable_key, strip_html, to_utc_iso, truncate

LOGGER = logging.getLogger(__name__)
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_ITEM_TAGS = frozenset({"item", "entry"})
_TITLE_TAGS = frozenset({"title"})
_LINK_TAGS = frozenset({"link"})
_GUID_TAGS = frozenset({"guid"})
_SUMMARY_TAGS = frozenset({"description", "summary", "content", "encoded"})
_DATE_TAGS = frozenset({"pubdate", "published", "updated", "date"})


@dataclass(frozen=True)
class FetchResult:
    source: str
    category: str
    articles: tuple[dict[str, Any], ...]
    error: str = ""


@functools.lru_cache(maxsize=64)
def _compile_keywords_pattern(normalized_keywords: tuple[str, ...]) -> re.Pattern[str] | None:
    if not normalized_keywords:
        return None
    joined = "|".join(re.escape(k) for k in normalized_keywords)
    return re.compile(rf"(?<![a-z0-9])(?:{joined})(?![a-z0-9])")


def _pattern_for_keywords(keywords: Iterable[str]) -> re.Pattern[str] | None:
    normalized = tuple(sorted({k for raw in keywords if (k := str(raw).casefold().strip())}))
    return _compile_keywords_pattern(normalized)


def matches_source_filters(
    title: str,
    summary: str,
    include_keywords: Iterable[str] = (),
    exclude_keywords: Iterable[str] = (),
) -> bool:
    inc_pat = _pattern_for_keywords(include_keywords)
    exc_pat = _pattern_for_keywords(exclude_keywords)
    if inc_pat is None and exc_pat is None:
        return True
    haystack = f"{title} {summary}".casefold()
    if inc_pat is not None and not inc_pat.search(haystack):
        return False
    if exc_pat is not None and exc_pat.search(haystack):
        return False
    return True


def parse_feed(
    content: bytes,
    source: FeedSourceConfig,
    now: datetime,
    max_article_age_hours: int,
) -> list[dict[str, Any]]:
    """Parse RSS/Atom XML preserving source.category verbatim (no hardcoded category guessing)."""
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid XML: {exc}") from exc

    inc_pat = _pattern_for_keywords(source.include_keywords)
    exc_pat = _pattern_for_keywords(source.exclude_keywords)
    cutoff = now.timestamp() - max_article_age_hours * 3600
    articles: list[dict[str, Any]] = []

    for node in root.iter():
        if local_name(node.tag) not in _ITEM_TAGS:
            continue
        title = strip_html(child_text(node, _TITLE_TAGS))
        link = child_text(node, _LINK_TAGS).strip() or child_text(node, _GUID_TAGS).strip() or atom_link(node)
        if not title or not link:
            continue

        summary = clean_rss_summary(strip_html(child_text(node, _SUMMARY_TAGS)))
        if inc_pat is not None or exc_pat is not None:
            haystack = f"{title} {summary}".casefold()
            if inc_pat is not None and not inc_pat.search(haystack):
                continue
            if exc_pat is not None and exc_pat.search(haystack):
                continue

        published = parse_published(child_text(node, _DATE_TAGS))
        if published is not None and published.timestamp() < cutoff:
            continue

        url = canonicalize_url(link)
        title_key = normalize_title(title)
        if not url or not title_key:
            continue

        articles.append(
            {
                "url_key": stable_key(url),
                "title_key": title_key,
                "title": truncate(title, 220),
                "url": url,
                "summary": truncate(summary, 420),
                "source": source.name,
                "category": source.category,
                "published_at": to_utc_iso(published),
            }
        )
        if len(articles) >= max(1, int(source.limit)):
            break
    return articles


def fetch_feed(
    source: FeedSourceConfig,
    timeout_seconds: int,
    max_article_age_hours: int,
    now: datetime,
) -> FetchResult:
    last_error = ""
    for attempt in range(1, 4):
        req = urllib.request.Request(
            source.url,
            headers={
                "User-Agent": DEFAULT_UA,
                "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.5",
                "Accept-Language": "en-US,en;q=0.8",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                raw = resp.read()
                encoding = (resp.headers.get("Content-Encoding") or "").lower()
                if "gzip" in encoding:
                    raw = gzip.decompress(raw)
            return FetchResult(
                source=source.name,
                category=source.category,
                articles=tuple(parse_feed(raw, source, now, max_article_age_hours)),
            )
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            if isinstance(exc, urllib.error.HTTPError):
                exc.close()
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt < 3:
                time.sleep(attempt)
    LOGGER.warning("Feed failed: %s | %s", source.name, last_error)
    return FetchResult(source=source.name, category=source.category, articles=(), error=last_error)


def collect_all(config: BriefConfig) -> list[FetchResult]:
    enabled_sources = [s for s in config.news.sources if s.enabled]
    if not enabled_sources:
        return []
    now = datetime.now(timezone.utc)
    results: list[FetchResult] = []
    max_workers = min(8, max(1, len(enabled_sources)))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(
                fetch_feed,
                src,
                config.network.request_timeout_seconds,
                config.news.max_article_age_hours,
                now,
            ): src
            for src in enabled_sources
        }
        for future in as_completed(futures):
            src = futures[future]
            try:
                results.append(future.result())
            except Exception as exc:
                LOGGER.exception("Unexpected feed error: %s", src.name)
                results.append(FetchResult(source=src.name, category=src.category, articles=(), error=str(exc)))
    results.sort(key=lambda r: r.source.casefold())
    return results
