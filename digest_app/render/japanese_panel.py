from __future__ import annotations

import hashlib
import json
import random
from html import escape
from typing import Any

from ..ai_study import shuffle_mcq_batch_balanced
from ..fallback_banks import JAPANESE_WEEK_CURRICULUM, resolve_jp_stage
from .helpers import _quiz_html, _subtab_next_cta_html, _svg_icon


def _japanese_cheat_drawer_html(week: int, stage: dict[str, Any] | None = None) -> str:
    cur = JAPANESE_WEEK_CURRICULUM.get(week, JAPANESE_WEEK_CURRICULUM[1])
    tier = str((stage or {}).get("tier") or "N5").strip() or "N5"
    stage_label = str((stage or {}).get("label") or cur["label"]).strip()
    return f"""
    <details class="jp-cheat-drawer" id="jp-cheat-drawer">
      <summary>
        <span>{escape(tier)} 助词意象 &amp; 动词变形速查抽屉</span>
        <span class="badge-tag">{escape(stage_label)}</span>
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
            <span>三类：する / 来る(くる) ｜ 二类：词尾为 いる / える（常见例外 7 词：帰る(かえる)・走る(はしる)・入る(はいる)・切る(きる)・知る(しる)・要る(いる)・滑る(すべる) 属一类）｜ 一类：其余全部う段词尾（否定例外：ある → ない）。</span>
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
          <div class="cheat-formula" style="margin-top:10px;">
            <strong>形容词并列：</strong>
            <span>い形去い+くて（広くて静か）／な形词干+で（賑やかで便利）｜ 好恶比较：〜が好き/上手/欲しい（对象用 が）、AはBより〜 / 〜のほうが〜 / 一番〜 ｜ 因果转折：〜から（因为）、〜ですが（但是）</span>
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
      <div class="split-study-layout">
        <div class="split-pane-source">
          <div id="jp-reading-box" class="jp-reading-box hide-ruby" lang="ja">
            {info_html}
            <p class="jp-reading-body">{body_html}</p>
          </div>
          {trans_html}
        </div>
        <div class="split-pane-work">
          {qs_html}
        </div>
      </div>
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
                <div class="quiz-feedback-ref">
                  <button type="button" class="tool-toggle quote-bookmark-btn"
                          data-quote-kind="jp"
                          data-quote-sub-kind="jp_quote"
                          data-quote-id="jp_qr_{idx}"
                          data-quote-ref="{escape(f"{prompt_jp} → {opts[ans_idx] if 0 <= ans_idx < len(opts) else ''}", quote=True)}"
                          data-quote-note="{escape(str(item.get('explanation_cn', '')).strip(), quote=True)}"
                          data-quote-prompt="{escape(prompt_cn or '即时应答定位句', quote=True)}">+ 收藏定位句到复习</button>
                </div>
              </div>
            </div>
            """
        )
    return "".join(cards)


def _extract_jp_kana_from_segments(segments: Any, fallback: str = "") -> str:
    if isinstance(segments, list) and segments:
        parts: list[str] = []
        for seg in segments:
            if not isinstance(seg, dict):
                continue
            ruby = str(seg.get("ruby", "")).strip()
            text = str(seg.get("text", "")).strip()
            parts.append(ruby or text)
        joined = "".join(parts).strip()
        if joined:
            return joined
    return str(fallback or "").strip()


