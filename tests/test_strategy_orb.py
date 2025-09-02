import math
from datetime import datetime, timedelta

from strategies.orb import ORBStrategy
from core.types import Candle


def make_candles(prices, start=None, interval_sec=60):
    start = start or datetime(2024, 1, 1, 9, 15)
    out = []
    for i, p in enumerate(prices):
        ts = start + timedelta(seconds=i * interval_sec)
        # simple OHLC around price
        out.append(Candle(timestamp=ts, open=p * 0.995, high=p * 1.005, low=p * 0.995, close=p, volume=0))
    return out


def test_opening_range_not_complete():
    strat = ORBStrategy(opening_range_minutes=5)
    candles = make_candles([100, 101])  # only 2 minutes vs needed 5
    assert strat.generate_signal(candles) == "hold"


def test_long_breakout_after_range():
    strat = ORBStrategy(opening_range_minutes=3, buffer_pct=0.0)
    prices = [100, 101, 102, 103]  # first 3 form range, 4th breaks above
    candles = make_candles(prices)
    # simulate call after each incremental candle to set range
    assert strat.generate_signal(candles[:1]) == "hold"
    assert strat.generate_signal(candles[:2]) == "hold"
    assert strat.generate_signal(candles[:3]) == "hold"  # range fixed now
    assert strat.generate_signal(candles) == "buy"
    # further calls should hold
    assert strat.generate_signal(candles) == "hold"


def test_range_too_wide_rejected():
    # create large volatility early
    strat = ORBStrategy(opening_range_minutes=3, max_range_pct=0.005)  # 0.5% max
    prices = [100, 105, 106, 107]  # wide range > 5%
    candles = make_candles(prices)
    strat.generate_signal(candles[:3])  # completes range
    assert strat.generate_signal(candles) == "hold"


def test_range_too_narrow_rejected():
    strat = ORBStrategy(opening_range_minutes=3, min_range_pct=0.02)  # 2%
    prices = [100, 100.1, 100.05, 100.07]
    candles = make_candles(prices)
    strat.generate_signal(candles[:3])  # completes range
    assert strat.generate_signal(candles) == "hold"


def test_short_breakout():
    strat = ORBStrategy(opening_range_minutes=3, allow_short=True, buffer_pct=0.0)
    prices = [100, 101, 102, 95]  # drop below range_low after range fixed
    candles = make_candles(prices)
    strat.generate_signal(candles[:3])
    assert strat.generate_signal(candles) == "sell"


def test_buffer_respected():
    strat = ORBStrategy(opening_range_minutes=3, buffer_pct=0.01)  # 1%
    prices = [100, 101, 102, 102.9]  # range high ~102.01, breakout needs > ~103.03
    candles = make_candles(prices)
    strat.generate_signal(candles[:3])
    assert strat.generate_signal(candles) == "hold"


def test_position_size_metadata():
    strat = ORBStrategy(opening_range_minutes=3, buffer_pct=0.0, capital=10000, risk_per_trade_pct=0.01)
    prices = [100, 101, 102, 103]
    candles = make_candles(prices)
    strat.generate_signal(candles[:3])
    strat.generate_signal(candles)
    md = strat.get_metadata("GLOBAL")
    # risk per share = entry - stop = 103 - min(range lows ~ 99.5) approximate because of OHLC generation
    assert "computed_size" in md
    assert md["computed_size"] >= 0
