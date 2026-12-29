from __future__ import annotations

import copy
import json
import os
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Sequence

from ..llm_adapter import LegacyStudyConfigShim as AppConfig
from ..fallback_banks import (
    _ENGLISH_FALLBACK_BANK,
    _EN_EMAIL_FALLBACK,
    _EN_SENTENCE_BUILDER_FALLBACK,
    _JAPANESE_FALLBACK_BANK,
    _JP_BUILDER_FALLBACK_BY_WEEK,
    _JP_CLOZE_FALLBACK_BY_WEEK,
    _JP_N3_BUILDER_FALLBACK,
    _JP_N3_CLOZE_FALLBACK,
    _JP_N4_BUILDER_FALLBACK,
    _JP_N4_CLOZE_FALLBACK,
    _JP_N4_TRANSLATION_FALLBACK,
    _JP_QUICK_RESPONSE_FALLBACK_BY_TIER,
    _JP_READING_FALLBACK_BY_TIER,
    _JP_VOCAB_FALLBACK_BY_TIER,
    _READING_PASSAGE_ACADEMIC_FALLBACK,
    _READING_PASSAGE_DAILY_LIFE_FALLBACK,
    _SPEAKING_INTERVIEW_FALLBACK,
    _SPEAKING_REPEAT_FALLBACK_BANK,
    resolve_jp_stage,
)
from .common import (
    _facade_attr,
    LOGGER, _invoke_gemini, _pick_index, shuffle_mcq_batch_balanced,
)
from .english import (
    LISTENING_REQUIRED_TAGS, READING_REQUIRED_TAGS, READING_SLOT2_TAGS, _STAGE1_LISTENING_SCHEMA, _STAGE1_READING_SCHEMA, _STAGE2_INTERVIEW_SCHEMA, _STAGE2_WRITING_SCHEMA, _audit_quiz_tag_slots, _build_listening_quiz_schema, _build_reading_quiz_schema, _build_stage1_listening_prompt, _build_stage1_reading_prompt, _build_stage2_interview_prompt, _build_stage2_listening_quiz_prompt, _build_stage2_reading_quiz_prompt, _build_stage2_writing_prompt, _canonicalize_question_tag, _coerce_quiz_candidates, _expected_listening_tags, _expected_reading_tags, _extract_numbered_listening_script, _normalize_collocations, _normalize_en_sentence_builder, _normalize_en_translation, _normalize_reading_passage, _normalize_speaking_interview, _normalize_speaking_repeat, _normalize_toefl_listening, _reading_passage_to_cw_source, _reading_passage_to_numbered_text, build_word_completion_drill, select_en_reading_task_type, select_en_writing_task_type, select_toefl_listening_type, validate_toefl_questions,
)
from .japanese import (
    _assign_jlpt_builder_options, _balance_jp_cloze_blanks, _build_japanese_prompt, _build_japanese_vr_prompt, _coerce_jp_history, _jp_section_text_triple, _normalize_japanese_pack, _normalize_jp_quick_response, _normalize_jp_reading, _normalize_jp_vocab, _pick_deduped_jp_translations, _select_deduped_jp_phonetics, _select_deduped_jp_pool_items, select_jp_listening_mode, select_jp_reading_mode,
)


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
    jp_cooldown_words: Sequence[str] | None = None,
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
    tier_key = tier if tier in ("N5", "N4", "N3") else "N5"
    vr_tier_key = "N4" if tier in ("N4", "N3") else "N5"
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
    builder_pool = (
        _JP_N3_BUILDER_FALLBACK
        if tier == "N3"
        else (_JP_N4_BUILDER_FALLBACK if tier == "N4" else _JP_BUILDER_FALLBACK_BY_WEEK.get(week, _JP_BUILDER_FALLBACK_BY_WEEK[1]))
    )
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
    cloze_pool = (
        _JP_N3_CLOZE_FALLBACK
        if tier == "N3"
        else (_JP_N4_CLOZE_FALLBACK if tier == "N4" else _JP_CLOZE_FALLBACK_BY_WEEK.get(week, _JP_CLOZE_FALLBACK_BY_WEEK[1]))
    )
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
        _JP_VOCAB_FALLBACK_BY_TIER[vr_tier_key],
        f"{run_date}-fb-vocab",
        stage=stage,
        recent_vocab_history=recent_jp_vocab_history,
        jp_cooldown_words=jp_cooldown_words,
    )
    jp["jp_reading"] = _normalize_jp_reading(
        None,
        _JP_READING_FALLBACK_BY_TIER[vr_tier_key],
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
    retry_raw, _ = _facade_attr("_invoke_gemini", _invoke_gemini)(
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
        jp_cooldown_words=jp_cooldown_words,
    )
    from ..llm import resolve_provider_targets

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    en_enabled = bool(getattr(config, "english_enabled", True))
    jp_enabled = bool(getattr(config, "japanese_enabled", True))
    speaking_enabled = en_enabled and bool(getattr(config, "speaking_enabled", True))
    has_provider = bool(resolve_provider_targets(config.llm)) if hasattr(config, "llm") else bool(api_key or os.environ.get("DEEPSEEK_API_KEY", "").strip())
    if not config.learning_ai_enabled or not has_provider or not (en_enabled or jp_enabled):
        if not has_provider:
            LOGGER.info("No LLM API key configured for selected provider; using rotating fallback study pack.")
        return fallback

    listening = (learning_snapshot or {}).get("listening")
    reading = (learning_snapshot or {}).get("reading")
    toefl_enabled = en_enabled and bool(
        getattr(
            config,
            "learning_toefl_listening_enabled",
            getattr(config, "learning_ielts_listening_enabled", True),
        )
    )
    expected_part, _ = select_toefl_listening_type(run_date)
    expected_reading_type = select_en_reading_task_type(run_date)

    # Stage 1: Generate English Listening Script & Reading Passage concurrently (only if enabled)
    stage1_model = ""
    stage1_reading_model = ""
    toefl_listening: dict[str, Any] | None = None
    reading_passage: dict[str, Any] = fallback["reading_passage"]
    s1_rd_raw: Any = None
    if en_enabled:
        with ThreadPoolExecutor(max_workers=2) as s1_exec:
            f_s1_listen = (
                s1_exec.submit(
                    _facade_attr("_invoke_gemini", _invoke_gemini),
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
                _facade_attr("_invoke_gemini", _invoke_gemini),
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
    numbered_reading_body = _facade_attr("_reading_passage_to_numbered_text", _reading_passage_to_numbered_text)(reading_passage)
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
    expected_reading_tags = _facade_attr("_expected_reading_tags", _expected_reading_tags)(run_date)

    speaker_info = ", ".join(
        f"{s.get('id', '?')}={s.get('role', 'Speaker')} ({s.get('gender', 'unknown')})"
        for s in ((toefl_listening or {}).get("speakers") or [])
        if isinstance(s, dict)
    )
    need_listening_quiz = en_enabled and (not toefl_enabled or toefl_listening is not None)
    # Stage 2: concurrent generation strictly gated by enabled tracks & sub-modules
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
        jp_cooldown_words=jp_cooldown_words,
    )

    with ThreadPoolExecutor(max_workers=6) as executor:
        f_lq = (
            executor.submit(
                _facade_attr("_invoke_gemini", _invoke_gemini),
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
        f_rq = (
            executor.submit(
                _facade_attr("_invoke_gemini", _invoke_gemini),
                config,
                api_key,
                r_quiz_prompt,
                temperature=0.25,
                response_schema=_build_reading_quiz_schema(run_date),
                thinking_level="medium",
            )
            if en_enabled
            else None
        )
        f_wr = (
            executor.submit(
                _facade_attr("_invoke_gemini", _invoke_gemini),
                config,
                api_key,
                w_prompt,
                temperature=0.25,
                response_schema=_STAGE2_WRITING_SCHEMA,
                thinking_level="medium",
            )
            if en_enabled
            else None
        )
        f_sp = (
            executor.submit(
                _facade_attr("_invoke_gemini", _invoke_gemini),
                config,
                api_key,
                sp_prompt,
                temperature=0.45,
                response_schema=_STAGE2_INTERVIEW_SCHEMA,
                thinking_level="low",
            )
            if speaking_enabled
            else None
        )
        f_jp = (
            executor.submit(
                _facade_attr("_invoke_gemini", _invoke_gemini),
                config,
                api_key,
                jp_prompt,
                thinking_level="medium",
            )
            if jp_enabled
            else None
        )
        f_jp_vr = (
            executor.submit(
                _facade_attr("_invoke_gemini", _invoke_gemini),
                config,
                api_key,
                jp_vr_prompt,
                temperature=0.45,
                thinking_level="low",
            )
            if jp_enabled
            else None
        )
        lq_raw, lq_model = f_lq.result() if f_lq is not None else (None, "")
        rq_raw, rq_model = f_rq.result() if f_rq is not None else (None, "")
        wr_raw, wr_model = f_wr.result() if f_wr is not None else (None, "")
        sp_raw, sp_model = f_sp.result() if f_sp is not None else (None, "")
        jp_raw, jp_model = f_jp.result() if f_jp is not None else (None, "")
        try:
            jp_vr_raw, jp_vr_model = f_jp_vr.result() if f_jp_vr is not None else (None, "")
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
            expected_tags=_facade_attr("_expected_listening_tags", _expected_listening_tags)(run_date),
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
                lambda rp: _facade_attr("_invoke_gemini", _invoke_gemini)(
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
        jp_cooldown_words=jp_cooldown_words,
        repair_fn=(
            (
                lambda rp: _facade_attr("_invoke_gemini", _invoke_gemini)(
                    config,
                    api_key,
                    rp,
                    temperature=0.45,
                    thinking_level="low",
                    timeout_seconds=20,
                )
            )
            if isinstance(jp_vr_obj.get("jp_vocab"), list)
            else None
        ),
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

