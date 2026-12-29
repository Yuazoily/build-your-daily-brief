from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any

from .ai_study import fallback_study_pack
from .audio_gen import _atomic_write_bytes
from .fallback_banks import JP_ADJ_BANK, JP_VERB_BANK, resolve_jp_stage
from .learning import learning_history_items
from .render import (
    APP_SCRIPT_MODULES,
    APP_STYLE_FILES,
    CATEGORY_LABELS,
    CATEGORY_ORDER,
    DAILY_TASKS,
    EN_BUG_CHECKLIST,
    LOGGER,
    PWA_ICON_SVG,
    TASK_JUMP_TARGETS,
    _BUILD_VER_SANITIZE_RE,
    _atomic_write,
    _blanks_html,
    _en_sentence_builder_html,
    _english_panel_html,
    _japanese_cheat_drawer_html,
    _japanese_panel_html,
    _jp_builder_html,
    _jp_cloze_html,
    _jp_quick_response_html,
    _jp_reading_html,
    _jp_vocab_html,
    _learning_item_html,
    _listen_and_repeat_html,
    _make_pwa_icon_png,
    _market_html,
    _news_html,
    _quiz_html,
    _reading_passage_html,
    _render_chunk_cards,
    _render_jp_ruby_segments,
    _review_panel_html,
    _speaking_interview_html,
    _today_panel_html,
    _word_completion_html,
    jp_phonetics_target_slots,
    load_app_script,
    load_app_style,
    sanitize_url,
)


_WEB_ASSETS_DIR = Path(__file__).resolve().parent / "web_assets"
_WEB_STYLES_DIR = _WEB_ASSETS_DIR / "styles"
_WEB_MODULES_DIR = _WEB_ASSETS_DIR / "modules"
_SYNC_MERGE_PATH = Path(__file__).resolve().parent.parent / "functions" / "_lib" / "sync_merge.js"
STYLE_CSS = load_app_style(_WEB_STYLES_DIR, style_order=APP_STYLE_FILES)
SCRIPT_JS = load_app_script(_WEB_MODULES_DIR, module_order=APP_SCRIPT_MODULES)
_JP_VERB_BANK_JSON = json.dumps(list(JP_VERB_BANK), ensure_ascii=False).replace("</", "<\\/")
_JP_ADJ_BANK_JSON = json.dumps(list(JP_ADJ_BANK), ensure_ascii=False).replace("</", "<\\/")


def _build_sync_merge_iife(source: str) -> str:
    stripped = re.sub(r"(?m)^export\s+", "", source).replace("</", "<\\/")
    return (
        "(function(global){\n"
        f"{stripped}\n"
        "global.__SYNC_MERGE__ = { "
        "parseTs: parseTs, "
        "mergeDailyProgress: mergeDailyProgress, "
        "computeEnInputProgress: computeEnInputProgress, "
        "computeEnBuilderProgress: computeEnBuilderProgress, "
        "gradeJpBuilderOrder: gradeJpBuilderOrder, "
        "computeToeflBandProfile: computeToeflBandProfile, "
        "shiftIsoDate: shiftIsoDate, "
        "daysBetweenIsoDates: daysBetweenIsoDates, "
        "initFsrsState: initFsrsState, "
        "previewFsrsIntervals: previewFsrsIntervals, "
        "scheduleFsrsCard: scheduleFsrsCard, "
        "archiveReviewCard: archiveReviewCard, "
        "relearnReviewCard: relearnReviewCard, "
        "getEffectiveReviewReps: getEffectiveReviewReps, "
        "compareReviewCards: compareReviewCards, "
        "mergeReviewCard: mergeReviewCard, "
        "mergeReviewCardLists: mergeReviewCardLists, "
        "escapeAnkiTsvField: escapeAnkiTsvField, "
        "buildAnkiTsv: buildAnkiTsv, "
        "resolveCardType: resolveCardType, "
        "resolveCardSubKind: resolveCardSubKind, "
        "cleanMcqReference: cleanMcqReference, "
        "recoverLegacyJpVocabOptions: recoverLegacyJpVocabOptions "
        "};\n"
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
    external_tasks: dict[str, Any] | None = None,
) -> str:
    pack = study_pack or fallback_study_pack(run_date)
    build_ver = build_version if build_version is not None else _resolve_build_version(run_date)
    v_q = escape(build_ver, quote=True)
    generated_time = datetime.now().astimezone().strftime("%H:%M")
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
    from .render.today_review import resolve_external_tasks

    resolved_ext_tasks = resolve_external_tasks(external_tasks)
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
            "external_tasks": resolved_ext_tasks,
            "demo_mode": bool(demo_mode),
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
  <meta name="theme-color" content="#ffffff" id="meta-theme-color">
  <meta name="apple-mobile-web-app-capable" content="yes">
  <meta name="mobile-web-app-capable" content="yes">
  <meta name="apple-mobile-web-app-status-bar-style" content="default">
  <meta name="apple-mobile-web-app-title" content="Daily Brief">
  <meta name="build-version" content="{v_q}">
  <meta name="robots" content="{robots_content}">
  <link rel="manifest" href="{manifest_href}">
  <link rel="icon" type="image/svg+xml" href="{icon_svg_href}">
  <link rel="apple-touch-icon" sizes="180x180" href="{apple_icon_href}">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Newsreader:ital,opsz,wght@0,6..72,400..600;1,6..72,400&family=Noto+Sans+JP:wght@400;500;600;700&family=Noto+Sans+SC:wght@400;500;600;700&display=swap">
  <title>Daily Brief · {escape(run_date)}</title>
  <link rel="stylesheet" href="{resolved_style}">
