"""Integration tests for full agent flow."""

import pytest
from market_maker.config import Config
from market_maker.adapter import YubiAdapter
from market_maker.strategy.strategy import MarketMakerAgent
from market_maker.adapter.schemas import MarketEvent, EventType


def test_full_quote_generation():
    """Test complete quote generation from event to response."""
    config = Config()
    adapter = YubiAdapter(config)

    # Create mock event
    event = MarketEvent(
        event_type=EventType.BOOK_UPDATE,
        timestamp=1000,
        symbol="YUBI",
        bid_levels=[{"price": 100.0, "size": 10}],
        ask_levels=[{"price": 101.0, "size": 10}],
        inventory=0,
        cash=10000.0,
        trades=[]
    )

    # Create agent
    agent = MarketMakerAgent(config, adapter)

    # Generate quote
    action = agent.process_event(event)

    assert action is not None
    assert action.action_type == "quote"
    assert action.bid_price is not None
    assert action.ask_price is not None
    assert action.bid_price < action.ask_price


def test_inventory_response():
    """Test that quotes adjust to inventory position."""
    config = Config()
    adapter = YubiAdapter(config)

    event = MarketEvent(
        event_type=EventType.BOOK_UPDATE,
        timestamp=1000,
        symbol="YUBI",
        bid_levels=[{"price": 100.0, "size": 10}],
        ask_levels=[{"price": 101.0, "size": 10}],
        inventory=90,  # Near hard limit
        cash=10000.0,
        trades=[]
    )

    agent = MarketMakerAgent(config, adapter)
    action = agent.process_event(event)

    # Should have reduced bid size due to inventory
    assert action.bid_size < action.ask_size


def test_risk_gate_bypass():
    """Test that risk gate prevents unsafe quotes."""
    from market_maker.risk.risk_manager import RiskManager

    config = Config()
    risk = RiskManager(config.max_inventory, config.soft_inventory_limit, config.max_order_size)

    # Try to create quote that breaches hard limit
    is_valid, reason = risk.check_quote(100.0, 60, 101.0, 60, 90, 100.5)
    assert not is_valid
    assert "Hard inventory limit" in reason

def test_agent_integrates_directional_toxicity_controller():
    config = Config()
    adapter = YubiAdapter(config)
    agent = MarketMakerAgent(config, adapter)

    action = None
    for timestamp in range(1, 7):
        event = MarketEvent(
            event_type=EventType.BOOK_UPDATE,
            timestamp=timestamp,
            symbol="YUBI",
            bid_levels=[{"price": 100.0, "size": 10}],
            ask_levels=[{"price": 100.1, "size": 10}],
            inventory=0,
            cash=10000.0,
            trades=[{"price": 100.1, "size": 10, "is_buy": True}],
        )
        action = agent.process_event(event)

    assert action is not None
    assert action.action_type == "quote"
    assert action.ask_size == 0
    assert agent.toxicity.stats_snapshot()["directional_buy_pressure"] >= 1


def test_agent_session_drawdown_breaker_blocks_both_quote_sides():
    config = Config()
    adapter = YubiAdapter(config)
    agent = MarketMakerAgent(config, adapter)

    first_event = MarketEvent(
        event_type=EventType.BOOK_UPDATE,
        timestamp=1,
        symbol="YUBI",
        bid_levels=[{"price": 100.0, "size": 10}],
        ask_levels=[{"price": 100.1, "size": 10}],
        inventory=0,
        cash=10000.0,
        trades=[],
    )
    agent.process_event(first_event)

    drawdown_event = MarketEvent(
        event_type=EventType.BOOK_UPDATE,
        timestamp=2,
        symbol="YUBI",
        bid_levels=[{"price": 100.0, "size": 10}],
        ask_levels=[{"price": 100.1, "size": 10}],
        inventory=0,
        cash=8900.0,
        trades=[],
    )
    action = agent.process_event(drawdown_event)

    assert action is not None
    assert action.action_type == "quote"
    assert action.bid_size == 0
    assert action.ask_size == 0
    assert agent.toxicity.stats_snapshot()["drawdown_halt"] == 1
