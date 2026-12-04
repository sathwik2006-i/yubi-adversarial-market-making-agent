# Toxicity Controller and Session Risk Controls

## Purpose

`market_maker.risk.toxicity_controller.ToxicityController` adds a deterministic,
stateful layer between feature extraction and quote submission. It is designed
to reduce exposure when trade imbalance, normalized order-flow imbalance,
volatility, or VPIN indicate an unfavorable environment.

It does not predict fills or guarantee profitability. Thresholds are initial
engineering defaults and must be calibrated against the official Yubi data and
evaluation rules.

## Inputs

The controller consumes:

- `trade_imbalance`: signed, volume-weighted trade imbalance over the last 20 market events in `[-1, +1]`.
- `trade_imbalance_event`: signed imbalance for the current event only (diagnostic).
- `ofi_normalized`: rolling depth-normalized order-flow imbalance in `[-1, +1]`.
- `volatility`: rolling per-event standard deviation of log returns; not annualized.
- `vpin`: VPIN estimate in `[0, 1]`.
- `inventory`: current net position.
- `equity`: cash plus inventory marked to the current midpoint, when available.

A smoothed directional score is formed from 70% trade imbalance and 30%
normalized OFI, then passed through an exponential moving average.

## Actions

- **Directional buy pressure:** reduce or block passive asks because sell fills
  may be adversely selected while the market continues rising. When inventory
  is already long, a smaller ask is permitted only to reduce that position.
- **Directional sell pressure:** reduce or block passive bids. When inventory
  is already short, a smaller bid is permitted only to reduce that position.
- **Volatility caution:** reduce both quoted sizes and widen quote distances.
- **Volatility halt:** block new risk on both sides; a small reduce-only side may
  remain for a non-zero position.
- **High VPIN:** apply additional caution or halt new risk at the configured
  thresholds.
- **Session drawdown breaker:** when equity drawdown from the session peak
  reaches `session_drawdown_limit`, both quote sizes are set to zero. The breaker
  remains latched until `ToxicityController.reset()` or a new agent is created.

## Default thresholds

The calibrated defaults are in `src/market_maker/config.py` and are deliberately explicit. They were selected from the included synthetic experiments only:

| Setting | Default |
|---|---:|
| Flow EMA alpha | 0.35 |
| Directional caution threshold | 0.30 |
| Directional block threshold | 0.55 |
| Base half-spread | 0.015 |
| Caution size multiplier | 0.05 |
| Reduce-only size multiplier | 0.05 (minimum one unit is preserved for a valid reduce-only order) |
| Volatility caution threshold | 0.00040 |
| Volatility halt threshold | 0.00075 |
| VPIN caution threshold | 0.65 |
| VPIN halt threshold | 0.85 |
| Session drawdown limit | 10% |

Volatility thresholds are expressed in per-event log-return standard deviation.
They are not transferable to another event cadence without recalibration.

## Diagnostics

The backtester prints markout at 1, 5, and 10 subsequent events and toxicity
controller trigger counters. `tools/run_robustness.py` stores per-run trigger
counts and markout fields in CSV. The rolling trade-imbalance window retains
recent flow through no-trade gaps and expires each observation after 20 events.

Markout is measured against future midpoint, gross of fees. It is a diagnostic
for adverse selection, not realized profit. The synthetic fill/queue model is
simplified and not equivalent to an exchange matching engine.

## Important integration limitation

This project does not contain the official Yubi evaluator contract. In
particular, the exact meaning of zero-sized quotes, cancellation/replacement
semantics, official fee schedule, queue priority, order acknowledgement flow,
and scoring method must be checked against the official rules before submission.
The session breaker currently emits a quote with zero sizes; verify that this
means the intended safe behavior in the actual evaluator.

## Observed synthetic runs (15 seeds × 4 scenarios)

The archived baseline averaged -166.78 net P&L over 20 runs (four scenarios × five seeds, 0/20 positive). The current rolling-flow and risk-calibrated candidate averaged +77.95 over 60 runs, with 34/60 positive. Buy-pressure and sell-pressure scenarios were positive in 15/15 runs each. Normal-market results were negative in all 15 seeds. High-volatility results were near flat because the caution-size multiplier and low volatility-halt threshold suppress almost all trading (about 1.53 fills per 5,000 events). This is a defensive no-quote behavior, not profitable market making in high volatility. The untouched five-seed holdout averaged +79.07 across 20 runs. See `reports/PERFORMANCE_TUNING.md` for assumptions and limitations; no official evaluator score is implied.
