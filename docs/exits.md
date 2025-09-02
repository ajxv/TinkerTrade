# Exit Management (Stops, Targets, Square-Off)

This document outlines the initial generic exit infrastructure.

## Components

- Position: Tracks entry metadata (symbol, side, qty, entry_price, optional stop/target) and exit details.
- PositionManager: In-memory registry of open positions (one per symbol in current MVP).
- Strategy.generate_exit: Optional method returning 'exit' or 'hold' given candles + position.
- OrderRequest.role: 'entry' or 'exit' for clearer logging / broker routing.
- TradeLogger: Now records role, pnl, stop_hit, target_hit columns. Legacy files auto-upgrade headers.

## Flow
1. Entry signal -> order placed -> position created (assumed fill at last close if no price).
2. Each iteration, for symbols with open position, strategy.generate_exit is evaluated first.
3. If 'exit', immediate market order opposite side. Guard is bypassed for safety.
4. Auto square-off: If AUTO_SQUAREOFF_CUTOFF (HH:MM) passed, all remaining positions are exited.

## Environment Toggles
ENABLE_STOP_EXIT=true (future granular use)  
ENABLE_TARGET_EXIT=true (future granular use)  
AUTO_SQUAREOFF_CUTOFF=15:15 (example)

Currently stop/target toggles are parsed but not yet conditionally applied inside strategies; planned enhancement.

## Notes & Next Steps
- Extend Position to handle partial fills and average prices (currently assumed 100% fill at candle close).
- Implement trailing stops / breakeven moves for ORB.
- Persist open positions between runs (serialize to disk) if needed for long-lived bots.
