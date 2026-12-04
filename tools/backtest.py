#!/usr/bin/env python3
"""Synthetic development backtester with fill markout diagnostics.

This is not the official Yubi evaluator. Fill/queue behavior is deliberately
simplified and should be replaced with evaluator rules when they are known.
"""

from __future__ import annotations

import argparse
import math
import random
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from market_maker.adapter import YubiAdapter
from market_maker.adapter.schemas import EventType, MarketEvent
from market_maker.config import Config
from market_maker.strategy.strategy import MarketMakerAgent


@dataclass
class RestingQuote:
    bid_price: float | None
    bid_remaining: int
    ask_price: float | None
    ask_remaining: int


@dataclass
class BacktestResult:
    scenario: str
    seed: int
    events: int
    quotes: int
    fills: int
    buy_fills: int
    sell_fills: int
    filled_quantity: int
    fees: float
    final_inventory: int
    max_abs_inventory: int
    final_equity: float
    net_pnl: float
    max_drawdown_pct: float
    period_sharpe: float
    capacity_limited_trades: int
    markout_summary: dict
    toxicity_stats: dict[str, int]


class MarkoutTracker:
    """Measure signed future-midpoint markout after each simulated fill."""

    HORIZONS = (1, 5, 10)

    def __init__(self):
        self.pending: list[dict[str, Any]] = []
        self.stats = {
            side: {
                horizon: {
                    "fill_records": 0,
                    "quantity": 0,
                    "weighted_markout": 0.0,
                    "weighted_bps": 0.0,
                }
                for horizon in self.HORIZONS
            }
            for side in ("buy", "sell")
        }

    def add_fill(self, tick: int, side: str, fill_price: float, quantity: int):
        if side not in ("buy", "sell"):
            raise ValueError(f"Invalid fill side: {side}")
        if fill_price <= 0 or quantity <= 0:
            return
        self.pending.append({
            "tick": tick,
            "side": side,
            "price": float(fill_price),
            "quantity": int(quantity),
        })

    def observe(self, tick: int, future_mid: float):
        remaining = []
        max_horizon = max(self.HORIZONS)
        for fill in self.pending:
            age = tick - fill["tick"]
            if age <= 0:
                remaining.append(fill)
                continue

            if age in self.HORIZONS:
                side = fill["side"]
                price = fill["price"]
                quantity = fill["quantity"]
                direction = 1.0 if side == "buy" else -1.0
                signed_markout = direction * (future_mid - price)
                signed_bps = signed_markout / price * 10000.0
                bucket = self.stats[side][age]
                bucket["fill_records"] += 1
                bucket["quantity"] += quantity
                bucket["weighted_markout"] += signed_markout * quantity
                bucket["weighted_bps"] += signed_bps * quantity

            if age < max_horizon:
                remaining.append(fill)
        self.pending = remaining

    def summary(self) -> dict:
        result = {"buy": {}, "sell": {}}
        for side in ("buy", "sell"):
            for horizon in self.HORIZONS:
                bucket = self.stats[side][horizon]
                quantity = bucket["quantity"]
                result[side][horizon] = {
                    "fill_records": bucket["fill_records"],
                    "quantity": quantity,
                    "avg_markout": (
                        bucket["weighted_markout"] / quantity if quantity else 0.0
                    ),
                    "avg_bps": (
                        bucket["weighted_bps"] / quantity if quantity else 0.0
                    ),
                }
        return result


def make_market_event(
    rng: random.Random,
    scenario: str,
    timestamp: int,
    mid: float,
    inventory: int,
    cash: float,
):
    """Generate one synthetic top-of-book event and optional trade."""
    if scenario == "normal":
        drift, sigma, buy_probability = 0.0, 0.018, 0.50
    elif scenario == "buy_pressure":
        drift, sigma, buy_probability = 0.003, 0.015, 0.75
    elif scenario == "sell_pressure":
        drift, sigma, buy_probability = -0.003, 0.015, 0.25
    elif scenario == "high_volatility":
        drift, sigma, buy_probability = 0.0, 0.060, 0.50
    else:
        raise ValueError(f"Unknown scenario: {scenario}")

    mid = max(1.0, mid + drift + rng.gauss(0.0, sigma))
    half_spread = rng.uniform(0.045, 0.075)
    bids = [{"price": mid - half_spread, "size": rng.randint(5, 20)}]
    asks = [{"price": mid + half_spread, "size": rng.randint(5, 20)}]
    trades = []

    if rng.random() < 0.45:
        is_buy = rng.random() < buy_probability
        trade_size = rng.randint(1, 10)
        trade_price = mid + 0.05 if is_buy else mid - 0.05
        trades.append({"price": trade_price, "size": trade_size, "is_buy": is_buy})

    event = MarketEvent(
        event_type=EventType.BOOK_UPDATE,
        timestamp=timestamp,
        symbol="SIM",
        bid_levels=bids,
        ask_levels=asks,
        trades=trades,
        inventory=inventory,
        cash=cash,
    )
    return event, mid


