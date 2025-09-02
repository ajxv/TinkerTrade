"""Main orchestrator (single-pass or continuous bot mode).

Default: one pass over symbols then exit.
With --loop: repeat passes until a stop condition (max iterations, max trades,
market-close cutoff, signal, or manual interrupt) is met.
"""
from __future__ import annotations

import logging
import argparse
import time
import signal
from dataclasses import replace
from typing import List, Optional
from datetime import datetime, time as dt_time
from zoneinfo import ZoneInfo

from config import get_settings, Settings
from logging_config import setup_logging
from core.loader import load_broker, load_strategy
from core.types import OrderRequest, Candle
from core.execution_guard import ExecutionGuard
from core.positions import PositionManager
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
    # Continuous / bot mode flags
    parser.add_argument("--loop", action="store_true", help="Run continuously (bot mode) until a stop condition")
    parser.add_argument("--sleep-seconds", type=int, help="Override sleep between iterations (seconds)")
    parser.add_argument("--max-iterations", type=int, help="Stop after N loop iterations")
    parser.add_argument("--max-trades", type=int, help="Stop after placing N orders (buy/sell)")
    parser.add_argument("--market-close-cutoff", type=str, default="15:15", help="HH:MM local cutoff (stop before close)")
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


class RunState:
    """Mutable counters tracking loop progress (exposed for tests)."""
    __slots__ = ("iterations", "trades")
    def __init__(self) -> None:
        self.iterations = 0
        self.trades = 0


STOP_EVENT_SET = False


def _install_signal_handlers(logger: logging.Logger) -> None:
    def _handler(sig, _frame):  # type: ignore
        global STOP_EVENT_SET
        if not STOP_EVENT_SET:
            logger.info("Signal %s received; graceful shutdown after current iteration.", sig)
        STOP_EVENT_SET = True
    for s in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(s, _handler)  # type: ignore[arg-type]
        except Exception:  # pragma: no cover
            pass


def _parse_cutoff(cutoff: str) -> Optional[dt_time]:
    try:
        hh, mm = cutoff.split(":")
        return dt_time(int(hh), int(mm))
    except Exception:  # pragma: no cover
        return None


def within_trading_window(cutoff: str, tz_name: str) -> bool:
    t = _parse_cutoff(cutoff)
    if not t:
        return True
    try:
        now = datetime.now(ZoneInfo(tz_name))
    except Exception:  # pragma: no cover
        now = datetime.now()
    limit = now.replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)
    return now <= limit


def compute_sleep(interval: str, default: int = 60) -> int:
    try:
        if interval.endswith("m"):
            return int(interval[:-1]) * 60
        if interval.endswith("h"):
            return int(interval[:-1]) * 3600
        if interval.endswith("d"):
            return 24 * 3600
    except Exception:  # pragma: no cover
        pass
    return default


