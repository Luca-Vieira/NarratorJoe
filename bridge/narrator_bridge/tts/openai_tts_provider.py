from __future__ import annotations

import asyncio

import numpy as np
import requests
from loguru import logger

from ..config import SecretsStore
from .base import AudioChunk, TTSProvider

DEFAULT_OPENAI_TTS_MODEL = "gpt-4o-mini-tts"
DEFAULT_OPENAI_VOICE = "onyx"
OPENAI_VOICES = {
    "alloy", "ash", "ballad", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer", "verse",
}


class OpenAITTSProvider(TTSProvider):
    """Cloud TTS powered by OpenAI `/v1/audio/speech` returning raw 24kHz PCM."""

    name = "openai"

    def __init__(self, secrets: SecretsStore, base_url: str = "https://api.openai.com/v1"):
        self.secrets = secrets
        self.base_url = base_url.rstrip("/")

    def _get_api_key(self) -> str | None:
        return self.secrets.get_api_key("openai_tts") or self.secrets.get_api_key("openai")

    @staticmethod
    def resolve_voice(voice: str) -> str:
        clean = (voice or "").strip().lower()
        return clean if clean in OPENAI_VOICES else DEFAULT_OPENAI_VOICE

    def _request_pcm(self, api_key: str, text: str, voice: str, speed: float, model: str) -> bytes:
        resp = requests.post(
            f"{self.base_url}/audio/speech",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "voice": voice,
                "input": text,
                "response_format": "pcm",
                "speed": max(0.25, min(4.0, float(speed))),
            },
            timeout=15,
        )
        resp.raise_for_status()
        return resp.content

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
            logger.warning("OpenAI TTS sem API key. Use `/narrator ttskey openai <chave>` no Minecraft.")
            return None

        selected_model = model.strip() or DEFAULT_OPENAI_TTS_MODEL
        selected_voice = self.resolve_voice(voice)
        pcm_bytes = await asyncio.to_thread(
            self._request_pcm, api_key, text, selected_voice, speed, selected_model
        )
        if not pcm_bytes:
            return None
        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        return AudioChunk(samples=samples, sample_rate=24000, text=text)
