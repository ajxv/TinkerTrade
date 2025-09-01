"""Symbol universe acquisition utilities.

Logic determines which symbols to trade based on configuration:

Sources
-------
 - 'broker' : delegate to broker.get_symbols()
 - 'nifty50': return built-in NIFTY50 constant list
 - 'custom' : read symbols from a ``symbols.txt`` file (one per line)

Caching
-------
Results are cached per (source, file_path) tuple to avoid repeated I/O or
broker calls within a single process run. Pass ``force_refresh=True`` to
override cache.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Tuple, Dict
import os
import logging
import re

from config import Settings
from core.broker_interface import Broker

logger = logging.getLogger(__name__)

NIFTY50: List[str] = [
    # Representative list (can be updated to exact current constituents later)
    "ADANIPORTS", "ASIANPAINT", "AXISBANK", "BAJAJ-AUTO", "BAJFINANCE",
    "BAJAJFINSV", "BHARTIARTL", "BPCL", "BRITANNIA", "CIPLA", "COALINDIA",
    "DIVISLAB", "DRREDDY", "EICHERMOT", "GRASIM", "HCLTECH", "HDFCBANK",
    "HDFCLIFE", "HEROMOTOCO", "HINDALCO", "HINDUNILVR", "ICICIBANK",
    "INDUSINDBK", "INFY", "ITC", "JSWSTEEL", "KOTAKBANK", "LT",
    "M&M", "MARUTI", "NESTLEIND", "NTPC", "ONGC", "POWERGRID",
    "RELIANCE", "SBILIFE", "SBIN", "SHREECEM", "SUNPHARMA", "TATACONSUM",
    "TATAMOTORS", "TATASTEEL", "TCS", "TECHM", "TITAN", "ULTRACEMCO",
    "UPL", "WIPRO", "ADANIENT", "HDFC"
]

DEFAULT_SYMBOLS_FILE = "symbols.txt"
_CACHE: Dict[Tuple[str, str | None], List[str]] = {}
_ALLOWED_PATTERN = re.compile(r"^[A-Z0-9.\-&]+$")


def resolve_symbols_file_path(settings: Settings) -> Path:
    """Return the effective path to the custom symbols file.

    Honors the SYMBOLS_FILE environment variable if set; otherwise uses
    DEFAULT_SYMBOLS_FILE relative to the working directory.
    """
    env_path = os.getenv("SYMBOLS_FILE")
    path = Path(env_path) if env_path else Path(DEFAULT_SYMBOLS_FILE)
    return path


def _load_custom_symbols(path: Path, *, force_refresh: bool) -> List[str]:
    if not path.exists():
        raise FileNotFoundError(
            f"Custom symbols file not found at {path}. Create it or copy symbols.example.txt -> symbols.txt"
        )
    cache_key = ("custom", str(path.resolve()))
    if not force_refresh and cache_key in _CACHE:
        return list(_CACHE[cache_key])

    raw_lines = path.read_text().splitlines()
    symbols: List[str] = []
    duplicates: set[str] = set()
    seen: set[str] = set()
    for raw in raw_lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        # Uppercase and strip trailing separators
        cleaned = line.upper()
        if cleaned.endswith((",", ";")):
            logger.debug("Stripping trailing delimiter from symbol '%s'", cleaned)
            cleaned = cleaned.rstrip(",;")
        if not _ALLOWED_PATTERN.match(cleaned):
            logger.warning("Skipping invalid symbol '%s' (allowed A-Z 0-9 . - &)", raw)
            continue
        if cleaned in seen:
            duplicates.add(cleaned)
            continue
        seen.add(cleaned)
        symbols.append(cleaned)

    if not symbols:
        raise ValueError(
            f"No valid symbols found in {path}. Edit the file (see symbols.example.txt for guidance)."
        )
    if duplicates:
        logger.warning(
            "Duplicate symbols removed: %s", ", ".join(sorted(duplicates))
        )
    _CACHE[cache_key] = symbols
    return list(symbols)


def get_symbols(settings: Settings, broker: Broker, *, force_refresh: bool = False) -> List[str]:
    """Return symbol list based on settings.symbols_source.

    References symbols.example.txt in repository root for custom format
    guidance.
    """
    source = settings.symbols_source.lower().strip()

    if source == "custom":
        path = resolve_symbols_file_path(settings)
        return _load_custom_symbols(path, force_refresh=force_refresh)

    cache_key = (source, None)
    if source == "broker":
        if not force_refresh and cache_key in _CACHE:
            return list(_CACHE[cache_key])
        symbols = broker.get_symbols()
        _CACHE[cache_key] = symbols
        return list(symbols)

    if source == "nifty50":
        if not force_refresh and cache_key in _CACHE:
            return list(_CACHE[cache_key])
        _CACHE[cache_key] = list(NIFTY50)
        return list(_CACHE[cache_key])

    raise ValueError(f"Unsupported symbols_source: {settings.symbols_source}")


__all__ = [
    "get_symbols",
    "NIFTY50",
    "resolve_symbols_file_path",
    "DEFAULT_SYMBOLS_FILE",
]
