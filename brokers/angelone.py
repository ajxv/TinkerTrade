"""Angel One broker adapter (simulation first, minimal live auth).

MPIN-only authentication: MPIN (+ optional TOTP) is the sole supported live
login path. Any provided password or PIN credentials are ignored. If a direct
MPIN method is absent in the SDK, an injection fallback treats the MPIN as the
password parameter in the legacy `generateSession` call. Simulation mode still
short-circuits auth. Instrument list can auto-download when absent.
"""

from __future__ import annotations

import logging
import os
import csv
import time
import json
from io import BytesIO
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Tuple, Callable, Any
import uuid
from collections import deque
import threading
import random

from core.broker_interface import Broker
from core.types import Candle, OrderRequest
from core.positions import Position

logger = logging.getLogger(__name__)

try:  # Optional dependency (trading)
    from SmartApi import SmartConnect  # type: ignore
except Exception:  # pragma: no cover
    SmartConnect = None  # type: ignore
try:  # Optional dependency (instrument download)
    import requests  # type: ignore
except Exception:  # pragma: no cover
    requests = None  # type: ignore
try:  # Optional dependency (TOTP)
    import pyotp  # type: ignore
except Exception:  # pragma: no cover
    pyotp = None  # type: ignore


def _retry(
    attempts: int = 3,
    base_delay: float = 1.0,
    exc_types: Tuple[type, ...] = (Exception,),
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Retry decorator with exponential backoff (1s,2s,...).

    Final failure propagates the exception. Intended for *transient* faults.
    """

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            delay = base_delay
            for attempt in range(1, attempts + 1):
                try:
                    return fn(*args, **kwargs)
                except exc_types as e:  # pragma: no cover
                    # Do not retry rate limit errors; propagate immediately
                    from brokers.angelone import RateLimitError as _RLE  # local import avoids circular issues
                    if isinstance(e, _RLE):
                        raise
                    if attempt == attempts:
                        logger.error("%s failed after %d attempts: %s", fn.__name__, attempts, e)
                        raise
                    logger.warning(
                        "%s attempt %d/%d failed: %s (retry in %.1fs)",
                        fn.__name__, attempt, attempts, e, delay,
                    )
                    time.sleep(delay)
                    delay *= 2
        return wrapper

    return decorator


class AuthenticationError(RuntimeError):
    """Authentication failures (missing credentials / rejected login)."""


class RateLimitError(RuntimeError):
    """Raised when a rate limit condition is detected."""


class OrderPlacementError(RuntimeError):
    """Raised when a live order cannot be placed."""


class AngelOneBroker(Broker):
    """Angel One SmartApi adapter with simulation fallback."""

    def __init__(self, api_key: str | None = None, client_id: str | None = None,
                 client_secret: str | None = None, pin: str | None = None,
                 simulation: bool = True, instruments_file: str | None = None,
                 smart_api_cls: type | None = None) -> None:
        self.api_key = api_key; self.client_id = client_id; self.client_secret = client_secret; self.pin = pin
        self.simulation = simulation
        self.instruments_file = instruments_file or os.getenv("ANGELONE_INSTRUMENTS_FILE")
        self.smart_api_cls = smart_api_cls or SmartConnect; self._smartapi_available = self.smart_api_cls is not None
        self.totp_secret = os.getenv("ANGELONE_TOTP_SECRET"); self.mpin = os.getenv("ANGELONE_MPIN")
        self._connection: Any = None; self._access_token: str | None = None; self._refresh_token: str | None = None
        self._token_expiry: datetime | None = None; self._authenticated = False
        self._symbol_token_map: Dict[str, str] = {}; self._instrument_last_load: datetime | None = None
        self._instrument_ttl = timedelta(hours=6)
        self._interval_map: Dict[str, str] = {"1m": "ONE_MINUTE","3m": "THREE_MINUTE","5m": "FIVE_MINUTE","10m": "TEN_MINUTE","15m": "FIFTEEN_MINUTE","30m": "THIRTY_MINUTE","1h": "ONE_HOUR","1d": "ONE_DAY"}
        if self.instruments_file and os.path.exists(self.instruments_file):
            try:
                self._load_instruments(self.instruments_file)
            except Exception as e:  # pragma: no cover
                logger.warning("Instrument load failed (%s): %s", self.instruments_file, e)
        self.instruments_url = os.getenv(
            "ANGELONE_INSTRUMENTS_URL",
            "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json",
        )
        self._json_download_attempted = False
        # Rate limiting / caching (historical candles)
        self._last_hist_call = None  # last historical request time
        self._rate_limit_cooldown_until = None  # cooldown end time if rate-limited
        self._hist_cache = {}  # (symbol, interval) -> (minute_bucket_start_utc, candles)
        # Rate limiting / budgeting
        self._hist_call_times = deque()  # deque[datetime] of historical API call timestamps
        self._hist_rate_lock = threading.Lock()

    # --- Identity & Lifecycle -------------------------------------------------
    def name(self) -> str:  # pragma: no cover
        return "angelone"

    def authenticate(self) -> None:
        if self._authenticated:
            return
        if self.simulation:
            self._authenticated = True
            logger.info("AngelOne authentication skipped (simulation)")
            return
        logger.debug(
            "AngelOne authenticate start simulation=%s api_key=%s client_id=%s", self.simulation, bool(self.api_key), bool(self.client_id)
        )
        # Refresh credentials/env each call (tests mutate env vars)
        self.api_key = self.api_key or os.getenv("ANGELONE_API_KEY")
        self.client_id = self.client_id or os.getenv("ANGELONE_CLIENT_ID")
        self.client_secret = self.client_secret or os.getenv("ANGELONE_CLIENT_SECRET")
        self.pin = self.pin or os.getenv("ANGELONE_PIN")
        self.mpin = self.mpin or os.getenv("ANGELONE_MPIN")
        self.totp_secret = os.getenv("ANGELONE_TOTP_SECRET")
        if not self._smartapi_available:
            raise AuthenticationError("SmartApi SDK not installed.")
        if not self.api_key or not self.client_id:
            raise AuthenticationError("Missing api_key/client_id")
        # TOTP (optional)
        otp_value: Optional[str] = None
        if self.totp_secret:
            if not pyotp:
                raise AuthenticationError("pyotp not installed but ANGELONE_TOTP_SECRET provided")
            try:
                otp_value = pyotp.TOTP(self.totp_secret).now()  # type: ignore
            except Exception as exc:  # pragma: no cover
                raise AuthenticationError(f"TOTP generation failed: {exc}")
        # Connection init
        try:
            self._connection = self.smart_api_cls(api_key=self.api_key)  # type: ignore
        except Exception as exc:
            raise AuthenticationError(f"Connection init failed: {exc}")
        # MPIN-only auth (mandatory). Ignore password / pin.
        if not self.mpin:
            raise AuthenticationError("ANGELONE_MPIN required (password & PIN paths disabled)")
        funcs = [
            getattr(self._connection, n, None) for n in (
                "generateSessionByMpin", "loginWithMpin", "generateTokenByMPIN"
            )
        ]
        mpin_method = next((f for f in funcs if callable(f)), None)
        if mpin_method:
            try:
                session = mpin_method(self.client_id, self.mpin, otp_value or "")  # type: ignore
                self._set_tokens_from_response(session)
                logger.info("AngelOne authentication successful (%s)", "MPIN+TOTP" if otp_value else "MPIN")
                return
            except Exception as exc:  # pragma: no cover
                logger.warning("Direct MPIN method failed (%s); attempting injection fallback", exc)
        # Injection fallback: treat MPIN as password in generateSession
        try:
            # Save original secret for completeness but not used
            orig = self.client_secret
            self.client_secret = self.mpin
            self._login_with_password(otp_value)
            logger.info("AngelOne authentication successful (MPIN-injection%s)", "+TOTP" if otp_value else "")
        finally:
            self.client_secret = orig  # type: ignore
        return
        # PIN fallback
        if self.pin:
            try:
                self._login_with_password(otp_value if otp_value else self.pin)
                logger.info("AngelOne authentication successful (PIN path)")
                return
            except AuthenticationError as exc:
                logger.warning("PIN authentication failed: %s", exc)
        raise AuthenticationError("No viable authentication method (MPIN preferred; provide ANGELONE_MPIN or fallback credentials)")

    def shutdown(self) -> None:  # pragma: no cover
        self._authenticated = False
        self._connection = None
        self._access_token = None
        self._refresh_token = None
        self._token_expiry = None

    # --- Symbols --------------------------------------------------------------
    def get_symbols(self) -> List[str]:
        if not self._symbol_token_map:
            if self.instruments_file and os.path.exists(self.instruments_file):
                try:
                    self._load_instruments(self.instruments_file)
                except Exception as exc:  # pragma: no cover
                    logger.warning("Instrument load error: %s", exc)
            else:
                self._maybe_download_instruments_json()
        self._maybe_reload_instruments()
        return list(self._symbol_token_map.keys())

    def resolve_symbol(self, symbol: str) -> str | None:
        sym = symbol.upper()
        tok = self._symbol_token_map.get(sym)
        if tok:
            return tok
        if not self._symbol_token_map:
            if self.instruments_file and os.path.exists(self.instruments_file):
                try:
                    self._load_instruments(self.instruments_file)
                    return self._symbol_token_map.get(sym)
                except Exception as exc:  # pragma: no cover
                    logger.warning("Lazy instrument load failed: %s", exc)
            else:
                self._maybe_download_instruments_json()
                return self._symbol_token_map.get(sym)
        return None

    # --- Market Data ---------------------------------------------------------
    @_retry()
    def fetch_candles(self, symbol: str, interval: str, limit: int) -> List[Candle]:
        resolved = self._interval_map.get(interval)
        if not resolved:
            logger.warning("Unsupported interval '%s'", interval)
            return []
        limit = max(1, min(limit, 1000))
        token = self.resolve_symbol(symbol) or symbol
        if self.simulation or not self._smartapi_available:
            return []
        self._ensure_session()
        if not self._connection:
            return []
        now = datetime.now(timezone.utc)
        # Cooldown handling after previous rate-limit
        if self._rate_limit_cooldown_until and now < self._rate_limit_cooldown_until:
            logger.debug("Historical fetch skipped (cooldown %.2fs remaining)", (self._rate_limit_cooldown_until - now).total_seconds())
            # Try cached data if present
            key = (symbol.upper(), interval)
            cached = self._hist_cache.get(key)
            if cached and (now - cached[0]).total_seconds() < 60:
                return cached[1][-limit:]
            return []
        # Global per-minute budget (prevent needless server rate-limit)
        max_calls_per_min = int(os.getenv("ANGELONE_MAX_HIST_CALLS_PER_MIN", "30"))
        if max_calls_per_min > 0:
            with self._hist_rate_lock:
                # Drop entries older than 60s
                while self._hist_call_times and (now - self._hist_call_times[0]).total_seconds() > 60:
                    self._hist_call_times.popleft()
                if len(self._hist_call_times) >= max_calls_per_min:
                    reset_in = 60 - (now - self._hist_call_times[0]).total_seconds()
                    logger.debug(
                        "Historical fetch suppressed (budget) symbol=%s interval=%s remaining_calls=0 reset_in=%.1fs", 
                        symbol, interval, reset_in
                    )
                    # Use cache if fresh
                    key = (symbol.upper(), interval)
                    cached = self._hist_cache.get(key)
                    if cached and (now - cached[0]).total_seconds() < 60:
                        return cached[1][-limit:]
                    # Optional: set a soft cooldown to avoid tight loops until reset
                    self._rate_limit_cooldown_until = now + timedelta(seconds=min(reset_in, 5))
                    return []
        # Minute bucket cache (avoids multiple requests inside same minute per symbol+interval)
        key = (symbol.upper(), interval)
        minute_bucket = now.replace(second=0, microsecond=0)
        cached = self._hist_cache.get(key)
        if cached and cached[0] == minute_bucket:
            return cached[1][-limit:]
        # Enforce minimal spacing between API calls
        min_gap_ms = int(os.getenv("ANGELONE_HIST_MIN_INTERVAL_MS", "400"))
        if self._last_hist_call:
            elapsed_ms = (now - self._last_hist_call).total_seconds() * 1000
            if elapsed_ms < min_gap_ms:
                sleep_s = (min_gap_ms - elapsed_ms) / 1000.0
                # Small jitter to desynchronize burst patterns
                sleep_s += random.uniform(0, 0.05)
                time.sleep(sleep_s)
        try:
            end = datetime.now(timezone.utc)
            # Basic heuristic for start time
            start = end - timedelta(minutes=limit * (int(interval[:-1]) if interval[:-1].isdigit() else 5))
            # SmartApi expects a single dict param: {exchange, symboltoken, interval, fromdate, todate}
            exchange = os.getenv("ANGELONE_EXCHANGE", "NSE")
            params = {
                "exchange": exchange,
                "symboltoken": token,
                "interval": resolved,
                "fromdate": start.strftime("%Y-%m-%d %H:%M"),
                "todate": end.strftime("%Y-%m-%d %H:%M"),
            }
            get_candles = getattr(self._connection, "getCandleData", None)
            if not callable(get_candles):
                logger.warning("getCandleData method missing on SmartApi connection")
                return []
            raw = self._api_call(get_candles, params)  # type: ignore[attr-defined]
            self._last_hist_call = datetime.now(timezone.utc)
            # Record budget usage
            with self._hist_rate_lock:
                self._hist_call_times.append(self._last_hist_call)
            # Handle structured error (e.g., AB1004) without triggering retries
            if isinstance(raw, dict) and raw.get("status") is False:
                err_code = raw.get("errorcode") or "?"
                err_msg = raw.get("message") or "unknown"
                if err_code == "AB1004":
                    cooldown = float(os.getenv("ANGELONE_AB1004_COOLDOWN_SEC", "5"))
                    self._rate_limit_cooldown_until = datetime.now(timezone.utc) + timedelta(seconds=cooldown)
                    logger.warning(
                        "Historical service transient error AB1004; cooldown %.1fs (symbol=%s interval=%s msg=%s)",
                        cooldown, symbol, interval, err_msg,
                    )
                    self._hist_cache[key] = (minute_bucket, [])
                    return []
                logger.warning(
                    "Historical fetch failed (errorcode=%s symbol=%s interval=%s msg=%s)",
                    err_code, symbol, interval, err_msg,
                )
                self._hist_cache[key] = (minute_bucket, [])
                return []
            data = raw.get("data") if isinstance(raw, dict) and isinstance(raw.get("data"), list) else []  # type: ignore
            candles: List[Candle] = []
            for r in data[-limit:]:
                try:
                    ts_raw = r[0]
                    if isinstance(ts_raw, (int, float)):
                        ts = datetime.fromtimestamp(ts_raw, tz=timezone.utc)
                    else:
                        try:
                            ts = datetime.strptime(ts_raw, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                        except Exception:
                            ts = datetime.fromisoformat(ts_raw).astimezone(timezone.utc)
                    o, h, l, c, v = float(r[1]), float(r[2]), float(r[3]), float(r[4]), int(r[5])
                    candles.append(Candle(timestamp=ts, open=o, high=h, low=l, close=c, volume=v))
                except Exception as parse_exc:  # pragma: no cover
                    logger.debug("Malformed candle row skipped %s: %s", r, parse_exc)
            candles.sort(key=lambda c: c.timestamp)
            # Update cache
            self._hist_cache[key] = (minute_bucket, candles)
            return candles
        except RateLimitError:  # type: ignore
            # Set cooldown; escalate if repeated quickly
            base_cd = float(os.getenv("ANGELONE_RATE_LIMIT_COOLDOWN_SEC", "3"))
            # If already had a recent cooldown end within last 30s, increase
            if self._rate_limit_cooldown_until and (now - (self._rate_limit_cooldown_until - timedelta(seconds=base_cd))) < timedelta(seconds=30):
                base_cd = min(base_cd * 2, 30.0)
            self._rate_limit_cooldown_until = datetime.now(timezone.utc) + timedelta(seconds=base_cd)
            logger.warning("Applied rate-limit cooldown %.1fs", base_cd)
            # Return cached if available
            cached = self._hist_cache.get(key)
            if cached:
                return cached[1][-limit:]
            return []
        except Exception as exc:  # pragma: no cover
            if self.simulation:
                logger.warning("fetch_candles error (sim fallback) %s: %s", symbol, exc)
                return []
            raise

    # --- Orders ---------------------------------------------------------------
    @_retry()
    def place_order(self, order_request: OrderRequest, simulate: bool = True) -> dict:
        order_request.validate_basic()
        if simulate or self.simulation:
            resp = {
                "order_id": str(uuid.uuid4()),
                "symbol": order_request.symbol,
                "side": order_request.side,
                "quantity": order_request.quantity,
                "order_type": order_request.order_type,
                "product": getattr(order_request, "product", "CNC"),
                "status": "FILLED",
                "simulate": True,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "broker": self.name(),
            }
            logger.info("Simulated order: %s", resp)
            return resp
        if order_request.order_type != "market":
            raise NotImplementedError("Only MARKET orders supported in live mode (yet)")
        self._ensure_session()
        if not self._connection:
            raise OrderPlacementError("No active connection")
        try:
            payload = {
                "symbol": self.resolve_symbol(order_request.symbol) or order_request.symbol,
                "side": order_request.side.upper(),
                "qty": order_request.quantity,
                "type": "MARKET",
                "productType": getattr(order_request, "product", "CNC"),
            }
            raw = self._api_call(getattr(self._connection, "placeOrder"), payload)  # type: ignore[attr-defined]
            order_id = None
            status = "PENDING"
            if isinstance(raw, dict):  # type: ignore
                order_id = raw.get("order_id") or raw.get("data", {}).get("orderid")
                status = raw.get("status") or status
            if not order_id:
                raise OrderPlacementError(f"No order id in response: {raw!r}")
            resp = {
                "order_id": order_id,
                "symbol": order_request.symbol,
                "side": order_request.side,
                "quantity": order_request.quantity,
                "order_type": order_request.order_type,
                "product": getattr(order_request, "product", "CNC"),
                "status": status,
                "simulate": False,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "broker": self.name(),
            }
            logger.info("Live order placed: %s", {k: resp[k] for k in ('order_id','symbol','side','quantity','status')})
            return resp
        except OrderPlacementError:
            raise
        except Exception as exc:  # pragma: no cover
            raise OrderPlacementError(f"Order placement failed: {exc}") from exc

    # --- Position Management (optional) -------------------------------------
    def square_off(self, position: Position, simulate: bool = True) -> dict:
        """Close an open position via opposite market order.

        Parameters
        ----------
        position : Position
            Position to close.
        simulate : bool
            If True, use simulation path even if broker live.
        """
        side = 'sell' if position.side == 'buy' else 'buy'
        req = OrderRequest(symbol=position.symbol, side=side, quantity=position.quantity, order_type='market', product='MIS' if not simulate else 'CNC', role='exit')
        return self.place_order(req, simulate=simulate or self.simulation)

    # --- Market State --------------------------------------------------------
    def is_market_open(self) -> bool:
        # Simplistic India market hours (Mon-Fri 09:15-15:30 local)
        try:
            from zoneinfo import ZoneInfo  # Python 3.9+
            now_local = datetime.now(ZoneInfo("Asia/Kolkata"))
        except Exception:  # pragma: no cover
            now_local = datetime.utcnow()
        if now_local.weekday() > 4:
            return False
        start = now_local.replace(hour=9, minute=15, second=0, microsecond=0)
        end = now_local.replace(hour=15, minute=30, second=0, microsecond=0)
        return start <= now_local <= end

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _ensure_session(self) -> None:
        if self.simulation:
            return
        if not self._authenticated:
            self.authenticate()
        if self._token_expiry and datetime.now(timezone.utc) > self._token_expiry - timedelta(minutes=5):
            self._refresh_session()

    def _refresh_session(self) -> None:
        if not self._connection or not self._smartapi_available:
            return
        try:
            session = self._connection.generateSession(self.client_id, self.client_secret)  # type: ignore[attr-defined]
            self._set_tokens_from_response(session)
            # Extend expiry (refresh grants ~1 day); keep conservative 23h
            self._token_expiry = datetime.now(timezone.utc) + timedelta(hours=23)
            logger.info("AngelOne token refreshed")
        except Exception as exc:  # pragma: no cover
            logger.warning("Token refresh failed: %s", exc)
    # --- Auth helpers -------------------------------------------------
    def _set_tokens_from_response(self, resp: dict) -> None:
        """Normalize SmartApi session response variants.

        Observed shapes:
        1) {"access_token": "...", "refresh_token": "..."}
        2) {"data": {"jwtToken": "...", "refreshToken": "..."}, "status": True}
        3) {"data": {"access_token": "...", "refresh_token": "..."}}
        4) Nested keys with camelCase (accessToken / refreshToken)
        """
        if not isinstance(resp, dict):  # pragma: no cover
            raise AuthenticationError("Session response not a dict")

        data = resp.get("data") if isinstance(resp.get("data"), dict) else {}

        def _pick(d: dict, *names: str) -> Optional[str]:
            for n in names:
                val = d.get(n)
                if val:
                    return val
            return None

        access = _pick(resp, "access_token", "accessToken") or _pick(data, "access_token", "accessToken", "jwtToken", "token")
        refresh = _pick(resp, "refresh_token", "refreshToken") or _pick(data, "refresh_token", "refreshToken", "REFRESH-TOKEN")

        # Some SDK versions return status False + errorcode on failure
        if not access:
            status_flag = resp.get("status")
            if status_flag is False:
                err = resp.get("errorcode") or resp.get("message") or "unknown"
                raise AuthenticationError(f"Auth rejected ({err})")
            # Log keys for diagnostics
            logger.debug("Auth response keys (top=%s data=%s)", list(resp.keys()), list(data.keys()) if data else [])
            raise AuthenticationError("No access_token in response")

        self._access_token = access
        self._refresh_token = refresh
        # Heuristic expiry: if direct jwtToken used treat as 50m (legacy), else leave existing
        self._token_expiry = datetime.now(timezone.utc) + timedelta(minutes=50)
        self._authenticated = True

    def _login_with_password(self, otp_value: Optional[str]) -> None:
        if not self._connection:
            raise AuthenticationError("No connection")
        try:
            # Attempt 3-arg first; fallback to 2-arg
            session = None
            try:
                session = self._connection.generateSession(self.client_id, self.client_secret, otp_value or "")  # type: ignore[attr-defined]
            except TypeError:
                session = self._connection.generateSession(self.client_id, self.client_secret)  # type: ignore[attr-defined]
            if isinstance(session, dict) and session.get("status") is False and session.get("errorcode") == "AB7001":
                raise AuthenticationError("AB7001 password deprecated")
            self._set_tokens_from_response(session)
        except AuthenticationError:
            raise
        except Exception as exc:
            msg = str(exc)
            if "AB7001" in msg:
                raise AuthenticationError("AB7001 password deprecated")
            if "otp" in msg.lower() or "time" in msg.lower():
                logger.warning("OTP/time related auth issue; check system clock & TOTP secret")
            raise AuthenticationError(f"Password auth failed: {exc}")

    def _login_with_mpin(self, otp_value: Optional[str]) -> None:
        if not self._connection:
            raise AuthenticationError("No connection")
        funcs = [
            getattr(self._connection, n, None) for n in (
                "generateSessionByMpin", "loginWithMpin", "generateTokenByMPIN"
            )
        ]
        login_func = next((f for f in funcs if callable(f)), None)
        if not login_func:
            raise AuthenticationError("MPIN method not found in SDK")
        try:
            session = login_func(self.client_id, self.mpin, otp_value or "")  # type: ignore
            self._set_tokens_from_response(session)
        except AuthenticationError:
            raise
        except Exception as exc:
            msg = str(exc)
            if "otp" in msg.lower() or "time" in msg.lower():
                logger.warning("OTP/time related auth issue; check system clock & TOTP secret")
            raise AuthenticationError(f"MPIN auth failed: {exc}")

    def _load_instruments(self, path: str) -> None:
        with open(path, newline="") as fh:
            reader = csv.reader(fh)
            header = next(reader, None)
            if not header:
                raise ValueError("Empty instruments file")
            lh = [h.lower() for h in header]
            sym_idx = tok_idx = None
            for i, col in enumerate(lh):
                if col == "symbol":
                    sym_idx = i
                elif col in {"token", "instrumenttoken", "instrument_token"}:
                    tok_idx = i
            if sym_idx is None or tok_idx is None:
                raise ValueError("Instrument file missing symbol/token columns")
            loaded = 0
            for row in reader:
                if len(row) <= max(sym_idx, tok_idx):
                    continue
                sym = row[sym_idx].strip().upper()
                tok = row[tok_idx].strip()
                if sym and tok:
                    self._symbol_token_map[sym] = tok
                    loaded += 1
        self._instrument_last_load = datetime.now(timezone.utc)
        logger.info("Loaded %d instruments (total=%d)", loaded, len(self._symbol_token_map))

    def _maybe_reload_instruments(self) -> None:
        if not self.instruments_file or not self._instrument_last_load:
            return
        if datetime.now(timezone.utc) - self._instrument_last_load > self._instrument_ttl:
            try:
                self._load_instruments(self.instruments_file)
            except Exception as exc:  # pragma: no cover
                logger.warning("Instrument TTL reload failed: %s", exc)

    # ------------------------------------------------------------------
    # JSON instrument download fallback
    # ------------------------------------------------------------------
    def _maybe_download_instruments_json(self) -> None:
        """Download instruments JSON if CSV absent and not already attempted.

        Mapping rules:
        * SYMBOL (as-is, uppercased) -> token
        * If symbol ends with -EQ, also map root (before -EQ) if not conflicting
        * If name present and distinct, map NAME -> token

        The endpoint provides a daily snapshot; last_price fields are stale.
        This method is idempotent for a single run (guarded by a flag).
        """
        if self._json_download_attempted:
            return
        self._json_download_attempted = True
        if not self.instruments_url:
            return
        if requests is None:  # pragma: no cover
            logger.warning("requests not installed; cannot download instruments JSON")
            return
        try:
            resp = requests.get(self.instruments_url, timeout=15)  # type: ignore[arg-type]
            resp.raise_for_status()
            text = resp.text.strip()
            if text.startswith("["):
                data = resp.json()
            else:
                # Fallback: try to treat as gzip or JSON string
                content = resp.content
                try:
                    # Some docs mention gzip; attempt transparently
                    import gzip  # local import to avoid overhead
                    with gzip.GzipFile(fileobj=BytesIO(content)) as gz:  # type: ignore
                        data = json.loads(gz.read().decode("utf-8"))
                except Exception:
                    data = json.loads(content.decode("utf-8"))
            loaded = 0
            for item in data:
                try:
                    token = item.get("token")
                    symbol = item.get("symbol")
                    name = item.get("name")
                    if not token or not symbol:
                        continue
                    sym_up = symbol.strip().upper()
                    self._symbol_token_map[sym_up] = token
                    if sym_up.endswith("-EQ"):
                        root = sym_up[:-3]
                        self._symbol_token_map.setdefault(root, token)
                    if name:
                        nm = name.strip().upper()
                        if nm and nm not in self._symbol_token_map:
                            self._symbol_token_map[nm] = token
                    loaded += 1
                except Exception as parse_exc:  # pragma: no cover
                    logger.debug("Skipping malformed instrument row: %s", parse_exc)
            if loaded:
                self._instrument_last_load = datetime.now(timezone.utc)
                logger.info(
                    "Downloaded instruments JSON: loaded=%d map_size=%d", loaded, len(self._symbol_token_map)
                )
        except Exception as exc:  # pragma: no cover
            logger.warning("Instrument JSON download failed: %s", exc)

    @_retry()
    def _api_call(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        try:
            return func(*args, **kwargs)
        except Exception as exc:  # pragma: no cover
            msg = str(exc)
            if "Access denied" in msg and "exceeding access rate" in msg:
                logger.warning("Rate limit exceeded response received: %s", msg)
                raise RateLimitError("Rate limit exceeded") from exc
            raise

    def _maybe_warn_live(self) -> None:  # pragma: no cover - orchestrator handles banner; helper available
        if not self.simulation:
            logger.warning("*** LIVE MODE (AngelOneBroker) *** Ensure risk controls are active.")

    def _reset_instrument_cache(self) -> None:  # pragma: no cover - test helper
        self._symbol_token_map.clear()
        self._instrument_last_load = None

__all__ = [
    "AngelOneBroker",
    "AuthenticationError",
    "RateLimitError",
    "OrderPlacementError",
]
