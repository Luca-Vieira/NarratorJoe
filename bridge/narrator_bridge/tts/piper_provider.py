from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from loguru import logger

from .base import AudioChunk, TTSProvider


class PiperOnnxProvider(TTSProvider):
    """Ultra-lightweight CPU local TTS powered by Piper (VITS ONNX)."""

    name = "piper"

    def __init__(self, models_dir: Path):
        self.models_dir = models_dir
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="piper-tts")
        self._loaded_voice_name: str | None = None
        self._voice = None
        self._warned = False

    def _resolve_model(self, voice: str) -> Path | None:
        if voice:
            name = voice if voice.endswith(".onnx") else f"{voice}.onnx"
            direct = self.models_dir / name
            if direct.exists() and "kokoro" not in name.lower():
                return direct
        fallback = self.models_dir / "pt_BR-faber-medium.onnx"
        if fallback.exists():
            return fallback
        any_piper = next(
            (p for p in self.models_dir.glob("*.onnx") if "kokoro" not in p.name.lower()),
            None,
        )
        return any_piper

    def is_installed(self) -> bool:
        return self._resolve_model("") is not None

    def _ensure_loaded(self, voice: str):
        model_path = self._resolve_model(voice)
        if model_path is None:
            if not self._warned:
                self._warned = True
                logger.warning(
                    "Piper voice model not found in {}. Place a Piper .onnx + .onnx.json voice "
                    "(e.g. pt_BR-faber-medium.onnx) there.",
                    self.models_dir,
                )
            return None

        if self._voice is not None and self._loaded_voice_name == model_path.name:
            return self._voice

        try:
            try:
                from piper_tts import PiperVoice
            except ImportError:  # piper-tts < 1.9
                from piper import PiperVoice

            self._voice = PiperVoice.load(str(model_path))
            self._loaded_voice_name = model_path.name
            logger.info("Loaded Piper TTS voice: {}", model_path.name)
            return self._voice
        except Exception as exc:
            if not self._warned:
                self._warned = True
                logger.warning(
                    "Failed to initialize Piper TTS ({}). Install with `pip install .[piper]`.",
                    exc,
                )
            return None

    def _synth_sync(self, text: str, voice: str, speed: float, language: str) -> AudioChunk | None:
        piper_voice = self._ensure_loaded(voice)
        if piper_voice is None:
            return None

        try:
            from piper_tts import SynthesisConfig
        except ImportError:  # piper-tts < 1.9
            from piper import SynthesisConfig

        # Piper stretches time, so a higher speed means a smaller length scale
        length_scale = piper_voice.config.length_scale / max(0.1, speed)
        chunks = list(piper_voice.synthesize(text, SynthesisConfig(length_scale=length_scale)))
        if not chunks:
            return None
        raw = b"".join(c.audio_int16_bytes for c in chunks)
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        return AudioChunk(samples=samples, sample_rate=int(chunks[0].sample_rate), text=text)

    async def warmup(self) -> None:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(self._executor, self._ensure_loaded, "")

    async def synthesize(
        self,
        text: str,
        voice: str,
        speed: float,
        language: str,
        model: str = "",
    ) -> AudioChunk | None:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, self._synth_sync, text, voice, speed, language)

    def close(self) -> None:
        self._executor.shutdown(wait=False)
