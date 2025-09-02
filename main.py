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
from utils.best_symbol_selector import select_best_symbol
from utils.symbol_recommender import build_recommendations, write_symbol_report, select_symbol_from_recommendations
from resume.state_restore import load_day_state, canonical_params_hash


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
    # Resume feature
    parser.add_argument("--resume", action="store_true", help="Attempt same-day resume from trades log")
    parser.add_argument("--resume-strict", action="store_true", help="Fail if inconsistencies during resume")
    # Auto symbol selection
    parser.add_argument("--auto-select-symbol", action="store_true", help="Enable dynamic best symbol selection (overrides symbols list)")
    parser.add_argument("--auto-candidates", type=int, help="Max candidate symbols to evaluate (default from env 50)")
    parser.add_argument("--auto-source", type=str, choices=["nifty50", "broker", "combined", "custom"], help="Candidate source override")
    parser.add_argument("--auto-refresh-minutes", type=int, help="Minutes between reselection (0 = select once)")
    # Capital / risk aware selection + reporting
    parser.add_argument("--capital", type=float, help="Total deployable capital for sizing / filtering")
    parser.add_argument("--trade-type", type=str, choices=["intraday", "delivery"], help="Trade type / product style influencing filters")
    parser.add_argument("--risk-per-trade-pct", type=float, help="Risk per trade percentage (e.g. 1 = 1%")
    parser.add_argument("--min-liquidity-turnover", type=float, help="Minimum liquidity turnover filter threshold (mock heuristic)")
    parser.add_argument("--generate-symbol-report", action="store_true", help="Generate symbol recommendation report then exit (unless --run-after-report)")
    parser.add_argument("--symbol-report-path", type=str, help="Path to write symbol recommendation report CSV")
    parser.add_argument("--symbol-report-top", type=int, help="Limit top N rows in symbol recommendation report")
    parser.add_argument("--run-after-report", action="store_true", help="After generating report continue normal run")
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
    # Auto selection overrides
    if getattr(args, "auto_select_symbol", False):
        updates["auto_select_symbol"] = True
    if getattr(args, "auto_candidates", None) is not None:
        updates["auto_select_candidates"] = args.auto_candidates
    if getattr(args, "auto_source", None) is not None:
        updates["auto_select_source"] = args.auto_source
    if getattr(args, "auto_refresh_minutes", None) is not None:
        updates["auto_select_refresh_minutes"] = args.auto_refresh_minutes
    # Resume overrides
    if getattr(args, "resume", False):
        updates["resume_enabled"] = True
    if getattr(args, "resume_strict", False):
        updates["resume_strict"] = True
    # Capital / risk overrides
    for fld in ["capital", "trade_type", "risk_per_trade_pct", "min_liquidity_turnover", "symbol_report_path", "symbol_report_top"]:
        if getattr(args, fld, None) is not None:
            updates[fld] = getattr(args, fld)
    if getattr(args, "generate_symbol_report", False):
        updates["generate_symbol_report"] = True
    if getattr(args, "run_after_report", False):
        updates["run_after_report"] = True
    if not updates:
        return base
    return replace(base, **updates).validate()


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


