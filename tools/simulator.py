#!/usr/bin/env python3
"""Simple simulator for local testing (not part of Yubi submission)."""

import json
import random
from typing import List, Dict, Any


class SimpleSimulator:
    """A basic order book simulator for development."""

    def __init__(self, initial_price: float = 100.0, inventory: int = 0):
        self.price = initial_price
        self.inventory = inventory
        self.cash = 10000.0
        self.t = 0

    def generate_event(self) -> Dict[str, Any]:
        """Generate a random market event."""
        self.t += random.randint(1, 10)

        # Price movement
        spread = 0.1 + 0.1 * abs(self.inventory) / 100
        mid = self.price + random.gauss(0, 0.01)

        # Random spread
        half_spread = spread + random.uniform(0, spread)

        bids = [{"price": mid - half_spread, "size": random.randint(5, 20)}]
        asks = [{"price": mid + half_spread, "size": random.randint(5, 20)}]

        # Sometimes add trades
        trades = []
        if random.random() < 0.3:
            is_buy = random.random() > 0.5
            size = random.randint(1, 10)
            price = mid + (0.05 if is_buy else -0.05)
            trades.append({
                "price": price,
                "size": size,
                "is_buy": is_buy
            })

        return {
            "type": "book_update",
            "timestamp": self.t,
            "symbol": "SIM",
            "bids": bids,
            "asks": asks,
            "trades": trades,
            "inventory": self.inventory,
            "cash": self.cash
        }


def main():
    """Run simulator and output events to stdout."""
    sim = SimpleSimulator()

    print("Starting simple simulator...")
    print("Send events to the agent via stdin or process directly.", file=None)

    for _ in range(100):
        event = sim.generate_event()
        print(json.dumps(event), flush=True)


if __name__ == "__main__":
    main()