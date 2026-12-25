from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from loguru import logger

from .base import LLMProvider

FALLBACK_FLASH_MODEL = "gemini-3.5-flash-lite"


def _is_gemma(model: str) -> bool:
    return model.strip().lower().startswith("gemma")


def _needs_v1beta(model: str) -> bool:
    lower = model.lower()
    return _is_gemma(lower) or any(tag in lower for tag in ("latest", "preview", "exp"))


class GeminiStreamingProvider(LLMProvider):
    """
    Google Gemini & Gemma async streaming provider using the official `google-genai` SDK.
    - Supports `gemma-*` models natively (merges system prompt into user contents, omits
      unsupported `system_instruction` and `thinking_config`, uses `v1beta`).
    - Minimizes thinking overhead on Gemini 2.5/3.x for lowest TTFT.
    - Automatically selects `v1beta` for `-latest`/`-preview`/`gemma` models (and falls back on 404).
    - Automatically falls back to `gemini-3.5-flash-lite` on temporary 503/429 spikes.
    """

    def __init__(self, api_key: str, model: str = FALLBACK_FLASH_MODEL):
        self.api_key = api_key
        self.model = model
        self._client = None
        self._client_api_version: str | None = None

    def _ensure_client(self, api_version: str | None = None):
        target_version = api_version or ("v1beta" if _needs_v1beta(self.model) else "v1")
        if self._client is None or self._client_api_version != target_version:
            from google import genai
            from google.genai import types

            self._client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(api_version=target_version),
            )
            self._client_api_version = target_version
        return self._client

    def reconfigure(self, api_key: str | None = None, model: str | None = None) -> None:
        if api_key is not None and api_key != self.api_key:
            self.api_key = api_key
            self._client = None
            self._client_api_version = None
        if model is not None and model != self.model:
            self.model = model
            desired = "v1beta" if _needs_v1beta(self.model) else "v1"
            if self._client_api_version != desired:
                self._client = None
                self._client_api_version = None

    def _build_request(
        self,
        system_prompt: str,
        user_prompt: str,
        model_name: str,
        with_thinking: bool = True,
        max_output_tokens: int = 160,
    ):
        from google.genai import types

        if _is_gemma(model_name):
            # Gemma models on Gemini Developer API reject separate system_instruction & thinking_config
            merged_contents = f"INSTRUÇÕES DO NARRADOR:\n{system_prompt}\n\n{user_prompt}"
            config = types.GenerateContentConfig(
                temperature=0.85,
                max_output_tokens=max_output_tokens,
            )
            return merged_contents, config

        kwargs: dict = {
            "system_instruction": system_prompt,
            "temperature": 0.85,
            "max_output_tokens": max_output_tokens,
        }
        if with_thinking:
            lower = model_name.lower()
            if "2.5" in lower:
                kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
            else:
                kwargs["thinking_config"] = types.ThinkingConfig(
                    thinking_level=types.ThinkingLevel.MINIMAL
                )
        return user_prompt, types.GenerateContentConfig(**kwargs)

    async def _open_stream(
        self,
        model_name: str,
        system_prompt: str,
        user_prompt: str,
        api_version: str | None = None,
        max_output_tokens: int = 160,
    ):
        client = self._ensure_client(api_version=api_version)
        contents, config = self._build_request(
            system_prompt, user_prompt, model_name, with_thinking=True, max_output_tokens=max_output_tokens
        )
        logger.debug("Calling Gemini/Gemma stream (model={}, api_version={}, max_tokens={})", model_name, self._client_api_version, max_output_tokens)
        try:
            return await client.aio.models.generate_content_stream(
                model=model_name,
                contents=contents,
                config=config,
            )
        except Exception as exc:
            err_str = str(exc)
            # If a model rejects thinking_config or developer instructions, retry cleanly without them
            if "400" in err_str and ("thinking" in err_str.lower() or "developer instruction" in err_str.lower()):
                logger.debug("Model {} rejected thinking/system config, retrying with inline prompt.", model_name)
                plain_contents, plain_cfg = self._build_request(
                    system_prompt, user_prompt, "gemma-compat" if "developer instruction" in err_str.lower() else model_name,
                    with_thinking=False,
                    max_output_tokens=max_output_tokens,
                )
                return await client.aio.models.generate_content_stream(
                    model=model_name,
                    contents=plain_contents,
                    config=plain_cfg,
                )
            raise

    async def stream_tokens(
        self,
        system_prompt: str,
        user_prompt: str,
        cancel_event: asyncio.Event,
        max_output_tokens: int = 160,
    ) -> AsyncIterator[str]:
        if not self.api_key:
            raise RuntimeError("Gemini API key não configurada. Use `/narrator apikey <chave>` no Minecraft.")

        model_to_use = self.model
        try:
            stream = await self._open_stream(model_to_use, system_prompt, user_prompt, max_output_tokens=max_output_tokens)
        except Exception as exc:
            err_str = str(exc)
            if "404" in err_str and self._client_api_version != "v1beta":
                logger.info("Model {} returned 404 on {}, retrying with v1beta...", model_to_use, self._client_api_version)
                try:
                    stream = await self._open_stream(
                        model_to_use, system_prompt, user_prompt, api_version="v1beta", max_output_tokens=max_output_tokens
                    )
                except Exception as exc2:
                    if ("404" in str(exc2) or "503" in str(exc2) or "429" in str(exc2)) and model_to_use != FALLBACK_FLASH_MODEL:
                        logger.warning(
                            "Model {} unavailable ({}), falling back to {}",
                            model_to_use,
                            exc2,
                            FALLBACK_FLASH_MODEL,
                        )
                        stream = await self._open_stream(
                            FALLBACK_FLASH_MODEL, system_prompt, user_prompt, api_version="v1", max_output_tokens=max_output_tokens
                        )
                    else:
                        raise
            elif ("503" in err_str or "404" in err_str or "429" in err_str) and model_to_use != FALLBACK_FLASH_MODEL:
                logger.warning("Model {} unavailable/exhausted ({}), falling back to {}", model_to_use, err_str, FALLBACK_FLASH_MODEL)
                stream = await self._open_stream(
                    FALLBACK_FLASH_MODEL, system_prompt, user_prompt, api_version="v1", max_output_tokens=max_output_tokens
                )
            else:
                raise

        async for chunk in stream:
            if cancel_event.is_set():
                logger.debug("Gemini stream cancelled mid-flight.")
                break
            text = getattr(chunk, "text", None)
            if text:
                yield text