def _jp_shadow_tray_html(
    shadow_id: str,
    ref_jp: str,
    ref_kana: str = "",
    audio_path: str = "",
) -> str:
    sid = escape(shadow_id, quote=True)
    ref_attr = escape(ref_jp, quote=True)
    kana_attr = escape(ref_kana, quote=True)
    audio_attr = f' data-jp-shadow-audio-src="{escape(audio_path, quote=True)}"' if audio_path else ""
    return (
        f'<div class="jp-shadow-tray" data-jp-shadow-tray="{sid}" hidden>'
        f'  <div class="jp-shadow-timer" data-jp-shadow-timer="{sid}" hidden>'
        f'    <div class="en-repeat-timer-head">'
        f'      <span>跟读录音中（建议 15–30 秒，30 秒自动停止）</span>'
        f'      <strong data-jp-shadow-sec="{sid}">0.0s / 30.0s</strong>'
        f'    </div>'
        f'    <div class="en-repeat-timer-track">'
        f'      <div class="en-repeat-timer-fill jp-shadow-timer-fill" data-jp-shadow-fill="{sid}" style="width:0%"></div>'
        f'    </div>'
        f'  </div>'
        f'  <audio class="en-repeat-playback jp-shadow-playback" data-jp-shadow-playback="{sid}" controls preload="metadata" playsinline hidden></audio>'
        f'  <div class="action-row jp-shadow-actions">'
        f'    <button class="tts-btn jp-shadow-compare-btn" type="button" data-jp-shadow-compare="{sid}"{audio_attr} data-jp-shadow-ref="{ref_attr}" hidden>{_svg_icon("speaker", 14)}<span>对比原声</span></button>'
        f'    <button class="tool-toggle pron-eval-btn jp-shadow-eval-btn" type="button" data-jp-shadow-eval="{sid}" data-jp-shadow-ref="{ref_attr}" data-jp-shadow-kana="{kana_attr}" hidden>AI 诊错</button>'
        f'  </div>'
        f'  <div class="pron-panel jp-shadow-result" data-jp-shadow-result="{sid}" hidden></div>'
        f'</div>'
    )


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
        shadow_id = f"dlg_{line_idx}"
        line_kana = str(line.get("kana", "")).strip() or _extract_jp_kana_from_segments(line.get("segments"))
        lines_html.append(
            f"""
            <div class="jp-line{alt_cls}" data-dlg-line="{line_idx}">
              <div class="jp-line-main">
                <span class="speaker-badge">{escape(speaker)}</span>
                <div class="jp-text" lang="ja">{segs_html_str}</div>
                <div class="jp-line-actions">
                  <button class="tts-mini" type="button" data-dlg-line="{line_idx}"{audio_attr} data-tts-text="{escape(jp_plain, quote=True)}" data-tts-rate="1.0" title="朗读此句" aria-label="朗读此句">{_svg_icon("speaker", 15)}</button>
                  <button class="tool-toggle jp-shadow-rec-btn" type="button" data-jp-shadow-rec="{shadow_id}" aria-pressed="false" title="跟读录音（15–30秒）">跟读</button>
                </div>
              </div>
              <div class="jp-cn" hidden>{escape(str(line.get('cn', '')))}</div>
              <div class="jp-note" hidden>{escape(str(line.get('note_cn', '')))}</div>
              {_jp_shadow_tray_html(shadow_id, jp_plain, line_kana, audio_path)}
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
        polite_kana = str(jp_item.get("polite_kana", ""))
        trans_audio = str(jp_item.get("audio_path", "")).strip()
        trans_attr = (
            f' data-audio-src="{escape(trans_audio, quote=True)}"'
            if trans_audio
            else ""
        )
        tr_shadow_id = f"tr_{idx}"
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
                <div class="phon-audio-btns">
                  <button class="tts-btn" type="button"{trans_attr} data-tts-text="{escape(polite_jp, quote=True)}" data-tts-rate="1.0">
                    {_svg_icon("speaker", 14)}<span>听参考发音</span>
                  </button>
                  <button class="tool-toggle jp-shadow-rec-btn" type="button" data-jp-shadow-rec="{tr_shadow_id}" aria-pressed="false" title="跟读录音（15–30秒）">跟读录音</button>
                </div>
              </div>
              {_jp_shadow_tray_html(tr_shadow_id, polite_jp, polite_kana, trans_audio)}
              <div class="prompt-stage">
                <p class="prompt-cn">{escape(str(jp_item.get('cn_prompt', '')))}</p>
              </div>
              <textarea class="draft-box" lang="ja" data-draft-key="today_jp_{idx}" rows="2"
                        placeholder="收起提示后凭记忆手打日文（假名或汉字皆可）..."></textarea>
              <div class="action-row">
                <button class="copy-btn jp-grade-btn" type="button"
                        data-jp-grade-idx="{idx}"
                        data-cn-prompt="{escape(str(jp_item.get('cn_prompt', '')), quote=True)}"
                        data-ref-jp="{escape(polite_jp, quote=True)}">{_svg_icon("spark", 14)}<span>AI 批改</span></button>
                <span class="copy-status" data-jp-grade-status="{idx}"></span>
              </div>
              <div class="trans-decision-row" data-trans-decision-row="jp_{idx}" role="group" aria-label="自查后打卡或加入复习">
                <button class="tool-toggle trans-decision-btn" type="button" data-trans-mode="jp" data-trans-idx="{idx}" data-trans-action="checkin">秒答掌握 · 仅打卡</button>
                <button class="tool-toggle trans-decision-btn" type="button" data-trans-mode="jp" data-trans-idx="{idx}" data-trans-action="review_4d">想巩固 · 4天后复习</button>
                <button class="tool-toggle trans-decision-btn" type="button" data-trans-mode="jp" data-trans-idx="{idx}" data-trans-action="review_1d">加入明日复习</button>
                <span class="copy-status" data-jp-decision-status="{idx}"></span>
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
            <p class="scene-sub">先盲听对话并完成下方题目，再展开逐句原文核对。</p>
          </div>
        </div>

        <div class="jp-toolbar">
          <button class="tts-btn" type="button"{playlist_attr} data-tts-text="{escape(full_jp_text, quote=True)}" data-tts-rate="1.0">{_svg_icon("speaker", 14)}<span>全文朗读</span></button>
          <button class="tts-btn" type="button"{playlist_attr} data-tts-text="{escape(full_jp_text, quote=True)}" data-tts-rate="0.8">{_svg_icon("slow", 14)}<span>0.8x 慢速</span></button>
        </div>

        {_quiz_html('jp_dlg', '内容理解自测', dlg.get('questions') or [])}

        <details class="reveal-box jp-dialogue-reveal" id="jp-dialogue-reveal">
          <summary>盲听完成后展开：对话原文 / 假名注音 / 中文与助词解析</summary>
          {f'<p class="muted-note" style="margin:6px 0 8px;">{escape(str(dlg.get("level", jp_level)))} · {escape(str(dlg.get("scene_cn", "")))}</p>' if dlg.get("scene_cn") else ""}
          <div class="jp-toolbar" style="margin-top:8px;">
            <button class="tool-toggle active" type="button" id="toggle-ruby">假名注音：开</button>
            <button class="tool-toggle" type="button" id="toggle-jp-cn">中文与语法提示：关</button>
          </div>
          <p class="pron-note jp-shadow-support-note" data-jp-shadow-support-note hidden>当前浏览器不支持录音（MediaRecorder 不可用），仍可点击喇叭播放原声并口头跟读。</p>

          <div id="jp-dialogue-box" class="jp-dialogue-box">
            {''.join(lines_html)}
          </div>

          <div class="sub-section">
            <h3>核心助词速记</h3>
            <div class="particle-grid">{particles_html}</div>
          </div>
        </details>
      </section>
        """
    )
    vocab_section_html = (
        f"""
      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>文字 · 词汇</h2>
            <p class="scene-sub">汉字读音与语境选词。</p>
          </div>
          <span class="quiz-score" data-quiz-score="jp_voca">0 / {len(vocab_items)}</span>
        </div>
        {_jp_vocab_html(vocab_items)}
      </section>
        """
        if vocab_items
        else ""
    )
    stage_tier = str(stage.get("tier") or "N5").strip()
    is_n4_plus = stage_tier in ("N4", "N3")
    drill_filter_buttons_html = (
        """
              <button class="option-button" type="button" data-drill-week="n4_pot_vol">N4 可能/意志</button>
              <button class="option-button" type="button" data-drill-week="n4_ba">N4 ば条件</button>
              <button class="option-button" type="button" data-drill-week="n4_pass_caus">N4 被动/使役</button>
              <button class="option-button active" type="button" data-drill-week="n4_mix">N4 混合综合</button>
        """
        if is_n4_plus
        else f"""
              <button class="option-button{' active' if week == 1 else ''}" type="button" data-drill-week="1">W1 礼貌体</button>
              <button class="option-button{' active' if week == 2 else ''}" type="button" data-drill-week="2">W2 形容词4变</button>
              <button class="option-button{' active' if week == 3 else ''}" type="button" data-drill-week="3">W3 动词分类+て形</button>
              <button class="option-button{' active' if week == 4 else ''}" type="button" data-drill-week="4">W4 混合综合</button>
        """
    )
    return f"""
    <div class="subtab-strip jp-subtab-segmented" role="tablist" aria-label="Japanese sections" data-subtab-group="japanese">
      <button class="option-button active" type="button" data-subtab-group="japanese" data-subtab-key="jp_read" aria-selected="true">词汇·读解</button>
      <button class="option-button" type="button" data-subtab-group="japanese" data-subtab-key="jp_grammar" aria-selected="false">语法·拼句</button>
      <button class="option-button" type="button" data-subtab-group="japanese" data-subtab-key="jp_output" aria-selected="false">变形·造句</button>
      <button class="option-button" type="button" data-subtab-group="japanese" data-subtab-key="jp_listen" aria-selected="false">听解·辨音</button>
    </div>

    <div class="jp-readiness-banner" id="jp-readiness-banner" hidden></div>
    {_japanese_cheat_drawer_html(week, stage=stage)}

    <div data-subtab-panel="japanese" data-subtab-key="jp_read">
      {vocab_section_html}
      {_jp_reading_html(reading_item)}
      {_subtab_next_cta_html("japanese", "jp_read")}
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
      {_subtab_next_cta_html("japanese", "jp_grammar")}
    </div>

    <div data-subtab-panel="japanese" data-subtab-key="jp_output" hidden>
      <section class="section-band">
        <div class="section-heading">
          <div>
            <h2>3 秒变形反射刷题</h2>
            <p class="scene-sub">刷满 1 轮（10 题）即完成今日打卡，错题自动加回末尾重刷；下方档位为可选专项筛选。</p>
          </div>
          <span class="quiz-score" id="jp-drill-daily-stat">今日已刷 0 题</span>
        </div>
        <details class="jp-cheat-sheet">
          <summary>▶ 动词 / 形容词分类与变形 3 秒速查小抄</summary>
          <div class="jp-cheat-body">
            <p class="jp-cheat-item"><strong>动词 3 秒分三类：</strong>三类 2 个（する / くる）→ 非 る 结尾 100% 一类 → る 结尾看前音（a/u/o 段一类，i/e 段多为二类，N5 例外 7 词：帰る(かえる)・走る(はしる)・入る(はいる)・切る(きる)・知る(しる)・要る(いる)・滑る(すべる)）。</p>
            <p class="jp-cheat-item"><strong>动词变形速查：</strong>二类去 る + ます/ない/て；一类变 い段+ます、あ段+ない（う→わ、例外：ある→ない）；三类 します/しない/して、きます/こない/きて。</p>
            <p class="jp-cheat-item" style="margin-bottom:4px;"><strong>て形 4 口诀：</strong></p>
            <ul class="jp-cheat-list">
              <li>う・つ・る → って</li>
              <li>ぬ・ぶ・む → んで</li>
              <li>く → いて / ぐ → いで（例外：行く → 行って）</li>
              <li>す → して</li>
            </ul>
            <p class="jp-cheat-item"><strong>形容词速查：</strong>い形容词去 い + くない / かった / くなかった / くて（例外 いい→よい）；な形容词词干不动 + な / じゃない / だった / で（伪 い 例外 3 词：きれい・有名(ゆうめい)・嫌い(きらい)）。</p>
          </div>
        </details>
        <div id="jp-conjugation-drill" class="drill-box">
          <div class="drill-controls">
            <div class="subtab-strip" style="margin:0;">
              {drill_filter_buttons_html}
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
          <p class="pron-note jp-shadow-support-note" data-jp-shadow-support-note hidden>当前浏览器不支持录音（MediaRecorder 不可用），仍可点击「听参考发音」跟读练习。</p>
          {''.join(jp_cards)}
        </div>
      </section>
      {_subtab_next_cta_html("japanese", "jp_output")}
    </div>

    <div data-subtab-panel="japanese" data-subtab-key="jp_listen" hidden>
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
      {_subtab_next_cta_html("japanese", "jp_listen")}
    </div>
    """
