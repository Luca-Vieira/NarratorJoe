from __future__ import annotations

import importlib

from . import __version__
from .config import BridgeSettings
from .tts.kokoro_provider import KokoroOnnxProvider
from .tts.piper_provider import PiperOnnxProvider

_REQUIRED_MODULES = (
    "google.genai",
    "kokoro_onnx",
    "onnxruntime",
    "piper",
    "requests",
    "sounddevice",
    "soundfile",
    "websockets",
)
_SAMPLE = "Olá! Eu sou o Joe, e esta é a minha voz."


async def run_self_test(settings: BridgeSettings) -> dict:
    """Proves a packaged build is complete: imports every engine and synthesizes with installed models."""
    modules: dict[str, str] = {}
    for name in _REQUIRED_MODULES:
        try:
            importlib.import_module(name)
            modules[name] = "ok"
        except Exception as exc:
            modules[name] = f"{type(exc).__name__}: {exc}"

    voices: dict[str, str] = {}
    for provider in (
        KokoroOnnxProvider(settings.models_dir, num_threads=settings.tts_threads),
        PiperOnnxProvider(settings.models_dir),
    ):
        if not provider.is_installed():
            voices[provider.name] = "model not installed"
            continue
        try:
            chunk = await provider.synthesize(_SAMPLE, voice="", speed=1.0, language="pt-br")
            voices[provider.name] = f"ok ({chunk.duration_s:.2f}s)" if chunk else "failed"
        except Exception as exc:
            voices[provider.name] = f"{type(exc).__name__}: {exc}"
        provider.close()

    ok = all(v == "ok" for v in modules.values()) and all(
        v.startswith("ok") or v == "model not installed" for v in voices.values()
    )
    return {"ok": ok, "version": __version__, "modules": modules, "voices": voices}
