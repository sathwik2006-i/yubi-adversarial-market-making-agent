
# Problem 3 — Adversarial Market-Making Agent

| Candidate Details | Information |
|---|---|
| **Candidate Name** | SATHWIK |
| **Institution** | VIT-AP |
| **Roll Number** | 23BCE8169 |
| **GitHub Repository** | [View Repository](https://github.com/sathwik2006-i/yubi-adversarial-market-making-agent) |
| **Target Commit Hash** | ca9c959420b61156a9265b2b750e1a47ea45e5af |

---

## 1. Problem Definition


Build an event-driven market-making agent that generates two-sided quotes while controlling inventory and exposure to adverse selection, volatility and toxic order flow. Correctness includes reliable order and position state as acknowledgements, rejections, partial/full fills, duplicate executions and cancellation events arrive.

## 2. Solution Approach with Use Case

For each market event, the agent validates and normalizes input, updates market-microstructure features, calculates a reservation price and spread, applies inventory/risk/toxicity controls, and emits a JSON Lines action. Execution events update order and account state. Deterministic, explainable rules were selected over an uncalibrated learned policy. The trade-off is that thresholds require venue-specific calibration and may suppress useful quoting.

## 3. User Interface Design

A graphical UI is not applicable to this headless trading-agent problem. The evaluator interface is JSON Lines over stdin/stdout. `run.ps1` and `run.sh` build the locked Docker image and feed sample market events to the agent.

## 4. System Architecture & Technical Approach

The adapter parses JSON into normalized Pydantic event models. The feature engine calculates micro-price, rolling log-return volatility, cumulative/depth-normalized order-flow imbalance (OFI), a 20-event volume-weighted trade-imbalance signal, and VPIN. The Avellaneda–Stoikov strategy adjusts its reservation price using inventory risk, volatility and directional flow, then generates bid/ask prices and sizes. A risk manager and stateful toxicity controller can reduce or block exposed quote sides, preserve reduce-only actions, widen spreads under caution and latch a session drawdown halt. The order manager tracks acknowledgement, rejection, partial/full-fill and cancellation states. The position tracker makes duplicate execution IDs idempotent and updates only account fields actually supplied by a snapshot.

## 5. Invariants, Concurrency & Edge Conditions

The event loop is sequential per agent instance. The 68-test suite covers invalid/non-finite data, empty/one-sided/crossed books, quote and inventory bounds, rolling-flow persistence/expiry, directional blocking, volatility/VPIN controls, drawdown latching, duplicate-fill idempotency, partial/full fills, overfill rejection, cancel acknowledgement and missing-snapshot reconciliation. Outbound individual cancellation remains opt-in until the official cancellation contract is confirmed.

## 6. Empirical Benchmarks & Performance Metrics

**Owner-verified environment:** Windows, Python 3.11.9 virtual environment; `python -m pytest tests/ -v` reported **68 passed in 4.43 seconds**. Docker 29.6.2 successfully built the image and `run.ps1` processed three sample JSONL market events, returning three quote responses without a malformed-line warning. A cold Docker build was observed to complete in about 20 seconds on the owner's machine.

**Synthetic performance assumptions:** four scenarios (normal, buy pressure, sell pressure, high volatility), 5,000 events/run, initial cash 10,000, assumed 1 bp fee and 25% queue-participation fill approximation. Across 60 runs/15 seeds, mean net P&L was +77.95, median +58.40 and 34/60 runs were positive. Scenario means: normal -43.01 (0/15 positive); buy pressure +171.68 (15/15); sell pressure +183.56 (15/15); high volatility -0.44 (4/15). An additional five-seed holdout averaged +79.07 over 20 runs, with 12/20 positive. High-volatility quoting was almost entirely suppressed (about 1.53 fills per 5,000-event run). These are synthetic diagnostics, not evidence of live profitability or an official leaderboard score. No official latency percentile or throughput benchmark is claimed.

## 7. Trade-Off Analysis & Scalability Limits

The single-writer event loop prioritizes deterministic state transitions and order/position consistency over parallel throughput. At 10× event volume, JSON/Pydantic parsing, feature updates and serialized state transitions are likely bottlenecks. Profile first; then partition independent symbols into single-writer workers and optimize measured hot paths. The synthetic fill model does not reproduce exchange queue priority, realistic latency, market impact, competing agents or official matching rules. Normal-market P&L remains negative, while the high-volatility controller is very conservative.

## 8. AI Assistance Audit Log

OpenAI ChatGPT (GPT-6) was used for code drafting, test ideas, benchmark interpretation and documentation. An early design treated current-event trade imbalance—which becomes zero when no trade occurs—as a sufficient directional signal. Testing showed that no-trade gaps erased recent pressure. The design was corrected by retaining a 20-event volume-weighted rolling signal, with tests for persistence, neutrality and expiry. AI-generated code and assumptions were reviewed through tests and synthetic experiments; the simplified fill model was retained only as a diagnostic and its queue/latency limitations are documented.

---


