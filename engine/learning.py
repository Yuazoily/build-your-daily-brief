from __future__ import annotations

import logging
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from .config import BriefConfig
from .feed_utils import atom_link, child_text, local_name, parse_published
from .news import one_sentence_summary
from .util import canonicalize_url, stable_key, strip_html, to_utc_iso, truncate

LOGGER = logging.getLogger(__name__)
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_ITEM_TAGS = frozenset({"item", "entry"})


def _fetch_options_for_source(source: dict[str, Any], timeout: int, kind: str) -> list[dict[str, Any]]:
    url = str(source.get("url") or "").strip()
    if not url:
        return []
    req = urllib.request.Request(
        url,
        headers={"User-Agent": DEFAULT_UA, "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = resp.read()
        root = ET.fromstring(payload)
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, ET.ParseError) as exc:
        if isinstance(exc, urllib.error.HTTPError):
            exc.close()
        LOGGER.warning("Learning feed failed (%s): %s", source.get("name"), exc)
        return []

    out: list[dict[str, Any]] = []
    skip_shorts = bool(source.get("skip_shorts", False))
    for node in root.iter():
        if local_name(node.tag) not in _ITEM_TAGS:
            continue
        title = strip_html(child_text(node, ("title",)))
        link = child_text(node, ("link",)).strip() or child_text(node, ("guid",)).strip() or atom_link(node)
        if not title or not link:
            continue
        if skip_shorts and "/shorts/" in link.lower():
            continue
        summary = one_sentence_summary(title, child_text(node, ("description", "summary", "content")), 180)
        published = parse_published(child_text(node, ("pubdate", "published", "updated")))
        out.append(
            {
                "url_key": stable_key(canonicalize_url(link) or link),
                "kind": kind,
                "title": truncate(title, 180),
                "source": str(source.get("name") or "Learning Source"),
                "level": str(source.get("level") or "B2"),
                "minutes": int(source.get("minutes") or 5),
                "url": canonicalize_url(link) or link,
                "media_type": str(source.get("media_type") or ("video" if kind == "listening" else "article")),
                "summary": summary,
                "published_at": to_utc_iso(published),
            }
        )
        if len(out) >= 3:
            break
    return out


def fetch_extensive_options(config: BriefConfig) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Fetch curated extensive listening & reading cards for the English track."""
    if not config.english.enabled:
        return [], []
    timeout = config.network.request_timeout_seconds
    listening_opts: list[dict[str, Any]] = []
    reading_opts: list[dict[str, Any]] = []

    jobs: list[tuple[str, dict[str, Any]]] = [
        ("listening", s) for s in config.english.listening_sources[:6]
    ] + [
        ("reading", s) for s in config.english.reading_sources[:6]
    ]
    if not jobs:
        return [], []

    with ThreadPoolExecutor(max_workers=min(6, len(jobs))) as executor:
        futs = {executor.submit(_fetch_options_for_source, src, timeout, kind): kind for kind, src in jobs}
        for fut in as_completed(futs):
            kind = futs[fut]
            try:
                items = fut.result()
                if items:
                    if kind == "listening":
                        listening_opts.append(items[0])
                    else:
                        reading_opts.append(items[0])
            except Exception:
                pass
    return listening_opts[:4], reading_opts[:4]
