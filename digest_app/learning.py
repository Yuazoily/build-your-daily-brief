from __future__ import annotations

import heapq
import html as html_lib
import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .config import AppConfig
from .feed_utils import (
    atom_link as _atom_link,
    child_text as _child_text,
    descendant_text as _descendant_text,
    local_name as _local_name,
    parse_published as _published,
)
from .storage import Storage
from .translation import Translator, one_sentence_summary
from .util import (
    stable_key,
    strip_html,
    to_utc_iso,
)


LOGGER = logging.getLogger(__name__)

STOPWORDS = frozenset({
    "about",
    "after",
    "again",
    "against",
    "almost",
    "also",
    "although",
    "among",
    "because",
    "before",
    "being",
    "between",
    "could",
    "every",
    "first",
    "from",
    "have",
    "into",
    "more",
    "most",
    "other",
    "people",
    "should",
    "since",
    "some",
    "still",
    "their",
    "there",
    "these",
    "they",
    "thing",
    "those",
    "through",
    "under",
    "using",
    "what",
    "when",
    "where",
    "which",
    "while",
    "with",
    "would",
    "your",
})

_ITEM_TAGS = frozenset({"item", "entry"})
_TITLE_TAGS = frozenset({"title"})
_LINK_TAGS = frozenset({"link"})
_GUID_TAGS = frozenset({"guid"})
_SUMMARY_TAGS = frozenset({"description", "summary", "content", "encoded"})
_DATE_TAGS = frozenset({"pubdate", "published", "updated", "date"})

_KEYWORD_RE = re.compile(r"[a-z][a-z'-]{4,}")
_HTML_SCRIPT_STYLE_RE = re.compile(r"<(script|style|noscript)[^>]*>.*?</\1>", re.S | re.I)
_HTML_ARTICLE_RE = re.compile(r"<article[^>]*>(.*?)</article>", re.S | re.I)
_HTML_P_RE = re.compile(r"<p[^>]*>(.*?)</p>", re.S | re.I)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_LEADING_DATE_RE = re.compile(r"^\s*[A-Z][a-z]{2}\s+\d{1,2},\s+\d{4}\.\s*")
_BLOCK_TAG_SEARCH_RE = re.compile(r"<(?:p|div|li|article|section|blockquote|h[1-6])\b", re.I)
_BLOCK_TAG_SPLIT_RE = re.compile(r"</?(?:p|div|li|article|section|blockquote|h[1-6]|br)\b[^>]*>", re.I)
_HR_LINE_RE = re.compile(r"^[=\-*_]{3,}$")
_SHORT_LIST_RE = re.compile(r"^(?:[-*+]|\d+\.)\s+\S+(?:\s+\S+)?$")
_SENT_END_RE = re.compile(r'[.!?]["\')\]]*(?:\s+|$)')
_JINA_HDR_RE = re.compile(r"^(?:Title|URL Source|Published Time|Warning):\s*", re.I)


def _close_http_error(exc: Exception) -> None:
    if isinstance(exc, urllib.error.HTTPError):
        exc.close()


def _parse_duration_seconds(value: str) -> int | None:
    raw = (value or "").strip()
    if not raw:
        return None
    if raw.isdigit():
        return int(raw)
    parts = raw.split(":")
    if len(parts) in {2, 3} and all(p.isdigit() for p in parts):
        nums = [int(p) for p in parts]
        if len(nums) == 2:
            return nums[0] * 60 + nums[1]
        return nums[0] * 3600 + nums[1] * 60 + nums[2]
    return None


def extract_keywords(
    title: str,
    summary: str,
    limit: int = 5,
) -> list[str]:
    if limit <= 0:
        return []
    text = f"{title} {summary}".casefold()
    counts: dict[str, int] = {}
    first_position: dict[str, int] = {}
    for position, match in enumerate(_KEYWORD_RE.finditer(text)):
        word = match.group(0)
        if word in STOPWORDS:
            continue
        counts[word] = counts.get(word, 0) + 1
        first_position.setdefault(word, position)
    return heapq.nlargest(
        limit,
        counts,
        key=lambda word: (
            counts[word],
            len(word),
            -first_position[word],
        ),
    )


