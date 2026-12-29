from __future__ import annotations

import json
import unittest
from typing import Any

from engine.config import LLMConfig, LLMFallbackConfig
from engine.llm import (
    call_gemini_json,
    call_llm_json,
    call_openai_compatible_json,
    extract_gemini_text,
    inspect_llm_env_status,
)


class TestLLMClient(unittest.TestCase):
    def test_openai_compatible_strips_fences_and_retries_without_response_format_on_400(self) -> None:
        calls: list[tuple[str, dict[str, str], dict[str, Any]]] = []

        def fake_post(url: str, headers: dict[str, str], body: dict[str, Any], _timeout: int) -> tuple[int, str]:
            calls.append((url, headers, body))
            if len(calls) == 1:
                return 400, '{"error": "response_format unsupported"}'
            envelope = {
                "choices": [
                    {
                        "message": {
                            "content": '```json\n{"ok": true, "score": 5}\n```',
                        }
                    }
                ]
            }
            return 200, json.dumps(envelope)

        result = call_openai_compatible_json(
            base_url="https://relay.example/v1",
            api_key="sk-test",
            model="custom-model",
            prompt="Say ok",
            timeout_seconds=10,
            _http_post=fake_post,
        )
        self.assertEqual(result, {"ok": True, "score": 5})
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0], "https://relay.example/v1/chat/completions")
        self.assertEqual(calls[0][1]["Authorization"], "Bearer sk-test")
        self.assertIn("response_format", calls[0][2])
        self.assertNotIn("response_format", calls[1][2])

    def test_deepseek_shortcut_resolves_endpoint_and_key(self) -> None:
        seen_urls: list[str] = []

        def fake_post(url: str, headers: dict[str, str], _body: dict[str, Any], _timeout: int) -> tuple[int, str]:
            seen_urls.append(url)
            self.assertEqual(headers["Authorization"], "Bearer ds-key-123")
            return 200, json.dumps({"choices": [{"message": {"content": '{"provider":"deepseek"}'}}]})

        cfg = LLMConfig(
            provider="deepseek",
            model="deepseek-chat",
            base_url="",
            api_key_env="",
            timeout_seconds=30,
            fallback=None,
        )
        data, model = call_llm_json(
            cfg,
            "test",
            env={"DEEPSEEK_API_KEY": "ds-key-123"},
            _http_post=fake_post,
            _sleep_fn=lambda _s: None,
        )
        self.assertEqual(data, {"provider": "deepseek"})
        self.assertEqual(model, "deepseek-chat")
        self.assertEqual(seen_urls, ["https://api.deepseek.com/v1/chat/completions"])

    def test_gemini_skips_thought_parts_and_passes_schema_and_thinking_config(self) -> None:
        payload = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"thought": True, "text": '{"wrong": true}'},
                            {"text": '{"answer": "clean"}'},
                        ]
                    }
                }
            ]
        }
        self.assertEqual(extract_gemini_text(payload), '{"answer": "clean"}')

        captured_bodies: list[dict[str, Any]] = []

        def fake_post(_url: str, _headers: dict[str, str], body: dict[str, Any], _timeout: int) -> tuple[int, str]:
            captured_bodies.append(body)
            return 200, json.dumps(payload)

        schema = {"type": "OBJECT", "properties": {"answer": {"type": "STRING"}}}
        result = call_gemini_json(
            api_key="gm-key",
            model="gemini-3-flash-preview",
            prompt="hello",
            timeout_seconds=15,
            response_schema=schema,
            _http_post=fake_post,
        )
        self.assertEqual(result, {"answer": "clean"})
        gen_cfg = captured_bodies[0]["generationConfig"]
        self.assertEqual(gen_cfg["responseSchema"], schema)
        self.assertEqual(gen_cfg["thinkingConfig"], {"thinkingLevel": "medium"})

    def test_retry_on_429_and_fallback_to_secondary_provider(self) -> None:
        attempts: list[str] = []
        sleeps: list[float] = []

        def fake_post(url: str, _headers: dict[str, str], _body: dict[str, Any], _timeout: int) -> tuple[int, str]:
            attempts.append(url)
            if "deepseek.com" in url:
                return 429, "rate limited"
            return (
                200,
                json.dumps(
                    {
                        "candidates": [
                            {"content": {"parts": [{"text": '{"fallback": true}'}]}}
                        ]
                    }
                ),
            )

        cfg = LLMConfig(
            provider="deepseek",
            model="deepseek-chat",
            base_url="",
            api_key_env="",
            timeout_seconds=30,
            fallback=LLMFallbackConfig(
                provider="gemini",
                model="gemini-2.5-flash",
                base_url="",
                api_key_env="",
            ),
        )
        data, model = call_llm_json(
            cfg,
            "test",
            env={"DEEPSEEK_API_KEY": "ds-1", "GEMINI_API_KEY": "gm-2"},
            _http_post=fake_post,
            _sleep_fn=sleeps.append,
        )
        self.assertEqual(data, {"fallback": True})
        self.assertEqual(model, "gemini-2.5-flash")
        self.assertEqual(len(sleeps), 1)
        self.assertEqual(len(attempts), 3)
        self.assertIn("deepseek.com", attempts[0])
        self.assertIn("deepseek.com", attempts[1])
        self.assertIn("generativelanguage.googleapis.com", attempts[2])

    def test_no_keys_returns_none_and_status_masks_secrets(self) -> None:
        cfg = LLMConfig(
            provider="openai_compatible",
            model="local-model",
            base_url="http://localhost:11434/v1",
            api_key_env="MY_LOCAL_KEY",
            timeout_seconds=10,
            fallback=None,
        )
        self.assertEqual(call_llm_json(cfg, "hi", env={}), (None, ""))
        status = inspect_llm_env_status(cfg, env={"MY_LOCAL_KEY": "super-secret-value"})
        self.assertEqual(len(status), 1)
        self.assertTrue(status[0]["configured"])
        self.assertNotIn("super-secret-value", json.dumps(status))


if __name__ == "__main__":
    unittest.main()
