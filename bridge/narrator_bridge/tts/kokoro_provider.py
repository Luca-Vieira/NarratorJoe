from __future__ import annotations

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from loguru import logger

from .base import AudioChunk, TTSProvider

# language prefix -> (espeak language, default voice, valid voice prefixes)
_LANGUAGES: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "pt": ("pt-br", "pm_alex", ("pm_", "pf_")),
    "es": ("es", "em_alex", ("em_", "ef_")),
    "en": ("en-us", "am_michael", ("am_", "af_", "bm_", "bf_")),
}


class KokoroOnnxProvider(TTSProvider):
    """
    Local high-quality TTS powered by Kokoro-82M via ONNX Runtime.
    Caps ONNX intra-op threads to prevent CPU contention with Minecraft.
    """

    name = "kokoro"

    def __init__(self, models_dir: Path, num_threads: int = 2):
        self.models_dir = models_dir
        self.num_threads = max(1, num_threads)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="kokoro-tts")
        self._kokoro = None
        self._load_error_logged = False

    def _find_model_files(self) -> tuple[Path | None, Path | None]:
        candidates = [
            self.models_dir / "kokoro-v1.0.int8.onnx",
            self.models_dir / "kokoro-v1.0.fp16.onnx",
            self.models_dir / "kokoro-v1.0.onnx",
        ]
        model_path = next((p for p in candidates if p.exists()), None)
        voices_path = self.models_dir / "voices-v1.0.bin"
        return model_path, voices_path if voices_path.exists() else None

    def is_installed(self) -> bool:
        return all(self._find_model_files())

    def _ensure_loaded(self):
        if self._kokoro is not None:
            return self._kokoro

        model_path, voices_path = self._find_model_files()
        if not model_path or not voices_path:
            if not self._load_error_logged:
                self._load_error_logged = True
                logger.warning(
                    "Kokoro-ONNX models not found in {}. Download kokoro-v1.0.int8.onnx (or kokoro-v1.0.onnx) "
                    "and voices-v1.0.bin into that folder, or switch to `/narrator tts piper` / `off`.",
                    self.models_dir,
                )
            return None

        try:
            # Cap ONNX threads on Windows so Minecraft FPS stays smooth
            os.environ.setdefault("ONNX_PROVIDER", "CPUExecutionProvider")
            os.environ.setdefault("OMP_NUM_THREADS", str(self.num_threads))
            import onnxruntime as ort
            from kokoro_onnx import Kokoro

            sess_opts = ort.SessionOptions()
            sess_opts.intra_op_num_threads = self.num_threads
            sess_opts.inter_op_num_threads = 1
            providers = ["CPUExecutionProvider"]
            available = ort.get_available_providers()
            if "CUDAExecutionProvider" in available:
                providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
            elif "DmlExecutionProvider" in available:
                providers = ["DmlExecutionProvider", "CPUExecutionProvider"]

            session = ort.InferenceSession(str(model_path), sess_options=sess_opts, providers=providers)
            self._kokoro = Kokoro.from_session(session, str(voices_path))
            logger.info(
                "Loaded Kokoro-ONNX ({}) with providers={} threads={}",
                model_path.name,
                session.get_providers(),
                self.num_threads,
            )
            return self._kokoro
        except Exception as exc:
            if not self._load_error_logged:
                self._load_error_logged = True
                logger.warning(
                    "Failed to initialize Kokoro-ONNX ({}). Install with `pip install .[kokoro]`. Falling back to subtitles.",
                    exc,
                )
            return None

    @staticmethod
    def resolve_voice(voice: str, language: str, available: set[str]) -> tuple[str, str]:
        """Falls back to the language's default when the voice belongs to another engine or language."""
        lang, default, prefixes = _LANGUAGES.get(language.lower()[:2], _LANGUAGES["en"])
        if voice in available and voice.startswith(prefixes):
            return lang, voice
        return lang, default

    def _synth_sync(self, text: str, voice: str, speed: float, language: str) -> AudioChunk | None:
        kokoro = self._ensure_loaded()
        if kokoro is None:
            return None

        lang, selected_voice = self.resolve_voice(voice, language, set(kokoro.get_voices()))
        samples, sr = kokoro.create(text, voice=selected_voice, speed=speed, lang=lang)
        arr = np.asarray(samples, dtype=np.float32)
        if arr.ndim > 1:
            arr = arr.mean(axis=1)
        return AudioChunk(samples=arr, sample_rate=int(sr), text=text)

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

    async def warmup(self) -> None:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(self._executor, self._ensure_loaded)

    def close(self) -> None:
        self._executor.shutdown(wait=False)
