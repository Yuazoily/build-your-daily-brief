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

from .config import AppConfig
from .feed_utils import (
    atom_link as _atom_link,
    child_text as _child_text,
    local_name as _local_name,
    parse_published as _parse_published,
)
from .util import (
    canonicalize_url,
    clean_rss_summary,
    normalize_title,
    stable_key,
    strip_html,
    to_utc_iso,
    truncate,
)


LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class FetchResult:
    source: str
    category: str
    articles: tuple[dict[str, Any], ...]
    error: str = ""


DEFAULT_CATEGORY = "全球与经济"

AI_ENGINEERING_KEYWORDS = {
    "ai",
    "algorithm",
    "android",
    "api",
    "apple",
    "artificial intelligence",
    "chip",
    "cloud",
    "compiler",
    "cyber",
    "cybersecurity",
    "database",
    "developer",
    "engineering",
    "github",
    "google",
    "gpu",
    "kernel",
    "linux",
    "llm",
    "machine learning",
    "meta",
    "microsoft",
    "neural",
    "nvidia",
    "open source",
    "openai",
    "programming",
    "python",
    "robot",
    "robotics",
    "rust",
    "semiconductor",
    "software",
    "tech",
    "technology",
}
SCIENCE_KEYWORDS = {
    "archaeology",
    "astronomy",
    "battery",
    "biology",
    "brain",
    "cancer",
    "climate",
    "cosmos",
    "dna",
    "ecology",
    "energy",
    "fusion",
    "galaxy",
    "gene",
    "genome",
    "lab",
    "mars",
    "mathematics",
    "medicine",
    "nasa",
    "neuroscience",
    "ocean",
    "physics",
    "planet",
    "quantum",
    "research",
    "satellite",
    "science",
    "scientific",
    "scientist",
    "scientists",
    "solar",
    "space",
    "telescope",
    "vaccine",
}
JAPAN_ASIA_KEYWORDS = {
    "asia",
    "asean",
    "bank of japan",
    "boj",
    "china",
    "india",
    "japan",
    "japanese",
    "kyoto",
    "nikkei",
    "osaka",
    "seoul",
    "singapore",
    "south korea",
    "taiwan",
    "tokyo",
    "university of tokyo",
    "yen",
}
WORLD_ECONOMY_KEYWORDS = {
    "central bank",
    "diplomacy",
    "economy",
    "economic",
    "election",
    "eu",
    "europe",
    "export",
    "fed",
    "federal reserve",
    "gdp",
    "global",
    "inflation",
    "interest rate",
    "jobs",
    "market",
    "markets",
    "policy",
    "rate cut",
    "rate hike",
    "recession",
    "tariff",
    "trade",
    "unemployment",
}


_ITEM_TAGS = frozenset({"item", "entry"})
_TITLE_TAGS = frozenset({"title"})
_LINK_TAGS = frozenset({"link"})
_GUID_TAGS = frozenset({"guid"})
_SUMMARY_TAGS = frozenset({"description", "summary", "content", "encoded"})
_DATE_TAGS = frozenset({"pubdate", "published", "updated", "date"})


@functools.lru_cache(maxsize=64)
def _compile_keywords_pattern(normalized_keywords: tuple[str, ...]) -> re.Pattern[str] | None:
    if not normalized_keywords:
        return None
    joined = "|".join(re.escape(k) for k in normalized_keywords)
    return re.compile(rf"(?<![a-z0-9])(?:{joined})(?![a-z0-9])")


def _pattern_for_keywords(keywords: Iterable[str]) -> re.Pattern[str] | None:
    normalized = tuple(
        sorted({k for raw in keywords if (k := str(raw).casefold().strip())})
    )
    return _compile_keywords_pattern(normalized)


_JAPAN_ASIA_RE = _pattern_for_keywords(JAPAN_ASIA_KEYWORDS)
_SCIENCE_RE = _pattern_for_keywords(SCIENCE_KEYWORDS)
_AI_ENGINEERING_RE = _pattern_for_keywords(AI_ENGINEERING_KEYWORDS)
_WORLD_ECONOMY_RE = _pattern_for_keywords(WORLD_ECONOMY_KEYWORDS)


def _classify_text(haystack: str) -> str | None:
    if _JAPAN_ASIA_RE and _JAPAN_ASIA_RE.search(haystack):
        return "日本动态"
    if _SCIENCE_RE and _SCIENCE_RE.search(haystack):
        return "科学前沿"
    if _AI_ENGINEERING_RE and _AI_ENGINEERING_RE.search(haystack):
        return "AI与工程"
    if _WORLD_ECONOMY_RE and _WORLD_ECONOMY_RE.search(haystack):
        return "全球与经济"
    return None


def classify_category(title: str, summary: str) -> str:
    title_text = (title or "").casefold()
    matched = _classify_text(title_text)
    if matched:
        return matched
    combined = f"{title} {summary}".casefold()
    return _classify_text(combined) or DEFAULT_CATEGORY


