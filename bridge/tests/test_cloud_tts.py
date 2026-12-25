from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from narrator_bridge.config import SecretsStore
from narrator_bridge.tts.elevenlabs_tts_provider import DEFAULT_ELEVENLABS_VOICE_ID, ElevenLabsTTSProvider
from narrator_bridge.tts.gemini_tts_provider import DEFAULT_GEMINI_VOICE, GeminiTTSProvider
from narrator_bridge.tts.openai_tts_provider import DEFAULT_OPENAI_VOICE, OpenAITTSProvider


def test_voice_resolution_falls_back_cleanly_across_providers():
    # Switching from Kokoro voice `pm_alex` to cloud providers shouldn't send invalid voice IDs
    assert GeminiTTSProvider.resolve_voice("pm_alex") == DEFAULT_GEMINI_VOICE
    assert GeminiTTSProvider.resolve_voice("kore") == "Kore"

    assert OpenAITTSProvider.resolve_voice("pm_alex") == DEFAULT_OPENAI_VOICE
    assert OpenAITTSProvider.resolve_voice("Coral") == "coral"

    assert ElevenLabsTTSProvider.resolve_voice_id("pm_alex") == DEFAULT_ELEVENLABS_VOICE_ID
    assert ElevenLabsTTSProvider.resolve_voice_id("george") == "JBFqnCBsd6RMkjVDRZzb"
    assert ElevenLabsTTSProvider.resolve_voice_id("sarah") == "EXAVITQu4vr4xnSDxMaL"
    assert ElevenLabsTTSProvider.resolve_voice_id("customVoiceId123") == "customVoiceId123"


@pytest.mark.asyncio
async def test_openai_tts_provider_decodes_24khz_pcm(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    secrets = SecretsStore(tmp_path / "secrets.json")
    secrets.set_api_key("sk-test-1234567890abcdef", provider="openai_tts")

    pcm_samples = np.array([0, 16384, -16384, 32767], dtype=np.int16)
    fake_resp = MagicMock()
    fake_resp.content = pcm_samples.tobytes()
    fake_resp.raise_for_status = MagicMock()

    captured = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["json"] = json
        return fake_resp

    monkeypatch.setattr("narrator_bridge.tts.openai_tts_provider.requests.post", fake_post)

    provider = OpenAITTSProvider(secrets)
    chunk = await provider.synthesize("Teste OpenAI", voice="ash", speed=1.1, language="pt-br", model="tts-1")
    assert chunk is not None
    assert chunk.sample_rate == 24000
    assert len(chunk.samples) == 4
    assert captured["json"]["model"] == "tts-1"
    assert captured["json"]["voice"] == "ash"


@pytest.mark.asyncio
async def test_elevenlabs_tts_provider_decodes_24khz_pcm(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    monkeypatch.setattr("narrator_bridge.tts.elevenlabs_tts_provider._has_soundfile_mp3", lambda: False)
    secrets = SecretsStore(tmp_path / "secrets.json")
    secrets.set_api_key("el-test-1234567890abcdef", provider="elevenlabs_tts")

    pcm_samples = np.zeros(2400, dtype=np.int16)
    fake_resp = MagicMock()
    fake_resp.ok = True
    fake_resp.content = pcm_samples.tobytes()

    captured = {}

    def fake_post(url, params=None, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["params"] = params
        captured["json"] = json
        return fake_resp

    monkeypatch.setattr("narrator_bridge.tts.elevenlabs_tts_provider.requests.post", fake_post)

    provider = ElevenLabsTTSProvider(secrets)
    chunk = await provider.synthesize("Teste ElevenLabs", voice="sarah", speed=1.0, language="pt-br")
    assert chunk is not None
    assert chunk.sample_rate == 24000
    assert abs(chunk.duration_s - 0.1) < 1e-4
    assert "EXAVITQu4vr4xnSDxMaL" in captured["url"]
    assert captured["params"]["output_format"] == "pcm_24000"


def test_gemini_tts_reuses_llm_key_by_default(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_TTS_API_KEY", raising=False)
    secrets = SecretsStore(tmp_path / "secrets.json")
    secrets.set_api_key("AQ.SharedGeminiKey1234", provider="gemini")

    provider = GeminiTTSProvider(secrets)
    assert provider._get_api_key() == "AQ.SharedGeminiKey1234"

    secrets.set_api_key("AQ.DedicatedTtsKey9999", provider="gemini_tts")
    assert provider._get_api_key() == "AQ.DedicatedTtsKey9999"
