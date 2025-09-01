from __future__ import annotations

from brokers.simulated import SimulatedBroker
from core.types import Candle


def test_simulated_broker_fetch_length_and_type():
    broker = SimulatedBroker(symbols=["TEST"], seed=42)
    candles = broker.fetch_candles("TEST", "5m", 10)
    assert len(candles) == 10
    assert all(isinstance(c, Candle) for c in candles)
    # Ascending time order
    assert all(candles[i].timestamp <= candles[i + 1].timestamp for i in range(len(candles) - 1))


def test_simulated_broker_determinism_same_seed():
    b1 = SimulatedBroker(symbols=["AAA"], seed=123)
    b2 = SimulatedBroker(symbols=["AAA"], seed=123)
    c1 = b1.fetch_candles("AAA", "5m", 5)
    c2 = b2.fetch_candles("AAA", "5m", 5)
    closes1 = [round(c.close, 6) for c in c1]
    closes2 = [round(c.close, 6) for c in c2]
    assert closes1 == closes2  # reproducible across instances with same seed
