# Problem 3 — Adversarial Market-Making Agent

A deterministic, event-driven Python market-making agent that generates bid/ask quotes from order-book and trade data, adjusts quotes for inventory and market conditions, and applies risk controls intended to reduce exposure to adverse selection and toxic order flow.

> **Release status:** locally validated development solution for Problem 3 .

## 1. Problem fit and objective

This repository addresses **Problem Statement 3 — Adversarial Market-Making Agent**. The system receives market events, estimates short-horizon market conditions, calculates two-sided quotes, constrains risk, and maintains order/position state as execution events arrive.

The engineering objective is not simply to emit quotes. It is to keep the agent's state consistent, limit unwanted inventory, respond to persistent directional flow and volatility, and preserve a machine-readable interface under normal and adverse event sequences.

## 2. Architecture and event flow

```text
JSONL market / order events
          |
          v
Adapter + Pydantic event models
          |
          v
Order-book and feature engine
(micro-price, log-return volatility, OFI, trade imbalance, VPIN)
          |
          v
Avellaneda–Stoikov quote strategy
(reservation price, spread, inventory/flow skew)
          |
          v
Risk manager + stateful toxicity controller
(inventory limits, directional flow, volatility, VPIN, drawdown)
          |
          v
Order manager + position tracker
(acknowledgements, partial/full fills, cancels, idempotency)
          |
          v
JSONL quote / no-action response (cancel only when explicitly enabled)
```

### Main modules

| Module | Responsibility |
|---|---|
| `adapter/` | Parses JSON Lines into normalized events and serializes actions. |
| `features/feature_engine.py` | Computes micro-price, rolling log-return volatility, cumulative and depth-normalized OFI, a 20-event volume-weighted trade-imbalance signal, and VPIN. |
| `strategy/avellaneda_stoikov.py` | Calculates reservation price, bid/ask distances and quote sizes. |
| `risk/` | Enforces inventory/risk checks and applies stateful toxicity and session drawdown controls. |
| `execution/order_manager.py` | Tracks order acknowledgements, rejections, partial/full fills and cancel lifecycle. |
| `market/position_tracker.py` | Updates inventory/cash and rejects duplicate execution effects. |
| `tools/` | Provides demo, synthetic simulator, backtester, markout/robustness runner and local protocol validation. |

The agent is intentionally **headless**: its interface is JSON Lines over stdin/stdout. A graphical frontend is not required for this problem statement and is not included.

## 3. Strategy and risk design

The strategy uses an inventory-aware reservation-price formulation:

\[
r = p_{micro} - q\gamma\sigma^2T + a_{flow} + a_{inventory}
\]

Bid and ask prices are placed around the reservation price using volatility- and VPIN-adjusted spread distances. Flow adjustment combines a 20-event volume-weighted signed trade-imbalance window with normalized OFI, then applies exponential smoothing. The event-only imbalance is also retained as `trade_imbalance_event` for diagnostics. The rolling window preserves directional information across short no-trade gaps and expires old observations after 20 events. Quote sizes are constrained by current inventory and configured limits.

The toxicity controller is a deterministic risk overlay. It can reduce or block the side exposed to persistent directional pressure, retain a minimum one-lot reduce-only quote when valid inventory can be unwound, reduce both sides and widen spreads under volatility/VPIN caution, and latch a session drawdown halt until reset. The current volatility caution settings intentionally reduce order sizes very sharply; in the synthetic high-volatility scenario this makes the agent quote little or not at all. These are rule-based controls, not an ML prediction model; thresholds were tuned only against the included synthetic generator and must be calibrated against official market data.

The order lifecycle is processed serially by the event loop. Duplicate execution IDs are idempotent, overfills and invalid transitions are rejected, partial fills update remaining quantity, and absent account snapshots do not reset local position/cash. Outbound individual cancellation is **disabled by default** until the official cancellation contract is confirmed.

## 4. One-command sample execution

### Windows PowerShell (Docker required)

From the repository root, run:

```powershell
.\run.ps1
```

This builds the runtime image using the locked dependencies and streams `examples/sample_events.jsonl` into the agent. It prints one JSON action per accepted input event. Docker must be installed and running. The cold-build duration depends on image/network availability; the three-minute target must be confirmed on the evaluator's host.

### Linux/macOS (Docker required)

```bash
./run.sh
```

### Local Python workflow (no Docker)

Use Python 3.11.x (the project supports Python `>=3.10,<3.12`). To install the locked environment with `uv`:

```powershell
python --version
python -m pip install uv==0.10.0
uv sync --locked --extra dev
```

Then activate `.venv` if desired and run:

```powershell
python tools/final_validation.py
python -m pytest tests/ -v
python tools/demo_harness.py
```

