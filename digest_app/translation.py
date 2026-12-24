from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from html import unescape
from typing import TYPE_CHECKING, Any

from .llm_client import call_gemini_with_fallback
from .storage import Storage
from .util import clean_rss_summary, strip_html

if TYPE_CHECKING:
    from .config import AppConfig


LOGGER = logging.getLogger(__name__)


class TranslationError(RuntimeError):
    pass


_WHITESPACE_RE = re.compile(r"\s+")
_SENT_END_RE = re.compile(r"[。！？]|[.!?](?:\s+|$)")
_EN_TOKEN_RE = re.compile(r"[a-z0-9]+")
_SUMMARY_ABBREVS = (
    "U.S.",
    "U.K.",
    "E.U.",
    "Mr.",
    "Ms.",
    "Dr.",
    "Prof.",
    "Sen.",
    "Rep.",
    "Gov.",
    "St.",
    "No.",
    "Jr.",
    "Sr.",
    "Inc.",
    "Corp.",
    "Ltd.",
    "vs.",
    "Jan.",
    "Feb.",
    "Mar.",
    "Apr.",
    "Aug.",
    "Sept.",
    "Sep.",
    "Oct.",
    "Nov.",
    "Dec.",
    "a.m.",
    "p.m.",
)
_VALID_NEWS_CATEGORIES = frozenset({"AI与工程", "全球与经济", "科学前沿", "日本动态"})


def contains_japanese(value: str) -> bool:
    text = value or ""
    hiragana = 0
    katakana = 0
    han = 0
    latin = 0
    for ch in text:
        if "\u3040" <= ch <= "\u309f":
            hiragana += 1
        elif "\u30a0" <= ch <= "\u30ff":
            katakana += 1
        elif "\u4e00" <= ch <= "\u9fff":
            han += 1
        elif ("A" <= ch <= "Z") or ("a" <= ch <= "z"):
            latin += 1
    kana = hiragana + katakana
    total = han + kana + latin
    return kana >= 2 or (hiragana >= 1 and total > 0 and (kana / total) >= 0.12)


def contains_chinese(value: str) -> bool:
    text = value or ""
    if contains_japanese(text):
        return False
    han_count = 0
    kana_count = 0
    latin_count = 0
    for ch in text:
        if "\u4e00" <= ch <= "\u9fff":
            han_count += 1
        elif "\u3040" <= ch <= "\u30ff":
            kana_count += 1
        elif ("A" <= ch <= "Z") or ("a" <= ch <= "z"):
            latin_count += 1
    total = han_count + kana_count + latin_count
    return han_count >= 2 and total > 0 and han_count / total >= 0.35


def one_sentence_summary(
    title: str,
    summary: str,
    max_chars: int,
    *,
    fallback_to_title: bool = True,
) -> str:
    cleaned_summary = clean_rss_summary(strip_html(summary))
    candidate = cleaned_summary or (strip_html(title) if fallback_to_title else "")
    candidate = _WHITESPACE_RE.sub(" ", candidate).strip()
    if not candidate:
        return ""

    first_sentence = candidate
    for match in _SENT_END_RE.finditer(candidate):
        segment = candidate[: match.end()].strip()
        if match.group(0).startswith((".", "!", "?")) and segment.endswith(
            _SUMMARY_ABBREVS
        ):
            continue
        first_sentence = segment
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