def run_backtest(
    scenario: str,
    events: int = 2000,
    seed: int = 7,
    initial_cash: float = 10000.0,
    fee_rate: float = 0.0001,
    queue_participation: float = 0.25,
) -> BacktestResult:
    if events < 2:
        raise ValueError("Events must be at least 2")
    if not 0.0 <= queue_participation <= 1.0:
        raise ValueError("Queue participation must be between 0 and 1")
    if fee_rate < 0.0:
        raise ValueError("Fee rate cannot be negative")

    rng = random.Random(seed)
    config = Config()
    adapter = YubiAdapter(config)
    agent = MarketMakerAgent(config, adapter)

    inventory = 0
    cash = initial_cash
    mid = 100.0
    resting: RestingQuote | None = None

    quote_count = 0
    fill_count = 0
    buy_fills = 0
    sell_fills = 0
    filled_quantity = 0
    fees_paid = 0.0
    max_abs_inventory = 0
    capacity_limited_trades = 0

    equity_history = [initial_cash]
    peak_equity = initial_cash
    max_drawdown = 0.0
    markout_tracker = MarkoutTracker()

    for tick in range(events):
        timestamp = (tick + 1) * 10
        event, mid = make_market_event(
            rng, scenario, timestamp, mid, inventory, cash
        )

        # Observe existing fills against the new midpoint before registering
        # any fills from this event, avoiding look-ahead.
        markout_tracker.observe(tick, mid)

        # Execute the quote generated on the previous event.
        if resting is not None:
            for trade in event.trades:
                size = int(trade["size"])
                is_buy = bool(trade.get("is_buy", False))

                if is_buy and resting.ask_price is not None and resting.ask_remaining > 0:
                    crosses = float(trade["price"]) >= resting.ask_price
                    side = "sell"
                    available = resting.ask_remaining
                    order_price = resting.ask_price
                elif not is_buy and resting.bid_price is not None and resting.bid_remaining > 0:
                    crosses = float(trade["price"]) <= resting.bid_price
                    side = "buy"
                    available = resting.bid_remaining
                    order_price = resting.bid_price
                else:
                    continue

                if not crosses:
                    continue

                simulated_volume = int(math.floor(size * queue_participation))
                if simulated_volume <= 0:
                    continue

                if side == "buy":
                    capacity = max(0, config.max_inventory - inventory - 1)
                else:
                    capacity = max(0, inventory + config.max_inventory - 1)

                if capacity <= 0:
                    capacity_limited_trades += 1
                    continue

                quantity = min(available, simulated_volume, capacity)
                if quantity <= 0 or order_price is None:
                    continue
                if quantity < min(available, simulated_volume):
                    capacity_limited_trades += 1

                fee = abs(order_price * quantity) * fee_rate
                fill = {
                    "order_id": f"sim-{tick}-{side}",
                    "side": side,
                    "price": order_price,
                    "quantity": quantity,
                    "timestamp": timestamp,
                    "fee": fee,
                }
                agent.handle_fill(fill)
                inventory = agent.position.inventory
                cash = agent.position.cash

                fees_paid += fee
                fill_count += 1
                filled_quantity += quantity
                markout_tracker.add_fill(tick, side, order_price, quantity)

                if side == "buy":
                    buy_fills += 1
                    resting.bid_remaining = max(0, resting.bid_remaining - quantity)
                else:
                    sell_fills += 1
                    resting.ask_remaining = max(0, resting.ask_remaining - quantity)

        event.inventory = inventory
        event.cash = cash
        action = agent.process_event(event)
        quote_count += 1

        if action is not None and action.action_type == "quote":
            resting = RestingQuote(
                bid_price=action.bid_price,
                bid_remaining=max(0, int(action.bid_size or 0)),
                ask_price=action.ask_price,
                ask_remaining=max(0, int(action.ask_size or 0)),
            )
        else:
            resting = None

        inventory = agent.position.inventory
        cash = agent.position.cash
        max_abs_inventory = max(max_abs_inventory, abs(inventory))

        equity = cash + inventory * mid
        equity_history.append(equity)
        peak_equity = max(peak_equity, equity)
        if peak_equity > 0:
            max_drawdown = max(max_drawdown, (peak_equity - equity) / peak_equity)

    final_equity = cash + inventory * mid
    net_pnl = final_equity - initial_cash

    returns = [
        (current - previous) / abs(previous)
        for previous, current in zip(equity_history, equity_history[1:])
        if previous != 0
    ]
    if len(returns) >= 2:
        mean_return = statistics.fmean(returns)
        std_return = statistics.pstdev(returns)
        period_sharpe = mean_return / std_return if std_return > 0 else 0.0
    else:
        period_sharpe = 0.0

    return BacktestResult(
        scenario=scenario,
        seed=seed,
        events=events,
        quotes=quote_count,
        fills=fill_count,
        buy_fills=buy_fills,
        sell_fills=sell_fills,
        filled_quantity=filled_quantity,
        fees=fees_paid,
        final_inventory=inventory,
        max_abs_inventory=max_abs_inventory,
        final_equity=final_equity,
        net_pnl=net_pnl,
        max_drawdown_pct=max_drawdown * 100.0,
        period_sharpe=period_sharpe,
        capacity_limited_trades=capacity_limited_trades,
        markout_summary=markout_tracker.summary(),
        toxicity_stats=agent.toxicity.stats_snapshot(),
    )


