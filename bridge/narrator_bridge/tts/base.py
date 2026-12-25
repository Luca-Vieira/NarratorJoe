from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np


@dataclass(slots=True)
class AudioChunk:
    samples: np.ndarray  # float32 mono in [-1.0, 1.0]
    sample_rate: int
    text: str

    @property
    def duration_s(self) -> float:
        if self.sample_rate <= 0 or len(self.samples) == 0:
            return 0.0
        return len(self.samples) / float(self.sample_rate)


class TTSProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def synthesize(
        self,
        text: str,
        voice: str,
        speed: float,
        language: str,
        model: str = "",
    ) -> AudioChunk | None:
        """Synthesizes text into a mono float32 AudioChunk, or None if unavailable/off."""

    async def warmup(self) -> None:
        return None

    def close(self) -> None:
        return None
