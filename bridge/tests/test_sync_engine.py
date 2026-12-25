import asyncio
import random
import time
from pathlib import Path

import numpy as np
import pytest

from narrator_bridge.audio.player import StreamingAudioPlayer
from narrator_bridge.config import BridgeSettings
from narrator_bridge.llm.mock_provider import MockStreamingProvider
from narrator_bridge.sync_engine import SyncEngine
from narrator_bridge.tts.base import AudioChunk, TTSProvider


class FakeTTSProvider(TTSProvider):
    name = "kokoro"

    def __init__(self, duration_s: float = 0.25):
        self.duration_s = duration_s
        self.calls: list[str] = []

    async def synthesize(
        self, text: str, voice: str, speed: float, language: str, model: str = ""
    ) -> AudioChunk | None:
        self.calls.append(text)
        sr = 16000
        samples = np.zeros(int(sr * self.duration_s), dtype=np.float32)
        return AudioChunk(samples=samples, sample_rate=sr, text=text)


def _make_snapshot_env(
    session_id: str = "s1",
    seq: int = 1,
    priority: str = "NORMAL",
    trigger: str = "lookahead_ready",
    active_ms: int = 5000,
    wall_ms: int | None = None,
    max_ttl_ms: int = 10000,
) -> dict:
    now_wall = wall_ms if wall_ms is not None else int(time.time() * 1000)
    return {
        "protocol_version": 2,
        "type": "SNAPSHOT",
        "session_id": session_id,
        "game_active_ms": active_ms,
        "wall_ms": now_wall,
        "payload": {
            "schema_version": 2,
            "sync": {
                "seq": seq,
                "captured_active_ms": active_ms,
                "captured_wall_ms": now_wall,
                "window_duration_ms": 5000,
                "trigger": trigger,
                "priority": priority,
                "max_ttl_ms": max_ttl_ms,
            },
            "scene": {"activity": "mining", "tension": 0.4},
            "player": {"name": "Luca"},
            "radar": {"threats": []},
            "episodes": [],
            "key_moments": [],
        },
    }


@pytest.mark.asyncio
async def test_sync_engine_streams_speaks_and_updates_subtitles(tmp_path: Path):
    sent: list[dict] = []

    async def send(msg: dict):
        sent.append(msg)

    settings = BridgeSettings(base_dir=tmp_path)
    fake_tts = FakeTTSProvider(duration_s=0.1)
    player = StreamingAudioPlayer(headless=True)
    engine = SyncEngine(
        settings=settings,
        send_to_mod=send,
        llm_provider=MockStreamingProvider(delay_per_chunk_s=0.005),
        tts_providers={"kokoro": fake_tts, "off": fake_tts},
        audio_player=player,
        rng=random.Random(42),
    )

    await engine.handle_envelope(
        {
            "protocol_version": 2,
            "type": "HELLO",
            "session_id": "s1",
            "game_active_ms": 1000,
            "payload": {"game_state": "ACTIVE"},
        }
    )
    await engine.handle_envelope(_make_snapshot_env(session_id="s1", seq=1))
    await asyncio.sleep(0.4)

    types = [m["type"] for m in sent]
    assert "SPEAKING_START" in types
    assert "SPEAKING_END" in types
    assert len(fake_tts.calls) >= 1
    await engine.stop()


