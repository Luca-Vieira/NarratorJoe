import asyncio
import json
import time
from pathlib import Path

import numpy as np
import pytest
import websockets

from narrator_bridge.audio.player import StreamingAudioPlayer
from narrator_bridge.config import BridgeSettings
from narrator_bridge.llm.mock_provider import MockStreamingProvider
from narrator_bridge.server import NarratorBridgeServer
from narrator_bridge.sync_engine import SyncEngine
from narrator_bridge.tts.base import AudioChunk, TTSProvider

KEY_ENV_VARS = ("GEMINI_API_KEY", "OPENAI_API_KEY", "ELEVENLABS_API_KEY")


class FakeTTS(TTSProvider):
    def __init__(self, duration_s: float = 0.3, error: Exception | None = None):
        self.duration_s = duration_s
        self.error = error

    async def synthesize(self, text, voice, speed, language, model="") -> AudioChunk | None:
        if self.error:
            raise self.error
        return AudioChunk(np.zeros(int(16000 * self.duration_s), dtype=np.float32), 16000, text)


@pytest.fixture(autouse=True)
def _no_real_keys(monkeypatch):
    for name in KEY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def _engine(tmp_path: Path, tts: TTSProvider, llm=None):
    sent: list[tuple[float, dict]] = []

    async def send(msg: dict):
        sent.append((time.monotonic(), msg))

    engine = SyncEngine(
        settings=BridgeSettings(base_dir=tmp_path),
        send_to_mod=send,
        llm_provider=llm,
        tts_providers={"kokoro": tts, "off": tts},
        audio_player=StreamingAudioPlayer(headless=True),
    )
    return engine, sent


async def _hello(engine: SyncEngine, state: str = "ACTIVE", world: str = "", session: str = "s1"):
    await engine.handle_envelope(
        {"type": "HELLO", "session_id": session, "payload": {"game_state": state, "world_id": world}}
    )


def _snapshot(session: str = "s1") -> dict:
    sync = {"captured_wall_ms": int(time.time() * 1000), "max_ttl_ms": 10_000, "captured_active_ms": 60_000}
    moment = {"salience": 90, "event": "advancement_unlocked", "detail": "Diamantes!"}
    return {"type": "SNAPSHOT", "session_id": session, "payload": {"sync": sync, "key_moments": [moment]}}


def _of(sent, *types):
    return [(t, m) for t, m in sent if m["type"] in types]


async def _finish(engine: SyncEngine):
    job = engine._active_job
    assert job is not None
    await asyncio.wait_for(asyncio.gather(job.task, return_exceptions=True), 8)


async def test_each_subtitle_waits_for_the_previous_sentence_audio(tmp_path: Path):
    llm = MockStreamingProvider(
        ["Primeira frase bem completa. ", "Segunda frase bem completa. ", "Terceira."], delay_per_chunk_s=0
    )
    engine, sent = _engine(tmp_path, FakeTTS(duration_s=0.6), llm)
    await _hello(engine)
    await engine.handle_envelope(_snapshot())
    await _finish(engine)

    shown = _of(sent, "SPEAKING_START", "SPEAKING_CHUNK")
    assert len(shown) == 3
    # Synthesis is instant here, so without the hand-off all subtitles would show at once
    assert shown[1][0] - shown[0][0] > 0.35
    assert shown[2][0] - shown[1][0] > 0.35
    end = _of(sent, "SPEAKING_END")[-1][1]["payload"]
    assert end["text"] == "Primeira frase bem completa. Segunda frase bem completa. Terceira."


async def test_tts_failure_falls_back_to_subtitles_and_warns_once(tmp_path: Path):
    llm = MockStreamingProvider(["Uma frase curta."], delay_per_chunk_s=0)
    engine, sent = _engine(tmp_path, FakeTTS(error=RuntimeError("HTTP 401: invalid_api_key")), llm)
    await _hello(engine)
    for _ in range(2):
        await engine.handle_envelope(_snapshot())
        await _finish(engine)

    assert len(_of(sent, "SPEAKING_START")) == 2
    notices = _of(sent, "NOTICE")
    assert len(notices) == 1
    assert "recusada" in notices[0][1]["payload"]["message"]


