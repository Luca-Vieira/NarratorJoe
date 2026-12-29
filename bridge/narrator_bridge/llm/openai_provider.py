from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import AsyncIterator

import requests
from loguru import logger

from .base import LLMProvider

OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"


def is_official_openai(base_url: str) -> bool:
    return not base_url.strip() or "api.openai.com" in base_url


class OpenAICompatibleProvider(LLMProvider):
    """
    Streams from any `/chat/completions` endpoint: OpenAI, OpenRouter, Groq, or a local
    server such as Ollama and LM Studio (which need no API key).
    """

    def __init__(self, api_key: str = "", model: str = "", base_url: str = ""):
        self.reconfigure(api_key, model, base_url)

    def reconfigure(self, api_key: str, model: str, base_url: str) -> None:
        self.api_key = api_key
        self.base_url = (base_url.strip() or OPENAI_BASE_URL).rstrip("/")
        clean = model.strip()
        # A leftover Gemini model name would always 404 on the official OpenAI endpoint
        if not clean or (is_official_openai(self.base_url) and clean.startswith(("gemini", "gemma"))):
            clean = DEFAULT_OPENAI_MODEL
        self.model = clean

    def _open(self, body: dict) -> requests.Response:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        # The API key must never follow a redirect to another host
        return requests.post(
            f"{self.base_url}/chat/completions",
            headers=headers,
            json=body,
            stream=True,
            timeout=(5, 30),
            allow_redirects=False,
        )

    def _open_with_fallbacks(self, body: dict) -> requests.Response:
        for _ in range(3):
            resp = self._open(body)
            if resp.status_code == 200:
                return resp
            detail = resp.text.strip()[:300]
            status = resp.status_code
            resp.close()
            # Newer models reject `max_tokens` and/or a custom temperature
            if status == 400 and "max_tokens" in detail and "max_tokens" in body:
                body["max_completion_tokens"] = body.pop("max_tokens")
                continue
            if status == 400 and "temperature" in detail and "temperature" in body:
                del body["temperature"]
                continue
            raise RuntimeError(f"LLM HTTP {status}: {detail}")
        raise RuntimeError("LLM recusou os parâmetros da requisição.")

    async def stream_tokens(
        self,
        system_prompt: str,
        user_prompt: str,
        cancel_event: asyncio.Event,
        max_output_tokens: int = 160,
    ) -> AsyncIterator[str]:
        body = {
            "model": self.model,
            "stream": True,
            "temperature": 0.85,
            "max_tokens": max_output_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[str | Exception | None] = asyncio.Queue()
        stop = threading.Event()

        def _emit(item: str | Exception | None) -> None:
            try:
                loop.call_soon_threadsafe(queue.put_nowait, item)
            except RuntimeError:
                stop.set()  # Event loop already closed

        def _worker() -> None:
            try:
                with self._open_with_fallbacks(body) as resp:
                    for raw in resp.iter_lines():
                        if stop.is_set():
                            return
                        text = _parse_sse_line(raw)
                        if text:
                            _emit(text)
            except Exception as exc:
                _emit(exc)
            finally:
                _emit(None)

        logger.debug("Calling OpenAI-compatible stream (model={}, base_url={})", self.model, self.base_url)
        threading.Thread(target=_worker, name="llm-openai", daemon=True).start()
        try:
            while not cancel_event.is_set():
                item = await queue.get()
                if item is None:
                    return
                if isinstance(item, Exception):
                    raise item
                yield item
        finally:
            stop.set()


def _parse_sse_line(raw: bytes) -> str:
    line = raw.decode("utf-8", errors="replace").strip()
    if not line.startswith("data:"):
        return ""
    data = line[5:].strip()
    if not data or data == "[DONE]":
        return ""
    try:
        choices = json.loads(data).get("choices") or []
    except json.JSONDecodeError:
        return ""
    if not choices:
        return ""
    return (choices[0].get("delta") or {}).get("content") or ""
