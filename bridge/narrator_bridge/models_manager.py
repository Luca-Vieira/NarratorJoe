from __future__ import annotations

import asyncio
import hashlib
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import requests
from loguru import logger

_KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
_PIPER = (
    "https://huggingface.co/rhasspy/piper-voices/resolve/"
    "b35e8d70c72a6e090b48d2886a80bce91d8a9593/pt/pt_BR/faber/medium"
)
_CHUNK = 256 * 1024


@dataclass(frozen=True, slots=True)
class ModelFile:
    name: str
    url: str
    size: int
    sha256: str


# Every file is pinned by size and SHA-256: a tampered or truncated download is never loaded.
CATALOG: dict[str, tuple[ModelFile, ...]] = {
    "kokoro": (
        ModelFile(
            "kokoro-v1.0.int8.onnx",
            f"{_KOKORO}/kokoro-v1.0.int8.onnx",
            92_361_271,
            "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
        ),
        ModelFile(
            "voices-v1.0.bin",
            f"{_KOKORO}/voices-v1.0.bin",
            28_214_398,
            "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
        ),
    ),
    "piper": (
        ModelFile(
            "pt_BR-faber-medium.onnx",
            f"{_PIPER}/pt_BR-faber-medium.onnx",
            63_221_984,
            "75e913eb463db0b6ac7ddf68d3e4c9ac19ace36dc3b710a81039b448352b8ffc",
        ),
        ModelFile("pt_BR-faber-medium.onnx.json", f"{_PIPER}/pt_BR-faber-medium.onnx.json", 6_257, "6b6801319e5a70aa4d75c63343515f55d1cd671ecd1ac511586bc16216812261"),
    ),
}


class DownloadCancelled(Exception):
    pass


class ModelManager:
    """Downloads the local voice models on request so players never touch model files by hand."""

    def __init__(
        self,
        models_dir: Path,
        catalog: dict[str, tuple[ModelFile, ...]] | None = None,
        on_finished: Callable[[str, bool, str], None] | None = None,
    ):
        self.models_dir = models_dir
        self.catalog = catalog or CATALOG
        self.on_finished = on_finished
        self._cancel = threading.Event()
        self._task: asyncio.Task | None = None
        self._engine = ""
        self._done_bytes = 0
        self._total_bytes = 0
        self._error = ""

    @property
    def is_downloading(self) -> bool:
        return self._task is not None and not self._task.done()

    def total_mb(self, engine: str) -> int:
        return round(sum(f.size for f in self.catalog.get(engine, ())) / 1_000_000)

    def status(self) -> dict:
        pct = int(self._done_bytes * 100 / self._total_bytes) if self._total_bytes else 0
        return {
            "active": self.is_downloading,
            "engine": self._engine,
            "percent": min(100, pct),
            "error": self._error,
        }

    def start(self, engine: str) -> bool:
        if engine not in self.catalog or self.is_downloading:
            return False
        self._cancel.clear()
        self._engine = engine
        self._error = ""
        self._done_bytes = 0
        self._total_bytes = sum(f.size for f in self.catalog[engine])
        self._task = asyncio.create_task(self._run(engine), name=f"download-{engine}")
        return True

    def cancel(self) -> None:
        self._cancel.set()

    async def _run(self, engine: str) -> None:
        ok = False
        try:
            await asyncio.to_thread(self._download_all, engine)
            ok = True
            logger.info("Voice model '{}' installed in {}", engine, self.models_dir)
        except DownloadCancelled:
            self._error = "Download cancelado."
        except Exception as exc:
            logger.warning("Voice model '{}' download failed: {}", engine, exc)
            self._error = str(exc)[:180]
        if self.on_finished is not None:
            self.on_finished(engine, ok, self._error)

    def _download_all(self, engine: str) -> None:
        self.models_dir.mkdir(parents=True, exist_ok=True)
        for item in self.catalog[engine]:
            self._download_one(item)

    def _download_one(self, item: ModelFile) -> None:
        target = self.models_dir / item.name
        base = self._done_bytes
        if target.exists() and target.stat().st_size == item.size and _sha256(target) == item.sha256:
            self._done_bytes = base + item.size
            return

        part = target.with_name(target.name + ".part")
        have = part.stat().st_size if part.exists() else 0
        if have >= item.size:
            part.unlink()
            have = 0

        headers = {"Range": f"bytes={have}-"} if have else {}
        with requests.get(item.url, headers=headers, stream=True, timeout=(10, 30)) as resp:
            resp.raise_for_status()
            if have and resp.status_code != 206:
                have = 0  # Server ignored the range: start over
            with part.open("ab" if have else "wb") as out:
                for chunk in resp.iter_content(_CHUNK):
                    if self._cancel.is_set():
                        raise DownloadCancelled
                    out.write(chunk)
                    have += len(chunk)
                    self._done_bytes = base + have

        if part.stat().st_size != item.size or _sha256(part) != item.sha256:
            part.unlink(missing_ok=True)
            raise RuntimeError(f"Arquivo {item.name} corrompido no download. Tente novamente.")
        part.replace(target)


def _sha256(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()
