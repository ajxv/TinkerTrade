TinkerTrade
===========

Modular, simulation‑first trading framework with pluggable brokers & strategies.

Core Highlights
---------------
- Dynamic loader: add a broker/strategy by dropping in a module.
- Canonical data types (`Candle`, `OrderRequest` with `product`).
- Deterministic simulated broker for safe iteration.
- Strategy params via `STRATEGY_PARAMS` (key=value, comma separated).
- CSV trade log (appends simulated & future live fills).
- Early exit management layer (positions, stop/target evaluation, auto square-off cutoff).
 - Optional dynamic single-symbol auto-selection (heuristics per strategy; no switching while a position is open).
 - Capital-aware symbol recommendations & CSV report (liquidity / risk efficiency bonuses).
 - Same-day resume (rebuild open positions & guard state from trade log).

Roadmap (abridged)
------------------
- Rich backtesting (portfolio, metrics, attribution)
- Risk controls & position sizing
- Multi-broker support & live safeguards
- Streaming ingestion layer

Install
-------
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Quick Start
-----------
Run default (simulated safe mode):
```bash
python main.py
```
Choose broker / strategy:
```bash
BROKER=simulated STRATEGY=macd python main.py
```
Pass strategy params:
```bash
STRATEGY_PARAMS="fast=10,slow=21,signal=8" python main.py
```

Project Layout
--------------
- `core/` abstractions & types
- `brokers/` broker adapters (e.g. simulated, Angel One)
- `strategies/` strategy modules
- `utils/` helpers (symbols, logging, etc.)
- `tests/` pytest suite
- `docs/` extended broker & strategy docs

Configuration (Essentials)
--------------------------
Environment variables (common):
| Var | Purpose | Default |
|-----|---------|---------|
| BROKER | Broker module name | angelone |
| STRATEGY | Strategy module name | macd |
| SIMULATION | true = no live orders | true |
| CANDLE_INTERVAL | e.g. 5m | 5m |
| CANDLE_LIMIT | History bars (>50) | 150 |
| ORDER_QUANTITY | Size per order | 1 |
| ORDER_PRODUCT | CNC (delivery) / MIS (intraday) | CNC |
| ENABLE_STOP_EXIT | Enable stop-loss exits | true |
| ENABLE_TARGET_EXIT | Enable target exits | true |
| AUTO_SQUAREOFF_CUTOFF | Force exit open positions at HH:MM | (unset) |
| STRATEGY_PARAMS | k=v pairs | (empty) |
| LOG_LEVEL | INFO / DEBUG | INFO |

More variables (broker specifics, symbols, etc.) documented separately.

Docs Index
----------
- Broker: see `docs/brokers/ANGELONE.md`
- Strategy (MACD example): `docs/strategies/MACD.md`
 - Strategy (ORB breakout): `docs/strategies/ORB.md`
 - Exits overview: `docs/exits.md`
 - Dynamic symbol selection: `docs/best_symbol_selection.md`
 - Symbol recommendations (capital / liquidity aware): `docs/symbol_recommendations.md`
 - Resume: `docs/resume.md`

Continuous / Bot Mode
---------------------
Single pass is default. Add `--loop` to run continuously until a stop condition.

Flags:
- `--loop` enable continuous mode
- `--sleep-seconds N` override derived sleep between iterations
- `--max-iterations N` stop after N loops
- `--max-trades N` stop after N buy/sell orders (sim or live)
- `--market-close-cutoff HH:MM` stop starting new loops after local time (default 15:29)

Examples:
Simulation quick test (five loops):
```bash
python main.py --broker simulated --strategy macd --loop --sleep-seconds 15 --max-iterations 5
```

Simulation capped trades:
```bash
python main.py --broker simulated --strategy macd --loop --max-trades 2
```

Live intraday (Angel One) minimal risk:
```bash
python main.py --broker angelone --strategy macd --live --product MIS --loop --market-close-cutoff 15:25 --max-trades 3 --sleep-seconds 300
```

Graceful stop: Ctrl+C triggers shutdown after current iteration.


Extending
---------
Add a broker: implement `Broker` interface methods (`name`, `authenticate`, `get_symbols`, `fetch_candles`, `place_order`, etc.).
Add a strategy: subclass `Strategy` and implement `generate_signal` plus `warmup_period` (examples: MACD crossover, ORB breakout, RSI).

Simulation vs Live
------------------
Live mode only when `--live` or `SIMULATION=false`; always start in simulation and advance gradually.

Testing
-------
Run all tests:
```bash
pytest -q
```

Disclaimer
----------
Experimental software. Live trading paths are minimal; use negligible capital and add your own risk controls before any live deployment.