def _matches_source_filters(
    source: dict[str, Any],
    title: str,
    summary: str,
    *,
    include_pattern: re.Pattern[str] | None = None,
    exclude_pattern: re.Pattern[str] | None = None,
    patterns_precompiled: bool = False,
) -> bool:
    if not patterns_precompiled:
        include_pattern = _pattern_for_keywords(source.get("include_keywords") or ())
        exclude_pattern = _pattern_for_keywords(source.get("exclude_keywords") or ())
    if include_pattern is None and exclude_pattern is None:
        return True
    haystack = f"{title} {summary}".casefold()
    if include_pattern is not None and not include_pattern.search(haystack):
        return False
    if exclude_pattern is not None and exclude_pattern.search(haystack):
        return False
    return True


def parse_feed(
    content: bytes,
    source: dict[str, Any],
    now: datetime,
    max_article_age_hours: int,
) -> list[dict[str, Any]]:
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid XML: {exc}") from exc

    source_name = str(source.get("name", "Unknown source"))
    configured_category = str(source.get("category", DEFAULT_CATEGORY))
    include_old = bool(source.get("include_old", False))
    include_pattern = _pattern_for_keywords(source.get("include_keywords") or ())
    exclude_pattern = _pattern_for_keywords(source.get("exclude_keywords") or ())
    item_limit = max(1, int(source.get("limit", 30)))
    cutoff = now.timestamp() - max_article_age_hours * 3600
    articles: list[dict[str, Any]] = []

    for node in root.iter():
        if _local_name(node.tag) not in _ITEM_TAGS:
            continue

        title = strip_html(_child_text(node, _TITLE_TAGS))
        link = _child_text(node, _LINK_TAGS).strip()
        if not link:
            link = _child_text(node, _GUID_TAGS).strip()
        if not link:
            link = _atom_link(node)
        if not title or not link:
            continue

        summary = clean_rss_summary(strip_html(_child_text(node, _SUMMARY_TAGS)))
        if not _matches_source_filters(
            source,
            title,
            summary,
            include_pattern=include_pattern,
            exclude_pattern=exclude_pattern,
            patterns_precompiled=True,
        ):
            continue
        published_raw = _child_text(node, _DATE_TAGS)
        published = _parse_published(published_raw)
        if (
            published is not None
            and published.timestamp() < cutoff
            and not include_old
        ):
            continue

        url = canonicalize_url(link)
        if not url:
            continue
        title_key = normalize_title(title)
        if not title_key:
            continue
        category = (
            classify_category(title, summary)
            if configured_category == "auto"
            else configured_category
        )
        article = {
            "url_key": stable_key(url),
            "title_key": title_key,
            "title": truncate(title, 220),
            "url": url,
            "summary": truncate(summary, 420),
            "source": source_name,
            "category": category,
            "published_at": to_utc_iso(published),
        }
        articles.append(article)
        if len(articles) >= item_limit:
            break
    return articles


def _decode_response(response: Any) -> bytes:
    payload = response.read()
    encoding = (response.headers.get("Content-Encoding") or "").lower()
    if encoding == "gzip":
        payload = gzip.decompress(payload)
    return payload


def fetch_feed(
    source: dict[str, Any],
    config: AppConfig,
    now: datetime,
) -> FetchResult:
    source_name = str(source.get("name", "Unknown source"))
    category = str(source.get("category", DEFAULT_CATEGORY))
    url = str(source["url"])
    last_error = ""

    for attempt in range(1, 4):
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": config.user_agent,
                "Accept": (
                    "application/rss+xml, application/atom+xml, "
                    "application/xml, text/xml;q=0.9, */*;q=0.5"
                ),
                "Accept-Language": "en-US,en;q=0.8",
            },
        )
        try:
            with urllib.request.urlopen(
                request, timeout=config.request_timeout_seconds
            ) as response:
                payload = _decode_response(response)
            articles = parse_feed(
                payload,
                source,
                now,
                config.max_article_age_hours,
            )
            return FetchResult(
                source=source_name,
                category=category,
                articles=tuple(articles),
            )
        except (
            urllib.error.HTTPError,
            urllib.error.URLError,
            TimeoutError,
            OSError,
            ValueError,
        ) as exc:
            if isinstance(exc, urllib.error.HTTPError):
                exc.close()
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt < 3:
                time.sleep(attempt)

    LOGGER.warning("Source failed: %s | %s", source_name, last_error)
    return FetchResult(
        source=source_name,
        category=category,
        articles=(),
        error=last_error,
    )


def collect_all(config: AppConfig) -> list[FetchResult]:
    now = datetime.now(timezone.utc)
    results: list[FetchResult] = []
    max_workers = min(8, max(1, len(config.sources)))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(fetch_feed, source, config, now): source
            for source in config.sources
        }
        for future in as_completed(futures):
            source = futures[future]
            try:
                results.append(future.result())
            except Exception as exc:
                LOGGER.exception("Unexpected source error: %s", source.get("name"))
                results.append(
                    FetchResult(
                        source=str(source.get("name", "Unknown source")),
                        category=str(source.get("category", DEFAULT_CATEGORY)),
                        articles=(),
                        error=f"{type(exc).__name__}: {exc}",
                    )
                )

        results.sort(key=lambda result: str(result.source).casefold())
        return results
