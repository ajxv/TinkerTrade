"""Application configuration management.

The :class:`Settings` dataclass centralizes environment-driven configuration.
It loads values from the process environment (optionally from a ``.env`` file
if present) and provides a ``validate`` method enforcing basic invariants.

CLI argument parsing (later phase) will override these values with precedence:
``CLI > ENV > defaults``.

Key Fields (current focus):
 - broker_name: Selected broker (default ``angelone`` per spec request)
 - strategy_name: Selected strategy module (default ``macd``)
 - simulation: Boolean flag; must be true unless explicitly running live
 - symbols_source: Source for symbol universe (``nifty50`` / ``broker`` / ``custom``)
 - candle_interval: Generic string like ``5m`` / ``15m`` / ``1h``
 - candle_limit: Number of candles to fetch; must be > 50 (validation rule)
 - order_quantity: Default order size (>=1)
 - timezone: IANA timezone string (default ``Asia/Kolkata``)
 - Angel One credential placeholders (not validated unless live mode later)

Additional fields retained (log_level, log_format) to support existing
logging initialization. Future expansions will parse strategy parameter
strings into structured dictionaries.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import os
from typing import Any, Dict
import logging

try:  # Best-effort .env loading; silently continue if unavailable.
    from dotenv import load_dotenv  # type: ignore
except Exception:  # pragma: no cover
    load_dotenv = None  # type: ignore

if load_dotenv:  # pragma: no cover - trivial pass-through
    load_dotenv()


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _parse_int(value: str | None, default: int) -> int:
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Environment-backed application settings with validation.

    Use :func:`get_settings` to obtain a cached, validated instance.
    """

    # Core selection
    broker_name: str = os.getenv("BROKER", "angelone")
    strategy_name: str = os.getenv("STRATEGY", "macd")

    # Execution / mode
    simulation: bool = _parse_bool(os.getenv("SIMULATION"), True)
    # Data-only mode (fetch market data, build reports, NO order placement)
    data_only: bool = _parse_bool(os.getenv("DATA_ONLY"), False)

    # Market data / symbols
    symbols_source: str = os.getenv("SYMBOLS_SOURCE", "nifty50")
    candle_interval: str = os.getenv("CANDLE_INTERVAL", "5m")
    candle_limit: int = _parse_int(os.getenv("CANDLE_LIMIT"), 150)
    order_quantity: int = _parse_int(os.getenv("ORDER_QUANTITY"), 1)
    timezone: str = os.getenv("TIMEZONE", "Asia/Kolkata")
    # Order product (e.g., CNC for delivery, MIS for intraday). Default CNC is
    # safest. Brokers ignoring this will treat as no-op.
    order_product: str = os.getenv("ORDER_PRODUCT", "CNC").upper()
    # Exit management toggles
    enable_stop_exit: bool = _parse_bool(os.getenv("ENABLE_STOP_EXIT"), True)
    enable_target_exit: bool = _parse_bool(os.getenv("ENABLE_TARGET_EXIT"), True)
    auto_squareoff_cutoff: str | None = os.getenv("AUTO_SQUAREOFF_CUTOFF")
    # Auto symbol selection toggles
    auto_select_symbol: bool = _parse_bool(os.getenv("AUTO_SELECT_SYMBOL"), False)
    auto_select_candidates: int = _parse_int(os.getenv("AUTO_SELECT_CANDIDATES"), 50)
    auto_select_source: str = os.getenv("AUTO_SELECT_SOURCE", "nifty50")
    auto_select_refresh_minutes: int = _parse_int(os.getenv("AUTO_SELECT_REFRESH_MINUTES"), 0)
    # Resume capability
    resume_enabled: bool = _parse_bool(os.getenv("RESUME_ENABLED"), False)
    resume_strict: bool = _parse_bool(os.getenv("RESUME_STRICT"), False)
    # Capital-aware selection / reporting
    capital: float | None = (
        float(os.getenv("CAPITAL")) if os.getenv("CAPITAL") else None
    )
    trade_type: str = os.getenv("TRADE_TYPE", "intraday")
    risk_per_trade_pct: float = float(os.getenv("RISK_PER_TRADE_PCT", "0.01"))
    min_liquidity_turnover: float = float(os.getenv("MIN_LIQUIDITY_TURNOVER", "0"))
    generate_symbol_report: bool = _parse_bool(os.getenv("GENERATE_SYMBOL_REPORT"), False)
    symbol_report_path: str = os.getenv("SYMBOL_REPORT_PATH", "symbol_report.csv")
    symbol_report_top: int = _parse_int(os.getenv("SYMBOL_REPORT_TOP"), 20)
    run_after_report: bool = _parse_bool(os.getenv("RUN_AFTER_REPORT"), False)
    # Note: SYMBOLS_FILE environment variable (if set) overrides the path used
    # by utils.symbol_fetcher for custom symbol universes. It is intentionally
    # not stored here since it's primarily an I/O concern and optional.

    # Strategy params raw (future parsing)
    strategy_params_raw: str = os.getenv("STRATEGY_PARAMS", "")

    # Logging
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    log_format: str = os.getenv("LOG_FORMAT", "text")

    # Angel One credential placeholders
    angelone_api_key: str | None = os.getenv("ANGELONE_API_KEY")
    angelone_client_id: str | None = os.getenv("ANGELONE_CLIENT_ID")
    angelone_client_secret: str | None = os.getenv("ANGELONE_CLIENT_SECRET")
    angelone_pin: str | None = os.getenv("ANGELONE_PIN")

    def validate(self) -> "Settings":
        """Validate constraints; raise ``ValueError`` if invalid.

        Returns self (or a potentially normalized clone in future) for chaining.
        """
        errors: list[str] = []
        if self.candle_limit <= 50:
            errors.append("candle_limit must be > 50 (got %s)" % self.candle_limit)
        if self.order_quantity < 1:
            errors.append("order_quantity must be >= 1 (got %s)" % self.order_quantity)
        if not self.candle_interval or not any(self.candle_interval.endswith(suf) for suf in ("m", "h", "d")):
            errors.append("candle_interval should end with one of ['m','h','d'] (got %r)" % self.candle_interval)
        if errors:
            raise ValueError("Settings validation failed: " + "; ".join(errors))
        # Basic product validation (alphanumeric, limited length)
        if not self.order_product.isalnum() or len(self.order_product) > 6:
            raise ValueError(f"order_product appears invalid: {self.order_product}")
        return self

    def to_dict(self) -> Dict[str, Any]:  # Convenience for logging/debugging
        return {
            "broker_name": self.broker_name,
            "strategy_name": self.strategy_name,
            "simulation": self.simulation,
            "data_only": self.data_only,
            "symbols_source": self.symbols_source,
            "candle_interval": self.candle_interval,
            "candle_limit": self.candle_limit,
            "order_quantity": self.order_quantity,
            "timezone": self.timezone,
            "order_product": self.order_product,
            "enable_stop_exit": self.enable_stop_exit,
            "enable_target_exit": self.enable_target_exit,
            "auto_squareoff_cutoff": self.auto_squareoff_cutoff,
            "auto_select_symbol": self.auto_select_symbol,
            "auto_select_candidates": self.auto_select_candidates,
            "auto_select_source": self.auto_select_source,
            "auto_select_refresh_minutes": self.auto_select_refresh_minutes,
            "resume_enabled": self.resume_enabled,
            "resume_strict": self.resume_strict,
            "capital": self.capital,
            "trade_type": self.trade_type,
            "risk_per_trade_pct": self.risk_per_trade_pct,
            "min_liquidity_turnover": self.min_liquidity_turnover,
            "generate_symbol_report": self.generate_symbol_report,
            "symbol_report_path": self.symbol_report_path,
            "symbol_report_top": self.symbol_report_top,
            "run_after_report": self.run_after_report,
            "log_level": self.log_level,
            "log_format": self.log_format,
        }

    def parse_strategy_params(self) -> Dict[str, Any]:
        """Parse raw strategy parameter string into a dictionary.

        Expected format: "key=value,key2=value2" (commas separate pairs).
        Whitespace around keys/values is stripped. Values are coerced in order:
        int -> float -> bool ('true'/'false') -> original string.
        Malformed pairs (missing '=') are skipped with a debug log.
        Duplicate keys: last one wins (later appearance overrides).
        """
        raw = self.strategy_params_raw.strip()
        if not raw:
            return {}
        params: Dict[str, Any] = {}
        logger = logging.getLogger("tinkertrade.settings")
        for part in raw.split(','):
            if not part.strip():
                continue
            if '=' not in part:
                logger.debug("Skipping malformed strategy param '%s' (expected key=value)", part)
                continue
            key, value = part.split('=', 1)
            key = key.strip()
            value = value.strip()
            if not key:
                logger.debug("Skipping param with empty key in segment '%s'", part)
                continue
            lower = value.lower()
            # Bool
            if lower in {"true", "false"}:
                coerced: Any = (lower == "true")
            else:
                # Int / float cascade
                coerced = value
                try:
                    coerced = int(value)
                except ValueError:
                    try:
                        coerced = float(value)
                    except ValueError:
                        coerced = value  # leave as string
            params[key] = coerced
        return params


