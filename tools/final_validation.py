#!/usr/bin/env python3
"""Local protocol smoke checks; not a substitute for the official evaluator."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"


def run_agent(payloads: list[dict], *, cancel_enabled: bool = False):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC) + os.pathsep + env.get("PYTHONPATH", "")
    env["YUBI_EMIT_CANCEL_ACTIONS"] = "1" if cancel_enabled else "0"
    input_text = "".join(json.dumps(item, allow_nan=False) + "\n" for item in payloads)
    return subprocess.run(
        [sys.executable, "-m", "market_maker.main"],
        input=input_text,
        text=True,
        capture_output=True,
        cwd=ROOT,
        env=env,
        timeout=20,
        check=False,
    )


def parse_output(completed: subprocess.CompletedProcess, expected_lines: int):
    if completed.returncode != 0:
        raise RuntimeError(f"agent returned {completed.returncode}: {completed.stderr}")
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    if len(lines) != expected_lines:
        raise RuntimeError(
            f"expected {expected_lines} responses, received {len(lines)}; "
            f"stdout={completed.stdout!r}, stderr={completed.stderr!r}"
        )
    return [json.loads(line) for line in lines]


def main() -> int:
    try:
        book = {
            "type": "book_update", "timestamp": 12345, "symbol": "YUBI",
            "bids": [{"price": 100.0, "size": 20}],
            "asks": [{"price": 100.1, "size": 18}],
            "trades": [], "inventory": 0, "cash": 10000.0,
        }
        response = parse_output(run_agent([book]), 1)[0]
        if response.get("action") != "quote":
            raise RuntimeError(f"expected quote action, got {response!r}")
        bid = response.get("bid") or {}
        ask = response.get("ask") or {}
        if bid.get("price") is None or ask.get("price") is None:
            raise RuntimeError(f"quote missing price: {response!r}")
        if bid["price"] >= ask["price"]:
            raise RuntimeError(f"crossed quote: {response!r}")
        if int(bid.get("size", -1)) < 0 or int(ask.get("size", -1)) < 0:
            raise RuntimeError(f"negative quote size: {response!r}")
        print("PASS: one valid, non-crossed quote response")

        lifecycle = [
            book,
            {
                "type": "order_ack", "timestamp": 12346,
                "order_id": "smoke-order", "status": "open",
                "side": "buy", "price": 99.9, "size": 5,
            },
            {
                "type": "fill", "timestamp": 12347,
                "order_id": "smoke-order", "fill_id": "smoke-fill-1",
                "side": "buy", "price": 99.9, "quantity": 2,
                "remaining": 3,
            },
            {
                "type": "fill", "timestamp": 12347,
                "order_id": "smoke-order", "fill_id": "smoke-fill-1",
                "side": "buy", "price": 99.9, "quantity": 2,
                "remaining": 3,
            },
            {
                "type": "cancel", "timestamp": 12348,
                "order_id": "smoke-order", "status": "cancelled",
            },
            {"type": "heartbeat", "timestamp": 12349, "symbol": "YUBI"},
        ]
        responses = parse_output(run_agent(lifecycle), len(lifecycle))
        if responses[0].get("action") != "quote":
            raise RuntimeError("lifecycle stream did not start with a quote")
        if any(item.get("action") != "no_action" for item in responses[1:]):
            raise RuntimeError(f"order event unexpectedly emitted an action: {responses!r}")
        print("PASS: order_ack / partial fill / duplicate fill / cancel / heartbeat stream")

        cancel_ack = {
            "type": "order_ack", "timestamp": 20000,
            "order_id": "cancel-smoke", "status": "open",
            "side": "sell", "price": 100.2, "size": 5,
        }
        pressure_events = [
            {
                "type": "book_update", "timestamp": 20001 + index,
                "symbol": "YUBI",
                "bids": [{"price": 100.0, "size": 10}],
                "asks": [{"price": 100.1, "size": 10}],
                "trades": [{"price": 100.1, "size": 10, "is_buy": True}],
                "inventory": 0, "cash": 10000.0,
            }
            for index in range(8)
        ]
        cancel_responses = parse_output(
            run_agent([cancel_ack, *pressure_events], cancel_enabled=True),
            1 + len(pressure_events),
        )
        cancel_actions = [item for item in cancel_responses if item.get("action") == "cancel"]
        if not cancel_actions or cancel_actions[0].get("order_id") != "cancel-smoke":
            raise RuntimeError(f"opt-in cancel action was not emitted: {cancel_responses!r}")
        print("PASS: opt-in outbound cancel action is emitted for a blocked tracked side")
        print("PASS: stdout contains JSON responses only")
        print("LIMITATION: canonical project protocol only; official Yubi schema, matching, fees and scoring were not supplied")
        return 0
    except (RuntimeError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
