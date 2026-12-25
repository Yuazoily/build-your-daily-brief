from __future__ import annotations

import copy
import hashlib
import json
import logging
import math
import os
import random
import re
import time
import urllib.error
import urllib.request
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from difflib import SequenceMatcher
from typing import Any, Callable, Sequence

from .config import AppConfig
from .fallback_banks import (
    _EN_EMAIL_FALLBACK,
    _EN_SENTENCE_BUILDER_FALLBACK,
    _READING_PASSAGE_ACADEMIC_FALLBACK,
    _READING_PASSAGE_DAILY_LIFE_FALLBACK,
    _SPEAKING_INTERVIEW_FALLBACK,
    _SPEAKING_REPEAT_FALLBACK_BANK,
    JAPANESE_WEEK_CURRICULUM,
    resolve_jp_stage,
    _ENGLISH_FALLBACK_BANK,
    _JAPANESE_FALLBACK_BANK,
    _JP_BUILDER_FALLBACK_BY_WEEK,
    _JP_CLOZE_FALLBACK_BY_WEEK,
    _JP_N4_BUILDER_FALLBACK,
    _JP_N4_CLOZE_FALLBACK,
    _JP_N4_TRANSLATION_FALLBACK,
    _JP_PHONETICS_EXTRA_FALLBACK,
    _JP_QUICK_RESPONSE_FALLBACK_BY_TIER,
    _JP_READING_FALLBACK_BY_TIER,
    _JP_TRANSLATION_EXTRA_FALLBACK,
    _JP_VOCAB_FALLBACK_BY_TIER,
)
from .llm_client import (
    call_gemini_json as _call_gemini_json,
    call_gemini_with_fallback as _llm_call_gemini_with_fallback,
)


LOGGER = logging.getLogger(__name__)

_WS_RE = re.compile(r"\s+")
_P_PREFIX_RE = re.compile(r"^(?:\[P\d+\]\s*)+")
_CW_TOKEN_RE = re.compile(r"[a-z]+")
_CW_PIECE_RE = re.compile(r"[A-Za-z0-9]+(?:'[A-Za-z]+)?|[^A-Za-z0-9']+|'")
_WORD_COUNT_RE = re.compile(r"[A-Za-z0-9]+(?:'[A-Za-z0-9]+)?")
_EN_WORD_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_ALPHA4_RE = re.compile(r"[A-Za-z]{4,}")
_TWO_KANA_RE = re.compile(r"[ぁ-んァ-ヶ].*[ぁ-んァ-ヶ]", re.S)
_HIRA_ONLY_RE = re.compile(r"[ぁ-んー]+")
_ASCII_WORD2_RE = re.compile(r"[A-Za-z]{2,}")
_BRACKET_TAG_RE = re.compile(r"^\s*\[([^\]]+)\]\s*(.*)$")
_STAGE_DIR_RE = re.compile(r"\[[^\]]*\]|\([^)]*\)|\*[^*]*\*")
_SPEAKER_PREFIX_RE = re.compile(
    r"^(?:Speaker\s+[AB]|[AB]|Receptionist|Student|Tutor|Lecturer|Professor|Advisor|Staff|Guide|Host|Announcer)\s*:\s*",
    re.I,
)
_REUSE_PREFIX_RE = re.compile(r"^\[复用积木\]\s*")
_HONORIFIC_TAIL_RE = re.compile(r"(?:さん|くん|君|ちゃん)$")
_BLANK_LINE_SPLIT_RE = re.compile(r"\n\s*\n+")
_SENT_SPLIT_MIXED_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_EN_BUILDER_TOK_RE = re.compile(r"[a-z0-9']+")
_EN_WORDS_2_RE = re.compile(r"[A-Za-z]{2,}")
_EN_LOWER_2_RE = re.compile(r"[a-z]{2,}")
_EN_CONTENT_WORD_RE = re.compile(r"\b[A-Za-z][a-z]{4,14}\b")
_LATIN_CHAR_RE = re.compile(r"[A-Za-z]")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_PUNCT_WS_RE = re.compile(r"[.!?\s]+")

_KATA_TO_HIRA_TRANS = str.maketrans(
    {chr(code): chr(code - 0x60) for code in range(0x30A1, 0x30F7)}
)
_P_TO_H_TRANS = str.maketrans("ぱぴぷぺぽ", "はひふへほ")


def _run_date_weekday(run_date: str) -> int:
    try:
        return date.fromisoformat(run_date).weekday()
    except ValueError:
        return _pick_index(run_date, 7)


def _run_date_ordinal(run_date: str) -> int:
    try:
        return date.fromisoformat(run_date).toordinal()
    except ValueError:
        return _pick_index(run_date, 7)


def _clean_paragraphs(paragraphs: Sequence[Any] | None) -> list[str]:
    return [
        _P_PREFIX_RE.sub("", _WS_RE.sub(" ", str(p).strip())).strip()
        for p in (paragraphs or ())
        if str(p).strip()
    ]

def _pick_index(run_date: str, total: int) -> int:
    digest = hashlib.sha256(run_date.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % max(1, total)


_WORD_COMPLETION_STOPWORDS: frozenset[str] = frozenset(
    {
        "about", "above", "after", "again", "against", "almost", "along", "already",
        "although", "always", "among", "another", "around", "because", "before",
        "behind", "below", "between", "beyond", "could", "during", "either",
        "enough", "every", "first", "following", "however", "inside", "instead",
        "might", "neither", "never", "often", "other", "others", "outside", "quite",
        "rather", "really", "several", "should", "since", "something", "sometimes",
        "still", "through", "throughout", "today", "together", "under", "unless",
        "until", "usually", "where", "whereas", "whether", "which", "while",
        "within", "without", "would", "these", "those", "their", "there",
        "being", "having", "doing",
    }
)

_WORD_COMPLETION_FALLBACK_TEXT = (
    "Cognitive scientists have studied how visual clutter impairs short-term recall in digital workspaces. "
    "When learners monitor dense notification streams alongside complex reading passages, working memory resources rapidly fragment across competing tasks. "
    "Controlled classroom experiments consistently demonstrate that removing irrelevant interface banners produces measurable improvements in comprehension accuracy, processing speed, and sustained attention. "
    "Students who silence desktop alerts during intensive study blocks report stronger retention and noticeably lower mental fatigue after demanding academic sessions."
)

_WORD_COMPLETION_FALLBACK_BANK: tuple[str, ...] = (
    _WORD_COMPLETION_FALLBACK_TEXT,
    (
        "Marine ecologists routinely deploy acoustic recorders beneath coastal kelp forests to monitor seasonal biodiversity shifts. "
        "Rather than disturbing fragile habitats with constant diving surveys, researchers capture continuous soundscapes revealing feeding activity, predator movements, and larval settlement patterns. "
        "Automated algorithms then distinguish biological choruses from passing vessel engines across months of archived underwater recordings. "
        "These longitudinal datasets enable conservation managers to identify vulnerable nurseries early and adjust regional fishing boundaries before critical populations decline."
    ),
    (
        "Urban transit planners increasingly combine smart signaling networks with dedicated bus corridors to ease peak commuter congestion. "
        "When surface vehicles remain trapped behind turning cars, timetable reliability deteriorates sharply and passengers abandon public transit for private automobiles. "
        "Priority intersections detect approaching buses automatically, extending green phases just long enough to preserve steady schedule spacing across busy avenues. "
        "Subsequent ridership audits confirm shorter average travel times, reduced idling emissions, and predictable connections between suburban rail stations and downtown districts."
    ),
    (
        "Grid engineers developing large-scale renewable storage examine thermal batteries alongside conventional lithium systems for industrial heating demands. "
        "While chemical cells excel at rapid frequency regulation, storing excess daytime electricity inside insulated ceramic bricks supplies steady warmth throughout overnight manufacturing cycles. "
        "Because abundant raw minerals replace costly imported metals, capital expenditures decline substantially as facilities expand capacity over several decades. "
        "Pilot installations across northern manufacturing hubs already capture surplus wind generation that operators previously curtailed during blustery winter weekends."
    ),
    (
        "Historical cartographers compare medieval portolan charts against satellite imagery to trace subtle transformations along Mediterranean shorelines. "
        "Although ancient navigators lacked modern chronometers, coastal surveyors recorded prominent headlands, shallow harbors, and prevailing compass bearings with remarkable geometric discipline. "
        "Digital overlay techniques expose silted estuaries and vanished anchorages where bustling trading vessels once sheltered from autumn storms. "
        "Such cross-disciplinary reconstructions clarify how gradual coastal sedimentation reshaped maritime commerce, settlement patterns, and defensive fortifications across successive centuries."
    ),
)


def _cw_tokens(text: str) -> list[str]:
    return _CW_TOKEN_RE.findall(str(text or "").lower())


class _ReadingOverlapIndex:
    __slots__ = ("shingles", "content_sets")

    def __init__(self, reading_text: str) -> None:
        r_words = _cw_tokens(reading_text)
        if len(r_words) >= 8:
            shingle_len = 8
            self.shingles: set[tuple[str, ...]] = {
                tuple(r_words[i : i + shingle_len])
                for i in range(len(r_words) - shingle_len + 1)
            }
        else:
            self.shingles = set()

        content_sets: list[frozenset[str]] = []
        full_content = frozenset(
            w for w in r_words if len(w) >= 4 and w not in _WORD_COMPLETION_STOPWORDS
        )
        reading_chunks = [
            p.strip() for p in _BLANK_LINE_SPLIT_RE.split(reading_text) if p.strip()
        ]
        if len(reading_chunks) > 1:
            for chunk in reading_chunks:
                cs = frozenset(
                    w
                    for w in _cw_tokens(chunk)
                    if len(w) >= 4 and w not in _WORD_COMPLETION_STOPWORDS
                )
                if cs:
                    content_sets.append(cs)
        if full_content:
            content_sets.append(full_content)
        self.content_sets: tuple[frozenset[str], ...] = tuple(content_sets)

    def overlaps(self, candidate: str) -> bool:
        if not candidate or (not self.shingles and not self.content_sets):
            return False
        c_words = _cw_tokens(candidate)
        if self.shingles and len(c_words) >= 8:
            shingle_len = 8
            for i in range(len(c_words) - shingle_len + 1):
                if tuple(c_words[i : i + shingle_len]) in self.shingles:
                    return True
        c_content = {
            w for w in c_words if len(w) >= 4 and w not in _WORD_COMPLETION_STOPWORDS
        }
        if not c_content:
            return False
        c_len = len(c_content)
        for r_content in self.content_sets:
            inter = len(c_content & r_content)
            union = c_len + len(r_content) - inter
            if union > 0 and (inter / union) >= 0.35:
                return True
        return False


def _pick_independent_cw_fallback(
    run_date: str,
    reading_text: str = "",
    *,
    overlap_index: _ReadingOverlapIndex | None = None,
) -> str:
    n = len(_WORD_COMPLETION_FALLBACK_BANK)
    start_idx = _pick_index(f"{run_date}-cw-bank", n)
    idx_obj = (
        overlap_index
        if overlap_index is not None
        else (_ReadingOverlapIndex(reading_text) if reading_text else None)
    )
    for offset in range(n):
        cand = _WORD_COMPLETION_FALLBACK_BANK[(start_idx + offset) % n]
        if idx_obj is None or not idx_obj.overlaps(cand):
            return cand
    return _WORD_COMPLETION_FALLBACK_BANK[start_idx]


def _select_word_completion_paragraph(
    full_text: str,
    run_date: str,
    reading_text: str = "",
    *,
    overlap_index: _ReadingOverlapIndex | None = None,
) -> str:
    cleaned = _P_PREFIX_RE.sub("", str(full_text or "").replace("\r\n", "\n")).strip()
    raw_paras = [
        _WS_RE.sub(" ", p).strip()
        for p in _BLANK_LINE_SPLIT_RE.split(cleaned)
        if p.strip()
    ]
    idx_obj = (
        overlap_index
        if overlap_index is not None
        else (_ReadingOverlapIndex(reading_text) if reading_text else None)
    )
    ideal: list[str] = []
    usable: list[str] = []
    for p in raw_paras:
        pw = len(p.split())
        if not (60 <= pw <= 130):
            continue
        if not _ALPHA4_RE.search(p):
            continue
        if idx_obj is not None and idx_obj.overlaps(p):
            continue
        if 70 <= pw <= 105:
            ideal.append(p)
        else:
            usable.append(p)
    if ideal:
        return ideal[_pick_index(f"{run_date}-cw", len(ideal))]
    if usable:
        return usable[_pick_index(f"{run_date}-cw", len(usable))]
    if raw_paras:
        buf: list[str] = []
        wc = 0
        for p in raw_paras:
            pw = len(p.split())
            if wc + pw > 105 and wc >= 65:
                break
            buf.append(p)
            wc += pw
        combined = " ".join(buf).strip()
        if (
            65 <= len(combined.split()) <= 130
            and _ALPHA4_RE.search(combined)
            and (idx_obj is None or not idx_obj.overlaps(combined))
        ):
            return combined
    return _pick_independent_cw_fallback(run_date, reading_text, overlap_index=idx_obj)


def _split_anchor_sentences(para: str) -> list[str]:
    protected = re.sub(r"\b(Dr|Mr|Ms|Mrs|Prof|St|vs|e\.g|i\.e|a\.m|p\.m)\.", r"\1<DOT>", para)
    parts = [s.replace("<DOT>", ".").strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])", protected) if s.strip()]
    return parts


_CW_FUNCTION_WORDS: frozenset[str] = frozenset(
    {
        "through", "because", "between", "without", "another", "however",
        "against", "during", "within", "before", "behind", "around",
        "across", "toward", "towards", "though", "although", "whether",
        "instead", "already", "always", "usually", "almost", "several",
        "certain", "therefore", "further", "neither", "either", "something",
        "anything", "nothing", "everyone", "someone", "anyone", "himself",
        "herself", "themselves", "itself",
    }
)


