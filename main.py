"""Main orchestrator for TinkerTrade (MVP pass).

Responsibilities implemented in this phase:
 - Configure logging & load settings
 - Dynamically load broker & strategy
 - Authenticate broker (stub for simulated / skeleton brokers)
 - Acquire symbol universe via symbol_fetcher
 - For each symbol: fetch candles, generate signal, optionally place simulated order
 - Handle per-symbol exceptions without aborting the entire run
 - Graceful broker shutdown

Future enhancements (not yet implemented):
 - CLI argument parsing (to override settings)
 - Execution guard (duplicate signal suppression)
 - Trade CSV logging & richer order context
 - Backtesting & performance metrics
"""
from __future__ import annotations

import logging
import argparse
from dataclasses import replace
from typing import List, Optional

from config import get_settings, Settings
from logging_config import setup_logging
from core.loader import load_broker, load_strategy
from core.types import OrderRequest, Candle
from core.execution_guard import ExecutionGuard
from utils.symbol_fetcher import get_symbols
from utils.trade_logger import TradeLogger


def parse_cli_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    """Parse command-line arguments (CLI > ENV > defaults precedence layer).

    Only a subset of settings are currently exposed; others still derive from
    environment variables / defaults. The returned namespace is later merged
    into a freshly created environment-driven Settings instance.
    """
    parser = argparse.ArgumentParser(description="TinkerTrade orchestrator")
    parser.add_argument("--broker", dest="broker_name", help="Broker name (e.g. simulated, angelone)")
    parser.add_argument("--strategy", dest="strategy_name", help="Strategy name (e.g. macd, rsi)")
    sim_group = parser.add_mutually_exclusive_group()
    sim_group.add_argument("--simulation", dest="simulation", action="store_true", help="Force simulation mode (default)")
    sim_group.add_argument("--live", dest="live", action="store_true", help="Disable simulation mode (LIVE - unsafe early phase)")
    parser.add_argument("--symbols-source", dest="symbols_source", help="Symbols source: nifty50|broker|custom")
    parser.add_argument("--interval", dest="candle_interval", help="Candle interval (e.g. 5m, 15m, 1h)")
    parser.add_argument("--limit", dest="candle_limit", type=int, help="Number of candles to fetch (must be >50)")
    parser.add_argument("--quantity", dest="order_quantity", type=int, help="Default order quantity")
    parser.add_argument("--product", dest="order_product", help="Order product type (e.g. CNC, MIS)")
    return parser.parse_args(argv)


def apply_cli_overrides(base: Settings, args: argparse.Namespace) -> Settings:
    """Return new Settings with CLI overrides applied (CLI > ENV > defaults)."""
    updates = {}
    for field in [
        "broker_name",
        "strategy_name",
        "symbols_source",
        "candle_interval",
    "order_product",
    ]:
        val = getattr(args, field, None)
        if val:
            updates[field] = val
    if getattr(args, "candle_limit", None) is not None:
        updates["candle_limit"] = args.candle_limit
    if getattr(args, "order_quantity", None) is not None:
        updates["order_quantity"] = args.order_quantity
    # Simulation / live toggle
    if getattr(args, "live", False):
        updates["simulation"] = False
    elif getattr(args, "simulation", False):  # explicit flag reasserts True
        updates["simulation"] = True
    if not updates:
        return base
    new_settings = replace(base, **updates).validate()
    return new_settings


def main() -> None:
    """Execute a single pass over the configured symbol universe.

    In simulation mode, buy/sell signals trigger immediate simulated orders.
    """
    log = logging.getLogger("tinkertrade.main")
    # Logging needs basic config early for argument parsing feedback.
    env_settings = get_settings()  # environment + defaults
    setup_logging(env_settings.log_level, env_settings.log_format)
    args = parse_cli_args()
    settings = apply_cli_overrides(env_settings, args)

    if not settings.simulation:
        logging.getLogger("tinkertrade.main").warning(
            "*** LIVE MODE ENABLED *** Orders may execute against real broker endpoints. Ensure credentials and risk controls are configured."
        )

    # Load components
    try:
        broker = load_broker(settings.broker_name)
        strat_params = settings.parse_strategy_params()
        strategy = load_strategy(settings.strategy_name, params=strat_params)
    except Exception as exc:  # Global init failure is critical
        log.critical("Failed to initialize components: %s", exc, exc_info=True)
        return

    log.info(
        "Initialized broker=%s strategy=%s simulation=%s params=%s", broker.name(), strategy.name, settings.simulation, settings.parse_strategy_params()
    )

    # Authenticate broker
    try:
        broker.authenticate()
    except Exception as exc:  # authentication failure is critical
        log.critical("Broker authentication failed: %s", exc, exc_info=True)
        try:
            broker.shutdown()
        finally:
            return

    # Acquire symbols
    try:
        symbols: List[str] = get_symbols(settings, broker)
    except Exception as exc:
        log.critical("Failed to retrieve symbols: %s", exc, exc_info=True)
        try:
            broker.shutdown()
        finally:
            return

    log.info("Processing %d symbols", len(symbols))

    interval = settings.candle_interval
    limit = settings.candle_limit
    quantity = settings.order_quantity

    try:
        guard = ExecutionGuard()
        trade_logger = TradeLogger()
        for sym in symbols:
            try:
                # Resolve symbol (token) if required by broker; simulated returns symbol
                resolved = broker.resolve_symbol(sym) or sym
                candles = broker.fetch_candles(resolved, interval, limit)
                if not candles or len(candles) < strategy.warmup_period + 1:
                    log.debug(
                        "Skipping %s: insufficient candles (%s < %s)",
                        sym,
                        len(candles) if candles else 0,
                        strategy.warmup_period + 1,
                    )
                    continue
                # Ensure type normalization (broker should already return Candle objects)
                if candles and not isinstance(candles[0], Candle):  # defensive
                    log.warning("Broker returned non-Candle objects for %s; skipping", sym)
                    continue

                signal = strategy.generate_signal(candles)
                log.info("Symbol=%s signal=%s close=%.4f", sym, signal, candles[-1].close)

                if signal in ("buy", "sell") and settings.simulation:
                    bar_ts = candles[-1].timestamp
                    if guard.allow(signal, sym, bar_ts):
                        order_req = OrderRequest(symbol=sym, side=signal, quantity=quantity)
                        try:
                            resp = broker.place_order(order_req, simulate=True)
                            guard.record(signal, sym, bar_ts)
                            log.info("Simulated order placed: %s", resp)
                            # Log trade to CSV
                            trade_logger.log(
                                resp,
                                extra_fields={
                                    "strategy": strategy.name,
                                    "signal_context": {
                                        "last_close": candles[-1].close,
                                        "interval": interval,
                                    },
                                },
                            )
                        except Exception as order_exc:
                            log.error("Order placement failed for %s: %s", sym, order_exc, exc_info=True)
                    else:
                        log.debug("ExecutionGuard blocked duplicate %s signal for %s", signal, sym)
            except Exception as sym_exc:
                log.warning("Error processing symbol %s: %s", sym, sym_exc, exc_info=True)
                continue
    finally:
        try:
            broker.shutdown()
        except Exception as exc:
            log.error("Broker shutdown error: %s", exc, exc_info=True)
        else:
            log.info("Broker shutdown complete")


def cli_entrypoint() -> None:  # pragma: no cover - console script wrapper
    """Console script entrypoint (exposed as `tinkertrade`)."""
    main()


if __name__ == "__main__":  # pragma: no cover - manual run convenience
    main()
