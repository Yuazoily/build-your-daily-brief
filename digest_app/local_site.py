from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import re
import struct
import zlib
from collections import defaultdict
from datetime import datetime
from functools import lru_cache
from html import escape
from pathlib import Path
from typing import Any

from .ai_study import (
    _format_hint_entry,
    _reading_passage_to_cw_source,
    build_word_completion_drill,
    fallback_study_pack,
    shuffle_mcq_batch_balanced,
)
from .fallback_banks import JAPANESE_WEEK_CURRICULUM, JP_ADJ_BANK, JP_VERB_BANK, resolve_jp_stage
from .audio_gen import _atomic_write_bytes
from .learning import learning_history_items
from .translation import contains_japanese
from .util import parse_iso_datetime, truncate


LOGGER = logging.getLogger(__name__)
CATEGORY_ORDER = ("AI与工程", "全球与经济", "科学前沿", "日本动态")
CATEGORY_LABELS = {
    "AI与工程": "AI & Engineering",
    "全球与经济": "World & Economy",
    "科学前沿": "Science Frontiers",
    "日本动态": "Japan & Asia",
}

_URL_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*:")
_PARA_NUM_RE = re.compile(r"(\d+)")
_P_PREFIX_RE = re.compile(r"^(?:\[P\d+\]\s*)+")
_BLANKS_UNDERSCORE_RE = re.compile(r"_{3,}")
_REUSE_PREFIX_RE = re.compile(r"^\[复用积木\]\s*")
_BUILD_VER_SANITIZE_RE = re.compile(r"[^A-Za-z0-9._-]")
_BLANK_LINE_SPLIT_RE = re.compile(r"\n\s*\n+")
_Q_TAG_PREFIX_RE = re.compile(r"^\s*\[([^\]]+)\]\s*(.*)$")

_SVG_ICONS = {
    "speaker": '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/>',
    "slow": '<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15.5 14"/>',
    "play": '<circle cx="12" cy="12" r="9"/><polygon points="10 8 16 12 10 16 10 8"/>',
    "spark": '<path d="M12 3l1.9 5.2L19 10l-5.1 1.8L12 17l-1.9-5.2L5 10l5.1-1.8L12 3z"/>',
    "check": '<circle cx="12" cy="12" r="9"/><path d="M8.5 12.5l2.5 2.5 4.8-5"/>',
    "book": '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>',
}

def sanitize_url(raw_url: Any, *, allow_blob: bool = False) -> str:
    """Allow only https:, http:, safe relative paths (and optional blob: for audio)."""
    val = str(raw_url or "").strip()
    if not val:
        return ""
    if any(ch in val for ch in ("\r", "\n", "\x00")):
        return ""
    low = val.lower().lstrip()
    if low.startswith(("https://", "http://")):
        return val
    if allow_blob and low.startswith("blob:"):
        return val
    if low.startswith(("/", "./", "../")):
        return val
    # Reject explicit schemes such as javascript:, vbscript:, data:, file:
    if _URL_SCHEME_RE.match(low):
        return ""
    return val


DAILY_TASKS = (
    ("en_vocab", "英语核心词汇 15 新词（≤15分钟）"),
    ("en_input", "英语听读 + 即点做题"),
    ("en_builder", "英语连词成句热身（5题）"),
    ("en_output", "中译英积木实战"),
    ("en_speaking", "英语口语跟读 / 面试"),
    ("jp_vocab", "日语核心词汇 + 汉字巩固（≤25分钟）"),
    ("jp_grammar", "日语拼句助词 + 变形反射"),
    ("jp_input", "日语词汇读解 + 听解辨音"),
    ("jp_output", "中译日助词造句"),
)

TASK_JUMP_TARGETS: dict[str, tuple[str, ...]] = {
    "en_input": ("english", "listen", "去听读"),
    "en_builder": ("english", "en_output", "去连词", "en-sentence-builder-section"),
    "en_output": ("english", "en_output", "去练句"),
    "en_speaking": ("english", "speaking", "去口语"),
    "jp_grammar": ("japanese", "jp_grammar", "去拼句"),
    "jp_input": ("japanese", "jp_read", "去练题"),
    "jp_output": ("japanese", "jp_output", "去造句"),
}

EN_BUG_CHECKLIST = (
    ("sv_agree", "1. 主谓一致：复数主语不用 has / is / makes"),
    ("passive", "2. 物做主语检查被动：be + 过去分词（-ed / used）"),
    ("countable", "3. 可数复数用 many，不混用 much"),
    ("sentence_end", "4. 无“一逗到底”和缺主语残句（句号切开）"),
    ("spelling", "5. 区分 its / it's，核对高频词拼写"),
    ("post_mod", "6. 长“……的”放名词后（for doing / with / without）"),
)


def _svg_icon(name: str, size: int = 16) -> str:
    body = _SVG_ICONS.get(name, "")
    return (
        f'<svg class="ui-ico" width="{size}" height="{size}" viewBox="0 0 24 24" '
        f'fill="none" stroke="currentColor" stroke-width="1.9" '
        f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        f"{body}</svg>"
    )


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(content, encoding="utf-8")
    os.replace(temporary, path)


PWA_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 180 180">
  <rect width="180" height="180" rx="38" fill="#185c52"/>
  <rect x="20" y="20" width="140" height="140" rx="26" fill="none" stroke="#e7b963" stroke-width="5" opacity="0.85"/>
  <text x="90" y="106" text-anchor="middle" font-family="Georgia,serif" font-size="64" font-weight="700" fill="#f5f1e8">DB</text>
  <rect x="52" y="124" width="76" height="6" rx="3" fill="#e7b963"/>