def build_word_completion_drill(
    full_text: str,
    run_date: str,
    target_count: int = 10,
    *,
    reading_text: str = "",
) -> dict[str, Any]:
    """Deterministically build an independent 2026 TOEFL iBT Complete the Words drill (no LLM calls)."""
    goal = max(1, int(target_count))
    overlap_index = _ReadingOverlapIndex(reading_text) if reading_text else None
    para = _select_word_completion_paragraph(
        full_text,
        run_date,
        reading_text=reading_text,
        overlap_index=overlap_index,
    )
    sentences = _split_anchor_sentences(para)
    if len(sentences) >= 2:
        anchor = sentences[0]
        idx_anchor = para.find(anchor)
        split_at = idx_anchor + len(anchor) if idx_anchor >= 0 else len(anchor)
        lead_text = para[:split_at]
        rest_text = para[split_at:]
    else:
        tokens_all = para.split()
        cut = min(14, max(4, len(tokens_all) // 3))
        lead_text = " ".join(tokens_all[:cut])
        rest_text = (" " + " ".join(tokens_all[cut:])) if cut < len(tokens_all) else ""

    raw_pieces = _CW_PIECE_RE.findall(rest_text)
    if not raw_pieces and para not in _WORD_COMPLETION_FALLBACK_BANK:
        return build_word_completion_drill(
            _pick_independent_cw_fallback(run_date, reading_text, overlap_index=overlap_index),
            run_date,
            target_count=goal,
            reading_text=reading_text,
        )

    # Scan word positions from sentence 2 onward:
    # Eligible word: pure alpha, lowercase (excludes all-caps abbreviations & proper nouns).
    # Primary pool: content words len 6..14; secondary: function words len 6..14; fallback: len == 5.
    eligible_6plus_content: list[tuple[int, int]] = []
    eligible_6plus_func: list[tuple[int, int]] = []
    eligible_5: list[tuple[int, int]] = []
    word_pos = 0
    for i, piece in enumerate(raw_pieces):
        if not piece or not piece[0].isalnum():
            continue
        if piece.isalpha() and piece.islower():
            plen = len(piece)
            if 6 <= plen <= 14:
                if piece in _CW_FUNCTION_WORDS:
                    eligible_6plus_func.append((i, word_pos))
                else:
                    eligible_6plus_content.append((i, word_pos))
            elif plen == 5:
                eligible_5.append((i, word_pos))
        word_pos += 1

    # Pass 1: every other eligible content len>=6 word (at least 1 word gap between consecutive blanks)
    chosen_indices: list[int] = []
    chosen_set: set[int] = set()
    chosen_word_positions: set[int] = set()
    for e_idx, (piece_idx, w_pos) in enumerate(eligible_6plus_content):
        if len(chosen_indices) >= goal:
            break
        if e_idx % 2 == 0 and (w_pos - 1) not in chosen_word_positions:
            chosen_indices.append(piece_idx)
            chosen_set.add(piece_idx)
            chosen_word_positions.add(w_pos)

    def _fill_from_pool(pool: list[tuple[int, int]]) -> None:
        # First pass inside pool: preserve non-adjacency
        for piece_idx, w_pos in pool:
            if len(chosen_indices) >= goal:
                return
            if piece_idx in chosen_set:
                continue
            if (w_pos - 1) in chosen_word_positions or (w_pos + 1) in chosen_word_positions:
                continue
            chosen_indices.append(piece_idx)
            chosen_set.add(piece_idx)
            chosen_word_positions.add(w_pos)
        # Second pass inside pool: allow remaining words if still short
        for piece_idx, w_pos in pool:
            if len(chosen_indices) >= goal:
                return
            if piece_idx in chosen_set:
                continue
            chosen_indices.append(piece_idx)
            chosen_set.add(piece_idx)
            chosen_word_positions.add(w_pos)

    # Pass 2: top up from remaining content len>=6 words before function words or len==5
    if len(chosen_indices) < goal:
        _fill_from_pool(eligible_6plus_content)

    # Pass 3: top up from len>=6 function words only if content words are exhausted
    if len(chosen_indices) < goal:
        _fill_from_pool(eligible_6plus_func)

    # Pass 4: only if len>=6 still cannot reach target_count, use len==5 (still enforced >=3 prefix)
    if len(chosen_indices) < goal:
        _fill_from_pool(eligible_5)

    if len(chosen_indices) < min(goal, 6) and para not in _WORD_COMPLETION_FALLBACK_BANK:
        return build_word_completion_drill(
            _pick_independent_cw_fallback(run_date, reading_text, overlap_index=overlap_index),
            run_date,
            target_count=goal,
            reading_text=reading_text,
        )

    segments: list[dict[str, Any]] = []
    text_buf: list[str] = []

    def _flush_text() -> None:
        if text_buf:
            segments.append({"type": "text", "text": "".join(text_buf)})
            text_buf.clear()

    if lead_text:
        text_buf.append(lead_text)
    blank_counter = 0
    for i, piece in enumerate(raw_pieces):
        if i in chosen_set:
            prefix_len = max(3, (len(piece) + 1) // 2)
            prefix = piece[:prefix_len]
            answer = piece[prefix_len:]
            if answer:
                _flush_text()
                segments.append(
                    {
                        "type": "blank",
                        "id": blank_counter,
                        "prefix": prefix,
                        "answer": answer,
                        "full_word": piece,
                        "length": len(answer),
                    }
                )
                blank_counter += 1
                continue
        if piece:
            text_buf.append(piece)
    _flush_text()

    return {
        "title_cn": "2026 新制 · Complete the Words（补全单词）",
        "instruction_cn": f"保留首句语境线索，从第二句起按隔词规则补全下文 {blank_counter} 处单词后半部分。",
        "segments": segments,
        "total_blanks": blank_counter,
    }


def select_en_reading_task_type(run_date: str) -> str:
    """Alternate Mon/Wed/Fri/Sun -> academic_passage and Tue/Thu/Sat -> daily_life."""
    return "daily_life" if _run_date_weekday(run_date) in {1, 3, 5} else "academic_passage"


def _reading_passage_to_numbered_text(passage: dict[str, Any] | None) -> str:
    if not isinstance(passage, dict):
        return ""
    tt = str(passage.get("task_type", "academic_passage")).strip()
    if tt == "daily_life":
        parts: list[str] = []
        for idx, item in enumerate(passage.get("texts") or [], start=1):
            if not isinstance(item, dict):
                continue
            title = str(item.get("title", "")).strip()
            meta = str(item.get("meta", "")).strip()
            body = str(item.get("body", "")).strip()
            if not body:
                continue
            header = f"{title} ({meta})" if title and meta else (title or meta)
            prefix = f"[P{idx}] {header}: " if header else f"[P{idx}] "
            parts.append(f"{prefix}{body}")
        return "\n\n".join(parts)
    paras = _clean_paragraphs(passage.get("paragraphs"))
    return "\n\n".join(f"[P{idx}] {p}" for idx, p in enumerate(paras, start=1))


def _reading_passage_to_cw_source(passage: dict[str, Any] | None) -> str:
    if not isinstance(passage, dict):
        return ""
    if str(passage.get("task_type", "academic_passage")).strip() == "academic_passage":
        return "\n\n".join(_clean_paragraphs(passage.get("paragraphs")))
    return ""


def _normalize_reading_passage(
    raw: Any,
    fallback_passage: dict[str, Any],
    *,
    expected_task_type: str | None = None,
) -> dict[str, Any]:
    target_type = expected_task_type or str(fallback_passage.get("task_type", "academic_passage")).strip()
    if not isinstance(raw, dict):
        return copy.deepcopy(fallback_passage)
    raw_type = str(raw.get("task_type", target_type)).strip().lower()
    if raw_type not in {"academic_passage", "daily_life"}:
        raw_type = target_type
    if expected_task_type and raw_type != expected_task_type:
        return copy.deepcopy(fallback_passage)

    if raw_type == "daily_life":
        raw_texts = raw.get("texts")
        if not isinstance(raw_texts, list) or len(raw_texts) < 2:
            return copy.deepcopy(fallback_passage)
        cleaned_texts: list[dict[str, str]] = []
        for idx, entry in enumerate(raw_texts[:2], start=1):
            if not isinstance(entry, dict):
                return copy.deepcopy(fallback_passage)
            body = _WS_RE.sub(" ", str(entry.get("body", "")).strip())
            wc = len(body.split())
            if wc < 35 or wc > 160:
                return copy.deepcopy(fallback_passage)
            cleaned_texts.append(
                {
                    "id": str(entry.get("id", f"T{idx}")).strip() or f"T{idx}",
                    "kind_label": str(entry.get("kind_label", "")).strip() or "校园通知",
                    "title": str(entry.get("title", "")).strip() or f"Notice {idx}",
                    "meta": str(entry.get("meta", "")).strip(),
                    "body": body,
                }
            )
        return {
            "task_type": "daily_life",
            "title": str(raw.get("title", "")).strip() or str(fallback_passage.get("title", "Campus Daily Reading")),
            "topic_cn": str(raw.get("topic_cn", "")).strip() or str(fallback_passage.get("topic_cn", "校园日常实用阅读")),
            "texts": cleaned_texts,
        }

    raw_paras = raw.get("paragraphs")
    if not isinstance(raw_paras, list) or len(raw_paras) < 2:
        return copy.deepcopy(fallback_passage)
    cleaned_paras = _clean_paragraphs(raw_paras[:3])
    if len(cleaned_paras) < 2:
        return copy.deepcopy(fallback_passage)
    total_words = sum(len(p.split()) for p in cleaned_paras)
    if total_words < 140 or total_words > 280:
        return copy.deepcopy(fallback_passage)
    return {
        "task_type": "academic_passage",
        "title": str(raw.get("title", "")).strip() or str(fallback_passage.get("title", "Academic Reading")),
        "topic_cn": str(raw.get("topic_cn", "")).strip() or str(fallback_passage.get("topic_cn", "托福学术短文精读")),
        "paragraphs": cleaned_paras,
    }


def _normalize_speaking_interview(
    raw: Any,
    fallback_interview: dict[str, Any],
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return copy.deepcopy(fallback_interview)
    raw_qs = raw.get("questions")
    if not isinstance(raw_qs, list) or len(raw_qs) < 4:
        return copy.deepcopy(fallback_interview)
    fb_qs = fallback_interview.get("questions") or []
    cleaned_qs: list[dict[str, Any]] = []
    for idx in range(4):
        entry = raw_qs[idx] if idx < len(raw_qs) and isinstance(raw_qs[idx], dict) else {}
        fb_q = fb_qs[idx] if idx < len(fb_qs) else {}
        q_en = _WS_RE.sub(" ", str(entry.get("question_en", "")).strip())
        if not q_en:
            return copy.deepcopy(fallback_interview)
        intent_cn = str(entry.get("intent_cn", "")).strip() or str(fb_q.get("intent_cn", "清晰回答核心要点"))
        pts = [
            str(p).strip()
            for p in (entry.get("sample_points_cn") or fb_q.get("sample_points_cn") or [])
            if str(p).strip()
        ][:3]
        if not pts:
            pts = list(fb_q.get("sample_points_cn") or ["直接亮明立场并补 1 个具体细节"])
        cleaned_qs.append(
            {
                "id": idx + 1,
                "question_en": q_en,
                "intent_cn": intent_cn,
                "sample_points_cn": pts,
            }
        )
    return {
        "topic_en": str(raw.get("topic_en", "")).strip() or str(fallback_interview.get("topic_en", "Campus & Study Interview")),
        "topic_cn": str(raw.get("topic_cn", "")).strip() or str(fallback_interview.get("topic_cn", "托福口语模拟面试")),
        "questions": cleaned_qs,
    }


def _normalize_speaking_repeat(
    raw: Any,
    fallback_items: Sequence[Any],
) -> list[dict[str, Any]]:
    """Return exactly 7 standalone Listen & Repeat sentences sorted strictly ascending by word count."""
    candidates: list[tuple[int, int, str, str]] = []
    seen: set[str] = set()
    if isinstance(raw, list):
        for orig_idx, entry in enumerate(raw):
            if isinstance(entry, dict):
                text = _WS_RE.sub(" ", str(entry.get("text", "")).strip())
                audio_path = str(entry.get("audio_path", "")).strip()
            else:
                text = _WS_RE.sub(" ", str(entry or "").strip())
                audio_path = ""
            if not text:
                continue
            wc = len(text.split())
            if not (4 <= wc <= 22):
                continue
            norm = text.lower()
            if norm in seen:
                continue
            seen.add(norm)
            candidates.append((wc, orig_idx, text, audio_path))
    if len(candidates) < 7:
        candidates = []
        for orig_idx, entry in enumerate(fallback_items):
            if isinstance(entry, dict):
                text = _WS_RE.sub(" ", str(entry.get("text", "")).strip())
                audio_path = str(entry.get("audio_path", "")).strip()
            else:
                text = _WS_RE.sub(" ", str(entry or "").strip())
                audio_path = ""
            if not text:
                continue
            wc = len(text.split())
            candidates.append((wc, orig_idx, text, audio_path))
    candidates.sort(key=lambda item: (item[0], item[1]))
    out: list[dict[str, Any]] = []
    for idx, (wc, _, text, audio_path) in enumerate(candidates[:7], start=1):
        row: dict[str, Any] = {"id": idx, "text": text, "wc": wc}
        if audio_path:
            row["audio_path"] = audio_path
        out.append(row)
    return out


def _format_adaptive_focus(weak_profile: dict[str, Any] | None, section: str) -> str:
    """Build a concise adaptive prompt focus note from recent 14-day weak tags/words."""
    if not isinstance(weak_profile, dict):
        return ""
    notes: list[str] = []
    if section in {"reading", "listening"}:
        tags = [str(t).strip() for t in (weak_profile.get("wrong_tags") or []) if str(t).strip()]
        if tags:
            notes.append(
                f"ADAPTIVE FOCUS: The learner recently struggled with {', '.join(tags[:3])}. "
                "Make those question types crisp, fair, and diagnostically sharp with clear paraphrase traps."
            )
    if section == "speaking":
        red_words = [str(w).strip() for w in (weak_profile.get("red_words") or []) if str(w).strip()]
        if red_words:
            notes.append(
                f"ADAPTIVE FOCUS: Naturally weave 1-2 of these previously mispronounced words into the Listen & Repeat sentences if fitting: {', '.join(red_words[:4])}."
            )
    return ("\n" + "\n".join(notes)) if notes else ""


_JP_PROMPT_TAIL_RE = re.compile(r"(?:[。！？.!?，,、；;：:\s]|吗|呢)+$")
_JP_RUBY_PAREN_RE = re.compile(r"[（(][^）)]*[）)]")
_JP_NOISE_RE = re.compile(r"[\s、。！？「」『』（）()・，,.;:!?〜～\-—_]+")
_JP_POLITE_TAIL_RE = re.compile(
    r"(?:ませんでした|でしょうか|ませんか|ましょう|ください|でしょう|でした|ました|ません|ですか|ます|です)+$"
)

# Similarity thresholds calibrated for spaceless Japanese + Chinese prompts.
_JP_CHAR2_JACCARD_THRESHOLD = 0.45
_JP_CHAR3_JACCARD_THRESHOLD = 0.35
_JP_SEQ_THRESHOLD = 0.60
_JP_SHORT_SEQ_THRESHOLD = 0.66
_CN_CHAR2_JACCARD_THRESHOLD = 0.50
_CN_SEQ_THRESHOLD = 0.64

_JP_DAILY_THEMES: tuple[dict[str, str], ...] = (
    {"label": "交通出行与换乘", "focus": "train transfer, bus route, delay notice, platform directions"},
    {"label": "餐饮点单与下厨", "focus": "cooking ingredients, seasoning, kitchen tools, takeaway ordering"},
    {"label": "天气季节与穿搭", "focus": "forecast, rain gear, temperature swing, seasonal clothing"},
    {"label": "诊所药店与健康", "focus": "clinic visit, fever/medicine timing, sleep habit, stretching"},
    {"label": "邮局快递与网购", "focus": "shipping parcel, pickup box, return/exchange, size inquiry"},
    {"label": "社团体育与训练", "focus": "gym pool, team practice, match schedule, sports equipment"},
    {"label": "音乐电影与展览", "focus": "concert tickets, museum rules, film review, exhibition booking"},
    {"label": "打工排班与日程", "focus": "part-time shift swap, manager request, appointment reschedule"},
    {"label": "宿舍生活与整理", "focus": "laundry, balcony drying, trash sorting, appliance repair"},
    {"label": "旅行酒店与观光", "focus": "hotel check-out, luggage storage, souvenir, sightseeing route"},
    {"label": "银行手机与窗口", "focus": "ATM withdrawal, phone screen repair, SIM plan, counter form"},
    {"label": "科研协作与工具", "focus": "lab sensor check, code review, presentation rehearsal, borrowing gear"},
)

_JP_GRAMMAR_TARGETS: tuple[dict[str, Any], ...] = (
    # Week 1: N5 starter (polite です/ます/じゃありません/でした, あります/います, core particles; no て/ない/compound clauses)
    {"pattern": "〜です/じゃありません/でした", "hint": "名词句的肯定/否定/过去", "min_week": 1},
    {"pattern": "〜ます/ません/ました", "hint": "动词礼貌体肯定/否定/过去", "min_week": 1},
    {"pattern": "〜に〜があります/います", "hint": "物体/人或动物的存在句", "min_week": 1},
    {"pattern": "〜で〜を〜ます", "hint": "动作地点与宾语（で + を）", "min_week": 1},
    {"pattern": "〜へ/に行きます・来ます", "hint": "移动方向与目的地（へ/に）", "min_week": 1},
    {"pattern": "〜と（一緒に）", "hint": "和某人一起/并列名词", "min_week": 1},
    {"pattern": "〜の（所属/修饰）", "hint": "名词所有格与修饰关系", "min_week": 1},
    {"pattern": "〜ましょう/〜ませんか", "hint": "提议一起做/礼貌邀约", "min_week": 1},
    {"pattern": "時間・頻度（毎日/毎週/〜時に）", "hint": "基本时间点与频率副词", "min_week": 1},
    {"pattern": "場所の位置（上/下/中/前/横）", "hint": "方位名词存在句（〜の上に）", "min_week": 1},
    # Week 2: i/na-adjectives 4 forms + preference/ability/comparison
    {"pattern": "い形容詞・な形容詞4変化", "hint": "形容词肯定/否定/过去礼貌体", "min_week": 2},
    {"pattern": "〜が好き/上手/欲しい", "hint": "喜好、擅长与愿望表达", "min_week": 2},
    {"pattern": "〜より〜ほうが", "hint": "比较句（比……更……）", "min_week": 2},
    # Week 3: verb te-form patterns
    {"pattern": "〜てください", "hint": "礼貌请求对方做某事", "min_week": 3},
    {"pattern": "〜ています", "hint": "正在进行或持续状态", "min_week": 3},
    {"pattern": "〜て、〜（動作の順序）", "hint": "用て形顺接两个动作", "min_week": 3},
    {"pattern": "〜てみる", "hint": "试着做某事", "min_week": 3},
    {"pattern": "〜てもいい/てはいけない", "hint": "许可/禁止", "min_week": 3},
    {"pattern": "〜ておく", "hint": "提前做好准备", "min_week": 3},
    {"pattern": "〜てしまう", "hint": "不小心/完全……", "min_week": 3},
    # Week 4: nai/ta-form & N5-N4 compound clauses
    {"pattern": "〜たいです", "hint": "想做某事（第一人称愿望）", "min_week": 4},
    {"pattern": "〜ことができる", "hint": "能够/会做……", "min_week": 4},
    {"pattern": "〜ので/から", "hint": "因为……所以……", "min_week": 4},
    {"pattern": "〜と思います", "hint": "表达个人观点或推测", "min_week": 4},
    {"pattern": "〜たり〜たりする", "hint": "有时……有时……（列举）", "min_week": 4},
    {"pattern": "〜ながら", "hint": "一边做A一边做B", "min_week": 4},
    {"pattern": "〜ほうがいい", "hint": "最好……（建议）", "min_week": 4},
    {"pattern": "〜つもり", "hint": "打算……（计划）", "min_week": 4},
    {"pattern": "〜のに", "hint": "明明……却……（转折）", "min_week": 4},
    {"pattern": "〜なければならない", "hint": "必须……（义务）", "min_week": 4},
    {"pattern": "〜まえに/あとで", "hint": "在……之前/之后", "min_week": 4},
    {"pattern": "〜とき", "hint": "……的时候", "min_week": 4},
    {"pattern": "〜ようになる", "hint": "变得能够/开始……", "min_week": 4},
    {"pattern": "〜ことにする", "hint": "决定……", "min_week": 4},
    {"pattern": "〜やすい/にくい", "hint": "容易/难以……", "min_week": 4},
    {"pattern": "〜すぎる", "hint": "太……/过度……", "min_week": 4},
    {"pattern": "〜かもしれない", "hint": "也许/可能……", "min_week": 4},
    {"pattern": "〜そうだ", "hint": "看上去……/听说……", "min_week": 4},
    {"pattern": "〜ために", "hint": "为了……（目的）", "min_week": 4},
    {"pattern": "〜はずだ", "hint": "应该/按理说……", "min_week": 4},
    {"pattern": "可能形（〜られる/〜える）", "hint": "可能态变形（能做/会做……）", "min_week": 4},
    # N4 targets
    {"pattern": "〜てあげる/もらう/くれる", "hint": "授受动词（帮别人/请人帮/别人帮我）", "min_week": 4, "tier": "N4"},
    {"pattern": "〜ば（条件）", "hint": "假定条件（只要……就……）", "min_week": 4, "tier": "N4"},
    {"pattern": "〜たら（条件）", "hint": "假定或时间条件（如果……的话）", "min_week": 4, "tier": "N4"},
    {"pattern": "〜なら（条件）", "hint": "承接对方话题提建议", "min_week": 4, "tier": "N4"},
    {"pattern": "〜ようだ/らしい", "hint": "基于迹象或传闻的推测", "min_week": 4, "tier": "N4"},
    {"pattern": "受身形（〜られる）", "hint": "被动表达（被……）", "min_week": 4, "tier": "N4"},
    {"pattern": "使役形（〜させる）", "hint": "使役表达（让/允许某人做）", "min_week": 4, "tier": "N4"},
    {"pattern": "〜てある", "hint": "动作结果状态持续", "min_week": 4, "tier": "N4"},
    # N3 light preview targets
    {"pattern": "〜おかげで/せいで", "hint": "归因评价（多亏/都怪）", "min_week": 4, "tier": "N3"},
    {"pattern": "〜うちに", "hint": "趁……还没变化时", "min_week": 4, "tier": "N3"},
    {"pattern": "〜わけではない", "hint": "部分否定（并非……）", "min_week": 4, "tier": "N3"},
    {"pattern": "〜ことになっている", "hint": "客观规定/约定", "min_week": 4, "tier": "N3"},
    {"pattern": "〜に対して", "hint": "对比或针对对象", "min_week": 4, "tier": "N3"},
    {"pattern": "〜ばかりでなく", "hint": "不仅……而且……", "min_week": 4, "tier": "N3"},
)

_JP_CONTENT_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]{2,}|[\u30a0-\u30ffー]{2,}")
_JP_COOLDOWN_STOP_WORDS: frozenset[str] = frozenset({
    "私", "自分", "あなた", "彼", "彼女", "私たち", "今日", "昨日", "明日", "毎日",
    "今朝", "今夜", "今年", "去年", "来年", "今週", "先週", "来週", "毎週", "毎月",
    "時間", "午前", "午後", "感じ", "意味", "方法", "場所", "場合", "一緒", "一番",
    "全部", "普通", "必要", "予定", "大変", "結構", "本当", "友達", "先生", "学生",
    "日本", "日本語",
})


def _select_jp_scene_matrix(run_date: str) -> dict[str, dict[str, str]]:
    """Deterministically assign 4 distinct scenes so same-day JP items don't share nouns/settings."""
    n = len(_JP_DAILY_THEMES)
    try:
        ordinal = date.fromisoformat(str(run_date).strip()[:10]).toordinal()
    except (TypeError, ValueError):
        ordinal = _pick_index(f"{run_date}-jp-theme", n)
    # Stride 5 is coprime with 12, guaranteeing 4 strictly distinct scenes every day.
    start = ordinal % n
    stride = 5
    picked = [_JP_DAILY_THEMES[(start + i * stride) % n] for i in range(4)]
    return {
        "jp_translation_0": picked[0],
        "jp_translation_1": picked[1],
        "jp_builder": picked[2],
        "jp_particle_cloze": picked[3],
    }


def _select_jp_daily_theme(run_date: str) -> dict[str, str]:
    return _select_jp_scene_matrix(run_date)["jp_translation_0"]


_CN_SHARED_NOUN_STOP_WORDS: frozenset[str] = frozenset({
    "今天", "明天", "昨天", "每天", "每周", "每月", "今年", "去年", "来年",
    "早上", "上午", "中午", "下午", "晚上", "昨晚", "周末", "有时", "时候",
    "可以", "能够", "打算", "决定", "喜欢", "讨厌", "希望", "应该", "必须",
    "不要", "不能", "没有", "已经", "正在", "经常", "总是", "非常", "特别",
    "有点", "一点", "一下", "一起", "因为", "所以", "但是", "虽然", "如果",
    "觉得", "认为", "知道", "告诉", "朋友", "老师", "学生", "同学", "自己",
    "我们", "你们", "他们", "她们", "这个", "那个", "这些", "那些", "什么",
    "怎么", "哪里", "多少", "几个", "方便", "容易", "安静", "热闹", "以前",
    "以后", "之前", "之后", "开始", "结束", "完成", "准备", "注意", "记得",
    "忘记", "或者", "还是", "一边", "稍微", "提前", "最好", "打算", "计划",
})
_CN_WORD_SPLIT_RE = re.compile(r"[\u4e00-\u9fff]+")
_CN_FUNC_CHAR_SPLIT_RE = re.compile(r"[在去从到给把被用和跟比为向往的了着过地得很太最也都就才不没]+")


def _extract_jp_noun_compounds(text: str) -> set[str]:
    cleaned = _JP_RUBY_PAREN_RE.sub("", str(text or ""))
    return {
        tok for tok in _JP_CONTENT_TOKEN_RE.findall(cleaned)
        if tok not in _JP_COOLDOWN_STOP_WORDS
    }


def _extract_cn_content_bigrams(text: str) -> set[str]:
    """Extract non-stopword 2-char Chinese content spans (for same-day shared-noun collision checks)."""
    cleaned = _JP_RUBY_PAREN_RE.sub("", str(text or ""))
    out: set[str] = set()
    for seg in _CN_WORD_SPLIT_RE.findall(cleaned):
        for chunk in _CN_FUNC_CHAR_SPLIT_RE.split(seg):
            for i in range(len(chunk) - 1):
                bg = chunk[i : i + 2]
                if bg not in _CN_SHARED_NOUN_STOP_WORDS:
                    out.add(bg)
    return out


def _has_same_day_noun_overlap(
    cand_cn: str,
    cand_jp: str,
    other_cn: str,
    other_jp: str,
    *,
    min_shared: int = 2,
) -> bool:
    """Return True if two same-day JP items share >= min_shared distinct content nouns (JP compounds or CN)."""
    jp_a = _extract_jp_noun_compounds(cand_jp)
    jp_b = _extract_jp_noun_compounds(other_jp)
    if len(jp_a & jp_b) >= min_shared:
        return True
    # Merge adjacent overlapping Chinese bigrams carefully by checking disjoint 2-char hits.
    cn_a = _extract_cn_content_bigrams(cand_cn)
    cn_b = _extract_cn_content_bigrams(other_cn)
    shared = sorted(cn_a & cn_b)
    if len(shared) >= min_shared:
        # Avoid counting overlapping bigrams from a single 3-char word (e.g. "图书馆" -> "图书" + "书馆") as 2 nouns.
        disjoint = 0
        used_chars: set[str] = set()
        for bg in shared:
            if not (set(bg) & used_chars):
                disjoint += 1
                used_chars.update(bg)
                if disjoint >= min_shared:
                    return True
    return False


def _phonetic_pair_key(kana_a: str, kana_b: str) -> tuple[str, str]:
    a = _WS_RE.sub("", str(kana_a or "").strip())
    b = _WS_RE.sub("", str(kana_b or "").strip())
    return (a, b) if a <= b else (b, a)


def extract_recent_jp_phonetics_history(
    recent_packs: Sequence[dict[str, Any]] | None,
    limit: int = 42,
) -> list[tuple[str, str]]:
    """Extract normalized (kana_a, kana_b) pairs from the last 14 days of jp_phonetics."""
    out: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for pack in recent_packs or ():
        if not isinstance(pack, dict):
            continue
        for p in pack.get("jp_phonetics") or ():
            if not isinstance(p, dict):
                continue
            tk = str(p.get("target_kana", "")).strip()
            dk = str(p.get("distractor_kana", "")).strip()
            if not tk or not dk:
                continue
            key = _phonetic_pair_key(tk, dk)
            if key in seen:
                continue
            seen.add(key)
            out.append(key)
            if len(out) >= limit:
                return out
    return out


def _maybe_swap_phonetic_pair(item: dict[str, Any], seed: str) -> dict[str, Any]:
    """Deterministically orient ~50% of phonetics pairs so short/non-geminate words are equally tested."""
    out = copy.deepcopy(item)
    bit = hashlib.sha256(seed.encode("utf-8")).digest()[0] % 2
    if bit == 0:
        return out
    old_tw = str(out.get("target_word", ""))
    old_tk = str(out.get("target_kana", ""))
    old_tm = str(out.get("target_meaning", ""))
    out["target_word"] = str(out.get("distractor_word", ""))
    out["target_kana"] = str(out.get("distractor_kana", ""))
    out["target_meaning"] = str(out.get("distractor_meaning", ""))
    out["distractor_word"] = old_tw
    out["distractor_kana"] = old_tk
    out["distractor_meaning"] = old_tm
    sent = str(out.get("sample_sentence", ""))
    if sent and old_tw:
        out["sample_word"] = old_tw
    return out


def _select_deduped_jp_phonetics(
    run_date: str,
    recent_phonetics_history: Sequence[tuple[str, str]] | None = None,
    count: int = 3,
    *,
    existing_items: Sequence[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Select distinct jp_phonetics minimal pairs rotating by date, avoiding recent 14-day history and balancing long/geminate."""
    if count <= 0 or not _JP_PHONETICS_POOL:
        return []
    blocked: set[tuple[str, str]] = set(recent_phonetics_history or ())
    selected: list[dict[str, Any]] = []
    used_keys: set[tuple[str, str]] = set()
    for ex in existing_items or ():
        if isinstance(ex, dict):
            k = _phonetic_pair_key(ex.get("target_kana", ""), ex.get("distractor_kana", ""))
            if k[0] and k[1]:
                used_keys.add(k)
    pool_len = len(_JP_PHONETICS_POOL)
    try:
        ordinal = date.fromisoformat(str(run_date).strip()[:10]).toordinal()
        start = (ordinal * 3) % pool_len
    except (TypeError, ValueError):
        start = _pick_index(f"{run_date}-jp-phon", pool_len)

    # First ensure type balance (try to pick at least 1 长音 and 1 促音 if starting empty).
    want_types: list[str] = []
    if not existing_items and count >= 2:
        want_types = ["长音", "促音"]
    for pt in want_types:
        if len(selected) >= count:
            break
        for offset in range(pool_len):
            item = _JP_PHONETICS_POOL[(start + offset) % pool_len]
            key = _phonetic_pair_key(item["target_kana"], item["distractor_kana"])
            if key in blocked or key in used_keys or item["pair_type"] != pt:
                continue
            selected.append(copy.deepcopy(item))
            used_keys.add(key)
            break
    # Fill remaining slots strictly avoiding blocked history, preferring the more abundant type
    # so consecutive days stay balanced between 长音 and 促音 without starving either type.
    while len(selected) < count:
        rem_counts = {"长音": 0, "促音": 0}
        for item in _JP_PHONETICS_POOL:
            key = _phonetic_pair_key(item["target_kana"], item["distractor_kana"])
            if key not in blocked and key not in used_keys:
                rem_counts[item["pair_type"]] = rem_counts.get(item["pair_type"], 0) + 1
        if rem_counts["长音"] == 0 and rem_counts["促音"] == 0:
            break
        pref_type = "长音" if rem_counts["长音"] >= rem_counts["促音"] else "促音"
        picked_one = False
        for want_pt in (pref_type, "促音" if pref_type == "长音" else "长音"):
            if rem_counts.get(want_pt, 0) <= 0:
                continue
            for offset in range(pool_len):
                item = _JP_PHONETICS_POOL[(start + offset) % pool_len]
                key = _phonetic_pair_key(item["target_kana"], item["distractor_kana"])
                if key in blocked or key in used_keys or item["pair_type"] != want_pt:
                    continue
                selected.append(copy.deepcopy(item))
                used_keys.add(key)
                picked_one = True
                break
            if picked_one:
                break
        if not picked_one:
            break
    # Only if the entire 42-pair pool is exhausted, reuse oldest/unused pairs.
    for offset in range(pool_len):
        if len(selected) >= count:
            break
        item = _JP_PHONETICS_POOL[(start + offset) % pool_len]
        key = _phonetic_pair_key(item["target_kana"], item["distractor_kana"])
        if key in used_keys:
            continue
        selected.append(copy.deepcopy(item))
        used_keys.add(key)
    start_idx = len(existing_items or ())
    return [
        _maybe_swap_phonetic_pair(
            item,
            f"{run_date}-phon-swap-{start_idx + i}-{_phonetic_pair_key(item.get('target_kana', ''), item.get('distractor_kana', ''))}",
        )
        for i, item in enumerate(selected)
    ]


_KANJI_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
_PURE_KANA_OPT_RE = re.compile(r"^[ぁ-ゖァ-ヶー]+$")


def select_jp_listening_mode(run_date: str) -> str:
    """Rotate JP listening: Tue/Thu/Sat -> quick_response, Mon/Wed/Fri/Sun -> dialogue."""
    return "quick_response" if _run_date_weekday(run_date) in {1, 3, 5} else "dialogue"


def select_jp_reading_mode(run_date: str) -> str:
    """Rotate JP reading: Tue/Thu/Sat -> info_retrieval, Mon/Wed/Fri/Sun -> short_passage."""
    return "info_retrieval" if _run_date_weekday(run_date) in {1, 3, 5} else "short_passage"


def _sanitize_jp_ruby_segments(raw_segments: Any, plain_text: str) -> list[dict[str, str]]:
    """Keep ruby strictly on kanji-bearing segments; fall back to plain text if malformed."""
    plain = _normalize_jp_shinjitai(str(plain_text or ""))
    if not plain:
        return []
    if not isinstance(raw_segments, list):
        return [{"text": plain, "ruby": ""}]
    segments: list[dict[str, str]] = []
    for seg in raw_segments:
        if not isinstance(seg, dict):
            return [{"text": plain, "ruby": ""}]
        txt = _normalize_jp_shinjitai(str(seg.get("text", "")))
        if not txt:
            continue
        ruby = str(seg.get("ruby", "")).strip()
        if not _KANJI_CHAR_RE.search(txt) or _ASCII_WORD2_RE.search(ruby):
            ruby = ""
        segments.append({"text": txt, "ruby": ruby})
    if not segments:
        return [{"text": plain, "ruby": ""}]
    if "".join(s["text"] for s in segments).replace(" ", "") != plain.replace(" ", ""):
        return [{"text": plain, "ruby": ""}]
    return segments


def extract_recent_jp_vocab_history(
    recent_packs: Sequence[dict[str, Any]] | None,
    limit: int = 60,
) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for pack in recent_packs or ():
        if not isinstance(pack, dict):
            continue
        for item in pack.get("jp_vocab") or ():
            if not isinstance(item, dict):
                continue
            key = str(item.get("target_word") or item.get("sentence_jp") or "").strip()
            if not key or key in seen:
                continue
            seen.add(key)
            out.append(key)
            if len(out) >= limit:
                return out
    return out


def extract_recent_jp_reading_history(
    recent_packs: Sequence[dict[str, Any]] | None,
    limit: int = 14,
) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for pack in recent_packs or ():
        if not isinstance(pack, dict):
            continue
        rd = pack.get("jp_reading")
        if not isinstance(rd, dict):
            continue
        title = str(rd.get("title") or "").strip()
        if not title or title in seen:
            continue
        seen.add(title)
        out.append(title)
        if len(out) >= limit:
            return out
    return out


def extract_recent_jp_qr_history(
    recent_packs: Sequence[dict[str, Any]] | None,
    limit: int = 30,
) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for pack in recent_packs or ():
        if not isinstance(pack, dict):
            continue
        for item in pack.get("jp_quick_response") or ():
            if not isinstance(item, dict):
                continue
            prompt = str(item.get("prompt_jp") or "").strip()
            if not prompt or prompt in seen:
                continue
            seen.add(prompt)
            out.append(prompt)
            if len(out) >= limit:
                return out
    return out


def _select_jp_grammar_matrix(
    run_date: str,
    japanese_week: int = 1,
    japanese_level: str = "N5-starter",
) -> dict[str, list[dict[str, Any]]]:
    """Deterministically assign 8 strictly non-overlapping grammar targets allowed for the active JLPT stage."""
    stage = resolve_jp_stage(japanese_level, japanese_week)
    tier = stage["tier"]
    week = int(stage["week"])
    if tier == "N3":
        eligible = [t for t in _JP_GRAMMAR_TARGETS if t.get("tier") == "N3"] + [
            t for t in _JP_GRAMMAR_TARGETS if t.get("tier") == "N4"
        ]
    elif tier == "N4":
        eligible = [t for t in _JP_GRAMMAR_TARGETS if t.get("tier") == "N4"] + [
            t for t in _JP_GRAMMAR_TARGETS if t.get("tier", "N5") == "N5" and int(t.get("min_week", 1)) >= 3
        ]
    else:
        eligible = [t for t in _JP_GRAMMAR_TARGETS if t.get("tier", "N5") == "N5" and int(t.get("min_week", 1)) <= week]
    n = len(eligible)
    try:
        ordinal = date.fromisoformat(str(run_date).strip()[:10]).toordinal()
    except (TypeError, ValueError):
        ordinal = _pick_index(f"{run_date}-jp-grammar-{stage['stage_key']}", max(1, n))
    start = (ordinal * 7) % n
    stride = next((s for s in (5, 3, 7, 11, 13) if math.gcd(s, n) == 1), 1)
    picked = [eligible[(start + i * stride) % n] for i in range(min(8, n))]
    return {
        "jp_translation": picked[0:2],
        "jp_builder": picked[2:5],
        "jp_particle_cloze": picked[5:8],
    }


def extract_jp_cooldown_words(
    recent_packs: Sequence[dict[str, Any]] | None,
    top_k: int = 18,
) -> list[str]:
    """Extract top overused kanji/katakana content words from up to 30 days of JP drills."""
    counts: Counter[str] = Counter()
    for pack in recent_packs or ():
        if not isinstance(pack, dict):
            continue
        for section in ("jp_translation", "jp_builder", "jp_particle_cloze"):
            for item in pack.get(section) or ():
                if not isinstance(item, dict):
                    continue
                _, jp_txt, _ = _jp_section_text_triple(section, item)
                if not jp_txt:
                    continue
                # Deduplicate tokens within a single sentence so one compound doesn't skew frequency.
                for tok in set(_JP_CONTENT_TOKEN_RE.findall(jp_txt)):
                    if tok in _JP_COOLDOWN_STOP_WORDS:
                        continue
                    counts[tok] += 1
    if not counts:
        return []
    repeated = [(w, c) for w, c in counts.items() if c >= 2]
    ranked = sorted(repeated, key=lambda kv: (-kv[1], kv[0]))
    if len(ranked) < 5:
        ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [w for w, _ in ranked[: max(1, int(top_k))]]


_JP_SHINJITAI_COMPOUNDS: tuple[tuple[str, str], ...] = (
    ("展览", "展覧"),
    ("美术馆", "美術館"),
    ("图书馆", "図書館"),
    ("电车", "電車"),
    ("每周", "毎週"),
    ("上周", "先週"),
    ("下周", "来週"),
    ("本周", "今週"),
    ("今周", "今週"),
    ("时间", "時間"),
    ("决定", "決定"),
    ("换乘", "乗換"),
)

_JP_SHINJITAI_TRANS = str.maketrans({
    "览": "覧", "馆": "館", "术": "術", "电": "電", "车": "車", "图": "図", "书": "書",
    "习": "習", "语": "語", "时": "時", "间": "間", "钟": "鐘", "买": "買", "卖": "売",
    "听": "聴", "说": "説", "话": "話", "读": "読", "请": "請", "谢": "謝", "对": "対",
    "关": "関", "进": "進", "开": "開", "问": "問", "门": "門", "飞": "飛", "饭": "飯",
    "鱼": "魚", "鸟": "鳥", "马": "馬", "长": "長", "红": "紅", "蓝": "藍", "绿": "緑",
    "气": "気", "风": "風", "阳": "陽", "脑": "脳", "网": "網", "软": "軟", "经": "経",
    "济": "済", "资": "資", "历": "歴", "练": "練", "试": "試", "错": "錯", "题": "題",
    "选": "選", "补": "補", "译": "訳", "词": "詞", "义": "義", "让": "譲", "给": "給",
    "个": "個", "东": "東", "业": "業", "两": "両", "严": "厳", "临": "臨", "举": "挙",
    "乐": "楽", "产": "産", "亲": "親", "亿": "億", "仅": "僅", "价": "価", "伟": "偉",
    "华": "華", "单": "単", "卫": "衛", "厅": "庁", "压": "圧", "县": "県", "发": "発",
    "变": "変", "员": "員", "响": "響", "园": "園", "围": "囲", "团": "団", "圆": "円",
    "场": "場", "坏": "壊", "块": "塊", "坚": "堅", "报": "報", "扩": "拡", "扫": "掃",
    "护": "護", "拥": "擁", "择": "択", "挂": "掛", "换": "換", "损": "損", "摇": "揺",
    "摄": "撮", "无": "無", "显": "顕", "晓": "暁", "暂": "暫", "杀": "殺", "杂": "雑",
    "权": "権", "极": "極", "构": "構", "标": "標", "树": "樹", "样": "様", "档": "檔",
    "桥": "橋", "梦": "夢", "检": "検", "欢": "歓", "岁": "歳", "归": "帰", "毕": "畢",
    "汉": "漢", "汤": "湯", "泽": "沢", "洁": "潔", "测": "測", "浓": "濃", "涂": "塗",
    "涌": "湧", "润": "潤", "涨": "漲", "渐": "漸", "游": "遊", "满": "満", "灭": "滅",
    "灵": "霊", "灾": "災", "烟": "煙", "烦": "煩", "烧": "焼", "热": "熱", "爱": "愛",
    "现": "現", "环": "環", "疗": "療", "监": "監", "矿": "鉱", "码": "碼", "确": "確",
    "离": "離", "种": "種", "积": "積", "稳": "穏", "穷": "窮", "竞": "競", "笔": "筆",
    "筑": "築", "签": "簽", "简": "簡", "篮": "籃", "类": "類", "粮": "糧", "紧": "緊",
    "约": "約", "级": "級", "纪": "紀", "纯": "純", "纲": "綱", "纳": "納", "纵": "縦",
    "纷": "紛", "纸": "紙", "线": "線", "组": "組", "细": "細", "织": "織", "终": "終",
    "结": "結", "绕": "繞", "绘": "絵", "绝": "絶", "统": "統", "继": "継", "绩": "績",
    "绪": "緒", "续": "続", "维": "維", "综": "総", "缓": "緩", "编": "編", "缘": "縁",
    "缩": "縮", "罗": "羅", "罚": "罰", "罢": "罷", "职": "職", "联": "連", "聪": "聡",
    "肃": "粛", "肠": "腸", "肤": "膚", "胜": "勝", "脉": "脈", "脏": "臓", "脸": "顔",
    "舰": "艦", "艰": "艱", "艺": "芸", "节": "節", "范": "範", "荣": "栄", "药": "薬",
    "获": "獲", "营": "営", "藏": "蔵", "虑": "慮", "见": "見", "观": "観", "规": "規",
    "视": "視", "觉": "覚", "计": "計", "订": "訂", "认": "認", "讨": "討", "训": "訓",
    "议": "議", "讯": "訊", "记": "記", "讲": "講", "许": "許", "论": "論", "设": "設",
    "访": "訪", "证": "証", "评": "評", "识": "識", "诉": "訴", "诊": "診", "诗": "詩",
    "诚": "誠", "诞": "誕", "该": "該", "详": "詳", "误": "誤", "诱": "誘", "课": "課",
    "谁": "誰", "调": "調", "谅": "諒", "谈": "談", "谋": "謀", "谜": "謎", "谨": "謹",
    "谱": "譜", "贝": "貝", "负": "負", "贡": "貢", "财": "財", "责": "責", "贤": "賢",
    "败": "敗", "账": "帳", "货": "貨", "质": "質", "贫": "貧", "购": "購", "贵": "貴",
    "贷": "貸", "贸": "貿", "费": "費", "贺": "賀", "赏": "賞", "赐": "賜", "赔": "賠",
    "赖": "頼", "赛": "賽", "赞": "賛", "赠": "贈", "趋": "趨", "跃": "躍", "轨": "軌",
    "转": "転", "轮": "輪", "轻": "軽", "载": "載", "较": "較", "辅": "輔", "辆": "両",
    "辈": "輩", "辉": "輝", "输": "輸", "边": "辺", "达": "達", "迁": "遷", "过": "過",
    "迈": "邁", "运": "運", "还": "還", "远": "遠", "违": "違", "连": "連", "迟": "遅",
    "迹": "跡", "适": "適", "逊": "遜", "递": "逓", "遗": "遺", "邮": "郵", "邻": "隣",
    "释": "釈", "鉴": "鑑", "针": "針", "钢": "鋼", "铁": "鉄", "铜": "銅", "银": "銀",
    "锁": "鎖", "锅": "鍋", "锋": "鋒", "锐": "鋭", "键": "鍵", "镜": "鏡", "闪": "閃",
    "闭": "閉", "闲": "閑", "闻": "聞", "阁": "閣", "阅": "閲", "队": "隊", "阴": "陰",
    "阵": "陣", "阶": "階", "际": "際", "陆": "陸", "陈": "陳", "险": "険", "隐": "隠",
    "难": "難", "雾": "霧", "页": "頁", "顶": "頂", "项": "項", "顺": "順", "须": "須",
    "顾": "顧", "顿": "頓", "颁": "頒", "预": "予", "领": "領", "颇": "頗", "频": "頻",
    "颗": "顆", "颜": "顔", "额": "額", "饥": "飢", "饮": "飲", "饰": "飾", "饱": "飽",
    "饼": "餅", "饿": "餓", "驱": "駆", "驻": "駐", "驾": "駕", "验": "験", "骑": "騎",
    "骗": "騙", "鲜": "鮮", "鸡": "鶏", "鸣": "鳴", "盐": "塩", "齐": "斉", "齿": "歯",
    "龄": "齢", "龙": "竜", "龟": "亀",
})


def _normalize_jp_shinjitai(text: str) -> str:
    """Convert unambiguous Simplified-Chinese-only characters/compounds into Japanese Shinjitai."""
    out = str(text or "")
    if not out:
        return out
    for sc, jp in _JP_SHINJITAI_COMPOUNDS:
        if sc in out:
            out = out.replace(sc, jp)
    return out.translate(_JP_SHINJITAI_TRANS)


def _normalize_jp_prompt_key(text: str) -> str:
    """Normalize a Chinese jp_translation prompt for lightweight exact-key matching."""
    cleaned = _WS_RE.sub("", str(text or "").strip())
    return _JP_PROMPT_TAIL_RE.sub("", cleaned)


def _normalize_jp_skeleton(text: str) -> str:
    """Strip ruby/parenthetical notes, punctuation, spaces, and polite endings for Japanese similarity."""
    cleaned = _JP_RUBY_PAREN_RE.sub("", str(text or ""))
    cleaned = _JP_NOISE_RE.sub("", cleaned)
    stripped = _JP_POLITE_TAIL_RE.sub("", cleaned)
    return stripped if len(stripped) >= 4 else cleaned


def _normalize_cn_skeleton(text: str) -> str:
    cleaned = _JP_RUBY_PAREN_RE.sub("", str(text or ""))
    cleaned = _JP_NOISE_RE.sub("", cleaned)
    return _JP_PROMPT_TAIL_RE.sub("", cleaned)


def _char_ngrams(text: str, n: int) -> set[str]:
    if not text:
        return set()
    if len(text) < n:
        return {text}
    return {text[i : i + n] for i in range(len(text) - n + 1)}


def _char_jaccard(a: str, b: str, n: int = 2) -> float:
    sa = _char_ngrams(a, n)
    sb = _char_ngrams(b, n)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _jp_pair_similarity(cand_cn: str, cand_jp: str, other_cn: str, other_jp: str) -> float:
    """Return the highest normalized similarity score across Japanese and Chinese text."""
    score = 0.0
    na, nb = _normalize_jp_skeleton(cand_jp), _normalize_jp_skeleton(other_jp)
    if na and nb:
        score = max(
            score,
            _char_jaccard(na, nb, 2),
            _char_jaccard(na, nb, 3),
            SequenceMatcher(None, na, nb).ratio(),
        )
    ca, cb = _normalize_cn_skeleton(cand_cn), _normalize_cn_skeleton(other_cn)
    if ca and cb:
        score = max(
            score,
            _char_jaccard(ca, cb, 2),
            SequenceMatcher(None, ca, cb).ratio(),
        )
    return score


def _is_jp_near_duplicate(
    cand_cn: str,
    cand_jp: str,
    other_cn: str,
    other_jp: str,
    *,
    cand_casual: str = "",
    other_casual: str = "",
) -> bool:
    """Detect exact or near-duplicate Japanese/Chinese sentence pairs (spaceless char n-grams + SequenceMatcher)."""
    ck, ok = _normalize_jp_prompt_key(cand_cn), _normalize_jp_prompt_key(other_cn)
    if ck and ok and ck == ok:
        return True
    jp_pairs = [(cand_jp, other_jp)]
    if cand_casual and other_casual:
        jp_pairs.append((cand_casual, other_casual))
    if cand_casual and other_jp:
        jp_pairs.append((cand_casual, other_jp))
    if cand_jp and other_casual:
        jp_pairs.append((cand_jp, other_casual))
    for ja, jb in jp_pairs:
        na, nb = _normalize_jp_skeleton(ja), _normalize_jp_skeleton(jb)
        min_len = min(len(na), len(nb))
        if not na or not nb or min_len < 6:
            continue
        j2 = _char_jaccard(na, nb, 2)
        j3 = _char_jaccard(na, nb, 3)
        seq = SequenceMatcher(None, na, nb).ratio()
        seq_thresh = _JP_SHORT_SEQ_THRESHOLD if min_len <= 9 else _JP_SEQ_THRESHOLD
        seq_hit = seq >= seq_thresh and (min_len > 9 or seq >= 0.78 or j2 >= 0.25)
        if j2 >= _JP_CHAR2_JACCARD_THRESHOLD or j3 >= _JP_CHAR3_JACCARD_THRESHOLD or seq_hit:
            return True
    ca, cb = _normalize_cn_skeleton(cand_cn), _normalize_cn_skeleton(other_cn)
    if ca and cb and min(len(ca), len(cb)) >= 6:
        if (
            _char_jaccard(ca, cb, 2) >= _CN_CHAR2_JACCARD_THRESHOLD
            or SequenceMatcher(None, ca, cb).ratio() >= _CN_SEQ_THRESHOLD
        ):
            return True
    return False


def _jp_cloze_filled_text(entry: dict[str, Any]) -> str:
    tpl = str(entry.get("template_jp", "")).strip()
    for blank in entry.get("blanks") or ():
        if isinstance(blank, dict):
            tpl = tpl.replace("___", str(blank.get("answer", "")).strip(), 1)
    return tpl.replace("___", "").strip()


def _jp_builder_joined_text(entry: dict[str, Any]) -> str:
    prefix = str(entry.get("prefix_jp", "")).strip()
    chunks = "".join(str(c).strip() for c in (entry.get("chunks") or []) if str(c).strip())
    suffix = str(entry.get("suffix_jp", "")).strip()
    return f"{prefix}{chunks}{suffix}"


def _jp_section_text_triple(section: str, entry: dict[str, Any]) -> tuple[str, str, str]:
    cn = str(entry.get("cn_prompt", "")).strip()
    if section == "jp_builder":
        return cn, _jp_builder_joined_text(entry), ""
    if section == "jp_particle_cloze":
        return cn, _jp_cloze_filled_text(entry), ""
    polite = str(entry.get("polite_jp", "")).strip()
    casual = str(entry.get("casual_jp", "")).strip()
    return cn, polite, casual


def _coerce_jp_history(
    recent_jp_history: Sequence[dict[str, str]] | None = None,
    recent_jp_prompts: Sequence[str] | None = None,
    *extra_histories: Sequence[dict[str, str]] | None,
) -> list[dict[str, str]]:
    """Normalize structured JP history records (across sections) and legacy cn_prompt strings."""
    entries: list[dict[str, str]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for seq in (recent_jp_history, *extra_histories):
        for raw in seq or ():
            if not isinstance(raw, dict):
                continue
            cn = str(raw.get("cn_prompt", "")).strip()
            jp = str(raw.get("polite_jp", "")).strip()
            cas = str(raw.get("casual_jp", "")).strip()
            if not cn and not jp and not cas:
                continue
            pair_key = (_normalize_jp_prompt_key(cn), _normalize_jp_skeleton(jp))
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)
            entries.append({"cn_prompt": cn, "polite_jp": jp, "casual_jp": cas})
    seen_cn = {_normalize_jp_prompt_key(e["cn_prompt"]) for e in entries if e["cn_prompt"]}
    for p in recent_jp_prompts or ():
        text = str(p or "").strip()
        key = _normalize_jp_prompt_key(text)
        if key and key not in seen_cn:
            seen_cn.add(key)
            entries.append({"cn_prompt": text, "polite_jp": "", "casual_jp": ""})
    return entries


def _build_jp_translation_pool() -> tuple[tuple[str, dict[str, Any]], ...]:
    pool: list[tuple[str, dict[str, Any]]] = []
    seen_pool: set[str] = set()
    sources = [
        item
        for bank in _JAPANESE_FALLBACK_BANK
        for item in (bank.get("jp_translation") or ())
    ] + list(_JP_TRANSLATION_EXTRA_FALLBACK)
    for item in sources:
        if not isinstance(item, dict):
            continue
        k = _normalize_jp_prompt_key(str(item.get("cn_prompt", "")))
        if not k or k in seen_pool:
            continue
        seen_pool.add(k)
        pool.append((k, item))
    return tuple(pool)


_JP_TRANSLATION_POOL: tuple[tuple[str, dict[str, Any]], ...] = _build_jp_translation_pool()


def extract_recent_jp_history(
    recent_packs: Sequence[dict[str, Any]] | None,
    limit: int = 84,
) -> list[dict[str, str]]:
    """Extract unified, deduplicated recent records across jp_translation, jp_builder, and jp_particle_cloze."""
    records: list[dict[str, str]] = []
    for pack in recent_packs or ():
        if not isinstance(pack, dict):
            continue
        for section in ("jp_translation", "jp_builder", "jp_particle_cloze"):
            for item in pack.get(section) or ():
                if not isinstance(item, dict):
                    continue
                cn, jp, cas = _jp_section_text_triple(section, item)
                if not cn and not jp:
                    continue
                if any(
                    _is_jp_near_duplicate(
                        cn, jp, r["cn_prompt"], r["polite_jp"], cand_casual=cas, other_casual=r["casual_jp"]
                    )
                    for r in records
                ):
                    continue
                records.append({"cn_prompt": cn, "polite_jp": jp, "casual_jp": cas})
                if len(records) >= limit:
                    return records
    return records


def _select_deduped_jp_pool_items(
    pool: Sequence[dict[str, Any]],
    count: int,
    seed: str,
    ref_items: Sequence[dict[str, str]],
    text_extractor: Callable[[dict[str, Any]], tuple[str, str, str]],
) -> list[dict[str, Any]]:
    """Greedily pick non-duplicate items with lowest max similarity (ties broken by date-seeded rotation)."""
    if count <= 0 or not pool:
        return []
    pool_len = len(pool)
    start = _pick_index(seed, pool_len)
    refs: list[dict[str, str]] = list(ref_items)
    used_keys: set[str] = {
        k for r in refs if (k := _normalize_jp_prompt_key(r.get("cn_prompt", "")))
    }
    used_indices: set[int] = set()
    selected: list[dict[str, Any]] = []

    def _max_sim(cn: str, jp: str) -> float:
        if not refs:
            return 0.0
        return max(_jp_pair_similarity(cn, jp, r["cn_prompt"], r["polite_jp"]) for r in refs)

    def _is_dup(cn: str, jp: str, cas: str) -> bool:
        return any(
            _is_jp_near_duplicate(
                cn, jp, r["cn_prompt"], r["polite_jp"], cand_casual=cas, other_casual=r["casual_jp"]
            )
            for r in refs
        )

    # Pass 1: strictly non-duplicate items, minimizing similarity against history + today's selected pool.
    while len(selected) < count:
        best_idx: int | None = None
        best_score = float("inf")
        for offset in range(pool_len):
            idx = (start + offset) % pool_len
            if idx in used_indices:
                continue
            item = pool[idx]
            cn, jp, cas = text_extractor(item)
            k = _normalize_jp_prompt_key(cn)
            if (k and k in used_keys) or _is_dup(cn, jp, cas):
                continue
            sim = _max_sim(cn, jp)
            if sim < best_score:
                best_score = sim
                best_idx = idx
                if sim == 0.0:
                    break
        if best_idx is None:
            break
        used_indices.add(best_idx)
        item = pool[best_idx]
        cn, jp, cas = text_extractor(item)
        if k := _normalize_jp_prompt_key(cn):
            used_keys.add(k)
        selected.append(item)
        refs.append({"cn_prompt": cn, "polite_jp": jp, "casual_jp": cas})

    # Pass 2: if saturated, pick least-similar remaining unused candidates.
    while len(selected) < count:
        best_idx = None
        best_score = float("inf")
        for offset in range(pool_len):
            idx = (start + offset) % pool_len
            if idx in used_indices:
                continue
            item = pool[idx]
            cn, jp, _ = text_extractor(item)
            k = _normalize_jp_prompt_key(cn)
            if k and k in used_keys:
                continue
            sim = _max_sim(cn, jp)
            if sim < best_score:
                best_score = sim
                best_idx = idx
        if best_idx is None:
            break
        used_indices.add(best_idx)
        item = pool[best_idx]
        cn, jp, cas = text_extractor(item)
        if k := _normalize_jp_prompt_key(cn):
            used_keys.add(k)
        selected.append(item)
        refs.append({"cn_prompt": cn, "polite_jp": jp, "casual_jp": cas})

    return copy.deepcopy(selected)


def _pick_deduped_jp_translations(
    run_date: str,
    recent_jp_prompts: Sequence[str] | None,
    default_items: list[dict[str, Any]],
    count: int = 2,
    *,
    japanese_week: int = 1,
    japanese_level: str = "N5-starter",
    recent_jp_history: Sequence[dict[str, str]] | None = None,
    existing_items: Sequence[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Select jp_translation fallback items matching stage while avoiding exact/near-duplicates."""
    if count <= 0:
        return []
    stage = resolve_jp_stage(japanese_level, japanese_week)
    week = int(stage["week"])
    history = _coerce_jp_history(recent_jp_history, recent_jp_prompts)
    week_defaults = [
        item
        for item in (default_items or ())
        if isinstance(item, dict) and int(item.get("min_week", 1) or 1) <= week
    ]
    if not _JP_TRANSLATION_POOL:
        return copy.deepcopy((week_defaults or default_items)[:count])
    n5_week_pool = [
        item
        for _, item in _JP_TRANSLATION_POOL
        if int(item.get("min_week", 1) or 1) <= week
    ] or [item for _, item in _JP_TRANSLATION_POOL]
    week_pool = (
        list(_JP_N4_TRANSLATION_FALLBACK) + n5_week_pool
        if stage["tier"] in ("N4", "N3")
        else n5_week_pool
    )
    if not history and not existing_items and len(week_defaults) >= count:
        return copy.deepcopy(week_defaults[:count])
    refs = list(history)
    for ex in existing_items or ():
        if isinstance(ex, dict):
            cn, jp, cas = _jp_section_text_triple("jp_translation", ex)
            refs.append({"cn_prompt": cn, "polite_jp": jp, "casual_jp": cas})
    return _select_deduped_jp_pool_items(
        week_pool,
        count,
        f"{run_date}-jp-trans",
        refs,
        lambda item: _jp_section_text_triple("jp_translation", item),
    )


def _normalize_jp_quick_response(
    raw_qr: Any,
    fallback_pool: Sequence[dict[str, Any]],
    seed: str,
    recent_qr_history: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    blocked = {str(x).strip() for x in (recent_qr_history or ()) if str(x).strip()}
    accepted: list[dict[str, Any]] = []
    seen_prompts: set[str] = set()

    def _clean(entry: Any, *, check_blocked: bool) -> dict[str, Any] | None:
        if not isinstance(entry, dict):
            return None
        prompt_jp = _normalize_jp_shinjitai(str(entry.get("prompt_jp", "")).strip())
        if not prompt_jp or _ASCII_WORD2_RE.search(prompt_jp) or not _TWO_KANA_RE.search(prompt_jp):
            return None
        if prompt_jp in seen_prompts or (check_blocked and prompt_jp in blocked):
            return None
        if check_blocked and any(_is_jp_near_duplicate("", prompt_jp, "", prev) for prev in seen_prompts):
            return None
        opts_raw = entry.get("options")
        if not isinstance(opts_raw, list) or len(opts_raw) != 3:
            return None
        opts = [_normalize_jp_shinjitai(str(o).strip()) for o in opts_raw if str(o).strip()]
        if len(opts) != 3 or len(set(opts)) != 3:
            return None
        if any(_ASCII_WORD2_RE.search(o) for o in opts):
            return None
        kana_raw = entry.get("options_kana")
        opts_kana = (
            [str(k).strip() or opts[i] for i, k in enumerate(kana_raw[:3])]
            if isinstance(kana_raw, list) and len(kana_raw) == 3
            else list(opts)
        )
        try:
            ans_idx = int(entry.get("answer_index", 0))
        except (TypeError, ValueError):
            return None
        if ans_idx not in (0, 1, 2):
            return None
        gender = "male" if str(entry.get("speaker_gender", "")).strip().lower() == "male" else "female"
        return {
            "speaker_gender": gender,
            "prompt_jp": prompt_jp,
            "prompt_kana": str(entry.get("prompt_kana") or prompt_jp).strip(),
            "prompt_cn": str(entry.get("prompt_cn") or "").strip(),
            "options": opts,
            "options_kana": opts_kana,
            "answer_index": ans_idx,
            "explanation_cn": str(entry.get("explanation_cn") or "").strip(),
        }

    if isinstance(raw_qr, list):
        for entry in raw_qr:
            item = _clean(entry, check_blocked=True)
            if item is not None:
                seen_prompts.add(item["prompt_jp"])
                accepted.append(item)
                if len(accepted) >= 3:
                    break
    if len(accepted) < 3:
        pool = list(fallback_pool or _JP_QUICK_RESPONSE_FALLBACK_BY_TIER["N5"])
        if pool:
            offset = _pick_index(f"{seed}-qr-fb", len(pool))
            rotated = pool[offset:] + pool[:offset]
            for check_blk in (True, False):
                if len(accepted) >= 3:
                    break
                for fb_entry in rotated:
                    item = _clean(fb_entry, check_blocked=check_blk)
                    if item is not None:
                        seen_prompts.add(item["prompt_jp"])
                        accepted.append(item)
                        if len(accepted) >= 3:
                            break
    return shuffle_mcq_batch_balanced(accepted[:3], seed=f"{seed}-jp-qr")


def _normalize_jp_vocab(
    raw_vocab: Any,
    fallback_pool: Sequence[dict[str, Any]],
    seed: str,
    *,
    stage: dict[str, Any],
    recent_vocab_history: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    blocked = {str(x).strip() for x in (recent_vocab_history or ()) if str(x).strip()}
    kr_items: list[dict[str, Any]] = []
    cv_items: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    def _clean(entry: Any, *, check_blocked: bool) -> dict[str, Any] | None:
        if not isinstance(entry, dict):
            return None
        kind = str(entry.get("kind", "")).strip()
        if kind not in ("kanji_reading", "context_vocab"):
            return None
        sent = _normalize_jp_shinjitai(str(entry.get("sentence_jp", "")).strip())
        if not sent or _ASCII_WORD2_RE.search(sent):
            return None
        opts_raw = entry.get("options")
        if not isinstance(opts_raw, list) or len(opts_raw) != 4:
            return None
        opts = [_normalize_jp_shinjitai(str(o).strip()) for o in opts_raw if str(o).strip()]
        if len(opts) != 4 or len(set(opts)) != 4:
            return None
        try:
            ans_idx = int(entry.get("answer_index", 0))
        except (TypeError, ValueError):
            return None
        if ans_idx not in (0, 1, 2, 3):
            return None
        if kind == "kanji_reading":
            target = _normalize_jp_shinjitai(str(entry.get("target_word", "")).strip())
            if not target or not _KANJI_CHAR_RE.search(target) or target not in sent:
                return None
            if "<ruby" in sent.lower() or not all(_PURE_KANA_OPT_RE.match(o) for o in opts):
                return None
            dedupe_key = target
        else:
            norm_sent = re.sub(r"[\(（][\s　_＿]*[\)）]", "（　）", sent)
            if "（　）" not in norm_sent:
                return None
            sent = norm_sent
            target = ""
            dedupe_key = sent
        if dedupe_key in seen_keys or (check_blocked and dedupe_key in blocked):
            return None
        return {
            "kind": kind,
            "sentence_jp": sent,
            "target_word": target,
            "options": opts,
            "answer_index": ans_idx,
            "explanation_cn": str(entry.get("explanation_cn", "")).strip(),
        }

    if isinstance(raw_vocab, list):
        for entry in raw_vocab:
            item = _clean(entry, check_blocked=True)
            if item is None:
                continue
            key = item["target_word"] or item["sentence_jp"]
            if item["kind"] == "kanji_reading" and len(kr_items) < 2:
                seen_keys.add(key)
                kr_items.append(item)
            elif item["kind"] == "context_vocab" and len(cv_items) < 2:
                seen_keys.add(key)
                cv_items.append(item)

    tier_pool = list(fallback_pool or _JP_VOCAB_FALLBACK_BY_TIER["N5"])
    if stage["tier"] == "N5":
        week = int(stage["week"])
        eligible_pool = [x for x in tier_pool if int(x.get("min_week", 1) or 1) <= week] or tier_pool
    else:
        eligible_pool = tier_pool
    offset = _pick_index(f"{seed}-vocab-fb", max(1, len(eligible_pool)))
    rotated = eligible_pool[offset:] + eligible_pool[:offset]
    for check_blk in (True, False):
        if len(kr_items) >= 2 and len(cv_items) >= 2:
            break
        for fb_entry in rotated:
            kind = str(fb_entry.get("kind", "")).strip()
            if kind == "kanji_reading" and len(kr_items) >= 2:
                continue
            if kind == "context_vocab" and len(cv_items) >= 2:
                continue
            item = _clean(fb_entry, check_blocked=check_blk)
            if item is None:
                continue
            seen_keys.add(item["target_word"] or item["sentence_jp"])
            if kind == "kanji_reading":
                kr_items.append(item)
            else:
                cv_items.append(item)

    return shuffle_mcq_batch_balanced(kr_items[:2] + cv_items[:2], seed=f"{seed}-jp-vocab")


def _normalize_jp_reading(
    raw_reading: Any,
    fallback_pool: Sequence[dict[str, Any]],
    seed: str,
    *,
    expected_mode: str,
    stage: dict[str, Any],
    recent_reading_history: Sequence[str] | None = None,
) -> dict[str, Any]:
    blocked = {str(x).strip() for x in (recent_reading_history or ()) if str(x).strip()}

    def _clean(entry: Any) -> dict[str, Any] | None:
        if not isinstance(entry, dict):
            return None
        title = _normalize_jp_shinjitai(str(entry.get("title", "")).strip())
        body_jp = _normalize_jp_shinjitai(str(entry.get("body_jp", "")).strip())
        if not title or not body_jp or len(body_jp) < 35 or len(body_jp) > 360:
            return None
        if len(re.findall(r"[A-Za-z]{4,}", body_jp)) > 4:
            return None
        task_type = str(entry.get("task_type") or expected_mode).strip()
        if task_type not in ("short_passage", "info_retrieval"):
            task_type = expected_mode
        segments = _sanitize_jp_ruby_segments(entry.get("segments"), body_jp)
        info_rows: list[dict[str, Any]] = []
        if task_type == "info_retrieval" and isinstance(entry.get("info_rows"), list):
            for row in entry["info_rows"][:6]:
                if not isinstance(row, dict):
                    continue
                lbl = _normalize_jp_shinjitai(str(row.get("label", "")).strip())
                val = _normalize_jp_shinjitai(str(row.get("value", "")).strip())
                if not lbl or not val:
                    continue
                info_rows.append(
                    {
                        "label": lbl,
                        "value": val,
                        "segments": _sanitize_jp_ruby_segments(row.get("segments"), val),
                    }
                )
        qs_raw = entry.get("questions")
        qs_clean: list[dict[str, Any]] = []
        if isinstance(qs_raw, list):
            for q in qs_raw[:2]:
                if not isinstance(q, dict):
                    continue
                qt = _normalize_jp_shinjitai(str(q.get("question", "")).strip())
                opts_raw = q.get("options")
                if not qt or not isinstance(opts_raw, list) or len(opts_raw) != 4:
                    continue
                opts = [_normalize_jp_shinjitai(str(o).strip()) for o in opts_raw if str(o).strip()]
                if len(opts) != 4 or len(set(opts)) != 4:
                    continue
                try:
                    ai = int(q.get("answer_index", 0))
                except (TypeError, ValueError):
                    continue
                if ai not in (0, 1, 2, 3):
                    continue
                qs_clean.append(
                    {
                        "question": qt,
                        "options": opts,
                        "answer_index": ai,
                        "evidence_quote": _normalize_jp_shinjitai(str(q.get("evidence_quote", "")).strip()),
                        "explanation_cn": str(q.get("explanation_cn", "")).strip(),
                    }
                )
        if len(qs_clean) != 2:
            return None
        return {
            "task_type": task_type,
            "title": title,
            "scene_cn": str(entry.get("scene_cn", "")).strip(),
            "body_jp": body_jp,
            "segments": segments,
            "info_rows": info_rows,
            "translation_cn": str(entry.get("translation_cn", "")).strip(),
            "questions": shuffle_mcq_batch_balanced(qs_clean, seed=f"{seed}-jp-read"),
        }

    cleaned = _clean(raw_reading)
    if cleaned is not None and cleaned["title"] not in blocked:
        return cleaned

    pool = list(fallback_pool or _JP_READING_FALLBACK_BY_TIER["N5"])
    mode_pool = [r for r in pool if r.get("task_type") == expected_mode] or pool
    offset = _pick_index(f"{seed}-read-fb", len(mode_pool))
    rotated = mode_pool[offset:] + mode_pool[:offset]
    for fb_entry in rotated:
        if str(fb_entry.get("title", "")).strip() not in blocked:
            cand = _clean(fb_entry)
            if cand is not None:
                return cand
    return _clean(rotated[0]) or copy.deepcopy(rotated[0])


def fallback_study_pack(
    run_date: str,
    japanese_level: str = "N5-starter",
    japanese_week: int = 1,
    recent_jp_prompts: Sequence[str] | None = None,
    recent_jp_history: Sequence[dict[str, str]] | None = None,
    recent_phonetics_history: Sequence[tuple[str, str]] | None = None,
    recent_jp_vocab_history: Sequence[str] | None = None,
    recent_jp_reading_history: Sequence[str] | None = None,
    recent_jp_qr_history: Sequence[str] | None = None,
) -> dict[str, Any]:
    week = min(4, max(1, int(japanese_week or 1)))
    en_idx = _pick_index(run_date, len(_ENGLISH_FALLBACK_BANK))
    jp_idx = _pick_index(f"{run_date}-jp", len(_JAPANESE_FALLBACK_BANK))
    en = copy.deepcopy(_ENGLISH_FALLBACK_BANK[en_idx])
    en["listening_blanks"] = []
    en["listening_quiz"] = shuffle_mcq_batch_balanced(
        [
            {
                **q,
                "question": _canonicalize_question_tag(str(q.get("question", "")), "listening")[1],
            }
            for q in (en.get("listening_quiz") or [])
        ],
        seed=f"{run_date}-fb-listen",
    )

    reading_type = select_en_reading_task_type(run_date)
    reading_pool = (
        _READING_PASSAGE_DAILY_LIFE_FALLBACK
        if reading_type == "daily_life"
        else _READING_PASSAGE_ACADEMIC_FALLBACK
    )
    reading_bundle = copy.deepcopy(
        reading_pool[_pick_index(f"{run_date}-rd-{reading_type}", len(reading_pool))]
    )
    en["reading_passage"] = reading_bundle["reading_passage"]
    en["writing_blocks"] = reading_bundle["writing_blocks"]
    en["reading_quiz"] = shuffle_mcq_batch_balanced(
        [
            {
                **q,
                "question": _canonicalize_question_tag(str(q.get("question", "")), "reading")[1],
            }
            for q in reading_bundle["reading_quiz"]
        ],
        seed=f"{run_date}-fb-read",
    )
    en["validation_status"] = "ok"
    task_type = select_en_writing_task_type(run_date)
    if task_type == "write_email":
        en["en_translation"] = copy.deepcopy(_EN_EMAIL_FALLBACK)
    else:
        en["en_translation"] = {
            **en["en_translation"],
            "task_type": "academic_discussion",
        }
    cw_reading_ref = _reading_passage_to_cw_source(en["reading_passage"])
    en["reading_word_completion"] = build_word_completion_drill(
        "",
        run_date,
        reading_text=cw_reading_ref,
    )
    en["en_sentence_builder"] = _normalize_en_sentence_builder(
        [], _EN_SENTENCE_BUILDER_FALLBACK, seed=run_date
    )
    interview_idx = _pick_index(f"{run_date}-interview", len(_SPEAKING_INTERVIEW_FALLBACK))
    en["speaking_interview"] = copy.deepcopy(_SPEAKING_INTERVIEW_FALLBACK[interview_idx])
    repeat_idx = _pick_index(f"{run_date}-repeat", len(_SPEAKING_REPEAT_FALLBACK_BANK))
    en["speaking_repeat"] = _normalize_speaking_repeat([], _SPEAKING_REPEAT_FALLBACK_BANK[repeat_idx])
    stage = resolve_jp_stage(japanese_level, japanese_week)
    week = int(stage["week"])
    tier = stage["tier"]
    tier_key = "N4" if tier in ("N4", "N3") else "N5"
    listening_mode = select_jp_listening_mode(run_date)
    reading_mode = select_jp_reading_mode(run_date)
    jp = copy.deepcopy(_JAPANESE_FALLBACK_BANK[jp_idx])
    used_refs = _coerce_jp_history(recent_jp_history, recent_jp_prompts)
    if tier in ("N4", "N3"):
        jp["jp_translation"] = _select_deduped_jp_pool_items(
            _JP_N4_TRANSLATION_FALLBACK,
            2,
            f"{run_date}-jp-trans-n4",
            used_refs,
            lambda item: _jp_section_text_triple("jp_translation", item),
        )
    else:
        jp["jp_translation"] = _pick_deduped_jp_translations(
            run_date,
            recent_jp_prompts,
            jp["jp_translation"],
            count=2,
            japanese_week=week,
            recent_jp_history=recent_jp_history,
        )
    for item in jp["jp_translation"]:
        cn, jp_txt, cas = _jp_section_text_triple("jp_translation", item)
        used_refs.append({"cn_prompt": cn, "polite_jp": jp_txt, "casual_jp": cas})
    jp["jp_phonetics"] = _select_deduped_jp_phonetics(
        run_date,
        recent_phonetics_history,
        count=3,
    ) or jp["jp_phonetics"]
    jp["jp_dialogue"]["level"] = f"{japanese_level} · W{week}" if tier == "N5" else stage["label"]
    if isinstance(jp["jp_dialogue"].get("questions"), list) and jp["jp_dialogue"]["questions"]:
        jp["jp_dialogue"]["questions"] = shuffle_mcq_batch_balanced(
            jp["jp_dialogue"]["questions"],
            seed=f"{run_date}-fb-jp-dlg",
        )
    builder_pool = _JP_N4_BUILDER_FALLBACK if tier in ("N4", "N3") else _JP_BUILDER_FALLBACK_BY_WEEK.get(week, _JP_BUILDER_FALLBACK_BY_WEEK[1])
    raw_fb_builder = _select_deduped_jp_pool_items(
        builder_pool,
        3,
        f"{run_date}-jp-builder",
        used_refs,
        lambda item: _jp_section_text_triple("jp_builder", item),
    )
    jp["jp_builder"] = _assign_jlpt_builder_options(raw_fb_builder, f"{run_date}-fb-jp-builder")
    for item in jp["jp_builder"]:
        cn, jp_txt, cas = _jp_section_text_triple("jp_builder", item)
        used_refs.append({"cn_prompt": cn, "polite_jp": jp_txt, "casual_jp": cas})
    cloze_pool = _JP_N4_CLOZE_FALLBACK if tier in ("N4", "N3") else _JP_CLOZE_FALLBACK_BY_WEEK.get(week, _JP_CLOZE_FALLBACK_BY_WEEK[1])
    raw_fb_cloze = _select_deduped_jp_pool_items(
        cloze_pool,
        3,
        f"{run_date}-jp-cloze",
        used_refs,
        lambda item: _jp_section_text_triple("jp_particle_cloze", item),
    )
    jp["jp_particle_cloze"] = _balance_jp_cloze_blanks(raw_fb_cloze, f"{run_date}-fb-jp-cloze")
    jp["jp_listening_mode"] = listening_mode
    jp["jp_quick_response"] = _normalize_jp_quick_response(
        None,
        _JP_QUICK_RESPONSE_FALLBACK_BY_TIER[tier_key],
        f"{run_date}-fb-qr",
        recent_qr_history=recent_jp_qr_history,
    )
    jp["jp_vocab"] = _normalize_jp_vocab(
        None,
        _JP_VOCAB_FALLBACK_BY_TIER[tier_key],
        f"{run_date}-fb-vocab",
        stage=stage,
        recent_vocab_history=recent_jp_vocab_history,
    )
    jp["jp_reading"] = _normalize_jp_reading(
        None,
        _JP_READING_FALLBACK_BY_TIER[tier_key],
        f"{run_date}-fb-reading",
        expected_mode=reading_mode,
        stage=stage,
        recent_reading_history=recent_jp_reading_history,
    )
    jp["jp_stage"] = stage
    return {
        "date": run_date,
        "source": "fallback",
        "japanese_level": japanese_level,
        "japanese_week": week,
        **en,
        **jp,
    }


def _call_gemini_with_fallback(
    config: AppConfig,
    api_key: str,
    prompt: str,
    *,
    temperature: float = 0.7,
    response_schema: dict[str, Any] | None = None,
    thinking_budget: int | None = None,
    thinking_level: str | None = None,
    timeout_seconds: int | None = None,
) -> tuple[dict[str, Any] | None, str]:
    return _llm_call_gemini_with_fallback(
        config,
        api_key,
        prompt,
        temperature=temperature,
        response_schema=response_schema,
        thinking_budget=thinking_budget,
        thinking_level=thinking_level,
        timeout_seconds=timeout_seconds,
        _json_caller=_call_gemini_json,
        _sleep_fn=time.sleep,
    )


def _invoke_gemini(
    config: AppConfig,
    api_key: str,
    prompt: str,
    *,
    temperature: float = 0.7,
    response_schema: dict[str, Any] | None = None,
    thinking_budget: int | None = None,
    thinking_level: str | None = None,
    timeout_seconds: int | None = None,
) -> tuple[dict[str, Any] | None, str]:
    try:
        return _call_gemini_with_fallback(
            config,
            api_key,
            prompt,
            temperature=temperature,
            response_schema=response_schema,
            thinking_budget=thinking_budget,
            thinking_level=thinking_level,
            timeout_seconds=timeout_seconds,
        )
    except TypeError:
        try:
            return _call_gemini_with_fallback(
                config,
                api_key,
                prompt,
                temperature=temperature,
                response_schema=response_schema,
                thinking_budget=thinking_budget,
            )
        except TypeError:
            return _call_gemini_with_fallback(config, api_key, prompt)


_OPTION_PREFIX_RE = re.compile(r"^(?:\(?[A-Da-d]\)?[.)、:：]\s*)+")
_POSITION_DEPENDENT_OPTION_RE = re.compile(
    r"(?:"
    r"\b(?:all|none|both|neither)\s+of\s+the\s+above\b"
    r"|\bboth\s+[A-D]\s+and\s+[A-D]\b"
    r"|\b(?:either|neither)\s+[A-D]\s+(?:or|nor)\s+[A-D]\b"
    r"|(?:以上|上述)(?:都|均|全|全部)(?:对|正确|不对|错误|不是|符合|不符合)"
    r"|[A-D]\s*(?:和|与|及)\s*[A-D]\s*(?:都|均|全部)"
    r")",
    re.I,
)
_EXPLANATION_NON_OPTION_PREFIX_RE = re.compile(
    r"(?:^|[^A-Za-z0-9_])(?:part|plan|section|vitamin|grade|type|step|class|group|"
    r"model|phase|tier|level|appendix|annex|room|gate|track|block|bus|blood|panel|"
    r"sector|hall|wing|zone|column|row|table|figure|fig|box|case|stage|wave|unit|"
    r"method|approach|version|edition|series|sample|cohort|team|station|route|area|"
    r"category|division|module)\s+$",
    re.I,
)
_EXPLANATION_LIST_SEP_RE = re.compile(r"(\s*(?:/|、|,|和|与|及)\s*)")
_CLAUSE_START_BEFORE_DOT_RE = re.compile(r"(?:^|[\n\r；;。!！?？：:】\|｜])\s*$")
_EXPLANATION_QUOTED_SPAN_RE = re.compile(r'("[^"\n]+"|“[^”\n]+”|「[^」\n]+」)')
_EXPLANATION_OPTION_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_/])(?P<prefix>(?:[Oo]ption|[Cc]hoice|[Aa]nswer|[Cc]hoose|[Ss]elect|[Ee]liminate)\s+|(?:选项|答案|错选|误选|错项|正确项|正解|排除|干扰项|选|第)\s*)(?P<plist>[A-D](?:(?:\s*(?:/|、|,|和|与|及)\s*)[A-D])*)(?![A-Za-z0-9_/])"
    r"|(?<![A-Za-z0-9_/])(?P<enumlist>[A-D](?:(?:\s*(?:/|、|,|和|与|及)\s*)[A-D])+)(?![A-Za-z0-9_/])"
    r"|(?<![A-Za-z0-9_])(?P<open>[\(（])(?P<parletter>[A-D])(?P<close>[\)）])"
    r"|(?<![A-Za-z0-9_])(?P<sletter>[A-D])(?P<suffix>\s*(?:项|选项|is\s+(?:the\s+)?correct|is\s+incorrect|is\s+wrong|正确|为正确|错误|不符|排除))"
    r"|(?<![A-Za-z0-9_])(?P<clletter>[A-D])(?P<clsuffix>\s*[:：]|\s*、|\s*\.(?![A-Za-z0-9_])|\s*[\u4e00-\u9fff])",
)

CHOOSE_RESPONSE_TAG = "[Choose a Response]"
CHOOSE_RESPONSE_REQUIRED_TAGS: tuple[str, ...] = (CHOOSE_RESPONSE_TAG,) * 4
LISTENING_REQUIRED_TAGS: tuple[str, ...] = (
    "[Gist]",
    "[Detail]",
    "[Function]",
    "[Attitude/Inference]",
)
READING_REQUIRED_TAGS: tuple[str, ...] = (
    "[Factual]",
    "[Negative Factual]",
    "[Inference]",
    "[Vocabulary]",
)
READING_SLOT2_TAGS: frozenset[str] = frozenset(
    {"[Inference]", "[Rhetorical Purpose]", "[Sentence Simplification]"}
)
_ABSOLUTE_WORD_RE = re.compile(
    r"\b(?:always|never|completely|exclusively|impossible|only\s+way|all\s+\w+\s+must)\b",
    re.I,
)
_LISTENING_TAG_ALIASES: dict[str, str] = {
    "gist": "[Gist]",
    "main idea": "[Gist]",
    "detail": "[Detail]",
    "factual detail": "[Detail]",
    "function": "[Function]",
    "pragmatic": "[Function]",
    "speaker intent": "[Function]",
    "attitude": "[Attitude/Inference]",
    "inference": "[Attitude/Inference]",
    "attitude/inference": "[Attitude/Inference]",
    "inference/attitude": "[Attitude/Inference]",
    "choose a response": CHOOSE_RESPONSE_TAG,
    "choose response": CHOOSE_RESPONSE_TAG,
    "response": CHOOSE_RESPONSE_TAG,
}
_READING_TAG_ALIASES: dict[str, str] = {
    "factual": "[Factual]",
    "factual information": "[Factual]",
    "fact": "[Factual]",
    "negative factual": "[Negative Factual]",
    "negative_factual": "[Negative Factual]",
    "negative": "[Negative Factual]",
    "except": "[Negative Factual]",
    "inference": "[Inference]",
    "rhetorical purpose": "[Rhetorical Purpose]",
    "purpose": "[Rhetorical Purpose]",
    "sentence simplification": "[Sentence Simplification]",
    "simplification": "[Sentence Simplification]",
    "essential information": "[Sentence Simplification]",
    "paraphrase": "[Sentence Simplification]",
    "vocabulary": "[Vocabulary]",
    "vocab": "[Vocabulary]",
    "word in context": "[Vocabulary]",
    "main idea": "[Main Idea]",
    "main purpose": "[Main Idea]",
    "passage purpose": "[Main Idea]",
    "paragraph purpose": "[Main Idea]",
    "primary purpose": "[Main Idea]",
    "global": "[Main Idea]",
}


def _strip_option_letter_prefix(option_text: str) -> str:
    raw = str(option_text or "").strip()
    if not raw:
        return ""
    stripped = _OPTION_PREFIX_RE.sub("", raw).strip()
    return stripped or raw


def _remap_letter_list(raw_list: str, old_to_new: dict[str, str]) -> str:
    parts = _EXPLANATION_LIST_SEP_RE.split(raw_list)
    if len(parts) == 1:
        return old_to_new.get(raw_list, raw_list)
    letters = [old_to_new.get(ch, ch) for ch in parts[0::2]]
    seps = parts[1::2]
    if all(sep.strip() in {"/", "、", ","} for sep in seps):
        letters = sorted(letters)
    out: list[str] = [letters[0]]
    for sep, letter in zip(seps, letters[1:]):
        out.append(sep)
        out.append(letter)
    return "".join(out)


_ORDINAL_TO_LETTER = {"一": "A", "二": "B", "三": "C", "四": "D", "1": "A", "2": "B", "3": "C", "4": "D"}
_LETTER_TO_CN_ORDINAL = {"A": "一", "B": "二", "C": "三", "D": "四"}
_LETTER_TO_NUM_ORDINAL = {"A": "1", "B": "2", "C": "3", "D": "4"}
_EXPLANATION_CN_ORDINAL_RE = re.compile(
    r"(?P<ord_prefix>第)(?P<ord_val>[一二三四1-4])(?P<ord_suffix>项|个选项|个回答|个回应)"
    r"|(?P<opt_prefix>选项\s*)(?P<opt_num>[1-4])(?!\d)"
)


def _rewrite_explanation_letters(text: str, old_to_new: dict[str, str]) -> str:
    if not text or not old_to_new:
        return text

    def _replace_ordinal(match: re.Match[str]) -> str:
        ord_val = match.group("ord_val")
        if ord_val is not None:
            old_letter = _ORDINAL_TO_LETTER.get(ord_val)
            new_letter = old_to_new.get(old_letter or "", old_letter or "")
            mapped = (
                _LETTER_TO_NUM_ORDINAL.get(new_letter, ord_val)
                if ord_val.isdigit()
                else _LETTER_TO_CN_ORDINAL.get(new_letter, ord_val)
            )
            return f"{match.group('ord_prefix')}{mapped}{match.group('ord_suffix')}"
        opt_num = match.group("opt_num")
        old_letter = _ORDINAL_TO_LETTER.get(opt_num)
        new_letter = old_to_new.get(old_letter or "", old_letter or "")
        mapped = _LETTER_TO_NUM_ORDINAL.get(new_letter, opt_num)
        return f"{match.group('opt_prefix')}{mapped}"

    def _replace(match: re.Match[str]) -> str:
        plist = match.group("plist")
        if plist is not None:
            prefix = match.group("prefix")
            if plist == "A" and prefix.strip().lower() in {"choose", "select", "eliminate"}:
                if re.match(r"\s+(?!is\b|was\b|are\b|were\b)[a-z]", text[match.end() : match.end() + 12]):
                    return match.group(0)
            return f"{prefix}{_remap_letter_list(plist, old_to_new)}"
        start = match.start()
        before = text[max(0, start - 24) : start]
        enumlist = match.group("enumlist")
        if enumlist is not None:
            if _EXPLANATION_NON_OPTION_PREFIX_RE.search(before):
                return match.group(0)
            return _remap_letter_list(enumlist, old_to_new)
        parletter = match.group("parletter")
        if parletter is not None:
            if _EXPLANATION_NON_OPTION_PREFIX_RE.search(before):
                return match.group(0)
            return f"{match.group('open')}{old_to_new.get(parletter, parletter)}{match.group('close')}"
        sletter = match.group("sletter")
        if sletter is not None:
            if _EXPLANATION_NON_OPTION_PREFIX_RE.search(before):
                return match.group(0)
            return f"{old_to_new.get(sletter, sletter)}{match.group('suffix')}"
        clletter = match.group("clletter")
        if clletter is not None:
            clsuffix = match.group("clsuffix")
            if _EXPLANATION_NON_OPTION_PREFIX_RE.search(before):
                return match.group(0)
            if clsuffix.endswith(".") and not _CLAUSE_START_BEFORE_DOT_RE.search(before):
                return match.group(0)
            return f"{old_to_new.get(clletter, clletter)}{clsuffix}"
        return match.group(0)

    def _rewrite_segment(seg: str) -> str:
        seg = _EXPLANATION_OPTION_TOKEN_RE.sub(_replace, seg)
        return _EXPLANATION_CN_ORDINAL_RE.sub(_replace_ordinal, seg)

    # Preserve verbatim double-quoted English passage excerpts untouched during option-letter remapping.
    parts = _EXPLANATION_QUOTED_SPAN_RE.split(text)
    if len(parts) == 1:
        return _rewrite_segment(text)
    return "".join(
        part if idx % 2 == 1 else _rewrite_segment(part)
        for idx, part in enumerate(parts)
    )


def shuffle_mcq_options(
    entry: dict[str, Any],
    *,
    seed: int | str | None = None,
    rng: random.Random | None = None,
    forced_answer_index: int | None = None,
) -> dict[str, Any]:
    """Shuffle 4-choice options, remap answer_index/answer_letter, and rewrite explanation letters."""
    out = dict(entry)
    options_raw = entry.get("options")
    if not isinstance(options_raw, list) or len(options_raw) < 2:
        return out
    cleaned_options = [_strip_option_letter_prefix(opt) for opt in options_raw if str(opt).strip()]
    if len(cleaned_options) < 2:
        return out
    try:
        answer_index = int(entry.get("answer_index", 0))
    except (TypeError, ValueError):
        answer_index = 0
    if answer_index < 0 or answer_index >= len(cleaned_options):
        answer_index = 0

    if any(_POSITION_DEPENDENT_OPTION_RE.search(opt) for opt in cleaned_options):
        LOGGER.warning(
            "Skipping option shuffle due to position-dependent choice: %s",
            str(entry.get("question", ""))[:80],
        )
        out["options"] = cleaned_options
        out["answer_index"] = answer_index
        out["answer_letter"] = chr(65 + answer_index)
        return out

    active_rng = rng if rng is not None else (
        random.Random(seed) if seed is not None else random.Random()
    )
    if (
        forced_answer_index is not None
        and 0 <= forced_answer_index < len(cleaned_options)
    ):
        distractor_indices = [i for i in range(len(cleaned_options)) if i != answer_index]
        active_rng.shuffle(distractor_indices)
        indices = []
        d_iter = iter(distractor_indices)
        for slot in range(len(cleaned_options)):
            indices.append(answer_index if slot == forced_answer_index else next(d_iter))
    else:
        indices = list(range(len(cleaned_options)))
        active_rng.shuffle(indices)

    new_options = [cleaned_options[i] for i in indices]
    old_to_new = {
        chr(65 + old_idx): chr(65 + new_pos)
        for new_pos, old_idx in enumerate(indices)
    }
    new_answer_index = indices.index(answer_index)

    out["options"] = new_options
    if (
        isinstance(entry.get("options_kana"), list)
        and len(entry["options_kana"]) == len(cleaned_options)
    ):
        out["options_kana"] = [entry["options_kana"][i] for i in indices]
    out["answer_index"] = new_answer_index
    out["answer_letter"] = chr(65 + new_answer_index)
    if "explanation_cn" in out and out["explanation_cn"]:
        out["explanation_cn"] = _rewrite_explanation_letters(
            str(out["explanation_cn"]), old_to_new
        )
    if "explanation" in out and out["explanation"]:
        out["explanation"] = _rewrite_explanation_letters(
            str(out["explanation"]), old_to_new
        )
    return out


def shuffle_mcq_batch_balanced(
    entries: Sequence[dict[str, Any]],
    *,
    seed: int | str | None = None,
    skip_indices: set[int] | None = None,
) -> list[dict[str, Any]]:
    """Deterministically shuffle MCQs with per-letter caps and a strict no-3-in-a-row guard."""
    items = list(entries)
    if not items:
        return []
    n = len(items)
    skip = skip_indices or set()
    rng = random.Random(seed) if seed is not None else random.Random()
    # Cap: max 2 per letter for <=5Q batches; ceil(n / 3) (min 2) for >=6Q batches.
    max_per_letter = 2 if n <= 5 else max(2, math.ceil(n / 3))
    slot_counts: dict[int, int] = {}
    chosen: list[int | None] = [None] * n
    for idx, entry in enumerate(items):
        if idx in skip:
            try:
                ai = int(entry.get("answer_index", 0))
            except (TypeError, ValueError):
                ai = 0
            opts_raw = entry.get("options")
            if isinstance(opts_raw, list) and 0 <= ai < len(opts_raw):
                chosen[idx] = ai
                slot_counts[ai] = slot_counts.get(ai, 0) + 1

    def _causes_triple(pos: int, slot: int) -> bool:
        if pos >= 2 and chosen[pos - 1] == slot and chosen[pos - 2] == slot:
            return True
        if pos >= 1 and pos + 1 < n and chosen[pos - 1] == slot and chosen[pos + 1] == slot:
            return True
        if pos + 2 < n and chosen[pos + 1] == slot and chosen[pos + 2] == slot:
            return True
        return False

    result: list[dict[str, Any]] = []
    for idx, entry in enumerate(items):
        if idx in skip:
            result.append(entry)
            continue
        opts_raw = entry.get("options")
        if not isinstance(opts_raw, list) or len(opts_raw) < 2:
            result.append(shuffle_mcq_options(entry, rng=rng))
            continue
        k = len(opts_raw)
        if any(_POSITION_DEPENDENT_OPTION_RE.search(_strip_option_letter_prefix(o)) for o in opts_raw if str(o).strip()):
            fixed = shuffle_mcq_options(entry, rng=rng)
            fi = int(fixed.get("answer_index", 0))
            if 0 <= fi < k:
                chosen[idx] = fi
                slot_counts[fi] = slot_counts.get(fi, 0) + 1
            result.append(fixed)
            continue
        candidates = [
            s for s in range(k)
            if slot_counts.get(s, 0) < max_per_letter and not _causes_triple(idx, s)
        ]
        if not candidates:
            # Relax cap only if necessary while still strictly preventing 3-in-a-row.
            candidates = [s for s in range(k) if not _causes_triple(idx, s)]
        if not candidates:
            candidates = list(range(k))
        target_slot = rng.choice(candidates)
        chosen[idx] = target_slot
        slot_counts[target_slot] = slot_counts.get(target_slot, 0) + 1
        result.append(shuffle_mcq_options(entry, rng=rng, forced_answer_index=target_slot))
    return result


def _normalize_tag_token(raw_tag: Any, quiz_kind: str = "reading") -> str | None:
    cleaned = str(raw_tag or "").strip()
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1]
    key = re.sub(r"\s*/\s*", "/", re.sub(r"\s+", " ", cleaned.strip().lower()))
    if not key:
        return None
    aliases = _LISTENING_TAG_ALIASES if quiz_kind == "listening" else _READING_TAG_ALIASES
    return aliases.get(key)


def _canonicalize_question_tag(
    question: str,
    quiz_kind: str = "reading",
    raw_tag_hint: Any = None,
) -> tuple[str | None, str]:
    text = str(question or "").strip()
    match = re.match(r"^\s*\[([^\]]+)\]\s*(.*)$", text)
    canonical_from_q = _normalize_tag_token(match.group(1), quiz_kind) if match else None
    canonical_from_hint = _normalize_tag_token(raw_tag_hint, quiz_kind)
    canonical = canonical_from_q or canonical_from_hint
    if not canonical:
        return None, text
    if match and canonical_from_q:
        rest = match.group(2).strip()
        # Strip accidental duplicate bracket tag at start of rest
        dup_match = re.match(r"^\s*\[([^\]]+)\]\s*(.*)$", rest)
        if dup_match and _normalize_tag_token(dup_match.group(1), quiz_kind) == canonical:
            rest = dup_match.group(2).strip()
        normalized_q = f"{canonical} {rest}".strip() if rest else canonical
        return canonical, normalized_q
    normalized_q = f"{canonical} {text}".strip() if text else canonical
    return canonical, normalized_q


def _infer_replay_indices_from_quote(
    evidence_quote: str,
    script_lines: list[str] | None,
    *,
    tokenized_lines: list[tuple[str, Counter[str]]] | None = None,
) -> list[int]:
    if not evidence_quote or (not script_lines and not tokenized_lines):
        return []
    quote_tokens = _tokenize_english_words(evidence_quote)
    if not quote_tokens:
        return []
    norm_quote = " ".join(quote_tokens)
    quote_counts = Counter(quote_tokens)
    quote_len = max(1, len(quote_tokens))
    prepared_lines = (
        tokenized_lines
        if tokenized_lines is not None
        else [
            (" ".join(toks), Counter(toks)) if (toks := _tokenize_english_words(line)) else ("", Counter())
            for line in (script_lines or ())
        ]
    )
    scores: list[float] = [0.0] * len(prepared_lines)
    best_idx = -1
    best_score = 0.0
    for idx, (norm_line, line_counts) in enumerate(prepared_lines):
        if not norm_line:
            continue
        overlap = sum((line_counts & quote_counts).values())
        if overlap == 0 and norm_quote not in norm_line and norm_line not in norm_quote:
            continue
        score = overlap / quote_len
        if norm_quote in norm_line or norm_line in norm_quote:
            score += 2.0
        scores[idx] = score
        if score > best_score:
            best_score = score
            best_idx = idx
    if best_idx < 0:
        return []
    selected = [best_idx]
    threshold = max(0.35, best_score * 0.65)
    best_adj_idx = -1
    best_adj_score = 0.0
    for adj_idx in (best_idx - 1, best_idx + 1):
        if 0 <= adj_idx < len(scores) and scores[adj_idx] >= threshold and scores[adj_idx] > best_adj_score:
            best_adj_score = scores[adj_idx]
            best_adj_idx = adj_idx
    if best_adj_idx >= 0:
        selected.append(best_adj_idx)
        selected.sort()
    return selected


def _extract_vocab_target_term(entry: dict[str, Any]) -> str:
    explicit = str(entry.get("target_word") or "").strip().strip("\"'“”‘’")
    if explicit:
        return explicit
    question = str(entry.get("question") or "")
    quoted = re.search(r"[\"“'‘]([A-Za-z][A-Za-z'’\-\s]{0,40}[A-Za-z])[\"”'’]", question)
    if quoted:
        return quoted.group(1).strip()
    word_match = re.search(
        r"\b(?:word|phrase|expression)\s+([A-Za-z][A-Za-z'\-]+)\b",
        question,
        re.I,
    )
    return word_match.group(1).strip() if word_match else ""


def _term_in_source_text(term: str, source_text: str) -> bool:
    if not term or not source_text:
        return False
    tokens = [re.escape(tok) for tok in re.split(r"\s+", term.strip()) if tok]
    if not tokens:
        return False
    if len(tokens) == 1:
        pattern = rf"(?<![A-Za-z]){tokens[0]}(?:['’]s|s|es|ed|d|ing)?(?![A-Za-z])"
    else:
        body = r"\s+".join(tokens)
        pattern = rf"(?<![A-Za-z]){body}(?:s|es|ed|d|ing)?(?![A-Za-z])"
    return bool(re.search(pattern, source_text, re.I))


def _evidence_quote_grounded(
    quote: str,
    source_text: str,
    *,
    norm_source: str | None = None,
    source_set: frozenset[str] | None = None,
) -> bool:
    if not quote or (not source_text and norm_source is None):
        return True
    if norm_source is None:
        norm_source = " ".join(_tokenize_english_words(source_text))
    quote_tokens = _tokenize_english_words(quote)
    if not quote_tokens or not norm_source:
        return True
    norm_quote = " ".join(quote_tokens)
    if norm_quote in norm_source:
        return True
    if len(quote_tokens) >= 2:
        words_set = source_set if source_set is not None else frozenset(norm_source.split())
        overlap = sum(1 for tok in quote_tokens if tok in words_set) / len(quote_tokens)
        return overlap >= 0.6
    return False


def _audit_quiz_tag_slots(
    seen_tags_with_idx: list[tuple[int, str]],
    quiz_kind: str,
    expected_tags: Sequence[str] | None = None,
) -> tuple[list[str], list[tuple[int, str]], str]:
    """Return ``(missing_tags, duplicate_entries, mode_label)`` for quiz type coverage."""
    seen_tag_set = {t for _, t in seen_tags_with_idx}
    missing: list[str] = []
    dups: list[tuple[int, str]] = []
    if quiz_kind == "listening":
        req_tags = tuple(expected_tags) if expected_tags is not None else LISTENING_REQUIRED_TAGS
        req_counts = Counter(req_tags)
        seen_counts = Counter(t for _, t in seen_tags_with_idx)
        missing = [tag for tag, need in req_counts.items() if seen_counts[tag] < need]
        seen_running: Counter[str] = Counter()
        for i_idx, t in seen_tags_with_idx:
            seen_running[t] += 1
            allowed = req_counts.get(t, 0)
            if allowed > 0 and seen_running[t] > allowed:
                dups.append((i_idx, t))
        return missing, dups, f"expected={list(req_tags)}"
    if expected_tags is not None:
        req_counts = Counter(expected_tags)
        seen_counts = Counter(t for _, t in seen_tags_with_idx)
        missing = [tag for tag, need in req_counts.items() if seen_counts[tag] < need]
        seen_running: Counter[str] = Counter()
        for i_idx, t in seen_tags_with_idx:
            seen_running[t] += 1
            allowed = req_counts.get(t, 0)
            if allowed > 0 and seen_running[t] > allowed:
                dups.append((i_idx, t))
        return missing, dups, f"expected={list(expected_tags)}"
    fixed_reading = ("[Factual]", "[Negative Factual]", "[Vocabulary]")
    missing = [tag for tag in fixed_reading if tag not in seen_tag_set]
    if not any(t in READING_SLOT2_TAGS for _, t in seen_tags_with_idx):
        missing.append("[Inference/Rhetorical Purpose/Sentence Simplification]")
    seen_slots: set[str] = set()
    for i_idx, t in seen_tags_with_idx:
        key_t = "_SLOT2_" if t in READING_SLOT2_TAGS else t
        if key_t in seen_slots:
            dups.append((i_idx, key_t))
        else:
            seen_slots.add(key_t)
    return missing, dups, "expected=Factual+NegativeFactual+Slot2+Vocabulary"


def validate_toefl_questions(
    quiz_items: Any,
    quiz_kind: str = "reading",
    source_text: str = "",
    *,
    line_count: int | None = None,
    expected_tags: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """Validate TOEFL quiz psychometrics, type coverage, and grounding."""
    expected_count = len(expected_tags) if expected_tags is not None else 4
    issues: list[dict[str, Any]] = []
    if not isinstance(quiz_items, list) or len(quiz_items) != expected_count:
        count = len(quiz_items) if isinstance(quiz_items, list) else 0
        issues.append(
            {
                "index": None,
                "code": "WRONG_QUESTION_COUNT",
                "message": f"{quiz_kind}_quiz expected {expected_count} questions, got {count}",
            }
        )
        return issues

    seen_tags_with_idx: list[tuple[int, str]] = []
    has_source = bool(source_text.strip())
    norm_source: str | None = None
    source_word_set: frozenset[str] | None = None
    if has_source:
        src_tokens = _tokenize_english_words(source_text)
        norm_source = " ".join(src_tokens)
        source_word_set = frozenset(src_tokens)

    for idx, entry in enumerate(quiz_items):
        if not isinstance(entry, dict):
            issues.append(
                {
                    "index": idx,
                    "code": "INVALID_QUESTION_ITEM",
                    "message": f"{quiz_kind}[{idx}] is not an object",
                }
            )
            continue
        question = str(entry.get("question", "")).strip()
        if not question:
            issues.append(
                {
                    "index": idx,
                    "code": "EMPTY_QUESTION",
                    "message": f"{quiz_kind}[{idx}] has empty question",
                }
            )

        options = entry.get("options")
        valid_four_options = (
            isinstance(options, list)
            and len(options) == 4
            and all(str(opt).strip() for opt in options)
        )
        clean_opts: list[str] = []
        if not valid_four_options:
            issues.append(
                {
                    "index": idx,
                    "code": "INVALID_OPTIONS",
                    "message": f"{quiz_kind}[{idx}] must have 4 non-empty options",
                }
            )
        else:
            clean_opts = [_strip_option_letter_prefix(str(opt)) for opt in options]
            if len({opt.lower() for opt in clean_opts}) < 4:
                issues.append(
                    {
                        "index": idx,
                        "code": "DUPLICATE_OPTIONS",
                        "message": f"{quiz_kind}[{idx}] contains duplicate options",
                    }
                )

        try:
            ans_idx = int(entry.get("answer_index"))
        except (TypeError, ValueError):
            ans_idx = -1
        if ans_idx not in (0, 1, 2, 3):
            issues.append(
                {
                    "index": idx,
                    "code": "INVALID_ANSWER_INDEX",
                    "message": f"{quiz_kind}[{idx}] answer_index out of range 0..3",
                }
            )

        tag, _ = _canonicalize_question_tag(
            question, quiz_kind, raw_tag_hint=entry.get("question_type")
        )
        if tag:
            seen_tags_with_idx.append((idx, tag))

        target_term = _extract_vocab_target_term(entry) if tag == "[Vocabulary]" else ""

        # Psychometric checks on options
        if valid_four_options and ans_idx in (0, 1, 2, 3):
            if tag == "[Vocabulary]":
                if 1 <= _word_count(target_term) <= 2 and any(
                    _word_count(opt) > 5 for opt in clean_opts
                ):
                    issues.append(
                        {
                            "index": idx,
                            "code": "VOCAB_OPTION_MISMATCH",
                            "message": f"[Vocabulary] options exceed 5 words for short target '{target_term}'",
                        }
                    )
            else:
                ans_w = _word_count(clean_opts[ans_idx])
                distractor_ws = [
                    _word_count(clean_opts[i]) for i in range(4) if i != ans_idx
                ]
                avg_d = sum(distractor_ws) / 3.0
                if ans_w > avg_d * 1.65 and (ans_w - avg_d) >= 5:
                    issues.append(
                        {
                            "index": idx,
                            "code": "LENGTH_BIAS",
                            "message": f"{quiz_kind}[{idx}] correct option ({ans_w}w) much longer than distractors (avg {avg_d:.1f}w)",
                        }
                    )

            ans_has_abs = bool(_ABSOLUTE_WORD_RE.search(clean_opts[ans_idx]))
            dist_abs_hits = sum(
                1
                for i in range(4)
                if i != ans_idx and _ABSOLUTE_WORD_RE.search(clean_opts[i])
            )
            if dist_abs_hits >= 2 and not ans_has_abs:
                issues.append(
                    {
                        "index": idx,
                        "code": "ABSOLUTE_WORD_LEAK",
                        "message": f"{quiz_kind}[{idx}] >=2 distractors contain giveaway absolute terms",
                    }
                )

            if has_source and quiz_kind == "reading" and tag in {"[Factual]", "[Main Idea]", "[Inference]"}:
                ans_content = [
                    w for w in _tokenize_english_words(clean_opts[ans_idx])
                    if w not in _WORD_COMPLETION_STOPWORDS
                ]
                if len(ans_content) >= 5:
                    src_content = [
                        w for w in _tokenize_english_words(source_text)
                        if w not in _WORD_COMPLETION_STOPWORDS
                    ]
                    src_5grams = {
                        tuple(src_content[i : i + 5])
                        for i in range(max(0, len(src_content) - 4))
                    }
                    if any(
                        tuple(ans_content[i : i + 5]) in src_5grams
                        for i in range(len(ans_content) - 4)
                    ):
                        issues.append(
                            {
                                "index": idx,
                                "code": "VERBATIM_ANSWER_COPY",
                                "message": f"{quiz_kind}[{idx}] correct option copies >=5 consecutive content words verbatim",
                            }
                        )

            if has_source and tag not in {"[Vocabulary]", CHOOSE_RESPONSE_TAG}:
                distractor_opts = [clean_opts[i] for i in range(4) if i != ans_idx]
                avg_d_words = sum(_word_count(d) for d in distractor_opts) / 3.0
                if avg_d_words >= 4.0:
                    context_stems = {
                        v
                        for w in _tokenize_english_words(f"{source_text} {question}")
                        if len(w) >= 4 and w not in _WORD_COMPLETION_STOPWORDS
                        for v in _en_stem_variants(w)
                    }
                    grounded_distractors = 0
                    for d_opt in distractor_opts:
                        d_stems = {
                            v
                            for w in _tokenize_english_words(d_opt)
                            if len(w) >= 4 and w not in _WORD_COMPLETION_STOPWORDS
                            for v in _en_stem_variants(w)
                        }
                        if d_stems & context_stems:
                            grounded_distractors += 1
                    if grounded_distractors < 1:
                        issues.append(
                            {
                                "index": idx,
                                "code": "WEAK_DISTRACTORS",
                                "message": f"{quiz_kind}[{idx}] 0/3 phrase-level distractors grounded in passage/question keywords",
                            }
                        )

        if quiz_kind == "listening" and line_count is not None:
            replay = entry.get("replay_line_indices")
            if replay is not None:
                valid_replay = (
                    isinstance(replay, list)
                    and len(replay) > 0
                    and all(
                        isinstance(x, int) and not isinstance(x, bool) and 0 <= x < line_count
                        for x in replay
                    )
                )
                if not valid_replay:
                    issues.append(
                        {
                            "index": idx,
                            "code": "INVALID_REPLAY_INDICES",
                            "message": f"listening[{idx}] replay_line_indices out of bounds 0..{line_count - 1}",
                        }
                    )

        if has_source:
            if tag == "[Vocabulary]":
                if not target_term or not _term_in_source_text(target_term, source_text):
                    issues.append(
                        {
                            "index": idx,
                            "code": "VOCAB_NOT_IN_SOURCE",
                            "message": (
                                f"[Vocabulary] target '{target_term or '?'}' not found in source text"
                            ),
                        }
                    )
            evidence_quote = str(entry.get("evidence_quote") or "").strip()
            if not evidence_quote:
                issues.append(
                    {
                        "index": idx,
                        "code": "MISSING_EVIDENCE_QUOTE",
                        "message": f"{quiz_kind}[{idx}] missing required evidence_quote",
                    }
                )
            elif not _evidence_quote_grounded(
                evidence_quote,
                source_text,
                norm_source=norm_source,
                source_set=source_word_set,
            ):
                issues.append(
                    {
                        "index": idx,
                        "code": "EVIDENCE_UNGROUNDED",
                        "message": f"{quiz_kind}[{idx}] evidence_quote not grounded in source text",
                    }
                )

    seen_tag_list = [t for _, t in seen_tags_with_idx]
    missing_tags, dup_entries, expected_label = _audit_quiz_tag_slots(
        seen_tags_with_idx, quiz_kind, expected_tags=expected_tags
    )
    if missing_tags:
        issues.append(
            {
                "index": None,
                "code": "MISSING_QUESTION_TYPE",
                "message": (
                    f"{quiz_kind}_quiz missing required types: {', '.join(missing_tags)} "
                    f"({expected_label}, seen_tags={seen_tag_list})"
                ),
            }
        )
    reported_dup_types: set[str] = set()
    for dup_idx, dup_type in dup_entries:
        if dup_type in reported_dup_types:
            continue
        reported_dup_types.add(dup_type)
        issues.append(
            {
                "index": dup_idx,
                "code": "DUPLICATE_QUESTION_TYPE",
                "message": f"{quiz_kind}_quiz duplicated type: {dup_type}",
            }
        )
    return issues


_LISTENING_LINE_REF_RE = re.compile(
    r"(?:,\s*)?\s*\b(?:according\s+to|based\s+on|mentioned\s+in|referred\s+to\s+in|in|at|on|from)\s+"
    r"(?:lines?\s+\d+(?:\s*[-–—]\s*(?:line\s+)?\d+)?|L\d+(?:\s*[-–—]\s*L?\d+)?)\b(?:\s*,\s*)?",
    re.I,
)
_LISTENING_LEADING_LINE_REF_RE = re.compile(
    r"^\s*(?:lines?\s+\d+(?:\s*[-–—]\s*(?:line\s+)?\d+)?|L\d+(?:\s*[-–—]\s*L?\d+)?)\s*[,:;–—-]?\s*",
    re.I,
)
_LISTENING_PAREN_LINE_REF_RE = re.compile(
    r"\s*\(\s*(?:(?:according\s+to|based\s+on|mentioned\s+in|referred\s+to\s+in|in|at|on|from)\s+)?"
    r"(?:lines?\s+\d+|L\d+)(?:\s*[-–—]\s*L?\d+)?\s*\)",
    re.I,
)


def _sanitize_listening_question_stem(question: str) -> str:
    raw = str(question or "").strip()
    tag_match = re.match(r"^(\[[^\]]+\]\s*)(.*)$", raw)
    tag_prefix = tag_match.group(1) if tag_match else ""
    body = tag_match.group(2) if tag_match else raw
    cleaned = _LISTENING_PAREN_LINE_REF_RE.sub(" ", body)
    cleaned = _LISTENING_LINE_REF_RE.sub(" ", cleaned)
    cleaned = _LISTENING_LEADING_LINE_REF_RE.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = re.sub(r"^(?:[,;:–—-]+\s*)+", "", cleaned).strip()
    cleaned = re.sub(r"\s+([?.!,])", r"\1", cleaned)
    cleaned = re.sub(r",\s*([?.!])", r"\1", cleaned)
    if cleaned and cleaned[0].isascii() and cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]
    return f"{tag_prefix}{cleaned}".strip() if cleaned else raw


def _coerce_quiz_candidates(
    raw: Any,
    expected_count: int,
    *,
    quiz_kind: str = "listening",
    filter_tfng: bool = False,
    line_count: int | None = None,
    script_lines: list[str] | None = None,
) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    tokenized_script: list[tuple[str, Counter[str]]] | None = None
    if quiz_kind == "listening" and script_lines:
        tokenized_script = [
            (" ".join(toks), Counter(toks)) if (toks := _tokenize_english_words(line)) else ("", Counter())
            for line in script_lines
        ]
    cleaned: list[dict[str, Any]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        raw_question = str(entry.get("question", "")).strip()
        if not raw_question:
            continue
        if filter_tfng and "[T/F/NG]" in raw_question.upper():
            continue
        options_raw = entry.get("options")
        if not isinstance(options_raw, list):
            continue
        options = [str(opt).strip() for opt in options_raw if str(opt).strip()][:4]
        if filter_tfng and len(options) != 4:
            continue
        if len(options) < 2:
            continue
        if filter_tfng and [o.upper() for o in options[:3]] == ["TRUE", "FALSE", "NOT GIVEN"]:
            continue
        canonical_tag, question = _canonicalize_question_tag(
            raw_question,
            quiz_kind,
            raw_tag_hint=entry.get("question_type"),
        )
        if quiz_kind == "listening":
            question = _sanitize_listening_question_stem(question)
        try:
            answer_index = int(entry.get("answer_index", 0))
        except (TypeError, ValueError):
            answer_index = 0
        if answer_index < 0 or answer_index >= len(options):
            answer_index = 0
        evidence_quote = str(entry.get("evidence_quote", "")).strip()
        item: dict[str, Any] = {
            "question": question,
            "options": options,
            "answer_index": answer_index,
            "answer_letter": chr(65 + answer_index),
            "explanation_cn": str(entry.get("explanation_cn", "")).strip()
            or (
                "对照原文定位与同义改写理解题意。"
                if quiz_kind == "reading"
                else "对照原文或关键句理解含义。"
            ),
        }
        if canonical_tag:
            item["question_type"] = canonical_tag
        if evidence_quote:
            item["evidence_quote"] = evidence_quote
        if str(entry.get("target_word", "")).strip():
            item["target_word"] = str(entry.get("target_word")).strip()
        if str(entry.get("paragraph_ref", "")).strip():
            item["paragraph_ref"] = str(entry.get("paragraph_ref")).strip()

        raw_replay = entry.get("replay_line_indices")
        cleaned_replay: list[int] = []
        if isinstance(raw_replay, list):
            ints = [
                int(x)
                for x in raw_replay
                if isinstance(x, int) and not isinstance(x, bool)
            ]
            if line_count is not None and line_count > 0 and ints:
                if all(x >= 1 for x in ints) and max(ints) == line_count:
                    ints = [x - 1 for x in ints]
                ints = [x for x in ints if 0 <= x < line_count]
            cleaned_replay = list(dict.fromkeys(ints))
        if (
            quiz_kind == "listening"
            and canonical_tag in {"[Function]", "[Attitude/Inference]"}
            and not cleaned_replay
            and tokenized_script
            and evidence_quote
        ):
            cleaned_replay = _infer_replay_indices_from_quote(
                evidence_quote,
                script_lines,
                tokenized_lines=tokenized_script,
            )
        if cleaned_replay:
            item["replay_line_indices"] = cleaned_replay

        cleaned.append(item)
        if len(cleaned) >= expected_count:
            break
    return cleaned


def _normalize_quiz_list(
    raw: Any,
    fallback: list[dict[str, Any]],
    expected_count: int,
    *,
    shuffle: bool = False,
    seed: int | str | None = None,
    quiz_kind: str = "listening",
    filter_tfng: bool = False,
) -> list[dict[str, Any]]:
    normalized = _coerce_quiz_candidates(
        raw,
        expected_count,
        quiz_kind=quiz_kind,
        filter_tfng=filter_tfng,
    )
    if len(normalized) < expected_count:
        return fallback[:expected_count]
    if shuffle:
        return shuffle_mcq_batch_balanced(normalized, seed=seed)
    return normalized


def _normalize_collocations(
    raw: Any,
    fallback: list[dict[str, Any]],
    key_name: str,
    limit: int,
) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return fallback[:limit]
    cleaned: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        head = str(item.get(key_name, "")).strip()
        meaning = str(item.get("meaning_cn", "")).strip()
        example = str(item.get("example", "")).strip()
        if head and meaning:
            cleaned.append(
                {
                    key_name: head,
                    "meaning_cn": meaning,
                    "example": example,
                }
            )
        if len(cleaned) >= limit:
            break
    return cleaned if cleaned else fallback[:limit]


def _tokenize_english_words(text: str) -> list[str]:
    cleaned = _EN_WORD_ALNUM_RE.sub(" ", str(text or "").lower()).strip()
    return cleaned.split() if cleaned else []


_NO_SPLIT_ABBREVS = (
    "mr.",
    "mrs.",
    "ms.",
    "dr.",
    "prof.",
    "st.",
    "e.g.",
    "i.e.",
    "a.m.",
    "p.m.",
    "no.",
    "vs.",
    "etc.",
)


def _split_long_spoken_sentences(text: str) -> list[str]:
    """Split multi-sentence or semicolon-joined text into single short spoken sentences."""
    normalized = re.sub(r"\s*;\s+", ". ", text.strip())
    normalized = re.sub(r"\s*;\s*$", ".", normalized)
    if not normalized:
        return []

    parts: list[str] = []
    start = 0
    for match in re.finditer(r"([.!?]+)(\s+)", normalized):
        punct_end = match.start(1) + len(match.group(1))
        before = normalized[start:punct_end].rstrip()
        last_token = before.rsplit(None, 1)[-1].lower() if before else ""
        if last_token in _NO_SPLIT_ABBREVS:
            continue
        segment = normalized[start:punct_end].strip()
        if segment:
            parts.append(segment)
        start = match.end()
    tail = normalized[start:].strip()
    if tail:
        parts.append(tail)
    return parts or [normalized]


def _word_count(text: str) -> int:
    return len(_WORD_COUNT_RE.findall(text))


def _group_spoken_sentences(
    text: str,
    max_line_words: int = 55,
    max_sent_words: int = 28,
    target_chunk_words: int = 44,
) -> list[tuple[str, int]]:
    """Keep natural academic/spoken segments intact; split only if segment > max_line_words or any sentence > max_sent_words."""
    sub_sentences = _split_long_spoken_sentences(text)
    if not sub_sentences:
        return []
    measured = [(s, _word_count(s)) for s in sub_sentences]
    total_w = sum(w for _, w in measured)
    if total_w == 0:
        return []
    longest_s = max(w for _, w in measured)
    if total_w <= max_line_words and longest_s <= max_sent_words:
        cleaned = re.sub(r"\s*;\s+", ". ", text.strip())
        return [(cleaned, total_w)]

    chunks: list[tuple[str, int]] = []
    cur: list[str] = []
    cur_words = 0
    for sent, sw in measured:
        if sw == 0:
            continue
        if cur and cur_words + sw > target_chunk_words:
            chunks.append((" ".join(cur), cur_words))
            cur = [sent]
            cur_words = sw
        else:
            cur.append(sent)
            cur_words += sw
    if cur:
        chunks.append((" ".join(cur), cur_words))
    return chunks


def _parse_speaker(
    raw_sp: Any,
    sid: str,
    default_role: str,
    default_gender: str,
) -> dict[str, str]:
    sp = raw_sp if isinstance(raw_sp, dict) else {}
    role = str(sp.get("role", "")).strip() or default_role
    gender_raw = str(sp.get("gender", default_gender)).strip().lower()
    gender = "male" if gender_raw.startswith("m") else "female"
    return {"id": sid, "role": role, "gender": gender}


def _normalize_toefl_listening(
    raw: Any,
    expected_part: str,
) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    lines_raw = raw.get("lines")
    if not isinstance(lines_raw, list) or not lines_raw:
        return None

    spec = TOEFL_LISTENING_SPECS.get(expected_part, TOEFL_LISTENING_SPECS["Academic Talk A"])
    fmt = spec["format"]
    is_multi_speaker = fmt in {"dialogue", "choose_response"}
    allow_student_question = fmt == "lecture"
    min_words = int(spec.get("min_words", 120) or 120)

    raw_speakers = raw.get("speakers") if isinstance(raw.get("speakers"), list) else []
    speakers_out: list[dict[str, str]] = []
    if fmt in {"dialogue", "choose_response"}:
        default_roles = (
            (("Professor", "female"), ("Student", "male"))
            if fmt == "dialogue"
            else (("Speaker A", "female"), ("Speaker B", "male"))
        )
        for idx in range(2):
            sp = raw_speakers[idx] if idx < len(raw_speakers) else None
            speakers_out.append(
                _parse_speaker(sp, chr(65 + idx), default_roles[idx][0], default_roles[idx][1])
            )
    else:
        default_role = "Announcer" if fmt == "announcement" else ("Guide" if expected_part == "Part 2" else "Professor")
        sp0 = raw_speakers[0] if raw_speakers else None
        speakers_out.append(_parse_speaker(sp0, "A", default_role, "female"))
        if allow_student_question and len(raw_speakers) > 1 and isinstance(raw_speakers[1], dict):
            speakers_out.append(_parse_speaker(raw_speakers[1], "B", "Student", "male"))

    valid_ids = {s["id"] for s in speakers_out}
    cleaned_lines: list[dict[str, str]] = []
    total_words = 0
    for idx, entry in enumerate(lines_raw):
        if not isinstance(entry, dict):
            continue
        text = str(entry.get("text", "")).strip()
        if not text:
            continue
        # Strip accidental stage directions or speaker prefixes that TTS should never read aloud
        text = _STAGE_DIR_RE.sub(" ", text)
        text = _SPEAKER_PREFIX_RE.sub("", text)
        text = _WS_RE.sub(" ", text).strip()
        if not text:
            continue
        spk = str(entry.get("speaker", "")).strip().upper()
        if not is_multi_speaker and not allow_student_question:
            spk = "A"
        elif fmt == "choose_response":
            spk = spk if spk in valid_ids else ("A" if idx % 2 == 0 else "B")
        elif spk not in valid_ids:
            if allow_student_question and spk == "B":
                speakers_out.append({"id": "B", "role": "Student", "gender": "male"})
                valid_ids.add("B")
            else:
                spk = "A" if (not is_multi_speaker or idx % 2 == 0) else "B"

        raw_pause = str(entry.get("pause_after", "normal")).strip().lower()
        pause_after = raw_pause if raw_pause in {"short", "normal", "topic"} else ("topic" if fmt == "choose_response" else "normal")

        valid_chunks = _group_spoken_sentences(text)
        for chunk_idx, (chunk, words) in enumerate(valid_chunks):
            total_words += words
            chunk_pause = pause_after if chunk_idx == len(valid_chunks) - 1 else "short"
            cleaned_lines.append(
                {
                    "index": len(cleaned_lines),
                    "speaker": spk,
                    "text": chunk,
                    "pause_after": chunk_pause,
                }
            )

    if fmt in {"announcement", "dialogue"} and len(cleaned_lines) >= 4:
        if not any(ln["pause_after"] == "topic" for ln in cleaned_lines[:-1]):
            cleaned_lines[len(cleaned_lines) // 2 - 1]["pause_after"] = "topic"

    min_lines = 4
    if len(cleaned_lines) < min_lines or total_words < min_words:
        LOGGER.warning(
            "TOEFL script validation failed (part=%s, lines=%s, words=%s).",
            expected_part,
            len(cleaned_lines),
            total_words,
        )
        return None

    title = str(raw.get("title", "")).strip() or f"TOEFL {expected_part} Practice"
    scenario_cn = str(raw.get("scenario_cn", "")).strip() or spec["part_label"]
    summary_en = str(raw.get("summary_en", "")).strip() or cleaned_lines[0]["text"]
    summary_cn = str(raw.get("summary_cn", "")).strip() or scenario_cn
    keywords = [
        str(k).strip()
        for k in (raw.get("keywords") or [])
        if str(k).strip()
    ][:5]

    return {
        "part": expected_part,
        "part_label": spec["part_label"],
        "title": title,
        "scenario_cn": scenario_cn,
        "speakers": speakers_out,
        "lines": cleaned_lines,
        "summary_en": summary_en,
        "summary_cn": summary_cn,
        "keywords": keywords,
    }


_normalize_ielts_listening = _normalize_toefl_listening  # legacy alias, internal callers use TOEFL naming


_EN_DUP_PROF_PREFIX_RE = re.compile(r"^(?:教授提问|教授询问|题目要求|讨论题目)[:：]")
_CN_SENT_END_RE = re.compile(r"[。！？]")


def _sanitize_en_cn_prompt(raw_prompt: str) -> str:
    orig = str(raw_prompt or "").strip()
    if not orig or not _EN_DUP_PROF_PREFIX_RE.match(orig):
        return orig
    match = _CN_SENT_END_RE.search(orig)
    if not match:
        return orig
    tail = orig[match.end() :].strip()
    return tail if tail else orig


_HINT_GLUE_WORDS: frozenset[str] = frozenset(
    {
        "the",
        "an",
        "and",
        "for",
        "with",
        "without",
        "that",
        "this",
        "from",
        "into",
        "onto",
        "to",
        "in",
        "on",
        "at",
        "of",
        "by",
        "as",
        "or",
    }
)
_HINT_SPLIT_RE = re.compile(r"\s*[—–:：]\s*|\s+-\s+")


def _simple_en_stem(word: str) -> str:
    w = word.lower()
    for suffix in ("ies", "ing", "ied", "ed", "es", "s"):
        if len(w) > len(suffix) + 2 and w.endswith(suffix):
            if suffix == "ies":
                return w[:-3] + "y"
            if suffix == "ied":
                return w[:-3] + "y"
            return w[: -len(suffix)]
    return w


def _en_stem_variants(word: str) -> set[str]:
    w = word.lower()
    stem = _simple_en_stem(w)
    variants = {w, stem}
    if w.endswith(("es", "ed")) and len(w) > 4:
        variants.add(w[:-1])
    if (w.endswith("ing") or w.endswith("ed")) and len(stem) >= 3:
        variants.add(stem + "e")
    return variants


def _extract_hint_english(hint_text: str) -> str:
    text = str(hint_text or "").strip()
    if not text:
        return ""
    parts = [p.strip() for p in _HINT_SPLIT_RE.split(text) if p.strip()]
    if len(parts) > 1:
        ascii_parts = [p for p in parts if _EN_WORDS_2_RE.search(p)]
        if ascii_parts:
            non_cjk = [p for p in ascii_parts if not _CJK_RE.search(p)]
            if non_cjk:
                return non_cjk[0]
            return max(ascii_parts, key=lambda p: len(_LATIN_CHAR_RE.findall(p)))
    return text


def _format_hint_entry(entry: Any) -> str:
    if isinstance(entry, dict):
        en = str(entry.get("en", "") or entry.get("word", "") or entry.get("term", "")).strip()
        cn = str(entry.get("cn", "") or entry.get("meaning_cn", "")).strip()
        if en and cn:
            return f"{en} — {cn}"
        return en or cn
    return str(entry or "").strip()


_SKELETON_PLACEHOLDERS: frozenset[str] = frozenset(
    {
        "a", "b", "c", "n", "v", "s", "o", "x", "y", "np", "vp", "sth", "sb",
        "do", "doing", "done", "noun", "verb", "adj", "adv", "clause", "reason",
        "result", "view", "point", "idea", "topic", "action", "request", "detail",
        "issue", "goal", "option", "benefit", "drawback", "factor", "effect",
        "solution", "subject", "object", "person", "time", "place", "etc",
    }
)
_SKELETON_DISCOURSE_MARKERS: frozenset[str] = frozenset(
    {
        "yet", "although", "though", "while", "whereas", "despite", "however",
        "unless", "since", "because", "therefore", "rather", "instead", "both",
        "neither", "either", "not", "only", "whether", "even", "still",
    }
)
_SKELETON_WORD_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")


def _ground_skeleton_patterns(
    raw_skeletons: Any,
    reference_en: str,
) -> list[str]:
    ref_lower = str(reference_en or "").lower()
    ref_words = _SKELETON_WORD_RE.findall(ref_lower)
    ref_stems: set[str] = set()
    for w in ref_words:
        base = w.split("'", 1)[0]
        ref_stems.update(_en_stem_variants(w))
        ref_stems.update(_en_stem_variants(base))
    if not isinstance(raw_skeletons, list):
        return []
    kept: list[str] = []
    seen: set[str] = set()
    for entry in raw_skeletons:
        text = _REUSE_PREFIX_RE.sub("", str(entry or "")).strip()
        if not text or text in seen:
            continue
        en_head = _HINT_SPLIT_RE.split(text, maxsplit=1)[0]
        en_head = re.sub(r"\([^)]*\)|（[^）]*）|\[[^\]]*\]|<[^>]*>|\{[^}]*\}", " ", en_head)
        tokens = _SKELETON_WORD_RE.findall(en_head)
        anchors = [
            t.lower()
            for t in tokens
            if len(t) >= 2 and t.lower() not in _SKELETON_PLACEHOLDERS
        ]
        if not anchors:
            continue
        missing = False
        matched_non_glue = 0
        for tok in anchors:
            base = tok.split("'", 1)[0]
            if tok in _SKELETON_DISCOURSE_MARKERS:
                if tok not in ref_stems and base not in ref_stems:
                    missing = True
                    break
                matched_non_glue += 1
            elif tok == "without":
                if tok not in ref_stems:
                    missing = True
                    break
                matched_non_glue += 1
            elif tok in _HINT_GLUE_WORDS:
                continue
            else:
                if tok not in ref_stems and not any(v in ref_stems for v in _en_stem_variants(base)):
                    missing = True
                    break
                matched_non_glue += 1
        if missing or matched_non_glue == 0:
            continue
        kept.append(text)
        seen.add(text)
        if len(kept) >= 3:
            break
    return kept


def _hint_matches_reference(hint_text: str, ref_lower: str, ref_stems: set[str]) -> bool:
    del ref_lower  # ref_stems already contains every raw lowercased token and stem variant.
    en_only = _extract_hint_english(hint_text)
    en_alpha_words = [w for w in en_only.split() if any(ch.isalpha() for ch in w)]
    en_tokens = _EN_WORDS_2_RE.findall(en_only)
    if not en_tokens or len(en_tokens) > 4 or len(en_alpha_words) > 4:
        return False
    content_tokens = [t.lower() for t in en_tokens if t.lower() not in _HINT_GLUE_WORDS]
    check_tokens = content_tokens or [t.lower() for t in en_tokens]
    matched = sum(
        1
        for tok in check_tokens
        if tok in ref_stems or any(v in ref_stems for v in _en_stem_variants(tok))
    )
    return matched == len(check_tokens) or (len(check_tokens) >= 3 and matched / len(check_tokens) >= 0.75)


def _ground_vocab_hints(
    raw_hints: Any,
    reference_en: str,
    fallback_hints: Any = None,
) -> list[str]:
    ref_lower = str(reference_en or "").lower()
    ref_words = _EN_LOWER_2_RE.findall(ref_lower)
    ref_stems = {v for w in ref_words for v in _en_stem_variants(w)}

    def _collect(candidates: Any) -> list[str]:
        kept: list[str] = []
        seen_kept: set[str] = set()
        if not isinstance(candidates, list):
            return kept
        for item in candidates:
            text = _format_hint_entry(item)
            if not text or text in seen_kept:
                continue
            if _hint_matches_reference(text, ref_lower, ref_stems):
                kept.append(text)
                seen_kept.add(text)
                if len(kept) >= 4:
                    break
        return kept

    grounded = _collect(raw_hints)
    if grounded:
        return grounded
    fb_grounded = _collect(fallback_hints)
    if fb_grounded:
        return fb_grounded
    # Extract clean content words directly from reference_en so unrelated reading jargon is never shown
    extracted: list[str] = []
    seen_extracted: set[str] = set()
    for w in _EN_CONTENT_WORD_RE.findall(str(reference_en or "")):
        wl = w.lower()
        if wl not in _WORD_COMPLETION_STOPWORDS and wl not in seen_extracted:
            extracted.append(wl)
            seen_extracted.add(wl)
            if len(extracted) >= 4:
                break
    return extracted


def _normalize_en_translation(
    raw_trans: Any,
    fallback_trans: dict[str, Any],
    *,
    expected_task_type: str | None = None,
) -> dict[str, Any]:
    if not (
        isinstance(raw_trans, dict)
        and str(raw_trans.get("cn_prompt", "")).strip()
        and str(raw_trans.get("reference_en", "")).strip()
    ):
        fb_copy = copy.deepcopy(fallback_trans)
        fb_ref = str(fb_copy.get("reference_en", "")).strip()
        fb_hints = _ground_vocab_hints(
            fb_copy.get("vocab_hints") or fb_copy.get("hints"), fb_ref
        )
        fb_skeletons = _ground_skeleton_patterns(
            fb_copy.get("skeleton_patterns") or fb_copy.get("lego_blocks") or [], fb_ref
        )
        fb_copy["vocab_hints"] = fb_hints
        fb_copy["hints"] = fb_hints
        fb_copy["skeleton_patterns"] = fb_skeletons
        fb_copy["lego_blocks"] = fb_skeletons
        return fb_copy
    raw_tt = str(raw_trans.get("task_type", "")).strip().lower()
    task_type = (
        "write_email"
        if raw_tt == "write_email" or expected_task_type == "write_email"
        else "academic_discussion"
    )
    reference_en = str(raw_trans["reference_en"]).strip()
    raw_hints = raw_trans.get("vocab_hints")
    if not raw_hints:
        raw_hints = raw_trans.get("hints")
    fb_hints = fallback_trans.get("vocab_hints") or fallback_trans.get("hints") or []
    grounded_hints = _ground_vocab_hints(raw_hints, reference_en, fb_hints)

    raw_skeletons = raw_trans.get("skeleton_patterns")
    if not raw_skeletons:
        raw_skeletons = raw_trans.get("lego_blocks")
    skeletons = _ground_skeleton_patterns(raw_skeletons, reference_en)

    out: dict[str, Any] = {
        "task_type": task_type,
        "topic": str(raw_trans.get("topic", fallback_trans["topic"])).strip()
        or fallback_trans["topic"],
        "cn_prompt": _sanitize_en_cn_prompt(str(raw_trans["cn_prompt"])),
        "vocab_hints": grounded_hints,
        "hints": grounded_hints,
        "reference_en": reference_en,
        "skeleton_patterns": skeletons,
        "lego_blocks": skeletons,
        "pitfalls_cn": [
            str(x).strip()
            for x in (raw_trans.get("pitfalls_cn") or fallback_trans["pitfalls_cn"])
            if str(x).strip()
        ][:4],
    }
    if task_type == "write_email":
        raw_es = raw_trans.get("email_scenario")
        fb_es = fallback_trans.get("email_scenario") or _EN_EMAIL_FALLBACK["email_scenario"]
        if isinstance(raw_es, dict):
            goals = [
                str(g).strip()
                for g in (raw_es.get("goals_cn") or fb_es.get("goals_cn") or [])
                if str(g).strip()
            ][:3]
            out["email_scenario"] = {
                "recipient": str(raw_es.get("recipient", "")).strip() or str(fb_es.get("recipient", "Professor")),
                "subject_cn": str(raw_es.get("subject_cn", "")).strip() or str(fb_es.get("subject_cn", "校园事务沟通")),
                "goals_cn": goals or list(fb_es.get("goals_cn") or []),
            }
        else:
            out["email_scenario"] = dict(fb_es)
    else:
        prof_q = str(raw_trans.get("professor_question_en", "")).strip()
        if prof_q:
            out["professor_question_en"] = prof_q
        raw_posts = raw_trans.get("student_posts")
        if isinstance(raw_posts, list):
            posts: list[dict[str, str]] = []
            for post in raw_posts[:2]:
                if not isinstance(post, dict):
                    continue
                name = str(post.get("name", "")).strip()
                stance = str(post.get("stance_en", "")).strip()
                if name and stance:
                    posts.append({"name": name, "stance_en": stance})
            if posts:
                out["student_posts"] = posts
    return out


def _shuffle_en_chunks(chunks: list[str], seed: str, target_answer: str = "") -> list[str]:
    if len(chunks) <= 1:
        return list(chunks)
    seed_int = int.from_bytes(
        hashlib.sha256(seed.encode("utf-8")).digest()[:8],
        "big",
    )
    rng = random.Random(seed_int)
    ans_norm = _PUNCT_WS_RE.sub(" ", target_answer).strip().lower()
    shuffled = list(chunks)
    for _ in range(10):
        rng.shuffle(shuffled)
        cand_norm = _PUNCT_WS_RE.sub(" ", " ".join(shuffled)).strip().lower()
        if shuffled != chunks and (not ans_norm or cand_norm != ans_norm):
            return shuffled
    # Deterministic cyclic shift if random swaps hit an accidental match
    return chunks[1:] + chunks[:1]


def _normalize_builder_tokens(text: str) -> list[str]:
    return _EN_BUILDER_TOK_RE.findall(str(text or "").lower())


_BUILDER_STOP_WORDS: frozenset[str] = frozenset({
    "a", "an", "the", "to", "of", "in", "on", "at", "for", "by", "with", "from",
    "about", "into", "over", "after", "before", "during", "between", "through",
    "is", "are", "was", "were", "be", "been", "being", "am",
    "do", "does", "did", "has", "have", "had",
    "will", "would", "can", "could", "should", "shall", "may", "might", "must",
    "that", "this", "these", "those", "it", "its",
    "i", "we", "you", "he", "she", "they", "me", "us", "him", "her", "them",
    "my", "our", "your", "his", "their",
    "and", "or", "but", "so", "if", "unless", "although", "though", "because",
    "when", "where", "why", "how", "who", "whom", "whose", "which", "whether",
    "what", "not", "no", "yes", "there", "here", "just", "very", "too", "also", "then",
    "say", "said", "tell", "told", "ask", "asked", "know", "knew", "think", "thought",
    "want", "wanted", "need", "needed",
})


def _builder_content_words(text: str) -> list[str]:
    return [
        t for t in _normalize_builder_tokens(text)
        if t not in _BUILDER_STOP_WORDS and len(t) > 1
    ]


def _has_builder_context_leak(
    context_en: str,
    answer: str,
    *,
    min_content_run: int = 3,
) -> bool:
    ctx_words = _builder_content_words(context_en)
    ans_words = _builder_content_words(answer)
    if len(ctx_words) < min_content_run or len(ans_words) < min_content_run:
        return False
    ctx_ngrams = {
        tuple(ctx_words[i : i + min_content_run])
        for i in range(len(ctx_words) - min_content_run + 1)
    }
    return any(
        tuple(ans_words[i : i + min_content_run]) in ctx_ngrams
        for i in range(len(ans_words) - min_content_run + 1)
    )


def _normalize_en_sentence_builder(
    raw: Any,
    fallback_items: list[dict[str, Any]],
    *,
    seed: str = "",
) -> list[dict[str, Any]]:
    en_builder_stats = {"leak_blocked": 0, "invalid": 0, "fallback": 0}

    def _build_item(entry: dict[str, Any], idx: int, is_fb: bool = False) -> dict[str, Any] | None:
        answer = _WS_RE.sub(" ", str(entry.get("answer", "")).strip())
        raw_chunks = entry.get("chunks")
        chunks = (
            [_WS_RE.sub(" ", str(c).strip()) for c in raw_chunks if str(c).strip()]
            if isinstance(raw_chunks, list)
            else []
        )
        if not answer or len(chunks) < 3 or (not is_fb and any(len(c.split()) > 3 for c in chunks)):
            if not is_fb:
                en_builder_stats["invalid"] += 1
            return None
        context_en = (
            str(entry.get("context_en") or entry.get("prompt_en") or "").strip()
            or "Arrange the chunks into a natural sentence."
        )
        if not is_fb and _has_builder_context_leak(context_en, answer):
            en_builder_stats["leak_blocked"] += 1
            return None
        fixed_prefix = _WS_RE.sub(" ", str(entry.get("fixed_prefix", "")).strip())
        fixed_suffix = _WS_RE.sub(" ", str(entry.get("fixed_suffix", "")).strip())
        raw_punct = str(entry.get("punctuation", "")).strip()
        punctuation = raw_punct if raw_punct in {".", "?"} else ("?" if answer.endswith("?") else ".")
        distractor = _WS_RE.sub(" ", str(entry.get("distractor", "")).strip())

        if distractor:
            d_norm = distractor.lower()
            ans_toks = Counter(_normalize_builder_tokens(answer))
            prefix_toks = Counter(_normalize_builder_tokens(fixed_prefix))
            suffix_toks = Counter(_normalize_builder_tokens(fixed_suffix))
            core_toks = ans_toks - prefix_toks - suffix_toks
            if not any(c.lower() == d_norm for c in chunks):
                chunks.append(distractor)
            removed = False
            remaining: list[str] = []
            for c in chunks:
                if not removed and c.lower() == d_norm:
                    removed = True
                    continue
                remaining.append(c)
            rem_toks = Counter(_normalize_builder_tokens(" ".join(remaining)))
            if rem_toks != core_toks:
                all_toks = rem_toks + Counter(_normalize_builder_tokens(distractor))
                if all_toks == core_toks:
                    distractor = ""
                else:
                    if not is_fb:
                        en_builder_stats["invalid"] += 1
                    return None

        target_core = answer
        if fixed_prefix and target_core.lower().startswith(fixed_prefix.lower()):
            target_core = target_core[len(fixed_prefix):].strip()
        if fixed_suffix and target_core.lower().endswith(fixed_suffix.lower()):
            target_core = target_core[: -len(fixed_suffix)].strip()

        salt = f"{seed}-en-builder-fb-{idx}" if is_fb else f"{seed}-en-builder-{idx}-{answer}"
        shuffled_chunks = _shuffle_en_chunks(chunks, salt, target_answer=target_core or answer)
        raw_accepted = entry.get("accepted_orders")
        accepted_orders: list[str] = []
        canon_norm = _WS_RE.sub(" ", re.sub(r"[^a-z0-9\s']", " ", answer.lower())).strip()
        seen_acc: set[str] = {canon_norm}
        if isinstance(raw_accepted, list):
            for alt in raw_accepted:
                if isinstance(alt, list):
                    alt_str = _WS_RE.sub(" ", " ".join(str(x).strip() for x in alt if str(x).strip())).strip()
                else:
                    alt_str = _WS_RE.sub(" ", str(alt or "").strip())
                if not alt_str:
                    continue
                alt_norm = _WS_RE.sub(" ", re.sub(r"[^a-z0-9\s']", " ", alt_str.lower())).strip()
                if not alt_norm or alt_norm in seen_acc:
                    continue
                seen_acc.add(alt_norm)
                accepted_orders.append(alt_str)
                if len(accepted_orders) >= 6:
                    break
        out_item: dict[str, Any] = {
            "context_en": context_en,
            "prompt_en": context_en,
            "context_cn": str(entry.get("context_cn", "")).strip(),
            "fixed_prefix": fixed_prefix,
            "fixed_suffix": fixed_suffix,
            "punctuation": punctuation,
            "chunks": shuffled_chunks,
            "distractor": distractor,
            "answer": answer,
            "explanation_cn": str(entry.get("explanation_cn", "")).strip()
            or "注意英文基本语序（主语 + 谓语 + 宾语 + 后置状语）。",
        }
        if accepted_orders:
            out_item["accepted_orders"] = accepted_orders
        return out_item

    normalized: list[dict[str, Any]] = []
    seen_answers: set[str] = set()
    if isinstance(raw, list):
        for idx, entry in enumerate(raw):
            if not isinstance(entry, dict):
                continue
            built = _build_item(entry, idx, is_fb=False)
            if built is not None:
                normalized.append(built)
                seen_answers.add(built["answer"].lower())
            if len(normalized) >= 5:
                break

    fallback_pool = list(fallback_items or _EN_SENTENCE_BUILDER_FALLBACK)
    if len(normalized) < 5:
        for idx, fb in enumerate(fallback_pool):
            if len(normalized) >= 5:
                break
            if not isinstance(fb, dict):
                continue
            ans_low = str(fb.get("answer", "")).strip().lower()
            if ans_low in seen_answers:
                continue
            built = _build_item(fb, idx, is_fb=True)
            if built is not None:
                normalized.append(built)
                seen_answers.add(built["answer"].lower())
                en_builder_stats["fallback"] += 1
    if isinstance(raw, list) and (en_builder_stats["leak_blocked"] or en_builder_stats["invalid"] or en_builder_stats["fallback"]):
        LOGGER.info(
            "EN builder stats (%s): leak_blocked=%d invalid=%d fallback=%d",
            seed or "unseeded",
            en_builder_stats["leak_blocked"],
            en_builder_stats["invalid"],
            en_builder_stats["fallback"],
        )
    return normalized[:5]


_JP_BARE_PARTICLES: frozenset[str] = frozenset(
    {"は", "が", "を", "に", "へ", "で", "と", "から", "まで", "より", "の", "も", "や", "ね", "よ", "か"}
)
_JP_PREDICATE_END_RE = re.compile(
    r"(?:ました|ません|でした|ませんでし|ています|ていました|ていない|でしょう|ます|です|だった|ません)[。！？]?$"
)


def _normalize_swappable_groups(
    raw_groups: Any,
    chunks: list[str],
) -> list[list[str]]:
    if not isinstance(raw_groups, list) or len(chunks) < 3:
        return []
    cleaned: list[list[str]] = []
    used_indices: set[int] = set()
    max_non_final = len(chunks) - 1  # Exclude sentence-final predicate chunk
    for group in raw_groups[:4]:
        if not isinstance(group, list):
            continue
        members = [str(c).strip() for c in group if str(c).strip()]
        if len(members) < 2 or len(members) != len(group):
            continue
        if len(set(members)) != len(members):
            continue
        if any(m in _JP_BARE_PARTICLES or m == chunks[-1] or _JP_PREDICATE_END_RE.search(m) for m in members):
            continue
        member_set = set(members)
        matched_start: int | None = None
        span = len(members)
        for start in range(0, max_non_final - span + 1):
            window_indices = range(start, start + span)
            if any(idx in used_indices for idx in window_indices):
                continue
            window = chunks[start : start + span]
            if set(window) != member_set:
                continue
            # Reject splitting noun + trailing standalone particle across group boundary
            if any(
                idx + 1 < len(chunks) and chunks[idx + 1] in _JP_BARE_PARTICLES
                for idx in window_indices
            ):
                continue
            matched_start = start
            break
        if matched_start is None:
            continue
        for idx in range(matched_start, matched_start + span):
            used_indices.add(idx)
        cleaned.append(chunks[matched_start : matched_start + span])
    return cleaned


_KATAKANA_ONLY_RE = re.compile(r"^[ァ-ヶー]+$")
_MULTI_BUNSETSU_RE = re.compile(
    r"[\u4e00-\u9fffァ-ヶー]+[でをにがはへと][\u4e00-\u9fffァ-ヶー]+[でをにがはへと]"
)


def _is_valid_jlpt_chunk(chunk: str) -> bool:
    """Enforce fine-grained JLPT 文の組み立て block size (1-6 chars; <=7 for single katakana loanword)."""
    s = str(chunk or "").strip()
    if not s or _WS_RE.search(s):
        return False
    if _ASCII_WORD2_RE.search(s):
        return False
    if not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", s):
        return False
    max_len = 7 if _KATAKANA_ONLY_RE.match(s) else 6
    if len(s) > max_len:
        return False
    if _MULTI_BUNSETSU_RE.search(s):
        return False
    return True


def _assign_jlpt_builder_options(items: Sequence[dict[str, Any]], seed: str) -> list[dict[str, Any]]:
    """Shuffle each JLPT jp_builder item's 4 chunks into A/B/C/D with balanced, streak-free ★ answers."""
    proxies: list[dict[str, Any]] = []
    valid_items: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        chunks = [str(c).strip() for c in (item.get("chunks") or []) if str(c).strip()]
        if len(chunks) != 4:
            valid_items.append(copy.deepcopy(item))
            proxies.append({"options": chunks, "answer_index": 0})
            continue
        star_idx = 2
        valid_items.append(copy.deepcopy(item))
        proxies.append({"options": list(chunks), "answer_index": star_idx})
    shuffled = shuffle_mcq_batch_balanced(proxies, seed=seed)
    out: list[dict[str, Any]] = []
    for item, shuf in zip(valid_items, shuffled):
        chunks = [str(c).strip() for c in (item.get("chunks") or []) if str(c).strip()]
        if len(chunks) == 4 and len(shuf.get("options") or []) == 4:
            ans_idx = int(shuf.get("answer_index", 0))
            ans_letter = chr(65 + ans_idx)
            item["prefix_jp"] = str(item.get("prefix_jp", "")).strip()
            item["suffix_jp"] = str(item.get("suffix_jp", "")).strip()
            item["star_index"] = 2
            item["chunks"] = chunks
            item["options"] = list(shuf["options"])
            item["answer_index"] = ans_idx
            item["answer"] = ans_letter
            item["answer_letter"] = ans_letter
        out.append(item)
    return out


def _balance_jp_cloze_blanks(items: Sequence[dict[str, Any]], seed: str) -> list[dict[str, Any]]:
    """Route all blanks across the day's jp_particle_cloze items through shuffle_mcq_batch_balanced."""
    cloned = [copy.deepcopy(item) for item in items if isinstance(item, dict)]
    flat_proxies: list[dict[str, Any]] = []
    refs: list[tuple[int, int]] = []
    for item_i, item in enumerate(cloned):
        for slot_i, b in enumerate(item.get("blanks") or []):
            if not isinstance(b, dict):
                continue
            opts = [str(o).strip() for o in (b.get("options") or []) if str(o).strip()]
            ans = str(b.get("answer", "")).strip()
            if len(opts) >= 2 and ans in opts:
                flat_proxies.append({"options": opts, "answer_index": opts.index(ans)})
                refs.append((item_i, slot_i))
    if flat_proxies:
        shuffled = shuffle_mcq_batch_balanced(flat_proxies, seed=seed)
        for (item_i, slot_i), shuf in zip(refs, shuffled):
            b = cloned[item_i]["blanks"][slot_i]
            b["options"] = list(shuf["options"])
            b["answer_index"] = int(shuf["answer_index"])
            b["answer_letter"] = str(shuf.get("answer_letter", chr(65 + int(shuf["answer_index"]))))
    return cloned


_LONG_VOWEL_GROUPS: tuple[tuple[str, set[str]], ...] = (
    ("あかさたなはまやらわがざだばぱぁゃ", {"あ"}),
    ("いきしちにひみりぎじぢびぴぃ", {"い"}),
    ("うくすつぬふむゆるぐずづぶぷぅゅ", {"う"}),
    ("えけせてねへめれげぜでべぺぇ", {"え", "い"}),
    ("おこそとのほもよろをごぞどぼぽぉょ", {"お", "う"}),
)


_LONG_VOWEL_TAILS: dict[str, frozenset[str]] = {
    ch: frozenset(tails)
    for row_chars, tails in _LONG_VOWEL_GROUPS
    for ch in row_chars
}


def _to_hiragana(text: str) -> str:
    return str(text or "").strip().translate(_KATA_TO_HIRA_TRANS)


def _collapse_long_vowels(kana: str) -> str:
    stripped = kana.replace("ー", "")
    out: list[str] = []
    for ch in stripped:
        if out:
            tails = _LONG_VOWEL_TAILS.get(out[-1])
            if tails and ch in tails:
                continue
        out.append(ch)
    return "".join(out)


def _is_valid_phonetic_pair(pair_type: str, kana_a: str, kana_b: str) -> bool:
    norm_a = _to_hiragana(kana_a)
    norm_b = _to_hiragana(kana_b)
    if not norm_a or not norm_b or norm_a == norm_b:
        return False
    if not _HIRA_ONLY_RE.fullmatch(norm_a) or not _HIRA_ONLY_RE.fullmatch(norm_b):
        return False
    if "促" in pair_type:
        if abs(len(norm_a) - len(norm_b)) != 1 or ("っ" in norm_a) == ("っ" in norm_b):
            return False
        with_sokuon = norm_a if "っ" in norm_a else norm_b
        without_sokuon = norm_b if with_sokuon is norm_a else norm_a
        # Japanese phonology: p-row (ぱぴぷぺぽ) after っ corresponds to h-row (はひふへほ) in the plain form (e.g. きっぷ vs きふ).
        stripped = with_sokuon.replace("っ", "")
        if stripped == without_sokuon:
            return True
        idx = with_sokuon.find("っ")
        if idx >= 0 and idx + 1 < len(with_sokuon) and with_sokuon[idx + 1] in "ぱぴぷぺぽ":
            relaxed = with_sokuon[:idx] + with_sokuon[idx + 1].translate(_P_TO_H_TRANS) + with_sokuon[idx + 2 :]
            return relaxed == without_sokuon
        return False
    return (
        abs(len(norm_a) - len(norm_b)) >= 1
        and _collapse_long_vowels(norm_a) == _collapse_long_vowels(norm_b)
    )


_JP_PERSON_HONORIFIC_RE = re.compile(
    r"([A-Za-z]|[\u4e00-\u9fffァ-ヶー]{1,6})(?:さん|くん|君|ちゃん)"
)
_JP_NON_PERSON_STEMS: frozenset[str] = frozenset(
    {
        "店員",
        "お客",
        "客",
        "みな",
        "皆",
        "お母",
        "お父",
        "お兄",
        "お姉",
        "おじ",
        "おば",
        "おじい",
        "おばあ",
        "お医者",
        "運転手",
        "駅員",
        "警察",
        "奥",
        "お嬢",
        "お宅",
    }
)
_JP_GENERIC_SPEAKERS: frozenset[str] = frozenset(
    {
        "A",
        "B",
        "C",
        "D",
        "男",
        "女",
        "男性",
        "女性",
        "男の人",
        "女の人",
        "店員",
        "お客さん",
        "店員さん",
        "学生",
        "先生",
        "友達",
    }
)


def _build_jp_phonetics_pool() -> tuple[dict[str, Any], ...]:
    pool: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    sources = [
        p
        for bank in _JAPANESE_FALLBACK_BANK
        for p in (bank.get("jp_phonetics") or ())
    ] + list(_JP_PHONETICS_EXTRA_FALLBACK)
    for p in sources:
        if not isinstance(p, dict):
            continue
        pair_type = "长音" if "长" in str(p.get("pair_type", "")) else "促音"
        tk = str(p.get("target_kana", "")).strip()
        dk = str(p.get("distractor_kana", "")).strip()
        if not tk or not dk or not _is_valid_phonetic_pair(pair_type, tk, dk):
            continue
        key = _phonetic_pair_key(tk, dk)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        pool.append({**p, "pair_type": pair_type})
    return tuple(pool)


_JP_PHONETICS_POOL: tuple[dict[str, Any], ...] = _build_jp_phonetics_pool()


def _jp_dialogue_uses_unspoken_name(
    lines: list[dict[str, Any]],
    questions: list[dict[str, Any]],
) -> bool:
    """Return True if blind-listening questions/options name a character never spoken in jp_plain."""
    spoken_text = "\n".join(str(line.get("jp_plain", "")) for line in lines if isinstance(line, dict))
    speaker_names: set[str] = set()
    for line in lines:
        if not isinstance(line, dict):
            continue
        spk = str(line.get("speaker", "")).strip()
        base = _HONORIFIC_TAIL_RE.sub("", spk).strip()
        if (
            spk
            and spk not in _JP_GENERIC_SPEAKERS
            and base
            and base not in _JP_GENERIC_SPEAKERS
            and base not in _JP_NON_PERSON_STEMS
        ):
            speaker_names.add(base)

    unspoken_speakers = [s for s in speaker_names if s not in spoken_text]
    for q in questions:
        if not isinstance(q, dict):
            continue
        texts = [str(q.get("question", ""))] + [str(opt) for opt in (q.get("options") or [])]
        for txt in texts:
            for match in _JP_PERSON_HONORIFIC_RE.finditer(txt):
                stem = match.group(1).strip()
                if not stem or stem in _JP_NON_PERSON_STEMS or stem in _JP_GENERIC_SPEAKERS:
                    continue
                if stem not in spoken_text:
                    return True
            for s_name in unspoken_speakers:
                if s_name in txt:
                    return True
    return False


def _build_jp_repair_prompt(
    run_date: str,
    japanese_level: str,
    japanese_week: int,
    missing_counts: dict[str, int],
    avoid_refs: Sequence[dict[str, str]],
    blocked_notes: Sequence[str],
    grammar_matrix: dict[str, list[dict[str, str]]],
    cooldown_words: Sequence[str] = (),
) -> str:
    week = min(4, max(1, int(japanese_week or 1)))
    plan = JAPANESE_WEEK_CURRICULUM[week]
    daily_theme = _select_jp_daily_theme(run_date)
    requested_parts: list[str] = []
    if missing_counts.get("jp_translation", 0) > 0:
        n = missing_counts["jp_translation"]
        g_txt = " / ".join(f"{g['pattern']}（{g['hint']}）" for g in grammar_matrix["jp_translation"])
        requested_parts.append(
            f'- "jp_translation": array of EXACTLY {n} new item(s) using [{g_txt}] with schema '
            "{{cn_prompt, hints (3 vocab hints with kana), polite_jp, polite_kana, casual_jp, particle_breakdown_cn}}."
        )
    if missing_counts.get("jp_builder", 0) > 0:
        n = missing_counts["jp_builder"]
        g_txt = " / ".join(f"{g['pattern']}（{g['hint']}）" for g in grammar_matrix["jp_builder"])
        requested_parts.append(
            f'- "jp_builder": array of EXACTLY {n} new authentic JLPT 文の組み立て item(s) using [{g_txt}] with schema '
            "{{cn_prompt, prefix_jp (fixed opening before blank 1, may be ''), "
            "chunks (EXACTLY 4 fine-grained short Japanese blocks in correct order; EACH block 1-6 chars, <=7 ONLY for a single katakana loanword; NEVER pack two nouns+particles like 図書館で本を into one chunk), "
            "suffix_jp (fixed closing after blank 4, e.g. '。' or 'ます。'), "
            "star_index (ALWAYS 2), accepted_orders, valid_orders_note_cn, grammar_tip_cn}}."
        )
    if missing_counts.get("jp_particle_cloze", 0) > 0:
        n = missing_counts["jp_particle_cloze"]
        g_txt = " / ".join(f"{g['pattern']}（{g['hint']}）" for g in grammar_matrix["jp_particle_cloze"])
        requested_parts.append(
            f'- "jp_particle_cloze": array of EXACTLY {n} new item(s) using [{g_txt}] with schema '
            "{{cn_prompt, template_jp (1-2 exact '___' blanks), blanks: [{{options (4 distinct single-particle strings; STRICT UNIQUE-ANSWER: cn_prompt is hidden pre-answer, so ONLY answer may be grammatically natural—NEVER pair で/に with 預ける or 書く, と/や, から/まで, は/に after 〜前, or が/は before ありません/あります), answer, image_tip_cn}}]}}."
        )
    avoid_list = "；".join(
        (f"{r['cn_prompt'][:28]}/{r['polite_jp'][:30]}" if r.get("cn_prompt") and r.get("polite_jp") else (r.get("cn_prompt") or r.get("polite_jp", ""))[:36])
        for r in avoid_refs[:84]
        if r.get("cn_prompt") or r.get("polite_jp")
    )
    cooldown_line = (
        f"COOLDOWN WORDS (avoid reusing): {'、'.join(cooldown_words[:18])}\n"
        if cooldown_words
        else ""
    )
    blocked_line = (
        f"Rejected draft items to replace (too similar): {'；'.join(blocked_notes[:8])}\n"
        if blocked_notes
        else ""
    )
    return (
        f"You are repairing ONLY missing/duplicate Japanese drill slots for {run_date} ({japanese_level}, {plan['label']}).\n"
        f"Active Scene: {daily_theme['label']} ({daily_theme['focus']})\n"
        f"Grammar Scope: {plan['prompt_rule']} Avoid N3/N2. Use standard Japanese Shinjitai kanji (美術館, 展示, 展覧, 図書館, 電車, 毎週) — NEVER Simplified Chinese characters in Japanese fields.\n"
        f"{cooldown_line}"
        f"{blocked_line}"
        "ALL returned sentences MUST be completely different from each other AND from these avoided sentences:\n"
        f"{avoid_list}\n\n"
        "Return a SINGLE JSON object containing ONLY these keys:\n"
        + "\n".join(requested_parts)
    )


def _extract_valid_jp_translations(
    raw_items: Any,
    seen_refs: list[dict[str, str]],
    target_count: int,
    *,
    today_refs: list[dict[str, str]] | None = None,
    blocked_notes: list[str] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    accepted: list[dict[str, Any]] = []
    blocked = 0
    if not isinstance(raw_items, list):
        return accepted, blocked
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        cn_prompt = str(item.get("cn_prompt", "")).strip()
        polite_jp = _normalize_jp_shinjitai(str(item.get("polite_jp", "")).strip())
        casual_jp = _normalize_jp_shinjitai(str(item.get("casual_jp", polite_jp)).strip())
        if not cn_prompt or not polite_jp:
            blocked += 1
            continue
        if any(
            _is_jp_near_duplicate(
                cn_prompt,
                polite_jp,
                r["cn_prompt"],
                r["polite_jp"],
                cand_casual=casual_jp,
                other_casual=r["casual_jp"],
            )
            for r in seen_refs
        ) or (
            today_refs is not None
            and any(
                _has_same_day_noun_overlap(cn_prompt, polite_jp, r["cn_prompt"], r["polite_jp"])
                for r in today_refs
            )
        ):
            blocked += 1
            if blocked_notes is not None:
                blocked_notes.append(f"trans:{cn_prompt[:24]}")
            LOGGER.info("Skipped duplicate/noun-colliding AI jp_translation: %s", cn_prompt)
            continue
        entry = {
            "cn_prompt": cn_prompt,
            "hints": [str(h).strip() for h in (item.get("hints") or []) if str(h).strip()][:4],
            "polite_jp": polite_jp,
            "polite_kana": str(item.get("polite_kana", "")).strip(),
            "casual_jp": casual_jp,
            "particle_breakdown_cn": str(item.get("particle_breakdown_cn", "")).strip(),
        }
        accepted.append(entry)
        ref = {"cn_prompt": cn_prompt, "polite_jp": polite_jp, "casual_jp": casual_jp}
        seen_refs.append(ref)
        if today_refs is not None:
            today_refs.append(ref)
        if len(accepted) >= target_count:
            break
    return accepted, blocked


def _extract_valid_jp_builders(
    raw_items: Any,
    seen_refs: list[dict[str, str]],
    target_count: int,
    *,
    today_refs: list[dict[str, str]] | None = None,
    blocked_notes: list[str] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    accepted: list[dict[str, Any]] = []
    blocked = 0
    if not isinstance(raw_items, list):
        return accepted, blocked
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        cn_prompt = str(entry.get("cn_prompt") or entry.get("prompt_cn") or "").strip()
        prefix_jp = _normalize_jp_shinjitai(str(entry.get("prefix_jp", "")).strip())
        suffix_jp = _normalize_jp_shinjitai(str(entry.get("suffix_jp", "")).strip())
        chunks_raw = entry.get("chunks")
        if not cn_prompt or not isinstance(chunks_raw, list):
            blocked += 1
            continue
        chunks = [_normalize_jp_shinjitai(str(c).strip()) for c in chunks_raw if str(c).strip()]
        # Authentic JLPT 文の組み立て: EXACTLY 4 fine-grained short blocks (1-6 chars; <=7 single katakana).
        if len(chunks) != 4 or not all(_is_valid_jlpt_chunk(c) for c in chunks):
            blocked += 1
            if blocked_notes is not None:
                blocked_notes.append(f"builder-granularity:{cn_prompt[:24]}")
            LOGGER.info("Rejected jp_builder failing JLPT 4-chunk granularity guard: %s (%s)", cn_prompt, chunks)
            continue
        joined = f"{prefix_jp}{''.join(chunks)}{suffix_jp}"
        if _ASCII_WORD2_RE.search(joined) or not _TWO_KANA_RE.search(joined):
            blocked += 1
            continue
        if any(
            _is_jp_near_duplicate(cn_prompt, joined, r.get("cn_prompt", ""), r.get("polite_jp", ""))
            for r in seen_refs
        ) or (
            today_refs is not None
            and any(
                _has_same_day_noun_overlap(cn_prompt, joined, r.get("cn_prompt", ""), r.get("polite_jp", ""))
                for r in today_refs
            )
        ):
            blocked += 1
            if blocked_notes is not None:
                blocked_notes.append(f"builder:{cn_prompt[:24]}")
            LOGGER.info("Skipped duplicate/noun-colliding AI jp_builder: %s", cn_prompt)
            continue
        accepted_orders: list[list[str]] = []
        raw_accepted = entry.get("accepted_orders")
        if isinstance(raw_accepted, list):
            expected_sorted = sorted(chunks)
            for cand in raw_accepted[:6]:
                if not isinstance(cand, list):
                    continue
                cand_chunks = [str(c).strip() for c in cand if str(c).strip()]
                if (
                    len(cand_chunks) == 4
                    and cand_chunks != chunks
                    and sorted(cand_chunks) == expected_sorted
                    and cand_chunks not in accepted_orders
                ):
                    accepted_orders.append(cand_chunks)
        swappable_groups = _normalize_swappable_groups(entry.get("swappable_groups"), chunks)
        tip = (
            str(entry.get("grammar_tip_cn") or entry.get("explanation_cn") or "").strip()
            or "结合前后接续（前缀与句尾）先锁定第 1 和第 4 空，再确定 ★ 位置。"
        )
        accepted.append(
            {
                "cn_prompt": cn_prompt,
                "prefix_jp": prefix_jp,
                "chunks": chunks,
                "suffix_jp": suffix_jp,
                "star_index": 2,
                "accepted_orders": accepted_orders,
                "swappable_groups": swappable_groups,
                "valid_orders_note_cn": str(entry.get("valid_orders_note_cn", "")).strip()
                or "先根据句首与句尾的接续词锁定两端，再按助词搭配排好中间两空。",
                "grammar_tip_cn": tip,
                "explanation_cn": tip,
            }
        )
        ref = {"cn_prompt": cn_prompt, "polite_jp": joined, "casual_jp": ""}
        seen_refs.append(ref)
        if today_refs is not None:
            today_refs.append(ref)
        if len(accepted) >= target_count:
            break
    return accepted, blocked


def _extract_valid_jp_clozes(
    raw_items: Any,
    seen_refs: list[dict[str, str]],
    target_count: int,
    *,
    today_refs: list[dict[str, str]] | None = None,
    blocked_notes: list[str] | None = None,
    seed: str = "",
) -> tuple[list[dict[str, Any]], int]:
    accepted: list[dict[str, Any]] = []
    blocked = 0
    if not isinstance(raw_items, list):
        return accepted, blocked
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        cn_prompt = str(entry.get("cn_prompt", "")).strip()
        template_jp = _normalize_jp_shinjitai(str(entry.get("template_jp", "")).strip())
        blanks_raw = entry.get("blanks")
        slot_count = template_jp.count("___")
        if (
            not cn_prompt
            or not template_jp
            or slot_count < 1
            or slot_count > 3
            or not isinstance(blanks_raw, list)
            or len(blanks_raw) != slot_count
        ):
            blocked += 1
            continue
        if _ASCII_WORD2_RE.search(template_jp):
            blocked += 1
            continue
        blanks_out: list[dict[str, Any]] = []
        valid_entry = True
        for slot_i, b in enumerate(blanks_raw):
            if not isinstance(b, dict):
                valid_entry = False
                break
            answer = str(b.get("answer", "")).strip()
            opts_raw = b.get("options") if isinstance(b.get("options"), list) else []
            opts = list(dict.fromkeys(str(o).strip() for o in opts_raw if str(o).strip()))[:4]
            if not answer or answer not in opts:
                if answer:
                    opts = [answer, *[o for o in opts if o != answer]][:4]
            if not answer or len(opts) != 4:
                valid_entry = False
                break
            blanks_out.append(
                {
                    "options": opts,
                    "answer": answer,
                    "image_tip_cn": str(b.get("image_tip_cn", "")).strip()
                    or "对照核心助词意象（で舞台/工具、に落点、を抓手、が主语）。",
                }
            )
        if not valid_entry:
            blocked += 1
            continue
        filled_jp = _jp_cloze_filled_text({"template_jp": template_jp, "blanks": blanks_out})
        if any(
            _is_jp_near_duplicate(cn_prompt, filled_jp, r.get("cn_prompt", ""), r.get("polite_jp", ""))
            for r in seen_refs
        ) or (
            today_refs is not None
            and any(
                _has_same_day_noun_overlap(cn_prompt, filled_jp, r.get("cn_prompt", ""), r.get("polite_jp", ""))
                for r in today_refs
            )
        ):
            blocked += 1
            if blocked_notes is not None:
                blocked_notes.append(f"cloze:{cn_prompt[:24]}")
            LOGGER.info("Skipped duplicate/noun-colliding AI jp_particle_cloze: %s", cn_prompt)
            continue
        accepted.append(
            {
                "cn_prompt": cn_prompt,
                "template_jp": template_jp,
                "blanks": blanks_out,
            }
        )
        ref = {"cn_prompt": cn_prompt, "polite_jp": filled_jp, "casual_jp": ""}
        seen_refs.append(ref)
        if today_refs is not None:
            today_refs.append(ref)
        if len(accepted) >= target_count:
            break
    return accepted, blocked


def _normalize_japanese_pack(
    raw: dict[str, Any] | None,
    fallback: dict[str, Any],
    japanese_level: str,
    japanese_week: int = 1,
    *,
    run_date: str = "",
    recent_jp_prompts: Sequence[str] | None = None,
    recent_jp_history: Sequence[dict[str, str]] | None = None,
    recent_builder_history: Sequence[dict[str, str]] | None = None,
    recent_cloze_history: Sequence[dict[str, str]] | None = None,
    recent_phonetics_history: Sequence[tuple[str, str]] | None = None,
    recent_qr_history: Sequence[str] | None = None,
    jp_cooldown_words: Sequence[str] | None = None,
    repair_fn: Callable[[str], Any] | None = None,
) -> dict[str, Any]:
    stage = resolve_jp_stage(japanese_level, japanese_week)
    tier_key = "N4" if stage["tier"] in ("N4", "N3") else "N5"
    listening_mode = str(fallback.get("jp_listening_mode") or select_jp_listening_mode(run_date or str(fallback.get("date", ""))))
    fb_builder = fallback.get("jp_builder") or (
        _JP_N4_BUILDER_FALLBACK if tier_key == "N4" else _JP_BUILDER_FALLBACK_BY_WEEK.get(japanese_week, _JP_BUILDER_FALLBACK_BY_WEEK[1])
    )
    fb_cloze = fallback.get("jp_particle_cloze") or (
        _JP_N4_CLOZE_FALLBACK if tier_key == "N4" else _JP_CLOZE_FALLBACK_BY_WEEK.get(japanese_week, _JP_CLOZE_FALLBACK_BY_WEEK[1])
    )
    fb_qr = fallback.get("jp_quick_response") or _JP_QUICK_RESPONSE_FALLBACK_BY_TIER[tier_key]
    if not isinstance(raw, dict):
        LOGGER.info(
            "JP pack fallback (%s): raw response invalid; using static fallback",
            run_date or str(fallback.get("date", "")) or "unseeded",
        )
        return {
            "jp_dialogue": fallback["jp_dialogue"],
            "jp_listening_mode": listening_mode,
            "jp_quick_response": fb_qr,
            "jp_phonetics": fallback["jp_phonetics"],
            "jp_translation": fallback["jp_translation"],
            "jp_builder": fb_builder,
            "jp_particle_cloze": fb_cloze,
        }

    fb_dlg = fallback["jp_dialogue"]
    dlg_raw = raw.get("jp_dialogue")
    jp_dialogue = fb_dlg
    if isinstance(dlg_raw, dict) and isinstance(dlg_raw.get("lines"), list):
        lines_out: list[dict[str, Any]] = []
        for idx, line in enumerate(dlg_raw["lines"][:5]):
            if not isinstance(line, dict):
                continue
            jp_plain = _normalize_jp_shinjitai(str(line.get("jp_plain", "")).strip())
            cn = str(line.get("cn", "")).strip()
            if not jp_plain or not cn:
                continue
            if _ASCII_WORD2_RE.search(jp_plain) or not _TWO_KANA_RE.search(jp_plain):
                lines_out = []
                break
            segments = _sanitize_jp_ruby_segments(line.get("segments"), jp_plain)
            lines_out.append(
                {
                    "speaker": str(line.get("speaker", "A" if idx % 2 == 0 else "B")).strip(),
                    "jp_plain": jp_plain,
                    "segments": segments,
                    "cn": cn,
                    "note_cn": str(line.get("note_cn", "")).strip(),
                }
            )
        if len(lines_out) >= 2:
            raw_dlg_questions = dlg_raw.get("questions")
            has_raw_dlg_questions = isinstance(raw_dlg_questions, list) and len(raw_dlg_questions) > 0
            normalized_dlg_questions = [
                {
                    **q,
                    "question": _normalize_jp_shinjitai(str(q.get("question", ""))),
                    "options": [_normalize_jp_shinjitai(str(o)) for o in (q.get("options") or [])],
                }
                for q in _normalize_quiz_list(
                    raw_dlg_questions,
                    fb_dlg["questions"],
                    2,
                    shuffle=True,
                    seed=f"{run_date or fallback.get('date', '')}-jp-dlg",
                )
            ]
            if has_raw_dlg_questions and _jp_dialogue_uses_unspoken_name(
                lines_out, normalized_dlg_questions
            ):
                LOGGER.warning(
                    "Rejected jp_dialogue because questions/options reference a speaker name never spoken aloud in jp_plain."
                )
            else:
                particles_out: list[dict[str, str]] = []
                for p in (dlg_raw.get("particles") or [])[:4]:
                    if isinstance(p, dict) and str(p.get("particle", "")).strip():
                        particles_out.append(
                            {
                                "particle": _normalize_jp_shinjitai(str(p["particle"]).strip()),
                                "role_cn": str(p.get("role_cn", "")).strip(),
                                "example": _normalize_jp_shinjitai(str(p.get("example", "")).strip()),
                            }
                        )
                jp_dialogue = {
                    "title": _normalize_jp_shinjitai(str(dlg_raw.get("title", fb_dlg["title"])).strip()) or fb_dlg["title"],
                    "scene_cn": str(dlg_raw.get("scene_cn", fb_dlg["scene_cn"])).strip()
                    or fb_dlg["scene_cn"],
                    "level": str(dlg_raw.get("level", japanese_level)).strip() or japanese_level,
                    "lines": lines_out,
                    "questions": normalized_dlg_questions,
                    "particles": particles_out or fb_dlg["particles"],
                }

    phon_raw = raw.get("jp_phonetics")
    fb_phonetics = fallback["jp_phonetics"]
    phon_blocked: set[tuple[str, str]] = set(recent_phonetics_history or ())
    phon_seen_today: set[tuple[str, str]] = set()
    phonetics_out: list[dict[str, Any]] = []
    if isinstance(phon_raw, list):
        for slot_idx, p in enumerate(phon_raw):
            if not isinstance(p, dict):
                continue
            pair_type = "长音" if "长" in str(p.get("pair_type", "")) else "促音"
            t_word = _normalize_jp_shinjitai(str(p.get("target_word", "")).strip())
            t_kana = str(p.get("target_kana", "")).strip()
            d_word = _normalize_jp_shinjitai(str(p.get("distractor_word", "")).strip())
            d_kana = str(p.get("distractor_kana", "")).strip()
            key = _phonetic_pair_key(t_kana, d_kana)
            if (
                t_word
                and t_kana
                and d_word
                and d_kana
                and key not in phon_blocked
                and key not in phon_seen_today
                and _is_valid_phonetic_pair(pair_type, t_kana, d_kana)
            ):
                phon_seen_today.add(key)
                cand_phon = {
                    "pair_type": pair_type,
                    "target_word": t_word,
                    "target_kana": t_kana,
                    "target_meaning": str(p.get("target_meaning", "")).strip(),
                    "distractor_word": d_word,
                    "distractor_kana": d_kana,
                    "distractor_meaning": str(p.get("distractor_meaning", "")).strip(),
                    "sample_sentence": _normalize_jp_shinjitai(str(p.get("sample_sentence", t_word)).strip()),
                    "sample_cn": str(p.get("sample_cn", "")).strip(),
                    "tip_cn": str(p.get("tip_cn", "")).strip(),
                }
                phon_seed = f"{run_date or fallback.get('date', '')}-phon-swap-{len(phonetics_out)}-{key}"
                phonetics_out.append(_maybe_swap_phonetic_pair(cand_phon, phon_seed))
                if len(phonetics_out) >= 3:
                    break
    phon_ai_count = len(phonetics_out)
    if len(phonetics_out) < 3:
        if not phonetics_out and not phon_blocked:
            phonetics_out = fb_phonetics
        else:
            top_up_p = _select_deduped_jp_phonetics(
                run_date or str(fallback.get("date", "")),
                recent_phonetics_history,
                count=3 - len(phonetics_out),
                existing_items=phonetics_out,
            )
            phonetics_out.extend(top_up_p)
    if len(phonetics_out) < 3:
        phonetics_out = fb_phonetics
    phon_fallback_count = max(0, len(phonetics_out) - phon_ai_count)
    if phon_fallback_count > 0:
        LOGGER.info(
            "JP phonetics stats (%s): ai=%d fallback=%d",
            run_date or str(fallback.get("date", "")) or "unseeded",
            phon_ai_count,
            phon_fallback_count,
        )

    unified_history = _coerce_jp_history(
        recent_jp_history,
        recent_jp_prompts,
        recent_builder_history,
        recent_cloze_history,
    )
    selected_today: list[dict[str, str]] = []
    blocked_notes: list[str] = []
    effective_seed = run_date or str(fallback.get("date", ""))
    stats = {
        "jp_translation": {"blocked": 0, "repaired": 0, "fallback": 0},
        "jp_builder": {"blocked": 0, "repaired": 0, "fallback": 0},
        "jp_particle_cloze": {"blocked": 0, "repaired": 0, "fallback": 0},
    }

    # Pass 1: Validate & dedupe all 3 AI sections in deterministic order (translation -> builder -> cloze).
    # Same-day items enforce BOTH near-duplicate blocking AND >=2 shared content-noun blocking.
    trans_out, b_tr = _extract_valid_jp_translations(
        raw.get("jp_translation"),
        list(unified_history),
        2,
        today_refs=selected_today,
        blocked_notes=blocked_notes,
    )
    stats["jp_translation"]["blocked"] = b_tr

    builder_raw = raw.get("jp_builder")
    builder_out, b_bu = _extract_valid_jp_builders(
        builder_raw,
        unified_history + selected_today,
        3,
        today_refs=selected_today,
        blocked_notes=blocked_notes,
    )
    stats["jp_builder"]["blocked"] = b_bu

    cloze_raw = raw.get("jp_particle_cloze")
    cloze_out, b_cl = _extract_valid_jp_clozes(
        cloze_raw,
        unified_history + selected_today,
        3,
        today_refs=selected_today,
        blocked_notes=blocked_notes,
        seed=effective_seed,
    )
    stats["jp_particle_cloze"]["blocked"] = b_cl

    # Pass 2: At most 1 targeted lightweight AI repair call for missing/blocked slots.
    missing_counts: dict[str, int] = {}
    if len(trans_out) < 2 and isinstance(raw.get("jp_translation"), list):
        missing_counts["jp_translation"] = 2 - len(trans_out)
    if len(builder_out) < 3 and isinstance(builder_raw, list):
        missing_counts["jp_builder"] = 3 - len(builder_out)
    if len(cloze_out) < 3 and isinstance(cloze_raw, list):
        missing_counts["jp_particle_cloze"] = 3 - len(cloze_out)

    if missing_counts and repair_fn is not None:
        grammar_matrix = _select_jp_grammar_matrix(
            effective_seed,
            japanese_week=japanese_week,
            japanese_level=japanese_level,
        )
        repair_prompt = _build_jp_repair_prompt(
            effective_seed,
            japanese_level,
            japanese_week,
            missing_counts,
            unified_history + selected_today,
            blocked_notes,
            grammar_matrix,
            cooldown_words=jp_cooldown_words or (),
        )
        try:
            rep_resp = repair_fn(repair_prompt)
            repaired_raw = rep_resp[0] if isinstance(rep_resp, tuple) and rep_resp else rep_resp
        except Exception as exc:  # pragma: no cover - defensive guard
            LOGGER.warning("Targeted JP repair failed for %s: %s", effective_seed, exc)
            repaired_raw = None
        if isinstance(repaired_raw, dict):
            if missing_counts.get("jp_translation", 0) > 0:
                add_tr, _ = _extract_valid_jp_translations(
                    repaired_raw.get("jp_translation"),
                    unified_history + selected_today,
                    missing_counts["jp_translation"],
                    today_refs=selected_today,
                )
                trans_out.extend(add_tr)
                stats["jp_translation"]["repaired"] = len(add_tr)
            if missing_counts.get("jp_builder", 0) > 0:
                add_bu, _ = _extract_valid_jp_builders(
                    repaired_raw.get("jp_builder"),
                    unified_history + selected_today,
                    missing_counts["jp_builder"],
                    today_refs=selected_today,
                )
                builder_out.extend(add_bu)
                stats["jp_builder"]["repaired"] = len(add_bu)
            if missing_counts.get("jp_particle_cloze", 0) > 0:
                add_cl, _ = _extract_valid_jp_clozes(
                    repaired_raw.get("jp_particle_cloze"),
                    unified_history + selected_today,
                    missing_counts["jp_particle_cloze"],
                    today_refs=selected_today,
                    seed=effective_seed,
                )
                cloze_out.extend(add_cl)
                stats["jp_particle_cloze"]["repaired"] = len(add_cl)

    # Pass 3: Fall back to the 108-item non-colliding static pools for any slots still unfilled.
    if len(trans_out) < 2:
        if unified_history or trans_out:
            top_up = _pick_deduped_jp_translations(
                effective_seed,
                None,
                fallback["jp_translation"],
                count=2 - len(trans_out),
                japanese_week=japanese_week,
                japanese_level=japanese_level,
                recent_jp_history=unified_history + selected_today,
                existing_items=trans_out,
            )
            stats["jp_translation"]["fallback"] = len(top_up)
            trans_out.extend(top_up)
            for item in top_up:
                cn, jp_txt, cas = _jp_section_text_triple("jp_translation", item)
                selected_today.append({"cn_prompt": cn, "polite_jp": jp_txt, "casual_jp": cas})
        else:
            stats["jp_translation"]["fallback"] = len(fallback["jp_translation"]) - len(trans_out)
            trans_out = fallback["jp_translation"]

    full_builder_pool = (
        list(_JP_N4_BUILDER_FALLBACK) + list(_JP_BUILDER_FALLBACK_BY_WEEK[4])
        if tier_key == "N4"
        else list(_JP_BUILDER_FALLBACK_BY_WEEK.get(japanese_week, _JP_BUILDER_FALLBACK_BY_WEEK[1]))
    )
    if fb_builder:
        for item in fb_builder:
            if item not in full_builder_pool:
                full_builder_pool.append(item)
    if len(builder_out) < 3:
        if not builder_out and not unified_history and not stats["jp_builder"]["repaired"]:
            stats["jp_builder"]["fallback"] = len(fb_builder)
            builder_out = fb_builder
        else:
            need = 3 - len(builder_out)
            top_up_b = _select_deduped_jp_pool_items(
                full_builder_pool,
                need,
                f"{effective_seed}-jp-builder-topup",
                unified_history + selected_today,
                lambda item: _jp_section_text_triple("jp_builder", item),
            )
            stats["jp_builder"]["fallback"] = len(top_up_b)
            builder_out.extend(top_up_b)
            for item in top_up_b:
                cn, jp_txt, cas = _jp_section_text_triple("jp_builder", item)
                selected_today.append({"cn_prompt": cn, "polite_jp": jp_txt, "casual_jp": cas})
            builder_out = _assign_jlpt_builder_options(builder_out, f"{effective_seed}-jp-builder")
    else:
        builder_out = _assign_jlpt_builder_options(builder_out, f"{effective_seed}-jp-builder")

    full_cloze_pool = (
        list(_JP_N4_CLOZE_FALLBACK) + list(_JP_CLOZE_FALLBACK_BY_WEEK[4])
        if tier_key == "N4"
        else list(_JP_CLOZE_FALLBACK_BY_WEEK.get(japanese_week, _JP_CLOZE_FALLBACK_BY_WEEK[1]))
    )
    for item in fb_cloze:
        if item not in full_cloze_pool:
            full_cloze_pool.append(item)
    if len(cloze_out) < 3:
        if not cloze_out and not unified_history and not stats["jp_particle_cloze"]["repaired"]:
            stats["jp_particle_cloze"]["fallback"] = len(fb_cloze)
            cloze_out = fb_cloze
        else:
            need = 3 - len(cloze_out)
            top_up_c = _select_deduped_jp_pool_items(
                full_cloze_pool,
                need,
                f"{effective_seed}-jp-cloze-topup",
                unified_history + selected_today,
                lambda item: _jp_section_text_triple("jp_particle_cloze", item),
            )
            stats["jp_particle_cloze"]["fallback"] = len(top_up_c)
            cloze_out.extend(top_up_c)
            cloze_out = _balance_jp_cloze_blanks(cloze_out, f"{effective_seed}-jp-cloze")
    else:
        cloze_out = _balance_jp_cloze_blanks(cloze_out, f"{effective_seed}-jp-cloze")

    LOGGER.info(
        "JP dedupe stats (%s): translation(blocked=%d,repaired=%d,fb=%d) "
        "builder(blocked=%d,repaired=%d,fb=%d) cloze(blocked=%d,repaired=%d,fb=%d)",
        effective_seed or "unseeded",
        stats["jp_translation"]["blocked"],
        stats["jp_translation"]["repaired"],
        stats["jp_translation"]["fallback"],
        stats["jp_builder"]["blocked"],
        stats["jp_builder"]["repaired"],
        stats["jp_builder"]["fallback"],
        stats["jp_particle_cloze"]["blocked"],
        stats["jp_particle_cloze"]["repaired"],
        stats["jp_particle_cloze"]["fallback"],
    )

    jp_quick_response = _normalize_jp_quick_response(
        raw.get("jp_quick_response"),
        _JP_QUICK_RESPONSE_FALLBACK_BY_TIER[tier_key],
        f"{effective_seed or 'unseeded'}-qr",
        recent_qr_history=recent_qr_history,
    ) if listening_mode == "quick_response" else fb_qr

    return {
        "jp_dialogue": jp_dialogue,
        "jp_listening_mode": listening_mode,
        "jp_quick_response": jp_quick_response,
        "jp_phonetics": phonetics_out,
        "jp_translation": trans_out,
        "jp_builder": builder_out,
        "jp_particle_cloze": cloze_out,
    }


TOEFL_LISTENING_ROTATION: tuple[str, ...] = (
    "Academic Talk A",      # Monday (0)
    "Campus Announcement",  # Tuesday (1)
    "Academic Talk B",      # Wednesday (2)
    "Short Conversation",   # Thursday (3)
    "Academic Talk C",      # Friday (4)
    "Choose a Response",    # Saturday (5)
    "Academic Talk D",      # Sunday (6)
)
IELTS_PART_ROTATION = TOEFL_LISTENING_ROTATION

TOEFL_LISTENING_SPECS: dict[str, dict[str, str]] = {
    "Academic Talk A": {
        "part_label": "2026 TOEFL · 微型学术讲座（科技与 AI）",
        "format": "lecture",
        "word_range": "170 to 250 words",
        "min_words": "140",
        "speaker_rule": (
            "1 primary Professor (id 'A', optionally 1 brief clarifying comment from Student id 'B'), "
            "structured into 8 to 12 tight, high-density academic sentences opening directly on the core topic."
        ),
        "content_rule": (
            "2026 TOEFL iBT Academic Talk (1.5-2 min, Technology & AI: software architecture, chips, edge AI, HCI). "
            "Open directly with the concept or problem—skip long warmups—and include authentic spoken signposts "
            "('Now, keep in mind...', 'Wait, actually...', 'Here is the catch...')."
        ),
        "quiz_rule": "Standard 4-item academic talk test: [Gist], [Detail], [Function], [Attitude/Inference].",
    },
    "Campus Announcement": {
        "part_label": "2026 TOEFL · 校园公告 ×2",
        "format": "announcement",
        "word_range": "100 to 170 words",
        "min_words": "90",
        "speaker_rule": (
            "1 Campus Announcer (id 'A'), chaining TWO separate, unrelated short campus announcements "
            "(each 50 to 85 words, 3 to 5 lines), putting 'pause_after': 'topic' on the final line of Announcement 1."
        ),
        "content_rule": (
            "2026 TOEFL iBT Campus Announcements ×2 (e.g., library schedule/renovation + lab safety/registration deadline). "
            "Pack concrete times, locations, numbers, fees, or conditional exceptions into natural spoken English."
        ),
        "quiz_rule": (
            "Items 0-1 ([Gist], [Detail]) MUST test Announcement 1 (purpose + specific rule/time/condition). "
            "Items 2-3 ([Function], [Attitude/Inference]) MUST test Announcement 2 (speaker intent + practical implication)."
        ),
    },
    "Academic Talk B": {
        "part_label": "2026 TOEFL · 微型学术讲座（经济与社会）",
        "format": "lecture",
        "word_range": "170 to 250 words",
        "min_words": "140",
        "speaker_rule": (
            "1 primary Professor (id 'A', optionally 1 brief clarifying line from Student id 'B'), "
            "8 to 12 concise, high-density spoken lines starting directly with the economic trade-off."
        ),
        "content_rule": (
            "2026 TOEFL iBT Academic Talk (1.5-2 min, Economics & Society: behavioral incentives, urban policy, labor markets). "
            "Contrast two explanations or policy trade-offs using crisp spoken transitions."
        ),
        "quiz_rule": "Standard 4-item academic talk test: [Gist], [Detail], [Function], [Attitude/Inference].",
    },
    "Short Conversation": {
        "part_label": "2026 TOEFL · 校园短对话 ×2",
        "format": "dialogue",
        "word_range": "180 to 240 words",
        "min_words": "150",
        "speaker_rule": (
            "2 speakers (id 'A' Advisor/Campus Staff/Classmate and id 'B' Student), chaining TWO separate short campus conversations "
            "(each 40-50 seconds, 90-120 words, 4 to 6 turns), setting 'pause_after': 'topic' after the final line of Conversation 1."
        ),
        "content_rule": (
            "2026 TOEFL iBT Short Conversations ×2 (e.g., Conv 1: lab equipment checkout / assignment extension; Conv 2: housing/event logistics). "
            "Include natural hesitations, oral self-corrections, and clear problem -> constraint -> next step resolution."
        ),
        "quiz_rule": (
            "Items 0-1 ([Gist], [Detail]) MUST test Conversation 1 (core problem + specific constraint/option). "
            "Items 2-3 ([Function], [Attitude/Inference]) MUST test Conversation 2 (pragmatic intent + next step/attitude)."
        ),
    },
    "Academic Talk C": {
        "part_label": "2026 TOEFL · 微型学术讲座（自然与生态）",
        "format": "lecture",
        "word_range": "170 to 250 words",
        "min_words": "140",
        "speaker_rule": (
            "1 primary Professor (id 'A', optionally 1 Student question id 'B'), "
            "8 to 12 concise spoken lines directly presenting a natural phenomenon and experimental finding."
        ),
        "content_rule": (
            "2026 TOEFL iBT Academic Talk (1.5-2 min, Natural Science & Ecology: biodiversity, oceanography, atmospheric sensing, adaptation). "
            "Explain a biological or environmental mechanism with clear cause-effect signposts."
        ),
        "quiz_rule": "Standard 4-item academic talk test: [Gist], [Detail], [Function], [Attitude/Inference].",
    },
    "Choose a Response": {
        "part_label": "2026 TOEFL · 听句选答 ×4",
        "format": "choose_response",
        "word_range": "48 to 100 words",
        "min_words": "40",
        "speaker_rule": (
            "Produce EXACTLY 4 independent single-sentence campus/everyday spoken statements or questions (lines[0..3]), "
            "12 to 25 words each, alternating speaker 'A' and 'B', with 'pause_after': 'topic' on every line."
        ),
        "content_rule": (
            "2026 TOEFL iBT Listen & Choose a Response: 4 standalone realistic North American campus prompts "
            "(Statement 1: asking a favor/schedule check; Statement 2: reporting a mild snag/clarification; "
            "Statement 3: suggesting an alternative plan; Statement 4: indirect polite request or reaction)."
        ),
        "quiz_rule": (
            "Listen & Choose a Response mapping (CRITICAL): "
            "Set question_type='[Choose a Response]' and begin 'question' with '[Choose a Response] Choose the most natural response to the speaker.' (concise natural stem, NO fake [Gist]/[Detail]/[Function]/[Attitude/Inference] tags). "
            "Item 0 -> Line 0 (replay_line_indices=[0]), Item 1 -> Line 1 ([1]), "
            "Item 2 -> Line 2 ([2]), Item 3 -> Line 3 ([3]). "
            "For EVERY item, 'evidence_quote' MUST be the verbatim Line text, the correct option MUST be a natural spoken reply to that statement, "
            "and distractors MUST use plausible pragmatic traps and misleading echo-word traps."
        ),
    },
    "Academic Talk D": {
        "part_label": "2026 TOEFL · 微型学术讲座（心理与认知）",
        "format": "lecture",
        "word_range": "170 to 250 words",
        "min_words": "140",
        "speaker_rule": (
            "1 primary Professor (id 'A', optionally 1 Student clarifying comment id 'B'), "
            "8 to 12 tight spoken lines jumping straight into a cognitive science study."
        ),
        "content_rule": (
            "2026 TOEFL iBT Academic Talk (1.5-2 min, Psychology & Cognition: memory retrieval, attention, decision heuristics, habit loops). "
            "Walk through hypothesis -> empirical observation -> researcher conclusion cleanly."
        ),
        "quiz_rule": "Standard 4-item academic talk test: [Gist], [Detail], [Function], [Attitude/Inference].",
    },
    # Compatibility keys for historical callers and unit tests
    "Lecture A": {
        "part_label": "2026 TOEFL · 微型学术讲座（科技与计算机）",
        "format": "lecture",
        "word_range": "170 to 250 words",
        "min_words": "120",
        "speaker_rule": "1 primary Professor (id 'A') + optional Student (id 'B'), 8 to 12 high-density lines.",
        "content_rule": "North American university lecture in Technology / Computer Science.",
        "quiz_rule": "Standard 4-item academic talk test: [Gist], [Detail], [Function], [Attitude/Inference].",
    },
    "Conversation": {
        "part_label": "2026 TOEFL · 校园短对话",
        "format": "dialogue",
        "word_range": "180 to 240 words",
        "min_words": "120",
        "speaker_rule": "2 speakers (id 'A' Advisor/Professor and id 'B' Student), realistic campus turns.",
        "content_rule": "North American university office hours or campus service conversation.",
        "quiz_rule": "4-item conversation comprehension test: [Gist], [Detail], [Function], [Attitude/Inference].",
    },
    "Lecture B": {
        "part_label": "2026 TOEFL · 微型学术讲座（经济与社会）",
        "format": "lecture",
        "word_range": "170 to 250 words",
        "min_words": "120",
        "speaker_rule": "1 primary Professor (id 'A') + optional Student (id 'B'), 8 to 12 high-density lines.",
        "content_rule": "North American university lecture in Economics / Social Science.",
        "quiz_rule": "Standard 4-item academic talk test: [Gist], [Detail], [Function], [Attitude/Inference].",
    },
    "Lecture C": {
        "part_label": "2026 TOEFL · 微型学术讲座（自然科学）",
        "format": "lecture",
        "word_range": "170 to 250 words",
        "min_words": "120",
        "speaker_rule": "1 primary Professor (id 'A') + optional Student (id 'B'), 8 to 12 high-density lines.",
        "content_rule": "North American university lecture in Natural Science / Ecology.",
        "quiz_rule": "Standard 4-item academic talk test: [Gist], [Detail], [Function], [Attitude/Inference].",
    },
}
IELTS_PART_SPECS = TOEFL_LISTENING_SPECS  # legacy alias, internal callers use TOEFL naming


def select_toefl_listening_type(run_date: str) -> tuple[str, dict[str, str]]:
    part = TOEFL_LISTENING_ROTATION[_run_date_weekday(run_date) % len(TOEFL_LISTENING_ROTATION)]
    return part, TOEFL_LISTENING_SPECS[part]


select_ielts_listening_part = select_toefl_listening_type  # legacy alias, internal callers use TOEFL naming


def select_en_writing_task_type(run_date: str) -> str:
    """Alternate Mon/Wed/Fri/Sun -> academic_discussion and Tue/Thu/Sat -> write_email."""
    return "write_email" if _run_date_weekday(run_date) in {1, 3, 5} else "academic_discussion"


def _expected_listening_tags(run_date: str) -> tuple[str, ...]:
    part, _ = select_toefl_listening_type(run_date)
    if part == "Choose a Response":
        return CHOOSE_RESPONSE_REQUIRED_TAGS
    return LISTENING_REQUIRED_TAGS


def _select_writing_task_spec(run_date: str) -> str:
    ordinal = _run_date_ordinal(run_date)
    task_type = select_en_writing_task_type(run_date)
    if task_type == "write_email":
        return (
            "Writing Task Orientation (2026 TOEFL iBT Write an Email · 7-min campus/academic communication): "
            "Set task_type='write_email' and provide 'email_scenario' {recipient, subject_cn, goals_cn (3 concise communication goals)}. "
            "For 'cn_prompt' (student output prompt): write ONLY the core email response (30–55 个中文字) matching the 3 goals; "
            "严禁复述教授提问或邮件指令，禁止用「教授提问：」「题目要求：」等形式开头。"
            "reference_en MUST be 1-2 crisp, polite North American campus/academic-office email sentences at natural Band 5.5–6.0 register (22–42 English words / up to 50 words, no archaic C2), completely self-contained and unrelated to specialized news jargon from writing_blocks above. "
            "en_translation.skeleton_patterns (2-3 email request/reason sentence frames derived STRICTLY from structures actually present in reference_en) and vocab_hints (3-4 concise 1–3 word lexical collocations taken STRICTLY from reference_en) MUST be decoupled from the reading article."
        )
    modes = (
        "TOEFL iBT Academic Discussion — Technology & Study Habits (take a clear stance and support it with precise academic verbs and tight subordination at Band 5.5–6.0 register)",
        "TOEFL iBT Academic Discussion — Concession & Counterargument (acknowledge an opposing point with 'Although ...' or 'While ...' and rebut it clearly without comma splices or unnecessary ', because')",
        "TOEFL iBT Academic Discussion — Campus Policy & Resource Allocation (weigh trade-offs and recommend a practical policy using crisp passive or post-modifier structures)",
        "TOEFL iBT Academic Discussion — Research & Society Impact (connect the discussion issue to concrete student/workplace outcomes using balanced parallel clauses)",
    )
    mode_desc = modes[ordinal % len(modes)]
    return (
        f"Writing Task Orientation (task_type='academic_discussion'): {mode_desc}. "
        "Put the professor's discussion question ONLY in 'professor_question_en'. "
        "For 'cn_prompt' (student output prompt): write ONLY the student's 1-2 sentence core stance + reason/concession, strictly 30–55 个中文字 (30-55 Chinese chars); "
        "严禁复述教授提问，禁止以「教授提问：」「教授询问：」「题目要求：」「讨论题目：」等形式重复或翻译上方 discussion_context 中的教授问题。"
        "reference_en MUST be a 1-2 sentence (22–42 English words) Academic Discussion response corresponding 1-to-1 to cn_prompt, "
        "written in natural Band 5.5–6.0 academic register (precise verbs, tight clauses, zero archaic C2 words like 'hitherto'/'ameliorate', zero unnecessary ', because'). "
        "en_translation.skeleton_patterns (2-3 frames derived STRICTLY from structures actually present in reference_en) and vocab_hints (3-4 concise 1–3 word lexical collocations extracted STRICTLY from reference_en) MUST NEVER borrow reading passage jargon or writing_blocks narratives."
    )


def _expected_reading_tags(run_date: str) -> tuple[str, ...]:
    if select_en_reading_task_type(run_date) == "daily_life":
        return (
            "[Main Idea]",
            "[Factual]",
            "[Factual]",
            "[Inference]",
        )
    return READING_REQUIRED_TAGS


_STAGE1_READING_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "reading_passage": {
            "type": "OBJECT",
            "properties": {
                "task_type": {"type": "STRING", "enum": ["academic_passage", "daily_life"]},
                "title": {"type": "STRING"},
                "topic_cn": {"type": "STRING"},
                "paragraphs": {"type": "ARRAY", "items": {"type": "STRING"}},
                "texts": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "id": {"type": "STRING"},
                            "kind_label": {"type": "STRING"},
                            "title": {"type": "STRING"},
                            "meta": {"type": "STRING"},
                            "body": {"type": "STRING"},
                        },
                        "required": ["id", "kind_label", "title", "meta", "body"],
                    },
                },
            },
            "required": ["task_type", "title", "topic_cn"],
        },
        "word_completion_passage": {"type": "STRING"},
    },
    "required": ["reading_passage", "word_completion_passage"],
}


_STAGE1_LISTENING_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "toefl_listening": {
            "type": "OBJECT",
            "properties": {
                "part": {"type": "STRING"},
                "part_label": {"type": "STRING"},
                "title": {"type": "STRING"},
                "scenario_cn": {"type": "STRING"},
                "speakers": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "id": {"type": "STRING"},
                            "role": {"type": "STRING"},
                            "gender": {"type": "STRING"},
                        },
                        "required": ["id", "role", "gender"],
                    },
                },
                "lines": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "speaker": {"type": "STRING"},
                            "text": {"type": "STRING"},
                            "pause_after": {"type": "STRING"},
                        },
                        "required": ["speaker", "text", "pause_after"],
                    },
                },
                "summary_en": {"type": "STRING"},
                "summary_cn": {"type": "STRING"},
                "keywords": {"type": "ARRAY", "items": {"type": "STRING"}},
            },
            "required": ["part", "title", "scenario_cn", "speakers", "lines"],
        }
    },
    "required": ["toefl_listening"],
}

