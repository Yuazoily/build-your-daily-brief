from __future__ import annotations

import copy
import hashlib
import json
import random
import re
from collections import Counter
from typing import Any, Sequence

from ..fallback_banks import (
    _EN_EMAIL_FALLBACK,
    _EN_SENTENCE_BUILDER_FALLBACK,
    _READING_PASSAGE_ACADEMIC_FALLBACK,
    _SPEAKING_INTERVIEW_FALLBACK,
    _SPEAKING_REPEAT_FALLBACK_BANK,
)
from .common import (
    _facade_attr,
    LOGGER, _ALPHA4_RE, _BLANK_LINE_SPLIT_RE, _CJK_RE, _EN_WORD_ALNUM_RE, _LATIN_CHAR_RE, _PUNCT_WS_RE, _P_PREFIX_RE, _REUSE_PREFIX_RE, _SENT_SPLIT_MIXED_RE, _SPEAKER_PREFIX_RE, _STAGE_DIR_RE, _WORD_COUNT_RE, _WS_RE, _clean_paragraphs, _pick_index, _run_date_ordinal, _run_date_weekday, _strip_option_letter_prefix, shuffle_mcq_batch_balanced,
)


_CW_TOKEN_RE = re.compile(r"[a-z]+")


_CW_PIECE_RE = re.compile(r"[A-Za-z0-9]+(?:'[A-Za-z]+)?|[^A-Za-z0-9']+|'")


_EN_BUILDER_TOK_RE = re.compile(r"[a-z0-9']+")


_EN_WORDS_2_RE = re.compile(r"[A-Za-z]{2,}")


_EN_LOWER_2_RE = re.compile(r"[a-z]{2,}")


_EN_CONTENT_WORD_RE = re.compile(r"\b[A-Za-z][a-z]{4,14}\b")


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
        "sentence", "statement", "question", "phrase", "clauses", "nouns", "verbs",
        "base", "infinitive", "gerund", "participle", "subj", "obj", "svo",
        "someone", "something", "one", "period", "event", "activity", "date",
        "day", "schedule", "item", "items", "service", "facility", "policy",
        "situation", "problem", "context", "condition", "purpose", "method",
        "way", "task", "work", "thing", "things", "people", "group", "details",
        "reasons", "results", "options", "benefits", "drawbacks", "factors",
        "effects", "solutions", "frame", "pattern", "ing", "ed", "pp", "aux",
        "modal", "prep", "v1", "v2", "n1", "n2", "s1", "s2",
    }
)


_SKELETON_CONTRACTION_EXPANSIONS: dict[str, tuple[str, ...]] = {
    "i'm": ("i", "am"),
    "we're": ("we", "are"),
    "they're": ("they", "are"),
    "you're": ("you", "are"),
    "he's": ("he", "is"),
    "she's": ("she", "is"),
    "it's": ("it", "is"),
    "that's": ("that", "is"),
    "there's": ("there", "is"),
    "don't": ("do", "not"),
    "doesn't": ("does", "not"),
    "didn't": ("did", "not"),
    "won't": ("will", "not"),
    "can't": ("can", "not"),
    "couldn't": ("could", "not"),
    "wouldn't": ("would", "not"),
    "shouldn't": ("should", "not"),
    "i'd": ("i", "would"),
    "we'd": ("we", "would"),
    "i'll": ("i", "will"),
    "we'll": ("we", "will"),
    "i've": ("i", "have"),
    "we've": ("we", "have"),
}


_SKELETON_DISCOURSE_MARKERS: frozenset[str] = frozenset(
    {
        "yet", "although", "though", "while", "whereas", "despite", "however",
        "unless", "since", "because", "therefore", "rather", "instead", "both",
        "neither", "either", "not", "only", "whether", "even", "still",
    }
)


