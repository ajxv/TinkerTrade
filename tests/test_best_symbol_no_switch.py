from types import SimpleNamespace
from datetime import datetime, timedelta

from utils.best_symbol_selector import select_best_symbol
from core.positions import Position, PositionManager
from core.types import Candle
from main import _attempt_auto_reselect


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


def test_no_reselect_when_open_position():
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
        auto_select_refresh_minutes=1,
    )
    # Initial selection
    chosen, diag = select_best_symbol(settings, broker, strategy, list(candles.keys()))
    assert chosen in candles
    symbols = [chosen]
    last_select_ts = 0  # force due

    # Inject open position into run_once position manager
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

    new_symbols, new_ts = _attempt_auto_reselect(settings, broker, strategy, symbols, last_select_ts, SimpleNamespace(debug=lambda *a, **k: None, info=lambda *a, **k: None))
    # Should not reselect; symbol list unchanged and timestamp unchanged
    assert new_symbols == symbols
    assert new_ts == last_select_ts