</svg>
"""


@lru_cache(maxsize=2)
def _make_pwa_icon_png(size: int = 180) -> bytes:
    """Generate an editorial forest-and-gold PNG icon using stdlib zlib/struct."""
    width = height = size
    bg = (0x18, 0x5C, 0x52, 255)
    cream = (0xF5, 0xF1, 0xE8, 255)
    gold = (0xE7, 0xB9, 0x63, 255)
    margin = max(12, size // 10)
    border = max(4, size // 36)
    center = size // 2
    gap = max(4, size // 30)
    bar_y0, bar_y1 = int(size * 0.68), int(size * 0.74)
    mark_y0, mark_y1 = int(size * 0.28), int(size * 0.62)
    mid_y = int(size * 0.48)
    x_l0, x_l1 = int(size * 0.28), int(size * 0.46)
    x_r0, x_r1 = int(size * 0.54), int(size * 0.72)
    rows: list[bytes] = []
    for y in range(height):
        row = bytearray([0])
        in_frame_y = margin <= y < height - margin
        on_frame_y = in_frame_y and (y < margin + border or y >= height - margin - border)
        in_bar_y = bar_y0 <= y < bar_y1
        in_mark_y = mark_y0 <= y < mark_y1
        for x in range(width):
            px = bg
            in_frame_x = margin <= x < width - margin
            on_frame_x = in_frame_x and (x < margin + border or x >= width - margin - border)
            if (on_frame_y and in_frame_x) or (on_frame_x and in_frame_y):
                px = gold
            elif in_bar_y and x_l0 <= x < x_r1:
                px = gold
            elif in_mark_y:
                # Minimal crisp geometric book/ribbon emblem
                if x_l0 <= x < x_l1 or x_r0 <= x < x_r1:
                    if abs(x - center) >= gap:
                        px = cream
                elif x_l1 <= x < x_r0 and y >= mid_y:
                    px = gold
            row.extend(px)
        rows.append(bytes(row))

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(b"".join(rows), level=6)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", idat)
        + _chunk(b"IEND", b"")
    )


def _float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _number(value: Any, digits: int = 2) -> str:
    number = _float(value)
    return "--" if number is None else f"{number:,.{digits}f}"


def _percent(value: Any) -> str:
    number = _float(value)
    return "--" if number is None else f"{number:+.2f}%"


def _change_class(value: Any) -> str:
    number = _float(value)
    if number is None:
        return "neutral"
    return "up" if number >= 0 else "down"


def _local_time(value: str | None) -> str:
    parsed = parse_iso_datetime(value)
    if parsed is None:
        return ""
    return parsed.astimezone().strftime("%b %d, %H:%M")


def _market_html(snapshot: dict[str, Any] | None) -> str:
    macro = dict((snapshot or {}).get("macro") or {})
    specs = (
        ("usd_cny", "美元/人民币", 4),
        ("jpy100_cny", "100日元/人民币", 4),
        ("sp500", "标普 500", 2),
        ("nasdaq", "纳斯达克", 2),
    )
    macro_tiles = []
    for key, fallback_label, digits in specs:
        item = macro.get(key) or {}
        label = str(item.get("label") or fallback_label)
        macro_tiles.append(
            f"""
            <div class="macro-tile">
              <span>{escape(label)}</span>
              <strong class="data-number">
                {escape(_number(item.get('price'), digits))}
              </strong>
              <em class="{_change_class(item.get('change_percent'))}">
                {escape(_percent(item.get('change_percent')))}
              </em>
            </div>
            """
        )
    return f'<section class="macro-strip macro-strip-compact" aria-label="Macro indicators">{"".join(macro_tiles)}</section>'


def _news_html(
    articles: list[dict[str, Any]],
    news_takeaways: list[str] | None = None,
) -> str:
    takeaways_clean = [str(t).strip() for t in (news_takeaways or []) if str(t).strip()][:3]
    takeaways_html = ""
    if takeaways_clean:
        bullets = "".join(f"<li>{escape(t)}</li>" for t in takeaways_clean)
        takeaways_html = (
            '<section class="news-takeaways" aria-label="Today takeaways">'
            '<div class="news-takeaways-head">'
            '<strong>今日 3 分钟脉络</strong>'
            '<span>Today\'s 3 Takeaways</span>'
            '</div>'
            f'<ol>{bullets}</ol>'
            '</section>'
        )

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for article in articles:
        grouped[str(article.get("category", "全球与经济"))].append(article)
    non_empty_cats = [c for c in CATEGORY_ORDER if grouped.get(c)]
    if not non_empty_cats:
        return takeaways_html + '<p class="empty">今日暂无精选资讯。</p>'
    default_cat = non_empty_cats[0]
    pills = [
        f'<button class="option-button {"active" if c == default_cat else ""}" '
        f'type="button" data-news-cat="{escape(c, quote=True)}" '
        f'aria-pressed="{"true" if c == default_cat else "false"}">'
        f'{escape(c)} ({len(grouped[c])})</button>'
        for c in non_empty_cats
    ]
    pills.append(
        f'<button class="option-button" type="button" data-news-cat="all" '
        f'aria-pressed="false">全部 ({len(articles)})</button>'
    )
    pills.append(
        '<button class="option-button" type="button" data-news-cat="saved" '
        'aria-pressed="false" id="news-saved-filter-btn">已收藏 (0)</button>'
    )

    lang_bar = (
        '<div class="news-controls-right">'
        '<div class="news-lang-bar" role="group" aria-label="Reading language mode">'
        '<button class="news-lang-btn active" type="button" data-news-lang="zh" aria-pressed="true">中文为主</button>'
        '<button class="news-lang-btn" type="button" data-news-lang="bilingual" aria-pressed="false">双语对照</button>'
        '<button class="news-lang-btn" type="button" data-news-lang="en" aria-pressed="false">原文优先</button>'
        '</div>'
        '<button class="news-unread-toggle" type="button" id="news-unread-only-btn" aria-pressed="false">只看未读</button>'
        '</div>'
    )

    sections = []
    for category in non_empty_cats:
        items = grouped[category]
        lead_html = ""
        rest_stories = []
        for idx, article in enumerate(items):
            zh_title_raw = str(article.get("display_title") or article.get("title", ""))
            en_title_raw = str(article.get("original_title") or article.get("title", "")).strip()
            zh_sum_raw = truncate(
                str(article.get("display_summary") or article.get("summary", "")),
                300 if idx == 0 else 240,
            )
            raw_orig_sum = str(article.get("original_summary") or "").strip()
            if not raw_orig_sum:
                fallback_orig_sum = str(article.get("summary") or "").strip()
                if fallback_orig_sum and fallback_orig_sum != en_title_raw:
                    raw_orig_sum = fallback_orig_sum
            if raw_orig_sum and raw_orig_sum == en_title_raw:
                raw_orig_sum = ""
            en_sum_raw = truncate(raw_orig_sum, 300 if idx == 0 else 240) if raw_orig_sum else ""
            has_bilingual = bool(en_title_raw and en_title_raw != zh_title_raw)
            is_jp_orig = contains_japanese(en_title_raw)
            orig_lang = "ja" if is_jp_orig else "en"
            title = escape(zh_title_raw)
            summary = escape(zh_sum_raw)
            orig_title_esc = escape(en_title_raw)
            orig_sum_esc = escape(en_sum_raw)
            url_raw = sanitize_url(article.get("url", ""))
            url = escape(url_raw, quote=True)
            source = escape(str(article.get("source", "")))
            published = escape(_local_time(article.get("published_at")))
            why_raw = str(article.get("why_it_matters") or "").strip()
            why_html = (
                f'<p class="news-insight"><strong>背景 / 影响：</strong>{escape(why_raw)}</p>'
                if why_raw
                else ""
            )
            terms_raw = [str(t).strip() for t in (article.get("key_terms") or []) if str(t).strip()][:2]
            terms_attr = escape(json.dumps(terms_raw, ensure_ascii=False), quote=True)
            terms_html = (
                '<div class="news-terms">'
                + "".join(f'<span class="news-term-chip">{escape(t)}</span>' for t in terms_raw)
                + '</div>'
                if terms_raw
                else ""
            )
            orig_block_html = (
                f'<div class="news-orig-inline" lang="{orig_lang}">'
                f'<div class="news-en-title">{orig_title_esc}</div>'
                f'{f"<div class=\"news-en-summary\">{orig_sum_esc}</div>" if orig_sum_esc else ""}'
                f'</div>'
                if has_bilingual
                else ""
            )
            zh_collapse_html = (
                '<details class="reveal-box news-zh-collapse">'
                '<summary>展开中文参考</summary>'
                f'<div class="original"><strong>{title}</strong></div>'
                f'<div class="original">{summary}</div>'
                '</details>'
                if has_bilingual
                else ""
            )
            orig_details_label = "展开日文原标题与原文摘要" if is_jp_orig else "展开英文原标题与原文摘要"
            original_details_html = (
                '<details class="reveal-box news-orig">'
                f'<summary>{orig_details_label}</summary>'
                f'<div class="original" lang="{orig_lang}"><strong>Original title:</strong> {orig_title_esc}</div>'
                f'{f"<div class=\"original\" lang=\"{orig_lang}\"><strong>Original summary:</strong> {orig_sum_esc}</div>" if orig_sum_esc else ""}'
                '</details>'
                if has_bilingual
                else ""
            )
            primary_orig_html = (
                f'<h3 class="news-primary-en" lang="{orig_lang}"><a href="{url}" target="_blank" rel="noopener noreferrer" data-news-read-link>{orig_title_esc}</a></h3>'
                + (f'<p class="news-primary-en" lang="{orig_lang}">{orig_sum_esc}</p>' if orig_sum_esc else "")
                if has_bilingual
                else ""
            )
            is_lead = idx == 0
            story_cls = "story story-lead" if is_lead else "story"
            if has_bilingual:
                story_cls += " has-bilingual"
            lead_tag = '<span class="story-lead-tag">头条聚焦</span>' if is_lead else ""
            lang_tag = '<span class="news-lang-tag">JP 原文</span>' if is_jp_orig else ""
            story_html = f"""
                <article class="{story_cls}" data-news-url="{url}" data-news-title="{title}" data-news-orig-title="{orig_title_esc}" data-news-category="{escape(category, quote=True)}" data-news-why="{escape(why_raw, quote=True)}" data-news-terms="{terms_attr}" data-orig-lang="{orig_lang}">
                  <div class="story-meta">
                    {lead_tag}{lang_tag}<span>{source}</span><span>{published}</span>
                  </div>
                  <h3 class="news-primary-zh"><a href="{url}" target="_blank" rel="noopener noreferrer" data-news-read-link>{title}</a></h3>
                  <p class="news-primary-zh">{summary}</p>
                  {primary_orig_html}
                  {orig_block_html}
                  {why_html}
                  {terms_html}
                  {original_details_html}
                  {zh_collapse_html}
                  <div class="story-actions">
                    <a class="story-link" href="{url}" target="_blank" rel="noopener noreferrer" data-news-read-link>
                      阅读原文 <span aria-hidden="true">→</span>
                    </a>
                    <button class="story-save-btn" type="button" data-news-save aria-pressed="false">收藏</button>
                    <button class="story-read-btn" type="button" data-news-mark-read>标记已读</button>
                  </div>
                </article>
                """
            if is_lead:
                lead_html = story_html
            else:
                rest_stories.append(story_html)
        hidden_attr = "" if category == default_cat else " hidden"
        rest_grid = f'<div class="story-grid">{"".join(rest_stories)}</div>' if rest_stories else ""
        sections.append(
            f"""
            <section class="section-band news-cat-panel" data-news-panel="{escape(category, quote=True)}"{hidden_attr}>
              <div class="section-heading">
                <div>
                  <h2>{escape(CATEGORY_LABELS.get(category, category))}</h2>
                  <p class="scene-sub">{escape(category)} · 共 {len(items)} 篇精选</p>
                </div>
              </div>
              {lead_html}
              {rest_grid}
              <p class="empty news-all-read-note" hidden>本栏目今日内容已全部读完 ✓</p>
            </section>
            """
        )

    saved_panel = (
        '<section class="section-band news-cat-panel" data-news-panel="saved" id="news-saved-panel" hidden>'
        '<div class="section-heading"><div><h2>Saved Reading</h2><p class="scene-sub">已收藏的文章（支持跨设备云端同步，最多 40 篇）</p></div></div>'
        '<div id="news-saved-list"><p class="empty">还没有收藏文章，点击任意卡片上的「收藏」即可加入。</p></div>'
        '</section>'
    )
    return (
        takeaways_html
        + f'<div class="news-controls"><div class="news-filter-bar" role="group" aria-label="News categories">{"".join(pills)}</div>{lang_bar}</div>'
        + "".join(sections)
        + saved_panel
    )


def _keywords_html(item: dict[str, Any]) -> str:
    keywords = item.get("keywords") or []
    if not keywords:
        return ""
    return (
        '<div class="chips">'
        + "".join(
            f'<span class="chip">{escape(str(word))}</span>'
            for word in keywords
        )
        + "</div>"
    )


def _quiz_html(
    quiz_id: str,
    title: str,
    questions: list[dict[str, Any]],
    *,
    is_choose_response: bool = False,
) -> str:
    if not questions:
        return ""
    cards = []
    for q_idx, q in enumerate(questions):
        opts_html = []
        answer_idx = int(q.get("answer_index", 0))
        explanation = escape(str(q.get("explanation_cn", "")))
        raw_q_text = str(q.get("question", "")).strip()
        raw_q_type = str(q.get("question_type", "")).strip()
        tag_m = _Q_TAG_PREFIX_RE.match(raw_q_text)
        q_tag = raw_q_type or (f"[{tag_m.group(1)}]" if tag_m else "")
        if is_choose_response:
            stem_body = tag_m.group(2).strip() if tag_m and tag_m.group(2).strip() else raw_q_text
            display_q = f"听句选答 · {stem_body}" if stem_body else "听句选答"
        else:
            display_q = raw_q_text
        tag_attr = f' data-q-tag="{escape(q_tag, quote=True)}"' if q_tag else ""
        is_jp_quiz = quiz_id in ("jp_read", "jp_dlg")
        for opt_idx, opt in enumerate(q.get("options") or []):
            letter = chr(65 + opt_idx)
            opt_str = str(opt)
            opt_lang_attr = ' lang="ja"' if is_jp_quiz else ""
            opts_html.append(
                f"""
                <button class="quiz-option" type="button"
                        data-quiz-id="{escape(quiz_id, quote=True)}"
                        data-q-index="{q_idx}"
                        data-opt-index="{opt_idx}"
                        data-correct-index="{answer_idx}">
                  <span class="opt-letter">{letter}</span>
                  <span{opt_lang_attr}>{escape(opt_str)}</span>
                </button>
                """
            )
        para_ref = str(q.get("paragraph_ref", "")).strip()
        replay_start = q.get("replay_start_sec")
        replay_end = q.get("replay_end_sec")
        para_badge_html = ""
        if para_ref:
            para_num_match = _PARA_NUM_RE.search(para_ref)
            if para_num_match:
                para_badge_html = (
                    f'<button type="button" class="para-ref-badge" '
                    f'data-jump-para="{escape(para_num_match.group(1), quote=True)}">'
                    f"定位: {escape(para_ref)}</button>"
                )
            else:
                para_badge_html = f'<span class="para-ref-badge">定位: {escape(para_ref)}</span>'
        meta_chips: list[str] = []
        q_audio_url = sanitize_url(q.get("audio_url", ""), allow_blob=True) if quiz_id == "en_listen" else ""
        q_audio_html = ""
        if quiz_id == "en_listen" and q_audio_url:
            q_audio_html = (
                f'<div class="quiz-item-audio-wrap">'
                f'<audio class="audio-player quiz-item-audio" controls preload="none" playsinline '
                f'src="{escape(q_audio_url, quote=True)}"></audio>'
                f'</div>'
            )
        if quiz_id == "en_listen" and replay_start is not None and replay_end is not None:
            try:
                rs = float(replay_start)
                re_sec = float(replay_end)
                if re_sec > rs >= 0:
                    meta_chips.append(
                        f'<button type="button" class="quiz-replay-btn" '
                        f'data-replay-start="{rs:.2f}" data-replay-end="{re_sec:.2f}">'
                        f"重听整段片段 ({_format_mmss(rs)}–{_format_mmss(re_sec)})</button>"
                    )
            except (TypeError, ValueError):
                pass
        elif quiz_id != "en_listen" and replay_start is not None and replay_end is not None:
            try:
                rs = float(replay_start)
                re_sec = float(replay_end)
                if re_sec > rs >= 0:
                    meta_chips.append(
                        f'<button type="button" class="quiz-replay-btn" '
                        f'data-replay-start="{rs:.2f}" data-replay-end="{re_sec:.2f}">'
                        f"重听片段 ({_format_mmss(rs)}–{_format_mmss(re_sec)})</button>"
                    )
            except (TypeError, ValueError):
                pass
        q_transcript_html = ""
        raw_t_lines = q.get("transcript_lines")
        if quiz_id == "en_listen" and isinstance(raw_t_lines, list) and raw_t_lines:
            t_rows = []
            for tl in raw_t_lines:
                if not isinstance(tl, dict):
                    continue
                t_txt = str(tl.get("text", "")).strip()
                if not t_txt:
                    continue
                t_spk = str(tl.get("speaker", "")).strip()
                spk_html = f'<span class="toefl-spk">{escape(t_spk)}</span> ' if t_spk else ""
                t_rows.append(f"<p>{spk_html}{escape(t_txt)}</p>")
            if t_rows:
                q_transcript_html = (
                    '<details class="reveal-box quiz-item-transcript">'
                    "<summary>展开本题原文</summary>"
                    f'<div class="transcript-text">{"".join(t_rows)}</div>'
                    "</details>"
                )
        meta_bar_html = (
            f'<div class="quiz-q-meta">{"".join(meta_chips)}</div>'
            if meta_chips
            else ""
        )
        feedback_ref_html = (
            f'<div class="quiz-feedback-ref">{para_badge_html}</div>'
            if para_badge_html
            else ""
        )
        q_lang_attr = ' lang="ja"' if is_jp_quiz else ""
        cards.append(
            f"""
            <div class="quiz-card" data-quiz-card="{escape(quiz_id, quote=True)}-{q_idx}"{tag_attr}>
              <div class="quiz-q"{q_lang_attr}>{q_idx + 1}. {escape(display_q)}</div>
              {q_audio_html}
              {meta_bar_html}
              <div class="quiz-options">{''.join(opts_html)}</div>
              <div class="quiz-feedback" hidden>
                <strong class="quiz-verdict"></strong>
                <p>{explanation}</p>
                {feedback_ref_html}
              </div>
              {q_transcript_html}
            </div>
            """
        )
    cards_html = "".join(cards)
    return f"""
    <div class="quiz-block">
      <div class="quiz-header">
        <h3>{escape(title)}</h3>
        <span class="quiz-score" data-quiz-score="{escape(quiz_id, quote=True)}">0 / {len(questions)}</span>
      </div>
      {cards_html}
    </div>
    """


def _blanks_html(blanks: list[dict[str, Any]]) -> str:
    if not blanks:
        return ""
    cards = []
    for idx, item in enumerate(blanks):
        sentence = _BLANKS_UNDERSCORE_RE.sub("____", str(item.get("sentence", "")).strip())
        answer = str(item.get("answer", "")).strip()
        hint_cn = escape(str(item.get("hint_cn", "")).strip())
        accepted = item.get("accepted") or ([answer.lower()] if answer else [])
        if not sentence or not answer:
            continue
        if "____" in sentence:
            left, right = sentence.split("____", 1)
            sentence_html = (
                f"{escape(left)}"
                f'<span class="blank-slot" data-blank-slot="{idx}">____</span>'
                f"{escape(right)}"
            )
        else:
            sentence_html = escape(sentence)
        accepted_json = escape(json.dumps(accepted, ensure_ascii=False), quote=True)
        paraphrase_cn = str(item.get("paraphrase_cn", "")).strip()
        paraphrase_html = (
            f'<p class="muted-note">同义替换解析：{escape(paraphrase_cn)}</p>'
            if paraphrase_cn
            else ""
        )
        cards.append(
            f"""
            <div class="blank-card" data-blank-card="{idx}"
                 data-accepted="{accepted_json}"
                 data-answer="{escape(answer, quote=True)}">
              <div class="blank-sentence">{idx + 1}. {sentence_html}</div>
              <p class="muted-note">提示：{hint_cn}</p>
              <div class="blank-row">
                <input type="text" class="blank-input" data-blank-input="{idx}"
                       placeholder="听音频拼写原词（不超过 2 词或数字）" autocomplete="off">
                <button type="button" class="copy-btn blank-check-btn" data-blank-check="{idx}">核对</button>
              </div>
              <div class="quiz-feedback" hidden>
                <strong class="quiz-verdict"></strong>
                <p>标准答案：<strong>{escape(answer)}</strong></p>
                {paraphrase_html}
              </div>
            </div>
            """
        )
    if not cards:
        return ""
    return f"""
    <div class="quiz-block">
      <div class="quiz-header">
        <h3>笔记摘要填空（Notes Completion · NO MORE THAN TWO WORDS AND/OR A NUMBER）</h3>
        <span class="quiz-score" id="blanks-score">0 / {len(cards)}</span>
      </div>
      {''.join(cards)}
    </div>
    """


def _is_youtube_url(url: str) -> bool:
    lower = url.lower()
    return "youtube.com/" in lower or "youtu.be/" in lower


def _format_mmss(seconds: float) -> str:
    sec = max(0, int(seconds))
    return f"{sec // 60:02d}:{sec % 60:02d}"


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
    accent_summary = str(
        item.get("accent_summary")
        or (listening_script or {}).get("accent_summary")
        or ""
    ).strip()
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
        if is_synthetic_toefl or toefl_lines:
            badges.append(("纯人声托福精听", "ok"))
            if accent_summary:
                badges.append((accent_summary, "ok"))
            if toefl_lines:
                badges.append(("逐句跳转 · 单句复读", "ok"))
        elif is_bne:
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
        if str(item.get("full_text", "")).strip():
            badges.append(("完整精读正文", "ok"))
        else:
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
                f'<div class="audio-tag">✓ 音频已就绪 · 支持直接播放</div>'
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

        toefl_part = str(
            item.get("toefl_part")
            or item.get("ielts_part")
            or (listening_script or {}).get("part_label")
            or ""
        ).strip()
        part_badge = (
            f'<span class="badge-tag">{escape(toefl_part)}</span>'
            if toefl_part
            else ""
        )
        scenario_html = (
            f'<p class="stage-scenario">{escape(scenario_cn)}</p>'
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
              <span class="stage-pill">{_svg_icon("speaker", 14)}<span>{escape(meta)}</span></span>
              {part_badge}
            </div>
            <h3>{title}</h3>
            {audio_html}
            {scenario_html}
            {badges_html}
            {action_row_html}
          </div>
          <div class="sheet-prose">
            <details class="reveal-box blind-check-box">
              <summary>盲听完成后展开：英文导语 / 原文逐字稿 / 中文核对</summary>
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


def _today_panel_html(
    run_date: str,
    study_pack: dict[str, Any],
    yesterday_pack: dict[str, Any] | None = None,
) -> str:
    del yesterday_pack  # Review queue is strictly driven by real client-side study history.
    en_keys = ("en_vocab", "en_input", "en_builder", "en_output", "en_speaking")
    jp_keys = ("jp_vocab", "jp_grammar", "jp_input", "jp_output")

    def _task_row(key: str, label: str) -> str:
        jump = TASK_JUMP_TARGETS.get(key)
        if jump:
            target_attr = (
                f' data-jump-target="{escape(jump[3], quote=True)}"'
                if len(jump) > 3 and jump[3]
                else ""
            )
            action_html = (
                f'<button class="task-jump-btn" type="button" '
                f'data-jump-tab="{escape(jump[0], quote=True)}" '
                f'data-jump-subtab="{escape(jump[1], quote=True)}"{target_attr}>{escape(jump[2])} →</button>'
            )
        else:
            action_html = '<span class="track-ext-tag">App 自检</span>'
        sub_progress_html = (
            f'<small class="task-sub-progress" data-task-progress="{escape(key, quote=True)}"></small>'
            if key in ("en_input", "en_builder", "en_speaking", "jp_grammar", "jp_input", "jp_output")
            else ""
        )
        return f"""
        <div class="check-card" data-task-card="{escape(key, quote=True)}">
          <label class="check-item">
            <input type="checkbox" class="daily-check" data-task-key="{escape(key, quote=True)}">
            <span class="check-text-wrap"><span class="check-title">{escape(label)}</span>{sub_progress_html}</span>
          </label>
          {action_html}
        </div>
        """

    task_map = dict(DAILY_TASKS)
    en_rows = "".join(_task_row(k, task_map[k]) for k in en_keys if k in task_map)
    jp_rows = "".join(_task_row(k, task_map[k]) for k in jp_keys if k in task_map)
    en_count = sum(1 for k in en_keys if k in task_map)
    jp_count = sum(1 for k in jp_keys if k in task_map)

    return f"""
    <section class="today-stage">
      <div class="today-stage-left">
        <div class="stage-meta-row">
          <span class="stage-pill">{_svg_icon("spark", 14)}<span>{escape(run_date)} 学习动线</span></span>
          <span class="badge-tag">{escape(str(study_pack.get('japanese_level', 'N5-starter')))}</span>
        </div>
        <h2>今日 {len(DAILY_TASKS)} 项核心打卡</h2>
        <div id="next-action-wrap" class="next-action-card">
          <div class="next-action-info">
            <strong id="next-action-title">英语听读 + 即点做题</strong>
            <p id="next-action-desc">先盲听今日精听音频并做题，迅速进入英语状态。</p>
          </div>
          <button class="stage-primary-link" type="button" id="next-action-btn"
                  data-jump-tab="english" data-jump-subtab="listen">去听读 →</button>
        </div>
      </div>
      <div class="today-stats-panel">
        <div class="streak-box">
          <strong id="streak-count" class="data-number">0 天</strong>
          <span>连续完成</span>
          <small id="streak-hint" class="streak-hint">勾满 {len(DAILY_TASKS)} 项即计入</small>
        </div>
        <div class="progress-track-wrap">
          <div class="progress-meta">
            <span id="progress-label" class="data-number">今日进度 0 / {len(DAILY_TASKS)}</span>
          </div>
          <div class="progress-track"><div id="progress-fill" class="progress-fill" style="width:0%"></div></div>
        </div>
      </div>
    </section>

    <div class="tracks-grid">
      <section class="track-card track-en">
        <div class="track-head">
          <h3>English 英语输入输出</h3>
          <span class="track-count">{en_count} 项任务</span>
        </div>
        <div class="track-list">{en_rows}</div>
      </section>
      <section class="track-card track-jp">
        <div class="track-head">
          <h3>Japanese 日语辨音造句</h3>
          <span class="track-count">{jp_count} 项任务</span>
        </div>
        <div class="track-list">{jp_rows}</div>
      </section>
    </div>

    <section class="toefl-profile-card" id="toefl-profile-card">
      <div class="toefl-profile-head">
        <div>
          <h3>2026 托福 1.0–6.0 四科能力画像</h3>
          <p class="scene-sub" id="toefl-profile-meta">近 14 天真实做题数据自动汇总，持续追踪进步节奏。</p>
        </div>
        <div class="toefl-overall-pill">
          <strong id="toefl-overall-band" class="data-number">--</strong>
          <span id="toefl-overall-cefr">待积累</span>
        </div>
      </div>
      <div class="toefl-band-grid">
        <div class="toefl-band-tile"><span>Reading</span><strong id="toefl-band-reading" class="data-number">--</strong><small id="toefl-acc-reading">尚无记录</small></div>
        <div class="toefl-band-tile"><span>Listening</span><strong id="toefl-band-listening" class="data-number">--</strong><small id="toefl-acc-listening">尚无记录</small></div>
        <div class="toefl-band-tile"><span>Writing</span><strong id="toefl-band-writing" class="data-number">--</strong><small id="toefl-acc-writing">尚无记录</small></div>
        <div class="toefl-band-tile"><span>Speaking</span><strong id="toefl-band-speaking" class="data-number">--</strong><small id="toefl-acc-speaking">尚无记录</small></div>
      </div>
      <details class="reveal-box" id="toefl-weak-drawer" style="margin-top:10px;">
        <summary>查看近 14 天高频弱项与错词（自动反哺次日 AI 出题）</summary>
        <div id="toefl-weak-summary" class="toefl-weak-summary">
          <p class="muted-note">完成今日听读、补全单词、写作或口语评测后，这里会自动沉淀错题型与易错词。</p>
        </div>
      </details>
    </section>

    <section class="review-teaser" id="today-review-summary">
      <div>
        <h3>艾宾浩斯回译复习队列</h3>
        <p class="scene-sub" id="today-review-text">今日暂无待复习内容，完成任意句子输出后将自动排入明日复习。</p>
      </div>
      <button class="copy-btn" type="button" data-jump-tab="review">进入 Review 页 →</button>
    </section>
    """


def _review_panel_html(run_date: str) -> str:
    return f"""
    <section class="panel-stage stage-review">
      <div class="stage-heading-row">
        <div>
          <h2>艾宾浩斯回译复习</h2>
          <p class="stage-sub">{escape(run_date)} · 按艾宾浩斯遗忘曲线，复现你近期写过的英/日文输出句。</p>
        </div>
        <span class="stage-count-pill" id="review-count-pill">0 题待复习</span>
      </div>
    </section>

    <section class="section-band">
      <div id="review-queue-list" class="review-queue-list"></div>

      <div id="review-empty-state" class="empty-state-box">
        <div class="empty-mark">{_svg_icon("check", 26)}</div>
        <p class="empty-title">当前没有到期的复习任务</p>
        <p class="muted-note">完成「English → 句子输出」或「Japanese → 助词造句」并提交后，明天会自动出现在这里。</p>
        <div class="action-row" style="justify-content:center;">
          <button class="copy-btn btn-en" type="button" data-jump-tab="english" data-jump-subtab="en_output">去练中译英 →</button>
          <button class="copy-btn btn-jp" type="button" data-jump-tab="japanese" data-jump-subtab="jp_output">去练中译日 →</button>
        </div>
      </div>

      <details class="reveal-box" id="review-history-box" style="margin-top:18px;">
        <summary>已收录的复习卡片（<span id="review-history-count">0</span> 条）</summary>
        <div id="review-history-list" class="review-history-list"></div>
      </details>

      <div class="backup-bar">
        <div class="backup-info">
          <strong>数据防丢与双端迁移</strong>
          <span>日常做题临时缓存每 14 天自动清理；艾宾浩斯复习记录与打卡长期保留。</span>
        </div>
        <div class="action-row" style="margin-top:0;">
          <button class="tool-toggle" type="button" id="export-study-data">导出学习备份 (.json)</button>
          <button class="tool-toggle" type="button" id="import-study-data">导入恢复备份</button>
          <input type="file" id="import-study-file" accept=".json,application/json" hidden>
          <span class="copy-status" id="backup-status"></span>
        </div>
      </div>
    </section>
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
          <h2>2026 新制 · Build a Sentence（连词成句 {len(cards)} 题）</h2>
          <p class="scene-sub">ETS 全对计分热身：根据固定首尾词与标点，点击下方词块拼出准确句子（剔除多余干扰词）。</p>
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
          <summary>2026 口语 · Listen &amp; Repeat 听后复述训练</summary>
          <p class="muted-note" style="margin-top:8px;">当前未加载跟读句库，可在刷新后使用独立日常递进句练习。</p>
        </details>
        """
    uses_standalone = any(item["start_sec"] is None for item in selected)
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
    sub_desc = (
        "独立日常校园递进句：按词数由短到长递进，点击「播这一句」播完后自动启动 10 秒复述倒计时（免 Azure · 自动走 Gemini 听音 / 语音转写双引擎）。"
        if uses_standalone
        else "按词数由短到长递进，点击「播这一句」播完后自动启动 10 秒复述倒计时（免 Azure · 支持 Gemini 听音与语音转写评分）。"
    )
    return f"""
    <details class="en-repeat-drawer" id="en-repeat-drawer">
      <summary>2026 口语 · Listen &amp; Repeat 听后复述训练（{len(selected)} 句由短到长 · 10 秒倒计时）</summary>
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
      <summary>2026 口语 · Take an Interview 模拟面试（4 题 × 45 秒）</summary>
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
          <div class="reading-article-meta">2026 新制 · Read in Daily Life（双则日常实用阅读）{f' · {escape(topic_cn)}' if topic_cn else ''}</div>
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
      <div class="reading-article-meta">2026 新制 · Read an Academic Passage · 约 {total_words} 词{f' · {escape(topic_cn)}' if topic_cn else ''}</div>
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
          <h3>2026 新制 · Complete the Words（补全单词）</h3>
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
    en_skeleton_raw = en_trans.get("skeleton_patterns") or en_trans.get("lego_blocks") or []
    en_legos = "".join(
        f"<li>{escape(_REUSE_PREFIX_RE.sub('', str(b)).strip())}</li>"
        for b in en_skeleton_raw
        if str(b).strip()
    )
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
          <div class="writing-type-pill">2026 新制 · Write an Email（7 分钟写邮件）</div>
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
                f'<div class="writing-type-pill">2026 新制 · Academic Discussion（学术讨论）</div>'
                f"{prof_html}{post_rows}</div>"
            )
    output_subtitle = (
        "今日主题（2026 写邮件）：" if task_type == "write_email" else "主题（2026 学术讨论）："
    )
    writing_placeholder = (
        "先不看答案写一封礼貌得体的英文邮件！写完后逐条勾选下方 6 大编译报错自检..."
        if task_type == "write_email"
        else "先不看答案裸写！写完后逐条勾选下方 6 大编译报错自检..."
    )
    study_payload = json.dumps(
        {
            "date": study_pack.get("date", ""),
            "reading_task_type": str((reading_passage_obj or {}).get("task_type", "academic_passage")),
            "en_translation": en_trans,
            "jp_translation": study_pack.get("jp_translation") or [],
            "speaking_repeat": study_pack.get("speaking_repeat") or [],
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

    return f"""
    <div class="subtab-strip" role="tablist" aria-label="English sections" data-subtab-group="english">
      <button class="option-button active" type="button" data-subtab-group="english" data-subtab-key="listen" aria-selected="true">听力精练 (做题)</button>
      <button class="option-button" type="button" data-subtab-group="english" data-subtab-key="speaking" aria-selected="false">口语实战</button>
      <button class="option-button" type="button" data-subtab-group="english" data-subtab-key="reading" aria-selected="false">阅读与积木</button>
      <button class="option-button" type="button" data-subtab-group="english" data-subtab-key="en_output" aria-selected="false">句子输出</button>
      <button class="option-button" type="button" data-subtab-group="english" data-subtab-key="extensive" aria-selected="false">泛听与泛读拓展 ({len(extensive_listening) + len(extensive_reading)})</button>
    </div>

    <div class="exam-mode-bar" id="en-exam-mode-bar">
      <div class="exam-mode-copy">
        <strong>渐进备考模式</strong>
        <span id="en-exam-mode-desc">轻量日练（不限时、可复听）；开启后锁听力进度条并启用限时与整篇写作。</span>
      </div>
      <button type="button" class="tool-toggle exam-mode-toggle" id="en-exam-mode-toggle" aria-pressed="false">托福实战模式：关</button>
    </div>

    <div data-subtab-panel="english" data-subtab-key="listen">
      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>今日精听 + 即时做题</h2>
            <p class="scene-sub toefl-flow-tip">流程：① 盲听记笔记 → ② 展开 4 道选择题作答 → ③ 对照逐字稿复盘。</p>
          </div>
        </div>
        <div class="exam-timer-bar" id="en-listen-exam-badge" hidden>
          <span>模考锁定：仅允许顺序播放 1 遍，禁用拖动重听（交卷后自动解锁复盘）</span>
          <button type="button" class="tool-toggle" id="en-listen-unlock-review">切回精听复盘</button>
        </div>
        {_learning_item_html(primary_listening, 'listening', allow_audio_player=True, toefl_listening=(study_pack.get('toefl_listening') or study_pack.get('ielts_listening')))}
        <details class="reveal-box toefl-quiz-gate">
          <summary>盲听并记笔记完成后，点击展开 4 道托福听力题</summary>
          <div class="toefl-audio-done-hint" id="toefl-audio-done-hint" hidden>✓ 音频已播放完毕，可以展开题目核对</div>
          {_quiz_html('en_listen', '听句选答（4 题语用反应）' if is_choose_response else '托福听力自测（主旨 / 细节 / 功能 / 态度）', study_pack.get('listening_quiz') or [], is_choose_response=is_choose_response)}
        </details>
        {_blanks_html(study_pack.get('listening_blanks') or [])}
        <div class="sub-section">
          <h3>高频动宾/介词词块（写进输出抽屉）</h3>
          <div class="chunk-grid">{collocations}</div>
        </div>
      </section>
    </div>

    <div data-subtab-panel="english" data-subtab-key="speaking" hidden>
      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>Speaking · 托福口语实战</h2>
            <p class="scene-sub">跟读（10 秒）+ 模拟面试（45 秒）；免 Azure，支持听音评分与转写校正。</p>
          </div>
          <button class="tool-toggle" type="button" id="speaking-mark-done-btn">打卡完成口语 ✓</button>
        </div>
        {_listen_and_repeat_html(toefl_listening_obj, speaking_repeat=speaking_repeat_obj)}
        {_speaking_interview_html(speaking_interview_obj)}
      </section>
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
            <p class="scene-sub">科普 / 文化 / 商业外媒延伸阅读外链（共 {len(extensive_reading)} 篇，独立于「阅读与积木」2026 短文精练）。</p>
          </div>
        </div>
        {extensive_reading_cards}
      </section>
    </div>

    <div data-subtab-panel="english" data-subtab-key="reading" hidden>
      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>2026 托福短文精练 &amp; 表达积木</h2>
            <p class="scene-sub">短文阅读（每日统一 4 题）→ 10 空补全单词 → 提炼 3 块可复用表达积木。</p>
          </div>
        </div>
        <div class="exam-timer-bar" id="en-read-timer-bar" hidden>
          <span>模考限时（短文阅读 4 题）：<strong id="en-read-timer-display" class="data-number">{read_timer_init}</strong></span>
          <div class="action-row" style="margin:0;">
            <button type="button" class="tool-toggle" id="en-read-timer-start">开始计时</button>
            <button type="button" class="tool-toggle" id="en-read-timer-reset">重置</button>
          </div>
        </div>
        {_reading_passage_html(reading_passage_obj)}
        {_quiz_html('en_read', f'托福阅读自测（共 {len(reading_quiz_items)} 题）', reading_quiz_items)}
        {_word_completion_html(word_completion)}
        <div class="sub-section">
          <h3>本篇可抄进作文的 3 块积木</h3>
          <div class="chunk-grid">{writing_blocks}</div>
        </div>
      </section>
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
            <button type="button" class="option-button" data-writing-mode="essay" aria-selected="false">2026 真题整篇</button>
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
              <div class="bug-title">写完 10 秒“编译自检”（每条过一遍再提交）：</div>
              <div class="bug-grid">{en_bugs}</div>
            </div>
            <div class="action-row">
              <button class="copy-btn" type="button" id="grade-en-btn">{_svg_icon("spark", 14)}<span>AI 拆骨批改</span></button>
              <button class="tool-toggle" type="button" id="complete-en-output">完成本题并加入明日复习队列</button>
              <span class="copy-status" id="en-output-status"></span>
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
    </div>
    """


def _japanese_cheat_drawer_html(week: int) -> str:
    cur = JAPANESE_WEEK_CURRICULUM.get(week, JAPANESE_WEEK_CURRICULUM[1])
    return f"""
    <details class="jp-cheat-drawer" id="jp-cheat-drawer">
      <summary>
        <span>N5 助词意象 &amp; 动词变形速查抽屉</span>
        <span class="badge-tag">{escape(cur['label'])}</span>
      </summary>
      <div class="cheat-body">
        <div class="subtab-strip" role="tablist" aria-label="Cheat sheet tabs">
          <button class="option-button active" type="button" data-cheat-tab="particles" aria-selected="true">6 大核心助词 + 语序铁律</button>
          <button class="option-button" type="button" data-cheat-tab="conj" aria-selected="false">动词分类 + て形 / 形容词 4 变</button>
        </div>

        <div data-cheat-panel="particles">
          <div class="cheat-formula">
            <strong>日语语序铁律：</strong>
            <span>[大标题 は] + [时间/地点 に・で] + [同伴 と] + [抓手对象 を] + <strong>[动词垫底!]</strong></span>
          </div>
          <div class="cheat-grid">
            <div class="cheat-tile"><strong>は（读わ）= 大标题</strong><span>定下今天聊谁/哪件事（先立主题，再发表评价）。</span></div>
            <div class="cheat-tile"><strong>を（读お）= 抓手</strong><span>他动词动作的直接抓取对象（本を読む、ご飯を食べる）。</span></div>
            <div class="cheat-tile"><strong>で = 舞台 / 工具</strong><span>动作发生的场所舞台（図書館で勉強）或手段工具（電車で・日本語で）。</span></div>
            <div class="cheat-tile"><strong>に = 钉子 / 落点</strong><span>具体时间点（七時に）、静止存在点（机の上に）、动作着落点（ここに書く）。</span></div>
            <div class="cheat-tile"><strong>と = 手拉手 / 引用</strong><span>“和某人一起”（友達と）、“A 和 B”（本とペン）、引用（～と思います）。</span></div>
            <div class="cheat-tile"><strong>の = 万能胶水</strong><span>从属/修饰粘合，中文“的”把两个名词黏在一起（大学の図書館）。</span></div>
          </div>
        </div>

        <div data-cheat-panel="conj" hidden>
          <div class="cheat-formula">
            <strong>动词三大类一眼判断：</strong>
            <span>三类：する / 来る(くる) ｜ 二类：词尾为 いる / える（常见例外：帰る・走る・入る・知る・切る 属一类）｜ 一类：其余全部う段词尾。</span>
          </div>
          <div class="cheat-cols">
            <table class="cheat-table">
              <thead><tr><th>动词て形口诀</th><th>词尾变化</th><th>例词</th></tr></thead>
              <tbody>
                <tr><td>う・つ・る → <strong>って</strong></td><td>促音便</td><td>買う→買って / 待つ→待って</td></tr>
                <tr><td>ぬ・ぶ・む → <strong>んで</strong></td><td>拨音便</td><td>死ぬ→死んで / 飲む→飲んで</td></tr>
                <tr><td>く → <strong>いて</strong> / ぐ → <strong>いで</strong></td><td>イ音便</td><td>書く→書いて / 泳ぐ→泳いで（例外:行く→行って）</td></tr>
                <tr><td>す → <strong>して</strong></td><td>直接接</td><td>話す→話して</td></tr>
                <tr><td>二类 / 三类</td><td>去る+て / 特殊</td><td>食べる→食べて / する→して / 来る→きて</td></tr>
              </tbody>
            </table>
            <table class="cheat-table">
              <thead><tr><th>形容词 4 变</th><th>い形容词（高い）</th><th>な形容词（静か）</th></tr></thead>
              <tbody>
                <tr><td>现在肯定</td><td>高い<strong>です</strong></td><td>静か<strong>です</strong></td></tr>
                <tr><td>现在否定</td><td>高<strong>くないです</strong></td><td>静か<strong>じゃありません</strong></td></tr>
                <tr><td>过去肯定</td><td>高<strong>かったです</strong></td><td>静か<strong>でした</strong></td></tr>
                <tr><td>过去否定</td><td>高<strong>くなかったです</strong></td><td>静か<strong>じゃありませんでした</strong></td></tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </details>
    """


def jp_phonetics_target_slots(run_date: str, count: int) -> list[int]:
    """Deterministically assign left(0)/right(1) target positions so 3-item batches are always a 2+1 split."""
    if count <= 0:
        return []
    if count == 1:
        return [hashlib.sha256(f"{run_date}-phon-slots".encode("utf-8")).digest()[0] % 2]
    if count == 3:
        patterns = (
            [0, 0, 1],
            [0, 1, 0],
            [1, 0, 0],
            [1, 1, 0],
            [1, 0, 1],
            [0, 1, 1],
        )
        pick = hashlib.sha256(f"{run_date}-phon-slots".encode("utf-8")).digest()[0] % len(patterns)
        return list(patterns[pick])
    seed_int = int.from_bytes(
        hashlib.sha256(f"{run_date}-phon-slots".encode("utf-8")).digest()[:8], "big"
    )
    rng = random.Random(seed_int)
    slots: list[int] = []
    for i in range(count):
        cands = [0, 1]
        if i >= 2 and slots[i - 1] == slots[i - 2]:
            cands = [1 - slots[i - 1]]
        slots.append(rng.choice(cands))
    if len(set(slots)) == 1:
        flip = rng.randrange(count)
        slots[flip] = 1 - slots[flip]
    return slots


def _jp_builder_html(items: list[dict[str, Any]], run_date: str) -> str:
    cards: list[str] = []
    for idx, item in enumerate(items):
        chunks = [str(c).strip() for c in (item.get("chunks") or []) if str(c).strip()]
        prefix_jp = str(item.get("prefix_jp", "")).strip()
        suffix_jp = str(item.get("suffix_jp", "")).strip()
        target_jp = f"{prefix_jp}{''.join(chunks)}{suffix_jp}"
        star_idx = 2 if len(chunks) == 4 else min(2, max(0, len(chunks) - 1))
        pre_opts = item.get("options")
        if isinstance(pre_opts, list) and len(pre_opts) == len(chunks) and sorted(pre_opts) == sorted(chunks):
            ordered_opts = [str(o) for o in pre_opts]
            used_orig: set[int] = set()
            indexed: list[tuple[int, str]] = []
            for opt_txt in ordered_opts:
                orig_i = next(
                    (i for i, c in enumerate(chunks) if c == opt_txt and i not in used_orig),
                    0,
                )
                used_orig.add(orig_i)
                indexed.append((orig_i, opt_txt))
        else:
            indexed = list(enumerate(chunks))
            if len(indexed) >= 2:
                indexed.sort(
                    key=lambda pair: hashlib.sha256(
                        f"{run_date}-builder-{idx}-{pair[0]}".encode("utf-8")
                    ).digest()
                )
                if [p[0] for p in indexed] == list(range(len(chunks))):
                    indexed = indexed[1:] + indexed[:1]
        star_pos = next((pos for pos, (orig_i, _) in enumerate(indexed) if orig_i == star_idx), 0)
        star_letter = str(item.get("answer") or item.get("answer_letter") or chr(65 + star_pos)).strip()
        if star_letter not in ("A", "B", "C", "D"):
            star_letter = chr(65 + star_pos)
        pool_btns = "".join(
            f'<button class="builder-chip jlpt-opt-btn" type="button" data-builder-chip="{idx}" data-chunk-orig-idx="{orig_i}" data-opt-letter="{chr(65 + opt_pos)}">'
            f'<span class="jlpt-opt-badge">{chr(65 + opt_pos)}</span><span>{escape(chunk)}</span></button>'
            for opt_pos, (orig_i, chunk) in enumerate(indexed)
        )
        slot_html = "".join(
            f'<button type="button" class="jlpt-slot{" is-star" if pos == star_idx else ""}" data-slot-pos="{pos}" aria-label="{"星标空位" if pos == star_idx else f"第 {pos + 1} 空"}">'
            f'<span class="jlpt-slot-num">{"★" if pos == star_idx else str(pos + 1)}</span></button>'
            for pos in range(len(chunks))
        )
        prefix_html = f'<span class="builder-fixed">{escape(prefix_jp)}</span>' if prefix_jp else ""
        suffix_html = f'<span class="builder-fixed">{escape(suffix_jp)}</span>' if suffix_jp else ""
        target_json = escape(json.dumps(chunks, ensure_ascii=False), quote=True)
        accepted_orders = item.get("accepted_orders") or []
        accepted_json = escape(json.dumps(accepted_orders, ensure_ascii=False), quote=True)
        swappable_groups = item.get("swappable_groups") or []
        swappable_json = escape(json.dumps(swappable_groups, ensure_ascii=False), quote=True)
        builder_audio = str(item.get("audio_path", "")).strip()
        builder_audio_attr = (
            f' data-audio-src="{escape(builder_audio, quote=True)}"'
            if builder_audio
            else ""
        )
        cn_prompt = str(item.get("cn_prompt") or item.get("prompt_cn") or "").strip()
        explanation_cn = str(item.get("grammar_tip_cn") or item.get("explanation_cn") or "").strip()
        cards.append(
            f"""
            <div class="builder-card jlpt-builder-card" data-builder-card="{idx}" data-target-chunks="{target_json}" data-accepted-orders="{accepted_json}" data-swappable-groups="{swappable_json}" data-star-index="{star_idx}" data-star-letter="{escape(star_letter, quote=True)}" data-prefix-jp="{escape(prefix_jp, quote=True)}" data-suffix-jp="{escape(suffix_jp, quote=True)}" data-valid-note="{escape(str(item.get('valid_orders_note_cn', '')), quote=True)}">
              <div class="sub-card-head">
                <span class="badge-tag">文の組み立て 第 {idx + 1} 题</span>
                <div class="action-row" style="margin:0;">
                  <button class="tts-btn" type="button"{builder_audio_attr} data-tts-text="{escape(target_jp, quote=True)}" data-tts-rate="1.0">{_svg_icon("speaker", 14)}<span>听整句</span></button>
                  <button class="tool-toggle" type="button" data-builder-reset="{idx}">重置</button>
                </div>
              </div>
              <p class="muted-note jlpt-rule-tip">请将 A–D 四个短词块填入空格，选出 <strong>★</strong> 位置应填的选项（答后揭示中文句意）。</p>
              <div class="jlpt-builder-frame" lang="ja">
                {prefix_html}
                <div class="builder-slots jlpt-slots" data-builder-slots="{idx}" aria-live="polite">{slot_html}</div>
                {suffix_html}
              </div>
              <div class="builder-pool jlpt-opt-pool" data-builder-pool="{idx}" lang="ja">{pool_btns}</div>
              <p class="muted-note jlpt-incomplete-tip" data-builder-tip="{idx}" hidden>请先填满 {len(chunks)} 个空格再核对</p>
              <div class="action-row">
                <button class="copy-btn" type="button" data-builder-check="{idx}">检查语序</button>
              </div>
              <div class="quiz-feedback" data-builder-feedback="{idx}" hidden>
                <strong class="quiz-verdict"></strong>
                <p><strong>★ 正解：{escape(star_letter)}（<span lang="ja">{escape(chunks[star_idx] if chunks else "")}</span>）</strong></p>
                <p>完整句：<strong lang="ja">{escape(target_jp)}</strong></p>
                <p class="jlpt-reveal-cn">中文句意：{escape(cn_prompt)}</p>
                <p class="muted-note">语序说明：{escape(str(item.get('valid_orders_note_cn', '')))}</p>
                <p class="muted-note">语法点：{escape(explanation_cn)}</p>
              </div>
            </div>
            """
        )
    return "".join(cards)


def _jp_cloze_html(items: list[dict[str, Any]], run_date: str = "") -> str:
    # Ensure every blank batch rendered directly from unshuffled fallbacks is also balanced & streak-free.
    prepared: list[list[list[str]]] = []
    needs_balance = False
    for item in items:
        item_blanks: list[list[str]] = []
        for b in item.get("blanks") or []:
            opts = [str(o) for o in (b.get("options") or [])]
            if "answer_index" not in b:
                needs_balance = True
            item_blanks.append(opts)
        prepared.append(item_blanks)
    if needs_balance:
        proxies: list[dict[str, Any]] = []
        refs: list[tuple[int, int]] = []
        for idx, item in enumerate(items):
            for slot_i, b in enumerate(item.get("blanks") or []):
                opts = [str(o) for o in (b.get("options") or [])]
                ans = str(b.get("answer", "")).strip()
                if len(opts) >= 2 and ans in opts:
                    proxies.append({"options": opts, "answer_index": opts.index(ans)})
                    refs.append((idx, slot_i))
        if proxies:
            shuf = shuffle_mcq_batch_balanced(proxies, seed=f"{run_date}-cloze-render")
            for (idx, slot_i), s in zip(refs, shuf):
                prepared[idx][slot_i] = list(s["options"])

    cards: list[str] = []
    for idx, item in enumerate(items):
        template = str(item.get("template_jp", ""))
        blanks = item.get("blanks") or []
        parts = template.split("___")
        inline_html: list[str] = []
        tips_html: list[str] = []
        for slot_i, text_part in enumerate(parts):
            if text_part:
                inline_html.append(f'<span class="cloze-seg">{escape(text_part)}</span>')
            if slot_i < len(blanks):
                b = blanks[slot_i]
                answer = str(b.get("answer", "")).strip()
                opts = prepared[idx][slot_i]
                pills = "".join(
                    f'<button class="cloze-pill" type="button" data-cloze-card-idx="{idx}" data-cloze-slot="{slot_i}" data-cloze-opt="{escape(str(opt), quote=True)}" data-cloze-ans="{escape(answer, quote=True)}">{escape(str(opt))}</button>'
                    for opt in opts
                )
                inline_html.append(
                    f'<span class="cloze-slot-group" data-cloze-group="{idx}-{slot_i}">{pills}</span>'
                )
                tip = str(b.get("image_tip_cn", "")).strip()
                if tip:
                    tips_html.append(f"<li><strong>空 {slot_i + 1}（{escape(answer)}）</strong>：{escape(tip)}</li>")
        filled_jp = template
        for b in blanks:
            filled_jp = filled_jp.replace("___", str(b.get("answer", "")), 1)
        cloze_audio = str(item.get("audio_path", "")).strip()
        cloze_audio_attr = (
            f' data-audio-src="{escape(cloze_audio, quote=True)}"'
            if cloze_audio
            else ""
        )
        cn_prompt_esc = escape(str(item.get("cn_prompt", "")))
        cards.append(
            f"""
            <div class="cloze-card" data-cloze-card="{idx}" data-slot-total="{len(blanks)}">
              <div class="sub-card-head">
                <span class="badge-tag">助词填空第 {idx + 1} 题</span>
                <button class="tts-btn" type="button"{cloze_audio_attr} data-tts-text="{escape(filled_jp, quote=True)}" data-tts-rate="1.0">{_svg_icon("speaker", 14)}<span>听完整句</span></button>
              </div>
              <div class="cloze-inline" lang="ja">{''.join(inline_html)}</div>
              <details class="reveal-box cloze-hint-peek">
                <summary>卡壳时偷看中文提示</summary>
                <p class="muted-note">{cn_prompt_esc}</p>
              </details>
              <div class="quiz-feedback" data-cloze-feedback="{idx}" hidden>
                <strong class="quiz-verdict"></strong>
                <p class="muted-note"><strong>中文句意：</strong>{cn_prompt_esc}</p>
                <ul class="detail-list">{''.join(tips_html)}</ul>
              </div>
            </div>
            """
        )
    return "".join(cards)


def _render_jp_ruby_segments(segments: Any, fallback_text: str = "") -> str:
    if not isinstance(segments, list) or not segments:
        return escape(str(fallback_text or ""))
    parts: list[str] = []
    for seg in segments:
        if not isinstance(seg, dict):
            continue
        text = escape(str(seg.get("text", "")))
        ruby = escape(str(seg.get("ruby", "")).strip())
        if ruby:
            parts.append(f"<ruby>{text}<rt>{ruby}</rt></ruby>")
        else:
            parts.append(text)
    return "".join(parts) if parts else escape(str(fallback_text or ""))


def _jp_vocab_html(vocab_items: list[dict[str, Any]]) -> str:
    if not vocab_items:
        return ""
    cards: list[str] = []
    for idx, item in enumerate(vocab_items):
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind", "context_vocab")).strip()
        sent = str(item.get("sentence_jp", "")).strip()
        target = str(item.get("target_word", "")).strip()
        opts = item.get("options") or []
        ans_idx = int(item.get("answer_index", 0) or 0)
        exp = escape(str(item.get("explanation_cn", "")).strip())
        if kind == "kanji_reading" and target and target in sent:
            before, after = sent.split(target, 1)
            stem_html = f'{escape(before)}<u class="jp-target-kanji">{escape(target)}</u>{escape(after)}'
            kind_label = "汉字读音"
        else:
            stem_html = escape(sent).replace("（　）", '<span class="jp-vocab-blank">（　）</span>')
            kind_label = "语境选词"
        opts_html = "".join(
            f"""
            <button class="quiz-option" type="button"
                    data-quiz-id="jp_voca"
                    data-q-index="{idx}"
                    data-opt-index="{opt_idx}"
                    data-correct-index="{ans_idx}">
              <span class="opt-letter">{chr(65 + opt_idx)}</span>
              <span>{escape(str(opt))}</span>
            </button>
            """
            for opt_idx, opt in enumerate(opts)
        )
        cards.append(
            f"""
            <div class="quiz-card jp-vocab-card" data-quiz-card="jp_voca-{idx}" data-vocab-kind="{escape(kind, quote=True)}">
              <div class="sub-card-head">
                <span class="badge-tag">{kind_label} · 第 {idx + 1} 题</span>
              </div>
              <p class="quiz-q jp-vocab-stem" lang="ja">{stem_html}</p>
              <div class="quiz-options" lang="ja">{opts_html}</div>
              <div class="quiz-feedback" hidden>
                <strong class="quiz-verdict"></strong>
                <p class="muted-note">{exp}</p>
              </div>
            </div>
            """
        )
    return "".join(cards)


def _jp_reading_html(reading_item: dict[str, Any] | None) -> str:
    if not isinstance(reading_item, dict) or not reading_item.get("body_jp"):
        return ""
    task_type = str(reading_item.get("task_type", "short_passage")).strip()
    mode_label = "信息检索（情報検索）" if task_type == "info_retrieval" else "短文理解"
    title = escape(str(reading_item.get("title", "読解")).strip())
    scene_cn = escape(str(reading_item.get("scene_cn", "")).strip())
    body_html = _render_jp_ruby_segments(reading_item.get("segments"), str(reading_item.get("body_jp", "")))
    info_html = ""
    info_rows = reading_item.get("info_rows") or []
    if task_type == "info_retrieval" and isinstance(info_rows, list) and info_rows:
        rows_markup = "".join(
            f"""
            <div class="jp-info-row">
              <span class="jp-info-label">{escape(str(r.get('label', '')))}</span>
              <span class="jp-info-value">{_render_jp_ruby_segments(r.get('segments'), str(r.get('value', '')))}</span>
            </div>
            """
            for r in info_rows
            if isinstance(r, dict) and r.get("label") and r.get("value")
        )
        if rows_markup:
            info_html = f'<div class="jp-info-grid">{rows_markup}</div>'
    trans_cn = escape(str(reading_item.get("translation_cn", "")).strip())
    trans_html = (
        f"""
        <details class="reveal-box jp-reading-trans" id="jp-reading-trans" hidden>
          <summary>展开全文中文译文</summary>
          <p class="muted-note">{trans_cn}</p>
        </details>
        """
        if trans_cn
        else ""
    )
    qs_html = _quiz_html("jp_read", "读解自测", reading_item.get("questions") or [])
    return f"""
    <section class="section-band">
      <div class="section-heading">
        <div>
          <div class="action-row" style="margin:0 0 4px;">
            <span class="badge-tag">{mode_label}</span>
          </div>
          <h2>{title}</h2>
          <p class="scene-sub">{scene_cn}</p>
        </div>
        <button class="tool-toggle" type="button" id="toggle-jp-read-ruby" aria-pressed="false">假名注音：关</button>
      </div>
      <div id="jp-reading-box" class="jp-reading-box hide-ruby" lang="ja">
        {info_html}
        <p class="jp-reading-body">{body_html}</p>
      </div>
      {qs_html}
      {trans_html}
    </section>
    """


def _jp_quick_response_html(qr_items: list[dict[str, Any]]) -> str:
    if not qr_items:
        return ""
    cards: list[str] = []
    for idx, item in enumerate(qr_items):
        if not isinstance(item, dict):
            continue
        prompt_jp = str(item.get("prompt_jp", "")).strip()
        prompt_cn = str(item.get("prompt_cn", "")).strip()
        prompt_audio = str(item.get("prompt_audio_path", "")).strip()
        prompt_attr = f' data-audio-src="{escape(prompt_audio, quote=True)}"' if prompt_audio else ""
        opts = [str(o).strip() for o in (item.get("options") or [])]
        opt_paths = item.get("option_audio_paths") or []
        ans_idx = int(item.get("answer_index", 0) or 0)
        exp = escape(str(item.get("explanation_cn", "")).strip())
        playlist: list[dict[str, Any]] = [
            {"kind": "prompt", "src": prompt_audio, "text": prompt_jp, "key": f"qr-{idx}-p"}
        ]
        opt_rows: list[str] = []
        reveal_opts: list[str] = []
        for j, opt_txt in enumerate(opts):
            oa = str(opt_paths[j]).strip() if j < len(opt_paths) and opt_paths[j] else ""
            oa_attr = f' data-audio-src="{escape(oa, quote=True)}"' if oa else ""
            playlist.append({"kind": "opt", "src": oa, "text": opt_txt, "key": f"qr-{idx}-o{j}"})
            opt_rows.append(
                f"""
                <div class="qr-option-row">
                  <button class="tts-btn qr-opt-audio" type="button" data-qr-opt-audio="{idx}-{j}"{oa_attr} data-tts-text="{escape(opt_txt, quote=True)}" data-tts-rate="1.0">{_svg_icon("speaker", 14)}<span>听 {j + 1}</span></button>
                  <button class="quiz-option qr-choice-btn" type="button"
                          data-quiz-id="jp_qr"
                          data-q-index="{idx}"
                          data-opt-index="{j}"
                          data-correct-index="{ans_idx}"
                          data-reveal-text="{escape(opt_txt, quote=True)}">
                    <span class="opt-letter">{j + 1}</span>
                    <span class="qr-opt-label">选项 {j + 1}（盲听选择）</span>
                  </button>
                </div>
                """
            )
            mark = " ✓" if j == ans_idx else ""
            reveal_opts.append(f'<li><strong>{j + 1}{mark}：</strong><span lang="ja">{escape(opt_txt)}</span></li>')
        pl_attr = escape(json.dumps(playlist, ensure_ascii=False), quote=True)
        cards.append(
            f"""
            <div class="quiz-card qr-card" data-quiz-card="jp_qr-{idx}">
              <div class="sub-card-head">
                <span class="badge-tag">即時応答 · 第 {idx + 1} 题</span>
                <div class="phon-audio-btns">
                  <button class="tts-btn qr-play-all-btn" type="button" data-qr-play-all="{idx}" data-qr-playlist="{pl_attr}">{_svg_icon("speaker", 14)}<span>一键顺播整题</span></button>
                  <button class="tts-btn" type="button" data-qr-prompt-audio="{idx}"{prompt_attr} data-tts-text="{escape(prompt_jp, quote=True)}" data-tts-rate="1.0">{_svg_icon("speaker", 14)}<span>听发起句</span></button>
                </div>
              </div>
              <div class="qr-options" lang="ja">{''.join(opt_rows)}</div>
              <div class="quiz-feedback" hidden>
                <strong class="quiz-verdict"></strong>
                <p><strong>发起句：</strong><span lang="ja">{escape(prompt_jp)}</span>（{escape(prompt_cn)}）</p>
                <ul class="detail-list">{''.join(reveal_opts)}</ul>
                <p class="muted-note">{exp}</p>
              </div>
            </div>
            """
        )
    return "".join(cards)


def _japanese_panel_html(
    run_date: str,
    study_pack: dict[str, Any],
) -> str:
    jp_level = str(study_pack.get("japanese_level", "N5-starter") or "N5-starter")
    week = min(4, max(1, int(study_pack.get("japanese_week", 1) or 1)))
    stage = study_pack.get("jp_stage") if isinstance(study_pack.get("jp_stage"), dict) else resolve_jp_stage(jp_level, week)
    cur_meta = {"label": str(stage.get("label") or JAPANESE_WEEK_CURRICULUM[week]["label"])}
    listening_mode = str(study_pack.get("jp_listening_mode") or "dialogue").strip()
    dlg = study_pack.get("jp_dialogue") or {}
    lines = dlg.get("lines") or []
    full_jp_text = " ".join(str(line.get("jp_plain", "")) for line in lines)

    first_speaker = str(lines[0].get("speaker", "A")) if lines else "A"
    lines_html = []
    dlg_playlist: list[dict[str, Any]] = []
    for line_idx, line in enumerate(lines):
        segs_html_str = _render_jp_ruby_segments(line.get("segments"), str(line.get("jp_plain", "")))
        jp_plain = str(line.get("jp_plain", ""))
        speaker = str(line.get("speaker", "A"))
        alt_cls = " speaker-alt" if speaker != first_speaker else ""
        audio_path = str(line.get("audio_path", "")).strip()
        audio_attr = (
            f' data-audio-src="{escape(audio_path, quote=True)}"'
            if audio_path
            else ""
        )
        if audio_path:
            dlg_playlist.append({"src": audio_path, "line": line_idx})
        lines_html.append(
            f"""
            <div class="jp-line{alt_cls}" data-dlg-line="{line_idx}">
              <div class="jp-line-main">
                <span class="speaker-badge">{escape(speaker)}</span>
                <div class="jp-text" lang="ja">{segs_html_str}</div>
                <button class="tts-mini" type="button" data-dlg-line="{line_idx}"{audio_attr} data-tts-text="{escape(jp_plain, quote=True)}" data-tts-rate="1.0" title="朗读此句" aria-label="朗读此句">{_svg_icon("speaker", 15)}</button>
              </div>
              <div class="jp-cn" hidden>{escape(str(line.get('cn', '')))}</div>
              <div class="jp-note" hidden>{escape(str(line.get('note_cn', '')))}</div>
            </div>
            """
        )

    particles_html = "".join(
        f"""
        <div class="particle-tile">
          <div class="particle-glyph" lang="ja">{escape(str(p.get('particle', '')))}</div>
          <div>
            <strong>{escape(str(p.get('role_cn', '')))}</strong>
            <small lang="ja">{escape(str(p.get('example', '')))}</small>
          </div>
        </div>
        """
        for p in (dlg.get("particles") or [])
    )

    phon_items = study_pack.get("jp_phonetics") or []
    phon_slots = jp_phonetics_target_slots(run_date, len(phon_items))
    phon_cards = []
    for idx, p in enumerate(phon_items):
        target_pair = {
            "is_target": True,
            "word": str(p.get("target_word", "")),
            "kana": str(p.get("target_kana", "")),
            "meaning": str(p.get("target_meaning", "")),
        }
        distractor_pair = {
            "is_target": False,
            "word": str(p.get("distractor_word", "")),
            "kana": str(p.get("distractor_kana", "")),
            "meaning": str(p.get("distractor_meaning", "")),
        }
        target_left = phon_slots[idx] == 0
        choices = [target_pair, distractor_pair] if target_left else [distractor_pair, target_pair]
        choice_btns = "".join(
            f"""
            <button class="phon-choice" type="button"
                    data-phon-idx="{idx}"
                    data-is-target="{'1' if c['is_target'] else '0'}">
              <strong>{escape(c['kana'])}</strong>
              {f"<small>{escape(c['word'])}</small>" if c['word'] and c['word'] != c['kana'] else ""}
            </button>
            """
            for c in choices
        )
        word_audio = str(p.get("word_audio_path", "")).strip()
        dist_audio = str(p.get("distractor_audio_path", "")).strip()
        sent_audio = str(p.get("sentence_audio_path", "")).strip()
        word_attr = (
            f' data-audio-src="{escape(word_audio, quote=True)}"'
            if word_audio
            else ""
        )
        dist_attr = (
            f' data-audio-src="{escape(dist_audio, quote=True)}"'
            if dist_audio
            else ""
        )
        sent_attr = (
            f' data-audio-src="{escape(sent_audio, quote=True)}"'
            if sent_audio
            else ""
        )
        sample_word = str(p.get("sample_word", "")).strip()
        sample_label = f"例句（{escape(sample_word)}）" if sample_word else "例句"
        phon_cards.append(
            f"""
            <div class="phon-card" data-phon-card="{idx}">
              <div class="phon-top">
                <span class="badge-tag">{escape(str(p.get('pair_type', '长/促音')))}专项 · 第 {idx + 1} 题</span>
                <div class="phon-audio-btns">
                  <button class="tts-btn" type="button"{word_attr} data-tts-text="{escape(target_pair['kana'], quote=True)}" data-tts-rate="1.0">{_svg_icon("speaker", 14)}<span>播放目标词</span></button>
                  <button class="tts-btn" type="button"{word_attr} data-tts-text="{escape(target_pair['kana'], quote=True)}" data-tts-rate="0.75">{_svg_icon("slow", 14)}<span>慢速</span></button>
                  <button class="tts-btn" type="button"{sent_attr} data-tts-text="{escape(str(p.get('sample_sentence', '')), quote=True)}" data-tts-rate="0.9">{_svg_icon("speaker", 14)}<span>例句</span></button>
                </div>
              </div>
              <div class="phon-choices" lang="ja">{choice_btns}</div>
              <div class="quiz-feedback" hidden>
                <strong class="quiz-verdict"></strong>
                <div class="phon-audio-btns phon-ab-contrast" style="margin:6px 0;">
                  <button class="tts-btn" type="button"{word_attr} data-tts-text="{escape(target_pair['kana'], quote=True)}" data-tts-rate="0.9">{_svg_icon("speaker", 14)}<span>听目标词: <span lang="ja">{escape(target_pair['word'])}</span></span></button>
                  <button class="tts-btn" type="button"{dist_attr} data-tts-text="{escape(distractor_pair['kana'], quote=True)}" data-tts-rate="0.9">{_svg_icon("speaker", 14)}<span>听干扰词: <span lang="ja">{escape(distractor_pair['word'])}</span></span></button>
                </div>
                <p>正解：<strong lang="ja">{escape(target_pair['word'])}（{escape(target_pair['kana'])}）</strong> = {escape(target_pair['meaning'])} ｜ 对比：<span lang="ja">{escape(distractor_pair['word'])}（{escape(distractor_pair['kana'])}）</span> = {escape(distractor_pair['meaning'])}</p>
                <p>{sample_label}：<span lang="ja">{escape(str(p.get('sample_sentence', '')))}</span>（{escape(str(p.get('sample_cn', '')))}）</p>
                <p class="muted-note">辨音要点：{escape(str(p.get('tip_cn', '')))}</p>
              </div>
            </div>
            """
        )

    jp_trans_list = study_pack.get("jp_translation") or []
    jp_warmup_items = []
    jp_cards = []
    for idx, jp_item in enumerate(jp_trans_list):
        hints_html = "".join(
            f'<span class="chip" lang="ja">{escape(str(h))}</span>'
            for h in (jp_item.get("hints") or [])
        )
        polite_jp = str(jp_item.get("polite_jp", ""))
        trans_audio = str(jp_item.get("audio_path", "")).strip()
        trans_attr = (
            f' data-audio-src="{escape(trans_audio, quote=True)}"'
            if trans_audio
            else ""
        )
        jp_warmup_items.append(
            f"""
            <div class="warmup-item">
              <h3>句 {idx + 1} 前置词汇与助词提示</h3>
              <div class="chips" style="margin:8px 0;">{hints_html}</div>
              <p class="muted-note"><strong>语序/助词思路：</strong>{escape(str(jp_item.get('particle_breakdown_cn', '')))}</p>
            </div>
            """
        )
        jp_cards.append(
            f"""
            <div class="jp-drill-card">
              <div class="sub-card-head">
                <span class="badge-tag">日语句 {idx + 1}</span>
                <button class="tts-btn" type="button"{trans_attr} data-tts-text="{escape(polite_jp, quote=True)}" data-tts-rate="1.0">
                  {_svg_icon("speaker", 14)}<span>听参考发音</span>
                </button>
              </div>
              <div class="prompt-stage">
                <p class="prompt-cn">{escape(str(jp_item.get('cn_prompt', '')))}</p>
              </div>
              <textarea class="draft-box" lang="ja" data-draft-key="today_jp_{idx}" rows="2"
                        placeholder="收起提示后凭记忆手打日文（假名或汉字皆可）..."></textarea>
              <div class="action-row">
                <button class="copy-btn jp-grade-btn" type="button"
                        data-jp-grade-idx="{idx}"
                        data-cn-prompt="{escape(str(jp_item.get('cn_prompt', '')), quote=True)}"
                        data-ref-jp="{escape(polite_jp, quote=True)}">{_svg_icon("spark", 14)}<span>AI 拆骨批改</span></button>
                <span class="copy-status" data-jp-grade-status="{idx}"></span>
              </div>
              <div class="grade-result" data-jp-grade-result="{idx}" hidden></div>
              <details class="reveal-box">
                <summary>展开参考表达 &amp; 助词拆解</summary>
                <p class="ref-text" lang="ja"><strong>礼貌体：</strong>{escape(polite_jp)}</p>
                <p class="muted-note" lang="ja">假名：{escape(str(jp_item.get('polite_kana', '')))}</p>
                <p class="muted-note" lang="ja">简体口语：{escape(str(jp_item.get('casual_jp', '')))}</p>
                <p class="muted-note"><strong>助词拆解：</strong>{escape(str(jp_item.get('particle_breakdown_cn', '')))}</p>
              </details>
            </div>
            """
        )

    builder_items = study_pack.get("jp_builder") or []
    cloze_items = study_pack.get("jp_particle_cloze") or []
    vocab_items = study_pack.get("jp_vocab") or []
    reading_item = study_pack.get("jp_reading") if isinstance(study_pack.get("jp_reading"), dict) else None
    qr_items = study_pack.get("jp_quick_response") or []
    use_qr = listening_mode == "quick_response" and isinstance(qr_items, list) and bool(qr_items)
    playlist_attr = (
        f' data-audio-playlist="{escape(json.dumps(dlg_playlist, ensure_ascii=False), quote=True)}"'
        if dlg_playlist
        else ""
    )
    listening_section_html = (
        f"""
      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>JLPT 即時応答</h2>
            <p class="scene-sub">点击「一键顺播整题」盲听发起句与 3 条选项，秒选最自然回应。</p>
          </div>
          <span class="quiz-score" data-quiz-score="jp_qr">0 / {len(qr_items)}</span>
        </div>
        {_jp_quick_response_html(qr_items)}
      </section>
        """
        if use_qr
        else f"""
      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>{escape(str(dlg.get('title', '每日日语对话')))}</h2>
            <p class="scene-sub">{escape(str(dlg.get('level', jp_level)))} · {escape(str(dlg.get('scene_cn', '')))}</p>
          </div>
        </div>

        <div class="jp-toolbar">
          <button class="tool-toggle active" type="button" id="toggle-ruby">假名注音：开</button>
          <button class="tool-toggle" type="button" id="toggle-jp-cn">中文与语法提示：关</button>
          <button class="tts-btn" type="button"{playlist_attr} data-tts-text="{escape(full_jp_text, quote=True)}" data-tts-rate="1.0">{_svg_icon("speaker", 14)}<span>全文朗读</span></button>
          <button class="tts-btn" type="button"{playlist_attr} data-tts-text="{escape(full_jp_text, quote=True)}" data-tts-rate="0.8">{_svg_icon("slow", 14)}<span>0.8x 慢速</span></button>
        </div>

        <div id="jp-dialogue-box" class="jp-dialogue-box">
          {''.join(lines_html)}
        </div>

        {_quiz_html('jp_dlg', '内容理解自测', dlg.get('questions') or [])}

        <div class="sub-section">
          <h3>核心助词速记</h3>
          <div class="particle-grid">{particles_html}</div>
        </div>
      </section>
        """
    )
    vocab_section_html = (
        f"""
      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>文字 · 词汇</h2>
            <p class="scene-sub">2 道汉字读音（不注音防剧透）+ 2 道语境选词。</p>
          </div>
          <span class="quiz-score" data-quiz-score="jp_voca">0 / {len(vocab_items)}</span>
        </div>
        {_jp_vocab_html(vocab_items)}
      </section>
        """
        if vocab_items
        else ""
    )
    return f"""
    <div class="subtab-strip jp-subtab-segmented" role="tablist" aria-label="Japanese sections" data-subtab-group="japanese">
      <button class="option-button active" type="button" data-subtab-group="japanese" data-subtab-key="jp_read" aria-selected="true">词汇·读解</button>
      <button class="option-button" type="button" data-subtab-group="japanese" data-subtab-key="jp_dlg" aria-selected="false">听解·辨音</button>
      <button class="option-button" type="button" data-subtab-group="japanese" data-subtab-key="jp_grammar" aria-selected="false">语法·拼句</button>
      <button class="option-button" type="button" data-subtab-group="japanese" data-subtab-key="jp_output" aria-selected="false">变形·造句</button>
    </div>

    <div class="jp-readiness-banner" id="jp-readiness-banner" hidden></div>
    {_japanese_cheat_drawer_html(week)}

    <div data-subtab-panel="japanese" data-subtab-key="jp_read">
      {vocab_section_html}
      {_jp_reading_html(reading_item)}
    </div>

    <div data-subtab-panel="japanese" data-subtab-key="jp_dlg" hidden>
      {listening_section_html}

      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>长音 / 促音辨音</h2>
            <p class="scene-sub">盲听目标词后，选出听到的假名。</p>
          </div>
          <span class="quiz-score" id="phon-score">0 / {len(phon_cards)}</span>
        </div>
        <div class="phon-list">{''.join(phon_cards)}</div>
      </section>
    </div>

    <div data-subtab-panel="japanese" data-subtab-key="jp_grammar" hidden>
      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>JLPT 文の組み立て（___ ___ ★ ___）</h2>
            <p class="scene-sub">把 4 个短词块填入空位，找出 ★ 位置选项，提交后核对句意与解析。</p>
          </div>
          <span class="quiz-score" id="jp-builder-score">0 / {len(builder_items)}</span>
        </div>
        {_jp_builder_html(builder_items, run_date)}
      </section>

      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>核心助词意象填空</h2>
            <p class="scene-sub">点击句子空格里的候选助词，即时查看意象解析。</p>
          </div>
          <span class="quiz-score" id="jp-cloze-score">0 / {len(cloze_items)}</span>
        </div>
        {_jp_cloze_html(cloze_items, run_date=run_date)}
      </section>
    </div>

    <div data-subtab-panel="japanese" data-subtab-key="jp_output" hidden>
      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>3 秒变形反射刷题</h2>
            <p class="scene-sub">每日 10 题，错题自动加回末尾重刷。</p>
          </div>
          <span class="quiz-score" id="jp-drill-daily-stat">今日已刷 0 题</span>
        </div>
        <details class="jp-cheat-sheet">
          <summary>▶ 动词 / 形容词分类与变形 3 秒速查小抄</summary>
          <div class="jp-cheat-body">
            <p class="jp-cheat-item"><strong>动词 3 秒分三类：</strong>三类 2 个（する / くる）→ 非 る 结尾 100% 一类 → る 结尾看前音（a/u/o 段一类，i/e 段多为二类，N5 例外 7 词：帰る・走る・入る・切る・知る・要る・滑る）。</p>
            <p class="jp-cheat-item"><strong>动词变形速查：</strong>二类去 る + ます/ない/て；一类变 い段+ます、あ段+ない（う→わ）；て形 4 口诀（う・つ・る→って；ぬ・ぶ・む→んで；く→いて/ぐ→いで，例外 行く→行って；す→して）；三类 します/しない/して、きます/こない/きて。</p>
            <p class="jp-cheat-item"><strong>形容词速查：</strong>い形容词去 い + くない / かった / くなかった / くて（例外 いい→よい）；な形容词词干不动 + な / じゃない / だった / で（伪 い 例外 3 词：きれい・有名・嫌い）。</p>
          </div>
        </details>
        <div id="jp-conjugation-drill" class="drill-box">
          <div class="drill-controls">
            <div class="subtab-strip" style="margin:0;">
              <button class="option-button{' active' if week == 1 else ''}" type="button" data-drill-week="1">W1 礼貌体</button>
              <button class="option-button{' active' if week == 2 else ''}" type="button" data-drill-week="2">W2 形容词4变</button>
              <button class="option-button{' active' if week == 3 else ''}" type="button" data-drill-week="3">W3 动词分类+て形</button>
              <button class="option-button{' active' if week == 4 else ''}" type="button" data-drill-week="4">W4 混合综合</button>
            </div>
            <div class="action-row" style="margin:0;">
              <button class="tool-toggle active" type="button" id="drill-mode-toggle">模式：四选一</button>
              <button class="tool-toggle active" type="button" id="drill-timer-toggle">3 秒节奏条：开</button>
              <button class="tool-toggle" type="button" id="drill-restart-btn">新开一轮 (10题)</button>
            </div>
          </div>
          <div class="drill-status-row">
            <span id="drill-round-progress">第 1 / 10 题</span>
            <span id="drill-round-accuracy">本轮首次正确：0 / 0</span>
          </div>
          <div class="drill-pace-track"><div class="drill-pace-fill" id="drill-pace-fill"></div></div>
          <div id="drill-stage"></div>
        </div>
      </section>

      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>今日中译日 · 先看提示再造句</h2>
            <p class="scene-sub">{escape(cur_meta['label'])} · {escape(jp_level)}</p>
          </div>
        </div>

        <div id="jp-step-warmup" class="warmup-box">
          <div class="step-pill">Step 1 / 2 · 先记住今天要用的词与助词位置</div>
          <div class="warmup-grid">{''.join(jp_warmup_items)}</div>
          <div class="action-row">
            <button class="copy-btn" type="button" id="jp-start-blind">收起提示，开始造句 →</button>
          </div>
        </div>

        <div id="jp-step-blind" hidden>
          <div class="action-row" style="margin-top:14px;">
            <span class="step-pill">Step 2 / 2 · 合上提示写出日文</span>
            <button class="tool-toggle" type="button" id="jp-back-warmup">← 回到词汇与助词提示</button>
          </div>
          {''.join(jp_cards)}
          <div class="action-row">
            <button class="copy-btn" type="button" id="complete-jp-output">完成本题并加入明日复习队列</button>
            <span class="copy-status" id="jp-output-status"></span>
          </div>
        </div>
      </section>
    </div>
    """


_WEB_ASSETS_DIR = Path(__file__).resolve().parent / "web_assets"
_SYNC_MERGE_PATH = Path(__file__).resolve().parent.parent / "functions" / "_lib" / "sync_merge.js"
STYLE_CSS = (_WEB_ASSETS_DIR / "style.css").read_text(encoding="utf-8")
SCRIPT_JS = (_WEB_ASSETS_DIR / "app.js").read_text(encoding="utf-8")
_JP_VERB_BANK_JSON = json.dumps(list(JP_VERB_BANK), ensure_ascii=False).replace("</", "<\\/")
_JP_ADJ_BANK_JSON = json.dumps(list(JP_ADJ_BANK), ensure_ascii=False).replace("</", "<\\/")


def _build_sync_merge_iife(source: str) -> str:
    stripped = re.sub(r"(?m)^export\s+", "", source).replace("</", "<\\/")
    return (
        "(function(global){\n"
        f"{stripped}\n"
        "global.__SYNC_MERGE__ = { parseTs: parseTs, mergeDailyProgress: mergeDailyProgress, computeEnInputProgress: computeEnInputProgress, computeEnBuilderProgress: computeEnBuilderProgress, gradeJpBuilderOrder: gradeJpBuilderOrder, computeToeflBandProfile: computeToeflBandProfile };\n"
        '})(typeof window !== "undefined" ? window : globalThis);'
    )


SYNC_MERGE_IIFE_JS = (
    _build_sync_merge_iife(_SYNC_MERGE_PATH.read_text(encoding="utf-8"))
    if _SYNC_MERGE_PATH.exists()
    else ""
)
JP_BANKS_JS = (
    f"(function(g){{g.__JP_BANKS__={{verbs:{_JP_VERB_BANK_JSON},adjs:{_JP_ADJ_BANK_JSON}}};}})"
    '(typeof window !== "undefined" ? window : globalThis);\n'
)


def _asset_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:10]


STYLE_CSS_FILE = f"style.{_asset_hash(STYLE_CSS)}.css"
SYNC_MERGE_JS_FILE = f"sync_merge.{_asset_hash(SYNC_MERGE_IIFE_JS)}.js"
JP_BANKS_JS_FILE = f"jp_banks.{_asset_hash(JP_BANKS_JS)}.js"
APP_JS_FILE = f"app.{_asset_hash(SCRIPT_JS)}.js"


def _normalize_asset_base(asset_base: str) -> str:
    raw = str(asset_base or "/").strip().replace("\\", "/")
    if not raw:
        return "/"
    if not raw.endswith("/"):
        raw += "/"
    return raw


def _write_hashed_assets(output_dir: Path, *, asset_base: str = "/") -> dict[str, str]:
    assets_dir = output_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    current = {
        STYLE_CSS_FILE: STYLE_CSS,
        SYNC_MERGE_JS_FILE: SYNC_MERGE_IIFE_JS,
        JP_BANKS_JS_FILE: JP_BANKS_JS,
        APP_JS_FILE: SCRIPT_JS,
    }
    for filename, content in current.items():
        _atomic_write(assets_dir / filename, content)
    stale_patterns = (
        ("style.", ".css"),
        ("sync_merge.", ".js"),
        ("jp_banks.", ".js"),
        ("app.", ".js"),
    )
    for existing in assets_dir.iterdir():
        if not existing.is_file() or existing.name in current:
            continue
        if any(existing.name.startswith(pre) and existing.name.endswith(suf) for pre, suf in stale_patterns):
            try:
                existing.unlink()
            except OSError:
                pass
    base = _normalize_asset_base(asset_base)
    return {
        "style": f"{base}assets/{STYLE_CSS_FILE}",
        "sync_merge": f"{base}assets/{SYNC_MERGE_JS_FILE}",
        "jp_banks": f"{base}assets/{JP_BANKS_JS_FILE}",
        "app": f"{base}assets/{APP_JS_FILE}",
    }


def _resolve_build_version(run_date: str) -> str:
    raw_sha = (os.environ.get("BUILD_SHA") or os.environ.get("GITHUB_SHA") or "").strip()
    if raw_sha:
        return _BUILD_VER_SANITIZE_RE.sub("", raw_sha)[:12] or run_date
    digest = hashlib.sha256(
        f"{run_date}\n{STYLE_CSS}\n{SCRIPT_JS}".encode("utf-8")
    ).hexdigest()[:8]
    return f"{run_date}-{digest}"


def _page(
    run_date: str,
    articles: list[dict[str, Any]],
    market_snapshot: dict[str, Any] | None,
    learning_snapshot: dict[str, Any] | None,
    study_pack: dict[str, Any] | None = None,
    yesterday_pack: dict[str, Any] | None = None,
    *,
    build_version: str | None = None,
    news_takeaways: list[str] | None = None,
    style_href: str | None = None,
    sync_merge_src: str | None = None,
    jp_banks_src: str | None = None,
    app_src: str | None = None,
    asset_base: str = "/",
    demo_mode: bool = False,
    demo_wizard_url: str = "./wizard/",
) -> str:
    pack = study_pack or fallback_study_pack(run_date)
    build_ver = build_version if build_version is not None else _resolve_build_version(run_date)
    v_q = escape(build_ver, quote=True)
    generated_at = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    base = _normalize_asset_base(asset_base)
    resolved_style = escape(style_href or f"{base}assets/{STYLE_CSS_FILE}", quote=True)
    resolved_sync_merge = escape(sync_merge_src or f"{base}assets/{SYNC_MERGE_JS_FILE}", quote=True)
    resolved_jp_banks = escape(jp_banks_src or f"{base}assets/{JP_BANKS_JS_FILE}", quote=True)
    resolved_app = escape(app_src or f"{base}assets/{APP_JS_FILE}", quote=True)
    robots_content = "index,follow" if demo_mode else "noindex,nofollow"
    manifest_href = escape(f"{base}manifest.json?v={v_q}", quote=True)
    icon_svg_href = escape(f"{base}icon.svg?v={v_q}", quote=True)
    apple_icon_href = escape(f"{base}apple-touch-icon.png?v={v_q}", quote=True)
    demo_ribbon_html = ""
    if demo_mode:
        wiz_href = escape(sanitize_url(demo_wizard_url) or "./wizard/", quote=True)
        demo_ribbon_html = (
            '  <div class="demo-ribbon" id="demo-ribbon" role="region" aria-label="交互演示提示">\n'
            '    <div class="demo-ribbon-inner">\n'
            '      <span class="demo-ribbon-copy"><strong>交互演示版</strong> · 所有练习与 AI 批改均可直接试玩（纯前端本地保存）</span>\n'
            '      <div class="demo-ribbon-actions">\n'
            f'        <a class="demo-ribbon-link" href="{wiz_href}">可视化定制向导</a>\n'
            '        <a class="demo-ribbon-cta" href="https://github.com/Yuazoily/build-your-daily-brief/generate" target="_blank" rel="noopener noreferrer">Use this template ↗</a>\n'
            '        <button class="demo-ribbon-close" type="button" id="demo-ribbon-close" aria-label="关闭提示">×</button>\n'
            '      </div>\n'
            '    </div>\n'
            '  </div>\n'
        )
    runtime_config = json.dumps(
        {
            "run_date": run_date,
            "japanese_week": int(pack.get("japanese_week", 1) or 1),
            "japanese_level": str(pack.get("japanese_level", "N5-starter") or "N5-starter"),
            "jp_stage": (
                pack.get("jp_stage")
                if isinstance(pack.get("jp_stage"), dict)
                else resolve_jp_stage(
                    str(pack.get("japanese_level", "N5-starter") or "N5-starter"),
                    int(pack.get("japanese_week", 1) or 1),
                )
            ),
            "jp_listening_mode": str(pack.get("jp_listening_mode") or "dialogue"),
            "jp_drill_audio_map": pack.get("jp_drill_audio_map") or {},
            "demo_mode": bool(demo_mode),
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
  <meta name="theme-color" content="#f8f9fb">
  <meta name="apple-mobile-web-app-capable" content="yes">
  <meta name="mobile-web-app-capable" content="yes">
  <meta name="apple-mobile-web-app-status-bar-style" content="default">
  <meta name="apple-mobile-web-app-title" content="Daily Brief">
  <meta name="build-version" content="{v_q}">
  <meta name="robots" content="{robots_content}">
  <link rel="manifest" href="{manifest_href}">
  <link rel="icon" type="image/svg+xml" href="{icon_svg_href}">
  <link rel="apple-touch-icon" sizes="180x180" href="{apple_icon_href}">
  <title>Daily Brief · {escape(run_date)}</title>
  <link rel="stylesheet" href="{resolved_style}">
</head>
<body>
{demo_ribbon_html}  <div class="site-header">
    <header class="topbar">
      <div class="topbar-brand">
        <h1>Daily Brief</h1>
        <p><span class="nowrap">{escape(run_date)}</span> · <span class="nowrap">Updated {escape(generated_at)}</span></p>
      </div>
      <nav class="bottom-nav" role="tablist" aria-label="Page navigation">
        <button class="nav-button active" type="button" role="tab" aria-selected="true" aria-controls="panel-today" data-tab="today">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>
          </svg><span>Today</span>
        </button>
        <button class="nav-button" type="button" role="tab" aria-selected="false" aria-controls="panel-review" data-tab="review">
          <span class="nav-badge" id="review-nav-badge" hidden>0</span>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>
          </svg><span>Review</span>
        </button>
        <button class="nav-button" type="button" role="tab" aria-selected="false" aria-controls="panel-english" data-tab="english">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M3 14h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-5a9 9 0 0 1 18 0v5a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3"/>
          </svg><span>English</span>
        </button>
        <button class="nav-button" type="button" role="tab" aria-selected="false" aria-controls="panel-japanese" data-tab="japanese">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M12 7v14"/><path d="M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z"/>
          </svg><span>Japanese</span>
        </button>
        <button class="nav-button" type="button" role="tab" aria-selected="false" aria-controls="panel-news" data-tab="news">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M4 22h16a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2H8a2 2 0 0 0-2 2v16a2 2 0 0 1-4 0V5"/>
            <path d="M18 14h-8"/><path d="M15 18h-5"/><path d="M10 6h8v4h-8z"/>
          </svg><span>News</span>
        </button>
      </nav>
      <span class="live" id="cloud-sync-pill">Daily study hub</span>
    </header>
  </div>
  <main class="app">
    <section id="panel-today" class="panel" role="tabpanel">
      {_today_panel_html(run_date, pack, yesterday_pack)}
    </section>
    <section id="panel-review" class="panel" role="tabpanel" hidden>
      {_review_panel_html(run_date)}
    </section>
    <section id="panel-english" class="panel" role="tabpanel" hidden>
      {_english_panel_html(learning_snapshot, pack)}
    </section>
    <section id="panel-japanese" class="panel" role="tabpanel" hidden>
      {_japanese_panel_html(run_date, pack)}
    </section>
    <section id="panel-news" class="panel" role="tabpanel" hidden data-news-lang="zh">
      {_market_html(market_snapshot)}
      {_news_html(articles, news_takeaways=news_takeaways)}
    </section>
  </main>
  <script id="daily-brief-config" type="application/json">{runtime_config}</script>
  <script src="{resolved_sync_merge}" defer></script>
  <script src="{resolved_jp_banks}" defer></script>
  <script src="{resolved_app}" defer></script>
</body>
</html>
"""


def write_local_site(
    project_dir: Path,
    directory: str,
    run_date: str,
    articles: list[dict[str, Any]],
    market_snapshot: dict[str, Any] | None,
    learning_snapshot: dict[str, Any] | None,
    text: str = "",
    study_pack: dict[str, Any] | None = None,
    yesterday_pack: dict[str, Any] | None = None,
    used_learning_keys: list[str] | None = None,
    prev_primary_source: str = "",
    prev_reading_source: str = "",
    news_takeaways: list[str] | None = None,
    recent_shown_news_keys: dict[str, str] | None = None,
    asset_base: str = "/",
    demo_mode: bool = False,
    demo_wizard_url: str = "./wizard/",
) -> Path:
    base = _normalize_asset_base(asset_base)
    is_relative_base = not base.startswith("/")
    pack = study_pack or fallback_study_pack(run_date)
    build_ver = _resolve_build_version(run_date)
    output_dir = project_dir / directory
    asset_hrefs = _write_hashed_assets(output_dir, asset_base=base)
    page = _page(
        run_date,
        articles,
        market_snapshot,
        learning_snapshot,
        study_pack=pack,
        yesterday_pack=yesterday_pack,
        build_version=build_ver,
        news_takeaways=news_takeaways,
        style_href=asset_hrefs["style"],
        sync_merge_src=asset_hrefs["sync_merge"],
        jp_banks_src=asset_hrefs["jp_banks"],
        app_src=asset_hrefs["app"],
        asset_base=base,
        demo_mode=demo_mode,
        demo_wizard_url=demo_wizard_url,
    )
    index_path = output_dir / "index.html"
    _atomic_write(index_path, page)
    _atomic_write(
        output_dir / "manifest.json",
        json.dumps(
            {
                "name": "Daily Brief · 英日双语精进台",
                "short_name": "Daily Brief",
                "start_url": f"{base}?source=pwa",
                "scope": base,
                "display": "standalone",
                "background_color": "#f8f9fb",
                "theme_color": "#1d4ed8",
                "icons": [
                    {
                        "src": "icon.svg" if is_relative_base else f"{base}icon.svg",
                        "sizes": "any",
                        "type": "image/svg+xml",
                        "purpose": "any",
                    },
                    {
                        "src": "apple-touch-icon.png" if is_relative_base else f"{base}apple-touch-icon.png",
                        "sizes": "180x180",
                        "type": "image/png",
                        "purpose": "any",
                    },
                    {
                        "src": "icon-192.png" if is_relative_base else f"{base}icon-192.png",
                        "sizes": "192x192",
                        "type": "image/png",
                        "purpose": "any",
                    },
                    {
                        "src": "icon-512.png" if is_relative_base else f"{base}icon-512.png",
                        "sizes": "512x512",
                        "type": "image/png",
                        "purpose": "any",
                    },
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
    )
    _atomic_write(output_dir / "icon.svg", PWA_ICON_SVG)
    _atomic_write_bytes(output_dir / "apple-touch-icon.png", _make_pwa_icon_png(180))
    _atomic_write_bytes(output_dir / "icon-192.png", _make_pwa_icon_png(192))
    _atomic_write_bytes(output_dir / "icon-512.png", _make_pwa_icon_png(512))
    _atomic_write(
        output_dir / "_headers",
        "/*\n"
        "  X-Content-Type-Options: nosniff\n"
        "  X-Frame-Options: DENY\n"
        "  Referrer-Policy: no-referrer\n"
        "  X-Robots-Tag: noindex, nofollow\n"
        "  Permissions-Policy: camera=(), geolocation=(), payment=(), usb=()\n"
        "  Content-Security-Policy: default-src 'self'; script-src 'self' https://static.cloudflareinsights.com; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; media-src 'self' blob: https:; connect-src 'self' https://cloudflareinsights.com; font-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'\n"
        "/\n  Cache-Control: no-cache\n"
        "/index.html\n  Cache-Control: no-cache\n"
        "/manifest.json\n  Cache-Control: no-cache\n"
        "/assets/*\n  Cache-Control: public, max-age=31536000, immutable\n"
        "/audio/*\n  Cache-Control: no-cache\n"
        "/*.json\n  Cache-Control: no-cache\n",
    )
    _atomic_write(
        output_dir / "robots.txt",
        "User-agent: *\nAllow: /\n" if demo_mode else "User-agent: *\nDisallow: /\n",
    )
    if text:
        _atomic_write(output_dir / "latest.txt", text)
    _atomic_write(
        output_dir / "study_pack.json",
        json.dumps(pack, ensure_ascii=False, indent=2),
    )
    if learning_snapshot is not None:
        _atomic_write(
            output_dir / "learning_snapshot.json",
            json.dumps(learning_snapshot, ensure_ascii=False, indent=2),
        )
    today_learning_keys = (
        [
            key
            for item in learning_history_items(learning_snapshot)
            if (key := str(item.get("url_key", "")).strip())
        ]
        if isinstance(learning_snapshot, dict)
        else []
    )
    meta_shown_map: dict[str, str] = {}
    if isinstance(recent_shown_news_keys, dict):
        for k, dt in recent_shown_news_keys.items():
            ks = str(k).strip()
            ds = str(dt).strip()[:10]
            if ks and ds:
                meta_shown_map[ks] = ds
    for art in articles:
        uk = str(art.get("url_key") or "").strip()
        if uk:
            meta_shown_map[uk] = run_date
    _atomic_write(
        output_dir / "latest.json",
        json.dumps(
            {
                "date": run_date,
                "build_version": build_ver,
                "updated_at": datetime.now().astimezone().isoformat(
                    timespec="seconds"
                ),
                "news_count": len(articles),
                "has_reading": bool(
                    (learning_snapshot or {}).get("reading")
                ),
                "has_listening": bool(
                    (learning_snapshot or {}).get("listening")
                ),
                "study_source": pack.get("source", "fallback"),
                "validation_status": str(pack.get("validation_status", "ok") or "ok"),
                "japanese_level": pack.get("japanese_level", "N5-starter"),
                "japanese_week": int(pack.get("japanese_week", 1) or 1),
                "used_learning_keys": list(
                    dict.fromkeys(
                        str(k).strip()
                        for k in (used_learning_keys or [])
                        if str(k).strip()
                    )
                )[-120:],
                "today_learning_keys": today_learning_keys,
                "recent_shown_news_keys": meta_shown_map,
                "last_primary_source": str(
                    ((learning_snapshot or {}).get("listening") or {}).get(
                        "source", ""
                    )
                ).strip(),
                "prev_primary_source": prev_primary_source,
                "last_reading_source": str(
                    ((learning_snapshot or {}).get("reading") or {}).get(
                        "source", ""
                    )
                ).strip(),
                "prev_reading_source": prev_reading_source,
                "today_prompts": {
                    "date": run_date,
                    "en_translation": pack.get("en_translation"),
                    "jp_translation": pack.get("jp_translation"),
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
    )
    return index_path
