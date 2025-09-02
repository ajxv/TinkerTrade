# Extending: Strategies

This guide explains how to create a new strategy module that plugs into the TinkerTrade orchestrator.

## Strategy Responsibilities
1. Consume a list of canonical `Candle` objects (already normalized to UTC, ascending order).
2. Maintain any rolling internal state (optional) or recompute purely from candles.
3. Emit a discrete action signal: `"buy"`, `"sell"`, or `"hold"`.
4. Declare a `warmup_period` representing minimum candles required before non-`hold` signals.

## Minimal Contract
Subclass `Strategy` (see `core/strategy_interface.py`). Provide:
- Property `name` (unique lowercase identifier, loader uses it)
- Property `warmup_period: int`
- Method `generate_signal(self, candles: List[Candle]) -> str`

Optional: accept parameters via `__init__` to tune indicators (mapped from parsed `STRATEGY_PARAMS`).

## File Naming & Loader
```
strategies/
  mycool.py  # exports MycoolStrategy (ClassName ends with Strategy)
```
Loader rule: module name matches `STRATEGY` env/CLI flag; it introspects to find the class whose `name` attribute matches.

## Parameter Passing
Environment variable `STRATEGY_PARAMS="k1=v1,k2=v2"` parsed (int→float→bool→str coercion) and passed as `**kwargs` when instantiating the strategy.

Validation tips:
- Sanitize numeric bounds (e.g., fast < slow for moving averages).
- Raise a `ValueError` early for invalid parameter combinations.

## Example Skeleton
```python
from core.strategy_interface import Strategy
from core.types import Candle

class CrossStrategy(Strategy):
    name = "cross"

    def __init__(self, fast: int = 5, slow: int = 20):
        if fast >= slow:
            raise ValueError("fast must be < slow")
        self.fast = fast
        self.slow = slow

    @property
    def warmup_period(self) -> int:
        return self.slow + 2  # minimal buffer

    def _ema(self, prices, length):
        k = 2 / (length + 1)
        ema = prices[0]
        for p in prices[1:]:
            ema = p * k + ema * (1 - k)
        return ema

    def generate_signal(self, candles):
        closes = [c.close for c in candles]
        if len(closes) < self.warmup_period:
            return "hold"
        fast_val = self._ema(closes[-self.fast:], self.fast)
        slow_val = self._ema(closes[-self.slow:], self.slow)
        # Simple crossover detection
        prev_fast = self._ema(closes[-self.fast-1:-1], self.fast)
        prev_slow = self._ema(closes[-self.slow-1:-1], self.slow)
        if prev_fast <= prev_slow and fast_val > slow_val:
            return "buy"
        if prev_fast >= prev_slow and fast_val < slow_val:
            return "sell"
        return "hold"
```

## Testing Your Strategy
- Add tests in `tests/test_strategies.py` or a new file.
- Include: warmup hold behavior, buy crossover, sell crossover, parameter validation.
- Use deterministic candles (fixed small list) to assert signals.

## Performance Tips
- Avoid excessive recomputation: slice only needed windows.
- For heavy math consider vectorization later (NumPy/Pandas) but prefer pure Python first.

## Common Pitfalls
- Returning anything other than the allowed strings.
- Forgetting warmup check → noisy early false signals.
- Mutating the passed `candles` list (treat as read-only).

## Extension Roadmap (Future)
- Multi-timeframe strategies (provide composite candle sets).
- Portfolio-aware strategies (position sizing integrated).
- Parameter schema definition & automatic validation layer.

## Submission Checklist
- [ ] Strategy class defined & exported
- [ ] Warmup period accurate
- [ ] Parameters validated
- [ ] Unit tests added / updated
- [ ] Docs updated (this guide need not change unless new pattern)

---
See `EXTENDING_BROKERS.md` for broker adapter guidelines.