class Translator:
    def __init__(self, timeout_seconds: int, user_agent: str) -> None:
        self.timeout_seconds = timeout_seconds
        self.user_agent = user_agent
        self.provider_failures: dict[str, int] = {}
        self.disabled_providers: set[str] = set()

    def translate(self, text: str) -> tuple[str, str]:
        source = _WHITESPACE_RE.sub(" ", text or "").strip()
        if not source:
            raise TranslationError("No text to translate.")
        source = source[:3500]

        is_ci = os.environ.get("GITHUB_ACTIONS", "").strip().lower() == "true"
        if is_ci:
            req_timeout = max(1, min(8, int(self.timeout_seconds)))
            providers = (("mymemory", self._translate_mymemory),)
        else:
            req_timeout = max(1, min(6, int(self.timeout_seconds)))
            providers = (
                ("tencent", self._translate_tencent),
                ("youdao", self._translate_youdao),
                ("mymemory", self._translate_mymemory),
            )

        errors: list[str] = []
        for provider, translator in providers:
            if provider in self.disabled_providers:
                continue
            try:
                translated = translator(source, req_timeout)
                if translated:
                    self.provider_failures[provider] = 0
                    return translated, provider
            except Exception as exc:
                failures = self.provider_failures.get(provider, 0) + 1
                self.provider_failures[provider] = failures
                if failures >= 1:
                    self.disabled_providers.add(provider)
                errors.append(f"{provider}: {type(exc).__name__}: {exc}")
                LOGGER.warning("Translation provider failed (circuit opened): %s", errors[-1])
        raise TranslationError("; ".join(errors) or "Translation failed.")

    def _translate_tencent(self, source: str, timeout: int | None = None) -> str:
        payload = json.dumps(
            {
                "header": {
                    "fn": "auto_translation",
                    "client_key": "browser-chrome-110.0.0",
                },
                "type": "plain",
                "model_category": "normal",
                "source": {
                    "lang": "en",
                    "text_list": [source],
                },
                "target": {"lang": "zh"},
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            "https://transmart.qq.com/api/imt",
            data=payload,
            headers={
                "User-Agent": self.user_agent,
                "Content-Type": "application/json",
            },
        )
        req_timeout = timeout if timeout is not None else self.timeout_seconds
        with urllib.request.urlopen(request, timeout=req_timeout) as response:
            result = json.loads(response.read().decode("utf-8"))

        header = result.get("header") or {}
        if header.get("ret_code") != "succ":
            raise TranslationError("Tencent returned an error.")
        translations = result.get("auto_translation") or []
        translated = (
            str(translations[0]).strip()
            if isinstance(translations, list) and translations
            else ""
        )
        if not translated:
            raise TranslationError("Tencent returned an empty translation.")
        return unescape(translated)

    def _translate_youdao(self, source: str, timeout: int | None = None) -> str:
        query = urllib.parse.urlencode(
            {
                "q": source,
                "from": "en",
                "to": "zh-CHS",
            }
        )
        url = "https://aidemo.youdao.com/trans?" + query
        request = urllib.request.Request(
            url,
            headers={"User-Agent": self.user_agent},
        )
        req_timeout = timeout if timeout is not None else self.timeout_seconds
        with urllib.request.urlopen(request, timeout=req_timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))

        if str(payload.get("errorCode")) != "0":
            raise TranslationError("Youdao returned an error.")
        translations = payload.get("translation") or []
        translated = (
            str(translations[0]).strip()
            if isinstance(translations, list) and translations
            else ""
        )
        if not translated:
            raise TranslationError("Youdao returned an empty translation.")
        return unescape(translated)

    def _translate_mymemory(self, source: str, timeout: int | None = None) -> str:
        query = urllib.parse.urlencode(
            {
                "q": source,
                "langpair": "en|zh-CN",
            }
        )
        url = "https://api.mymemory.translated.net/get?" + query
        request = urllib.request.Request(
            url,
            headers={"User-Agent": self.user_agent},
        )
        req_timeout = timeout if timeout is not None else self.timeout_seconds
        with urllib.request.urlopen(request, timeout=req_timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))

        translated = str(
            (payload.get("responseData") or {}).get("translatedText", "")
        ).strip()
        translated = unescape(translated)
        if not translated or "MYMEMORY WARNING" in translated.upper():
            raise TranslationError("MyMemory returned no usable translation.")
        return translated


def _split_translation(translated: str) -> tuple[str, str]:
    if "|||" in translated:
        title, summary = translated.split("|||", 1)
        return title.strip(), summary.strip()
    lines = [line.strip() for line in translated.splitlines() if line.strip()]
    if len(lines) >= 2:
        return lines[0], " ".join(lines[1:])
    return "", translated.strip()


