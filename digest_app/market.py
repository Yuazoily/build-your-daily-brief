from __future__ import annotations

import gzip
import json
import logging
import re
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any

from .config import AppConfig


LOGGER = logging.getLogger(__name__)

# Compact 4-tile macro reference strip for a broad student briefing.
MACRO_SPECS: tuple[tuple[str, str, str, str], ...] = (
    ("usd_cny", "美元/人民币", "CNY=X", "fx_susdcny"),
    ("usd_jpy", "美元/日元", "JPY=X", "fx_susdjpy"),
    ("sp500", "标普 500", "%5EGSPC", "gb_inx"),
    ("nasdaq", "纳斯达克", "%5EIXIC", "gb_ixic"),
)

YAHOO_CHART_URL = (
    "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=2d&interval=1d"
)
SINA_MACRO_URL = "https://hq.sinajs.cn/list=fx_susdcny,fx_susdjpy,gb_inx,gb_ixic"
_SINA_LINE_RE = re.compile(r'var hq_str_([^=]+)="(.*)";\s*$')


def _number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _percent_change(
    current: float | None,
    previous: float | None,
) -> float | None:
    if current is None or previous in (None, 0):
        return None
    return (current - previous) / previous * 100


def _fetch_bytes(
    url: str,
    user_agent: str,
    timeout_seconds: int,
    referer: str = "",
    extra_headers: dict[str, str] | None = None,
) -> bytes:
    headers = {"User-Agent": user_agent}
    if extra_headers:
        headers.update(extra_headers)
    if referer and not any(k.lower() == "referer" for k in headers):
        headers["Referer"] = referer
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        raw = response.read()
        encoding = str(response.headers.get("Content-Encoding") or "").lower()
        if "gzip" in encoding:
            return gzip.decompress(raw)
        return raw


def _parse_sina_lines(payload: bytes) -> dict[str, list[str]]:
    text = payload.decode("gbk", errors="replace")
    result: dict[str, list[str]] = {}
    for line in text.splitlines():
        match = _SINA_LINE_RE.match(line.strip())
        if match:
            result[match.group(1)] = match.group(2).split(",")
    return result


