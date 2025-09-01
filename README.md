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
