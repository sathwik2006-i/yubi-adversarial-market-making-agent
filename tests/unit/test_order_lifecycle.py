import pytest

from market_maker.execution.order_manager import OrderManager


def test_order_ack_and_partial_then_full_fill():
    manager = OrderManager()
    order_id = manager.submit("buy", 100.0, 10, timestamp=1)
    assert manager.acknowledge(order_id, accepted=True, timestamp=2)
    first = manager.fill(order_id, 4, 100.0, timestamp=3, fill_id="f1")
    assert first["remaining"] == 6
    assert manager.get_order(order_id).status == "partially_filled"
    second = manager.fill(order_id, 6, 100.0, timestamp=4, fill_id="f2")
    assert second["remaining"] == 0
    assert manager.get_order(order_id).status == "filled"


def test_duplicate_fill_id_is_idempotent():
    manager = OrderManager()
    order_id = manager.submit("sell", 101.0, 10)
    manager.acknowledge(order_id)
    first = manager.fill(order_id, 2, 101.0, timestamp=5, fill_id="exec-1")
    duplicate = manager.fill(order_id, 2, 101.0, timestamp=5, fill_id="exec-1")
    assert first is not None and not first["duplicate"]
    assert duplicate is not None and duplicate["duplicate"]
    assert manager.get_order(order_id).cumulative_filled == 2
    assert manager.stats_snapshot()["duplicate_fills"] == 1


def test_overfill_is_rejected_without_mutating_order():
    manager = OrderManager()
    order_id = manager.submit("buy", 100.0, 5)
    manager.acknowledge(order_id)
    assert manager.fill(order_id, 6, 100.0, timestamp=1) is None
    order = manager.get_order(order_id)
    assert order.remaining == 5
    assert order.cumulative_filled == 0


def test_cancel_request_requires_acknowledgement():
    manager = OrderManager()
    order_id = manager.submit("sell", 101.0, 5)
    manager.acknowledge(order_id)
    assert manager.request_cancel(order_id, timestamp=3)
    assert manager.get_order(order_id).status == "cancel_pending"
    assert manager.acknowledge_cancel(order_id, accepted=False, timestamp=4)
    assert manager.get_order(order_id).status == "open"
    assert manager.request_cancel(order_id, timestamp=5)
    assert manager.acknowledge_cancel(order_id, accepted=True, timestamp=6)
    assert manager.get_order(order_id).status == "cancelled"


def test_rejected_order_is_terminal():
    manager = OrderManager()
    order_id = manager.submit("buy", 100.0, 5)
    assert manager.acknowledge(order_id, accepted=False)
    assert manager.get_order(order_id).status == "rejected"
    assert manager.fill(order_id, 1, 100.0, timestamp=1) is None


def test_external_fill_can_register_order_when_side_is_present():
    manager = OrderManager()
    result = manager.fill(
        "venue-42", 3, 99.5, timestamp=10,
        side="buy", fill_id="trade-42", allow_external=True,
    )
    assert result is not None
    assert result["side"] == "buy"
    assert manager.get_order("venue-42").external is True
    assert manager.get_order("venue-42").status == "filled"


def test_external_fill_without_side_is_rejected():
    manager = OrderManager()
    assert manager.fill(
        "unknown", 1, 100.0, timestamp=1, allow_external=True
    ) is None


def test_order_validation_rejects_invalid_values():
    manager = OrderManager()
    with pytest.raises(ValueError):
        manager.submit("buy", float("nan"), 1)
    with pytest.raises(ValueError):
        manager.submit("hold", 100.0, 1)


def test_external_partial_fill_uses_reported_remaining_quantity():
    manager = OrderManager()
    first = manager.fill(
        "venue-partial", 2, 100.0, timestamp=10,
        fill_id="partial-1", side="buy", allow_external=True,
        external_remaining=3,
    )
    assert first is not None
    assert manager.get_order("venue-partial").remaining == 3
    second = manager.fill(
        "venue-partial", 3, 100.1, timestamp=11,
        fill_id="partial-2", side="buy", allow_external=True,
    )
    assert second is not None
    assert manager.get_order("venue-partial").status == "filled"


def test_partial_fill_during_cancel_pending_keeps_cancel_pending_state():
    manager = OrderManager()
    order_id = manager.submit("buy", 100.0, 10)
    manager.acknowledge(order_id)
    assert manager.request_cancel(order_id, timestamp=2)
    result = manager.fill(order_id, 3, 100.0, timestamp=3, fill_id="race-fill")
    assert result is not None
    assert manager.get_order(order_id).status == "cancel_pending"
    assert manager.get_order(order_id).remaining == 7
    assert manager.acknowledge_cancel(order_id, accepted=False, timestamp=4)
    assert manager.get_order(order_id).status == "partially_filled"
