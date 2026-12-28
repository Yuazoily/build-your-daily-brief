from __future__ import annotations

import json
import re
from html import escape
from typing import Any

from ..ai_study import (
    _derive_skeleton_patterns_from_reference,
    _format_hint_entry,
    _reading_passage_to_cw_source,
    build_word_completion_drill,
    fallback_study_pack,
)
from ..util import truncate
from .helpers import (
    EN_BUG_CHECKLIST,
    _BLANK_LINE_SPLIT_RE,
    _P_PREFIX_RE,
    _REUSE_PREFIX_RE,
    _blanks_html,
    _format_mmss,
    _is_youtube_url,
    _keywords_html,
    _quiz_html,
    _subtab_next_cta_html,
    _svg_icon,
    sanitize_url,
)


def _learning_item_html(
    item: dict[str, Any] | None,
    kind: str,
    allow_audio_player: bool = True,
    featured: bool = False,
    toefl_listening: dict[str, Any] | None = None,
    extensive_card: bool = False,
    *,
    ielts_listening: dict[str, Any] | None = None,
) -> str:
    listening_script = toefl_listening if toefl_listening is not None else ielts_listening
    if not item:
        return '<p class="empty">No content today.</p>'
    title = escape(str(item.get("title", "")))
    source = escape(str(item.get("source", "")))
    level = escape(str(item.get("level", "B1-B2")))
    raw_url = sanitize_url(item.get("url", ""))
    lower_url = raw_url.lower()
    url = escape(raw_url, quote=True)
    summary_cn = escape(str(item.get("summary_cn", "")))
    summary_en = escape(str(item.get("summary_en", "")))
    duration = escape(str(item.get("duration", "")).strip())
    meta = " · ".join(value for value in (source, level, duration) if value)

    is_youtube = _is_youtube_url(raw_url)
    is_video = str(item.get("media_type", "")).lower() == "video" or is_youtube
    has_captions = bool(item.get("captions", is_youtube))
    proxy_required = bool(item.get("proxy_required", is_youtube))
    is_bne = "breakingnewsenglish.com" in lower_url
    is_synthetic_toefl = bool(
        item.get("is_synthetic_toefl") or item.get("is_synthetic_ielts")
    )
    scenario_cn = str(
        item.get("scenario_cn")
        or (listening_script or {}).get("scenario_cn")
        or ""
    ).strip()
    toefl_lines = [
        l
        for l in ((listening_script or {}).get("lines") or [])
        if isinstance(l, dict)
        and l.get("start_sec") is not None
        and l.get("end_sec") is not None
    ]

    audio_html = ""
    local_audio = sanitize_url(item.get("local_audio_path", ""), allow_blob=True)
    remote_audio = sanitize_url(item.get("audio_url", ""), allow_blob=True)

    badges: list[tuple[str, str]] = []
    if kind == "listening" and allow_audio_player:
        if not (is_synthetic_toefl or toefl_lines) and is_bne:
            badges.append(("含完整分级逐字稿 + 多语速", "ok"))
            if local_audio:
                badges.append(("直连可播", "ok"))
    elif kind == "listening" and not allow_audio_player:
        if is_video:
            badges.append(
                ("原视频 · 带 CC 英文字幕" if has_captions else "原视频", "ok")
            )
            if proxy_required:
                badges.append(("需代理打开", "warn"))
        else:
            badges.append(("播客外链", ""))
    elif kind == "reading" and not extensive_card:
        if not str(item.get("full_text", "")).strip():
            badges.append(("导读摘要模式", ""))

    badges_html = (
        '<div class="media-badges">'
        + "".join(
            f'<span class="media-badge{" " + cls if cls else ""}">{escape(label)}</span>'
            for label, cls in badges
        )
        + "</div>"
        if badges
        else ""
    )

    if kind == "listening" and allow_audio_player:
        if local_audio:
            audio_src = escape(local_audio, quote=True)
            audio_html = (
                f'<div class="audio-shell">'
                f'<audio class="audio-player" id="primary-listening-audio" controls preload="none" '
                f'playsinline src="{audio_src}"></audio>'
                f"</div>"
            )
        elif remote_audio and item.get("audio_playable", True):
            audio_src = escape(remote_audio, quote=True)
            audio_html = (
                f'<div class="audio-shell">'
                f'<audio class="audio-player" id="primary-listening-audio" controls preload="none" '
                f'playsinline src="{audio_src}"></audio>'
                f"</div>"
            )
        elif remote_audio:
            audio_html = (
                '<div class="audio-fallback">'
                "当前音频不可直接播放，可点击下方按钮打开原网页播放器。"
                "</div>"
            )

    cn_label = "展开中文摘要（盲听/精读后自检）" if kind == "listening" else "展开中文译文（先读英文再核对）"

    if kind == "listening" and not allow_audio_player:
        if is_video:
            primary_href = url
            primary_label = "打开原视频 (开启 CC 字幕) ↗" if has_captions else "打开原视频 ↗"
            secondary_btn = ""
        else:
            primary_href = url
            primary_label = "去原站收听 ↗"
            secondary_btn = ""
    elif kind == "listening" and allow_audio_player and is_bne:
        primary_href = url
        primary_label = "逐字稿 / 多语速精听原页 ↗"
        secondary_btn = ""
    else:
        primary_href = url
        primary_label = "Open source page"
        secondary_btn = ""

    if kind == "listening" and allow_audio_player:
        if toefl_lines:
            speakers = (listening_script or {}).get("speakers") or []
            is_dialogue = len(speakers) > 1
            role_by_id = {
                str(sp.get("id", "")): str(sp.get("role", sp.get("id", "")))
                for sp in speakers
                if isinstance(sp, dict)
            }
            line_rows: list[str] = []
            for idx, line in enumerate(toefl_lines):
                start_sec = float(line.get("start_sec", 0.0))
                end_sec = float(line.get("end_sec", start_sec))
                spk_id = str(line.get("speaker", "A")).strip()
                spk_label = role_by_id.get(spk_id, spk_id)
                spk_badge = (
                    f'<span class="toefl-spk">{escape(spk_label)}</span> '
                    if is_dialogue
                    else ""
                )
                line_rows.append(
                    f'<div class="toefl-line" data-line-idx="{idx}" '
                    f'data-start="{start_sec:.2f}" data-end="{end_sec:.2f}" '
                    f'role="button" tabindex="0">'
                    f'<span class="toefl-time">[{_format_mmss(start_sec)}]</span>'
                    f'<div class="toefl-line-body">{spk_badge}'
                    f'<span class="toefl-line-text">{escape(str(line.get("text", "")))}</span>'
                    f"</div>"
                    f'<button type="button" class="toefl-repeat-btn" '
                    f'data-repeat-idx="{idx}" data-start="{start_sec:.2f}" '
                    f'data-end="{end_sec:.2f}">复读本句</button>'
                    f"</div>"
                )
            transcript_block = (
                '<section class="learning-block">'
                '<h4>交互式逐句逐字稿（点击任意句跳转播放 · 点击「复读本句」精听单句）</h4>'
                f'<div class="toefl-transcript-list" id="toefl-transcript-list">{"".join(line_rows)}</div>'
                "</section>"
            )
        else:
            raw_transcript = str(item.get("transcript", "")).strip()
            transcript_paras = "".join(
                f"<p>{escape(para)}</p>"
                for para in raw_transcript.split("\n\n")
                if para.strip()
            )
            transcript_block = (
                f'<section class="learning-block"><h4>原文逐字稿 (Transcript)</h4>'
                f'<div class="transcript-text">{transcript_paras}</div></section>'
                if transcript_paras
                else ""
            )

        raw_part = str(
            item.get("toefl_part")
            or item.get("ielts_part")
            or (listening_script or {}).get("part_label")
            or ""
        ).strip()
        clean_part = re.sub(r"^2026\s+TOEFL\s*·\s*", "", raw_part, flags=re.IGNORECASE).strip()
        raw_source = str(item.get("source", "")).strip()
        if is_synthetic_toefl or toefl_lines or raw_source == "TOEFL Studio (Pure Voice)":
            stage_meta = " · ".join(v for v in (escape(clean_part or "托福精听"), duration) if v)
        else:
            clean_source = raw_source.replace("TOEFL Studio (Pure Voice)", "").replace("TOEFL 100+", "").strip()
            stage_meta = " · ".join(v for v in (escape(clean_source), duration) if v)
        scenario_block = (
            f'<section class="learning-block"><h4>场景背景</h4><p>{escape(scenario_cn)}</p></section>'
            if scenario_cn
            else ""
        )
        action_row_html = (
            f'<div class="action-row">'
            f'<a class="stage-primary-link" href="{primary_href}" target="_blank" rel="noopener noreferrer">{primary_label}</a>'
            f"{secondary_btn}</div>"
            if raw_url
            else ""
        )
        return f"""
        <article class="learning-sheet listening-featured">
          <div class="audio-stage">
            <div class="stage-meta-row">
              <span class="stage-pill">{_svg_icon("speaker", 14)}<span>{stage_meta}</span></span>
            </div>
            <h3>{title}</h3>
            {audio_html}
            {badges_html}
            {action_row_html}
          </div>
          <div class="sheet-prose">
            <details class="reveal-box blind-check-box">
              <summary>盲听完成后展开：场景背景 / 原文逐字稿 / 中文核对</summary>
              {scenario_block}
              {transcript_block}
              <section class="learning-block">
                <h4>English lead</h4>
                <p>{summary_en or 'N/A'}</p>
              </section>
              <section class="learning-block">
                <h4>中文摘要</h4>
                <p>{summary_cn or 'N/A'}</p>
              </section>
              <section class="learning-block" style="border-bottom:0;">
                <h4>Key terms</h4>
                {_keywords_html(item) or '<p>N/A</p>'}
              </section>
            </details>
          </div>
        </article>
        """

    if kind == "listening" and not allow_audio_player:
        lead_text = truncate(summary_en or "", 150)
        card_cls = "ext-card ext-featured" if featured else "ext-card"
        kind_tag = (
            f'<span class="ext-kind-tag">{_svg_icon("play", 14)}<span>CC 视频</span></span>'
            if is_video
            else f'<span class="ext-kind-tag">{_svg_icon("book", 14)}<span>图文/文字稿</span></span>'
        )
        return f"""
        <article class="{card_cls}">
          <div class="ext-card-top">
            <span class="meta-line">{escape(meta)}</span>
            {kind_tag}
          </div>
          <h3>{title}</h3>
          {badges_html}
          <p class="ext-lead">{lead_text or 'N/A'}</p>
          <details class="reveal-box">
            <summary>{cn_label}</summary>
            <p>{summary_cn or 'N/A'}</p>
          </details>
          <div class="action-row">
            <a class="primary-link" href="{primary_href}" target="_blank" rel="noopener noreferrer">{primary_label}</a>
            {secondary_btn}
          </div>
        </article>
        """

    if kind == "reading" and extensive_card:
        lead_text = truncate(summary_en or "", 150)
        return f"""
        <article class="ext-card">
          <div class="ext-card-top">
            <span class="meta-line">{escape(meta)}</span>
            <span class="ext-kind-tag">{_svg_icon("book", 14)}<span>扩展泛读</span></span>
          </div>
          <h3>{title}</h3>
          <p class="ext-lead">{lead_text or 'N/A'}</p>
          <details class="reveal-box">
            <summary>{cn_label}</summary>
            <p>{summary_cn or 'N/A'}</p>
          </details>
          <div class="action-row">
            <a class="primary-link" href="{primary_href}" target="_blank" rel="noopener noreferrer">去原文阅读 ↗</a>
          </div>
        </article>
        """

    full_text = str(item.get("full_text", "")).strip()
    full_text_block = ""
    if kind == "reading" and full_text:
        norm_full = full_text.replace("\r\n", "\n").replace("\r", "\n").strip()
        paras = [p.strip() for p in _BLANK_LINE_SPLIT_RE.split(norm_full) if p.strip()]
        word_cnt = len(norm_full.split())
        paras_html = "".join(
            f'<p id="reading-para-{idx}" data-para-index="{idx}">'
            f'<span class="para-num">P{idx}</span> '
            f'{escape(_P_PREFIX_RE.sub("", p))}</p>'
            for idx, p in enumerate(paras, start=1)
        )
        full_text_block = f"""
        <section class="reading-article-box">
          <div class="reading-article-meta">今日主精读英文正文 · 约 {word_cnt} 词</div>
          <div class="reading-fulltext">{paras_html}</div>
        </section>
        """
    lead_section = (
        ""
        if full_text_block
        else f"""
      <section class="learning-block">
        <h4>English lead</h4>
        <p>{summary_en or 'N/A'}</p>
      </section>
        """
    )

    return f"""
    <article class="learning-sheet reading-sheet">
      <header class="sheet-head">
        <h3>{title}</h3>
        <p class="meta-line">{escape(meta)}</p>
        {badges_html}
      </header>
      {full_text_block}
      {lead_section}
      <details class="reveal-box">
        <summary>{cn_label}</summary>
        <p>{summary_cn or 'N/A'}</p>
      </details>
      <section class="learning-block">
        <h4>Key terms</h4>
        {_keywords_html(item) or '<p>N/A</p>'}
      </section>
      <div class="action-row">
        <a class="primary-link" href="{primary_href}" target="_blank" rel="noopener noreferrer">{primary_label}</a>
        {secondary_btn}
      </div>
    </article>
    """


