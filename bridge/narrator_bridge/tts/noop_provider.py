from __future__ import annotations

import numpy as np

from .base import AudioChunk, TTSProvider


class NoopTTSProvider(TTSProvider):
    """Subtitles-only / headless provider that generates silent timing buffers."""

    name = "off"

    async def synthesize(
        self,
        text: str,
        voice: str,
        speed: float,
        language: str,
        model: str = "",
    ) -> AudioChunk | None:
        # Return empty chunk with None so SyncEngine uses reading-time pacing for subtitles
        return None