def print_markout_summary(summary: dict):
    print("\n  MARKOUT ANALYSIS (positive = favorable, negative = adverse)")
    print(
        f"  {'Side':<8}{'Horizon':<12}{'Fills':>9}{'Quantity':>11}"
        f"{'Avg BPS':>12}{'Avg Markout':>16}"
    )
    print("  " + "-" * 68)

    for side in ("buy", "sell"):
        for horizon in MarkoutTracker.HORIZONS:
            row = summary[side][horizon]
            quantity = row["quantity"]
            if not quantity:
                avg_bps = "N/A"
                avg_markout = "N/A"
            else:
                avg_bps = f"{row['avg_bps']:.4f}"
                avg_markout = f"{row['avg_markout']:.6f}"
            print(
                f"  {side.upper():<8}{horizon:>3} events{'':<5}"
                f"{row['fill_records']:>9}{quantity:>11}"
                f"{avg_bps:>12}{avg_markout:>16}"
            )


def main():
    parser = argparse.ArgumentParser(
        description="Yubi market-making backtest with markout analysis"
    )
    parser.add_argument("--events", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--fee-rate", type=float, default=0.0001)
    parser.add_argument("--queue-participation", type=float, default=0.25)
    parser.add_argument(
        "--scenario",
        choices=["all", "normal", "buy_pressure", "sell_pressure", "high_volatility"],
        default="all",
    )
    args = parser.parse_args()

    scenarios = ["normal", "buy_pressure", "sell_pressure", "high_volatility"]
    if args.scenario != "all":
        scenarios = [args.scenario]

    print("\n" + "=" * 85)
    print("YUBI MARKET-MAKING AGENT - BACKTEST WITH MARKOUT")
    print("=" * 85)
    print(f"Events: {args.events}")
    print(f"Fee rate: {args.fee_rate:.5%}")
    print(f"Queue participation: {args.queue_participation:.0%}")
    print("\nNOTE: Synthetic development evaluation, not the official Yubi evaluator.")

    header = (
        f"\n{'Scenario':<18}{'Fills':>8}{'Qty':>8}{'Net P&L':>12}"
        f"{'Fees':>10}{'Max DD':>10}{'Max Inv':>10}{'Final Inv':>11}{'Sharpe*':>10}"
    )
    print(header)
    print("-" * len(header))

    for index, scenario in enumerate(scenarios):
        result = run_backtest(
            scenario=scenario,
            events=args.events,
            seed=args.seed + index,
            fee_rate=args.fee_rate,
            queue_participation=args.queue_participation,
        )
        print(
            f"{result.scenario:<18}{result.fills:>8}{result.filled_quantity:>8}"
            f"{result.net_pnl:>12.4f}{result.fees:>10.4f}"
            f"{result.max_drawdown_pct:>9.3f}%{result.max_abs_inventory:>10}"
            f"{result.final_inventory:>11}{result.period_sharpe:>10.4f}"
        )
        if result.capacity_limited_trades:
            print(f"  Capacity-limited trade attempts: {result.capacity_limited_trades}")
        print_markout_summary(result.markout_summary)
        active_triggers = {
            key: value for key, value in result.toxicity_stats.items()
            if key != "evaluations" and value
        }
        print(f"\n  TOXICITY CONTROLLER: {active_triggers or 'no triggers'}")

    print("\n" + "=" * 85)
    print("Markout is measured against future midpoint at 1, 5 and 10 subsequent events.")
    print("Markout is gross of fees; fees are reported separately.")
    print("The final 10 events may not have complete 10-event markout observations.")
    print("*Sharpe is an unannualized per-event ratio.")
    print("Results depend on synthetic assumptions and do not establish real-world profitability.")


if __name__ == "__main__":
    main()
