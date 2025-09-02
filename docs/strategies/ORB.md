# Opening Range Breakout (ORB) Strategy

The ORB strategy defines the price range established during the first N minutes
of the session (opening range). Once that range is fixed, it places at most one
trade per symbol when price *decisively* breaks out of the range using a small
buffer to reduce false triggers.

## Core Flow
1. Accumulate candles until `opening_range_minutes` is reached.
2. Record `range_high` / `range_low` and compute `range_pct`.
3. Validate range size (skip if too narrow or too wide).
4. After range completion, watch each new candle's close:
   - Long breakout: `close > range_high * (1 + buffer_pct)` -> BUY signal
   - (Optional) Short breakout: `close < range_low * (1 - buffer_pct)` -> SELL signal
5. Mark symbol entered; no further trades that day.

## Parameters
| Name | Default | Description |
|------|---------|-------------|
| opening_range_minutes | 15 | Minutes forming the initial range. |
| buffer_pct | 0.0005 | Fractional buffer (0.05%) above/below range for breakout. |
| min_range_pct | 0.001 | Reject if range % below mid price < 0.10%. |
| max_range_pct | 0.02 | Reject if range % above 2%. |
| risk_per_trade_pct | 0.01 | Used for theoretical position sizing metadata. |
| target_r_multiple | 1.5 | R multiple target for metadata (no auto-exit yet). |
| allow_short | false | Enable short breakout logic. |
| trailing_stop | false | Placeholder flag (not implemented). |
| breakeven_move_r | 1.0 | Planned: move stop to breakeven after this R gain. |
| max_trades_per_symbol | 1 | Hard cap per day. |
| capital | 100000.0 | Virtual capital for size calculation. |
| round_lot | 1 | Round computed size down to this multiple. |

`range_pct = (range_high - range_low) / ((range_high + range_low)/2)`

## Signals
Outputs only `buy`, `sell`, or `hold`. Only one non-hold signal per symbol per session (first breakout that meets criteria).

## Position Sizing (Metadata Only)
```
risk_per_share = entry - stop (long) or stop - entry (short)
size_raw = (capital * risk_per_trade_pct) / risk_per_share
size = floor(size_raw) rounded down to `round_lot`
```
If size < 1 then `insufficient_size` is flagged in metadata.

## Example Usage
```
STRATEGY=orb STRATEGY_PARAMS="opening_range_minutes=15,buffer_pct=0.0005,min_range_pct=0.001,max_range_pct=0.02,allow_short=false" python main.py
```

## Logging
- Logs (framework-level) will show the breakout decision when signal emitted.
- Strategy itself keeps lightweight internal state accessible via `get_metadata(symbol)` if you instrument it.

## Extension Ideas
- Trailing stop once price > 1R; move stop to breakeven.
- Partial profit at 1R, trail remainder.
- Volatility filter (e.g. ATR threshold) before accepting range.
- Time cutoff (no trades after X minutes from open).
- Dynamic buffer based on recent average true range.

## Risk Notes
- Narrow ranges can lead to whipsaws (buffer helps but not foolproof).
- Extremely wide ranges reduce R multiple edge; filtered via `max_range_pct`.
- Consider pairing with a session-wide max loss / max trades guard in live trading.

---
*This document describes the first implementation version; real capital usage requires additional risk controls and exit management.*
