"""Abstract broker interface definition.

All concrete broker adapters (simulated, Angel One, Zerodha, etc.) must
implement this contract. Implementations should avoid raising exceptions
for per-symbol data issues (return partial results / empty lists and log
warnings) while reserving exceptions for systemic failures (auth issues,
configuration errors).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List, Iterable

from .types import Candle, OrderRequest


class Broker(ABC):
    """Abstract base class for broker integrations.

    Design Goals
    ------------
    - Normalization: convert provider-specific outputs to canonical types.
    - Safety: respect simulation mode; no side effects without explicit enable.
    - Resilience: handle transient failures gracefully (retry logic added later).
    """

    # --- Identity & Lifecycle -------------------------------------------------
    @abstractmethod
    def name(self) -> str:  # pragma: no cover - interface signature
        """Return human-readable broker name (e.g., 'simulated', 'angelone')."""

    @abstractmethod
    def authenticate(self) -> None:  # pragma: no cover
        """Perform any authentication / session initialization.

        Should be idempotent when possible.
        """

    @abstractmethod
    def shutdown(self) -> None:  # pragma: no cover
        """Release any open resources (sessions, files, connections)."""

    # --- Symbols --------------------------------------------------------------
    @abstractmethod
    def get_symbols(self) -> List[str]:  # pragma: no cover
        """Return a list of available tradable symbols (normalized).

        For simulated brokers, this may be a static deterministic list.
        """

    @abstractmethod
    def resolve_symbol(self, symbol: str) -> str | None:  # pragma: no cover
        """Map a strategy-level symbol to a provider-specific identifier.

        Return the input symbol when no translation required, or ``None`` if
        the symbol cannot be resolved.
        """

    # --- Market Data ---------------------------------------------------------
    @abstractmethod
    def fetch_candles(self, symbol: str, interval: str, limit: int) -> List[Candle]:  # pragma: no cover
        """Fetch recent OHLCV candles for `symbol`.

        Implementations MUST return a list of length <= `limit` containing
        canonical :class:`Candle` objects sorted ascending by timestamp.
        Should raise ``ValueError`` if `limit` < 1.
        """

    # --- Orders ---------------------------------------------------------------
    @abstractmethod
    def place_order(self, order_request: OrderRequest, simulate: bool = True) -> dict:  # pragma: no cover
        """Place (or simulate) an order.

        If `simulate` is True, no live side effects should occur; instead
        the method returns a fabricated acknowledgement including at least:
        ``{'symbol': ..., 'side': ..., 'quantity': ..., 'simulate': True}``.
        Live implementations must prominently log when simulation is False.
        """

    # --- Market State --------------------------------------------------------
    @abstractmethod
    def is_market_open(self) -> bool:  # pragma: no cover
        """Return True if market is considered open for trading.

        Simulated brokers may always return True.
        """


__all__ = ["Broker"]