_cached_settings: Settings | None = None


def _build_settings_from_env() -> Settings:
    """Construct a Settings instance from CURRENT environment values.

    This avoids the limitation of dataclass field default evaluation at
    import time. All environment-dependent fields are re-read here so tests
    (and power users) can mutate os.environ then call _reset_settings_cache_for_tests().
    """
    return Settings(
        broker_name=os.getenv("BROKER", "angelone"),
        strategy_name=os.getenv("STRATEGY", "macd"),
        simulation=_parse_bool(os.getenv("SIMULATION"), True),
    data_only=_parse_bool(os.getenv("DATA_ONLY"), False),
        symbols_source=os.getenv("SYMBOLS_SOURCE", "nifty50"),
        candle_interval=os.getenv("CANDLE_INTERVAL", "5m"),
        candle_limit=_parse_int(os.getenv("CANDLE_LIMIT"), 150),
        order_quantity=_parse_int(os.getenv("ORDER_QUANTITY"), 1),
        timezone=os.getenv("TIMEZONE", "Asia/Kolkata"),
        order_product=os.getenv("ORDER_PRODUCT", "CNC").upper(),
        enable_stop_exit=_parse_bool(os.getenv("ENABLE_STOP_EXIT"), True),
        enable_target_exit=_parse_bool(os.getenv("ENABLE_TARGET_EXIT"), True),
        auto_squareoff_cutoff=os.getenv("AUTO_SQUAREOFF_CUTOFF"),
        auto_select_symbol=_parse_bool(os.getenv("AUTO_SELECT_SYMBOL"), False),
        auto_select_candidates=_parse_int(os.getenv("AUTO_SELECT_CANDIDATES"), 50),
        auto_select_source=os.getenv("AUTO_SELECT_SOURCE", "nifty50"),
        auto_select_refresh_minutes=_parse_int(os.getenv("AUTO_SELECT_REFRESH_MINUTES"), 0),
        resume_enabled=_parse_bool(os.getenv("RESUME_ENABLED"), False),
        resume_strict=_parse_bool(os.getenv("RESUME_STRICT"), False),
        capital=(float(os.getenv("CAPITAL")) if os.getenv("CAPITAL") else None),
        trade_type=os.getenv("TRADE_TYPE", "intraday"),
        risk_per_trade_pct=float(os.getenv("RISK_PER_TRADE_PCT", "0.01")),
        min_liquidity_turnover=float(os.getenv("MIN_LIQUIDITY_TURNOVER", "0")),
        generate_symbol_report=_parse_bool(os.getenv("GENERATE_SYMBOL_REPORT"), False),
        symbol_report_path=os.getenv("SYMBOL_REPORT_PATH", "symbol_report.csv"),
        symbol_report_top=_parse_int(os.getenv("SYMBOL_REPORT_TOP"), 20),
        run_after_report=_parse_bool(os.getenv("RUN_AFTER_REPORT"), False),
        strategy_params_raw=os.getenv("STRATEGY_PARAMS", ""),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        log_format=os.getenv("LOG_FORMAT", "text"),
        angelone_api_key=os.getenv("ANGELONE_API_KEY"),
        angelone_client_id=os.getenv("ANGELONE_CLIENT_ID"),
        angelone_client_secret=os.getenv("ANGELONE_CLIENT_SECRET"),
        angelone_pin=os.getenv("ANGELONE_PIN"),
    ).validate()


def get_settings() -> Settings:
    """Return a cached, validated :class:`Settings` instance.

    Cache may be reset in tests via _reset_settings_cache_for_tests.
    """
    global _cached_settings
    if _cached_settings is None:
        _cached_settings = _build_settings_from_env()
    return _cached_settings


__all__ = ["Settings", "get_settings"]


def _reset_settings_cache_for_tests() -> None:  # pragma: no cover - test utility
    """Reset cached settings (used in tests to honor new env variables)."""
    global _cached_settings
    _cached_settings = None

__all__.append('_reset_settings_cache_for_tests')