_TITLE_STOPWORDS = frozenset({
    "a", "an", "the", "in", "on", "at", "to", "for", "of", "and", "or",
    "as", "by", "with", "from", "is", "are", "was", "were", "be", "been",
    "its", "it", "that", "this", "after", "before", "over", "under", "into",
    "amid", "says", "say", "report", "reports", "why", "how", "what", "who",
    "when", "new", "more", "most", "up", "down", "out", "will", "may", "can",
    "could", "would", "should", "about", "than", "has", "have", "had",
})


def _title_content_tokens(title: str) -> set[str]:
    return {
        tok
        for tok in _EN_TOKEN_RE.findall((title or "").lower())
        if len(tok) >= 2 and not tok.isdigit() and tok not in _TITLE_STOPWORDS
    }


def _titles_match_tokens(tokens_a: set[str], tokens_b: set[str]) -> bool:
    if not tokens_a or not tokens_b:
        return False
    shared_len = len(tokens_a & tokens_b)
    if shared_len >= 3:
        return True
    union_len = len(tokens_a) + len(tokens_b) - shared_len
    return union_len > 0 and (shared_len / union_len) >= 0.45


def dedupe_articles_by_category(
    articles: list[dict[str, Any]],
    max_per_category: int,
    max_per_source: int = 2,
) -> list[dict[str, Any]]:
    """Globally deduplicate same-event stories across ALL categories while honoring per-category & per-source caps."""
    # Pass 1: Global cross-category event deduplication (first category in priority order wins, or keep richer newer copy).
    unique_events: list[tuple[dict[str, Any], set[str], str, int]] = []
    token_to_events: dict[str, list[int]] = defaultdict(list)
    for cand in articles:
        cand_tokens = _title_content_tokens(str(cand.get("title", "")))
        cand_pub = str(cand.get("published_at") or "")
        cand_summary_len = len(str(cand.get("summary", "") or ""))
        candidate_idxs: set[int] = set()
        for tok in cand_tokens:
            idxs = token_to_events.get(tok)
            if idxs:
                candidate_idxs.update(idxs)
        matched_idx: int | None = None
        for idx in sorted(candidate_idxs):
            if _titles_match_tokens(cand_tokens, unique_events[idx][1]):
                matched_idx = idx
                break
        if matched_idx is None:
            new_idx = len(unique_events)
            unique_events.append((cand, cand_tokens, cand_pub, cand_summary_len))
            for tok in cand_tokens:
                token_to_events[tok].append(new_idx)
        else:
            kept_item, kept_tokens, kept_pub, kept_len = unique_events[matched_idx]
            if cand_pub >= kept_pub and cand_summary_len > kept_len + 20:
                updated_cand = dict(cand)
                # Preserve higher-priority category if the duplicate appeared across categories.
                updated_cand["category"] = kept_item.get("category", cand.get("category"))
                unique_events[matched_idx] = (
                    updated_cand,
                    cand_tokens,
                    cand_pub,
                    cand_summary_len,
                )
                for tok in cand_tokens - kept_tokens:
                    token_to_events[tok].append(matched_idx)

    # Pass 2: Group globally unique events by category and enforce per-category + per-source caps.
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item, _, _, _ in unique_events:
        grouped[str(item.get("category", "全球与经济"))].append(item)

    result: list[dict[str, Any]] = []
    for category_items in grouped.values():
        picked: list[dict[str, Any]] = []
        deferred: list[dict[str, Any]] = []
        source_counts: dict[str, int] = defaultdict(int)
        for item in category_items:
            src = str(item.get("source", "")).strip() or "unknown"
            if source_counts[src] < max_per_source:
                if len(picked) < max_per_category:
                    picked.append(item)
                    source_counts[src] += 1
            else:
                deferred.append(item)
        for item in deferred:
            if len(picked) >= max_per_category:
                break
            picked.append(item)
        result.extend(picked)
    return result


def cap_articles_per_category(
    articles: list[dict[str, Any]],
    max_per_category: int,
) -> list[dict[str, Any]]:
    counts: dict[str, int] = defaultdict(int)
    capped: list[dict[str, Any]] = []
    for item in articles:
        cat = str(item.get("category", "全球与经济"))
        if counts[cat] < max_per_category:
            capped.append(item)
            counts[cat] += 1
    return capped


