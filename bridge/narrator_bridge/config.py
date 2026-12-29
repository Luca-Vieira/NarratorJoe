from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from loguru import logger
from pydantic import BaseModel, Field, ValidationError


def mask_api_key(key: str | None) -> str:
    if not key:
        return "(nenhuma)"
    clean = key.strip()
    if len(clean) <= 8:
        return "****"
    return f"{clean[:4]}...{clean[-4:]}"


def write_atomic(path: Path, text: str, private: bool = False) -> None:
    """Replaces a file in one step. Safe when two games, each with its own bridge, share the data folder."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        if private:
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
        for wait_s in (0.01, 0.02, 0.04, 0.08, 0.16, 0.32, None):
            try:
                tmp.replace(path)
                return
            except PermissionError:  # Windows: the other bridge is reading it at this very moment
                if wait_s is None:
                    raise
                time.sleep(wait_s)
    finally:
        tmp.unlink(missing_ok=True)


class RuntimeConfig(BaseModel):
    """Live configuration synchronized with the Minecraft mod via `/narrator` commands."""

    tone: str = "chronicle"
    custom_tone: str = ""
    language: str = "pt-br"
    subtitles_enabled: bool = True
    pacing_mode: Literal["organic", "minimal", "dynamic", "chatty", "events_only"] = "organic"
    length_variation: Literal["auto", "short", "medium", "long", "varied"] = "auto"
    smart_silence: bool = True
    spacing_s: float = Field(default=15.0, ge=2.0, le=300.0)
    variance_s: float = Field(default=5.0, ge=0.0, le=120.0)
    resume_pause_max_s: float = Field(default=15.0, ge=0.0, le=120.0)
    llm_provider: str = "gemini"
    llm_model: str = "gemini-3.5-flash-lite"
    llm_base_url: str = ""  # Only for llm_provider="openai"; empty = official OpenAI endpoint
    player_nickname: str = ""
    persistent_memory: bool = True
    tts_engine: Literal["kokoro", "piper", "gemini", "openai", "elevenlabs", "off"] = "kokoro"
    tts_model: str = ""
    tts_voice: str = "pm_alex"
    tts_speed: float = Field(default=1.05, ge=0.6, le=1.8)
    volume_percent: int = Field(default=90, ge=0, le=100)
    audio_sink: Literal["bridge", "minecraft_openal"] = "bridge"

    def clamped_variance(self) -> float:
        return min(self.variance_s, max(0.0, self.spacing_s - 1.0))


class SecretsStore:
    """Local-only secret persistence for API keys set via `/narrator apikey`."""

    def __init__(self, secrets_path: Path):
        self.path = secrets_path
        self._secrets: dict[str, str] = {}
        self._loaded_stamp: tuple[int, int] | None = None
        self.load()

    def _stamp(self) -> tuple[int, int] | None:
        try:
            info = self.path.stat()
        except OSError:
            return None
        return info.st_mtime_ns, info.st_size

    def load(self) -> None:
        """Reads the file again only if it changed: another game may have saved a key meanwhile."""
        stamp = self._stamp()
        if stamp is not None and stamp != self._loaded_stamp:
            self._loaded_stamp = stamp
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self._secrets = {str(k): str(v) for k, v in data.items() if v}
            except Exception as exc:
                logger.warning("Failed to read secrets store {}: {}", self.path, exc)

    def _save(self) -> None:
        write_atomic(self.path, json.dumps(self._secrets, indent=2), private=True)
        self._loaded_stamp = self._stamp()

    def get_api_key(self, provider: str = "gemini") -> str | None:
        self.load()
        key = self._secrets.get(provider)
        if key:
            return key
        env_map = {
            "gemini": "GEMINI_API_KEY",
            "gemini_tts": "GEMINI_TTS_API_KEY",
            "openai": "OPENAI_API_KEY",
            "openai_tts": "OPENAI_API_KEY",
            "elevenlabs": "ELEVENLABS_API_KEY",
            "elevenlabs_tts": "ELEVENLABS_API_KEY",
            "anthropic": "ANTHROPIC_API_KEY",
        }
        env_name = env_map.get(provider, f"{provider.upper()}_API_KEY")
        val = os.getenv(env_name, "").strip()
        return val or None

    def set_api_key(self, api_key: str, provider: str = "gemini") -> str:
        clean = api_key.strip()
        self.load()
        self._secrets[provider] = clean
        self._save()
        return mask_api_key(clean)

    def clear_api_key(self, provider: str = "gemini") -> None:
        self.load()
        if provider in self._secrets:
            del self._secrets[provider]
            self._save()


class BridgeSettings:
    """Combines environment settings, persisted RuntimeConfig, and SecretsStore."""

    def __init__(self, base_dir: Path | None = None):
        self.base_dir = base_dir or Path.cwd()
        load_dotenv(self.base_dir / ".env")
        self.ws_host = os.getenv("NARRATOR_WS_HOST", "127.0.0.1")
        self.ws_port = int(os.getenv("NARRATOR_WS_PORT", "8765"))
        self.models_dir = Path(os.getenv("NARRATOR_MODELS_DIR", str(self.base_dir / "models")))
        self.tts_threads = max(1, min(8, int(os.getenv("NARRATOR_TTS_THREADS", "2"))))

        self.memory_dir = self.base_dir / "memory"
        self.config_path = self.base_dir / "narrator_config.json"
        self.secrets = SecretsStore(self.base_dir / "secrets.json")
        self.runtime = self._load_runtime_config()

    def _load_runtime_config(self) -> RuntimeConfig:
        if self.config_path.exists():
            try:
                raw = json.loads(self.config_path.read_text(encoding="utf-8"))
                return RuntimeConfig.model_validate(raw)
            except Exception as exc:
                logger.warning("Invalid {}, using defaults: {}", self.config_path, exc)
        cfg = RuntimeConfig()
        self.save_runtime_config(cfg)
        return cfg

    def save_runtime_config(self, cfg: RuntimeConfig | None = None) -> None:
        if cfg is not None:
            self.runtime = cfg
        try:
            write_atomic(self.config_path, self.runtime.model_dump_json(indent=2))
        except OSError as exc:
            # Only a startup default: the mod sends its own settings on every connection
            logger.warning("Could not save {}: {}", self.config_path, exc)

    def update_runtime(self, partial: dict) -> RuntimeConfig:
        merged = self.runtime.model_dump()
        for k, v in partial.items():
            if k in merged and v is not None:
                merged[k] = v
        try:
            updated = RuntimeConfig.model_validate(merged)
        except ValidationError as exc:
            # One bad field must not discard the player's other changes
            current = self.runtime.model_dump()
            for field in {str(err["loc"][0]) for err in exc.errors()}:
                logger.warning("Ignoring invalid value for '{}'", field)
                merged[field] = current[field]
            updated = RuntimeConfig.model_validate(merged)
        self.save_runtime_config(updated)
        return updated
