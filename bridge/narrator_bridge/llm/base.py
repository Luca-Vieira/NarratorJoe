from __future__ import annotations

import asyncio
import re
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

# Split on sentence-ending punctuation followed by whitespace (avoiding decimals like 3.5m)
_SENTENCE_BOUNDARY_RE = re.compile(r"(?<!\d)([.!?…]+)(?=\s+|$)")
_ABBREV_ENDINGS = ("sr.", "sra.", "dr.", "dra.", "prof.", "etc.", "vs.")


class SentenceChunker:
    """Incrementally buffers streamed LLM tokens and flushes complete sentences ASAP for TTS."""

    def __init__(self, min_chars: int = 18):
        self.min_chars = min_chars
        self._buf = ""

    def feed(self, token: str) -> list[str]:
        if not token:
            return []
        self._buf += token
        ready: list[str] = []

        while True:
            match = _SENTENCE_BOUNDARY_RE.search(self._buf)
            if not match:
                break
            end_idx = match.end()
            # Ensure we have whitespace after punctuation (or another char) before flushing,
            # so ellipses `...` aren't prematurely split on the first dot.
            if end_idx == len(self._buf):
                break
            candidate = self._buf[:end_idx].strip()
            lower = candidate.lower()
            if len(candidate) < self.min_chars or any(lower.endswith(a) for a in _ABBREV_ENDINGS):
                # Look for the next boundary after this one
                next_match = _SENTENCE_BOUNDARY_RE.search(self._buf, pos=end_idx)
                if not next_match or next_match.end() == len(self._buf):
                    break
                end_idx = next_match.end()
                candidate = self._buf[:end_idx].strip()

            cleaned = _clean_tts_text(candidate)
            if cleaned:
                ready.append(cleaned)
            self._buf = self._buf[end_idx:].lstrip()

        return ready

    def flush(self) -> str | None:
        cleaned = _clean_tts_text(self._buf)
        self._buf = ""
        return cleaned or None


def _clean_tts_text(text: str) -> str:
    s = text.replace("*", "").replace("_", " ").replace("`", "")
    s = re.sub(r"\s+", " ", s).strip()
    return s


class LLMProvider(ABC):
    @abstractmethod
    async def stream_tokens(
        self,
        system_prompt: str,
        user_prompt: str,
        cancel_event: asyncio.Event,
        max_output_tokens: int = 160,
    ) -> AsyncIterator[str]:
        """Yields incremental text chunks until completion or cancel_event is set."""
        if False:  # pragma: no cover
            yield ""
