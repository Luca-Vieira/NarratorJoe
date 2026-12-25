from __future__ import annotations

import re

import numpy as np
from loguru import logger

from ..config import SecretsStore
from .base import AudioChunk, TTSProvider

DEFAULT_GEMINI_TTS_MODEL = "gemini-2.5-flash-preview-tts"
DEFAULT_GEMINI_VOICE = "Charon"

GEMINI_VOICES = {
    "zephyr", "puck", "charon", "kore", "fenrir", "leda", "orus", "aoede",
    "callirrhoe", "autonoe", "enceladus", "iapetus", "umbriel", "algieba",
    "despina", "erinome", "algenib", "rasalgethi", "laomedeia", "achernar",
    "alnilam", "schedar", "gacrux", "pulcherrima", "achird", "zubenelgenubi",
    "vindemiatrix", "sadachbia", "sadaltager", "sulafat",
}

_RATE_RE = re.compile(r"rate=(\d+)")


class GeminiTTSProvider(TTSProvider):
    """
    Cloud TTS powered by Google Gemini native audio output.
    Automatically reuses the Gemini LLM API key if no separate `gemini_tts` key is set.
    """

    name = "gemini"

    def __init__(self, secrets: SecretsStore):
        self.secrets = secrets
        self._client = None
        self._client_key: str | None = None

    def _get_api_key(self) -> str | None:
        return self.secrets.get_api_key("gemini_tts") or self.secrets.get_api_key("gemini")

    def _ensure_client(self, api_key: str):
        if self._client is None or self._client_key != api_key:
            from google import genai
            from google.genai import types

            self._client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(api_version="v1beta"),
            )
            self._client_key = api_key
        return self._client

    @staticmethod
    def resolve_voice(voice: str) -> str:
        clean = (voice or "").strip()
        if clean.lower() in GEMINI_VOICES:
            return clean.capitalize()
        return DEFAULT_GEMINI_VOICE

    async def synthesize(
        self,
        text: str,
        voice: str,
        speed: float,
        language: str,
        model: str = "",
    ) -> AudioChunk | None:
        api_key = self._get_api_key()
        if not api_key:
            logger.warning("Gemini TTS sem API key. Use `/narrator apikey <chave>` ou `/narrator ttskey gemini <chave>`.")
            return None

        from google.genai import types

        selected_model = model.strip() or DEFAULT_GEMINI_TTS_MODEL
        selected_voice = self.resolve_voice(voice)
        client = self._ensure_client(api_key)

        config = types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=selected_voice)
                )
            ),
        )

        response = await client.aio.models.generate_content(
            model=selected_model,
            contents=text,
            config=config,
        )

        candidates = getattr(response, "candidates", None) or []
        for cand in candidates:
            content = getattr(cand, "content", None)
            parts = getattr(content, "parts", None) or []
            for part in parts:
                inline = getattr(part, "inline_data", None)
                if inline and getattr(inline, "data", None):
                    raw_bytes: bytes = inline.data
                    mime = getattr(inline, "mime_type", "") or ""
                    rate_match = _RATE_RE.search(mime)
                    sample_rate = int(rate_match.group(1)) if rate_match else 24000
                    samples = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32) / 32768.0
                    return AudioChunk(samples=samples, sample_rate=sample_rate, text=text)

        logger.warning("Gemini TTS returned no inline audio data for model={}", selected_model)
        return None
