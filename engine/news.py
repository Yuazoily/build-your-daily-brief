from __future__ import annotations

import json
import logging
import re
from collections import defaultdict
from typing import Any, Sequence

from .config import BriefConfig, NewsCategoryConfig
from .llm import call_llm_json
from .util import clean_rss_summary, strip_html

LOGGER = logging.getLogger(__name__)

_WHITESPACE_RE = re.compile(r"\s+")
_SENT_END_RE = re.compile(r"[。！？]|[.!?](?:\s+|$)")
_EN_TOKEN_RE = re.compile(r"[a-z0-9]+")
_SUMMARY_ABBREVS = (
    "U.S.", "U.K.", "E.U.", "Mr.", "Ms.", "Dr.", "Prof.", "Sen.", "Rep.",
    "Gov.", "St.", "No.", "Jr.", "Sr.", "Inc.", "Corp.", "Ltd.", "vs.",
    "Jan.", "Feb.", "Mar.", "Apr.", "Aug.", "Sept.", "Sep.", "Oct.", "Nov.",
    "Dec.", "a.m.", "p.m.",
)
_TITLE_STOPWORDS = frozenset({
    "a", "an", "the", "in", "on", "at", "to", "for", "of", "and", "or",
    "as", "by", "with", "from", "is", "are", "was", "were", "be", "been",
    "its", "it", "that", "this", "after", "before", "over", "under", "into",
    "amid", "says", "say", "report", "reports", "why", "how", "what", "who",
    "when", "new", "more", "most", "up", "down", "out", "will", "may", "can",
    "could", "would", "should", "about", "than", "has", "have", "had",
})


def one_sentence_summary(
    title: str,
    summary: str,
    max_chars: int = 180,
    *,
    fallback_to_title: bool = True,
) -> str:
    cleaned = clean_rss_summary(strip_html(summary))
    candidate = _WHITESPACE_RE.sub(" ", cleaned or (strip_html(title) if fallback_to_title else "")).strip()
    if not candidate:
        return ""
    first_sentence = candidate
    for match in _SENT_END_RE.finditer(candidate):
        seg = candidate[: match.end()].strip()
        if match.group(0).startswith((".", "!", "?")) and seg.endswith(_SUMMARY_ABBREVS):
            continue
        first_sentence = seg
        break
    if len(first_sentence) <= max_chars:
        return first_sentence
    shortened = first_sentence[:max_chars].rstrip()
    cut_at = max(
        shortened.rfind(" "),
        shortened.rfind("，"),
        shortened.rfind("、"),
        shortened.rfind("；"),
        shortened.rfind(","),
        shortened.rfind(";"),
    )
    if cut_at >= max_chars // 2:
        shortened = shortened[:cut_at]
    return shortened.rstrip(" ,，;；") + "…"


def _title_content_tokens(title: str) -> set[str]:
    return {
        tok
        for tok in _EN_TOKEN_RE.findall((title or "").lower())
        if len(tok) >= 2 and not tok.isdigit() and tok not in _TITLE_STOPWORDS
    }


def _titles_match_tokens(tokens_a: set[str], tokens_b: set[str]) -> bool:
    if not tokens_a or not tokens_b:
        return False
    shared = len(tokens_a & tokens_b)
    if shared >= 3:
        return True
    union = len(tokens_a) + len(tokens_b) - shared
    return union > 0 and (shared / union) >= 0.45


