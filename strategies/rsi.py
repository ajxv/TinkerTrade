"""RSI (Relative Strength Index) strategy implementation.

Implements a 14-period RSI using Wilder's smoothing method and emits
signals based on overbought / oversold crossover events:

 - BUY  when RSI crosses upward over the `oversold` threshold (default 30)
 - SELL when RSI crosses downward below the `overbought` threshold (default 70)
 - HOLD otherwise

Warmup Period
-------------
For stability this strategy requires a warmup of 16 candles (spec request),
which is slightly more than the minimum for a 14-period RSI (14 + 1). This
provides at least one fully-initialized Wilder average and one subsequent
update step for smoother behavior.

Tracking Prior RSI
------------------
The most recent two RSI values are compared to detect threshold crossovers.
State isn't persisted between calls; RSI is recomputed each invocation to
ensure purity and determinism.

Assumptions
-----------
Thresholds were not specified explicitly in the request; conventional 30/70
levels are used. Adjust by passing different `oversold` / `overbought` values
on construction.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List

from core.strategy_interface import Strategy, SignalLiteral
from core.types import Candle


@dataclass
class RSI14Strategy(Strategy):
    period: int = 14
    oversold: float = 30.0
    overbought: float = 70.0
    _warmup_period: int = 16  # enforced by spec (explicit value)

    @property
    def name(self) -> str:  # pragma: no cover - trivial
        return "rsi14"

    @property
    def warmup_period(self) -> int:  # pragma: no cover - trivial
        return self._warmup_period

    # --- Core logic ---------------------------------------------------------
    def generate_signal(self, candles: List[Candle]) -> SignalLiteral:
        if len(candles) < self.warmup_period + 1:
            return "hold"

        closes = [c.close for c in candles]
        rsi_series = self._compute_rsi(closes, self.period)
        if len(rsi_series) < 2:
            return "hold"

        prev_rsi, curr_rsi = rsi_series[-2], rsi_series[-1]

        # Bullish crossover (oversold threshold cross upward)
        if prev_rsi <= self.oversold and curr_rsi > self.oversold:
            return "buy"
        # Bearish crossover (overbought threshold cross downward)
        if prev_rsi >= self.overbought and curr_rsi < self.overbought:
            return "sell"
        return "hold"

    # --- Helpers ------------------------------------------------------------
    @staticmethod
    def _compute_rsi(closes: List[float], period: int) -> List[float]:
        """Compute RSI using Wilder's smoothing.

        Returns a list aligned with `closes` where initial values prior to
        first full calculation are omitted (i.e., length will be
        len(closes) - period). This is sufficient since only the last two
        RSI values are needed for crossover detection.
        """
        if period <= 0 or len(closes) <= period:
            return []

        gains: List[float] = []
        losses: List[float] = []
        # First period (1..period) to seed averages
        for i in range(1, period + 1):
            delta = closes[i] - closes[i - 1]
            gains.append(max(delta, 0.0))
            losses.append(abs(min(delta, 0.0)))

        avg_gain = sum(gains) / period
        avg_loss = sum(losses) / period

        rsi_values: List[float] = []
        if avg_loss == 0:
            rsi_values.append(100.0)
        else:
            rs = avg_gain / avg_loss
            rsi_values.append(100 - (100 / (1 + rs)))

        # Wilder smoothing for subsequent values
        for i in range(period + 1, len(closes)):
            delta = closes[i] - closes[i - 1]
            gain = max(delta, 0.0)
            loss = abs(min(delta, 0.0))
            avg_gain = (avg_gain * (period - 1) + gain) / period
            avg_loss = (avg_loss * (period - 1) + loss) / period
            if avg_loss == 0:
                rsi = 100.0
            else:
                rs = avg_gain / avg_loss
                rsi = 100 - (100 / (1 + rs))
            rsi_values.append(rsi)

        return rsi_values


__all__ = ["RSI14Strategy"]
