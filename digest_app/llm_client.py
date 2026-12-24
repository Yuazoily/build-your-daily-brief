from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request
from typing import Any, Callable

from .config import AppConfig


LOGGER = logging.getLogger(__name__)
GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "{model}:generateContent?key={api_key}"
)
DEEPSEEK_ENDPOINT = "https://api.deepseek.com/chat/completions"
DEFAULT_DEEPSEEK_SYSTEM = (
    "You are a strict JSON output assistant. Output ONLY a single valid JSON object "
    "with no markdown formatting, no code fences, and no explanatory text."
)
_RETRYABLE_HTTP_STATUS = frozenset({429, 500, 502, 503, 504})


def _strip_json_fences(text: str) -> str:
    cleaned = str(text or "").strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


def _extract_json_text(payload: dict[str, Any]) -> str:
    candidates = payload.get("candidates") or []
    for candidate in candidates:
        content = candidate.get("content") or {}
        parts = content.get("parts") or []
        chunks = [
            str(part.get("text", ""))
            for part in parts
            if isinstance(part, dict) and not part.get("thought") and part.get("text")
        ]
        joined = _strip_json_fences("".join(chunks))
        if joined:
            return joined
    raise ValueError("Gemini response contained no JSON text.")


def call_deepseek_json(
    api_key: str,
    model: str,
    prompt: str,
    timeout_seconds: int,
    temperature: float = 0.7,
    system_prompt: str = "",
) -> dict[str, Any]:
    sys_msg = str(system_prompt or "").strip() or DEFAULT_DEEPSEEK_SYSTEM
    body = json.dumps(
        {
            "model": model,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": prompt},
            ],
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        DEEPSEEK_ENDPOINT,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        raw = response.read().decode("utf-8", errors="replace")
    parsed_envelope = json.loads(raw)
    choices = parsed_envelope.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        raise ValueError("DeepSeek response contained no choices.")
    message = choices[0].get("message") or {}
    content = _strip_json_fences(str(message.get("content", "")))
    if not content:
        raise ValueError("DeepSeek response contained empty content.")
    parsed = json.loads(content)
    if not isinstance(parsed, dict):
        raise ValueError("DeepSeek output root must be a JSON object.")
    return parsed


def call_gemini_json(
    api_key: str,
    model: str,
    prompt: str,
    timeout_seconds: int,
    *,
    temperature: float = 0.7,
    response_schema: dict[str, Any] | None = None,
    thinking_budget: int | None = None,
    thinking_level: str | None = None,
) -> dict[str, Any]:
    model_str = str(model or "").strip()
    url = GEMINI_ENDPOINT.format(model=model_str, api_key=api_key)
    generation_config: dict[str, Any] = {
        "responseMimeType": "application/json",
        "temperature": temperature,
    }
    if response_schema is not None:
        generation_config["responseSchema"] = response_schema
    if model_str.startswith(("gemini-4", "gemini-3")):
        # Avoid legacy thinkingBudget on Gemini 3/4 and cap default Gemini 4 latency from 'high' to 'medium'.
        effective_level = "medium" if thinking_level is None else str(thinking_level).strip()
        if effective_level:
            generation_config["thinkingConfig"] = {"thinkingLevel": effective_level}
    elif model_str.startswith("gemini-2.5") and thinking_budget is not None:
        generation_config["thinkingConfig"] = {"thinkingBudget": int(thinking_budget)}

    body = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": generation_config,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        raw = response.read().decode("utf-8", errors="replace")
    parsed_envelope = json.loads(raw)
    json_text = _extract_json_text(parsed_envelope)
    parsed = json.loads(json_text)
    if not isinstance(parsed, dict):
        raise ValueError("Gemini output root must be a JSON object.")
    return parsed


def call_gemini_with_fallback(
    config: AppConfig,
    api_key: str,
    prompt: str,
    *,
    temperature: float = 0.7,
    response_schema: dict[str, Any] | None = None,
    thinking_budget: int | None = None,
    thinking_level: str | None = None,
    timeout_seconds: int | None = None,
    _json_caller: Callable[..., dict[str, Any]] | None = None,
    _deepseek_caller: Callable[..., dict[str, Any]] | None = None,
    _sleep_fn: Callable[[float], Any] | None = None,
) -> tuple[dict[str, Any] | None, str]:
    provider = str(getattr(config, "learning_ai_provider", "deepseek") or "deepseek").strip().lower()
    deepseek_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    gemini_key = str(api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
    deepseek_model = (
        str(getattr(config, "learning_deepseek_model", "deepseek-flash") or "deepseek-flash").strip()
        or "deepseek-flash"
    )

    gemini_models: list[str] = []
    for candidate in (
        getattr(config, "learning_ai_model", "gemini-4-hydrogen"),
        getattr(config, "learning_ai_fallback_model", "gemini-3.8-flash"),
    ):
        cleaned = str(candidate or "").strip()
        if cleaned and cleaned not in gemini_models:
            gemini_models.append(cleaned)

    targets: list[tuple[str, str]] = []
    if provider == "gemini":
        if gemini_key:
            targets.extend(("gemini", m) for m in gemini_models)
        if deepseek_key:
            targets.append(("deepseek", deepseek_model))
    else:
        if deepseek_key:
            targets.append(("deepseek", deepseek_model))
        if gemini_key:
            targets.extend(("gemini", m) for m in gemini_models)

    if not targets:
        return None, ""

    retry_delays = (2,)
    effective_timeout = (
        max(5, int(timeout_seconds))
        if timeout_seconds is not None
        else int(getattr(config, "learning_ai_timeout_seconds", 90))
    )
    json_caller = _json_caller or call_gemini_json
    ds_caller = _deepseek_caller or call_deepseek_json
    sleep_fn = _sleep_fn or time.sleep
    use_default_gemini = (
        temperature == 0.7
        and response_schema is None
        and thinking_budget is None
        and thinking_level is None
    )

    for target_provider, model in targets:
        for attempt in range(len(retry_delays) + 1):
            try:
                if target_provider == "deepseek":
                    try:
                        data = ds_caller(
                            deepseek_key,
                            model,
                            prompt,
                            effective_timeout,
                            temperature=temperature,
                        )
                    except TypeError:
                        data = ds_caller(
                            deepseek_key,
                            model,
                            prompt,
                            effective_timeout,
                        )
                elif use_default_gemini:
                    data = json_caller(
                        gemini_key,
                        model,
                        prompt,
                        effective_timeout,
                    )
                else:
                    try:
                        data = json_caller(
                            gemini_key,
                            model,
                            prompt,
                            effective_timeout,
                            temperature=temperature,
                            response_schema=response_schema,
                            thinking_budget=thinking_budget,
                            thinking_level=thinking_level,
                        )
                    except TypeError:
                        data = json_caller(
                            gemini_key,
                            model,
                            prompt,
                            effective_timeout,
                        )
                return data, model
            except urllib.error.HTTPError as exc:
                exc.close()
                LOGGER.warning(
                    "%s call failed on %s (attempt %s): %s",
                    target_provider.title(),
                    model,
                    attempt + 1,
                    exc,
                )
                if exc.code in _RETRYABLE_HTTP_STATUS and attempt < len(retry_delays):
                    sleep_fn(retry_delays[attempt])
                    continue
                break
            except (TimeoutError, urllib.error.URLError, OSError) as exc:
                LOGGER.warning(
                    "%s network error on %s (attempt %s): %s",
                    target_provider.title(),
                    model,
                    attempt + 1,
                    exc,
                )
                if attempt < len(retry_delays):
                    sleep_fn(retry_delays[attempt])
                    continue
                break
            except (ValueError, json.JSONDecodeError) as exc:
                LOGGER.warning("%s payload error on %s: %s", target_provider.title(), model, exc)
                break
    return None, ""


call_llm_with_fallback = call_gemini_with_fallback