_LISTENING_QUIZ_ITEM_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "question_type": {"type": "STRING", "enum": list(LISTENING_REQUIRED_TAGS)},
        "question": {"type": "STRING"},
        "options": {"type": "ARRAY", "items": {"type": "STRING"}},
        "answer_index": {"type": "INTEGER"},
        "explanation_cn": {"type": "STRING"},
        "evidence_quote": {"type": "STRING"},
        "replay_line_indices": {"type": "ARRAY", "items": {"type": "INTEGER"}},
    },
    "required": ["question_type", "question", "options", "answer_index", "explanation_cn", "evidence_quote"],
}

_READING_QUIZ_ITEM_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "question_type": {"type": "STRING"},
        "question": {"type": "STRING"},
        "options": {"type": "ARRAY", "items": {"type": "STRING"}},
        "answer_index": {"type": "INTEGER"},
        "explanation_cn": {"type": "STRING"},
        "paragraph_ref": {"type": "STRING"},
        "evidence_quote": {"type": "STRING"},
        "target_word": {"type": "STRING"},
    },
    "required": ["question_type", "question", "options", "answer_index", "explanation_cn", "paragraph_ref", "evidence_quote"],
}


def _build_reading_quiz_schema(run_date: str) -> dict[str, Any]:
    expected_tags = list(dict.fromkeys(_expected_reading_tags(run_date)))
    item_props = dict(_READING_QUIZ_ITEM_SCHEMA["properties"])
    item_props["question_type"] = {"type": "STRING", "enum": expected_tags}
    return {
        "type": "OBJECT",
        "properties": {
            "reading_quiz": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": item_props,
                    "required": list(_READING_QUIZ_ITEM_SCHEMA["required"]),
                },
            },
        },
        "required": ["reading_quiz"],
    }

