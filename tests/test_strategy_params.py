from config import Settings, _reset_settings_cache_for_tests, get_settings
from core.loader import load_strategy


def test_strategy_param_parsing_injection(monkeypatch):
    monkeypatch.setenv('STRATEGY', 'macd')
    monkeypatch.setenv('STRATEGY_PARAMS', 'fast=9,slow=19,signal=5')
    _reset_settings_cache_for_tests()
    # Build settings anew after env set to ensure strategy_name aligns (macd)
    settings = get_settings()
    params = settings.parse_strategy_params()
    strat = load_strategy(settings.strategy_name, params=params)
    assert hasattr(strat, 'fast') and strat.fast == 9
    assert strat.slow == 19
    assert strat.signal == 5

