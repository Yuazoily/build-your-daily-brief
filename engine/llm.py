from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .config import LLMConfig

LOGGER = logging.getLogger(__name__)

DEEPSEEK_DEFAULT_BASE_URL = "https://api.deepseek.com/v1"
OPENAI_DEFAULT_BASE_URL = "https://api.openai.com/v1"
GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "{model}:generateContent?key={api_key}"
)
DEFAULT_JSON_SYSTEM = (
    "You are a strict JSON output assistant. Output ONLY a single valid JSON object "
    "with no markdown formatting, no code fences, and no explanatory prose."
)
RETRYABLE_HTTP_STATUS = frozenset({429, 500, 502, 503, 504})

HttpPostFn = Callable[[str, dict[str, str], dict[str, Any], int], tuple[int, str]]


@dataclass(frozen=True)
class LLMTarget:
    provider: str
    model: str
    base_url: str
    api_key_env: str
    api_key: str


def strip_json_fences(text: str) -> str:
    cleaned = str(text or "").strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


def extract_json_object(text: str) -> dict[str, Any]:
    cleaned = strip_json_fences(text)
    if not cleaned:
        raise ValueError("LLM response contained empty text.")
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError("LLM response did not contain a valid JSON object.")
        parsed = json.loads(cleaned[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("LLM JSON root must be an object.")
    return parsed


def extract_gemini_text(payload: dict[str, Any]) -> str:
    candidates = payload.get("candidates") or []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        content = candidate.get("content") or {}
        parts = content.get("parts") or []
        chunks = [
            str(part.get("text", ""))
            for part in parts
            if isinstance(part, dict) and part.get("thought") is not True and part.get("text")
        ]
        joined = strip_json_fences("".join(chunks))
        if joined:
            return joined
    raise ValueError("Gemini response contained no non-thought JSON text.")


def _default_http_post(
    url: str,
    headers: dict[str, str],
    body: dict[str, Any],
    timeout_seconds: int,
) -> tuple[int, str]:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")
        except OSError:
            pass
        finally:
            exc.close()
        return int(exc.code), err_body


def _resolve_single_target(
    provider: str,
    model: str,
    base_url: str,
    api_key_env: str,
    env: Mapping[str, str],
) -> tuple[str, str, str, str]:
    prov = provider.strip().lower()
    if prov == "deepseek":
        eff_base = (base_url.strip() or DEEPSEEK_DEFAULT_BASE_URL).rstrip("/")
        eff_model = model.strip() or "deepseek-chat"
        eff_env = api_key_env.strip() or "DEEPSEEK_API_KEY"
        eff_key = env.get(eff_env, "").strip()
        if not eff_key and base_url.strip():
            fallback_key = env.get("OPENAI_API_KEY", "").strip()
            if fallback_key:
                eff_env = "OPENAI_API_KEY"
                eff_key = fallback_key
        return eff_model, eff_base, eff_env, eff_key

    if prov == "gemini":
        eff_model = model.strip() or "gemini-2.5-flash"
        eff_env = api_key_env.strip() or "GEMINI_API_KEY"
        eff_key = env.get(eff_env, "").strip()
        return eff_model, "", eff_env, eff_key

    # openai_compatible
    eff_base = (base_url.strip() or OPENAI_DEFAULT_BASE_URL).rstrip("/")
    eff_model = model.strip() or "gpt-4o-mini"
    eff_env = api_key_env.strip() or "OPENAI_API_KEY"
    eff_key = env.get(eff_env, "").strip()
    return eff_model, eff_base, eff_env, eff_key


def resolve_provider_targets(
    llm_cfg: LLMConfig,
    env: Mapping[str, str] | None = None,
) -> list[LLMTarget]:
    environ = os.environ if env is None else env
    raw_specs: list[tuple[str, str, str, str]] = [
        (llm_cfg.provider, llm_cfg.model, llm_cfg.base_url, llm_cfg.api_key_env),
    ]
    if llm_cfg.fallback is not None:
        raw_specs.append(
            (
                llm_cfg.fallback.provider,
                llm_cfg.fallback.model,
                llm_cfg.fallback.base_url,
                llm_cfg.fallback.api_key_env,
            )
        )

    targets: list[LLMTarget] = []
    seen: set[tuple[str, str, str]] = set()
    for provider, model, base_url, api_key_env in raw_specs:
        eff_model, eff_base, eff_env, eff_key = _resolve_single_target(
            provider, model, base_url, api_key_env, environ
        )
        dedupe_key = (provider, eff_base, eff_model)
        if not eff_key or dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        targets.append(
            LLMTarget(
                provider=provider,
                model=eff_model,
                base_url=eff_base,
                api_key_env=eff_env,
                api_key=eff_key,
            )
        )
    return targets


def inspect_llm_env_status(
    llm_cfg: LLMConfig,
    env: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Return masked env-var status for diagnostics without ever exposing secret values."""
    environ = os.environ if env is None else env
    specs: list[tuple[str, str, str, str, str]] = [
        ("primary", llm_cfg.provider, llm_cfg.model, llm_cfg.base_url, llm_cfg.api_key_env),
    ]
    if llm_cfg.fallback is not None:
        specs.append(
            (
                "fallback",
                llm_cfg.fallback.provider,
                llm_cfg.fallback.model,
                llm_cfg.fallback.base_url,
                llm_cfg.fallback.api_key_env,
            )
        )
    out: list[dict[str, Any]] = []
    for role, provider, model, base_url, api_key_env in specs:
        eff_model, eff_base, eff_env, eff_key = _resolve_single_target(
            provider, model, base_url, api_key_env, environ
        )
        out.append(
            {
                "role": role,
                "provider": provider,
                "model": eff_model,
                "base_url": eff_base or "gemini-native",
                "api_key_env": eff_env,
                "configured": bool(eff_key),
            }
        )
    return out


def _chat_completions_url(base_url: str) -> str:
    clean = base_url.rstrip("/")
    if clean.endswith("/chat/completions"):
        return clean
    return f"{clean}/chat/completions"


def call_openai_compatible_json(
    *,
    base_url: str,
    api_key: str,
    model: str,
    prompt: str,
    timeout_seconds: int,
    system_prompt: str = "",
    temperature: float = 0.7,
    _http_post: HttpPostFn | None = None,
) -> dict[str, Any]:
    post = _http_post or _default_http_post
    url = _chat_completions_url(base_url)
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    sys_msg = system_prompt.strip() or DEFAULT_JSON_SYSTEM
    body: dict[str, Any] = {
        "model": model,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": sys_msg},
            {"role": "user", "content": prompt},
        ],
    }

    status, raw = post(url, headers, body, timeout_seconds)
    # Some OpenAI-compatible gateways and local models reject response_format with HTTP 400.
    if status == 400:
        retry_body = dict(body)
        retry_body.pop("response_format", None)
        status, raw = post(url, headers, retry_body, timeout_seconds)

    if status >= 400:
        raise _HttpStatusError(status, raw[:240])

    envelope = json.loads(raw)
    choices = envelope.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        raise ValueError("OpenAI-compatible response contained no choices.")
    message = choices[0].get("message") or {}
    content = str(message.get("content", ""))
    return extract_json_object(content)


def call_gemini_json(
    *,
    api_key: str,
    model: str,
    prompt: str,
    timeout_seconds: int,
    temperature: float = 0.7,
    response_schema: dict[str, Any] | None = None,
    thinking_budget: int | None = None,
    thinking_level: str | None = None,
    _http_post: HttpPostFn | None = None,
) -> dict[str, Any]:
    post = _http_post or _default_http_post
    model_str = model.strip()
    url = GEMINI_ENDPOINT.format(model=model_str, api_key=api_key)
    headers = {"Content-Type": "application/json"}
    gen_cfg: dict[str, Any] = {
        "responseMimeType": "application/json",
        "temperature": temperature,
    }
    if response_schema is not None:
        gen_cfg["responseSchema"] = response_schema
    if model_str.startswith(("gemini-4", "gemini-3")):
        eff_level = "medium" if thinking_level is None else thinking_level.strip()
        if eff_level:
            gen_cfg["thinkingConfig"] = {"thinkingLevel": eff_level}
    elif model_str.startswith("gemini-2.5") and thinking_budget is not None:
        gen_cfg["thinkingConfig"] = {"thinkingBudget": int(thinking_budget)}

    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": gen_cfg,
    }
    status, raw = post(url, headers, body, timeout_seconds)
    if status >= 400:
        raise _HttpStatusError(status, raw[:240])

    envelope = json.loads(raw)
    json_text = extract_gemini_text(envelope)
    return extract_json_object(json_text)


class _HttpStatusError(RuntimeError):
    def __init__(self, status: int, detail: str = "") -> None:
        super().__init__(f"HTTP {status}: {detail}".strip())
        self.status = int(status)


def call_llm_json(
    llm_cfg: LLMConfig,
    prompt: str,
    *,
    system_prompt: str = "",
    temperature: float = 0.7,
    response_schema: dict[str, Any] | None = None,
    thinking_budget: int | None = None,
    thinking_level: str | None = None,
    timeout_seconds: int | None = None,
    env: Mapping[str, str] | None = None,
    _http_post: HttpPostFn | None = None,
    _sleep_fn: Callable[[float], Any] | None = None,
) -> tuple[dict[str, Any] | None, str]:
    targets = resolve_provider_targets(llm_cfg, env=env)
    if not targets:
        return None, ""

    eff_timeout = max(5, int(timeout_seconds if timeout_seconds is not None else llm_cfg.timeout_seconds))
    sleep_fn = _sleep_fn or time.sleep
    retry_delays = (2.0,)

    for target in targets:
        for attempt in range(len(retry_delays) + 1):
            try:
                if target.provider == "gemini":
                    data = call_gemini_json(
                        api_key=target.api_key,
                        model=target.model,
                        prompt=prompt,
                        timeout_seconds=eff_timeout,
                        temperature=temperature,
                        response_schema=response_schema,
                        thinking_budget=thinking_budget,
                        thinking_level=thinking_level,
                        _http_post=_http_post,
                    )
                else:
                    data = call_openai_compatible_json(
                        base_url=target.base_url,
                        api_key=target.api_key,
                        model=target.model,
                        prompt=prompt,
                        timeout_seconds=eff_timeout,
                        system_prompt=system_prompt,
                        temperature=temperature,
                        _http_post=_http_post,
                    )
                return data, target.model
            except _HttpStatusError as exc:
                LOGGER.warning(
                    "LLM %s/%s failed with HTTP %d (attempt %d): %s",
                    target.provider,
                    target.model,
                    exc.status,
                    attempt + 1,
                    exc,
                )
                if exc.status in RETRYABLE_HTTP_STATUS and attempt < len(retry_delays):
                    sleep_fn(retry_delays[attempt])
                    continue
                break
            except (TimeoutError, urllib.error.URLError, OSError) as exc:
                LOGGER.warning(
                    "LLM %s/%s network error (attempt %d): %s",
                    target.provider,
                    target.model,
                    attempt + 1,
                    exc,
                )
                if attempt < len(retry_delays):
                    sleep_fn(retry_delays[attempt])
                    continue
                break
            except (ValueError, json.JSONDecodeError) as exc:
                LOGGER.warning(
                    "LLM %s/%s payload error: %s",
                    target.provider,
                    target.model,
                    exc,
                )
                break
    return None, ""
