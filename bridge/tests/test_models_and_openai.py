import asyncio
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from narrator_bridge.llm.openai_provider import DEFAULT_OPENAI_MODEL, OpenAICompatibleProvider
from narrator_bridge.models_manager import ModelFile, ModelManager
from narrator_bridge.tts.kokoro_provider import KokoroOnnxProvider

MODEL = bytes(range(256)) * 4000


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.ranges.append(self.headers.get("Range"))
        start = int((self.headers.get("Range") or "bytes=0-")[6:-1])
        body = MODEL[start:]
        self.send_response(206 if start else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.bodies.append(body)
        if "max_tokens" in body:
            payload, status = b'{"error": "Unsupported parameter: max_tokens"}', 400
        else:
            events = [{"choices": [{"delta": {"content": t}}]} for t in ("Olá, ", "você é ", "corajoso!")]
            payload = "".join(f"data: {json.dumps(e, ensure_ascii=False)}\n\n" for e in events).encode()
            payload, status = payload + b"data: [DONE]\n\n", 200
        self.send_response(status)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture
def http():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.ranges, server.bodies = [], []
    server.url = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def _manager(tmp_path: Path, url: str, sha256: str):
    results = []
    catalog = {"kokoro": (ModelFile("voice.bin", f"{url}/voice.bin", len(MODEL), sha256),)}
    return ModelManager(tmp_path, catalog, on_finished=lambda *a: results.append(a)), results


async def test_model_download_resumes_and_verifies(tmp_path: Path, http):
    (tmp_path / "voice.bin.part").write_bytes(MODEL[:1000])
    manager, results = _manager(tmp_path, http.url, hashlib.sha256(MODEL).hexdigest())
    assert manager.start("kokoro")
    assert not manager.start("kokoro")  # Only one download at a time
    await manager._task
    assert http.ranges == ["bytes=1000-"]
    assert (tmp_path / "voice.bin").read_bytes() == MODEL
    assert results == [("kokoro", True, "")]
    assert manager.status()["percent"] == 100


async def test_corrupted_model_is_never_installed(tmp_path: Path, http):
    manager, results = _manager(tmp_path, http.url, "0" * 64)
    manager.start("kokoro")
    await manager._task
    assert list(tmp_path.iterdir()) == []
    assert results[0][1] is False


async def test_openai_compatible_stream_adapts_rejected_parameters(http):
    provider = OpenAICompatibleProvider(model="local-model", base_url=http.url)
    tokens = [t async for t in provider.stream_tokens("sys", "user", asyncio.Event())]
    assert "".join(tokens) == "Olá, você é corajoso!"
    assert "max_completion_tokens" in http.bodies[-1]


def test_openai_ignores_leftover_gemini_model_only_on_official_endpoint():
    assert OpenAICompatibleProvider(model="gemini-3.5-flash-lite").model == DEFAULT_OPENAI_MODEL
    local = OpenAICompatibleProvider(model="gemma-3-4b-it", base_url="http://localhost:1234/v1/")
    assert (local.model, local.base_url) == ("gemma-3-4b-it", "http://localhost:1234/v1")


def test_kokoro_replaces_voice_from_another_engine_or_language():
    voices = {"pm_alex", "pf_dora", "am_michael", "em_alex"}
    resolve = KokoroOnnxProvider.resolve_voice
    assert resolve("pf_dora", "pt-br", voices) == ("pt-br", "pf_dora")
    assert resolve("Charon", "pt-br", voices) == ("pt-br", "pm_alex")
    assert resolve("pm_alex", "en-us", voices) == ("en-us", "am_michael")
    assert resolve("", "es", voices) == ("es", "em_alex")
