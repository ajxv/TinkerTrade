import os
import math
from config import _reset_settings_cache_for_tests, get_settings
from utils.symbol_recommender import build_recommendations, select_symbol_from_recommendations
from utils.best_symbol_selector import select_best_symbol

# Minimal broker & strategy stubs
class StubBroker:
    def __init__(self):
        self._candles = {}

    def name(self):
        return "stub"

    def authenticate(self):
        return True

    def shutdown(self):
        return True

    def resolve_symbol(self, s):
        return s

    def fetch_candles(self, symbol, interval, limit):
        return self._candles.get(symbol, [])

    def seed(self, symbol, candles):
        self._candles[symbol] = candles

class StubStrategy:
    name = "stubstrat"
    warmup_period = 10
    def generate_signal(self, candles, symbol=None):
        return None
    def get_metadata(self, symbol):
        return {}

from core.types import Candle
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

def make_candles(prices, start=None):
    out = []
    tz = ZoneInfo('UTC')
    now = start or datetime.now(tz) - timedelta(minutes=len(prices))
    for i, p in enumerate(prices):
        out.append(Candle(timestamp=now + timedelta(minutes=i), open=p, high=p*1.01, low=p*0.99, close=p, volume=1000 + i))
    return out


def test_build_recommendations_capital_filter(tmp_path):
    os.environ['CAPITAL'] = '500'
    os.environ['ORDER_QUANTITY'] = '10'
    _reset_settings_cache_for_tests()
    settings = get_settings()
    broker = StubBroker()
    strat = StubStrategy()
    broker.seed('AAA', make_candles([10,11,12,13,14,15,16,17,18,19,20]))
    broker.seed('BBB', make_candles([60,61,62,63,64,65,66,67,68,69,70]))
    recs, diag = build_recommendations(settings, broker, strat, ['AAA','BBB'])
    # AAA notional 20*10=200 within 500; BBB 70*10=700 above
    a = next(r for r in recs if r.symbol=='AAA')
    b = next(r for r in recs if r.symbol=='BBB')
    assert a.capital_fit is True
    assert b.capital_fit is False
    chosen = select_symbol_from_recommendations(recs)
    assert chosen == a.symbol


def test_select_fallback(tmp_path):
    os.environ['CAPITAL'] = '1'  # extremely low capital ensures all over
    os.environ['ORDER_QUANTITY'] = '10'
    _reset_settings_cache_for_tests()
    settings = get_settings()
    broker = StubBroker()
    strat = StubStrategy()
    broker.seed('CCC', make_candles([5]*12))
    recs, _ = build_recommendations(settings, broker, strat, ['CCC'])
    # Over capital so capital_fit false but still returns symbol via fallback
    assert recs
    assert select_symbol_from_recommendations(recs) == 'CCC'


def test_base_scores_present(tmp_path):
    # Ensure integration with select_best_symbol does not break
    os.environ.pop('CAPITAL', None)
    os.environ['ORDER_QUANTITY'] = '1'
    _reset_settings_cache_for_tests()
    settings = get_settings()
    broker = StubBroker()
    strat = StubStrategy()
    broker.seed('DDD', make_candles([1,2,3,4,5,6,7,8,9,10,11]))
    recs, diag = build_recommendations(settings, broker, strat, ['DDD'])
    assert recs[0].base_score is not None
    # select_best_symbol should still function stand-alone
    chosen, diag2 = select_best_symbol(settings, broker, strat, ['DDD'])
    assert chosen == 'DDD'
