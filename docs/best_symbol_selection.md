# Dynamic Best Symbol Auto-Selection

Optional feature to dynamically choose a single symbol to trade based on a strategy-specific scoring heuristic.

## Enable

CLI flag:
```
--auto-select-symbol
```
Environment:
```
AUTO_SELECT_SYMBOL=true
```

## Parameters
| Name | CLI | ENV | Default | Description |
|------|-----|-----|---------|-------------|
| Enable | --auto-select-symbol | AUTO_SELECT_SYMBOL | false | Turn feature on |
| Candidates | --auto-candidates N | AUTO_SELECT_CANDIDATES | 50 | Max symbols to score |
| Source | --auto-source src | AUTO_SELECT_SOURCE | nifty50 | Candidate universe (nifty50|broker|combined|custom) |
| Refresh Minutes | --auto-refresh-minutes M | AUTO_SELECT_REFRESH_MINUTES | 0 | Reselect interval (0 = once) |

## Strategy Hook
If a loaded strategy implements:
```python
def score_symbol(self, candles: list[Candle]) -> float:
    ...
```
that value is used (larger = better). Otherwise built-in heuristics apply:

### Built-in Heuristics
- MACD: momentum emergence score = |MACD - Signal| / (1 + |MACD|*5)
- ORB: opening range tightness = (max_range_pct - range_pct) within valid bounds
- Fallback: volatility (standard deviation of close-to-close returns)

Symbols lacking sufficient history are skipped. If all scores missing, first candidate is used (logged as fallback).

## Safety Rules
- Only one symbol traded; existing multi-symbol workflows unchanged when feature off.
- No symbol switching while a position is open (prevents orphaned risk). Reselection waits until all positions are flat. A DEBUG log is emitted when a refresh is skipped.

## Diagnostics
INFO logs: chosen symbol, score, candidate count.
DEBUG logs: top 5 scores.

## Limitations / Future Ideas
- Multi-symbol ranking & allocation sizing.
- Sector / liquidity filters.
- Persisted scoring cache across runs.
- Adaptive time budgets for large candidate sets.
- Capital, liquidity & risk-efficiency aware recommendations (see `docs/symbol_recommendations.md`).
