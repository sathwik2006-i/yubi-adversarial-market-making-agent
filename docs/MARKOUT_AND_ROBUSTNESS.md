# Markout and Robustness Testing

## Markout definition

For a fill at time/event `t`, compare the fill price with the midpoint after `h` subsequent simulated events.

For a buy fill:

```text
markout(h) = midpoint(t+h) - fill_price
```

For a sell fill:

```text
markout(h) = fill_price - midpoint(t+h)
```

The implementation reports quantity-weighted average markout in price units and basis points (bps). Positive values are favorable to the maker; negative values indicate that the midpoint moved against the fill. Markout is gross of fees and is not the same as realized P&L.

The horizons are 1, 5, and 10 subsequent simulator events. The final events of a run may not have enough future observations for the longest horizon, so markout sample counts can be smaller than total fill counts.

## Reproduce a single scenario

```powershell
python tools/backtest.py --events 5000 --scenario buy_pressure --seed 7
```

The CLI's `--scenario all` mode offsets the supplied seed by scenario index. For direct same-seed comparisons across several scenarios, use `run_robustness.py`.

## Reproduce the 20-run matrix

```powershell
python tools/run_robustness.py --events 5000 --seeds 1 7 21 42 100
```

This runs each of the four scenarios with each seed, using the same seed for each scenario. It writes a CSV file containing per-run P&L, fees, drawdown, inventory, fill counts, and buy/sell markout at each horizon.

To run only directional and high-volatility scenarios:

```powershell
python tools/run_robustness.py --events 5000 --seeds 1 7 21 42 100 --scenarios buy_pressure sell_pressure high_volatility
```

## Interpreting patterns cautiously

Patterns observed in the supplied synthetic tests:

- In buy-pressure scenarios, sell-side 10-event markout was frequently negative across the tested seeds.
- In sell-pressure scenarios, buy-side 10-event markout was frequently negative across the tested seeds.
- In high-volatility scenarios, both buy and sell markouts were frequently negative.
- The current strategy also widens its base half-spread by 1.5× when absolute rolling trade imbalance is at least 0.40.
- Across the current 15-seed matrix, buy-pressure and sell-pressure scenarios were positive in 15/15 runs each; normal-market runs were negative in 15/15.
- The tuned high-volatility guard produced near-zero P&L mainly by reducing fills to approximately 1.53 per 5,000 events.

These are observations about this generator and this approximate fill model. The current optimized synthetic matrix averages +77.95 net P&L over 60 runs (34/60 positive), with a separate untouched holdout averaging +79.07 over 20 runs (12/20 positive). Normal-market cases remain negative in all 15 seeds and the high-volatility result is mostly a no-trade outcome. This is not proof of live profitability. The thresholds are not known to be optimal for a real market. Re-test with official event and execution rules before changing production parameters.

## Important limitations

- The synthetic generator controls drift and trade-side probability directly.
- The fill model approximates queue participation and does not represent a full exchange matching engine.
- Markout compares future midpoint to the fill price; it does not model hedge costs, rebates, queue priority, cancellations, or market impact.
- Sharpe output is an unannualized per-event ratio; do not interpret it as an annualized Sharpe ratio.
- Fee-rate experiments are sensitivity analysis only. Use the official fee schedule for any submission result.
