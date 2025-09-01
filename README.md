TinkerTrade (MVP Scaffold)
==========================

Modular, cross-broker, multi-strategy trading framework (work in progress). This is the initial scaffold: structure + config + logging. No real trading logic yet; simulation-only behavior will be added first.

Project Status
--------------
Implemented (MVP scope):
- Settings & logging subsystem
- Dynamic strategy/broker loader
- Core domain types (`Candle`, `OrderRequest`)
- Strategies: MACD, RSI14 (parameterizable via `STRATEGY_PARAMS`)
- Simulated broker (deterministic OHLCV + order simulation)
- ExecutionGuard (duplicate signal suppression)
- Trade CSV logger
- Strategy parameter parsing (`STRATEGY_PARAMS` -> kwargs)
- Backtester stub (`core/backtester.py`)
- CLI overrides (subset)
- Symbol management (NIFTY50, broker-provided, custom file)
- Tests (loader, strategies, simulated broker determinism)
- CI workflow (GitHub Actions matrix)

Pending / Planned:
- Real broker integration (Angel One API wiring)
- Extended backtester (PnL, portfolio, metrics)
- Additional strategies & parameter schemas
- Risk management / position sizing module
- Live mode safeguards & credential validation
- Expanded test coverage (orchestrator, guard, trade logger)
- Metrics / reporting (equity curve, Sharpe, etc.)

Directory Overview (Planned)
----------------------------
- `core/` – abstract interfaces & loader utilities
- `brokers/` – broker implementations (simulated first, real later)
- `strategies/` – strategy modules (MACD, RSI, ...)
- `utils/` – helpers (symbol fetch, trade logger, etc.)
- `tests/` – unit tests

Installation
------------
1. (Optional) Create & activate a virtual environment:
	```bash
	python3 -m venv .venv
	source .venv/bin/activate
	```
2. Install dependencies:
	```bash
	pip install -r requirements.txt
	```
3. (Optional) Create a `.env` file for environment variables (none required yet):
	```bash
	echo "BROKER=simulated" > .env
	echo "STRATEGY=macd" >> .env
	```

Quick Start (Current Scaffold)
------------------------------
```bash
python3 main.py
```
You should see a log line confirming initialization.

Development Principles (Preview)
--------------------------------
- Plug-and-play brokers & strategies (dynamic loading)
- Safe by default (simulation mode until explicitly live)
- Deterministic simulated data (seeded)
- Clear separation of concerns; strategies receive normalized candles only
- Config precedence: CLI > ENV > defaults

Future Features (Planned)
-------------------------
- MACD & RSI strategies
- Simulated broker (deterministic OHLCV)
- Strategy/broker loader & discovery
- Trade CSV logger
- Execution guard (duplicate signal suppression)
- Basic backtester skeleton

Disclaimer
----------
This codebase is pre-release and not suitable for live trading. No warranties.

Architecture Overview
---------------------
Core concepts:
1. Settings & Logging: `config.py` + `logging_config.py` provide environment-driven configuration and structured logging.
2. Domain Types: `core/types.py` standardizes `Candle` and `OrderRequest` across all brokers & strategies.
3. Abstractions: `core/broker_interface.py` & `core/strategy_interface.py` define strict contracts for plug-and-play components.
4. Dynamic Loader: `core/loader.py` discovers and instantiates brokers/strategies by name (no static imports in the orchestrator).
5. Strategies: Pure signal generators receiving normalized candles only (e.g., `MACDStrategy`, `RSI14Strategy`).
6. Brokers: Adapters converting external data into canonical types (`SimulatedBroker` now, real brokers later like Angel One).
7. Symbol Acquisition: `utils/symbol_fetcher.py` selects universe from broker list, embedded NIFTY50, or user-managed file.
8. Orchestrator: `main.py` wires everything—fetch, signal, simulate orders—while isolating per-symbol failures.

Adding a Broker
---------------
1. Create `brokers/<name>.py` implementing a class `<Name>Broker` subclassing `Broker`.
2. Implement required methods: `name`, `authenticate`, `get_symbols`, `resolve_symbol`, `fetch_candles`, `place_order`, `is_market_open`, `shutdown`.
3. Normalize all data to `Candle` objects before returning to callers.
4. Keep any vendor SDK imports inside the module (lazy import if heavy).
5. Add (optional) interval mapping dictionary from generic (e.g. `5m`) to vendor codes.
6. Ensure simulation safety: if `simulate=True`, no real orders are placed.
7. Test via: `python main.py -- (CLI pending)`, or temporarily set `BROKER=<name>` environment variable.

Adding a Strategy
-----------------
1. Create `strategies/<name>.py` with `<Name>Strategy` subclassing `Strategy`.
2. Implement properties: `name`, `warmup_period` and method `generate_signal(candles)`.
3. Return only `buy`, `sell`, or `hold`.
4. Keep calculations pure and stateless where feasible (recompute from candles each call).
5. Use only normalized `Candle` data; never import broker specifics.
6. Expose tunable parameters via constructor; later these will map to parsed `STRATEGY_PARAMS`.
7. Validate warmup requirements: if insufficient candles, return `hold`.

Strategy Parameters
-------------------
You can pass simple key=value pairs via the `STRATEGY_PARAMS` environment variable (or future CLI flag). Example:
```bash
STRATEGY_PARAMS="fast=10,slow=21,signal=8,bullish_threshold=0.2" BROKER=simulated STRATEGY=macd python main.py
```
Parsing Rules:
- Comma-separated `key=value` pairs.
- Whitespace trimmed.
- Value coercion order: int -> float -> bool (true/false) -> string.
- Malformed segments (without `=`) are ignored.
- Duplicate keys: last wins.
These parameters are passed as `**kwargs` into the `<Name>Strategy` constructor.

