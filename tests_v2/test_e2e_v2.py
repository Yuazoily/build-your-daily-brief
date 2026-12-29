#!/usr/bin/env python3
"""Playwright real-browser E2E suite & HD demo screenshot generator for Daily Brief v2."""

from __future__ import annotations

import functools
import http.server
import socketserver
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

PROJECT_DIR = Path(__file__).resolve().parents[1]
DIST_DIR = PROJECT_DIR / "web" / "dist"
SHOT_DIR = PROJECT_DIR / "docs" / "screenshots"


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return


def _start_server(root: Path) -> tuple[socketserver.TCPServer, int]:
    handler = functools.partial(_QuietHandler, directory=str(root))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, port


def run_e2e() -> int:
    if not (DIST_DIR / "index.html").is_file():
        print(f"ERROR: Missing {DIST_DIR / 'index.html'}. Run `npm --prefix web run build` first.")
        return 1

    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    httpd, port = _start_server(DIST_DIR)
    base_url = f"http://127.0.0.1:{port}/"
    console_errors: list[str] = []
    page_errors: list[str] = []
    bad_responses: list[str] = []

    try:
        with sync_playwright() as p:
            browser = None
            for launch_kwargs in (
                {"headless": True},
                {"headless": True, "channel": "chrome"},
                {"headless": True, "channel": "msedge"},
            ):
                try:
                    browser = p.chromium.launch(**launch_kwargs)
                    break
                except Exception:
                    continue
            if browser is None:
                raise RuntimeError("No Chromium/Chrome/Edge browser available for Playwright.")
            context = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
            page = context.new_page()

            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on(
                "response",
                lambda resp: bad_responses.append(f"{resp.status} {resp.url}") if resp.status >= 400 else None,
            )

            # 1. Desktop Today view
            page.goto(base_url, wait_until="networkidle")
            page.wait_for_selector("h1:has-text('今日 10 项核心打卡')", timeout=10000)
            page.screenshot(path=str(SHOT_DIR / "desktop-today.png"), full_page=False)

            # 2. English Track: Reading MCQ + Word Completion + Auto-capture into Review
            page.locator("aside nav button:has-text('英语精练')").click()
            page.wait_for_selector("h3:has-text('阅读自测')", timeout=10000)
            page.screenshot(path=str(SHOT_DIR / "desktop-english.png"), full_page=False)

            # Answer first MCQ question (pick option 0 and option 1 checks feedback)
            first_mcq_btns = page.locator("div.rounded-xl button").filter(has_text="A").first
            if first_mcq_btns.count() > 0:
                first_mcq_btns.click()
            # Also try word completion check
            cw_btn = page.locator("button:has-text('核对答案')").first
            if cw_btn.count() > 0:
                cw_btn.click()

            # Check Listening, Writing, Speaking subtabs switch cleanly
            for sub in ("听力精练", "连词与写作", "口语跟读"):
                page.locator(f"button:has-text('{sub}')").first.click()
                page.wait_for_timeout(150)

            # 3. Japanese Track: anti-spoiler furigana check + conjugation drill
            page.locator("aside nav button:has-text('日语特训')").click()
            page.wait_for_selector("h2:has-text('文字・词汇')", timeout=10000)
            # Toggle furigana ON for reading passage
            ruby_btn = page.locator("button:has-text('假名注音')")
            if ruby_btn.count() > 0:
                ruby_btn.first.click()
                page.wait_for_timeout(150)
                # Ensure vocab quiz section itself contains ZERO <rt> furigana leaks!
                vocab_sec = page.locator("section").filter(has_text="文字・词汇").first
                rt_in_vocab = vocab_sec.locator("rt").count()
                assert rt_in_vocab == 0, f"Furigana leaked into JP vocab quiz! Found {rt_in_vocab} <rt> tags."
                # Turn ruby back off for crisp default screenshot or keep on so readers see ruby capability
                ruby_btn.first.click()
                page.wait_for_timeout(100)
            # Ensure Japanese screenshot captures from top of page
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(120)
            page.screenshot(path=str(SHOT_DIR / "desktop-japanese.png"), full_page=False)

            # Switch to Grammar & Output subtabs
            page.locator("button:has-text('语法·拼句')").first.click()
            page.wait_for_timeout(150)
            page.locator("button:has-text('变形·造句')").first.click()
            page.wait_for_selector("h2:has-text('动词变形反射训练')", timeout=5000)

            # 4. Review View: verify auto-captured card(s) appear from word completion / MCQ
            page.locator("aside nav button:has-text('间隔复习')").click()
            page.wait_for_selector("h1:has-text('FSRS-5 间隔复习')", timeout=5000)
            cards_count = page.locator("article").count()
            assert cards_count >= 1, "Expected at least 1 auto-captured review card after word-completion check."
            # Reveal & rate first card
            page.locator("button:has-text('显示答案与解析')").first.click()
            page.locator("button:has-text('良好')").first.click()
            page.wait_for_timeout(150)

            # 5. News View: dynamic categories, bilingual toggle, bookmark
            page.locator("aside nav button:has-text('双语资讯')").click()
            page.wait_for_selector("h2:has-text('今日 3 分钟脉络')", timeout=5000)
            page.locator("button:has-text('双语')").first.click()
            page.locator("article button:has-text('收藏')").first.click()
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(150)
            page.screenshot(path=str(SHOT_DIR / "desktop-news.png"), full_page=False)

            # 6. Studio View + Custom Category + Live Scenario Switcher
            page.locator("aside nav button:has-text('配置向导')").click()
            page.wait_for_selector("h1:has-text('可视化配置向导')", timeout=5000)
            page.fill("input[placeholder*='medicine']", "robotics")
            page.fill("input[placeholder*='临床医学']", "机器人前沿")
            page.locator("button:has-text('添加分类')").click()
            page.wait_for_timeout(150)
            yaml_text = page.locator("pre").first.inner_text()
            assert "robotics" in yaml_text and "机器人前沿" in yaml_text, "Custom category missing from live YAML preview!"
            page.screenshot(path=str(SHOT_DIR / "desktop-studio.png"), full_page=False)

            # Switch scenario via demo ribbon to English-Only -> Japanese tab must disappear
            page.locator("button:has-text('雅思英语单语冲刺')").first.click()
            page.wait_for_timeout(200)
            jp_nav_count = page.locator("aside nav button:has-text('日语特训')").count()
            assert jp_nav_count == 0, "Japanese nav item should disappear in IELTS English-Only scenario!"

            # Switch to News-Only via Studio starter card? Return to Today and assert Japanese gone
            page.locator("aside nav button:has-text('今日')").click()
            page.wait_for_timeout(150)
            assert page.locator("h1:has-text('今日 5 项核心打卡')").count() == 1, "Expected 5 English-only tasks!"

            # 7. Mobile Viewport (390x844) fresh load check & screenshot
            m_ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
            m_page = m_ctx.new_page()
            m_page.on("console", lambda msg: console_errors.append(f"[mobile] {msg.text}") if msg.type == "error" else None)
            m_page.on("pageerror", lambda err: page_errors.append(f"[mobile] {err}"))
            m_page.goto(base_url, wait_until="networkidle")
            m_page.wait_for_selector("h1:has-text('今日 10 项核心打卡')", timeout=10000)
            overflow = m_page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth + 1")
            assert not overflow, "Mobile horizontal overflow detected!"
            m_page.screenshot(path=str(SHOT_DIR / "mobile-view.png"), full_page=False)

            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()

    if console_errors or page_errors or bad_responses:
        print("E2E FAILURES:")
        for e in console_errors:
            print(f"  [CONSOLE ERROR] {e}")
        for e in page_errors:
            print(f"  [PAGE ERROR] {e}")
        for r in bad_responses:
            print(f"  [BAD HTTP] {r}")
        return 1

    print("OK: All Playwright E2E assertions passed with zero console/page/HTTP errors, and 6 HD screenshots captured!")
    return 0


if __name__ == "__main__":
    raise SystemExit(run_e2e())
