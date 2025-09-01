"""Logging configuration utilities (scaffold).

Defines `setup_logging` which configures both console and rotating file
handlers. Future enhancements: JSON formatting, per-module overrides,
and dynamic reconfiguration.
"""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
import os
import json


LOG_DIR = "logs"
LOG_FILE = os.path.join(LOG_DIR, "tinkertrade.log")


def _ensure_log_dir() -> None:
    os.makedirs(LOG_DIR, exist_ok=True)


class JsonFormatter(logging.Formatter):
    """Very simple JSON log formatter placeholder."""

    def format(self, record: logging.LogRecord) -> str:  # noqa: D401
        data = {
            "level": record.levelname,
            "name": record.name,
            "message": record.getMessage(),
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
        }
        return json.dumps(data, separators=(",", ":"))


def setup_logging(level: str = "INFO", fmt: str = "text") -> None:
    """Configure global logging handlers.

    Args:
        level: Minimum log level name.
        fmt: 'text' or 'json'.
    """
    _ensure_log_dir()
    root = logging.getLogger()
    if root.handlers:
        # Idempotency: avoid duplicate handlers if called multiple times.
        return

    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    if fmt == "json":
        formatter: logging.Formatter = JsonFormatter()
    else:
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

    file_handler = RotatingFileHandler(LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=5)
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    root.addHandler(file_handler)
    root.addHandler(console_handler)


__all__ = ["setup_logging"]
