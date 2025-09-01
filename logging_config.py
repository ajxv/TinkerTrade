"""Logging configuration utilities.

Provides :func:`setup_logging` which configures a global root logger with:
 - Rotating file handler (5MB * 5 backups) under ``logs/`` directory.
 - Console handler (stdout) always attached.
 - Optional JSON or plain-text formatting.

Idempotent: multiple calls won't duplicate handlers. Log level & format are
resolved from explicit parameters first, then environment variables
(`LOG_LEVEL`, `LOG_FORMAT`), finally falling back to defaults (``INFO`` / ``text``).

JSON format fields: ``timestamp``, ``level``, ``module``, ``message``.

Example:
    >>> from logging_config import setup_logging
    >>> setup_logging()  # auto-reads env vars
    >>> import logging
    >>> logging.getLogger(__name__).info("Initialized")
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
    """Simple JSON log formatter emitting a restricted key set."""

    def format(self, record: logging.LogRecord) -> str:  # noqa: D401
        data = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "module": record.name,
            "message": record.getMessage(),
        }
        return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def setup_logging(level: str | None = None, fmt: str | None = None) -> None:
    """Configure global logging handlers (idempotent).

    Parameters
    ----------
    level : str | None
        Desired minimum log level (e.g. ``"DEBUG"``). If ``None`` the
        ``LOG_LEVEL`` environment variable is used; defaults to ``INFO``.
    fmt : str | None
        Either ``"text"`` or ``"json"``. If ``None`` the ``LOG_FORMAT`` env
        var is used; defaults to ``text``.
    """
    resolved_level = (level or os.getenv("LOG_LEVEL", "INFO")).upper()
    resolved_fmt = (fmt or os.getenv("LOG_FORMAT", "text")).lower()

    _ensure_log_dir()
    root = logging.getLogger()
    if root.handlers:
        # Update level if called again but keep handlers single.
        root.setLevel(getattr(logging, resolved_level, logging.INFO))
        return

    root.setLevel(getattr(logging, resolved_level, logging.INFO))

    if resolved_fmt == "json":
        formatter: logging.Formatter = JsonFormatter()
    else:
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

    file_handler = RotatingFileHandler(
        LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=5
    )
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    root.addHandler(file_handler)
    root.addHandler(console_handler)


__all__ = ["setup_logging"]
