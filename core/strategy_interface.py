"""Abstract strategy interface definition.

Strategies consume normalized candle data and emit discrete trade signals.
They must remain pure (side-effect free) and broker-agnostic. Any required
instrument resolution or order placement is handled by orchestrator logic.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List, Literal

from .types import Candle

SignalLiteral = Literal["buy", "sell", "hold"]


class Strategy(ABC):
    """Base class for all strategies.

    Implementations SHOULD keep internal state minimal; stateless designs are
    preferred unless necessary for performance or advanced features.
    """

    @property
    @abstractmethod
    def name(self) -> str:  # pragma: no cover
        """Human-readable strategy identifier (e.g., 'macd')."""

    @property
    @abstractmethod
    def warmup_period(self) -> int:  # pragma: no cover
        """Number of initial candles required before emitting real signals.

        If the orchestrator supplies fewer than ``warmup_period + 1`` candles,
        strategies MUST return ``'hold'``.
        """

    @abstractmethod
    def generate_signal(self, candles: List[Candle]) -> SignalLiteral:  # pragma: no cover
        """Produce a trading signal from the provided candle sequence.

        Parameters
        ----------
        candles : List[Candle]
            Ascending time-ordered historical candles (latest last). Length
            MUST be >= 1. Caller performs warmup gating; strategy may still
            defensively return 'hold' if insufficient data for logic.

        Returns
        -------
        Literal['buy','sell','hold']
            Discrete signal. No other values are permitted.
        """


__all__ = ["Strategy", "SignalLiteral"]
