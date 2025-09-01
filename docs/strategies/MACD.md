# MACD Strategy

Calculates MACD (fast EMA - slow EMA) and signal line EMA.

Parameters (via STRATEGY_PARAMS):
- fast (int)
- slow (int)
- signal (int)

Signals:
- buy: MACD crosses above signal
- sell: MACD crosses below signal
- hold otherwise

Warmup: max(fast, slow, signal)+2 bars.