def _fetch_yahoo_quote(
    key: str,
    label: str,
    yahoo_symbol: str,
    config: AppConfig,
) -> dict[str, Any] | None:
    try:
        payload = _fetch_bytes(
            YAHOO_CHART_URL.format(symbol=yahoo_symbol),
            config.user_agent,
            config.request_timeout_seconds,
            extra_headers={
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        doc = json.loads(payload.decode("utf-8"))
        results = (doc.get("chart") or {}).get("result") or []
        if not results:
            return None
        meta = results[0].get("meta") or {}
        price = _number(meta.get("regularMarketPrice"))
        prev_close = _number(meta.get("chartPreviousClose"))
        if prev_close is None:
            prev_close = _number(meta.get("previousClose"))
        if price is None:
            return None
        change = price - prev_close if prev_close is not None else None
        change_percent = _percent_change(price, prev_close)
        return {
            "key": key,
            "label": label,
            "price": price,
            "change": change,
            "change_percent": change_percent,
            "source": "Yahoo Finance",
        }
    except Exception as exc:
        if isinstance(exc, urllib.error.HTTPError):
            exc.close()
        LOGGER.warning("Yahoo macro quote failed for %s: %s", key, exc)
        return None


def _fetch_sina_macro_fallback(config: AppConfig) -> dict[str, dict[str, Any]]:
    try:
        payload = _fetch_bytes(
            SINA_MACRO_URL,
            config.user_agent,
            config.request_timeout_seconds,
            referer="https://finance.sina.com.cn/",
        )
        lines = _parse_sina_lines(payload)
    except Exception as exc:
        if isinstance(exc, urllib.error.HTTPError):
            exc.close()
        LOGGER.warning("Sina macro fallback failed: %s", exc)
        return {}

    out: dict[str, dict[str, Any]] = {}
    for key, label, _, sina_code in MACRO_SPECS:
        if not sina_code:
            continue
        fields = lines.get(sina_code) or []
        if sina_code.startswith("fx_"):
            current = _number(fields[8]) if len(fields) > 8 else None
            pct = _number(fields[10]) if len(fields) > 10 else None
            chg = _number(fields[11]) if len(fields) > 11 else None
        else:
            current = _number(fields[1]) if len(fields) > 1 else None
            pct = _number(fields[2]) if len(fields) > 2 else None
            chg = _number(fields[4]) if len(fields) > 4 else None
        if current is None:
            continue
        out[key] = {
            "key": key,
            "label": label,
            "price": current,
            "change": chg,
            "change_percent": pct,
            "source": "新浪财经",
        }
    return out


def _compute_jpy100_cny(
    usd_cny: dict[str, Any] | None,
    usd_jpy: dict[str, Any] | None,
) -> dict[str, Any]:
    empty = {
        "key": "jpy100_cny",
        "label": "100日元/人民币",
        "price": None,
        "change": None,
        "change_percent": None,
        "source": "",
    }
    if not usd_cny or not usd_jpy:
        return empty
    cny_p = _number(usd_cny.get("price"))
    jpy_p = _number(usd_jpy.get("price"))
    if cny_p is None or jpy_p is None or cny_p <= 0 or jpy_p <= 0:
        return empty
    price = (cny_p / jpy_p) * 100.0

    def _prev(quote: dict[str, Any], cur: float) -> float | None:
        chg = _number(quote.get("change"))
        if chg is not None and (cur - chg) > 0:
            return cur - chg
        pct = _number(quote.get("change_percent"))
        if pct is not None and (1.0 + pct / 100.0) > 0:
            return cur / (1.0 + pct / 100.0)
        return None

    prev_cny = _prev(usd_cny, cny_p)
    prev_jpy = _prev(usd_jpy, jpy_p)
    change = None
    change_percent = None
    if prev_cny and prev_jpy:
        prev_cross = (prev_cny / prev_jpy) * 100.0
        change = price - prev_cross
        change_percent = _percent_change(price, prev_cross)

    return {
        "key": "jpy100_cny",
        "label": "100日元/人民币",
        "price": price,
        "change": change,
        "change_percent": change_percent,
        "source": str(usd_cny.get("source") or usd_jpy.get("source") or ""),
    }


def fetch_market_snapshot(config: AppConfig) -> dict[str, Any]:
    """Fetch a lightweight 4-tile macro snapshot (USD/CNY, 100JPY/CNY, S&P 500, Nasdaq)."""
    macro: dict[str, dict[str, Any]] = {}
    errors: list[str] = []

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            executor.submit(_fetch_yahoo_quote, key, label, y_sym, config): (key, label)
            for key, label, y_sym, _ in MACRO_SPECS
        }
        for future in as_completed(futures):
            key, label = futures[future]
            try:
                quote = future.result()
                if quote is not None:
                    macro[key] = quote
            except Exception as exc:
                errors.append(f"{label}: {exc}")

    missing_macro = [key for key, _, _, sina in MACRO_SPECS if sina and key not in macro]
    if missing_macro:
        sina_macro = _fetch_sina_macro_fallback(config)
        for key in missing_macro:
            if key in sina_macro:
                macro[key] = sina_macro[key]

    jpy100_cny = _compute_jpy100_cny(macro.get("usd_cny"), macro.get("usd_jpy"))
    raw_by_key = {key: macro.get(key) for key, _, _, _ in MACRO_SPECS}
    ordered_macro: dict[str, dict[str, Any]] = {
        "usd_cny": raw_by_key["usd_cny"] or {
            "key": "usd_cny", "label": "美元/人民币", "price": None, "change": None, "change_percent": None, "source": "",
        },
        "jpy100_cny": jpy100_cny,
        "sp500": raw_by_key["sp500"] or {
            "key": "sp500", "label": "标普 500", "price": None, "change": None, "change_percent": None, "source": "",
        },
        "nasdaq": raw_by_key["nasdaq"] or {
            "key": "nasdaq", "label": "纳斯达克", "price": None, "change": None, "change_percent": None, "source": "",
        },
    }

    return {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "macro": ordered_macro,
        "errors": errors,
    }