def _en_sentence_builder_html(items: list[dict[str, Any]]) -> str:
    if not items:
        return ""
    cards: list[str] = []
    for idx, item in enumerate(items[:5]):
        chunks = [str(c).strip() for c in (item.get("chunks") or []) if str(c).strip()]
        answer = str(item.get("answer", "")).strip()
        if not chunks or not answer:
            continue
        context_en = str(item.get("context_en") or item.get("prompt_en") or "").strip()
        fixed_prefix = str(item.get("fixed_prefix", "")).strip()
        fixed_suffix = str(item.get("fixed_suffix", "")).strip()
        punctuation = str(item.get("punctuation", ".")).strip() or ("?" if answer.endswith("?") else ".")
        distractor = str(item.get("distractor", "")).strip()
        accepted_orders = [
            str(x).strip()
            for x in (item.get("accepted_orders") or [])
            if str(x).strip()
        ]
        accepted_attr = (
            f'\n                 data-en-accepted="{escape(json.dumps(accepted_orders, ensure_ascii=False), quote=True)}"'
            if accepted_orders
            else ""
        )
        chunks_json = escape(json.dumps(chunks, ensure_ascii=False), quote=True)
        pool_btns = "".join(
            f'<button class="builder-chip" type="button" data-en-chunk-idx="{i}">{escape(c)}</button>'
            for i, c in enumerate(chunks)
        )
        prefix_html = (
            f'<span class="builder-fixed builder-fixed-prefix">{escape(fixed_prefix)}</span>'
            if fixed_prefix
            else ""
        )
        suffix_text = fixed_suffix if fixed_suffix else punctuation
        suffix_html = f'<span class="builder-fixed builder-fixed-suffix">{escape(suffix_text)}</span>'
        distractor_tip = (
            '<p class="builder-distractor-tip">提示：词块含 1 个多余干扰词，请勿选入。</p>'
            if distractor
            else ""
        )
        distractor_fb = (
            f'<p class="builder-distractor-note">多余干扰词：<code>{escape(distractor)}</code></p>'
            if distractor
            else ""
        )
        cards.append(
            f"""
            <div class="builder-card en-builder-card"
                 data-en-builder-card="{idx}"
                 data-en-chunks="{chunks_json}"
                 data-en-prefix="{escape(fixed_prefix, quote=True)}"
                 data-en-suffix="{escape(fixed_suffix, quote=True)}"
                 data-en-punct="{escape(punctuation, quote=True)}"
                 data-en-distractor="{escape(distractor, quote=True)}"
                 data-en-answer="{escape(answer, quote=True)}"{accepted_attr}>
              <div class="sub-card-head">
                <span class="badge-tag">连词成句第 {idx + 1} 题</span>
                <button class="tool-toggle" type="button" data-en-builder-reset="{idx}">清空重置</button>
              </div>
              <p class="prompt-cn en-builder-context" style="margin:8px 0 8px;font-size:14.5px;">{escape(context_en)}</p>
              {distractor_tip}
              <div class="en-builder-frame">
                {prefix_html}
                <div class="builder-slots" data-en-builder-slots="{idx}" aria-live="polite">
                  <span class="builder-placeholder">点击下方英文词块按自然语序拼出句子...</span>
                </div>
                {suffix_html}
              </div>
              <div class="builder-pool" data-en-builder-pool="{idx}">{pool_btns}</div>
              <div class="action-row">
                <button class="copy-btn" type="button" data-en-builder-check="{idx}">核对句子</button>
              </div>
              <p class="muted-note builder-warn" data-en-builder-warn="{idx}" role="status" hidden></p>
              <div class="quiz-feedback" data-en-builder-feedback="{idx}" hidden>
                <strong class="quiz-verdict"></strong>
                <p>参考句：<strong>{escape(answer)}</strong></p>
                {distractor_fb}
                <p class="muted-note">{escape(str(item.get('explanation_cn', '')))}</p>
              </div>
            </div>
            """
        )
    if not cards:
        return ""
    return f"""
    <section class="section-band en-builder-band" id="en-sentence-builder-section">
      <div class="section-heading">
        <div>
          <h2>Build a Sentence（连词成句 {len(cards)} 题）</h2>
          <p class="scene-sub">根据固定首尾词与标点，点击下方词块按自然语序拼出完整句子。</p>
        </div>
        <span class="quiz-score" id="en-builder-score">0 / {len(cards)}</span>
      </div>
      {"".join(cards)}
    </section>
    """


