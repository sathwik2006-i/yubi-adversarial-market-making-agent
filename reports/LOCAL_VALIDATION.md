# Local validation record — 2026-12-04

## Passed in the build environment

Build environment: Python 3.13.5 (Linux). This differs from the project's
supported runtime metadata (`>=3.10,<3.12`), so these runs are source-level
checks, not proof of the supported Python 3.11 deployment environment.

- `python -m pytest tests/ -q`: **68 passed** after rolling-flow feature and toxicity calibration changes.
- `python tools/final_validation.py`: passed a single-quote smoke test, a
  multi-event order acknowledgement / partial fill / duplicate fill / cancel /
  heartbeat stream, and an opt-in cancel-output smoke test.
- `python tools/demo_harness.py`: completed successfully.
- `python tools/backtest.py --events 5000`: completed all four synthetic
  scenarios and emitted P&L, fees, markout, and controller trigger summaries.
- `python tools/run_robustness.py --events 5000 --seeds 1 7 21 42 100`: completed 20 tuned in-sample experiments and wrote `optimized_in_sample_5000.csv`.
- `python tools/run_robustness.py --events 5000 --seeds 2 3 11 17 99`: completed 20 additional-seed experiments and wrote `optimized_out_of_sample_5000.csv`.
- `python tools/run_robustness.py --events 5000 --seeds 5 13 33 77 123`: completed 20 untouched holdout experiments and wrote `optimized_holdout_5000.csv`.
- The current 60-run aggregate is recorded in `optimized_combined_60_runs.csv`.
- `python -m pytest tests/ --cov=market_maker --cov-report=term-missing`: rerun for the latest source revision before release; prior 64-test run reported 77% total source coverage in the Python 3.13.5 build environment.
- `python -m compileall -q src tools tests`: passed.
- `python tools/simulator.py | PYTHONPATH=src python -m market_maker.main`:
  produced 100 JSON responses. The simulator's two introductory non-JSON lines
  were ignored by the adapter and reported to stderr.
- ZIP archive integrity: verified after packaging.

## Project-owner verification — Windows Python 3.11.9

The project owner subsequently ran the packaged project from the Windows
virtual environment, with the interpreter path resolving to
`.venv\Scripts\python.exe` and Python 3.11.9:

- `python -m pytest tests/ -v`: the project owner reported **64 passed in 1.05s** before the latest rolling-flow feature and calibration changes. Re-run the current **68-test** suite on Windows Python 3.11.9 before freezing.
- `python tools/final_validation.py`: all four local protocol smoke checks
  passed, including quote response, order-event stream, opt-in cancellation,
  and JSON-only stdout.

These are user-provided terminal results from the project owner, recorded here
as Windows runtime verification. The demo and full robustness run were run in
the build environment noted above, not independently rerun by the owner in the
shared transcript.

## Not verified

- Docker build/runtime: Docker is not installed in the build environment, so
  the Dockerfile was inspected but not built or executed.
- Official Yubi evaluator: the repository contains a high-level problem
  description and project-authored interface assumptions, but no official
  evaluator harness, authoritative input/output schema, matching rules, fee
  schedule, scoring specification, or authoritative cancellation contract was
  supplied. Official compatibility therefore remains unverified.
- Live/exchange connectivity: no exchange connection or live order placement
  was attempted.

## Execution lifecycle boundary

The package now has an internal canonical event model for order acknowledgements,
rejections, partial/full fills, duplicate execution IDs, cancel requests and
cancel acknowledgements. Outbound individual cancels are implemented but
**disabled by default** (`YUBI_EMIT_CANCEL_ACTIONS=1` enables the project's
canonical cancel output for local tests). Verify the external evaluator contract
before enabling this setting in an official run.

## Performance boundary

The archived baseline matrix averaged -166.78 over 20 runs. The current candidate
was evaluated over 60 runs across 15 seeds, averaging +77.95 net P&L
with 34/60 positive. An untouched five-seed holdout averaged +79.07
over 20 runs, with 12/20 positive. Buy-pressure and sell-pressure scenarios were
positive in 15/15 runs each; normal-market results were negative in all 15 seeds.
High-volatility results were near flat because the controller suppressed almost
all trading (about 1.53 fills per run). See
`reports/PERFORMANCE_TUNING.md`. These are synthetic diagnostics, not profitability
evidence and not official evaluator scores.
