"""Position & PositionManager abstractions.

Lightweight in‑memory tracking of open positions for entry/exit logic.
Keeps plug‑and‑play design: no broker specifics, purely generic fields.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, Optional, Any


@dataclass(slots=True)
class Position:
    symbol: str
    side: str  # 'buy' (long) or 'sell' (short entry)
    quantity: int
    entry_price: float | None
    stop_price: float | None = None
    target_price: float | None = None
    opened_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: Dict[str, Any] = field(default_factory=dict)
    closed: bool = False
    closed_at: datetime | None = None
    exit_price: float | None = None
    exit_reason: str | None = None

    def unrealized_pnl(self, last_price: float | None) -> float | None:
        if last_price is None:
            return None
        if self.entry_price is None:
            return None
        direction = 1 if self.side == 'buy' else -1
        return (last_price - self.entry_price) * self.quantity * direction

    def realized_pnl(self) -> float | None:
        if self.exit_price is None:
            return None
        if self.entry_price is None:
            return None
        direction = 1 if self.side == 'buy' else -1
        return (self.exit_price - self.entry_price) * self.quantity * direction


class PositionManager:
    """Simple position registry keyed by symbol.

    One open position per symbol; strategies presently assumed not to pyramid.
    """

    def __init__(self) -> None:
        self._positions: Dict[str, Position] = {}

    # --- CRUD -----------------------------------------------------------------
    def create(self, symbol: str, side: str, quantity: int, entry_price: float | None, stop_price: float | None, target_price: float | None, metadata: Dict[str, Any] | None = None) -> Position:
        pos = Position(symbol=symbol, side=side, quantity=quantity, entry_price=entry_price, stop_price=stop_price, target_price=target_price, metadata=dict(metadata or {}))
        self._positions[symbol] = pos
        return pos

    def get(self, symbol: str) -> Optional[Position]:
        return self._positions.get(symbol)

    def close(self, symbol: str, exit_price: float, reason: str, when: datetime | None = None) -> Optional[Position]:
        pos = self._positions.get(symbol)
        if not pos:
            return None
        pos.closed = True
        pos.closed_at = when or datetime.now(timezone.utc)
        pos.exit_price = exit_price
        pos.exit_reason = reason
        # Remove from registry (single position model)
        self._positions.pop(symbol, None)
        return pos

    def all_open(self) -> Dict[str, Position]:
        return dict(self._positions)

__all__ = ["Position", "PositionManager"]
