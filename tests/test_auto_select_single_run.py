import os
from config import _reset_settings_cache_for_tests
from main import main


def test_auto_select_only_once(caplog):
    os.environ['AUTO_SELECT_SYMBOL'] = 'true'
    os.environ['AUTO_SELECT_REFRESH_MINUTES'] = '5'
    os.environ['AUTO_SELECT_CANDIDATES'] = '3'
    os.environ['BROKER'] = 'simulated'
    os.environ['STRATEGY'] = 'macd'
    os.environ['SIMULATION'] = 'true'
    os.environ['CANDLE_INTERVAL'] = '5m'
    os.environ['CANDLE_LIMIT'] = '120'
    os.environ.pop('STRATEGY_PARAMS', None)
    os.environ.pop('CAPITAL', None)
    _reset_settings_cache_for_tests()
    import sys
    argv_backup = list(sys.argv)
    sys.argv = ['main.py', '--loop', '--max-iterations', '2', '--auto-select-symbol', '--sleep-seconds', '0']
    try:
        with caplog.at_level('INFO'):
            main()
    finally:
        sys.argv = argv_backup
    log_text = '\n'.join(caplog.messages)
    assert 'Auto-selected symbol=' in log_text
    assert 'Auto-reselected symbol=' not in log_text
