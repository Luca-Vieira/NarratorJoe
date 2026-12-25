import random
from pathlib import Path

from narrator_bridge.audio.player import StreamingAudioPlayer
from narrator_bridge.config import BridgeSettings, RuntimeConfig
from narrator_bridge.llm.mock_provider import MockStreamingProvider
from narrator_bridge.prompt import PromptBuilder
from narrator_bridge.schemas import LivePulsePayload, SnapshotPayload
from narrator_bridge.sync_engine import SyncEngine
from narrator_bridge.tts.noop_provider import NoopTTSProvider


def test_length_variation_short_never_picks_extended_and_long_favors_extended():
    calm = SnapshotPayload()
    calm.scene.tension = 0.1

    b_short = PromptBuilder(rng=random.Random(10))
    short_styles = []
    for _ in range(30):
        b_short.build(calm, RuntimeConfig(length_variation="short"), 1.0)
        short_styles.append(b_short.last_beat.style)
    assert "extended" not in short_styles
    assert short_styles.count("quick") > short_styles.count("standard")

    b_long = PromptBuilder(rng=random.Random(10))
    long_styles = []
    for _ in range(30):
        b_long.build(calm, RuntimeConfig(length_variation="long"), 1.0)
        long_styles.append(b_long.last_beat.style)
    assert "extended" in long_styles
    assert long_styles.count("extended") >= 8


def test_smart_silence_and_events_only_mode(tmp_path: Path):
    async def noop_send(_msg: dict):
        return None

    settings = BridgeSettings(base_dir=tmp_path)
    engine = SyncEngine(
        settings=settings,
        send_to_mod=noop_send,
        llm_provider=MockStreamingProvider(),
        tts_providers={"kokoro": NoopTTSProvider(), "off": NoopTTSProvider()},
        audio_player=StreamingAudioPlayer(headless=True),
        rng=random.Random(5),
    )

    # Idle low-tension pulse -> organic with smart_silence stays quiet
    engine.latest_pulse = LivePulsePayload(has_activity=False, tension=0.05, window_age_ms=30_000)
    settings.update_runtime({"pacing_mode": "organic", "smart_silence": True})
    assert engine._should_stay_silent_now() is True

    # Chatty mode or smart_silence=False -> speaks anyway
    settings.update_runtime({"pacing_mode": "chatty", "smart_silence": True})
    assert engine._should_stay_silent_now() is False
    settings.update_runtime({"pacing_mode": "organic", "smart_silence": False})
    assert engine._should_stay_silent_now() is False

    # events_only stays silent even with gentle mining/walking, wakes on high tension
    settings.update_runtime({"pacing_mode": "events_only", "smart_silence": True})
    engine.latest_pulse = LivePulsePayload(has_activity=True, tension=0.1, threat_count=0)
    assert engine._should_stay_silent_now() is True
    engine.latest_pulse = LivePulsePayload(has_activity=True, tension=0.65, threat_count=2)
    assert engine._should_stay_silent_now() is False

    # Quiet breather in minimal mode lasts multiple minutes
    settings.update_runtime({"pacing_mode": "minimal", "smart_silence": True})
    breather_ms = engine.sample_spacing_ms(quiet_breather=True)
    assert 120_000 <= breather_ms <= 270_000
