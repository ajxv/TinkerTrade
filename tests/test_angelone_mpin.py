import types
import pytest

from brokers.angelone import AngelOneBroker, AuthenticationError


class DummyTOTP:
    def __init__(self, secret: str):
        self.secret = secret
    def now(self) -> str:  # deterministic for test
        return "654321"


def test_mpin_direct_with_totp(monkeypatch):
    """Authenticate directly via MPIN path (no client_secret) with TOTP present."""
    class DummySmart:
        def __init__(self, api_key: str):
            self.api_key = api_key
            self.mpin_calls = []
        def generateSessionByMpin(self, client_id, mpin, otp=None):  # type: ignore
            self.mpin_calls.append((client_id, mpin, otp))
            return {"access_token": "atok", "refresh_token": "rtok"}

    import brokers.angelone as mod
    monkeypatch.setattr(mod, 'pyotp', types.SimpleNamespace(TOTP=DummyTOTP), raising=True)
    monkeypatch.setenv("ANGELONE_API_KEY", "k")
    monkeypatch.setenv("ANGELONE_CLIENT_ID", "cid")
    monkeypatch.delenv("ANGELONE_CLIENT_SECRET", raising=False)
    monkeypatch.setenv("ANGELONE_MPIN", "123456")
    monkeypatch.setenv("ANGELONE_TOTP_SECRET", "BASE32")
    broker = AngelOneBroker(smart_api_cls=DummySmart, simulation=False)
    broker.authenticate()
    assert broker._authenticated
    assert broker._connection.mpin_calls[0][2] == "654321"  # otp passed to mpin method


def test_password_ab7001_fallback_to_mpin(monkeypatch):
    """Password path returns AB7001 then MPIN path succeeds."""
    class DummySmart:
        def __init__(self, api_key: str):
            self.api_key = api_key
            self.password_calls = []
            self.mpin_calls = []
        def generateSession(self, client_id, client_secret, otp=None):  # type: ignore
            self.password_calls.append((client_id, client_secret, otp))
            return {"status": False, "errorcode": "AB7001"}
        def generateSessionByMpin(self, client_id, mpin, otp=None):  # type: ignore
            self.mpin_calls.append((client_id, mpin, otp))
            return {"access_token": "atok", "refresh_token": "rtok"}

    import brokers.angelone as mod
    # No TOTP needed here; ensure pyotp absence doesn't matter
    monkeypatch.setattr(mod, 'pyotp', None, raising=True)
    monkeypatch.delenv("ANGELONE_TOTP_SECRET", raising=False)
    monkeypatch.setenv("ANGELONE_API_KEY", "k")
    monkeypatch.setenv("ANGELONE_CLIENT_ID", "cid")
    monkeypatch.setenv("ANGELONE_CLIENT_SECRET", "csec")
    monkeypatch.setenv("ANGELONE_MPIN", "654321")
    broker = AngelOneBroker(smart_api_cls=DummySmart, simulation=False)
    broker.authenticate()
    assert broker._authenticated
    # Ensure both password and mpin paths were invoked
    assert len(broker._connection.password_calls) == 1
    assert len(broker._connection.mpin_calls) == 1


def test_mpin_method_missing(monkeypatch):
    """If MPIN required but SDK lacks method, raise error."""
    class DummySmartNoMpin:
        def __init__(self, api_key: str):
            self.api_key = api_key
        def generateSession(self, client_id, client_secret, otp=None):  # type: ignore
            return {"status": False, "errorcode": "AB7001"}

    import brokers.angelone as mod
    monkeypatch.setattr(mod, 'pyotp', None, raising=True)
    monkeypatch.setenv("ANGELONE_API_KEY", "k")
    monkeypatch.setenv("ANGELONE_CLIENT_ID", "cid")
    monkeypatch.setenv("ANGELONE_CLIENT_SECRET", "csec")
    monkeypatch.setenv("ANGELONE_MPIN", "999999")
    broker = AngelOneBroker(smart_api_cls=DummySmartNoMpin, simulation=False)
    with pytest.raises(AuthenticationError):
        broker.authenticate()
