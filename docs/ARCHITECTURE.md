# Architecture Overview

This document provides an in‑depth view of the TinkerTrade core so new contributors can reason about extension points safely.

## Design Principles
- Simulation first: ALL new functionality must function in simulation mode before touching live broker endpoints.
- Deterministic tests: Strategy logic should be pure (or deterministically seeded) for reproducibility.
- Orthogonality: Brokers adapt external APIs to canonical internal types; strategies never import broker code.
- Fail soft per symbol: One failing symbol must not abort the run.
- Explicit precedence: CLI > ENV > defaults (documented and enforced in settings layer).
- Guardrails: Duplicate signal suppression and (future) risk limits built centrally, not ad hoc in strategies.

## Runtime Flow (Loop Mode)
1. Load settings (env + defaults) then apply CLI overrides.
2. Configure logging (text or JSON).
3. Dynamically import broker & strategy by name (plugin pattern via `core/loader.py`).
4. Authenticate broker (skipped in simulation).
5. Fetch symbol universe (NIFTY50 list, broker list, or user custom file).
6. For each iteration (single pass or `--loop`):
   - For each symbol: resolve token (if broker uses mapping) and fetch candles.
   - Skip if insufficient warmup candles.
   - Strategy generates `buy` / `sell` / `hold` signal.
   - ExecutionGuard blocks duplicate actionable signals within a sliding window.
   - Place simulated or live market order (future: extend to limit/other types).
   - Append trade record to CSV (with metadata).
   - Evaluate stop conditions (`--max-trades`, `--max-iterations`, time cutoff, signal stop).
7. On termination (normal or signal): broker shutdown and resource cleanup.

## Module Responsibilities
| Module | Role |
|--------|------|
| `config.py` | Frozen dataclass + environment loading + validation + param parsing helper |
| `core/types.py` | Canonical domain objects (`Candle`, `OrderRequest`) |
| `core/broker_interface.py` | Abstract Broker contract |
| `core/strategy_interface.py` | Abstract Strategy contract |
| `core/loader.py` | Name → module import + class resolution |
| `core/execution_guard.py` | Recent signal de‑duplication per (symbol, side) |
| `utils/symbol_fetcher.py` | Universe selection + validation rules |
| `utils/trade_logger.py` | Append‑only CSV trade log (idempotent schema evolution) |
| `brokers/*` | Concrete broker adapters (simulated, Angel One, etc.) |
| `strategies/*` | Strategy implementations (MACD, RSI, etc.) |
| `main.py` | Orchestration, loop control, stop conditions |

## Settings Precedence
1. CLI flags (e.g. `--broker`, `--interval`, `--loop`)
2. Environment variables (e.g. `BROKER`, `CANDLE_INTERVAL`)
3. Code defaults (embedded in `config.py`)

## ExecutionGuard
- Tracks the last actionable signal timestamp per `(symbol, side)`.
- If a new signal arrives within the configured window (currently hardcoded; parameterization planned) it is ignored.
- Prevents flapping & accidental order storms in volatile edges of indicator crossovers.

## Trade Logging
- CSV append; ensures columns: order_id, symbol, side, quantity, order_type, product, status, simulate, timestamp, broker.
- Additional metadata (strategy name, context) stored as JSON in a flexible column (future enhancement) or sidecar file.
- Use atomic flush (open/close per write) for simplicity; can switch to buffered writer later.

## Error Handling Strategy
- Broker or strategy import failure = fatal (exit early with CRITICAL log).
- Per symbol exceptions logged at WARNING, processing continues.
- Authentication issues escalate to CRITICAL and abort (safer than retry loop early on).
- Retry decorator applied to transient broker calls (candles / orders) where appropriate.

## Extensibility Hooks
- Add a broker: drop a new module under `brokers/` exporting `<Name>Broker` implementing `Broker` interface.
- Add a strategy: module under `strategies/` exporting `<Name>Strategy` implementing `Strategy` interface.
- Add risk checks: integrate in orchestrator loop before order placement or inside a new `RiskManager` component.

## Planned Enhancements
- Position & portfolio tracking (open PnL, realized PnL, drawdown metrics)
- Persistent state store (SQLite or DuckDB) for historical analysis
- Websocket streaming ingestion path to replace polling for supported brokers
- Configurable signal throttling windows per strategy
- Multi-strategy portfolio coordination (net exposure caps)

## Sequence Diagram (High Level)
```
CLI/ENV -> Settings -> Loader -> Broker.authenticate()
                               -> Strategy()
Symbols -> Loop(iter): fetch_candles -> Strategy.generate_signal -> Guard -> place_order -> trade_logger
Stop conditions / Signals -> Shutdown
```

## Testing Philosophy
- Focus on deterministic unit tests for strategies & guards.
- Broker tests stub SDK methods (avoid live calls) and assert translation & fallback paths.
- Auth logic (e.g., Angel One MPIN/TOTP) covered by synthetic `DummySmart` classes.

---
See `EXTENDING_BROKERS.md` and `EXTENDING_STRATEGIES.md` for implementation blueprints.
