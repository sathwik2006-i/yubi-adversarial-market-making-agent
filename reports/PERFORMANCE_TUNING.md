# Performance tuning record — Problem 3

## Motivation

The archived benchmark showed losses under persistent directional pressure and poor 10-event markouts on the exposed quote side. The original feature engine's event-only `trade_imbalance` returned zero on no-trade events, so short gaps erased recent directional information. The strategy also needed to widen more selectively when rolling trade flow remained one-sided.

## Changes in the current candidate

1. `FeatureEngine` maintains a 20-event deque of `(buy_volume, sell_volume)` pairs and emits volume-weighted rolling imbalance:

   `(rolling_buy_volume - rolling_sell_volume) / (rolling_buy_volume + rolling_sell_volume)`

   The current-event statistic remains available as `trade_imbalance_event`; older observations expire after 20 events.
2. The strategy conditionally widens its base half-spread by 1.5× when the absolute rolling trade-imbalance signal is at least 0.40.
3. The toxicity controller uses defensive flow/volatility/VPIN controls. In high volatility, the current configuration suppresses almost all quote activity. A minimum one-unit reduce-only quote is preserved when a position can be safely reduced.

These parameters were chosen using the included synthetic generator only. They are not claimed to be optimal for the official venue.

## Experimental setup

- Initial cash: 10,000
- Events per run: 5,000
- Fee assumption: 0.0001 (1 bp of traded notional)
- Queue participation approximation: 25%
- Scenarios: normal, buy pressure, sell pressure, high volatility
- Initial tuning seeds: 1, 7, 21, 42, 100
- Additional validation seeds: 2, 3, 11, 17, 99
- Untouched holdout seeds: 5, 13, 33, 77, 123
- Total current-candidate matrix: 60 scenario/seed runs

The full matrix is in `optimized_combined_60_runs.csv`; the untouched holdout is separately available in `optimized_holdout_5000.csv`.

## Current-candidate results

| Scenario | Runs | Mean net P&L | Positive runs | Mean max drawdown | Mean max inventory | Mean fills |
|---|---:|---:|---:|---:|---:|---:|
| normal | 15 | -43.01 | 0/15 | 0.435% | 13.33 | 1100.40 |
| buy pressure | 15 | +171.68 | 15/15 | 0.038% | 26.93 | 587.07 |
| sell pressure | 15 | +183.56 | 15/15 | 0.044% | 27.07 | 577.47 |
| high volatility | 15 | -0.44 | 4/15 | 0.042% | 1.27 | 1.53 |

Across the 60 current-candidate runs, average net P&L was **+77.95**, median was **+58.40**, and **34/60** runs were positive.

The untouched five-seed holdout (20 runs) averaged +79.07 net P&L overall, with 12/20 positive. In that holdout, normal averaged -41.90 (0/5 positive), buy pressure +184.96 (5/5), sell pressure +173.27 (5/5), and high volatility -0.05 (2/5).

For a same-seed five-seed comparison against the archived baseline, the current candidate averaged -44.31 in normal markets, +166.26 in buy pressure, +180.33 in sell pressure and -2.35 in high volatility. The prior baseline over those same seeds averaged -10.93, -274.05, -343.76 and -38.37 respectively. This is a large improvement in the two directional synthetic regimes, but normal-market P&L is worse than the baseline.

## Interpretation and limits

- Buy-pressure and sell-pressure scenarios are positive in 15/15 runs each across the 15 seeds.
- Normal-market scenarios are negative in 15/15 runs. The agent has not demonstrated a positive net edge in ordinary conditions after the assumed fees.
- High-volatility scenarios are near zero and positive in 4/15 runs. Average activity is about 1.53 fills per 5,000 events and mean maximum inventory is about 1.27. This is mostly a defensive no-quote outcome, not profitable market making under volatility.
- The aggregate positive mean is driven by the two directional scenarios; it must not be presented as general, live or official tournament profitability.

The benchmark is synthetic. It controls drift and trade-side probability directly and uses a simplified crossing/queue-participation fill model. It does not represent exchange queue priority, realistic latency, market impact, opponent strategies, official matching rules or confirmed fees. Markout is a future-midpoint diagnostic gross of fees, not realized P&L. No official leaderboard score or live profitability claim is made. Thresholds must be recalibrated on official evaluator data.