def _listen_and_repeat_html(
    toefl_listening: dict[str, Any] | None,
    speaking_repeat: list[dict[str, Any]] | None = None,
) -> str:
    selected: list[dict[str, Any]] = []
    if isinstance(speaking_repeat, list) and speaking_repeat:
        for orig_idx, entry in enumerate(speaking_repeat):
            if isinstance(entry, dict):
                text = str(entry.get("text", "")).strip()
                audio_path = sanitize_url(entry.get("audio_path", ""), allow_blob=True)
            else:
                text = str(entry or "").strip()
                audio_path = ""
            if not text:
                continue
            selected.append({
                "text": text,
                "wc": len(text.split()),
                "orig_idx": orig_idx,
                "audio_path": audio_path,
                "start_sec": None,
                "end_sec": None,
            })
        selected.sort(key=lambda item: (item["wc"], item["orig_idx"]))
        selected = selected[:7]
    elif isinstance(toefl_listening, dict):
        raw_lines = toefl_listening.get("lines") or []
        preferred: list[dict[str, Any]] = []
        relaxed: list[dict[str, Any]] = []
        for orig_idx, line in enumerate(raw_lines):
            if not isinstance(line, dict):
                continue
            text = str(line.get("text", "")).strip()
            if not text:
                continue
            wc = len(text.split())
            start = line.get("start_sec")
            end = line.get("end_sec")
            try:
                has_ts = start is not None and end is not None and float(end) > float(start) >= 0.0
            except (TypeError, ValueError):
                has_ts = False
            if not has_ts:
                continue
            entry = {
                "text": text,
                "wc": wc,
                "orig_idx": orig_idx,
                "audio_path": "",
                "start_sec": float(start),
                "end_sec": float(end),
            }
            if 6 <= wc <= 20:
                preferred.append(entry)
            elif 4 <= wc <= 24:
                relaxed.append(entry)
        selected = (preferred + relaxed)[:7]
        selected.sort(key=lambda item: (item["wc"], item["orig_idx"]))
    if not selected:
        return """
        <details class="en-repeat-drawer" id="en-repeat-drawer">
          <summary>Listen &amp; Repeat 听后复述训练</summary>
          <p class="muted-note" style="margin-top:8px;">当前未加载跟读句库，可在刷新后使用独立日常递进句练习。</p>
        </details>
        """
    items_html: list[str] = []
    for idx, item in enumerate(selected):
        if item["start_sec"] is not None and item["end_sec"] is not None:
            rs = item["start_sec"]
            re_sec = item["end_sec"]
            play_btn_html = (
                f'<button type="button" class="tool-toggle quiz-replay-btn en-repeat-play-btn" '
                f'data-repeat-idx="{idx}" data-replay-start="{rs:.2f}" data-replay-end="{re_sec:.2f}">播这一句</button>'
            )
        else:
            play_btn_html = (
                f'<button type="button" class="tool-toggle en-repeat-play-btn en-repeat-standalone-btn" '
                f'data-repeat-idx="{idx}" '
                f'data-repeat-audio-src="{escape(item["audio_path"], quote=True)}" '
                f'data-repeat-tts="{escape(item["text"], quote=True)}">播这一句</button>'
            )
        items_html.append(
            f"""
            <div class="en-repeat-item" data-repeat-idx="{idx}" data-repeat-wc="{item['wc']}">
              <div class="en-repeat-head">
                <span class="badge-tag">复述第 {idx + 1} 句 · {item['wc']} 词</span>
                <div class="action-row" style="margin:0;">
                  {play_btn_html}
                  <button type="button" class="tool-toggle en-repeat-text-toggle" data-repeat-toggle="{idx}">显示原文</button>
                  <span class="en-repeat-rec-wrap" hidden>
                    <button type="button" class="tool-toggle en-repeat-rec-btn" data-repeat-rec="{idx}">录音回听</button>
                  </span>
                  <button type="button" class="tool-toggle pron-eval-btn" data-pron-mode="scripted" data-pron-idx="{idx}" data-pron-ref="{escape(item['text'], quote=True)}" hidden>AI 评测</button>
                </div>
              </div>
              <div class="en-repeat-timer" data-repeat-timer="{idx}" hidden>
                <div class="en-repeat-timer-head">
                  <span>10 秒复述倒计时（播完即开录/口述）</span>
                  <strong data-repeat-sec="{idx}">10.0s</strong>
                </div>
                <div class="en-repeat-timer-track"><div class="en-repeat-timer-fill" data-repeat-fill="{idx}" style="width:100%"></div></div>
              </div>
              <p class="en-repeat-text" data-repeat-text="{idx}" hidden>{escape(item['text'])}</p>
              <audio class="en-repeat-playback" data-repeat-playback="{idx}" controls hidden></audio>
              <div class="pron-transcript-editor" data-pron-tx-wrap="scripted-{idx}" hidden>
                <label class="muted-note">语音转写校正（国内节点可手动微调或补填后点评分）：</label>
                <div class="blank-row" style="margin-top:4px;">
                  <input type="text" class="blank-input" data-pron-tx-input="scripted-{idx}" placeholder="自动捕获或输入你刚才说出的英文...">
                  <button type="button" class="tool-toggle pron-tx-eval-btn" data-pron-mode="scripted" data-pron-idx="{idx}" data-pron-ref="{escape(item['text'], quote=True)}">按转写评分</button>
                </div>
              </div>
              <div class="pron-panel" data-pron-result="scripted-{idx}" hidden></div>
            </div>
            """
        )
    sub_desc = "按词数由短到长递进，点击「播这一句」播完后自动启动 10 秒复述倒计时。"
    return f"""
    <details class="en-repeat-drawer" id="en-repeat-drawer">
      <summary>Listen &amp; Repeat 听后复述训练（{len(selected)} 句由短到长 · 10 秒倒计时）</summary>
      <div class="pron-drawer-bar">
        <p class="muted-note" style="margin:0;">{sub_desc}</p>
        <label class="pron-auto-toggle"><input type="checkbox" id="pron-auto-eval-toggle"> <span>录完自动评测</span></label>
      </div>
      <div class="en-repeat-list">{"".join(items_html)}</div>
    </details>
    """


