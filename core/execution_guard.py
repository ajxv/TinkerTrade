"""Execution guard to suppress repeated identical signals.

Prevents placing the same signal (buy/sell) for a symbol within a recent
sliding window of bar timestamps. This avoids churning orders when strategies
emit unchanged signals across consecutive bars.

Environment Variable
--------------------
``EXECUTION_GUARD_WINDOW`` (int, default 3) controls how many recent bar
timestamps are retained per (symbol, signal) pair. If a new bar timestamp is
already present in the stored set for that pair, the signal is blocked.

API
---
 - ``allow(signal, symbol, bar_timestamp) -> bool``
 - ``record(signal, symbol, bar_timestamp)``

Typical Usage
-------------
if guard.allow(sig, sym, bar_ts):
    place_order(...)
    guard.record(sig, sym, bar_ts)

Implementation Notes
--------------------
Per (symbol, signal) we retain an ordered list of recent timestamps.
Insertion prunes the list to configured window length.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime
from typing import Deque, Dict, Tuple
import os


class ExecutionGuard:
    """Duplicate signal suppression manager."""

    def __init__(self, window: int | None = None) -> None:
        if window is None:
            env = os.getenv("EXECUTION_GUARD_WINDOW")
            try:
                window = int(env) if env else 3
            except ValueError:
                window = 3
        self.window = max(1, window)
        self._store: Dict[Tuple[str, str], Deque[datetime]] = {}

    def allow(self, signal: str, symbol: str, bar_timestamp: datetime) -> bool:
        """Return True if signal should be acted upon.

        Blocks if the (symbol, signal) has already been recorded for the same
        bar timestamp (idempotency) or if the same signal occurred in each of
        the previous ``window`` bars (i.e., no new information).
        """
        if signal not in {"buy", "sell"}:
            return False  # only meaningful for actionable signals
        key = (symbol, signal)
        dq = self._store.get(key)
        if not dq:
            return True
        # Duplicate exact bar timestamp -> block
        if bar_timestamp in dq:
            return False
        # If we already have window bars recorded, block (only allow after rotation)
        if len(dq) >= self.window:
            return False
        return True

    def record(self, signal: str, symbol: str, bar_timestamp: datetime) -> None:
        if signal not in {"buy", "sell"}:
            return
        key = (symbol, signal)
        dq = self._store.setdefault(key, deque())
        if bar_timestamp in dq:
            return
        dq.append(bar_timestamp)
        # Trim left if exceeded window
        while len(dq) > self.window:
            dq.popleft()


__all__ = ["ExecutionGuard"]
