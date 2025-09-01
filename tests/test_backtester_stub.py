from core.backtester import Backtester
from core.types import Candle
from datetime import datetime, timezone, timedelta


class DummyStrategy:
    name = 'dummy'
    warmup_period = 0

    def generate_signals(self, candles):  # type: ignore[override]
        return ['hold', 'buy', 'sell'][:len(candles)]


def test_backtester_summary_keys():
    bt = Backtester()
    now = datetime.now(timezone.utc)
    candles = [
        Candle(timestamp=now + timedelta(minutes=i), open=1, high=1, low=1, close=1, volume=100)
        for i in range(3)
    ]
    summary = bt.run(DummyStrategy(), {'ABC': candles})
    assert set(summary.keys()) == {'total_signals', 'buys', 'sells', 'holds', 'hold_ratio'}
    assert summary['total_signals'] == 3