_STAGE2_LISTENING_QUIZ_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "listening_quiz": {"type": "ARRAY", "items": _LISTENING_QUIZ_ITEM_SCHEMA},
        "listening_collocations": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "chunk": {"type": "STRING"},
                    "meaning_cn": {"type": "STRING"},
                    "example": {"type": "STRING"},
                },
                "required": ["chunk", "meaning_cn", "example"],
            },
        },
    },
    "required": ["listening_quiz", "listening_collocations"],
}

_STAGE2_WRITING_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "writing_blocks": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "pattern": {"type": "STRING"},
                    "meaning_cn": {"type": "STRING"},
                    "example": {"type": "STRING"},
                },
                "required": ["pattern", "meaning_cn", "example"],
            },
        },
        "en_translation": {
            "type": "OBJECT",
            "properties": {
                "task_type": {"type": "STRING", "enum": ["academic_discussion", "write_email"]},
                "topic": {"type": "STRING"},
                "cn_prompt": {"type": "STRING"},
                "professor_question_en": {"type": "STRING"},
                "student_posts": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "name": {"type": "STRING"},
                            "stance_en": {"type": "STRING"},
                        },
                        "required": ["name", "stance_en"],
                    },
                },
                "email_scenario": {
                    "type": "OBJECT",
                    "properties": {
                        "recipient": {"type": "STRING"},
                        "subject_cn": {"type": "STRING"},
                        "goals_cn": {"type": "ARRAY", "items": {"type": "STRING"}},
                    },
                },
                "vocab_hints": {"type": "ARRAY", "items": {"type": "STRING"}},
                "hints": {"type": "ARRAY", "items": {"type": "STRING"}},
                "reference_en": {"type": "STRING"},
                "skeleton_patterns": {"type": "ARRAY", "items": {"type": "STRING"}},
                "lego_blocks": {"type": "ARRAY", "items": {"type": "STRING"}},
                "pitfalls_cn": {"type": "ARRAY", "items": {"type": "STRING"}},
            },
            "required": ["topic", "cn_prompt", "vocab_hints", "reference_en", "skeleton_patterns", "pitfalls_cn"],
        },
        "en_sentence_builder": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "context_en": {"type": "STRING"},
                    "prompt_en": {"type": "STRING"},
                    "context_cn": {"type": "STRING"},
                    "fixed_prefix": {"type": "STRING"},
                    "fixed_suffix": {"type": "STRING"},
                    "punctuation": {"type": "STRING", "enum": [".", "?"]},
                    "chunks": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "distractor": {"type": "STRING"},
                    "answer": {"type": "STRING"},
                    "explanation_cn": {"type": "STRING"},
                },
                "required": [
                    "context_en",
                    "fixed_prefix",
                    "fixed_suffix",
                    "punctuation",
                    "chunks",
                    "distractor",
                    "answer",
                    "explanation_cn",
                ],
            },
        },
    },
    "required": ["writing_blocks", "en_translation", "en_sentence_builder"],
}


