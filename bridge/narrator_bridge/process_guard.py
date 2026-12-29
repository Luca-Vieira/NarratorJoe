from __future__ import annotations

import os
import sys
import threading
import time
from collections.abc import Callable

from loguru import logger


def _wait_for_exit_windows(pid: int) -> bool:
    """Blocks until `pid` exits. Returns False if the process could not be opened."""
    import ctypes
    from ctypes import wintypes

    SYNCHRONIZE = 0x00100000
    INFINITE = 0xFFFFFFFF
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)

    handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
    if not handle:
        return False
    try:
        kernel32.WaitForSingleObject(handle, INFINITE)
    finally:
        kernel32.CloseHandle(handle)
    return True


def _wait_for_exit_posix(pid: int) -> bool:
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            pass  # Alive, but owned by another user
        time.sleep(1.0)


def watch_parent(pid: int, on_exit: Callable[[], None]) -> threading.Thread:
    """Calls `on_exit` when Minecraft dies, so a crash never leaves an orphan bridge behind."""

    def _run() -> None:
        wait = _wait_for_exit_windows if sys.platform == "win32" else _wait_for_exit_posix
        if wait(pid):
            logger.info("Minecraft (PID {}) exited; shutting the bridge down.", pid)
        else:
            logger.warning("Minecraft process (PID {}) not found; shutting the bridge down.", pid)
        on_exit()

    thread = threading.Thread(target=_run, name="parent-watch", daemon=True)
    thread.start()
    return thread
