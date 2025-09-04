import os
import types
import pytest
from brokers.angelone import AngelOneBroker, AuthenticationError

class DummySmart:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.mpin_calls = []
    def generateSessionByMpin(self, client_id, mpin, otp=None):  # type: ignore
        self.mpin_calls.append((client_id, mpin, otp))
        return {"access_token": "tok", "refresh_token": "rtok"}


def test_totp_used_with_mpin(monkeypatch):
    # Provide fake pyotp
    class DummyTOTP:
        def __init__(self, secret):
            self.secret = secret
        def now(self):
            return "123456"
    import brokers.angelone as mod
    dummy_pyotp = types.SimpleNamespace(TOTP=DummyTOTP)
    monkeypatch.setattr(mod, 'pyotp', dummy_pyotp, raising=True)
    monkeypatch.setenv("ANGELONE_API_KEY", "k")
    monkeypatch.setenv("ANGELONE_CLIENT_ID", "cid")
    monkeypatch.setenv("ANGELONE_CLIENT_SECRET", "csec")  # ignored
    monkeypatch.setenv("ANGELONE_MPIN", "777777")
    monkeypatch.setenv("ANGELONE_TOTP_SECRET", "BASE32SECRET")
    broker = AngelOneBroker(smart_api_cls=DummySmart, simulation=False)
    broker.authenticate()
    assert broker._authenticated
    assert broker._connection.mpin_calls[0][2] == "123456"  # otp param


def test_pin_only_rejected(monkeypatch):
    monkeypatch.delenv("ANGELONE_TOTP_SECRET", raising=False)
    monkeypatch.delenv("ANGELONE_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("ANGELONE_MPIN", raising=False)
    monkeypatch.setenv("ANGELONE_API_KEY", "k")
    monkeypatch.setenv("ANGELONE_CLIENT_ID", "cid")
    monkeypatch.setenv("ANGELONE_PIN", "2222")
    broker = AngelOneBroker(smart_api_cls=DummySmart, simulation=False)
    with pytest.raises(AuthenticationError):
        broker.authenticate()


def test_totp_secret_without_pyotp(monkeypatch):
    # Ensure pyotp is None
    import brokers.angelone as mod
    monkeypatch.setattr(mod, 'pyotp', None, raising=True)
    monkeypatch.setenv("ANGELONE_API_KEY", "k")
    monkeypatch.setenv("ANGELONE_CLIENT_ID", "cid")
    monkeypatch.setenv("ANGELONE_CLIENT_SECRET", "csec")
    monkeypatch.setenv("ANGELONE_PIN", "3333")
    monkeypatch.setenv("ANGELONE_TOTP_SECRET", "BASE32SECRET")
    broker = AngelOneBroker(smart_api_cls=DummySmart, simulation=False)
    with pytest.raises(AuthenticationError):
        broker.authenticate()