_STAGE2_INTERVIEW_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "speaking_interview": {
            "type": "OBJECT",
            "properties": {
                "topic_en": {"type": "STRING"},
                "topic_cn": {"type": "STRING"},
                "questions": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "id": {"type": "INTEGER"},
                            "question_en": {"type": "STRING"},
                            "intent_cn": {"type": "STRING"},
                            "sample_points_cn": {"type": "ARRAY", "items": {"type": "STRING"}},
                        },
                        "required": ["id", "question_en", "intent_cn", "sample_points_cn"],
                    },
                },
            },
            "required": ["topic_en", "topic_cn", "questions"],
        },
        "speaking_repeat": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
    },
    "required": ["speaking_interview", "speaking_repeat"],
}


def _build_stage1_reading_prompt(
    run_date: str,
    reading: dict[str, Any] | None,
) -> str:
    task_type = select_en_reading_task_type(run_date)
    r_title = str((reading or {}).get("title", "Modern Learning & Technology")).strip()
    r_summary = str((reading or {}).get("summary", ""))[:400].strip()
    insp = f"Topic inspiration (headline/summary only): {r_title}" + (f" — {r_summary}" if r_summary else "")
    if task_type == "daily_life":
        return (
            "You are a 2026 TOEFL iBT Reading author creating a 'Read in Daily Life' passage set.\n"
            f"Date: {run_date}\n"
            f"{insp}\n\n"
            "Create TWO completely independent short everyday campus/life texts (task_type='daily_life'):\n"
            "- Text 1 (id='T1') and Text 2 (id='T2'): distinct everyday genres (e.g., campus email, course notice, event poster, library/shuttle service announcement).\n"
            "- Each text body MUST be 50 to 130 English words, crisp, realistic, and self-contained.\n"
            "- Include at least ONE implicit condition or cross-sentence constraint intersection (e.g., time/location/eligibility exception, fee-waiver threshold, or conditional deadline) so items cannot be solved by naive keyword matching.\n"
            "- Include short 'title', 'kind_label' (Chinese e.g. '校园邮件'/'服务公告'/'活动海报'), and 'meta' (sender/date/location).\n"
            "- ALSO provide 'word_completion_passage': ONE completely independent 75 to 100 word academic exposition paragraph (4 concise sentences, natural/social science or tech topic) with ZERO sentence reuse or overlap with Text 1 or Text 2.\n"
            'Return JSON: {"reading_passage": {"task_type": "daily_life", "title": "...", "topic_cn": "...", '
            '"texts": [{"id": "T1", "kind_label": "...", "title": "...", "meta": "...", "body": "..."}, '
            '{"id": "T2", "kind_label": "...", "title": "...", "meta": "...", "body": "..."}]}, '
            '"word_completion_passage": "..."}.'
        )
    return (
        "You are a 2026 TOEFL iBT Reading author creating a 'Read an Academic Passage' drill.\n"
        f"Date: {run_date}\n"
        f"{insp}\n\n"
        "Create ONE concise 2026 TOEFL academic exposition passage (task_type='academic_passage'):\n"
        "- Total word count across 2 to 3 paragraphs MUST be strictly 180 to 230 English words at Upper Module B2+ academic density (precise cause-effect, concession, or mechanism).\n"
        "- Self-contained scientific, historical, psychological, or technological explanation requiring NO obscure prerequisite jargon.\n"
        "- ALSO provide 'word_completion_passage': ONE completely INDEPENDENT 75 to 100 word academic exposition paragraph (4 concise sentences on a DIFFERENT topic or angle) for downstream Complete the Words practice. NEVER reuse, paraphrase, or copy sentences from reading_passage.paragraphs.\n"
        'Return JSON: {"reading_passage": {"task_type": "academic_passage", "title": "...", "topic_cn": "...", "paragraphs": ["...", "..."]}, "word_completion_passage": "..."}.'
    )


