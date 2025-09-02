# Same-Day Resume

Resume reconstructs open positions and duplicate-signal guard state from today's `trades.csv` so a restarted bot can continue without re-entering.

## Enable
CLI:
```
--resume [--resume-strict]
```
Env:
```
RESUME_ENABLED=true
RESUME_STRICT=true  # optional strictness
```

## What Is Restored
- Open positions (last ENTRY per symbol without a later EXIT).
- ExecutionGuard recent timestamps (last up to 5 per (symbol, side)).
- Strategy internal state for strategies implementing `restore_symbol_state` (ORB marks entered/done).

## Integrity Checks
- Strategy params hash mismatch: warning (non-strict) or abort (strict).
- Corrupted / unparsable rows skipped.

## Limitations
- Same trading day only.
- Assumes full fills; partials not handled.
- Does not reconcile with actual live broker positions (TODO future).
- Missing entry prices become `None` (PnL deferred until exit with available fill price).

## Failure Scenarios
- Changed strategy parameters mid-day.
- Manual edits to trades file.
- Clock/timezone discrepancies producing date mismatch.

## Future Enhancements (TODO)
- Broker reconciliation & divergence handling.
- Archival & multi-day recovery.
- Persisted per-strategy serialized state beyond generic heuristics.
