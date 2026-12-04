# Included synthetic robustness reports

## Files

- `synthetic_robustness_results_5000.csv` — archived initial baseline before the dedicated toxicity controller was integrated.
- `final_robustness_5000.csv` — archived build after controller/execution hardening and before rolling trade-flow calibration.
- `optimized_in_sample_5000.csv` — current-candidate 20-run subset for seeds 1, 7, 21, 42, 100.
- `optimized_out_of_sample_5000.csv` — current-candidate 20-run validation subset for seeds 2, 3, 11, 17, 99.
- `optimized_holdout_5000.csv` — untouched five-seed holdout (20 runs) for seeds 5, 13, 33, 77, 123.
- `optimized_combined_40_runs.csv` — first 40-run current-candidate matrix.
- `optimized_combined_60_runs.csv` — current source-of-truth matrix across all 15 seeds and four scenarios.
- `PERFORMANCE_TUNING.md` — methods, current aggregate results and limitations.

## Run settings

- Events per run: 5,000
- Scenarios: normal, buy pressure, sell pressure, high volatility
- Fee rate: 0.0001 (1 basis point of traded notional)
- Queue participation: 25%
- Initial cash: 10,000

## Current-candidate summary

| Scenario | Mean net P&L | Positive runs | Mean max inventory | Mean fills |
|---|---:|---:|---:|---:|
| normal | -43.01 | 0/15 | 13.33 | 1100.40 |
| buy pressure | +171.68 | 15/15 | 26.93 | 587.07 |
| sell pressure | +183.56 | 15/15 | 27.07 | 577.47 |
| high volatility | -0.44 | 4/15 | 1.27 | 1.53 |

The combined candidate matrix averages **+77.95** net P&L over 60 runs, with 34/60 positive. This is concentrated in directional synthetic scenarios. Normal-market results remain negative in all 15 seeds; high-volatility results are near flat mainly because the risk controller suppresses almost all trading. This is not proof of real-world profitability or official tournament performance.
