from __future__ import annotations

from strategies.macd import MACDStrategy
from core.types import Candle


def test_macd_hold_when_insufficient(make_candles):
    strat = MACDStrategy()
    candles = make_candles([100.0] * (strat.warmup_period))  # exactly warmup -> still insufficient (< warmup+1)
    assert strat.generate_signal(candles) == "hold"


def test_macd_bullish_crossover(make_candles):
    strat = MACDStrategy()
    # Warmup_period +1 closes: first part flat -> diff ~0, last bar uptick -> bullish cross
    closes = [100.0] * (strat.warmup_period) + [101.0]
    candles = make_candles(closes)
    signal = strat.generate_signal(candles)
    assert signal == "buy"


def test_macd_bearish_crossover(make_candles):
    strat = MACDStrategy()
    closes = [100.0] * (strat.warmup_period) + [99.0]
    candles = make_candles(closes)
    signal = strat.generate_signal(candles)
    assert signal == "sell"
