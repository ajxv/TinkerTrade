from __future__ import annotations

from core.loader import load_strategy
from strategies.macd import MACDStrategy


def test_load_strategy_macd_instance():
    strat = load_strategy("macd")
    assert isinstance(strat, MACDStrategy)
    assert strat.name == "macd"
