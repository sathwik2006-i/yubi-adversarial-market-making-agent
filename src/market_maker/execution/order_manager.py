"""Idempotent order lifecycle state machine.

This module models the canonical lifecycle used by the project. The external
Yubi wire protocol must be mapped to these canonical events by the adapter;
unknown/unsupported exchange semantics are deliberately not guessed here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Dict, List, Optional, Set


ACTIVE_STATUSES = {"pending_ack", "open", "partially_filled", "cancel_pending"}
TERMINAL_STATUSES = {"filled", "cancelled", "rejected", "expired"}


@dataclass
class Order:
    order_id: str
    side: str
    price: float
    size: int
    remaining: int = field(init=False)
    status: str = "pending_ack"
    timestamp: int = 0
    cumulative_filled: int = 0
    external: bool = False
    last_update_timestamp: int = 0

    def __post_init__(self) -> None:
        self.side = str(self.side).lower()
        self.price = float(self.price)
        self.size = int(self.size)
        if not self.order_id:
            raise ValueError("order_id must be non-empty")
        if self.side not in {"buy", "sell"}:
            raise ValueError("side must be 'buy' or 'sell'")
        if not math.isfinite(self.price) or self.price <= 0:
            raise ValueError("price must be a finite positive number")
        if self.size <= 0:
            raise ValueError("size must be positive")
        self.remaining = self.size
        self.last_update_timestamp = self.timestamp


class OrderManager:
    """Tracks acknowledgements, partial fills, cancels and duplicate fills."""

    def __init__(self, max_orders: int = 1000):
        if max_orders <= 0:
            raise ValueError("max_orders must be positive")
        self.max_orders = int(max_orders)
        self.orders: Dict[str, Order] = {}
        self.order_counter = 0
        self.processed_fill_ids: Set[str] = set()
        self.rejected_events = 0
        self.duplicate_fills = 0

    def new_order_id(self) -> str:
        self.order_counter += 1
        return f"o{self.order_counter}"

    def register(
        self,
        order_id: str,
        side: str,
        price: float,
        size: int,
        timestamp: int = 0,
        *,
        status: str = "pending_ack",
        external: bool = False,
    ) -> Order:
        """Register an order already assigned an ID by a venue/client."""
        if order_id in self.orders:
            existing = self.orders[order_id]
            if (existing.side, existing.price, existing.size) != (
                str(side).lower(), float(price), int(size)
            ):
                raise ValueError(f"Conflicting registration for order {order_id}")
            return existing
        if len(self.orders) >= self.max_orders:
            self.clean()
        if len(self.orders) >= self.max_orders:
            raise RuntimeError("order capacity reached; clean terminal orders first")
        if status not in ACTIVE_STATUSES | TERMINAL_STATUSES:
            raise ValueError(f"Unsupported order status: {status}")
        order = Order(
            order_id=str(order_id),
            side=side,
            price=price,
            size=size,
            timestamp=int(timestamp),
            status=status,
            external=external,
        )
        self.orders[order.order_id] = order
        return order

    def submit(self, side: str, price: float, size: int, timestamp: int = 0) -> str:
        """Create an internal pending-ack order (does not send it to a venue)."""
        order_id = self.new_order_id()
        self.register(order_id, side, price, size, timestamp, status="pending_ack")
        return order_id

    def acknowledge(
        self,
        order_id: str,
        *,
        accepted: bool = True,
        status: Optional[str] = None,
        remaining: Optional[int] = None,
        timestamp: int = 0,
        side: Optional[str] = None,
        price: Optional[float] = None,
        size: Optional[int] = None,
    ) -> bool:
        """Apply an order acknowledgement/rejection.

        If an order was created outside this process, the ack must contain
        side/price/size to register it safely.
        """
        order = self.orders.get(str(order_id))
        if order is None:
            if side is None or price is None or size is None:
                self.rejected_events += 1
                return False
            try:
                order = self.register(
                    str(order_id), side, price, size, timestamp,
                    status="pending_ack", external=True,
                )
            except (ValueError, RuntimeError):
                self.rejected_events += 1
                return False

        status_text = (status or ("open" if accepted else "rejected")).lower()
        if status_text in {"accepted", "acknowledged", "new", "working"}:
            status_text = "open"
        if status_text in {"partial", "partially-filled", "partiallyfilled", "partial_fill"}:
            status_text = "partially_filled"
        if status_text in {"reject", "denied"}:
            status_text = "rejected"
        if status_text not in {"open", "partially_filled", "rejected"}:
            self.rejected_events += 1
            return False
        if order.status in TERMINAL_STATUSES:
            return False
        if remaining is not None:
            remaining = int(remaining)
            if remaining < 0 or remaining > order.size - order.cumulative_filled:
                self.rejected_events += 1
                return False
            order.remaining = remaining
            order.cumulative_filled = max(
                order.cumulative_filled, order.size - remaining
            )
            if remaining == 0 and order.cumulative_filled > 0:
                order.status = "filled"
                order.last_update_timestamp = int(timestamp)
                return True
        order.status = status_text
        order.last_update_timestamp = int(timestamp)
        return True

    def update(
        self,
        order_id: str,
        status: str,
        remaining: Optional[int] = None,
        timestamp: int = 0,
    ) -> bool:
        """Backward-compatible guarded status update."""
        order = self.orders.get(order_id)
        if order is None or status not in ACTIVE_STATUSES | TERMINAL_STATUSES:
            return False
        if order.status in TERMINAL_STATUSES:
            return False
        if remaining is not None:
            remaining = int(remaining)
            if remaining < 0 or remaining > order.size - order.cumulative_filled:
                return False
            order.remaining = remaining
        order.status = status
        order.last_update_timestamp = int(timestamp)
        return True

    @staticmethod
    def _fallback_fill_id(
        order_id: str, side: str, quantity: int, price: float, timestamp: int
    ) -> str:
        # Best-effort idempotency when a venue omits a unique execution ID.
        return f"{order_id}|{timestamp}|{side}|{quantity}|{price:.12g}"

    def fill(
        self,
        order_id: str,
        quantity: int,
        price: float,
        timestamp: int = 0,
        *,
        fill_id: Optional[str] = None,
        side: Optional[str] = None,
        fee: float = 0.0,
        allow_external: bool = False,
        external_order_size: Optional[int] = None,
        external_remaining: Optional[int] = None,
    ) -> Optional[dict]:
        """Apply a fill once and return normalized fill data.

        An unknown order may only be accepted when allow_external=True and
        the fill includes its side. This supports venues that issue IDs
        outside this process without silently guessing a side.
        """
        order_id = str(order_id)
        quantity = int(quantity)
        price = float(price)
        fee = float(fee)
        if quantity <= 0 or not math.isfinite(price) or price <= 0:
            self.rejected_events += 1
            return None
        if not math.isfinite(fee) or fee < 0:
            self.rejected_events += 1
            return None

        order = self.orders.get(order_id)
        normalized_side = str(side).lower() if side is not None else None
        if order is None:
            if not allow_external or normalized_side not in {"buy", "sell"}:
                self.rejected_events += 1
                return None
            try:
                inferred_size = int(external_order_size) if external_order_size is not None else quantity
                if external_remaining is not None:
                    inferred_size = max(inferred_size, quantity + int(external_remaining))
                order = self.register(
                    order_id, normalized_side, price, inferred_size, timestamp,
                    status="open", external=True,
                )
            except (ValueError, RuntimeError, TypeError):
                self.rejected_events += 1
                return None
        elif normalized_side is not None and normalized_side != order.side:
            self.rejected_events += 1
            return None

        execution_id = str(fill_id) if fill_id is not None else self._fallback_fill_id(
            order_id, order.side, quantity, price, int(timestamp)
        )
        # Check idempotency before terminal-state validation: a retransmitted
        # final fill arrives after the order has already transitioned to filled.
        if execution_id in self.processed_fill_ids:
            self.duplicate_fills += 1
            return {
                "order_id": order_id,
                "fill_id": execution_id,
                "side": order.side,
                "quantity": 0,
                "price": price,
                "timestamp": int(timestamp),
                "fee": 0.0,
                "remaining": order.remaining,
                "duplicate": True,
            }

        if order.status in TERMINAL_STATUSES:
            self.rejected_events += 1
            return None

        if quantity > order.remaining:
            self.rejected_events += 1
            return None

        was_cancel_pending = order.status == "cancel_pending"
        self.processed_fill_ids.add(execution_id)
        order.remaining -= quantity
        order.cumulative_filled += quantity
        if order.remaining == 0:
            order.status = "filled"
        elif was_cancel_pending:
            # A fill may race with an in-flight cancel acknowledgement.
            # Keep cancel_pending so the caller does not issue duplicate cancels.
            order.status = "cancel_pending"
        else:
            order.status = "partially_filled"
        order.last_update_timestamp = int(timestamp)

        return {
            "order_id": order_id,
            "fill_id": execution_id,
            "side": order.side,
            "quantity": quantity,
            "price": price,
            "timestamp": int(timestamp),
            "fee": fee,
            "remaining": order.remaining,
            "duplicate": False,
        }

    def request_cancel(self, order_id: str, timestamp: int = 0) -> bool:
        """Mark a cancel request as pending; do not assume it succeeded."""
        order = self.orders.get(order_id)
        if order is None or order.status not in {"open", "partially_filled"}:
            return False
        order.status = "cancel_pending"
        order.last_update_timestamp = int(timestamp)
        return True

    def acknowledge_cancel(
        self, order_id: str, *, accepted: bool = True, timestamp: int = 0
    ) -> bool:
        order = self.orders.get(order_id)
        if order is None or order.status not in {"cancel_pending", "open", "partially_filled"}:
            return False
        order.status = "cancelled" if accepted else (
            "partially_filled" if order.cumulative_filled else "open"
        )
        order.last_update_timestamp = int(timestamp)
        return True

    def cancel(self, order_id: str, timestamp: int = 0) -> bool:
        """Backward-compatible immediate cancel acknowledgement."""
        return self.acknowledge_cancel(order_id, accepted=True, timestamp=timestamp)

    def get_order(self, order_id: str) -> Optional[Order]:
        return self.orders.get(order_id)

    def active_orders(self, side: Optional[str] = None) -> List[Order]:
        side_text = side.lower() if side else None
        return [
            order for order in self.orders.values()
            if order.status in {"open", "partially_filled"}
            and (side_text is None or order.side == side_text)
        ]

    def pending_orders(self) -> List[Order]:
        """Return acknowledged orders that still have exposure."""
        return self.active_orders()

    def clean(self) -> None:
        """Remove terminal orders, retaining active and cancel-pending state."""
        self.orders = {
            key: order for key, order in self.orders.items()
            if order.status not in TERMINAL_STATUSES
        }

    def stats_snapshot(self) -> dict[str, int]:
        return {
            "total_orders": len(self.orders),
            "active_orders": len(self.active_orders()),
            "duplicate_fills": self.duplicate_fills,
            "rejected_events": self.rejected_events,
        }