def _build_stage1_listening_prompt(run_date: str) -> str:
    part, spec = select_toefl_listening_type(run_date)
    word_range = spec.get("word_range", "170 to 250 words")
    return (
        f"You are a 2026 TOEFL iBT (target 100+) audio script author for an ambitious university learner.\n"
        f"Date: {run_date}\n"
        f"Today's TOEFL iBT Listening Format: {spec['part_label']} (part: {part}, format: {spec['format']})\n"
        f"Speaker & Structure Rule: {spec['speaker_rule']}\n"
        f"Scenario & Discourse Rule: {spec['content_rule']}\n"
        "Natural TOEFL Spoken Complexity Rules:\n"
        f"- Total spoken word count across all lines MUST be {word_range} (natural North American university pace).\n"
        "- Each individual sentence inside lines[i].text should stay within 28 words, with natural academic compound clauses or spoken self-corrections where fitting.\n"
        "- Use natural oral CONTRACTIONS (I'm, we've, it's, don't, won't, can't, there's, you'll).\n"
        "- PURE SPOKEN TEXT ONLY: NEVER include stage directions like [laughs], (pauses), or speaker prefixes inside lines[i].text.\n"
        "- Include 'pause_after': 'short' | 'normal' | 'topic' on every line (use 'topic' between separate announcements, conversations, or choose-a-response items).\n\n"
        "Return a single JSON object:\n"
        f'{{"toefl_listening": {{"part": "{part}", "part_label": "{spec["part_label"]}", "title": "...", "scenario_cn": "...", '
        '"speakers": [{"id": "A", "role": "...", "gender": "female"}], '
        '"lines": [{"speaker": "A", "text": "...", "pause_after": "normal"}], '
        '"summary_en": "...", "summary_cn": "...", "keywords": ["..."]}}}'
    )


