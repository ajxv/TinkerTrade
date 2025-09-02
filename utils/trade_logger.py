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
    "role",
    "pnl",
    "stop_hit",
    "target_hit",
    "simulate",
    "signal_context",
    "session_id",
    "strategy_params_hash",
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

    def _ensure_header(self) -> None:
        if not self._file_path.exists():  # already handled in __post_init__
            return
        # Check header columns; if legacy file missing new cols, rewrite header (append-only risk minimal early stage)
        try:
            with self._file_path.open("r", newline="") as f:
                r = csv.reader(f)
                header = next(r, None)
        except Exception:
            header = None
        if header and set(CSV_HEADERS).issubset(header):
            return
        # Rewrite header by creating a temp file then replacing.
        rows: list[list[str]] = []
        if header:
            try:
                with self._file_path.open("r", newline="") as f:
                    rows = list(csv.reader(f))[1:]
            except Exception:
                rows = []
        with self._file_path.open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(CSV_HEADERS)
            for row in rows:
                # Pad legacy rows with blanks for new columns (role,pnl,stop_hit,target_hit)
                while len(row) < len(CSV_HEADERS):
                    row.insert(8, "")  # crude insert near new fields
                w.writerow(row)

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
            "role": order.get("role", row_ctx.get("role", "entry")),
            "pnl": row_ctx.get("pnl", ""),
            "stop_hit": row_ctx.get("stop_hit", ""),
            "target_hit": row_ctx.get("target_hit", ""),
            "simulate": order.get("simulate", True),
            "signal_context": json.dumps(row_ctx.get("signal_context", {}), separators=(",", ":")),
            "session_id": row_ctx.get("session_id", ""),
            "strategy_params_hash": row_ctx.get("strategy_params_hash", ""),
        }
        with self._lock:
            self._ensure_header()
            with self._file_path.open("a", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=CSV_HEADERS)
                writer.writerow(record)

    # Convenience wrappers -------------------------------------------------
    def log_entry(self, order: Dict[str, Any], strategy: str, context: Dict[str, Any] | None = None) -> None:
        ctx = {"strategy": strategy, "role": "ENTRY", "signal_context": context or {}}
        self.log(order, ctx)

    def log_exit(self, order: Dict[str, Any], strategy: str, pnl: float, reason: str, stop_hit: bool, target_hit: bool, context: Dict[str, Any] | None = None) -> None:
        ctx = {
            "strategy": strategy,
            "role": "EXIT",
            "pnl": f"{pnl:.4f}",
            "stop_hit": str(stop_hit),
            "target_hit": str(target_hit),
            "signal_context": context or {},
            "exit_reason": reason,
        }
        self.log(order, ctx)


__all__ = ["TradeLogger"]
