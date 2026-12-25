from pathlib import Path

from narrator_bridge.config import BridgeSettings, SecretsStore, mask_api_key


def test_secrets_store_persists_and_masks_api_key(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    store = SecretsStore(tmp_path / "secrets.json")
    assert store.get_api_key("gemini") is None

    masked = store.set_api_key("AIzaSyTESTKEY1234567890", provider="gemini")
    assert masked == "AIza...7890"
    assert store.get_api_key("gemini") == "AIzaSyTESTKEY1234567890"

    reloaded = SecretsStore(tmp_path / "secrets.json")
    assert reloaded.get_api_key("gemini") == "AIzaSyTESTKEY1234567890"

    reloaded.clear_api_key("gemini")
    assert reloaded.get_api_key("gemini") is None


def test_bridge_settings_runtime_update_and_variance_clamp(tmp_path: Path):
    settings = BridgeSettings(base_dir=tmp_path)
    updated = settings.update_runtime(
        {"tone": "ironic", "spacing_s": 10.0, "variance_s": 15.0, "subtitles_enabled": False}
    )
    assert updated.tone == "ironic"
    assert updated.subtitles_enabled is False
    assert updated.clamped_variance() == 9.0
    assert mask_api_key("short") == "****"
