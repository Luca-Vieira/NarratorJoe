from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from loguru import logger

from .config import BridgeSettings
from .server import NarratorBridgeServer


def main() -> None:
    base_dir = Path.cwd()
    logger.remove()

    # Guard against pythonw.exe on Windows where sys.stderr is None
    if sys.stderr is not None:
        logger.add(
            sys.stderr,
            level="INFO",
            format="<green>{time:HH:mm:ss}</green> | <level>{level:<7}</level> | {message}",
        )

    logger.add(
        base_dir / "bridge.log",
        level="INFO",
        rotation="5 MB",
        retention=2,
        encoding="utf-8",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level:<7} | {message}",
    )

    settings = BridgeSettings(base_dir=base_dir)
    server = NarratorBridgeServer(settings)
    try:
        asyncio.run(server.run_forever())
    except KeyboardInterrupt:
        logger.info("NarratorJoe Bridge encerrado pelo usuário.")


if __name__ == "__main__":
    main()
