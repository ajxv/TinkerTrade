"""Dynamic best symbol selection utility.

Selects a single "best" symbol for the current run (or periodically in loop
mode) using either a strategy-provided scoring hook or built-in heuristics.

Public entry point: :func:`select_best_symbol`.

Heuristics (fallback when strategy lacks ``score_symbol``):
 - macd: momentum emergence: |macd_line - signal_line| / (1 + |macd_line|*5)
 - orb: opening range tightness (max_range_pct - range_pct) if within bounds
 - default: volatility (std dev of close returns)
"""
from __future__ import annotations

from typing import Dict, List, Tuple, Any, Callable
from statistics import stdev
from math import fabs
from datetime import datetime, timezone

from core.types import Candle


def _ema(values: List[float], period: int) -> List[float]:
    if not values or period <= 1:
        return list(values)
    k = 2 / (period + 1)
    ema_vals: List[float] = []
    ema = values[0]
    ema_vals.append(ema)
    for v in values[1:]:
        ema = v * k + ema * (1 - k)
        ema_vals.append(ema)
    return ema_vals


def _score_macd(candles: List[Candle], fast: int = 12, slow: int = 26, signal: int = 9) -> float | None:
    closes = [c.close for c in candles]
    if len(closes) < slow + signal + 2:
        return None
    fast_ema = _ema(closes, fast)
    slow_ema = _ema(closes, slow)
    macd_line_seq = [f - s for f, s in zip(fast_ema[-len(slow_ema):], slow_ema)]
    # align lengths (fast_ema may be shorter if periods differ minimally)
    macd_line = macd_line_seq[-1]
    sig_seq = _ema(macd_line_seq, signal)
    signal_line = sig_seq[-1]
    diff = macd_line - signal_line
    score = abs(diff) / (1 + abs(macd_line) * 5)
    return score


def _score_orb(candles: List[Candle], opening_range_minutes: int, min_range_pct: float, max_range_pct: float) -> float | None:
    if not candles:
        return None
    # Determine minutes per candle
    if len(candles) >= 2:
        delta_sec = (candles[1].timestamp - candles[0].timestamp).total_seconds()
        mpc = max(1, int(round(delta_sec / 60)))
    else:
        mpc = 1
    needed = max(1, int(opening_range_minutes / mpc))
    if len(candles) < needed:
        return None
    window = candles[:needed]
    closes = [c.close for c in window]
    rh = max(closes)
    rl = min(closes)
    mid = (rh + rl) / 2.0
    if mid == 0:
        return None
    range_pct = (rh - rl) / mid
    if range_pct < min_range_pct or range_pct > max_range_pct:
        return None
    # Prefer tighter valid ranges (larger score when closer to min but within bounds)
    return max_range_pct - range_pct


def _score_volatility(candles: List[Candle]) -> float | None:
    closes = [c.close for c in candles]
    if len(closes) < 10:
        return None
    returns: List[float] = []
    for a, b in zip(closes[:-1], closes[1:]):
        if a != 0:
            returns.append((b - a) / a)
    if len(returns) < 2:
        return None
    return stdev(returns)


def select_best_symbol(settings, broker, strategy, candidate_symbols: List[str]) -> Tuple[str, Dict[str, Any]]:
    """Return best symbol and diagnostics.

    Strategy hook precedence: if strategy has ``score_symbol(candles)`` it is
    used. Otherwise built-in heuristic chosen by strategy.name.
    """
    interval = settings.candle_interval
    limit = min(settings.candle_limit, 300)  # cap fetch for performance
    scores: Dict[str, float] = {}
    fetch_errors: Dict[str, str] = {}
    total = 0
    hook: Callable[[List[Candle]], float | None] | None = None
    if hasattr(strategy, 'score_symbol'):
        hook = getattr(strategy, 'score_symbol')  # type: ignore
    # Strategy name may be property / attribute or method
    _raw_name = getattr(strategy, 'name', 'strategy')
    strat_name = _raw_name() if callable(_raw_name) else _raw_name  # type: ignore

    for sym in candidate_symbols:
        if total >= settings.auto_select_candidates:
            break
        total += 1
        try:
            resolved = broker.resolve_symbol(sym) or sym
            candles = broker.fetch_candles(resolved, interval, limit)
            if not candles:
                continue
            if hook:
                val = hook(candles)
            else:
                if strat_name == 'macd':
                    val = _score_macd(candles)
                elif strat_name == 'orb':
                    # Pull params if present
                    opening_range_minutes = getattr(strategy, 'opening_range_minutes', 15)
                    min_range_pct = getattr(strategy, 'min_range_pct', 0.001)
                    max_range_pct = getattr(strategy, 'max_range_pct', 0.02)
                    val = _score_orb(candles, opening_range_minutes, min_range_pct, max_range_pct)
                else:
                    val = _score_volatility(candles)
            if val is None or val != val:  # NaN guard
                continue
            scores[sym] = float(val)
        except Exception as exc:  # pragma: no cover - per symbol isolation
            fetch_errors[sym] = str(exc)
            continue

    chosen: str
    reason = ''
    if not scores:
        chosen = candidate_symbols[0] if candidate_symbols else ''
        reason = 'fallback_first_candidate'
    else:
        # Highest score wins
        chosen = max(scores.items(), key=lambda kv: kv[1])[0]
        reason = 'highest_score'
    diagnostics = {
        'scores': scores,
        'chosen': chosen,
        'reason': reason,
        'fetched': total,
        'errors': fetch_errors,
        'timestamp': datetime.now(timezone.utc).isoformat(),
    }
    return chosen, diagnostics


__all__ = ["select_best_symbol"]