def _attempt_auto_reselect(settings: Settings, broker, strategy, symbols: List[str], last_select_ts: float | None, log: logging.Logger) -> tuple[List[str], float | None]:
    """Perform conditional auto-symbol reselection.

    Skips reselection if any open positions exist. Returns (symbols, new_last_select_ts).
    TODO: future flag to allow switching with open positions (risk-managed rotation).
    """
    if not settings.auto_select_symbol or settings.auto_select_refresh_minutes <= 0:
        return symbols, last_select_ts
    # Access position manager created in run_once
    pos_mgr = getattr(run_once, '_pos_manager', None)
    open_positions = bool(pos_mgr and getattr(pos_mgr, '_positions', {}))
    # Time check
    due = last_select_ts is None or ((time.time() - last_select_ts) / 60 >= settings.auto_select_refresh_minutes)
    if not due:
        return symbols, last_select_ts
    if open_positions:
        log.debug("Auto-select refresh skipped: open positions=%d", len(getattr(pos_mgr, '_positions', {})))  # type: ignore[arg-type]
        return symbols, last_select_ts
    # Rebuild candidates (reuse initial source rules)
    source = settings.auto_select_source
    try:
        if source == 'broker' and hasattr(broker, 'get_symbols'):
            candidates = list(getattr(broker, 'get_symbols')())  # type: ignore
        elif source == 'combined' and hasattr(broker, 'get_symbols'):
            broker_syms = set(getattr(broker, 'get_symbols')())  # type: ignore
            candidates = list(broker_syms.union(set(symbols)))
        else:  # nifty50/custom already represented by symbols argument
            candidates = list(symbols)
    except Exception as exc:  # pragma: no cover
        log.debug("Candidate acquisition error (refresh): %s", exc)
        candidates = list(symbols)
    if not candidates:
        return symbols, last_select_ts
    candidates = candidates[: settings.auto_select_candidates]
    chosen, diag = select_best_symbol(settings, broker, strategy, candidates)
    if chosen:
        new_symbols = [chosen]
        log.info("Auto-reselected symbol=%s score=%.6f", chosen, diag['scores'].get(chosen, float('nan')))
        return new_symbols, time.time()
    return symbols, last_select_ts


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

    # Optional symbol recommendation report (may exit early) ------------------
    if settings.generate_symbol_report:
        try:
            # Candidate derivation mirrors auto-select source logic
            source = settings.auto_select_source
            if source == 'broker' and hasattr(broker, 'get_symbols'):
                candidates = list(getattr(broker, 'get_symbols')())  # type: ignore
            elif source == 'combined' and hasattr(broker, 'get_symbols'):
                broker_syms = set(getattr(broker, 'get_symbols')())  # type: ignore
                candidates = list(broker_syms.union(set(symbols)))
            elif source == 'custom':
                candidates = list(symbols)
            else:
                candidates = list(symbols)
            candidates = candidates[: settings.auto_select_candidates]
            recs, diag = build_recommendations(settings, broker, strategy, candidates)
            write_symbol_report(recs, settings.symbol_report_path, settings.symbol_report_top)
            log.info("Symbol recommendation report written to %s (rows=%d)", settings.symbol_report_path, min(len(recs), settings.symbol_report_top))
            if not getattr(settings, 'run_after_report', False):
                broker.shutdown()
                return
        except Exception as exc:  # pragma: no cover
            log.error("Failed to build symbol report: %s", exc, exc_info=True)
            if not getattr(settings, 'run_after_report', False):
                try:
                    broker.shutdown()
                finally:
                    return

    # Auto selection (initial) -------------------------------------------------
    last_select_ts: float | None = None
    selected_symbol_meta: dict | None = None
    if settings.auto_select_symbol:
        # Build candidate list by source override if provided
        source = settings.auto_select_source
        candidates: List[str] = []
        try:
            if source == 'broker' and hasattr(broker, 'get_symbols'):
                candidates = list(getattr(broker, 'get_symbols')())  # type: ignore
            elif source == 'combined' and hasattr(broker, 'get_symbols'):
                broker_syms = set(getattr(broker, 'get_symbols')())  # type: ignore
                candidates = list(broker_syms.union(set(symbols)))
            elif source == 'custom':
                candidates = list(symbols)
            else:  # default nifty50 (already resolved by get_symbols)
                candidates = list(symbols)
        except Exception as exc:  # pragma: no cover
            log.warning("Candidate symbol acquisition error: %s", exc)
            candidates = list(symbols)
        if not candidates:
            log.warning("Auto-select: no candidates; retaining original symbols list")
        else:
            candidates = candidates[: settings.auto_select_candidates]
            # If capital provided, use recommender path for selection for richer scoring
            if settings.capital is not None or settings.min_liquidity_turnover > 0:
                try:
                    recs, diag = build_recommendations(settings, broker, strategy, candidates)
                    chosen = select_symbol_from_recommendations(recs)
                    if chosen:
                        symbols = [chosen]
                        selected_symbol_meta = {"recommendations": [r.to_row() for r in recs]}
                        last_select_ts = time.time()
                        log.info(
                            "Auto-selected (capital-aware) symbol=%s composite=%.6f base=%.6f",
                            chosen,
                            next(r.composite_score for r in recs if r.symbol == chosen),
                            next(r.base_score for r in recs if r.symbol == chosen),
                        )
                    else:
                        log.warning("Capital-aware selection produced no symbol; falling back to heuristic")
                except Exception as exc:  # pragma: no cover
                    log.debug("Capital-aware selection error: %s", exc)
            if len(symbols) != 1:  # fallback to existing heuristic if not chosen
                chosen, diag = select_best_symbol(settings, broker, strategy, candidates)
                if chosen:
                    symbols = [chosen]
                    selected_symbol_meta = diag
                    last_select_ts = time.time()
                    top_preview = sorted(diag['scores'].items(), key=lambda kv: kv[1], reverse=True)[:5]
                    log.info(
                        "Auto-selected symbol=%s score=%.6f source=%s candidates=%d",
                        chosen,
                        diag['scores'].get(chosen, float('nan')),
                        source,
                        len(candidates),
                    )
                    if top_preview:
                        log.debug("Top candidates: %s", top_preview)
                else:
                    log.warning("Auto-select fallback retained first candidate")

    guard = ExecutionGuard()
    trade_logger = TradeLogger()
    run_state = RunState()
    loop_mode = getattr(args, "loop", False)
    sleep_seconds = args.sleep_seconds or compute_sleep(settings.candle_interval)
    max_iter = args.max_iterations
    max_trades = args.max_trades
    cutoff = args.market_close_cutoff
    # Resume (same-day) -------------------------------------------------------
    if getattr(settings, 'resume_enabled', False):
        try:
            params_hash = canonical_params_hash(settings.strategy_params_raw)
            today = datetime.now().date().isoformat()
            rs = load_day_state(trade_logger.path, strategy.name, params_hash, today, strict=getattr(settings, 'resume_strict', False))
            if rs.params_hash_mismatch:
                if getattr(settings, 'resume_strict', False):
                    log.error("Resume aborted: strategy params hash mismatch")
                else:
                    log.warning("Resume: params hash mismatch; continuing without strict enforcement")
            # Create positions into PositionManager used by run_once
            if rs.open_positions:
                if not hasattr(run_once, '_pos_manager'):
                    from core.positions import PositionManager as _PM
                    run_once._pos_manager = _PM()  # type: ignore[attr-defined]
                pm = getattr(run_once, '_pos_manager')  # type: ignore
                pm._positions.update(rs.open_positions)  # type: ignore[attr-defined]
                # Seed guard
                guard_store = getattr(guard, '_store', None)
                if guard_store is not None:
                    for (sym, side), ts_list in rs.guard_timestamps.items():
                        from collections import deque
                        guard._store[(sym, side)] = deque(ts_list)  # type: ignore[attr-defined]
                # Strategy state restore hook
                if hasattr(strategy, 'restore_symbol_state'):
                    for sym, pos in rs.open_positions.items():
                        meta = pos.metadata or {}
                        try:
                            strategy.restore_symbol_state(sym, meta)  # type: ignore
                        except Exception:  # pragma: no cover
                            pass
                log.info("Resume: restored %d open position(s), %d guard symbol-side entries", len(rs.open_positions), len(rs.guard_timestamps))
        except Exception as exc:  # pragma: no cover
            log.warning("Resume failed: %s", exc)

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
            # Periodic reselection (only if enabled, refresh >0, and no open positions)
            try:
                symbols, last_select_ts = _attempt_auto_reselect(settings, broker, strategy, symbols, last_select_ts, log)
            except Exception as exc:  # pragma: no cover
                log.debug("Auto reselection error: %s", exc)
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
