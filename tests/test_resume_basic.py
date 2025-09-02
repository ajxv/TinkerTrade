from datetime import datetime, timezone, timedelta
from pathlib import Path
import csv

from resume.state_restore import load_day_state, canonical_params_hash
from core.positions import PositionManager
from strategies.orb import ORBStrategy


def write_trades(tmp_path, rows):
    p = tmp_path / 'trades.csv'
    with p.open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow([
            'timestamp','broker','strategy','symbol','side','quantity','price','product','role','pnl','stop_hit','target_hit','simulate','signal_context','session_id','strategy_params_hash'
        ])
        for r in rows:
            w.writerow(r)
    return p


def test_load_day_state_restores_open_position(tmp_path):
    today = datetime.now(timezone.utc).date().isoformat()
    earlier = datetime.now(timezone.utc) - timedelta(minutes=30)
    params_raw = 'fast=12,slow=26,signal=9'
    ph = canonical_params_hash(params_raw)
    rows = [
        [earlier.isoformat(), 'sim', 'orb', 'ABC', 'buy', '1', '100', 'CNC', 'ENTRY', '', '', '', 'True', '{}', 'sess1', ph],
        # exit for different symbol
        [earlier.isoformat(), 'sim', 'orb', 'XYZ', 'buy', '1', '200', 'CNC', 'ENTRY', '', '', '', 'True', '{}', 'sess1', ph],
        [datetime.now(timezone.utc).isoformat(), 'sim', 'orb', 'XYZ', 'buy', '1', '205', 'CNC', 'EXIT', '', '', '', 'True', '{}', 'sess1', ph],
    ]
    path = write_trades(tmp_path, rows)
    rs = load_day_state(str(path), 'orb', ph, today)
    assert 'ABC' in rs.open_positions
    assert 'XYZ' not in rs.open_positions


def test_params_hash_mismatch(tmp_path):
    today = datetime.now(timezone.utc).date().isoformat()
    t = datetime.now(timezone.utc)
    good_hash = canonical_params_hash('x=1,y=2')
    bad_hash = canonical_params_hash('x=2,y=3')
    path = write_trades(tmp_path, [
        [t.isoformat(), 'sim', 'orb', 'AAA', 'buy', '1', '100', 'CNC', 'ENTRY', '', '', '', 'True', '{}', 'sess1', bad_hash]
    ])
    rs = load_day_state(str(path), 'orb', good_hash, today)
    assert rs.params_hash_mismatch is True


def test_orb_restore_state_marks_entered(tmp_path):
    # Ensure ORB restore hook sets entered/done
    strat = ORBStrategy()
    strat.restore_symbol_state('SYM', {'stop_price': 101.0, 'target_price': 110.0})
    md = strat.get_metadata('SYM')
    assert md.get('entered') is True and md.get('done') is True
    
