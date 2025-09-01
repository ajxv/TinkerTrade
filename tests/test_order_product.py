import os
import uuid
from config import _reset_settings_cache_for_tests, get_settings
from core.types import OrderRequest
from brokers.angelone import AngelOneBroker


def test_settings_default_product(monkeypatch):
    monkeypatch.delenv("ORDER_PRODUCT", raising=False)
    _reset_settings_cache_for_tests()
    s = get_settings()
    assert s.order_product == "CNC"


def test_settings_env_override(monkeypatch):
    monkeypatch.setenv("ORDER_PRODUCT", "mis")
    _reset_settings_cache_for_tests()
    s = get_settings()
    assert s.order_product == "MIS"


def test_order_request_product_field():
    req = OrderRequest(symbol="FOO", side="buy", quantity=1, product="MIS")
    d = req.to_dict()
    assert d["product"] == "MIS"


def test_broker_simulated_order_includes_product():
    broker = AngelOneBroker(simulation=True)
    broker.authenticate()
    req = OrderRequest(symbol="FOO", side="buy", quantity=1, product="MIS")
    resp = broker.place_order(req, simulate=True)
    assert resp["product"] == "MIS"
    assert resp["simulate"] is True