def _speaking_interview_html(speaking_interview: dict[str, Any] | None) -> str:
    if not isinstance(speaking_interview, dict):
        return ""
    questions = [
        q for q in (speaking_interview.get("questions") or [])
        if isinstance(q, dict) and str(q.get("question_en", "")).strip()
    ]
    if not questions:
        return ""
    topic_en = str(speaking_interview.get("topic_en", "Campus & Study Interview")).strip()
    topic_cn = str(speaking_interview.get("topic_cn", "托福口语模拟面试")).strip()
    cards: list[str] = []
    for idx, q in enumerate(questions[:4]):
        qid = int(q.get("id", idx + 1) or (idx + 1))
        q_en = str(q.get("question_en", "")).strip()
        intent_cn = str(q.get("intent_cn", "")).strip() or "清晰回答核心要点"
        audio_path = str(q.get("audio_path", "")).strip()
        pts_html = "".join(
            f"<li>{escape(str(pt))}</li>"
            for pt in (q.get("sample_points_cn") or [])
            if str(pt).strip()
        )
        cards.append(
            f"""
            <div class="en-interview-item" data-interview-idx="{idx}">
              <div class="en-repeat-head">
                <span class="badge-tag">面试第 {qid} 题 · 45 秒</span>
                <div class="action-row" style="margin:0;">
                  <button type="button" class="copy-btn en-interview-play-btn"
                          data-interview-play="{idx}"
                          data-audio-src="{escape(audio_path, quote=True)}"
                          data-question-en="{escape(q_en, quote=True)}">听面试官提问</button>
                  <button type="button" class="tool-toggle en-interview-q-toggle" data-interview-q-toggle="{idx}">显示题干</button>
                  <button type="button" class="tool-toggle en-interview-stop-btn" data-interview-stop="{idx}" hidden>提前结束</button>
                  <button type="button" class="tool-toggle pron-eval-btn" data-pron-mode="interview" data-pron-idx="{idx}" data-pron-question="{escape(q_en, quote=True)}" hidden>AI 口语批改</button>
                </div>
              </div>
              <p class="en-interview-q" data-interview-q="{idx}" hidden>{escape(q_en)}</p>
              <div class="en-repeat-timer" data-interview-timer="{idx}" hidden>
                <div class="en-repeat-timer-head">
                  <span>0 秒准备 · 45 秒即兴作答倒计时</span>
                  <strong data-interview-sec="{idx}">45.0s</strong>
                </div>
                <div class="en-repeat-timer-track"><div class="en-repeat-timer-fill" data-interview-fill="{idx}" style="width:100%"></div></div>
              </div>
              <audio class="en-repeat-playback" data-interview-playback="{idx}" controls hidden></audio>
              <div class="pron-transcript-editor" data-pron-tx-wrap="interview-{idx}" hidden>
                <label class="muted-note">回答转写文本（浏览器自动识别，可修正后点评分）：</label>
                <div class="blank-row" style="margin-top:4px;">
                  <input type="text" class="blank-input" data-pron-tx-input="interview-{idx}" placeholder="自动捕获或输入你刚才的英文回答...">
                  <button type="button" class="tool-toggle pron-tx-eval-btn" data-pron-mode="interview" data-pron-idx="{idx}" data-pron-question="{escape(q_en, quote=True)}">按转写评分</button>
                </div>
              </div>
              <div class="pron-panel" data-pron-result="interview-{idx}" hidden></div>
              <details class="reveal-box" style="margin-top:8px;">
                <summary>查看高分切入点（{escape(intent_cn)}）</summary>
                <ul class="detail-list">{pts_html}</ul>
              </details>
            </div>
            """
        )
    # Note: Browser local MediaRecorder playback; future extension point for /api/pronunciation Azure AI Speech Pronunciation Assessment.
    return f"""
    <details class="en-interview-drawer" id="en-interview-drawer">
      <summary>Take an Interview 模拟面试（4 题 × 45 秒）</summary>
      <p class="muted-note" style="margin:8px 0 10px;">
        <strong>{escape(topic_en)}</strong>（{escape(topic_cn)}）· 点击「听面试官提问」盲听问题，播完 0 秒准备立即开始 45 秒口述作答。
      </p>
      <div class="en-interview-list">{"".join(cards)}</div>
    </details>
    """


