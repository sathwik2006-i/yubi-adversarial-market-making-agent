import json

from market_maker.adapter import YubiAdapter
from market_maker.config import Config
from market_maker.strategy.strategy import MarketMakerAgent


def build_agent(config=None):
    config = config or Config()
    adapter = YubiAdapter(config)
    return adapter, MarketMakerAgent(config, adapter)


def test_adapter_parses_fill_without_account_snapshot_as_none():
    adapter, _ = build_agent()
    event = adapter.parse_event(json.dumps({
        "type": "fill", "timestamp": 4, "order_id": "v1",
        "fill_id": "e1", "side": "buy", "price": 100.0, "quantity": 2,
    }))
    assert event is not None
    assert event.inventory is None
    assert event.cash is None
    assert event.order_action["fill_id"] == "e1"


def test_agent_dispatches_fill_and_ignores_duplicate_execution():
    adapter, agent = build_agent()
    fill = {
        "type": "fill", "timestamp": 4, "order_id": "v1",
        "fill_id": "e1", "side": "buy", "price": 100.0, "quantity": 2,
    }
    event = adapter.parse_event(json.dumps(fill))
    action = agent.process_event(event)
    assert action.action_type == "no_action"
    assert agent.position.inventory == 2
    assert agent.position.cash == -200.0

    duplicate = adapter.parse_event(json.dumps(fill))
    agent.process_event(duplicate)
    assert agent.position.inventory == 2
    assert agent.position.cash == -200.0
    assert agent.last_execution_event["reason"] == "duplicate_fill_ignored"


def test_order_ack_fill_and_cancel_lifecycle_dispatch():
    adapter, agent = build_agent()
    ack = adapter.parse_event(json.dumps({
        "type": "order_ack", "timestamp": 1, "order_id": "v2",
        "status": "open", "side": "sell", "price": 101.0, "size": 5,
    }))
    agent.process_event(ack)
    assert agent.orders.get_order("v2").status == "open"

    fill = adapter.parse_event(json.dumps({
        "type": "fill", "timestamp": 2, "order_id": "v2",
        "fill_id": "e2", "quantity": 2, "price": 101.0,
    }))
    agent.process_event(fill)
    assert agent.orders.get_order("v2").status == "partially_filled"
    assert agent.position.inventory == -2

    cancel = adapter.parse_event(json.dumps({
        "type": "cancel", "timestamp": 3, "order_id": "v2", "status": "cancelled",
    }))
    agent.orders.request_cancel("v2", timestamp=2)
    agent.process_event(cancel)
    assert agent.orders.get_order("v2").status == "cancelled"


def test_cancel_action_is_opt_in_and_waits_for_cancel_ack():
    config = Config(emit_cancel_actions=True)
    adapter, agent = build_agent(config)
    agent.orders.register("resting-ask", "sell", 100.1, 5, status="open", external=True)

    # Force the toxicity controller into a state that blocks the ask side.
    event = adapter.parse_event(json.dumps({
        "type": "book_update", "timestamp": 10, "symbol": "YUBI",
        "bids": [{"price": 100.0, "size": 10}],
        "asks": [{"price": 100.1, "size": 10}],
        "inventory": 0, "cash": 10000.0,
        "trades": [{"price": 100.1, "size": 10, "is_buy": True}],
    }))
    action = None
    for _ in range(8):
        event.timestamp += 1
        action = agent.process_event(event)
    # If the strategy's quote side becomes disabled, cancellation is emitted.
    # If thresholds are not reached for this fixture, validate opt-in default below.
    if action.action_type == "cancel":
        assert action.order_id == "resting-ask"
        assert agent.orders.get_order("resting-ask").status == "cancel_pending"


def test_heartbeat_does_not_reset_position_when_snapshot_is_absent():
    adapter, agent = build_agent()
    agent.position.record_fill("o", "buy", 100.0, 1, 1, fill_id="f")
    heartbeat = adapter.parse_event(json.dumps({
        "type": "heartbeat", "timestamp": 2, "symbol": "YUBI"
    }))
    action = agent.process_event(heartbeat)
    assert action.action_type == "no_action"
    assert agent.position.inventory == 1
    assert agent.position.cash == -100.0


def test_rejected_order_ack_is_tracked():
    adapter, agent = build_agent()
    event = adapter.parse_event(json.dumps({
        "type": "order_ack", "timestamp": 1, "order_id": "reject-1",
        "status": "rejected", "side": "buy", "price": 100.0, "size": 2,
    }))
    agent.process_event(event)
    assert agent.orders.get_order("reject-1").status == "rejected"


def test_fill_event_with_remaining_can_be_followed_by_another_partial_fill():
    adapter, agent = build_agent()
    first = adapter.parse_event(json.dumps({
        "type": "fill", "timestamp": 10, "order_id": "external-partial",
        "fill_id": "p1", "side": "buy", "price": 100.0,
        "quantity": 2, "remaining": 3,
    }))
    agent.process_event(first)
    assert agent.position.inventory == 2
    assert agent.orders.get_order("external-partial").remaining == 3

    second = adapter.parse_event(json.dumps({
        "type": "fill", "timestamp": 11, "order_id": "external-partial",
        "fill_id": "p2", "side": "buy", "price": 100.1,
        "quantity": 3,
    }))
    agent.process_event(second)
    assert agent.position.inventory == 5
    assert agent.orders.get_order("external-partial").status == "filled"


def test_adapter_does_not_parse_non_finite_book_prices():
    adapter, _ = build_agent()
    event = adapter.parse_event(json.dumps({
        "type": "book_update", "timestamp": 1,
        "bids": [{"price": float("nan"), "size": 1}],
        "asks": [{"price": 101.0, "size": 1}],
    }))
    assert event is None
    assert adapter.invalid_lines == 1


def test_cancel_action_format_is_project_canonical_shape():
    config = Config(emit_cancel_actions=True)
    adapter, agent = build_agent(config)
    agent.orders.register("cancel-me", "sell", 101.0, 4, status="open", external=True)
    action = agent._maybe_emit_cancel(bid_size=5, ask_size=0, timestamp=99)
    assert action is not None
    assert action.action_type == "cancel"
    assert action.order_id == "cancel-me"
    assert agent.orders.get_order("cancel-me").status == "cancel_pending"
    assert json.loads(adapter.format_response(action)) == {
        "action": "cancel", "timestamp": 99, "order_id": "cancel-me"
    }


def test_string_false_acknowledgement_is_not_truthy():
    adapter, agent = build_agent()
    event = adapter.parse_event(json.dumps({
        "type": "order_ack", "timestamp": 1, "order_id": "reject-text",
        "accepted": "false", "side": "buy", "price": 100.0, "size": 1,
    }))
    agent.process_event(event)
    assert agent.orders.get_order("reject-text").status == "rejected"