</head>
<body>
{demo_ribbon_html}  <div class="app-shell">
    <div class="site-header">
      <header class="topbar">
        <div class="topbar-brand">
          <span class="brand-mark" aria-hidden="true">DB</span>
          <div class="brand-copy">
            <h1>Daily Brief</h1>
            <p class="topbar-meta"><span class="nowrap">{escape(run_date)}</span> · <span class="nowrap">Updated {escape(generated_time)}</span></p>
          </div>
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
        <div class="sidebar-subnav" aria-label="快速直达">
          <div class="sidebar-subnav-group">
            <div class="sidebar-subnav-label">English</div>
            <button class="sidebar-subbtn" type="button" data-sidebar-tab="english" data-sidebar-subtab="reading" data-sidebar-task="en_reading"><span class="sidebar-dot" aria-hidden="true"></span><span>阅读与补全</span></button>
            <button class="sidebar-subbtn" type="button" data-sidebar-tab="english" data-sidebar-subtab="listen" data-sidebar-task="en_listen"><span class="sidebar-dot" aria-hidden="true"></span><span>听力精练</span></button>
            <button class="sidebar-subbtn" type="button" data-sidebar-tab="english" data-sidebar-subtab="en_output" data-sidebar-task="en_output"><span class="sidebar-dot" aria-hidden="true"></span><span>连词与写作</span></button>
            <button class="sidebar-subbtn" type="button" data-sidebar-tab="english" data-sidebar-subtab="speaking" data-sidebar-task="en_speaking"><span class="sidebar-dot" aria-hidden="true"></span><span>口语跟读</span></button>
            <button class="sidebar-subbtn" type="button" data-sidebar-tab="english" data-sidebar-subtab="extensive"><span class="sidebar-dot is-optional" aria-hidden="true"></span><span>拓展泛读</span></button>
          </div>
          <div class="sidebar-subnav-group">
            <div class="sidebar-subnav-label">Japanese</div>
            <button class="sidebar-subbtn" type="button" data-sidebar-tab="japanese" data-sidebar-subtab="jp_read" data-sidebar-task="jp_read"><span class="sidebar-dot" aria-hidden="true"></span><span>词汇·读解</span></button>
            <button class="sidebar-subbtn" type="button" data-sidebar-tab="japanese" data-sidebar-subtab="jp_grammar" data-sidebar-task="jp_grammar"><span class="sidebar-dot" aria-hidden="true"></span><span>语法·拼句</span></button>
            <button class="sidebar-subbtn" type="button" data-sidebar-tab="japanese" data-sidebar-subtab="jp_output" data-sidebar-task="jp_output"><span class="sidebar-dot" aria-hidden="true"></span><span>变形·造句</span></button>
            <button class="sidebar-subbtn" type="button" data-sidebar-tab="japanese" data-sidebar-subtab="jp_listen" data-sidebar-task="jp_listen"><span class="sidebar-dot" aria-hidden="true"></span><span>听解·辨音</span></button>
          </div>
        </div>
        <div class="topbar-utility">
          <button class="theme-toggle-btn" id="theme-toggle-btn" type="button" aria-label="切换深浅主题" aria-pressed="false">
            <svg class="theme-ico theme-ico-sun" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/></svg>
            <svg class="theme-ico theme-ico-moon" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>
            <span class="theme-toggle-label">浅色</span>
          </button>
          <span class="live" id="cloud-sync-pill">Daily study hub</span>
        </div>
      </header>
    </div>
    <main class="app">
      <section id="panel-today" class="panel" role="tabpanel">
        {_today_panel_html(run_date, pack, yesterday_pack, external_tasks=resolved_ext_tasks)}
      </section>
      <section id="panel-review" class="panel" role="tabpanel" hidden>
        {_review_panel_html(run_date)}
      </section>
      <section id="panel-english" class="panel" role="tabpanel" hidden>
        {_english_panel_html(learning_snapshot, pack, external_tasks=resolved_ext_tasks)}
      </section>
      <section id="panel-japanese" class="panel" role="tabpanel" hidden>
        {_japanese_panel_html(run_date, pack)}
      </section>
      <section id="panel-news" class="panel" role="tabpanel" hidden data-news-lang="zh">
        {_market_html(market_snapshot)}
        {_news_html(articles, news_takeaways=news_takeaways)}
      </section>
    </main>
  </div>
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
    external_tasks: dict[str, Any] | None = None,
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
        external_tasks=external_tasks,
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
                "background_color": "#ffffff",
                "theme_color": "#ffffff",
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
        "  Content-Security-Policy: default-src 'self'; script-src 'self' https://static.cloudflareinsights.com; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; img-src 'self' data: https:; media-src 'self' blob: https:; connect-src 'self' https://cloudflareinsights.com; font-src 'self' data: https://fonts.gstatic.com; object-src 'none'; base-uri 'self'; frame-ancestors 'none'\n"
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
    _atomic_write(
        output_dir / "404.html",
        "<!doctype html>\n"
        '<html lang="zh-CN">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width,initial-scale=1">\n'
        '  <meta name="robots" content="noindex,nofollow">\n'
        "  <title>404 · Daily Brief</title>\n"
        "  <style>body{margin:0;padding:48px 20px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:#ffffff;color:#18181b;text-align:center}a{color:#27406b;text-decoration:none;font-weight:600}</style>\n"
        "</head>\n"
        "<body>\n"
        "  <h1>404</h1>\n"
        "  <p>请求的资源不存在或已更新。</p>\n"
        '  <p><a href="/">返回首页 →</a></p>\n'
        "</body>\n"
        "</html>\n",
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