_SKELETON_WORD_RE = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)?")
_SKELETON_UNIT_RE = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)?(?:/[A-Za-z]+(?:['’][A-Za-z]+)?)*")
_SKELETON_COMPOUND_PH_RE = re.compile(
    r"\b(?:[VNSO]|adj|adv|np|vp)[-+](?:base|ing|ed|pp|phrase|clause|obj|subj|v|n|o|s)\b",
    re.IGNORECASE,
)
_FRAME_ANCHOR_WORDS: frozenset[str] = frozenset(
    {
        "i", "we", "you", "they", "he", "she", "it", "there", "that", "this",
        "am", "is", "are", "was", "were", "be", "been", "being",
        "do", "does", "did", "have", "has", "had",
        "can", "could", "will", "would", "shall", "should", "may", "might", "must",
        "need", "want", "like", "know", "ask", "tell", "let", "get", "make", "give",
        "help", "keep", "take", "use", "run", "not", "no", "also", "more", "most",
        "to", "in", "on", "at", "of", "by", "as", "or", "if", "for", "and", "but",
        "with", "from", "into", "onto", "than", "when", "what", "how", "why", "who",
        "which", "where", "while", "since", "until", "about", "after", "before",
        "during", "between", "through", "without", "because", "although", "though",
        "whereas", "whether", "unless", "rather", "instead", "both", "either", "neither",
    }
)


def _expand_ref_stems(text: str) -> set[str]:
    ref_lower = str(text or "").lower().replace("’", "'")
    ref_stems: set[str] = set()
    for w in _SKELETON_WORD_RE.findall(ref_lower):
        norm_w = w.replace("’", "'")
        base = norm_w.split("'", 1)[0]
        ref_stems.update(_en_stem_variants(norm_w))
        ref_stems.update(_en_stem_variants(base))
        for expanded in _SKELETON_CONTRACTION_EXPANSIONS.get(norm_w, ()):
            ref_stems.update(_en_stem_variants(expanded))
    return ref_stems


def _ground_skeleton_patterns(
    raw_skeletons: Any,
    reference_en: str,
) -> list[str]:
    ref_stems = _expand_ref_stems(reference_en)
    if not isinstance(raw_skeletons, list):
        return []
    kept: list[str] = []
    seen: set[str] = set()
    for entry in raw_skeletons:
        text = _REUSE_PREFIX_RE.sub("", str(entry or "")).strip()
        if not text or text in seen:
            continue
        parts = [p.strip() for p in _HINT_SPLIT_RE.split(text) if p.strip()]
        if len(parts) > 1:
            latin_parts = [p for p in parts if _SKELETON_WORD_RE.search(p)]
            en_head = (
                max(latin_parts, key=lambda p: (len(_SKELETON_WORD_RE.findall(p)), not bool(_CJK_RE.search(p))))
                if latin_parts
                else parts[0]
            )
        else:
            en_head = text
        en_head = re.sub(r"\([^)]*\)|（[^）]*）|\[[^\]]*\]|<[^>]*>|\{[^}]*\}", " ", en_head)
        en_head = _SKELETON_COMPOUND_PH_RE.sub(" ", en_head).replace("’", "'")
        units = _SKELETON_UNIT_RE.findall(en_head)
        if not units:
            continue
        missing = False
        matched_non_glue = 0
        for unit in units:
            alts = [a.lower() for a in unit.split("/") if a]
            if not alts:
                continue
            if any(len(a) < 2 or a in _SKELETON_PLACEHOLDERS for a in alts):
                continue
            unit_matched = False
            unit_non_glue = False
            for tok in alts:
                base = tok.split("'", 1)[0]
                if tok in _SKELETON_CONTRACTION_EXPANSIONS:
                    exp_toks = _SKELETON_CONTRACTION_EXPANSIONS[tok]
                    if all(
                        (e in ref_stems or any(v in ref_stems for v in _en_stem_variants(e)))
                        for e in exp_toks
                    ):
                        unit_matched = True
                        if any(e not in _HINT_GLUE_WORDS for e in exp_toks):
                            unit_non_glue = True
                        break
                    continue
                if tok in _SKELETON_DISCOURSE_MARKERS or tok == "without":
                    if tok in ref_stems or base in ref_stems:
                        unit_matched = True
                        unit_non_glue = True
                        break
                    continue
                if tok in _HINT_GLUE_WORDS:
                    unit_matched = True
                    continue
                if tok in ref_stems or any(v in ref_stems for v in _en_stem_variants(base)):
                    unit_matched = True
                    unit_non_glue = True
                    break
            if not unit_matched:
                missing = True
                break
            if unit_non_glue:
                matched_non_glue += 1
        if missing or matched_non_glue == 0:
            continue
        kept.append(text)
        seen.add(text)
        if len(kept) >= 3:
            break
    return kept


def _derive_skeleton_patterns_from_reference(
    reference_en: str,
    task_type: str = "academic_discussion",
) -> list[str]:
    ref = str(reference_en or "").strip().replace("’", "'")
    if not ref:
        return []
    low = ref.lower()
    patterns: list[str] = []
    seen_keys: set[str] = set()

    def _add(pat: str, key: str) -> None:
        if key in seen_keys or len(patterns) >= 3:
            return
        patterns.append(pat)
        seen_keys.add(key)

    m = re.search(
        r"\bi\s+am\s+writing\s+to\s+(ask|inquire|check|confirm|request|explain|inform|let\s+you\s+know|apply|follow\s+up)\b(?:\s+(whether|if))?",
        low,
    )
    if m:
        verb = re.sub(r"\s+", " ", m.group(1))
        conj = f" {m.group(2)}" if m.group(2) else ""
        _add(f"I am writing to {verb}{conj} [clause] — 礼貌说明写信目的", "writing_to")

    m = re.search(
        r"\b(could|would)\s+you\s+(?:please\s+)?(let\s+me\s+know|confirm|tell\s+me|clarify|grant|provide|send|share|check)\b(?:\s+(whether|if|when|how|what))?",
        low,
    )
    if m:
        modal = m.group(1).capitalize()
        action = re.sub(r"\s+", " ", m.group(2))
        wh = f" {m.group(3)}" if m.group(3) else ""
        _add(f"{modal} you {action}{wh} [clause] — 礼貌提出具体询问或请求", "polite_modal_ask")

    if re.search(r"\bwould\s+it\s+be\s+possible\s+to\s+[a-z]+", low):
        _add("Would it be possible to [verb] [detail] — 委婉询问是否可行", "possible_to")

    m = re.search(r"\bi\s+would\s+(?:also\s+)?(appreciate|be\s+happy|be\s+grateful|like)\s+(it\s+if|to)\b", low)
    if m:
        w_verb = re.sub(r"\s+", " ", m.group(1))
        w_tail = re.sub(r"\s+", " ", m.group(2))
        _add(f"I would {w_verb} {w_tail} [clause] — 礼貌表达感谢或期望", "would_like")

    if re.search(r"\b(?:do\s+i\s+|we\s+|i\s+)?need(?:s)?\s+to\s+[a-z]+\b.*?\bin\s+advance\b", low):
        _add("need to [verb] [object] in advance — 询问或说明是否需要提前办理", "need_in_advance")
        seen_keys.add("in_advance")
        seen_keys.add("need_to")

    if re.search(r"\bwhether\b.*?\bwhether\b", low):
        _add("whether [clause], and whether [clause] — 并列引出两个“是否”从句", "whether_pair")
        seen_keys.add("whether")
    elif re.search(r"\bwhether\b", low) and "writing_to" not in seen_keys:
        _add("whether [clause] — 引出“是否……”宾语从句（用陈述语序）", "whether")

    m = re.search(r"\b(although|though|while|whereas)\b", low)
    if m:
        _add(f"{m.group(1).capitalize()} [clause], [main clause] — 让步或对比转折骨架", "concession")

    m = re.search(r"\b(because|since)\b", low)
    if m:
        _add(f"{m.group(1)} [reason clause] — 交代原因或依据", "causal")

    if re.search(r"\bnot\s+only\b.*?\bbut\b", low):
        _add("not only [A] but (also) [B] — 递进并列强调两点", "not_only")

    m = re.search(r"\b(enable|allow|help)s?\b.*?\bto\b", low)
    if m:
        _add(f"[subject] {m.group(1)} [someone] to [verb] — 说明带来的帮助或便利", "enable_to")

    if re.search(r"\brather\s+than\b", low):
        _add("[A] rather than [B] — 表达取舍与对比", "rather_than")

    if re.search(r"\binstead\s+of\b", low):
        _add("instead of [noun/doing] — 表示替代方案", "instead_of")

    if re.search(r"\bwithout\b", low):
        _add("without [noun/doing] — 表达排除或缺乏条件", "without")

    if re.search(r"\bin\s+order\s+to\b", low):
        _add("in order to [verb] — 交代行动目的", "in_order_to")

    if re.search(r"\bso\s+that\b", low):
        _add("so that [clause] — 引出结果或目的", "so_that")

    if re.search(r"\bneed(?:s)?\s+to\s+[a-z]+\b", low):
        _add("[subject] need to [verb] [detail] — 表达必要操作或要求", "need_to")

    if re.search(r"\bduring\s+(?:the\s+)?[a-z]+\b", low):
        _add("during (the) [time/period] — 限定安排发生的时间段", "during_time")

    if re.search(r"\bin\s+advance\b", low):
        _add("[verb] [object] in advance — 表示提前完成某事", "in_advance")

    m = re.search(r"\b(until|by|prior\s+to)\s+(?:the\s+)?[a-z0-9]+", low)
    if m:
        d_prep = re.sub(r"\s+", " ", m.group(1))
        _add(f"{d_prep} [time/deadline] — 交代截止或持续时间", "deadline")

    if re.search(r"\bfor\s+[a-z]+ing\b", low):
        _add("for [doing sth] — 说明用途或原因", "for_doing")

    if len(patterns) < 2:
        clauses = [c.strip() for c in re.split(r"[,.;?!]+", ref) if len(c.split()) >= 3]
        for cl in clauses:
            if len(patterns) >= 2:
                break
            out_toks: list[str] = []
            for raw_tok in cl.split():
                clean = re.sub(r"^[^A-Za-z']+|[^A-Za-z']+$", "", raw_tok).lower()
                if not clean:
                    continue
                if clean in _FRAME_ANCHOR_WORDS or (len(clean) <= 4 and clean.isalpha()):
                    out_toks.append(clean)
                elif not out_toks or out_toks[-1] != "[detail]":
                    out_toks.append("[detail]")
            if not out_toks or not any(t != "[detail]" for t in out_toks):
                continue
            frame = " ".join(out_toks)
            frame_key = f"clause:{frame}"
            label = "礼貌邮件核心句型" if task_type == "write_email" else "参考句核心句型"
            _add(f"{frame} — {label}", frame_key)

    if not patterns:
        first_tok = (_SKELETON_WORD_RE.findall(ref) or ["[subject]"])[0]
        patterns.append(f"{first_tok} [detail] — 参考句核心结构")
    return patterns[:3]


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
        if not fb_skeletons and fb_ref:
            fb_skeletons = _derive_skeleton_patterns_from_reference(
                fb_ref,
                str(fb_copy.get("task_type") or expected_task_type or "academic_discussion"),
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
    if not skeletons and reference_en:
        skeletons = _derive_skeleton_patterns_from_reference(reference_en, task_type)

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
    expected_tags = list(dict.fromkeys(_facade_attr("_expected_reading_tags", _expected_reading_tags)(run_date)))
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
    expected_tags = list(dict.fromkeys(_facade_attr("_expected_listening_tags", _expected_listening_tags)(run_date)))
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
            "   skeleton_patterns (2-3 polite email request/reason sentence frames formatted strictly as 'English frame with [placeholder] — 中文用途说明', English frame FIRST with no Chinese prefix before ':', derived STRICTLY from structures actually used in reference_en — zero ungrounded words like 'yet' absent from reference_en),\n"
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
            "   skeleton_patterns (2-3 stance/concession/cause sentence frames formatted strictly as 'English frame with [placeholder] — 中文用途说明', English frame FIRST with no Chinese prefix before ':', derived STRICTLY from structures actually used in reference_en — zero ungrounded words like 'yet' absent from reference_en),\n"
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