@pytest.mark.parametrize("state", ["IN_MENU", "PAUSED_ESC"])
async def test_voice_test_plays_outside_active_gameplay_without_ai_key(tmp_path: Path, state: str):
    engine, sent = _engine(tmp_path, FakeTTS(duration_s=0.1))
    await _hello(engine, state)
    await engine.handle_envelope({"type": "SAY", "session_id": "s1", "payload": {"text": "Testando a voz."}})
    await _finish(engine)
    assert _of(sent, "SPEAKING_START")[0][1]["payload"]["text"] == "Testando a voz."
    assert not _of(sent, "NOTICE")


async def test_missing_ai_key_points_to_config_screen(tmp_path: Path):
    engine, sent = _engine(tmp_path, FakeTTS())
    await _hello(engine)
    await engine.handle_envelope(_snapshot())
    assert "/narrator config" in _of(sent, "NOTICE")[0][1]["payload"]["message"]


async def test_local_llm_server_needs_no_key(tmp_path: Path):
    engine, _ = _engine(tmp_path, FakeTTS())
    engine.settings.update_runtime({"llm_provider": "openai"})
    assert engine._llm_needs_key()
    engine.settings.update_runtime({"llm_base_url": "http://127.0.0.1:11434/v1"})
    assert not engine._llm_needs_key()


async def test_narrative_memory_survives_between_sessions_of_the_same_world(tmp_path: Path):
    llm = MockStreamingProvider(["Diamantes, finalmente."], delay_per_chunk_s=0)
    engine, _ = _engine(tmp_path, FakeTTS(duration_s=0.05), llm)
    await _hello(engine, world="sp:Meu Mundo")
    await engine.handle_envelope(_snapshot())
    await _finish(engine)

    reopened, sent = _engine(tmp_path, FakeTTS(), llm)
    await _hello(reopened, world="sp:Meu Mundo", session="s2")
    prompt = reopened.prompt_builder.narrative_memory.render_for_prompt()
    assert "RETORNO" in prompt
    assert "[sessão anterior] Conquista: Diamantes!" in prompt
    assert "Diamantes, finalmente." in prompt

    await _hello(reopened, world="sp:Outro", session="s3")
    assert "Diamantes" not in reopened.prompt_builder.narrative_memory.render_for_prompt()

    await _hello(reopened, world="sp:Meu Mundo", session="s4")
    await reopened.handle_envelope({"type": "MEMORY_CLEAR", "session_id": "s4", "payload": {}})
    assert not list((tmp_path / "memory").glob("*.json"))


def test_one_invalid_field_keeps_the_other_changes(tmp_path: Path):
    settings = BridgeSettings(base_dir=tmp_path)
    updated = settings.update_runtime({"tts_speed": 99, "volume_percent": 40})
    assert (updated.tts_speed, updated.volume_percent) == (1.05, 40)


async def test_server_rejects_browsers_and_survives_bad_messages(tmp_path: Path):
    settings = BridgeSettings(base_dir=tmp_path)
    server = NarratorBridgeServer(settings)
    async with websockets.serve(server._handle_connection, "127.0.0.1", 0, origins=[None]) as ws_server:
        port = ws_server.sockets[0].getsockname()[1]
        url = f"ws://127.0.0.1:{port}/ws"
        with pytest.raises(websockets.InvalidStatus):
            await websockets.connect(url, origin="https://evil.example")

        async with websockets.connect(url) as ws:
            await ws.send(json.dumps({"type": "STATE_CHANGE", "payload": {"state": "NOT_A_STATE"}}))
            await ws.send(json.dumps({"type": "HELLO", "session_id": "x", "payload": {"game_state": "IN_MENU"}}))
            reply = json.loads(await asyncio.wait_for(ws.recv(), 3))
            assert reply["type"] == "BRIDGE_STATUS"
    await server.engine.stop()