The core process reads JSON Lines from stdin:

```powershell
Get-Content .\examples\sample_events.jsonl | python -m market_maker.main
```

Other research commands:

```powershell
python tools/backtest.py --events 5000
python tools/run_robustness.py --events 5000 --seeds 1 7 21 42 100 2 3 11 17 99 5 13 33 77 123
```

The robustness runner writes `output/robustness_results.csv`.

## 5. Reproducibility and repository layout

`uv.lock` records resolved dependency versions and artifact hashes. The Docker build pins the Python patch line and `uv` tool version, and uses `uv sync --locked` so the build fails rather than silently changing the lock. For a frozen install, use `uv sync --locked`; do not use an unconstrained `pip install -e ".[dev]"` as the release build. The Python base image is version-tagged but not pinned by immutable image digest, so bit-for-bit container reproducibility is not claimed.

```text
yubi-challenge/
├── README.md
├── SUBMISSION.md
├── Dockerfile
├── pyproject.toml
├── uv.lock
├── run.ps1 / run.sh
├── examples/sample_events.jsonl
├── src/market_maker/
├── tests/{unit,integration,edge_cases}/
├── tools/
├── docs/
└── reports/
```

## 6. Invariants and local verification

The test suite covers finite/valid book data, empty and crossed books, volatility warm-up and extremes, non-crossed quotes, inventory bounds, 20-event rolling trade-imbalance persistence/expiry, directional quote blocking, toxicity/volatility/VPIN controls, drawdown latch behavior, duplicate-fill idempotency, partial/full fills, overfill rejection, cancel acknowledgement handling, and missing-snapshot reconciliation.

**Current local verification (Windows):** The project owner ran the current 68-test suite inside `.venv` using Python **3.11.9**, pytest **9.2.0**, and reported **68 passed in 4.43 seconds**. The owner also built the Docker image from this project and ran a single JSONL market event through the container; it returned one valid quote response. The `run.ps1` one-command script and the three-minute cold-start target should still be run/timed explicitly before submission. Earlier local protocol smoke checks are documented in `reports/LOCAL_VALIDATION.md`; rerun `python tools/final_validation.py` on this exact release after any further code change.

## 7. Empirical results and limits

The repository preserves archived baseline results in `reports/final_robustness_5000.csv` and includes a current-candidate 60-run matrix in `reports/optimized_combined_60_runs.csv`. It covers four synthetic scenarios × 15 seeds (1, 7, 21, 42, 100, 2, 3, 11, 17, 99, 5, 13, 33, 77, 123), 5,000 events per run, initial cash 10,000, assumed 1 bp fee and a 25% queue-participation fill approximation. The final five seeds are an untouched holdout batch, recorded separately in `reports/optimized_holdout_5000.csv`.

| Synthetic scenario | Mean net P&L (15 seeds) | Positive runs | Mean max inventory | Mean fills |
|---|---:|---:|---:|---:|
| normal | -43.01 | 0/15 | 13.33 | 1100.40 |
| buy pressure | +171.68 | 15/15 | 26.93 | 587.07 |
| sell pressure | +183.56 | 15/15 | 27.07 | 577.47 |
| high volatility | -0.44 | 4/15 | 1.27 | 1.53 |

Across all 60 current-candidate runs, average net P&L was **+77.95**, median was **+58.40**, and 34/60 runs were positive. The feature engine uses 20-event volume-weighted rolling trade imbalance; the strategy widens its base half-spread by 1.5× when absolute rolling imbalance reaches 0.40.

The untouched five-seed holdout averaged +79.07 across its 20 runs, with 12/20 positive. The directional scenarios were positive in all 15 buy-pressure and all 15 sell-pressure runs across the full 60-run matrix. Normal-market runs were negative in all 15 seeds. High-volatility results were near flat, but the controller generated only about 1.53 fills per 5,000 events on average; that is a defensive no-quote outcome, not demonstrated profitable market making. The aggregate positive mean is driven by the two directional scenarios and must not be presented as general or live profitability.

These are **synthetic development results, not official profitability evidence**. The fill model does not represent exchange queue priority, realistic latency, market impact, opponent strategies or all venue matching rules. Markout is a future-midpoint diagnostic gross of fees, not realized P&L. Results depend on assumed fees, queue participation, synthetic trade-price offsets and scenario construction. No latency percentiles, throughput benchmark, official Sharpe or leaderboard score is claimed.

At 10× event throughput, the likely bottlenecks are Python JSON/Pydantic parsing, per-event feature updates and serialized state transitions. A next-scale design would profile first, then partition independent symbols into single-writer workers and optimize parsing/hot calculations only where measurements justify it. The current agent intentionally serializes state per process to protect order and position invariants.