"""Playwright E2E tests & screenshot capture across desktop, nav boundary, and mobile."""

from __future__ import annotations

import functools
import http.server
import importlib.util
import json
import os
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

DEFAULT_CHROME_PATHS = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
)

VIEWPORTS: tuple[tuple[str, int, int], ...] = (
    ("desktop", 1440, 900),
    ("tablet", 834, 1112),
    ("nav_boundary", 769, 900),
    ("mobile", 390, 844),
)

DEMO_DATE = "2026-12-25"


def find_chrome_executable() -> str | None:
    env_path = os.environ.get("CHROME_EXECUTABLE_PATH", "").strip()
    if env_path:
        return env_path if Path(env_path).is_file() else None
    for candidate in DEFAULT_CHROME_PATHS:
        if Path(candidate).is_file():
            return candidate
    for binary in ("google-chrome", "chromium", "chromium-browser", "chrome"):
        found = shutil.which(binary)
        if found:
            return found
    return None


def _playwright_available() -> bool:
    return importlib.util.find_spec("playwright.sync_api") is not None


def _e2e_prereqs_ready() -> bool:
    return _playwright_available() and find_chrome_executable() is not None


def _resolve_repo_root() -> Path:
    env_root = os.environ.get("DAILY_BRIEF_E2E_ROOT", "").strip()
    if env_root:
        return Path(env_root).resolve()
    return Path(__file__).resolve().parents[2]


def _sanitized_demo_articles(run_date: str) -> list[dict[str, Any]]:
    published = f"{run_date}T06:30:00+08:00"
    specs = [
        (
            "AI与工程",
            "Hacker News Frontpage",
            "https://example.com/ai-1",
            "Zero-Build Web Modules Keep Static Tools Fast",
            "零构建原生模块让静态工具保持轻快",
            "Plain ES modules paired with static hosting deliver predictable startup speed and straightforward maintenance.",
            "原生脚本模块配合静态边缘托管，能够带来稳定的冷启动速度与极低的维护成本。",
            "说明无需重型构建链路也可维护清晰的前端结构。",
            ["zero-build · 零构建", "edge hosting · 边缘托管"],
        ),
        (
            "AI与工程",
            "IEEE Spectrum",
            "https://example.com/ai-2",
            "Compact Local Models Cut Daily Inference Cost",
            "紧凑型本地模型降低日常推理成本",
            "Quantized speech and text pipelines enable offline practice loops on standard laptops.",
            "量化语音与文本流水线让普通笔记本也能离线完成日常练习反馈。",
            "本地与静态演示模式有助于降低高频练习的响应延迟。",
            ["quantization · 量化", "offline loop · 离线闭环"],
        ),
        (
            "全球与经济",
            "BBC World",
            "https://example.com/world-1",
            "Regional Supply Networks Focus on Resilience",
            "区域供应链网络更加重视韧性备份",
            "Manufacturers balance primary hubs with nearby secondary capacity to smooth logistics disruptions.",
            "制造企业正通过主枢纽加区域备线的方式平滑物流波动。",
            "区域再平衡会影响科技硬件供应节奏与汇率预期。",
            ["supply chain · 供应链", "resilience · 韧性"],
        ),
        (
            "科学前沿",
            "Quanta Magazine",
            "https://example.com/sci-1",
            "Spaced Retrieval Strengthens Long-Term Recall",
            "间隔检索练习显著强化长期记忆提取",
            "Delayed active recall outperforms marathon rereading across controlled memory trials.",
            "对照记忆实验显示，带时间间隔的主动检索远胜连续被动重读。",
            "解释了间隔复习队列在语言输出巩固中的有效性。",
            ["spaced recall · 间隔检索", "memory · 记忆巩固"],
        ),
        (
            "日本动态",
            "ITmedia AI+",
            "https://example.com/jp-1",
            "日本の大学で語学とプログラミングの反復演習が拡大",
            "日本高校扩大外语与编程的循环反馈练习",
            "誤答分析と再テストを組み合わせた演習設計が工学部の授業で導入されている。",
            "日本多所工学部课程引入结合错因分析与同类复测的练习机制。",
            "提供地道日语技术阅读语境并展示教学实践趋势。",
            ["演習 · 练习课", "誤答分析 · 错因分析"],
        ),
        (
            "日本动态",
            "Nippon.com",
            "https://example.com/jp-2",
            "Multilingual Campus Portals Streamline Student Services",
            "多语言校园门户简化国际学生日常事务流程",
            "Universities unify transit guides, registration schedules, and study calendars in mobile web apps.",
            "多所高校将交通指引、注册日程与学习日历整合进移动端网页门户。",
            "有助于积累校园实用日语表达并了解本地服务变化。",
            ["campus portal · 校园门户", "schedule · 日程"],
        ),
    ]
    articles: list[dict[str, Any]] = []
    for i, (cat, src, url, en_t, zh_t, en_s, zh_s, why, terms) in enumerate(specs, start=1):
        articles.append(
            {
                "id": i,
                "url_key": f"e2e-demo-{i}",
                "title_key": f"e2e-title-{i}",
                "category": cat,
                "source": src,
                "url": url,
                "published_at": published,
                "title": en_t,
                "original_title": en_t,
                "display_title": zh_t,
                "translated_title": zh_t,
                "summary": en_s,
                "original_summary": en_s,
                "display_summary": zh_s,
                "translated_summary": zh_s,
                "why_it_matters": why,
                "key_terms": terms,
            }
        )
    return articles


def _sanitized_demo_market(run_date: str) -> dict[str, Any]:
    return {
        "as_of": f"{run_date} 07:00 CST (E2E Demo)",
        "macro": {
            "usd_cny": {"label": "美元/人民币", "price": 7.2185, "change_percent": -0.14},
            "jpy100_cny": {"label": "100日元/人民币", "price": 4.7120, "change_percent": 0.36},
            "sp500": {"label": "标普 500", "price": 6042.50, "change_percent": 0.62},
            "nasdaq": {"label": "纳斯达克", "price": 19845.10, "change_percent": 0.88},
        },
    }


def _sanitized_demo_learning(run_date: str) -> dict[str, Any]:
    return {
        "date": run_date,
        "listening_minutes": 3,
        "reading_minutes": 12,
        "listening": {
            "title": "Building Listening Fluency Through Verb-Noun Chunks",
            "source": "Daily Brief Demo Audio",
            "level": "B2",
            "minutes": 3,
            "url": "https://example.com/listening-primary",
            "media_type": "audio",
            "has_transcript": True,
        },
        "listening_options": [
            {
                "title": "Building Listening Fluency Through Verb-Noun Chunks",
                "source": "Daily Brief Demo Audio",
                "level": "B2",
                "minutes": 3,
                "url": "https://example.com/listening-primary",
                "media_type": "audio",
                "has_transcript": True,
            },
            {
                "title": "How spaced repetition strengthens memory",
                "source": "TED-Ed (YouTube)",
                "level": "B2",
                "minutes": 5,
                "url": "https://example.com/listening-ext-1",
                "media_type": "video",
            },
        ],
        "reading_options": [
            {
                "title": "How active recall turns passive reading into durable fluency",
                "source": "The Conversation",
                "level": "B2-C1",
                "url": "https://example.com/reading-ext-1",
                "summary": "A concise academic explainer on why retrieval practice beats rereading.",
            }
        ],
    }


