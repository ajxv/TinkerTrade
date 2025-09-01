"""Backtesting utilities (initial lightweight stub).

This module currently provides a very small :class:`Backtester` suitable for
early validation of strategy signal distributions over historical candles.

Planned future extensions (non-exhaustive):
 - Portfolio & position accounting (PnL, equity curve, drawdowns)
 - Slippage, fees, partial fills modeling
 - Multi-timeframe aggregation helpers
 - Walk-forward / parameter grid sweeps
 - Performance statistics (Sharpe, Sortino, win rate, expectancy, etc.)
 - Event-driven incremental processing & streaming interfaces

Current Simplified Contract
---------------------------
run(strategy, candles_by_symbol) -> dict summary
    strategy: object implementing Strategy.generate_signals(List[Candle]) -> List[str]
    candles_by_symbol: Mapping[str, Sequence[Candle]]

Return summary keys:
    total_signals: int
    buys: int
    sells: int
    holds: int
    hold_ratio: float (holds / total_signals, 0.0 if no signals)

Limitations:
    - Assumes strategy.generate_signals returns full historical signal list in one call.
    - Does NOT simulate order execution, PnL, or capital constraints.
    - Treats every list element uniformly; no notion of timestamps alignment across symbols.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Mapping, Sequence

from .strategy_interface import Strategy
from .types import Candle


@dataclass
class Backtester:
    """Lightweight backtester stub.

    Usage::

        from core.backtester import Backtester
        bt = Backtester()
        summary = bt.run(strategy, {"AAPL": candles_aapl, "MSFT": candles_msft})

    Extend this class (or replace) as richer analytics are required.
    """

    def run(
        self,
        strategy: Strategy,
        candles_by_symbol: Mapping[str, Sequence[Candle]],
    ) -> Dict[str, float | int]:
        """Execute strategy over candles grouped by symbol and summarize signal distribution.

        Parameters
        ----------
        strategy : Strategy
            Strategy instance (already configured with parameters if any).
        candles_by_symbol : Mapping[str, Sequence[Candle]]
            Mapping from symbol -> ordered candle sequence.

        Returns
        -------
        dict
            Summary containing counts for total, buys, sells, holds and the hold ratio.
        """
        total = 0
        buys = 0
        sells = 0
        holds = 0

        for symbol, candles in candles_by_symbol.items():
            if not candles:
                continue
            try:
                signals = strategy.generate_signals(list(candles))
            except Exception:
                # Skip symbol on failure (could log externally)
                continue
            for sig in signals:
                total += 1
                if sig == "buy":
                    buys += 1
                elif sig == "sell":
                    sells += 1
                else:
                    holds += 1

        hold_ratio = (holds / total) if total else 0.0
        return {
            "total_signals": total,
            "buys": buys,
            "sells": sells,
            "holds": holds,
            "hold_ratio": hold_ratio,
        }


__all__ = ["Backtester"]