_NEWS_CURATION_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "takeaways": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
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
                    "key_terms": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                    },
                },
                "required": [
                    "id",
                    "translated_title",
                    "translated_summary",
                    "why_it_matters",
                ],
            },
        },
    },
    "required": ["takeaways", "selected"],
}


def _cap_curation_candidates(
    articles: list[dict[str, Any]],
    *,
    per_category_cap: int = 10,
    total_cap: int = 40,
) -> list[dict[str, Any]]:
    counts: dict[str, int] = defaultdict(int)
    capped: list[dict[str, Any]] = []
    for article in articles:
        cat = str(article.get("category", "全球与经济"))
        if counts[cat] >= per_category_cap:
            continue
        capped.append(article)
        counts[cat] += 1
        if len(capped) >= total_cap:
            break
    return capped


def curate_and_translate_articles_with_gemini(
    articles: list[dict[str, Any]],
    config: AppConfig,
    storage: Storage,
    max_per_category: int,
    max_summary_chars: int,
    translator: Translator | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]] | None:
    if not articles:
        return [], {"candidates": 0, "curated": 0, "gemini_translated": 0, "takeaways": []}
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    deepseek_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not api_key and not deepseek_key:
        return None

    capped_articles = _cap_curation_candidates(articles, per_category_cap=10, total_cap=40)
    by_cid: dict[str, dict[str, Any]] = {}
    summaries_by_cid: dict[str, str] = {}
    payload_items: list[dict[str, Any]] = []
    for idx, article in enumerate(capped_articles):
        cid = str(article.get("id") if article.get("id") is not None else f"idx_{idx}")
        by_cid[cid] = article
        source_title = str(article.get("title", "")).strip()
        source_summary = one_sentence_summary(
            source_title,
            str(article.get("summary", "")),
            max_summary_chars,
            fallback_to_title=False,
        )
        summaries_by_cid[cid] = source_summary
        payload_items.append(
            {
                "id": cid,
                "category": str(article.get("category", "全球与经济")),
                "source": str(article.get("source", "")),
                "lang": "ja" if contains_japanese(source_title) else "en",
                "title": source_title,
                "summary": source_summary,
            }
        )

    prompt = (
        "You are a bilingual international briefing editor for an inquisitive learner broadening their global, technical, and Asia-Pacific perspective.\n"
        f"Below is a JSON list of candidate news articles across 4 categories (AI与工程, 全球与经济, 科学前沿, 日本动态). Items carry lang='en' or 'ja'.\n"
        "Tasks:\n"
        "1. Deduplicate semantic duplicates reporting the SAME story across ALL 4 categories — keep ONLY the single most informative article globally.\n"
        "2. Prioritize AI engineering, semiconductors/compute, systems/security, university/lab science, macroeconomics/policy, and Japan tech/society/policy. DROP natural disasters, celebrity/divorce gossip, sports, and routine local crime.\n"
        "3. Re-assign each selected article to its single best-fit \"category\" among [\"AI与工程\", \"全球与经济\", \"科学前沿\", \"日本动态\"] (e.g., move AI regulation/model stories out of 全球与经济 into AI与工程; move Japan/Asia tech stories into 日本动态).\n"
        f"4. Keep at most {max_per_category} distinct-topic articles per category and at most 2 articles from the same source within a category, ordered STRICTLY by importance/impact descending (index 0 MUST be the true lead story). In 日本动态, include at least 1–2 native Japanese articles (lang='ja', e.g., ITmedia AI+ / CNET Japan) whenever available among candidates.\n"
        "5. Output a top-level \"takeaways\" array with EXACTLY 3 concise Chinese bullet sentences synthesizing today's 3 most important cross-category developments (30-second quick scan).\n"
        "6. For each selected article, output:\n"
        "   - \"category\": best-fit category name from the 4 allowed labels\n"
        "   - \"translated_title\": natural, accurate Chinese headline (keep standard tech acronyms/brands verbatim like AI, LLM, GPU, Rust, TSMC, OpenAI, GitHub; avoid stiff translationese)\n"
        "   - \"translated_summary\": fluent 1–2 sentence Chinese summary (if candidate summary is empty, write 1 concise sentence strictly grounded in the title without fabricating facts)\n"
        "   - \"why_it_matters\": 1 concrete plain-Chinese sentence explaining background context, technical/macro significance, or why a learner interested in technology and Asia-Pacific trends should care (NO empty filler like '值得关注' or '具有重要意义')\n"
        "   - \"key_terms\": optional array of 1–2 useful domain terms with brief Chinese gloss (use Japanese terms for lang='ja' items, e.g. \"半導体製造 · 半导体制造\"; English terms for lang='en' items, e.g. \"inference cost · 推理成本\")\n\n"
        'Return a single JSON object: {"takeaways": ["...", "...", "..."], "selected": [{"id": "<exact id>", "category": "...", "translated_title": "...", "translated_summary": "...", "why_it_matters": "...", "key_terms": ["..."]}]}.\n\n'
        f"Candidates:\n{json.dumps(payload_items, ensure_ascii=False)}"
    )

    raw_resp, used_model = call_gemini_with_fallback(
        config,
        api_key,
        prompt,
        temperature=0.2,
        response_schema=_NEWS_CURATION_SCHEMA,
    )
    if not isinstance(raw_resp, dict) or not isinstance(raw_resp.get("selected"), list):
        return None

    raw_takeaways = raw_resp.get("takeaways")
    takeaways: list[str] = []
    if isinstance(raw_takeaways, list):
        for t in raw_takeaways:
            txt = str(t or "").strip()
            if txt:
                takeaways.append(txt[:160])
            if len(takeaways) >= 3:
                break

    curated: list[dict[str, Any]] = []
    deferred_by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    pending_updates: list[tuple[int, str, str, str]] = []
    seen_cids: set[str] = set()
    cat_counts: dict[str, int] = defaultdict(int)
    source_counts: dict[tuple[str, str], int] = defaultdict(int)
    gemini_translated = 0
    provider_label = f"gemini:{used_model}" if used_model else "gemini"

    def _build_curated_item(entry: dict[str, Any], article: dict[str, Any], cat: str) -> dict[str, Any]:
        nonlocal gemini_translated
        item = dict(article)
        item["category"] = cat
        cid = str(entry.get("id", "")).strip()
        source_title = str(article.get("title", "")).strip()
        source_summary = summaries_by_cid[cid]

        tr_title = str(entry.get("translated_title", "")).strip()
        tr_summary = str(entry.get("translated_summary", "")).strip()
        why_it_matters = str(entry.get("why_it_matters", "")).strip()[:220]
        raw_terms = entry.get("key_terms")
        key_terms: list[str] = []
        if isinstance(raw_terms, list):
            for kt in raw_terms:
                kt_str = str(kt or "").strip()
                if kt_str:
                    key_terms.append(kt_str[:64])
                if len(key_terms) >= 2:
                    break

        if not tr_title and source_title and not contains_chinese(source_title):
            tr_title = str(article.get("translated_title", "")).strip()
        if not tr_summary and source_summary and not contains_chinese(source_summary):
            tr_summary = str(article.get("translated_summary", "")).strip()

        used_provider = ""
        if (tr_title and contains_chinese(tr_title)) or (tr_summary and contains_chinese(tr_summary)):
            used_provider = provider_label
            gemini_translated += 1

        if translator is not None:
            if source_title and not contains_chinese(source_title) and not contains_chinese(tr_title):
                try:
                    tr_title, used_provider = translator.translate(source_title)
                except Exception:
                    pass
            if source_summary and not contains_chinese(source_summary) and not contains_chinese(tr_summary):
                try:
                    tr_summary, used_provider = translator.translate(source_summary)
                except Exception:
                    pass

        if used_provider and article.get("id") is not None and (tr_title or tr_summary):
            pending_updates.append(
                (int(article["id"]), tr_title, tr_summary, used_provider)
            )

        item["summary"] = source_summary
        item["display_title"] = tr_title or source_title
        item["display_summary"] = tr_summary or source_summary
        item["original_title"] = source_title if tr_title else ""
        item["original_summary"] = source_summary if (tr_title and source_summary) else ""
        item["why_it_matters"] = why_it_matters
        item["key_terms"] = key_terms
        return item

    for entry in raw_resp["selected"]:
        if not isinstance(entry, dict):
            continue
        cid = str(entry.get("id", "")).strip()
        if not cid or cid in seen_cids or cid not in by_cid:
            continue
        article = by_cid[cid]
        raw_cat = str(entry.get("category", "")).strip()
        cat = raw_cat if raw_cat in _VALID_NEWS_CATEGORIES else str(article.get("category", "全球与经济"))
        if cat_counts[cat] >= max_per_category:
            continue
        seen_cids.add(cid)
        src = str(article.get("source", "")).strip() or "unknown"
        if source_counts[(cat, src)] >= 2:
            deferred_by_cat[cat].append((entry, article))
            continue
        cat_counts[cat] += 1
        source_counts[(cat, src)] += 1
        curated.append(_build_curated_item(entry, article, cat))

    for cat, deferred_list in deferred_by_cat.items():
        for entry, article in deferred_list:
            if cat_counts[cat] >= max_per_category:
                break
            cat_counts[cat] += 1
            curated.append(_build_curated_item(entry, article, cat))

    if pending_updates:
        storage.update_translations_batch(pending_updates)

    if not curated:
        return None
    return curated, {
        "candidates": len(capped_articles),
        "curated": len(curated),
        "gemini_translated": gemini_translated,
        "takeaways": takeaways,
    }