def parse_learning_feed(
    payload: bytes,
    source: dict[str, Any],
) -> list[dict[str, Any]]:
    root = ET.fromstring(payload)
    source_name = str(source.get("name", "Learning source"))
    source_level = str(source.get("level", "B1-B2"))
    source_minutes = int(source.get("minutes", 10) or 10)
    source_toefl_part = str(source.get("toefl_part", source.get("ielts_part", ""))).strip()
    source_media_type = source.get("media_type")
    source_captions = source.get("captions")
    source_has_transcript = source.get("has_transcript")
    source_proxy_required = source.get("proxy_required")
    items: list[dict[str, Any]] = []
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
        raw_summary = _child_text(node, _SUMMARY_TAGS)
        if not raw_summary:
            raw_summary = _descendant_text(node, _SUMMARY_TAGS)
        summary = strip_html(raw_summary)
        published = _published(_child_text(node, _DATE_TAGS))
        audio_url = ""
        duration = ""
        for child in node:
            local = _local_name(child.tag)
            if local == "enclosure":
                audio_url = (child.attrib.get("url") or "").strip()
            elif local == "duration":
                duration = "".join(child.itertext()).strip()
        duration_seconds = _parse_duration_seconds(duration)
        duration_raw = duration
        if duration_raw.isdigit():
            seconds = int(duration_raw)
            duration_raw = f"{seconds // 60}:{seconds % 60:02d}"
        lower_link = link.lower()
        is_youtube = "youtube.com/" in lower_link or "youtu.be/" in lower_link
        media_type = str(
            source_media_type or ("video" if is_youtube else "audio")
        ).strip().lower()
        captions = bool(is_youtube if source_captions is None else source_captions)
        has_transcript = bool(
            ("breakingnewsenglish.com" in lower_link)
            if source_has_transcript is None
            else source_has_transcript
        )
        proxy_required = bool(
            is_youtube if source_proxy_required is None else source_proxy_required
        )
        items.append(
            {
                "title": title,
                "url": link,
                "summary": summary,
                "published_at": to_utc_iso(published),
                "source": source_name,
                "level": source_level,
                "minutes": source_minutes,
                "toefl_part": source_toefl_part,
                "audio_url": audio_url,
                "duration": duration_raw,
                "duration_seconds": duration_seconds,
                "media_type": media_type,
                "captions": captions,
                "has_transcript": has_transcript,
                "proxy_required": proxy_required,
            }
        )
    if source.get("skip_shorts", False):
        non_shorts = [
            it
            for it in items
            if "/shorts/" not in str(it.get("url", "")).lower()
        ]
        if non_shorts:
            items = non_shorts
    return items


def _fetch_items(
    source: dict[str, Any],
    config: AppConfig,
) -> list[dict[str, Any]]:
    url = str(source["url"])
    last_error: Exception | None = None
    for attempt in range(1, 3):
        try:
            request = urllib.request.Request(
                url,
                headers={
                    "User-Agent": config.user_agent,
                    "Accept": (
                        "application/rss+xml, application/atom+xml, "
                        "application/xml, text/xml;q=0.9, */*;q=0.5"
                    ),
                },
            )
            with urllib.request.urlopen(
                request, timeout=max(20, config.request_timeout_seconds)
            ) as response:
                payload = response.read()
            return parse_learning_feed(payload, source)
        except (
            OSError,
            urllib.error.URLError,
            ValueError,
        ) as exc:
            _close_http_error(exc)
            last_error = exc
            if attempt < 2:
                time.sleep(1)
    raise RuntimeError(f"{source.get('name', url)}: {last_error}")


def _pick_item(
    items: list[dict[str, Any]],
    seen: set[str],
) -> dict[str, Any] | None:
    seen_in_batch: set[str] = set()
    best_unseen: tuple[str, str, dict[str, Any]] | None = None
    best_any: tuple[str, str, dict[str, Any]] | None = None
    for item in items:
        key = stable_key(str(item["url"]))
        if key in seen_in_batch:
            continue
        seen_in_batch.add(key)
        pub = str(item.get("published_at") or "")
        if best_any is None or pub > best_any[0]:
            best_any = (pub, key, item)
        if key not in seen and (best_unseen is None or pub > best_unseen[0]):
            best_unseen = (pub, key, item)
    chosen = best_unseen or best_any
    if chosen is None:
        return None
    _, key, item = chosen
    return {**item, "url_key": key}