def _extract_numbered_listening_script(
    toefl_listening: dict[str, Any] | None,
    listening_item: dict[str, Any] | None,
) -> tuple[str, list[str], int]:
    """Return ``(numbered_script, line_texts, line_count)`` in a single pass."""
    if isinstance(toefl_listening, dict) and isinstance(toefl_listening.get("lines"), list):
        speakers = {
            str(s.get("id", "")): str(s.get("role", s.get("id", "")))
            for s in (toefl_listening.get("speakers") or [])
            if isinstance(s, dict)
        }
        rows: list[str] = []
        line_texts: list[str] = []
        lines = toefl_listening["lines"]
        for i, line in enumerate(lines):
            if not isinstance(line, dict):
                continue
            txt = str(line.get("text", "")).strip()
            if not txt:
                continue
            idx = line.get("index", i)
            spk = str(line.get("speaker", "A")).strip()
            role = speakers.get(spk, spk)
            rows.append(f"[L{idx}] ({role}): {txt}")
            line_texts.append(txt)
        if rows:
            return "\n".join(rows), line_texts, len(lines)

    raw_text = str(
        (listening_item or {}).get("transcript")
        or (listening_item or {}).get("summary")
        or "Students build stronger study focus using spaced practice and concrete examples."
    ).strip()
    segs = [s.strip() for s in _SENT_SPLIT_MIXED_RE.split(raw_text) if s.strip()][:30]
    numbered = "\n".join(f"[L{i}] {seg}" for i, seg in enumerate(segs))
    return numbered, segs, len(segs)


def _build_listening_quiz_schema(run_date: str) -> dict[str, Any]:
    expected_tags = list(dict.fromkeys(_expected_listening_tags(run_date)))
    item_props = dict(_LISTENING_QUIZ_ITEM_SCHEMA["properties"])
    item_props["question_type"] = {"type": "STRING", "enum": expected_tags}
    return {
        "type": "OBJECT",
        "properties": {
            "listening_quiz": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": item_props,
                    "required": list(_LISTENING_QUIZ_ITEM_SCHEMA["required"]),
                },
            },
            "listening_collocations": _STAGE2_LISTENING_QUIZ_SCHEMA["properties"]["listening_collocations"],
        },
        "required": ["listening_quiz", "listening_collocations"],
    }


def _build_stage2_listening_quiz_prompt(
    run_date: str,
    numbered_script: str,
    line_count: int,
    speaker_info: str = "",
    weak_profile: dict[str, Any] | None = None,
) -> str:
    max_idx = max(0, line_count - 1)
    part, spec = select_toefl_listening_type(run_date)
    format_quiz_rule = spec.get("quiz_rule", "")
    speaker_line = f"Speakers & Genders: {speaker_info}\n" if speaker_info else ""
    adaptive_note = _format_adaptive_focus(weak_profile, "listening")
    is_choose_response = spec.get("format") == "choose_response"
    if is_choose_response:
        tag_block = (
            "- listening_quiz MUST contain 4 items in exact order, ALL using question_type='[Choose a Response]' "
            "and question='[Choose a Response] Choose the most natural response to the speaker.' (NO fake [Gist]/[Detail]/[Function]/[Attitude/Inference] tags):\n"
            "  Item 0 -> Line 0 (replay_line_indices=[0]), Item 1 -> Line 1 ([1]), Item 2 -> Line 2 ([2]), Item 3 -> Line 3 ([3]).\n"
        )
        sample_qtype = CHOOSE_RESPONSE_TAG
    else:
        tag_block = (
            "- listening_quiz MUST contain 4 items in exact order:\n"
            "  Item 0: question_type='[Gist]', question starts with '[Gist] '\n"
            "  Item 1: question_type='[Detail]', question starts with '[Detail] '\n"
            "  Item 2: question_type='[Function]', question starts with '[Function] '\n"
            "  Item 3: question_type='[Attitude/Inference]', question starts with '[Attitude/Inference] '\n"
        )
        sample_qtype = "[Gist]"
    return (
        "You are a psychometric 2026 TOEFL iBT Listening item writer.\n"
        f"Date: {run_date} | Task Format: {part} ({spec['part_label']})\n"
        f"Format-Specific Question Distribution: {format_quiz_rule}\n"
        f"{speaker_line}"
        f"Numbered Audio Transcript (valid 0-based line indices: 0..{max_idx}):\n{numbered_script}\n\n"
        "Generate 4 TOEFL iBT Listening MCQs and 4 academic/spoken collocations grounded STRICTLY in the transcript above.\n"
        "STRICT PSYCHOMETRIC & GROUNDING RULES:\n"
        f"{tag_block}"
        "- Every item MUST set both 'question_type' to its exact tag string AND begin 'question' with that exact tag.\n"
        "- NO LINE NUMBER LEAKS IN QUESTION STEMS: NEVER mention transcript line references ('in line N', 'line 10', 'L8–L13', 'at L3') in 'question' (blind listeners cannot see line numbers; line numbers are ONLY allowed in 'explanation_cn'). Use natural phrasing such as 'at the end of the second conversation' or repeat key words instead.\n"
        "- SPEAKER ROLES & GENDER CONSISTENCY: In 'question' and 'options', prefer role nouns ('the student', 'the clerk', 'the staff member', 'the professor', 'the advisor') over 'he'/'she'; if using pronouns, they MUST strictly match toefl_listening.speakers[].gender (NEVER 'She' for a male voice or 'He' for a female voice).\n"
        "- Every item MUST include 'evidence_quote' (exact 5 to 25 word verbatim substring from the transcript).\n"
        f"- [Function] and [Attitude/Inference] (plus ALL 4 items if format is 'choose_response') MUST include 'replay_line_indices' (array of 1 to 3 integer 0-based line indices strictly inside 0..{max_idx}).\n"
        "- BALANCED OPTIONS: Distractors MUST come from plausible detail misattribution, reversed causality, off-topic/echo-word traps, or professor-negated ideas. NEVER make the correct answer noticeably longer than distractors, and NEVER rely on extreme giveaway words ('always', 'never', 'completely', 'exclusively', 'impossible').\n"
        "- explanation_cn format: 【考点定位】...；【同义替换】原文 \"...\" → 选项 \"...\"；【干扰项排除】...\n"
        f"- Return JSON object: {{\"listening_quiz\": [{{\"question_type\": \"{sample_qtype}\", \"question\": \"{sample_qtype} ...\", \"options\": [\"...\", \"...\", \"...\", \"...\"], \"answer_index\": 0, \"explanation_cn\": \"...\", \"evidence_quote\": \"...\", \"replay_line_indices\": [0]}}], \"listening_collocations\": [{{\"chunk\": \"...\", \"meaning_cn\": \"...\", \"example\": \"...\"}}]}}.{adaptive_note}\n"
    )


def _build_stage2_reading_quiz_prompt(
    run_date: str,
    r_header: str,
    numbered_body: str,
    weak_profile: dict[str, Any] | None = None,
) -> str:
    task_type = select_en_reading_task_type(run_date)
    adaptive_note = _format_adaptive_focus(weak_profile, "reading")
    if task_type == "daily_life":
        return (
            "You are a psychometric 2026 TOEFL iBT Reading ('Read in Daily Life' — Upper Module difficulty) item writer.\n"
            f"Date: {run_date}\n"
            f"Passage Header: {r_header}\n"
            f"Two Daily Texts ([P1] = Text 1, [P2] = Text 2):\n{numbered_body}\n\n"
            "Generate EXACTLY 4 4-option MCQs strictly grounded in the two texts above:\n"
            "- Items 0 & 1 MUST test Text 1 (paragraph_ref='P1'); Items 2 & 3 MUST test Text 2 (paragraph_ref='P2').\n"
            "- Cover main purpose ([Main Idea]), specific factual details ([Factual]), and implied inference / cross-sentence condition integration ([Inference]) across the 4 items.\n"
            "- Exact tag sequence: Item 0='[Main Idea]', Item 1='[Factual]', Item 2='[Factual]', Item 3='[Inference]'.\n"
            "STRICT UPPER-MODULE ANTI-COPY & DISTRACTOR RULES:\n"
            "- NO VERBATIM COPYING: For [Factual] and [Main Idea] items, the correct option MUST be a genuine meaning-level paraphrase; NEVER copy more than 4 consecutive content words verbatim from the text.\n"
            "- HIGH-FIDELITY DISTRACTORS: At least 2 distractors per question MUST reuse real keywords/nouns from the text while introducing a logical trap (reversed causality, broadened/narrowed condition, swapped subject/recipient, or turning an optional/conditional rule into a mandatory requirement). NEVER include silly throwaway choices.\n"
            "- At least 1 item must require integrating an implicit condition or cross-sentence constraint (time/location/eligibility intersection).\n"
            "- Every item MUST set both 'question_type' and the '[Tag]' prefix on 'question', plus 'paragraph_ref' ('P1' or 'P2') and verbatim 'evidence_quote'.\n"
            '- explanation_cn EVIDENCE QUOTE RULE: Quote passage evidence via EXACT verbatim English substrings in double quotes (e.g., 【考点定位】P1；原文："..."；【干扰项排除】...) — NEVER translate quoted passage text into Chinese. Use concise Chinese ONLY for reasoning, paraphrase-matching, and distractor-elimination logic (cite short verbatim English phrases from the text when refuting distractors).\n'
            "- Balance all 4 option lengths; avoid giveaway extreme words ('always', 'never', 'completely', 'exclusively', 'impossible').\n"
            f'- Return JSON: {{"reading_quiz": [{{"question_type": "[Main Idea]", "question": "[Main Idea] ...", "options": ["...", "...", "...", "..."], "answer_index": 0, "explanation_cn": "...", "paragraph_ref": "P1", "evidence_quote": "..."}}]}}.{adaptive_note}'
        )
    return (
        "You are a psychometric 2026 TOEFL iBT Reading ('Read an Academic Passage' — Upper Module B2+ difficulty) item writer.\n"
        f"Date: {run_date}\n"
        f"Passage Header: {r_header}\n"
        f"Numbered Passage:\n{numbered_body}\n\n"
        "Generate EXACTLY 4 4-option MCQs strictly grounded in the numbered paragraphs above:\n"
        "- Item 0: question_type='[Factual]', question prefixed '[Factual] ' — specific factual detail paraphrased cleanly.\n"
        "- Item 1: question_type='[Negative Factual]', question prefixed '[Negative Factual] ' — NOT mentioned or NOT true / EXCEPT question, with 3 passage-grounded true options and 1 contradicted or unmentioned answer.\n"
        "- Item 2: question_type='[Inference]', question prefixed '[Inference] ' — reasonable logical implication or authorial rhetorical purpose.\n"
        "- Item 3: question_type='[Vocabulary]', question prefixed '[Vocabulary] ' — word-in-context meaning; MUST include 'target_word'; all 4 options match exact part of speech and stay concise (1 to 3 words each when target_word is 1 to 2 words).\n"
        "STRICT GROUNDING, ANTI-COPY & UPPER-MODULE DISTRACTOR RULES:\n"
        "- NO VERBATIM COPYING: For [Factual] and [Inference] items, the correct option MUST be a genuine meaning-level paraphrase; NEVER copy more than 4 consecutive content words verbatim from the passage.\n"
        "- HIGH-FIDELITY DISTRACTORS: At least 2 distractors per question MUST reuse real keywords/concepts from the passage while introducing a logical distortion (reversed causality, over-generalized/narrowed scope, swapped subject/entity, or turning a conditional claim into an unconditional one). NEVER use obviously irrelevant filler choices.\n"
        "- Allowed exact 'question_type' values (1 each): '[Factual]', '[Negative Factual]', '[Inference]', '[Vocabulary]'.\n"
        "- Every item MUST set both 'question_type' and the '[Tag]' prefix on 'question', plus 'paragraph_ref' (e.g. 'P1', 'P2') and verbatim 'evidence_quote'.\n"
        '- explanation_cn EVIDENCE QUOTE RULE: Quote passage evidence via EXACT verbatim English substrings in double quotes (e.g., 【考点定位】P1；原文："..."；【干扰项排除】...) — NEVER translate quoted passage text into Chinese. Use concise Chinese ONLY for reasoning, paraphrase-matching, and distractor-elimination logic (cite short verbatim English phrases from the passage when refuting distractors).\n'
        "- Balance all 4 option lengths; avoid extreme giveaway words ('always', 'never', 'completely', 'exclusively', 'impossible').\n"
        f'- Return JSON: {{"reading_quiz": [{{"question_type": "[Factual]", "question": "[Factual] ...", "options": ["...", "...", "...", "..."], "answer_index": 0, "explanation_cn": "...", "paragraph_ref": "P1", "evidence_quote": "...", "target_word": "..."}}]}}.{adaptive_note}'
    )


def _build_stage2_interview_prompt(
    run_date: str,
    topic_hint: str,
    weak_profile: dict[str, Any] | None = None,
) -> str:
    adaptive_note = _format_adaptive_focus(weak_profile, "speaking")
    return (
        "You are a 2026 TOEFL iBT Speaking ('Take an Interview' + 'Listen and Repeat') prompt author.\n"
        f"Date: {run_date}\n"
        f"Theme Inspiration: {topic_hint}\n\n"
        "1. Create ONE 4-question simulated interview set (4 questions x 45s unprepped speaking):\n"
        "- Questions 1 to 4 MUST progress naturally: Q1 personal experience/habit -> Q2 preference/comparison -> Q3 cause/effect or drawback -> Q4 broader campus/social viewpoint (CS, campus research, or everyday university life welcome).\n"
        "- Each question_en must be concise spoken English (12 to 24 words) suitable for audio TTS.\n"
        "- Provide 'intent_cn' (1 short Chinese strategic focus) and 'sample_points_cn' (2 concise Chinese speaking bullet points).\n"
        "2. Create 'speaking_repeat': EXACTLY 7 standalone, realistic campus/daily-life sentences (5 to 17 words each) strictly ascending in length for ETS Listen & Repeat (e.g., library, lab, shuttle, dorm, schedule).\n"
        f'Return JSON: {{"speaking_interview": {{"topic_en": "...", "topic_cn": "...", '
        '"questions": [{"id": 1, "question_en": "...", "intent_cn": "...", "sample_points_cn": ["...", "..."]}]}, '
        f'"speaking_repeat": ["...", "...", "...", "...", "...", "...", "..."]}}.{adaptive_note}'
    )


def _build_stage2_writing_prompt(
    run_date: str,
    r_header: str,
    r_body: str,
) -> str:
    writing_spec = _select_writing_task_spec(run_date)
    task_type = select_en_writing_task_type(run_date)
    if task_type == "write_email":
        task_fields = (
            "   task_type: 'write_email',\n"
            "   topic,\n"
            "   email_scenario: {recipient, subject_cn, goals_cn: [3 concise Chinese communication goals]},\n"
            "   cn_prompt (ONLY the student's 1-2 sentence email core content, strictly 30–55 个中文字; 严禁复述教授提问或邮件目标列表),\n"
            "   vocab_hints (3-4 concise 1-3 word lexical collocations 'en — 中文' taken 100% from reference_en, NEVER 5+ word clause spoilers or reading jargon),\n"
            "   reference_en (natural Band 5.5-6.0 polite North American campus/academic-office email, 1-2 sentences, 22–42 English words matching cn_prompt 1-to-1, zero archaic C2),\n"
            "   skeleton_patterns (2-3 polite email request/reason sentence frames derived STRICTLY from structures actually used in reference_en — zero ungrounded words like 'yet' absent from reference_en),\n"
        )
    else:
        task_fields = (
            "   task_type: 'academic_discussion',\n"
            "   topic,\n"
            "   cn_prompt (ONLY the student's 1-2 sentence stance + reason/concession, strictly 30–55 个中文字; 严禁复述或翻译教授提问，禁止用「教授提问：」「教授询问：」「题目要求：」开头),\n"
            "   professor_question_en (concise TOEFL Academic Discussion prompt from a professor, placed HERE ONLY),\n"
            "   student_posts: array of 2 {name, stance_en} realistic classmate replies taking distinct views,\n"
            "   vocab_hints (3-4 concise 1-3 word lexical collocations 'en — 中文' taken 100% from reference_en, NEVER 5+ word clause spoilers or reading jargon),\n"
            "   reference_en (natural Band 5.5-6.0 Academic Discussion response, 1-2 sentences, 22–42 English words matching cn_prompt 1-to-1, precise academic verbs & tight subordination, zero archaic C2, zero ', because'),\n"
            "   skeleton_patterns (2-3 stance/concession/cause sentence frames derived STRICTLY from structures actually used in reference_en — zero ungrounded words like 'yet' absent from reference_en),\n"
        )
    return (
        f"You are a 2026 TOEFL iBT (target 100+) Writing coach.\n"
        f"Date: {run_date}\n"
        f"Reading Material (ONLY for writing_blocks in the Reading tab):\n{r_header}\n{r_body[:3200]}\n\n"
        f"{writing_spec}\n\n"
        "Return JSON with:\n"
        "1. writing_blocks: array of 3 reusable B1-B2 sentence Lego patterns inspired by the Reading Material ONLY {pattern, meaning_cn, example}.\n"
        "2. en_translation (DECOUPLED from writing_blocks above): object {\n"
        f"{task_fields}"
        "   pitfalls_cn (3 Chinese grammar bug reminders)\n"
        "}.\n"
        "   STRICT EN_TRANSLATION FIDELITY & NATURALNESS RULES:\n"
        "   - STRICT 1:1 INFORMATION PARITY: Every concrete noun, entity, number, and reason in reference_en MUST explicitly appear in cn_prompt, and vice versa. "
        "NEVER invent extra details in reference_en (e.g., 'monthly fees', 'AI assistant', 'expensive servers', 'sell user data') that are NOT explicitly written in cn_prompt — even if mentioned in an adjacent scenario/discussion paragraph.\n"
        "   - NATURAL CLAUSE ALIGNMENT (NO TEMPLATE-FIRST DISTORTION): NEVER force a two-clause / semicolon Chinese prompt into a single contorted 'Although ..., I believe ..., because ...' mega-sentence. "
        "When cn_prompt has two distinct clauses, translate naturally into 2 clean English sentences (or preserve clear clause order). Do NOT put an unnecessary comma before 'because' in standard restrictive causal clauses.\n"
        "   - DERIVE FRAMES SECOND: Write the most natural faithful reference_en FIRST, then derive skeleton_patterns and vocab_hints strictly from that reference_en.\n"
        "3. en_sentence_builder: array of 5 2026 TOEFL Build-a-Sentence drills covering 5 distinct grammar targets (object clause statement word order/tense backshift, relative clause who/that/which, indirect question word order, conditional or concession if/unless/although, and tense/agreement): "
        "[{context_en (Speaker A's realistic campus/daily remark or question), context_cn (optional short Chinese note stored ONLY for internal metadata, never shown pre-answer), fixed_prefix (0-2 fixed opening words, e.g. 'We asked'), fixed_suffix (0-2 fixed closing words with punctuation, e.g. 'open.'), punctuation ('.' or '?'), chunks (5-8 shuffled phrase/word chunks INCLUDING exactly 1 extra grammar distractor word), distractor (exact 1 extra unused word inside chunks that is NOT in answer), answer (Speaker B's unique grammatically accurate reply = fixed_prefix + core chunks without distractor + fixed_suffix), explanation_cn}]. "
        "STRICT BUILD-A-SENTENCE RULES:\n"
        "   - NATURAL Q&A PAIR: context_en (Speaker A) and answer (Speaker B) MUST form a natural, direct, logically coherent campus/daily exchange. NEVER pair a direct question with a past-tense report (e.g., NEVER 'Could you tell me when the new lab will open?' -> 'We asked when the new lab would open.'; instead use 'What did you ask the lab manager earlier?' -> 'We asked when the new lab would open.').\n"
        "   - ZERO CLAUSE/WORD-ORDER LEAKAGE: context_en MUST NOT copy answer's core clause or share 3 or more consecutive content words with answer.\n"
        "   - AUTHENTIC GRAMMAR DISTRACTOR: distractor MUST be exactly 1 plausible grammatical trap word/short chunk (e.g., 'will' vs 'would', 'which' vs 'who', extra 'does'/'did', redundant 'but' with 'although', wrong preposition or agreement), included in chunks and NOT in answer — NEVER an unrelated rare word.\n"
    )


