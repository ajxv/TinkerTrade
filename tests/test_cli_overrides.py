import os
from config import _reset_settings_cache_for_tests, get_settings
from main import parse_cli_args, apply_cli_overrides


def build_settings_with_args(env: dict, argv: list[str]):
    # Set env
    for k,v in env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = str(v)
    _reset_settings_cache_for_tests()
    base = get_settings()
    args = parse_cli_args(argv)
    return apply_cli_overrides(base, args)


def test_cli_overrides_quantity_and_capital():
    s = build_settings_with_args({"ORDER_QUANTITY":"5","CAPITAL":"1000"}, ["--quantity","9","--capital","500"]) 
    assert s.order_quantity == 9
    assert s.capital == 500


def test_cli_live_overrides_simulation_env():
    s = build_settings_with_args({"SIMULATION":"true"}, ["--live"]) 
    assert s.simulation is False
    s2 = build_settings_with_args({"SIMULATION":"false"}, ["--simulation"]) 
    assert s2.simulation is True


def test_cli_data_only_flag():
    s = build_settings_with_args({}, ["--data-only"]) 
    assert s.data_only is True


def test_cli_risk_liquidity_overrides():
    s = build_settings_with_args({"RISK_PER_TRADE_PCT":"0.01","MIN_LIQUIDITY_TURNOVER":"0"}, ["--risk-per-trade-pct","0.02","--min-liquidity-turnover","100000"]) 
    assert s.risk_per_trade_pct == 0.02
    assert s.min_liquidity_turnover == 100000.0