def _audio_playable(
    item: dict[str, Any],
    config: AppConfig,
) -> bool:
    audio_url = str(item.get("audio_url", "")).strip()
    if not audio_url:
        return False
    request = urllib.request.Request(
        audio_url,
        headers={
            "User-Agent": config.user_agent,
            "Range": "bytes=0-0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            response.read(1)
        return True
    except (OSError, urllib.error.URLError) as exc:
        _close_http_error(exc)
        return False


def extract_transcript_from_html(raw_html: str, url: str) -> str:
    if not raw_html:
        return ""
    cleaned_html = _HTML_SCRIPT_STYLE_RE.sub(" ", raw_html)
    lower_url = (url or "").lower()
    paragraphs: list[str] = []

    if "breakingnewsenglish.com" in lower_url:
        article_match = _HTML_ARTICLE_RE.search(cleaned_html)
        region = article_match.group(1) if article_match else cleaned_html
        stop_markers = (
            "try the same news story",
            "make sure you try",
            "buy my",
            "___",
            "student a",
            "1. ",
        )
        total_len = 0
        for match in _HTML_P_RE.finditer(region):
            text = html_lib.unescape(_HTML_TAG_RE.sub(" ", match.group(1)))
            text = _PARA_WS_RE.sub(" ", text).strip()
            lower_text = text.lower()
            if any(marker in lower_text for marker in stop_markers):
                if paragraphs:
                    break
                continue
            if len(text) < 45:
                continue
            paragraphs.append(text)
            total_len += len(text)
            if total_len >= 5600:
                break
    transcript = "\n\n".join(paragraphs).strip()
    if len(transcript) < 120:
        return ""
    return transcript[:6000]


def fetch_listening_page_assets(
    item: dict[str, Any],
    user_agent: str,
    timeout_seconds: int = 15,
) -> tuple[str, str]:
    target_url = str(item.get("url", "")).strip()
    lower_url = target_url.lower()
    if "breakingnewsenglish.com" not in lower_url:
        return "", ""
    request = urllib.request.Request(
        target_url,
        headers={
            "User-Agent": user_agent or "Mozilla/5.0 DailyBrief/1.0",
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            payload = response.read().decode("utf-8", errors="replace")
        transcript = extract_transcript_from_html(payload, target_url)
        return transcript, ""
    except (OSError, urllib.error.URLError, ValueError) as exc:
        _close_http_error(exc)
        LOGGER.warning("Listening page fetch failed for %s: %s", target_url, exc)
        return "", ""


def _translate_summary(
    english: str,
    translator: Translator,
) -> str:
    if not english:
        return ""
    try:
        translated, _ = translator.translate(english)
        return translated
    except Exception as exc:
        LOGGER.warning("Learning summary translation failed: %s", exc)
        return ""


def _prepare_item(
    item: dict[str, Any],
    kind: str,
    translator: Translator,
) -> dict[str, Any]:
    prepared = dict(item)
    prepared["kind"] = kind
    clean_summary = _LEADING_DATE_RE.sub("", str(item.get("summary", ""))).strip()
    prepared["summary"] = clean_summary
    prepared["summary_en"] = one_sentence_summary(
        str(item.get("title", "")),
        clean_summary,
        220,
    )
    prepared["keywords"] = extract_keywords(
        str(item.get("title", "")),
        prepared["summary_en"],
    )
    prepared["summary_cn"] = _translate_summary(
        prepared["summary_en"],
        translator,
    )
    return prepared


def _duration_in_range(
    item: dict[str, Any],
    source: dict[str, Any],
) -> bool:
    dur = item.get("duration_seconds")
    if dur is None:
        return True
    min_s = source.get("min_duration_seconds")
    max_s = source.get("max_duration_seconds")
    if min_s is not None and int(dur) < int(min_s):
        return False
    if max_s is not None and int(dur) > int(max_s):
        return False
    return True


def _source_candidates(
    items: list[dict[str, Any]],
    source: dict[str, Any],
    seen: set[str],
    check_duration: bool = True,
) -> list[dict[str, Any]]:
    seen_in_batch: set[str] = set()
    filtered: list[tuple[str, str, dict[str, Any]]] = []
    for item in items:
        key = stable_key(str(item["url"]))
        if key in seen_in_batch:
            continue
        seen_in_batch.add(key)
        if key in seen:
            continue
        if check_duration and not _duration_in_range(item, source):
            continue
        filtered.append((str(item.get("published_at") or ""), key, item))
    filtered.sort(key=lambda entry: entry[0], reverse=True)
    return [{**item, "url_key": key} for _, key, item in filtered]


def select_primary_listening_item(
    items_by_source: dict[str, list[dict[str, Any]]],
    sources: tuple[dict[str, Any], ...] | list[dict[str, Any]],
    seen: set[str],
    last_primary_source: str = "",
    now: datetime | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    ref_now = now or datetime.now(timezone.utc)
    fresh_cutoff = to_utc_iso(ref_now - timedelta(hours=72))
    primary_sources = [s for s in sources if s.get("primary_eligible")]

    # Compute duration-filtered unseen candidates once per primary source and reuse across Tiers 1-3.
    primary_cands_by_name: dict[str, list[dict[str, Any]]] = {}
    for src in primary_sources:
        name = str(src.get("name", ""))
        primary_cands_by_name[name] = _source_candidates(
            items_by_source.get(name) or [], src, seen, check_duration=True
        )

    # Tier 1: Freshness-first (<=72h unseen, fitting TOEFL target duration), avoiding consecutive repeat.
    fresh_pool: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for src in primary_sources:
        name = str(src.get("name", ""))
        for cand in primary_cands_by_name[name]:
            pub = str(cand.get("published_at") or "")
            if pub and pub >= fresh_cutoff:
                fresh_pool.append((cand, src))
    if fresh_pool:
        return max(
            fresh_pool,
            key=lambda pair: (
                1 if str(pair[1].get("name", "")) != last_primary_source else 0,
                pair[0].get("published_at") or "",
            ),
        )

    # Tier 2: Archive unseen (newest per primary_eligible source), avoiding consecutive repeat.
    archive_pool: list[tuple[dict[str, Any], dict[str, Any]]] = [
        (primary_cands_by_name[str(src.get("name", ""))][0], src)
        for src in primary_sources
        if primary_cands_by_name[str(src.get("name", ""))]
    ]
    if archive_pool:
        return max(
            archive_pool,
            key=lambda pair: (
                1 if str(pair[1].get("name", "")) != last_primary_source else 0,
                pair[0].get("published_at") or "",
            ),
        )

    # Tier 3: Deduplicated fallback sources (e.g. Breaking News English) or seen fallback.
    fallback_sources: list[dict[str, Any]] = []
    seen_src_names: set[str] = set()
    for src in (
        *[s for s in sources if s.get("primary_fallback")],
        *primary_sources,
        *[s for s in sources if str(s.get("media_type", "audio")) != "video"],
    ):
        name = str(src.get("name", ""))
        if name not in seen_src_names:
            seen_src_names.add(name)
            fallback_sources.append(src)

    for ignore_duration in (False, True):
        for src in fallback_sources:
            name = str(src.get("name", ""))
            if not ignore_duration and name in primary_cands_by_name:
                cands = primary_cands_by_name[name]
            else:
                cands = _source_candidates(
                    items_by_source.get(name) or [],
                    src,
                    seen,
                    check_duration=not ignore_duration,
                )
            if cands:
                return cands[0], src
    for src in fallback_sources:
        name = str(src.get("name", ""))
        cand = _pick_item(items_by_source.get(name) or [], seen)
        if cand and cand.get("audio_url"):
            return cand, src
    return None, None


_JINA_BLOCK_PHRASES = (
    "access denied",
    "403 forbidden",
    "checking your browser",
    "just a moment",
    "enable javascript and cookies",
    "subscribe to continue",
    "subscribe to read",
    "you have reached your article limit",
    "create a free account to continue",
    "rate limit exceeded",
    "attention required! | cloudflare",
)

_JINA_BOILERPLATE_RE = re.compile(
    r"(?:"
    r"^\s*(?:skip to (?:main )?content|share (?:this )?(?:article|story)|"
    r"sign in|log in|subscribe(?: now)?|advertisement|"
    r"read more:?|related(?:\s+(?:articles|reading))?:?|follow us(?: on)?|"
    r"copy link|print|email|"
    r"submit|site search toggle|mega menu toggle|"
    r"topics|latest|partner content|brand studio|contact us|"
    r"image credits?:.*|photo(?:\s+credit|\s+by)?:.*|image:|videos?|"
    r"copyright\b|©|all rights reserved|comments?|leave a comment|"
    r"\d{1,2}:\d{2}\s*(?:AM|PM)\s*[A-Z]{2,4}\s*[·•-].*)"
    r")",
    re.I,
)

_CAPTION_PREFIX_RE = re.compile(
    r"^\s*(?:image|photo|caption|credit|source|above|below)\s*:",
    re.I,
)


def _split_content_blocks(raw_text: str) -> list[str]:
    text = str(raw_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []
    if _BLOCK_TAG_SEARCH_RE.search(text):
        text = _BLOCK_TAG_SPLIT_RE.sub("\n\n", text)
    blocks: list[str] = []
    buf: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            if buf:
                blocks.append(" ".join(buf))
                buf = []
            continue
        if _HR_LINE_RE.match(line):
            continue
        if len(line) < 28 and _SHORT_LIST_RE.match(line):
            continue
        buf.append(line)
    if buf:
        blocks.append(" ".join(buf))
    return blocks


_PARA_LINKED_IMG_RE = re.compile(r"\[!\[[^\]]*\]\([^)]*\)\]\([^)]*\)")
_PARA_IMG_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_PARA_EMPTY_LINK_RE = re.compile(r"\[\s*\]\((?:https?://|/)[^)]*\)")
_PARA_HTML_IMG_RE = re.compile(r"<img\b[^>]*>", re.I)
_PARA_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((?:https?://|/)[^)]*\)")
_PARA_HTML_A_RE = re.compile(r"<a\b[^>]*>(.*?)</a>", re.I | re.S)
_PARA_HTML_TAG_RE = re.compile(r"<[^>]+>")
_PARA_URL_RE = re.compile(r"https?://\S+")
_PARA_HEADING_RE = re.compile(r"^#{1,6}\s+")
_PARA_WS_RE = re.compile(r"\s+")
_PARA_NON_ALNUM_RE = re.compile(r"[\s\W_]+")
_PARA_EN_CHAR_RE = re.compile(r"[A-Za-z.,;:'\"!?()-]")
_PARA_SENT_PUNCT_RE = re.compile(r"[.!?]")


def _score_paragraph(raw_block: str) -> dict[str, Any]:
    block = _PARA_LINKED_IMG_RE.sub(" ", raw_block)
    block = _PARA_IMG_RE.sub(" ", block)
    block = _PARA_EMPTY_LINK_RE.sub("", block)
    block = _PARA_HTML_IMG_RE.sub(" ", block)

    link_chars = 0
    for m in _PARA_MD_LINK_RE.finditer(block):
        link_chars += len(m.group(1).strip())
    for m in _PARA_HTML_A_RE.finditer(block):
        link_chars += len(_PARA_HTML_TAG_RE.sub("", m.group(1)).strip())

    plain = _PARA_MD_LINK_RE.sub(r"\1", block)
    plain = _PARA_HTML_A_RE.sub(r"\1", plain)
    plain = _PARA_HTML_TAG_RE.sub(" ", plain)
    for m in _PARA_URL_RE.finditer(plain):
        link_chars += len(m.group(0))
    plain = _PARA_URL_RE.sub("", plain)
    plain = _PARA_HEADING_RE.sub("", plain.strip())
    plain = _PARA_WS_RE.sub(" ", plain).strip()

    if not plain:
        return {
            "plain": "",
            "text_len": 0,
            "link_density": 0.0,
            "english_ratio": 0.0,
            "boilerplate_hit": True,
            "score": -10.0,
            "is_high": False,
        }

    pure_chars = _PARA_NON_ALNUM_RE.sub("", plain)
    text_len = len(pure_chars)
    link_density = min(1.0, link_chars / max(1, len(plain)))
    no_space = _PARA_WS_RE.sub("", plain)
    en_chars = len(no_space) - len(_PARA_EN_CHAR_RE.sub("", no_space))
    english_ratio = en_chars / max(1, len(no_space))
    plain_lower = plain.lower()
    boilerplate_hit = bool(_JINA_BOILERPLATE_RE.match(plain)) or bool(
        _CAPTION_PREFIX_RE.match(plain) and len(plain) < 180
    ) or (
        "all rights reserved" in plain_lower and len(plain) < 180
    ) or (
        "copyright" in plain_lower and ("©" in plain or len(plain) < 150)
    )

    word_cnt = len(plain.split())
    has_punct = bool(_PARA_SENT_PUNCT_RE.search(plain))
    score = min(3.0, text_len / 55.0)
    if has_punct and word_cnt >= 8:
        score += 1.5
    if english_ratio >= 0.75:
        score += 1.5
    if link_density > 0.35:
        score -= 4.0 * link_density
    if boilerplate_hit:
        score -= 5.0

    is_high = (
        not boilerplate_hit
        and link_density <= 0.35
        and score >= 2.6
        and word_cnt >= 12
        and has_punct
    )
    return {
        "plain": plain,
        "text_len": text_len,
        "link_density": link_density,
        "english_ratio": english_ratio,
        "boilerplate_hit": boilerplate_hit,
        "has_punct": has_punct,
        "score": score,
        "is_high": is_high,
    }


def _extract_body_by_density(raw_text: str) -> str:
    blocks = _split_content_blocks(raw_text)
    if not blocks:
        return ""
    scored = [_score_paragraph(b) for b in blocks]
    scored = [s for s in scored if s["plain"]]
    if not scored:
        return ""

    high_indices = [i for i, s in enumerate(scored) if s["is_high"]]
    if high_indices:
        start_idx = high_indices[0]
        # Keep an authentic non-caption prose heading/lead directly preceding the opening body paragraph
        if (
            start_idx > 0
            and not scored[start_idx - 1]["boilerplate_hit"]
            and scored[start_idx - 1]["link_density"] <= 0.15
            and scored[start_idx - 1]["english_ratio"] >= 0.75
            and scored[start_idx - 1]["text_len"] >= 20
            and scored[start_idx - 1]["has_punct"]
        ):
            start_idx -= 1

        end_idx = len(scored) - 1
        while end_idx > start_idx:
            tail = scored[end_idx]
            if (
                tail["boilerplate_hit"]
                or tail["link_density"] > 0.35
                or (tail["text_len"] < 75 and not tail["is_high"])
            ):
                end_idx -= 1
            else:
                break
        kept = [s["plain"] for s in scored[start_idx : end_idx + 1] if not s["boilerplate_hit"] or s["is_high"]]
        return "\n\n".join(kept).strip()

    LOGGER.warning("Reading density scorer found no high-scoring paragraph; retaining best contiguous span.")
    non_boiler = [s["plain"] for s in scored if not s["boilerplate_hit"]]
    if non_boiler:
        return "\n\n".join(non_boiler).strip()
    return "\n\n".join(s["plain"] for s in scored).strip()


def _truncate_clean_prose(cleaned: str, max_chars: int) -> str:
    if len(cleaned) <= max_chars:
        return cleaned
    slice_text = cleaned[:max_chars].rstrip()
    min_pos = int(max_chars * 0.55)
    best_end = max(
        (m.end() for m in _SENT_END_RE.finditer(slice_text, min_pos)),
        default=0,
    )
    if best_end:
        return slice_text[:best_end].strip()
    space_pos = slice_text.rfind(" ")
    if space_pos >= int(max_chars * 0.6):
        return slice_text[:space_pos].rstrip() + "..."
    return slice_text


def _strip_jina_envelope(raw_text: str) -> str:
    text = str(raw_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return ""
    marker = "Markdown Content:"
    if marker in text[:1500]:
        return text.split(marker, 1)[1].lstrip()
    lines_pre = text.splitlines()
    idx = 0
    while idx < len(lines_pre) and _JINA_HDR_RE.match(lines_pre[idx].strip()):
        idx += 1
    return "\n".join(lines_pre[idx:]).lstrip()


def extract_article_body(
    raw_content: str,
    url: str = "",
    max_chars: int = 5000,
    extractor: str | None = None,
) -> str:
    """Extract clean article body using configurable extractor (density | trafilatura | readability | auto)."""
    text = _strip_jina_envelope(raw_content)
    if not text:
        return ""
    lower_raw = text.lower()
    if any(phrase in lower_raw for phrase in _JINA_BLOCK_PHRASES):
        return ""

    mode = (extractor or os.environ.get("ARTICLE_EXTRACTOR", "density")).strip().lower()
    candidates = (
        ("trafilatura", "readability")
        if mode == "auto"
        else ((mode,) if mode in {"trafilatura", "readability"} else ())
    )
    for engine in candidates:
        try:
            if engine == "trafilatura":
                import trafilatura  # type: ignore[import-not-found]
                extracted = trafilatura.extract(text, url=url or None) or ""
                if extracted.strip():
                    return _truncate_clean_prose(extracted.strip(), max_chars)
            elif engine == "readability":
                from readability import Document  # type: ignore[import-not-found]
                summary_html = Document(text).summary() or ""
                density_out = _extract_body_by_density(summary_html)
                if density_out:
                    return _truncate_clean_prose(density_out, max_chars)
        except Exception as exc:
            LOGGER.info("Optional extractor %s unavailable/failed (%s); falling back to density.", engine, exc)

    cleaned = _extract_body_by_density(text)
    if not cleaned:
        return ""
    if any(phrase in cleaned.lower() for phrase in _JINA_BLOCK_PHRASES):
        return ""
    return _truncate_clean_prose(cleaned, max_chars)


def fetch_learning_snapshot(
    config: AppConfig,
    storage: Storage | None,
    translator: Translator,
    extra_seen_keys: set[str] | None = None,
    last_primary_source: str = "",
    last_reading_source: str = "",
    run_date: str = "",
) -> dict[str, Any]:
    if not config.learning_enabled:
        return {}

    seen = (storage.learning_seen_keys() if storage is not None else set()) | set(extra_seen_keys or ())
    blocked = set(seen)
    errors: list[str] = []

    listening_items_by_source: dict[str, list[dict[str, Any]]] = {}
    reading_items_by_source: dict[str, list[dict[str, Any]]] = {}
    all_source_jobs = [
        ("listening", source) for source in config.learning_listening_sources
    ] + [
        ("reading", source) for source in config.learning_reading_sources
    ]
    if all_source_jobs:
        with ThreadPoolExecutor(
            max_workers=min(12, len(all_source_jobs))
        ) as executor:
            futures = {
                executor.submit(_fetch_items, source, config): (pool_name, source)
                for pool_name, source in all_source_jobs
            }
            for future in as_completed(futures):
                pool_name, source = futures[future]
                src_name = str(source.get("name", ""))
                try:
                    fetched = future.result()
                    if pool_name == "listening":
                        listening_items_by_source[src_name] = fetched
                    else:
                        reading_items_by_source[src_name] = fetched
                except Exception as exc:
                    errors.append(str(exc))
                    LOGGER.warning(
                        "%s source failed: %s | %s",
                        pool_name.title(),
                        src_name,
                        exc,
                    )

    listening_options: list[dict[str, Any]] = []
    fallback_listening: dict[str, Any] | None = None
    toefl_mode = bool(
        getattr(
            config,
            "learning_toefl_listening_enabled",
            getattr(config, "learning_ielts_listening_enabled", True),
        )
    )

    if toefl_mode:
        # In TOEFL synthetic mode, populate extensive listening strictly from non-fallback channels
        # (the 5 YouTube channels) and stage Breaking News English separately as fallback only.
        for source in config.learning_listening_sources:
            name = str(source.get("name", ""))
            items = listening_items_by_source.get(name) or []
            if source.get("primary_fallback"):
                if fallback_listening is None:
                    cand = _pick_item(items, blocked)
                    if cand:
                        audio_playable = True
                        if source.get("require_playable_audio", False):
                            audio_playable = _audio_playable(cand, config)
                        if not audio_playable:
                            errors.append(
                                f"{name} 音频当前不可直接播放，可使用来源页面播放器"
                            )
                        cand["audio_playable"] = audio_playable
                        fallback_listening = _prepare_item(cand, "listening", translator)
                        transcript, _ = fetch_listening_page_assets(
                            fallback_listening,
                            config.user_agent,
                            timeout_seconds=max(12, config.request_timeout_seconds),
                        )
                        if transcript:
                            fallback_listening["transcript"] = transcript
                continue
            if len(listening_options) >= config.learning_listening_limit:
                continue
            candidate = _pick_item(items, blocked)
            if not candidate:
                continue
            candidate["audio_playable"] = True
            prepared = _prepare_item(candidate, "listening", translator)
            listening_options.append(prepared)
            blocked.add(str(candidate["url_key"]))
    else:
        primary_cand, primary_src = select_primary_listening_item(
            listening_items_by_source,
            config.learning_listening_sources,
            seen,
            last_primary_source=last_primary_source,
        )
        if primary_cand and primary_src:
            audio_playable = True
            if primary_src.get("require_playable_audio", False):
                audio_playable = _audio_playable(primary_cand, config)
            if not audio_playable:
                errors.append(
                    f"{primary_src.get('name', '听力源')} 音频当前不可直接播放，"
                    "可使用来源页面播放器"
                )
            primary_cand["audio_playable"] = audio_playable
            prepared_primary = _prepare_item(primary_cand, "listening", translator)
            listening_options.append(prepared_primary)
            blocked.add(str(primary_cand["url_key"]))

        for source in config.learning_listening_sources:
            if len(listening_options) >= config.learning_listening_limit:
                break
            name = str(source.get("name", ""))
            if primary_src and name == str(primary_src.get("name", "")):
                continue
            if source.get("primary_fallback"):
                continue
            items = listening_items_by_source.get(name) or []
            candidate = _pick_item(items, blocked)
            if not candidate:
                continue
            candidate["audio_playable"] = True
            prepared = _prepare_item(candidate, "listening", translator)
            listening_options.append(prepared)
            blocked.add(str(candidate["url_key"]))

    reading_sources_ordered = list(config.learning_reading_sources)
    if reading_sources_ordered:
        try:
            rot_seed = date.fromisoformat(run_date).toordinal() if run_date else datetime.now().astimezone().toordinal()
        except ValueError:
            rot_seed = datetime.now().astimezone().toordinal()
        offset = rot_seed % len(reading_sources_ordered)
        reading_sources_ordered = reading_sources_ordered[offset:] + reading_sources_ordered[:offset]
        if last_reading_source:
            last_name = last_reading_source.strip()
            non_last = [
                s for s in reading_sources_ordered
                if str(s.get("name", "")).strip() != last_name
            ]
            last_only = [
                s for s in reading_sources_ordered
                if str(s.get("name", "")).strip() == last_name
            ]
            reading_sources_ordered = non_last + last_only

    reading_options: list[dict[str, Any]] = []
    for source in reading_sources_ordered:
        if len(reading_options) >= config.learning_reading_limit:
            break
        items = reading_items_by_source.get(str(source.get("name", ""))) or []
        candidate = _pick_item(items, blocked)
        if not candidate:
            continue
        prepared = _prepare_item(candidate, "reading", translator)
        reading_options.append(prepared)
        blocked.add(str(candidate["url_key"]))

    # Main reading now uses the generated 2026 TOEFL short passage (academic_passage / daily_life);
    # reading_options keep RSS titles/summaries/links for topic inspiration and extensive reading cards.
    if toefl_mode:
        listening = fallback_listening
    else:
        listening = listening_options[0] if listening_options else None
        if listening:
            transcript, clean_audio_url = fetch_listening_page_assets(
                listening,
                config.user_agent,
                timeout_seconds=max(12, config.request_timeout_seconds),
            )
            if transcript:
                listening["transcript"] = transcript
            if clean_audio_url:
                listening["podcast_audio_url"] = listening.get("audio_url", "")
                listening["audio_url"] = clean_audio_url
    reading = reading_options[0] if reading_options else None
    listening_minutes = int((listening or {}).get("minutes", 6) or 6)
    reading_minutes = max(
        8, config.learning_daily_minutes - listening_minutes
    )
    snapshot: dict[str, Any] = {
        "generated_at": datetime.now().astimezone().isoformat(
            timespec="seconds"
        ),
        "daily_minutes": config.learning_daily_minutes,
        "listening_minutes": listening_minutes,
        "reading_minutes": reading_minutes,
        "listening": (
            listening
            if listening
            else None
        ),
        "reading": (
            reading
            if reading
            else None
        ),
        "listening_options": listening_options,
        "reading_options": reading_options,
        "errors": errors,
    }
    if fallback_listening is not None:
        snapshot["fallback_listening"] = fallback_listening
    return snapshot


def learning_history_items(
    snapshot: dict[str, Any],
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for collection in (
        snapshot.get("listening_options") or [],
        snapshot.get("reading_options") or [],
        [snapshot.get("listening")],
        [snapshot.get("reading")],
    ):
        for item in collection:
            if not item or not item.get("url_key"):
                continue
            key = str(item["url_key"])
            if key in seen:
                continue
            seen.add(key)
            items.append(item)
    return items


def fetch_live_site_meta(
    live_site_url: str,
    run_date: str,
    user_agent: str = "Mozilla/5.0 DailyBrief/1.0",
    timeout_seconds: int = 10,
    news_days: int = 3,
) -> tuple[list[str], set[str], str, str, dict[str, str]]:
    base = live_site_url.strip().rstrip("/")
    if not base:
        return [], set(), "", "", {}

    def _fetch_json(url: str) -> Any:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": user_agent or "Mozilla/5.0 DailyBrief/1.0"},
        )
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    try:
        latest = _fetch_json(f"{base}/latest.json")
    except (OSError, urllib.error.URLError, json.JSONDecodeError, ValueError) as exc:
        LOGGER.info("Unable to fetch live latest.json for dedup: %s", exc)
        return [], set(), "", "", {}

    if not isinstance(latest, dict):
        return [], set(), "", "", {}

    recent_news_map: dict[str, str] = {}
    raw_news_map = latest.get("recent_shown_news_keys")
    if isinstance(raw_news_map, dict) and run_date:
        try:
            from datetime import date as _date, timedelta as _td
            cutoff_str = (_date.fromisoformat(run_date[:10]) - _td(days=max(1, int(news_days)))).isoformat()
        except ValueError:
            cutoff_str = ""
        for k, dt in raw_news_map.items():
            ks = str(k).strip()
            ds = str(dt).strip()[:10]
            if ks and ds and ds <= run_date and (not cutoff_str or ds >= cutoff_str):
                recent_news_map[ks] = ds

    live_date = str(latest.get("date", "")).strip()
    used = [
        str(k).strip()
        for k in (latest.get("used_learning_keys") or [])
        if str(k).strip()
    ]
    today_keys = [
        str(k).strip()
        for k in (latest.get("today_learning_keys") or [])
        if str(k).strip()
    ]

    if used or today_keys:
        if live_date and live_date < run_date:
            prior = list(dict.fromkeys([*used, *today_keys]))[-120:]
            last_src = str(latest.get("last_primary_source", "")).strip()
            last_reading = str(latest.get("last_reading_source", "")).strip()
        else:
            prior = list(dict.fromkeys(used))[-120:]
            last_src = str(latest.get("prev_primary_source", "")).strip()
            last_reading = str(latest.get("prev_reading_source", "")).strip()
        return prior, set(prior), last_src, last_reading, recent_news_map

    # One-time migration when live latest.json does not yet track keys.
    try:
        snap = _fetch_json(f"{base}/learning_snapshot.json")
    except (OSError, urllib.error.URLError, json.JSONDecodeError, ValueError):
        return [], set(), "", "", recent_news_map
    if not isinstance(snap, dict):
        return [], set(), "", "", recent_news_map
    prior = [
        str(item["url_key"]).strip()
        for item in learning_history_items(snap)
        if str(item.get("url_key", "")).strip()
    ][-120:]
    last_src = str((snap.get("listening") or {}).get("source", "")).strip()
    last_reading = str((snap.get("reading") or {}).get("source", "")).strip()
    return prior, set(prior), last_src, last_reading, recent_news_map


def fetch_live_weak_profile(
    live_site_url: str,
    run_date: str,
    user_agent: str = "Mozilla/5.0 DailyBrief/1.0",
    timeout_seconds: int = 8,
    access_token: str | None = None,
) -> dict[str, Any]:
    """Fetch recent 14-day TOEFL weak tags/words from /api/sync; silently return {} on any error."""
    base = live_site_url.strip().rstrip("/")
    if not base:
        return {}
    url = f"{base}/api/sync?date={urllib.parse.quote(run_date, safe='')}"
    headers = {"User-Agent": user_agent or "Mozilla/5.0 DailyBrief/1.0"}
    token = (
        access_token.strip()
        if access_token is not None
        else os.environ.get("SITE_ACCESS_TOKEN", "").strip()
    )
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        _close_http_error(exc)
        return {}
    except (OSError, urllib.error.URLError, json.JSONDecodeError, ValueError):
        return {}
    if not isinstance(payload, dict):
        return {}
    rows = payload.get("recent_en_metrics")
    if not isinstance(rows, list) or not rows:
        return {}

    tag_counts: Counter[str] = Counter()
    wrong_words: list[str] = []
    red_words: list[str] = []
    seen_wrong: set[str] = set()
    seen_red: set[str] = set()
    for row in rows:
        metrics = row.get("metrics") if isinstance(row, dict) else None
        if not isinstance(metrics, dict):
            continue
        for sec_key in ("reading", "listening"):
            sec = metrics.get(sec_key)
            if isinstance(sec, dict):
                for tag in sec.get("wrong_tags") or []:
                    t = str(tag or "").strip()
                    if t:
                        tag_counts[t] += 1
        cw = metrics.get("cw")
        if isinstance(cw, dict):
            for w in cw.get("wrong_words") or []:
                word = str(w or "").strip().lower()
                if word and word not in seen_wrong:
                    seen_wrong.add(word)
                    wrong_words.append(word)
        sp = metrics.get("speaking")
        if isinstance(sp, dict):
            for w in sp.get("red_words") or []:
                word = str(w or "").strip().lower()
                if word and word not in seen_red:
                    seen_red.add(word)
                    red_words.append(word)

    weak_tags = [tag for tag, cnt in tag_counts.most_common(5) if cnt >= 2]
    if not weak_tags and not wrong_words and not red_words:
        return {}
    return {
        "wrong_tags": weak_tags,
        "wrong_words": wrong_words[-10:],
        "red_words": red_words[-10:],
    }
