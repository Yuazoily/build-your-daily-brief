from __future__ import annotations

import hashlib
import logging
import math
import random
import re
import sys
import time
from datetime import date
from typing import Any, Sequence

from ..llm_adapter import LegacyStudyConfigShim as AppConfig
from ..llm_adapter import call_gemini_with_fallback as _llm_call_gemini_with_fallback


def _call_gemini_json(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
    raise RuntimeError("Direct _call_gemini_json is replaced by universal engine.llm.call_llm_json.")


def _facade_attr(name: str, default: Any) -> Any:
    mod = sys.modules.get("engine.study")
    return getattr(mod, name, default) if mod is not None else default


LOGGER = logging.getLogger("engine.study")


_WS_RE = re.compile(r"\s+")


_P_PREFIX_RE = re.compile(r"^(?:\[P\d+\]\s*)+")


_WORD_COUNT_RE = re.compile(r"[A-Za-z0-9]+(?:'[A-Za-z0-9]+)?")


_EN_WORD_ALNUM_RE = re.compile(r"[^a-z0-9]+")


_ALPHA4_RE = re.compile(r"[A-Za-z]{4,}")


_ASCII_WORD2_RE = re.compile(r"[A-Za-z]{2,}")


_BRACKET_TAG_RE = re.compile(r"^\s*\[([^\]]+)\]\s*(.*)$")


_STAGE_DIR_RE = re.compile(r"\[[^\]]*\]|\([^)]*\)|\*[^*]*\*")


_SPEAKER_PREFIX_RE = re.compile(
    r"^(?:Speaker\s+[AB]|[AB]|Receptionist|Student|Tutor|Lecturer|Professor|Advisor|Staff|Guide|Host|Announcer)\s*:\s*",
    re.I,
)


_REUSE_PREFIX_RE = re.compile(r"^\[复用积木\]\s*")


_BLANK_LINE_SPLIT_RE = re.compile(r"\n\s*\n+")


_SENT_SPLIT_MIXED_RE = re.compile(r"(?<=[.!?])\s+|\n+")


_LATIN_CHAR_RE = re.compile(r"[A-Za-z]")


_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


_PUNCT_WS_RE = re.compile(r"[.!?\s]+")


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
    json_caller = _facade_attr("_call_gemini_json", _call_gemini_json)
    sleep_fn = _facade_attr("time", time).sleep
    return _llm_call_gemini_with_fallback(
        config,
        api_key,
        prompt,
        temperature=temperature,
        response_schema=response_schema,
        thinking_budget=thinking_budget,
        thinking_level=thinking_level,
        timeout_seconds=timeout_seconds,
        _json_caller=json_caller,
        _sleep_fn=sleep_fn,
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
    caller = _facade_attr("_call_gemini_with_fallback", _call_gemini_with_fallback)
    try:
        return caller(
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
            return caller(
                config,
                api_key,
                prompt,
                temperature=temperature,
                response_schema=response_schema,
                thinking_budget=thinking_budget,
            )
        except TypeError:
            return caller(config, api_key, prompt)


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

