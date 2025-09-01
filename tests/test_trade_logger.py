import csv
import os
from utils.trade_logger import TradeLogger, CSV_HEADERS


def test_trade_logger_writes_row(tmp_path):
    path = tmp_path / 'trades.csv'
    tl = TradeLogger(path=str(path))
    order = {
        'broker': 'simulated', 'symbol': 'ABC', 'side': 'buy', 'quantity': 1, 'simulate': True,
        'order_type': 'market', 'filled_price': 100.5
    }
    tl.log(order, extra_fields={'strategy': 'test', 'signal_context': {'k': 1}})
    rows = list(csv.DictReader(open(path)))
    assert rows and set(CSV_HEADERS).issubset(rows[0].keys())
    assert rows[0]['symbol'] == 'ABC'

