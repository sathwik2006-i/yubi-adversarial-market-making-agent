
"""JSON-lines adapter for the project's canonical Yubi-style event model.

The wire aliases supported here are intentionally explicit. Confirm them
against the official evaluator specification before deployment.
"""

import json
import math
import sys
from typing import Iterator, Optional

from market_maker.adapter.schemas import EventType, MarketEvent, QuoteAction
from market_maker.config import Config


ORDER_FIELDS = {
    "order_id",
    "client_order_id",
    "side",
    "price",
    "quantity",
    "size",
    "remaining",
    "status",
    "accepted",
    "fee",
    "fill_id",
    "execution_id",
    "order_size",
    "original_size",
    "reason",
    "order_type",
    "original_order_id",
    "new_order_id",
}


class YubiAdapter:
    """Parse normalized events and serialize normalized actions."""

    def __init__(self, config: Config):
        self.config = config
        self.order_counter = 0
        self.invalid_lines = 0

    @staticmethod
    def _finite_float(value, field_name: str) -> float:
        """Convert a value to float and reject NaN or infinity."""

        result = float(value)

        if not math.isfinite(result):
            raise ValueError(f"{field_name} must be finite")

        return result

    def parse_event(self, raw: str) -> Optional[MarketEvent]:
        """Parse one JSONL input line.

        Returns:
            MarketEvent: For a valid supported event.
            None: For blank lines or invalid/unsupported events.

        Blank lines are deliberately ignored and are not counted as errors.
        """

        # Validate input type.
        if not isinstance(raw, str):
            self.invalid_lines += 1
            return None

        # Remove surrounding whitespace.
        raw = raw.strip()

        # FIX 1: Ignore blank lines without increasing invalid_lines.
        if not raw:
            return None

        # FIX 2: Handle an optional UTF-8 BOM on the first JSONL line.
        if raw.startswith("\ufeff"):
            raw = raw[1:].strip()

        if not raw:
            return None

        # Parse JSON.
        try:
            data = json.loads(raw)

        except (json.JSONDecodeError, TypeError):
            self.invalid_lines += 1
            return None

        # Only JSON objects are accepted as events.
        if not isinstance(data, dict):
            self.invalid_lines += 1
            return None

        try:
            # -------------------------------------------------
            # 1. Basic event validation
            # -------------------------------------------------

            event_type = EventType(
                data.get("type", "unknown")
            )

            timestamp = int(
                data.get("timestamp", 0)
            )

            symbol = str(
                data.get("symbol", "YUBI")
            )

            if timestamp < 0 or not symbol.strip():
                raise ValueError(
                    "Invalid timestamp or symbol"
                )

            # -------------------------------------------------
            # 2. Order book validation
            # -------------------------------------------------

            bids = data.get("bids", [])
            asks = data.get("asks", [])
            trades = data.get("trades", [])

            if not isinstance(bids, list):
                raise ValueError(
                    "bids must be an array"
                )

            if not isinstance(asks, list):
                raise ValueError(
                    "asks must be an array"
                )

            if not isinstance(trades, list):
                raise ValueError(
                    "trades must be an array"
                )

            # Parse bid levels.
            bid_levels = []

            for level in bids:

                if not isinstance(level, dict):
                    raise ValueError(
                        "Each bid level must be an object"
                    )

                price = self._finite_float(
                    level["price"],
                    "bid price",
                )

                size = int(level["size"])

                if price <= 0 or size < 0:
                    raise ValueError(
                        "Invalid bid price or size"
                    )

                bid_levels.append({
                    "price": price,
                    "size": size,
                })

            # Parse ask levels.
            ask_levels = []

            for level in asks:

                if not isinstance(level, dict):
                    raise ValueError(
                        "Each ask level must be an object"
                    )

                price = self._finite_float(
                    level["price"],
                    "ask price",
                )

                size = int(level["size"])

                if price <= 0 or size < 0:
                    raise ValueError(
                        "Invalid ask price or size"
                    )

                ask_levels.append({
                    "price": price,
                    "size": size,
                })

            # Validate trade objects.
            if any(
                not isinstance(trade, dict)
                for trade in trades
            ):
                raise ValueError(
                    "Each trade must be an object"
                )

            # -------------------------------------------------
            # 3. Account snapshot validation
            # -------------------------------------------------

            inventory = (
                int(data["inventory"])
                if "inventory" in data
                else None
            )

            cash = (
                self._finite_float(
                    data["cash"],
                    "cash",
                )
                if "cash" in data
                else None
            )

            # -------------------------------------------------
            # 4. Order lifecycle event extraction
            # -------------------------------------------------

            nested_action = data.get("order_action")

            if (
                nested_action is not None
                and not isinstance(nested_action, dict)
            ):
                raise ValueError(
                    "order_action must be an object"
                )

            order_action = dict(
                nested_action or {}
            )

            # Support explicitly defined top-level aliases.
            for key in ORDER_FIELDS:

                if (
                    key in data
                    and key not in order_action
                ):
                    order_action[key] = data[key]

            order_id = (
                data.get("order_id")
                or order_action.get("order_id")
            )

            if order_id is not None:
                order_id = str(order_id)

            # -------------------------------------------------
            # 5. Construct normalized event
            # -------------------------------------------------

            return MarketEvent(
                event_type=event_type,
                timestamp=timestamp,
                symbol=symbol,
                bid_levels=bid_levels,
                ask_levels=ask_levels,
                trades=trades,
                order_id=order_id,
                order_action=(
                    order_action or None
                ),
                inventory=inventory,
                cash=cash,
            )

        except (
            ValueError,
            TypeError,
            KeyError,
            OverflowError,
        ):
            self.invalid_lines += 1
            return None

    def format_response(
        self,
        action: Optional[QuoteAction],
    ) -> str:
        """Convert an agent action into one JSON response."""

        if action is None:
            return json.dumps(
                {"action": "no_action"},
                allow_nan=False,
            )

        response = {
            "action": action.action_type,
            "timestamp": int(
                action.timestamp or 0
            ),
        }

        if action.action_type == "quote":

            response["bid"] = {
                "price": action.bid_price,
                "size": action.bid_size,
            }

            response["ask"] = {
                "price": action.ask_price,
                "size": action.ask_size,
            }

        elif action.action_type in {
            "cancel",
            "cancel_replace",
        }:

            response["order_id"] = action.order_id

            if action.action_type == "cancel_replace":

                response["replacement"] = {
                    "bid": {
                        "price": action.bid_price,
                        "size": action.bid_size,
                    },
                    "ask": {
                        "price": action.ask_price,
                        "size": action.ask_size,
                    },
                }

        return json.dumps(
            response,
            allow_nan=False,
        )

    def send_response(self, response: str) -> None:
        """Write one response to stdout."""

        print(response, flush=True)

    def event_stream(self) -> Iterator[MarketEvent]:
        """Read and yield valid events from stdin JSONL."""

        for line in sys.stdin:

            # Blank lines are ignored inside parse_event.
            event = self.parse_event(line)

            if event is not None:
                yield event

    def new_order_id(self) -> str:
        """Generate a sequential local order identifier."""

        self.order_counter += 1

        return f"o{self.order_counter}"
