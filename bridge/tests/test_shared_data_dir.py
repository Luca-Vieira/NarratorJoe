"""Two games open at once run two bridges over the same data folder."""
import threading
import time
from pathlib import Path

from narrator_bridge.config import SecretsStore, write_atomic


def test_a_key_saved_by_one_game_is_kept_and_seen_by_the_other(tmp_path: Path):
    path = tmp_path / "secrets.json"
    first, second = SecretsStore(path), SecretsStore(path)

    first.set_api_key("gemini-key", "gemini")
    second.set_api_key("eleven-key", "elevenlabs_tts")

    assert first.get_api_key("elevenlabs_tts") == "eleven-key"
    assert SecretsStore(path).get_api_key("gemini") == "gemini-key"


def test_a_key_removed_by_one_game_is_gone_for_the_other(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    path = tmp_path / "secrets.json"
    first = SecretsStore(path)
    first.set_api_key("gemini-key", "gemini")
    second = SecretsStore(path)

    second.clear_api_key("gemini")

    assert first.get_api_key("gemini") is None


def test_readers_never_see_a_half_written_file(tmp_path: Path):
    path = tmp_path / "shared.json"
    texts = {"a" * 200_000, "b" * 200_000}
    write_atomic(path, "a" * 200_000)
    done = threading.Event()
    seen: set[str] = set()

    def read():
        while not done.is_set():
            try:
                seen.add(path.read_text(encoding="utf-8"))
            except PermissionError:
                pass  # Windows, during the swap itself
            time.sleep(0.001)

    reader = threading.Thread(target=read)
    reader.start()
    try:
        for i in range(60):
            write_atomic(path, ("a" if i % 2 else "b") * 200_000)
    finally:
        done.set()
        reader.join()

    assert seen <= texts
    assert [p.name for p in tmp_path.iterdir()] == ["shared.json"]
