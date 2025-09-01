"""MACD crossover strategy implementation.

The strategy computes standard MACD (EMA(fast) - EMA(slow)) and a signal EMA
over the MACD line. It emits 'buy' when a bullish crossover (MACD crossing
above signal) occurs on the most recent candle, 'sell' when a bearish
crossover occurs, otherwise 'hold'.

Warmup Requirement
------------------
Needs at least ``warmup_period + 1`` candles where ``warmup_period = slow + signal``.
This conservative warmup ensures both slow EMA and signal EMA are stabilized.

Parameters
----------
fast : int (default 12)
    Fast EMA period.
slow : int (default 26)
    Slow EMA period. Must be > fast; if not, it is swapped internally.
signal : int (default 9)
    Signal EMA period applied to the MACD line.
bullish_threshold : float (default 0)
    Minimum (macd - signal) difference after crossover to confirm a BUY.
bearish_threshold : float (default 0)
    Maximum (macd - signal) difference after crossover (negative) to confirm a SELL.

Notes
-----
 - Uses pandas internally for EMA calculations (dependency isolated).
 - Assumes input candles are in ascending chronological order.
 - Returns only 'buy', 'sell', or 'hold'.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List

import pandas as pd

from core.strategy_interface import Strategy, SignalLiteral
from core.types import Candle


@dataclass
class MACDStrategy(Strategy):
    fast: int = 12
    slow: int = 26
    signal: int = 9
    bullish_threshold: float = 0.0
    bearish_threshold: float = 0.0

    def __post_init__(self) -> None:
        # Ensure slow > fast for conventional MACD; swap if user reversed.
        if self.slow <= self.fast:
            self.fast, self.slow = min(self.fast, self.slow - 1), max(self.fast, self.slow)
            if self.slow <= self.fast:  # fallback safeguard
                self.fast = max(2, self.fast)
                self.slow = self.fast + 1

    # --- Strategy interface -------------------------------------------------
    @property
    def name(self) -> str:  # pragma: no cover - trivial
        return "macd"

    @property
    def warmup_period(self) -> int:  # pragma: no cover - trivial
        return self.slow + self.signal

    # --- Core Logic ---------------------------------------------------------
    def generate_signal(self, candles: List[Candle]) -> SignalLiteral:
        """Generate trading signal from candle history.

        Parameters
        ----------
        candles : List[Candle]
            Ascending ordered candles (oldest -> newest). Length must be >= 1.

        Returns
        -------
        'buy' | 'sell' | 'hold'
            Discrete signal based on most recent MACD crossover.
        """
        if len(candles) < self.warmup_period + 1:
            return "hold"

        closes = [c.close for c in candles]
        df = pd.DataFrame({"close": closes})

        # Compute EMAs
        df["ema_fast"] = df["close"].ewm(span=self.fast, adjust=False).mean()
        df["ema_slow"] = df["close"].ewm(span=self.slow, adjust=False).mean()
        df["macd"] = df["ema_fast"] - df["ema_slow"]
        df["signal"] = df["macd"].ewm(span=self.signal, adjust=False).mean()
        df["diff"] = df["macd"] - df["signal"]

        # Look at last two points for crossover detection
        last = df.iloc[-1]
        prev = df.iloc[-2]

        prev_diff = prev["diff"]
        curr_diff = last["diff"]

        bullish_cross = prev_diff <= 0 and curr_diff > 0 and curr_diff >= self.bullish_threshold
        if bullish_cross:
            return "buy"

        bearish_cross = prev_diff >= 0 and curr_diff < 0 and curr_diff <= -self.bearish_threshold
        if bearish_cross:
            return "sell"

        return "hold"


__all__ = ["MACDStrategy"]
