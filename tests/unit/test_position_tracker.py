import pytest

from market_maker.market.position_tracker import PositionTracker


def test_fill_updates_inventory_cash_and_fee():
    tracker = PositionTracker(max_position=100)
    assert tracker.record_fill("o1", "buy", 100.0, 2, 1, fee=0.1, fill_id="f1")
    assert tracker.inventory == 2
    assert tracker.cash == pytest.approx(-200.1)


def test_duplicate_fill_id_does_not_change_account_twice():
    tracker = PositionTracker()
    assert tracker.record_fill("o1", "buy", 100.0, 2, 1, fill_id="unique")
    assert not tracker.record_fill("o1", "buy", 100.0, 2, 1, fill_id="unique")
    assert tracker.inventory == 2
    assert tracker.cash == -200.0
    assert tracker.duplicate_fills == 1


def test_missing_account_snapshot_does_not_reset_state():
    tracker = PositionTracker()
    tracker.record_fill("o1", "buy", 100.0, 1, 1)
    tracker.update_from_event(inventory=None, cash=None)
    assert tracker.inventory == 1
    assert tracker.cash == -100.0


def test_partial_snapshot_updates_only_supplied_field():
    tracker = PositionTracker()
    tracker.update_from_event(inventory=3, cash=None)
    assert tracker.inventory == 3
    assert tracker.cash == 0.0


def test_invalid_fill_is_rejected():
    tracker = PositionTracker()
    with pytest.raises(ValueError):
        tracker.record_fill("o1", "buy", 0.0, 1, 1)
