from __future__ import annotations

import logging
import os
import re
import struct
import zlib
from functools import lru_cache
from html import escape
from pathlib import Path
from typing import Any

from ..util import parse_iso_datetime


LOGGER = logging.getLogger("digest_app.local_site")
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


CANONICAL_EXAM_FLOW: dict[str, tuple[tuple[str, str, str], ...]] = {
    "english": (
        ("reading", "en_reading", "阅读"),
        ("listen", "en_listen", "听力"),
        ("en_output", "en_output", "写作"),
        ("speaking", "en_speaking", "口语"),
    ),
    "japanese": (
        ("jp_read", "jp_read", "词汇·读解"),
        ("jp_grammar", "jp_grammar", "语法·拼句"),
        ("jp_output", "jp_output", "变形·造句"),
        ("jp_listen", "jp_listen", "听解·辨音"),
    ),
}

TASK_JUMP_TARGETS: dict[str, tuple[str, ...]] = {
    "en_reading": ("english", "reading", "去阅读"),
    "en_listen": ("english", "listen", "去听力"),
    "en_output": ("english", "en_output", "去写作"),
    "en_speaking": ("english", "speaking", "去口语"),
    "jp_read": ("japanese", "jp_read", "去练词读"),
    "jp_grammar": ("japanese", "jp_grammar", "去拼句"),
    "jp_output": ("japanese", "jp_output", "去练造句"),
    "jp_listen": ("japanese", "jp_listen", "去听解"),
}


def _subtab_next_cta_html(group: str, subtab_key: str) -> str:
    return (
        f'<div class="subtab-next-cta" data-subtab-cta-for="{escape(group, quote=True)}:{escape(subtab_key, quote=True)}">'
        f'<button type="button" class="subtab-next-btn" '
        f'data-subtab-next-group="{escape(group, quote=True)}" '
        f'data-subtab-next-from="{escape(subtab_key, quote=True)}"></button>'
        f"</div>"
    )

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
  <defs>
    <radialGradient id="dbGlow" cx="50%" cy="50%" r="68%">
      <stop offset="0%" stop-color="#ffffff"/>
      <stop offset="48%" stop-color="#eef4ff"/>
      <stop offset="100%" stop-color="#c2d9ff"/>
    </radialGradient>
  </defs>
  <rect width="180" height="180" rx="38" fill="url(#dbGlow)" stroke="#a3c2f6" stroke-width="4"/>
  <text x="90" y="106" text-anchor="middle" font-family="-apple-system,BlinkMacSystemFont,Inter,Segoe UI,sans-serif" font-size="64" font-weight="700" letter-spacing="-3" fill="#27406b">DB</text>
  <rect x="52" y="124" width="76" height="7" rx="3.5" fill="#f8cedc"/>
