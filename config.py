"""Configuration loading for TinkerTrade (scaffold).

Provides a Settings dataclass with environment-driven defaults. Later steps will
extend validation, dynamic strategy parameter parsing, and precedence handling
with CLI overrides (CLI > ENV > Defaults).
"""
from __future__ import annotations

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    """Application settings derived from environment variables.

    This is a minimal placeholder; future iterations will incorporate
    parsing of strategy params, validation, and live-trading safeguards.
    """

    broker: str = os.getenv("BROKER", "simulated")
    strategy: str = os.getenv("STRATEGY", "macd")
    simulation: bool = os.getenv("SIMULATION", "true").lower() == "true"
    symbols_source: str = os.getenv("SYMBOLS_SOURCE", "nifty50")
    candle_interval: str = os.getenv("CANDLE_INTERVAL", "5m")
    candle_limit: int = int(os.getenv("CANDLE_LIMIT", "150"))
    order_quantity: int = int(os.getenv("ORDER_QUANTITY", "1"))
    strategy_params_raw: str = os.getenv("STRATEGY_PARAMS", "")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    log_format: str = os.getenv("LOG_FORMAT", "text")  # or 'json'


_cached_settings: Settings | None = None


def get_settings() -> Settings:
    """Return cached settings instance (simple singleton pattern)."""
    global _cached_settings
    if _cached_settings is None:
        _cached_settings = Settings()
    return _cached_settings


__all__ = ["Settings", "get_settings"]
