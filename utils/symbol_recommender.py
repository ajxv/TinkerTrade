"""Capital & trade-type aware symbol recommendation module.

This module wraps the existing best_symbol_selector heuristics adding
capital sizing, liquidity (mock heuristic), and risk efficiency metrics.

Functions
---------
build_recommendations(settings, broker, strategy, candidates) -> list[dict]
    Returns a list of recommendation rows with scoring diagnostics.
write_symbol_report(rows, path, top_n=None)
    Persist recommendations to CSV.
select_symbol_from_recommendations(rows) -> str | None
    Choose the highest composite score symbol (after filtering) or None.

Design Notes
------------
- Liquidity turnover is a placeholder: we approximate via last candle volume * close.
- Position notional assumed: close * default order_quantity.
- Capital fit filter: (notional <= settings.capital) if capital provided.
- Risk per trade (pct) used to compute max_loss_allowed = capital * pct.
- Strategy stop distance (if available) approximated via strategy.get_metadata(symbol).
- Risk efficiency score = (expected_move / stop_distance) if both available else 0.
- Composite score = base_score (from best_symbol_selector or volatility fallback)
  + capital_fit_bonus + liquidity_bonus + risk_efficiency_bonus.
"""
from __future__ import annotations

from typing import List, Dict, Tuple
import csv
import math
from dataclasses import dataclass
from datetime import datetime

from utils.best_symbol_selector import select_best_symbol
from core.types import Candle


@dataclass
class Recommendation:
    symbol: str
    base_score: float
    close: float
    volume: float
    notional: float
    capital_fit: bool
    liquidity_turnover: float
    risk_efficiency: float
    composite_score: float
    notes: str = ""

    def to_row(self) -> Dict[str, object]:
        return {
            "symbol": self.symbol,
            "base_score": round(self.base_score, 6),
            "close": round(self.close, 4),
            "volume": self.volume,
            "notional": round(self.notional, 2),
            "capital_fit": self.capital_fit,
            "liquidity_turnover": round(self.liquidity_turnover, 2),
            "risk_efficiency": round(self.risk_efficiency, 4),
            "composite_score": round(self.composite_score, 6),
            "notes": self.notes,
        }


def _fetch_last_candle(broker, symbol: str, interval: str) -> Candle | None:
    try:
        candles = broker.fetch_candles(symbol, interval, 5)
        if candles:
            c = candles[-1]
            if isinstance(c, Candle):
                return c
    except Exception:
        return None
    return None


def build_recommendations(settings, broker, strategy, candidates: List[str]) -> Tuple[List[Recommendation], dict]:
    # First get base heuristic scores (reuse existing selector)
    chosen, diag = select_best_symbol(settings, broker, strategy, candidates)
    base_scores = diag.get('scores', {}) if isinstance(diag, dict) else {}

    recs: List[Recommendation] = []
    skipped_no_candle = 0
    for sym in candidates:
        candle = _fetch_last_candle(broker, sym, settings.candle_interval)
        if not candle:
            skipped_no_candle += 1
            continue
        close = candle.close
        volume = candle.volume or 0
        notional = close * settings.order_quantity
        capital_fit = True
        if settings.capital is not None:
            capital_fit = notional <= settings.capital
        liquidity_turnover = close * volume
        liquidity_bonus = 0.0
        if liquidity_turnover >= settings.min_liquidity_turnover:
            # Simple log-scale bonus
            liquidity_bonus = math.log10(liquidity_turnover + 1) * 0.01
        # Risk efficiency (placeholder)
        stop_dist = None
        expected_move = None
        if hasattr(strategy, 'get_metadata'):
            try:
                meta = strategy.get_metadata(sym)
                stop_p = meta.get('stop_price')
                target_p = meta.get('target_price')
                if stop_p and stop_p > 0:
                    stop_dist = abs(close - stop_p)
                if target_p and target_p > 0:
                    expected_move = abs(target_p - close)
            except Exception:
                pass
        risk_eff = 0.0
        if stop_dist and expected_move and stop_dist > 0:
            risk_eff = expected_move / stop_dist
        risk_efficiency_bonus = min(risk_eff, 10) * 0.005  # soft cap
        base_score = float(base_scores.get(sym, 0.0))
        capital_fit_bonus = 0.02 if capital_fit else -0.05
        composite = base_score + liquidity_bonus + risk_efficiency_bonus + capital_fit_bonus
        notes = []
        if not capital_fit:
            notes.append('over_capital')
        if liquidity_turnover < settings.min_liquidity_turnover:
            notes.append('low_liquidity')
        recs.append(
            Recommendation(
                symbol=sym,
                base_score=base_score,
                close=close,
                volume=volume,
                notional=notional,
                capital_fit=capital_fit,
                liquidity_turnover=liquidity_turnover,
                risk_efficiency=risk_eff,
                composite_score=composite,
                notes=';'.join(notes)
            )
        )
    # Sort by composite descending
    recs.sort(key=lambda r: r.composite_score, reverse=True)
    if not recs and candidates:
        import logging
        logging.getLogger("tinkertrade.recommender").warning(
            "No recommendations produced (candles missing? broker.simulation=%s data_only=%s)",
            getattr(broker, 'simulation', None), getattr(settings, 'data_only', None)
        )
    return recs, diag


def write_symbol_report(rows: List[Recommendation], path: str, top_n: int | None = None) -> None:
    header = list(Recommendation(symbol='', base_score=0, close=0, volume=0, notional=0, capital_fit=True, liquidity_turnover=0, risk_efficiency=0, composite_score=0).to_row().keys())
    out = rows if top_n is None else rows[: top_n]
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        for r in out:
            w.writerow(r.to_row())


def select_symbol_from_recommendations(rows: List[Recommendation]) -> str | None:
    if not rows:
        return None
    for r in rows:  # choose first composite that is capital fit and not low liquidity flagged
        if r.capital_fit and 'low_liquidity' not in r.notes:
            return r.symbol
    return rows[0].symbol  # fallback best composite

__all__ = [
    'Recommendation',
    'build_recommendations',
    'write_symbol_report',
    'select_symbol_from_recommendations',
]
