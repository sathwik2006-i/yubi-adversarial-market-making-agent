#!/usr/bin/env python3
"""Run a reproducible scenario/seed matrix and write a CSV summary."""

from __future__ import annotations

import argparse
import csv
import statistics
from pathlib import Path

from backtest import MarkoutTracker, run_backtest

DEFAULT_SCENARIOS = [
    "normal",
    "buy_pressure",
    "sell_pressure",
    "high_volatility",
]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run multi-seed Yubi agent robustness tests."
    )
    parser.add_argument("--events", type=int, default=5000)
    parser.add_argument("--seeds", type=int, nargs="+", default=[1, 7, 21, 42, 100])
    parser.add_argument(
        "--scenarios",
        nargs="+",
        choices=DEFAULT_SCENARIOS,
        default=DEFAULT_SCENARIOS,
    )
    parser.add_argument("--fee-rate", type=float, default=0.0001)
    parser.add_argument("--queue-participation", type=float, default=0.25)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("output/robustness_results.csv"),
    )
    args = parser.parse_args()

    if args.events < 2:
        parser.error("--events must be at least 2")
    if args.fee_rate < 0:
        parser.error("--fee-rate cannot be negative")
    if not 0 <= args.queue_participation <= 1:
        parser.error("--queue-participation must be between 0 and 1")

    rows = []
    total = len(args.seeds) * len(args.scenarios)
    run_number = 0

    for scenario in args.scenarios:
        for seed in args.seeds:
            run_number += 1
            print(
                f"[{run_number}/{total}] scenario={scenario}, seed={seed}",
                flush=True,
            )
            result = run_backtest(
                scenario=scenario,
                events=args.events,
                seed=seed,
                fee_rate=args.fee_rate,
                queue_participation=args.queue_participation,
            )

            row = {
                "scenario": result.scenario,
                "seed": result.seed,
                "events": result.events,
                "fills": result.fills,
                "buy_fills": result.buy_fills,
                "sell_fills": result.sell_fills,
                "filled_quantity": result.filled_quantity,
                "fees": result.fees,
                "net_pnl": result.net_pnl,
                "max_drawdown_pct": result.max_drawdown_pct,
                "max_abs_inventory": result.max_abs_inventory,
                "final_inventory": result.final_inventory,
                "period_sharpe": result.period_sharpe,
                **{f"toxicity_{key}": value for key, value in result.toxicity_stats.items()},
            }

            for side in ("buy", "sell"):
                for horizon in MarkoutTracker.HORIZONS:
                    markout = result.markout_summary[side][horizon]
                    row[f"{side}_markout_{horizon}_bps"] = markout["avg_bps"]
                    row[f"{side}_markout_{horizon}_qty"] = markout["quantity"]

            rows.append(row)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(rows[0].keys()) if rows else []
    with args.output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print("\nSCENARIO SUMMARY")
    print(
        f"{'Scenario':<18}{'Runs':>6}{'Avg P&L':>14}"
        f"{'Profitable':>13}{'Avg Max DD':>14}{'Avg Max Inv':>14}"
    )
    print("-" * 79)

    for scenario in args.scenarios:
        group = [row for row in rows if row["scenario"] == scenario]
        pnls = [row["net_pnl"] for row in group]
        drawdowns = [row["max_drawdown_pct"] for row in group]
        inventories = [row["max_abs_inventory"] for row in group]
        profitable = sum(pnl > 0 for pnl in pnls)

        print(
            f"{scenario:<18}{len(group):>6}"
            f"{statistics.fmean(pnls):>14.4f}"
            f"{(str(profitable) + '/' + str(len(group))):>13}"
            f"{statistics.fmean(drawdowns):>13.3f}%"
            f"{statistics.fmean(inventories):>14.2f}"
        )

        for side in ("buy", "sell"):
            for horizon in MarkoutTracker.HORIZONS:
                values = [row[f"{side}_markout_{horizon}_bps"] for row in group]
                print(
                    f"  {side.upper():<5} {horizon:>2}-event average markout: "
                    f"{statistics.fmean(values):+.4f} bps"
                )

    print(f"\nCSV report written to: {args.output.resolve()}")
    print("Synthetic research results only; not official evaluator results.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