def dedupe_articles_by_category(
    articles: list[dict[str, Any]],
    max_per_category: int,
    max_per_source: int = 2,
    *,
    category_order: Sequence[str] = (),
) -> list[dict[str, Any]]:
    """Globally deduplicate same-event stories across ALL categories while honoring per-category/source caps."""
    unique_events: list[tuple[dict[str, Any], set[str], str, int]] = []
    token_to_events: dict[str, list[int]] = defaultdict(list)

    for cand in articles:
        cand_tokens = _title_content_tokens(str(cand.get("title", "")))
        cand_pub = str(cand.get("published_at") or "")
        cand_len = len(str(cand.get("summary", "") or ""))
        matched_idx: int | None = None
        cand_idxs: set[int] = set()
        for tok in cand_tokens:
            if tok in token_to_events:
                cand_idxs.update(token_to_events[tok])
        for idx in sorted(cand_idxs):
            if _titles_match_tokens(cand_tokens, unique_events[idx][1]):
                matched_idx = idx
                break
        if matched_idx is None:
            new_idx = len(unique_events)
            unique_events.append((cand, cand_tokens, cand_pub, cand_len))
            for tok in cand_tokens:
                token_to_events[tok].append(new_idx)
        else:
            kept_item, kept_tokens, kept_pub, kept_len = unique_events[matched_idx]
            if cand_pub >= kept_pub and cand_len > kept_len + 20:
                updated = dict(cand)
                updated["category"] = kept_item.get("category", cand.get("category"))
                unique_events[matched_idx] = (updated, cand_tokens, cand_pub, cand_len)
                for tok in cand_tokens - kept_tokens:
                    token_to_events[tok].append(matched_idx)

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item, _, _, _ in unique_events:
        grouped[str(item.get("category") or "")].append(item)

    ordered_cats = (
        [c for c in category_order if c in grouped] + [c for c in grouped if c not in category_order]
        if category_order
        else list(grouped.keys())
    )
    result: list[dict[str, Any]] = []
    for cat in ordered_cats:
        picked: list[dict[str, Any]] = []
        deferred: list[dict[str, Any]] = []
        src_counts: dict[str, int] = defaultdict(int)
        for item in grouped[cat]:
            src = str(item.get("source", "")).strip() or "unknown"
            if src_counts[src] < max_per_source:
                if len(picked) < max_per_category:
                    picked.append(item)
                    src_counts[src] += 1
            else:
                deferred.append(item)
        for item in deferred:
            if len(picked) >= max_per_category:
                break
            picked.append(item)
        result.extend(picked)
    return result


def cap_articles_per_category(articles: list[dict[str, Any]], max_per_category: int) -> list[dict[str, Any]]:
    counts: dict[str, int] = defaultdict(int)
    capped: list[dict[str, Any]] = []
    for item in articles:
        cat = str(item.get("category") or "")
        if counts[cat] < max_per_category:
            capped.append(item)
            counts[cat] += 1
    return capped


def _normalize_for_output(article: dict[str, Any], idx: int) -> dict[str, Any]:
    title = str(article.get("title") or "").strip()
    summary = one_sentence_summary(title, str(article.get("summary") or ""), 200)
    t_title = str(article.get("translated_title") or "").strip()
    t_summary = str(article.get("translated_summary") or "").strip()
    terms_raw = article.get("key_terms") or []
    terms = [str(t).strip() for t in terms_raw if str(t).strip()][:3]
    return {
        "id": int(article.get("id") or idx + 1),
        "url_key": str(article.get("url_key") or f"art-{idx + 1}"),
        "title_key": str(article.get("title_key") or ""),
        "category": str(article.get("category") or ""),
        "source": str(article.get("source") or ""),
        "url": str(article.get("url") or ""),
        "published_at": str(article.get("published_at") or ""),
        "title": title,
        "original_title": title,
        "display_title": t_title or title,
        "translated_title": t_title,
        "summary": summary,
        "original_summary": summary,
        "display_summary": t_summary or summary,
        "translated_summary": t_summary,
        "why_it_matters": str(article.get("why_it_matters") or "").strip(),
        "key_terms": terms,
    }


def _build_curation_prompt(
    articles: list[dict[str, Any]],
    categories: Sequence[NewsCategoryConfig],
    max_per_category: int,
) -> str:
    cat_lines = "\n".join(f'- "{c.id}": {c.label} ({c.label_en})' for c in categories)
    items_payload = [
        {
            "id": str(i),
            "category": str(a.get("category", "")),
            "source": str(a.get("source", "")),
            "title": str(a.get("title", "")),
            "summary": one_sentence_summary(str(a.get("title", "")), str(a.get("summary", "")), 240),
        }
        for i, a in enumerate(articles)
    ]
    return (
        "You are a bilingual international briefing editor for inquisitive language learners.\n"
        "Review the candidate articles below and return ONLY a single valid JSON object with:\n"
        '- "takeaways": exactly 3 concise Simplified Chinese bullet sentences summarizing the biggest cross-category signals today.\n'
        '- "selected": array of curated articles, each with:\n'
        '    - "id": exact string id from input\n'
        '    - "category": one of the allowed category IDs below (keep original unless clearly misfiled)\n'
        '    - "translated_title": crisp Simplified Chinese title\n'
        '    - "translated_summary": 1 concise Simplified Chinese sentence (<= 90 chars)\n'
        '    - "why_it_matters": 1 short Chinese line explaining why this matters\n'
        '    - "key_terms": array of 1-2 bilingual glossary strings like "term · 中文解释"\n\n'
        f"Rules:\n"
        f"1. Keep up to {max_per_category} best, non-duplicate stories per category.\n"
        "2. Drop duplicate events, promotional spam, or thin gossip.\n"
        "3. Output ONLY valid JSON.\n\n"
        f"Allowed category IDs:\n{cat_lines}\n\n"
        f"Candidates:\n{json.dumps(items_payload, ensure_ascii=False)}"
    )


