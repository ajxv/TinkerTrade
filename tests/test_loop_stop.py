import logging
from dataclasses import replace
from core.execution_guard import ExecutionGuard
from utils.trade_logger import TradeLogger
from core.types import Candle, OrderRequest
from datetime import datetime, timezone, timedelta
from config import get_settings, Settings

# Minimal simulated broker stub for loop tests
class StubBroker:
    def __init__(self):
        self.simulation = True
        self._orders = []
        self._shut = False
    def name(self):
        return "simulated"
    def authenticate(self):
        return
    def shutdown(self):
        self._shut = True
    def resolve_symbol(self, s):
        return s
    def fetch_candles(self, symbol, interval, limit):
        base = datetime.now(timezone.utc)
        candles = []
        for i in range(limit):
            ts = base - timedelta(minutes=limit - i)
            candles.append(Candle(timestamp=ts, open=1+i*0.01, high=1+i*0.01, low=1+i*0.01, close=1+i*0.01, volume=100))
        return candles
    def place_order(self, order_request: OrderRequest, simulate=True):
        self._orders.append(order_request)
        return {"order_id": str(len(self._orders)), "symbol": order_request.symbol, "side": order_request.side, "simulate": True}

class AlwaysBuyStrategy:
    name = "always_buy"
    warmup_period = 1
    def generate_signal(self, candles):
        return "buy"


def test_run_once_places_order_and_counts(monkeypatch):
    broker = StubBroker()
    strat = AlwaysBuyStrategy()
    guard = ExecutionGuard()
    tl = TradeLogger()
    from main import run_once, RunState
    rs = RunState()
    settings = get_settings()
    new_settings = replace(settings, simulation=True)
    run_once(new_settings, broker, strat, guard, tl, ["RELIANCE"], logging.getLogger("test"), rs)  # type: ignore
    assert rs.trades == 1