@pytest.mark.asyncio
async def test_sync_engine_drops_stale_ttl_snapshot(tmp_path: Path):
    sent: list[dict] = []

    async def send(msg: dict):
        sent.append(msg)

    settings = BridgeSettings(base_dir=tmp_path)
    fake_tts = FakeTTSProvider(duration_s=0.1)
    engine = SyncEngine(
        settings=settings,
        send_to_mod=send,
        llm_provider=MockStreamingProvider(delay_per_chunk_s=0.005),
        tts_providers={"kokoro": fake_tts, "off": fake_tts},
        audio_player=StreamingAudioPlayer(headless=True),
    )
    await engine.handle_envelope(
        {"type": "HELLO", "session_id": "s1", "game_active_ms": 1000, "payload": {"game_state": "ACTIVE"}}
    )

    # Snapshot captured 20 seconds ago with 4s TTL -> MUST be discarded!
    old_wall = int(time.time() * 1000) - 20_000
    await engine.handle_envelope(
        _make_snapshot_env(session_id="s1", seq=1, priority="URGENT", wall_ms=old_wall, max_ttl_ms=4000)
    )
    await asyncio.sleep(0.15)

    assert fake_tts.calls == []
    assert all(m["type"] != "SPEAKING_START" for m in sent)
    await engine.stop()


@pytest.mark.asyncio
async def test_esc_pause_short_resumes_and_long_discards(tmp_path: Path):
    sent: list[dict] = []

    async def send(msg: dict):
        sent.append(msg)

    settings = BridgeSettings(base_dir=tmp_path)
    settings.update_runtime({"resume_pause_max_s": 0.15})
    fake_tts = FakeTTSProvider(duration_s=0.6)
    player = StreamingAudioPlayer(headless=True)
    engine = SyncEngine(
        settings=settings,
        send_to_mod=send,
        llm_provider=MockStreamingProvider(delay_per_chunk_s=0.005),
        tts_providers={"kokoro": fake_tts, "off": fake_tts},
        audio_player=player,
    )

    await engine.handle_envelope(
        {"type": "HELLO", "session_id": "s1", "game_active_ms": 1000, "payload": {"game_state": "ACTIVE"}}
    )
    await engine.handle_envelope(_make_snapshot_env(session_id="s1", seq=1))
    await asyncio.sleep(0.08)

    # Press ESC -> audio pauses immediately
    await engine.handle_envelope(
        {"type": "STATE_CHANGE", "session_id": "s1", "game_active_ms": 1000, "payload": {"state": "PAUSED_ESC"}}
    )
    assert not player.is_playing()

    # Wait longer than resume_pause_max_s (0.15s) -> returning to ACTIVE must discard stale audio
    await asyncio.sleep(0.22)
    await engine.handle_envelope(
        {"type": "STATE_CHANGE", "session_id": "s1", "game_active_ms": 1000, "payload": {"state": "ACTIVE"}}
    )
    assert not player.has_buffered_audio()
    await engine.stop()


@pytest.mark.asyncio
async def test_spacing_variance_bounds_and_api_key_command(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    sent: list[dict] = []

    async def send(msg: dict):
        sent.append(msg)

    settings = BridgeSettings(base_dir=tmp_path)
    engine = SyncEngine(
        settings=settings,
        send_to_mod=send,
        llm_provider=MockStreamingProvider(),
        tts_providers={"kokoro": FakeTTSProvider(), "off": FakeTTSProvider()},
        audio_player=StreamingAudioPlayer(headless=True),
        rng=random.Random(7),
    )

    await engine.handle_envelope(
        {
            "type": "CONFIG_UPDATE",
            "session_id": "s1",
            "payload": {"spacing_s": 20.0, "variance_s": 5.0},
        }
    )
    samples = [engine.sample_spacing_ms() for _ in range(50)]
    assert all(15000 <= s <= 25000 for s in samples)
    assert min(samples) < max(samples)

    await engine.handle_envelope(
        {
            "type": "API_KEY_SET",
            "session_id": "s1",
            "payload": {"provider": "gemini", "api_key": "AIzaSyFAKEKEY99887766"},
        }
    )
    acks = [m for m in sent if m["type"] == "API_KEY_RESULT"]
    assert acks and acks[-1]["payload"]["ok"] is True
    assert "AIza...7766" in acks[-1]["payload"]["message"]
    assert "AIzaSyFAKEKEY99887766" not in acks[-1]["payload"]["message"]
    await engine.stop()
