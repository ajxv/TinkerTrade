import json
from types import SimpleNamespace

import pytest

from brokers.angelone import AngelOneBroker

class DummyResp:
    def __init__(self, payload):
        self._payload = payload
        self.text = json.dumps(payload)
        self.content = self.text.encode()
    def raise_for_status(self):
        return None
    def json(self):
        return self._payload

class DummyRequests(SimpleNamespace):
    def get(self, url, timeout=15):  # noqa: D401
        data = [
            {"token": "100", "symbol": "FOO-EQ", "name": "FOO"},
            {"token": "200", "symbol": "BAR-EQ", "name": "BARTECH"},
            {"token": "300", "symbol": "BAZ-XX", "name": "BAZ"},
        ]
        return DummyResp(data)


def test_json_instrument_download(monkeypatch):
    # Monkeypatch requests in module scope
    import brokers.angelone as mod
    mod.requests = DummyRequests()  # type: ignore

    b = AngelOneBroker(simulation=True, instruments_file=None)
    # Force empty map and trigger download
    symbols = b.get_symbols()
    # Expect mappings: FOO-EQ, FOO, BAR-EQ, BARTECH, BAR (root), BAZ-XX, BAZ
    # Note BAR root should also appear (BAR-EQ endswith -EQ) giving BAR mapping
    assert "FOO-EQ" in symbols
    assert "FOO" in symbols
    assert "BAR-EQ" in symbols
    assert "BAR" in symbols
    assert "BARTECH" in symbols
    # Root extracted only when -EQ suffix
    assert "BAZ-XX" in symbols
    assert "BAZ" in symbols


def test_resolve_symbol_after_download(monkeypatch):
    import brokers.angelone as mod
    mod.requests = DummyRequests()  # type: ignore

    b = AngelOneBroker(simulation=True, instruments_file=None)
    # First resolve triggers download since map empty
    assert b.resolve_symbol("FOO") == "100"
    assert b.resolve_symbol("BAR") == "200"
    assert b.resolve_symbol("BARTECH") == "200"
    assert b.resolve_symbol("BAZ") == "300"


def test_download_not_repeated(monkeypatch):
    calls = {"count": 0}

    class CountingRequests(DummyRequests):
        def get(self, url, timeout=15):  # type: ignore[override]
            calls["count"] += 1
            return super().get(url, timeout=timeout)

    import brokers.angelone as mod
    mod.requests = CountingRequests()  # type: ignore

    b = AngelOneBroker(simulation=True, instruments_file=None)
    b.get_symbols()
    b.get_symbols()
    b.resolve_symbol("FOO")
    assert calls["count"] == 1  # only once
