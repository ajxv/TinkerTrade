TinkerTrade (MVP Scaffold)
==========================

Modular, cross-broker, multi-strategy trading framework (work in progress). This is the initial scaffold: structure + config + logging. No real trading logic yet; simulation-only behavior will be added first.

Project Status
--------------
Scaffold established. Next steps: define interfaces (broker, strategy), implement simulated broker & first strategies (MACD, RSI), dynamic loader, and tests.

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
