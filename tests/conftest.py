"""Shared pytest fixtures for TinkerTrade tests."""
from __future__ import annotations

import pytest
from datetime import datetime, timedelta, timezone
from typing import List, Callable

from core.types import Candle


@pytest.fixture
def make_candles() -> Callable[[List[float]], List[Candle]]:
    """Factory fixture producing a list of Candle objects from closes.

    Generates sequential timestamps spaced 1 minute apart.
    """
    def _factory(closes: List[float]) -> List[Candle]:
        base = datetime.now(timezone.utc) - timedelta(minutes=len(closes))
        candles: List[Candle] = []
        for i, c in enumerate(closes):
            ts = base + timedelta(minutes=i)
            candles.append(
                Candle(
                    timestamp=ts,
                    open=c,
                    high=c * 1.001,
                    low=c * 0.999,
                    close=c,
                    volume=1000,
                )
            )
        return candles

    return _factory
