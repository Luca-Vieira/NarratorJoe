from __future__ import annotations

import asyncio
import io

import numpy as np
import requests
from loguru import logger

from ..config import SecretsStore
from .base import AudioChunk, TTSProvider

DEFAULT_ELEVENLABS_MODEL = "eleven_flash_v2_5"
DEFAULT_ELEVENLABS_VOICE_ID = "JBFqnCBsd6RMkjVDRZzb"  # George (official current premade voice)

ELEVENLABS_VOICE_ALIASES: dict[str, str] = {
    "george": "JBFqnCBsd6RMkjVDRZzb",
    "roger": "CwhRBWXzGAHq8TQ4Fs17",
    "sarah": "EXAVITQu4vr4xnSDxMaL",
    "laura": "FGY2WhTYpPnrIDTdsKH5",
    "charlie": "IKne3meq5aSn9XLyUdCD",
    "callum": "N2lVS1w4EtoT3dr4eOWO",
    "liam": "TX3LPaxmHKxFdv7VOQHJ",
    "charlotte": "XB0fDUnXU5powFXDhCwa",
    "alice": "Xb7hH8MSUJpSbSDYk0k2",
    "matilda": "XrExE9yKIg1WjnnlVkGX",
    "will": "bIHbv24MWmeRgasZH58o",
    "jessica": "cgSgspJ2msm6clMCkdW9",
    "eric": "cjVigY5qzO86Huf0OWal",
    "chris": "iP95p4xoKVk53GoZ742B",
    "brian": "nPczCjzI2devNBz1zQrb",
    "daniel": "onwK4e9ZLuTAKqWW03F9",
    "lily": "pFZP5JQG7iQjIQuC4Bku",
    "bill": "pqHfZKP75CvOlQylNhV4",
    # Legacy aliases mapped to active equivalents
    "adam": "JBFqnCBsd6RMkjVDRZzb",
    "rachel": "EXAVITQu4vr4xnSDxMaL",
    "josh": "nPczCjzI2devNBz1zQrb",
}

_NON_ELEVEN_PREFIXES = ("pm_", "pf_", "af_", "am_", "bf_", "bm_", "pt_br-")
_OTHER_PROVIDER_VOICES = {"onyx", "ash", "alloy", "echo", "coral", "verse", "charon", "kore", "puck", "fenrir", "aoede"}


def _has_soundfile_mp3() -> bool:
    try:
        import soundfile as sf

        return "MP3" in sf.available_formats()
    except Exception:
        return False


class ElevenLabsTTSProvider(TTSProvider):
    """
    Low-latency cloud TTS powered by ElevenLabs.
    Uses `mp3_44100_128` (supported on all tiers including Free) decoded in memory via soundfile,
    falling back to `pcm_24000` if MP3 decoding is unavailable.
    """

    name = "elevenlabs"

    def __init__(self, secrets: SecretsStore, base_url: str = "https://api.elevenlabs.io/v1"):
        self.secrets = secrets
        self.base_url = base_url.rstrip("/")
        self._fallback_voice_id: str | None = None

    def _get_api_key(self) -> str | None:
        return self.secrets.get_api_key("elevenlabs_tts") or self.secrets.get_api_key("elevenlabs")

    @staticmethod
    def resolve_voice_id(voice: str) -> str:
        clean = (voice or "").strip()
        lower = clean.lower()
        if not clean or lower.startswith(_NON_ELEVEN_PREFIXES) or lower in _OTHER_PROVIDER_VOICES:
            return DEFAULT_ELEVENLABS_VOICE_ID
        if lower in ELEVENLABS_VOICE_ALIASES:
            return ELEVENLABS_VOICE_ALIASES[lower]
        return clean

    def _discover_account_voice(self, api_key: str) -> str | None:
        if self._fallback_voice_id:
            return self._fallback_voice_id
        try:
            resp = requests.get(
                f"{self.base_url}/voices",
                headers={"xi-api-key": api_key},
                timeout=10,
            )
            if resp.ok:
                voices = resp.json().get("voices") or []
                if voices and voices[0].get("voice_id"):
                    self._fallback_voice_id = str(voices[0]["voice_id"])
                    logger.info(
                        "Discovered available ElevenLabs voice: {} ({})",
                        voices[0].get("name", "?"),
                        self._fallback_voice_id,
                    )
                    return self._fallback_voice_id
        except Exception as exc:
            logger.debug("Could not list ElevenLabs voices: {}", exc)
        return None

    def _request_audio(self, api_key: str, text: str, voice_id: str, model: str, output_format: str) -> bytes:
        resp = requests.post(
            f"{self.base_url}/text-to-speech/{voice_id}",
            params={"output_format": output_format},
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
        if not resp.ok:
            detail = (resp.text or "").strip()[:220]
            raise RuntimeError(f"ElevenLabs HTTP {resp.status_code}: {detail}")
        return resp.content

    def _decode_audio(self, raw_bytes: bytes, output_format: str, text: str) -> AudioChunk:
        if output_format.startswith("pcm_"):
            rate = int(output_format.split("_", 1)[1])
            samples = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32) / 32768.0
            return AudioChunk(samples=samples, sample_rate=rate, text=text)

        import soundfile as sf

        data, sr = sf.read(io.BytesIO(raw_bytes), dtype="float32")
        arr = np.asarray(data, dtype=np.float32)
        if arr.ndim > 1:
            arr = arr.mean(axis=1)
        return AudioChunk(samples=arr, sample_rate=int(sr), text=text)

    def _synth_sync(self, api_key: str, text: str, voice_id: str, model: str) -> AudioChunk | None:
        fmt = "mp3_44100_128" if _has_soundfile_mp3() else "pcm_24000"
        try:
            raw = self._request_audio(api_key, text, voice_id, model, fmt)
            return self._decode_audio(raw, fmt, text)
        except RuntimeError as exc:
            err = str(exc)
            # If the voice_id is invalid/unavailable on this account, auto-discover the first voice
            if ("HTTP 400" in err or "HTTP 404" in err) and "voice" in err.lower():
                alt = self._discover_account_voice(api_key)
                if alt and alt != voice_id:
                    raw = self._request_audio(api_key, text, alt, model, fmt)
                    return self._decode_audio(raw, fmt, text)
            raise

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
        return await asyncio.to_thread(self._synth_sync, api_key, text, voice_id, selected_model)