Simulation Mode
---------------
Default mode (`SIMULATION=true`) prevents real order placement. The orchestrator checks for signals and issues `broker.place_order(..., simulate=True)` so strategies can be vetted safely. Real/live execution will:
1. Require explicit `SIMULATION=false`.
2. Validate broker credentials.
3. Emit a conspicuous log banner.

Environment Variables Table
---------------------------
| Variable | Purpose | Default |
|----------|---------|---------|
| BROKER | Selected broker module | angelone |
| STRATEGY | Selected strategy module | macd |
| SIMULATION | 'true' / 'false' for simulation mode | true |
| SYMBOLS_SOURCE | nifty50 / broker / custom | nifty50 |
| SYMBOLS_FILE | Path to custom symbols file (with SYMBOLS_SOURCE=custom) | symbols.txt |
| CANDLE_INTERVAL | Candle timeframe (e.g. 5m) | 5m |
| CANDLE_LIMIT | Number of candles to fetch (>50) | 150 |
| ORDER_QUANTITY | Default order size | 1 |
| TIMEZONE | IANA timezone | Asia/Kolkata |
| STRATEGY_PARAMS | Comma list of k=v pairs (future parsing) | (empty) |
| LOG_LEVEL | Logging verbosity | INFO |
| LOG_FORMAT | text or json | text |
| ANGELONE_API_KEY | Angel One API key | (None) |
| ANGELONE_CLIENT_ID | Angel One client id | (None) |
| ANGELONE_CLIENT_SECRET | Angel One client secret | (None) |
| ANGELONE_PIN | Angel One PIN | (None) |

Example `.env` Snippet
-----------------------
```env
BROKER=simulated
STRATEGY=macd
SIMULATION=true
SYMBOLS_SOURCE=nifty50
CANDLE_INTERVAL=5m
CANDLE_LIMIT=180
ORDER_QUANTITY=2
LOG_LEVEL=INFO
LOG_FORMAT=text
```

Execution Examples
------------------
Run MACD strategy with simulated broker (default config uses `angelone`, override via env):
```bash
BROKER=simulated STRATEGY=macd python main.py
```

Switch to RSI strategy:
```bash
BROKER=simulated STRATEGY=rsi python main.py
```

Use custom symbols file:
```bash
cp symbols.example.txt symbols.txt
echo "RELIANCE" >> symbols.txt
echo "TCS" >> symbols.txt
SYMBOLS_SOURCE=custom python main.py
```

Increase candle history and run in JSON logging mode:
```bash
BROKER=simulated STRATEGY=macd CANDLE_LIMIT=300 LOG_FORMAT=json python main.py
```

Custom Symbol Universe
----------------------
To use a custom list of symbols:
1. Copy `symbols.example.txt` to `symbols.txt` (this file is ignored by git).
2. Edit `symbols.txt` adding one symbol per line.
3. Set environment variable `SYMBOLS_SOURCE=custom` (and optionally `SYMBOLS_FILE=/absolute/path/to/your/list.txt`).

Rules & Validation:
- Lines beginning with `#` or blank lines are ignored.
- Symbols are uppercased automatically.
- Allowed characters: A-Z 0-9 . - &
- Trailing commas or semicolons are stripped.
- Duplicates are removed; a WARNING log lists duplicate entries.
- Invalid symbols (containing other characters) are skipped with a WARNING.

Why `symbols.txt` is .gitignored:
- Prevent accidental leakage of proprietary watchlists.
- Avoid noisy diffs when contributors use different universes.

Environment Override:
- Use `SYMBOLS_FILE` to point to an alternative custom symbols file (works with `SYMBOLS_SOURCE=custom`).

Troubleshooting:
- File missing: You'll see `FileNotFoundError` advising to copy `symbols.example.txt`.
- Empty list: A `ValueError` prompts you to edit the file.
- Invalid symbols skipped: Check logs for WARNING lines referencing offending entries.
- No duplicates reported but missing symbols: Ensure lines are not commented or blank.

Environment Variables
---------------------
| Variable | Purpose | Default |
|----------|---------|---------|
| BROKER | Selected broker module | angelone |
| STRATEGY | Selected strategy module | macd |
| SIMULATION | 'true' / 'false' for simulation mode | true |
| SYMBOLS_SOURCE | nifty50 / broker / custom | nifty50 |
| CANDLE_INTERVAL | Candle timeframe (e.g. 5m) | 5m |
| CANDLE_LIMIT | Number of candles to fetch (>50) | 150 |
| ORDER_QUANTITY | Default order size | 1 |
| TIMEZONE | IANA timezone | Asia/Kolkata |
| STRATEGY_PARAMS | Comma list of k=v pairs (future parsing) | (empty) |
| LOG_LEVEL | Logging verbosity | INFO |
| LOG_FORMAT | text or json | text |
| ANGELONE_API_KEY | Angel One API key | (None) |
| ANGELONE_CLIENT_ID | Angel One client id | (None) |
| ANGELONE_CLIENT_SECRET | Angel One client secret | (None) |
| ANGELONE_PIN | Angel One PIN | (None) |

Validation Rules
----------------
- CANDLE_LIMIT must be > 50.
- ORDER_QUANTITY must be >= 1.
- CANDLE_INTERVAL must end with m/h/d.

Example `.env`:
```env
BROKER=angelone
STRATEGY=macd
SIMULATION=true
CANDLE_INTERVAL=5m
CANDLE_LIMIT=180
ORDER_QUANTITY=2
TIMEZONE=Asia/Kolkata
```
