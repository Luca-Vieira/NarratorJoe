from __future__ import annotations

import argparse
import asyncio
import json
import multiprocessing
import os
import sys
from pathlib import Path

from loguru import logger

from narrator_bridge import __version__
from narrator_bridge.config import BridgeSettings
from narrator_bridge.process_guard import watch_parent
from narrator_bridge.server import NarratorBridgeServer


MAX_LOG_BYTES = 5 * 1024 * 1024


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="narratorjoe-bridge", description="NarratorJoe local AI + voice bridge")
    parser.add_argument("--data-dir", type=Path, help="Folder for settings, API keys, voice models and logs")
    parser.add_argument("--port", type=int, help="WebSocket port (default 8765)")
    parser.add_argument("--parent-pid", type=int, help="Exit automatically when this process exits")
    parser.add_argument("--self-test", type=Path, metavar="REPORT", help="Check the bundled engines, write a JSON report and exit")
    return parser.parse_args(argv)


def _default_data_dir() -> Path:
    # Packaged executable: keep data next to it. From source: the current folder, as always.
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else Path.cwd()


def _setup_logging(data_dir: Path) -> None:
    logger.remove()
    # sys.stderr is None under pythonw.exe and in the windowed executable
    if sys.stderr is not None:
        logger.add(
            sys.stderr,
            level="INFO",
            format="<green>{time:HH:mm:ss}</green> | <level>{level:<7}</level> | {message}",
        )
    log_file = data_dir / "bridge.log"
    # Rotated only at startup: Windows cannot rename the file while another game's bridge writes to it
    try:
        if log_file.stat().st_size > MAX_LOG_BYTES:
            log_file.replace(data_dir / "bridge.old.log")
    except OSError:
        pass
    logger.add(
        log_file,
        level="INFO",
        encoding="utf-8",
        diagnose=False,  # Never dump local variables: they may hold API keys
        format="{time:YYYY-MM-DD HH:mm:ss} | {process} | {level:<7} | {message}",
    )


def _run_self_test(settings: BridgeSettings, report: Path) -> int:
    from narrator_bridge.self_test import run_self_test

    result = asyncio.run(run_self_test(settings))
    report.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0 if result["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    multiprocessing.freeze_support()
    args = _parse_args(argv)
    data_dir = (args.data_dir or _default_data_dir()).expanduser().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    _setup_logging(data_dir)

    try:
        settings = BridgeSettings(base_dir=data_dir)
        if args.port:
            settings.ws_port = args.port
        if args.self_test:
            return _run_self_test(settings, args.self_test)
        if args.parent_pid:
            watch_parent(args.parent_pid, on_exit=lambda: os._exit(0))

        logger.info("NarratorJoe Bridge {} starting (data: {})", __version__, data_dir)
        asyncio.run(NarratorBridgeServer(settings).run_forever())
    except KeyboardInterrupt:
        logger.info("NarratorJoe Bridge encerrado pelo usuário.")
    except Exception:
        # The windowed executable would otherwise pop a native error dialog over the game
        logger.exception("Bridge stopped by a fatal error")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
