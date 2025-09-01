"""Angel One broker implementation (initial partial integration).

Implements guarded SmartApi integration for authentication, instrument
resolution, and historical candle retrieval. Falls back gracefully to
stub behavior when SmartApi is unavailable (e.g., dependency not
installed) or credentials are missing while in simulation mode.

Key Features Implemented
------------------------
 - Guarded import of SmartApi client (optional dependency)
 - Authentication using credentials (fallback to simulation bypass)
 - Instrument token mapping loaded from a local CSV dump (optional)
 - Interval mapping from generic timeframe (``5m``) to Angel One accepted values
 - Historical candle fetch with retry (exponential backoff)
 - Robust logging & exception handling; non-fatal in simulation mode

Limitations / TODO
------------------
 - Real order placement still simulated
 - Auto-refresh / session renewal not yet implemented
 - Instrument dump auto-download not implemented (expects local file)
 - Corporate actions / adjusted candles not handled
"""
from __future__ import annotations

import logging
import os
import csv
import time
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Tuple, Callable, Any
import uuid

from core.broker_interface import Broker
from core.types import Candle, OrderRequest

logger = logging.getLogger(__name__)

try:  # Guarded import; SmartApi may not be installed in all environments
    from SmartApi import SmartConnect  # type: ignore
except Exception:  # pragma: no cover - best effort optional dep
    SmartConnect = None  # type: ignore


