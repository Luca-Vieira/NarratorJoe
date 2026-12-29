from __future__ import annotations

import asyncio
import threading
from collections import deque

import numpy as np
from loguru import logger

from ..tts.base import AudioChunk


class StreamingAudioPlayer:
    """
    Low-latency PCM audio player with instant pause (fade-out), smooth resume (fade-in),
    abort for urgent interrupts, and live remaining-duration telemetry.
    """

    def __init__(self, headless: bool = False):
        self.headless = headless
        self._lock = threading.Lock()
        self._queue: deque[np.ndarray] = deque()
        self._sample_rate: int = 24000
        self._volume: float = 0.9
        self._paused: bool = False
        self._fade_in_samples: int = 0
        self._stream = None
        self._sd = None
        self._init_sounddevice()

    def _init_sounddevice(self) -> None:
        if self.headless:
            return
        try:
            import sounddevice as sd

            self._sd = sd
        except Exception as exc:
            logger.warning("sounddevice unavailable ({}), running audio player in headless mode.", exc)
            self.headless = True

    def set_volume_percent(self, percent: int) -> None:
        with self._lock:
            self._volume = max(0.0, min(1.0, percent / 100.0))

    def _ensure_stream(self, sample_rate: int) -> None:
        if self.headless or self._sd is None:
            return
        if self._stream is not None and self._sample_rate == sample_rate:
            if not self._stream.active:
                self._stream.start()
            return
        self._close_stream()
        self._sample_rate = sample_rate
        try:
            self._stream = self._sd.OutputStream(
                samplerate=sample_rate,
                channels=1,
                dtype="float32",
                blocksize=1024,
                callback=self._audio_callback,
            )
            self._stream.start()
        except Exception as exc:
            logger.warning("Failed to open audio output stream ({}), switching to headless mode.", exc)
            self.headless = True
            self._stream = None

    def _close_stream(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def _audio_callback(self, outdata: np.ndarray, frames: int, time_info, status) -> None:
        outdata.fill(0.0)
        with self._lock:
            if self._paused or not self._queue:
                return
            written = 0
            vol = self._volume
            while written < frames and self._queue:
                head = self._queue[0]
                need = frames - written
                if len(head) <= need:
                    seg = head
                    self._queue.popleft()
                else:
                    seg = head[:need]
                    self._queue[0] = head[need:]

                chunk_out = seg * vol
                if self._fade_in_samples > 0:
                    n = min(len(chunk_out), self._fade_in_samples)
                    ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
                    chunk_out = chunk_out.copy()
                    chunk_out[:n] *= ramp
                    self._fade_in_samples -= n

                outdata[written : written + len(chunk_out), 0] = chunk_out
                written += len(chunk_out)

    def enqueue(self, chunk: AudioChunk) -> None:
        if len(chunk.samples) == 0:
            return
        samples = np.asarray(chunk.samples, dtype=np.float32)
        if self.headless:
            # In headless mode we simulate playback timing in wait_until_drained
            with self._lock:
                self._sample_rate = chunk.sample_rate
                self._queue.append(samples)
            return

        self._ensure_stream(chunk.sample_rate)
        with self._lock:
            self._queue.append(samples)

    def pause(self) -> None:
        with self._lock:
            self._paused = True

    def resume(self) -> None:
        with self._lock:
            if self._paused:
                self._paused = False
                self._fade_in_samples = int(self._sample_rate * 0.08)

    def abort(self) -> None:
        with self._lock:
            self._queue.clear()
            self._paused = False
            self._fade_in_samples = 0

    def is_playing(self) -> bool:
        with self._lock:
            return bool(self._queue) and not self._paused

    def has_buffered_audio(self) -> bool:
        with self._lock:
            return bool(self._queue)

    def remaining_seconds(self) -> float:
        with self._lock:
            if self._sample_rate <= 0:
                return 0.0
            total_samples = sum(len(buf) for buf in self._queue)
            return total_samples / float(self._sample_rate)

    async def wait_until_drained(
        self, cancel_event: asyncio.Event | None = None, remaining_s: float = 0.01
    ) -> None:
        """Awaits until at most `remaining_s` of queued audio is left (holding while paused)."""
        while True:
            if cancel_event is not None and cancel_event.is_set():
                self.abort()
                return
            rem = self.remaining_seconds()
            if rem <= remaining_s:
                return
            if self.headless:
                with self._lock:
                    paused = self._paused
                    if not paused and self._queue:
                        # Consume 50ms of simulated samples
                        step = max(1, int(self._sample_rate * 0.05))
                        head = self._queue[0]
                        if len(head) <= step:
                            self._queue.popleft()
                        else:
                            self._queue[0] = head[step:]
                await asyncio.sleep(0.05)
            else:
                await asyncio.sleep(min(0.05, max(0.005, rem - remaining_s)))

    def close(self) -> None:
        self.abort()
        self._close_stream()
