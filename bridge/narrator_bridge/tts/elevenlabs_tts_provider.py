from __future__ import annotations

import asyncio

import numpy as np
import requests
from loguru import logger

from ..config import SecretsStore
from .base import AudioChunk, TTSProvider

DEFAULT_ELEVENLABS_MODEL = "eleven_flash_v2_5"
DEFAULT_ELEVENLABS_VOICE_ID = "pNInz6obpgDQGcFmaJgB"  # Adam

ELEVENLABS_VOICE_ALIASES: dict[str, str] = {
    "adam": "pNInz6obpgDQGcFmaJgB",
    "rachel": "21m00Tcm4TlvDq8ikWAM",
    "domi": "AZnzlk1XvdvUeBnXmlld",
    "bella": "EXAVITQu4vr4xnSDxMaL",
    "antoni": "ErXwobaYiN019PkySvjV",
    "elli": "MF3mGyEYCl7XYWbV9V6O",
    "josh": "TxGEqnHWrfWFTfGW9XjX",
}

_NON_ELEVEN_PREFIXES = ("pm_", "pf_", "af_", "am_", "bf_", "bm_", "pt_br-")


class ElevenLabsTTSProvider(TTSProvider):
    """Low-latency cloud TTS powered by ElevenLabs returning raw 24kHz PCM."""

    name = "elevenlabs"

    def __init__(self, secrets: SecretsStore, base_url: str = "https://api.elevenlabs.io/v1"):
        self.secrets = secrets
        self.base_url = base_url.rstrip("/")

    def _get_api_key(self) -> str | None:
        return self.secrets.get_api_key("elevenlabs_tts") or self.secrets.get_api_key("elevenlabs")

    @staticmethod
    def resolve_voice_id(voice: str) -> str:
        clean = (voice or "").strip()
        lower = clean.lower()
        if not clean or lower.startswith(_NON_ELEVEN_PREFIXES) or lower in {"onyx", "ash", "alloy", "charon", "kore"}:
            return DEFAULT_ELEVENLABS_VOICE_ID
        if lower in ELEVENLABS_VOICE_ALIASES:
            return ELEVENLABS_VOICE_ALIASES[lower]
        # Accept any custom ElevenLabs voice_id directly
        return clean

    def _request_pcm(self, api_key: str, text: str, voice_id: str, model: str) -> bytes:
        resp = requests.post(
            f"{self.base_url}/text-to-speech/{voice_id}",
            params={"output_format": "pcm_24000"},
            headers={
                "xi-api-key": api_key,
                "Content-Type": "application/json",
            },
            json={
                "text": text,
                "model_id": model,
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
            logger.warning("ElevenLabs TTS sem API key. Use `/narrator ttskey elevenlabs <chave>` no Minecraft.")
            return None

        selected_model = model.strip() or DEFAULT_ELEVENLABS_MODEL
        voice_id = self.resolve_voice_id(voice)
        pcm_bytes = await asyncio.to_thread(self._request_pcm, api_key, text, voice_id, selected_model)
        if not pcm_bytes:
            return None
        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        return AudioChunk(samples=samples, sample_rate=24000, text=text)