</svg>
"""


@lru_cache(maxsize=2)
def _make_pwa_icon_png(size: int = 180) -> bytes:
    """Generate a white, crystal ice-blue, and light sakura PNG icon using stdlib zlib/struct."""
    width = height = size
    bg = (0xFF, 0xFF, 0xFF, 255)
    white = (0x27, 0x40, 0x6B, 255)
    sakura = (0xF8, 0xCE, 0xDC, 255)
    frame = (0xA3, 0xC2, 0xF6, 255)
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
                px = frame
            elif in_bar_y and x_l0 <= x < x_r1:
                px = sakura
            elif in_mark_y:
                # Minimal crisp geometric book/ribbon emblem
                if x_l0 <= x < x_l1 or x_r0 <= x < x_r1:
                    if abs(x - center) >= gap:
                        px = white
                elif x_l1 <= x < x_r0 and y >= mid_y:
                    px = sakura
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
        para_num_val = ""
        if para_ref:
            para_num_match = _PARA_NUM_RE.search(para_ref)
            if para_num_match:
                para_num_val = para_num_match.group(1)
                para_badge_html = (
                    f'<button type="button" class="para-ref-badge" '
                    f'data-jump-para="{escape(para_num_val, quote=True)}">'
                    f"定位: {escape(para_ref)}</button>"
                )
            else:
                para_badge_html = f'<span class="para-ref-badge">定位: {escape(para_ref)}</span>'
        quote_btn_html = ""
        if quiz_id in ("en_read", "en_listen", "jp_read", "jp_dlg"):
            q_lang_kind = "jp" if is_jp_quiz else "en"
            q_sub_kind = "jp_quote" if is_jp_quiz else "en_quote"
            explicit_quote = str(q.get("evidence_quote") or q.get("quote") or "").strip()
            quote_note = str(q.get("explanation_cn") or "").strip()
            quote_btn_html = (
                f'<button type="button" class="tool-toggle quote-bookmark-btn" '
                f'data-quote-kind="{q_lang_kind}" '
                f'data-quote-sub-kind="{q_sub_kind}" '
                f'data-quote-id="{escape(f"{quiz_id}_{q_idx}", quote=True)}" '
                f'data-quote-para="{escape(para_num_val, quote=True)}" '
                f'data-quote-ref="{escape(explicit_quote, quote=True)}" '
                f'data-quote-note="{escape(quote_note, quote=True)}" '
                f'data-quote-prompt="{escape(q_tag or ("定位句" if is_jp_quiz else "Evidence Quote"), quote=True)}">'
                f"+ 收藏定位句到复习</button>"
            )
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
            f'<div class="quiz-feedback-ref">{para_badge_html}{quote_btn_html}</div>'
            if (para_badge_html or quote_btn_html)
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


APP_SCRIPT_MODULES: tuple[str, ...] = (
    "00_boot_nav.js",
    "10_cloud_sync.js",
    "20_today.js",
    "25_review.js",
    "30_grader.js",
    "40_english.js",
    "50_japanese.js",
    "60_news_init.js",
)

APP_STYLE_FILES: tuple[str, ...] = (
    "00_tokens_base.css",
    "10_shell_layout.css",
    "20_today_review.css",
    "30_study_english.css",
    "40_japanese_news.css",
)


def _ordered_asset_files(base: Path, preferred: tuple[str, ...], pattern: str) -> list[Path]:
    if not base.is_dir():
        return []
    found = {p.name: p for p in sorted(base.glob(pattern)) if p.is_file()}
    ordered = [found.pop(name) for name in preferred if name in found]
    ordered.extend(found[name] for name in sorted(found))
    return ordered


def load_app_script(
    modules_dir: Path | None = None,
    module_order: tuple[str, ...] = APP_SCRIPT_MODULES,
) -> str:
    web_assets = Path(__file__).resolve().parent.parent / "web_assets"
    base = modules_dir or (web_assets / "modules")
    module_files = _ordered_asset_files(base, module_order, "*.js")
    if not module_files:
        legacy = web_assets / "app.js"
        if legacy.is_file():
            return legacy.read_text(encoding="utf-8")
        raise FileNotFoundError(
            f"No frontend JS modules found in {base} and legacy fallback {legacy} does not exist."
        )
    body = "\n".join(p.read_text(encoding="utf-8") for p in module_files)
    return f'(() => {{\n"use strict";\n{body}\n}})();\n'


def load_app_style(
    styles_dir: Path | None = None,
    style_order: tuple[str, ...] = APP_STYLE_FILES,
) -> str:
    web_assets = Path(__file__).resolve().parent.parent / "web_assets"
    base = styles_dir or (web_assets / "styles")
    style_files = _ordered_asset_files(base, style_order, "*.css")
    if not style_files:
        legacy = web_assets / "style.css"
        if legacy.is_file():
            return legacy.read_text(encoding="utf-8")
        raise FileNotFoundError(
            f"No frontend CSS modules found in {base} and legacy fallback {legacy} does not exist."
        )
    return "".join(p.read_text(encoding="utf-8") for p in style_files)
