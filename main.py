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
from typing import List

from config import get_settings
from logging_config import setup_logging
from core.loader import load_broker, load_strategy
from core.types import OrderRequest, Candle
from utils.symbol_fetcher import get_symbols


def main() -> None:
    """Execute a single pass over the configured symbol universe.

    In simulation mode, buy/sell signals trigger immediate simulated orders.
    """
    log = logging.getLogger("tinkertrade.main")
    settings = get_settings()
    setup_logging(settings.log_level, settings.log_format)

    # Load components
    try:
        broker = load_broker(settings.broker_name)
        strategy = load_strategy(settings.strategy_name)
    except Exception as exc:  # Global init failure is critical
        log.critical("Failed to initialize components: %s", exc, exc_info=True)
        return

    log.info(
        "Initialized broker=%s strategy=%s simulation=%s", broker.name(), strategy.name, settings.simulation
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
                    order_req = OrderRequest(symbol=sym, side=signal, quantity=quantity)
                    try:
                        resp = broker.place_order(order_req, simulate=True)
                        log.info("Simulated order placed: %s", resp)
                    except Exception as order_exc:
                        log.error("Order placement failed for %s: %s", sym, order_exc, exc_info=True)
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


if __name__ == "__main__":  # pragma: no cover - manual run convenience
    main()