def _reading_passage_html(reading_passage: dict[str, Any] | None) -> str:
    if not isinstance(reading_passage, dict):
        return ""
    task_type = str(reading_passage.get("task_type", "academic_passage")).strip()
    title = str(reading_passage.get("title", "2026 TOEFL Reading")).strip()
    topic_cn = str(reading_passage.get("topic_cn", "")).strip()
    if task_type == "daily_life":
        texts = [t for t in (reading_passage.get("texts") or []) if isinstance(t, dict) and str(t.get("body", "")).strip()]
        cards: list[str] = []
        for idx, t in enumerate(texts[:2], start=1):
            kind_lbl = str(t.get("kind_label", "日常阅读")).strip()
            t_title = str(t.get("title", f"Text {idx}")).strip()
            meta = str(t.get("meta", "")).strip()
            body = str(t.get("body", "")).strip()
            wc = len(body.split())
            meta_html = f'<p class="meta-line" style="margin:0 0 8px;">{escape(meta)}</p>' if meta else ""
            cards.append(
                f"""
                <article class="daily-text-card" id="reading-para-{idx}" data-para-index="{idx}">
                  <div class="daily-text-head">
                    <span class="para-num">P{idx}</span>
                    <span class="writing-type-pill" style="margin-bottom:0;">{escape(kind_lbl)}</span>
                    <span class="muted-note">{wc} 词</span>
                  </div>
                  <h3>{escape(t_title)}</h3>
                  {meta_html}
                  <p class="daily-text-body">{escape(body)}</p>
                </article>
                """
            )
        return f"""
        <section class="reading-passage-box" id="reading-passage-box" data-reading-task="daily_life">
          <div class="reading-article-meta">Read in Daily Life（日常实用阅读）{f' · {escape(topic_cn)}' if topic_cn else ''}</div>
          <div class="daily-text-grid">{"".join(cards)}</div>
        </section>
        """

    paras = [
        _P_PREFIX_RE.sub("", str(p)).strip()
        for p in (reading_passage.get("paragraphs") or [])
        if str(p).strip()
    ]
    total_words = sum(len(p.split()) for p in paras)
    paras_html = "".join(
        f'<p id="reading-para-{idx}" data-para-index="{idx}"><span class="para-num">P{idx}</span> {escape(p)}</p>'
        for idx, p in enumerate(paras, start=1)
    )
    return f"""
    <section class="reading-passage-box" id="reading-passage-box" data-reading-task="academic_passage">
      <div class="reading-article-meta">Read an Academic Passage · 约 {total_words} 词{f' · {escape(topic_cn)}' if topic_cn else ''}</div>
      <h3 class="reading-passage-title">{escape(title)}</h3>
      <div class="reading-fulltext">{paras_html}</div>
    </section>
    """


def _word_completion_html(drill: dict[str, Any]) -> str:
    segments = drill.get("segments") or []
    total = int(drill.get("total_blanks", 0) or 0)
    if not segments or total <= 0:
        return ""
    tokens_html: list[str] = []
    for seg in segments:
        if not isinstance(seg, dict):
            continue
        if seg.get("type") == "blank":
            bid = int(seg.get("id", 0))
            prefix = str(seg.get("prefix", ""))
            answer = str(seg.get("answer", ""))
            full_word = str(seg.get("full_word", prefix + answer))
            length = max(2, int(seg.get("length", len(answer) or 3)))
            tokens_html.append(
                f'<span class="cw-token">'
                f'<span class="cw-prefix">{escape(prefix)}</span>'
                f'<input class="cw-input" data-cw-idx="{bid}" '
                f'data-answer="{escape(answer, quote=True)}" '
                f'data-full-word="{escape(full_word, quote=True)}" '
                f'maxlength="{length + 2}" size="{length + 1}" '
                f'autocomplete="off" spellcheck="false" '
                f'aria-label="补全单词 {escape(prefix, quote=True)}..."> '
                f'<span class="cw-reveal" data-cw-reveal="{bid}" hidden></span>'
                f"</span>"
            )
        else:
            tokens_html.append(escape(str(seg.get("text", ""))))
    instruction = str(
        drill.get("instruction_cn")
        or f"保留首句语境线索，补全下文 {total} 处单词后半部分。"
    )
    return f"""
    <div class="quiz-block cw-card" id="reading-word-completion">
      <div class="quiz-header">
        <div>
          <h3>Complete the Words（补全单词）</h3>
          <p class="scene-sub">{escape(instruction)}</p>
        </div>
        <span class="quiz-score" id="cw-score-badge">0 / {total}</span>
      </div>
      <div class="exam-timer-bar" id="cw-timer-bar" hidden>
        <span>模考限时（Complete the Words）：<strong id="cw-timer-display" class="data-number">02:00</strong></span>
        <div class="action-row" style="margin:0;">
          <button type="button" class="tool-toggle" id="cw-timer-start">开始计时</button>
          <button type="button" class="tool-toggle" id="cw-timer-reset">重置</button>
        </div>
      </div>
      <div class="cw-passage">{"".join(tokens_html)}</div>
      <div class="action-row">
        <button class="copy-btn" type="button" id="cw-check-btn">核对拼写</button>
        <button class="tool-toggle" type="button" id="cw-clear-btn">清空重练</button>
      </div>
    </div>
    """


def _render_chunk_cards(items: list[dict[str, Any]], head_key: str) -> str:
    return "".join(
        f"""
        <div class="chunk-card">
          <strong>{escape(str(item.get(head_key, '')))}</strong>
          <span>{escape(str(item.get('meaning_cn', '')))}</span>
          <small>{escape(str(item.get('example', '')))}</small>
        </div>
        """
        for item in items
    )


