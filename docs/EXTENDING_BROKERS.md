# Extending: Brokers

This guide describes how to implement a new broker adapter while preserving safety, testability, and consistency with TinkerTrade core.

## Goals of a Broker Adapter
1. Normalize external market data into canonical `Candle` objects.
2. Provide order placement abstraction (simulate OR live) via `place_order`.
3. Map human-readable symbols to provider-specific tokens.
4. Enforce simulation safety as default (`simulation=True`).
5. Minimize external SDK imports at module import time (lazy import pattern acceptable).

## Minimal Contract
Your broker class MUST subclass `Broker` (see `core/broker_interface.py`) and implement:
- `name(self) -> str`
- `authenticate(self) -> None`
- `get_symbols(self) -> List[str]`
- `resolve_symbol(self, symbol: str) -> Optional[str]`
- `fetch_candles(self, symbol: str, interval: str, limit: int) -> List[Candle]`
- `place_order(self, order_request: OrderRequest, simulate: bool = True) -> dict`
- `is_market_open(self) -> bool`
- `shutdown(self) -> None`

## Directory & Naming
```
brokers/
  mybroker.py  # exports MyBroker
```
`core/loader.py` expects a class named `<CapCamelName>Broker` (first segment upcased) inside the module.

## Authentication Design
- Keep credential reads localized to `authenticate()` (and optionally re-read env each call for test flexibility).
- Support simulation bypass: if `self.simulation` is True, mark authenticated without external calls.
- Avoid storing raw secrets in attributes longer than necessary (use local variables when possible).
- Log generic success/failure messages; never log secrets or OTP values.

## Symbol Universe Handling
Options:
1. Broker-provided list (API endpoint or SDK method) -> transform -> cache.
2. External static file (CSV/JSON) -> load at init; TTL-based reload if large.
3. Auto-download (e.g., Angel One JSON) fallback when local file absent.

Mapping Guidelines:
- Primary key: SYMBOL uppercased.
- Provide convenience aliases (e.g., strip suffixes like -EQ when non-conflicting).
- Use `setdefault` to avoid overwriting existing, user-intended mappings.

## Candle Fetching
- Limit enforcement: clamp user-provided limit to provider maximums.
- Interval translation: maintain `_interval_map` from generic ("5m") to vendor codes.
- Normalize timezone to UTC inside `Candle.timestamp`.
- Sort candles ascending by timestamp before returning.
- Gracefully handle malformed rows (log at DEBUG, skip row).

## Order Placement
Simulation path (always implement first):
```python
def place_order(self, order_request: OrderRequest, simulate: bool = True) -> dict:
    order_request.validate_basic()
    if simulate or self.simulation:
        return { ... "simulate": True }
    # live path here
```
Live path considerations:
- Restrict to basic market orders initially (explicit `NotImplementedError` for unsupported types).
- Wrap vendor exceptions; raise `OrderPlacementError` for clarity.
- Include product (e.g., CNC/MIS) & timestamp; never store secret tokens in the returned dict.

## Rate Limiting & Retries
- Use a local `_retry` decorator with exponential backoff for transient endpoints (HTTP 5xx, timeouts).
- Fail fast on auth errors (do not keep retrying invalid credentials).

## Testing Your Broker
Create tests under `tests/` using dummy SDK classes:
- Simulate session creation, instrument fetch, and order placement.
- Validate authentication precedence or fallback logic.
- Confirm symbol resolution & mapping rules.
- Use monkeypatch to inject dummy network responses.

## Example Skeleton
```python
from core.broker_interface import Broker
from core.types import Candle, OrderRequest
import logging, os, time
from datetime import datetime, timezone, timedelta
from typing import List, Dict

logger = logging.getLogger(__name__)

class MyBroker(Broker):
    def __init__(self, simulation: bool = True):
        self.simulation = simulation
        self._authenticated = False
        self._symbol_token: Dict[str, str] = {}

    def name(self) -> str: return "mybroker"

    def authenticate(self) -> None:
        if self._authenticated: return
        if self.simulation:
            self._authenticated = True; logger.info("MyBroker auth skipped (simulation)"); return
        # perform live auth here
        self._authenticated = True

    def get_symbols(self) -> List[str]:
        if not self._symbol_token: self._symbol_token = {"RELIANCE": "500325"}
        return list(self._symbol_token.keys())

    def resolve_symbol(self, symbol: str): return self._symbol_token.get(symbol.upper())

    def fetch_candles(self, symbol: str, interval: str, limit: int) -> List[Candle]:
        # simulation: return empty or fabricated list
        return []

    def place_order(self, order_request: OrderRequest, simulate: bool = True) -> dict:
        order_request.validate_basic()
        if simulate or self.simulation:
            return {"order_id": "sim-1", "symbol": order_request.symbol, "side": order_request.side, "quantity": order_request.quantity, "simulate": True}
        raise NotImplementedError

    def is_market_open(self) -> bool: return True

    def shutdown(self) -> None: self._authenticated = False
```

## Common Pitfalls
- Forgetting to guard against missing SDK (import errors when dependency not installed).
- Logging secret credentials or OTP codes.
- Returning unsorted candles.
- Ignoring simulation flag (accidentally placing real orders during tests!).

## Checklist Before Opening PR
- [ ] Simulation path fully working & tested.
- [ ] Live auth path behind explicit `simulation=False` & `--live` usage.
- [ ] No secrets in logs.
- [ ] Unit tests for auth + symbol mapping.
- [ ] Documentation section drafted (NEWBROKER.md or added to docs/brokers/).

---
See `EXTENDING_STRATEGIES.md` for strategy development guidance.
