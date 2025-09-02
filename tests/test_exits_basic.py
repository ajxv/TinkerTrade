from core.positions import PositionManager, Position


def test_position_manager_create_close():
    pm = PositionManager()
    p = pm.create('ABC', 'buy', 10, 100.0, stop_price=95.0, target_price=110.0)
    assert pm.get('ABC') is p
    closed = pm.close('ABC', 108.0, 'TARGET')
    assert closed is p
    assert closed.exit_price == 108.0
    assert pm.get('ABC') is None
