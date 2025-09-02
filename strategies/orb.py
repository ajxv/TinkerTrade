"""Opening Range Breakout (ORB) strategy.

Implements a single breakout trade per symbol after an initial opening range
is established. Long only by default; optional short breakout.

Key Steps:
1. Accumulate candles until opening range minutes complete.
2. Fix range_high / range_low. Validate range percentage bounds.
3. After range fixed, watch for close price breakout beyond buffered bounds.
4. Emit 'buy' (or 'sell' if allow_short) at first valid breakout. Then hold.

Notes:
- Purely candle-based; no external API calls.
- Position sizing computed for metadata only; framework still uses
  configured ORDER_QUANTITY.
- Trailing stop / exits beyond initial target are TODOs for later versions.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import ceil, floor
from typing import Dict, List, Optional, TypedDict
from datetime import date

from core.strategy_interface import Strategy, SignalLiteral
from core.types import Candle


class _SymbolState(TypedDict, total=False):
    opening_range_complete: bool
    range_high: float
    range_low: float
    range_pct: float
    entered: bool
    active_side: str
    entry_price: float
    stop_price: float
    target_price: float
    done: bool
    invalid_range: bool
    computed_size: int
    risk_per_share: float
    insufficient_size: bool
    session_date: str  # ISO date string of current trading session


@dataclass
class ORBStrategy(Strategy):
    opening_range_minutes: int = 15
    buffer_pct: float = 0.0005  # 0.05%
    min_range_pct: float = 0.001  # 0.10%
    max_range_pct: float = 0.02   # 2%
    risk_per_trade_pct: float = 0.01
    target_r_multiple: float = 1.5
    allow_short: bool = False
    trailing_stop: bool = False  # placeholder
    breakeven_move_r: float = 1.0
    max_trades_per_symbol: int = 1
    capital: float = 100000.0
    round_lot: int = 1

    _state: Dict[str, _SymbolState] = field(default_factory=dict, init=False)

    # --- Strategy interface -------------------------------------------------
    @property
    def name(self) -> str:  # pragma: no cover - trivial
        return "orb"

    @property
    def warmup_period(self) -> int:  # opening range can complete quickly; no extra warmup beyond range
    # No fixed warmup; readiness determined by opening range completion.
        return 0

    # --- Helpers ------------------------------------------------------------
    def _ensure_symbol_state(self, symbol: str) -> _SymbolState:
        st = self._state.get(symbol)
        if st is None:
            st = _SymbolState(opening_range_complete=False, entered=False, done=False, invalid_range=False)
            self._state[symbol] = st
        return st

    def _reset_symbol_state(self, symbol: str, session_date: str) -> _SymbolState:
        st: _SymbolState = _SymbolState(
            opening_range_complete=False,
            entered=False,
            done=False,
            invalid_range=False,
            session_date=session_date,
        )
        self._state[symbol] = st
        return st

    @staticmethod
    def _minutes_per_candle(interval: str) -> int:
        if interval.endswith("m"):
            return max(1, int(interval[:-1]))
        if interval.endswith("h"):
            return int(interval[:-1]) * 60
        if interval.endswith("d"):
            return 24 * 60
        return 5  # fallback

    def _evaluate_opening_range(self, symbol: str, candles: List[Candle], minutes_per_candle: int) -> None:
        st = self._ensure_symbol_state(symbol)
        if st.get("opening_range_complete"):
            return
        needed = ceil(self.opening_range_minutes / minutes_per_candle)
        if len(candles) < needed:
            return
        window = candles[:needed]
        # Use CLOSE prices for opening range bounds to avoid exaggerated wicks
        closes = [c.close for c in window]
        rh = max(closes)
        rl = min(closes)
        mid = (rh + rl) / 2.0
        range_pct = (rh - rl) / mid if mid else 0.0
        st["range_high"] = rh
        st["range_low"] = rl
        st["range_pct"] = range_pct
        st["opening_range_complete"] = True
        if range_pct < self.min_range_pct or range_pct > self.max_range_pct:
            st["invalid_range"] = True

    def _check_breakout(self, symbol: str, last_close: float) -> Optional[str]:
        st = self._ensure_symbol_state(symbol)
        if not st.get("opening_range_complete"):
            return None
        if st.get("entered") or st.get("done") or st.get("invalid_range"):
            return None
        rh = st.get("range_high")
        rl = st.get("range_low")
        if rh is None or rl is None:
            return None
        long_trigger = last_close > rh * (1 + self.buffer_pct)
        short_trigger = self.allow_short and last_close < rl * (1 - self.buffer_pct)
        if long_trigger:
            return "buy"
        if short_trigger:
            return "sell"
        return None

    def _compute_position_size(self, side: str, entry: float, stop: float) -> Dict[str, float]:
        risk_per_share = (entry - stop) if side == "long" else (stop - entry)
        if risk_per_share <= 0:
            return {"computed_size": 0, "risk_per_share": risk_per_share, "insufficient_size": True}
        raw = (self.capital * self.risk_per_trade_pct) / risk_per_share
        size = floor(raw)
        if self.round_lot > 1:
            size = (size // self.round_lot) * self.round_lot
        insufficient = size < 1
        return {"computed_size": int(size), "risk_per_share": risk_per_share, "insufficient_size": insufficient}

    # --- Public API ---------------------------------------------------------
    def generate_signal(self, candles: List[Candle], symbol: Optional[str] = None) -> SignalLiteral:
        if not candles:
            return "hold"
        symbol_key = symbol or getattr(candles[0], "symbol", "GLOBAL")
        st = self._ensure_symbol_state(symbol_key)
        last_ts = candles[-1].timestamp
        sess_date = last_ts.date().isoformat()
        # Reset state if session changed (AngelOne may return multi-day history)
        if st.get("session_date") and st.get("session_date") != sess_date:
            st = self._reset_symbol_state(symbol_key, sess_date)
        elif not st.get("session_date"):
            st["session_date"] = sess_date
        # Restrict to today's candles for range & breakout logic
        todays = [c for c in candles if c.timestamp.date().isoformat() == sess_date]
        if not todays:
            return "hold"
        # Infer minutes per candle from today's data
        if len(todays) >= 2:
            delta_sec = (todays[1].timestamp - todays[0].timestamp).total_seconds()
            minutes_per_candle = max(1, int(round(delta_sec / 60)))
        else:
            minutes_per_candle = 1
        self._evaluate_opening_range(symbol_key, todays, minutes_per_candle)
        if not st.get("opening_range_complete"):
            return "hold"
        if st.get("invalid_range"):
            return "hold"
        breakout = self._check_breakout(symbol_key, todays[-1].close)
        if breakout:
            side = "long" if breakout == "buy" else "short"
            rh = st.get("range_high")
            rl = st.get("range_low")
            if rh is None or rl is None:
                return "hold"
            entry_price = todays[-1].close
            stop_price = rl if side == "long" else rh
            sizing = self._compute_position_size(side, entry_price, stop_price)
            target_price = (
                entry_price + self.target_r_multiple * (entry_price - stop_price)
                if side == "long"
                else entry_price - self.target_r_multiple * (stop_price - entry_price)
            )
            st.update(
                {
                    "entered": True,
                    "active_side": side,
                    "entry_price": entry_price,
                    "stop_price": stop_price,
                    "target_price": target_price,
                    "computed_size": sizing["computed_size"],
                    "risk_per_share": sizing["risk_per_share"],
                    "insufficient_size": sizing["insufficient_size"],
                }
            )
            return breakout
        return "hold"

    # Optional exit evaluation -------------------------------------------------
    def generate_exit(self, candles: List[Candle], symbol: Optional[str], position) -> str:  # type: ignore[override]
        """Return 'exit' or 'hold' based on stop/target for existing position.

        Parameters
        ----------
        candles : List[Candle]
            Recent candles (includes latest close).
        symbol : str | None
            Symbol identifier.
        position : Position-like (duck typed)
            Object with entry_price, stop_price, target_price, side.
        """
        if not candles:
            return "hold"
        last_close = candles[-1].close
        stop_price = getattr(position, 'stop_price', None)
        target_price = getattr(position, 'target_price', None)
        side = getattr(position, 'side', 'buy')
        if side == 'buy':
            if stop_price is not None and last_close <= stop_price:
                return 'exit'
            if target_price is not None and last_close >= target_price:
                return 'exit'
        else:  # short
            if stop_price is not None and last_close >= stop_price:
                return 'exit'
            if target_price is not None and last_close <= target_price:
                return 'exit'
        return 'hold'

    # Optional daily reset (not wired automatically yet)
    def reset_daily(self, current_date: date) -> None:  # pragma: no cover - simple
        self._state.clear()

    # Metadata accessor
    def get_metadata(self, symbol: str) -> Dict[str, float]:  # pragma: no cover - debug convenience
        return dict(self._state.get(symbol, {}))

    # Resume hook -------------------------------------------------------------
    def restore_symbol_state(self, symbol: str, meta: Dict[str, float]) -> None:  # type: ignore[override]
        st = self._ensure_symbol_state(symbol)
        st['entered'] = True
        st['done'] = True
        st['opening_range_complete'] = True
        # Preserve stop / target if provided
        if 'stop_price' in meta:
            st['stop_price'] = meta['stop_price']
        if 'target_price' in meta:
            st['target_price'] = meta['target_price']


__all__ = ["ORBStrategy"]