def curate_and_translate_news(
    config: BriefConfig,
    raw_articles: list[dict[str, Any]],
    *,
    _llm_caller=None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Dedupe, optionally curate/translate via universal LLM, and normalize news items for dynamic categories."""
    categories = config.news.categories
    valid_cat_ids = {c.id for c in categories}
    cat_order = [c.id for c in categories]
    max_per_cat = int(config.news.max_items_per_category)

    deduped = dedupe_articles_by_category(
        raw_articles,
        max_per_category=max(max_per_cat + 2, 7),
        category_order=cat_order,
    )
    if not deduped:
        return [], []

    caller = _llm_caller or call_llm_json
    prompt = _build_curation_prompt(deduped, categories, max_per_cat)
    schema = {
        "type": "OBJECT",
        "properties": {
            "takeaways": {"type": "ARRAY", "items": {"type": "STRING"}},
            "selected": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "id": {"type": "STRING"},
                        "category": {"type": "STRING"},
                        "translated_title": {"type": "STRING"},
                        "translated_summary": {"type": "STRING"},
                        "why_it_matters": {"type": "STRING"},
                        "key_terms": {"type": "ARRAY", "items": {"type": "STRING"}},
                    },
                    "required": ["id", "category", "translated_title", "translated_summary"],
                },
            },
        },
        "required": ["takeaways", "selected"],
    }

    parsed, model_used = caller(config.llm, prompt, temperature=0.3, response_schema=schema)
    takeaways: list[str] = []
    curated: list[dict[str, Any]] = []

    if isinstance(parsed, dict):
        raw_tw = parsed.get("takeaways") or []
        takeaways = [str(t).strip() for t in raw_tw if str(t).strip()][:3]
        raw_sel = parsed.get("selected") or []
        seen_ids: set[int] = set()
        for entry in raw_sel:
            if not isinstance(entry, dict):
                continue
            try:
                idx = int(str(entry.get("id", "")).strip())
            except ValueError:
                continue
            if idx < 0 or idx >= len(deduped) or idx in seen_ids:
                continue
            seen_ids.add(idx)
            merged = dict(deduped[idx])
            cand_cat = str(entry.get("category") or "").strip()
            if cand_cat in valid_cat_ids:
                merged["category"] = cand_cat
            t_title = str(entry.get("translated_title") or "").strip()
            t_summary = str(entry.get("translated_summary") or "").strip()
            if t_title:
                merged["translated_title"] = t_title
            if t_summary:
                merged["translated_summary"] = t_summary
            why = str(entry.get("why_it_matters") or "").strip()
            if why:
                merged["why_it_matters"] = why
            terms = entry.get("key_terms") or []
            if isinstance(terms, list):
                merged["key_terms"] = [str(t).strip() for t in terms if str(t).strip()][:3]
            if model_used:
                merged["translation_provider"] = model_used
            curated.append(merged)

    if not curated:
        curated = dedupe_articles_by_category(deduped, max_per_cat, category_order=cat_order)
    else:
        curated = cap_articles_per_category(curated, max_per_cat)
        # Re-order by configured category order
        rank = {cid: i for i, cid in enumerate(cat_order)}
        curated.sort(key=lambda item: rank.get(str(item.get("category")), 999))

    if not takeaways:
        takeaways = [
            f"今日共收录 {len(curated)} 篇跨源去重双语精选，涵盖 {len(categories)} 个自定义板块。"
        ]

    normalized = [_normalize_for_output(item, i) for i, item in enumerate(curated)]
    return normalized, takeaways
