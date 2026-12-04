## 2026-12-04 — rolling trade-flow and performance tuning

- Added a 20-event, volume-weighted rolling trade-imbalance signal while
  preserving current-event imbalance for diagnostics.
- Added tests for persistence across no-trade gaps, expiry, volume weighting
  and neutralization, plus a test for the calibrated volatility quote-suppression mode.
- Calibrated defensive spread/volatility parameters from a five-seed synthetic
  tuning matrix and evaluated on five additional seeds.
- Added separate in-sample and out-of-sample robustness CSV reports and a
  performance-tuning note.
- A current-code 60-run synthetic matrix averaged +77.95, with
  34/60 positive runs. A separate untouched five-seed holdout
  averaged +79.07 over 20 runs. The gain is concentrated in buy/sell pressure
  (15/15 positive runs each); normal-market results remain negative and
  high-volatility results are near flat because the controller suppresses
  almost all trading. No live or official evaluator profitability claim is
  made. See `reports/optimized_combined_60_runs.csv`.

# Changelog

## 2026-12-04 — Problem 3 submission documentation and run routine

- Reworked README around Problem 3 — Adversarial Market-Making Agent and mapped the repository to the challenge requirements.
- Added PowerShell and shell one-command Docker sample runners plus three sample JSONL book events.
- Pinned the Docker Python base tag and uv installer, and changed the container install to `uv sync --locked`.
- Replaced the checklist-only submission document with the required eight-section technical report draft (under 800 words) and explicit metadata placeholders.
- Documented that official evaluator compatibility, Docker host timing, and positive trading performance remain unverified.

## 2026-12-04 — toxicity and final-validation update

- Added a dedicated stateful toxicity controller for directional flow, volatility,
  VPIN, and session drawdown conditions.
- Integrated controller quote-size, spread, block, and reduce-only decisions into
  `MarketMakerAgent`.
- Changed risk gating to validate bid and ask sides independently; a failure on
  one side no longer halves both sides.
- Added controller trigger counters to backtest output and robustness CSV.
- Added controller unit tests and a local JSON-lines final-validation script.
- Documented the boundary between local validation and official evaluator checks.

The controller is a rule-based development layer. It has not been calibrated on
official Yubi evaluator data, and synthetic performance is not represented as
real-world profitability.

## 2026-12-04 — execution lifecycle hardening

- Added guarded order acknowledgement, rejection, partial/full fill, and
  cancel request/acknowledgement transitions.
- Added execution-ID idempotency and validation for overfills and malformed
  order updates.
- Made account snapshots optional so heartbeat/order events without account
  values cannot reset locally tracked cash and inventory.
- Added fill event dispatch and optional per-order cancel output, disabled by
  default until the official cancellation schema is confirmed.
- Reserved stdout for JSON-lines responses and moved processing diagnostics to
  stderr.
- Added order lifecycle, duplicate-fill, position reconciliation, and adapter
  dispatch tests, including a fill/cancel race case.

## 2026-12-04 — execution event and validation hardening

- Expanded adapter handling for canonical order event fields and made account
  snapshots optional so order-only events cannot reset account state.
- Added order event dispatch in the agent for acknowledgements, fills,
  cancellations, heartbeats, and configuration events.
- Added order lifecycle state transitions, partial fills, cancellation
  acknowledgement/rejection handling, execution-ID deduplication, and overfill
  protection.
- Added duplicate-fill-safe position accounting and partial external snapshot
  reconciliation.
- Added optional outbound individual cancels, disabled by default until the
  official evaluator response contract is confirmed.
- Expanded local JSON-lines validation to cover the order event stream and
  opt-in cancellation output.
- Final local build test suite: 64 tests passed in Python 3.13.5; Python 3.11.9
  and official Yubi evaluator validation remain to be run by the project owner.