def _build_japanese_prompt(
    run_date: str,
    japanese_level: str,
    japanese_week: int = 1,
    recent_jp_prompts: Sequence[str] | None = None,
    recent_jp_history: Sequence[dict[str, str]] | None = None,
    recent_phonetics_history: Sequence[tuple[str, str]] | None = None,
    recent_qr_history: Sequence[str] | None = None,
    jp_cooldown_words: Sequence[str] | None = None,
) -> str:
    stage = resolve_jp_stage(japanese_level, japanese_week)
    week = int(stage["week"])
    listening_mode = select_jp_listening_mode(run_date)
    scenes = _select_jp_scene_matrix(run_date)
    daily_theme = scenes["jp_translation_0"]
    grammar_matrix = _select_jp_grammar_matrix(run_date, japanese_week=week, japanese_level=japanese_level)
    tr_g = " / ".join(f"{g['pattern']}（{g['hint']}）" for g in grammar_matrix["jp_translation"])
    bu_g = " / ".join(f"{g['pattern']}（{g['hint']}）" for g in grammar_matrix["jp_builder"])
    cl_g = " / ".join(f"{g['pattern']}（{g['hint']}）" for g in grammar_matrix["jp_particle_cloze"])
    history = _coerce_jp_history(recent_jp_history, recent_jp_prompts)[:84]
    avoid_block = ""
    if history:
        entries_txt = []
        for rec in history:
            cn = rec["cn_prompt"][:26]
            jp = rec["polite_jp"][:30]
            if cn and jp:
                entries_txt.append(f"{cn}/{jp}")
            elif cn:
                entries_txt.append(cn)
            elif jp:
                entries_txt.append(jp)
        avoid_list = "；".join(entries_txt)
        avoid_block = (
            f"   - DEDUPLICATION RULE (LAST 14 DAYS) — ALL JP SECTIONS: Across jp_translation, jp_builder, and jp_particle_cloze, "
            f"DO NOT repeat or emit near-duplicates (including merely swapping 1–2 nouns, times, or places while keeping the same verb phrase or sentence template, "
            f"or only adding/removing 「吗」/punctuation) of these recent items: {avoid_list}\n"
        )
    phon_avoid_block = ""
    if recent_phonetics_history:
        phon_list = "、".join(f"{a}/{b}" for a, b in list(recent_phonetics_history)[:36])
        phon_avoid_block = f"   - PHONETICS AVOID LIST (LAST 14 DAYS): DO NOT repeat these minimal pairs: {phon_list}\n"
    cooldown_list = [str(w).strip() for w in (jp_cooldown_words or ()) if str(w).strip()][:18]
    cooldown_block = (
        f"COOLDOWN WORDS (LAST 30 DAYS): {'、'.join(cooldown_list)} — avoid reusing these over-represented nouns/verbs today.\n"
        if cooldown_list
        else ""
    )
    qr_avoid_block = ""
    if recent_qr_history:
        qr_list = "；".join(str(x).strip()[:28] for x in list(recent_qr_history)[:24] if str(x).strip())
        if qr_list:
            qr_avoid_block = f"   - QUICK-RESPONSE AVOID LIST (LAST 14 DAYS): DO NOT repeat: {qr_list}\n"
    listening_item_spec = (
        (
            "1. jp_quick_response: array of 3 authentic JLPT 即時応答 (blind-audio quick-response) items "
            "[{speaker_gender ('female'|'male'), prompt_jp (1 short everyday spoken line, natural Japanese, strictly within Grammar Scope Constraint), "
            "prompt_kana, prompt_cn, options (EXACTLY 3 short natural spoken Japanese replies; ONLY answer_index is pragmatically appropriate), "
            "options_kana (3 matching hiragana readings), answer_index (0-2), explanation_cn (quote the actual Japanese phrases directly — NEVER use positional labels like '第一项/第二项/第三项' or '选项1/2/3' because options are shuffled)}].\n"
            "   - DIVERSITY RULE FOR jp_quick_response: The 3 items MUST cover 3 distinct everyday situations and distinct prompt openings (DO NOT repeat 'すみません、この〜' or repeat template distractors like 'いいえ、Xではありません' across multiple items).\n"
            f"{qr_avoid_block}"
        )
        if listening_mode == "quick_response"
        else (
            "1. jp_dialogue: object {title, scene_cn, level, lines: array of 4 lines [{speaker (use '女の人' / '男の人' or 'A' (female, Nanami) / 'B' (male, Keita) alternating two distinct-gender speakers for TTS), jp_plain, segments: [{text, ruby}] (put hiragana ruby ONLY on kanji segments and empty string for kana/punctuation; concatenating all segments[i].text MUST equal jp_plain character-for-character — write all loanwords in katakana like ペン/パソコン, NEVER ASCII romaji or Simplified Chinese typos), cn, note_cn}], questions: array of 2 MCQs [{question, options (4 Japanese choices), answer_index (0-3), explanation_cn}], particles: array of 3 [{particle, role_cn, example}]}.\n"
            "   - BLIND-LISTENING SPEAKER RULE: Do NOT use character names (such as 李さん, 佐藤さん, 田中さん, Aさん, Bさん) in questions or options unless a speaker explicitly states that name aloud in jp_plain; otherwise ALWAYS use 男の人 / 女の人 (or spoken situational roles such as 店員 / お客さん).\n"
            "   - NATURAL JAPANESE PHRASING RULE: Write natural everyday conversational Japanese rather than stiff textbook translations — for ongoing shop sales or store availability, use 「パンを売っています」「パンが買えます」 instead of unnatural 「パンを売ります」.\n"
        )
    )
    return (
        f"You are a practical Japanese coach for a motivated Japanese learner.\n"
        f"Date: {run_date}\n"
        f"Target Level: {japanese_level} ({stage['stage_key']})\n"
        f"Active Curriculum Stage: {stage['label']} — {stage['focus_cn']}\n"
        f"Active Daily Scene Rotation: {daily_theme['label']} ({daily_theme['focus']})\n"
        f"PER-ITEM SCENE MATRIX (STRICTLY DISTINCT SETTINGS & NOUNS — NEVER share >=2 content nouns between ANY two items today):\n"
        f"   - jp_translation[0] scene: {scenes['jp_translation_0']['label']} ({scenes['jp_translation_0']['focus']})\n"
        f"   - jp_translation[1] scene: {scenes['jp_translation_1']['label']} ({scenes['jp_translation_1']['focus']})\n"
        f"   - jp_builder scene: {scenes['jp_builder']['label']} ({scenes['jp_builder']['focus']})\n"
        f"   - jp_particle_cloze scene: {scenes['jp_particle_cloze']['label']} ({scenes['jp_particle_cloze']['focus']})\n"
        f"2D GRAMMAR TARGET MATRIX (orthogonal to scene; each section uses its own non-overlapping targets):\n"
        f"   - jp_translation targets (2): {tr_g}\n"
        f"   - jp_builder targets (3): {bu_g}\n"
        f"   - jp_particle_cloze targets (3): {cl_g}\n"
        f"{cooldown_block}"
        f"Grammar Scope Constraint: {stage['prompt_rule']}\n"
        "Use standard Japanese Shinjitai kanji (美術館, 展示, 展覧, 図書館, 電車, 毎週, 決定) in ALL Japanese text fields — NEVER Simplified Chinese characters.\n"
        "Center each section on its own assigned scene above with varied everyday verbs/nouns. "
        "DO NOT default to overused clichés (going to the library, drinking coffee, studying Japanese, eating ramen) "
        "unless that item's assigned scene explicitly calls for them.\n"
        "CROSS-SECTION ZERO-REUSE RULE: jp_translation (2 items), jp_builder (3 items), and jp_particle_cloze (3 items) "
        "MUST ALL use completely different sentences, main verbs, settings, and key nouns — NEVER repackage or reuse a sentence "
        "or topic pair (e.g. putting 邮局/包裹 into two items on the same day) across items.\n"
        "Return a single JSON object with these exact top-level keys:\n"
        f"{listening_item_spec}"
        "2. jp_phonetics: array of 3 TRUE minimal-pair listening quizzes focusing strictly on 长音 (long vowel) or 促音 (small tsu) [{pair_type ('长音' or '促音'), target_word, target_kana, target_meaning, distractor_word, distractor_kana, distractor_meaning, sample_sentence, sample_cn, tip_cn}]. target_kana and distractor_kana MUST be a genuine minimal pair differing ONLY by vowel length or っ (e.g., おばあさん vs おばさん, きって vs きて).\n"
        f"{phon_avoid_block}"
        "3. jp_translation: array of 2 practical Chinese-to-Japanese drills strictly matching the Active Weekly Curriculum [{cn_prompt, hints (3 vocab hints with kana), polite_jp, polite_kana, casual_jp, particle_breakdown_cn}]. The 2 items MUST use DIFFERENT main verbs, scenarios, and grammar patterns from each other.\n"
        f"{avoid_block}"
        "4. jp_builder: array of 3 authentic JLPT 文の組み立て (___ ___ ★ ___) drills strictly matching the Active Weekly Curriculum and distinct from each other "
        "[{cn_prompt (hidden pre-answer; revealed post-answer only), prefix_jp (fixed opening before blank 1, may be ''), "
        "chunks (EXACTLY 4 fine-grained short Japanese blocks in correct grammatical order, e.g. [\"きのう\",\"図書館で\",\"本を\",\"借りました\"]; "
        "STRICT GRANULARITY: EVERY chunk MUST be 1-6 chars (<=7 chars ONLY for a single katakana loanword) — a single word, particle, or minimal single bunsetsu; "
        "NEVER pack two nouns+particles like \"図書館で本を\" into one chunk, NO ASCII romaji), "
        "suffix_jp (fixed closing after blank 4, e.g. '。' or 'ます。' or 'と思います。'), star_index (ALWAYS 2), "
        "accepted_orders (optional extra valid 4-chunk arrays if unambiguous), valid_orders_note_cn, grammar_tip_cn}].\n"
        "5. jp_particle_cloze: array of 3 inline particle-cloze drills strictly matching the Active Weekly Curriculum and distinct from each other [{cn_prompt, template_jp (Japanese sentence using exact '___' for each missing particle slot, 1 to 2 blanks), blanks: [{options (4 distinct single-particle strings; STRICT UNIQUE-ANSWER RULE: because cn_prompt is hidden pre-answer, ONLY the single answer particle may be grammatically natural in the sentence — NEVER put two mutually valid particles in the same blank's options, e.g. forbid で/に with 預ける or 書く, と/や, から/まで, は/に after 〜前, and が/は before ありません/あります), answer (exact string in options), image_tip_cn (concise core-image reason in Chinese, e.g. 'で = 动作发生的舞台')}]}]. The count of '___' in template_jp MUST equal blanks.length.\n"
    )


def _build_japanese_vr_prompt(
    run_date: str,
    japanese_level: str = "N5-starter",
    *,
    japanese_week: int = 1,
    recent_vocab_history: Sequence[str] | None = None,
    recent_reading_history: Sequence[str] | None = None,
) -> str:
    stage = resolve_jp_stage(japanese_level, japanese_week)
    reading_mode = select_jp_reading_mode(run_date)
    lo, hi = stage["reading_char_range"]
    vocab_avoid = "、".join(str(x).strip() for x in (recent_vocab_history or ())[:40] if str(x).strip())
    read_avoid = "；".join(str(x).strip() for x in (recent_reading_history or ())[:14] if str(x).strip())
    info_rule = (
        "info_rows: array of 3-5 structured poster/schedule/notice rows [{label, value, segments: [{text, ruby}]}] (ruby ONLY on kanji segments; concatenation MUST equal value)."
        if reading_mode == "info_retrieval"
        else "info_rows: MUST be an empty array []."
    )
    return (
        f"You are an official JLPT item writer for a JLPT candidate.\n"
        f"Date: {run_date}\n"
        f"Active Stage: {stage['label']} ({stage['stage_key']})\n"
        f"Grammar/Vocab Scope: {stage['prompt_rule']}\n"
        "Use standard Japanese Shinjitai kanji (美術館, 展示, 展覧, 図書館, 電車, 毎週, 決定) in ALL Japanese fields — NEVER Simplified Chinese characters.\n"
        "Return a single JSON object with EXACTLY two top-level keys: jp_vocab and jp_reading.\n"
        "1. jp_vocab: array of 4 items:\n"
        "   - Items 0 and 1 MUST have kind='kanji_reading': {kind, sentence_jp (NO <ruby> tags!), target_word (verbatim kanji word inside sentence_jp), options (4 pure hiragana strings testing authentic JLPT traps: long/short vowel, dakuten, or on/kun reading), answer_index (0-3), explanation_cn}.\n"
        "   - Items 2 and 3 MUST have kind='context_vocab': {kind, sentence_jp (containing exact '（　）' blank), options (4 distinct Japanese words), answer_index (0-3), explanation_cn}.\n"
        + (f"   - AVOID repeating these recent vocab targets: {vocab_avoid}\n" if vocab_avoid else "")
        + f"2. jp_reading: object matching task_type='{reading_mode}':\n"
        f"   - STRICT LENGTH CAP: body_jp MUST be {lo}–{hi} Japanese characters (keep daily reading compact!).\n"
        "   - Fields: {task_type, title, scene_cn, body_jp, segments: [{text, ruby}] (put hiragana ruby ONLY on kanji segments and '' on kana/punctuation; concatenating segments[i].text MUST equal body_jp character-for-character), "
        f"{info_rule}, translation_cn, questions: array of EXACTLY 2 MCQs [{{question (Japanese), options (4 distinct Japanese choices), answer_index (0-3), evidence_quote (verbatim Japanese quote from body_jp/info_rows), explanation_cn (concise Chinese)}}]}}.\n"
        + (f"   - AVOID repeating these recent passage titles: {read_avoid}\n" if read_avoid else "")
    )


def _identify_failing_indices(
    candidate: list[dict[str, Any]],
    issues: list[dict[str, Any]],
    quiz_kind: str,
    expected_tags: Sequence[str] | None = None,
) -> list[int]:
    expected_count = len(expected_tags) if expected_tags is not None else 4
    if len(candidate) != expected_count:
        return list(range(expected_count))
    bad: set[int] = {
        int(item["index"])
        for item in issues
        if item.get("index") is not None and 0 <= int(item["index"]) < expected_count
    }
    if any(item.get("code") == "MISSING_QUESTION_TYPE" for item in issues):
        seen_tags_with_idx: list[tuple[int, str]] = []
        for idx, q in enumerate(candidate):
            tag, _ = _canonicalize_question_tag(
                str(q.get("question", "")), quiz_kind, raw_tag_hint=q.get("question_type")
            )
            if not tag:
                bad.add(idx)
            else:
                seen_tags_with_idx.append((idx, tag))
        _, dup_entries, _ = _audit_quiz_tag_slots(
            seen_tags_with_idx, quiz_kind, expected_tags=expected_tags
        )
        for dup_idx, _ in dup_entries:
            bad.add(dup_idx)
        allowed_tags: set[str] | None = None
        if quiz_kind == "listening":
            allowed_tags = set(expected_tags) if expected_tags is not None else set(LISTENING_REQUIRED_TAGS)
        elif expected_tags is not None:
            allowed_tags = set(expected_tags)
        else:
            allowed_tags = {"[Factual]", "[Negative Factual]", "[Vocabulary]"} | READING_SLOT2_TAGS
        for idx, tag in seen_tags_with_idx:
            if tag not in allowed_tags:
                bad.add(idx)
    return sorted(bad) if bad else list(range(expected_count))


def _retry_toefl_quiz_items(
    config: AppConfig,
    api_key: str,
    quiz_kind: str,
    source_text: str,
    issues: list[dict[str, Any]],
    candidate: list[dict[str, Any]],
    failing_indices: list[int],
    *,
    expected_tags: Sequence[str] | None = None,
) -> list[dict[str, Any]] | None:
    issue_lines = "\n".join(
        f"- Question index {item.get('index')}: [{item['code']}] {item['message']}"
        for item in issues
    )
    key_name = "listening_quiz" if quiz_kind == "listening" else "reading_quiz"
    failed_drafts = [
        {"index": idx, **(candidate[idx] if idx < len(candidate) else {})}
        for idx in failing_indices
    ]
    req_tags_list = (
        list(expected_tags)
        if expected_tags is not None
        else (list(LISTENING_REQUIRED_TAGS) if quiz_kind == "listening" else list(READING_REQUIRED_TAGS))
    )
    tag_guidance = ", ".join(f"'{t}'" for t in req_tags_list)
    prompt = (
        f"Repair ONLY the failing item(s) at index(es) {failing_indices} for '{key_name}'.\n"
        f"Validation failures:\n{issue_lines}\n"
        f"Current failing drafts:\n{json.dumps(failed_drafts, ensure_ascii=False)}\n\n"
        "STRICT REPAIR RULES:\n"
        f"1. Exact full {len(req_tags_list)}-question type set required: [{tag_guidance}]. Every repaired item MUST include valid 'question_type' and begin 'question' with that exact '[Tag] ' prefix.\n"
        '2. Output ONLY the repaired item(s) in JSON object {"repaired_items": [{"index": <int>, "question_type": "[Tag]", "question": "[Tag] ...", "options": [...4 distinct balanced options...], '
        '"answer_index": <0..3>, "explanation_cn": ..., "evidence_quote": "...verbatim quote..."}]}.\n'
        "3. Balance all 4 option lengths; avoid extreme giveaway words ('always', 'never', 'completely', 'exclusively', 'impossible').\n"
        "4. Every repaired item MUST include a verbatim 'evidence_quote' from the source text below.\n\n"
        f"Source Text:\n{source_text[:5200]}"
    )
    qtype_prop: dict[str, Any] = {"type": "STRING"}
    unique_tags = list(dict.fromkeys(req_tags_list))
    if unique_tags:
        qtype_prop["enum"] = unique_tags
    repair_schema = {
        "type": "OBJECT",
        "properties": {
            "repaired_items": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "index": {"type": "INTEGER"},
                        "question_type": qtype_prop,
                        "question": {"type": "STRING"},
                        "options": {"type": "ARRAY", "items": {"type": "STRING"}},
                        "answer_index": {"type": "INTEGER"},
                        "explanation_cn": {"type": "STRING"},
                        "evidence_quote": {"type": "STRING"},
                        "target_word": {"type": "STRING"},
                        "paragraph_ref": {"type": "STRING"},
                        "replay_line_indices": {"type": "ARRAY", "items": {"type": "INTEGER"}},
                    },
                    "required": [
                        "index",
                        "question_type",
                        "question",
                        "options",
                        "answer_index",
                        "explanation_cn",
                        "evidence_quote",
                    ],
                },
            }
        },
        "required": ["repaired_items"],
    }
    repair_timeout = min(45, int(getattr(config, "learning_ai_timeout_seconds", 45) or 45))
    retry_raw, _ = _invoke_gemini(
        config,
        api_key,
        prompt,
        temperature=0.25,
        response_schema=repair_schema,
        thinking_level="low",
        timeout_seconds=repair_timeout,
    )
    if isinstance(retry_raw, dict):
        for k in ("repaired_items", key_name):
            if isinstance(retry_raw.get(k), list):
                return retry_raw[k]
    if isinstance(retry_raw, list):
        return retry_raw
    return None


def _validate_and_repair_quiz(
    config: AppConfig,
    api_key: str,
    quiz_kind: str,
    raw_quiz: Any,
    fallback_quiz: list[dict[str, Any]],
    source_text: str,
    shuffle_seed: str,
    *,
    line_count: int | None = None,
    script_lines: list[str] | None = None,
    expected_tags: Sequence[str] | None = None,
    max_retries: int = 2,
) -> tuple[list[dict[str, Any]], str]:
    expected_count = len(expected_tags) if expected_tags is not None else 4
    candidate = _coerce_quiz_candidates(
        raw_quiz,
        expected_count,
        quiz_kind=quiz_kind,
        filter_tfng=(quiz_kind == "reading"),
        line_count=line_count,
        script_lines=script_lines,
    )
    issues = validate_toefl_questions(
        candidate,
        quiz_kind=quiz_kind,
        source_text=source_text,
        line_count=line_count,
        expected_tags=expected_tags,
    )
    attempt = 0
    while issues and attempt < max_retries:
        attempt += 1
        failing_indices = _identify_failing_indices(
            candidate, issues, quiz_kind, expected_tags=expected_tags
        )
        LOGGER.warning(
            "TOEFL %s validation failed on items %s (attempt %s): %s",
            quiz_kind,
            failing_indices,
            attempt,
            "; ".join(i["code"] for i in issues),
        )
        repaired_raw = _retry_toefl_quiz_items(
            config,
            api_key,
            quiz_kind,
            source_text,
            issues,
            candidate,
            failing_indices,
            expected_tags=expected_tags,
        )
        if repaired_raw is None:
            continue

        # Handle whole-set repair or targeted subset repair cleanly
        if len(candidate) != expected_count:
            coerced = _coerce_quiz_candidates(
                repaired_raw,
                expected_count,
                quiz_kind=quiz_kind,
                filter_tfng=(quiz_kind == "reading"),
                line_count=line_count,
                script_lines=script_lines,
            )
            if len(coerced) == expected_count:
                candidate = coerced
        else:
            failing_set = set(failing_indices)
            mapped_by_idx: dict[int, dict[str, Any]] = {}
            unindexed: deque[dict[str, Any]] = deque()
            for entry in repaired_raw:
                if not isinstance(entry, dict):
                    continue
                coerced_one = _coerce_quiz_candidates(
                    [entry],
                    1,
                    quiz_kind=quiz_kind,
                    filter_tfng=(quiz_kind == "reading"),
                    line_count=line_count,
                    script_lines=script_lines,
                )
                if not coerced_one:
                    continue
                raw_idx = entry.get("index")
                if isinstance(raw_idx, int) and not isinstance(raw_idx, bool) and raw_idx in failing_set:
                    mapped_by_idx[raw_idx] = coerced_one[0]
                else:
                    unindexed.append(coerced_one[0])

            if len(mapped_by_idx) == 0 and len(unindexed) == expected_count:
                for f_idx in failing_indices:
                    candidate[f_idx] = unindexed[f_idx]
            else:
                for f_idx in failing_indices:
                    if f_idx in mapped_by_idx:
                        candidate[f_idx] = mapped_by_idx[f_idx]
                    elif unindexed:
                        candidate[f_idx] = unindexed.popleft()

        issues = validate_toefl_questions(
            candidate,
            quiz_kind=quiz_kind,
            source_text=source_text,
            line_count=line_count,
            expected_tags=expected_tags,
        )

    status = "ok"
    fallback_replaced: set[int] = set()
    if issues:
        status = "degraded"
        bad_indices = _identify_failing_indices(
            candidate, issues, quiz_kind, expected_tags=expected_tags
        )
        LOGGER.warning(
            "TOEFL %s partial fallback on items %s after %s retries (%s).",
            quiz_kind,
            bad_indices,
            attempt,
            "; ".join(i["code"] for i in issues),
        )
        if len(candidate) != expected_count:
            candidate = copy.deepcopy(fallback_quiz[:expected_count])
            fallback_replaced = set(range(len(candidate)))
        else:
            for b_idx in bad_indices:
                if 0 <= b_idx < len(fallback_quiz):
                    candidate[b_idx] = copy.deepcopy(fallback_quiz[b_idx])
                    fallback_replaced.add(b_idx)

    # Avoid double-shuffling items that already came from fallback_study_pack; balance A/B/C/D across the batch.
    return (
        shuffle_mcq_batch_balanced(
            candidate,
            seed=f"{shuffle_seed}-{quiz_kind}",
            skip_indices=fallback_replaced,
        ),
        status,
    )


def generate_daily_study_pack(
    config: AppConfig,
    run_date: str,
    learning_snapshot: dict[str, Any] | None,
    *,
    recent_jp_prompts: Sequence[str] | None = None,
    recent_jp_history: Sequence[dict[str, str]] | None = None,
    recent_builder_history: Sequence[dict[str, str]] | None = None,
    recent_cloze_history: Sequence[dict[str, str]] | None = None,
    recent_phonetics_history: Sequence[tuple[str, str]] | None = None,
    recent_jp_vocab_history: Sequence[str] | None = None,
    recent_jp_reading_history: Sequence[str] | None = None,
    recent_jp_qr_history: Sequence[str] | None = None,
    jp_cooldown_words: Sequence[str] | None = None,
    weak_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    week = getattr(config, "learning_japanese_week", 1)
    stage = resolve_jp_stage(config.learning_japanese_level, week)
    tier_key = "N4" if stage["tier"] in ("N4", "N3") else "N5"
    reading_mode = select_jp_reading_mode(run_date)
    fallback = fallback_study_pack(
        run_date,
        config.learning_japanese_level,
        japanese_week=week,
        recent_jp_prompts=recent_jp_prompts,
        recent_jp_history=recent_jp_history,
        recent_phonetics_history=recent_phonetics_history,
        recent_jp_vocab_history=recent_jp_vocab_history,
        recent_jp_reading_history=recent_jp_reading_history,
        recent_jp_qr_history=recent_jp_qr_history,
    )
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    deepseek_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not config.learning_ai_enabled or (not api_key and not deepseek_key):
        if not api_key and not deepseek_key:
            LOGGER.info("No DEEPSEEK_API_KEY or GEMINI_API_KEY is set; using rotating fallback study pack.")
        return fallback

    listening = (learning_snapshot or {}).get("listening")
    reading = (learning_snapshot or {}).get("reading")
    toefl_enabled = bool(
        getattr(
            config,
            "learning_toefl_listening_enabled",
            getattr(config, "learning_ielts_listening_enabled", True),
        )
    )
    expected_part, _ = select_toefl_listening_type(run_date)
    expected_reading_type = select_en_reading_task_type(run_date)

    # Stage 1: Generate TOEFL Listening Script & 2026 Short Reading Passage concurrently
    stage1_model = ""
    stage1_reading_model = ""
    toefl_listening: dict[str, Any] | None = None
    reading_passage: dict[str, Any] = fallback["reading_passage"]
    with ThreadPoolExecutor(max_workers=2) as s1_exec:
        f_s1_listen = (
            s1_exec.submit(
                _invoke_gemini,
                config,
                api_key,
                _build_stage1_listening_prompt(run_date),
                temperature=0.65,
                response_schema=_STAGE1_LISTENING_SCHEMA,
                thinking_level="medium",
            )
            if toefl_enabled
            else None
        )
        f_s1_read = s1_exec.submit(
            _invoke_gemini,
            config,
            api_key,
            _build_stage1_reading_prompt(run_date, reading),
            temperature=0.55,
            response_schema=_STAGE1_READING_SCHEMA,
            thinking_level="medium",
        )
        if f_s1_listen is not None:
            s1_raw, stage1_model = f_s1_listen.result()
            if isinstance(s1_raw, dict):
                toefl_listening = _normalize_toefl_listening(
                    s1_raw.get("toefl_listening") or s1_raw.get("ielts_listening"),
                    expected_part,
                )
        s1_rd_raw, stage1_reading_model = f_s1_read.result()
        if isinstance(s1_rd_raw, dict):
            reading_passage = _normalize_reading_passage(
                s1_rd_raw.get("reading_passage"),
                fallback["reading_passage"],
                expected_task_type=expected_reading_type,
            )

    r_header = str(reading_passage.get("title", "Academic Reading")).strip()
    numbered_reading_body = _reading_passage_to_numbered_text(reading_passage)
    reading_source_for_validation = numbered_reading_body
    reading_plain_for_cw = _reading_passage_to_cw_source(reading_passage)
    if not reading_plain_for_cw:
        reading_plain_for_cw = numbered_reading_body
    raw_cw_passage = (
        str(s1_rd_raw.get("word_completion_passage", "")).strip()
        if isinstance(s1_rd_raw, dict)
        else ""
    )
    cw_source = raw_cw_passage if raw_cw_passage else ""

    numbered_script, script_line_texts, script_line_count = (
        _extract_numbered_listening_script(toefl_listening, listening)
    )
    listening_source_for_validation = "\n".join(script_line_texts)
    expected_reading_tags = _expected_reading_tags(run_date)

    speaker_info = ", ".join(
        f"{s.get('id', '?')}={s.get('role', 'Speaker')} ({s.get('gender', 'unknown')})"
        for s in ((toefl_listening or {}).get("speakers") or [])
        if isinstance(s, dict)
    )
    need_listening_quiz = not toefl_enabled or toefl_listening is not None
    # Stage 2: concurrent generation (skip Listening Q call when Stage 1 listening script failed)
    r_quiz_prompt = _build_stage2_reading_quiz_prompt(
        run_date, r_header, numbered_reading_body, weak_profile=weak_profile
    )
    w_prompt = _build_stage2_writing_prompt(
        run_date, r_header, numbered_reading_body
    )
    sp_prompt = _build_stage2_interview_prompt(
        run_date,
        str(reading_passage.get("title", "")) or str((reading or {}).get("title", "Campus & Digital Study")),
        weak_profile=weak_profile,
    )
    jp_prompt = _build_japanese_prompt(
        run_date,
        config.learning_japanese_level,
        japanese_week=week,
        recent_jp_prompts=recent_jp_prompts,
        recent_jp_history=recent_jp_history,
        recent_phonetics_history=recent_phonetics_history,
        recent_qr_history=recent_jp_qr_history,
        jp_cooldown_words=jp_cooldown_words,
    )
    jp_vr_prompt = _build_japanese_vr_prompt(
        run_date,
        config.learning_japanese_level,
        japanese_week=week,
        recent_vocab_history=recent_jp_vocab_history,
        recent_reading_history=recent_jp_reading_history,
    )

    with ThreadPoolExecutor(max_workers=6 if need_listening_quiz else 5) as executor:
        f_lq = (
            executor.submit(
                _invoke_gemini,
                config,
                api_key,
                _build_stage2_listening_quiz_prompt(
                    run_date,
                    numbered_script,
                    script_line_count,
                    speaker_info=speaker_info,
                    weak_profile=weak_profile,
                ),
                temperature=0.25,
                response_schema=_build_listening_quiz_schema(run_date),
                thinking_level="medium",
            )
            if need_listening_quiz
            else None
        )
        f_rq = executor.submit(
            _invoke_gemini,
            config,
            api_key,
            r_quiz_prompt,
            temperature=0.25,
            response_schema=_build_reading_quiz_schema(run_date),
            thinking_level="medium",
        )
        f_wr = executor.submit(
            _invoke_gemini,
            config,
            api_key,
            w_prompt,
            temperature=0.25,
            response_schema=_STAGE2_WRITING_SCHEMA,
            thinking_level="medium",
        )
        f_sp = executor.submit(
            _invoke_gemini,
            config,
            api_key,
            sp_prompt,
            temperature=0.45,
            response_schema=_STAGE2_INTERVIEW_SCHEMA,
            thinking_level="low",
        )
        f_jp = executor.submit(
            _invoke_gemini,
            config,
            api_key,
            jp_prompt,
            thinking_level="medium",
        )
        f_jp_vr = executor.submit(
            _invoke_gemini,
            config,
            api_key,
            jp_vr_prompt,
            temperature=0.45,
            thinking_level="low",
        )
        lq_raw, lq_model = f_lq.result() if f_lq is not None else (None, "")
        rq_raw, rq_model = f_rq.result()
        wr_raw, wr_model = f_wr.result()
        sp_raw, sp_model = f_sp.result()
        jp_raw, jp_model = f_jp.result()
        # Fault isolation: f_jp_vr failure ONLY falls back jp_vocab / jp_reading, never f_jp.
        try:
            jp_vr_raw, jp_vr_model = f_jp_vr.result()
        except Exception as exc:
            LOGGER.warning("JP vocab/reading parallel call failed (%s); falling back only vocab/reading.", exc)
            jp_vr_raw, jp_vr_model = None, ""

    # Single normalize -> validate & partial repair -> single shuffle pass
    status_flags: list[str] = []

    if toefl_enabled and toefl_listening is None:
        listening_quiz = fallback["listening_quiz"]
        listening_collocations = fallback["listening_collocations"]
        status_flags.append("degraded")
    elif isinstance(lq_raw, dict):
        listening_quiz, l_status = _validate_and_repair_quiz(
            config,
            api_key,
            "listening",
            lq_raw.get("listening_quiz"),
            fallback["listening_quiz"],
            listening_source_for_validation,
            f"{run_date}-en",
            line_count=script_line_count if toefl_listening is not None else None,
            script_lines=script_line_texts if toefl_listening is not None else None,
            expected_tags=_expected_listening_tags(run_date),
        )
        status_flags.append(l_status)
        listening_collocations = _normalize_collocations(
            lq_raw.get("listening_collocations"),
            fallback["listening_collocations"],
            "chunk",
            4,
        )
    else:
        listening_quiz = fallback["listening_quiz"]
        listening_collocations = fallback["listening_collocations"]
        status_flags.append("degraded")

    if isinstance(rq_raw, dict):
        reading_quiz, r_status = _validate_and_repair_quiz(
            config,
            api_key,
            "reading",
            rq_raw.get("reading_quiz"),
            fallback["reading_quiz"],
            reading_source_for_validation,
            f"{run_date}-en",
            expected_tags=expected_reading_tags,
        )
        status_flags.append(r_status)
    else:
        reading_quiz = fallback["reading_quiz"]
        status_flags.append("degraded")

    expected_writing_task_type = select_en_writing_task_type(run_date)
    if isinstance(wr_raw, dict):
        writing_blocks = _normalize_collocations(
            wr_raw.get("writing_blocks"),
            fallback["writing_blocks"],
            "pattern",
            3,
        )
        en_translation = _normalize_en_translation(
            wr_raw.get("en_translation"),
            fallback["en_translation"],
            expected_task_type=expected_writing_task_type,
        )
        en_sentence_builder = _normalize_en_sentence_builder(
            wr_raw.get("en_sentence_builder"),
            fallback.get("en_sentence_builder") or _EN_SENTENCE_BUILDER_FALLBACK,
            seed=run_date,
        )
    else:
        writing_blocks = fallback["writing_blocks"]
        en_translation = fallback["en_translation"]
        en_sentence_builder = fallback.get("en_sentence_builder") or _normalize_en_sentence_builder(
            [], _EN_SENTENCE_BUILDER_FALLBACK, seed=run_date
        )

    speaking_interview = _normalize_speaking_interview(
        sp_raw.get("speaking_interview") if isinstance(sp_raw, dict) else None,
        fallback["speaking_interview"],
    )
    speaking_repeat = _normalize_speaking_repeat(
        sp_raw.get("speaking_repeat") if isinstance(sp_raw, dict) else None,
        fallback.get("speaking_repeat") or _SPEAKING_REPEAT_FALLBACK_BANK[0],
    )

    en_part: dict[str, Any] = {
        "listening_quiz": listening_quiz,
        "listening_blanks": [],
        "listening_collocations": listening_collocations,
        "reading_passage": reading_passage,
        "reading_quiz": reading_quiz,
        "reading_word_completion": build_word_completion_drill(
            cw_source,
            run_date,
            reading_text=reading_plain_for_cw,
        ),
        "en_sentence_builder": en_sentence_builder,
        "speaking_interview": speaking_interview,
        "speaking_repeat": speaking_repeat,
        "writing_blocks": writing_blocks,
        "en_translation": en_translation,
        "validation_status": "degraded" if "degraded" in status_flags else "ok",
    }
    if toefl_listening is not None:
        en_part["toefl_listening"] = toefl_listening

    jp_part = _normalize_japanese_pack(
        jp_raw,
        fallback,
        config.learning_japanese_level,
        japanese_week=week,
        run_date=run_date,
        recent_jp_prompts=recent_jp_prompts,
        recent_jp_history=recent_jp_history,
        recent_builder_history=recent_builder_history,
        recent_cloze_history=recent_cloze_history,
        recent_phonetics_history=recent_phonetics_history,
        recent_qr_history=recent_jp_qr_history,
        jp_cooldown_words=jp_cooldown_words,
        repair_fn=(
            (
                lambda rp: _invoke_gemini(
                    config,
                    api_key,
                    rp,
                    temperature=0.55,
                    thinking_level="low",
                    timeout_seconds=20,
                )
            )
            if isinstance(jp_raw, dict)
            else None
        ),
    )
    jp_vr_obj = jp_vr_raw if isinstance(jp_vr_raw, dict) else {}
    jp_part["jp_vocab"] = _normalize_jp_vocab(
        jp_vr_obj.get("jp_vocab"),
        _JP_VOCAB_FALLBACK_BY_TIER[tier_key],
        f"{run_date}-jp-vocab",
        stage=stage,
        recent_vocab_history=recent_jp_vocab_history,
    )
    jp_part["jp_reading"] = _normalize_jp_reading(
        jp_vr_obj.get("jp_reading"),
        _JP_READING_FALLBACK_BY_TIER[tier_key],
        f"{run_date}-jp-reading",
        expected_mode=reading_mode,
        stage=stage,
        recent_reading_history=recent_jp_reading_history,
    )
    jp_part["jp_stage"] = stage

    used_models = [
        m for m in (stage1_model, stage1_reading_model, lq_model, rq_model, wr_model, sp_model, jp_model, jp_vr_model) if m
    ]
    source_label = "gemini:" + ",".join(dict.fromkeys(used_models)) if used_models else "fallback"

    return {
        "date": run_date,
        "source": source_label,
        "japanese_level": config.learning_japanese_level,
        "japanese_week": week,
        **en_part,
        **jp_part,
    }
