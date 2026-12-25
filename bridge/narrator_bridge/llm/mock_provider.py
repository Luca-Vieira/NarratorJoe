from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from .base import LLMProvider


class MockStreamingProvider(LLMProvider):
    """Deterministic async streaming provider for unit tests and offline dry-runs."""

    def __init__(self, chunks: list[str] | None = None, delay_per_chunk_s: float = 0.02):
        self.chunks = chunks or [
            "Nas profundezas da caverna, ",
            "o aventureiro escuta passos suspeitos atrás de si. ",
            "Melhor manter a espada em mãos!",
        ]
        self.delay_per_chunk_s = delay_per_chunk_s

    async def stream_tokens(
        self,
        system_prompt: str,
        user_prompt: str,
        cancel_event: asyncio.Event,
        max_output_tokens: int = 160,
    ) -> AsyncIterator[str]:
        for chunk in self.chunks:
            if cancel_event.is_set():
                return
            if self.delay_per_chunk_s > 0:
                await asyncio.sleep(self.delay_per_chunk_s)
            if cancel_event.is_set():
                return
            yield chunk
