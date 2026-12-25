from __future__ import annotations

import asyncio
import json
import sys

import websockets
from loguru import logger

from .config import BridgeSettings
from .sync_engine import SyncEngine


def lower_windows_process_priority() -> None:
    """Sets BELOW_NORMAL_PRIORITY_CLASS on Windows so local TTS never stutters Minecraft."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        ctypes.windll.kernel32.SetPriorityClass(handle, BELOW_NORMAL_PRIORITY_CLASS)
        logger.debug("Windows process priority lowered to BELOW_NORMAL for Minecraft FPS protection.")
    except Exception as exc:
        logger.debug("Could not adjust Windows process priority: {}", exc)


class NarratorBridgeServer:
    """Local WebSocket server bridging the Fabric client mod with Gemini + local TTS."""

    def __init__(self, settings: BridgeSettings):
        self.settings = settings
        self._active_ws = None
        self._ws_lock = asyncio.Lock()
        self.engine = SyncEngine(settings=settings, send_to_mod=self.send_to_mod)

    async def send_to_mod(self, message: dict) -> None:
        ws = self._active_ws
        if ws is None:
            return
        try:
            await ws.send(json.dumps(message, ensure_ascii=False))
        except Exception as exc:
            logger.debug("Failed to send message to mod: {}", exc)

    async def _handle_connection(self, websocket) -> None:
        async with self._ws_lock:
            prev = self._active_ws
            self._active_ws = websocket
            if prev is not None and prev is not websocket:
                try:
                    await prev.close(code=1000, reason="Replaced by newer mod connection")
                except Exception:
                    pass

        peer = getattr(websocket, "remote_address", "local")
        logger.info("Minecraft mod connected from {}", peer)
        try:
            async for raw_text in websocket:
                try:
                    data = json.loads(raw_text)
                except json.JSONDecodeError as exc:
                    logger.warning("Invalid JSON from mod: {}", exc)
                    continue
                await self.engine.handle_envelope(data)
        except websockets.ConnectionClosed:
            logger.info("Minecraft mod disconnected.")
        finally:
            async with self._ws_lock:
                if self._active_ws is websocket:
                    self._active_ws = None
            await self.engine._cancel_active_job(reason="mod_disconnected")

    async def run_forever(self) -> None:
        lower_windows_process_priority()
        self.engine.start()
        # Pre-load active local TTS model in background so the first in-game line has no cold start
        asyncio.create_task(self.engine.tts.warmup(), name="tts-warmup")
        host = self.settings.ws_host
        port = self.settings.ws_port
        logger.info("NarratorJoe v2 Bridge listening on ws://{}:{}/ws", host, port)
        logger.info("Local models directory: {}", self.settings.models_dir.resolve())
        try:
            async with websockets.serve(self._handle_connection, host, port):
                await asyncio.Future()  # run until cancelled
        finally:
            await self.engine.stop()
