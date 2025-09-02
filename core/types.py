"""Canonical domain data types for TinkerTrade.

These dataclasses define the normalized shapes passed between brokers,
strategies, and higher-level orchestration layers. All broker adapters
MUST convert raw API payloads into these objects before exposing them
to strategies.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal


@dataclass(slots=True)
class Candle:
    """Normalized OHLCV bar.

    Attributes
    ----------
    timestamp : datetime
        Time of the bar. SHOULD be timezone-aware (UTC or configured
        trading timezone). Brokers returning naive timestamps must be
        localized / made aware before constructing instances.
    open, high, low, close : float
        Standard OHLC prices.
    volume : float | int
        Executed volume during the interval. Use 0 if unavailable.
    """

    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float | int

    def to_dict(self) -> dict:
        """Return a serializable dictionary representation."""
        return {
            "timestamp": self.timestamp.isoformat(),
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
        }


SideLiteral = Literal["buy", "sell"]
OrderTypeLiteral = Literal["market", "limit"]  # future extension


@dataclass(slots=True)
class OrderRequest:
    """User-intent / strategy-intent order request.

    Attributes
    ----------
    symbol : str
        Canonical trading symbol (strategy layer). Broker adapters map this
        to any internal instrument/token identifiers as needed.
    side : Literal['buy','sell']
        Order direction.
    quantity : int
        Whole unit quantity (shares/contracts). Assumed positive integer.
    order_type : Literal['market','limit']
        Order execution style. Only 'market' guaranteed for early MVP.
    price : float | None
        Optional limit price (required for 'limit' orders; ignored otherwise).
    time_in_force : str | None
        Placeholder for future TIF support (e.g., GFD, IOC).
    """

    symbol: str
    side: SideLiteral
    quantity: int
    order_type: OrderTypeLiteral = "market"
    price: float | None = None
    time_in_force: str | None = None
    # Product type (broker-specific notion of delivery vs intraday). For
    # Angel One this maps to CNC (delivery) or MIS (intraday). Defaulting to
    # CNC is the safest (no auto-squareoff risk). Other brokers may ignore.
    product: str = "CNC"
    # role designates intent (entry vs exit) for logging/analytics; brokers ignore.
    role: str = "entry"

    def validate_basic(self) -> None:
        """Perform simple sanity checks; raise ValueError on failure."""
        if self.quantity <= 0:
            raise ValueError(f"quantity must be > 0 (got {self.quantity})")
        if self.order_type == "limit" and self.price is None:
            raise ValueError("limit order requires price")

    def to_dict(self) -> dict:
        """Return dictionary form suitable for logging or serialization."""
        return {
            "symbol": self.symbol,
            "side": self.side,
            "quantity": self.quantity,
            "order_type": self.order_type,
            "price": self.price,
            "time_in_force": self.time_in_force,
            "product": self.product,
            "role": self.role,
        }


__all__ = [
    "Candle",
    "OrderRequest",
    "SideLiteral",
    "OrderTypeLiteral",
]
