from datetime import datetime, timezone, timedelta
from core.execution_guard import ExecutionGuard


def test_execution_guard_blocks_duplicates():
    guard = ExecutionGuard(window=2)
    ts1 = datetime.now(timezone.utc)
    assert guard.allow('buy', 'ABC', ts1)
    guard.record('buy', 'ABC', ts1)
    # Same bar duplicate
    assert not guard.allow('buy', 'ABC', ts1)
    # New bar still allowed until window filled
    ts2 = ts1 + timedelta(minutes=1)
    assert guard.allow('buy', 'ABC', ts2)
    guard.record('buy', 'ABC', ts2)
    # Third new bar now blocked due to window capacity
    ts3 = ts2 + timedelta(minutes=1)
    assert not guard.allow('buy', 'ABC', ts3)

