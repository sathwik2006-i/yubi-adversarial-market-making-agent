# Final release review — performance iteration

## Implemented

- Added a 20-event rolling, volume-weighted trade-imbalance signal while preserving the instantaneous event imbalance for diagnostics.
- Tuned base spread and volatility/size controls using 5-seed synthetic training runs.
- Added tests for rolling signal persistence, expiry, volume weighting and neutralization.
- Added separate in-sample and out-of-sample CSV reports.

## Local verification in this build environment

- `python -m pytest tests/ -q`: **68 passed**.
- `python tools/final_validation.py`: four canonical JSONL/order lifecycle smoke checks passed.
- Docker build/runtime: must be rerun by the project owner on the target Docker Desktop environment after this revision.

## Performance evidence and limitations

The archived baseline (`final_robustness_5000.csv`) averaged -166.78 net P&L over 20 synthetic runs (four scenarios × five seeds), with 0/20 profitable runs. The current candidate was rerun as a 60-run matrix across 15 seeds. The mean net P&L was +77.95, median +58.40, with 34/60 profitable runs. An untouched five-seed holdout averaged +79.07 over 20 runs, with 12/20 positive.

Scenario averages across all 15 seeds: normal -43.01; buy pressure +171.68; sell pressure +183.56; high volatility -0.44. All 15 buy-pressure and all 15 sell-pressure runs were profitable. Normal-market runs were all negative. High-volatility runs were near flat because the controller suppressed almost all quoting (about 1.53 fills per 5,000 events); this is risk avoidance, not evidence of profitable market making in high volatility.

These results are synthetic diagnostics under a fixed generator, assumed 1 bp fees, 25% queue participation, and simplified fills. They do not include exchange queue priority, latency, impact, opponent strategy, or official evaluator matching/scoring. They do not establish official tournament performance or real-market profitability.

## Remaining before submission

- Re-run all 68 tests on the owner's Windows Python 3.11.9 environment.
- Rebuild and smoke-test Docker after extracting this exact ZIP.
- Obtain the authoritative Yubi event, cancellation, matching, fee and scoring specifications and run the official evaluator.
- Verify the 3-minute cold-start requirement on the submission host.
- Fill candidate/repository/commit metadata, publish and freeze the SHA before the deadline.
