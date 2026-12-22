"""Centralized logging configuration with rotating file output."""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

APP_DIR_NAME = "PointCloudViewer"
LOG_FILE_NAME = "app.log"
MAX_LOG_BYTES = 2 * 1024 * 1024  # 2 MB per file
BACKUP_COUNT = 3

_CONFIGURED = False


def get_app_data_dir() -> Path:
    """Return the writable per-user application data directory.

    Uses ``%LOCALAPPDATA%\\PointCloudViewer`` on Windows, falling back to a local
    ``logs``-capable directory inside the current working directory if unavailable.
    """
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / APP_DIR_NAME
    return Path.home() / f".{APP_DIR_NAME.lower()}"


def setup_logging(level: int = logging.INFO) -> Path | None:
    """Configure root logging once with console and rotating file handlers.

    Returns the log file path when file logging is active, or ``None`` if the
    file handler could not be created (e.g., restricted filesystem permissions).
    """
    global _CONFIGURED
    root_logger = logging.getLogger()
    if _CONFIGURED:
        root_logger.setLevel(level)
        return None

    root_logger.setLevel(level)
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console_handler = logging.StreamHandler()
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    log_path: Path | None = None
    try:
        log_dir = get_app_data_dir() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / LOG_FILE_NAME
        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=MAX_LOG_BYTES,
            backupCount=BACKUP_COUNT,
            encoding="utf-8",
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)
    except OSError:
        log_path = None
        root_logger.warning("File logging disabled because log directory is not writable.")

    _CONFIGURED = True
    return log_path
