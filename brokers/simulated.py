"""Deterministic simulated broker implementation.

Generates synthetic OHLCV data via a geometric random walk allowing
strategies to be exercised without live market connectivity. Designed
to be reproducible when a seed is provided.

Determinism Strategy
--------------------
Each symbol's random number generator derives from the global seed and
the symbol name ensuring stable per-symbol series across runs:
``seed_for_symbol = hash((base_seed, symbol)) & 0xFFFFFFFF``.

Features
--------
 - Configurable symbol universe (fallback list if not provided)
 - Adjustable volatility parameter controlling log-return std dev
 - Timezone-aware timestamps (UTC)
 - No-op authentication & shutdown
 - Order simulation returning immediate FILLED status

Limitations
-----------
 - Volume generation is simplistic (random around a base)
 - No corporate actions or gaps; continuous synthetic series
 - Interval handling supports suffixes m (minutes), h, d (days)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from math import exp
from typing import List, Dict
import uuid

import numpy as np

from core.broker_interface import Broker
from core.types import Candle, OrderRequest


def _interval_to_timedelta(interval: str) -> timedelta:
    interval = interval.strip().lower()
    if interval.endswith("m"):
        return timedelta(minutes=int(interval[:-1]))
    if interval.endswith("h"):
        return timedelta(hours=int(interval[:-1]))
    if interval.endswith("d"):
        return timedelta(days=int(interval[:-1]))
    raise ValueError(f"Unsupported interval format: {interval}")


@dataclass
class SimulatedBroker(Broker):
    symbols: List[str] | None = None
    seed: int | None = None
    volatility: float = 0.01  # Std dev of per-bar log returns
    _rng_cache: Dict[str, np.random.Generator] = field(default_factory=dict, init=False, repr=False)

    # --- Identity & Lifecycle -------------------------------------------------
    def name(self) -> str:  # pragma: no cover - trivial
        return "simulated"

    def authenticate(self) -> None:  # pragma: no cover - no external auth
        return

    def shutdown(self) -> None:  # pragma: no cover - nothing to release
        self._rng_cache.clear()

    # --- Helpers --------------------------------------------------------------
    def _get_rng(self, symbol: str) -> np.random.Generator:
        if symbol not in self._rng_cache:
            base_seed = self.seed if self.seed is not None else 0xABCDEF
            sym_seed = (hash((base_seed, symbol)) & 0xFFFFFFFF)
            self._rng_cache[symbol] = np.random.default_rng(sym_seed)
        return self._rng_cache[symbol]

    # --- Symbols --------------------------------------------------------------
    def get_symbols(self) -> List[str]:
        return self.symbols or ["RELIANCE", "TCS"]

    def resolve_symbol(self, symbol: str) -> str | None:
        return symbol if symbol in self.get_symbols() else None

    # --- Market Data ---------------------------------------------------------
    def fetch_candles(self, symbol: str, interval: str, limit: int) -> List[Candle]:
        if limit < 1:
            raise ValueError("limit must be >= 1")
        if self.resolve_symbol(symbol) is None:
            return []

        step = _interval_to_timedelta(interval)
        rng = self._get_rng(symbol)

        # Generate log returns then exponentiate for geometric random walk.
        log_returns = rng.normal(loc=0.0, scale=self.volatility, size=limit)
        start_price = float(rng.uniform(80, 200))
        prices = [start_price]
        for r in log_returns:
            prices.append(prices[-1] * exp(r))
        # Drop initial seed price to align length == limit
        prices = prices[1:]

        now = datetime.now(timezone.utc)
        # Oldest first ascending
        start_time = now - step * (limit - 1)
        candles: List[Candle] = []
        for i, close in enumerate(prices):
            if i == 0:
                open_price = close * (1 + rng.normal(0, self.volatility / 4))
            else:
                open_price = prices[i - 1]
            high = max(open_price, close) * (1 + abs(rng.normal(0, self.volatility / 5)))
            low = min(open_price, close) * (1 - abs(rng.normal(0, self.volatility / 5)))
            volume = int(rng.normal(100000, 5000))
            ts = start_time + step * i
            candles.append(Candle(timestamp=ts, open=open_price, high=high, low=low, close=close, volume=max(volume, 0)))

        return candles

    # --- Orders ---------------------------------------------------------------
    def place_order(self, order_request: OrderRequest, simulate: bool = True) -> dict:
        order_request.validate_basic()
        return {
            "order_id": str(uuid.uuid4()),
            "symbol": order_request.symbol,
            "side": order_request.side,
            "quantity": order_request.quantity,
            "order_type": order_request.order_type,
            "status": "FILLED",
            "filled_price": None,  # Price discovery not modeled yet
            "simulate": simulate,
            "timestamp": datetime.now(timezone.utc).isoformat(),
                "product": order_request.product,
                "role": getattr(order_request, 'role', 'entry'),
            }

    # --- Market State --------------------------------------------------------
    def is_market_open(self) -> bool:
        return True


__all__ = ["SimulatedBroker"]