def build_demo_bundle(repo_root: Path, output_dir: Path, demo_date: str = DEMO_DATE) -> Path:
    """Build a static demo bundle into output_dir from repo_root."""
    output_dir = output_dir.resolve()
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    build_demo_script = repo_root / "scripts" / "build_demo.py"
    if build_demo_script.is_file():
        subprocess.run(
            [
                sys.executable,
                str(build_demo_script),
                "--output",
                str(output_dir),
                "--date",
                demo_date,
                "--skip-audio",
            ],
            cwd=str(repo_root),
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        return output_dir / "index.html"

    # Fallback for repos without scripts/build_demo.py (e.g. private repo):
    # import digest_app from repo_root in a clean sys.path slot.
    repo_str = str(repo_root)
    added = False
    if repo_str not in sys.path:
        sys.path.insert(0, repo_str)
        added = True
    try:
        from digest_app.ai_study import fallback_study_pack
        from digest_app.local_site import write_local_site

        study_pack = fallback_study_pack(demo_date, japanese_level="N5-starter", japanese_week=1)
        study_pack["source"] = "demo"
        takeaways = [
            "轻量级原生脚本模块继续降低静态效率工具的冷启动与维护成本。",
            "区域供应链备份与汇率波动持续影响跨国学习与技术服务成本。",
            "间隔检索练习结合实时反馈可显著提升语言输出记忆保持率。",
        ]
        index_path = write_local_site(
            output_dir.parent,
            output_dir.name,
            demo_date,
            _sanitized_demo_articles(demo_date),
            _sanitized_demo_market(demo_date),
            _sanitized_demo_learning(demo_date),
            study_pack=study_pack,
            news_takeaways=takeaways,
            asset_base="./",
            demo_mode=True,
            demo_wizard_url="./wizard/",
        )
    finally:
        if added and repo_str in sys.path:
            sys.path.remove(repo_str)

    wizard_src = repo_root / "docs" / "wizard"
    if not wizard_src.is_dir():
        sibling_wizard = repo_root.parent / "build-your-daily-brief" / "docs" / "wizard"
        if sibling_wizard.is_dir():
            wizard_src = sibling_wizard
    if wizard_src.is_dir():
        shutil.copytree(wizard_src, output_dir / "wizard")
    return index_path


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path.split("?", 1)[0] == "/favicon.ico":
            target = Path(self.directory) / "favicon.ico"
            if not target.is_file():
                self.send_response(204)
                self.end_headers()
                return
        super().do_GET()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


class _ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


@contextmanager
def serve_directory(directory: Path, port: int = 0) -> Iterator[str]:
    handler = functools.partial(_QuietHandler, directory=str(directory))
    server = _ThreadingHTTPServer(("127.0.0.1", port), handler)
    actual_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{actual_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def capture_screenshots(
    repo_root: Path,
    screenshots_dir: Path,
    *,
    port: int = 0,
    demo_date: str = DEMO_DATE,
) -> list[Path]:
    """Capture the 5 sanitized showcase PNGs into screenshots_dir."""
    from playwright.sync_api import sync_playwright

    chrome_path = find_chrome_executable()
    if not chrome_path:
        raise RuntimeError("Chrome executable not found; cannot capture screenshots.")

    screenshots_dir = screenshots_dir.resolve()
    screenshots_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    with tempfile.TemporaryDirectory(prefix="daily_brief_ss_") as tmp:
        bundle_dir = Path(tmp) / "site"
        build_demo_bundle(repo_root, bundle_dir, demo_date=demo_date)
        with serve_directory(bundle_dir, port=port) as base_url:
            pw = sync_playwright().start()
            browser = pw.chromium.launch(
                executable_path=chrome_path,
                headless=True,
                args=[
                    "--use-fake-device-for-media-stream",
                    "--use-fake-ui-for-media-stream",
                ],
            )
            try:
                # Desktop screenshots (1440x900)
                ctx = browser.new_context(viewport={"width": 1440, "height": 900})
                page = ctx.new_page()
                page.goto(f"{base_url}/", wait_until="networkidle")
                for idx in range(3):
                    page.locator(".daily-check").nth(idx).check()
                page.wait_for_timeout(150)

                out_today = screenshots_dir / "desktop-today.png"
                page.screenshot(path=str(out_today), full_page=False)
                written.append(out_today)

                for tab_key, filename in (
                    ("english", "desktop-english.png"),
                    ("japanese", "desktop-japanese.png"),
                    ("news", "desktop-news.png"),
                ):
                    page.locator(f'.nav-button[data-tab="{tab_key}"]').click()
                    page.wait_for_timeout(150)
                    out_file = screenshots_dir / filename
                    page.screenshot(path=str(out_file), full_page=False)
                    written.append(out_file)
                ctx.close()

                # Mobile screenshot (390x844)
                m_ctx = browser.new_context(viewport={"width": 390, "height": 844})
                m_page = m_ctx.new_page()
                m_page.goto(f"{base_url}/", wait_until="networkidle")
                for idx in range(2):
                    m_page.locator(".daily-check").nth(idx).check()
                m_page.wait_for_timeout(150)
                out_mobile = screenshots_dir / "mobile-view.png"
                m_page.screenshot(path=str(out_mobile), full_page=False)
                written.append(out_mobile)
                m_ctx.close()
            finally:
                browser.close()
                pw.stop()
    return written


_REQUIRE_E2E = os.environ.get("REQUIRE_E2E") == "1"


@unittest.skipUnless(
    _REQUIRE_E2E or _e2e_prereqs_ready(),
    "Playwright or Chrome binary unavailable (set REQUIRE_E2E=1 to fail instead of skip)",
)
class PlaywrightE2ETests(unittest.TestCase):
    repo_root: Path
    _tmp_dir: tempfile.TemporaryDirectory[str]
    bundle_dir: Path
    _server_cm: Any
    base_url: str
    _pw: Any
    browser: Any

    @classmethod
    def setUpClass(cls) -> None:
        if not _playwright_available():
            raise RuntimeError("playwright.sync_api is not installed.")
        chrome_path = find_chrome_executable()
        if not chrome_path:
            raise RuntimeError(
                "Chrome executable not found (checked CHROME_EXECUTABLE_PATH, default Windows paths, and PATH)."
            )
        from playwright.sync_api import sync_playwright

        cls.repo_root = _resolve_repo_root()
        cls._tmp_dir = tempfile.TemporaryDirectory(prefix="daily_brief_e2e_")
        cls.bundle_dir = Path(cls._tmp_dir.name) / "demo_site"
        build_demo_bundle(cls.repo_root, cls.bundle_dir, demo_date=DEMO_DATE)

        port = int(os.environ.get("DAILY_BRIEF_E2E_PORT") or "0")
        cls._server_cm = serve_directory(cls.bundle_dir, port=port)
        cls.base_url = cls._server_cm.__enter__()

        cls._pw = sync_playwright().start()
        cls.browser = cls._pw.chromium.launch(
            executable_path=chrome_path,
            headless=True,
            args=[
                "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream",
            ],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "browser"):
            try:
                cls.browser.close()
            except Exception:
                pass
        if hasattr(cls, "_pw"):
            try:
                cls._pw.stop()
            except Exception:
                pass
        if hasattr(cls, "_server_cm"):
            try:
                cls._server_cm.__exit__(None, None, None)
            except Exception:
                pass
        if hasattr(cls, "_tmp_dir"):
            cls._tmp_dir.cleanup()

    @contextmanager
    def _open_page(
        self,
        width: int = 1440,
        height: int = 900,
        path: str = "/",
    ) -> Iterator[Any]:
        context = self.browser.new_context(
            viewport={"width": width, "height": height},
            permissions=["microphone"],
        )
        page = context.new_page()
        page_errors: list[str] = []
        console_errors: list[str] = []
        failed_requests: list[str] = []

        page.on("pageerror", lambda exc: page_errors.append(str(exc)))
        page.on(
            "console",
            lambda msg: console_errors.append(msg.text)
            if msg.type == "error"
            else None,
        )
        page.on(
            "response",
            lambda resp: failed_requests.append(f"{resp.status} {resp.url}")
            if resp.url.startswith(self.base_url) and resp.status >= 400
            else None,
        )
        try:
            page.goto(f"{self.base_url}{path}", wait_until="networkidle")
            yield page
        finally:
            try:
                self.assertEqual(page_errors, [], f"Uncaught pageerror(s): {page_errors}")
                self.assertEqual(console_errors, [], f"Console error(s): {console_errors}")
                self.assertEqual(
                    failed_requests,
                    [],
                    f"Failed same-origin asset request(s): {failed_requests}",
                )
            finally:
                context.close()

    def _assert_no_overflow_or_nav_clipping(self, page: Any, vp_name: str) -> None:
        metrics = page.evaluate(
            """() => {
                const vw = window.innerWidth;
                const sw = document.documentElement.scrollWidth;
                const navItems = Array.from(document.querySelectorAll('.nav-button'));
                const clippedNav = navItems
                    .map(el => ({ text: el.innerText.trim(), rect: el.getBoundingClientRect().toJSON() }))
                    .filter(item => item.rect.width > 0 && (item.rect.right > vw + 1 || item.rect.left < -1));
                const syncPill = document.getElementById('cloud-sync-pill');
                const pillRect = syncPill ? syncPill.getBoundingClientRect().toJSON() : null;
                return { vw, sw, clippedNav, pillRect };
            }"""
        )
        self.assertLessEqual(
            metrics["sw"],
            metrics["vw"],
            f"[{vp_name}] Horizontal overflow: scrollWidth={metrics['sw']} > innerWidth={metrics['vw']}",
        )
        self.assertEqual(
            metrics["clippedNav"],
            [],
            f"[{vp_name}] Nav buttons clipped off-screen: {metrics['clippedNav']}",
        )
        if metrics["pillRect"] and metrics["pillRect"]["width"] > 0:
            self.assertLessEqual(
                metrics["pillRect"]["right"],
                metrics["vw"] + 1,
                f"[{vp_name}] #cloud-sync-pill clipped: {metrics['pillRect']} vs vw={metrics['vw']}",
            )

    def test_layout_and_non_occlusion_across_viewports(self) -> None:
        for vp_name, width, height in VIEWPORTS:
            with self.subTest(viewport=vp_name):
                with self._open_page(width=width, height=height) as page:
                    for tab_name in ("today", "review", "english", "japanese", "news"):
                        page.locator(f'.nav-button[data-tab="{tab_name}"]').click()
                        self._assert_no_overflow_or_nav_clipping(page, f"{vp_name}:{tab_name}")

                    page.locator('.nav-button[data-tab="today"]').click()
                    if width >= 1024:
                        desktop_metrics = page.evaluate(
                            """() => {
                                const hdr = document.querySelector('.site-header').getBoundingClientRect();
                                const main = document.querySelector('main.app').getBoundingClientRect();
                                return { hdrRight: hdr.right, mainLeft: main.left, hdrTop: hdr.top, hdrWidth: hdr.width };
                            }"""
                        )
                        self.assertGreaterEqual(desktop_metrics["hdrWidth"], 200)
                        self.assertLessEqual(
                            desktop_metrics["hdrRight"],
                            desktop_metrics["mainLeft"] + 2,
                            f"[{vp_name}] Desktop sidebar overlaps main workspace: {desktop_metrics}",
                        )
                        page.evaluate("window.scrollTo(0, 400)")
                        page.wait_for_timeout(100)
                        scrolled = page.evaluate(
                            """() => {
                                const hdr = document.querySelector('.site-header').getBoundingClientRect();
                                return {
                                    top: hdr.top,
                                    sw: document.documentElement.scrollWidth,
                                    vw: window.innerWidth,
                                };
                            }"""
                        )
                        self.assertGreaterEqual(scrolled["top"], -1)
                        self.assertLessEqual(scrolled["top"], 2)
                        self.assertLessEqual(scrolled["sw"], scrolled["vw"])
                    elif width >= 768:
                        initial = page.evaluate(
                            """() => {
                                const hdr = document.querySelector('.site-header').getBoundingClientRect();
                                const firstContent = document.querySelector('#panel-today > section, #panel-today > div').getBoundingClientRect();
                                return { hdrBottom: hdr.bottom, contentTop: firstContent.top };
                            }"""
                        )
                        self.assertLessEqual(
                            initial["hdrBottom"],
                            initial["contentTop"] + 2,
                            f"[{vp_name}] Tablet header overlaps main content initially: {initial}",
                        )
                        page.evaluate("window.scrollTo(0, 400)")
                        page.wait_for_timeout(100)
                        scrolled = page.evaluate(
                            """() => {
                                const hdr = document.querySelector('.site-header').getBoundingClientRect();
                                return {
                                    top: hdr.top,
                                    bottom: hdr.bottom,
                                    sw: document.documentElement.scrollWidth,
                                    vw: window.innerWidth,
                                };
                            }"""
                        )
                        self.assertGreaterEqual(scrolled["top"], -1)
                        self.assertLessEqual(scrolled["bottom"], 120)
                        self.assertLessEqual(scrolled["sw"], scrolled["vw"])
                    else:
                        mobile_metrics = page.evaluate(
                            """() => {
                                const nav = document.querySelector('.bottom-nav').getBoundingClientRect();
                                const padBottom = parseFloat(getComputedStyle(document.body).paddingBottom || '0');
                                return { navHeight: nav.height, navBottom: nav.bottom, padBottom, vh: window.innerHeight };
                            }"""
                        )
                        self.assertGreater(mobile_metrics["navHeight"], 0)
                        self.assertLessEqual(mobile_metrics["navBottom"], height + 1)
                        self.assertGreaterEqual(mobile_metrics["padBottom"], 80.0)

                        page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
                        page.wait_for_timeout(100)
                        bottom_check = page.evaluate(
                            """() => {
                                const nav = document.querySelector('.bottom-nav').getBoundingClientRect();
                                const children = Array.from(document.querySelectorAll('#panel-today > *')).filter(el => !el.hidden && el.getBoundingClientRect().height > 0);
                                const lastEl = children[children.length - 1];
                                const lastRect = lastEl ? lastEl.getBoundingClientRect() : null;
                                return { navTop: nav.top, lastBottom: lastRect ? lastRect.bottom : 0 };
                            }"""
                        )
                        self.assertLessEqual(
                            bottom_check["lastBottom"],
                            bottom_check["navTop"] + 2,
                            f"[{vp_name}] Mobile bottom-nav occludes bottom content: {bottom_check}",
                        )

    def test_tabs_checkin_and_quizzes(self) -> None:
        with self._open_page(1440, 900) as page:
            # 1. 5-Tab switching
            tabs = ("today", "review", "english", "japanese", "news")
            for target in tabs:
                page.locator(f'.nav-button[data-tab="{target}"]').click()
                for panel_name in tabs:
                    panel = page.locator(f"#panel-{panel_name}")
                    if panel_name == target:
                        self.assertTrue(panel.is_visible(), f"#panel-{panel_name} should be visible")
                    else:
                        self.assertTrue(panel.is_hidden(), f"#panel-{panel_name} should be hidden")

            # 2. Today check-in & dynamic progress linkage
            page.locator('.nav-button[data-tab="today"]').click()
            total_tasks = page.locator(".daily-check").count()
            self.assertEqual(total_tasks, 10)
            progress_label = page.locator("#progress-label")
            progress_fill = page.locator("#progress-fill")
            streak_hint = page.locator("#streak-hint")
            self.assertIn(f"0 / {total_tasks}", progress_label.inner_text())
            initial_hint = streak_hint.inner_text()

            page.locator(".daily-check").first.click()
            self.assertIn(f"1 / {total_tasks}", progress_label.inner_text())
            fill_style = progress_fill.get_attribute("style") or ""
            self.assertNotIn("width:0%", fill_style.replace(" ", ""))
            self.assertNotEqual(streak_hint.inner_text(), initial_hint)

            # 3. English canonical sub-tab order & bottom next-CTA navigation
            page.locator('.nav-button[data-tab="english"]').click()
            self.assertTrue(page.locator('[data-subtab-panel="english"][data-subtab-key="reading"]').is_visible())
            page.locator('[data-subtab-next-group="english"][data-subtab-next-from="reading"]').click()
            self.assertTrue(page.locator('[data-subtab-panel="english"][data-subtab-key="listen"]').is_visible())
            gate = page.locator("details.toefl-quiz-gate")
            if gate.get_attribute("open") is None:
                gate.locator("summary").click()
            page.locator('.quiz-option[data-quiz-id="en_listen"][data-q-index="0"]').first.click()
            en_card = page.locator('[data-quiz-card="en_listen-0"]')
            self.assertEqual(en_card.get_attribute("data-locked"), "1")
            self.assertTrue(en_card.locator(".quiz-feedback").is_visible())

            # 4. Japanese canonical sub-tab order, next-CTA & quiz feedback
            page.locator('.nav-button[data-tab="japanese"]').click()
            self.assertTrue(page.locator('[data-subtab-panel="japanese"][data-subtab-key="jp_read"]').is_visible())
            page.locator('.quiz-option[data-quiz-id="jp_voca"][data-q-index="0"]').first.click()
            jp_card = page.locator('[data-quiz-card="jp_voca-0"]')
            self.assertEqual(jp_card.get_attribute("data-locked"), "1")
            self.assertTrue(jp_card.locator(".quiz-feedback").is_visible())
            page.locator('[data-subtab-next-group="japanese"][data-subtab-next-from="jp_read"]').click()
            self.assertTrue(page.locator('[data-subtab-panel="japanese"][data-subtab-key="jp_grammar"]').is_visible())

            # 5. Mobile 375px check: bottom next-CTA spans cleanly above .bottom-nav with zero overflow
            page.set_viewport_size({"width": 375, "height": 812})
            page.locator('.nav-button[data-tab="japanese"]').click()
            page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
            page.wait_for_timeout(120)
            cta_metrics = page.evaluate(
                """() => {
                    const nav = document.querySelector('.bottom-nav').getBoundingClientRect();
                    const btn = document.querySelector('[data-subtab-panel="japanese"][data-subtab-key="jp_grammar"] .subtab-next-btn').getBoundingClientRect();
                    return {
                        sw: document.documentElement.scrollWidth,
                        vw: window.innerWidth,
                        navTop: nav.top,
                        btnBottom: btn.bottom,
                        btnWidth: btn.width,
                        btnHeight: btn.height,
                    };
                }"""
            )
            self.assertLessEqual(cta_metrics["sw"], cta_metrics["vw"])
            self.assertGreaterEqual(cta_metrics["btnHeight"], 40.0)
            self.assertLessEqual(cta_metrics["btnBottom"], cta_metrics["navTop"] + 2)

    def test_demo_writing_grading_and_speaking_eval(self) -> None:
        with self._open_page(1440, 900) as page:
            # 1. EN demo writing grading
            page.locator('.nav-button[data-tab="english"]').click()
            page.locator('[data-subtab-group="english"][data-subtab-key="en_output"]').click()
            page.locator("#en-start-blind").click()
            page.locator("#en-draft-box").fill(
                "Although digital tools simplify note-taking, writing by hand helps learners retain key ideas."
            )
            page.locator("#grade-en-btn").click()
            en_result = page.locator("#en-grade-result")
            en_result.wait_for(state="visible", timeout=5000)
            self.assertGreater(
                en_result.locator(".grade-badge-ok, .grade-badge-bug").count(),
                0,
                "Expected .grade-badge-ok or .grade-badge-bug in #en-grade-result",
            )

            # 2. JP demo writing grading
            page.locator('.nav-button[data-tab="japanese"]').click()
            page.locator('[data-subtab-group="japanese"][data-subtab-key="jp_output"]').click()
            page.locator("#jp-start-blind").click()
            page.locator('[data-draft-key="today_jp_0"]').fill("毎日図書館で日本語を勉強します。")
            page.locator('.jp-grade-btn[data-jp-grade-idx="0"]').click()
            jp_result = page.locator('[data-jp-grade-result="0"]')
            jp_result.wait_for(state="visible", timeout=5000)
            self.assertGreater(
                jp_result.locator(".grade-badge-ok, .grade-badge-bug").count(),
                0,
                "Expected .grade-badge-ok or .grade-badge-bug in [data-jp-grade-result='0']",
            )

            # 3. Demo speaking eval (Listen & Repeat fake MediaRecorder)
            page.locator('.nav-button[data-tab="english"]').click()
            page.locator('[data-subtab-group="english"][data-subtab-key="speaking"]').click()
            page.locator("#en-repeat-drawer summary").click()

            rec_btn = page.locator('.en-repeat-rec-btn[data-repeat-rec="0"]')
            rec_btn.wait_for(state="visible", timeout=3000)
            rec_btn.click()

            active_rec_btn = page.locator('.en-repeat-rec-btn[data-repeat-rec="0"].is-repeating')
            active_rec_btn.wait_for(state="visible", timeout=5000)
            page.wait_for_timeout(350)
            active_rec_btn.click()

            eval_btn = page.locator('.pron-eval-btn[data-pron-mode="scripted"][data-pron-idx="0"]')
            eval_btn.wait_for(state="visible", timeout=5000)
            eval_btn.click()

            pron_result = page.locator('[data-pron-result="scripted-0"]')
            pron_result.wait_for(state="visible", timeout=5000)
            self.assertTrue(pron_result.locator(".pron-scores").is_visible())
            self.assertGreater(pron_result.locator(".pron-word").count(), 0)
            self.assertIn("已打卡口语", page.locator("#speaking-mark-done-btn").inner_text())

    def test_bilingual_news_toggle_and_saved_unread_filter(self) -> None:
        with self._open_page(1440, 900) as page:
            page.locator('.nav-button[data-tab="news"]').click()
            news_panel = page.locator("#panel-news")

            for mode in ("bilingual", "en", "zh"):
                page.locator(f'.news-lang-btn[data-news-lang="{mode}"]').click()
                self.assertEqual(news_panel.get_attribute("data-news-lang"), mode)

            # Save first visible story
            page.locator(".news-cat-panel:not([hidden]) .story-save-btn[data-news-save]").first.click()
            saved_btn = page.locator("#news-saved-filter-btn")
            self.assertEqual(saved_btn.inner_text().strip(), "已收藏 (1)")

            saved_btn.click()
            saved_panel = page.locator("#news-saved-panel")
            self.assertTrue(saved_panel.is_visible())
            self.assertGreaterEqual(page.locator("#news-saved-list .story").count(), 1)

            # Switch back to all categories before testing unread filter & mark-read
            page.locator('[data-news-cat="all"]').click()
            unread_btn = page.locator("#news-unread-only-btn")
            unread_btn.click()
            self.assertEqual(unread_btn.get_attribute("aria-pressed"), "true")
            self.assertEqual(news_panel.get_attribute("data-news-unread-only"), "1")

            first_story = page.locator('.news-cat-panel:not(#news-saved-panel):not([hidden]) .story[data-news-url]').first
            first_url = first_story.get_attribute("data-news-url")
            first_story.locator(".story-read-btn[data-news-mark-read]").click()
            marked_story = page.locator(f'.news-cat-panel:not(#news-saved-panel) .story[data-news-url="{first_url}"]').first
            self.assertIn("is-read", marked_story.get_attribute("class") or "")

    def test_wizard_preset_switching_and_config_export(self) -> None:
        has_repo_wizard = (self.repo_root / "docs" / "wizard").is_dir()
        wizard_index = self.bundle_dir / "wizard" / "index.html"
        if not has_repo_wizard and not wizard_index.is_file():
            self.skipTest("Repository has no docs/wizard/ and sibling wizard is unavailable.")
        self.assertTrue(
            wizard_index.is_file(),
            f"Expected /wizard/index.html in demo bundle: {wizard_index}",
        )

        with self._open_page(1440, 900, path="/wizard/") as page:
            presets = page.locator("#preset-grid .wiz-preset-btn")
            self.assertGreaterEqual(presets.count(), 5)

            # Select the News-Only preset (hides English & Japanese tabs)
            news_only_btn = page.locator("#preset-grid .wiz-preset-btn", has_text="纯净双语早报")
            if news_only_btn.count() == 0:
                news_only_btn = presets.last
            news_only_btn.click()

            mini_tabs_text = page.locator("#mini-tabs").inner_text()
            self.assertIn("Today", mini_tabs_text)
            self.assertIn("News", mini_tabs_text)
            self.assertNotIn("English", mini_tabs_text)
            self.assertNotIn("Japanese", mini_tabs_text)

            out_cfg = json.loads(page.locator("#out-config").inner_text())
            self.assertFalse(out_cfg["learning"]["enabled"])

            # Switch to config tab and verify downloaded config.json
            page.locator("#tab-out-config").click()
            with page.expect_download() as dl_info:
                page.locator("#download-config-btn").click()
            download = dl_info.value
            dl_path = Path(download.path())
            exported = json.loads(dl_path.read_text(encoding="utf-8"))
            self.assertIn("cloudflare_pages", exported)
            self.assertIn("sources", exported)
            self.assertIsInstance(exported["sources"], list)
            self.assertGreater(len(exported["sources"]), 0)

    def test_review_fsrs_rating_ai_highlight_archive_and_anki_export(self) -> None:
        seed_cards = [
            {
                "id": "en_fsrs_e2e",
                "kind": "en",
                "source_date": "2026-12-20",
                "prompt": "虽然工具很方便，\t手写笔记仍有助于记忆。\n请回译。",
                "reference": "Although tools are convenient, handwritten notes still help memory.",
                "hint_note": "Although + clause, ... still ...",
                "user_draft": "Although tools help, writing helps.",
                "completed_date": "2026-12-20",
                "next_review_date": DEMO_DATE,
                "interval_days": 3,
                "passed_count": 2,
                "archived": False,
            },
            {
                "id": "jp_fsrs_e2e",
                "kind": "jp",
                "japanese_level": "N5-starter",
                "source_date": "2026-12-21",
                "prompt": "我每天在图书馆学习日语。",
                "reference": "毎日図書館で日本語を勉強します。",
                "hint_note": "場所 + で / 宾语 + を",
                "user_draft": "図書館で勉強します。",
                "completed_date": "2026-12-21",
                "next_review_date": DEMO_DATE,
                "interval_days": 1,
                "passed_count": 0,
                "archived": False,
            },
        ]
        for vp_name, width, height in (("desktop", 1440, 900), ("mobile", 390, 844)):
            with self.subTest(viewport=vp_name):
                with self._open_page(width=width, height=height) as page:
                    page.evaluate(
                        "(cards) => { localStorage.setItem('db_study_history_v1', JSON.stringify(cards)); }",
                        seed_cards,
                    )
                    page.reload(wait_until="networkidle")
                    page.locator('.nav-button[data-tab="review"]').click()

                    en_card = page.locator('.review-card[data-review-id="en_fsrs_e2e"]')
                    en_card.wait_for(state="visible", timeout=5000)
                    self.assertIn("稳定度", en_card.locator(".meta-line").inner_text())
                    self.assertEqual(en_card.locator(".fsrs-btn").count(), 4)
                    self._assert_no_overflow_or_nav_clipping(page, f"{vp_name}:review-fsrs")

                    if vp_name == "desktop":
                        # 1) AI grader zero-bug -> soft highlight on Good (3) / Easy (4)
                        en_card.locator("textarea.draft-box").fill(
                            "Although tools are convenient, handwritten notes still help memory."
                        )
                        en_card.get_by_role("button", name="AI 批改").click()
                        en_card.locator(".fsrs-rec-hint").wait_for(state="visible", timeout=5000)
                        self.assertIn("is-recommended", en_card.locator('[data-fsrs-rating="3"]').get_attribute("class") or "")
                        self.assertIn("is-recommended", en_card.locator('[data-fsrs-rating="4"]').get_attribute("class") or "")
                        self.assertNotIn("is-recommended", en_card.locator('[data-fsrs-rating="1"]').get_attribute("class") or "")

                        # 2) AI grader with bug -> soft highlight on Again (1) / Hard (2)
                        en_card.locator("textarea.draft-box").fill("although tools help")
                        en_card.get_by_role("button", name="AI 批改").click()
                        en_card.locator('[data-fsrs-rating="1"].is-recommended').wait_for(state="visible", timeout=5000)
                        self.assertIn("is-recommended", en_card.locator('[data-fsrs-rating="2"]').get_attribute("class") or "")
                        self.assertNotIn("is-recommended", en_card.locator('[data-fsrs-rating="3"]').get_attribute("class") or "")

                        # 3) Anki TSV download escapes tabs and newlines cleanly
                        with page.expect_download() as dl_info:
                            page.locator("#export-anki-tsv").click()
                        tsv_text = Path(dl_info.value.path()).read_text(encoding="utf-8")
                        self.assertTrue(tsv_text.startswith("#separator:tab\n#html:true\n#tags column:3\n"))
                        tsv_rows = tsv_text.strip().split("\n")[3:]
                        self.assertEqual(len(tsv_rows), 2)
                        self.assertEqual(len(tsv_rows[0].split("\t")), 3)
                        self.assertIn("[英语]", tsv_rows[0])
                        self.assertIn("<br>", tsv_rows[0])
                        self.assertIn("[日语·N5]", tsv_rows[1])

                        # 4) Rating Good updates FSRS state and removes card from today's due queue
                        en_card.locator('[data-fsrs-rating="3"]').click()
                        self.assertEqual(page.locator('.review-card[data-review-id="en_fsrs_e2e"]').count(), 0)
                        after_rate = page.evaluate(
                            "() => JSON.parse(localStorage.getItem('db_study_history_v1') || '[]').find(c => c.id === 'en_fsrs_e2e')"
                        )
                        self.assertEqual(after_rate["fsrs_reps"], 3)
                        self.assertGreater(after_rate["fsrs_stability"], 3)
                        self.assertGreater(after_rate["interval_days"], 3)

                        # 5) Manual archive & relearn on JP card
                        jp_card = page.locator('.review-card[data-review-id="jp_fsrs_e2e"]')
                        jp_card.get_by_role("button", name="归档").click()
                        self.assertEqual(page.locator('.review-card[data-review-id="jp_fsrs_e2e"]').count(), 0)
                        hist_box = page.locator("#review-history-box")
                        if hist_box.get_attribute("open") is None:
                            hist_box.locator("summary").click()
                        jp_hist_row = page.locator(".review-history-row", has_text="我每天在图书馆学习日语。")
                        jp_hist_row.get_by_role("button", name="重学").click()
                        page.locator('.review-card[data-review-id="jp_fsrs_e2e"]').wait_for(state="visible", timeout=3000)

    def test_phase1_atomic_mistakes_filters_quotes_and_dedupe(self) -> None:
        with self._open_page(width=1440, height=900) as page:
            # 1) Manual reading quote bookmark saves lightweight atomic card
            page.locator('.nav-button[data-tab="english"]').click()
            en_read_card = page.locator('[data-quiz-card="en_read-0"]')
            en_read_card.locator(".quiz-option").first.click()
            q_btn = en_read_card.locator(".quote-bookmark-btn")
            q_btn.wait_for(state="visible", timeout=3000)
            self.assertEqual(q_btn.inner_text().strip(), "+ 收藏定位句到复习")
            q_btn.click()
            self.assertEqual(q_btn.inner_text().strip(), "已加入复习 ✓")

            # 2) Complete the Words miss auto-ingests atomic card with single blanked sentence
            cw_first = page.locator(".cw-input").first
            expected_ans = cw_first.get_attribute("data-answer") or ""
            cw_word = (cw_first.get_attribute("data-full-word") or "").lower()
            cw_first.fill("zzz" if expected_ans.lower() != "zzz" else "xxx")
            page.locator("#cw-check-btn").click()

            # 3) JP vocab miss auto-ingests atomic card
            page.locator('.nav-button[data-tab="japanese"]').click()
            jp_v_card = page.locator('[data-quiz-card="jp_voca-0"]')
            jp_v_opts = jp_v_card.locator(".quiz-option")
            wrong_idx = next(
                i for i in range(jp_v_opts.count())
                if str(i) != (jp_v_opts.nth(i).get_attribute("data-correct-index") or "0")
            )
            jp_v_opts.nth(wrong_idx).click()

            # Verify stored atomic cards & check Review panel filters + draft preservation + duplicate banner
            history = page.evaluate("() => JSON.parse(localStorage.getItem('db_study_history_v1') || '[]')")
            ids = {c["id"]: c for c in history}
            self.assertIn(f"en_quote_{DEMO_DATE}_en_read_0", ids)
            self.assertEqual(ids[f"en_quote_{DEMO_DATE}_en_read_0"]["card_type"], "atomic")
            self.assertIn(f"en_cw_{DEMO_DATE}_{cw_word}", ids)
            self.assertIn("___", ids[f"en_cw_{DEMO_DATE}_{cw_word}"]["prompt"])
            self.assertIn(f"jp_vocab_{DEMO_DATE}_0", ids)

            # Seed 2 near-duplicate writing cards + make atomic cards due today
            page.evaluate(
                """(demoDate) => {
                    const list = JSON.parse(localStorage.getItem('db_study_history_v1') || '[]')
                      .map(c => ({ ...c, next_review_date: demoDate }));
                    list.push(
                      {
                        id: 'jp_dup_1', kind: 'jp', card_type: 'writing', sub_kind: 'jp_translation',
                        prompt: '我每天在学校图书馆学习日语。',
                        reference: '毎日学校の図書館で日本語を勉強します。',
                        completed_date: '2026-12-10', next_review_date: demoDate,
                        fsrs_reps: 1, fsrs_stability: 2, archived: false, updated_at: '2026-12-11T08:00:00.000Z'
                      },
                      {
                        id: 'jp_dup_2', kind: 'jp', card_type: 'writing', sub_kind: 'jp_translation',
                        prompt: '我每天在图书馆学习日语',
                        reference: '毎日学校の図書館で日本語を勉強します。',
                        completed_date: '2026-12-12', next_review_date: demoDate,
                        fsrs_reps: 3, fsrs_stability: 12, archived: false, updated_at: '2026-12-15T08:00:00.000Z'
                      }
                    );
                    localStorage.setItem('db_study_history_v1', JSON.stringify(list));
                }""",
                DEMO_DATE,
            )
            page.reload(wait_until="networkidle")

            # Today teaser shows category breakdown
            teaser = page.locator("#today-review-text").inner_text()
            self.assertIn("写作·造句", teaser)
            self.assertIn("英语错题", teaser)
            self.assertIn("日语错题", teaser)

            page.locator('.nav-button[data-tab="review"]').click()
            # Filter pill counts & draft preservation across switches
            self.assertIn("写作·造句 (2)", page.locator('[data-review-filter="writing"]').inner_text())
            w_card = page.locator('.review-card[data-review-id="jp_dup_2"]')
            w_card.locator("textarea.draft-box").fill("毎日図書館で")

            page.locator('[data-review-filter="en_atomic"]').click()
            atomic_card = page.locator(f'.review-card[data-review-id="en_cw_{DEMO_DATE}_{cw_word}"]')
            self.assertEqual(atomic_card.locator("textarea.draft-box").count(), 0)
            self.assertEqual(atomic_card.get_by_role("button", name="AI 批改").count(), 0)
            self.assertTrue(atomic_card.locator(".atomic-answer-box").is_hidden())
            atomic_card.locator(".atomic-reveal-btn").click()
            self.assertTrue(atomic_card.locator(".atomic-answer-box").is_visible())
            self.assertEqual(atomic_card.locator(".fsrs-btn").count(), 4)
            self.assertNotIn("毕业✓", atomic_card.locator(".fsrs-rating-bar").inner_text())

            # Switch back to writing filter: unsaved draft must persist!
            page.locator('[data-review-filter="writing"]').click()
            self.assertEqual(
                page.locator('.review-card[data-review-id="jp_dup_2"] textarea.draft-box').input_value(),
                "毎日図書館で",
            )

            # One-time legacy dedupe tool has been removed cleanly
            self.assertEqual(page.locator("#review-dedupe-banner").count(), 0)
            self.assertEqual(page.locator("#check-review-duplicates").count(), 0)

            # Anki TSV includes hierarchical sub-kind tags
            with page.expect_download() as dl_info:
                page.locator("#export-anki-tsv").click()
            tsv_text = Path(dl_info.value.path()).read_text(encoding="utf-8")
            self.assertIn("daily-brief::en::cw", tsv_text)
            self.assertIn("daily-brief::jp::vocab", tsv_text)
            self.assertIn("daily-brief::en::quote", tsv_text)
            self.assertIn("daily-brief::jp::writing", tsv_text)

    def test_phase2_jp_readiness_upgrade_copy_button(self) -> None:
        with self._open_page(width=1440, height=900) as page:
            # Seed 7 days of N5-W1 jp_metrics meeting readiness threshold (7 days, >=25 items, >=80% acc)
            page.evaluate(
                """(demoDate) => {
                    const base = new Date(demoDate + 'T00:00:00Z');
                    const rows = [];
                    for (let i = 0; i < 7; i++) {
                        const dt = new Date(base.getTime() - i * 86400000).toISOString().slice(0, 10);
                        rows.push({
                            date: dt,
                            metrics: {
                                stage_key: 'N5-W1',
                                vocab: { done: 4, correct: 4, total: 4 },
                                reading: { done: 2, correct: 2, total: 2 },
                            }
                        });
                    }
                    localStorage.setItem('db_jp_metrics_history_v1', JSON.stringify(rows));
                }""",
                DEMO_DATE,
            )
            page.reload(wait_until="networkidle")
            page.locator('.nav-button[data-tab="japanese"]').click()
            banner = page.locator("#jp-readiness-banner")
            banner.wait_for(state="visible", timeout=3000)
            copy_btn = page.locator("#jp-copy-upgrade-config")
            copy_btn.wait_for(state="visible", timeout=3000)
            self.assertEqual(copy_btn.inner_text().strip(), "复制升档配置")
            copy_btn.click()
            page.wait_for_function(
                "() => { const el = document.getElementById('jp-copy-upgrade-config'); return el && el.innerText.trim() !== '复制升档配置'; }",
                timeout=3000,
            )
            btn_text = copy_btn.inner_text().strip()
            self.assertTrue(
                btn_text == "已复制 config.json 片段 ✓" or '"japanese_level": "N5-starter"' in btn_text,
                f"Unexpected copy button state: {btn_text}",
            )

    def test_reconcile_tasks_jp_collapsible_kana_and_repeat_early_stop(self) -> None:
        with self._open_page(width=1440, height=900) as page:
            # 1) Seed completed jp_builder & jp_cloze in localStorage while jp_grammar is unchecked
            page.evaluate(
                """(demoDate) => {
                    const bMap = {};
                    document.querySelectorAll('[data-builder-card]').forEach((card) => {
                        const idx = card.dataset.builderCard;
                        const target = JSON.parse(card.dataset.targetChunks || '[]');
                        const poolBtns = Array.from(document.querySelectorAll(`[data-builder-pool="${idx}"] .builder-chip`));
                        const used = new Set();
                        bMap[idx] = target.map((chunk) => {
                            const hit = poolBtns.find((b) => {
                                const bIdx = Number(b.dataset.chipIdx);
                                const lbl = (b.querySelector('span:last-child')?.textContent || b.textContent || '').trim();
                                return !used.has(bIdx) && lbl === chunk;
                            });
                            if (!hit) return 0;
                            const bIdx = Number(hit.dataset.chipIdx);
                            used.add(bIdx);
                            return bIdx;
                        });
                    });
                    const cMap = {};
                    document.querySelectorAll('.cloze-pill').forEach((pill) => {
                        const key = `${pill.dataset.clozeCardIdx}-${pill.dataset.clozeSlot}`;
                        if (pill.dataset.clozeOpt === pill.dataset.clozeAns) {
                            cMap[key] = pill.dataset.clozeOpt;
                        }
                    });
                    localStorage.setItem(`db_jp_builder_${demoDate}`, JSON.stringify(bMap));
                    localStorage.setItem(`db_jp_cloze_${demoDate}`, JSON.stringify(cMap));
                    localStorage.setItem(`db_tasks_${demoDate}`, JSON.stringify({ jp_grammar: false }));
                }""",
                DEMO_DATE,
            )
            page.reload(wait_until="networkidle")
            jp_grammar_cb = page.locator('#panel-today .daily-check[data-task-key="jp_grammar"]')
            self.assertTrue(jp_grammar_cb.is_checked(), "Expected jp_grammar to auto-reconcile when 100% done")

            # Explicitly uncheck jp_grammar (writes _reset_at.jp_grammar > 0) and reload -> must stay unchecked
            jp_grammar_cb.uncheck()
            self.assertFalse(jp_grammar_cb.is_checked())
            page.reload(wait_until="networkidle")
            jp_grammar_cb = page.locator('#panel-today .daily-check[data-task-key="jp_grammar"]')
            self.assertFalse(jp_grammar_cb.is_checked(), "Expected explicit uncheck (_reset_at) to prevent auto-reconcile")

            # 2) Legacy JP review card splits inline kana into collapsed toggle; new JP card stores clean polite_jp
            page.evaluate(
                """(demoDate) => {
                    localStorage.setItem('db_study_history_v1', JSON.stringify([
                        {
                            id: 'jp_legacy_inline_kana',
                            kind: 'jp',
                            card_type: 'writing',
                            sub_kind: 'jp_translation',
                            prompt: '我每天坐电车去学校。',
                            reference: '私は毎日電車で学校へ行きます。（わたしはまいにちでんしゃでがっこうへいきます。）',
                            completed_date: '2026-12-20',
                            next_review_date: demoDate,
                            fsrs_reps: 1,
                            fsrs_stability: 2,
                            archived: false,
                        }
                    ]));
                }""",
                DEMO_DATE,
            )
            page.reload(wait_until="networkidle")
            page.locator('.nav-button[data-tab="review"]').click()
            legacy_card = page.locator('.review-card[data-review-id="jp_legacy_inline_kana"]')
            legacy_card.locator("details.reveal-box summary").click()
            self.assertEqual(
                legacy_card.locator(".ref-text").inner_text().strip(),
                "私は毎日電車で学校へ行きます。",
            )
            kana_text = legacy_card.locator(".review-kana-text")
            kana_btn = legacy_card.locator(".review-kana-toggle")
            self.assertTrue(kana_text.is_hidden())
            self.assertEqual(kana_btn.inner_text().strip(), "显示假名读音")
            kana_btn.click()
            self.assertTrue(kana_text.is_visible())
            self.assertEqual(kana_text.inner_text().strip(), "わたしはまいにちでんしゃでがっこうへいきます。")
            self.assertEqual(kana_btn.inner_text().strip(), "隐藏假名读音")

            # Submit a new JP translation card via per-sentence decision button and verify clean reference + separate reference_kana
            page.locator('.nav-button[data-tab="japanese"]').click()
            page.locator('[data-subtab-group="japanese"][data-subtab-key="jp_output"]').click()
            page.locator("#jp-start-blind").click()
            page.locator('[data-draft-key="today_jp_0"]').fill("毎日電車で大学へ行きます。")
            page.locator('[data-trans-decision-row="jp_0"] [data-trans-action="review_1d"]').click()
            stored_new = page.evaluate(
                """(demoDate) => {
                    const data = JSON.parse(document.getElementById('today-study-data').textContent || '{}');
                    const hist = JSON.parse(localStorage.getItem('db_study_history_v1') || '[]');
                    const card = hist.find((c) => c && c.id === `jp_${demoDate}_0`);
                    return { expected: (data.jp_translation || [])[0] || {}, card };
                }""",
                DEMO_DATE,
            )
            self.assertIsNotNone(stored_new["card"])
            expected_jp = (stored_new["expected"].get("polite_jp") or "").strip()
            expected_kana = (stored_new["expected"].get("polite_kana") or "").strip()
            self.assertEqual(stored_new["card"]["reference"], expected_jp)
            self.assertEqual(stored_new["card"]["reference_kana"], expected_kana)
            if expected_kana:
                self.assertNotIn(f"（{expected_kana}）", stored_new["card"]["reference"])

            # 3) Listen & Repeat early recording stop halts countdown immediately
            page.evaluate(
                """() => {
                    window.Audio = class FakeAudio {
                        constructor() { this.paused = true; this.onended = null; this.onerror = null; }
                        play() {
                            this.paused = false;
                            setTimeout(() => { this.paused = true; if (this.onended) this.onended(); }, 10);
                            return Promise.resolve();
                        }
                        pause() { this.paused = true; }
                    };
                    if (window.speechSynthesis) {
                        window.speechSynthesis.cancel = () => {};
                        window.speechSynthesis.speak = (utter) => {
                            setTimeout(() => { if (utter && utter.onend) utter.onend(); }, 10);
                        };
                    }
                }"""
            )
            page.locator('.nav-button[data-tab="english"]').click()
            page.locator('[data-subtab-group="english"][data-subtab-key="speaking"]').click()
            page.locator("#en-repeat-drawer summary").click()
            page.locator('.en-repeat-standalone-btn[data-repeat-idx="0"]').click()
            timer_wrap = page.locator('[data-repeat-timer="0"]')
            timer_wrap.wait_for(state="visible", timeout=3000)
            active_rec = page.locator('.en-repeat-rec-btn[data-repeat-rec="0"].is-repeating')
            active_rec.wait_for(state="visible", timeout=3000)
            page.wait_for_timeout(200)
            active_rec.click()
            sec_el = page.locator('[data-repeat-sec="0"]')
            self.assertEqual(sec_el.inner_text().strip(), "已提前结束录音")
            page.wait_for_timeout(350)
            self.assertEqual(sec_el.inner_text().strip(), "已提前结束录音")

    def test_two_stage_translation_blind_jp_and_stepper_ui(self) -> None:
        with self._open_page(width=390, height=844) as page:
            # 1) Single-question stepper on JP Vocab: permanent footer, no .q-stepper-next-row, prev/next/counter/primary highlight
            page.locator('.nav-button[data-tab="japanese"]').click()
            self.assertEqual(page.locator(".q-stepper-next-row").count(), 0)
            self.assertTrue(page.locator('[data-quiz-card="jp_voca-0"]').is_visible())
            self.assertTrue(page.locator('[data-quiz-card="jp_voca-1"]').is_hidden())
            jp_v_stepper = page.locator('[data-stepper-group="jp_voca"]')
            jp_v_footer = page.locator('[data-stepper-footer="jp_voca"]')
            prev_btn = jp_v_footer.locator('[data-stepper-prev="jp_voca"]')
            next_btn = jp_v_footer.locator('[data-stepper-next="jp_voca"]')
            counter_el = jp_v_footer.locator('[data-stepper-counter="jp_voca"]')
            self.assertTrue(jp_v_footer.is_visible())
            self.assertTrue(prev_btn.is_disabled())
            self.assertFalse(next_btn.is_disabled())
            self.assertEqual(counter_el.inner_text().strip(), "第 1 / 4 题")
            self.assertEqual(next_btn.inner_text().strip(), "下一题 →")
            self.assertNotIn("is-primary", next_btn.get_attribute("class") or "")

            # Answer Q1 -> next_btn becomes primary while keeping exact label "下一题 →"
            page.locator('[data-quiz-card="jp_voca-0"] .quiz-option').first.click()
            self.assertIn("is-primary", next_btn.get_attribute("class") or "")
            self.assertEqual(next_btn.inner_text().strip(), "下一题 →")

            # Navigate forward & back via footer controls
            next_btn.click()
            self.assertTrue(page.locator('[data-quiz-card="jp_voca-1"]').is_visible())
            self.assertTrue(page.locator('[data-quiz-card="jp_voca-0"]').is_hidden())
            self.assertFalse(prev_btn.is_disabled())
            self.assertEqual(counter_el.inner_text().strip(), "第 2 / 4 题")
            prev_btn.click()
            self.assertTrue(page.locator('[data-quiz-card="jp_voca-0"]').is_visible())
            self.assertEqual(counter_el.inner_text().strip(), "第 1 / 4 题")

            # Answer remaining questions (2, 3, 4) -> Q1 must STILL say "下一题 →", Q4 disables next_btn
            for q_idx in (1, 2, 3):
                jp_v_stepper.locator(f'[data-stepper-idx="{q_idx}"]').click()
                page.locator(f'[data-quiz-card="jp_voca-{q_idx}"] .quiz-option').first.click()
            self.assertEqual(counter_el.inner_text().strip(), "第 4 / 4 题")
            self.assertTrue(next_btn.is_disabled())
            self.assertEqual(next_btn.inner_text().strip(), "下一题 →")
            jp_v_stepper.locator('[data-stepper-idx="0"]').click()
            self.assertEqual(next_btn.inner_text().strip(), "下一题 →")
            self.assertNotIn("展开全部复盘", next_btn.inner_text())
            self.assertIn("is-primary", next_btn.get_attribute("class") or "")

            # Expand all hides footer; collapsing brings footer back
            jp_v_stepper.locator('[data-stepper-toggle="jp_voca"]').click()
            self.assertTrue(page.locator('[data-quiz-card="jp_voca-0"]').is_visible())
            self.assertTrue(page.locator('[data-quiz-card="jp_voca-1"]').is_visible())
            self.assertTrue(jp_v_footer.is_hidden())
            self._assert_no_overflow_or_nav_clipping(page, "mobile390:jp-stepper-expanded")
            jp_v_stepper.locator('[data-stepper-toggle="jp_voca"]').click()
            self.assertTrue(jp_v_footer.is_visible())
            self._assert_no_overflow_or_nav_clipping(page, "mobile390:jp-stepper")

            # 2) Blind-first JP dialogue drawer is collapsed by default when dialogue mode is rendered
            page.locator('[data-subtab-group="japanese"][data-subtab-key="jp_listen"]').click()
            dlg_reveal = page.locator("#jp-dialogue-reveal")
            if dlg_reveal.count() > 0:
                self.assertIsNone(dlg_reveal.get_attribute("open"))
                self.assertTrue(page.locator('[data-quiz-card="jp_dlg-0"]').is_visible())

            # 3) JP per-sentence two-stage self-check: checkin adds NO FSRS card; review_4d adds 4-day card
            page.locator('[data-subtab-group="japanese"][data-subtab-key="jp_output"]').click()
            page.locator("#jp-start-blind").click()
            page.locator('[data-trans-decision-row="jp_0"] [data-trans-action="checkin"]').click()
            hist_after_checkin = page.evaluate("() => JSON.parse(localStorage.getItem('db_study_history_v1') || '[]')")
            self.assertFalse(any(c.get("id") == f"jp_{DEMO_DATE}_0" for c in hist_after_checkin))

            page.locator('[data-trans-decision-row="jp_1"] [data-trans-action="review_4d"]').click()
            hist_after_4d = page.evaluate("() => JSON.parse(localStorage.getItem('db_study_history_v1') || '[]')")
            jp1_card = next((c for c in hist_after_4d if c.get("id") == f"jp_{DEMO_DATE}_1"), None)
            self.assertIsNotNone(jp1_card)
            self.assertEqual(jp1_card["interval_days"], 4)

            # 4) EN Stage-2 AI grade does NOT auto-enqueue FSRS and renders smart decision bar
            page.locator('.nav-button[data-tab="english"]').click()
            page.locator('[data-subtab-group="english"][data-subtab-key="en_output"]').click()
            en_builder_stepper = page.locator('[data-stepper-group="en_builder"]')
            self.assertEqual(en_builder_stepper.count(), 1)
            self.assertTrue(page.locator('[data-en-builder-card="0"]').is_visible())
            self.assertTrue(page.locator('[data-en-builder-card="1"]').is_hidden())
            page.locator("#en-start-blind").click()
            page.locator("#en-draft-box").fill("lowercase draft without period")
            page.locator("#grade-en-btn").click()
            d_bar = page.locator('#en-grade-result .grade-decision-bar')
            d_bar.wait_for(state="visible", timeout=5000)
            # Demo grader found case + punctuation issues -> primary highlighted CTA is review_1d
            primary_btn = d_bar.locator(".is-primary-decision")
            self.assertEqual(primary_btn.get_attribute("data-grade-decision-action"), "review_1d")
            hist_after_grade = page.evaluate("() => JSON.parse(localStorage.getItem('db_study_history_v1') || '[]')")
            self.assertFalse(any(c.get("id") == f"en_{DEMO_DATE}" for c in hist_after_grade))
            primary_btn.click()
            hist_after_en_add = page.evaluate("() => JSON.parse(localStorage.getItem('db_study_history_v1') || '[]')")
            en_card = next((c for c in hist_after_en_add if c.get("id") == f"en_{DEMO_DATE}"), None)
            self.assertIsNotNone(en_card)
            self.assertEqual(en_card["interval_days"], 1)

    def test_redesign_theme_sidebar_splitpane_and_shortcuts(self) -> None:
        with self._open_page(1440, 900) as page:
            # 1) Theme toggle switches to dark, persists on reload, and toggles back to light
            self.assertEqual(page.evaluate("() => document.documentElement.dataset.theme"), "light")
            page.locator("#theme-toggle-btn").click()
            self.assertEqual(page.evaluate("() => document.documentElement.dataset.theme"), "dark")
            self.assertEqual(page.evaluate("() => localStorage.getItem('db_theme_v1')"), "dark")
            page.reload(wait_until="networkidle")
            self.assertEqual(page.evaluate("() => document.documentElement.dataset.theme"), "dark")
            page.locator("#theme-toggle-btn").click()
            self.assertEqual(page.evaluate("() => document.documentElement.dataset.theme"), "light")

            # 2) Desktop sidebar sub-nav jumps directly to English Listening in 1 click
            page.locator('.sidebar-subbtn[data-sidebar-tab="english"][data-sidebar-subtab="listen"]').click()
            self.assertTrue(page.locator('[data-subtab-panel="english"][data-subtab-key="listen"]').is_visible())

            # 3) Split-pane study layout sits side-by-side on desktop (1440px)
            page.locator('.sidebar-subbtn[data-sidebar-tab="english"][data-sidebar-subtab="reading"]').click()
            split_desktop = page.evaluate(
                """() => {
                    const wrap = document.querySelector('[data-subtab-panel="english"][data-subtab-key="reading"] .split-study-layout');
                    const src = wrap.querySelector('.split-pane-source').getBoundingClientRect();
                    const work = wrap.querySelector('.split-pane-work').getBoundingClientRect();
                    return { srcRight: src.right, workLeft: work.left, srcTop: src.top, workTop: work.top };
                }"""
            )
            self.assertLessEqual(split_desktop["srcRight"], split_desktop["workLeft"] + 2)
            self.assertAlmostEqual(split_desktop["srcTop"], split_desktop["workTop"], delta=6)

            # 4) Keyboard shortcuts: typing '1' inside textarea does NOT select quiz option; outside navigates stepper & selects
            page.locator('.sidebar-subbtn[data-sidebar-tab="english"][data-sidebar-subtab="en_output"]').click()
            page.locator("#en-start-blind").click()
            draft = page.locator("#en-draft-box")
            draft.click()
            draft.press("1")
            self.assertIn("1", draft.input_value())

            # Switch to Japanese vocab stepper to verify ArrowRight/ArrowLeft + '1' selection
            page.locator('.sidebar-subbtn[data-sidebar-tab="japanese"][data-sidebar-subtab="jp_read"]').click()
            counter = page.locator('[data-stepper-counter="jp_voca"]')
            self.assertIn("1 /", counter.inner_text())
            page.locator("body").press("ArrowRight")
            self.assertIn("2 /", counter.inner_text())
            page.locator("body").press("ArrowLeft")
            self.assertIn("1 /", counter.inner_text())
            page.locator("body").press("1")
            first_jp_card = page.locator('[data-quiz-card="jp_voca-0"]')
            self.assertEqual(first_jp_card.get_attribute("data-locked"), "1")

        # 5) Split-pane stacks vertically on mobile (390px)
        with self._open_page(390, 844) as page:
            page.locator('.nav-button[data-tab="english"]').click()
            split_mobile = page.evaluate(
                """() => {
                    const wrap = document.querySelector('[data-subtab-panel="english"][data-subtab-key="reading"] .split-study-layout');
                    const src = wrap.querySelector('.split-pane-source').getBoundingClientRect();
                    const work = wrap.querySelector('.split-pane-work').getBoundingClientRect();
                    return { srcBottom: src.bottom, workTop: work.top };
                }"""
            )
            self.assertLessEqual(split_mobile["srcBottom"], split_mobile["workTop"] + 2)

    def test_toefl_profile_reset_and_nosync_sandbox(self) -> None:
        with self._open_page(1440, 900) as page:
            # Answer an English reading quiz question to populate the 14-day TOEFL profile
            page.locator('.sidebar-subbtn[data-sidebar-tab="english"][data-sidebar-subtab="reading"]').click()
            page.locator('.quiz-option[data-quiz-id="en_read"][data-q-index="0"]').first.click()
            page.locator('.nav-button[data-tab="today"]').click()
            self.assertNotEqual(page.locator("#toefl-overall-band").inner_text().strip(), "--")
            self.assertTrue(
                page.evaluate("() => Boolean(localStorage.getItem('db_en_profile_v1'))")
            )

            # Open weak drawer & perform two-step confirmation reset
            drawer = page.locator("#toefl-weak-drawer")
            drawer.locator("summary").click()
            reset_btn = page.locator("#reset-toefl-profile-btn")
            reset_btn.click()
            self.assertIn("再次点击", reset_btn.inner_text())
            reset_btn.click()
            self.assertEqual(page.locator("#toefl-overall-band").inner_text().strip(), "--")
            self.assertEqual(page.locator("#toefl-profile-meta").inner_text().strip(), "近 14 天做题数据汇总")
            self.assertIn("已重置", page.locator("#reset-toefl-profile-status").inner_text())
            leaked_keys = page.evaluate(
                "() => Object.keys(localStorage).filter(k => k === 'db_en_profile_v1' || /^db_en_metrics_\\d{4}-\\d{2}-\\d{2}$/.test(k))"
            )
            self.assertEqual(leaked_keys, [])

        # Verify ?nosync=1 sandbox mode displays pill and never writes db_en_metrics_*
        with self._open_page(1440, 900, path="/?nosync=1") as page:
            self.assertEqual(page.locator("#cloud-sync-pill").inner_text().strip(), "沙盒测试（不入云）")
            page.locator('.sidebar-subbtn[data-sidebar-tab="english"][data-sidebar-subtab="reading"]').click()
            page.locator('.quiz-option[data-quiz-id="en_read"][data-q-index="0"]').first.click()
            metric_keys = page.evaluate(
                "() => Object.keys(localStorage).filter(k => /^db_en_metrics_\\d{4}-\\d{2}-\\d{2}$/.test(k))"
            )
            self.assertEqual(metric_keys, [])

    def test_interactive_atomic_review_cards(self) -> None:
        legacy_cards = [
            {
                "id": "jp_vocab_legacy_1",
                "kind": "jp",
                "card_type": "atomic",
                "sub_kind": "jp_vocab",
                "prompt": "わたしの部屋の（　）に小さい本棚があります。",
                "reference": "B 中",
                "hint_note": "本棚在房间里，用「部屋の中に」；「上／下／前」表示具体方位，与句意不自然。",
                "completed_date": DEMO_DATE,
                "next_review_date": DEMO_DATE,
                "interval_days": 1,
                "passed_count": 0,
                "archived": False,
                "updated_at": "2026-12-21T08:00:00.000Z",
            },
            {
                "id": "jp_drill_legacy_1",
                "kind": "jp",
                "card_type": "atomic",
                "sub_kind": "jp_drill",
                "prompt": "賑やか（热闹）\n请变出：过去肯定",
                "reference": "賑やかでした",
                "hint_note": "な形：否定じゃありません / 过去でした / 过否じゃありませんでした",
                "completed_date": DEMO_DATE,
                "next_review_date": DEMO_DATE,
                "interval_days": 1,
                "passed_count": 0,
                "archived": False,
                "updated_at": "2026-12-21T08:01:00.000Z",
            },
            {
                "id": "jp_cloze_new_1",
                "kind": "jp",
                "card_type": "atomic",
                "sub_kind": "jp_cloze",
                "prompt": "図書館（___）日本語（___）勉強します。",
                "reference": "図書館で日本語を勉強します。",
                "hint_note": "で表示动作场所；を表示宾语",
                "card_payload": {
                    "type": "cloze",
                    "segments": ["図書館", "日本語", "勉強します。"],
                    "slots": [
                        {"options": ["で", "に", "へ"], "answer": "で"},
                        {"options": ["を", "が", "は"], "answer": "を"},
                    ],
                },
                "completed_date": DEMO_DATE,
                "next_review_date": DEMO_DATE,
                "interval_days": 1,
                "passed_count": 0,
                "archived": False,
                "updated_at": "2026-12-21T08:02:00.000Z",
            },
            {
                "id": "jp_builder_new_1",
                "kind": "jp",
                "card_type": "atomic",
                "sub_kind": "jp_builder",
                "prompt": "每天在图书馆看书。\n词块：毎日 / 図書館で / 本を / 読みます",
                "reference": "毎日図書館で本を読みます。",
                "hint_note": "时间+地点+宾语+动词",
                "card_payload": {
                    "type": "jp_builder",
                    "prefix_jp": "",
                    "suffix_jp": "。",
                    "chunks": ["毎日", "図書館で", "本を", "読みます"],
                    "accepted_orders": [],
                    "swappable_groups": [],
                    "star_index": 2,
                    "cn_prompt": "每天在图书馆看书。",
                },
                "completed_date": DEMO_DATE,
                "next_review_date": DEMO_DATE,
                "interval_days": 1,
                "passed_count": 0,
                "archived": False,
                "updated_at": "2026-12-21T08:03:00.000Z",
            },
            {
                "id": "en_builder_new_1",
                "kind": "en",
                "card_type": "atomic",
                "sub_kind": "en_builder",
                "prompt": "Make a sentence.\n词块：She / books / reads / every day / quickly",
                "reference": "She reads books every day.",
                "hint_note": "多余干扰词：quickly",
                "card_payload": {
                    "type": "en_builder",
                    "context": "Make a sentence.",
                    "prefix": "",
                    "suffix": ".",
                    "chunks": ["She", "reads", "books", "every day", "quickly"],
                    "distractor": "quickly",
                    "answer": "She reads books every day.",
                    "accepted": ["She reads books every day."],
                },
                "completed_date": DEMO_DATE,
                "next_review_date": DEMO_DATE,
                "interval_days": 1,
                "passed_count": 0,
                "archived": False,
                "updated_at": "2026-12-21T08:04:00.000Z",
            },
            {
                "id": "en_cw_new_1",
                "kind": "en",
                "card_type": "atomic",
                "sub_kind": "en_cw",
                "prompt": "The team dev___ a new plan yesterday.",
                "reference": "developed",
                "hint_note": "补全单词错词",
                "card_payload": {
                    "type": "cw",
                    "sentence": "The team dev___ a new plan yesterday.",
                    "prefix": "dev",
                    "answer": "eloped",
                    "full_word": "developed",
                },
                "completed_date": DEMO_DATE,
                "next_review_date": DEMO_DATE,
                "interval_days": 1,
                "passed_count": 0,
                "archived": False,
                "updated_at": "2026-12-21T08:05:00.000Z",
            },
        ]

        for vp_name, width, height in (("desktop", 1440, 900), ("mobile", 390, 844)):
            with self.subTest(viewport=vp_name):
                with self._open_page(width=width, height=height) as page:
                    if vp_name == "desktop":
                        # 1) Newly ingested jp_vocab miss stores clean reference (no "B " prefix) and card_payload
                        page.locator('.nav-button[data-tab="japanese"]').click()
                        jp_v_card = page.locator('[data-quiz-card="jp_voca-0"]')
                        jp_v_opts = jp_v_card.locator(".quiz-option")
                        wrong_idx = next(
                            i for i in range(jp_v_opts.count())
                            if str(i) != (jp_v_opts.nth(i).get_attribute("data-correct-index") or "0")
                        )
                        jp_v_opts.nth(wrong_idx).click()
                        new_vocab_card = page.evaluate(
                            "(dt) => JSON.parse(localStorage.getItem('db_study_history_v1') || '[]').find(c => c.id === `jp_vocab_${dt}_0`)",
                            DEMO_DATE,
                        )
                        self.assertIsNotNone(new_vocab_card)
                        self.assertNotRegex(new_vocab_card["reference"], r"^[A-D]\s+")
                        self.assertEqual(new_vocab_card["card_payload"]["type"], "mcq")
                        self.assertGreaterEqual(len(new_vocab_card["card_payload"]["options"]), 2)

                    page.evaluate(
                        "(cards) => { const cur = JSON.parse(localStorage.getItem('db_study_history_v1') || '[]'); localStorage.setItem('db_study_history_v1', JSON.stringify(cur.concat(cards))); }",
                        legacy_cards,
                    )
                    page.reload(wait_until="networkidle")
                    page.locator('.nav-button[data-tab="review"]').click()
                    self._assert_no_overflow_or_nav_clipping(page, f"{vp_name}:interactive-atomic-review")

                    if vp_name == "desktop":
                        # 2) Legacy jp_vocab recovers 4 clickable options (上/中/下/前), cleans "B 中" -> "中", and grades
                        leg_vocab = page.locator('.review-card[data-review-id="jp_vocab_legacy_1"]')
                        self.assertEqual(leg_vocab.locator(".quiz-option").count(), 4)
                        leg_vocab_texts = [
                            leg_vocab.locator(".quiz-option").nth(i).locator("span:last-child").inner_text().strip()
                            for i in range(4)
                        ]
                        self.assertEqual(set(leg_vocab_texts), {"上", "中", "下", "前"})
                        self.assertTrue(leg_vocab.locator(".atomic-answer-box").is_hidden())
                        leg_vocab.locator(".quiz-option", has_text="中").click()
                        self.assertTrue(leg_vocab.locator(".atomic-answer-box").is_visible())
                        self.assertEqual(leg_vocab.locator(".atomic-answer-box .ref-text").inner_text().strip(), "中")
                        self.assertIn("is-recommended", leg_vocab.locator('[data-fsrs-rating="3"]').get_attribute("class") or "")

                        # 3) Legacy jp_drill recovers 4 choices from JP_ADJ_BANK and supports blind typing mode
                        leg_drill = page.locator('.review-card[data-review-id="jp_drill_legacy_1"]')
                        self.assertEqual(leg_drill.locator(".drill-choice").count(), 4)
                        leg_drill.locator(".atomic-mode-toggle").click()
                        leg_drill.locator(".atomic-text-input").fill("賑やかでした")
                        leg_drill.locator(".atomic-check-btn").click()
                        self.assertTrue(leg_drill.locator(".atomic-answer-box").is_visible())
                        self.assertIn("is-correct", leg_drill.locator(".atomic-verdict").get_attribute("class") or "")

                        # 4) jp_cloze pills interactive grading
                        cloze_card = page.locator('.review-card[data-review-id="jp_cloze_new_1"]')
                        cloze_card.locator(".cloze-slot-group").nth(0).locator(".cloze-pill", has_text="で").click()
                        cloze_card.locator(".cloze-slot-group").nth(1).locator(".cloze-pill", has_text="を").click()
                        self.assertTrue(cloze_card.locator(".atomic-answer-box").is_visible())
                        self.assertIn("is-correct", cloze_card.locator(".atomic-verdict").get_attribute("class") or "")

                        # 5) jp_builder chip ordering & grading
                        jp_b = page.locator('.review-card[data-review-id="jp_builder_new_1"]')
                        for chunk in ("毎日", "図書館で", "本を", "読みます"):
                            jp_b.locator(".atomic-builder-pool .builder-chip", has_text=chunk).click()
                        jp_b.locator(".atomic-check-btn").click()
                        self.assertTrue(jp_b.locator(".atomic-answer-box").is_visible())
                        self.assertIn("is-correct", jp_b.locator(".atomic-verdict").get_attribute("class") or "")

                        # 6) en_builder chip ordering with distractor & grading
                        en_b = page.locator('.review-card[data-review-id="en_builder_new_1"]')
                        for chunk in ("She", "reads", "books", "every day"):
                            en_b.locator(".atomic-builder-pool .builder-chip", has_text=chunk).click()
                        en_b.locator(".atomic-check-btn").click()
                        self.assertTrue(en_b.locator(".atomic-answer-box").is_visible())
                        self.assertIn("is-correct", en_b.locator(".atomic-verdict").get_attribute("class") or "")

                        # 7) en_cw inline spelling input accepts suffix or full word
                        cw_card = page.locator('.review-card[data-review-id="en_cw_new_1"]')
                        cw_card.locator(".cw-review-input").fill("eloped")
                        cw_card.locator(".atomic-check-btn").click()
                        self.assertTrue(cw_card.locator(".atomic-answer-box").is_visible())
                        self.assertIn("is-correct", cw_card.locator(".atomic-verdict").get_attribute("class") or "")

                        # 8) Switching filter tabs preserves answered state
                        page.locator('[data-review-filter="en_atomic"]').click()
                        page.locator('[data-review-filter="jp_atomic"]').click()
                        self.assertTrue(
                            page.locator('.review-card[data-review-id="jp_vocab_legacy_1"] .atomic-answer-box').is_visible()
                        )

    def test_japanese_shadowing_ui_and_graceful_degradation(self) -> None:
        # 1) Degraded state when MediaRecorder is unavailable
        with self._open_page(width=1440, height=900) as page:
            page.add_init_script("Object.defineProperty(window, 'MediaRecorder', { value: undefined, configurable: true });")
            page.reload(wait_until="networkidle")
            page.locator('.nav-button[data-tab="japanese"]').click()
            page.locator('[data-subtab-group="japanese"][data-subtab-key="jp_output"]').click()
            page.locator("#jp-start-blind").click()
            support_note = page.locator('#jp-step-blind [data-jp-shadow-support-note]')
            self.assertTrue(support_note.is_visible())
            self.assertIn("不支持录音", support_note.inner_text())
            self.assertTrue(page.locator('[data-jp-shadow-rec="tr_0"]').is_disabled())

        # 2) Mocked MediaRecorder recording, playback, compare mutual exclusion, and demo downgrade (desktop + mobile)
        mock_recorder_js = """
        window.__mockJpStreamStopped = 0;
        navigator.mediaDevices = navigator.mediaDevices || {};
        navigator.mediaDevices.getUserMedia = async () => ({
          getTracks: () => [{ stop: () => { window.__mockJpStreamStopped += 1; } }],
        });
        window.MediaRecorder = class MockMediaRecorder {
          constructor(stream) {
            this.stream = stream;
            this.mimeType = 'audio/webm';
            this.ondataavailable = null;
            this.onstop = null;
          }
          start() {
            this.state = 'recording';
          }
          stop() {
            this.state = 'inactive';
            if (this.ondataavailable) {
              this.ondataavailable({ data: new Blob([new Uint8Array([1, 2, 3, 4])], { type: 'audio/webm' }) });
            }
            if (this.onstop) this.onstop();
          }
        };
        """
        for vp_name, width, height in (("desktop", 1440, 900), ("mobile", 390, 844)):
            with self.subTest(viewport=vp_name):
                with self._open_page(width=width, height=height) as page:
                    page.add_init_script(mock_recorder_js)
                    page.reload(wait_until="networkidle")
                    page.locator('.nav-button[data-tab="japanese"]').click()

                    # Dialogue line shadowing button exists if dialogue panel is rendered
                    page.locator('[data-subtab-group="japanese"][data-subtab-key="jp_listen"]').click()
                    dlg_reveal = page.locator("#jp-dialogue-reveal")
                    if dlg_reveal.count() > 0:
                        dlg_reveal.locator("summary").click()
                        self.assertTrue(page.locator('[data-jp-shadow-rec="dlg_0"]').is_visible())
                        self._assert_no_overflow_or_nav_clipping(page, f"{vp_name}:jp-shadow-dialogue")

                    # Translation example sentence shadowing full loop
                    page.locator('[data-subtab-group="japanese"][data-subtab-key="jp_output"]').click()
                    page.locator("#jp-start-blind").click()
                    rec_btn = page.locator('[data-jp-shadow-rec="tr_0"]')
                    self.assertTrue(rec_btn.is_visible())
                    self._assert_no_overflow_or_nav_clipping(page, f"{vp_name}:jp-shadow-idle")

                    rec_btn.click()
                    page.locator('[data-jp-shadow-timer="tr_0"]').wait_for(state="visible", timeout=5000)
                    self.assertIn("30.0s", page.locator('[data-jp-shadow-sec="tr_0"]').inner_text())
                    self.assertIn("停止录音", rec_btn.inner_text())

                    # Stop recording -> playback, compare, and AI eval controls appear cleanly
                    rec_btn.click()
                    playback = page.locator('[data-jp-shadow-playback="tr_0"]')
                    compare_btn = page.locator('[data-jp-shadow-compare="tr_0"]')
                    eval_btn = page.locator('[data-jp-shadow-eval="tr_0"]')
                    playback.wait_for(state="visible", timeout=5000)
                    self.assertTrue(compare_btn.is_visible())
                    self.assertTrue(eval_btn.is_visible())
                    self.assertGreaterEqual(page.evaluate("() => window.__mockJpStreamStopped"), 1)
                    self._assert_no_overflow_or_nav_clipping(page, f"{vp_name}:jp-shadow-recorded")

                    # Clicking 对比原声 pauses any active <audio> playback (single-audio mutual exclusion)
                    page.evaluate("""() => {
                      const a = document.querySelector('[data-jp-shadow-playback="tr_0"]');
                      window.__pausedCalled = false;
                      Object.defineProperty(a, 'paused', { get: () => false, configurable: true });
                      a.pause = () => { window.__pausedCalled = true; };
                    }""")
                    compare_btn.click()
                    self.assertTrue(page.evaluate("() => window.__pausedCalled"))

                    # Demo mode AI 诊错 gracefully keeps local playback & compare visible
                    eval_btn.click()
                    result_box = page.locator('[data-jp-shadow-result="tr_0"]')
                    page.wait_for_function(
                        "() => (document.querySelector('[data-jp-shadow-result=\"tr_0\"]')?.textContent || '').includes('演示模式')",
                        timeout=5000,
                    )
                    self.assertTrue(result_box.is_visible())
                    self.assertTrue(playback.is_visible())
                    self.assertTrue(compare_btn.is_visible())
                    self._assert_no_overflow_or_nav_clipping(page, f"{vp_name}:jp-shadow-result")