def _english_panel_html(
    learning_snapshot: dict[str, Any] | None,
    study_pack: dict[str, Any],
    *,
    external_tasks: dict[str, Any] | None = None,
) -> str:
    listening_options = list(
        (learning_snapshot or {}).get("listening_options") or []
    )
    reading_options = list(
        (learning_snapshot or {}).get("reading_options") or []
    )
    if not listening_options and (learning_snapshot or {}).get("listening"):
        listening_options = [(learning_snapshot or {})["listening"]]
    if not reading_options and (learning_snapshot or {}).get("reading"):
        reading_options = [(learning_snapshot or {})["reading"]]

    primary_listening = listening_options[0] if listening_options else None
    extensive_listening = listening_options[1:] if len(listening_options) > 1 else []
    if extensive_listening:
        featured_idx = next(
            (
                i
                for i, item in enumerate(extensive_listening)
                if str(item.get("media_type", "")).lower() != "video"
                and not _is_youtube_url(str(item.get("url", "")))
            ),
            0,
        )
        featured_item = extensive_listening[featured_idx]
        grid_items = [
            item for i, item in enumerate(extensive_listening) if i != featured_idx
        ]
        featured_html = _learning_item_html(
            featured_item, "listening", allow_audio_player=False, featured=True
        )
        grid_html = (
            '<div class="ext-grid">'
            + "".join(
                _learning_item_html(
                    item, "listening", allow_audio_player=False, featured=False
                )
                for item in grid_items
            )
            + "</div>"
            if grid_items
            else ""
        )
        extensive_cards = featured_html + grid_html
    else:
        extensive_cards = '<p class="empty">今日暂无额外泛听外链。</p>'

    run_date_str = str(study_pack.get("date", "")).strip()
    fallback_pack: dict[str, Any] | None = None

    def _get_fallback_pack() -> dict[str, Any]:
        nonlocal fallback_pack
        if fallback_pack is None:
            fallback_pack = fallback_study_pack(run_date_str)
        return fallback_pack

    reading_passage_obj = study_pack.get("reading_passage")
    if not isinstance(reading_passage_obj, dict) or not (
        reading_passage_obj.get("paragraphs") or reading_passage_obj.get("texts")
    ):
        reading_passage_obj = _get_fallback_pack().get("reading_passage")
    cw_source = _reading_passage_to_cw_source(reading_passage_obj)
    word_completion = study_pack.get("reading_word_completion") or build_word_completion_drill(
        "",
        run_date_str,
        reading_text=cw_source,
    )
    extensive_reading = reading_options
    reading_quiz_items = study_pack.get("reading_quiz") or []
    speaking_interview_obj = study_pack.get("speaking_interview")
    if not isinstance(speaking_interview_obj, dict) or not (speaking_interview_obj.get("questions") or []):
        speaking_interview_obj = _get_fallback_pack().get("speaking_interview")
    extensive_reading_cards = (
        '<div class="ext-grid">'
        + "".join(
            _learning_item_html(
                item, "reading", allow_audio_player=False, extensive_card=True
            )
            for item in extensive_reading
        )
        + "</div>"
        if extensive_reading
        else '<p class="empty">今日暂无额外扩展泛读。</p>'
    )

    collocations = _render_chunk_cards(study_pack.get("listening_collocations") or [], "chunk")
    writing_blocks = _render_chunk_cards(study_pack.get("writing_blocks") or [], "pattern")

    en_trans = study_pack.get("en_translation") or {}
    task_type = str(en_trans.get("task_type", "academic_discussion")).strip() or "academic_discussion"
    en_builder_items = study_pack.get("en_sentence_builder") or []
    toefl_listening_obj = study_pack.get("toefl_listening") or study_pack.get("ielts_listening")
    en_hints_raw = en_trans.get("vocab_hints") or en_trans.get("hints") or []
    en_hints_fmt = [txt for h in en_hints_raw if (txt := _format_hint_entry(h))]
    en_hints = "".join(f'<span class="chip">{escape(h)}</span>' for h in en_hints_fmt)
    en_bugs = "".join(
        f"""
        <label class="bug-check-item">
          <input type="checkbox" class="bug-check" data-bug-key="{escape(k, quote=True)}">
          <span>{escape(lbl)}</span>
        </label>
        """
        for k, lbl in EN_BUG_CHECKLIST
    )
    en_skeleton_raw = [
        _REUSE_PREFIX_RE.sub("", str(b)).strip()
        for b in (en_trans.get("skeleton_patterns") or en_trans.get("lego_blocks") or [])
        if _REUSE_PREFIX_RE.sub("", str(b)).strip()
    ]
    if not en_skeleton_raw and str(en_trans.get("reference_en", "")).strip():
        en_skeleton_raw = _derive_skeleton_patterns_from_reference(
            str(en_trans.get("reference_en", "")),
            task_type=task_type,
        )
    en_legos = "".join(f"<li>{escape(b)}</li>" for b in en_skeleton_raw)
    en_pitfalls = "".join(
        f"<li>{escape(str(p))}</li>" for p in (en_trans.get("pitfalls_cn") or [])
    )
    writing_context_html = ""
    if task_type == "write_email":
        es = en_trans.get("email_scenario") or {}
        recipient = str(es.get("recipient", "Professor")).strip() or "Professor"
        subject_cn = str(es.get("subject_cn", "校园事务沟通")).strip() or "校园事务沟通"
        goals_html = "".join(
            f"<li>{escape(str(g))}</li>"
            for g in (es.get("goals_cn") or [])[:3]
            if str(g).strip()
        )
        goals_block = f'<ul class="detail-list email-goals">{goals_html}</ul>' if goals_html else ""
        writing_context_html = f"""
        <div class="email-scenario-box" id="en-email-scenario">
          <div class="writing-type-pill">Write an Email（7 分钟写邮件）</div>
          <p class="email-meta"><strong>收件人：</strong>{escape(recipient)} · <strong>主题：</strong>{escape(subject_cn)}</p>
          {goals_block}
        </div>
        """
    else:
        prof_q = str(en_trans.get("professor_question_en", "")).strip()
        raw_posts = en_trans.get("student_posts") or []
        post_rows = "".join(
            f'<div class="discussion-post"><strong>{escape(str(p.get("name", "Classmate")))}:</strong> '
            f'<span>{escape(str(p.get("stance_en", "")))}</span></div>'
            for p in raw_posts[:2]
            if isinstance(p, dict) and str(p.get("stance_en", "")).strip()
        )
        if prof_q or post_rows:
            prof_html = (
                f'<p class="discussion-prof-q"><strong>Professor:</strong> {escape(prof_q)}</p>'
                if prof_q
                else ""
            )
            writing_context_html = (
                f'<div class="discussion-context-box">'
                f'<div class="writing-type-pill">Academic Discussion（学术讨论）</div>'
                f"{prof_html}{post_rows}</div>"
            )
    output_subtitle = (
        "今日主题（写邮件）：" if task_type == "write_email" else "今日主题（学术讨论）："
    )
    writing_placeholder = (
        "先不看答案写一封礼貌得体的英文邮件！写完后逐条勾选下方 6 项常见语法自查..."
        if task_type == "write_email"
        else "先不看答案裸写！写完后逐条勾选下方 6 项常见语法自查..."
    )
    from .today_review import resolve_external_tasks

    study_payload = json.dumps(
        {
            "date": study_pack.get("date", ""),
            "reading_task_type": str((reading_passage_obj or {}).get("task_type", "academic_passage")),
            "en_translation": en_trans,
            "jp_translation": study_pack.get("jp_translation") or [],
            "speaking_repeat": study_pack.get("speaking_repeat") or [],
            "external_tasks": resolve_external_tasks(external_tasks),
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")
    is_choose_response = (
        str((toefl_listening_obj or {}).get("part", "")).strip() == "Choose a Response"
    )
    speaking_repeat_obj = study_pack.get("speaking_repeat") or []
    read_timer_init = "03:00" if str((reading_passage_obj or {}).get("task_type", "")) == "daily_life" else "04:00"
    essay_timer_init = "07:00" if task_type == "write_email" else "10:00"
    essay_target_label = "80–120 词（7 分钟）" if task_type == "write_email" else "100–130+ 词（10 分钟）"
    essay_placeholder = (
        "Dear Professor / Staff,\n\nI am writing to...\n\n(Write a complete polite email covering all 3 goals above.)"
        if task_type == "write_email"
        else "Write a complete Academic Discussion response (state your opinion, engage a classmate's point, and add one concrete reason/example)..."
    )
    essay_scenario_plain = ""
    if task_type == "write_email":
        es_obj = en_trans.get("email_scenario") or {}
        goals_list = [str(g).strip() for g in (es_obj.get("goals_cn") or []) if str(g).strip()]
        essay_scenario_plain = (
            f"Write an Email\nRecipient: {es_obj.get('recipient', 'Professor')}\n"
            f"Subject: {es_obj.get('subject_cn', '')}\n"
            f"Goals:\n" + "\n".join(f"- {g}" for g in goals_list)
        )
    else:
        prof_q_p = str(en_trans.get("professor_question_en", "")).strip()
        posts_p = [
            f"{p.get('name', 'Classmate')}: {p.get('stance_en', '')}"
            for p in (en_trans.get("student_posts") or [])
            if isinstance(p, dict) and str(p.get("stance_en", "")).strip()
        ]
        essay_scenario_plain = "\n".join(filter(None, [f"Professor: {prof_q_p}" if prof_q_p else "", *posts_p]))

    listen_quiz_items = study_pack.get("listening_quiz") or []
    listen_q_count = len(listen_quiz_items)
    listen_flow_count = f"{listen_q_count} 道选择题" if listen_q_count > 0 else "选择题"
    listen_gate_summary = (
        f"盲听并记笔记完成后，点击展开 {listen_q_count} 道托福听力题"
        if listen_q_count > 0
        else "盲听并记笔记完成后，点击展开托福听力题"
    )
    listen_quiz_heading = (
        f"听句选答（{listen_q_count} 题语用反应）"
        if is_choose_response
        else "托福听力自测（主旨 / 细节 / 功能 / 态度）"
    )
    return f"""
    <div class="panel-toolbar">
      <div class="subtab-strip" role="tablist" aria-label="English sections" data-subtab-group="english">
        <button class="option-button active" type="button" data-subtab-group="english" data-subtab-key="reading" aria-selected="true">阅读</button>
        <button class="option-button" type="button" data-subtab-group="english" data-subtab-key="listen" aria-selected="false">听力</button>
        <button class="option-button" type="button" data-subtab-group="english" data-subtab-key="en_output" aria-selected="false">写作</button>
        <button class="option-button" type="button" data-subtab-group="english" data-subtab-key="speaking" aria-selected="false">口语</button>
        <button class="option-button" type="button" data-subtab-group="english" data-subtab-key="extensive" aria-selected="false">拓展 ({len(extensive_listening) + len(extensive_reading)})</button>
      </div>

      <div class="exam-mode-bar" id="en-exam-mode-bar">
        <span class="exam-mode-desc" id="en-exam-mode-desc">日练模式（不限时、可复听）</span>
        <button type="button" class="tool-toggle exam-mode-toggle" id="en-exam-mode-toggle" aria-pressed="false">托福实战模式：关</button>
      </div>
    </div>

    <div data-subtab-panel="english" data-subtab-key="reading">
      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>托福短文精练与表达积累</h2>
            <p class="scene-sub">对照短文原文完成理解自测，随后练习补全单词与表达积木。</p>
          </div>
        </div>
        <div class="exam-timer-bar" id="en-read-timer-bar" hidden>
          <span>模考限时（短文阅读 4 题）：<strong id="en-read-timer-display" class="data-number">{read_timer_init}</strong></span>
          <div class="action-row" style="margin:0;">
            <button type="button" class="tool-toggle" id="en-read-timer-start">开始计时</button>
            <button type="button" class="tool-toggle" id="en-read-timer-reset">重置</button>
          </div>
        </div>
        <div class="split-study-layout">
          <div class="split-pane-source">
            {_reading_passage_html(reading_passage_obj)}
          </div>
          <div class="split-pane-work">
            {_quiz_html('en_read', f'托福阅读自测（共 {len(reading_quiz_items)} 题）', reading_quiz_items)}
          </div>
        </div>
        {_word_completion_html(word_completion)}
        <div class="sub-section">
          <h3>本篇可抄进作文的 3 块积木</h3>
          <div class="chunk-grid">{writing_blocks}</div>
        </div>
      </section>
      {_subtab_next_cta_html("english", "reading")}
    </div>

    <div data-subtab-panel="english" data-subtab-key="listen" hidden>
      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>今日精听 + 即时做题</h2>
            <p class="scene-sub toefl-flow-tip">流程：① 盲听记笔记 → ② 展开 {listen_flow_count}作答 → ③ 对照逐字稿复盘。</p>
          </div>
        </div>
        <div class="exam-timer-bar" id="en-listen-exam-badge" hidden>
          <span>模考锁定：仅允许顺序播放 1 遍，禁用拖动重听（交卷后自动解锁复盘）</span>
          <button type="button" class="tool-toggle" id="en-listen-unlock-review">切回精听复盘</button>
        </div>
        <div class="split-study-layout">
          <div class="split-pane-source">
            {_learning_item_html(primary_listening, 'listening', allow_audio_player=True, toefl_listening=(study_pack.get('toefl_listening') or study_pack.get('ielts_listening')))}
            <div class="toefl-audio-done-hint" id="toefl-audio-done-hint" hidden>✓ 音频已播放完毕，可以展开题目核对</div>
          </div>
          <div class="split-pane-work">
            <details class="reveal-box toefl-quiz-gate">
              <summary>{listen_gate_summary}</summary>
              {_quiz_html('en_listen', listen_quiz_heading, listen_quiz_items, is_choose_response=is_choose_response)}
            </details>
            {_blanks_html(study_pack.get('listening_blanks') or [])}
          </div>
        </div>
        <div class="sub-section">
          <h3>高频动宾 / 介词词块</h3>
          <div class="chunk-grid">{collocations}</div>
        </div>
      </section>
      {_subtab_next_cta_html("english", "listen")}
    </div>

    <div data-subtab-panel="english" data-subtab-key="en_output" hidden>
      {_en_sentence_builder_html(en_builder_items)}
      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>今日写作 · 双模式自由切换</h2>
            <p class="scene-sub">{output_subtitle}{escape(str(en_trans.get('topic', '今日主题')))}</p>
          </div>
          <div class="writing-mode-tabs" id="en-writing-mode-tabs" role="tablist" aria-label="Writing mode">
            <button type="button" class="option-button active" data-writing-mode="translation" aria-selected="true">中译英热身</button>
            <button type="button" class="option-button" data-writing-mode="essay" aria-selected="false">真题整篇</button>
          </div>
        </div>

        <div id="en-writing-translation-pane">
          <div id="en-step-warmup" class="warmup-box">
            <div class="step-pill">Step 1 / 2 · 先用 30 秒看懂句型骨架与避坑</div>
            <div class="warmup-cols">
              <div>
                <h3>本句可套用的积木骨架</h3>
                <ul class="detail-list">{en_legos}</ul>
              </div>
              <div>
                <h3>写前避坑</h3>
                <ul class="detail-list">{en_pitfalls}</ul>
              </div>
            </div>
            <h3>词汇提示</h3>
            <div class="chips" style="margin-bottom:10px;">{en_hints}</div>
            <div class="action-row">
              <button class="copy-btn" type="button" id="en-start-blind">收起骨架，开始盲翻 →</button>
            </div>
          </div>

          <div id="en-step-blind" hidden>
            <div class="action-row" style="margin-top:14px;">
              <span class="step-pill">Step 2 / 2 · 凭记忆裸写输出</span>
              <button class="tool-toggle" type="button" id="en-back-warmup">← 回到骨架热身</button>
            </div>
            <div class="prompt-stage">
              {writing_context_html}
              <p class="prompt-cn" id="en-cn-prompt">{escape(str(en_trans.get('cn_prompt', '')))}</p>
            </div>
            <textarea class="draft-box" id="en-draft-box" data-draft-key="today_en" rows="4"
                      placeholder="{escape(writing_placeholder, quote=True)}"></textarea>
            <div class="bug-checklist">
              <div class="bug-title">写完快速自查（逐条核对后再提交）：</div>
              <div class="bug-grid">{en_bugs}</div>
            </div>
            <div class="action-row">
              <button class="copy-btn" type="button" id="grade-en-btn">{_svg_icon("spark", 14)}<span>AI 批改</span></button>
              <span class="copy-status" id="en-output-status"></span>
            </div>
            <div class="trans-decision-row" data-trans-decision-row="en" role="group" aria-label="自查后打卡或加入复习">
              <button class="tool-toggle trans-decision-btn" type="button" data-trans-mode="en" data-trans-action="checkin">秒答掌握 · 仅打卡</button>
              <button class="tool-toggle trans-decision-btn" type="button" data-trans-mode="en" data-trans-action="review_4d">想巩固 · 4天后复习</button>
              <button class="tool-toggle trans-decision-btn" type="button" data-trans-mode="en" data-trans-action="review_1d">加入明日复习</button>
            </div>
            <div id="en-grade-result" class="grade-result" hidden></div>
            <details class="reveal-box">
              <summary>展开参考译文 &amp; 积木拆解</summary>
              <p class="ref-text">{escape(str(en_trans.get('reference_en', '')))}</p>
              <h3>可复用的积木骨架</h3>
              <ul class="detail-list">{en_legos}</ul>
              <h3>高频避坑点</h3>
              <ul class="detail-list">{en_pitfalls}</ul>
            </details>
          </div>
        </div>

        <div id="en-writing-essay-pane" hidden>
          <div class="exam-timer-bar" id="en-essay-timer-bar">
            <span>真题限时：<strong id="en-essay-timer-display" class="data-number">{essay_timer_init}</strong> · 目标 {essay_target_label}</span>
            <div class="action-row" style="margin:0;">
              <button type="button" class="tool-toggle" id="en-essay-timer-start">开始计时</button>
              <button type="button" class="tool-toggle" id="en-essay-timer-reset">重置</button>
            </div>
          </div>
          <div class="prompt-stage" id="en-essay-prompt-box" data-essay-task="{escape(task_type, quote=True)}" data-essay-scenario="{escape(essay_scenario_plain, quote=True)}">
            {writing_context_html.replace(' id="en-email-scenario"', '')}
          </div>
          <div class="essay-meta-bar">
            <span class="muted-note">纯英文考场模式：不给中文翻译稿，自主构思要点、逻辑与展开。</span>
            <span class="essay-word-counter data-number" id="en-essay-word-count">0 词</span>
          </div>
          <textarea class="draft-box" id="en-essay-box" data-draft-key="today_en_essay" rows="8"
                    placeholder="{escape(essay_placeholder, quote=True)}"></textarea>
          <div class="action-row">
            <button class="copy-btn" type="button" id="grade-en-essay-btn">{_svg_icon("spark", 14)}<span>AI 托福整篇评分 (1.0–6.0)</span></button>
            <button class="tool-toggle" type="button" id="complete-en-essay-btn">加入明日复习并打卡</button>
            <span class="copy-status" id="en-essay-status"></span>
          </div>
          <div id="en-essay-grade-result" class="grade-result" hidden></div>
        </div>
      </section>
      <script id="today-study-data" type="application/json">{study_payload}</script>
      {_subtab_next_cta_html("english", "en_output")}
    </div>

    <div data-subtab-panel="english" data-subtab-key="speaking" hidden>
      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>Speaking · 托福口语实战</h2>
            <p class="scene-sub">跟读（10 秒）+ 模拟面试（45 秒），支持录音评分。</p>
          </div>
          <button class="tool-toggle" type="button" id="speaking-mark-done-btn">打卡完成口语 ✓</button>
        </div>
        {_listen_and_repeat_html(toefl_listening_obj, speaking_repeat=speaking_repeat_obj)}
        {_speaking_interview_html(speaking_interview_obj)}
      </section>
      {_subtab_next_cta_html("english", "speaking")}
    </div>

    <div data-subtab-panel="english" data-subtab-key="extensive" hidden>
      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>泛听扩展（原视频 CC 字幕）</h2>
            <p class="scene-sub">精听之外的真实母语语流泛听：TED-Ed / Kurzgesagt / The Economist / Vox / SciShow 原声频道（可开启 CC 英文字幕）。</p>
          </div>
        </div>
        {extensive_cards}
      </section>

      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>扩展泛读推荐</h2>
            <p class="scene-sub">外媒延伸阅读（共 {len(extensive_reading)} 篇）</p>
          </div>
        </div>
        {extensive_reading_cards}
      </section>
      {_subtab_next_cta_html("english", "extensive")}
    </div>
    """
