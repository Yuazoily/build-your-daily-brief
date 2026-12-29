from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime, timezone
from html import unescape
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


TRACKING_QUERY_KEYS = frozenset({
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "ref",
    "source",
})

_WHITESPACE_RE = re.compile(r"\s+")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_TRAILING_SLASH_RE = re.compile(r"/+$")
_NON_WORD_CJK_RE = re.compile(r"[^\w\u4e00-\u9fff]+")
_HN_BOILERPLATE_RE = re.compile(
    r"(?is)Article\s+URL:\s*https?://\S+"
    r"(?:\s+Comments\s+URL:\s*https?://\S+)?"
    r"(?:\s+Points:\s*\d+(?:\s+#\s*Comments:\s*\d+)?)?"
)
_JOURNAL_DOI_PREFIX_RE = re.compile(
    r"(?i)^(?:Nature,\s*Published\s+online:[^;]+;\s*doi:\S+\s*|doi:\s*10\.\S+\s*)"
)


def clean_rss_summary(value: str | None) -> str:
    """Strip RSS aggregator boilerplate (Hacker News links/points, journal DOI prefixes)."""
    text = _WHITESPACE_RE.sub(" ", value or "").strip()
    if not text:
        return ""
    if "Article URL:" in text and ("Comments URL:" in text or "Points:" in text):
        text = _HN_BOILERPLATE_RE.sub("", text).strip()
    text = _JOURNAL_DOI_PREFIX_RE.sub("", text).strip()
    return _WHITESPACE_RE.sub(" ", text).strip()


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ignored_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style"}:
            self._ignored_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style"} and self._ignored_depth:
            self._ignored_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._ignored_depth:
            self.parts.append(data)


def strip_html(value: str | None) -> str:
    if not value:
        return ""
    if "<" not in value and "&" not in value:
        return _WHITESPACE_RE.sub(" ", value).strip()
    parser = _TextExtractor()
    try:
        parser.feed(value)
        text = " ".join(parser.parts)
    except Exception:
        text = _HTML_TAG_RE.sub(" ", value)
    text = unescape(text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def truncate(value: str, limit: int) -> str:
    text = _WHITESPACE_RE.sub(" ", value).strip()
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


def canonicalize_url(value: str | None) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
    except ValueError:
        return raw

    if (
        parts.netloc.lower().endswith("bing.com")
        and parts.path.lower().endswith("apiclick.aspx")
    ):
        direct_url = next(
            (
                val
                for key, val in parse_qsl(parts.query, keep_blank_values=True)
                if key.lower() == "url" and val
            ),
            "",
        )
        if direct_url:
            try:
                parts = urlsplit(direct_url)
            except ValueError:
                return raw

    query = [
        (key, val)
        for key, val in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_")
        and key.lower() not in TRACKING_QUERY_KEYS
    ]
    path = _TRAILING_SLASH_RE.sub("", parts.path) or "/"
    return urlunsplit(
        (
            parts.scheme.lower(),
            parts.netloc.lower(),
            path,
            urlencode(sorted(query)),
            "",
        )
    )


def normalize_title(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value or "").casefold()
    return _NON_WORD_CJK_RE.sub("", normalized)


def stable_key(*values: str) -> str:
    payload = "\x1f".join(value for value in values if value)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_utc_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)
