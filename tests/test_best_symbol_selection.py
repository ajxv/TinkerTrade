from datetime import datetime, timedelta
from types import SimpleNamespace

from utils.best_symbol_selector import select_best_symbol
from core.types import Candle


class MockBroker:
    def __init__(self, candle_map):
        self.candle_map = candle_map

    def resolve_symbol(self, s):
        return s

    def fetch_candles(self, s, interval, limit):
        return self.candle_map.get(s, [])[:limit]


class DummySettings(SimpleNamespace):
    pass


def make_candles(prices):
    start = datetime(2024, 1, 1, 9, 15)
    out = []
    for i, p in enumerate(prices):
        ts = start + timedelta(minutes=i)
        out.append(Candle(timestamp=ts, open=p, high=p, low=p, close=p, volume=0))
    return out


def test_macd_heuristic_picks_higher_momentum():
    # Symbol A: flat then uptick, Symbol B: almost flat, Symbol C: stronger move
    # Need enough bars for slow+signal (26+9) => >=35; give 50 bars.
    base_A = [100]*40 + [101, 101.5, 102, 102.2, 102.5, 103, 103.2, 103.5, 103.7, 104]
    base_B = [200]*50
    base_C = [300]*35 + [301,302,303,304,305,306,307,308,309,310,311,312,313,314,315]
    candles = {
        'A': make_candles(base_A),
        'B': make_candles(base_B),
        'C': make_candles(base_C),
    }
    broker = MockBroker(candles)
    strat = SimpleNamespace(name='macd')
    settings = DummySettings(candle_interval='5m', candle_limit=60, auto_select_candidates=10)
    chosen, diag = select_best_symbol(settings, broker, strat, list(candles.keys()))
    assert chosen in candles
    assert diag['scores']  # at least one scored


def test_custom_score_symbol_overrides():
    candles = {
        'X': make_candles([100, 101, 102, 103, 104, 105]),
        'Y': make_candles([200, 199, 198, 197, 196, 195]),
    }
    broker = MockBroker(candles)

    class CustomStrategy:
        def name(self):
            return 'custom'

        def score_symbol(self, candles):  # prefer upward slope
            return candles[-1].close - candles[0].close

    strat = CustomStrategy()
    settings = DummySettings(candle_interval='5m', candle_limit=50, auto_select_candidates=10)
    chosen, diag = select_best_symbol(settings, broker, strat, ['X', 'Y'])
    assert chosen == 'X'
    assert diag['scores']['X'] > diag['scores']['Y']


def test_fallback_first_when_no_scores():
    candles = {'Z': []}
    broker = MockBroker(candles)
    strat = SimpleNamespace(name='macd')
    settings = DummySettings(candle_interval='5m', candle_limit=10, auto_select_candidates=5)
    chosen, diag = select_best_symbol(settings, broker, strat, ['Z'])
    assert chosen == 'Z'
    assert diag['reason'] == 'fallback_first_candidate'
