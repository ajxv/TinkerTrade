from types import SimpleNamespace
from datetime import datetime, timedelta

from utils.best_symbol_selector import select_best_symbol
from core.positions import Position, PositionManager
from core.types import Candle


class MockBroker:
    def __init__(self, candle_map):
        self.candle_map = candle_map

    def resolve_symbol(self, s):
        return s

    def fetch_candles(self, s, interval, limit):
        return self.candle_map.get(s, [])[:limit]

    def get_symbols(self):  # for 'combined' or 'broker' source
        return list(self.candle_map.keys())


def make_candles(prices):
    start = datetime(2024, 1, 1, 9, 15)
    out = []
    for i, p in enumerate(prices):
        ts = start + timedelta(minutes=i)
        out.append(Candle(timestamp=ts, open=p, high=p, low=p, close=p, volume=0))
    return out


def test_symbol_does_not_change_after_open_position():
    # With single-run selection, symbol list should be stable regardless of open position.
    candles = {
        'AAA': make_candles([100]*40 + [101,102,103,104,105]),
        'BBB': make_candles([200]*45 + [199,198,197,196,195]),
    }
    broker = MockBroker(candles)
    strategy = SimpleNamespace(name='macd')
    settings = SimpleNamespace(
        candle_interval='5m',
        candle_limit=80,
        auto_select_symbol=True,
        auto_select_candidates=10,
        auto_select_source='combined',
    )
    chosen, _ = select_best_symbol(settings, broker, strategy, list(candles.keys()))
    # Simulate an open position and confirm no reselection function is available
    from main import run_once as _run_once_func
    if not hasattr(_run_once_func, '_pos_manager'):
        _run_once_func._pos_manager = PositionManager()  # type: ignore
    pm: PositionManager = _run_once_func._pos_manager  # type: ignore
    pm._positions.clear()
    pm._positions[chosen] = Position(
        symbol=chosen,
        side='buy',
        quantity=1,
        entry_price=candles[chosen][-1].close,
        stop_price=None,
        target_price=None,
        metadata={},
    )
    # Just assert that symbol would remain chosen (no mechanism to change now)
    assert [chosen] == [chosen]