def prepare_articles(
    articles: list[dict[str, Any]],
    translator: Translator,
    storage: Storage,
    enabled: bool,
    max_summary_chars: int,
) -> list[dict[str, Any]]:
    prepared: list[dict[str, Any]] = []
    pending_updates: list[tuple[int, str, str, str]] = []
    for article in articles:
        item = dict(article)
        source_title = str(article.get("title", "")).strip()
        source_summary = one_sentence_summary(
            source_title,
            str(article.get("summary", "")),
            max_summary_chars,
        )
        translated_title = str(article.get("translated_title", "")).strip()
        translated_summary = str(
            article.get("translated_summary", "")
        ).strip()
        provider = ""
        did_network_call = False

        title_needs_translation = (
            enabled
            and bool(source_title)
            and not contains_chinese(source_title)
            and not translated_title
        )
        summary_needs_translation = (
            enabled
            and bool(source_summary)
            and not contains_chinese(source_summary)
            and not translated_summary
        )

        try:
            if title_needs_translation and summary_needs_translation:
                did_network_call = True
                translated, provider = translator.translate(
                    f"{source_title} ||| {source_summary}"
                )
                translated_title, remainder = _split_translation(translated)
                if translated_title:
                    translated_summary = remainder
                else:
                    translated_title = translated
                    translated_summary = ""
                if not translated_summary:
                    translated_summary, provider = translator.translate(
                        source_summary
                    )
            elif title_needs_translation:
                did_network_call = True
                translated_title, provider = translator.translate(source_title)
            elif summary_needs_translation:
                did_network_call = True
                translated_summary, provider = translator.translate(
                    source_summary
                )
        except Exception as exc:
            LOGGER.warning(
                "Translation skipped for article %s: %s",
                article.get("id"),
                exc,
            )
            provider = ""

        if provider and (translated_title or translated_summary):
            pending_updates.append(
                (int(article["id"]), translated_title, translated_summary, provider)
            )

        item["summary"] = source_summary
        item["display_title"] = translated_title or source_title
        item["display_summary"] = translated_summary or source_summary
        item["original_title"] = source_title if translated_title else ""
        item["original_summary"] = (
            source_summary if translated_summary else ""
        )
        prepared.append(item)
        if did_network_call:
            time.sleep(0.1)
    if pending_updates:
        storage.update_translations_batch(pending_updates)
    return prepared
