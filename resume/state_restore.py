"""State restoration (same-day resume) from trades log.

Parses today's trade log entries to reconstruct open positions and guard
state for a strategy. Best-effort: skips inconsistencies unless strict.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple, Optional
import csv
import json
from datetime import datetime, timezone
import hashlib

from core.positions import Position, PositionManager


@dataclass
class ResumeState:
    open_positions: Dict[str, Position]
    guard_timestamps: Dict[Tuple[str, str], List[datetime]]  # (symbol, side)
    skipped_symbols: List[str]
    params_hash_mismatch: bool


def canonical_params_hash(params_raw: str) -> str:
    cleaned = params_raw.strip()
    if not cleaned:
        return ""
    parts = []
    for seg in cleaned.split(','):
        if not seg.strip() or '=' not in seg:
            continue
        k, v = seg.split('=', 1)
        parts.append((k.strip(), v.strip()))
    parts.sort(key=lambda kv: kv[0])
    canonical = ','.join(f"{k}={v}" for k, v in parts)
    return hashlib.sha1(canonical.encode()).hexdigest()


def load_day_state(trades_path: str, strategy_name: str, params_hash: str, today_date: str, strict: bool = False) -> ResumeState:
    p = Path(trades_path)
    if not p.exists():
        return ResumeState({}, {}, [], False)
    open_entries: Dict[str, dict] = {}
    exits: Dict[str, List[dict]] = {}
    guard_ts: Dict[Tuple[str, str], List[datetime]] = {}
    params_hash_mismatch = False
    try:
        with p.open('r', newline='') as f:
            r = csv.DictReader(f)
            header = r.fieldnames or []
            for row in r:
                ts_raw = row.get('timestamp') or ''
                try:
                    ts = datetime.fromisoformat(ts_raw.replace('Z', '+00:00'))
                except Exception:
                    continue
                if ts.date().isoformat() != today_date:
                    continue
                if row.get('strategy') != strategy_name:
                    continue
                row_params_hash = row.get('strategy_params_hash', '')
                if params_hash and row_params_hash and row_params_hash != params_hash:
                    params_hash_mismatch = True
                side = row.get('side') or ''
                symbol = row.get('symbol') or ''
                role = (row.get('role') or '').upper()
                if role == 'ENTRY':
                    open_entries[symbol] = row  # last entry overrides (assume one open per symbol currently)
                    # Seed guard timestamps
                    guard_key = (symbol, 'buy' if side == 'buy' else 'sell')
                    lst = guard_ts.setdefault(guard_key, [])
                    lst.append(ts)
                    lst.sort()
                    # Limit to last 5 timestamps
                    if len(lst) > 5:
                        del lst[:-5]
                elif role == 'EXIT':
                    exits.setdefault(symbol, []).append(row)
    except Exception:
        # On parse error return empty (fail-safe)
        return ResumeState({}, {}, [], params_hash_mismatch)

    skipped: List[str] = []
    pos_mgr = PositionManager()
    open_positions: Dict[str, Position] = {}
    for symbol, entry_row in open_entries.items():
        if symbol in exits:  # an exit present => not open
            continue
        try:
            price_raw = entry_row.get('price')
            entry_price: float | None
            try:
                entry_price = float(price_raw) if price_raw and price_raw not in {'NA', ''} else None
            except Exception:
                entry_price = None
            # Stop/target not in current schema; look into signal_context for future fields
            meta_json = entry_row.get('signal_context') or '{}'
            try:
                meta = json.loads(meta_json)
            except Exception:
                meta = {}
            pos = pos_mgr.create(symbol, entry_row.get('side', 'buy'), int(entry_row.get('quantity') or 1), entry_price, None, None, metadata=meta)
            open_positions[symbol] = pos
        except Exception:
            skipped.append(symbol)
            if strict:
                raise
    return ResumeState(open_positions, guard_ts, skipped, params_hash_mismatch)


__all__ = ["load_day_state", "ResumeState", "canonical_params_hash"]
