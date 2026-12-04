#!/usr/bin/env python3
"""Demo harness: runs a simulated trading session through the agent."""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from market_maker.config import Config
from market_maker.adapter import YubiAdapter
from market_maker.strategy.strategy import MarketMakerAgent
from market_maker.adapter.schemas import MarketEvent, EventType


def run_demo():
    config = Config()
    adapter = YubiAdapter(config)
    agent = MarketMakerAgent(config, adapter)

    print("=" * 60)
    print("YUBI MARKET-MAKING AGENT - DEMO SESSION")
    print("=" * 60)
    print()

    # Simulated market events
    events = [
        # Normal balanced flow
        MarketEvent(
            event_type=EventType.BOOK_UPDATE, timestamp=1000, symbol="YUBI",
            bid_levels=[{"price": 100.0, "size": 20}],
            ask_levels=[{"price": 101.0, "size": 20}],
            inventory=0, cash=10000.0, trades=[],
        ),
        # Buy pressure - ask side exposed
        MarketEvent(
            event_type=EventType.BOOK_UPDATE, timestamp=2000, symbol="YUBI",
            bid_levels=[{"price": 100.0, "size": 10}],
            ask_levels=[{"price": 101.5, "size": 10}],
            inventory=0, cash=10000.0, trades=[{"size": 15, "is_buy": True}],
        ),
        # Sell pressure - bid side exposed
        MarketEvent(
            event_type=EventType.BOOK_UPDATE, timestamp=3000, symbol="YUBI",
            bid_levels=[{"price": 99.5, "size": 10}],
            ask_levels=[{"price": 101.0, "size": 10}],
            inventory=10, cash=9850.0, trades=[{"size": 10, "is_buy": False}],
        ),
        # Long inventory near hard limit
        MarketEvent(
            event_type=EventType.BOOK_UPDATE, timestamp=4000, symbol="YUBI",
            bid_levels=[{"price": 99.0, "size": 20}],
            ask_levels=[{"price": 100.0, "size": 20}],
            inventory=95, cash=9750.0, trades=[{"size": 20, "is_buy": False}],
        ),
        # Empty book edge case
        MarketEvent(
            event_type=EventType.BOOK_UPDATE, timestamp=5000, symbol="YUBI",
            bid_levels=[], ask_levels=[],
            inventory=90, cash=9700.0, trades=[],
        ),
    ]

    for i, event in enumerate(events, 1):
        print(f"--- Event {i}: t={event.timestamp} ---")
        action = agent.process_event(event)

        if action and action.action_type == "quote":
            print(f"  Action: {action.action_type}")
            if action.bid_price is not None:
                print(f"  Bid:  {action.bid_price:.3f} x {action.bid_size}")
            else:
                print(f"  Bid:  unavailable x {action.bid_size}")
            if action.ask_price is not None:
                print(f"  Ask:  {action.ask_price:.3f} x {action.ask_size}")
            else:
                print(f"  Ask:  unavailable x {action.ask_size}")
            print(f"  Inventory: {event.inventory}, Cash: ${event.cash:.2f}")
        elif action and action.action_type == "cancel":
            print(f"  Action: cancel order {action.order_id}")
        else:
            print("  Action: no_action")

        print()

    # Fill demonstration
    print("=" * 60)
    print("FILL DEMONSTRATION")
    print("=" * 60)
    agent.handle_fill({
        "order_id": "o1",
        "side": "buy",
        "price": 100.0,
        "quantity": 10,
        "timestamp": 6000,
        "fee": 0.05,
    })
    agent.handle_fill({
        "order_id": "o2",
        "side": "sell",
        "price": 101.0,
        "quantity": 5,
        "timestamp": 6001,
        "fee": 0.05,
    })
    print(f"After fills: Inventory={agent.position.inventory}, Cash=${agent.position.cash:.2f}")
    print(f"Fills recorded: {len(agent.position.fills)}")

    print()
    print("=" * 60)
    print("DEMO COMPLETE - Agent operational")
    print("=" * 60)


if __name__ == "__main__":
    run_demo()