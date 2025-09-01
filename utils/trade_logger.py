"""Trade logging utility.

Appends executed (or simulated) trades to `trades.csv` in an append-only
fashion. Creates the file with a header if it does not yet exist.

Schema (columns):
    timestamp, broker, strategy, symbol, side, quantity, price, simulate, signal_context

`signal_context` is a JSON string capturing lightweight contextual data for
debugging or analytics (e.g., last close, indicators snapshot).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import csv
import json
from typing import Any, Dict
from datetime import datetime, timezone
import threading


CSV_HEADERS = [
    "timestamp",
    "broker",
    "strategy",
    "symbol",
    "side",
    "quantity",
    "price",
    "product",
    "simulate",
    "signal_context",
]


@dataclass
class TradeLogger:
    """Append-only CSV trade logger.

    Not optimized for very high frequency usage (suitable for current MVP).
    Thread-safe via a simple lock.
    """

    path: str = "trades.csv"

    def __post_init__(self) -> None:
        self._file_path = Path(self.path)
        self._lock = threading.Lock()
        if not self._file_path.exists():
            with self._file_path.open("w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(CSV_HEADERS)

    def log(self, order: Dict[str, Any], extra_fields: Dict[str, Any] | None = None) -> None:
        """Append a trade row.

        Parameters
        ----------
        order : dict
            Order acknowledgement dictionary (simulated or real) expected to
            include symbol, side, quantity, simulate, and optionally price.
        extra_fields : dict | None
            Additional metadata (e.g., strategy name, indicators) merged into
            the final row context.
        """
        row_ctx = dict(extra_fields or {})
        price = order.get("filled_price") or order.get("price") or "NA"
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "broker": order.get("broker", "unknown"),
            "strategy": row_ctx.get("strategy", "unknown"),
            "symbol": order.get("symbol"),
            "side": order.get("side"),
            "quantity": order.get("quantity"),
            "price": price,
            "product": order.get("product", row_ctx.get("product", "CNC")),
            "simulate": order.get("simulate", True),
            "signal_context": json.dumps(row_ctx.get("signal_context", {}), separators=(",", ":")),
        }
        with self._lock:
            with self._file_path.open("a", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=CSV_HEADERS)
                writer.writerow(record)


__all__ = ["TradeLogger"]
