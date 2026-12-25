from __future__ import annotations

import json
from collections import defaultdict
from html import escape
from typing import Any

from ..translation import contains_japanese
from ..util import truncate
from .helpers import (
    CATEGORY_LABELS,
    CATEGORY_ORDER,
    _change_class,
    _local_time,
    _number,
    _percent,
    sanitize_url,
)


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
