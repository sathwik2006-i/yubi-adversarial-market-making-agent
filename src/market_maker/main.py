#!/usr/bin/env python3
"""JSON-lines process entry point; stdout is reserved for action JSON."""

import sys
import traceback

from market_maker.adapter import YubiAdapter
from market_maker.config import Config
from market_maker.strategy import MarketMakerAgent


def main() -> int:
    config = Config()
    adapter = YubiAdapter(config)
    agent = MarketMakerAgent(config, adapter)

    for event in adapter.event_stream():
        try:
            action = agent.process_event(event)
            adapter.send_response(adapter.format_response(action))
        except Exception as exc:  # Keep stdout machine-readable for the runner.
            print(
                f"event processing failed at timestamp={event.timestamp}: {exc}",
                file=sys.stderr,
                flush=True,
            )
            adapter.send_response(adapter.format_response(None))

    if adapter.invalid_lines:
        print(
            f"ignored {adapter.invalid_lines} malformed/unsupported input line(s)",
            file=sys.stderr,
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
