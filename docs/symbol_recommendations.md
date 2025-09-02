# Symbol Recommendation & Capital-Aware Selection

Adds an optional capital / liquidity / risk efficiency layer on top of the base dynamic symbol scoring.

## Features
- Computes per-symbol diagnostics (base heuristic score, notional, liquidity turnover, risk efficiency).
- Filters / penalizes symbols exceeding available capital.
- CSV report generation for offline inspection.
- Integrates with auto-selection path when `CAPITAL` (or relevant liquidity thresholds) are provided.

## Enabling Report Generation
CLI:
```
--generate-symbol-report
```
ENV:
```
GENERATE_SYMBOL_REPORT=true
```

By default the process exits after writing the report unless you add:
```
--run-after-report  (CLI)
RUN_AFTER_REPORT=true (ENV)
```

## Key Parameters
| Purpose | CLI | ENV | Default |
|---------|-----|-----|---------|
| Total capital | --capital | CAPITAL | (unset) |
| Trade type | --trade-type (intraday|delivery) | TRADE_TYPE | intraday |
| Risk per trade % | --risk-per-trade-pct | RISK_PER_TRADE_PCT | 0.01 |
| Min liquidity turnover | --min-liquidity-turnover | MIN_LIQUIDITY_TURNOVER | 0 |
| Report output path | --symbol-report-path | SYMBOL_REPORT_PATH | symbol_report.csv |
| Report top N rows | --symbol-report-top | SYMBOL_REPORT_TOP | 20 |
| Generate report | --generate-symbol-report | GENERATE_SYMBOL_REPORT | false |
| Continue run after report | --run-after-report | RUN_AFTER_REPORT | false |

`liquidity turnover` (placeholder) = last close * last candle volume.

## Selection Logic (Simplified)
1. Build candidate list (same source rules as base auto-select: nifty50/broker/combined/custom).
2. Get base scores via existing `select_best_symbol` heuristics.
3. For each candidate fetch a fresh recent candle and compute:
   - notional = close * ORDER_QUANTITY
   - capital fit flag (notional <= CAPITAL if provided)
   - liquidity turnover
   - (Optional) risk efficiency using strategy metadata (`stop_price`, `target_price`) if strategy exposes `get_metadata`.
4. Derive bonuses / penalties:
   - +0.02 if capital fit, -0.05 otherwise
   - +log10(liquidity_turnover+1)*0.01 if above `MIN_LIQUIDITY_TURNOVER`
   - +min(risk_efficiency,10)*0.005
5. Composite = base_score + bonuses.
6. Auto-select chooses the first capital-fit, non-low-liquidity recommendation, else the highest composite.

## CSV Columns
| Column | Description |
|--------|-------------|
| symbol | Ticker symbol |
| base_score | Base heuristic score (strategy or built-in) |
| close | Last close price used |
| volume | Last candle volume |
| notional | close * ORDER_QUANTITY |
| capital_fit | True if notional <= CAPITAL or CAPITAL unset |
| liquidity_turnover | close * volume (heuristic) |
| risk_efficiency | (target-close)/(close-stop) if both available |
| composite_score | Final ranking score |
| notes | Flags (e.g. over_capital, low_liquidity) |

## Example
Generate a report for default candidate set (first 50 NIFTY50 symbols):
```bash
CAPITAL=50000 ORDER_QUANTITY=10 GENERATE_SYMBOL_REPORT=true python main.py --auto-select-symbol
```
Produces `symbol_report.csv` (top 20 rows by default). Inspect before deciding which symbol to trade or allow the bot to proceed with `RUN_AFTER_REPORT=true`.

## Backward Compatibility
If `CAPITAL` is unset and no liquidity threshold is provided, the legacy auto-selection path (base scores only) is used. Existing workflows remain unaffected.

## Future Enhancements
- Realistic liquidity metrics (average daily traded value, bid/ask spread).
- Position sizing suggestion (quantity optimization within capital & risk limits).
- Multi-symbol allocation (portfolio construction) mode.
- Persistence / time-series of recommendation metrics.