def run_once(settings: Settings, broker, strategy, guard: ExecutionGuard, trade_logger: TradeLogger, symbols: List[str], log: logging.Logger, run_state: RunState) -> None:
    """Process all symbols once (fetch -> signal -> optional order).

    In simulation: places simulated market orders immediately on buy/sell signals
    (guarded by ExecutionGuard). In live mode, the same path calls broker.place_order
    with simulate=False (still MVP / minimal risk management).
    """
    interval = settings.candle_interval
    limit = settings.candle_limit
    quantity = settings.order_quantity
    product = getattr(settings, "order_product", "CNC")
    # Position manager attached to strategy for now (singleton pattern per run)
    if not hasattr(run_once, '_pos_manager'):
        run_once._pos_manager = PositionManager()  # type: ignore[attr-defined]
    pos_mgr: PositionManager = run_once._pos_manager  # type: ignore[attr-defined]
    for sym in symbols:
        if STOP_EVENT_SET:
            break
        try:
            resolved = broker.resolve_symbol(sym) or sym
            candles = broker.fetch_candles(resolved, interval, limit)
            if not candles or len(candles) < strategy.warmup_period + 1:
                continue
            if candles and not isinstance(candles[0], Candle):  # defensive
                continue
            # Determine once per run_once if not already cached
            if not hasattr(strategy, '_accepts_symbol'):
                try:
                    import inspect
                    strategy._accepts_symbol = 'symbol' in inspect.signature(strategy.generate_signal).parameters  # type: ignore[attr-defined]
                except Exception:  # pragma: no cover - defensive
                    strategy._accepts_symbol = False  # type: ignore[attr-defined]
            position = pos_mgr.get(sym)
            exit_signal = None
            if position and hasattr(strategy, 'generate_exit'):
                try:
                    exit_signal = strategy.generate_exit(candles, symbol=sym, position=position)  # type: ignore[arg-type]
                except Exception as exc:  # pragma: no cover
                    log.debug("Exit evaluation error %s: %s", sym, exc)
            if exit_signal == 'exit':
                # Exit immediately (bypass guard restrictions for safety)
                exit_req = OrderRequest(symbol=sym, side=('sell' if position.side == 'buy' else 'buy'), quantity=position.quantity, order_type='market', product=product, role='exit')  # type: ignore
                try:
                    resp = broker.place_order(exit_req, simulate=settings.simulation)
                    # Assume fill at last close for PnL
                    exit_price = candles[-1].close
                    closed = pos_mgr.close(sym, exit_price, position.exit_reason or 'TARGET/STOP')
                    pnl = 0.0
                    if closed and closed.exit_price is not None:
                        pnl = closed.realized_pnl() or 0.0
                    trade_logger.log_exit(resp, strategy.name, pnl, closed.exit_reason or 'EXIT', stop_hit=False, target_hit=False, context={"bar_close": candles[-1].close})  # type: ignore
                except Exception as exc:  # pragma: no cover
                    log.error("Exit order failed %s: %s", sym, exc)
                continue
            # No open position -> evaluate entry
            if position:
                continue  # position open but no exit condition -> hold
            if getattr(strategy, '_accepts_symbol', False):  # type: ignore[attr-defined]
                signal_side = strategy.generate_signal(candles, symbol=sym)  # type: ignore[arg-type]
            else:
                signal_side = strategy.generate_signal(candles)  # type: ignore[arg-type]
            log.info("Symbol=%s signal=%s close=%.4f", sym, signal_side, candles[-1].close)
            if signal_side in ("buy", "sell"):
                bar_ts = candles[-1].timestamp
                if guard.allow(signal_side, sym, bar_ts):
                    order_req = OrderRequest(symbol=sym, side=signal_side, quantity=quantity, order_type="market", product=product, role='entry')
                    try:
                        resp = broker.place_order(order_req, simulate=settings.simulation)
                        guard.record(signal_side, sym, bar_ts)
                        trade_logger.log_entry(resp, strategy.name, {"signal_bar": bar_ts.isoformat()})
                        # Track position (assume fill at last close if price unknown)
                        entry_price = candles[-1].close
                        stop_p = getattr(strategy, 'get_metadata', lambda s: {}) (sym).get('stop_price') if hasattr(strategy, 'get_metadata') else None  # type: ignore
                        target_p = getattr(strategy, 'get_metadata', lambda s: {}) (sym).get('target_price') if hasattr(strategy, 'get_metadata') else None  # type: ignore
                        pos_mgr.create(sym, signal_side, quantity, entry_price, stop_p, target_p, metadata={"strategy": strategy.name})
                        run_state.trades += 1
                    except Exception as order_exc:  # pragma: no cover - transient order failures
                        log.error("Order placement failed for %s: %s", sym, order_exc, exc_info=True)
        except Exception as sym_exc:  # pragma: no cover - per symbol isolation
            log.warning("Error processing symbol %s: %s", sym, sym_exc, exc_info=True)
    # Auto square-off after processing all symbols if cutoff configured
    cutoff = getattr(settings, 'auto_squareoff_cutoff', None)
    if cutoff:
        try:
            hh, mm = cutoff.split(':')
            tz = ZoneInfo(settings.timezone)
            now = datetime.now(tz)
            limit = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
            if now >= limit:
                for sym, pos in list(pos_mgr._positions.items()):  # type: ignore[attr-defined]
                    exit_req = OrderRequest(symbol=sym, side=('sell' if pos.side == 'buy' else 'buy'), quantity=pos.quantity, order_type='market', product=product, role='exit')
                    try:
                        resp = broker.place_order(exit_req, simulate=settings.simulation)
                        closed = pos_mgr.close(sym, candles[-1].close if 'candles' in locals() and candles else None, 'SQUARE_OFF')
                        pnl = closed.realized_pnl() if closed and closed.exit_price else 0.0
                        trade_logger.log_exit(resp, getattr(strategy, 'name', 'strategy'), pnl, 'SQUARE_OFF', stop_hit=False, target_hit=False, context={"reason": "auto_cutoff"})
                    except Exception as exc:  # pragma: no cover
                        log.error("Square-off failed %s: %s", sym, exc)
        except Exception as exc:  # pragma: no cover
            log.debug("Auto square-off evaluation error: %s", exc)


LAST_RUN_STATE: Optional[RunState] = None  # test visibility


def main() -> None:
    """Entry point: single pass or looping bot mode depending on CLI flags."""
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

    guard = ExecutionGuard()
    trade_logger = TradeLogger()
    run_state = RunState()
    loop_mode = getattr(args, "loop", False)
    sleep_seconds = args.sleep_seconds or compute_sleep(settings.candle_interval)
    max_iter = args.max_iterations
    max_trades = args.max_trades
    cutoff = args.market_close_cutoff
    if loop_mode:
        _install_signal_handlers(log)
        log.info("Loop mode start: sleep=%ss max_iterations=%s max_trades=%s cutoff=%s", sleep_seconds, max_iter, max_trades, cutoff)
    try:
        while True:
            if STOP_EVENT_SET:
                log.info("Stop event set; exiting loop")
                break
            if not within_trading_window(cutoff, settings.timezone):
                log.info("Cutoff %s reached; stopping new iterations", cutoff)
                break
            run_state.iterations += 1
            run_once(settings, broker, strategy, guard, trade_logger, symbols, log, run_state)
            # Stop conditions
            if max_iter and run_state.iterations >= max_iter:
                log.info("Max iterations %d reached", max_iter)
                break
            if max_trades and run_state.trades >= max_trades:
                log.info("Max trades %d reached", max_trades)
                break
            if not loop_mode:
                break
            time.sleep(sleep_seconds)
    finally:
        global LAST_RUN_STATE
        LAST_RUN_STATE = run_state
        try:
            broker.shutdown()
        except Exception as exc:  # pragma: no cover
            log.error("Broker shutdown error: %s", exc, exc_info=True)
        else:
            log.info("Broker shutdown complete")


def cli_entrypoint() -> None:  # pragma: no cover - console script wrapper
    """Console script entrypoint (exposed as `tinkertrade`)."""
    main()


if __name__ == "__main__":  # pragma: no cover - manual run convenience
    main()