def _retry(
    attempts: int = 3,
    base_delay: float = 1.0,
    exc_types: Tuple[type, ...] = (Exception,),
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Simple retry decorator with exponential backoff.

    Logs warnings on intermediate failures; final exception is re-raised.
    """

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            delay = base_delay
            for attempt in range(1, attempts + 1):
                try:
                    return fn(*args, **kwargs)
                except exc_types as e:  # pragma: no cover - timing dependent
                    if attempt == attempts:
                        logger.error("%s failed after %d attempts: %s", fn.__name__, attempts, e)
                        raise
                    logger.warning(
                        "%s failed (attempt %d/%d): %s -- retrying in %.1fs",
                        fn.__name__, attempt, attempts, e, delay,
                    )
                    time.sleep(delay)
                    delay *= 2
        return wrapper

    return decorator


class AngelOneBroker(Broker):
    """Skeleton Angel One broker adapter.

    Parameters
    ----------
    api_key : str | None
        Placeholder for API key.
    client_id : str | None
        Placeholder for client id.
    client_secret : str | None
        Placeholder for client secret.
    pin : str | None
        Placeholder for PIN / TOTP (future secure handling required).
    simulation : bool
        Whether to operate in simulation mode; live mode will require strict
        credential validation and safety banners.
    """

    def __init__(
        self,
        api_key: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        pin: str | None = None,
        simulation: bool = True,
        instruments_file: str | None = None,
    ) -> None:
        # Allow credentials passed explicitly OR fallback to environment variables later
        self.api_key = api_key
        self.client_id = client_id
        self.client_secret = client_secret
        self.pin = pin
        self.simulation = simulation
        self.instruments_file = instruments_file or os.getenv("ANGELONE_INSTRUMENTS_FILE")
        self._authenticated = False
        self._connection: Optional[SmartConnect] = None  # type: ignore
        self._access_token: Optional[str] = None
        self._symbol_token_map: Dict[str, str] = {}
        self._interval_map: Dict[str, str] = {
            # Generic -> Angel One expectation
            "1m": "ONE_MINUTE",
            "3m": "THREE_MINUTE",
            "5m": "FIVE_MINUTE",
            "10m": "TEN_MINUTE",
            "15m": "FIFTEEN_MINUTE",
            "30m": "THIRTY_MINUTE",
            "1h": "ONE_HOUR",
            "1d": "ONE_DAY",
        }
        # Eager load instruments if file available (non-fatal)
        if self.instruments_file:
            try:
                self._load_instruments(self.instruments_file)
            except Exception as e:  # pragma: no cover - file system dependent
                logger.warning("Failed to load instruments file '%s': %s", self.instruments_file, e)

    # --- Identity & Lifecycle -------------------------------------------------
    def name(self) -> str:  # pragma: no cover - trivial
        return "angelone"

    def authenticate(self) -> None:
        """Authenticate against SmartApi (no-op in simulation without deps).

        Pulls missing credentials from environment if not provided. In
        simulation mode, authentication is optional; a warning is logged if
        credentials are absent. In live mode, absence of any credential raises.
        """
        if self._authenticated:
            return
        # Backfill credentials from environment if not explicitly provided
        self.api_key = self.api_key or os.getenv("ANGELONE_API_KEY")
        self.client_id = self.client_id or os.getenv("ANGELONE_CLIENT_ID")
        self.client_secret = self.client_secret or os.getenv("ANGELONE_CLIENT_SECRET")
        self.pin = self.pin or os.getenv("ANGELONE_PIN")

        missing = [
            k for k, v in {
                "api_key": self.api_key,
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "pin": self.pin,
            }.items() if not v
        ]
        if missing:
            if self.simulation:
                logger.info(
                    "Simulation mode: skipping authentication; missing credentials: %s", ", ".join(missing)
                )
                self._authenticated = True
                return
            raise RuntimeError(f"Missing credentials for live mode: {', '.join(missing)}")

        if SmartConnect is None:
            if self.simulation:
                logger.warning("SmartApi library not installed; proceeding in simulation mode.")
                self._authenticated = True
                return
            raise RuntimeError("SmartApi dependency missing for live Angel One operation")

        try:
            self._connection = SmartConnect(api_key=self.api_key)  # type: ignore
            # Pseudo flow: generate session (actual API may differ)
            session = self._connection.generateSession(self.client_id, self.client_secret)  # type: ignore[attr-defined]
            self._access_token = session.get("access_token")  # type: ignore
            if not self._access_token:
                raise RuntimeError("No access_token in authentication response")
            logger.info("Angel One authentication successful (masked)")
        except Exception as exc:  # pragma: no cover - network interaction
            if self.simulation:
                logger.warning("Authentication failed; staying in simulation mode: %s", exc)
                self._authenticated = True
                return
            raise
        self._authenticated = True

    def shutdown(self) -> None:  # pragma: no cover - trivial placeholder
        self._authenticated = False

    # --- Symbols --------------------------------------------------------------
    def get_symbols(self) -> List[str]:
        """Return available symbols (keys of instrument map)."""
        if not self._symbol_token_map:
            # Attempt lazy load if file path becomes available later
            if self.instruments_file and os.path.exists(self.instruments_file):
                try:
                    self._load_instruments(self.instruments_file)
                except Exception as e:  # pragma: no cover
                    logger.warning("Instrument load failure: %s", e)
        return list(self._symbol_token_map.keys())

    def resolve_symbol(self, symbol: str) -> str | None:
        """Return instrument token for a trading symbol (lazy-load if needed)."""
        if symbol in self._symbol_token_map:
            return self._symbol_token_map[symbol]
        # Lazy load attempt
        if self.instruments_file and os.path.exists(self.instruments_file):
            try:
                self._load_instruments(self.instruments_file)
            except Exception as e:  # pragma: no cover
                logger.warning("Instrument reload failed: %s", e)
        return self._symbol_token_map.get(symbol)

    # --- Market Data ---------------------------------------------------------
    @_retry()
    def fetch_candles(self, symbol: str, interval: str, limit: int) -> List[Candle]:
        """Fetch historical candles for symbol.

        Uses SmartApi if available; otherwise returns an empty list (simulation
        fallback). Interval is mapped via internal interval map; if mapping is
        missing a warning is logged and an empty list returned.
        """
        mapped = self._interval_map.get(interval)
        if not mapped:
            logger.warning("Unsupported interval '%s' for AngelOne; returning []", interval)
            return []
        token = self.resolve_symbol(symbol) or symbol
        if SmartConnect is None or not self._connection:
            # Without API dependency, cannot fetch real candles
            logger.debug("SmartApi unavailable or unauthenticated; returning [] for %s", symbol)
            return []
        try:
            # Placeholder parameters; actual SmartApi signature may differ
            # Example hypothetical call:
            end = datetime.now(timezone.utc)
            start = end - timedelta(minutes=limit * 5)  # heuristic window
            response = self._connection.getCandleData(  # type: ignore[attr-defined]
                token=token,
                interval=mapped,
                fromdate=start.strftime("%Y-%m-%d %H:%M"),
                todate=end.strftime("%Y-%m-%d %H:%M"),
            )
            candles_raw = response.get("data", []) if isinstance(response, dict) else []  # type: ignore
            candles: List[Candle] = []
            for row in candles_raw[-limit:]:  # slice to limit
                # Expected row format assumption: [timestamp, o, h, l, c, v]
                try:
                    ts, o, h, l, c, v = row
                    dt = datetime.fromtimestamp(ts, tz=timezone.utc) if isinstance(ts, (int, float)) else datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                    candles.append(Candle(
                        timestamp=dt,
                        open=float(o), high=float(h), low=float(l), close=float(c), volume=int(v)
                    ))
                except Exception as parse_exc:  # pragma: no cover - defensive
                    logger.debug("Skipping malformed candle row %s: %s", row, parse_exc)
            candles.sort(key=lambda x: x.timestamp)
            return candles
        except Exception as exc:  # pragma: no cover - network path
            logger.warning("Candle fetch failed for %s: %s", symbol, exc)
            raise

    # --- Orders ---------------------------------------------------------------
    def place_order(self, order_request: OrderRequest, simulate: bool = True) -> dict:
        """Place (or simulate) an order.

        In simulation mode returns an immediate 'FILLED'. Live mode raises
        NotImplementedError until real integration is completed.

        TODO (live mode):
         - Translate OrderRequest to SmartAPI order payload
         - Submit order, handle response, map statuses
         - Implement error pathways & retries
        """
        order_request.validate_basic()
        if simulate or self.simulation:
            resp = {
                "order_id": str(uuid.uuid4()),
                "symbol": order_request.symbol,
                "side": order_request.side,
                "quantity": order_request.quantity,
                "order_type": order_request.order_type,
                "status": "FILLED",
                "simulate": True,
                "broker": self.name(),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            logger.info("Simulated order: %s", resp)
            return resp
        raise NotImplementedError("Live order placement TODO for Angel One broker.")

    # --- Market State --------------------------------------------------------
    def is_market_open(self) -> bool:
        # TODO: implement time / holiday calendar check
        return True

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _load_instruments(self, path: str) -> None:
        """Load instrument token mapping from a CSV file.

        Expected columns (flexible order, header row required): must include
        'symbol' and 'token' (case-insensitive). Extra columns ignored.
        """
        symbol_idx = token_idx = None
        mapping: Dict[str, str] = {}
        with open(path, newline="") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if not header:
                raise ValueError("Empty instruments file")
            lower_header = [h.lower() for h in header]
            for i, col in enumerate(lower_header):
                if col == "symbol":
                    symbol_idx = i
                elif col in {"token", "instrumenttoken", "instrument_token"}:
                    token_idx = i
            if symbol_idx is None or token_idx is None:
                raise ValueError("Instruments file missing required symbol/token columns")
            for row in reader:
                if len(row) <= max(symbol_idx, token_idx):  # type: ignore[arg-type]
                    continue
                sym = row[symbol_idx].strip().upper()
                tok = row[token_idx].strip()
                if sym and tok:
                    mapping[sym] = tok
        if mapping:
            self._symbol_token_map.update(mapping)
            logger.info("Loaded %d instruments (total %d)", len(mapping), len(self._symbol_token_map))
        else:
            logger.warning("No instruments loaded from %s", path)


__all__ = ["AngelOneBroker"]
